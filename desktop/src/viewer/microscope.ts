import * as THREE from 'three';
import {inverseAffine,rasAffine,transformPoint,type Bounds3,type Point3} from './coordinates.ts';
import {sourceCenter} from './exposureAnatomy.ts';
import type {OperativeExposure} from '../operative-exposure-types';
import type {SurgicalSlot,SurgicalView} from '../surgical-types';
import type {ViewerVolume} from './contracts';
import type {CutLine,CutSite} from './cutInspection.ts';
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
/** The same camera with the way up of another view: what lay to the right there still does. */
export function withUp(camera:ViewerCameraState,up:Point3):ViewerCameraState {
  const kept=new THREE.Vector3(...up).projectOnPlane(new THREE.Vector3(...camera.target).sub(new THREE.Vector3(...camera.position)).normalize());
  return kept.length()>.1?{...camera,up:kept.normalize().toArray() as Point3}:camera;
}
export function microscopeFov(s:Pick<MicroscopeSettings,'workingDistanceMm'|'fieldMm'>):number {
  return THREE.MathUtils.radToDeg(2*Math.atan(s.fieldMm/(2*s.workingDistanceMm)));
}


type Opening={centre:THREE.Vector3;radiusMm:number;contains:(point:THREE.Vector3)=>boolean};

function instrumentObstacles(slots:SurgicalSlot[]){
  return slots.flatMap(slot=>{
    const rotation=new THREE.Quaternion(...slot.quaternion).normalize();
    const position=new THREE.Vector3(...slot.position);
    const world=(point:Point3)=>new THREE.Vector3(...point).applyQuaternion(rotation).add(position);
    return (slot.contactGeometry??[]).map(({a,b,radiusMm})=>({
      slot,a:world(a),b:world(b),radiusSq:radiusMm**2,
    }));
  });
}

function cranialOccludes(centers:Float64Array,point:THREE.Vector3,sight:THREE.Vector3,radiusSq:number,eyeDistance:number){
  for(let i=0;i<centers.length;i+=3){
    const dx=centers[i]-point.x,dy=centers[i+1]-point.y,dz=centers[i+2]-point.z;
    const along=dx*sight.x+dy*sight.y+dz*sight.z;
    if(along>0&&along<eyeDistance&&dx*dx+dy*dy+dz*dz-along*along<radiusSq)return true;
  }
  return false;
}

function openingMicroscope(view:SurgicalView,exposure:OperativeExposure,outward:THREE.Vector3,
  {centre,radiusMm,contains}:Opening,procedural=false):MicroscopeSettings{
  const reference=Math.abs(outward.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
  const right=new THREE.Vector3().crossVectors(reference,outward).normalize();
  const front=centre.clone().sub(new THREE.Vector3(...exposure.bodies.dura.hingeOriginMm)).projectOnPlane(outward);
  const openSide=front.lengthSq()>1e-6?front.normalize():right.clone();
  const inserted=Object.values(view.slots??{}).filter(slot=>slot.inserted);
  const tool=inserted.find(slot=>slot.active)??(!procedural||inserted.length===1?inserted[0]:undefined);
  const shaft=tool?new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...tool.quaternion).normalize()):null;
  const tip=procedural&&tool?new THREE.Vector3(...tool.position):null;
  const localTip=tip&&contains(tip)&&Math.abs(centre.clone().sub(tip).dot(outward))<=radiusMm?tip:null;
  const patch=view.physics?.brain?.declaration?.centerRasMm;
  const work=patch?new THREE.Vector3(...patch):centre;
  const target=patch&&contains(work)?work:localTip??centre;
  const depth=Math.max(0,centre.clone().sub(target).dot(outward));
  const obstacles=Float64Array.from(Object.values(exposure.bodies).flatMap(body=>body.centersMm?.flat()??[]));
  const instruments=procedural?instrumentObstacles(inserted):[];
  const across=new THREE.Vector3().crossVectors(outward,openSide).normalize();
  const apertureCenter=centre.clone().addScaledVector(outward,-depth);
  const samples=[{point:target,weight:8},{point:apertureCenter,weight:1}];
  if(localTip&&localTip.distanceToSquared(target)>1e-6)samples.push({point:localTip,weight:6});
  for(const axis of [openSide,across])for(const sign of [-1,1]){
    samples.push({point:apertureCenter.clone().addScaledVector(axis,sign*.48*radiusMm),weight:1});
  }
  const cellRadius=view.scene?.resolutionMm?Math.hypot(...view.scene.resolutionMm)/2:Math.sqrt(3)/2;
  const clearance=THREE.MathUtils.degToRad(28);
  const angles=procedural?[0,4,8,12,16,22,28,32,38,44,50,56]:[0,4,8,12,16,22,28,32];
  const turns=procedural?[0,-22.5,22.5,-45,45,-67.5,67.5,-90,90,-112.5,112.5,-135,135,-157.5,157.5,180]
    :[0,-45,45,-90,90,-135,135,180];
  const distance=160;
  const ray=new THREE.Ray(), closest=new THREE.Vector3();
  // Permit the working tool to meet the target within its own working end.
  // Its shaft and the other inserted tools can still obscure the view.
  const tipRadius=2*Math.max(0,...(tool?.contactGeometry??[]).filter(part=>part.part==='working').map(part=>part.radiusMm));
  let side=openSide,angleDeg=0,best=-Infinity;
  for(const angle of angles){
    const slope=Math.tan(THREE.MathUtils.degToRad(angle));
    for(const turn of angle?turns:[0]){
      const offset=openSide.clone().applyAxisAngle(outward,THREE.MathUtils.degToRad(turn));
      if(!contains(target.clone().addScaledVector(offset,depth*slope)))continue;
      const eye=outward.clone().addScaledVector(offset,slope).normalize();
      const camera=target.clone().addScaledVector(eye,distance);
      let visible=0;
      for(const {point,weight} of samples){
        const sight=procedural?camera.clone().sub(point).normalize():eye;
        const crossing=procedural?point.clone().addScaledVector(sight,
          Math.max(0,centre.clone().sub(point).dot(outward))/sight.dot(outward))
          :point.clone().addScaledVector(offset,depth*slope);
        if(!contains(crossing))continue;
        if(cranialOccludes(obstacles,point,sight,cellRadius**2,procedural?camera.distanceTo(point):Infinity))continue;
        ray.direction.copy(sight);
        const hidden=instruments.some(part=>{
          ray.origin.copy(point);
          if(part.slot===tool&&tip&&point.distanceToSquared(tip)<=tipRadius**2)
            ray.origin.addScaledVector(sight,tipRadius);
          return ray.distanceSqToSegment(part.a,part.b,closest)<part.radiusSq&&
            closest.distanceToSquared(ray.origin)<camera.distanceToSquared(ray.origin);
        });
        if(!hidden)visible+=weight;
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
    azimuthDeg:THREE.MathUtils.radToDeg(azimuth),workingDistanceMm:distance,
    fieldMm:Math.min(120,Math.max(22,2.9*radiusMm+
      target.clone().sub(apertureCenter).projectOnPlane(outward).length())),focusOffsetMm:0,light:2.1};
}

/** The inspection view of the latest cut: the near-axis view whose sight lines reach the cut's floor through the drawn opening
 * (wall, pial patch and pia, and the drawn instruments, as `site.blocked` reads them), nearest the current
 * view among equals. The current camera direction is `from`; `floorVisible` says whether any sampled sight line reaches the
 * floor at all (a narrow bore can hide it from every near-axis view: the view is then the least obstructed one). */
export function inspectCutMicroscope(site:CutSite,base:MicroscopeSettings,from:Point3,aspect=1):{settings:MicroscopeSettings;floorVisible:number;sampled:number;line?:CutLine}{
  const outward=new THREE.Vector3(...site.axis).normalize();
  const reference=Math.abs(outward.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
  const right=new THREE.Vector3().crossVectors(reference,outward).normalize();
  const target=new THREE.Vector3();
  for(const point of site.floor)target.add(new THREE.Vector3(...point).divideScalar(site.floor.length));
  if(!site.floor.length)target.set(...site.mouth);
  const current=new THREE.Vector3(...from).normalize();
  const distance=160;
  const points=site.floor.length?site.floor:[site.mouth];
  const angles=[0,3,6,9,12,16,20,25,30], turns=Array.from({length:16},(_,k)=>k*22.5);
  let best=-Infinity,side=right.clone(),angleDeg=0,bestClear=0;
  const look=(angle:number,offset:THREE.Vector3)=>{
    const eye=outward.clone().addScaledVector(offset,Math.tan(THREE.MathUtils.degToRad(angle))).normalize();
    const camera=target.clone().addScaledVector(eye,distance);
    let clear=0;
    for(const point of points){
      if(!site.blocked(point,eye.toArray() as Point3,camera.distanceTo(new THREE.Vector3(...point))))clear++;
    }
    const score=4*clear/points.length-.03*angle-.004*THREE.MathUtils.radToDeg(eye.angleTo(current));
    if(score>best){best=score;side=offset;angleDeg=angle;bestClear=clear;}
  };
  if(site.line){
    // The lips of a narrow cut leave a few degrees across it: first the views square to the line, a degree apart.
    const across=new THREE.Vector3().crossVectors(outward,new THREE.Vector3(...site.line.along)).normalize();
    if(across.lengthSq()>.5)for(let angle=0;angle<=15;angle++)for(const sign of angle?[1,-1]:[1])look(angle,across.clone().multiplyScalar(sign));
  }
  for(const angle of angles){
    // Even a completely clear view with zero turn penalty cannot improve
    // the current score. The reference would keep the first equal score.
    if(site.boundedSearch && 4-.03*angle<=best)break;
    for(const turn of angle?turns:[0])look(angle,right.clone().applyAxisAngle(outward,THREE.MathUtils.degToRad(turn)));
  }
  const tilt=new THREE.Vector3().crossVectors(outward,side).normalize();
  const azimuth=Math.atan2(outward.dot(new THREE.Vector3().crossVectors(right,tilt)),right.dot(tilt));
  // A long cut is shown from end to end, whichever way it runs across a pane of this width to height (the field is the pane's height).
  const field=site.line?Math.max(12,(2*site.radiusMm+8)/Math.min(1,aspect)):Math.min(30,Math.max(12,2.2*(site.radiusMm+site.depthMm*Math.tan(THREE.MathUtils.degToRad(angleDeg)))+8));
  return {settings:{...base,target:target.toArray() as Point3,outward:outward.toArray() as Point3,angleDeg,azimuthDeg:angleDeg?THREE.MathUtils.radToDeg(azimuth):0,
    workingDistanceMm:distance,fieldMm:field,focusOffsetMm:0},floorVisible:bestClear,sampled:points.length,line:site.line};
}

/** Frame the aperture from outside the retained skin. */
export function exposureMicroscope(view:SurgicalView):MicroscopeSettings|undefined{
  const exposure=view.operativeExposureV1;
  const bodies=exposure?.bodies;
  const prepared=exposure?.preparedExposure;
  if(prepared){
    const opening=prepared.duralOpening;
    const outward=new THREE.Vector3(...(exposure.exteriorNormalRas??prepared.plannedOpening.outwardRasUnit)).normalize();
    const centre=new THREE.Vector3(...opening.centerRasMm);
    const inverse=opening.columnRuns?.length&&view.scene?.affine?inverseAffine(view.scene.affine):null;
    const contains=(point:THREE.Vector3)=>{
      if(inverse){
        const [i,j]=transformPoint(inverse,point.toArray()).map(Math.round);
        const [nx,ny]=view.scene.shape, column=i*ny+j;
        return i>=0&&i<nx&&j>=0&&j<ny&&opening.columnRuns.some(([start,count])=>column>=start&&column<start+count);
      }
      return point.clone().sub(centre).projectOnPlane(outward).lengthSq()<opening.radiusMm**2;
    };
    return openingMicroscope(view,exposure,outward,{centre,radiusMm:opening.radiusMm,contains});
  }
  if(!exposure||!bodies?.scalp.cells.length||!bodies.dura.cells.length)return;
  const points=(cells:number[])=>cells.map(id=>new THREE.Vector3(...sourceCenter(id,view.scene.shape,view.scene.affine)));
  const mean=(v:THREE.Vector3[])=>v.reduce((sum,p)=>sum.add(p),new THREE.Vector3()).divideScalar(v.length);
  const skin=points(bodies.scalp.cells),top=mean(skin),duralBed=points(bodies.dura.cells),dura=mean(duralBed);
  const normal=exposure.exteriorNormalRas;
  const outward=normal?new THREE.Vector3(...normal).normalize():top.clone().sub(dura).normalize();
  if(exposure.accessOpen&&Object.values(view.slots??{}).some(slot=>slot.inserted)){
    // In a simulated opening the source cells under the now-reflected dura
    // describe the aperture. The transported centers are view obstructions.
    const [nx,ny,nz]=view.scene.shape;
    const inverse=inverseAffine(view.scene.affine);
    const columns=new Set(bodies.dura.cells.map(id=>Math.floor(id/nz)));
    const contains=(point:THREE.Vector3)=>{
      const [i,j]=transformPoint(inverse,point.toArray()).map(Math.round);
      return i>=0&&i<nx&&j>=0&&j<ny&&columns.has(i*ny+j);
    };
    const radiusMm=duralBed.reduce((r,p)=>
      Math.max(r,p.clone().sub(dura).projectOnPlane(outward).length()),0);
    // An irregular footprint can have an average that falls in a gap.
    const centre=contains(dura)?dura:duralBed.reduce((nearest,point)=>
      point.distanceToSquared(dura)<nearest.distanceToSquared(dura)?point:nearest);
    if(radiusMm>0)return openingMicroscope(view,exposure,outward,{centre,radiusMm,contains},true);
  }
  const radius=skin.reduce((r,p)=>Math.max(r,p.distanceTo(top)),0);
  return {target:top.lerp(dura,.70).toArray(),outward:outward.toArray(),angleDeg:18,azimuthDeg:15,
    workingDistanceMm:160,fieldMm:Math.min(120,Math.max(22,Math.round(2.85*radius))),focusOffsetMm:0,light:2.1};
}

/** External view from the opening side. Prepared exposures fit the bound
 * scalp and both grids to the external field. `neutral` (an intact head in the unassisted display): the whole head from above
 * and in front, in the scan's own axes, so that the first view does not tell where an opening was planned. */
export function exposureOverviewCamera(view:SurgicalView,fovDeg=34,aspect=1,
  source?:Pick<ViewerVolume,'shape'|'affine'|'frame'>|null,scalpBounds?:Bounds3,neutral=false):ViewerCameraState|undefined{
  const prepared=view.operativeExposureV1?.preparedExposure,whole=!!prepared||neutral;
  const normal=neutral&&!prepared?[0,0,1] as const:view.operativeExposureV1?.exteriorNormalRas;
  if(!normal)return;
  const outward=new THREE.Vector3(...normal).normalize();
  if(!(outward.length()>.5))return;
  const grids:Pick<SurgicalView['scene'],'shape'|'affine'>[]=[view.scene];
  if(whole&&source)grids.push({shape:source.shape,affine:rasAffine(source.affine,source.frame)});
  const corners:THREE.Vector3[]=[];
  for(const {shape:[nx,ny,nz],affine} of grids){
    for(const i of [0,nx-1])for(const j of [0,ny-1])for(const k of [0,nz-1])
      corners.push(new THREE.Vector3(...transformPoint(affine,[i,j,k])));
  }
  if(whole&&scalpBounds){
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
  if(whole){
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
export function defaultSurgeonView(view:SurgicalView,settings:ViewerWorkspaceSettings,annotationCenter:Point3|null=null,neutral=false):ViewerWorkspaceSettings {
  if(settings.operativeView)return settings;
  // An intact head in the unassisted display: neither the planned opening nor the annotation says where to look.
  const unplanned=neutral&&!!view.operativeExposureV1&&!view.operativeExposureV1.preparedExposure;
  const slots=Object.values(view.slots);
  const slot=slots.find(item=>item.inserted&&item.active)??slots.find(item=>item.inserted)??slots[0];
  if(!slot)return settings;
  const blade=view.planarBladeManeuver?.opticalFrame;
  // Tool +Z points into the working field. A small off-axis angle keeps the
  // tip visible beside the shaft without moving it or exposing hidden tissue.
  const eye=unplanned&&!slot.inserted?settings.camera:null;
  const outward=eye?new THREE.Vector3(...eye.position).sub(new THREE.Vector3(...eye.target)).normalize()
    :unplanned&&!slot.inserted?new THREE.Vector3(0,0,1):new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...slot.quaternion).normalize());
  const center=blade?.targetMm??(slot.inserted?slot.position:unplanned?eye?.target:annotationCenter)
    ??transformPoint(view.scene.affine,view.scene.shape.map(n=>(n-1)/2) as Point3);
  const microscope:MicroscopeSettings={target:[...center],outward:blade?[...blade.outward]:outward.toArray(),
    angleDeg:blade?30:12,azimuthDeg:0,workingDistanceMm:160,fieldMm:blade?12:42,focusOffsetMm:0,light:2.5,
    ...(unplanned?slot.inserted?{}:{fieldMm:120}:exposureMicroscope(view)),...settings.microscope,inspectionTransparency:false,inspectionCutaway:false};
  return {...settings,operativeView:'surgeon',microscope,externalCamera:settings.camera,camera:microscopeCamera(microscope),
    layout:'3d-focus',showPlane:false,contextStyle:'uniform',clipping:undefined,clipBox:undefined,obliqueClip:undefined,
    volumeRendering:{...settings.volumeRendering,enabled:false}};
}
