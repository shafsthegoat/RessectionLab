import * as THREE from 'three';
import {inverseAffine,rasAffine,transformPoint,type Bounds3,type Point3} from './coordinates.ts';
import {sourceCenter} from './exposureAnatomy.ts';
import type {SurgicalView} from '../surgical-types';
import type {ViewerVolume} from './contracts';
import type {MicroscopeSettings,ViewerCameraState,ViewerWorkspaceSettings} from './workspaceSettings';

/** Optical controls use RAS mm only; they never enter a surgical request. */
export function microscopeCamera(s:MicroscopeSettings):ViewerCameraState {
  const outward=new THREE.Vector3(...s.outward).normalize();
  if(!Number.isFinite(outward.length())||outward.length()<.5)throw Error('Invalid microscope direction');
  const reference=Math.abs(outward.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
  const right=new THREE.Vector3().crossVectors(reference,outward).normalize();
  const tilt=right.clone().applyAxisAngle(outward,THREE.MathUtils.degToRad(s.azimuthDeg));
  const direction=outward.clone().applyAxisAngle(tilt,THREE.MathUtils.degToRad(s.angleDeg));
  const target=new THREE.Vector3(...s.target).addScaledVector(outward,s.focusOffsetMm);
  const up=reference.clone().addScaledVector(direction,-reference.dot(direction)).normalize();
  return {target:target.toArray() as Point3,position:target.clone().addScaledVector(direction,s.workingDistanceMm).toArray() as Point3,up:up.toArray() as Point3};
}
export function microscopeFov(s:Pick<MicroscopeSettings,'workingDistanceMm'|'fieldMm'>):number {
  return THREE.MathUtils.radToDeg(2*Math.atan(s.fieldMm/(2*s.workingDistanceMm)));
}


/** Frame the aperture from outside the retained skin. The prepared view
 * focuses the working column and clears the inserted shaft on one side. */
export function exposureMicroscope(view:SurgicalView):MicroscopeSettings|undefined{
  const exposure=view.operativeExposureV1;
  const bodies=exposure?.bodies;
  const prepared=exposure?.preparedExposure;
  if(prepared){
    const opening=prepared.duralOpening;
    const outward=new THREE.Vector3(...(exposure.exteriorNormalRas??prepared.plannedOpening.outwardRasUnit)).normalize();
    const centre=new THREE.Vector3(...opening.centerRasMm);
    const reference=Math.abs(outward.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
    const right=new THREE.Vector3().crossVectors(reference,outward).normalize();
    const front=centre.clone().sub(new THREE.Vector3(...exposure.bodies.dura.hingeOriginMm)).projectOnPlane(outward);
    const openSide=front.lengthSq()>1e-6?front.normalize():right.clone();
    const inverse=opening.columnRuns?.length&&view.scene?.affine?inverseAffine(view.scene.affine):null;
    const inOpening=(point:THREE.Vector3)=>{
      if(inverse){
        const [i,j]=transformPoint(inverse,point.toArray()).map(Math.round);
        const [nx,ny]=view.scene.shape, column=i*ny+j;
        return i>=0&&i<nx&&j>=0&&j<ny&&opening.columnRuns.some(([start,count])=>column>=start&&column<start+count);
      }
      return point.clone().sub(centre).projectOnPlane(outward).lengthSq()<opening.radiusMm**2;
    };
    const patch=view.physics?.brain?.declaration?.centerRasMm;
    const work=patch?new THREE.Vector3(...patch):centre;
    const target=inOpening(work)?work:centre;
    const depth=Math.max(0,centre.clone().sub(target).dot(outward));
    const inserted=Object.values(view.slots??{}).filter(slot=>slot.inserted);
    const tool=inserted.find(slot=>slot.active)??inserted[0];
    const shaft=tool?new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...tool.quaternion).normalize()):null;
    const obstacles=Object.values(exposure.bodies).flatMap(body=>body.centersMm??[]);
    const across=new THREE.Vector3().crossVectors(outward,openSide).normalize();
    const apertureCenter=centre.clone().addScaledVector(outward,-depth);
    const samples=[target,apertureCenter];
    for(const axis of [openSide,across])for(const sign of [-1,1]){
      samples.push(apertureCenter.clone().addScaledVector(axis,sign*.48*opening.radiusMm));
    }
    const cellRadius=view.scene?.resolutionMm?Math.hypot(...view.scene.resolutionMm)/2:Math.sqrt(3)/2;
    const clearance=THREE.MathUtils.degToRad(28);
    let side=openSide,angleDeg=0,best=-Infinity;
    for(const angle of [0,4,8,12,16,22,28,32]){
      const slope=Math.tan(THREE.MathUtils.degToRad(angle));
      for(const turn of angle?[0,-45,45,-90,90,-135,135,180]:[0]){
        const offset=openSide.clone().applyAxisAngle(outward,THREE.MathUtils.degToRad(turn));
        if(!inOpening(target.clone().addScaledVector(offset,depth*slope)))continue;
        const eye=outward.clone().addScaledVector(offset,slope).normalize();
        let visible=0;
        for(const [index,point] of samples.entries()){
          if(!inOpening(point.clone().addScaledVector(offset,depth*slope)))continue;
          const blocked=obstacles.some(([x,y,z])=>{
            const dx=x-point.x,dy=y-point.y,dz=z-point.z;
            const along=dx*eye.x+dy*eye.y+dz*eye.z;
            return along>0&&dx*dx+dy*dy+dz*dz-along*along<cellRadius**2;
          });
          if(!blocked)visible+=index===0?8:1;
        }
        const screenRight=new THREE.Vector3().crossVectors(reference,eye).normalize();
        const shaftClearance=shaft?2*Math.min(eye.angleTo(shaft),clearance)+
          Math.min(Math.abs(shaft.dot(screenRight)),Math.sin(clearance)):0;
        const angleCost=shaft ? .01*angle : .025*Math.abs(angle-4);
        const score=2*visible+shaftClearance+.08*offset.dot(openSide)-angleCost;
        if(score>best){best=score;side=offset;angleDeg=angle;}
      }
    }
    const tilt=new THREE.Vector3().crossVectors(outward,side).normalize();
    const azimuth=Math.atan2(outward.dot(new THREE.Vector3().crossVectors(right,tilt)),right.dot(tilt));
    return {target:target.toArray(),outward:outward.toArray(),angleDeg,
      azimuthDeg:THREE.MathUtils.radToDeg(azimuth),workingDistanceMm:160,
      fieldMm:Math.min(120,Math.max(22,2.9*opening.radiusMm+
        target.clone().sub(apertureCenter).projectOnPlane(outward).length())),focusOffsetMm:0,light:2.1};
  }
  if(!bodies?.scalp.cells.length||!bodies.dura.cells.length)return;
  const points=(cells:number[])=>cells.map(id=>new THREE.Vector3(...sourceCenter(id,view.scene.shape,view.scene.affine)));
  const mean=(v:THREE.Vector3[])=>v.reduce((sum,p)=>sum.add(p),new THREE.Vector3()).divideScalar(v.length);
  const skin=points(bodies.scalp.cells),top=mean(skin),dura=mean(points(bodies.dura.cells));
  const normal=view.operativeExposureV1?.exteriorNormalRas;
  const outward=normal?new THREE.Vector3(...normal).normalize():top.clone().sub(dura).normalize();
  const radius=skin.reduce((r,p)=>Math.max(r,p.distanceTo(top)),0);
  return {target:top.lerp(dura,.70).toArray(),outward:outward.toArray(),angleDeg:18,azimuthDeg:15,
    workingDistanceMm:160,fieldMm:Math.min(120,Math.max(22,Math.round(2.85*radius))),focusOffsetMm:0,light:2.1};
}

/** External view from the opening side. Prepared exposures fit the bound
 * scalp and both grids to the external field. */
export function exposureOverviewCamera(view:SurgicalView,fovDeg=34,aspect=1,
  source?:Pick<ViewerVolume,'shape'|'affine'|'frame'>|null,scalpBounds?:Bounds3):ViewerCameraState|undefined{
  const normal=view.operativeExposureV1?.exteriorNormalRas;
  if(!normal)return;
  const outward=new THREE.Vector3(...normal).normalize();
  if(!(outward.length()>.5))return;
  const prepared=view.operativeExposureV1?.preparedExposure;
  const grids:Pick<SurgicalView['scene'],'shape'|'affine'>[]=[view.scene];
  if(prepared&&source)grids.push({shape:source.shape,affine:rasAffine(source.affine,source.frame)});
  const corners:THREE.Vector3[]=[];
  for(const {shape:[nx,ny,nz],affine} of grids){
    for(const i of [0,nx-1])for(const j of [0,ny-1])for(const k of [0,nz-1])
      corners.push(new THREE.Vector3(...transformPoint(affine,[i,j,k])));
  }
  if(prepared&&scalpBounds){
    const [lo,hi]=scalpBounds;
    for(const x of [lo[0],hi[0]])for(const y of [lo[1],hi[1]])for(const z of [lo[2],hi[2]])
      corners.push(new THREE.Vector3(x,y,z));
  }
  const centre=new THREE.Box3().setFromPoints(corners).getCenter(new THREE.Vector3());
  const radius=corners.reduce((r,p)=>Math.max(r,p.distanceTo(centre)),0);
  const reference=Math.abs(outward.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
  const right=new THREE.Vector3().crossVectors(reference,outward).normalize();
  // Rotate toward the reference so the head below the opening stays in view.
  let direction=outward.clone().applyAxisAngle(right,-THREE.MathUtils.degToRad(28)).normalize();
  // An inserted instrument's handpiece leaves the opening outward; the camera turns
  // about the normal away from it so the handpiece does not fill the foreground.
  const handles=Object.values(view.slots??{}).filter(slot=>slot?.inserted&&slot.quaternion?.length===4)
    .map(slot=>new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...slot.quaternion).normalize()));
  if(handles.length){
    const clearance=(d:THREE.Vector3)=>Math.min(...handles.map(h=>d.angleTo(h)));
    const minimum=THREE.MathUtils.degToRad(55);
    if(clearance(direction)<minimum){
      let best=direction,score=-Infinity;
      for(let k=0;k<16;k++)for(const tilt of [28,36,44]){
        const candidate=direction.clone().applyAxisAngle(outward,k*Math.PI/8);
        const turned=outward.clone().applyAxisAngle(new THREE.Vector3().crossVectors(outward,candidate).normalize(),THREE.MathUtils.degToRad(tilt));
        // Prefer clearing the handpiece, then staying near the default view.
        const value=Math.min(clearance(turned),minimum)*4-turned.angleTo(direction)*.5;
        if(value>score){score=value;best=turned;}
      }
      direction=best.normalize();
    }
  }
  const up=reference.clone().addScaledVector(direction,-reference.dot(direction)).normalize();
  const halfFov=THREE.MathUtils.degToRad(fovDeg/2);
  let distance=.86*radius/Math.sin(halfFov);
  if(prepared){
    const screenRight=new THREE.Vector3().crossVectors(up,direction).normalize();
    const vertical=Math.tan(halfFov),horizontal=vertical*Math.max(.2,aspect);
    distance=1.06*Math.max(40,...corners.map(p=>{
      const delta=p.clone().sub(centre);
      return delta.dot(direction)+Math.max(Math.abs(delta.dot(screenRight))/horizontal,Math.abs(delta.dot(up))/vertical);
    }));
  }
  return {target:centre.toArray() as Point3,position:centre.clone().addScaledVector(direction,distance).toArray() as Point3,up:up.toArray() as Point3};
}

/** Establish the microscope once per scene. An explicit saved view takes
 * precedence, including an external camera or a pinned inspection section. */
export function defaultSurgeonView(view:SurgicalView,settings:ViewerWorkspaceSettings,annotationCenter:Point3|null=null):ViewerWorkspaceSettings {
  if(settings.operativeView)return settings;
  const slots=Object.values(view.slots);
  const slot=slots.find(item=>item.inserted&&item.active)??slots.find(item=>item.inserted)??slots[0];
  if(!slot)return settings;
  const blade=view.planarBladeManeuver?.opticalFrame;
  // Tool +Z points into the working field. A small off-axis angle keeps the
  // tip visible beside the shaft without moving it or exposing hidden tissue.
  const outward=new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...slot.quaternion).normalize());
  const center=blade?.targetMm??(slot.inserted?slot.position:annotationCenter)
    ??transformPoint(view.scene.affine,view.scene.shape.map(n=>(n-1)/2) as Point3);
  const microscope:MicroscopeSettings={target:[...center],outward:blade?[...blade.outward]:outward.toArray(),
    angleDeg:blade?30:12,azimuthDeg:0,workingDistanceMm:160,fieldMm:blade?12:42,focusOffsetMm:0,light:2.5,
    ...exposureMicroscope(view),...settings.microscope,inspectionTransparency:false,inspectionCutaway:false};
  return {...settings,operativeView:'surgeon',microscope,externalCamera:settings.camera,camera:microscopeCamera(microscope),
    layout:'3d-focus',showPlane:false,contextStyle:'uniform',clipping:undefined,clipBox:undefined,obliqueClip:undefined,
    volumeRendering:{...settings.volumeRendering,enabled:false}};
}
