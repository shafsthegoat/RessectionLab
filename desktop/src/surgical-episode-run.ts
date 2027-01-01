import {prepareLiquid} from './viewer/nativeLiquidJob.ts';
// One running persistent episode. See surgical-episode.ts and docs/episode-stream-contract.md.
// The desktop starts `surgicalEpisode` with the binary stream, sends goals and
// acknowledgements as `episodeInput` without waiting for answers, applies POSE and FIELD frames as they arrive and
// hands the displayed view to the app. Nothing moves without a tick: the drawn hands are the newest POSE, the drawn
// fields the newest applied FIELD message.
import {corticalJsonFields,decodeEpisodeField,decodeEpisodeInputEffects,type EpisodeInputEffect,type EpisodePose,episodeBinaryViewFields,episodeInstruments,episodeView,episodeViewFields,episodeWall,isSafetyTransition,EpisodeFieldConsumer,EpisodeGoalSender,EpisodeMaterialWall,EpisodePoseTrack,EpisodeResponseMeter,EpisodeViewFields,
  type EpisodeCommand,type EpisodeGoal,type EpisodeInstruments,type EpisodeSlot,type EpisodeSlotGeometry,type SentCommand} from './surgical-episode.ts';
import type {AcceptedPose,StreamFrame} from './surgical-state-stream';
import {decodeEpisodeUnit,poseGeneration,FIELD_DEFORMATION,FIELD_FLUID,FIELD_FLUID_SPECIES,FIELD_MATERIAL_WALL,FIELD_MOVED,FIELD_PIAL_POSITIONS,FIELD_REMOVED,FIELD_RIGID_BODIES,FIELD_WOUNDS} from './surgical-state-stream.ts';
import type {SurgicalView} from './surgical-types';
import {fieldDisplayHistory,type FieldDisplayChange} from './field-display.ts';
import {measureEpisodeField, tracingPage} from './viewer/episodeFieldTiming.ts';
import {engineWalls,startsAnew} from './viewer/nativeWallRecord.ts';
import {materialBoundaryOf} from './viewer/materialBoundarySurface.ts';
import {useReference} from './viewer/referencePaths.ts';
import {indexNativeMoves,indexNativeDisplacements,NativeFluidSlabs,nativeFluidBodies,nativeWounds,cellAt,invertAffine,type NativeRows} from './viewer/nativeWorld.ts';

export interface EpisodeApi {
  surgicalEpisode(args:{requestId:string;caseHash:string;expectedStateId:string;expectedEpisodeId:string;practiceHistory:'selected';realTime:boolean;stateStream:true;sandbox?:true;cavityWall?:true;poseLaneVersion?:1}):Promise<EpisodeSummary|null>;
  episodeInput(args:{episodeId:string;command:EpisodeCommand['command']}&Record<string,unknown>):Promise<EpisodeInputReceipt>;
  episodeFieldConsumed?(args:{episodeId:string;revision:number}):Promise<boolean>;
  onEvent(callback:(event:{id:string;event:string;live?:Record<string,unknown>})=>void):()=>void;
  onStream(callback:(frame:StreamFrame)=>void):()=>void;
}
export interface EpisodeSummary {status:string;reason:string|null;stateId:string;position:number;ticks:number;ticksPerSecond:number;simulatedOverWall:number;[key:string]:unknown}
export interface EpisodeInputReceipt {episodeId:string;accepted:boolean;inputSeq:number|null}
export interface EpisodeGoalEvent {revision:number;slot:string;goal:string;status:string;outcomeClass:string|null;inputSeq:number|null;setSeq:number|null;at:number;
  /** The engine's own words for a refusal or a stop, when the goal event carries them. */
  reason?:string|null}
/** The engine's confirmation of a mailbox pause or resume (`paused`: the hands it released; `resumed`: no catch-up owed). */
export interface RotaryInjury {slot: EpisodeSlot; instrument: string; surface: 'burr'|'flute'; revision: number}
export interface OverloadEvent {slot: EpisodeSlot; instrument: string; body: string; count: number; revision: number}
export interface EpisodeControlEvent {kind:'paused'|'resumed';revision:number;inputSeq:number|null;simulatedS:number|null;deactivated:string[]}
/** What the engine decided about a powered stroke (`kind:'stroke'`): the pose range it cuts along, or why it powered nothing. */
export type EpisodeStrokeAnswer={status:'stroke';start:number[];end:EpisodePose['position'];quaternion:EpisodePose['quaternion'];axis:number[];firstMm:number;travelMm:number}|{status:'refused';reason:string};
export interface EpisodeRequestedView {revision:number;inputSeq:number;view?:Record<string,unknown>;error?:{code:string;message:string}}
interface QueuedInput {command:EpisodeCommand;entry:SentCommand}
interface SafetyTransition {entry:SentCommand;done:Promise<boolean>;settle:(ok:boolean)=>void;failed:boolean;
  after?:QueuedInput;transitions:Map<string,QueuedInput>}
const sequence=(value:unknown)=>typeof value==='number'&&Number.isSafeInteger(value)&&value>0?value:null;
const geometryFields=new Set([FIELD_PIAL_POSITIONS,FIELD_REMOVED,FIELD_MOVED,FIELD_DEFORMATION,FIELD_MATERIAL_WALL]);
const geometryParameters=['radiusMm','jawOpeningMm','depthMm','planarBladeContactRevision'];
/** What the episode records for the hidden harness (`globalThis.__rlEpisode`): inputs, poses, applied fields, events. */
export interface EpisodeLog {episodeId:string;startedAt:number;sent:EpisodeGoalSender['sent'];refused:number;
  poses:Array<{revision:number;inputSeq:number;at:number;simulatedS:number;behind:boolean}>;
  fields:Array<{revision:number;base:number;at:number;applyMs:number;changed:number[];skipped:number}>;
  goals:EpisodeGoalEvent[];rates:Array<Record<string,unknown>>;started?:Record<string,unknown>;summary?:EpisodeSummary|null;failure?:string;
  /** Which tissue-label display was up, and from when (field-display.ts). */ readonly fieldDisplay:readonly FieldDisplayChange[]}

export class EpisodeRun {
  readonly id:string;
  readonly consumer=new EpisodeFieldConsumer();
  readonly poses=new EpisodePoseTrack();
  readonly sender:EpisodeGoalSender;
  /** Input to visible response (the harness feeds it the viewer's frames and fences; nothing here waits on it). */
  readonly meter:EpisodeResponseMeter;
  readonly log:EpisodeLog;
  private readonly waiting=new Map<SentCommand,(event:EpisodeGoalEvent|null)=>void>();
  private readonly outcomeBySequence=new Map<number,EpisodeGoalEvent>();
  private readonly safety=new Map<EpisodeSlot,SafetyTransition>();
  private stopping=false;
  private instruments?:EpisodeInstruments;
  private viewRequest:{entry:SentCommand;resolve:(event:EpisodeRequestedView|null)=>void}|null=null;
  private viewEvent:EpisodeRequestedView|null=null;
  finished=false;
  failed:string|null=null;
  private readonly fluidSlabs=new NativeFluidSlabs();
  private fieldsView:Record<string,unknown>={};
  private fieldsRevisions:Record<string,number>={};
  private readonly jsonFields=new EpisodeViewFields();
  private readonly slotGeometry:EpisodeSlotGeometry['slots']={};
  private readonly geometryDirty=new Map<string,number>();
  private readonly geometryIntent=new Map<string,string>();
  private geometryRefresh=false;
  private geometryRetryAt=0;
  private wallWidth?:number;
  private wall?:EpisodeMaterialWall;
  private wallSubSamples=4;
  private wallDigest:{revision:number;digest:string}|null=null;
  private displaySerial=0;
  private pendingField:StreamFrame|null=null;
  private earlyUnits:StreamFrame[]=[];
  private installingUnits=new Map<number,number>();
  private wallRefusals=0;
  private get poseLane(){return this.orderedUnits&&this.log.started?.poseLaneVersion===1;}
  get orderedUnits(){return this.log.started?.engine==='native'&&!!this.log.started.unitWindow;}
  private pendingFieldAt=0;
  private drawnHands='';
  private scheduled:ReturnType<typeof setTimeout>|null=null;
  private readonly offs:Array<()=>void>=[];
  private readonly api:EpisodeApi;
  private readonly base:SurgicalView;
  private readonly onView:(view:SurgicalView,pose:AcceptedPose|null,motionOnly:boolean)=>void;
  private readonly onPose:(pose:AcceptedPose)=>void;
  private readonly onGoal:(event:EpisodeGoalEvent)=>void;
  private readonly onStroke?:(slot:EpisodeSlot,answer:EpisodeStrokeAnswer)=>void;
  private readonly onRotaryInjury?:(event:RotaryInjury)=>void;
  private readonly onOverload?:(event:OverloadEvent)=>void;
  private readonly onControl?:(event:EpisodeControlEvent)=>void;
  private readonly onEffects?:(effects:readonly EpisodeInputEffect[],receivedAt:number)=>void;
  /** The newest engine effect rows by mailbox sequence (a refusal's reason lives here). Bounded. */
  private readonly effectsBySeq=new Map<number,EpisodeInputEffect>();
  private readonly measure:boolean;
  /** The engine's own pause state: set by its `paused` event, cleared by `resumed` (never by a local request). */
  paused=false;
  /** A discarded run applies nothing to the display: its remaining FIELD frames are only acknowledged until it ends. */
  discarded=false;
  private readonly sandbox:boolean;
  constructor(options:{api:EpisodeApi;base:SurgicalView;sandbox?:boolean;onView:(view:SurgicalView,pose:AcceptedPose|null,motionOnly:boolean)=>void;onPose:(pose:AcceptedPose)=>void;
    onGoal:(event:EpisodeGoalEvent)=>void;/** Either hand posted a goal: the field may change from here. */ onHandGoal?:()=>void;onStroke?:(slot:EpisodeSlot,answer:EpisodeStrokeAnswer)=>void;onControl?:(event:EpisodeControlEvent)=>void;onRotaryInjury?:(event:RotaryInjury)=>void;onOverload?:(event:OverloadEvent)=>void;onEffects?:(effects:readonly EpisodeInputEffect[],receivedAt:number)=>void;id?:string;measure?:boolean}){
    this.api=options.api;this.base=options.base;this.onView=options.onView;this.onPose=options.onPose;this.onGoal=options.onGoal;this.onStroke=options.onStroke;this.onControl=options.onControl;this.onRotaryInjury=options.onRotaryInjury;this.onOverload=options.onOverload;this.onEffects=options.onEffects;
    this.id=options.id??'surgical-'+crypto.randomUUID();
    this.sandbox=options.sandbox===true;
    this.measure=options.measure??true;
    this.sender=new EpisodeGoalSender((command,entry)=>{const posted=this.post(command,entry);if(posted&&command.command==='setGoal')options.onHandGoal?.();return posted;});
    this.meter=new EpisodeResponseMeter(this.sender,this.base.slots,this.id,this.base.removed.length);
    this.log={episodeId:this.id,startedAt:performance.now(),sent:this.sender.sent,refused:0,poses:[],fields:[],goals:[],rates:[],get fieldDisplay(){return fieldDisplayHistory();}};
  }
  /** Run until stopped; resolves with the bridge's summary (null on a transport failure). */
  async run(caseHash:string,expectedStateId:string,expectedEpisodeId:string,realTime=true):Promise<EpisodeSummary|null>{
    this.offs.push(this.api.onEvent(event=>{if(event.id===this.id&&event.event==='live'&&event.live)this.event(event.live);}));
    this.offs.push(this.api.onStream(frame=>{
      if(frame.loopId!==this.id)return;
      const entered=tracingPage()?performance.now():undefined;
      try{this.frame(frame);}catch(cause){this.protocolError(cause);}
      finally{
        if(entered!==undefined)measureEpisodeField('page-handler',entered,{episodeId:this.id,revision:frame.seq,family:frame.kind});
      }
    }));
    try{
      const summary=await this.api.surgicalEpisode({requestId:this.id,caseHash,expectedStateId,expectedEpisodeId,practiceHistory:'selected',realTime,stateStream:true,
        ...(this.sandbox?{sandbox:true as const,
          ...(realTime&&typeof window!=='undefined'&&window.resectionApi?.sandboxPoseLane&&!useReference('episode-ordered-unit')
            ?{poseLaneVersion:1 as const}:{}),
          ...(!useReference('episode-page-wall')?{cavityWall:true as const}:{})}:{})});
      this.log.summary=summary;
      if(summary?.status!=='failed'&&this.log.started)this.flush();
      return summary;
    }catch(cause){this.failed=String(cause);this.log.failure=this.failed;return null;}
    finally{
      this.finished=true;
      if(this.scheduled!==null)clearTimeout(this.scheduled);
      this.scheduled=null;
      for(const resolve of this.waiting.values())resolve(null);
      this.waiting.clear();
      for(const transition of this.safety.values())transition.settle(false);
      this.safety.clear();
      this.viewRequest?.resolve(null);
      this.viewRequest=null;
      this.offs.splice(0).forEach(off=>off());
      this.pendingField=null;
      this.installingUnits.clear();this.earlyUnits=[];
      this.consumer.release();
      this.fieldsView={};
      this.wall=undefined;
    }
  }
  /** Per display frame: the goal each hand's input asks for now (EpisodeGoalSender.frame). */
  goals(desired:Partial<Record<EpisodeSlot,EpisodeGoal|null>>,inputAt?:number){return this.finished?[]:this.sender.frame(desired,inputAt);}
  once(goal:EpisodeGoal,inputAt?:number){return this.finished?null:this.sender.once(goal,inputAt);}
  finishGoal(slot:EpisodeSlot,goal:EpisodeGoal|null,resolve:(event:EpisodeGoalEvent|null)=>void,inputAt?:number){
    const [posted]=this.goals({[slot]:goal},inputAt);
    const entry=goal&&(posted??this.sender.matching(slot,goal));
    if(!entry){resolve(null);return;}
    this.onGoalEnd(entry,event=>{this.sender.retire(entry);resolve(event);});
  }
  async waitForSafety(slot:EpisodeSlot){
    let transition=this.safety.get(slot);
    while(transition){
      if(!await transition.done)return false;
      transition=this.safety.get(slot);
    }
    return true;
  }
  requestView(fields?:string[]):Promise<EpisodeRequestedView|null>{
    if(this.finished)return Promise.resolve(null);
    this.viewRequest?.resolve(null);
    const entry=this.sender.send({command:'requestView',...(fields?{fields:[...fields]}:{})});
    if(!entry)return Promise.resolve(null);
    return new Promise(resolve=>{this.viewRequest={entry,resolve};});
  }
  private resolveView(){
    const request=this.viewRequest;
    if(!request||(!request.entry.refused&&(!this.viewEvent||request.entry.seq!==this.viewEvent.inputSeq)))return;
    this.viewRequest=null;
    request.resolve(request.entry.refused?null:this.viewEvent);
  }
  /** The engine's effect row of a mailbox command, if it has arrived. */
  effectOf(seq:number|null){return seq===null?undefined:this.effectsBySeq.get(seq);}
  /** The hand's stroke has reached the end the engine chose. */
  strokeDone(slot:EpisodeSlot){
    const sent=this.sender.lastGoal(slot);
    return !!sent?.goal?.stroke&&sent.seq!==null&&this.outcomeBySequence.get(sent.seq)?.status==='done';
  }
  get pendingSlotGeometry(){return [...this.geometryDirty.keys()];}
  private needSlotGeometry(name:string,revision:number,exchange=false){
    if(exchange){delete this.slotGeometry[name];this.geometryIntent.delete(name);}
    this.geometryDirty.set(name,Math.max(revision,this.geometryDirty.get(name)??0));
    this.geometryRetryAt=0;
    this.schedule();
    this.refreshSlotGeometry();
  }
  private refreshGeometryOnInput(name:string,goal:EpisodeGoal,revision:number){
    const current=this.slotGeometry[name]?.slot??this.base.slots[name];
    const changes=geometryParameters.flatMap(key=>{
      const value=goal.parameters?.[key];
      return value!==undefined&&value!==current?.parameters?.[key]?[[key,value]]:[];
    });
    if(!changes.length)return;
    const intent=JSON.stringify(changes);
    if(this.geometryIntent.get(name)===intent)return;
    this.geometryIntent.set(name,intent);
    this.needSlotGeometry(name,revision);
  }
  private refreshSlotGeometry(){
    if(this.finished||this.stopping||this.geometryRefresh||!this.geometryDirty.size||performance.now()<this.geometryRetryAt)return;
    this.geometryRefresh=true;
    const atRequest=new Map(this.geometryDirty);
    void this.requestView(['slots']).then(event=>{
      const descriptors=event?.view?.slots as SurgicalView['slots']|undefined;
      if(!event||!descriptors||this.finished)return;
      for(const [name,needed] of this.geometryDirty){
        const slot=descriptors[name];
        const expected=this.poses.newest?.slots[name]?.instrument;
        if(event.revision>=needed&&slot?.instrument===expected&&slot?.parameters&&Array.isArray(slot.position)&&Array.isArray(slot.quaternion)){
          this.slotGeometry[name]={slot,revision:event.revision};
          this.geometryDirty.delete(name);
          this.schedule();
        }
      }
    }).finally(()=>{
      this.geometryRefresh=false;
      const superseded=[...this.geometryDirty].some(([name,revision])=>revision>(atRequest.get(name)??-1));
      this.geometryRetryAt=superseded?0:performance.now()+350;
      if(superseded)this.refreshSlotGeometry();
    });
  }
  onGoalEnd(entry:SentCommand,resolve:(event:EpisodeGoalEvent|null)=>void){
    this.waiting.set(entry,resolve);
    this.resolveGoal(entry);
  }
  private resolveGoal(entry:SentCommand){
    const resolve=this.waiting.get(entry);
    if(!resolve)return;
    const event=entry.seq===null?null:this.outcomeBySequence.get(entry.seq);
    if(event||entry.refused||this.finished){this.waiting.delete(entry);resolve(event??null);}
  }
  /** Ask the engine to pause: it cancels every goal, deactivates every transiently active tool, commits, and answers
   * with a `paused` event. The display follows that event, never this request. */
  pause(){
    if(this.finished||this.stopping)return null;
    this.dropQueued();
    return this.sender.send({command:'pauseEpisode'});
  }
  /** What waits behind a hand's in-flight safety transition is not sent once the engine has paused: queued motion and a queued
   * activation are discarded (a queued deactivate or release stays, it only makes the hand safer). */
  private dropQueued(){
    for(const transition of this.safety.values()){
      this.discard(transition.after);
      transition.after=undefined;
      for(const [kind,queued] of transition.transitions)if(kind==='activate'){this.discard(queued);transition.transitions.delete(kind);}
    }
  }
  resume(){
    if(this.finished||this.stopping)return null;
    return this.sender.send({command:'resumeEpisode'});
  }
  /** Stop showing this run (a reset or an ended session is installing another state): its frames are acknowledged and dropped. */
  detach(){
    this.discarded=true;
    // A scheduled flush exits early once discarded. Release the delivery it would have consumed.
    if(this.pendingField)this.fieldConsumed(this.pendingField);
    this.pendingField=null;
    this.fieldsView={};
  }
  private protocolError(cause:unknown){
    this.failed=String(cause);
    this.log.failure=this.failed;
    this.stop('Episode stream failed.');
  }
  stop(reason='Leave.'){
    if(this.finished||this.stopping)return;
    this.stopping=!!this.sender.send({command:'stopEpisode',reason});
  }
  private post(command:EpisodeCommand,entry:SentCommand){
    if(this.finished||this.stopping)return false;
    if(!this.measure&&this.sender.sent.length>=256)this.sender.sent.splice(0,128);
    const slot=entry.slot,kind=entry.goal?.kind;
    const guarded=kind==='activate'||isSafetyTransition(kind);
    const transition=slot&&this.safety.get(slot);
    if(slot&&transition&&!transition.failed){
      const queued={command,entry};
      if(kind&&guarded){
        this.discard(transition.after,'superseded');
        transition.after=undefined;
        this.discard(transition.transitions.get(kind),'superseded');
        transition.transitions.set(kind,queued);
      }else{
        this.discard(transition.after,'superseded');
        transition.after=queued;
      }
    }else if(slot&&guarded){
      this.startTransition(slot,{command,entry},new Map());
    }else if(transition){
      // The hand's safety step failed: nothing more of it goes to the engine, and each thing asked is recorded as refused here.
      entry.transport='safety-blocked';
      entry.refusalReason='SAFETY_TRANSITION_FAILED';
      this.sender.refused(entry);
      this.log.refused++;
      queueMicrotask(()=>this.resolveGoal(entry));
    }else this.dispatch(command,entry);
    return true;
  }
  private startTransition(slot:EpisodeSlot,input:QueuedInput,transitions:Map<string,QueuedInput>,after?:QueuedInput){
    let settle!:(ok:boolean)=>void;
    const done=new Promise<boolean>(resolve=>{settle=resolve;});
    this.safety.set(slot,{entry:input.entry,done,settle,failed:false,transitions,after});
    this.dispatch(input.command,input.entry);
  }
  private discard(input:QueuedInput|undefined,disposition:'superseded'|'cancelled'='cancelled'){
    if(!input)return;
    input.entry.disposition=disposition;
    input.entry.transport='queue-cancelled';
    this.sender.refused(input.entry);
    this.resolveGoal(input.entry);
  }
  private advanceTransition(slot:EpisodeSlot){
    const t=this.safety.get(slot);
    if(!t||t.failed||this.stopping)return;
    const {entry}=t,goal=entry.goal!.kind;
    const event=entry.seq===null?null:this.outcomeBySequence.get(entry.seq);
    const pose=this.poses.newest,hand=pose?.slots[slot];
    if(entry.refused||(event&&(event.status!=='done'||event.outcomeClass!=='accepted'))){
      t.failed=true;
      this.discard(t.after);
      for(const later of t.transitions.values())this.discard(later);
      t.after=undefined;
      t.transitions.clear();
      t.settle(false);
      if(!event)this.onGoal({slot,goal,revision:pose?.quantum??0,status:'refused',outcomeClass:null,
        setSeq:entry.seq,inputSeq:entry.seq,at:performance.now()});
      return;
    }
    if(!event||!pose||pose.quantum<event.revision||pose.inputSeq<(entry.seq??Infinity)||!hand||hand.active!==(goal==='activate')||
      ((goal==='release'||(goal==='deactivate'&&hand.instrument==='frazier_suction'))&&(hand.grip||hand.held)))return;
    this.safety.delete(slot);
    const next=t.transitions.entries().next().value;
    if(next){
      t.transitions.delete(next[0]);
      this.startTransition(slot,next[1],t.transitions,t.after);
    }else if(t.after)this.dispatch(t.after.command,t.after.entry);
    t.settle(true);
  }
  private dispatch(command:EpisodeCommand,entry:SentCommand){
    const {command:name,...payload}=command;
    entry.dispatchedAt=performance.now();
    const discardDisplay=name==='stopEpisode'&&this.discarded&&this.log.started?.engine==='native';
    // Preserve the gesture time across the renderer queue and any pending hand transition.
    const timed=this.log.started?.engine==='native'&&(name==='setGoal'||name==='cancelGoal');
    const input=timed?{inputEpochMs:performance.timeOrigin+entry.inputAt}:{};
    void this.api.episodeInput({episodeId:this.id,command:name,...payload,...input,...(discardDisplay?{discardDisplay:true}:{})}).then(receipt=>{
      const seq=sequence(receipt?.inputSeq);
      if(receipt?.episodeId===this.id&&receipt.accepted&&seq!==null){
        entry.transport='acknowledged';
        this.sender.numbered(entry,seq);
      }else{
        entry.transport='mailbox-refused';
        this.sender.refused(entry);
        this.log.refused++;
      }
    }).catch(cause=>{
      entry.transport='send-failed';
      entry.refusalReason=String(cause);
      this.sender.refused(entry);
      this.log.refused++;this.log.failure=String(cause);
    }).finally(()=>{
      this.resolveGoal(entry);
      if(entry.slot)this.advanceTransition(entry.slot);
      if(name==='requestView')this.resolveView();
      if(name==='stopEpisode'&&entry.refused){
        this.stopping=false;
        this.failed??='Episode stop was refused.';
        this.log.failure=this.failed;
      }
    });
  }
  private event(live:Record<string,unknown>){
    const kind=live.kind;
    if(kind==='started'){
      this.log.started=live;
      this.meter.hasInputEffects=live.inputEffects===true;
      this.meter.native=live.engine==='native';
      try{
        this.instruments=episodeInstruments(live,this.base.catalog??[]);
        const wall=episodeWall(live.materialBoundary);
        this.nativeFront=live.engine==='native'&&!!wall?.nativeCutFront;
        if(live.unitWindow!==undefined&&(!this.orderedUnits||![1,2,3].includes(Number(live.unitWindow))))
          throw Error('EPISODE_STREAM_BASE: invalid unit window');
        if(live.poseLaneVersion!==undefined&&!this.poseLane)
          throw Error('EPISODE_STREAM_BASE: invalid pose lane');
        // The native world's display constants (gravity) ride with the view, so the renderer can draw its families.
        if(live.engine==='native'&&live.nativeWorld&&typeof live.nativeWorld==='object')this.fieldsView.nativeWorldV1=live.nativeWorld;
        if(wall)this.wallSubSamples=wall.subSamplesPerAxis;
        if(wall){this.wallWidth=wall.wallRowWords;this.wall=new EpisodeMaterialWall(live.engine==='native' && wall.wallLayout==='material-mask-v1'
          ? {...wall,nativeBaselineRemoved:this.base.removed,nativeStartEdits:!!live.startEditsV1||!!live.startEdits} : wall);}
        for(const frame of this.earlyUnits.splice(0))this.frame(frame);
      }
      catch(cause){this.protocolError(cause);return;}
      if(!this.orderedUnits||this.pendingField)this.schedule();
    }
    else if(kind==='inputEffects'&&(this.measure||this.onEffects)){
      try{
        const effects=decodeEpisodeInputEffects(live);
        if(this.measure)for(const effect of effects)this.meter.effect(effect);
        for(const effect of effects){
          this.effectsBySeq.set(effect.inputSeq,effect);
          if(this.effectsBySeq.size>64)this.effectsBySeq.delete(this.effectsBySeq.keys().next().value!);
        }
        this.onEffects?.(effects,performance.now());
      }
      catch(cause){this.protocolError(cause);}
    }
    else if(kind==='inputTiming'&&this.measure){
      const seq=sequence(live.inputSeq);
      if(seq!==null&&typeof live.revision==='number'&&typeof live.mailboxEpochMs==='number'&&
        typeof live.tickStartEpochMs==='number'&&typeof live.tickEndEpochMs==='number')
        this.meter.input(seq,{revision:live.revision,mailboxEpochMs:live.mailboxEpochMs,tickStartEpochMs:live.tickStartEpochMs,
          tickEndEpochMs:live.tickEndEpochMs,owedTicks:typeof live.owedTicks==='number'?live.owedTicks:null});
    }
    else if(kind==='rate'){if(this.measure)this.log.rates.push({...live,at:performance.now()});}
    else if(kind==='rotaryInjury'){
      if((live.slot==='left'||live.slot==='right')&&typeof live.instrument==='string'&&
        (live.surface==='burr'||live.surface==='flute')&&typeof live.revision==='number'&&Number.isSafeInteger(live.revision)&&live.revision>0)
        this.onRotaryInjury?.({slot:live.slot,instrument:live.instrument,surface:live.surface,revision:live.revision});
    }
    else if(kind==='overload'){
      if((live.slot==='left'||live.slot==='right')&&typeof live.instrument==='string'&&typeof live.body==='string'&&
        typeof live.count==='number'&&Number.isSafeInteger(live.count)&&live.count>0&&typeof live.revision==='number')
        this.onOverload?.({slot:live.slot,instrument:live.instrument,body:live.body,count:live.count,revision:live.revision});
    }
    else if(kind==='paused'||kind==='resumed'){
      const event:EpisodeControlEvent={kind,revision:Number(live.revision),inputSeq:sequence(live.inputSeq),
        simulatedS:typeof live.simSeconds==='number'?live.simSeconds:null,
        deactivated:Array.isArray(live.deactivated)?live.deactivated.filter((slot):slot is string=>typeof slot==='string'):[]};
      this.paused=kind==='paused';
      // The engine cancelled every goal on pause: none is still held, so the same goal asked again is sent again.
      if(this.paused)this.sender.clearHeld();
      this.onControl?.(event);
    }
    else if(kind==='failed')this.failed=String(live.message??live.code??'Episode failed');
    else if(kind==='wallDigest'){
      if(typeof live.revision==='number'&&Number.isSafeInteger(live.revision)&&
        typeof live.bandDigest==='string'&&/^sha256:[0-9a-f]{64}$/.test(live.bandDigest)){
        this.wallDigest={revision:live.revision,digest:live.bandDigest};
        this.schedule();
      }
    }else if(kind==='viewField'){
      if(this.log.started?.coherentCortex===true&&live.name==='cutBoundaryTransportV1')return;
      const started=performance.now();
      try{if(this.jsonFields.take(live))this.schedule();}
      catch(cause){this.protocolError(cause);}
      finally{
        measureEpisodeField('ordered-json-field',started,{episodeId:this.id,revision:Number(live.revision),family:String(live.name)});
      }
    }else if(kind==='view'){
      const inputSeq=sequence(live.inputSeq),revision=live.revision,view=live.view as EpisodeRequestedView['view'],error=live.error as EpisodeRequestedView['error'];
      if(inputSeq===null||typeof revision!=='number'||!Number.isSafeInteger(revision)||revision<0||
        (!error&&view?.stateId!==`episode:${this.id}:${revision}`))return;
      if(this.viewEvent&&inputSeq<this.viewEvent.inputSeq)return;
      this.viewEvent={inputSeq,revision,...(error?{error}:{view})};
      this.resolveView();
    }else if(kind==='stroke'){
      if(live.slot==='left'||live.slot==='right'){
        const answer=live.answer as EpisodeStrokeAnswer,sent=this.sender.lastGoal(live.slot);
        // The sent goal gets the end the engine chose (its receipt may still be on the way), so the response meter knows where the tool was sent.
        if(answer.status==='stroke'&&sent?.goal?.stroke&&(sent.seq===null||sent.seq===live.inputSeq))sent.goal={...sent.goal,pose:{position:answer.end,quaternion:answer.quaternion}};
        this.onStroke?.(live.slot,answer);
      }
    }else if(kind==='goal'){
      const event:EpisodeGoalEvent={revision:Number(live.revision),slot:String(live.slot),goal:String(live.goal),status:String(live.status),
        outcomeClass:typeof live.outcomeClass==='string'?live.outcomeClass:null,inputSeq:sequence(live.inputSeq),setSeq:sequence(live.setSeq),at:performance.now(),
        ...(typeof live.reason==='string'?{reason:live.reason}:{})};
      if(event.setSeq!==null){
        this.outcomeBySequence.set(event.setSeq,event);
        if(!this.measure&&this.outcomeBySequence.size>256){
          const oldest=this.outcomeBySequence.keys().next().value!;
          this.outcomeBySequence.delete(oldest);
        }
        for(const entry of this.waiting.keys())this.resolveGoal(entry);
      }
      if(this.measure){
        this.meter.goal({...event,reason:typeof live.reason==='string'?live.reason:null,
          reasonCode:typeof live.reasonCode==='string'?live.reasonCode:null});
        this.log.goals.push(event);
      }
      this.onGoal(event);
      const posted=this.sender.sent.find(entry=>entry.seq!==null&&entry.seq===event.setSeq);
      const sent=posted?.goal;
      if(posted&&sent?.kind==='letGo'&&event.status==='refused')this.sender.retire(posted);
      if(sent&&['accepted','partial','done'].includes(event.status)){
        if(event.goal==='exchange')this.needSlotGeometry(event.slot,event.revision,true);
        else this.refreshGeometryOnInput(event.slot,sent,event.revision);
      }
      if(event.slot==='left'||event.slot==='right')this.advanceTransition(event.slot);
    }
  }
  private frame(frame:StreamFrame,receivedAt?:number){
    if(this.finished&&frame.kind!=='field')return;
    if(this.discarded){if(frame.kind==='field')this.fieldConsumed(frame);return;}
    const at=receivedAt??performance.now();
    // stdout and fd 3 can deliver started and the first frames in either order.
    if(!this.log.started&&(frame.kind==='unit'||frame.kind==='pose'&&poseGeneration(frame))){
      const limit=frame.kind==='unit'?3:64;
      if(this.earlyUnits.filter(e=>e.kind===frame.kind).length>=limit)
        throw Error('EPISODE_STREAM_BASE: too many early '+frame.kind+'s');
      this.earlyUnits.push(frame);return;
    }
    if(frame.kind==='unit'){
      if(!this.orderedUnits||this.installingUnits.size>=Number(this.log.started?.unitWindow))
        throw Error('EPISODE_STREAM_BASE: unexpected unit');
      const {pose,field}=decodeEpisodeUnit(frame);
      if(this.measure)this.meter.publication('field',frame.seq,{publishedEpochMs:frame.publishedEpochMs,
        mainReceivedEpochMs:frame.mainReceivedEpochMs,rendererAt:at});
      this.flush({pose,field,at});
      return;
    }
    if(frame.kind==='pose'&&this.orderedUnits){
      if(this.poseLane){
        const newest=this.poses.newest,generation=poseGeneration(frame);
        if(!generation||generation<(newest?.poseGeneration??0)||frame.seq!==frame.quantum||
          frame.seq<(newest?.quantum??0)||(receivedAt===undefined&&frame.seq!==(newest?.quantum??0)+1))
          throw Error('EPISODE_STREAM_BASE: invalid native pose order');
        // The ordinary UNIT retains the exact hands and cumulative field
        // for recovery. Never count a second receipt of the same pose.
        if(receivedAt!==undefined&&newest?.quantum===frame.seq)return;
      }else if(receivedAt===undefined)throw Error('EPISODE_STREAM_BASE: separate pose in unit stream');
    }
    if(this.measure&&frame.kind!=='end')
      this.meter.publication(frame.kind,frame.seq,{publishedEpochMs:frame.publishedEpochMs,
        mainReceivedEpochMs:frame.mainReceivedEpochMs,rendererAt:at});
    if(frame.kind==='pose'){
      const previous=this.poses.newest;
      const pose=this.poses.take(frame,at);
      if(!pose)return;
      if(this.poseLane&&(!pose.geometryRevision||pose.geometryRevision>pose.quantum||
        pose.geometryRevision<(previous?.geometryRevision??0)||
        previous&&pose.poseGeneration!==previous.poseGeneration&&pose.geometryRevision<=previous.quantum))
        throw Error('EPISODE_STREAM_BASE: invalid pose geometry');
      if(this.measure){
        this.log.poses.push({revision:pose.quantum,inputSeq:pose.inputSeq,at,simulatedS:pose.simulatedS,behind:!!(pose.flags&4)});
        this.meter.pose(pose,at);
      }
      for(const [name,slot] of Object.entries(pose.slots)){
        if(!slot.instrument){
          // A released assembly is drawn from FIELD 16. An empty hand has no descriptor to fetch.
          delete this.slotGeometry[name];this.geometryDirty.delete(name);this.geometryIntent.delete(name);
          continue;
        }
        if(slot.instrument!==(previous?.slots[name]?.instrument??this.base.slots[name]?.instrument))this.needSlotGeometry(name,pose.quantum,true);
        if((name==='left'||name==='right')&&slot.outcomeClass&&!slot.outcomeClass.startsWith('refused')){
          const sent=this.sender.lastGoal(name);
          if(sent?.goal&&sent.seq!==null&&sent.seq<=pose.inputSeq)this.refreshGeometryOnInput(name,sent.goal,pose.quantum);
        }
      }
      this.refreshSlotGeometry();
      this.onPose(pose);
      this.advanceTransition('left');this.advanceTransition('right');
      // A hand whose instrument, activation or insertion changed needs a new view (the pose packet keeps them).
      const hands=JSON.stringify(Object.entries(pose.slots).map(([n,s])=>[n,s.instrument,s.active,s.inserted,s.grip,s.held,!!s.placed]));
      if(hands!==this.drawnHands){this.drawnHands=hands;if(receivedAt===undefined)this.schedule();}
      return;
    }
    if(frame.kind==='field'){
      // Only the newest waiting FIELD message is applied (to the base it names); older ones are dropped.
      const skipped=this.pendingField;this.pendingField=frame;this.pendingFieldAt=at;
      if(skipped&&this.measure)this.log.fields.push({revision:skipped.seq,base:-1,at:performance.now(),applyMs:0,changed:[],skipped:1});
      if(skipped)this.fieldConsumed(skipped);
      this.schedule();
    }
  }
  /** Apply what arrived once per task (frames arriving together are coalesced). */
  private schedule(){
    if(this.scheduled!==null)return;
    this.scheduled=setTimeout(()=>{
      this.scheduled=null;
      if(this.failed&&!this.pendingField)return;
      try{this.flush();}
      catch(cause){this.protocolError(cause);}
    },0);
  }
  // Native signed cuts acknowledge a validated base on consumption. The view
  // remains pinned until its own geometry is ready, independently of newer bases.
  nativeFront=false;
  private admitted:SurgicalView|null=null;
  admitDisplay(view:SurgicalView){
    if(!this.nativeFront||this.finished||this.discarded||view.episodeDisplay?.episodeId!==this.id)return;
    this.admitted=view;
  }
  private pendingDisplayAck:number|null=null;
  awaitingDisplay(view:SurgicalView|null|undefined){
    const display=view?.episodeDisplay;
    return display?.episodeId===this.id&&(this.nativeFront?this.admitted===view:display.revision===this.pendingDisplayAck);
  }
  displayReady(view:SurgicalView){
    if(!this.awaitingDisplay(view)||this.finished||this.discarded)return;
    if(this.nativeFront)this.admitted=null;
    if(this.pendingDisplayAck!==view.episodeDisplay!.revision)return;
    this.pendingDisplayAck=null;
    this.sender.ack(view.episodeDisplay!.revision);
  }
  /** Native episodes: the liquid and wound records the renderer already draws, derived from the native rows (unit D2,
   * viewer/nativeWorld.ts), whenever the liquid, its species, the wounds or the wall changed. */
  private deriveNativeRecords(sampled:ReadonlySet<number>,revision:number){
    if(![FIELD_FLUID,FIELD_FLUID_SPECIES,FIELD_WOUNDS,FIELD_MATERIAL_WALL].some(field=>sampled.has(field)))return;
    const scene=this.base.scene as SurgicalView['scene']|undefined,world=this.fieldsView.nativeWorldV1 as {gravityRasUnit?:number[]|null}|undefined;
    if(!scene?.shape||!scene.affine)return;
    const wounds=nativeWounds(this.fieldsView.woundsV1 as NativeRows|undefined);
    const inverse=invertAffine(scene.affine);
    const inflow=wounds.filter(w=>!w.sealed&&w.flowMm3PerS>0).map(w=>cellAt(w.position,scene.shape,inverse)).filter(c=>c>=0);
    const wall=this.consumer.buffers.get(FIELD_MATERIAL_WALL);
    const fluid=(this.fieldsView.fluid??this.base.fluid) as Record<string,number>|undefined;
    const build=this.orderedUnits&&typeof Worker!=='undefined'?prepareLiquid:nativeFluidBodies;
    const record=build({shape:scene.shape,affine:scene.affine,gravityRasUnit:world?.gravityRasUnit??null,fluid,
      species:this.fieldsView.fluidSpeciesV1 as NativeRows|undefined,inflowCells:inflow,subSamplesPerAxis:this.wallSubSamples,
      wall:wall&&wall.keys&&wall.data instanceof Uint32Array?{keys:wall.keys,data:wall.data,width:wall.width,rows:wall.rows}:undefined},this.fluidSlabs);
    this.fieldsView.fluidBodiesV2=record??undefined;
    this.fieldsRevisions.fluidBodiesV2=revision;
    // The start view's own bleeding record (Python engine) does not describe this world: the native wounds are drawn
    // as wall films and blood inflow, not by the scenario emitters (a glyph, not the engine's liquid).
    if(!('vesselBleedingV1' in this.fieldsView)){this.fieldsView.vesselBleedingV1=undefined;this.fieldsRevisions.vesselBleedingV1=revision;}
  }
  private fieldConsumed(frame:StreamFrame){
    void this.api.episodeFieldConsumed?.({episodeId:this.id,revision:frame.seq}).catch(cause=>this.protocolError(cause));
  }
  /** The exact view is installed. On the direct path its draw has also been submitted. */
  unitInstalled(view:SurgicalView){
    const display=view.episodeDisplay;
    if(!this.orderedUnits||this.finished||this.discarded||display?.episodeId!==this.id)return false;
    const revision=display.revision,at=this.installingUnits.get(revision);
    if(at===undefined||this.installingUnits.keys().next().value!==revision)return false;
    this.installingUnits.delete(revision);
    measureEpisodeField('unit-install',at,{episodeId:this.id,revision});
    // Ask at the first refusal, then once in 40 units (1 s) while none can be used.
    const wall=materialBoundaryOf(view),engine=wall&&engineWalls.get(wall);
    this.sender.ack(revision,engine?.refused&&this.wallRefusals++%40===0?engine.refused:undefined);
    if(engine&&!engine.refused)this.wallRefusals=0;
    return true;
  }
  private flush(unit?:{pose:StreamFrame;field:StreamFrame;at:number}){
    // stdout and fd 3 are independent. A FIELD record may reach IPC before the metadata in started.
    if(!this.log.started||this.discarded)return;
    const flushStarted=performance.now();
    const frame=unit?.field??this.pendingField;
    if(!unit)this.pendingField=null;
    else this.pendingFieldAt=unit.at;
    // Geometry refreshes and the wall digest ride the next complete unit.
    if(this.orderedUnits&&!frame)return;
    let acknowledgement:number|undefined,cut=false,motionOnly=false,cavityWall:ArrayBuffer|undefined;
    if(frame){
      try{
      const started=performance.now(),message=decodeEpisodeField(frame,this.wallWidth);
      if(this.orderedUnits&&(message.base!==this.consumer.revision||message.revision<=message.base||message.final===!!unit))
        throw Error('EPISODE_STREAM_BASE: missing or out-of-order unit');
      const first=this.consumer.revision===0;
      const previousCortex=this.consumer.cortex;
      const orderedNative=this.orderedUnits&&this.nativeFront;
      const taken=this.consumer.take(message,orderedNative);
      if(taken){
        if(!useReference('episode-page-wall'))cavityWall=message.cavityWall;
        const sampled=new Set(taken.changed),sparsePial=this.log.started.pialRows==='sparse-packet';
        const cortex=this.consumer.cortex;
        const newCortex=cortex!==undefined&&cortex.revision!==previousCortex?.revision;
        let corticalJsonChanged=false;
        if(first){
          sampled.add(FIELD_FLUID);
        }
        if(newCortex&&previousCortex===undefined||first&&this.log.started.coherentCortex!==true){
          for(const field of [FIELD_REMOVED,FIELD_DEFORMATION])sampled.add(field);
          if(this.log.started.movedPublished===true)sampled.add(FIELD_MOVED);
          if(sparsePial&&this.base.sourcePialBoundaryV1)sampled.add(FIELD_PIAL_POSITIONS);
        }
        if(newCortex){
          for(const name of corticalJsonFields){
            const value=cortex.fields[name]??undefined;
            this.fieldsView[name]=name==='sourceVacancyV1'&&value?{...value,stateId:`episode:${this.id}:${cortex.revision}`}:value;
            if(!previousCortex||value!==(previousCortex.fields[name]??undefined)){
              this.fieldsRevisions[name]=cortex.revision;
              corticalJsonChanged=true;
            }
          }
        }
        const overlay=episodeViewFields(this.consumer.buffers,[...sampled],
          this.base.sourcePialBoundaryV1 as Record<string,unknown>|undefined,sparsePial,
          message.records.find(record=>record.field===FIELD_PIAL_POSITIONS)??null,
          orderedNative?this.fieldsView.deformation as SurgicalView['deformation']:undefined);
        for(const field of sampled){
          const name=episodeBinaryViewFields[field];
          if(name&&(name in overlay||field===FIELD_MATERIAL_WALL))
            this.fieldsRevisions[name]=this.consumer.buffers.get(field)?.revision??taken.revision;
        }
        Object.assign(this.fieldsRevisions,message.fieldRevisions);
        Object.assign(this.fieldsView,overlay);
        if(this.log.started.engine==='native'){
          const buffer=this.consumer.buffers.get(FIELD_DEFORMATION);
          if(overlay.deformation&&buffer?.keys)indexNativeDisplacements(overlay.deformation as object,buffer.keys,buffer.rows);
          const derivedAt=performance.now();
          this.deriveNativeRecords(sampled,taken.revision);
          measureEpisodeField('native-liquid-record',derivedAt,{episodeId:this.id,revision:taken.revision});
        }
        if(this.measure){
          this.log.fields.push({revision:taken.revision,base:message.base,at:started,applyMs:performance.now()-started,changed:taken.changed,skipped:0});
          this.meter.appliedField(taken.revision,performance.now(),this.consumer.buffers.get(FIELD_MATERIAL_WALL)?.revision);
          if(corticalJsonChanged||taken.changed.some(field=>geometryFields.has(field)))this.meter.field(taken.revision,this.pendingFieldAt);
        }
        motionOnly=!!unit&&!first&&!corticalJsonChanged&&taken.changed.every(field=>
          field===FIELD_PIAL_POSITIONS||field===FIELD_DEFORMATION||field===FIELD_RIGID_BODIES);
        cut=this.nativeFront&&(taken.changed.includes(FIELD_MATERIAL_WALL)||taken.changed.includes(FIELD_REMOVED));
        if(!this.finished&&!message.final)acknowledgement=taken.revision;
      }
      }finally{if(!unit)this.fieldConsumed(frame);}
    }
    if(unit){
      this.installingUnits.set(unit.pose.seq,unit.at);
      this.frame(unit.pose,unit.at);
    }
    // Revision zero is the launch view. It has no geometry to settle, and
    // pinning it would prevent the first actual sample from being installed.
    if(this.nativeFront&&!this.consumer.revision)return;
    const captured=this.consumer.buffers.get(FIELD_MATERIAL_WALL);
    if(captured&&this.wall){
      const started=performance.now();
      const revision=captured.revision;
      const digest=this.wallDigest?.revision===revision?this.wallDigest.digest:`episode:${this.id}:wall:${revision}`;
      const before=this.fieldsView.materialBoundaryV1 as {bandDigest:string}|undefined,wall=this.wall.view(captured,digest);
      this.fieldsView.materialBoundaryV1=wall;
      if(cavityWall)engineWalls.set(wall,{base:startsAnew(cavityWall)?null:before?.bandDigest,record:cavityWall});
      measureEpisodeField('wall-row-view',started,{episodeId:this.id,revision,family:FIELD_MATERIAL_WALL,rows:captured.rows});
    }else if('materialBoundaryV1' in this.fieldsView){
      this.fieldsView.materialBoundaryV1=undefined;
    }
    const pose=this.poses.newest;
    const started=performance.now();
    const view=episodeView(this.base,{...this.fieldsView,...this.jsonFields.fields},pose,this.id,this.consumer.revision,
      this.instruments,{...this.fieldsRevisions,...this.jsonFields.revisions},++this.displaySerial,
      {slots:this.slotGeometry,pending:this.pendingSlotGeometry},
      this.log.started.coherentCortex===true?this.consumer.cortex?.revision??0:undefined) as unknown as SurgicalView;
    // Limit signed topology work to the display's consumption rate. Older
    // native writers can still supersede a cut and expect a decoder ack.
    const waitForDisplay=this.log.started.engine==='native'&&(!cut||this.log.started.fenceCutFields===true);
    if(!unit&&acknowledgement!==undefined)this.pendingDisplayAck=waitForDisplay?acknowledgement:null;
    if(unit&&view.moved)indexNativeMoves(view.moved);
    if(unit&&tracingPage())measureEpisodeField('page-apply',unit.at,{episodeId:this.id,revision:unit.field.seq});
    this.onView(view,pose,motionOnly);
    if(!unit&&!waitForDisplay&&acknowledgement!==undefined)this.sender.ack(acknowledgement);
    measureEpisodeField('view-publication',started,{episodeId:this.id,revision:this.consumer.revision});
    if(frame)measureEpisodeField('field-flush',flushStarted,{episodeId:this.id,revision:frame.seq,bytes:frame.bytes.byteLength});
  }
}
