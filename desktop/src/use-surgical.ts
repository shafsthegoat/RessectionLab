import {checkPracticeReceipt,matchesPracticeParent,matchesResumedState,practiceStartIssue,practiceViewportMode} from './practice-input.ts';
import {openingTarget,parseIncisionLine,targetBringPlan} from './sandbox-line.ts';
import type {OpeningPlan} from './sandbox-line.ts';
import {behindText} from './sandbox.ts';
import {sameReachStart,type ReachFocus,type ReachInspection} from './sandbox-reach.ts';
import {unassisted,unassistedContacts,unassistedNames,unassistedWords} from './field-display.ts';
import {strokeCard,answersAppliedTool,arrivalText,contactAskNeeded,spaceOffered,restedMs,contactList,contactText,stoppedOnWords,estimatedWords,regionWords,workingSpaceText,measuringText,notMeasuredText,forgetWorking,markPointed,siteFailure,bringLimits,bringWithApproaches,siteOutcome,siteQuestion,changeTool,effectNote,goalNote,HandJaws,HandNotes,heldWhat,holdEndText,keepEngineFault,matchesResetBaseline,restContactNote,overloadCells,overloadNotice,handOverload,handRotaryInjury,planBring,plannedOpeningSite,workingPoint,sandboxAutoStart,sandboxBaselineOf,sandboxEngineStopped,SandboxLifecycle,sandboxWaits,SessionClock,sandboxStatus,shaftAxis,toolMoved,withinMs} from './sandbox.ts';
import type {BringPlan,BringPort,GoalResult,HandNow,HandPose,SandboxBaseline,SandboxFault,SandboxInputMode,SandboxPort,ToolChangePort,ToolChangeStage} from './sandbox.ts';
import {fieldView,surfaceAhead,surfaceAlong} from './sandbox-probe.ts';
import {switchReferencePaths,useReference} from './viewer/referencePaths.ts';
import {placeHandsTool} from './hands-placement.ts';
import {cranialRecordedOverlay} from './cranial-recorded-geometry.ts';
import {cranialGenerationIssue} from './cranial-workflow-data.ts';
import {planningOverlayForView} from './interactive-planning-data.ts';
import type {InteractivePlanningOverlay} from './interactive-planning-data';
import {startTransition,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {flushSync} from 'react-dom';
import {measureEpisodeField} from './viewer/episodeFieldTiming.ts';
import {nativeResetBands,materialBoundaryOf} from './viewer/materialBoundarySurface.ts';
import type {ViewerVolume} from './viewer/contracts';
import type {Point3} from './viewer/coordinates';
import {SurgicalRequestQueue} from './surgical-request-queue.ts';
import {sameNativeControls,SurgicalDisplayAdmission} from './surgical-display-admission.ts';
import {nativeFirstSurface} from './viewer/referencePaths.ts';
import {engineWalls} from './viewer/nativeWallRecord.ts';
import {FullCaseComputation} from './full-case-computation.ts';
import {boundFullCaseReadiness,fullCaseScenarioAvailable} from './full-case-readiness.ts';
import {checkedPrefixResponse,checkedPrefixWireResponse,checkedPrefixStartMode,frameCommand,prefixCommand,reconstructedPrefix,replayAuthorityKey,surgicalAuthorityIssue} from './surgical-authority.ts';
import {SurgicalTimelineStream} from './surgical-timeline-stream.ts';
import {SurgicalViewDeltaStore,surgicalViewChange} from './surgical-view-delta.ts';
import {checkedLiveEndpoint,liveLoopDisplayIntervalSeconds,liveLoopMaxSeconds,liveLoopQuantumSeconds,liveState,needsLiveEndpointInspection} from './surgical-live-loop.ts';
import type {LiveEvent,LiveIntent,LiveLoopOptions,LiveLoopSummary} from './surgical-live-loop';
import {FieldStreamDecoder,LIVE_STREAM_SCHEMA_CHECK,decodePose,acceptedEventSlots} from './surgical-state-stream.ts';
import type {AcceptedPose,FieldArrays,StopBody,StreamFrame} from './surgical-state-stream';
import {SurgicalComparisonContext} from './surgical-comparison-context.ts';
import {EpisodeRun} from './surgical-episode-run.ts';
import {namedNow,stopNote} from './sandbox-touch.ts';
import type {EpisodeApi,EpisodeGoalEvent,EpisodeSummary} from './surgical-episode-run';
import {episodeGeometryPending,episodeOutcomeText,goalOfAction,goalOfIntent,suctionGripTransition} from './surgical-episode.ts';
import type {EpisodeGoal,EpisodeSlot} from './surgical-episode';
import {PointerFollower,type LinkedPointerReading} from './pointer-reading.ts';
import {SurgicalReplayPrefetch} from './surgical-replay-prefetch.ts';
import type {SurgicalReplaySelection} from './surgical-replay-prefetch';
import {checkedSurgicalPlayback,checkedSurgicalPlaybackWire,nextSurgicalPlaybackFrame,surgicalCursorCommand,updatesEditableSurgicalCursor} from './surgical-playback.ts';
import {modeledVolume} from './modeled-volume.ts';
import {cusaActionParameters,suctionActionParameters,suctionGripAvailable} from './cusa-research.ts';
export {modeledVolume} from './modeled-volume.ts';
import type {SurgicalAction,SurgicalOutcome,SurgicalApi,SurgicalPose,SurgicalRegion,SurgicalResponse,SurgicalView,SurgicalInteraction} from './surgical-types';

type PracticeStepRequest = {origin:SurgicalResponse;signal?:AbortSignal;receipt:SurgicalResponse|null};
// A running live loop (surgical-live-loop.ts): its id, the newest input sequence number sent, and the shown state
// waiting for the viewer's admission (acknowledged to the sidecar when it is admitted).
type LiveLoopRun = {id:string;seq:number;caseHash:string;source:ViewerVolume;generation:number;api:Partial<SurgicalApi>;intentKind:LiveIntent['kind'];slot:string;
  signal?:AbortSignal;released:boolean;finished:boolean;streamFailed:boolean;fencedQuantum?:number;gripCells?:number[];
  awaiting:{view:SurgicalView;token:string;quantum:number}|null;
  // Binary state stream (surgical-state-stream.ts): the FIELD decoder and the accepted poses by quantum.
  fields?:FieldStreamDecoder;poses?:Map<number,AcceptedPose>;decodeMs?:number};
// A running persistent episode (stepping revision 3, surgical-episode-run.ts): the practice state it started from, and
// the held gestures of LiveManipulation it serves (by the gesture's abort signal).
type EpisodeOwner = {run:EpisodeRun;goalWaits:Set<()=>void>;source:ViewerVolume;generation:number;origin:SurgicalResponse;ended:Promise<void>;
  /** A reset or an ended Sandbox is replacing this episode's state: its endpoint is not inspected or shown. */
  discarded?:boolean;
  // A unit window preserves every view. Separate FIELD lanes need only the newest successor.
  units?:Array<{view:SurgicalView;at:number}>;
  drawing?:SurgicalView; queued?:{view:SurgicalView;at:number};
  endpoint?:{response:SurgicalResponse;settle:(shown:boolean)=>void};
  gestures:Map<AbortSignal,{slot:EpisodeSlot;end:(reason:string,inputAt?:number)=>void;finish:(event:EpisodeGoalEvent|null)=>void;
    /** Ended from outside its own control (another command of the hand, a lifecycle step): nothing more of it is sent. */ over?:boolean}>};
export interface EpisodeStatus {episodeId:string;message:string|null;behind:boolean;
  /** The warning of a simulation that is behind, while it is. */inputBehind?:string|null;
  last:{slot:string;goal:string;status:string;outcomeClass:string|null}|null;
  /** The engine's own pause state (its `paused` and `resumed` events). */
  paused?:boolean;
  /** The episode's simulated clock (since this episode started), refreshed about four times a second. */
  simulatedS?:number|null}
/** One hand's tool change in progress or the words it stopped with (docs/desktop-workflow.md, "Sandbox"). */
export interface ToolChangeStatus {stage:ToolChangeStage|null;to:string;message:string|null;
  /** The engine has not answered yet where the tool can work. */ asking?:boolean;
  /** Where the tip will stop (RAS mm), set once the engine has answered with a way in. */ arriving?:readonly number[]}
/** `false`: ordinary Rehearse. Otherwise the Sandbox mode of Rehearse, `visible` when its tab is showing. */
export type SandboxHook=false|'visible'|'away';
const liveDetail=(name:string,detail:Record<string,unknown>)=>{if(typeof document!=='undefined')document.dispatchEvent(new CustomEvent(name,{detail}));};

/** An engine sentence as the Sandbox's cards say it in the display that is up. */
function cardWords(layers:ViewerVolume['compartments']|undefined){
  const said=estimatedWords(layers);
  return unassisted()?<T extends string|null|undefined>(text:T):T=>unassistedWords(layers)(said(text)):said;
}
export function validateMapping(regions:SurgicalRegion[]):string|null {
  if(!regions.length)return 'Map at least one source region.';
  if(new Set(regions.map(r=>r.id)).size!==regions.length||new Set(regions.map(r=>r.name)).size!==regions.length)return 'Region IDs and names must be unique.';
  if(regions.some(r=>!Number.isInteger(r.id)||r.id<1||r.id>65535||!r.name||!r.material||typeof r.target!=='boolean'))return 'Each region needs a positive ID, name, material, and target choice.';
  return null;
}

/** Canonical JSON (object keys sorted; typed arrays as plain arrays) for comparing two views field by field. */
export function canonicalJson(value:unknown):string {
  if(ArrayBuffer.isView(value)&&!(value instanceof DataView))return canonicalJson(Array.from(value as unknown as ArrayLike<number>));
  if(Array.isArray(value))return '['+value.map(v=>v===undefined?'null':canonicalJson(v)).join(',')+']';
  if(value&&typeof value==='object')return '{'+Object.keys(value).filter(k=>(value as Record<string,unknown>)[k]!==undefined).sort()
    .map(k=>JSON.stringify(k)+':'+canonicalJson((value as Record<string,unknown>)[k])).join(',')+'}';
  return JSON.stringify(value)??'null';
}
/** Per top-level field of two views: equal or not, with the SHA-256 of each canonical form. */
export async function viewFieldDigests(a:Record<string,unknown>,b:Record<string,unknown>){
  const sha=async(text:string)=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))),x=>x.toString(16).padStart(2,'0')).join('');
  const out:Record<string,{equal:boolean;held:string|null;json:string|null}>={};
  for(const name of [...new Set([...Object.keys(a),...Object.keys(b)])].sort()){
    const ha=name in a?await sha(canonicalJson(a[name])):null,hb=name in b?await sha(canonicalJson(b[name])):null;
    out[name]={equal:ha===hb,held:ha,json:hb};
  }
  return out;
}

export function useSurgical(source:ViewerVolume|null,api:Partial<SurgicalApi>|null,enabled:boolean,initialArchivePreview=false,recordingOnly=false,initialPrepared=false,sandbox:SandboxHook=false,plan:OpeningPlan|null=null){
  const preparedSource=useRef<ViewerVolume|null>(null),plainResume=useRef<ViewerVolume|null>(null);
  const [published,setResult]=useState<SurgicalResponse|null>(null),[requestPending,setPending]=useState(false),[error,setError]=useState<string|null>(null);
  const [reachFocus,setReach]=useState<ReachFocus|null>(null);
  const [replayRequestPending,setReplayPending]=useState(false);
  const replayPendingLease=useRef<number|null>(null);
  const [requested,setDesiredResult]=useState<SurgicalResponse|null>(null),[desiredPreview,setDesiredPreview]=useState<SurgicalView|null>(null);
  // The renderer owns pose-rate updates. A render for any other reason
  // reads the latest requested and fenced views, each on its own base.
  type Overlay={base:SurgicalResponse|null;value:SurgicalResponse};
  const acceptedMotion=useRef<Overlay|null>(null),pendingMotion=useRef<Overlay|null>(null);
  const motion=useRef<((next:SurgicalResponse)=>boolean)|null>(null);
  const result=acceptedMotion.current?.base===published?acceptedMotion.current.value:published;
  const desiredResult=pendingMotion.current?.base===requested?pendingMotion.current.value:requested;
  useLayoutEffect(()=>{
    if(acceptedMotion.current?.base!==published)acceptedMotion.current=null;
    if(pendingMotion.current?.base!==requested)pendingMotion.current=null;
  },[published,requested]);
  const [desiredPreviewOutcome,setDesiredPreviewOutcome]=useState<SurgicalOutcome|null>(null),[displayFailed,setDisplayFailed]=useState(false);
  const [slot,setSlot]=useState('left'),[pose,setRawPose]=useState<SurgicalPose>({position:[0,0,0],quaternion:[0,0,0,1]}),[path,setPath]=useState<SurgicalPose[]>([]);
  const [livePose,setLivePose]=useState<SurgicalPose|null>(null);

  const [parameters,setParameters]=useState<Record<string,number>>({});
  const [showFlowTransfers,setShowFlowTransfers]=useState(true);
  const [planningOverlay,setPlanningOverlay]=useState<InteractivePlanningOverlay|null>(null);
  const [approachPreview,setApproachPreview]=useState<SurgicalResponse['approachPreview']>(null);
  const [playbackDisplay,setPlaybackDisplay]=useState({playing:false,speed:1});
  const [mode,setMode]=useState<SurgicalInteraction['mode']>('navigate'),[preview,setPreview]=useState<SurgicalView|null>(null);
  const [previewOutcome,setPreviewOutcome]=useState<SurgicalOutcome|null>(null);
  const [pendingCommand,setPendingCommand]=useState<string|null>(null);
  const [cancelling,setCancelling]=useState(false);
  const activeRequest=useRef<{id:string;cancel?:SurgicalApi['cancel']}|null>(null);
  const backendResult=useRef<SurgicalResponse|null>(null);
  const timelineStream=useRef(new SurgicalTimelineStream());
  const viewDeltas=useRef(new SurgicalViewDeltaStore());
  const comparisonContext=useRef(new SurgicalComparisonContext());
  const responseSource=useRef<ViewerVolume|null>(null);
  const acceptedResponseSource=useRef<ViewerVolume|null>(null);
  const displayAdmission=useRef(new SurgicalDisplayAdmission<SurgicalView>());
  const pendingPoseView=useRef<SurgicalView|null>(null);
  const fullCaseComputation=useRef(new FullCaseComputation());
  const [fullCaseVersion,setFullCaseVersion]=useState(0);
  const [playbackVersion,setPlaybackVersion]=useState(0);
  function pauseFullCase(){if(fullCaseComputation.current.scenario){fullCaseComputation.current.pause();setFullCaseVersion(n=>n+1);}}
  const visiblePlan=sandbox!==false&&unassisted()?null:plan;
  const planIncisionLine=useMemo(()=>visiblePlan?parseIncisionLine(visiblePlan.incisionLine):null,[visiblePlan]);
  const generation=useRef(0),busy=useRef(false),current=useRef({source,api,result,slot,enabled,displayFailed,preview,approachPreview,recordingOnly,sandbox,plan});current.current={source,api,result,slot,enabled,displayFailed,preview,approachPreview,recordingOnly,sandbox,plan};
  // Sandbox: whether an idle episode should be running (the user's intent), the prepared start a reset returns to,
  // and the transitions in progress. The engine's own pause state is episodeStatus.paused (its events, never a guess).
  const sandboxIntent=useRef<'run'|'paused'>('run');
  const baseline=useRef<SandboxBaseline|null>(null);
  const installing=useRef<{response:SurgicalResponse;settle:(shown:boolean)=>void}|null>(null);
  const lastEnd=useRef<{at:number;clean:boolean;started:number;native?:boolean}|null>(null);
  const restarts=useRef<number[]>([]);
  const [sandboxMode,setSandboxMode]=useState<SandboxInputMode>('operate');
  // What a hand holds through the exposure bodies (the dural flap), learned from the engine when a grasp reads as taking nothing in the pose flags.
  const [pausing,setPausing]=useState(false),[resetting,setResetting]=useState(false),[ending,setEnding]=useState(false);
  // What stopped the session, in plain words, until Retry or Leave (the panel shows it; nothing waits behind a status line).
  const [fault,setFault]=useState<SandboxFault|null>(null);
  // Sandbox: what each hand last did (fades), the tool changes in progress, and the session clock (the engine's cumulative
  // simulated clock minus its value at the prepared start, so it survives an episode restart and only a reset zeroes it).
  const handNotes=useRef(new HandNotes());
  const [linkedPointer,setLinkedPointer]=useState<LinkedPointerReading|null>(null),pointerFollower=useRef<PointerFollower|null>(null);
  pointerFollower.current??=new PointerFollower(setLinkedPointer);
  const forgetPointer=()=>{pointerFollower.current!.clear();setLinkedPointer(null);};
  const contactAsked=useRef<Record<string,{at:number;pos:number[];axis:number[]}>>({});   // when and where each hand's contact was last asked (once per stop: `contactAskNeeded`)
  // what each hand was last found stopped on (`on`: in a few words)
  const contactNames=useRef<Record<string,{text:string;on:string|null;at:number;pos:number[];axis:number[];stiff:boolean;tool:boolean}>>({});
  // The working space each hand's user asked for, with the pose it is of: of the field as it was, so any goal either hand posts drops it.
  const spaces=useRef<Record<string,{state:'measuring'|'measured'|'notMeasured';text:string;pos:number[];axis:number[]}>>({});
  const restPose=useRef<Record<string,{pos:number[];axis:number[];at:number;said?:boolean}>>({});   // since when each hand's tool has not moved; `said`: the card has been said again for it
  const [,setNotesVersion]=useState(0);
  const overloadsTold=useRef(0);   // cells past what they bear that the hands have been told of: a carried world keeps them across episodes
  /** What was found about a pose belongs to the world it was found in. */
  function forgetContacts(){contactAsked.current={};contactNames.current={};spaces.current={};restPose.current={};overloadsTold.current=0;}
  /** A tool that leaves the field takes along what it was found stopped on, and the other hand's name where that names a tool: both are asked again. */
  function forgetLeft(slot:string){
    delete restPose.current[slot];
    for(const name of [slot,mateOf(slot)])if(name===slot||contactNames.current[name]?.tool){delete contactAsked.current[name];delete contactNames.current[name];}
  }
  const [toolChanges,setToolChanges]=useState<Record<string,ToolChangeStatus>>({});
  const toolBusy=useRef(new Set<string>());
  const brings=useRef(new Map<EpisodeSlot,(at:number,reason:string)=>void>());
  // Native Sandbox: the instrument a hand left in the field when it changed tool (a placed hold stays) and the pose it holds there.
  const placedLeft=useRef<Record<string,{instrument:string;pose:HandPose}>>({});
  // Native Sandbox: what each grasping hand's moves may tell its jaws (sandbox.ts HandJaws), and how often the surgeon has set each hand's opening.
  const handJaws=useRef(new HandJaws()),jawEdits=useRef<Record<string,number>>({});
  // Each hand's G stroke (grasp, hold) or X that the engine has not ended yet.
  const strokes=useRef<Partial<Record<EpisodeSlot,{kind:EpisodeGoal['kind'];entry:{seq:number|null};ended?:number;cancelling?:boolean}>>>({});
  // Sandbox: where each hand last was in the field (its pose then) and the prepared start's site (the right hand's pose at the
  // baseline), the working-point memory of "bring to the working point" (F). Cleared by a reset and by a new source.
  const handMemory=useRef<{last:Record<string,HandPose|null>;site:HandPose|null;anchor:Record<string,{point:HandPose['position'];near:HandPose['position']}|null>;refused:Record<string,Array<{axis:number[];point:number[]}>>;admitted:Record<string,{axis:number[];point:number[]}|null>}>({last:{left:null,right:null},site:null,anchor:{left:null,right:null},refused:{left:[],right:[]},admitted:{left:null,right:null}});
  const sessionClock=useRef(new SessionClock());
  const [clockS,setClockS]=useState<number|null>(null);
  const manualRequests=useRef(0);
  const live=useRef<LiveLoopRun|null>(null);
  const episode=useRef<EpisodeOwner|null>(null);
  const [episodeStatus,setEpisodeStatus]=useState<EpisodeStatus|null>(null);
  const retiredLiveView=useRef<SurgicalView|null>(null);
  const [manualPending,setManualPending]=useState(0);
  const replayOwner=useRef<{source:ViewerVolume;generation:number;branchId:string;authority:string;prefix:boolean}|null>(null);
  const replayLane=useRef<SurgicalReplayPrefetch|null>(null);
  if(!replayLane.current)replayLane.current=new SurgicalReplayPrefetch(async selection=>{
    const c=current.current,owner=replayOwner.current;
    if(!owner||owner.source!==c.source||owner.generation!==generation.current||!c.enabled||!c.api?.surgicalRehearsal)throw Error('Recorded replay source is unavailable');
    if(!c.result||c.result.branchId!==owner.branchId||selection.branchId!==owner.branchId||replayAuthorityKey(c.result)!==owner.authority)throw Error('Recorded replay authority changed');
    const token=owner.generation,source=owner.source;
    const timelineToken=timelineStream.current.token(source.caseHash,selection.branchId);
    const next=await c.api.surgicalRehearsal({caseHash:source.caseHash,command:owner.prefix?'seekPrefixFrame':'seekFrame',...selection,
      ...(!owner.prefix&&c.result.practiceEpisode?{practiceHistory:'selected' as const}:{}),
      ...(owner.prefix?{prefixToken:timelineToken,prefixFieldTokens:timelineStream.current.fieldTokens(source.caseHash,selection.branchId,timelineToken)}:{expectedStateId:backendResult.current?.view.stateId,timelineToken,viewFieldTokens:timelineStream.current.fieldTokens(source.caseHash,selection.branchId,timelineToken)})});
    if(token!==generation.current||!current.current.enabled||current.current.source!==source||replayOwner.current!==owner)throw Error('Recorded replay source changed');
    if(!next||next.caseHash!==source.caseHash||next.branchId!==selection.branchId)throw Error('Recorded replay response differs from its source');
    checkPracticeReceipt(c.result,next);
    if(owner.prefix)checkedPrefixWireResponse(next);
    if(replayAuthorityKey(next)!==owner.authority)throw Error('Recorded replay response changed authority');
    checkedSurgicalPlaybackWire(next,selection,{caseHash:source.caseHash,branchId:owner.branchId,timelineToken,scene:c.result.view.scene});return next;
  });
  function stopPlayback(){replayOwner.current=null;replayLane.current!.stop();}
  const desired=useRef({result:desiredResult,preview:desiredPreview,previewOutcome:desiredPreviewOutcome});desired.current={result:desiredResult,preview:desiredPreview,previewOutcome:desiredPreviewOutcome};
  const requestQueue=useRef<SurgicalRequestQueue<{command:string;extra:Record<string,unknown>;caseHash:string;source:ViewerVolume;generation:number;practiceStep?:PracticeStepRequest}>|null>(null);
  useEffect(()=>{baseline.current=null;sandboxIntent.current='run';lastEnd.current=null;restarts.current=[];setSandboxMode('operate');setPausing(false);setResetting(false);setEnding(false);setFault(null);installing.current?.settle(false);installing.current=null;lifecycle.current=null;handNotes.current.clear();forgetPointer();forgetContacts();sessionClock.current.reset();setClockS(null);setToolChanges({});toolBusy.current.clear();placedLeft.current={};handJaws.current.reset();strokes.current={};handMemory.current={last:{left:null,right:null},site:null,anchor:{left:null,right:null},refused:{left:[],right:[]},admitted:{left:null,right:null}};stopPlayback();if(live.current)stopLive(live.current,'Source changed');retiredLiveView.current=null;replayPendingLease.current=null;setReplayPending(false);timelineStream.current.clear();viewDeltas.current.clear();comparisonContext.current.clear();pauseFullCase();generation.current++;requestQueue.current?.invalidate();busy.current=false;backendResult.current=null;current.current.result=null;/* the run this source opens must not be checked against the old source's receipt */acceptedResponseSource.current=null;displayAdmission.current.invalidate();pendingPoseView.current=null;setPlanningOverlay(null);setApproachPreview(null);setResult(null);setDesiredResult(null);setDesiredPreview(null);setDesiredPreviewOutcome(null);setDisplayFailed(false);setPreview(null);setPreviewOutcome(null);setPath([]);setLivePose(null);setMode('navigate');setSlot('left');setPending(false);setError(null);},[source]);
  function leaveEpisode(reason:string){
    episode.current?.endpoint?.settle(false);
    for(const name of [...brings.current.keys()])cancelBring(name,performance.now(),'interrupted');
    episode.current?.run.stop(reason);
    episode.current?.goalWaits.forEach(cancel=>cancel());
  }
  useEffect(()=>{leaveEpisode('Source changed.');},[source]);
  useEffect(()=>()=>{pointerFollower.current?.clear();leaveEpisode('Practice closed.');stopPlayback();if(live.current)stopLive(live.current,'Practice closed');fullCaseComputation.current.pause();generation.current++;requestQueue.current?.invalidate();},[]);
  useEffect(()=>{if(!enabled&&live.current)stopLive(live.current,'Practice closed');if(!enabled)leaveEpisode('Practice closed.');},[enabled]);
  useEffect(()=>{
    const endpoint=episode.current?.endpoint;
    if(endpoint&&result===endpoint.response)endpoint.settle(true);
    if(installing.current&&result===installing.current.response)installing.current.settle(true);
  },[result]);
  // Hidden verification of the binary state stream (harness only, after its session): the held view, merged from
  // stream FIELD frames, against a full JSON reply of the same committed state, field by field. A full reply may
  // replace the sidecar's delta base, so the next live request answers in full; nothing else changes.
  useEffect(()=>{
    if(typeof document==='undefined')return;
    const check=async()=>{
      const c=current.current,held=backendResult.current?.view,api=c.api;
      const answer=(detail:Record<string,unknown>)=>document.dispatchEvent(new CustomEvent('rl-stream-parity-result',{detail}));
      if(!held||!c.source||!api?.surgicalRehearsal||busy.current){answer({status:'unavailable'});return;}
      const full=await api.surgicalRehearsal({caseHash:c.source.caseHash,command:'inspect',viewBase:'',practiceHistory:'selected'});
      if(!full){answer({status:'unavailable'});return;}
      answer({status:full.view.stateId===held.stateId?'compared':'different-state',heldStateId:held.stateId,jsonStateId:full.view.stateId,
        fields:await viewFieldDigests(held as unknown as Record<string,unknown>,full.view as unknown as Record<string,unknown>)});
    };
    const listener=()=>{void check().catch(cause=>document.dispatchEvent(new CustomEvent('rl-stream-parity-result',{detail:{status:'failed',error:String(cause)}})));};
    document.addEventListener('rl-stream-parity',listener);
    return ()=>document.removeEventListener('rl-stream-parity',listener);
  },[]);
  function acceptedFullCaseState(allowPreview=false){
    const c=current.current;
    return c.enabled&&!!c.source&&acceptedResponseSource.current===c.source&&responseSource.current===c.source&&!!c.result&&
      desired.current.result===c.result&&(allowPreview?(!desired.current.preview||c.preview===desired.current.preview):!desired.current.preview)&&!c.displayFailed&&
      backendResult.current?.branchId===c.result.branchId&&backendResult.current.position===c.result.position&&
      backendResult.current.view.stateId===c.result.view.stateId&&backendResult.current?.view.scene.sceneId===c.result.view.scene.sceneId;
  }
  function canStartFullCase(scenario:'primary'|'vascular'){
    const c=current.current;
    return acceptedFullCaseState()&&!busy.current&&!manualRequests.current&&replayPendingLease.current===null&&
      !replayLane.current!.active&&fullCaseScenarioAvailable(c.result,c.source?.caseHash,scenario);
  }
  async function execute(command:string,extra:Record<string,unknown>,isCurrent:()=>boolean,practiceStep?:PracticeStepRequest):Promise<boolean>{
    const signal=practiceStep?.signal;
    const c=current.current;if((practiceStep&&c.result!==practiceStep.origin)||signal?.aborted||!c.enabled||!c.source||!c.api?.surgicalRehearsal||busy.current)return false;
    if(prefixCommand(command)&&(responseSource.current!==c.source||acceptedResponseSource.current!==c.source||c.result?.caseHash!==c.source.caseHash)){setError('Inspect this source checkpoint before reconstructing a read-only prefix.');return false;}
    if(command==='plan'&&extra.opponent==='anatomy-cranial-strategy'){
      const issue=cranialGenerationIssue(c.result);
      if(issue||!acceptedFullCaseState()){setError(issue??'Return to the accepted editable checkpoint and cancel any preview before planning cranial strategies.');return false;}
    }
    if(command==='practice'){
      const issue=practiceStartIssue(c.result,c.recordingOnly,!!c.preview);
      if(issue||!acceptedFullCaseState()||extra.branchId!==c.result?.branchId||extra.position!==c.result?.position||extra.checkpointSeal!==c.result?.practiceAdmission?.checkpointSeal){
        setError(issue??'The displayed checkpoint changed. Select its verified boundary again.');return false;
      }
    }
    const authorityIssue=surgicalAuthorityIssue(c.result,command,extra);if(authorityIssue){setError(authorityIssue);return false;}
    if(command==='fullCase'&&(!acceptedFullCaseState()||!['primary','vascular'].includes(String(extra.scenario))||
      !fullCaseScenarioAvailable(c.result,c.source.caseHash,extra.scenario as 'primary'|'vascular'))){setError('Full-case rehearsal is blocked for the accepted case state. Review readiness before starting.');return false;}
    if(command==='reevaluateConsequences'&&!acceptedFullCaseState()){
      setError('Return to the accepted common checkpoint and cancel any preview before reassessing checked alternatives.');return false;
    }
    if(c.result?.playback?.readOnly&&!surgicalCursorCommand(command)){setError('Return to a recorded action boundary before applying or branching instrument actions.');return false;}
    if(['generateApproaches','previewApproach','applyApproach','generateStrategies','previewStrategy','applyStrategy','analyzeStrategySensitivity','suggestPreparation','generatePreparations','previewPreparation','applyPreparation'].includes(command)&&(!acceptedFullCaseState(!['generateApproaches','generateStrategies','analyzeStrategySensitivity','suggestPreparation','generatePreparations'].includes(command))||c.result?.readOnly)){setError('Return to the accepted editable checkpoint and cancel any preview before planning approaches.');return false;}
    if(c.displayFailed&&['step','preview','plan','fullCase','generateApproaches','previewApproach','applyApproach','generateStrategies','previewStrategy','applyStrategy','analyzeStrategySensitivity','suggestPreparation','generatePreparations','previewPreparation','applyPreparation'].includes(command)){setError('The accepted anatomy could not be displayed. Seek to a recorded state or reopen the case before applying another instrument action.');return false;}
    if(command==='applyPreparation'){
      const p=c.approachPreview;
      if(!c.preview||!p||p.kind!=='preparation'||p.phaseId!==extra.phase||p.candidateId!==extra.candidateId||
        p.reportSeal!==extra.expectedPlanSeal||p.view!==c.preview){setError('Preview this exact preparation checkpoint before installing its branch.');return false;}
    }
    if(extra.expectedEpisodeId!==undefined&&(extra.expectedEpisodeId!==c.result?.practiceEpisode?.episodeId||!acceptedFullCaseState(command==='preview')||c.result?.readOnly)){
      setError('The displayed practice episode changed. Return to its accepted endpoint.');return false;
    }
    const prefixRestart=command==='seekPrefix'&&extra.position===0;
    const token=generation.current;busy.current=true;setPending(true);setPendingCommand(command);setError(null);
    const request={id:'surgical-'+crypto.randomUUID(),cancel:!prefixCommand(command)&&!frameCommand(command)?c.api.cancel:undefined};
    activeRequest.current=request;setCancelling(false);
    // Cancellation is addressed to this slice. A commit that wins the race
    // must still reach display admission even after its gesture has ended.
    const abortSlice=()=>{
      if(request.cancel)void request.cancel(request.id).catch(error=>{
        if(activeRequest.current===request&&generation.current===token)setError('The current interval may finish. '+String(error));
      });
    };
    signal?.addEventListener('abort',abortSlice,{once:true});
    try{
      if(prefixRestart)timelineStream.current.clear();
      const branchId=String(extra.branchId??c.result?.branchId??''),timelineToken=frameCommand(command)?timelineStream.current.token(c.source.caseHash,branchId):undefined;
      const requestExtra=prefixCommand(command)?{branchId,position:extra.position,...(prefixRestart&&Object.hasOwn(extra,'cacheOnly')?{cacheOnly:extra.cacheOnly as boolean}:{}),...(command==='seekPrefixFrame'?{frameIndex:extra.frameIndex,prefixToken:timelineToken,prefixFieldTokens:timelineStream.current.fieldTokens(c.source.caseHash,branchId,timelineToken)}:{})}:extra;
      const selectedPracticeHistory=command==='inspect'||command==='practice'||command==='resumeSavedState'||(
        c.result?.practiceEpisode&&['step','preview','seek','seekFrame','undo','redo','selectBranch'].includes(command));
      // Live view delta: a practice start, resume or inspect asks for a token, a step names the reply it holds.
      const viewBase=selectedPracticeHistory?viewDeltas.current.base(command,c.source.caseHash):undefined;
      let next=await c.api.surgicalRehearsal({caseHash:c.source.caseHash,command,...(!prefixCommand(command)?{expectedStateId:backendResult.current?.view.stateId}:{}),...requestExtra,...(request.cancel?{requestId:request.id}:{}),
        ...(selectedPracticeHistory?{practiceHistory:'selected' as const}:{}),...(viewBase!==undefined?{viewBase}:{}),
        ...(command==='step'&&viewBase?{pialPositionRanges:true as const}:{}),
        ...(command==='seekFrame'?{timelineToken,viewFieldTokens:timelineStream.current.fieldTokens(c.source.caseHash,branchId,timelineToken)}:{})});
      const receivedAt=performance.now();
      if(token!==generation.current||!current.current.enabled||current.current.source!==c.source)return false;
      next=viewDeltas.current.accept(next,viewBase,c.source.caseHash);
      const mergedAt=performance.now();
      if(c.result?.practiceEpisode&&next&&!command.startsWith('preview'))checkPracticeReceipt(c.result,next);
      const declaredHz=typeof extra.worldClockHz==='number'?extra.worldClockHz:undefined,declaredField=extra.removalField===true,
        declaredLaw=extra.fluidLawRevision===2||extra.fluidLawRevision===3?extra.fluidLawRevision:false,declaredRevision=extra.steppingRevision===3?3 as const:2 as const;
      if(command==='practice'&&(!c.result||!next||!matchesPracticeParent(c.result,next,declaredHz,declaredField,declaredLaw,declaredRevision)))
        throw Error('Practice episode does not match the selected parent checkpoint. Reopen the verified state.');
      if(command==='resumeSavedState'&&(!next||!matchesResumedState(next,declaredHz,declaredField,declaredLaw,declaredRevision)))
        throw Error('The resumed episode does not match the saved checkpoint or the requested stepping law.');
      if(command==='resumeSavedState'&&extra.retainBaseline===true){
        const kept=next?sandboxBaselineOf(next):null;
        if(!kept)throw Error('The resumed episode cannot be retained as a Sandbox baseline.');
        baseline.current=kept;
      }
      if(command==='attachProtection'&&!next)return false;
      if(next){if(prefixCommand(command)){
        (command==='seekPrefixFrame'?checkedPrefixWireResponse:checkedPrefixResponse)(next);
        if(next.caseHash!==c.source.caseHash||next.branchId!==branchId||(reconstructedPrefix(c.result)&&replayAuthorityKey(next,!prefixRestart)!==replayAuthorityKey(c.result!,!prefixRestart)))throw Error('Reconstructed prefix response changed source or authority');
        if(prefixRestart)checkedPrefixStartMode(next,extra.cacheOnly===true);
      }next=timelineStream.current.hydrate(next);next=comparisonContext.current.accept(next,c.source,frameCommand(command));if(prefixCommand(command))checkedPrefixResponse(next);}
      // A superseded seek still moved the backend cursor. Preserve its state
      // identity for the next ordered request while withholding obsolete UI.
      if(frameCommand(command)&&next){checkedSurgicalPlayback(next,{...extra,branchId});setMode('navigate');setPath([]);}
      if(!['previewApproach','previewStrategy','previewPreparation'].includes(command)&&updatesEditableSurgicalCursor(command)&&!next?.verification?.readOnly)backendResult.current=next;
      if(!isCurrent())return false;
      setDisplayFailed(false);
      if(['previewApproach','previewStrategy','previewPreparation'].includes(command)){
        const p=next?.approachPreview;
        if(!next||!p||p.candidateId!==extra.candidateId||p.reportSeal!==extra.expectedPlanSeal||p.outcome?.status!=='accepted'||(command==='previewStrategy'&&(p.kind!=='strategy'||p.phaseId!==extra.phase))||(command==='previewPreparation'&&(p.kind!=='preparation'||p.phaseId!==extra.phase))||
          next.caseHash!==c.result?.caseHash||next.branchId!==c.result.branchId||next.position!==c.result.position||
          next.view.stateId!==c.result.view.stateId||next.view.scene.sceneId!==c.result.view.scene.sceneId||p.view.scene.sceneId!==c.result.view.scene.sceneId)
          throw Error('Checked approach preview differs from its selected route or accepted source checkpoint.');
        setApproachPreview(p);setDesiredPreview(p.view);setDesiredPreviewOutcome(p.outcome);return true;
      }
      setApproachPreview(null);
      if(command==='preview'){const response=next as unknown as (SurgicalOutcome&{view:SurgicalView})|null;setDesiredPreview(response?.view??null);setDesiredPreviewOutcome(response?{status:response.status,reason:response.reason,completedFraction:response.completedFraction,events:response.events}:null);return !!response;}
      setDesiredPreview(null);setDesiredPreviewOutcome(null);pendingPoseView.current=next?.view??null;responseSource.current=c.source;
      if(viewBase!==undefined&&next&&typeof document!=='undefined')document.dispatchEvent(new CustomEvent('surgical-view-delta',{detail:{command,stateId:next.view.stateId,
        delta:!!surgicalViewChange(next.view),changed:surgicalViewChange(next.view)?.changed.length??null,receivedAt,mergeMs:mergedAt-receivedAt,
        handedAt:performance.now()}}));
      setDesiredResult(next);
      if(practiceStep)practiceStep.receipt=next;
      return !!next;
    }catch(e){if(token===generation.current){timelineStream.current.clear();viewDeltas.current.clear();if(!(signal?.aborted&&/cancelled/i.test(String(e))))setError(String(e));}return false;}finally{signal?.removeEventListener('abort',abortSlice);if(activeRequest.current===request){activeRequest.current=null;setCancelling(false);}if(token===generation.current){busy.current=false;setPending(false);setPendingCommand(null);}}
  }
  async function cancelComputation(){
    const request=activeRequest.current;if(!request?.cancel||cancelling)return false;
    setCancelling(true);
    try{
      const response=await request.cancel(request.id) as {cancelled?:boolean}|null;
      if(activeRequest.current!==request)return true;
      // A request which has begun committing cannot be cancelled. Its normal
      // result must still be accepted so the displayed/backend cursors agree.
      if(response?.cancelled!==true){setCancelling(false);setError('The request is finishing its commit. Its accepted result will be displayed.');return false;}
      return true;
    }catch(error){if(activeRequest.current===request){setCancelling(false);setError(String(error));}return false;}
  }
  if(!requestQueue.current)requestQueue.current=new SurgicalRequestQueue(async(item,isCurrent)=>{
    if(item.generation!==generation.current||current.current.source!==item.source)return false;
    return execute(item.command,item.extra,isCurrent,item.practiceStep);
  },item=>['seek','seekFrame','seekPrefix','seekPrefixFrame'].includes(item.command));
  async function run(command:string,extra:Record<string,unknown>={},practiceStep?:PracticeStepRequest):Promise<boolean>{
    if(command!=='fullCase')pauseFullCase();
    // The bridge stops a running episode before any other request; wait for its committed endpoint first.
    const owner=episode.current;
    if(owner){
      if(command==='fullCase')return false;
      const requestedSource=current.current.source,requestedGeneration=generation.current;
      const hand=(extra.action as SurgicalAction|undefined)?.slot;
      if(command==='step'&&(hand==='left'||hand==='right')&&!await owner.run.waitForSafety(hand))return false;
      if(episode.current&&episode.current!==owner)return false;
      await stopEpisode('Request: '+command);
      if(requestedSource!==current.current.source||requestedGeneration!==generation.current||current.current.displayFailed)return false;
      if(command==='inspect'&&!Object.keys(extra).length&&owner.endpoint?.response===current.current.result)return true;
    }
    const c=current.current;if(!c.enabled||!c.source||!c.api?.surgicalRehearsal)return false;
    if(c.result?.practiceEpisode&&(command==='step'||command==='preview'))extra={...extra,expectedEpisodeId:c.result.practiceEpisode.episodeId};
    const token=generation.current;manualRequests.current++;setManualPending(n=>n+1);setPlaybackVersion(n=>n+1);
    replayOwner.current=null;const barrier=replayLane.current!.barrier();
    try{
      if(barrier)await barrier;
      if(token!==generation.current||current.current.source!==c.source||!current.current.enabled)return false;
      return await requestQueue.current!.request({command,extra:structuredClone(extra),caseHash:c.source.caseHash,source:c.source,generation:token,practiceStep});
    }catch(cause){if(current.current.source===c.source)setError(String(cause));return false;}
    finally{manualRequests.current--;setManualPending(n=>n-1);}
  }
  async function runPracticeAction(action:SurgicalAction,origin?:SurgicalResponse,signal?:AbortSignal,guidedCueToken?:string,inputAt?:number){
    if(signal?.aborted)return null;
    // Stepping revision 3: a practice control is a goal of the running (or a new) episode; any other action ends it.
    if(current.current.result?.view.steppingModelV1?.revision===3&&episodeApi(current.current.api)){
      const goal=!guidedCueToken&&goalOfAction(action,current.current.result.view.steppingModelV1.worldClockHz);
      if(goal){
        const owner=startEpisode(origin);
        if(owner)owner.run.once(goal,inputAt);
        return null;
      }
      const owner=episode.current;
      if(owner){
        if((action.slot==='left'||action.slot==='right')&&!await owner.run.waitForSafety(action.slot))return null;
        if(episode.current&&episode.current!==owner)return null;
        await stopEpisode('Request: '+action.operation);
        if(owner.source!==current.current.source||owner.generation!==generation.current)return null;
        origin=current.current.result??undefined;
      }
    }
    const c=current.current,r=c.result;
    if(signal?.aborted||(origin&&origin!==r)||c.recordingOnly||!r?.practiceEpisode||r.practiceEpisode.episodeId!==r.branchId||r.readOnly||r.verification?.readOnly||r.playback||r.position!==r.branches.find(b=>b.id===r.branchId)?.steps||
      !acceptedFullCaseState()||busy.current||manualRequests.current||replayPendingLease.current!==null||replayLane.current!.active)return null;
    const step:PracticeStepRequest={origin:r,signal,receipt:null};
    const ok=await run('step',{action,...(guidedCueToken?{guidedCueToken}:{}),expectedStateId:r.view.stateId},step);
    return ok?step.receipt:null;
  }
  function runEpisodeControl(goal:EpisodeGoal,inputAt?:number){
    const run=startEpisode()?.run;
    if(!run)return;
    cancelBring(goal.slot,inputAt);
    // A hand's one-shot (Withdraw, Let go, G, X) replaces whatever its held input was doing: that gesture ends first, so no later move or key
    // release of it can replace or cancel the one-shot. The other hand keeps what it holds.
    endHands('Replaced.',goal.slot,inputAt,['place','withdraw','exchange','extract','letGo'].includes(goal.kind));
    const entry=run.once(goal,inputAt);
    if(!entry)return;
    noteJaws(goal,entry);
    if(goal.kind!=='grasp'&&goal.kind!=='hold'&&goal.kind!=='extract'){delete strokes.current[goal.slot];return;}
    strokes.current[goal.slot]={kind:goal.kind,entry};
    setNotesVersion(n=>n+1);
    run.onGoalEnd(entry,event=>{
      const stroke=strokes.current[goal.slot];
      if(!stroke||stroke.entry!==entry)return;
      // An end event and even its confirming pose can arrive before the mailbox numbers the entry.
      if(event&&goal.kind==='grasp'){
        handJaws.current.takeEnded(goal.slot,event.setSeq,event.revision);
        const latest=run.poses.newest,hand=latest?.slots[goal.slot];
        if(latest&&hand&&latest.quantum>=event.revision)
          handJaws.current.pose(goal.slot,hand.grip||hand.held,latest.quantum,jawEdits.current[goal.slot]??0);
      }
      if(event&&goal.kind!=='extract'&&(event.status==='partial'||event.status==='done'||event.status==='accepted')&&
        (run.poses.newest?.quantum??-1)<event.revision){
        stroke.ended=event.revision;
        setNotesVersion(n=>n+1);
        return;
      }
      if(!event&&goal.kind==='grasp')handJaws.current.missed(goal.slot,entry);
      delete strokes.current[goal.slot];
      setNotesVersion(n=>n+1);
    });
  }
  /** Escape: a G or X stroke still under way stops where it is. Its jaws stay as they are. */
  function stopStrokes(inputAt?:number,only?:EpisodeSlot){
    const owner=episode.current;
    if(!owner||owner.run.finished)return;
    for(const slot of Object.keys(strokes.current) as EpisodeSlot[]){
      const stroke=strokes.current[slot];
      if(!stroke||only&&only!==slot||stroke.ended!==undefined||stroke.cancelling)continue;
      stroke.cancelling=true;
      owner.run.goals({[slot]:null},inputAt);
      handJaws.current.keep(slot,jawEdits.current[slot]??0);
      setNotesVersion(n=>n+1);
    }
  }
  /** What a goal of a hand just sent means for its jaws. A new instrument starts over. */
  function noteJaws(goal:EpisodeGoal,entry:{seq:number|null}){
    const edit=jawEdits.current[goal.slot]??0;
    if(goal.kind==='grasp')handJaws.current.take(goal.slot,edit,entry);
    else if(goal.kind==='release'||goal.kind==='extract'||goal.kind==='letGo')handJaws.current.keep(goal.slot,edit);
  }
  /** The parameters of a command a hand's held input makes now (LiveManipulation, at send time): the tray's, without the jaw opening where the
   * newest engine state or the hand's own G or X says the jaws are not to be told anything. */
  function jawParameters(slot:string,tray:Record<string,number>,apply:boolean,finger=false):Record<string,number>{
    const owner=episode.current,view=current.current.result?.view;
    if(!owner||owner.run.log.started?.engine!=='native')return tray;
    const hand=handNow(owner,slot);
    if(!hand)return tray;
    const edit=jawEdits.current[slot]??0;
    // A neutral take, timeout or key press has no new aperture. Preserve even
    // a partially swept edit by omitting the old target from subsequent moves.
    if(finger)handJaws.current.keep(slot,edit);
    if(!('jawOpeningMm' in tray))return tray;
    if(view?.catalog.find(t=>t.id===hand.instrument)?.effect!=='grasp'&&!handJaws.current.preserving(slot,edit))return tray;
    const body=heldWhat(view,slot);
    return handJaws.current.parameters(slot,tray,{grip:hand.grip||hand.held||!!body&&body!=='tissue',apply,edit});
  }
  // Live simulation loop: the sidecar steps quanta of an ordinary held action toward `intent` until a release, a
  // refusal or a limit, and streams shown states ('live' research events). Each shown state is merged into the
  // view-delta store and handed to the viewer like a step reply; its admission is acknowledged to the sidecar,
  // which then sends the newest state built against it. Only the display skips states; every quantum is recorded.
  async function runLiveLoop(intent:LiveIntent,origin?:SurgicalResponse,options:LiveLoopOptions={}):Promise<LiveLoopSummary|null>{
    if(current.current.result?.view.steppingModelV1?.revision===3)return runEpisodeGesture(intent,origin,options.signal,options.inputAt);
    const c=current.current,r=c.result,api=c.api;
    if(options.signal?.aborted||(origin&&origin!==r)||c.recordingOnly||!r?.practiceEpisode||r.practiceEpisode.episodeId!==r.branchId||r.readOnly||r.verification?.readOnly||r.playback||r.position!==r.branches.find(b=>b.id===r.branchId)?.steps||
      !acceptedFullCaseState()||busy.current||manualRequests.current||replayPendingLease.current!==null||replayLane.current!.active||c.displayFailed)return null;
    if(!c.enabled||!c.source||!api?.surgicalRehearsal||!api.surgicalLiveLoop||!api.liveInput||!api.onEvent||r.view.steppingModelV1?.revision!==2)return null;
    if((intent.kind==='steer'||intent.kind==='grip')&&(intent.slot!==c.slot||r.view.slots[intent.slot]?.active))return null;
    if(intent.kind==='grip'&&!suctionGripAvailable(r.view,intent.slot))return null;
    pauseFullCase();
    const source=c.source,token=generation.current,run:LiveLoopRun={id:'surgical-'+crypto.randomUUID(),seq:1,caseHash:source.caseHash,source,generation:token,
      api,intentKind:intent.kind,slot:intent.slot,signal:options.signal,released:false,finished:false,streamFailed:false,awaiting:null,
      ...(api.onStream?{fields:new FieldStreamDecoder(),poses:new Map<number,AcceptedPose>()}:{})};
    live.current=run;busy.current=true;setPending(true);setPendingCommand('liveLoop');setError(null);
    reportLiveInput(run,intent);
    const abort=()=>postLiveInput(run,null);
    run.signal?.addEventListener('abort',abort,{once:true});
    const off=api.onEvent(event=>{
      try{receiveLive(run,event);}
      catch(cause){if(ownsLiveRun(run)){run.streamFailed=true;setError(String(cause));stopLive(run,'Display failed');}}
    });
    const offStream=api.onStream?api.onStream(frame=>{
      try{receiveFrame(run,frame);}
      catch(cause){if(ownsLiveRun(run)){run.streamFailed=true;setError(String(cause));stopLive(run,'Display failed');}}
    }):()=>{};
    let summary:LiveLoopSummary|null=null;
    try{
      summary=await api.surgicalLiveLoop({requestId:run.id,caseHash:source.caseHash,expectedStateId:backendResult.current?.view.stateId,
        expectedEpisodeId:r.practiceEpisode.episodeId,viewBase:viewDeltas.current.base('step',source.caseHash)??'',pialPositionRanges:true,practiceHistory:'selected',
        quantumSeconds:options.quantumSeconds??liveLoopQuantumSeconds,maxSeconds:options.maxSeconds??liveLoopMaxSeconds,intent,seq:1,
        displayIntervalSeconds:options.displayIntervalSeconds??liveLoopDisplayIntervalSeconds,...(run.fields?{stateStream:true as const}:{})});
    }catch(cause){if(ownsLiveRun(run))setError(String(cause));}
    try{
      run.finished=true;
      const streamDisplay=summary?.display;
      const recover=ownsLiveRun(run)&&(run.streamFailed||needsLiveEndpointInspection(backendResult.current?.view.stateId,run.fencedQuantum,summary));
      liveDetail('surgical-live-end',{loopId:run.id,at:performance.now(),reason:summary?.reason??null,stateId:summary?.stateId??null,
        display:streamDisplay??null,recoveryRequested:recover,
        ...(run.intentKind==='grip'?{gripNeutralized:summary?.gripNeutralized??null}:{})});
      if(recover){
        // A failed or unconfirmed stream cannot certify its last decoded view. The separate full reply below
        // must match this episode and pass the ordinary viewer fence before manual controls can use it.
        if(run.awaiting){retiredLiveView.current=run.awaiting.view;run.awaiting=null;}
        run.streamFailed=true;
        current.current.displayFailed=true;setDisplayFailed(true);
        if(streamDisplay&&streamDisplay.status!=='acknowledged'){
          const issue=streamDisplay.status==='timeout'?'Live display acknowledgement timed out.':'Live display delivery was interrupted.';
          const pending=streamDisplay.pending?` Quantum ${streamDisplay.pending.quantum} was not acknowledged.`:'';
          setError(`${issue}${pending} Inspecting the committed endpoint.`);
        }
        viewDeltas.current.clear();
        const full=await api.surgicalRehearsal({caseHash:source.caseHash,command:'inspect',viewBase:'',practiceHistory:'selected'});
        const receivedAt=performance.now();
        if(ownsLiveRun(run)){
          const next=checkedLiveEndpoint(r,viewDeltas.current.accept(full,'',source.caseHash),summary?.stateId);
          const restored=prepareLiveResult(run,{...next,outcome:summary?.outcome??next.outcome},true);
          liveDetail('surgical-view-delta',{command:'liveEndpointInspect',loopId:run.id,stateId:restored.view.stateId,
            receivedAt,handedAt:performance.now(),delta:false});
          setDesiredResult(restored);
        }
      }
      return summary;
    }catch(cause){
      if(ownsLiveRun(run)){
        viewDeltas.current.clear();current.current.displayFailed=true;setDisplayFailed(true);
        setError('The live endpoint could not be recovered. Inspect the practice checkpoint before continuing. '+String(cause));
      }
      return null;
    }finally{run.signal?.removeEventListener('abort',abort);off();offStream();if(live.current===run)live.current=null;if(token===generation.current){busy.current=false;setPending(false);setPendingCommand(null);}}
  }
  function ownsLiveRun(run:LiveLoopRun){
    return live.current===run&&run.generation===generation.current&&current.current.enabled&&current.current.source===run.source;
  }
  function prepareLiveResult(run:{source:ViewerVolume},response:SurgicalResponse,recover=false){
    const next=comparisonContext.current.accept(timelineStream.current.hydrate(response),run.source,false);
    backendResult.current=next;
    if(!recover)setDisplayFailed(false);
    setApproachPreview(null);setDesiredPreview(null);setDesiredPreviewOutcome(null);
    pendingPoseView.current=next.view;responseSource.current=run.source;
    return next;
  }
  function receiveFrame(run:LiveLoopRun,frame:StreamFrame){
    if(frame?.loopId!==run.id||!ownsLiveRun(run)||run.finished||run.streamFailed||!run.fields)return;
    if(frame.kind==='pose'){
      // Dispatch the accepted pose outside React so the next refresh can draw it before FIELD arrives.
      const pose=decodePose(frame),receivedAt=performance.now();
      run.poses!.set(pose.quantum,pose);
      if(run.poses!.size>64)run.poses!.delete(run.poses!.keys().next().value!);
      acceptedPoseEvent(run,{...pose,seq:pose.poseSeq,receivedAt});
      return;
    }
    if(frame.kind!=='field')return;
    const receivedAt=performance.now();
    const {header,reply,arrays}=run.fields.decode(frame);
    run.decodeMs=performance.now()-receivedAt;
    const pose=run.poses!.get(frame.quantum);
    // The same checked path as a JSON live state (liveState, view-delta merge, viewer admission, acknowledgement).
    receiveLive(run,{id:run.id,event:'live',live:{schema:LIVE_STREAM_SCHEMA_CHECK,loopId:run.id,quantum:frame.quantum,inputSeq:frame.inputSeq,
      stateId:header.stateId,simulatedS:pose?.simulatedS??NaN,lagS:pose?.lagS??NaN,status:pose?.status??String((reply.outcome as {status?:string})?.status??''),
      startEpochMs:pose?.startEpochMs??NaN,skippedBefore:header.skipped,buildMs:header.buildMs,sentAtS:NaN,delta:!header.full,
      committedEpochMs:pose?.committedEpochMs,operation:pose?.operation,reply:reply as unknown as SurgicalResponse}},receivedAt,arrays);
  }
  // Each event carries one committed quantum. See docs/episode-stream-contract.md.
  function acceptedPoseEvent(run:{id:string;caseHash:string},pose:Omit<AcceptedPose,'slots'>&{seq:number;receivedAt:number;slots:Parameters<typeof acceptedEventSlots>[0];persistentEpisode?:true;pollEpisodeFence?:boolean;slotGeometryPending?:readonly string[]}){
    if(typeof document==='undefined')return;
    const view=current.current.result?.view;
    const slots=acceptedEventSlots(pose.slots);
    document.dispatchEvent(new CustomEvent('surgical-accepted-pose',{detail:{loopId:run.id,quantum:pose.quantum,inputSeq:pose.inputSeq,
      seq:pose.seq,stateId:pose.stateId,caseHash:run.caseHash,sceneId:view?.scene?.sceneId??null,operation:pose.operation,status:pose.status,
      outcomeClass:pose.outcomeClass,committedEpochMs:pose.committedEpochMs,startEpochMs:pose.startEpochMs,simulatedS:pose.simulatedS,
      lagS:pose.lagS,receivedAt:pose.receivedAt,persistentEpisode:pose.persistentEpisode,pollEpisodeFence:pose.pollEpisodeFence,slotGeometryPending:pose.slotGeometryPending,
      ...(pose.geometryRevision?{geometryRevision:pose.geometryRevision}:{}),...(pose.left?{left:pose.left}:{}),slots}}));
  }
  function receiveLive(run:LiveLoopRun,event:LiveEvent,decodedFrom?:number,arrays?:FieldArrays){
    if(!ownsLiveRun(run)||run.finished||run.streamFailed)return;
    const state=liveState(event,run.id,run.awaiting?.quantum);
    if(!state)return;
    const receivedAt=decodedFrom??performance.now();
    const response=viewDeltas.current.accept(state.reply,viewDeltas.current.base('step',run.caseHash),run.caseHash);
    const mergedAt=performance.now();
    if(!run.fields){
      // The JSON path dispatches the same accepted-pose event from the merged view (both paths measured alike).
      const contact=!!(response.view as {contact?:unknown[]}).contact?.length;
      acceptedPoseEvent(run,{loopId:run.id,poseSeq:state.quantum,seq:state.quantum,quantum:state.quantum,inputSeq:state.inputSeq,
        stateId:state.stateId,simulatedS:state.simulatedS,elapsedSeconds:NaN,lagS:state.lagS,committedEpochMs:state.committedEpochMs??NaN,
        startEpochMs:state.startEpochMs,worldTicks:NaN,status:state.status,operation:state.operation??'other',outcomeClass:'',flags:0,receivedAt,
        slots:Object.fromEntries(Object.entries(response.view.slots).map(([name,slot])=>[name,{instrument:slot.instrument,position:slot.position,
          quaternion:slot.quaternion,active:!!slot.active,inserted:!!(slot as {inserted?:boolean}).inserted,
          grip:!!(slot as {grip?:unknown[]}).grip?.length,contact}]))});
    }
    const next=prepareLiveResult(run,checkedLiveEndpoint(current.current.result!,response,state.stateId));
    // The viewer owns these typed FIELD buffers. The store keeps no references.
    if(arrays)Object.defineProperty(next.view,'stateStreamArrays',{value:arrays,enumerable:false});
    run.awaiting={view:next.view,token:String((next as SurgicalResponse&{viewToken?:string}).viewToken??''),quantum:state.quantum};
    const change=surgicalViewChange(next.view);
    const cells=run.intentKind==='grip'?next.view.holds?.[run.slot]?.cells??[]:null;
    if(cells?.length)run.gripCells=cells;
    const releasedCells=run.intentKind==='grip'&&state.operation==='deactivate'?run.gripCells??[]:null;
    const grip=cells===null?null:{slot:run.slot,active:next.view.slots[run.slot]?.active??false,cells,
      deformationMm:cells.map(cell=>next.view.deformation?.[String(cell)]??null),
      ...(releasedCells?{releasedCells,releasedDeformationMm:releasedCells.map(cell=>next.view.deformation?.[String(cell)]??null)}:{})};
    liveDetail('surgical-view-delta',{command:'liveLoop',loopId:run.id,stateId:next.view.stateId,quantum:state.quantum,inputSeq:state.inputSeq,
      startEpochMs:state.startEpochMs,committedEpochMs:state.committedEpochMs??null,skippedBefore:state.skippedBefore,buildMs:state.buildMs,lagS:state.lagS,status:state.status,
      operation:state.operation??null,stop:state.stop??null,reason:next.outcome?.reason??null,...(grip?{grip}:{}),delta:!!change,changed:change?.changed.length??null,changedFields:change?.changed??null,receivedAt,mergeMs:mergedAt-receivedAt,...(arrays?{decodeMs:run.decodeMs??null}:{}),
      handedAt:performance.now()});
    // Give the viewer the accepted field before React starts the panel transition.
    document.dispatchEvent(new CustomEvent('surgical-accepted-field',{detail:{loopId:run.id,quantum:state.quantum,inputSeq:state.inputSeq,
      stateId:next.view.stateId,token:run.awaiting.token,view:next.view,receivedAt,handedAt:performance.now()}}));
    startTransition(()=>setDesiredResult(next));
  }
  function stopLive(run:LiveLoopRun,reason:string){
    run.released=true;
    if(!run.finished)void run.api.liveInput?.({loopId:run.id,stop:reason}).catch(()=>{});
  }
  function interruptLiveInput(run:LiveLoopRun,cause:unknown){
    if(!ownsLiveRun(run)||run.finished)return;
    setError('Live input was interrupted. '+String(cause));
    stopLive(run,'Live input interrupted.');
  }
  function reportLiveInput(run:LiveLoopRun,intent:LiveIntent|null){
    liveDetail('surgical-live-input',{loopId:run.id,seq:run.seq,kind:intent?.kind??'release',slot:intent?.slot??null,apply:intent?.apply??null,
      target:intent?.target??null,holdPosition:!!intent?.holdPosition,finishGesture:!!intent?.finishGesture,at:performance.now()});
  }
  function postLiveInput(run:LiveLoopRun,intent:LiveIntent|null){
    if(run.released||run.finished)return false;
    if(!intent)run.released=true;
    const seq=++run.seq;
    reportLiveInput(run,intent);
    void run.api.liveInput?.({loopId:run.id,seq,...(intent?{intent}:{release:true as const})}).then(receipt=>{
      if(!intent&&(receipt as {accepted?:boolean}|null)?.accepted===false&&ownsLiveRun(run))stopLive(run,'Hold released.');
    }).catch(cause=>{if(seq===run.seq)interruptLiveInput(run,cause);});
    return true;
  }
  /** Input can address only the run started by this control, and release is terminal for that run. */
  function liveInput(intent:LiveIntent|null,signal?:AbortSignal,inputAt?:number){
    const gesture=signal&&episode.current?.gestures.get(signal);
    if(gesture){
      if(!intent){gesture.end('Hold released.',inputAt);return true;}
      if(gesture.over)return false;
      if(handNotes.current.press(gesture.slot,!!intent.apply,performance.now()))setNotesVersion(n=>n+1);
      const goal=goalOfIntent(intent);
      if(goal===undefined||intent.slot!==gesture.slot)return false;
      const run=episode.current!.run;
      if(intent.finishGesture)run.finishGoal(gesture.slot,goal,gesture.finish,inputAt);
      else run.goals({[gesture.slot]:goal},inputAt);
      return true;
    }
    const run=live.current;
    return !!run&&run.signal===signal&&postLiveInput(run,intent);
  }
  // --- persistent episode (stepping revision 3) ---------------------------------------------------------------------
  function episodeApi(api:Partial<SurgicalApi>|null|undefined):EpisodeApi|null{
    return api?.surgicalEpisode&&api.episodeInput&&api.episodeFieldConsumed&&api.onEvent&&api.onStream?api as unknown as EpisodeApi:null;
  }
  function ownsEpisode(owner:EpisodeOwner){
    return episode.current===owner&&owner.generation===generation.current&&current.current.enabled&&current.current.source===owner.source;
  }
  /** Start the episode on the accepted practice state (once; later calls return the running one). */
  function startEpisode(origin?:SurgicalResponse,fromLifecycle=false):EpisodeOwner|null{
    if(episode.current)return episode.current.run.finished?null:episode.current;
    // A reset or an end is replacing the state: only its own idle start may begin an episode meanwhile.
    if(!fromLifecycle&&lifecycle.current?.working)return null;
    const c=current.current,r=c.result,api=episodeApi(c.api);
    if(!api||(origin&&origin!==r)||c.recordingOnly||!c.enabled||!c.source||!r?.practiceEpisode||r.practiceEpisode.episodeId!==r.branchId||r.readOnly||r.verification?.readOnly||
      r.playback||r.position!==r.branches.find(b=>b.id===r.branchId)?.steps||r.view.steppingModelV1?.revision!==3||!acceptedFullCaseState()||busy.current||
      manualRequests.current||replayPendingLease.current!==null||replayLane.current!.active||c.displayFailed)return null;
    pauseFullCase();
    const source=c.source,owner:EpisodeOwner={run:null as unknown as EpisodeRun,source,generation:generation.current,origin:r,ended:Promise.resolve(),goalWaits:new Set(),gestures:new Map()};
    const measure=document.documentElement.dataset.episodeHarness!==undefined;
    // Only a POSE showing a different instrument confirms an exchange. Requests and refusals keep the old policy.
    const mounted=new Map(Object.entries(r.view.slots).map(([name,h])=>[name,h.instrument]));
    const holdOutcomes=new Map<string,EpisodeGoalEvent>();
    const reportGoal=(event:EpisodeGoalEvent,noPurchase=false)=>{
      const detail=episodeOutcomeText(event),message=noPurchase?'Accepted · No purchase.':detail;
      if(message)setEpisodeStatus(s=>s?{...s,message,last:{slot:event.slot,goal:event.goal,status:event.status,outcomeClass:event.outcomeClass}}:s);
      // The Sandbox shows what a hand did on the hand's own card (a refusal in the engine's words), not on the status line. A refused stroke is there already (onStroke).
      if(current.current.sandbox!==false&&!event.reason?.startsWith('NO_CLEAR_STROKE')){
        const reason=event.reason??owner.run.effectOf(event.setSeq)?.noEffectReason??null;
        const instrument=owner.run.poses.newest?.slots[event.slot]?.instrument,toolEffect=current.current.result?.view.catalog.find(t=>t.id===instrument)?.effect;
        const note=goalNote({...event,reason},noPurchase,toolEffect);
        // A failed bring leaves its explanation on the card. A later G has
        // its own outcome, even when the hand was left outside the head.
        if(note&&owner.run.log.started?.engine==='native'&&(event.goal==='hold'||event.goal==='grasp')&&!toolBusy.current.has(event.slot))
          setToolChange(event.slot,null);
        if(handNotes.current.take(event.slot,note,performance.now()))setNotesVersion(n=>n+1);
        if(owner.run.log.started?.engine==='native'&&(event.outcomeClass==='contact-stop'||event.outcomeClass==='contact-limit'||event.status==='partial'))void nameContact(owner,event.slot);
      }
    };
    let clockAt=0;
    let attributedOverloads=0;
    overloadsTold.current=Math.max(overloadsTold.current,overloadCells(r.view.injuryV1));
    owner.run=new EpisodeRun({api,base:r.view,measure,sandbox:c.sandbox!==false,
      onHandGoal:()=>{if(Object.keys(spaces.current).length){spaces.current={};setNotesVersion(n=>n+1);}},
      onRotaryInjury:({slot,instrument,surface})=>{
        if(!ownsEpisode(owner)||current.current.sandbox===false)return;
        const text=handRotaryInjury(slot,instrument,surface);
        if(handNotes.current.take('rotary-'+slot,{text,tone:'refused'},performance.now()))setNotesVersion(n=>n+1);
      },
      onOverload:({slot,instrument,body,count})=>{
        if(!ownsEpisode(owner)||current.current.sandbox===false)return;
        attributedOverloads+=count;
        const text=handOverload(slot,instrument,body);
        if(handNotes.current.take('injury-'+slot,{text,tone:'refused'},performance.now()))setNotesVersion(n=>n+1);
      },
      onView:(view,_pose,motionOnly)=>{
        showEpisodeView(owner,view,undefined,motionOnly);
        // The ledger covers the whole field, including simultaneous tool effects.
        if(!ownsEpisode(owner)||current.current.sandbox===false)return;
        if(!view.injuryV1)return;   // a view from before the stream's injury rows says nothing about them
        const count=overloadCells(view.injuryV1),added=Math.max(0,count-overloadsTold.current);
        const more=added>attributedOverloads;
        attributedOverloads=Math.max(0,attributedOverloads-added);
        overloadsTold.current=count;
        if(!more)return;
        if(handNotes.current.take('injury',{text:overloadNotice,tone:'refused'},performance.now()))setNotesVersion(n=>n+1);
      },
      onControl:event=>{
        if(!ownsEpisode(owner))return;
        liveDetail('surgical-episode-control',{episodeId:owner.run.id,...event,at:performance.now()});
        setPausing(false);
        setEpisodeStatus(s=>s?{...s,paused:event.kind==='paused',simulatedS:event.simulatedS??s.simulatedS??null}:s);
        // The clock is refreshed four times a second: a pause shows the exact seconds the engine stopped at (the chip reads the same).
        const stopped=current.current.sandbox!==false?sessionClock.current.read(owner.run.poses.newest?.elapsedSeconds):null;
        if(stopped!==null)setClockS(stopped);
      },
      onEffects:(effects,receivedAt)=>{
        // The Hands indicator and verifier both require an actual removal reported by the engine.
        if((measure||document.documentElement.dataset.handsMode)&&ownsEpisode(owner)){
          const removed=effects.filter(e=>(e.removedSubSamples??0)>0||(e.removedCells??0)>0).map(e=>({
            slot:e.slot,revision:e.revision,subSamples:e.removedSubSamples??0,cells:e.removedCells??0,
          }));
          if(removed.length)liveDetail('surgical-episode-removal',{episodeId:owner.run.id,removed,at:receivedAt});
        }
        if(!ownsEpisode(owner)||current.current.sandbox===false)return;
        let changed=false;
        for(const effect of effects){
          const hand=owner.run.poses.newest?.slots[effect.slot],tool=current.current.result?.view.catalog.find(t=>t.id===hand?.instrument);
          if(effect.pointer)pointerFollower.current!.take(effect.slot,effect.pointer,effect.operation==='apply'?handNotes.current.pressOf(effect.slot):null);
          let note=effectNote(effect,tool);
          // The generic stop says what the tool is on: the tick's own names, else what the engine was asked (below, at most every 1.5 s), which
          // stays while the hand keeps the pose it was found stopped in (within 0.8 mm and 5 degrees).
          const named=contactNames.current[effect.slot];
          const kept=named&&hand?.position&&!toolMoved(named,hand.position,hand.quaternion&&shaftAxis(hand),.8)?named.text:null;
          if(effect.contactStop&&note?.text==='Stopped at contact.'){const exact=owner.run.poses.newest?.quantum===effect.revision;
            const text=stopNote(exact?hand:null,source?.compartments??[],exact?kept:null);if(text!==note.text)note={text,tone:'effect',stop:true};}
          if(answersAppliedTool(effect,note)&&!toolBusy.current.has(effect.slot))setToolChange(effect.slot,null);
          const mm=current.current.result?.view.scene.resolutionMm;
          if(handNotes.current.takeEffect(effect.slot,effect,note,receivedAt,mm&&mm[0]*mm[1]*mm[2]/64,unassisted()?null:regionWords(source?.compartments),unassisted()&&tool?.id==='scalpel'))changed=true;
          // "Release and retry": a refused motion is dead. A key or drag still held for it must not ask it again, powered, with the next key.
          const newest=owner.run.sender.lastGoal(effect.slot);
          if(note?.admissionRefused&&newest&&newest.seq!==null&&effect.inputSeq>=newest.seq&&[...owner.gestures.values()].some(g=>g.slot===effect.slot))
            endHands('Simulation behind.',effect.slot,undefined,false);
          if(effect.contactStop&&owner.run.log.started?.engine==='native')void nameContact(owner,effect.slot);
        }
        if(changed)setNotesVersion(n=>n+1);
      },
      onPose:pose=>{
        if(!ownsEpisode(owner))return;
        const now=performance.now();
        const clock=current.current.sandbox!==false?sessionClock.current.take(pose):null;
        if(current.current.sandbox!==false){
          const memory=handMemory.current;
          for(const [name,hand] of Object.entries(pose.slots)){
            if(mounted.get(name)!==hand.instrument){
              mounted.set(name,hand.instrument);
              if(hand.instrument)handJaws.current.reset(name);
            }
            const stroke=strokes.current[name as EpisodeSlot];
            if(stroke?.ended!==undefined&&pose.quantum>=stroke.ended){
              delete strokes.current[name as EpisodeSlot];
              setNotesVersion(n=>n+1);
            }
            handJaws.current.pose(name,hand.grip||hand.held,pose.quantum,jawEdits.current[name]??0);
            if(!hand.inserted){if(restPose.current[name])forgetLeft(name);continue;}
            if(owner.run.log.started?.engine==='native'&&handNotes.current.reconcileGrasp(name,hand,now))setNotesVersion(n=>n+1);
            // A tool at rest in contact is asked what it is against (once per rest pose): a lean stopped by turning reports no stop.
            const axis=shaftAxis(hand),rest=restPose.current[name];
            const moved=!rest||toolMoved(rest,hand.position,axis,.2);
            if(moved)restPose.current[name]={pos:[...hand.position],axis,at:now};
            // The card offers the working space of a tool at rest, so it is said again when the tool comes to rest and when it moves off.
            if(moved?rest?.said:!rest.said&&now-rest.at>=restedMs){if(!moved)rest.said=true;setNotesVersion(n=>n+1);}
            if(!moved&&hand.contact&&now-rest.at>600&&owner.run.log.started?.engine==='native')void nameContact(owner,name,true);
            // The stand-off of the last bring stays the working point while the tool stays there, so pressing F again moves nothing.
            const anchor=memory.anchor[name];
            if(anchor&&Math.hypot(...hand.position.map((v,i)=>v-anchor.near[i]))>.5)memory.anchor[name]=null;
            memory.last[name]={position:[...hand.position] as HandPose['position'],quaternion:[...hand.quaternion] as HandPose['quaternion']};
            if(!memory.site&&name==='right')memory.site={position:[...hand.position] as HandPose['position'],quaternion:[...hand.quaternion] as HandPose['quaternion']};
          }
        }
        const warning=behindText(pose.lagS,owner.run.log.started);
        if(now-clockAt>=250){
          clockAt=now;setEpisodeStatus(s=>s?{...s,simulatedS:pose.simulatedS,inputBehind:warning}:s);
          if(clock!==null)setClockS(clock);
        }
        acceptedPoseEvent({id:owner.run.id,caseHash:source.caseHash},{...pose,stateId:`episode:${owner.run.id}:pose:${pose.quantum}`,
          seq:pose.poseSeq,receivedAt:performance.now(),persistentEpisode:true,pollEpisodeFence:owner.run.log.started?.pollEpisodeFence===true,slotGeometryPending:owner.run.pendingSlotGeometry,
          slots:pose.slots});
        const behind=!!(pose.flags&4);
        setEpisodeStatus(s=>s&&(s.behind!==behind||!s.inputBehind!==!warning)?{...s,behind,inputBehind:warning}:s);
        for(const [slot,event] of holdOutcomes){
          if(pose.quantum<event.revision)continue;
          holdOutcomes.delete(slot);
          const hand=pose.slots[slot];
          reportGoal(event,!!hand&&!hand.held&&!hand.grip);
        }
      },
      onStroke:(slot,answer)=>{
        if(!ownsEpisode(owner))return;
        liveDetail('surgical-episode-stroke',{slot,answer,at:performance.now()});
        const message=strokeCard(answer,toolBusy.current.has(slot));
        if(message!==undefined)setToolChange(slot,message===null?null:{stage:null,to:'',message:cardWords(source.compartments)(message)});
      },
      onGoal:event=>{
        if(!ownsEpisode(owner))return;
        liveDetail('surgical-episode-goal',{episodeId:owner.run.id,...event});
        const latest=owner.run.poses.newest,hand=latest?.slots[event.slot];
        if((event.goal==='hold'||event.goal==='grasp')&&(event.status==='done'&&event.outcomeClass==='accepted'||event.status==='partial')){
          if(!latest||latest.quantum<event.revision)holdOutcomes.set(event.slot,event);
          else reportGoal(event,!!hand&&!hand.held&&!hand.grip);
        }else reportGoal(event);
      }});
    episode.current=owner;busy.current=true;responseSource.current=source;setError(null);setFault(null);
    setEpisodeStatus({episodeId:owner.run.id,message:null,behind:false,last:null,paused:false,simulatedS:null});
    lastEnd.current={at:0,clean:true,started:performance.now()};
    // The hidden harness reads the episode's own record (inputs, poses, applied fields, goal ends).
    if(measure){
      const harness=globalThis as {__resectionlabSwitchPaths?:typeof switchReferencePaths;__resectionlabEpisode?:EpisodeRun;__resectionlabEndSession?:(reason:string)=>Promise<void>};
      harness.__resectionlabEpisode=owner.run;
      harness.__resectionlabSwitchPaths=switchReferencePaths;
      harness.__resectionlabEndSession=async reason=>{
        if(!ownsEpisode(owner))throw new Error('Session no longer owns its episode');
        // End without a pause command or a subsequent idle restart. Let the endpoint install.
        sandboxIntent.current='paused';
        await stopEpisode(reason);
      };
    }
    liveDetail('surgical-episode-start',{episodeId:owner.run.id,stateId:r.view.stateId,at:performance.now()});
    owner.ended=owner.run.run(source.caseHash,backendResult.current?.view.stateId??r.view.stateId,r.practiceEpisode.episodeId).then(summary=>finishEpisode(owner,summary));
    return owner;
  }
  function showEpisodeView(owner:EpisodeOwner,view:SurgicalView,queuedAt?:number,motionOnly=false){
    if(!ownsEpisode(owner))return;
    if(owner.endpoint||owner.run.finished)return;
    const episodeDisplay=view.episodeDisplay;
    // The viewer's time chip reads the Sandbox clock, the same seconds as the panel.
    if(current.current.sandbox!==false&&episodeDisplay&&queuedAt===undefined&&episodeDisplay.elapsedSeconds!==null)
      episodeDisplay.elapsedSeconds=sessionClock.current.read(episodeDisplay.elapsedSeconds)??episodeDisplay.elapsedSeconds;
    const arrivedAt=performance.now();
    // The acknowledged geometry is owed as soon as the FIELD is applied, including for a queued view.
    const ordered=owner.run.orderedUnits;
    const queued=(ordered||owner.run.nativeFront)&&!!owner.drawing;
    if(queuedAt===undefined||owner.run.nativeFront&&!ordered)
      liveDetail('surgical-episode-geometry-demand',{display:episodeDisplay,sceneId:view.scene?.sceneId,view,queued,ordered});
    // A cut in progress owns its worker result. Keep later units in decode order.
    if(queued&&ordered){
      (owner.units??=[]).push({view,at:arrivedAt});
      return;
    }
    if(queued){owner.queued={view,at:arrivedAt};return;}
    if(owner.drawing){
      const pending=owner.drawing.episodeDisplay?.fieldRevisions;
      const next=episodeDisplay?.fieldRevisions;
      const cut=['materialBoundaryV1','removed'].some(field=>(next?.[field]??0)>(pending?.[field]??0));
      // A cumulative resend or pause flush can supersede the sample awaiting its fence.
      const supersedes=owner.run.awaitingDisplay(view)&&!owner.run.awaitingDisplay(owner.drawing);
      if(!cut&&!supersedes){owner.queued={view,at:arrivedAt};return;}
      owner.queued=undefined;
    }
    owner.drawing=view;
    owner.run.admitDisplay(view);
    const next={...owner.origin,view} as SurgicalResponse;
    const handedAt=performance.now();
    if(queuedAt!==undefined)measureEpisodeField(ordered?'unit-queue':'view-queue',queuedAt,{episodeId:owner.run.id,revision:episodeDisplay?.revision});
    document.dispatchEvent(new CustomEvent('surgical-accepted-field',{detail:{loopId:owner.run.id,quantum:episodeDisplay?.revision??0,
      stateId:view.stateId,view,receivedAt:handedAt,handedAt,queuedUnit:ordered&&queuedAt!==undefined}}));
    const displayed=current.current.result?.view.episodeDisplay;
    // Reuse the bound renderer only under the same case, controls and
    // raster checks as a motion update. A successor dequeued from inside
    // submission always goes through normal React admission.
    const resident=ordered&&queuedAt===undefined;
    const wall=materialBoundaryOf(view),wallHere=!!wall&&engineWalls.has(wall);   // nothing is left to wait for
    const installed=resident&&(motionOnly||wallHere||nativeFirstSurface())&&motion.current?.(next);
    if(!installed){
      if(resident&&motionOnly)flushSync(()=>setDesiredResult(next));
      else if(episodeGeometryPending(displayed,episodeDisplay??null))setDesiredResult(next);
      else startTransition(()=>setDesiredResult(next));
    }
    measureEpisodeField('view-handoff',handedAt,{episodeId:owner.run.id,revision:episodeDisplay?.revision});
  }
  /** A held LiveManipulation gesture as episode goals: resolves when the gesture ends (its release goal sent). */
  function runEpisodeGesture(intent:LiveIntent,origin?:SurgicalResponse,signal?:AbortSignal,inputAt?:number):Promise<LiveLoopSummary|null>{
    const grip=intent.kind==='grip';
    const view=current.current.result?.view;
    if(grip&&(!suctionGripAvailable(view,intent.slot)||view?.slots[intent.slot]?.active))return Promise.resolve(null);
    const owner=signal?.aborted?null:startEpisode(origin),goal=goalOfIntent(intent);
    if(!owner||goal===undefined||!signal||(intent.slot!=='left'&&intent.slot!=='right'))return Promise.resolve(null);
    const slot=intent.slot as EpisodeSlot;
    return new Promise(resolve=>{
      let releasing=false;
      const done=(reason:string,gripNeutralized?:boolean)=>{
        if(!owner.gestures.delete(signal))return;
        if(handNotes.current.press(slot,false,performance.now()))setNotesVersion(n=>n+1);
        signal.removeEventListener('abort',abort);
        resolve({reason,gripNeutralized} as LiveLoopSummary);
      };
      const end=(reason:string,releasedAt?:number)=>{
        if(!owner.gestures.has(signal))return;
        if(grip&&!owner.run.finished){
          if(releasing)return;
          releasing=true;
          const posted=owner.run.once(suctionGripTransition(slot,{},false),releasedAt);
          if(posted){void owner.run.waitForSafety(slot).then(ok=>done(ok?'Hold released.':'Grip release failed.',ok));return;}
          done('Grip release failed.');return;
        }
        if(!owner.run.finished)owner.run.goals({[slot]:null},releasedAt);
        done(reason);
      };
      const abort=()=>end('Hold released.');
      const finish=(event:EpisodeGoalEvent|null)=>done(event?episodeOutcomeText(event)??'Stopped.':'Goal ended.');
      if(handNotes.current.press(slot,!!intent.apply,performance.now()))setNotesVersion(n=>n+1);
      owner.gestures.set(signal,{slot,end,finish});
      signal.addEventListener('abort',abort,{once:true});
      if(grip)owner.run.once(suctionGripTransition(slot,intent.parameters??{},true),inputAt);
      if(intent.finishGesture)owner.run.finishGoal(slot,goal,finish,inputAt);
      else if(goal||!grip)owner.run.goals({[slot]:goal},inputAt);
    });
  }
  /** Stop the running episode and wait until its committed endpoint is shown (or the stop failed). */
  async function stopEpisode(reason:string){
    const owner=episode.current;
    if(!owner)return;
    owner.run.stop(reason);
    await owner.ended;
  }
  async function finishEpisode(owner:EpisodeOwner,summary:EpisodeSummary|null){
    const run=owner.run;
    lastEnd.current={at:performance.now(),native:run.log.started?.engine==='native',started:lastEnd.current?.started??0,clean:!!summary&&summary.status!=='failed'&&!run.failed};
    for(const gesture of [...owner.gestures.values()])gesture.end(summary?.reason??'Episode ended.');
    liveDetail('surgical-live-end',{loopId:run.id,at:performance.now(),reason:summary?.reason??run.failed,stateId:summary?.stateId??null});
    liveDetail('surgical-episode-end',{episodeId:run.id,at:performance.now(),summary,failure:run.failed});
    try{
      if(owner.discarded||!ownsEpisode(owner)||!current.current.api?.surgicalRehearsal)return;
      // The endpoint the episode committed: an ordinary full view of it (fields the stream does not carry included).
      viewDeltas.current.clear();
      const full=await current.current.api.surgicalRehearsal({caseHash:owner.source.caseHash,command:'inspect',viewBase:'',practiceHistory:'selected'});
      if(!ownsEpisode(owner))return;
      const next=prepareLiveResult(owner,checkedLiveEndpoint(owner.origin,viewDeltas.current.accept(full,'',owner.source.caseHash),summary?.stateId));
      const shown=new Promise<boolean>(settle=>{owner.endpoint={response:next,settle};});
      setDesiredResult(next);
      await shown;
      if(!summary||summary.status==='failed'||run.failed){
        const explanation=(summary?.failure as {message?:string}|undefined)?.message;
        // A Sandbox whose native physics cannot run never started: the sidecar's sentence says why and what to do.
        const refused=/PHYSICS_WORLD_UNAVAILABLE: ([\s\S]*)$/.exec(run.failed??'')?.[1];
        const message=refused??'The episode ended: '+(run.failed??explanation??summary?.reason??'transport failure')+'.';
        setError(message);
        if(current.current.sandbox!==false)setFault(f=>keepEngineFault(f,{kind:'start',message}));
      }
    }catch(cause){
      if(ownsEpisode(owner)){viewDeltas.current.clear();current.current.displayFailed=true;setDisplayFailed(true);
        const message='The episode endpoint could not be recovered. Inspect the practice checkpoint before continuing. '+String(cause);
        setError(message);
        if(current.current.sandbox!==false)setFault(f=>keepEngineFault(f,{kind:'start',message:'The episode ended and its last state could not be shown.'}));}
    }finally{
      if(episode.current===owner){episode.current=null;if(owner.generation===generation.current)busy.current=false;setEpisodeStatus(null);}
    }
  }
  // --- Sandbox (docs/desktop-workflow.md): the same episode, started without a goal ------------------------------------
  /** Start the episode with no goal: the simulated clock runs and physics evolves while the hands stay still. */
  function startIdleEpisode(){return !!startEpisode(undefined,true);}
  /** End the held input of one hand (a tool change, a Bring or another command of its tool), or of both. `moves`: the command replaces the tool or
   * carries it away, which ends a pivot set behind its tip too. */
  function endHands(reason:string,hand?:string,inputAt?:number,moves=!!hand){
    if(!hand)for(const name of [...brings.current.keys()])cancelBring(name,inputAt,'interrupted');
    for(const gesture of [...(episode.current?.gestures.values()??[])])if(!hand||gesture.slot===hand){gesture.over=true;gesture.end(reason,inputAt);}
    // A drag or key that has sent nothing yet has no gesture here: the steering puts it down too, now, not at its next render.
    liveDetail('sandbox-hand-input-end',{slot:hand??null,moves});
  }
  async function discardAndStop(reason:string):Promise<boolean>{
    const owner=episode.current;
    if(!owner)return true;
    owner.discarded=true;
    owner.run.detach();
    owner.endpoint?.settle(false);
    owner.run.stop(reason);
    let timer:ReturnType<typeof setTimeout>|undefined;
    const stopped=await Promise.race([owner.ended.then(()=>true),new Promise<boolean>(resolve=>{timer=setTimeout(()=>resolve(false),30000);})]);
    clearTimeout(timer);
    return stopped;
  }
  /** The bridge's `resetPractice`: the retained prepared start under a new episode id, installed like a fresh resume. Every way it can
   * fail rejects with its reason (refused, throwing, a view that does not install in time, another source meanwhile). */
  async function resetToBaseline():Promise<boolean>{
    const c=current.current,r=c.result,api=c.api,base=baseline.current,source=c.source;
    if(!source||!api?.surgicalRehearsal||!r?.practiceEpisode||!c.enabled)throw Error('The Sandbox has no open practice state to reset.');
    if(!base)throw Error('PRACTICE_BASELINE_MISSING: this session retained no prepared start. Reopen the Sandbox.');
    // A reset whose view failed to install still moved the engine: the next one names the episode the engine now holds.
    const token=generation.current,previous=(desired.current.result?.practiceEpisode??r.practiceEpisode).episodeId;
    const gone=()=>token!==generation.current||current.current.source!==source;
    busy.current=true;setError(null);
    try{
      viewDeltas.current.clear();
      const wire=await withinMs(api.surgicalRehearsal({caseHash:source.caseHash,command:'resetPractice',expectedEpisodeId:previous,practiceHistory:'selected',
        nativeResetJson:lastEnd.current?.native||undefined}),
        sandboxWaits.resetMs,'The reset did not answer in time.');
      if(gone())throw Error('The case changed during the reset.');
      if(!wire)throw Error('The reset returned no state.');
      const reply:SurgicalResponse={...wire,view:typeof wire.view==='string'?JSON.parse(wire.view):wire.view};
      if(!matchesResetBaseline(base,previous,reply))throw Error('The reset state does not match the retained prepared start.');
      const next=prepareLiveResult({source},reply);
      const band=lastEnd.current?.native&&materialBoundaryOf(next.view);
      if(band)nativeResetBands.add(band);
      const shown=new Promise<boolean>(settle=>{installing.current={response:next,settle};});
      setDesiredResult(next);
      const ok=await withinMs(shown,sandboxWaits.installMs,'The reset state did not appear in time.').catch(cause=>{if(installing.current?.response===next)installing.current=null;throw cause;});
      if(installing.current?.response===next)installing.current=null;
      if(gone())throw Error('The case changed during the reset.');
      if(!ok)throw Error('The reset state could not be displayed.');
      setPath([]);setSlot('right');
      // A reset is the one thing that zeroes the clock and clears the notes of the hands.
      sessionClock.current.reset();setClockS(0);handNotes.current.clear();forgetPointer();forgetContacts();setToolChanges({});toolBusy.current.clear();placedLeft.current={};handJaws.current.reset();strokes.current={};handMemory.current={last:{left:null,right:null},site:null,anchor:{left:null,right:null},refused:handMemory.current.refused,admitted:handMemory.current.admitted};setNotesVersion(n=>n+1);
      return true;
    }finally{if(token===generation.current)busy.current=false;}
  }
  // The transition owner belongs to the session (it is dropped with the source), never to a render: a render only rebinds its closures.
  const lifecycle=useRef<SandboxLifecycle|null>(null);
  const lifecyclePort:SandboxPort={endHands,
    pauseEngine:()=>{const owner=episode.current;if(!owner||owner.run.finished||owner.discarded)return false;setPausing(true);return !!owner.run.pause();},
    resumeEngine:()=>{const owner=episode.current;return !!owner&&!owner.run.finished&&!owner.discarded&&!!owner.run.resume();},
    discardAndStop,resetToBaseline,startIdle:startIdleEpisode};
  if(lifecycle.current)lifecycle.current.bind(lifecyclePort);
  const sandboxLifecycle=()=>lifecycle.current??=new SandboxLifecycle(lifecyclePort);
  /** Pause: hand inputs end, then the engine pauses (cancels goals, deactivates transient tools). Idempotent. */
  function pauseSandbox(inputAt?:number){
    sandboxIntent.current='paused';
    return sandboxLifecycle().pause('Paused.',inputAt);
  }
  /** Leaving the Sandbox tab: the same pause; the session, its state and its baseline stay. */
  function leaveSandbox(){
    sandboxIntent.current='paused';
    return sandboxLifecycle().leave();
  }
  /** Operate or Navigate. Navigate sends no tool input: held inputs end first, then LiveManipulation is disarmed. */
  function setSandboxInputMode(mode:SandboxInputMode,inputAt?:number){
    if(mode==='navigate')sandboxLifecycle().navigate(inputAt);
    setSandboxMode(mode);
  }
  /** An instrument exchange for a hand, from the episode's own catalogue (the engine refuses it while inserted, active or held). */
  function exchangeSandbox(slot:EpisodeSlot,instrument:string,inputAt?:number){
    if(sandboxLifecycle().exchange(slot,inputAt))runEpisodeControl({kind:'exchange',slot,instrument},inputAt);
  }
  const setToolChange=(slot:string,status:ToolChangeStatus|null)=>setToolChanges(all=>{
    if(!status&&!all[slot])return all;
    const next={...all};
    if(status)next[slot]=status;else delete next[slot];
    return next;
  });
  function cancelBring(slot:EpisodeSlot,at=performance.now(),reason='cancelled by input'){
    const stop=brings.current.get(slot);
    stop?.(at,reason);
    return !!stop;
  }
  /** One deadline per hand, including clearance and retries. A stale reply cannot release a newer owner. */
  function startBring(owner:EpisodeOwner,slot:EpisodeSlot,point?:readonly number[]|null,action='Bring'){
    const changed=staleSince(),controller=new AbortController();
    const stale=()=>controller.signal.aborted||changed()||episode.current!==owner||owner.run.finished;
    const stop=(at:number,reason:string)=>{
      if(brings.current.get(slot)!==stop)return;
      controller.abort();
      clearTimeout(timer);
      brings.current.delete(slot);
      // Even while asking the first question, notify the engine to retire this hand's search.
      if(episode.current!==owner||owner.run.finished||owner.discarded)return;
      if(!owner.run.goals({[slot]:null},at).length)owner.run.sender.send({command:'cancelGoal',slot},at);
      const hand=handNow(owner,slot);
      const where=!hand?'position unknown':!hand.inserted?'outside the head':point?
        Math.hypot(...hand.position.map((v,i)=>v-point[i])).toFixed(1)+' mm from the pointed place':'in the field';
      forgetWorking(handMemory.current,slot);
      freeHand(slot);
      setToolChange(slot,{stage:null,to:'',message:`${action} ${reason}. Last reported ${slot} tip position: ${where}.`});
    };
    const timer=setTimeout(()=>stop(performance.now(),'timed out'),bringLimits.totalMs);
    brings.current.set(slot,stop);
    return {stale,signal:controller.signal,finish:()=>{
      clearTimeout(timer);
      if(brings.current.get(slot)===stop){brings.current.delete(slot);freeHand(slot);}
    }};
  }
  /** The longest a bring or tool-change step waits for the engine to end one goal (a 250 mm withdrawal takes well under half of it). */
  const goalWaitMs=90000;
  const stallLimits={ms:1500,movedMm:.2};
  const endPoseWaitMs=250;
  /** One goal sent and waited for: resolves when the engine ends it (or refuses or cancels it, in the engine's own words). */
  function sendGoalAndWait(owner:EpisodeOwner,goal:EpisodeGoal,stale:()=>boolean,inputAt?:number,signal?:AbortSignal):Promise<GoalResult>{
    return new Promise(resolve=>{
      // A sequence (a bring or a tool change) that a pause, reset, end or a newer episode has passed over sends nothing more.
      if(stale()||episode.current!==owner||owner.run.paused){resolve({ok:false,status:'cancelled',reason:null});return;}
      const entry=owner.run.once(goal,inputAt);
      if(!entry){resolve({ok:false,status:'refused',reason:'the session is not taking input'});return;}
      noteJaws(goal,entry);
      // A goal the engine never ends must not hold a hand: after `goalWaitMs` it is stopped and the sequence says so.
      let settled=false,stallTimer:ReturnType<typeof setInterval>|undefined;
      const retire=()=>{
        settled=true;clearTimeout(watchdog);clearInterval(stallTimer);
        signal?.removeEventListener('abort',cancel);
        owner.goalWaits.delete(cancel);
      };
      const cancel=()=>{retire();resolve({ok:false,status:'cancelled',reason:null});};
      owner.goalWaits.add(cancel);
      signal?.addEventListener('abort',cancel,{once:true});
      const watchdog=setTimeout(()=>{
        retire();owner.run.goals({[goal.slot]:null},inputAt);
        resolve({ok:false,status:'cancelled',reason:'NO_ANSWER'});
      },goalWaitMs);
      // The native world has no guard that refuses a sweep: a hand whose force cap holds it keeps pushing for ever. A move that the cap has held
      // in one place for `stallMs` is stopped here and told as a refusal, so the sequence goes on to its next approach or says what is in the way.
      if(goal.kind==='move'&&owner.run.log.started?.engine==='native'){
        let held:{at:number;position:readonly number[]}|null=null;
        stallTimer=setInterval(()=>{
          const hand=owner.run.poses.newest?.slots[goal.slot];
          if(settled||!hand){clearInterval(stallTimer);return;}
          const moved=held?Math.hypot(...hand.position.map((v,i)=>v-held!.position[i])):0;
          if(!hand.contactLimited||!held||moved>stallLimits.movedMm){held=hand.contactLimited?{at:performance.now(),position:[...hand.position]}:null;return;}
          if(performance.now()-held.at<stallLimits.ms)return;
          retire();
          owner.run.goals({[goal.slot]:null},inputAt);
          resolve({ok:false,status:'partial',reason:'CONTACT_FORCE_LIMIT'});
        },100);
      }
      owner.run.onGoalEnd(entry,event=>{
        if(settled)return;
        retire();
        if(!event){
          handJaws.current.missed(goal.slot,entry);
          resolve({ok:false,status:entry.disposition??'refused',reason:entry.refusalReason??owner.run.effectOf(entry.seq)?.noEffectReason??null});
          return;
        }
        // The engine ends an exchange as `accepted`, a withdrawal as `done`; a refusal says so in its status or outcome class.
        const ok=(event.status==='done'||event.status==='accepted')&&!(event.outcomeClass??'').startsWith('refused');
        const result={ok,status:event.status,reason:ok?null:event.reason??owner.run.effectOf(event.setSeq)?.noEffectReason??
          (event.status==='cancelled'||event.status==='replaced'?null:event.outcomeClass)};
        // Where a move ended is judged from the pose of the tick it ended on: the event can overtake poses held up on a busy page.
        const drawn=()=>goal.kind!=='move'||owner.run.finished||(owner.run.poses.newest?.quantum??Infinity)>=event.revision;
        if(drawn()){resolve(result);return;}
        const answer=()=>{document.removeEventListener('surgical-accepted-pose',check);clearTimeout(late);resolve(result);};
        const check=()=>{if(drawn())answer();},late=setTimeout(answer,endPoseWaitMs);
        document.addEventListener('surgical-accepted-pose',check);
      });
    });
  }
  /** The newest accepted state of a hand (POSE frames), with its pose. */
  function handNow(owner:EpisodeOwner,name:string):(HandNow&HandPose&{contact:boolean;contactLimited:boolean;softReactionN?:number;stiffForceN?:number|null;stopTip?:StopBody|null;stopShaft?:StopBody|null;instrumentTip?:StopBody|null;instrumentShaft?:StopBody|null;engine:{id:string;revision:number;inputSeq:number}})|null{
    const pose=owner.run.poses.newest,hand=pose?.slots[name];
    return hand&&pose?{engine:{id:owner.run.id,revision:pose.quantum,inputSeq:pose.inputSeq},instrument:hand.instrument,inserted:hand.inserted,active:hand.active,grip:hand.grip,held:hand.held,...(hand.placed?{placed:true}:{}),placedReactionN:hand.placedReactionN,position:[...hand.position] as HandPose['position'],
      quaternion:[...hand.quaternion] as HandPose['quaternion'],contact:hand.contact,contactLimited:!!hand.contactLimited,softReactionN:hand.softReactionN,
      stiffForceN:hand.stiffForceN,stopTip:hand.stopTip,stopShaft:hand.stopShaft,instrumentTip:hand.instrumentTip,instrumentShaft:hand.instrumentShaft}:null;
  }
  const mateOf=(name:string)=>name==='left'?'right':'left';
  /** A tool sequence of this hand is over, however it ended: its progress words go and it takes input again. */
  function freeHand(slot:string){
    toolBusy.current.delete(slot);
    setToolChanges(all=>all[slot]?.stage?{...all,[slot]:{...all[slot],stage:null}}:all);
  }
  /** Whether a Bring is on its way by the engine's word: it answered the question of the way in, or (the prepared targets, which it is not asked
   * about) it has accepted the tool outside the head. Never the key press. */
  const arrives=(sited:boolean,stage:ToolChangeStage,inserted?:boolean)=>sited||stage==='moving'&&!inserted;
  /** Where this hand last worked: the working point of the last bring while the tool has not left its stand-off, else its last tip. */
  function lastWorked(name:string):HandPose|null{
    const last=handMemory.current.last[name],anchor=handMemory.current.anchor[name];
    return last&&anchor?{position:[...anchor.point] as HandPose['position'],quaternion:last.quaternion}:last??null;
  }
  const anchorHand=(owner:EpisodeOwner,name:string,point:HandPose['position'])=>{
    const hand=handNow(owner,name);
    if(hand?.inserted)handMemory.current.anchor[name]={point:[...point] as HandPose['position'],near:hand.position};
  };
  function bringPort(owner:EpisodeOwner,stale:()=>boolean,inputAt:number|undefined,signal:AbortSignal):BringPort{
    return {send:goal=>sendGoalAndWait(owner,goal,stale,inputAt,signal),hand:name=>handNow(owner,name),
      ...(useReference('native-far-approach')?{}:{view:fieldView}),
      stopOnContact:(owner.run.log.started as {nativeWorld?:{stopOnContact?:boolean}}|undefined)?.nativeWorld?.stopOnContact===true,
      contactName:slot=>touchingText(owner,slot)};
  }
  /** Whether the lifecycle has moved (pause, reset, end) since a sequence began: it then stops where it is. */
  /** The unassisted display carries no authored plan: neither the opening's targets nor the prepared site is a place to go, so F needs one pointed at
   * unless a tool has already worked somewhere. */
  function shownPlan(){return unassisted()?null:current.current.plan;}
  function authoredSite(){return unassisted()?null:handMemory.current.site;}
  /** An intact start's planned opening on the displayed scalp: the working point of F while no pointer, tip or other hand defines one. */
  function plannedSite(){const plan=shownPlan();return !plan?null:plannedOpeningSite(plan,current.current.result?.view?.operativeExposureV1?.exteriorNormalRas,surfaceAhead);}
  /** Where the engine says a tool can work: the registered pial site nearest the working point (the pointer's surface point, the hand's last tip, the other
   * hand's tip at least `siteSeparationMm` away), approached parallel to the corridor's own outward axis. Null where the start answers a refusal (the intact
   * head before the dura is open), so the rules of `planBring` apply there. */
  async function engineSitePlan(owner:EpisodeOwner,slot:string,pointer:HandPose['position']|null,last:HandPose|null,noPress=false,signal?:AbortSignal):Promise<{plan:BringPlan}|{refused:string}|null>{
    const ask=current.current.api?.sandboxWorkingSite;
    if(!ask)return null;
    const mate=handNow(owner,mateOf(slot)),mine=handNow(owner,slot);
    const target=workingPoint({pointer,last,other:mate?{inserted:mate.inserted,position:mate.position}:null,site:authoredSite()});
    if(!target)return null;
    // On the native world the choice of site is the world's own (physics_clearance): the nearest site from which this hand's tool has a clear approach
    // given every other tool in the field now, so no fixed separation from the other tip is asked. The Python engine keeps its rule.
    const roll=mine?.quaternion??handMemory.current.site?.quaternion;
    let reply:Awaited<ReturnType<typeof ask>>|null=null,failure:string|null=null;
    try{reply=await withinMs(ask({caseHash:owner.source.caseHash,...siteQuestion(owner.run.log.started?.engine==='native',slot,target.point,mate,roll,noPress)}),bringLimits.siteMs,'Clearance search timed out',signal);}
    catch(error){failure=error instanceof Error?error.message:String(error);}
    if(failure!==null){liveDetail('surgical-episode-working-site',{slot,from:target.source,target:target.point,error:failure,at:performance.now()});return siteFailure(slot,failure);}
    if(reply?.status==='touching')return null;
    liveDetail('surgical-episode-working-site',{slot,from:target.source,target:target.point,mate:mate?.inserted?[...mate.position]:null,answer:reply?reply.status==='site'?{distanceMm:reply.distanceFromPointMm,veins:reply.veinEstimateVoxels,site:reply.siteRasMm,approach:reply.approachRasUnit,surface:reply.surface??null,rule:reply.rule??null,yielding:reply.yielding??null,snappedMm:reply.snappedMm??null,clearance:reply.clearance??null}:{code:reply.code,reason:reply.reason}:null,at:performance.now()});
    if(reply?.status==='site'&&unassisted()){
      const layers=owner.source.compartments;
      reply={...reply,surface:unassistedWords(layers)(reply.surface),yielding:reply.yielding&&unassistedNames(reply.yielding,layers)};
    }
    const outcome=siteOutcome(slot,reply,roll,owner.run.log.started?.engine==='native',!unassisted());
    return outcome&&'refused' in outcome?{refused:cardWords(owner.source.compartments)(outcome.refused)}:outcome;
  }
  /** Ask the engine what the hand is touching, and with `space` (the user's request) the working space about its axis at its tip; what it names is kept under the pose asked in. */
  async function askTouching(owner:EpisodeOwner,slot:string,space=false){
    const ask=current.current.api?.sandboxWorkingSite,hand=handNow(owner,slot);
    if(!ask||!hand)return null;
    const pos=[...hand.position],axis=shaftAxis(hand),mate=mateOf(slot),mateWasIn=!!handNow(owner,mate)?.inserted;
    let reply:Awaited<ReturnType<typeof ask>>;
    try{reply=await ask({caseHash:owner.source.caseHash,pointRasMm:[...pos],slot,touching:space?{freedomAxis:[...axis]}:true});}catch{return null;}
    if(reply?.status!=='touching')return null;
    const met=reply.contacts;   // the engine's own names, for the harness's record
    if(unassisted())reply={...reply,contacts:unassistedContacts(reply.contacts,owner.source.compartments)};
    const said=estimatedWords(owner.source.compartments),text=said(contactText(reply.contacts)),tool=reply.contacts.some(c=>c.kind==='tool'),other=handNow(owner,mate);
    // An answer that was still on its way when the other tool left can name it: that name is not kept (a tool left holding tissue is still there).
    const gone=tool&&mateWasIn&&!other?.inserted&&!other?.placed&&!placedLeft.current[mate]&&!placedLeft.current[slot];
    // Kept for the card only where the tick does not name contacts; a working-space answer is returned to its own asker.
    if(text&&!gone&&handNow(owner,slot)?.inserted&&handNow(owner,slot)?.stiffForceN===undefined)contactNames.current[slot]={text,on:said(stoppedOnWords(reply.contacts)),at:performance.now(),pos,axis,stiff:reply.contacts.some(c=>c.kind!=='soft'),tool};
    else delete contactNames.current[slot];
    return {reply,text,met};
  }
  /** What the hand is touching now, as the card words it; null when the engine names nothing. */
  async function touchingText(owner:EpisodeOwner,slot:string):Promise<string|null>{
    return namedNow(handNow(owner,slot),owner.source.compartments??[],
      async()=>estimatedWords(owner.source.compartments)(contactList((await askTouching(owner,slot))?.reply.contacts)));
  }
  /** What the hand was last found stopped on, while it keeps that pose (within 0.8 mm and 5 degrees): the card names it after its note has faded. */
  function stoppedOn(slot:string):{text:string;on:string|null;stiff:boolean}|null{return atPose(slot,contactNames.current[slot]);}
  /** The working space asked for at the pose the hand keeps. */
  function workingSpaceAt(slot:string){return atPose(slot,spaces.current[slot]);}
  function atPose<T extends {pos:number[];axis:number[]}>(slot:string,found:T|undefined):T|null{
    const owner=episode.current,hand=owner?handNow(owner,slot):null;
    return found&&hand&&!toolMoved(found,hand.position,shaftAxis(hand),.8)?found:null;
  }
  /** A hand the engine stopped at contact says what it is stopped on (the world's contact report has flags, not materials): the touching query on a copy of the world. */
  async function nameContact(owner:EpisodeOwner,slot:string,resting=false){
    const now=performance.now(),held=handNow(owner,slot);
    // Where the engine's tick names what the tool touches (POSE revision 4) the card says that, and nothing is asked: a late answer
    // would keep a name past its contact. A tool at rest is not asked about while a tool is being changed or brought, or while it is switched on.
    if(!held||held.stiffForceN!==undefined||resting&&(toolBusy.current.size||held.active))return;
    if(!contactAskNeeded(contactAsked.current[slot],now,held.position,shaftAxis(held)))return;
    contactAsked.current[slot]={at:now,pos:[...held.position],axis:shaftAxis(held)};
    const found=await askTouching(owner,slot);
    if(!found)return;
    const {reply,text,met}=found;
    liveDetail('surgical-episode-contact',{slot,contacts:met,text,restoreMs:reply.clearance?.restoreMs??null,queryMs:reply.clearance?.queryMs??null,askedMs:performance.now()-now,at:performance.now()});
    const note=resting?estimatedWords(owner.source.compartments)(restContactNote(reply.contacts)):text;
    if(note&&handNotes.current.take(slot,{text:note,tone:'effect',stop:true},performance.now()))setNotesVersion(n=>n+1);
    else if(resting&&text)setNotesVersion(n=>n+1);   // the name alone: the depth line reads it
  }
  /** Whether the card can offer the working space of this hand's tool now (`spaceOffered`). */
  function spaceAskable(slot:string):boolean{
    const owner=episode.current,hand=owner?handNow(owner,slot):null,rest=restPose.current[slot];
    return !!owner&&!!hand&&spaceOffered({native:owner.run.log.started?.engine==='native',inserted:hand.inserted,active:hand.active||handNotes.current.applying(slot),
      stillMs:rest&&!toolMoved(rest,hand.position,shaftAxis(hand),.2)?performance.now()-rest.at:0,busy:toolBusy.current.size>0,measuring:spaces.current[slot]?.state==='measuring'});
  }
  /** The working space about a resting tip, measured only when the card's button asks: nothing else waits for it or changes with it. The engine gives up
   * past its time budget or when a tool is used. The answer replaces the "measuring" it was asked with, wherever the tool is by then; a goal posted or a
   * Reset since has dropped that, and the answer with it. */
  async function measureSpace(slot:string){
    const owner=episode.current,hand=owner?handNow(owner,slot):null;
    if(!owner||!hand||!spaceAskable(slot))return;
    const asking:(typeof spaces.current)[string]={state:'measuring',text:measuringText,pos:[...hand.position],axis:shaftAxis(hand)};
    spaces.current[slot]=asking;setNotesVersion(n=>n+1);
    const asked=performance.now(),found=await askTouching(owner,slot,true),hard=found?.reply.freedom;
    const line=cardWords(owner.source.compartments)(workingSpaceText(hard,found?.reply.freedomTouchFree));
    liveDetail('surgical-episode-working-space',{slot,text:line,spaceMs:found?.reply.clearance?.spaceMs??null,askedMs:performance.now()-asked,at:performance.now()});
    if(spaces.current[slot]!==asking||episode.current!==owner)return;
    spaces.current[slot]={...asking,state:hard&&!('notMeasured' in hard)?'measured':'notMeasured',text:line??notMeasuredText+'.'};
    setNotesVersion(n=>n+1);
  }
  /** Each hand owns its sequence. The engine checks both tools on every sweep. */
  function refuseBusy(slot:EpisodeSlot){
    return toolBusy.current.has(slot);
  }
  function staleSince(){const life=sandboxLifecycle(),epoch=life.epoch;return ()=>life.epoch!==epoch||life.working;}
  /** F: bring the hand's tool to a stand-off a few millimetres clear of the working point (pointer surface, the hand's last tip, the
   * other hand's tip, the prepared site), through `place` and `move` goals only, and say what happened on the hand's card. */
  async function bringHand(slot:EpisodeSlot,pointer:HandPose['position']|null=null,inputAt?:number):Promise<boolean>{
    const owner=episode.current;
    if(!owner||owner.run.finished||owner.discarded){setToolChange(slot,{stage:null,to:'',message:'The session is not running.'});return false;}
    if(owner.run.paused){setToolChange(slot,{stage:null,to:'',message:'Resume the session first (K), then press F.'});return false;}
    if(refuseBusy(slot))return false;
    if(!sandboxLifecycle().bring(slot,inputAt)){setToolChange(slot,{stage:null,to:'',message:'The session is changing state (pause, reset or end). Try again in a moment.'});return false;}
    const job=startBring(owner,slot,pointer),stale=job.stale;
    toolBusy.current.add(slot);
    setToolChange(slot,{stage:'moving',asking:true,to:'',message:null});
    try{
      const mate=handNow(owner,mateOf(slot)),view=current.current.result?.view,mine=handNow(owner,slot);
      // A pointed Bring always asks about that surface, even in Assisted.
      const aimed=pointer?null:openingTarget(shownPlan(),mine?.instrument);
      // A Bring the user did not point (F with the pointer off the field: the last tip, the other hand's tip) never takes a way through soft tissue; a pointed one may end at the first touch.
      const sited=aimed?null:await engineSitePlan(owner,slot,pointer,lastWorked(slot),pointer===null,job.signal);
      if(stale())return false;
      if(sited&&'refused' in sited){setToolChange(slot,{stage:null,to:'',message:sited.refused});return false;}
      // On the native world a way that stopped at contact is tried once more from outside: the hand is drawn out by the sequence, placed behind the stand-off and
      // brought down the corridor (the stop was against the rim of the opening, or a tool the clearance query could not see; a second stop says so in words).
      const retry:Array<()=>BringPlan>=sited&&'plan' in sited&&owner.run.log.started?.engine==='native'&&mine?.inserted?[()=>sited.plan]:[];
      const planned=aimed?{ok:true as const,plan:targetBringPlan(aimed),alternatives:[] as Array<()=>BringPlan>}:sited?{ok:true as const,plan:sited.plan,alternatives:retry}:planBring(slot,{pointer,last:lastWorked(slot),other:mate?{inserted:mate.inserted,position:mate.position}:null,view:fieldView(),
        otherAxis:mate?.inserted?shaftAxis(mate):null,avoid:handMemory.current.refused[slot],admitted:handMemory.current.admitted[slot],inserted:!!mine?.inserted,
        site:authoredSite(),planned:plannedSite(),baseline:handMemory.current.site,outward:view?.operativeExposureV1?.exteriorNormalRas??null,surface:surfaceAhead});
      if(!planned.ok){setToolChange(slot,{stage:null,to:'',message:planned.message});return false;}
      liveDetail('surgical-bring-plan',{slot,pointer,hand:mine?{position:mine.position,inserted:mine.inserted,instrument:mine.instrument}:null,mate:mate?{position:mate.position,inserted:mate.inserted,instrument:mate.instrument,placed:!!mate.placed}:null,
        source:planned.plan.source,point:planned.plan.point,standoff:planned.plan.standoff,surface:planned.plan.surface??null,alternatives:planned.alternatives.length,at:performance.now()});
      const result=await bringWithApproaches(bringPort(owner,stale,inputAt,job.signal),slot,markPointed(pointer!==null,[planned.plan,...planned.alternatives]),(stage,plan)=>{if(!stale())setToolChange(slot,{stage,to:'',message:null,...(arrives(!!sited,stage,mine?.inserted)?{arriving:plan.standoff.position}:{})});},()=>{const m=handNow(owner,mateOf(slot));return m?{inserted:m.inserted,holding:m.held||m.grip}:undefined;});
      if(stale())return false;
      liveDetail('surgical-bring-result',{slot,ok:result.ok,message:result.message,tried:result.tried,reachedMm:result.reachedMm??null,standoff:(result.plan??planned.plan).standoff,hand:handNow(owner,slot)?.position??null,at:performance.now()});
      for(const p of result.refused)(handMemory.current.refused[slot]??=[]).push({axis:shaftAxis(p.standoff),point:p.point});
      // A Bring that did not arrive leaves no working pose behind for a tool change or a later F to reuse.
      if(!result.ok)forgetWorking(handMemory.current,slot);
      setToolChange(slot,result.message?{stage:null,to:'',message:result.message}:null);
      if(result.ok&&result.plan){anchorHand(owner,slot,result.plan.point);handMemory.current.admitted[slot]={axis:shaftAxis(result.plan.standoff),point:result.plan.point};}
      const at=result.plan??planned.plan;
      const tip=handNow(owner,slot)?.position;
      const distance=Math.hypot(...(tip??at.standoff.position).map((v,i)=>v-at.point[i]));
      if(result.ok&&handNotes.current.take(slot,result.note?{text:result.note,tone:'none'}:{text:arrivalText(at,distance,!unassisted()),tone:'effect'},performance.now()))setNotesVersion(n=>n+1);
      return result.ok;
    }finally{job.finish();}
  }
  /** Hands owns a specific tracked pose, independent of the pointer, plan and tray return trip. */
  async function equipHandsTool(slot:EpisodeSlot,instrument:string,destination:SurgicalPose,inputAt?:number,
                                unchanged?:(reason:string)=>void):Promise<boolean>{
    const owner=episode.current;
    const refuse=(message:string)=>{
      setToolChange(slot,{stage:null,to:instrument,message:cardWords(owner?.source.compartments)(message)});
      return false;
    };
    if(!owner||!ownsEpisode(owner)||owner.run.finished||owner.discarded||current.current.sandbox!=='visible')
      return refuse('The Sandbox session is not running.');
    if(owner.run.paused||sandboxIntent.current!=='run')return refuse('Resume the session to equip a tool.');
    if(owner.run.log.started?.engine!=='native')return refuse('Tracked tool placement requires the native Sandbox.');
    if(sandboxMode!=='operate')return refuse('Switch to Operate to equip a tool.');
    const view=current.current.result?.view,tool=view?.catalog.find(item=>item.id===instrument);
    if(!tool)return refuse('Choose an instrument from this session.');
    if(refuseBusy(slot))return false;
    if(strokes.current[slot])return refuse('Wait for the hand to finish its current action.');
    const hand=handNow(owner,slot);
    if(hand?.held||hand?.grip||heldWhat(view,slot))return refuse('Release the held tissue or object before equipping a tool.');
    if(!sandboxLifecycle().exchange(slot,inputAt))return refuse('The session is changing state. Try again in a moment.');
    const job=startBring(owner,slot,destination.position,'Tool placement');
    const stopped=()=>job.stale()||!ownsEpisode(owner)||owner.discarded||owner.run.paused||
      current.current.sandbox!=='visible'||sandboxIntent.current!=='run';
    toolBusy.current.add(slot);
    try{
      const message=await placeHandsTool({
        pose:()=>owner.run.poses.newest,holding:()=>!!heldWhat(current.current.result?.view,slot),stopped,unchanged,
        hasJaws:!!(tool.assembly??view?.nativeWorldV1?.assembliesV1?.find(a=>a.instrument===instrument))?.maxAperture,
        surface:surfaceAlong,send:goal=>sendGoalAndWait(owner,goal,stopped,inputAt,job.signal),
        progress:stage=>setToolChange(slot,{stage,to:instrument,message:null}),
      },slot,instrument,destination);
      if(stopped())return false;
      if(message)return refuse(message);
      handMemory.current.anchor[slot]=null;
      setToolChange(slot,null);
      return true;
    }finally{job.finish();}
  }
  /** A tray button: withdraw the hand if it is inserted, then exchange its instrument, then bring the new tool to the stand-off where
   * the old one was working, saying each step and every stop. */
  async function chooseTool(slot:EpisodeSlot,instrument:string,inputAt?:number):Promise<boolean>{
    const owner=episode.current,names=current.current.result?.view.catalog??[];
    if(!owner||owner.run.finished||owner.discarded){setToolChange(slot,{stage:null,to:instrument,message:'The session is not running.'});return false;}
    if(owner.run.paused){setToolChange(slot,{stage:null,to:instrument,message:'Resume the session to change tools.'});return false;}
    // A fresh tray choice can stop an approach, including a previous exchange's return trip.
    // Withdraw and exchange normally. The cancelled destination does not belong to the new tool.
    const interrupted=cancelBring(slot,inputAt,'cancelled by tool change');
    if(refuseBusy(slot))return false;
    if(!sandboxLifecycle().exchange(slot,inputAt)){setToolChange(slot,{stage:null,to:instrument,message:'The session is changing state (pause, reset or end). Try again in a moment.'});return false;}
    const stale=staleSince();
    toolBusy.current.add(slot);
    const worn=handNow(owner,slot);
    setToolChange(slot,{stage:worn?.instrument===instrument?null:worn&&!worn.inserted?'exchanging':'withdrawing',to:instrument,message:null});
    let job:ReturnType<typeof startBring>|undefined;
    const port:ToolChangePort={
      hand:name=>handNow(owner,name),
      keepsPlaced:owner.run.log.started?.engine==='native',
      placedLeft:name=>placedLeft.current[name]??null,
      rememberPlaced:(name,placed)=>{if(placed)placedLeft.current[name]=placed;else delete placedLeft.current[name];setNotesVersion(n=>n+1);},
      send:goal=>sendGoalAndWait(owner,goal,stale,inputAt),
      other:name=>{const m=handNow(owner,mateOf(name));return m?{inserted:m.inserted,holding:m.held||m.grip}:undefined;},
      working:name=>{const hand=handNow(owner,name);return hand?.inserted?{position:hand.position,quaternion:hand.quaternion}:null;},
      // With both hands outside and no remembered work, a first Unassisted exchange has no return trip.
      bring:interrupted||(unassisted()&&!worn?.inserted&&!lastWorked(slot)&&!handNow(owner,mateOf(slot))?.inserted)?undefined:async(name,working,progress,options)=>{
        if(stale())return {ok:false,message:null};
        const task=job=startBring(owner,name,working?.position);
        progress('moving',{asking:true});
        const mate=handNow(owner,mateOf(name)),view=current.current.result?.view;
        // Where the old tool was working; else the rules of F (the hand's last tip, the other hand's tip, the prepared site).
        // A tool change never enters tissue: the new tool goes to the same PLACE by the engine's clearance query for ITS shaft, with ways clear of soft tissue too (noPress); with no
        // way (or no answer on the native world) it stays withdrawn and the card says why. The old tool's pose is never reused.
        const sited=await engineSitePlan(owner,name,null,working??lastWorked(name),!!options?.noPress,task.signal);
        if(task.stale())return {ok:false,message:null};
        if(sited&&'refused' in sited)return {ok:false,message:sited.refused};
        if(!sited&&options?.noPress&&owner.run.log.started?.engine==='native')return {ok:false,message:`The engine could not say where the ${name} tool can work, so it stays withdrawn. Point at the place and press F.`};
        const planned=sited?{ok:true as const,plan:sited.plan,alternatives:[] as Array<()=>BringPlan>}:planBring(name,{pointer:null,last:working??lastWorked(name),other:mate?{inserted:mate.inserted,position:mate.position}:null,view:fieldView(),
          otherAxis:mate?.inserted?shaftAxis(mate):null,avoid:handMemory.current.refused[name],admitted:handMemory.current.admitted[name],
          site:authoredSite(),planned:plannedSite(),baseline:handMemory.current.site,outward:view?.operativeExposureV1?.exteriorNormalRas??null,surface:surfaceAhead});
        if(!planned.ok)return {ok:false,message:planned.message};
        const brought=await bringWithApproaches(bringPort(owner,task.stale,inputAt,task.signal),name,[planned.plan,...planned.alternatives],(stage,plan)=>progress(stage,arrives(!!sited,stage,handNow(owner,name)?.inserted)?{arriving:plan.standoff.position}:undefined),()=>{const m=handNow(owner,mateOf(name));return m?{inserted:m.inserted,holding:m.held||m.grip}:undefined;});
        if(task.stale())return {ok:false,message:null};
        for(const p of brought.refused)(handMemory.current.refused[name]??=[]).push({axis:shaftAxis(p.standoff),point:p.point});
        if(brought.ok&&brought.plan){anchorHand(owner,name,brought.plan.point);handMemory.current.admitted[name]={axis:shaftAxis(brought.plan.standoff),point:brought.plan.point};}
        if(brought.ok&&brought.note&&handNotes.current.take(name,{text:brought.note,tone:'none'},performance.now()))setNotesVersion(n=>n+1);
        return brought;
      },
      whenHand:(name,ready,ms)=>new Promise<boolean>(resolve=>{
        const started=performance.now(),poll=()=>{
          const hand=handNow(owner,name);
          if(hand&&ready(hand))resolve(true);
          else if(owner.run.finished||stale()||performance.now()-started>=ms)resolve(false);
          else setTimeout(poll,40);
        };
        poll();
      })};
    try{
      const result=await changeTool(port,slot,instrument,(stage,told)=>{if(!job?.stale())setToolChange(slot,{stage,to:instrument,message:null,...told});},id=>names.find(t=>t.id===id)?.name??id);
      if(job?.stale())return false;
      setToolChange(slot,result.message?{stage:null,to:instrument,message:result.message}:null);
      return result.ok;
    }finally{if(job)job.finish();else freeHand(slot);}
  }
  /** A new Sandbox session starts running by itself. */
  function beginSandbox(){sandboxIntent.current='run';lastEnd.current=null;restarts.current=[];setSandboxMode('operate');setPausing(false);setFault(null);}
  function resumeSandbox(){
    if(sandboxLifecycle().working)return false;
    sandboxIntent.current='run';
    setPausing(false);
    return sandboxLifecycle().resume();
  }
  async function resetSandbox(){
    const life=sandboxLifecycle(),token=generation.current;
    if(life.working||fault?.kind==='engine')return false; // a stopped engine is restarted by Retry, which reopens the field
    sandboxIntent.current='run';
    setFault(null);setResetting(true);setPausing(false);setSandboxMode('operate');
    try{
      const ok=await life.reset();
      // A reset that fails always ends in a stated fault with Retry and Leave, never in the middle of "Resetting…".
      if(token===generation.current&&!ok&&life.failure){const failure=life.failure;setFault(f=>keepEngineFault(f,{kind:failure.step==='start'?'start':'reset',message:failure.message}));}
      return ok;
    }finally{if(token===generation.current)setResetting(false);}
  }
  /** End the session: the prepared start returns to the practice state, so no Sandbox work is left behind. Resolves to why it could
   * not (the Sandbox then stays as it is), or null once it has. */
  async function endSandbox():Promise<string|null>{
    const life=sandboxLifecycle(),token=generation.current;
    if(life.working)return life.busyReason;
    sandboxIntent.current='paused';
    setEnding(true);setPausing(false);
    try{return await life.end()?null:life.failure?.message??'The Sandbox could not be ended.';}
    finally{if(token===generation.current)setEnding(false);}
  }
  // The engine process exiting is its own fault, shown at once: the session it held is gone.
  useEffect(()=>{
    if(!api?.onEvent)return;
    return api.onEvent(event=>{
      if((event as unknown as {event?:string}).event==='engineStopped'&&current.current.sandbox!==false)setFault({kind:'engine',message:sandboxEngineStopped});
      if(current.current.sandbox===false)return;
      const {id,event:kind,live}=event as unknown as {id?:string;event?:string;live?:Record<string,unknown>};
      if(kind==='live'&&id===episode.current?.run.id&&live?.kind==='holdEnded'&&live.version===1&&
        (live.slot==='left'||live.slot==='right')&&typeof live.reason==='string'){
        const owner=episode.current,effect=current.current.result?.view.catalog.find(t=>t.id===live.instrument)?.effect;
        const text=holdEndText(live.reason,effect==='retract'&&!!owner&&handNow(owner,live.slot)?.instrument===live.instrument);
        if(handNotes.current.take(live.slot,{text,tone:'none'},performance.now()))setNotesVersion(n=>n+1);
      }
    });
  },[api]);
  /** Retry the step that stopped the session. */
  async function retrySandbox(){
    const was=fault;
    if(!was||sandboxLifecycle().working)return false;
    if(was.kind==='engine')return false; // restarting the engine and reopening the field is the App's (it installs the case again)
    setFault(null);
    if(was.kind==='open')return openForSandbox();
    if(was.kind==='reset')return resetSandbox();
    lastEnd.current=null;restarts.current=[];sandboxIntent.current='run';
    const started=startIdleEpisode();
    if(!started)setFault({kind:'start',message:'The Sandbox could not start. Reset returns to the prepared start.'});
    return started;
  }
  /** Open the prepared field for the Sandbox: resume it, retaining the prepared start; say so when it cannot be done. */
  async function openForSandbox(){
    const token=generation.current,source=current.current.source;
    setFault(null);
    const ok=await run('resumeSavedState',{retainBaseline:true});
    if(token!==generation.current)return false;
    if(ok)preparedSource.current=source;
    else setFault(f=>keepEngineFault(f,{kind:'open',message:'The prepared field could not be opened.'}));
    return ok;
  }
  // The idle episode of a visible Sandbox runs by itself, and runs again after one ends on its own (the wall budget),
  // on the same state. A failed episode, or four endings within ten seconds, is not restarted.
  useEffect(()=>{
    const decision=sandboxAutoStart({visible:sandbox==='visible',intent:sandboxIntent.current,running:!!episode.current,resetting,ending,
      baselineRetained:!!baseline.current,lastEnd:lastEnd.current,restarts:restarts.current,now:performance.now(),fault:!!fault});
    restarts.current=decision.restarts;
    // A start after an earlier episode ended on its own (the wall budget) counts toward the restart limit.
    if(decision.start&&startEpisode()&&(lastEnd.current?.at??0)>0)restarts.current.push(performance.now());
  });
  // A visible Sandbox that is meant to run but has no episode says what is missing after a while, instead of waiting for it.
  const sandboxWaiting=sandbox==='visible'&&sandboxIntent.current==='run'&&!episodeStatus&&!resetting&&!ending&&!fault,baselineKept=!!baseline.current;
  useEffect(()=>{
    if(!sandboxWaiting)return;
    const timer=setTimeout(()=>setFault(f=>keepEngineFault(f,baselineKept?{kind:'start',message:'The Sandbox did not start. Retry, or Reset to the prepared start.'}:{kind:'open',message:'The prepared field did not open in time.'})),
      baselineKept?sandboxWaits.startMs:sandboxWaits.openMs);
    return()=>clearTimeout(timer);
  },[sandboxWaiting,baselineKept]);
  /** The newest engine pose of a hand, the instrument in it and whether that is on, while an episode runs (POSE frames arrive faster than views). */
  function episodeHand(slot:string){
    const pose=episode.current?.run.poses.newest?.slots[slot];
    return pose?{position:[...pose.position],quaternion:[...pose.quaternion],instrument:pose.instrument,active:pose.active} as SurgicalPose&{instrument:string;active:boolean}:null;
  }
  /** Rehearse already resumed this prepared field without retaining a baseline: the Sandbox needs a fresh resume. */
  // A Rehearse resume still in flight counts: the Sandbox then reopens the field with its start retained (the plain resume sets no baseline).
  const practiceResumed=()=>!!current.current.source&&(preparedSource.current===current.current.source||plainResume.current===current.current.source)&&!baseline.current;
  function startPlayback(){
    const c=current.current;
    if(!c.enabled||!c.source||responseSource.current!==c.source||!c.result||busy.current||manualRequests.current||c.displayFailed||(c.result.verification?.readOnly&&!reconstructedPrefix(c.result))||desired.current.preview||desired.current.result!==c.result)return false;
    if(replayLane.current!.active)return replayOwner.current?.source===c.source&&replayOwner.current.generation===generation.current&&replayOwner.current.branchId===c.result.branchId&&replayOwner.current.authority===replayAuthorityKey(c.result);
    pauseFullCase();replayOwner.current={source:c.source,generation:generation.current,branchId:c.result.branchId,authority:replayAuthorityKey(c.result),prefix:!!reconstructedPrefix(c.result)};replayLane.current!.start();return true;
  }
  async function runPlayback(selection:SurgicalReplaySelection){
    const c=current.current,token=generation.current;
    if(!replayLane.current!.active||!c.enabled||!c.source||busy.current||manualRequests.current||c.displayFailed||(c.result?.verification?.readOnly&&!reconstructedPrefix(c.result))||desired.current.preview||desired.current.result!==c.result)return false;
    const expected=c.result?nextSurgicalPlaybackFrame(c.result,c.result.branches.find(branch=>branch.id===c.result!.branchId)?.steps??0):null;
    if(!expected||selection.branchId!==expected.branchId||selection.position!==expected.position||selection.frameIndex!==expected.frameIndex){stopPlayback();setError('Automatic replay must admit its exact next observation.');return false;}
    const lane=replayLane.current!,lease=lane.generation;replayPendingLease.current=lease;
    setReplayPending(true);setError(null);
    try{
      const receipt=await lane.take(selection);
      if(!receipt||!lane.isCurrent(lease)||token!==generation.current||current.current.source!==c.source||!current.current.enabled)return false;
      const hydrated=timelineStream.current.hydrate(receipt);
      const next=comparisonContext.current.accept(hydrated,c.source,true);if(reconstructedPrefix(c.result))checkedPrefixResponse(next);checkedSurgicalPlayback(next,selection);
      // Only a demanded receipt enters React/model preparation. The prefetched
      // successor remains raw wire data until this exact view is acknowledged.
      setDisplayFailed(false);setMode('navigate');setPath([]);setDesiredPreview(null);setDesiredPreviewOutcome(null);
      pendingPoseView.current=next.view;responseSource.current=c.source;setDesiredResult(next);
      const steps=next.branches.find(branch=>branch.id===next.branchId)?.steps??0,successor=nextSurgicalPlaybackFrame(next,steps);
      if(successor)replayLane.current!.prefetch(successor);
      return true;
    }catch(cause){
      if(lane.isCurrent(lease)){stopPlayback();
        if(token===generation.current&&current.current.source===c.source){timelineStream.current.clear();setError(String(cause));}}
      return false;
    }finally{if(token===generation.current&&replayPendingLease.current===lease){replayPendingLease.current=null;setReplayPending(false);}}
  }
  useEffect(()=>{if(enabled&&source&&api?.surgicalRehearsal){
    if(initialPrepared&&preparedSource.current!==source){
      setSlot('right');
      if(current.current.sandbox!==false)void openForSandbox();
      else{plainResume.current=source;void run('resumeSavedState').then(ok=>{if(plainResume.current===source)plainResume.current=null;if(ok)preparedSource.current=source;});}
    }else void run(initialArchivePreview?'inspectArchive':'inspect');
  }else {stopPlayback();replayPendingLease.current=null;setReplayPending(false);generation.current++;requestQueue.current?.invalidate();busy.current=false;displayAdmission.current.invalidate();setResult(null);setPending(false);setDesiredPreview(null);setDesiredPreviewOutcome(null);setPreview(null);setPreviewOutcome(null);}},[source,enabled,api?.surgicalRehearsal,initialArchivePreview,initialPrepared]);
  const view=enabled&&acceptedResponseSource.current===source&&result?.caseHash===source?.caseHash?result?.view??null:null;
  const desiredView=enabled&&responseSource.current===source&&desiredResult&&desiredResult.caseHash===source?.caseHash?desiredResult.view:null;
  const activePreview=desiredView?desiredPreview:null,displayedPreview=view?preview:null;
  const requestedView=activePreview??desiredView,displayedView=displayedPreview??view;
  // A running episode's views arrive at the tick rate: they do not hold the controls (its own requests do).
  const displayPending=!displayFailed&&!!requestedView&&requestedView!==displayedView&&!episodeStatus;
  const pending=requestPending||replayRequestPending||displayPending||manualPending>0;
  useEffect(()=>{
    const computation=fullCaseComputation.current,before=computation.scenario;
    const slice=computation.claim(result,pending,enabled&&!displayFailed&&!result?.playback?.readOnly&&!result?.verification?.readOnly);
    if(before!==computation.scenario)setFullCaseVersion(n=>n+1);
    if(!slice)return;
    void run('fullCase',{scenario:slice.scenario,maxActions:slice.maxActions}).then(ok=>{computation.settled(slice.epoch,ok);setFullCaseVersion(n=>n+1);});
  },[fullCaseVersion,result,pending,enabled,displayFailed]);
  // Ordered native units retain each immutable raster input until it changes.
  // Match modeledVolume's stateKey dependencies. A new pose/deformation alone
  // needn't serialize the entire moved-cell list to find the same volume.
  const raster=desiredView?.episodeDisplay?.episodeId===episode.current?.run.id&&episode.current?.run.orderedUnits
    ?desiredView:null;
  const volume=useMemo(()=>source&&desiredView?modeledVolume(source,desiredView):null,
    [source,raster?raster.episodeDisplay?.episodeId:desiredView,raster?.scene,raster?.physics,raster?.moved,raster?.removed,
      raster?.cusaProgressV1,raster?.cutEdges,raster?.transectedEdges,raster?.vesselMechanics,raster?.operativeExposureV1]);
  const previewVolume=useMemo(()=>source&&activePreview?modeledVolume(source,activePreview):null,[source,activePreview]);
  const displayGeneration=generation.current,displaySource=source?.caseHash,displaySourceObject=source;
  const displayTicket=displayAdmission.current.expect(displaySource??'',displayGeneration,requestedView);
  const currentDisplay=(reported:SurgicalView|null)=>enabled&&generation.current===displayGeneration&&current.current.source===displaySourceObject&&
    desired.current.result?.caseHash===displaySource&&reported===(desired.current.preview??desired.current.result?.view);
  function bindMotion(interaction:SurgicalInteraction,install:(next:SurgicalInteraction)=>void){
    const receive=(next:SurgicalResponse)=>{
      const before=desired.current.result?.view,after=next.view,owner=episode.current;
      const shown=current.current.result?.view;
      if(!owner?.run.orderedUnits||owner.drawing!==after||!before||!after.nativeWorldV1||
          !currentDisplay(before)||activePreview||displayFailed||interaction.planningOverlay||
          before.episodeDisplay?.episodeId!==owner.run.id||after.episodeDisplay?.episodeId!==owner.run.id||
          !sameNativeControls(before,after)||!shown||(shown!==before&&!sameNativeControls(shown,after)))return false;
      pendingMotion.current={base:requested,value:next};
      desired.current.result=next;
      const ticket=displayAdmission.current.expect(next.caseHash,displayGeneration,after);
      install({...interaction,view:after,requireSettledGeometry:owner.run.awaitingDisplay(after),
        onDisplayReady:view=>onDisplayReady(view,ticket),
        onDisplayError:(view,message)=>onDisplayError(view,message,ticket)});
      return true;
    };
    motion.current=receive;
    return ()=>{if(motion.current===receive)motion.current=null;};
  }
  function onUnitInstalled(reported:SurgicalView){
    const owner=episode.current;
    if(!owner||owner.drawing!==reported||!ownsEpisode(owner)||!owner.run.unitInstalled(reported))return;
    owner.drawing=undefined;
    const next=owner.units?.shift();
    if(next)showEpisodeView(owner,next.view,next.at);
  }
  function onDisplayReady(reported:SurgicalView|null,ticket=displayTicket){
    if(!reported||retiredLiveView.current===reported||!currentDisplay(reported))return;
    if(!displayAdmission.current.isCurrent(ticket,reported))return;
    const recovering=current.current.displayFailed;current.current.displayFailed=false;setDisplayFailed(false);
    if(recovering)setError(null);
    if(!displayAdmission.current.commit(ticket,reported))return;
    retiredLiveView.current=null;
    const run=live.current;
    if(run&&run.awaiting?.view===reported){
      // The viewer admitted this live state: the sidecar may now send the newest state, built against this one.
      const {token,quantum}=run.awaiting;run.awaiting=null;run.fencedQuantum=quantum;
      if(ownsLiveRun(run)&&!run.finished&&!run.streamFailed){
        liveDetail('surgical-live-ack',{loopId:run.id,stateId:reported.stateId,quantum,at:performance.now()});
        void run.api.liveInput?.({loopId:run.id,ack:token}).catch(cause=>interruptLiveInput(run,cause));
      }
    }
    if(reported===desired.current.preview){setPreview(reported);setPreviewOutcome(desired.current.previewOutcome);if(desired.current.previewOutcome?.reason)setError(desired.current.previewOutcome.reason);return;}
    const next=desired.current.result!;acceptedResponseSource.current=displaySourceObject;
    if(pendingMotion.current?.value===next){
      acceptedMotion.current={base:published,value:next};
      current.current.result=next;
    }else{
      setResult(next);setPreview(null);setPreviewOutcome(null);
    }
    const owner=episode.current;
    if(owner&&!owner.run.orderedUnits&&owner.drawing===reported){
      owner.run.displayReady(reported);
      const queued=owner.queued;
      owner.drawing=owner.queued=undefined;
      if(queued)showEpisodeView(owner,queued.view,queued.at);
    }
    if(pendingPoseView.current===reported){
      pendingPoseView.current=null;setPath([]);
      const t=next.view.slots[current.current.slot];if(t){setRawPose({position:[...t.position],quaternion:[...t.quaternion]});setParameters({...t.parameters});}
    }
    if(!next.playback&&next.outcome?.reason)setError(`${next.outcome.status}: ${next.outcome.reason}`);
  }
  function onDisplayError(reported:SurgicalView|null,message:string,ticket=displayTicket){if(currentDisplay(reported)&&displayAdmission.current.isCurrent(ticket,reported)){stopPlayback();leaveEpisode('Display failed.');installing.current?.settle(false);const run=live.current;if(run){run.streamFailed=true;stopLive(run,'Display failed');}current.current.displayFailed=true;setDisplayFailed(true);setError(message);}}
  function clearPreview(){setApproachPreview(null);setDesiredPreview(null);setDesiredPreviewOutcome(null);if(!current.current.displayFailed)setError(null);}
  function setPose(p:SurgicalPose){setRawPose(p);setPath([]);clearPreview();}
  function selectSlot(s:string){setSlot(s);clearPreview();setPath([]);const t=result?.view.slots[s];if(t){setRawPose({position:[...t.position],quaternion:[...t.quaternion]});setParameters({...t.parameters});}}
  function onStroke(point:Point3,phase:'start'|'move'|'end'){
    if(phase==='start')setPath([{position:point,quaternion:pose.quaternion}]);
    else setPath(p=>p.length<512?[...p,{position:point,quaternion:pose.quaternion}]:p);
    setRawPose({...pose,position:point});clearPreview();
  }
  function action(operation:string,params:Record<string,number>=parameters,duration=1,hand=slot):SurgicalAction{
    const supported=cusaActionParameters(view,hand,params);
    return {slot:hand,operation,parameters:suctionActionParameters(view,hand,operation,supported),duration,
      ...(['apply','move','hold','grasp','place'].includes(operation)?{path:path.length?path:[pose]}:{})};
  }
  const recordedOverlay=useMemo(()=>!activePreview?cranialRecordedOverlay(desiredResult,desiredView):undefined,[activePreview,desiredResult,desiredView]);
  const readOnly=recordingOnly||!!desiredResult?.readOnly||!!desiredResult?.playback||!!desiredResult?.verification?.readOnly;
  const viewportMode=readOnly?'navigate':livePose?'steer':desiredResult?.practiceEpisode?
    practiceViewportMode(mode,pose,desiredView?.slots[slot],pendingPoseView.current===desiredView,!!desiredView?.episodeDisplay):mode;
  // The 3D view's time chip reads the installed view, which only a new view renews. It is given the running clock of the
  // status line: clockS, renewed four times a second in a render the status line already makes.
  if(current.current.sandbox!==false&&clockS!==null&&desiredView?.episodeDisplay)desiredView.episodeDisplay.elapsedSeconds=clockS;
  const materialSection=!activePreview&&!episodeStatus&&desiredResult&&desiredView&&api?.inspectMaterialSection?{
    identity:{caseHash:desiredResult.caseHash,sceneId:desiredView.scene.sceneId,stateId:desiredView.stateId,
      branchId:desiredResult.branchId,position:desiredResult.playback?.position??desiredResult.position,
      frameIndex:desiredResult.playback?.frameIndex},
    read:api.inspectMaterialSection,
  }:undefined;
  // When moves preserve the native jaw state, the setting follows the measured aperture until the next edit.
  const jawHand=episode.current?.run.poses.newest?.slots[slot];
  const showOpening=sandbox!==false&&jawHand?.instrument===view?.slots[slot]?.instrument&&
    handJaws.current.preserving(slot,jawEdits.current[slot]??0)?jawHand?.jawOpeningMm:undefined;
  // A read-only inspection belongs only to the matching paused assisted episode.
  const inspectReach=sandbox==='visible'&&!unassisted()&&episodeStatus?.paused&&!resetting&&!ending;
  const reach:ReachInspection|null=inspectReach&&reachFocus&&sameReachStart(reachFocus.map,episodeStatus?.episodeId,source?.caseHash)?
    {...reachFocus,select:index=>setReach(focus=>focus&&{...focus,index}),close:()=>setReach(null)}:null;
  useEffect(()=>{if(reachFocus&&!reach)setReach(null);},[reachFocus,!!reach]);
  const shownParameters=showOpening===undefined?parameters:{...parameters,jawOpeningMm:showOpening};
  return {result,view,volume,previewVolume,approachPreview:displayedPreview&&approachPreview?.view===displayedPreview?approachPreview:null,pending,pendingCommand:requestPending?pendingCommand:replayRequestPending?(replayOwner.current?.prefix?'seekPrefixFrame':'seekFrame'):pendingCommand,simulationPending:requestPending||replayRequestPending,displayPending,error,slot,pose,path,mode,preview:displayedPreview,previewOutcome,parameters:shownParameters,setPose,setMode,selectSlot,run,action,runPracticeAction,
    fullCaseReadiness:view?boundFullCaseReadiness(result,source?.caseHash):null,canStartFullCase,
    canCancelComputation:requestPending&&!!activeRequest.current?.cancel,cancelling,cancelComputation,
    playbackVersion,startPlayback,runPlayback,stopPlayback,showFlowTransfers,setShowFlowTransfers,setPlaybackDisplay,
    runLiveLoop,liveInput,setLivePose,liveLoopAvailable:!!api?.surgicalLiveLoop&&!!api.liveInput&&!!api.onEvent,
    episodeAvailable:!!episodeApi(api),episode:episodeStatus,episodeHand,stopEpisode,runEpisodeControl,
    sandbox:{reach,setReach,askReach:api?.sandboxReachMap,reachCase:source?.caseHash,strokeProgress:(slot:EpisodeSlot)=>{
      const stroke=strokes.current[slot];
      return !stroke?null:stroke.ended!==undefined?'Checking hold…':stroke.cancelling?'Stopping stroke…':stroke.kind==='extract'?'Extracting…':'Closing…';
    },strokeDone:(slot:EpisodeSlot)=>!!episode.current?.run.strokeDone(slot),jawParameters,strokePending:(slot:EpisodeSlot)=>strokes.current[slot]?.kind??null,stopStrokes,cancelBring,handBusy:(name:string)=>toolBusy.current.has(name),native:sandbox!==false&&episode.current?.run.log.started?.engine==='native',
      /** The law a drawn scalpel follows in this session (`stroke` of a goal), or null: it asks for none. */
      strokeLaw:(episode.current?.run.log.started as {nativeWorld?:{strokeRevision?:number}}|undefined)?.nativeWorld?.strokeRevision??null,get incisionLine(){return unassisted()?null:planIncisionLine;},get openingPlan(){return shownPlan();},active:sandbox!==false,practiceResumed,begin:beginSandbox,mode:sandboxMode,setMode:setSandboxInputMode,exchange:exchangeSandbox,baselineRetained:!!baseline.current,intent:sandboxIntent.current,pausing,resetting,ending,
      status:sandboxStatus({episode:episodeStatus,started:episode.current?.run.log.started,intent:sandboxIntent.current,pausing,resetting,ending,clockS,fault:!!fault}),fault,retry:retrySandbox,
      chooseTool,equipHandsTool,bring:bringHand,measureSpace,workingSpaceAt,spaceAskable,handState:(slot:string)=>{const owner=episode.current;return owner?handNow(owner,slot):null;},placedInstrument:(slot:string)=>placedLeft.current[slot]?.instrument??null,layers:source?.compartments,toolChanges,clockS,pointerReading:linkedPointer,handNote:(slot:string)=>handNotes.current.get(slot,performance.now()),nextNoteFadeMs:()=>handNotes.current.nextFade(performance.now()),applying:(slot:string)=>handNotes.current.applying(slot),stoppedOn,
      startIdle:startIdleEpisode,pause:pauseSandbox,leave:leaveSandbox,resume:resumeSandbox,reset:resetSandbox,end:endSandbox},
    pausePlayback:()=>{
      const active=replayLane.current!.active;
      stopPlayback();
      // A decoded observation may already be waiting on asynchronous surface
      // preparation. Cancel this display ticket along with the pending fetch.
      const shown=current.current.result;
      if(active && shown && !desired.current.preview) {
        desired.current.result=shown;
        displayAdmission.current.expect(shown.caseHash,generation.current,shown.view);
        pendingPoseView.current=null;setDesiredResult(shown);
      }
      setPlaybackVersion(n=>n+1);
    },
    computingFullCase:fullCaseComputation.current.scenario,pauseFullCase,
    startFullCase:(scenario:'primary'|'vascular')=>{if(!canStartFullCase(scenario))return false;fullCaseComputation.current.start(scenario);setFullCaseVersion(n=>n+1);return true;},
    setParameters:(p:Record<string,number>)=>{if(p.jawOpeningMm!==shownParameters.jawOpeningMm)jawEdits.current[slot]=(jawEdits.current[slot]??0)+1;setParameters(p);clearPreview();},
    clearPreview,setPlanningOverlay,
    create:(mapping?:SurgicalRegion[])=>{const issue=mapping?validateMapping(mapping):null;if(issue){setError(issue);return Promise.resolve(false);}return run('create',mapping?{mapping}:{});},
    cancel:()=>{clearPreview();setPath([]);const t=result?.view.slots[slot];if(t){setRawPose({position:t.position,quaternion:t.quaternion});setParameters({...t.parameters});}},
    interaction:{reachInspection:reach,materialSection,pointerReading:linkedPointer,requireSettledGeometry:!!desiredView&&(episode.current?.endpoint?.response.view===desiredView||
        !!episode.current?.run.awaitingDisplay(desiredView)),
      practiceHud:!recordingOnly&&desiredResult?.practiceEpisode&&!activePreview?{episodeId:desiredResult.practiceEpisode.episodeId,...desiredResult.practiceMetrics}:undefined,planningOverlay:planningOverlayForView(planningOverlay,result,desiredView)??recordedOverlay,playbackDisplay:!activePreview&&desiredResult?.playback?{...playbackDisplay,playing:playbackDisplay.playing&&replayLane.current!.active,startSeconds:desiredResult.playback.frames[Math.max(0,desiredResult.playback.frameIndex-1)].observedTimeSeconds,endSeconds:desiredResult.playback.observedTimeSeconds}:undefined,view:desiredView,preview:activePreview,recordedFrame:!activePreview&&desiredResult?.playback?{branchId:desiredResult.playback.branchId,position:desiredResult.playback.position,frameIndex:desiredResult.playback.frameIndex}:undefined,flowDisplay:!activePreview&&showFlowTransfers?desiredResult?.playback?.flowDisplay:undefined,outcome:activePreview?desiredPreviewOutcome:desiredResult?.outcome??null,readOnly,effectiveActivation:desiredResult?.playback?.effectiveActivation,pose:viewportMode==='steer'?livePose!:pose,path,parameters,selectedSlot:slot,mode:viewportMode,onPose:setPose,onStroke,onDisplayReady,onDisplayError,...(episode.current?.run.orderedUnits?{onUnitInstalled,bindMotion}:{})} as SurgicalInteraction};
}
export type SurgicalController=ReturnType<typeof useSurgical>;
