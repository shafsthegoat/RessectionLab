// The renderer side of the persistent episode (resectionlab.episode-stream.v1; src/resectionlab/surgical_live_loop.py
// EpisodeRunner, FieldPublisher, EpisodeConsumer; docs/rehearsal-performance.md "The episode through the bridge,
// headless"). The sidecar routing (`surgicalEpisode`, `episodeInput`) is the bridge's; this module holds what the
// desktop does with it, without the transport:
//
// - EpisodeFieldConsumer applies FIELD messages of field records to the buffers of the base each one names (the
//   acknowledged tick revision) and returns the revision to acknowledge; older messages are skipped. It is the
//   reference consumer's port (EpisodeConsumer.take), byte for byte.
// - EpisodeGoalSender turns per-hand input state into goals: once per display frame at most, a hand whose goal changed
//   gets `setGoal` (or `cancelGoal`), sent without waiting for any answer. The mailbox receipts supply the sequences.
// - EpisodePoseTrack holds the engine's poses per hand. The tool is drawn at the newest engine pose; optionally
//   interpolated between the two newest engine poses (labelled, one tick behind, never extrapolated). Nothing moves
//   without a tick. The pending goal (sent, not yet consumed or not yet reached) is reported apart, to be drawn as such.
// - EpisodeResponseMeter measures, per input, goal sent -> the GPU fence of the first frame whose drawn state includes a
//   tick that consumed it; display frame rate and physical tick rate apart; inputs never consumed; stale geometry
//   (frames drawn while a received FIELD message newer than the drawn geometry waited).
import {announceHandInput,endsInspectionCommand} from './viewer/inspectionExit.ts';
import {applyRecord, decodePose, parseRecord, FIELD_BODY_CELLS, FIELD_MATERIAL_WALL, FIELD_RIGID_BODIES, RECORD_FULL, RECORD_KEYED, RECORD_RANGES, STREAM_FIELD, type AcceptedPose, type AcceptedSlotPose, type FieldBuffer,
  type FieldRecord, type StreamFrame} from './surgical-state-stream.ts';
import {pointerReading,type PointerReading} from './pointer-reading.ts';
import type {SurgicalTool} from './surgical-types';
import {nativeBandEdits,type MaterialBoundaryRow,type MaterialBoundaryView} from './viewer/materialBoundarySurface.ts';
import {VectorRows,fluidRecord,vectorRows} from './viewer/nativeFieldRows.ts';
import {applyViewPatch} from './surgical-view-delta.ts';
import {measureEpisodeField} from './viewer/episodeFieldTiming.ts';

export const EPISODE_STREAM_SCHEMA='resectionlab.episode-stream.v1';
export type EpisodeSlot='left'|'right';
const HEADER_BYTES=32,FIELD_BYTES=64,SECTION_BYTES=16,REPLY_JSON=1,RECORD=32,CAVITY_WALL=33,FIELD_FINAL=2;
const fail=(why:string):never=>{throw Error('EPISODE_STREAM_INVALID: '+why);};
const pad8=(n:number)=>(8-n%8)%8;
const utf8=new TextDecoder('utf-8',{fatal:true});

// --- FIELD messages -------------------------------------------------------------------------------------------------
export interface EpisodeFieldMessage {revision:number;base:number;final:boolean;inputSeq:number;
  fieldRevisions:Record<string,number>;records:FieldRecord[];cortex?:CorticalSample;
  /** The cavity wall the engine built from these records (viewer/nativeWallRecord.ts), for an episode that asked for it. */
  cavityWall?:ArrayBuffer}

export const corticalJsonFields=['brainShiftV1','sourceVacancyV1','cutBoundaryTransportV1'] as const;
type CorticalSample={revision:number;fields:Partial<Record<typeof corticalJsonFields[number],Record<string,unknown>|null>>};

function decodeCorticalSample(value:unknown, revision:number):CorticalSample|undefined {
  if(value===undefined)return undefined;
  const sample=object(value),fields=object(sample?.fields),source=sample?.revision;
  if(typeof source!=='number'||!Number.isSafeInteger(source)||source<=0||source>revision||!fields||
    Object.entries(fields).some(([key,field])=>!corticalJsonFields.some(name=>name===key)||(field!==null&&!object(field))))
    return fail('cortical sample');
  return {revision:source,fields};
}

/** A FIELD frame of the episode stream: header seq = tick revision, base token = the acknowledged revision. */
export function decodeEpisodeField(frame:StreamFrame,wallWidth?:number):EpisodeFieldMessage {
  const b=frame.bytes,dv=new DataView(b.buffer,b.byteOffset,b.byteLength);
  if(b.byteLength<HEADER_BYTES||b[0]!==0x52||b[1]!==0x4c||b[2]!==0x53||b[3]!==0x31)fail('magic');
  if(dv.getUint16(4,true)!==STREAM_FIELD)fail('not a field frame');
  const headerBytes=dv.getUint16(6,true),size=dv.getUint32(8,true);
  if(headerBytes+size!==b.byteLength)fail('frame size');
  const inputSeq=Number(dv.getBigUint64(24,true));
  const p=b.subarray(headerBytes),v=new DataView(p.buffer,p.byteOffset,p.byteLength);
  if(p.byteLength<FIELD_BYTES)return fail('field header');
  const seq=v.getUint32(0,true),count=v.getUint32(4,true),flags=v.getUint32(8,true);
  const tokenBytes=v.getUint16(48,true),baseBytes=v.getUint16(50,true);
  let o=FIELD_BYTES;
  if(o+tokenBytes+baseBytes+pad8(tokenBytes+baseBytes)>p.length)return fail('revision tokens');
  const token=utf8.decode(p.subarray(o,o+tokenBytes)),baseText=utf8.decode(p.subarray(o+tokenBytes,o+tokenBytes+baseBytes));
  o+=tokenBytes+baseBytes+pad8(tokenBytes+baseBytes);
  const revision=Number(token),base=Number(baseText);
  if(!Number.isInteger(revision)||revision!==seq||revision!==frame.seq||!Number.isInteger(base)||base<0)fail('revision tokens');
  let json:{schema?:string;revision?:number;base?:number;fieldRevisions?:Record<string,number>;cortex?:unknown}|null=null;
  const records:FieldRecord[]=[];
  let cavityWall:ArrayBuffer|undefined;
  for(let i=0;i<count;i++){
    if(o+SECTION_BYTES>p.byteLength)fail('section header');
    const code=v.getUint16(o,true),n=v.getUint32(o+4,true),bytes=Number(v.getBigUint64(o+8,true));
    const body=p.subarray(o+SECTION_BYTES,o+SECTION_BYTES+bytes);
    if(body.byteLength!==bytes)fail('section size');
    o+=SECTION_BYTES+bytes;
    const started=performance.now();
    if(code===REPLY_JSON&&!json){
      json=JSON.parse(utf8.decode(body.subarray(0,n)));
      measureEpisodeField('binary-metadata-json',started,{episodeId:frame.loopId,revision,bytes:n});
    }
    else if(code===RECORD){
      const rec=parseRecord(body.subarray(0,n),wallWidth);
      measureEpisodeField('record-decode',started,{episodeId:frame.loopId,revision,family:rec.field,bytes:n});
      if(records.some(r=>r.field===rec.field))fail('repeated record');
      records.push(rec);
    }else if(code===CAVITY_WALL)cavityWall=body.slice(0,n).buffer as ArrayBuffer;
    else fail('section '+code);
  }
  if(o!==p.byteLength||!json||json.schema!==EPISODE_STREAM_SCHEMA||json.revision!==revision||json.base!==base)return fail('message body');
  const cortex=decodeCorticalSample(json.cortex,revision);
  return {revision,base,final:!!(flags&FIELD_FINAL),inputSeq,fieldRevisions:json.fieldRevisions??{},records,
    ...(cortex?{cortex}: {}),...(cavityWall?{cavityWall}:{})};
}

const cloneBuffer=(b:FieldBuffer):FieldBuffer=>({...b,data:b.data.slice(0,b.rows*b.width) as FieldBuffer['data'],
  keys:b.keys?b.keys.slice(0,b.rows):undefined});

const wallRecords=new WeakMap<FieldBuffer,FieldRecord>();
// Views of ordered masks own their decoded rows. Only the consumer borrows
// the typed storage, until its last named base has expired.
const orderedMasks=new WeakSet<FieldBuffer>();
// Only these detached columns can be shared with a long-lived native view.
// Unlike mask storage, they are never recycled.
const orderedFamilySnapshots=new WeakSet<FieldBuffer>();

/** The consumer of an episode's FIELD stream (EpisodeConsumer.take): the newest message is applied to the buffers of
 * the base it names; those of every acknowledged base a later message may name are kept (copy on write per field). */
export class EpisodeFieldConsumer {
  /** acknowledged (applied) revision -> {field -> buffer} as of it */
  private bases=new Map<number,{buffers:Map<number,FieldBuffer>;cortex?:CorticalSample}>([[0,{buffers:new Map()}]]);
  buffers=new Map<number,FieldBuffer>();
  cortex?:CorticalSample;
  revision=0;
  private lastBase=0;
  private baseUses=0;
  private spareWall?:Uint32Array;
  /** Apply one FIELD message; null when it is older than what is held (skipped). Returns the revision to
   * acknowledge (`episodeAck`) and the fields the message changed. Ordered native
   * callers transfer decoded records and use raw masks only during publication. */
  take(message:EpisodeFieldMessage,orderedNative=false):{revision:number;changed:number[];final:boolean}|null {
    if(message.revision<=this.revision)return null;
    if(orderedNative&&message.base!==this.revision)throw Error('EPISODE_STREAM_BASE: missing or out-of-order unit');
    const held=this.bases.get(message.base);
    if(!held)throw Error('EPISODE_STREAM_BASE: a record names a base this consumer never acknowledged');
    // FieldPublisher retains 64 named acknowledgements. Keep its base and the recent candidates. If sending
    // acknowledgements cannot advance the base across that window, stop instead of growing retained buffers.
    this.baseUses=message.base===this.lastBase?this.baseUses+1:1;
    this.lastBase=message.base;
    if(this.baseUses>64&&!message.final)throw Error('EPISODE_STREAM_BASE: the FIELD acknowledgement base did not advance');
    const buffers=new Map(held.buffers);
    for(const rec of message.records){
      const started=performance.now();
      const before=buffers.get(rec.field);
      const current=this.buffers.get(rec.field);
      const mask=orderedNative&&rec.field===FIELD_MATERIAL_WALL&&rec.width===35;
      const family=orderedNative&&(rec.field===FIELD_DEFORMATION||rec.field===FIELD_FLUID||nativeFamilyFields.some(([id])=>id===rec.field));
      let after:FieldBuffer|null;
      if(current?.revision===rec.revision)after=current;
      else if(family&&rec.op===RECORD_FULL){
        // parseRecord already detached these columns from the IPC packet.
        // KEYED merges allocate fresh columns, so the next update cannot
        // mutate an older base, including a full temperature or dose field.
        after={field:rec.field,revision:rec.revision,width:rec.width,rows:rec.rows,data:rec.data!,keys:rec.keys!};
      }else{
        const spare=mask&&rec.op===RECORD_KEYED?this.spareWall:undefined;
        after=applyRecord(before&&(rec.op===RECORD_RANGES?cloneBuffer(before):rec.op===RECORD_KEYED?{...before}:undefined),rec,spare);
        if(spare)this.spareWall=undefined;
        if(mask&&after)orderedMasks.add(after);
      }
      if(family&&after&&after!==current&&(rec.op===RECORD_FULL||rec.op===RECORD_KEYED)&&
        after.keys?.length===after.rows&&after.data.length===after.rows*after.width)orderedFamilySnapshots.add(after);
      if(after&&after!==current&&rec.field===FIELD_MATERIAL_WALL&&rec.op===RECORD_KEYED)wallRecords.set(after,rec);
      if(after)buffers.set(rec.field,after);else buffers.delete(rec.field);
      measureEpisodeField('record-merge',started,{revision:message.revision,family:rec.field,rows:after?.rows});
    }
    const bodies=buffers.get(FIELD_BODY_CELLS),poses=buffers.get(FIELD_RIGID_BODIES);
    if(bodies&&(bodies!==this.buffers.get(FIELD_BODY_CELLS)||poses!==this.buffers.get(FIELD_RIGID_BODIES))){
      // A free body's cells, the hole they left and its pose are one state. Without the pose none of it is taken.
      const posed=new Set(poses?.keys?.subarray(0,poses.rows));
      for(let i=0;i<bodies.rows;i++)if(!posed.has(bodies.data[3*i]))return fail(`free body ${bodies.data[3*i]} without a pose`);
    }
    const changed=[...new Set([...buffers.keys(),...this.buffers.keys()])].filter(field=>buffers.get(field)!==this.buffers.get(field));
    const cortex=message.cortex?{revision:message.cortex.revision,fields:{...held.cortex?.fields,...message.cortex.fields}}:held.cortex;
    if(this.cortex&&(!cortex||cortex.revision<this.cortex.revision)||
      cortex&&corticalJsonFields.some(name=>!Object.hasOwn(cortex.fields,name)))return fail('cortical sample base');
    this.cortex=cortex;
    this.buffers=buffers;this.revision=message.revision;
    for(const [key,base] of this.bases)if(key<message.base){
      const wall=base.buffers.get(FIELD_MATERIAL_WALL);
      // With ordered delivery only the named base and the new revision
      // survive. An unchanged wall may still belong to either one.
      if(orderedNative&&wall&&orderedMasks.has(wall)&&wall!==held.buffers.get(FIELD_MATERIAL_WALL)&&
        wall!==buffers.get(FIELD_MATERIAL_WALL)&&wall.data instanceof Uint32Array)this.spareWall=wall.data;
      this.bases.delete(key);
    }
    this.bases.set(message.revision,{buffers,cortex});
    for(const key of this.bases.keys()){
      if(this.bases.size<=65)break;
      if(key!==message.base)this.bases.delete(key);
    }
    return {revision:message.revision,changed,final:message.final};
  }
  get retainedFields(){
    const buffers=new Set([...this.bases.values()].flatMap(base=>[...base.buffers.values()]));
    const bytes:Record<number,number>={};
    for(const buffer of buffers)bytes[buffer.field]=(bytes[buffer.field]??0)+buffer.data.byteLength+(buffer.keys?.byteLength??0);
    if(this.spareWall)bytes[FIELD_MATERIAL_WALL]=(bytes[FIELD_MATERIAL_WALL]??0)+this.spareWall.byteLength;
    return {bases:this.bases.size,buffers:buffers.size+Number(!!this.spareWall),bytes};
  }
  release(){
    this.spareWall=undefined;
    this.bases.clear();
    this.buffers=new Map();
    this.cortex=undefined;
  }
}

// --- goals ----------------------------------------------------------------------------------------------------------
export interface EpisodePose {position:[number,number,number];quaternion:[number,number,number,number]}
/** A goal (surgical_episode_loop.validate_goal); `pose` for place and move, `velocityMmPerSecond` for steer. */
export interface EpisodeGoal {kind:'place'|'move'|'steer'|'apply'|'hold'|'release'|'activate'|'deactivate'|'withdraw'|'exchange'|'grasp'|'extract'|'letGo';
  slot:EpisodeSlot;pose?:EpisodePose;velocityMmPerSecond?:[number,number,number];apply?:boolean;parameters?:Record<string,number>;
  speedMmPerSecond?:number;angularDegPerSecond?:number;pivot?:[number,number,number]|null;seconds?:number;distanceMm?:number;instrument?:string;
  /** A `move` without a pose: the engine checks the stroke in the applying tick and chooses its end, or refuses it. */
  stroke?:'touch'|'feed'}
export type EpisodeCommand={command:'setGoal';goal:EpisodeGoal}|{command:'cancelGoal';slot:EpisodeSlot}|{command:'episodeAck';revision:number;reason?:string}
  |{command:'requestView';fields?:string[]}|{command:'stopEpisode';reason:string}|{command:'pauseEpisode'}|{command:'resumeEpisode'};
export interface SentCommand {seq:number|null;at:number;inputAt:number;eventTimed?:boolean;command:EpisodeCommand['command'];slot?:EpisodeSlot;goal?:EpisodeGoal;
  refused?:boolean;refusalReason?:string;disposition?:'superseded'|'cancelled';dispatchedAt?:number;
  /** What became of the send itself (`commandTransport`). Absent: still in the safety queue, or sent and not yet answered. */
  transport?:'acknowledged'|'mailbox-refused'|'send-failed'|'queue-cancelled'|'safety-blocked'}
/** A command the engine's mailbox never took (`mailbox-refused`, `send-failed`, `unacknowledged`) is a lost input. One the app's own safety
 * queue dropped or refused is not: it says so (`queue-cancelled`, `safety-blocked`), as `queued` says one still waiting there. */
export const commandTransport=(entry:SentCommand)=>entry.transport??(entry.dispatchedAt===undefined?'queued':'unacknowledged');

// Key-ordered JSON (nested objects included): equal goals compare equal whatever their key order.
const ordered=(v:unknown):unknown=>Array.isArray(v)?v.map(ordered):v&&typeof v==='object'
  ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,ordered((v as Record<string,unknown>)[k])])):v;
const canonical=(goal:EpisodeGoal|null)=>goal?JSON.stringify(ordered(goal)):'';

/** Changed per-hand goals from input handlers and display frames, without waiting for answers. */
export class EpisodeGoalSender {
  private held=new Map<EpisodeSlot,{key:string;entry:SentCommand}>();
  readonly sent:SentCommand[]=[];
  private readonly post:(command:EpisodeCommand,entry:SentCommand)=>boolean;
  private readonly now:()=>number;
  constructor(post:(command:EpisodeCommand,entry:SentCommand)=>boolean,now:()=>number=()=>performance.now()){this.post=post;this.now=now;}
  private push(command:EpisodeCommand,extra:Partial<SentCommand>={},inputAt?:number){
    const at=this.now();
    const entry:SentCommand={seq:null,at,inputAt:inputAt??at,eventTimed:inputAt!==undefined,command:command.command,...extra};
    if(!this.post(command,entry))return null;
    this.sent.push(entry);
    // R2: a hand's goal ends a cut inspection, so the user sees the tool it moves (viewer/inspectionExit.ts).
    if(endsInspectionCommand(command.command))announceHandInput(entry.slot);
    return entry;
  }
  /** What a hand holds is what went out or waits to. A command refused inside its own send is on record only: the hand's next one, equal or not, is a new attempt. */
  private hold(slot:EpisodeSlot,key:string,entry:SentCommand){if(!entry.refused)this.held.set(slot,{key,entry});}
  /** One display frame: the goal each hand's input asks for now (null: none). A hand whose goal is unchanged sends
   * nothing; a changed goal replaces the previous one (`setGoal`); a dropped one is cancelled. */
  frame(desired:Partial<Record<EpisodeSlot,EpisodeGoal|null>>,inputAt?:number):SentCommand[]{
    const out:SentCommand[]=[];
    for(const slot of ['left','right'] as EpisodeSlot[]){
      if(!(slot in desired))continue;
      // A pointer or key can still be down until the release POSE reaches
      // the panel. The old gesture must not steer or cancel the empty hand.
      if(this.held.get(slot)?.entry.goal?.kind==='letGo')continue;
      const goal=desired[slot]??null,key=canonical(goal);
      if(key===(this.held.get(slot)?.key??''))continue;
      const entry=goal?this.push({command:'setGoal',goal},{slot,goal},inputAt):this.push({command:'cancelGoal',slot},{slot},inputAt);
      if(entry){this.hold(slot,key,entry);out.push(entry);}
    }
    return out;
  }
  /** A one-shot goal (activate, hold, exchange...): sent whatever was sent before; the hand's held goal is then this. */
  once(goal:EpisodeGoal,inputAt?:number){
    const entry=this.push({command:'setGoal',goal},{slot:goal.slot,goal},inputAt);
    if(entry)this.hold(goal.slot,canonical(goal),entry);
    return entry;
  }
  /** `reason`: why the engine's wall could not be drawn. The engine then starts its wall anew. */
  ack(revision:number,reason?:string){return this.push({command:'episodeAck',revision,...(reason?{reason}:{})});}
  /** Other mailbox commands share the same sequence space. */
  send(command:EpisodeCommand,inputAt?:number){return this.push(command,'slot' in command?{slot:command.slot}:{},inputAt);}
  numbered(entry:SentCommand,seq:number){entry.seq=seq;}
  matching(slot:EpisodeSlot,goal:EpisodeGoal){
    const held=this.held.get(slot);
    return held?.key===canonical(goal)?held.entry:null;
  }
  retire(entry:SentCommand){if(entry.slot&&this.held.get(entry.slot)?.entry===entry)this.held.delete(entry.slot);}
  /** The engine cancelled every goal (pause): none is held any more, so the same goal asked again is sent again. */
  clearHeld(){this.held.clear();}
  refused(entry:SentCommand){
    entry.refused=true;
    this.retire(entry);
  }
  /** The goal a slot was last sent, when it was set (not cancelled). */
  lastGoal(slot:EpisodeSlot){for(let i=this.sent.length-1;i>=0;i--){const s=this.sent[i];if(s.slot===slot)return s.command==='setGoal'?s:null;}return null;}
}

// --- poses ----------------------------------------------------------------------------------------------------------
export interface DrawnToolPose extends AcceptedSlotPose {revision:number;
  /** Interpolated between two engine poses (labelled; the draw is then up to one tick behind the newest pose). */
  interpolated:null|{from:number;to:number;t:number}}

/** The engine's poses of the episode, by tick revision. */
export class EpisodePoseTrack {
  private last:{pose:AcceptedPose;at:number}|null=null;
  private previous:{pose:AcceptedPose;at:number}|null=null;
  /** Take one POSE frame (decoded); frames older than the newest are ignored. */
  take(frame:StreamFrame,at:number):AcceptedPose|null{
    if(frame.kind!=='pose')return null;
    const pose=decodePose(frame,true);
    if(this.last&&pose.quantum<=this.last.pose.quantum)return null;
    this.previous=this.last;this.last={pose,at};
    return pose;
  }
  get newest(){return this.last?.pose??null;}
  /** The drawn pose of `slot`: the newest engine pose; with `interpolate`, the pose between the two newest engine poses
   * at the fraction of the newest tick interval elapsed since the newest arrived (clamped: never past the newest). */
  drawn(slot:string,now:number,interpolate=false):DrawnToolPose|null{
    const last=this.last,slotPose=last?.pose.slots[slot];
    if(!last||!slotPose)return null;
    const prev=this.previous,from=prev?.pose.slots[slot];
    if(!interpolate||!prev||!from||from.instrument!==slotPose.instrument||last.at<=prev.at)
      return {...slotPose,revision:last.pose.quantum,interpolated:null};
    const t=Math.min(1,Math.max(0,(now-last.at)/(last.at-prev.at)));
    const position=from.position.map((p,i)=>p+(slotPose.position[i]-p)*t) as [number,number,number];
    return {...slotPose,position,quaternion:slerp(from.quaternion,slotPose.quaternion,t),revision:last.pose.quantum,
      interpolated:{from:prev.pose.quantum,to:last.pose.quantum,t}};
  }
}
function slerp(a:readonly number[],b:readonly number[],t:number):[number,number,number,number]{
  let dot=a[0]*b[0]+a[1]*b[1]+a[2]*b[2]+a[3]*b[3];
  const s=dot<0?-1:1;dot*=s;
  if(dot>.9995){const q=a.map((v,i)=>v+(s*b[i]-v)*t),n=Math.hypot(...q);return q.map(v=>v/n) as [number,number,number,number];}
  const th=Math.acos(dot),sa=Math.sin((1-t)*th)/Math.sin(th),sb=s*Math.sin(t*th)/Math.sin(th);
  return a.map((v,i)=>sa*v+sb*b[i]) as [number,number,number,number];
}

// --- measurement ----------------------------------------------------------------------------------------------------
const quantile=(values:number[],q:number)=>{if(!values.length)return null;const s=[...values].sort((a,b)=>a-b);return s[Math.min(s.length-1,Math.max(0,Math.ceil(q*s.length)-1))];};

interface CardReading {
  revision:number;inputSeq:number;instrument:string;tool:string;state:string;
  /** What the card says the hand holds; absent when it holds nothing. */ holding?:string;
  depth?:{revision:number;inputSeq:number;text:string};
}
interface MeterFrame {contentRevision?:number|null;contentLiquidPending?:boolean;cardOnly?:true;cards?:Record<string,CardReading>;liquid?:{revision:number;drawn:string};episodeId:string;at:number;poseAdmittedAt?:number;frameStartedAt?:number;poseRevision:number;fieldRevision:number|null;wallRevision?:number|null;geometryStale?:boolean;
  slots:Record<string,EpisodeFrameSlot>|null;removal:{subSamples:number|null;cells:number;revision?:number}|null}
/** The FIELD revision a completed frame shows: the content the renderer admitted as wholly drawn (band, displacement, removal,
 * transport and liquid of one revision, also while a newer unit already waits), else the settled state's. */
const drawnField=(f:MeterFrame)=>f.contentRevision??f.fieldRevision;
interface EpisodeFrameSlot {position:number[];quaternion:number[];active:boolean;inserted:boolean;instrument?:string;visible?:boolean;hidden?:string;
  /** Published by the pose stream for a tool with jaws, and drawn at that opening. */
  jawOpeningMm?:number;
  /** Some vertex of the drawn tool mesh lies inside the view (A4: the tip may be off screen while the shaft is drawn). */
  inView?:boolean}
type MeterGoal={inputSeq:number|null;setSeq:number|null;revision:number;status:string;reason?:string|null;reasonCode?:string|null};
export interface EpisodeInputEffect {
  acceptedHand?:EpisodeFrameSlot;
  /** Last positive rotary feed, per tick. Independent of the contact reaction in POSE. */
  thrustN?:number;feedMmPerSecond?:number;
  electricalJ?:number;
  inputSeq:number;slot:EpisodeSlot;revision:number|null;status:'accepted'|'partial'|'refused'|'rejected'|'superseded'|'cancelled';
  operation?:string;outcomeClass?:string|null;noEffectReason?:string|null;noRemovalReason?:string|null;contactStop?:string|null;
  movedMm?:number;rotated?:boolean;toolStateChanged?:boolean;removedSubSamples?:number;removedCells?:number;aspiratedMm3?:number;irrigatedMm3?:number;
  liquidChanged?:boolean|null;materialChanged?:boolean|null;setSeq?:number|null;
  /** `removedSubSamples` by the name of the scene region each was taken from (native episodes; absent when nothing was removed). */
  removedByLabel?:Record<string,number>;
  /** What the navigation system says of its pointer on this input (native episodes; the row's own `readout` is not kept). */
  pointer?:PointerReading;
}
const inputEffectStatuses=new Set(['accepted','partial','refused','rejected','superseded','cancelled']);
export function decodeEpisodeInputEffects(message:Record<string,unknown>):EpisodeInputEffect[]{
  const {revision,effects}=message;
  if(!Array.isArray(effects)||revision!==null&&!(typeof revision==='number'&&Number.isSafeInteger(revision)&&revision>0))
    throw Error('EPISODE_INVALID: input effects envelope');
  return effects.map(effect=>{
    if(!effect||!['left','right'].includes(effect.slot)||!Number.isSafeInteger(effect.inputSeq)||effect.inputSeq<1||
      !inputEffectStatuses.has(effect.status))
      throw Error('EPISODE_INVALID: input effect identity');
    const hand=effect.acceptedHand;
    if(hand!==undefined&&(!hand||typeof hand.instrument!=='string'||typeof hand.inserted!=='boolean'||typeof hand.active!=='boolean'||
      !Array.isArray(hand.position)||hand.position.length!==3||!hand.position.every(Number.isFinite)||
      !Array.isArray(hand.quaternion)||hand.quaternion.length!==4||!hand.quaternion.every(Number.isFinite)))
      throw Error('EPISODE_INVALID: accepted hand');
    for(const key of ['movedMm','removedSubSamples','removedCells','aspiratedMm3','irrigatedMm3','electricalJ','thrustN','feedMmPerSecond']){
      const value=effect[key];
      if(value!==undefined&&(!Number.isFinite(value)||value<0||
        (key==='removedSubSamples'||key==='removedCells')&&!Number.isSafeInteger(value)))
        throw Error('EPISODE_INVALID: input effect value');
    }
    const byLabel=effect.removedByLabel;
    if(byLabel!==undefined&&(!byLabel||typeof byLabel!=='object'||!Object.values(byLabel).every(n=>Number.isSafeInteger(n)&&(n as number)>=0)))
      throw Error('EPISODE_INVALID: input effect value');
    for(const key of ['noEffectReason','noRemovalReason','contactStop','outcomeClass']){
      if(effect[key]!==undefined&&effect[key]!==null&&typeof effect[key]!=='string')
        throw Error('EPISODE_INVALID: input effect reason');
    }
    for(const key of ['rotated','toolStateChanged','liquidChanged','materialChanged']){
      if(effect[key]!==undefined&&effect[key]!==null&&typeof effect[key]!=='boolean')
        throw Error('EPISODE_INVALID: input effect flag');
    }
    const pointer=pointerReading(effect.readout);
    if(!pointer)return {...effect,revision};
    const {readout:_readout,...rest}=effect;
    return {...rest,revision,pointer};
  });
}
const cutsMaterial=(effect:EpisodeInputEffect)=>!!(effect.removedSubSamples||effect.removedCells);
// Travel the frame meter can draw (`translated` below uses the same 1 µm); a smaller move is no visible effect.
const movesTool=(effect:EpisodeInputEffect)=>(effect.movedMm??0)>.001||!!effect.rotated;
const physicalEffect=(effect:EpisodeInputEffect)=>cutsMaterial(effect)||movesTool(effect)||
  !!(effect.toolStateChanged||effect.materialChanged||(effect.liquidChanged??effect.aspiratedMm3));
type PhysicalEffect='move'|'instrument'|'removal'|'liquid'|'heat';
/** Both openings are known and differ. */
const jawMoved=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>a.jawOpeningMm!==undefined&&b.jawOpeningMm!==undefined&&Math.abs(a.jawOpeningMm-b.jawOpeningMm)>1e-6;
const sameHand=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>a.instrument===b.instrument&&a.active===b.active&&a.inserted===b.inserted&&
  a.position.every((v,i)=>v===b.position[i])&&a.quaternion.every((v,i)=>v===b.quaternion[i])&&!jawMoved(a,b);
type StreamTiming={publishedEpochMs?:number;mainReceivedEpochMs?:number;rendererAt:number};
type InputTiming={revision:number;mailboxEpochMs:number;tickStartEpochMs:number;tickEndEpochMs:number;owedTicks:number|null};
type ResponseMatch={episodeId:string|undefined;inputAt:number;slot:EpisodeSlot;seq:number;kind:string;effect:PhysicalEffect;
  ms:number;frameSerial:number;revision:number;timing:ReturnType<EpisodeResponseMeter['latency']>};

const translated=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>Math.hypot(...a.position.map((p,i)=>p-b.position[i]))>.001;
const rotated=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>1-Math.abs(a.quaternion.reduce((sum,v,i)=>sum+v*b.quaternion[i],0))>1e-9;
const toolMoved=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>translated(a,b)||rotated(a,b);
/** A move or steer the engine applied, whose pose the hand's next command replaced before any frame drew it: superseded, not lost. The record has to show all of it:
 * the engine accepted every tick of it and moved the tool, its goal ended `replaced`, and a completed frame went past its last tick with a later command's pose, the
 * tool drawn where the engine had it there, or off screen. A mesh the viewer failed to draw, a frame that disagrees with its pose, or a picture that never went past
 * stays unexplained. */
export function poseReplaced(kind:string,effects:readonly EpisodeInputEffect[],goalStatus:string|undefined,nextSeq:number|undefined,
  past:{inputSeq:number;drawn:EpisodeFrameSlot|undefined;accepted:EpisodeFrameSlot|undefined}|undefined){
  if(!(kind==='move'||kind==='steer')||goalStatus!=='replaced'||nextSeq===undefined||!effects.some(movesTool)||
    !effects.every(e=>(e.status==='accepted'||e.status==='partial')&&!e.noEffectReason))return false;
  const drawn=past?.drawn,accepted=past?.accepted;
  return !!past&&!!drawn&&!!accepted&&past.inputSeq>=nextSeq&&!toolMoved(drawn,accepted)&&(drawn.visible===true||drawn.hidden==='tip off screen');
}
function lastMatching<T>(rows:readonly T[],matches:(row:T)=>boolean){
  for(let i=rows.length-1;i>=0;i--)if(matches(rows[i]))return rows[i];
}

/** Matches each command to a fenced change in the engine's drawing, within its hand's mailbox sequence window. */
export class EpisodeResponseMeter {
  private poses=new Map<number,{pose:AcceptedPose;at:number}>();
  /** A4 first visible response per input (docs/rehearsal-performance.md, A4 definitions), beside A3's tip-in-view `matches`. */
  firstVisible:ResponseMatch[]=[];
  private outcomes=new Map<number,MeterGoal>();
  private cancellations=new Map<number,MeterGoal>();
  private fields:{revision:number;at:number}[]=[];
  private readonly inputTiming=new Map<number,InputTiming>();
  private readonly engineEffects=new Map<number,EpisodeInputEffect[]>();
  hasInputEffects=false;
  native=false;
  rendererEpochOffset=performance.timeOrigin;
  private readonly poseTiming=new Map<number,StreamTiming>();
  private readonly fieldTiming=new Map<number,StreamTiming>();
  private readonly fieldAppliedAt=new Map<number,number>();
  private readonly wallApplied:{fieldRevision:number;wallRevision:number;at:number}[]=[];
  private frames=new Map<number,MeterFrame>();
  private fences:{serial:number;at:number}[]=[];
  private readonly sender:Pick<EpisodeGoalSender,'sent'>;
  private readonly startSlots:Record<string,EpisodeFrameSlot>;
  private readonly episodeId?:string;
  private readonly startRemovedCells?:number;
  constructor(sender:Pick<EpisodeGoalSender,'sent'>,startSlots:Record<string,EpisodeFrameSlot>={},episodeId?:string,startRemovedCells?:number){
    this.sender=sender;
    this.startSlots=startSlots;
    this.episodeId=episodeId;
    this.startRemovedCells=startRemovedCells;
  }
  /** Hidden native session only. A submission can fence in a later batch.
   * Keep it live until then. No batch boundary is an input or episode boundary. */
  takeHistory(){
    const drain=<T>(rows:Map<number,T>)=>{const entries=[...rows];rows.clear();return entries;};
    const fences=this.fences.splice(0);
    const frames=fences.map(({serial})=>[serial,this.frames.get(serial)!] as const);
    for(const {serial} of fences)this.frames.delete(serial);
    return {frames,fences,poses:drain(this.poses),fields:this.fields.splice(0),
      inputTiming:drain(this.inputTiming),engineEffects:drain(this.engineEffects),
      poseTiming:drain(this.poseTiming),fieldTiming:drain(this.fieldTiming),fieldAppliedAt:drain(this.fieldAppliedAt),
      wallApplied:this.wallApplied.splice(0),outcomes:drain(this.outcomes),cancellations:drain(this.cancellations)};
  }
  appendHistory(page:ReturnType<EpisodeResponseMeter['takeHistory']>){
    const add=<T>(map:Map<number,T>,rows:readonly (readonly [number,T])[])=>{for(const [key,value] of rows)map.set(key,value);};
    add(this.frames,page.frames);add(this.poses,page.poses);add(this.poseTiming,page.poseTiming);
    add(this.fieldTiming,page.fieldTiming);add(this.fieldAppliedAt,page.fieldAppliedAt);add(this.inputTiming,page.inputTiming);
    add(this.outcomes,page.outcomes);add(this.cancellations,page.cancellations);
    for(const [,effects] of page.engineEffects)for(const effect of effects)this.effect(effect);
    for(const row of page.fences)this.fences.push(row);
    for(const row of page.fields)this.fields.push(row);
    for(const row of page.wallApplied)if(row.wallRevision!==this.wallApplied.at(-1)?.wallRevision)this.wallApplied.push(row);
  }
  static fromMeasurement(state:ReturnType<EpisodeResponseMeter['measurementState']>,sent:SentCommand[]){
    const meter=new EpisodeResponseMeter({sent},state.startSlots,state.episodeId,state.startRemovedCells);
    meter.rendererEpochOffset=state.rendererEpochOffset;
    meter.native=state.native;
    meter.hasInputEffects=state.hasInputEffects;
    return meter;
  }
  measurementState(){
    return {episodeId:this.episodeId,startSlots:this.startSlots,startRemovedCells:this.startRemovedCells,
      rendererEpochOffset:this.rendererEpochOffset,native:this.native,hasInputEffects:this.hasInputEffects};
  }
  pose(p:AcceptedPose,at:number){if(!this.episodeId||p.loopId===this.episodeId)this.poses.set(p.quantum,{pose:p,at});}
  goal(event:MeterGoal){
    if(event.setSeq!==null)this.outcomes.set(event.setSeq,event);
    if(event.status==='cancelled'&&event.inputSeq!==null&&event.inputSeq!==event.setSeq)this.cancellations.set(event.inputSeq,event);
  }
  field(revision:number,at:number){this.fields.push({revision,at});}
  appliedField(revision:number,at:number,wallRevision?:number){
    this.fieldAppliedAt.set(revision,at);
    if(wallRevision!==undefined&&this.wallApplied.at(-1)?.wallRevision!==wallRevision)
      this.wallApplied.push({fieldRevision:revision,wallRevision,at});
  }
  effect(effect:EpisodeInputEffect){
    const rows=this.engineEffects.get(effect.inputSeq)??[];
    rows.push(effect);
    this.engineEffects.set(effect.inputSeq,rows);
  }
  input(seq:number,timing:InputTiming){this.inputTiming.set(seq,timing);}
  publication(kind:'pose'|'field',revision:number,timing:StreamTiming){
    (kind==='pose'?this.poseTiming:this.fieldTiming).set(revision,timing);
  }
  /** The first applied FIELD covering a cut can precede the FIELD of the settled frame by seconds. */
  latencyTrace(){
    const completed=this.fences.flatMap(({serial,at})=>{
      const f=this.frames.get(serial);
      return f?[{serial,...f,fenceAt:at,inputSeq:this.poses.get(f.poseRevision)?.pose.inputSeq}]:[];
    });
    return {completed:completed.filter(f=>!f.cardOnly),earlyCards:completed.filter(f=>f.cardOnly),receipts:[...this.fieldTiming],inputs:Object.fromEntries(this.inputTiming),wall:this.wallApplied.map(sample=>({...sample,
      ...this.fieldTiming.get(sample.fieldRevision)}))};
  }
  private latency(s:SentCommand,firstIntentAt:number,f:MeterFrame&{fenceAt:number},effect:PhysicalEffect,revision:number,source=f.poseRevision){
    const input=this.inputTiming.get(s.seq!);
    const effectPose=this.poses.get(revision)?.pose;
    // A card can commit while a different field pose is drawn.
    const admittedAt=source===f.poseRevision?f.poseAdmittedAt:undefined;
    const drawnPose=this.poseTiming.get(source),publication=this.poseTiming.get(revision);
    const fieldRevision=drawnField(f),field=fieldRevision===null?undefined:this.fieldTiming.get(fieldRevision);
    const usesField=effect==='removal'||effect==='liquid'||effect==='heat';
    const primary=usesField?field:drawnPose;
    const origin=this.rendererEpochOffset;
    const diff=(a:number|undefined,b:number|undefined)=>a===undefined||b===undefined?null:b-a;
    const rendererSendEpoch=s.dispatchedAt===undefined?undefined:origin+s.dispatchedAt;
    const effectEnd=(s.goal?.kind==='exchange'||s.goal?.kind==='letGo')?input?.tickEndEpochMs:effectPose?.committedEpochMs||undefined;
    const readyField=fieldRevision===null?undefined:this.fieldAppliedAt.get(fieldRevision);
    return {consumedRevision:input?.revision??null,owedTicks:input?.owedTicks??null,poseRevision:source,fieldRevision,
      stamps:{inputAt:s.inputAt,firstIntentAt,intentAt:s.at,dispatchAt:s.dispatchedAt,input,pose:publication,drawnPose,field,
        fieldAppliedAt:readyField,poseAdmittedAt:admittedAt,frameStartedAt:f.frameStartedAt,submittedAt:f.at,fenceAt:f.fenceAt},
      hops:{
        inputToFirstIntent:diff(s.inputAt,firstIntentAt),firstIntentToMatchedIntent:diff(firstIntentAt,s.at),
        inputToIntent:diff(s.inputAt,s.at),intentToSend:diff(s.at,s.dispatchedAt),
        sendToMailbox:diff(rendererSendEpoch,input?.mailboxEpochMs),
        mailboxToTick:diff(input?.mailboxEpochMs,input?.tickStartEpochMs),
        tick:diff(input?.tickStartEpochMs,input?.tickEndEpochMs),
        consumedToEffect:diff(input?.tickEndEpochMs,effectEnd),
        effectToPosePublish:diff(effectEnd,publication?.publishedEpochMs),
        effectToDrawnPosePublish:diff(publication?.publishedEpochMs,drawnPose?.publishedEpochMs),
        effectToFieldPublish:usesField?diff(effectEnd,field?.publishedEpochMs):null,
        fieldToApply:usesField?diff(field?.rendererAt,readyField):null,
        publishToMain:diff(primary?.publishedEpochMs,primary?.mainReceivedEpochMs),
        mainToRenderer:diff(primary?.mainReceivedEpochMs,primary?origin+primary.rendererAt:undefined),
        poseToAdmission:diff(drawnPose?.rendererAt,admittedAt),
        interpolationDelay:drawnPose&&admittedAt!==undefined?0:null,
        readyToFrameStart:diff(usesField?readyField??field?.rendererAt:admittedAt,f.frameStartedAt),
        frameCpu:diff(f.frameStartedAt,f.at),submitToFence:diff(f.at,f.fenceAt),
      }};
  }
  frame(serial:number,frame:MeterFrame){this.frames.set(serial,frame);}
  fence(serial:number,at:number){if(this.frames.has(serial))this.fences.push({serial,at});}
  /** One acknowledged, translation-only sample and its single accepted tick. A stroke, rotation,
   * jaw change or field effect needs its own evidence, even if this translation was drawn. */
  private translationSample(command:SentCommand|undefined,prior:EpisodeFrameSlot){
    const goal=command?.goal,p=goal?.parameters;
    if(!command||command.seq===null||commandTransport(command)!=='acknowledged'||command.refused||
      goal?.kind!=='move'||!goal.pose||goal.apply||goal.pivot||goal.stroke||p?.poseSampleRevision!==2||
      p.poseSampleAxes!==1||!Number.isSafeInteger(p.poseSampleSeq)||p.poseSampleSeq<1||p.jawOpeningMm!==undefined)return;
    const effects=this.engineEffects.get(command.seq);
    if(effects?.length!==1)return;
    const [effect]=effects,hand=effect.acceptedHand;
    if(!hand||effect.slot!==command.slot||effect.operation!=='move'||effect.revision==null||
      effect.status!=='accepted'||effect.noEffectReason||!movesTool(effect)||physicalEffect({...effect,movedMm:0})||
      effect.aspiratedMm3||effect.irrigatedMm3||effect.electricalJ||!prior.inserted||prior.active||
      !hand.inserted||hand.active||!hand.instrument||hand.instrument!==prior.instrument||
      rotated(hand,prior)||jawMoved(hand,prior)||!translated(hand,prior))return;
    return {seq:command.seq,sample:p.poseSampleSeq,revision:effect.revision,hand};
  }
  summary(){
    const poses=[...this.poses.values()],goals=this.sender.sent.filter(s=>s.slot);
    const episodeId=this.episodeId??poses[0]?.pose.loopId;
    const presented=this.fences.flatMap(f=>{
      const frame=this.frames.get(f.serial);
      return frame&&frame.episodeId===episodeId?[{...frame,fenceAt:f.at,serial:f.serial}]:[];
    }).sort((a,b)=>a.fenceAt-b.fenceAt);
    // Before the first wall, a card can have a fence without a field
    // frame. Those readings must not enter any geometry or A3–A7 search.
    const fenced=presented.filter(f=>!f.cardOnly);
    const orderedGoals=goals.filter((g):g is SentCommand&{seq:number}=>g.seq!==null&&!g.refused).sort((a,b)=>a.seq-b.seq);
    const inputs=new Map<string,{command:SentCommand;ms:number|null;reason:string}>();
    const firstIntentAt=new Map<string,number>();
    const commandEvidence=[];
    const matches:ResponseMatch[]=[],firstVisible:ResponseMatch[]=[],fieldOrCard:ResponseMatch[]=[];
    const drawnTool:ResponseMatch[]=[];
    const engineResponse:(ResponseMatch&{via:string;effectRevision:number;sourceRevision:number})[]=[];
    const cuttingGoal=(goal:SentCommand|undefined)=>goal?.goal?.kind==='apply'||goal?.goal?.apply===true;
    for(const s of goals){
      const slot=s.slot!,seq=s.seq,input=`${slot}:${s.inputAt}`;
      if(!firstIntentAt.has(input))firstIntentAt.set(input,s.at);
      const next=seq===null?undefined:orderedGoals.find(x=>x.slot===slot&&x.seq>seq);
      // The hand's later commands end this one's window, except one the engine refused: it moved nothing, so what is drawn is still this input's.
      const later=seq===null?[]:orderedGoals.filter(x=>x.slot===slot&&x.seq>seq&&this.outcomes.get(x.seq)?.status!=='refused');
      const beforeTick=seq===null?undefined:lastMatching(poses,({pose})=>pose.inputSeq<seq)?.pose;
      const before=beforeTick?.slots[slot]??this.startSlots[slot];
      const beforeFrame=lastMatching(fenced,f=>f.at<s.at);
      const outcome=seq===null?null:this.outcomes.get(seq);
      const kind=s.goal?.kind??s.command;
      // A12: withdrawing an inserted tool that is not drawn (hidden mesh, not in view) moves it, but nothing in view can change:
      // outside the view, as for a placement. Its card changes only when the engine has it out, seconds later: an end, not an answer.
      const drawnBefore=beforeFrame?.slots?.[slot];
      const hiddenWithdraw=this.native&&kind==='withdraw'&&!!before&&before.inserted&&!!drawnBefore&&!drawnBefore.visible&&!drawnBefore.inView;
      const engineEffects=seq===null?[]:(this.engineEffects.get(seq)??[]).filter(row=>row.slot===slot);
      const firstCut=engineEffects.find(cutsMaterial);
      const liquid=this.native&&engineEffects.find(e=>e.liquidChanged);
      const nativePose=this.native&&!firstCut&&!liquid&&kind!=='cancelGoal';
      const firstPoseEffect=engineEffects.find(effect=>nativePose?
        (effect.status==='accepted'||effect.status==='partial')&&(movesTool(effect)||effect.toolStateChanged||
          ['place','activate','deactivate','withdraw'].includes(kind)||!!effect.acceptedHand&&!!before&&rotated(effect.acceptedHand,before)):
        kind==='move'||kind==='steer'?movesTool(effect):effect.toolStateChanged||kind==='withdraw'&&movesTool(effect));
      let miss=this.native&&engineEffects.length?'effect without a matching pose change':'missing effect row';
      const measuredEffect=(effect:EpisodeInputEffect|undefined)=>!this.hasInputEffects||effect?.revision!=null;
      // Latched activation and an exchanged tool can first appear in a POSE after the goal event.
      const latched=outcome?.status==='done'&&(kind==='activate'||kind==='deactivate')||
        kind==='exchange'&&outcome?.status==='accepted'||kind==='letGo'&&outcome?.status==='done';
      const inWindow=(pose:AcceptedPose|undefined):pose is AcceptedPose=>!!pose&&pose.loopId===episodeId&&seq!==null&&
        pose.inputSeq>=seq&&pose.inputSeq<(next?.seq??Infinity)&&(!outcome||pose.quantum<=outcome.revision||latched);
      let ms:number|null=null,firstMs:number|null=null;
      let card:ResponseMatch|undefined;
      // A hold or release that moves nothing: the engine took or let go of the tissue where the tool stood, and the hand card says so.
      let grip=false;
      let response:typeof engineResponse[number]|undefined;
      // R2: the drawn heat of a delivered bipolar dose, the engine response of an apply whose only matched frame is a passive pose change.
      let heatResponse:typeof engineResponse[number]|undefined;
      // The steer's motion was drawn, first by a frame of the hand's next command.
      let underNext=false;
      // The move's or steer's pose was replaced before any frame drew it (`poseReplaced`).
      let replaced=false;
      const fieldOrCardStart=fieldOrCard.length;
      const fieldStart=firstVisible.length;
      // A placement, withdrawal or exchange whose accepted POSE and installed hand agree and that the viewer itself says lies outside the frame ('tip off
      // screen'): the engine applied it and the world holds the change, but no drawing can show it. Counted for what it is (outside the view), never as a
      // measured response, and never for a mesh the viewer failed to draw ('hidden mesh' stays a display miss).
      let outsideView:string|null=null;
      if(seq!==null&&!s.refused&&before&&outcome?.status!=='refused'){
        const addFirst=(f:typeof fenced[number],effect:PhysicalEffect,revision:number)=>{
          const elapsed=f.fenceAt-s.inputAt;
          firstVisible.push({episodeId,inputAt:s.inputAt,slot,seq,kind,effect,ms:elapsed,frameSerial:f.serial,revision,timing:this.latency(s,firstIntentAt.get(input)!,f,effect,revision)});
          firstMs=Math.min(firstMs??elapsed,elapsed);
        };
        const add=(f:typeof fenced[number],effect:PhysicalEffect,revision:number)=>{
          const elapsed=f.fenceAt-s.inputAt;
          matches.push({episodeId,inputAt:s.inputAt,slot,seq,kind,effect,ms:elapsed,frameSerial:f.serial,revision,timing:this.latency(s,firstIntentAt.get(input)!,f,effect,revision)});
          ms=Math.min(ms??elapsed,elapsed);
          // Removal and liquid keep one definition: the first frame drawing them is the first visible response.
          if(effect==='removal'||effect==='liquid'||!this.native)addFirst(f,effect,revision);
        };
        const showsGoalChange=(hand:EpisodeFrameSlot)=>{
          if(kind==='activate'||kind==='deactivate'||kind==='release')return hand.active!==before.active&&hand.active===(kind==='activate');
          if(kind==='exchange')return hand.instrument!==before.instrument&&hand.instrument===s.goal?.instrument;
          if(kind==='place')return hand.inserted&&(!before.inserted||toolMoved(hand,before));
          if(s.goal?.pose){
            const target=s.goal.pose;
            // An opening asked for with the pose is a change of its own: the jaws are nearer to it, whether or not the tip moved.
            const jaw=s.goal.parameters?.jawOpeningMm;
            if(jaw!==undefined&&jawMoved(hand,before)&&Math.abs(jaw-hand.jawOpeningMm!)<Math.abs(jaw-before.jawOpeningMm!))return true;
            const distance=(p:EpisodeFrameSlot)=>Math.hypot(...target.position.map((v,j)=>v-p.position[j]));
            return distance(before)-distance(hand)>.001||rotated(hand,before)&&
              Math.abs(hand.quaternion.reduce((sum,v,j)=>sum+v*target.quaternion[j],0))>
              Math.abs(before.quaternion.reduce((sum,v,j)=>sum+v*target.quaternion[j],0));
          }
          return toolMoved(hand,before);
        };
        // A4 first visible response: the accepted change, on screen now or in the frame before (it left the view or was replaced).
        const firstVisibleSearch=(poseEffect:EpisodeInputEffect|undefined,exchange:boolean,until:number|undefined)=>{
          const seen=(slotState:EpisodeFrameSlot|undefined)=>slotState?.visible===true||slotState?.inView===true;
          const firstPoseEffect=poseEffect;
          const insertionUntil=orderedGoals.find(x=>x.slot===slot&&x.seq>seq&&['place','withdraw','exchange','letGo'].includes(x.goal?.kind??''))?.seq;
          return fenced.find((f,i)=>{
              const pose=this.poses.get(f.poseRevision)?.pose,hand=f.slots?.[slot],sample=pose?.slots[slot];
              if(f.at<s.at||f.poseRevision<(firstPoseEffect?.revision??0)||!pose||!hand||!sample)return false;
              // An insertion or withdrawal stays drawn through the later moves of the hand: when a held POSE was superseded before it could
              // be drawn (presentation rule), the first frame showing the changed insertion carries a later command's pose.
              const insertion=(kind==='place'||kind==='withdraw')&&!!before&&sample.inserted!==before.inserted&&sample.inserted===(kind==='place')&&
                pose.loopId===episodeId&&pose.inputSeq>=seq&&pose.inputSeq<(insertionUntil??Infinity);
              const persisted=insertion||pose.loopId===episodeId&&pose.inputSeq>=seq&&pose.inputSeq<(until??Infinity)&&
                (exchange||engineEffects.some(e=>e.acceptedHand&&e.revision!=null&&e.revision<=f.poseRevision&&sameHand(e.acceptedHand,sample)));
              if(!persisted&&!inWindow(pose))return false;
              if(toolMoved(hand,sample)||jawMoved(hand,sample)||hand.instrument!==sample.instrument||hand.active!==sample.active||hand.inserted!==sample.inserted)return false;
              const prior=i>0?fenced[i-1].slots?.[slot]:undefined;
              if(!seen(hand)&&!(seen(prior)&&!!prior&&(toolMoved(prior,hand)||prior.instrument!==hand.instrument||prior.inserted!==hand.inserted||prior.active!==hand.active)))return false;
              if(kind==='withdraw')return !hand.inserted&&before.inserted||toolMoved(hand,before);
              // A release that withdraws a placed tool: the drawn tool leaving the field is its change.
              if(kind==='letGo')return !!before.instrument&&!hand.instrument&&!hand.inserted;
              if(kind==='release'&&!hand.inserted&&before.inserted)return true;
              return showsGoalChange(hand);
            });
        };
        if((this.native?nativePose:!['apply','hold','cancelGoal'].includes(kind))&&measuredEffect(firstPoseEffect)){
          const effect=kind==='move'||kind==='steer'?'move':'instrument';
          // A withdrawn exchange persists through placement, but never through another exchange.
          // A later goal cannot lend this input its motion. Outside the command window the exact
          // accepted hand must still be present, including its orientation and activation.
          const exchange=this.native&&kind==='exchange'&&firstPoseEffect?.toolStateChanged;
          const until=this.native?later.find(x=>
            (exchange?x.goal?.kind==='exchange':x.command!=='cancelGoal'))?.seq:undefined;
          const undrawn=miss='effect without a fenced pose in its command window';
          const drawn=fenced.find(f=>{
            const pose=this.poses.get(f.poseRevision)?.pose,hand=f.slots?.[slot],sample=pose?.slots[slot];
            if(f.at<s.at||f.poseRevision<(firstPoseEffect?.revision??0)||!pose||!hand||!sample)return false;
            const persisted=this.native&&pose.loopId===episodeId&&pose.inputSeq>=seq&&pose.inputSeq<(until??Infinity)&&
              (exchange||engineEffects.some(e=>e.acceptedHand&&e.revision!=null&&e.revision<=f.poseRevision&&sameHand(e.acceptedHand,sample)));
            if(!persisted&&!inWindow(pose))return false;
            if(toolMoved(hand,sample)||jawMoved(hand,sample)||hand.instrument!==sample.instrument||hand.active!==sample.active||hand.inserted!==sample.inserted){
              miss='installed hand differs from accepted POSE';
              return false;
            }
            const visibleBefore=beforeFrame?.slots?.[slot]?.visible;
            // A release that withdraws a placed tool shows the same change: the drawn tool leaves the field.
            if(kind==='letGo'&&firstPoseEffect?.toolStateChanged&&before.instrument&&!hand.instrument&&!hand.inserted&&visibleBefore)return true;
            if((kind==='withdraw'||kind==='release')&&!hand.inserted&&before.inserted&&(this.native?visibleBefore===true:visibleBefore!==false))return true;
            if(this.native?hand.visible!==true:hand.visible===false){
              miss=hand.hidden??'hand not visible';
              if(this.native&&hand.hidden==='tip off screen'&&!outsideView&&(kind==='place'?hand.inserted&&(!before.inserted||toolMoved(hand,before)):
                kind==='withdraw'?!hand.inserted&&before.inserted:kind==='exchange'?hand.instrument!==before.instrument&&hand.instrument===s.goal?.instrument:false))
                outsideView=hand.hidden;
              return false;
            }
            miss='fenced pose without the requested physical change';
            return showsGoalChange(hand);
          });
          if(drawn)add(drawn,effect,this.native?firstPoseEffect?.revision??drawn.poseRevision:drawn.poseRevision);
          // A steer that had a tick of its own, and whose pose the hand's next command replaced before any frame could draw it. The tool did
          // move: the input is timed to the first completed frame that has the tool nearer to where the steer left it than to where it was.
          const steered=engineEffects.at(-1),place=steered?.acceptedHand;
          if(this.native&&kind==='steer'&&miss===undrawn&&next&&place&&steered.revision!=null&&toolMoved(place,before)&&
            engineEffects.every(e=>(e.status==='accepted'||e.status==='partial')&&!e.noEffectReason)){
            const end=later.filter(x=>x.command!=='cancelGoal')[1]?.seq??Infinity;
            const apart=(a:EpisodeFrameSlot,b:EpisodeFrameSlot)=>translated(place,before)?Math.hypot(...a.position.map((p,i)=>p-b.position[i])):
              1-Math.abs(a.quaternion.reduce((sum,v,i)=>sum+v*b.quaternion[i],0));
            const under=fenced.find(f=>{
              const pose=this.poses.get(f.poseRevision)?.pose,hand=f.slots?.[slot],sample=pose?.slots[slot];
              return f.at>=s.at&&f.poseRevision>steered.revision!&&!!pose&&pose.loopId===episodeId&&pose.inputSeq>=next.seq&&pose.inputSeq<end&&
                !!hand&&!!sample&&hand.visible===true&&hand.instrument===place.instrument&&hand.inserted===place.inserted&&!toolMoved(hand,sample)&&
                apart(hand,place)<apart(hand,before);
            });
            if(under){
              underNext=true;
              add(under,effect,steered.revision);addFirst(under,effect,steered.revision);
            }
          }
          const last=engineEffects.at(-1);
          if(this.native&&miss===undrawn&&!underNext&&last?.revision!=null){
            const past=fenced.find(f=>f.at>=s.at&&f.poseRevision>=last.revision!),pose=past&&this.poses.get(past.poseRevision)?.pose;
            replaced=poseReplaced(kind,engineEffects,outcome?.status,next?.seq,
              pose&&pose.loopId===episodeId?{inputSeq:pose.inputSeq,drawn:past!.slots?.[slot],accepted:pose.slots[slot]}:undefined);
          }
          if(this.native){
            const first=firstVisibleSearch(firstPoseEffect,!!exchange,until);
            if(first)addFirst(first,effect,firstPoseEffect?.revision??first.poseRevision);
            // A7. Eligibility is fixed at input, not when the command
            // eventually lands. Missing mesh evidence is never off-screen.
            const baseline=lastMatching(fenced,f=>f.fenceAt<=s.inputAt);
            const old=baseline?.slots?.[slot],prior=baseline?.cards?.[slot];
            const outside=old?.hidden==='tip off screen'&&old.inView===false||
              old?.hidden==='hidden mesh'&&!old.inserted;
            const revision=firstPoseEffect?.revision;
            if(outside&&prior&&revision!=null){
              for(const f of fenced){
                if(f.at<s.at||first&&f.fenceAt>=first.fenceAt)continue;
                const reading=f.cards?.[slot];
                if(!reading)continue;
                // Only committed text sampled at submission, from this
                // engine and the command that changed this hand. Ignore
                // progress, selection, optimistic tool labels and notes.
                const depth=kind==='move'||kind==='steer';
                const source=depth?reading.depth:reading;
                if(!source||source.revision<revision||source.inputSeq<seq||source.inputSeq>=(until??Infinity))continue;
                const pose=this.poses.get(source.revision)?.pose,hand=pose?.slots[slot];
                if(!pose||pose.loopId!==episodeId||pose.inputSeq!==source.inputSeq||!hand)continue;
                const changed=depth?reading.depth?.text&&prior.depth?.text!==reading.depth.text&&toolMoved(hand,before):
                  reading.instrument===hand.instrument&&(exchange?
                    hand.instrument===s.goal?.instrument&&hand.instrument!==before.instrument&&reading.tool&&prior.tool&&reading.tool!==prior.tool:
                    reading.state&&prior.state&&reading.state!==prior.state&&(kind==='place'&&hand.inserted&&!before.inserted||
                      kind==='withdraw'&&!hand.inserted&&before.inserted||
                      ['activate','deactivate','release'].includes(kind)&&hand.active!==before.active&&hand.active===(kind==='activate')));
                if(!changed)continue;
                card={episodeId,inputAt:s.inputAt,slot,seq,kind,effect,ms:f.fenceAt-s.inputAt,frameSerial:f.serial,revision,
                  timing:this.latency(s,firstIntentAt.get(input)!,f,effect,revision)};
                break;
              }
            }
          }
        }
        if(this.native&&!nativePose&&['hold','grasp','release'].includes(kind)){
          const holdEffect=engineEffects.find(effect=>(effect.status==='accepted'||effect.status==='partial')&&
            (movesTool(effect)||effect.toolStateChanged||!!effect.acceptedHand&&!!before&&rotated(effect.acceptedHand,before)));
          const until=later.find(x=>x.command!=='cancelGoal')?.seq;
          const first=holdEffect?.revision!=null?firstVisibleSearch(holdEffect,false,until):undefined;
          if(first)addFirst(first,'instrument',holdEffect!.revision!);
        }
        const cutRevision=firstCut?.revision;
        if((cuttingGoal(s)||this.native)&&cutRevision!=null){
          miss='removal without a settled wall fence';
          const drawn=fenced.find(f=>f.at>=s.at&&f.poseRevision>=cutRevision&&
            (drawnField(f)??-1)>=cutRevision&&(f.wallRevision!=null&&f.wallRevision>=cutRevision||
              !firstCut?.removedSubSamples&&f.wallRevision===undefined&&(f.removal?.revision??-1)>=cutRevision));
          if(drawn)add(drawn,'removal',cutRevision);
        }
        if(!firstCut&&liquid&&liquid.revision!=null){
          const revision=liquid.revision;
          miss='liquid effect without a changed settled liquid surface';
          const prior=lastMatching(fenced,f=>f.at<s.at&&!!f.liquid)?.liquid;
          const drawn=prior&&fenced.find(f=>f.at>=s.at&&(drawnField(f)??-1)>=revision&&
            f.liquid&&f.liquid.revision>=revision&&f.liquid.drawn!==prior.drawn);
          if(drawn)add(drawn,'liquid',revision);
        }
        // R2: a delivered bipolar dose with no cut, liquid or drawable travel is a heat effect. The temperature and
        // coagulation rows of every unit are installed with it, so its first drawn frame is the first completed frame
        // whose installed field (and content, when reported) includes the tick that delivered the energy.
        const heat=this.native&&!firstCut&&!liquid&&engineEffects.find(e=>(e.electricalJ??0)>0&&e.revision!=null&&
          (e.status==='accepted'||e.status==='partial'));
        if(heat){
          const revision=heat.revision!;
          const drawn=fenced.find(f=>f.at>=s.at&&(drawnField(f)??-1)>=revision);
          if(ms===null){
            miss='heat effect without a completed frame of its tick';
            if(drawn){add(drawn,'heat',revision);addFirst(drawn,'heat',revision);}
          }
          if(drawn)heatResponse={episodeId,inputAt:s.inputAt,slot,seq,kind,effect:'heat',ms:drawn.fenceAt-s.inputAt,frameSerial:drawn.serial,
            revision,timing:this.latency(s,firstIntentAt.get(input)!,drawn,'heat',revision),via:'heat',sourceRevision:revision,effectRevision:revision};
        }
        if(this.native){
          // A8. The card can precede admission of the field. Its own
          // stamped engine pose must establish the physical change.
          const prior=lastMatching(presented,f=>f.fenceAt<=s.inputAt)?.cards?.[slot];
          const until=later.find(x=>
            (kind==='exchange'?x.goal?.kind==='exchange':x.command!=='cancelGoal'))?.seq??Infinity;
          const velocity=s.goal?.velocityMmPerSecond,target=s.goal?.pose;
          const directed=(hand:EpisodeFrameSlot)=>{
            if(kind==='withdraw')return true;
            if(velocity)return velocity.reduce((sum,v,j)=>sum+v*(hand.position[j]-before.position[j]),0)>0;
            if(!target)return false;
            const distance=(h:EpisodeFrameSlot)=>Math.hypot(...target.position.map((v,j)=>v-h.position[j]));
            return distance(hand)<distance(before);
          };
          const sampled=new Map(engineEffects.filter(e=>e.revision!=null&&e.inputSeq===seq&&
            (e.status==='accepted'||e.status==='partial')&&movesTool(e)).map(e=>[e.revision!,e]));
          const motion=(revision:number)=>{
            const pose=this.poses.get(revision)?.pose,hand=pose?.slots[slot],row=sampled.get(revision);
            if(!row?.acceptedHand||!pose||pose.loopId!==episodeId||pose.inputSeq<seq||pose.inputSeq>=until||
              !hand||hand.instrument!==before.instrument||!toolMoved(hand,before)||
              !sameHand(row.acceptedHand,hand)||!directed(hand))return;
            return pose;
          };
          // The hand card and a change of depth text can win A8 before the tool is drawn.
          // For a cutting move, separately find the first directed, installed tool pose.
          if(firstCut||liquid){
            const shown=fenced.find(f=>{
              if(f.at<s.at)return false;
              const drawn=f.slots?.[slot],hand=motion(f.poseRevision)?.slots[slot];
              return !!drawn&&(drawn.visible||drawn.inView)&&!!hand&&sameHand(hand,drawn);
            });
            if(shown)drawnTool.push({episodeId,inputAt:s.inputAt,slot,seq,kind,effect:'move',ms:shown.fenceAt-s.inputAt,
              frameSerial:shown.serial,revision:shown.poseRevision,timing:this.latency(s,firstIntentAt.get(input)!,shown,'move',shown.poseRevision)});
          }
          const accept=(f:typeof fenced[number],via:string,revision:number,sourceRevision=revision)=>{
            response={episodeId,inputAt:s.inputAt,slot,seq,kind,effect:via==='card'?'instrument':'move',
              via,ms:f.fenceAt-s.inputAt,frameSerial:f.serial,revision,sourceRevision,effectRevision:firstCut?.revision??revision,
              timing:this.latency(s,firstIntentAt.get(input)!,f,via==='card'?'instrument':'move',revision,sourceRevision)};
          };
          for(const f of presented){
            if(f.at<s.at)continue;
            const reading=f.cards?.[slot],stateRevision=firstPoseEffect?.revision;
            if(prior&&reading&&stateRevision!=null&&reading.revision>=stateRevision&&
              reading.inputSeq>=seq&&reading.inputSeq<until){
              const pose=this.poses.get(reading.revision)?.pose,hand=pose?.slots[slot];
              if(hand&&pose?.loopId===episodeId&&pose.inputSeq===reading.inputSeq&&reading.instrument===hand.instrument&&(
                kind==='letGo'&&firstPoseEffect?.toolStateChanged&&before.instrument&&!hand.instrument&&reading.tool!==prior.tool||
                (grip=(kind==='release'&&!!prior.holding||kind==='hold'&&!s.goal?.pose&&!prior.holding)&&!!firstPoseEffect?.toolStateChanged&&reading.holding!==prior.holding)||
                kind==='exchange'&&firstPoseEffect?.toolStateChanged&&hand.instrument===s.goal?.instrument&&
                  hand.instrument!==before.instrument&&reading.tool&&prior.tool&&reading.tool!==prior.tool||
                reading.state&&prior.state&&reading.state!==prior.state&&(
                  kind==='place'&&hand.inserted&&!before.inserted||kind==='withdraw'&&!hiddenWithdraw&&!hand.inserted&&before.inserted))){
                accept(f,'card',stateRevision,reading.revision);
                if(grip)card??=response;
                break;
              }
            }
            const depth=reading?.depth;
            if(depth?.text&&prior?.depth?.text&&depth.text!==prior.depth.text&&motion(depth.revision)?.inputSeq===depth.inputSeq){
              accept(f,'depth',depth.revision);break;
            }
            const drawn=f.slots?.[slot];
            if(drawn&&(drawn.visible||drawn.inView)){
              const hand=motion(f.poseRevision)?.slots[slot];
              if(hand&&sameHand(hand,drawn)){accept(f,'motion',f.poseRevision);break;}
            }
          }
        }
        const oldCells=beforeFrame?.removal?.cells??this.startRemovedCells;
        if(!this.hasInputEffects&&cuttingGoal(s)&&oldCells!==undefined){
          const drawn=fenced.find(f=>{
            const revision=f.removal?.revision;
            if(f.at<s.at||f.fieldRevision===null||revision===undefined||f.fieldRevision<revision||
              (f.wallRevision!==undefined&&(f.wallRevision===null||f.wallRevision<revision))||f.removal!.cells<=oldCells)return false;
            const pose=this.poses.get(revision)?.pose;
            if(!inWindow(pose)||!pose.slots[slot]?.outcomeClass)return false;
            return Object.entries(pose.slots).every(([name,hand])=>name===slot||!hand.active&&
              !cuttingGoal(lastMatching(orderedGoals,goal=>goal.slot===name&&goal.seq<=pose.inputSeq&&
                (this.outcomes.get(goal.seq)?.revision??Infinity)>=revision)));
          });
          if(drawn)add(drawn,'removal',drawn.removal!.revision!);
        }
      }
      const reason=s.refused?s.refusalReason??'mailbox refused':seq===null?'no mailbox sequence':outcome?.status==='refused'?'goal refused':'no matching physical change in a fenced frame';
      const observedEffect=engineEffects.some(physicalEffect);
      const refused=engineEffects.find(effect=>effect.status==='refused'||effect.status==='rejected');
      const disposition=engineEffects.find(effect=>effect.status==='cancelled'||effect.status==='superseded');
      const noEffect=engineEffects.length>0&&engineEffects.every(effect=>effect.noEffectReason)&&engineEffects[0];
      // A12: a stationary apply that delivered nothing states why only as its removal reason (for example
      // NO_ELECTRODE_HEAT_DELIVERED with the forceps inactive). With no drawable travel or other change that is the reason.
      const undelivered=kind==='apply'&&engineEffects.length>0&&
        engineEffects.every(effect=>!physicalEffect(effect)&&!!effect.noRemovalReason)&&engineEffects[0].noRemovalReason;
      // The same apply where the tissue carried its tool a little, which nobody asked for, and the hand's next command arrived within
      // the tick: the pose that shows the travel already names that command. Only if the first completed frame of it has the tool there.
      const last=engineEffects.at(-1),carriedFrame=this.native&&kind==='apply'&&next&&last?.acceptedHand&&last.revision!=null&&
        engineEffects.every(effect=>!physicalEffect({...effect,movedMm:0,rotated:false})&&!!effect.noRemovalReason)&&
        fenced.find(f=>f.at>=s.at&&f.poseRevision>=last.revision!);
      const carriedPose=carriedFrame&&this.poses.get(carriedFrame.poseRevision)?.pose,carriedHand=carriedPose&&carriedPose.slots[slot];
      const carried=!!carriedHand&&carriedPose.inputSeq>=next!.seq&&carriedFrame.slots?.[slot]?.visible===true&&
        !toolMoved(carriedFrame.slots[slot],carriedHand)&&(carriedFrame.poseRevision>last!.revision!||!toolMoved(last!.acceptedHand!,carriedHand));
      // A12: an input the user followed at once by a stop (Reset, leaving): the episode ended before applying it,
      // so it has neither an effect row nor a goal outcome. It was cancelled by that stop.
      const stoppedBefore=this.native&&!engineEffects.length&&!outcome&&
        this.sender.sent.some(x=>x.command==='stopEpisode'&&x.at>=s.at&&x.at-s.at<1000);
      // A12: withdrawing a tool that is already withdrawn changes nothing.
      const alreadyWithdrawn=this.native&&kind==='withdraw'&&!observedEffect&&!!before&&!before.inserted;
      // R2: a steer or exchange of a parked tool (not inserted before or after, as the engine accepted it) moves a tool the surgeon
      // view deliberately does not draw ('hidden mesh'). Nothing in view can change: outside the view, not a display miss.
      // The same for a steer whose tool stayed wholly out of the picture: the accepted hand was installed, and in every completed frame of the
      // input no vertex of its mesh was inside the view.
      const steerFrames=this.native&&(kind==='steer'||kind==='move')&&firstPoseEffect?.revision!=null?fenced.filter(f=>f.at>=s.at&&f.slots?.[slot]&&
        f.poseRevision>=firstPoseEffect.revision!&&inWindow(this.poses.get(f.poseRevision)?.pose)):[];
      const steerOutside=steerFrames.length>0&&steerFrames.every(f=>f.slots![slot].hidden==='tip off screen'&&f.slots![slot].inView===false);
      const parkedHidden=this.native&&!!before&&!before.inserted&&engineEffects.some(e=>e.acceptedHand)&&
        engineEffects.every(e=>!e.acceptedHand?.inserted)&&fenced.some(f=>f.at>=s.at&&f.slots?.[slot]?.hidden==='hidden mesh');
      // Contact held the tool through every tick of the input. A cutting tool also says each tick why it removed nothing, and is
      // pushed a few millionths of a millimetre: neither is a change that could be drawn.
      const stopped=this.native&&engineEffects.length>0&&engineEffects.some(e=>e.contactStop==='CONTACT_FORCE_LIMIT')&&
        engineEffects.every(e=>(e.contactStop==='CONTACT_FORCE_LIMIT'||!!e.noEffectReason||!!e.noRemovalReason)&&!physicalEffect(e)&&
          (!e.acceptedHand||!!before&&!toolMoved(e.acceptedHand,before)&&e.acceptedHand.active===before.active&&e.acceptedHand.inserted===before.inserted));
      // A tool the engine already had at its target: contact pushed it a few micrometres and it never came nearer, so there is nothing to see.
      const goalPose=s.goal?.pose,offTarget=(hand:EpisodeFrameSlot)=>Math.hypot(...goalPose!.position.map((v,j)=>v-hand.position[j]));
      const atTarget=this.native&&!!goalPose&&!!before&&engineEffects.some(e=>e.noEffectReason==='TARGET_ALREADY_REACHED')&&
        engineEffects.every(e=>!cutsMaterial(e)&&!e.toolStateChanged&&!(e.liquidChanged??e.aspiratedMm3)&&
          (!e.acceptedHand||!rotated(e.acceptedHand,before)&&offTarget(before)-offTarget(e.acceptedHand)<=.001));
      // A tip that already lay on something solid, asked to go on into it: it slides a few hundredths of a millimetre along the
      // surface and comes no nearer. And a tip that contact had stopped above its force limit: the engine carries it back out
      // first. Both are drawn where the engine put them; neither is the requested move.
      const stop=before&&'stopForceN' in before?before:undefined;
      const keptOff=this.native&&commandTransport(s)==='acknowledged'&&miss==='fenced pose without the requested physical change'&&!!goalPose&&!!before&&
        engineEffects.length>0&&engineEffects.every(e=>!!e.acceptedHand&&!cutsMaterial(e)&&!e.materialChanged&&!e.toolStateChanged&&!e.rotated&&!(e.liquidChanged??e.aspiratedMm3)&&!rotated(e.acceptedHand,before)&&offTarget(before)-offTarget(e.acceptedHand)<=.001);
      const after=keptOff?fenced.find(f=>f.at>=s.at&&f.poseRevision>=engineEffects.at(-1)!.revision!):undefined;
      const arrived=!!after&&(after.poseRevision>engineEffects.at(-1)!.revision!||sameHand(engineEffects.at(-1)!.acceptedHand!,after.slots![slot]!));
      const heldByStop=arrived&&(stop?.stopForceN??0)>0&&(this.poses.get(after?.poseRevision??-1)?.pose.slots[slot]?.stopForceN??0)>0;
      const backedOff=arrived&&!heldByStop&&stop?.contactLimited===true&&(stop.reactionN??0)>0&&engineEffects.every(e=>e.contactStop==='CONTACT_FORCE_LIMIT');
      // A tracked hand can unload a stop without approaching its target, or be cancelled and
      // replaced within one tick. Account for those inputs without inventing a response time.
      const sampleEvidence=()=>{
        const prior=beforeTick?.slots[slot];
        if(!this.native||!goalPose||!prior||!beforeTick||beforeTick.loopId!==episodeId)return;
        const sample=this.translationSample(s,prior);
        if(!sample||sample.revision!==beforeTick.quantum+1)return;
        const frame=fenced.find(f=>f.at>=s.at&&f.poseRevision>=sample.revision);
        const drawn=frame?.slots?.[slot],pose=frame&&this.poses.get(frame.poseRevision)?.pose,hand=pose?.slots[slot];
        if(!frame||!drawn?.visible||!pose||pose.loopId!==episodeId||!hand||!sameHand(hand,drawn))return;
        const evidence={revision:sample.revision,frameSerial:frame.serial,drawnRevision:frame.poseRevision};
        if(frame.poseRevision===sample.revision){
          const from=prior.stopForceN,to=hand.stopForceN,approachMm=offTarget(prior)-offTarget(hand);
          if(!inWindow(pose)||!sameHand(sample.hand,hand)||!prior.contactLimited||from===undefined||to===undefined||
            !Number.isFinite(from)||!(from>to&&to>0)||!Number.isFinite(approachMm)||approachMm>.001)return;
          return {classification:'no-effect-by-law',reason:'CONTACT_UNLOADING: the accepted tip was drawn as stop load fell without a directed step above 1 µm',
            sample:{...evidence,stopBeforeN:from,stopAfterN:to,approachMm}};
        }
        // A cancel on its own does not prove replacement. Require the explicit cancellation
        // of this goal and another accepted sample of this hand on that very tick.
        if(next?.command!=='cancelGoal'||later[0]!==next||commandTransport(next)!=='acknowledged'||outcome?.status!=='cancelled'||
          outcome.setSeq!==sample.seq||outcome.inputSeq!==next.seq||outcome.revision!==sample.revision+1)return;
        const cancel=this.engineEffects.get(next.seq);
        if(cancel?.length!==1||cancel[0].slot!==slot||cancel[0].status!=='cancelled'||cancel[0].setSeq!==sample.seq||
          cancel[0].revision!==outcome.revision||cancel[0].noEffectReason!=='CANCELLED_GOAL')return;
        const replacement=this.translationSample(later[1],sample.hand);
        if(!replacement||replacement.revision!==outcome.revision||replacement.sample<=sample.sample)return;
        // The replacement can itself be coalesced before drawing. Follow only an
        // evidenced replacement on the next tick, never an arbitrary future pose.
        let displayed=replacement;
        if(pose.inputSeq!==replacement.seq){
          const ended=this.outcomes.get(replacement.seq),successor=this.translationSample(later[2],replacement.hand);
          if(ended?.status!=='replaced'||ended.inputSeq!==replacement.seq||ended.revision!==replacement.revision+1||!successor||
            successor.revision!==ended.revision||successor.sample<=replacement.sample||successor.seq!==pose.inputSeq)return;
          displayed=successor;
        }
        if(displayed.revision!==frame.poseRevision||!sameHand(displayed.hand,drawn)||!translated(sample.hand,drawn))return;
        return {classification:'superseded',reason:'SAMPLE_SUPERSEDED_AFTER_CANCEL: a new sample replaced the accepted pose on the cancel tick before any frame drew it',
          sample:{...evidence,cancelSeq:next.seq,replacementSeq:replacement.seq,drawnSeq:displayed.seq}};
      };
      const drawnAs=underNext?'drawn under the next command: no frame drew the tick in which only this steer moved the tool':'matching physical change in a completed frame';
      const classificationEvidence=ms!==null?{classification:'applied',reason:drawnAs}:
        refused||s.refused&&!s.disposition?{classification:'refused',reason:refused?.noEffectReason??s.refusalReason??'MAILBOX_REFUSED'}:
        disposition||s.disposition?{classification:disposition?.status??s.disposition,reason:disposition?.noEffectReason??'RENDERER_SAFETY_QUEUE'}:
        stopped?{classification:'no-effect-by-law',reason:'CONTACT_FORCE_LIMIT'}:
        !observedEffect&&noEffect?{classification:'no-effect-by-law',reason:noEffect.noEffectReason}:
        !observedEffect&&undelivered?{classification:'no-effect-by-law',reason:undelivered}:
        carried?{classification:'no-effect-by-law',reason:last!.noRemovalReason+': the tissue carried the tool, drawn where it went under the next command'}:
        grip?{classification:'applied',reason:`the engine ${kind==='hold'?'took the hold':'let the hold go'} without moving the tool, and the hand card says so in a completed frame`}:
        outsideView?{classification:'outside-view',reason:'the accepted POSE and the installed hand agree, and the tool lies outside the view (tip off screen)'}:
        stoppedBefore?{classification:'cancelled',reason:'EPISODE_STOPPED: the session stopped (Reset or leave) before the engine applied it'}:
        alreadyWithdrawn?{classification:'no-effect-by-law',reason:'ALREADY_WITHDRAWN: the tool was already withdrawn, so nothing could change'}:
        hiddenWithdraw?{classification:'outside-view',reason:'the tool was not drawn when it was withdrawn (hidden mesh, not in view), so nothing in view could change'}:
        steerOutside?{classification:'outside-view',reason:'the tool moved wholly outside the view (tip and mesh off screen in every completed frame)'}:
        atTarget?{classification:'no-effect-by-law',reason:'TARGET_ALREADY_REACHED: the tool was at its target, and contact held it there'}:
        parkedHidden?{classification:'outside-view',reason:'the tool is parked (not inserted), and the surgeon view does not draw a parked tool'}:
        replaced?{classification:'superseded',reason:'REPLACED_BEFORE_DRAWN: the engine applied it, and the next command of this hand replaced its pose before a frame drew it'}:
        sampleEvidence()??(
        heldByStop?{classification:'no-effect-by-law',reason:'HELD_BY_STOP: the tip already lay on a solid surface and slid along it, no nearer to its target'}:
        backedOff?{classification:'no-effect-by-law',reason:'CONTACT_RECOVERY: contact had stopped the tip above its force limit, and the engine carried it back'}:
        {classification:'unexplained',reason:this.native?miss:observedEffect?'engine reported an effect without a matching completed frame':reason,
          // Preserve the actual target and the hand used by showsGoalChange.
          // The most recent drawn pose need not be the most recent accepted one.
          ...(this.native&&(kind==='move'||kind==='steer')?{motion:{
            beforeRevision:beforeTick?.quantum??null,before:before??null,
            target:goalPose??null,velocity:s.goal?.velocityMmPerSecond??null,
            fencedInWindow:steerFrames.length,firstSerial:steerFrames[0]?.serial??null,
          }}:{})});
      // A4: the same accounting with the first visible response; an input without one keeps A3's classification.
      const firstVisibleEvidence=firstMs!==null?{classification:'applied',reason:ms!==null?drawnAs:
        'first visible response: the accepted change drawn with the tool in view (tip off screen) or leaving the view'}:classificationEvidence;
      const earlier=card&&(firstMs===null||card.ms<firstMs)?card:undefined;
      if(earlier)fieldOrCard.push(earlier);
      else for(let i=fieldStart;i<firstVisible.length;i++)fieldOrCard.push(firstVisible[i]);
      const fieldOrCardEvidence=earlier?{classification:'applied',reason:'engine hand card or depth changed in a completed frame'}:firstVisibleEvidence;
      // Preserve A3/A4/A7 separately. A stationary apply cannot
      // borrow a passive pose correction from another action.
      for(let i=fieldOrCardStart;i<fieldOrCard.length;i++){
        const match=fieldOrCard[i];
        if(cuttingGoal(s)&&match.effect!=='removal'&&match.effect!=='liquid'&&match.effect!=='heat')continue;
        if(!response||match.ms<response.ms)response={...match,via:earlier?'card':match.effect,
          sourceRevision:match.revision,effectRevision:firstCut?.revision??match.revision};
      }
      // An apply that delivered heat and moved the tool only passively answers with its drawn heat (R2).
      if(!response&&heatResponse&&cuttingGoal(s))response=heatResponse;
      if(this.native&&response)engineResponse.push(response);
      for(let i=fieldStart;i<firstVisible.length;i++){
        const match=firstVisible[i];
        if(match.effect==='move'||match.effect==='instrument')drawnTool.push(match);
      }
      const responseEvidence=response?{classification:'applied',reason:underNext?drawnAs:'first presented engine change: '+response.via}:
        fieldOrCardEvidence.classification!=='applied'?fieldOrCardEvidence:
        // The tissue carried an applying tool, against or across the asked direction, and every tick says why it removed nothing.
        cuttingGoal(s)&&engineEffects.length>0&&engineEffects.every(effect=>!cutsMaterial(effect)&&!!effect.noRemovalReason)?
          {classification:'no-effect-by-law',reason:engineEffects[0].noRemovalReason!}:
        {classification:'unexplained',reason:'no directed stroke or field effect'};
      commandEvidence.push({eventTimed:s.eventTimed,transport:commandTransport(s),...(this.native?{responseMs:response?.ms??null,responseEvidence}:{}),seq,slot,kind,inputAt:s.inputAt,sentAt:s.at,ms,firstVisibleMs:firstMs,reason,
        fieldOrCardMs:earlier?.ms??firstMs,fieldOrCardEvidence,
        ...(this.hasInputEffects?{classificationEvidence,firstVisibleEvidence,engineEffects}:{}),
        outcome:outcome??null,cancellation:seq===null?null:this.cancellations.get(seq)??null,
        next:next?{seq:next.seq,kind:next.goal?.kind??next.command,inputAt:next.inputAt}:null,
        applying:cuttingGoal(s)});
      const existing=inputs.get(input);
      if(!existing||ms!==null&&(existing.ms===null||ms<existing.ms))inputs.set(input,{command:s,ms,reason});
    }
    const rows=[...inputs.values()];
    const response=rows.flatMap(r=>r.ms===null?[]:[r.ms]);
    const span=(xs:{at:number}[])=>xs.length>1?(xs.at(-1)!.at-xs[0].at)/1000:0;
    const ticks=poses.length>1?poses.at(-1)!.pose.quantum-poses[0].pose.quantum:0;
    // An explicitly stale frame counts even when its tools were suppressed and no settled field ID
    // was attached. Keep the one-frame interval measurement for older callers without the marker.
    const intervals=fenced.slice(1).map((f,i)=>f.at-fenced[i].at),frameMs=quantile(intervals,.5)??16.7;
    let stale=0,staleMs=0,unsettled=0;
    // In the ordered lane both receipt time and revision increase. Avoid rescanning
    // all preceding fields for each frame of a half-hour episode.
    const ordered=this.fields.every((v,i,a)=>!i||v.revision>=a[i-1].revision&&v.at>=a[i-1].at);
    const waitingFor=(revision:number,by:number)=>{
      if(!ordered)return this.fields.find(m=>m.revision>revision&&m.at<by);
      let l=0,r=this.fields.length;
      while(l<r){const m=(l+r)>>>1;if(this.fields[m].revision<=revision)l=m+1;else r=m;}
      return this.fields[l]?.at<by?this.fields[l]:undefined;
    };
    for(const f of fenced){
      const revision=f.fieldRevision;
      if(revision===null)unsettled++;
      const waiting=revision===null?undefined:waitingFor(revision,f.at-frameMs);
      if(f.geometryStale||waiting){
        stale++;
        if(waiting)staleMs=Math.max(staleMs,f.at-waiting.at);
      }
    }
    const perKind=new Map<string,Map<string,ResponseMatch>>();
    for(const match of matches){
      const kind=match.effect==='removal'?'apply':match.kind==='steer'?'move':match.kind;
      const group=perKind.get(kind)??new Map<string,ResponseMatch>();
      perKind.set(kind,group);
      const key=`${match.slot}:${match.inputAt}`;
      if(!group.has(key)||group.get(key)!.ms>match.ms)group.set(key,match);
    }
    for(const kind of ['move','activate','deactivate','apply','withdraw','exchange']){
      if(!perKind.has(kind))perKind.set(kind,new Map());
    }
    const stats=(samples:number[])=>({n:samples.length,p50:quantile(samples,.5),p95:quantile(samples,.95)});
    // One first removal per input event. Start at the FIELD whose wall first covers that effect.
    // A separate deferred layer can still be pending when the exact wall has reached a fence.
    const cuts=[...(perKind.get('apply')?.values()??[])].filter(match=>match.effect==='removal');
    const cutDisplay=cuts.flatMap(match=>{
      const field=this.wallApplied.find(row=>row.wallRevision>=match.revision);
      if(!field)return [];
      const frame=fenced.find(row=>row.at>=field.at&&!row.geometryStale&&
        row.wallRevision!=null&&row.wallRevision>=match.revision);
      if(!frame)return [];
      return [{effectRevision:match.revision,fieldRevision:field.fieldRevision,wallRevision:field.wallRevision,
        fieldAppliedAt:field.at,drawnWallRevision:frame.wallRevision,frameSerial:frame.serial,frameStartedAt:frame.frameStartedAt,
        submittedAt:frame.at,fenceAt:frame.fenceAt,ms:frame.fenceAt-field.at}];
    });
    const latencyBudget=Object.fromEntries([...perKind].map(([kind,group])=>{
      const matched=[...group.values()];
      return [kind,{responseMs:stats(matched.map(m=>m.ms)),owedTicks:stats(matched.flatMap(m=>m.timing.owedTicks??[])),
        hops:Object.fromEntries(Object.keys(matched[0]?.timing.hops??{}).map(hop=>[hop,stats(matched.flatMap(m=>
          m.timing.hops[hop as keyof typeof m.timing.hops]??[]))]))}];
    }));
    this.firstVisible=firstVisible;
    const firstKind=new Map<string,Map<string,ResponseMatch>>();
    for(const match of firstVisible){
      const kind=match.effect==='removal'?'apply':match.kind==='steer'?'move':match.kind;
      const group=firstKind.get(kind)??new Map<string,ResponseMatch>();
      firstKind.set(kind,group);
      const key=`${match.slot}:${match.inputAt}`;
      if(!group.has(key)||group.get(key)!.ms>match.ms)group.set(key,match);
    }
    const firstVisibleBudget=Object.fromEntries([...firstKind].map(([kind,group])=>{
      const matched=[...group.values()];
      return [kind,{responseMs:stats(matched.map(m=>m.ms)),
        hops:Object.fromEntries(Object.keys(matched[0]?.timing.hops??{}).map(hop=>[hop,stats(matched.flatMap(m=>
          m.timing.hops[hop as keyof typeof m.timing.hops]??[]))]))}];
    }));
    const firstContact=poses.find(({pose})=>pose.slots.right?.contact);
    return {inputs:rows.length,measured:response.length,commands:goals.length,matches,firstVisible,fieldOrCard,engineResponse,drawnTool,firstVisibleBudget,commandEvidence,latencyBudget,
      cutToVisibleMs:{...stats(cutDisplay.map(row=>row.ms)),matchedCuts:cuts.length},cutDisplay,
      firstRightContact:firstContact?{revision:firstContact.pose.quantum,at:firstContact.at}:null,
      responseMs:{p50:quantile(response,.5),p95:quantile(response,.95),max:response.reduce<number|null>((max,ms)=>Math.max(max??0,ms),null)},
      unmatched:rows.filter(r=>r.ms===null).map(({command:s,reason})=>({seq:s.seq,command:s.goal?.kind??s.command,slot:s.slot,reason})),
      displayFps:span(fenced.map(f=>({at:f.fenceAt})))?(fenced.length-1)/span(fenced.map(f=>({at:f.fenceAt}))):null,
      tickRate:span(poses)?ticks/span(poses):null,
      simulatedOverWall:span(poses)?(poses.at(-1)!.pose.simulatedS-poses[0].pose.simulatedS)/span(poses):null,
      staleGeometry:{frames:stale,of:fenced.length,unsettled,maxWaitMs:staleMs}};
  }
}

// --- controls -> goals ----------------------------------------------------------------------------------------------
type Intent=import('./surgical-live-loop').LiveIntent;
type Action=import('./surgical-types').SurgicalAction;
const slotOf=(slot:string):EpisodeSlot|null=>slot==='left'||slot==='right'?slot:null;
const poseOf=(pose:{position:number[];quaternion:number[]}):EpisodePose=>({position:[pose.position[0],pose.position[1],pose.position[2]],
  quaternion:[pose.quaternion[0],pose.quaternion[1],pose.quaternion[2],pose.quaternion[3]]});
/** The goal of a held manipulation input (live-manipulation.ts steerIntent): a requested pose is a `move` toward it
 * (applying when the act key is held), an act without motion an `apply` until released. A suction gesture
 * moves with the instrument's persistent activation;
 * no goal (null) when the hand holds still. Undefined: not a goal of this episode. */
export function goalOfIntent(intent:Intent):EpisodeGoal|null|undefined{
  const slot=slotOf(intent.slot);
  if(!slot)return undefined;
  const parameters=intent.parameters??{};
  const suction=intent.kind==='grip';
  if(!suction&&intent.kind!=='steer'&&intent.kind!=='pose')return undefined;
  if(intent.stroke)return {kind:'move',slot,stroke:intent.stroke,apply:true,parameters,
    ...(intent.speedMmPerSecond!==undefined?{speedMmPerSecond:intent.speedMmPerSecond}:{}),
    ...(intent.angularDegPerSecond!==undefined?{angularDegPerSecond:intent.angularDegPerSecond}:{})};
  if(intent.velocityMmPerSecond)return {kind:'steer',slot,velocityMmPerSecond:intent.velocityMmPerSecond,
    speedMmPerSecond:intent.speedMmPerSecond,apply:!suction&&!!intent.apply,parameters};
  if(intent.target&&!intent.holdPosition)return {kind:'move',slot,pose:poseOf(intent.target),apply:!suction&&!!intent.apply,parameters,
    ...(intent.speedMmPerSecond!==undefined?{speedMmPerSecond:intent.speedMmPerSecond}:{}),
    ...(intent.angularDegPerSecond!==undefined?{angularDegPerSecond:intent.angularDegPerSecond}:{}),
    ...(intent.pivot?{pivot:[intent.pivot[0],intent.pivot[1],intent.pivot[2]] as [number,number,number]}:{})};
  return !suction&&intent.apply?{kind:'apply',slot,parameters}:null;
}

export function suctionGripTransition(slot:EpisodeSlot,parameters:Record<string,number>,active:boolean):EpisodeGoal{
  return active?{kind:'activate',slot,parameters}:{kind:'deactivate',slot};
}
/** The goal of a practice step (SurgicalPanel controls) while an episode runs; undefined: not a goal (the request
 * then stops the episode first, as the bridge does for any other request). */
export function goalOfLiveControl(action:Pick<Action,'operation'|'slot'|'instrument'|'pose'|'path'|'parameters'>):EpisodeGoal|undefined{
  const slot=slotOf(action.slot),parameters=action.parameters??{},path=action.path??[];
  if(!slot||path.length>1||(action.pose&&path.length))return undefined;
  const pose=action.pose??path[0];
  if(pose&&action.operation!=='move'&&action.operation!=='place')return undefined;
  switch(action.operation){
    case 'exchange':return action.instrument?{kind:'exchange',slot,instrument:action.instrument}:undefined;
    case 'activate':case 'deactivate':case 'hold':case 'release':return {kind:action.operation,slot,parameters};
    case 'withdraw':return {kind:'withdraw',slot};
    case 'place':case 'move':return pose?{kind:action.operation,slot,pose:poseOf(pose),parameters}:undefined;
    default:return undefined;
  }
}

export function goalOfAction(action:Action,rate=40):EpisodeGoal|undefined{
  if(Object.keys(action).some(key=>!['operation','slot','instrument','pose','path','parameters','duration'].includes(key)))return undefined;
  const ticks=action.duration*rate;
  if(!Number.isFinite(ticks)||ticks<1||Math.abs(ticks-Math.round(ticks))>1e-8)return undefined;
  if(action.operation==='apply'){
    const slot=slotOf(action.slot);
    if(slot&&!action.pose&&!action.path?.length&&action.duration<=3600)
      return {kind:'apply',slot,parameters:action.parameters??{},seconds:action.duration};
    return undefined;
  }
  if(Math.round(ticks)!==1||action.operation==='move'||action.operation==='withdraw')return undefined;
  return goalOfLiveControl(action);
}

export const isSafetyTransition=(kind:string|undefined)=>kind==='deactivate'||kind==='release';

/** Operator text of a goal event's outcome class (never the developer reason, which can name the material met). */
export function episodeOutcomeText(event:{goal:string;status:string;outcomeClass:string|null}){
  // A Frazier hold that the engine could not take is shown from the outcome, never assumed formed.
  if((isSafetyTransition(event.goal)||event.goal==='activate')&&['refused','replaced','cancelled'].includes(event.status)){
    const label=event.goal==='deactivate'?'Deactivation':event.goal==='activate'?'Activation':'Release';
    return `${label} ${event.status}. Movement held.`;
  }
  if(event.status==='cancelled'||event.status==='replaced')return null;
  const detail=({'accepted':'Accepted.','contact-stop':'Stopped at contact.','contact-limit':'Contact limit reached.','cutting-dwell':'Cutting dwell.',
    'refused-tool':'Refused: instrument state.','refused-workspace':'Refused: outside the workspace.','refused-guard':'Refused by a guard.',
    'engine-limit':'Engine limit.','refused-other':'Refused.'} as Record<string,string|null>)[event.outcomeClass??'']??(event.status==='refused'?'Refused.':null);
  return event.goal==='hold'&&(event.status!=='done'||event.outcomeClass!=='accepted') ? 'No purchase. '+(detail??'') : detail;
}

// --- the displayed view of an episode -------------------------------------------------------------------------------
const FIELD_PIAL=1,FIELD_REMOVED=2,FIELD_MOVED=3,FIELD_DEFORMATION=4,FIELD_FLUID=5;
/** The native world's families (FIELD ids 8 to 24, docs/episode-stream-contract.md): each reaches the view under its
 * native name as `NativeRows` (ascending keys and their rows, a read-only snapshot the renderer may keep). */
export const nativeFamilyFields=[[8,'fluidSpeciesV1'],[9,'woundsV1'],[10,'coagulationV1'],[11,'rigidBodies'],
  [12,'detachedCells'],[13,'temperatureV1'],[14,'fluidLedgerV1'],[15,'injuryV1'],[16,'releasedInstrumentsV1'],
  [17,'bodyCellsV1'],[18,'crumbsV1'],[19,'looseLedgerV1'],[20,'startIslandsV1'],[21,'staysV1'],[22,'softNodesV1'],[23,'softPiecesV1'],[24,'cutLinksV1']] as const;
export interface NativeRows {keys:Int32Array;rows:Float64Array|Uint32Array;width:number}
export const episodeStaleFields={
  materialBoundaryV1:'Cavity wall', cusaV4:'Sub-cell removal', vesselBleedingV1:'Bleeding', fluidBodiesV2:'Fluid bodies',
  displayFieldPoolsV1:'Fluid pools',thermal:'Thermal effects',cuts:'Cuts and cut edges', fragments:'Fragments',
  operativeExposureV1:'Exposure bodies',operatorObservationV1:'Operator observations',fieldFilmSupportV1:'Fluid film support',
  cutBoundaryTransportV1:'Cut wall transport',sourceVacancyV1:'Source vacancy',brainShiftV1:'Brain shift',contact:'Contact geometry',
  moved:'Moved tissue',sourcePialBoundaryV1:'Pial positions',removed:'Removed cells',fluid:'Free fluid',deformation:'Local deformation',
  originalTargetResidualMm3:'Checkpoint target accounting',surgicalInjuryV1:'Checkpoint injury accounting',metrics:'Checkpoint metrics',
  sources:'Fluid sources',vesselLumenV1:'Vessel lumen',vesselWounds:'Vessel wounds',
} as const;
export const episodeBinaryViewFields:Readonly<Record<number,string>>={
  [FIELD_PIAL]:'sourcePialBoundaryV1',[FIELD_REMOVED]:'removed',[FIELD_MOVED]:'moved',
  [FIELD_DEFORMATION]:'deformation',[FIELD_FLUID]:'fluid',6:'materialBoundaryV1',
  ...Object.fromEntries(nativeFamilyFields.map(([field,name])=>[field,name])),
};
export interface EpisodeWallStatus {episodeId:string;fieldRevision:number;wallRevision:number|null;ageTicks:number|null;pending:boolean}
export interface EpisodeSlotGeometry {
  slots:Record<string,{slot:import('./surgical-types').SurgicalSlot;revision:number}>;
  pending:readonly string[];
}
export interface EpisodeDisplay {episodeId:string;revision:number;poseRevision:number|null;elapsedSeconds:number|null;stale:(keyof typeof episodeStaleFields)[];
  corticalRevision?:number;
  fieldRevisions:Record<string,number>;slotGeometryPending:readonly string[];slotGeometryRevisions:Record<string,number>;
  hands:Record<string,{grip:boolean;held:boolean;placed?:boolean;reactionN?:number;contact:boolean;contactLimited:boolean;outcomeClass:string|null}>}
const drawnEpisodeFields = ['sourcePialBoundaryV1','removed','moved','deformation','materialBoundaryV1',...corticalJsonFields];
/** POSE may run ahead of the FIELD cadence. A received geometry revision must be installed before drawing tools. */
export function episodeGeometryPending(installed:EpisodeDisplay|undefined,demand:EpisodeDisplay|null){
  if(!demand)return false;
  const revisions=installed?.episodeId===demand.episodeId?installed.fieldRevisions:{};
  return drawnEpisodeFields.some(field=>(demand.fieldRevisions[field]??0)>(revisions[field]??0));
}
const episodeJsonFields=new Set(['displayFieldPoolsV1','fluidBodiesV2','vesselBleedingV1','vesselLumenV1','sources','vesselWounds',
  'fragments','thermal','bipolarThermalV1','cuts','cutEdges','transectedEdges','flapComponents','separatedAttachments','cutBoundaryTransportV1','operativeExposureV1']);

/** The ordered JSON lane edits each field independently. Its revisions are never binary FIELD bases. */
export class EpisodeViewFields {
  readonly fields:Record<string,unknown>={};
  readonly revisions:Record<string,number>={};
  take(event:Record<string,unknown>){
    const {name,revision}=event;
    if(typeof name!=='string'||!episodeJsonFields.has(name))return false;
    if(typeof revision!=='number'||!Number.isSafeInteger(revision)||revision<0)return fail('view field revision');
    if(Object.hasOwn(this.revisions,name)&&revision<=this.revisions[name])return false;
    const value=Object.hasOwn(event,'value'),patch=Object.hasOwn(event,'patch'),absent=event.absent===true;
    if(Number(value)+Number(patch)+Number(absent)!==1)return fail('view field body');
    if(patch&&!Object.hasOwn(this.fields,name))return fail('view field patch base');
    this.fields[name]=value?event.value:patch?applyViewPatch(this.fields[name],event.patch,name):undefined;
    this.revisions[name]=revision;
    return true;
  }
}
export interface EpisodeInstruments {
  catalog:SurgicalTool[];
  defaults:Record<string,Record<string,number>>;
  slots:Record<string,{instrument:string;parameters:Record<string,number>}>;
}
const object=(value:unknown):Record<string,unknown>|null=>value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:null;
const numbers=(value:unknown)=>Object.fromEntries(Object.entries(object(value)??{}).flatMap(([key,n])=>
  typeof n==='number'&&Number.isFinite(n)?[[key,n]]:[])) as Record<string,number>;

/** Bind the episode catalogue and default/initial parameters from the started event. */
export function episodeInstruments(started:Record<string,unknown>,fallback:readonly SurgicalTool[]):EpisodeInstruments|undefined{
  const instruments=object(started.instruments);
  if(!instruments)return;
  const result:EpisodeInstruments={catalog:[],defaults:{},slots:{}};
  for(const [id,value] of Object.entries(instruments)){
    const wire=object(value);
    if(!wire||wire.id!==id||typeof wire.name!=='string'||typeof wire.radiusMm!=='number')fail('instrument catalogue');
    const tool={...fallback.find(t=>t.id===id),...wire} as unknown as SurgicalTool;
    const defaults=numbers(wire?.defaultParameters);
    const parameters={...tool.parameters};
    for(const [key,range] of Object.entries(object(wire?.parameterLimits)??{})){
      if(Array.isArray(range)&&range.length===2&&range.every(Number.isFinite)&&Number.isFinite(defaults[key])){
        parameters[key]={...parameters[key],min:range[0],max:range[1],default:defaults[key]};
      }
    }
    result.catalog.push({...tool,parameters});
    result.defaults[id]=defaults;
  }
  for(const [name,value] of Object.entries(object(started.slots)??{})){
    const wire=object(value);
    if(wire&&typeof wire.instrument==='string')result.slots[name]={instrument:wire.instrument,parameters:numbers(wire.parameters)};
  }
  return result;
}
const PIAL_VIEW='sourcePialBoundaryV1',PIAL_ROWS='positionsByVertexLE';
const base64=(bytes:Uint8Array)=>{let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s);};
const unbase64=(text:string)=>{const raw=atob(text),out=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)out[i]=raw.charCodeAt(i);return out;};
const packetRows=new WeakMap<object,Uint32Array>();
/** The packet's rows (vertex id, x, y, z bits) with the stream's band rows over them, ascending by vertex id as the
 * packet requires (operative-source-surfaces.ts sharedPialMoves): absolute positions, so a stream row replaces the
 * start view's row of the same vertex and the start view's other moved vertices are kept. */
function pialRows(packet:Record<string,unknown>,rows:Uint32Array){
  let start=packetRows.get(packet);
  if(!start){const bytes=typeof packet[PIAL_ROWS]==='string'?unbase64(packet[PIAL_ROWS] as string):new Uint8Array(0);
    start=new Uint32Array(bytes.buffer,0,bytes.length>>2);packetRows.set(packet,start);}
  const at=new Map<number,number>();
  for(let r=0;r<start.length;r+=4)at.set(start[r],-1-r);
  for(let r=0;r<rows.length;r+=4)at.set(rows[r],r);
  const ids=[...at.keys()].sort((x,y)=>x-y),out=new Uint32Array(4*ids.length);
  ids.forEach((id,i)=>{const r=at.get(id)!,src=r<0?start!:rows,o=r<0?-1-r:r;out.set(src.subarray(o,o+4),4*i);});
  return base64(new Uint8Array(out.buffer));
}

export type EpisodeWall = Omit<MaterialBoundaryView,'rows'|'bandDigest'> & {
  wallLayout:'material-mask-v1'|'label-wall-v1';wallRowWords:number;declaration:{materialBoundary:string}
};
export function episodeWall(value:unknown):EpisodeWall|undefined{
  if(value===undefined||value===null)return;
  const meta=object(value),n=meta?.subSamplesPerAxis;
  if(!meta||typeof n!=='number'||!Number.isSafeInteger(n)||n<=0||n>8||n**3%4||
    meta.wordBits!==32||!(meta.wallLayout==='material-mask-v1'||meta.wallLayout==='label-wall-v1')||
    typeof meta.pialDistanceQuantumMm!=='number'||!Number.isFinite(meta.pialDistanceQuantumMm)||meta.pialDistanceQuantumMm<=0||
    object(meta.declaration)?.materialBoundary!==meta.materialBoundary)return fail('wall metadata');
  const sampleWords=n**3/4,maskWords=Math.ceil(n**3/32);
  const width=meta.wallLayout==='label-wall-v1'?1+3*sampleWords:1+maskWords+2*sampleWords;
  if(width!==meta.wallRowWords)return fail('wall width');
  return meta as unknown as EpisodeWall;
}

// Keep this getter outside view(). Its closure must not share that method's
// context with the comparison against `last`: each old view can own a full
// keyed wall. A late reader needs only this revision and the static metadata.
function lazyNativeWall(meta:EpisodeWall,buffer:FieldBuffer,digest:string):MaterialBoundaryView{
  const {wallRowWords,wallLayout,...packet}=meta;
  let full:MaterialBoundaryRow[]|undefined;
  const view={...packet,bandDigest:digest,
    get rows(){return full??=new EpisodeMaterialWall(meta).view(buffer,digest).rows;}};
  lazyWalls.set(view,buffer);
  return view;
}
const lazyWalls=new WeakMap<MaterialBoundaryView,FieldBuffer>();
/** The cells a material-mask wall holds in part, read without decoding the rows of an engine-built one. */
export function maskedCells(wall:MaterialBoundaryView):number[]{
  const buffer=lazyWalls.get(wall),out:number[]=[];
  if(!buffer){
    for(const [key,,mask] of wall.rows)if(key>=0&&Array.isArray(mask))out.push(key);
    return out;
  }
  for(let i=0;i<buffer.rows;i++)if(buffer.keys![i]>=0&&!(buffer.data[i*buffer.width]&65536))out.push(buffer.keys![i]);
  return out;
}

/** Keyed wall rows on the binary lane. The wall's own revision identifies the captured geometry. */
export class EpisodeMaterialWall {
  private last:{buffer:FieldBuffer;rows?:MaterialBoundaryRow[];digest:string;view:MaterialBoundaryView}|null=null;
  private readonly meta:EpisodeWall;
  constructor(meta:EpisodeWall){this.meta=meta;}
  view(buffer:FieldBuffer,digest:string):MaterialBoundaryView{
    const last=this.last;
    if(last?.buffer===buffer){
      if(last.digest===digest)return last.view;
      last.digest=digest;
      return last.view={...last.view,bandDigest:digest};
    }
    const {wallRowWords:width,wallLayout,subSamplesPerAxis:n,...staticPacket}=this.meta;
    const layout=wallLayout==='label-wall-v1',samples=n**3,words=samples/4,maskWords=Math.ceil(samples/32);
    if(buffer.field!==FIELD_MATERIAL_WALL||buffer.width!==width||!(buffer.data instanceof Uint32Array)||!buffer.keys)
      return fail('wall buffer');
    const rec=wallRecords.get(buffer);
    if(staticPacket.nativeCutFront&&!layout&&last&&rec&&rec.base===last.buffer.revision){
      const meta=this.meta,deleted=new Set(rec.deleted),drop=Array.from(deleted);
      const delta=new EpisodeMaterialWall(meta).view({field:buffer.field,width,revision:rec.revision,
        rows:rec.keys!.length,data:rec.data!,keys:rec.keys!},digest);
      const set=delta.rows.filter(r=>!deleted.has(r[0]));
      let view:MaterialBoundaryView;
      if(orderedMasks.has(buffer)){
        // Keep an immutable row index for late readers. Share unchanged rows
        // directly, so this view retains neither a raw mask nor an older view.
        const prior=last.view.rows,rows=new Array<MaterialBoundaryRow>(buffer.rows);
        let old=0,edit=0;
        for(let i=0;i<buffer.rows;i++){
          const key=buffer.keys[i];
          if(set[edit]?.[0]===key)rows[i]=set[edit++];
          else{
            while(old<prior.length&&prior[old][0]<key)old++;
            if(prior[old]?.[0]!==key)return fail('wall key');
            rows[i]=prior[old++];
          }
        }
        view={...staticPacket,subSamplesPerAxis:n,bandDigest:digest,rows};
      }else view=lazyNativeWall(meta,buffer,digest);
      nativeBandEdits.set(view,{base:last.digest,rows:buffer.rows,set,drop});
      this.last={buffer,digest,view};
      return view;
    }
    const rows:MaterialBoundaryRow[]=[];
    const {keys,data}=buffer;
    const bytes=new Uint8Array(samples);
    const encode=(at:number)=>{
      for(let i=0;i<words;i++){
        const v=data[at+i];
        bytes.set([v&255,v>>>8&255,v>>>16&255,v>>>24],4*i);
      }
      return base64(bytes);
    };
    let prior=0;
    for(let i=0;i<buffer.rows;i++){
      const key=keys[i],at=i*width,flags=data[at],label=flags&65535;
      if(last?.buffer.keys&&last.rows&&!orderedMasks.has(last.buffer)){
        while(prior<last.rows.length&&last.buffer.keys[prior]<key)prior++;
        if(prior<last.rows.length&&last.buffer.keys[prior]===key&&
          data.subarray(at,at+width).every((value,k)=>value===last.buffer.data[prior*width+k])){
          rows.push(last.rows[prior]);
          continue;
        }
      }
      if(layout)rows.push([key,label,!!(flags&65536),flags&131072?null:encode(at+1),
        flags&262144?null:encode(at+1+words),flags&524288?null:encode(at+1+2*words)]);
      else{
        const legacy:MaterialBoundaryRow=[key,label,flags&65536?null:Array.from(data.subarray(at+1,at+1+maskWords)),
          flags&131072?null:encode(at+1+maskWords)];
        if(staticPacket.materialBoundary!=='pia-clipped-v1')legacy.push(flags&262144?null:encode(at+1+maskWords+words));
        rows.push(legacy);
      }
    }
    const view={...staticPacket,subSamplesPerAxis:n,bandDigest:digest,rows};
    this.last={buffer,rows,digest,view};
    return view;
  }
}
/** The fields of a view the episode's records stand for (exactly the values the view would hold), for the records
 * `changed` names; the pial packet keeps the base view's packet with the band rows as its rows (vertex id and float32
 * voxel position; rest positions for band vertices that did not move are the source positions). */
export function episodeViewFields(buffers:ReadonlyMap<number,FieldBuffer>,changed:readonly number[],pialPacket?:Record<string,unknown>,
  sparsePial=false,pialRecord?:FieldRecord|null,priorDeformation?:Record<string,[number,number,number]>){
  const out:Record<string,unknown>={};
  for(const field of new Set(changed)){
    const started=performance.now();
    const b=buffers.get(field);
    const live=b?b.data.subarray(0,b.rows*b.width):null;
    if(field===FIELD_REMOVED)out.removed=b?Array.from(b.keys!.subarray(0,b.rows)):[];
    else if(field===FIELD_MOVED){const m:Array<[number,number]>=[];if(live)for(let i=0;i<b!.rows;i++)m.push([live[2*i],live[2*i+1]]);out.moved=m;}
    else if(b?.keys&&orderedFamilySnapshots.has(b)&&b.data instanceof Float64Array&&field===FIELD_DEFORMATION){
      const prior=vectorRows(priorDeformation),rows=new VectorRows(b.keys,b.data,prior);
      out.deformation=rows.record();
      measureEpisodeField('deformation-rows',started,{family:field,rows:b.rows,changed:rows.changed(prior)});
    }
    else if(b?.keys&&orderedFamilySnapshots.has(b)&&b.data instanceof Float64Array&&field===FIELD_FLUID){
      out.fluid=fluidRecord(b.keys,b.data);
    }
    else if(field===FIELD_DEFORMATION){
      const d:Record<string,[number,number,number]>={};
      let fresh=0;
      if(b)for(let i=0;i<b.rows;i++){
        const key=b.keys![i],x=live![3*i],y=live![3*i+1],z=live![3*i+2];
        const old=priorDeformation?.[key];
        if(old&&Object.is(old[0],x)&&Object.is(old[1],y)&&Object.is(old[2],z))d[key]=old;
        else{d[key]=[x,y,z];fresh++;}
      }
      out.deformation=d;
      measureEpisodeField('deformation-rows',started,{family:field,rows:b?.rows,changed:fresh});
    }
    else if(field===FIELD_FLUID){const f:Record<string,number>={};if(b)for(let i=0;i<b.rows;i++)f[String(b.keys![i])]=live![i];out.fluid=f;}
    else if(nativeFamilyFields.some(([id])=>id===field)){
      const name=nativeFamilyFields.find(([id])=>id===field)![1];
      const share=b&&orderedFamilySnapshots.has(b);
      out[name]=b?{keys:share?b.keys!:b.keys!.slice(0,b.rows),
        rows:(share?b.data:live!.slice()) as Float64Array|Uint32Array,width:b.width} satisfies NativeRows:undefined;
    }
    else if(field===FIELD_PIAL&&pialPacket&&(live||sparsePial)){
      if(pialRecord!==undefined){
        const data=live as Uint32Array|null;
        const ranges=pialRecord?.op===RECORD_RANGES&&pialRecord.revision===b?.revision?pialRecord.ranges:undefined;
        out[PIAL_VIEW]={...pialPacket,episodeRows:{data:data??new Uint32Array(0),sparse:sparsePial,revision:b?.revision??0,
          ranges,base:ranges?pialRecord?.base:undefined}};
      }else{
        const positions=sparsePial?(live?base64(new Uint8Array(live.buffer,live.byteOffset,live.byteLength)):''):pialRows(pialPacket,live as Uint32Array);
        out[PIAL_VIEW]={...pialPacket,[PIAL_ROWS]:positions};
      }
    }
    measureEpisodeField('view-field-overlay',started,{family:field,rows:b?.rows,bytes:live?.byteLength});
  }
  return out;
}
/** The view drawn for an episode: the view at its start with the fields its records carry and the hands of the
 * newest POSE. Fields the stream does not carry yet (the cavity wall of the material field, bleeding, fluid bodies,
 * thermal, cuts) stay those of the start view: `episodeDisplay.stale` names them. `stateId` is a display identity
 * (`episode:<id>:<revision>`); canonical ids arrive at commits. */
export function episodeView<V extends {stateId:string;slots:Record<string,{instrument:string;position:number[];quaternion:number[];
  active?:boolean;inserted?:boolean;parameters?:Record<string,number>}>}>(
  base:V,fields:Record<string,unknown>,pose:AcceptedPose|null,episodeId:string,revision:number,instruments?:EpisodeInstruments,
  fieldRevisions:Record<string,number>={},displaySerial?:number,geometry?:EpisodeSlotGeometry,
  corticalRevision?:number):V&{episodeDisplay:EpisodeDisplay}{
  const slots={...base.slots};
  if(pose)for(const [name,slot] of Object.entries(pose.slots)){
    const held=slots[name];
    if(!held)continue;
    const descriptor=geometry?.slots[name]?.slot;
    const confirmed=descriptor?.instrument===slot.instrument?descriptor:undefined;
    const original=instruments?.slots[name];
    const useStart=held.instrument===slot.instrument&&!geometry?.pending.includes(name)&&!confirmed;
    const parameters=confirmed?.parameters??(instruments?{...instruments.defaults[slot.instrument],
      ...(useStart&&original?.instrument===slot.instrument?original.parameters:{})}:useStart?held.parameters:{});
    slots[name]={...(confirmed??(useStart?held:{grip:[]})),parameters,instrument:slot.instrument,position:[...slot.position],
      quaternion:[...slot.quaternion],active:slot.active,inserted:slot.inserted,
      ...(slot.driven===undefined?{}:{jawOpeningMm:slot.jawOpeningMm,driven:slot.driven})};
  }
  const stale=(Object.keys(episodeStaleFields) as EpisodeDisplay['stale']).filter(name=>!(name in fields)&&(name in base||name==='fragments'));
  return {...base,...fields,...(instruments?{catalog:instruments.catalog}:{}),slots,...(pose?.left?{leftInstruments:pose.left}:{}),
    stateId:`episode:${episodeId}:${revision}`+(displaySerial===undefined?'':`:${displaySerial}`),
    episodeDisplay:{episodeId,revision,poseRevision:pose?.quantum??null,
      ...(corticalRevision===undefined?{}:{corticalRevision}),
      elapsedSeconds:pose&&Number.isFinite(pose.elapsedSeconds)?pose.elapsedSeconds:null,
      fieldRevisions:{...Object.fromEntries(stale.map(name=>[name,0])),...fieldRevisions},stale,
      slotGeometryPending:geometry?.pending??[],slotGeometryRevisions:Object.fromEntries(Object.keys(slots).map(name=>[name,geometry?.slots[name]?.revision??0])),
      hands:Object.fromEntries(Object.entries(pose?.slots??{}).map(([name,slot])=>[name,{grip:slot.grip,held:slot.held,...(slot.reactionN===undefined?{}:{reactionN:slot.reactionN}),...(slot.placed?{placed:true}:{}),contact:slot.contact,
        contactLimited:slot.contactLimited===true,outcomeClass:slot.outcomeClass??null}]))}};
}
