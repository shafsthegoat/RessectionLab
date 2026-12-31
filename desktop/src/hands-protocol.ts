import type {SurgicalPose} from './surgical-types';
import type {Point3} from './viewer/coordinates';

export type HandSlot = 'left' | 'right';
export type CalibrationStep = 'camera' | 'intrinsics' | 'desk' | 'tips' | 'volume' | 'check';
export interface HandsFrame {
  v:1; epochMs:number; cameras:string[]; camera:string|null; fps:number; inferenceMs:number;
  /** Page clock derived locally by the preload. Never supplied by the tracker. */
  acquisitionAt?:number;
  hands:Array<{slot:HandSlot; landmarks:Point3[]; confidence:number}>;
  pens:Partial<Record<HandSlot,SurgicalPose & {pen:'A'|'B'}>>;
  calibration:{
    step:CalibrationStep; state:'ready'|'busy'|'passed'|'failed'; message:string;
    date?:string; views?:number; rmsPx?:number; tipMm?:{A?:number;B?:number}; checkMm?:number;
    center?:Point3;
    touch?:{pen:'A'|'B'; index:0|1; progress:number; cached:boolean;
      phase:'missing'|'place'|'pivot'|'hold'|'settle'|'angle'|'faces'|'retry'};
  };
  scale:number; recording:boolean; replaying:boolean; error?:string;
}
export type HandsControl =
  | {kind:'singlePen'|'addPen'}
  | {kind:'camera'; name:string}
  | {kind:'calibrate'; step:Exclude<CalibrationStep,'camera'>}
  | {kind:'scale'; scale:number}
  | {kind:'record'|'replay'|'clutch'; enabled:boolean}
  | {kind:'jaw'; slot:HandSlot; maxMm:number|null}
  | {kind:'apply'; slot:HandSlot; enabled:boolean}
  | {kind:'action'; slot:HandSlot; action:'take'|'release'|'extract'};
