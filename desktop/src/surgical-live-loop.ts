import type {SurgicalOutcome,SurgicalPose,SurgicalResponse} from './surgical-types';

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

export type LiveIntentKind='advance'|'retract'|'apply'|'pose';
export interface LiveIntent {kind:LiveIntentKind;slot:string;parameters:Record<string,number>;speedMmPerSecond?:number;target?:SurgicalPose}
export interface LiveQuantum {quantum:number;inputSeq:number;kind:LiveIntentKind;status:string;stateId:string;startS:number;endS:number;
  stepMs:number;simulatedS:number;worldTicks:number;lagS:number;startEpochMs:number}
export interface LiveShown {quantum:number;inputSeq:number;stateId:string;simulatedS:number;lagS:number;status:string;startEpochMs:number;
  skippedBefore:number;buildMs:number;sentAtS:number;delta:boolean}
export interface LiveLoopState extends LiveShown {schema:string;loopId:string;reply:SurgicalResponse}
export interface LiveLoopSummary {schema:string;loopId:string;reason:string|null;outcome:SurgicalOutcome|null;stateId:string;
  quantumSeconds:number;realTime:boolean;quanta:LiveQuantum[];shown:LiveShown[];wallSeconds:number;simulatedSeconds:number;
  worldTicks:number;viewToken:string}
export interface LiveLoopRequest {requestId:string;caseHash:string;expectedStateId?:string;expectedEpisodeId:string;viewBase:string;
  practiceHistory:'selected';quantumSeconds:number;maxSeconds:number;intent:LiveIntent;seq:number;displayIntervalSeconds:number}
export interface LiveInputRequest {loopId:string;seq?:number;intent?:LiveIntent;release?:true;ack?:string;stop?:string}
export interface LiveEvent {id:string;event:string;live?:LiveLoopState}

/** Checked live state of loop `loopId`, or null for any other event. */
export function liveState(event:LiveEvent,loopId:string):LiveLoopState|null {
  if(event?.event!=='live'||event.id!==loopId)return null;
  const live=event.live;
  if(!live||live.schema!==LIVE_LOOP_SCHEMA||live.loopId!==loopId||!live.reply||typeof live.stateId!=='string'||
    !Number.isInteger(live.inputSeq)||live.reply.view?.stateId!==live.stateId&&!(live.reply as {viewDelta?:unknown}).viewDelta)
    throw Error('LIVE_LOOP_INVALID: the live state does not match its loop');
  return live;
}
