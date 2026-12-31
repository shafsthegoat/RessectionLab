import {Matrix4,Quaternion,Vector3} from 'three';
import type {SurgicalPose} from './surgical-types';
import type {HandsFrame} from './hands-protocol';
import type {Point3} from './viewer/coordinates';
import type {ViewerCameraState} from './viewer/workspaceSettings';
import {fieldView,surfaceAlong} from './sandbox-probe.ts';
import {deskMapping} from './desk-mapping.mjs';

export function restingPen(pose:SurgicalPose,center:Point3){
  const [x,y,z]=pose.position,[qx,qy]=pose.quaternion;
  return (z<=10 && Math.abs(1-2*(qx*qx+qy*qy))<.35) ||
    (z<=12 && Math.abs(x-center[0])<=100 && y>center[1]+75);
}

export type WorkArea={
  center:Point3; scale:number; view:ViewerCameraState;
  anchor:SurgicalPose; desk:ReturnType<typeof deskMapping>;
};

function mapping(center:Point3,scale:number,anchor:SurgicalPose,view:ViewerCameraState):WorkArea{
  // Identity in the cube frame maps to the desk axes in patient RAS.
  const desk=deskMapping({position:center,quaternion:[0,0,0,1],scale},anchor,view);
  return {center,scale,anchor,view,desk};
}

/** One physical desk per calibrated episode. Changing magnification, selected
 * wrist or visible cube faces cannot register the world again. A scale edit
 * changes the size around the same center and preserves the initial axes. */
export function registerDesk(frame:HandsFrame,previous?:WorkArea,field:{camera:{position:number[];target:number[];up:number[]}}|null=fieldView(),probe=surfaceAlong){
  const center=frame.calibration.center;
  if(!center||!(frame.scale>0))return;
  if(previous && center.every((v,i)=>v===previous.center[i])){
    return previous.scale===frame.scale?previous:mapping(previous.center,frame.scale,previous.anchor,previous.view);
  }
  if(!field)return;
  const eye=new Vector3(...field.camera.position),focus=new Vector3(...field.camera.target);
  const up=new Vector3(...field.camera.up),inward=focus.clone().sub(eye).normalize();
  if(!inward.lengthSq()||!up.clone().cross(inward).lengthSq())return;
  const view={position:eye.toArray(),target:focus.toArray(),up:up.toArray()};
  const basis=new Quaternion().setFromRotationMatrix(new Matrix4().lookAt(eye,focus,up)).normalize();
  const hit=probe(view.position,inward.toArray());
  // Leave a short working stroke before the real tip reaches the paper.
  // In an empty field the microscope focus itself defines the work area.
  const depth=hit?hit.distance+3:eye.distanceTo(focus);
  if(!Number.isFinite(depth)||depth<=0)return;
  const position=eye.addScaledVector(inward,depth).toArray();
  return mapping([...center],frame.scale,{position,quaternion:basis.toArray()},view);
}

/** A pen uses exactly the same transform for pickup and motion. Native PLACE
 * rejects an occupied point. A bare pinch has no calibrated tool axis and
 * starts with clearance and a visible lean. */
export function pickupPose(frame:HandsFrame,point:Point3,rotation?:SurgicalPose['quaternion'],
    area=registerDesk(frame)):SurgicalPose|null {
  if(!area)return null;
  if(rotation)return area.desk.pose({position:point,quaternion:rotation});
  const tilt=new Quaternion().setFromAxisAngle(new Vector3(1,0,0),Math.PI*.82);
  return area.desk.pose({position:[point[0],point[1],Math.max(9*area.scale,point[2])],quaternion:tilt.toArray()});
}
