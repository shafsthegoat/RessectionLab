import {Euler,Matrix4,Quaternion,Vector3} from 'three';
import type {SurgicalPose} from './surgical-types';
import type {HandsFrame} from './hands-protocol';
import type {Point3} from './viewer/coordinates';
import type {ViewerCameraState} from './viewer/workspaceSettings';
import {fieldView,surfaceAlong,surfaceSite,type SurfaceSite} from './sandbox-probe.ts';
import {deskMapping} from './desk-mapping.mjs';

export function restingPen(pose:SurgicalPose,center:Point3){
  const [x,y,z]=pose.position,[qx,qy]=pose.quaternion;
  return (z<=10 && Math.abs(1-2*(qx*qx+qy*qy))<.35) ||
    (z<=12 && Math.abs(x-center[0])<=100 && y>center[1]+75);
}

/** Patient mm along the original right, up and inward axes, then degrees. */
export type PlaneOffsets={x:number;y:number;depth:number;tilt:number;roll:number;turn:number};
export const neutralPlane:PlaneOffsets=Object.freeze({x:0,y:0,depth:0,tilt:0,roll:0,turn:0});
export const planeLimits:PlaneOffsets=Object.freeze({x:150,y:150,depth:150,tilt:90,roll:90,turn:180});
const planeKeys=Object.keys(planeLimits) as (keyof PlaneOffsets)[];

type Registration={anchor:SurgicalPose;view:ViewerCameraState;site?:SurfaceSite};
export type WorkArea=Registration & {
  center:Point3; scale:number; desk:ReturnType<typeof deskMapping>;
  original:Registration; offsets:PlaneOffsets;
};

function adjustedRegistration(original:Registration,offsets:PlaneOffsets,height:number):Registration{
  const {x,y,depth,tilt,roll,turn}=offsets;
  if(!x&&!y&&!depth&&!tilt&&!roll&&!turn)return original;
  const {anchor,view}=original;
  const axes=new Quaternion(...anchor.quaternion);
  const tip=new Vector3(...anchor.position).add(new Vector3(x,y,-depth).applyQuaternion(axes));
  if(!tilt&&!roll&&!turn)return {anchor:{...anchor,position:tip.toArray()},view};

  // Intrinsic XYZ: lift the far edge, lift the right edge, then turn
  // clockwise around the resulting plane normal.
  const rad=Math.PI/180;
  const rotation=new Quaternion().setFromEuler(new Euler(tilt*rad,-roll*rad,-turn*rad,'XYZ'));
  const basis=axes.clone().multiply(rotation).normalize();
  const normal=new Vector3(0,0,1).applyQuaternion(basis);
  // The paper is at z=0 even if the calibrated center is above it.
  tip.addScaledVector(new Vector3(0,0,1).applyQuaternion(axes),-height).addScaledVector(normal,height);
  // The v2 receipt reconstructs the desk axes from this view alone.
  const distance=new Vector3(...view.position).distanceTo(new Vector3(...view.target));
  return {
    anchor:{position:tip.toArray(),quaternion:basis.toArray()},
    view:{target:tip.toArray(),position:tip.clone().addScaledVector(normal,distance).toArray(),
      up:new Vector3(0,1,0).applyQuaternion(basis).toArray()}
  };
}

function mapping(center:Point3,scale:number,original:Registration,offsets:PlaneOffsets):WorkArea{
  const {anchor,view}=adjustedRegistration(original,offsets,center[2]/scale);
  // Identity in the cube frame maps to the desk axes in patient RAS.
  const desk=deskMapping({position:center,quaternion:[0,0,0,1],scale},anchor,view);
  return {center,scale,anchor,view,desk,original,offsets};
}

/** Absolute edits always start from the first registration, including reset. */
export function adjustDesk(area:WorkArea,offsets:PlaneOffsets):WorkArea{
  if(planeKeys.some(k=>!Number.isFinite(offsets?.[k])||Math.abs(offsets[k])>planeLimits[k])||
     planeKeys.every(k=>offsets[k]===area.offsets[k]))return area;
  return mapping(area.center,area.scale,area.original,Object.freeze({...offsets}));
}

/** One physical desk per calibrated episode. Changing magnification, selected
 * wrist or visible cube faces cannot register the world again. A scale edit
 * changes the size around the same center and preserves the initial axes. */
export function registerDesk(frame:HandsFrame,previous?:WorkArea,field:{camera:{position:number[];target:number[];up:number[]}}|null=fieldView(),probe=surfaceAlong){
  const center=frame.calibration.center;
  if(!center||!(frame.scale>0))return;
  if(previous && center.every((v,i)=>v===previous.center[i])){
    return previous.scale===frame.scale?previous:mapping(previous.center,frame.scale,previous.original,previous.offsets);
  }
  if(!field)return;
  // Orbit controls recompose the camera on each draw. Quantize the
  // registration input once so a different number of pre-pickup frames
  // cannot change recorded pen commands by a few floating point bits.
  const vector=(v:number[])=>new Vector3(...v.map(x=>Math.round(x*1e9)/1e9));
  const eye=vector(field.camera.position),focus=vector(field.camera.target);
  const up=vector(field.camera.up),inward=focus.clone().sub(eye).normalize();
  if(!inward.lengthSq()||!up.clone().cross(inward).lengthSq())return;
  const view={position:eye.toArray(),target:focus.toArray(),up:up.toArray()};
  const basis=new Quaternion().setFromRotationMatrix(new Matrix4().lookAt(eye,focus,up)).normalize();
  const hit=probe(view.position,inward.toArray());
  // Leave a short working stroke before the real tip reaches the paper.
  // In an empty field the microscope focus itself defines the work area.
  const depth=hit?hit.distance+3:eye.distanceTo(focus);
  if(!Number.isFinite(depth)||depth<=0)return;
  const position=eye.addScaledVector(inward,depth).toArray();
  return mapping([...center],frame.scale,{anchor:{position,quaternion:basis.toArray()},view},neutralPlane);
}

/** The centre of the virtual paper is a quarter millimetre outside the
 * selected surface. This is a distance to the drawn surface, not a
 * clearance guarantee for the blade. Native PLACE still checks its shape. */
export const paperClearanceMm=.25;
export function selectSurface(frame:HandsFrame,x:number,y:number,field=fieldView(),pick=surfaceSite,probe=surfaceAlong){
  const center=frame.calibration.center;
  if(!center||!field||!(frame.scale>0))return;
  const site=pick(x,y);
  if(!site || ![...site.point,...site.normal].every(Number.isFinite))return;
  const normal=new Vector3(...site.normal).normalize(),up=new Vector3(...field.camera.up);
  if(normal.lengthSq()<.99||up.clone().cross(normal).lengthSq()<1e-6)return;
  const hit=new Vector3(...site.point),outside=hit.clone().addScaledVector(normal,10);
  // A second, normal ray must reach the same visible patch. Reject an
  // overhang or a hole rather than moving the selection through it.
  const check=probe(outside.toArray(),normal.clone().negate().toArray());
  if(!check||!Number.isFinite(check.distance)||Math.abs(check.distance-10)>.01)return;
  const basis=new Quaternion().setFromRotationMatrix(new Matrix4().lookAt(outside,hit,up)).normalize();
  const tip=hit.clone().addScaledVector(normal,paperClearanceMm+center[2]/frame.scale);
  const view={target:hit.toArray(),position:outside.toArray(),up:new Vector3(0,1,0).applyQuaternion(basis).toArray()};
  return mapping([...center],frame.scale,{anchor:{position:tip.toArray(),quaternion:basis.toArray()},view,site},neutralPlane);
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
