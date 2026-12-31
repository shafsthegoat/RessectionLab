import type {HandSample} from './hand-stream';
import type {HandsFrame,HandSlot} from './hands-protocol';
import type {SurgicalPose} from './surgical-types';

export type Pen='A'|'B';
export type Carrier=Pen|'bare-hand';
export type Mounted={carrier:Carrier; instrument:string};
export type StationState={
  area?:import('./hands-position').WorkArea;
  editingPlane?:boolean;
  placing?:boolean;
  picking?:boolean;
  showTracking?:boolean;
  tray:boolean; hover?:string;
  mounts:Partial<Record<HandSlot,Mounted>>;
  resting:Partial<Record<Pen,SurgicalPose & {instrument:string}>>;
};
export function markedScalpel(state?:StationState){
  return Object.values(state?.mounts??{}).some(tool=>tool?.instrument==='scalpel' && tool.carrier!=='bare-hand');
}
export function singlePen(frame:HandsFrame|null){
  const tips=frame?.calibration.tipMm;
  return tips?.A!=null && tips.B==null;
}
export function trackingVisible(frame:HandsFrame|null,state?:StationState){
  if(state?.tray||state?.editingPlane||state?.picking||frame?.calibration.state==='busy')return true;
  return state?.showTracking??(!state?.placing&&!Object.values(state?.mounts??{}).some(Boolean));
}
export const emptyStation=():StationState=>({tray:false,mounts:{},resting:{}});
const stations=new WeakMap<Window,StationState>();
export const stationState=(win:Window)=>stations.get(win);
export const toolsParked=(station?:StationState)=>!!(station?.tray || station?.editingPlane || station?.picking);
export function publishStation(win:Window,state?:StationState){
  if(state)stations.set(win,state);
  else stations.delete(win);
  win.dispatchEvent(new Event('hands-station'));
}

/** A wrist is a transport slot, not a pen identity. An old take cannot
 * inherit the tool of a different marker sharing that wrist. */
export function acceptsTake(state:StationState|undefined,take:HandSample,instrument?:string|null){
  const owner=state?.mounts[take.slot];
  if(toolsParked(state))return false;
  const identity=take.source==='bare-hand'?'bare-hand':take.pen;
  if(identity)return owner?.carrier===identity && owner.instrument===instrument;
  // Original device/replay takes and bare jaw control remain independent.
  return owner?.carrier!=='bare-hand';
}
