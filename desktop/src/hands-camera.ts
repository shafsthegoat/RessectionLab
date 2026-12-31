import {MathUtils,Vector3} from 'three';
import {microscopeCamera,microscopeFov,withUp} from './viewer/microscope.ts';
import type {Point3} from './viewer/coordinates';
import type {ViewerCameraState,ViewerWorkspaceSettings} from './viewer/workspaceSettings';
import type {HandsFrame} from './hands-protocol';

type Projection = ViewerCameraState & {verticalFovDeg:number};
type CameraDrag = {base?:ViewerWorkspaceSettings; delta:Point3; projection?:Projection};

// The image plane at the start of a drag defines both orbit axes. An azimuth
// change alone would have no effect when looking straight down the microscope.
export function orbitMicroscope(base:ViewerWorkspaceSettings, [dx,dy,dz]:Point3) {
  const m=base.microscope;
  if(!m || base.operativeView!=='surgeon')return;
  const camera=base.camera??microscopeCamera(m);
  const target=new Vector3(...camera.target);
  const eye=new Vector3(...camera.position).sub(target);
  const distance=MathUtils.clamp(eye.length(),60,350);
  eye.normalize();
  const up=new Vector3(...camera.up).projectOnPlane(eye).normalize();
  const right=up.clone().cross(eye).normalize();
  const axis=up.clone().multiplyScalar(dx).addScaledVector(right,-dy);
  if(axis.lengthSq())eye.applyAxisAngle(axis.clone().normalize(),MathUtils.degToRad(.5*axis.length()));

  // Convert back to the microscope controls around their declared outward axis.
  const outward=new Vector3(...m.outward).normalize();
  const reference=Math.abs(outward.z)>.95?new Vector3(0,1,0):new Vector3(0,0,1);
  const zero=reference.cross(outward).normalize();
  const tilt=outward.clone().cross(eye);
  const angleDeg=Math.min(70,MathUtils.radToDeg(outward.angleTo(eye)));
  const azimuthDeg=tilt.lengthSq()<1e-12?m.azimuthDeg:
    MathUtils.radToDeg(Math.atan2(outward.dot(zero.clone().cross(tilt)),zero.dot(tilt)));
  const microscope={...m,angleDeg,azimuthDeg,workingDistanceMm:distance,
    target:target.addScaledVector(outward,-m.focusOffsetMm).toArray(),
    fieldMm:MathUtils.clamp(m.fieldMm*2**(dz/50),12,120)};
  return {...base,microscope,camera:withUp(microscopeCamera(microscope),camera.up)};
}

// A single drag uses one immutable settings snapshot even when the tracker
// produces more than one frame between React commits.
export function bindHandsCamera(win:Window, read:()=>ViewerWorkspaceSettings|undefined,
  write:(settings:ViewerWorkspaceSettings)=>void) {
  function move(e:Event) {
    const drag=(e as CustomEvent<CameraDrag>).detail;
    drag.base??=read();
    const next=drag.base&&orbitMicroscope(drag.base,drag.delta);
    if(!next)return;
    drag.projection={...next.camera,verticalFovDeg:microscopeFov(next.microscope)};
    write(next);
  }
  win.addEventListener('sandbox-hands-camera',move);
  return ()=>win.removeEventListener('sandbox-hands-camera',move);
}

export class HandsCamera {
  private origin?:Point3;
  private pen?:string;
  private drag?:CameraDrag;
  private at=0;
  private projection?:Projection;

  rebase(){
    this.origin=undefined;
    this.drag=undefined;
  }
  track(win:Window,frame:HandsFrame,now:number) {
    const pen=frame.pens.right;
    if (!pen || frame.replaying || frame.calibration.step!=='check' || frame.calibration.state!=='passed' ||
        frame.epochMs>now+1 || now-frame.epochMs>100 || frame.epochMs<=this.at) {
      this.rebase();
      return;
    }
    if (this.pen!==pen.pen || frame.epochMs-this.at>100) this.rebase();
    this.pen=pen.pen;
    this.at=frame.epochMs;
    this.origin??=pen.position;
    const delta=pen.position.map((v,i)=>v-this.origin![i]) as Point3;
    if (!this.drag && Math.hypot(...delta)<1)return;
    this.drag??={delta};
    this.drag.delta=delta;
    win.dispatchEvent(new CustomEvent('sandbox-hands-camera',{detail:this.drag}));
    this.projection=this.drag.projection??this.projection;
  }
  // Do not let the new neutral take freeze the previous frame's camera.
  drawn(document:Document) {
    const wanted=this.projection;
    if(!wanted)return true;
    const json=document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]')?.dataset.steerProjection;
    if(!json)return false;
    try {
      const actual:Projection=JSON.parse(json);
      return Math.abs(actual.verticalFovDeg-wanted.verticalFovDeg)<1e-4 &&
        (['position','target','up'] as const).every(k=>wanted[k].every((v,i)=>Math.abs(v-actual[k][i])<1e-4));
    }catch{return false;}
  }
}
