import type {SurgicalOutcome,SurgicalPose,SurgicalResponse} from './surgical-types';
import {checkPracticeReceipt} from './practice-input.ts';

// Live simulation loop (resectionlab.live-loop.v1; src/resectionlab/surgical_live_loop.py). While a held control
// is engaged the sidecar steps the engine in quanta of simulated time, each one ordinary recorded action, and
// streams the newest state as a view delta against the state this desktop acknowledged. The desktop sends its
// newest intent, a release, and an acknowledgement when a shown state has been admitted by the viewer.
export const LIVE_LOOP_SCHEMA='resectionlab.live-loop.v1';
// 0.1 s = 4 world ticks at 40 Hz. A quantum is one engine action, and an action has a fixed cost (state digest,
// scene proofs, metrics: about 35 ms on the late real-head state), so 0.05 s quanta ran slower than real time.
export const liveLoopQuantumSeconds=.1;
export const liveLoopDisplayIntervalSeconds=.2;
export const liveLoopMaxSeconds=8;
// A live manipulation session may run longer (the loop's own limit is 60 simulated seconds).
export const liveManipulationMaxSeconds=60;
export interface LiveLoopOptions {quantumSeconds?:number;maxSeconds?:number;displayIntervalSeconds?:number;signal?:AbortSignal;inputAt?:number}

export type LiveIntentKind='advance'|'retract'|'apply'|'pose'|'steer'|'grip';
// 'steer' (live manipulation, live-manipulation.ts): target is the REQUESTED pose; the loop moves toward it within
// speedMmPerSecond and angularDegPerSecond; apply makes each quantum an apply; pivot is a remote centre of motion.
export interface LiveIntent {kind:LiveIntentKind;slot:string;parameters:Record<string,number>;speedMmPerSecond?:number;target?:SurgicalPose;
  velocityMmPerSecond?:[number,number,number];angularDegPerSecond?:number;apply?:boolean;pivot?:number[];gesture?:number;holdPosition?:true;finishGesture?:true;
  /** A powered stroke whose end the engine chooses and checks (native Sandbox): to the first tissue, or the whole clear feed. */
  stroke?:'touch'|'feed'}
export interface LiveQuantum {quantum:number;inputSeq:number;kind:LiveIntentKind;status:string;stateId:string;startS:number;endS:number;
  stepMs:number;simulatedS:number;worldTicks:number;lagS:number;startEpochMs:number;operation?:string;stop?:string|null;targetGapMm?:number;
  acceptedTipRasMm?:number[];neutralCheckMs?:number}
export interface LiveShown {quantum:number;inputSeq:number;stateId:string;simulatedS:number;lagS:number;status:string;startEpochMs:number;
  skippedBefore:number;buildMs:number;sentAtS:number;delta:boolean;stop?:string|null;committedEpochMs?:number;operation?:string}
export interface LiveLoopState extends LiveShown {schema:string;loopId:string;reply:SurgicalResponse}
export interface LiveDisplayReceipt {status:'acknowledged'|'timeout'|'interrupted';reason:string|null;pending:{quantum:number;stateId:string}|null;
  ackTimeoutSeconds:number}
export interface LiveLoopSummary {schema:string;loopId:string;reason:string|null;outcome:SurgicalOutcome|null;stateId:string;
  quantumSeconds:number;realTime:boolean;quanta:LiveQuantum[];shown:LiveShown[];wallSeconds:number;simulatedSeconds:number;
  worldTicks:number;viewToken:string;idle?:Array<{afterQuantum:number;inputSeq:number;wallS:number;reason:string}>;gripNeutralized?:boolean;display?:LiveDisplayReceipt;
  // The final outcome as an operator may see it (no refusal text): status and observable class.
  operatorOutcome?:{status:string|null;refusalClass:string}|null;
  stateStream?:{schema:string;poses:number;fields:number;writer?:Record<string,{frames:number;bytes:number[];encodeMs:number[];writeMs:number[]}>}}
export interface LiveLoopRequest {requestId:string;caseHash:string;expectedStateId?:string;expectedEpisodeId:string;viewBase:string;pialPositionRanges?:true;stateStream?:true;
  practiceHistory:'selected';quantumSeconds:number;maxSeconds:number;intent:LiveIntent;seq:number;displayIntervalSeconds:number}
export interface LiveInputRequest {loopId:string;seq?:number;intent?:LiveIntent;release?:true;ack?:string;stop?:string}
export interface LiveEvent {id:string;event:string;live?:LiveLoopState}

export function needsLiveEndpointInspection(stateId:string|undefined, fencedQuantum:number|undefined, summary:LiveLoopSummary|null):boolean {
  // A decoded state is not necessarily displayed. A refusal can preserve the state ID and still have its own fence.
  return !summary||stateId!==summary.stateId||fencedQuantum!==summary.quanta.at(-1)?.quantum;
}

/** A full inspect can recover the committed endpoint if the final streamed state was lost. */
export function checkedLiveEndpoint(origin:SurgicalResponse, next:SurgicalResponse|null, stateId?:string):SurgicalResponse {
  if(!origin.practiceEpisode||!next||next.readOnly||next.verification?.readOnly||next.playback||
    next.position<origin.position||next.position!==next.branches.find(branch=>branch.id===next.branchId)?.steps||
    next.view.scene.sceneId!==origin.view.scene.sceneId||(stateId!==undefined&&next.view.stateId!==stateId))
    throw Error('LIVE_ENDPOINT_UNAVAILABLE: the inspected practice endpoint does not match the live run');
  checkPracticeReceipt(origin,next);
  return next;
}

/** Checked live state of loop `loopId`, or null for any other event. */
export function liveState(event:LiveEvent,loopId:string,pendingQuantum?:number):LiveLoopState|null {
  if(event?.event!=='live'||event.id!==loopId)return null;
  if(pendingQuantum!==undefined)throw Error(`LIVE_DISPLAY_SEQUENCE: quantum ${pendingQuantum} still awaits a GPU fence`);
  const live=event.live;
  if(!live||live.schema!==LIVE_LOOP_SCHEMA||live.loopId!==loopId||!live.reply||typeof live.stateId!=='string'||
    !Number.isInteger(live.inputSeq)||live.reply.view?.stateId!==live.stateId&&!(live.reply as {viewDelta?:unknown}).viewDelta)
    throw Error('LIVE_LOOP_INVALID: the live state does not match its loop');
  return live;
}
