import {Matrix4,Quaternion,Vector3} from 'three';
import type {SurgicalPose} from './surgical-types';
import type {HandsFrame} from './hands-protocol';
import type {Point3} from './viewer/coordinates';
import {fieldView,surfaceAlong} from './sandbox-probe.ts';

export function restingPen(pose:SurgicalPose,center:Point3){
  const [x,y,z]=pose.position,[qx,qy]=pose.quaternion;
  return (z<=10 && Math.abs(1-2*(qx*qx+qy*qy))<.35) ||
    (z<=12 && Math.abs(x-center[0])<=100 && y>center[1]+75);
}

/** The neutral tool belongs on the visible side of an intact head. Trace
 * through the mapped desk coordinates from the camera, never from deep
 * inside the volume at the camera target. Native PLACE still checks the tool. */
export function pickupPose(frame:HandsFrame, point:Point3, rotation?:SurgicalPose['quaternion'],
    view=fieldView(), probe=surfaceAlong):SurgicalPose|null {
  const center=frame.calibration.center;
  if(!view||!center||!(frame.scale>0))return null;
  const eye=new Vector3(...view.camera.position),focus=new Vector3(...view.camera.target);
  const inward=focus.clone().sub(eye).normalize();
  if(!inward.lengthSq())return null;
  const basis=new Quaternion().setFromRotationMatrix(new Matrix4().lookAt(eye,focus,new Vector3(...view.camera.up)));
  const offset=new Vector3(point[0]-center[0],point[1]-center[1],0).divideScalar(frame.scale).applyQuaternion(basis);
  const origin=eye.clone().add(offset),axis=inward.toArray();
  const hit=probe(origin.toArray(),axis)??probe(eye.toArray(),axis);
  const depth=hit?.distance??eye.distanceTo(focus);
  // Keep enough room to bring the tool down to contact before hitting the
  // physical tabletop. Never start a newly equipped tip in tissue.
  const clearance=Math.max(6,point[2]/frame.scale);
  if(!Number.isFinite(depth)||depth<=clearance)return null;
  const position=origin.addScaledVector(inward,depth-clearance).toArray();
  // The unmarked cube face and the instrument working end both point +Z.
  // A bare pickup starts slightly oblique so the handle remains visible.
  const tilt=new Quaternion().setFromAxisAngle(new Vector3(1,0,0),Math.PI*.82);
  const quaternion=basis.multiply(rotation?new Quaternion(...rotation):tilt).normalize().toArray();
  return {position,quaternion};
}
