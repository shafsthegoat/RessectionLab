import test from 'node:test';
import assert from 'node:assert/strict';
import {defaultSurgeonView,exposureMicroscope,exposureOverviewCamera,microscopeCamera,microscopeFov} from './microscope.ts';
import {validCameraState,validMicroscopeSettings,layerAppearance} from './workspaceSettings.ts';
import {surgicalToolMesh,updateSurgicalToolAnimation} from './surgicalGeometry.ts';
import * as THREE from 'three';
const optical={target:[-10,15,70],outward:[0,0,1],angleDeg:12,azimuthDeg:30,workingDistanceMm:160,fieldMm:42,focusOffsetMm:0,light:2.5};
test('microscope optical controls preserve physical focus and do not depend on instrument state',()=>{
  const s=structuredClone(optical),before=JSON.stringify(s),camera=microscopeCamera(s);
  assert(validCameraState(camera));assert.equal(JSON.stringify(s),before);
  assert(Math.abs(new THREE.Vector3(...camera.position).distanceTo(new THREE.Vector3(...camera.target))-160)<1e-10);
  assert.deepEqual(camera.target,s.target);
  assert(microscopeFov({...s,fieldMm:21})<microscopeFov(s));
  const refocus=microscopeCamera({...s,focusOffsetMm:5});assert.deepEqual(refocus.target,[-10,15,75]);
  const tilt=microscopeCamera({...s,angleDeg:50});assert.notDeepEqual(tilt.position,camera.position);assert.deepEqual(tilt.target,camera.target);
});
test('surgeon mode enforces opaque tissue and inspection transparency remains explicit',()=>{
  const settings={operativeView:'surgeon',microscope:optical,layerOpacity:{brain:.04,tumor:.5}};
  assert.equal(layerAppearance('brain','#aaaaaa',settings,'brain').opacity,1);
  assert.equal(layerAppearance('tumor','#ff00ff',settings,'tumor').opacity,1);
  assert.equal(layerAppearance('brain','#aaaaaa',{...settings,microscope:{...optical,inspectionTransparency:true}},'brain').opacity,.04);
});
test('invalid persisted optics are refused including unknown physics-like fields',()=>{
  assert(validMicroscopeSettings(optical));
  for(const patch of [{outward:[0,0,0]},{workingDistanceMm:0},{fieldMm:NaN},{light:10},{target:[true,0,0]},{gravity:[0,0,1]},{inspectionTransparency:1}])assert(!validMicroscopeSettings({...optical,...patch}));
});
test('prepared exposure frames the dural aperture along its normal from the open side',()=>{
  const centre=[35,-10,42],outward=new THREE.Vector3(3,0,4).normalize();
  const front=new THREE.Vector3(0,1,0);
  const hinge=new THREE.Vector3(...centre).addScaledVector(front,-10);
  const view={operativeExposureV1:{exteriorNormalRas:outward.toArray(),
    preparedExposure:{duralOpening:{centerRasMm:centre,radiusMm:14}},
    bodies:{dura:{hingeOriginMm:hinge.toArray()}}}};
  const optics=exposureMicroscope(view),camera=microscopeCamera(optics);
  const direction=new THREE.Vector3(...camera.position).sub(new THREE.Vector3(...centre)).normalize();
  assert.deepEqual(camera.target,centre);
  assert(direction.dot(outward)>Math.cos(Math.PI/18));
  assert(direction.dot(front)>0);
  assert(optics.fieldMm>=28);
});
test('prepared working column stays in the aperture with the inserted shaft at a side',()=>{
  const centre=[15,15,20],target=[16,15,14],outward=[0,0,1];
  const columns=Array.from({length:17},(_,i)=>[(i+7)*31+7,17]);
  const view={
    scene:{shape:[31,31,41],affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]},
    operativeExposureV1:{exteriorNormalRas:outward,
      preparedExposure:{duralOpening:{centerRasMm:centre,radiusMm:8,columnRuns:columns}},
      bodies:{dura:{hingeOriginMm:[15,7,20]}}},
    physics:{brain:{declaration:{centerRasMm:target}}},
    slots:{left:{inserted:true,active:false,quaternion:[0,0,0,1]},
      right:{inserted:true,active:true,quaternion:[1,0,0,0]}}};
  const camera=microscopeCamera(exposureMicroscope(view));
  const eye=new THREE.Vector3(...camera.position).sub(new THREE.Vector3(...target)).normalize();
  const screenRight=new THREE.Vector3().crossVectors(new THREE.Vector3(...camera.up),eye);
  assert.deepEqual(camera.target,target);
  assert(eye.angleTo(new THREE.Vector3(...outward))>=THREE.MathUtils.degToRad(22));
  assert(Math.abs(screenRight.z)>.3);
  const entry=new THREE.Vector3(...target).addScaledVector(eye,(centre[2]-target[2])/eye.z);
  const column=Math.round(entry.x)*31+Math.round(entry.y);
  assert(columns.some(([start,count])=>column>=start&&column<start+count));
});
test('the prepared microscope looks past a reflected sheet without losing the working point',()=>{
  const centre=[15,15,20],target=[15,15,12],blocker=new THREE.Vector3(15,15,25);
  const columns=Array.from({length:17},(_,i)=>[(i+7)*31+7,17]);
  const view={
    scene:{shape:[31,31,41],affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]},
    operativeExposureV1:{exteriorNormalRas:[0,0,1],
      preparedExposure:{duralOpening:{centerRasMm:centre,radiusMm:8,columnRuns:columns}},
      bodies:{dura:{hingeOriginMm:[15,7,20],centersMm:[blocker.toArray()]}}},
    physics:{brain:{declaration:{centerRasMm:target}}},slots:{}};
  const camera=microscopeCamera(exposureMicroscope(view));
  const ray=new THREE.Line3(new THREE.Vector3(...camera.target),new THREE.Vector3(...camera.position));
  assert.deepEqual(camera.target,target);
  assert(ray.closestPointToPoint(blocker,true,new THREE.Vector3()).distanceTo(blocker)>Math.sqrt(3)/2);
  const entry=ray.at((centre[2]-target[2])/(camera.position[2]-target[2]),new THREE.Vector3());
  const column=Math.round(entry.x)*31+Math.round(entry.y);
  assert(columns.some(([start,count])=>column>=start&&column<start+count));
});
function openedExposure(){
  const shape=[31,31,41],centre=[15,15,20],target=[15,15,14];
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const cell=(i,j,k)=>(i*shape[1]+j)*shape[2]+k;
  const cells=[];
  for(let i=7;i<=23;i++)for(let j=7;j<=23;j++){
    if((i-15)**2+(j-15)**2<=64)cells.push(cell(i,j,20));
  }
  return {
    scene:{shape,affine,resolutionMm:[1,1,1]},
    operativeExposureV1:{accessOpen:true,exteriorNormalRas:[0,0,1],bodies:{
      scalp:{cells:[cell(2,2,35),cell(28,28,35)],centersMm:[[2,2,35],[28,28,35]]},
      bone:{centersMm:[]},
      dura:{cells,hingeOriginMm:[15,7,20],centersMm:[[15,15,25]]},
    }},
    physics:{brain:{declaration:{centerRasMm:target}}},
    slots:{
      left:{inserted:true,active:false,position:[15,15,22],quaternion:[0,0,0,1],
        contactGeometry:[{a:[-6,0,0],b:[6,0,0],radiusMm:3.1,part:'working'}]},
      right:{inserted:true,active:true,position:[16,15,15],quaternion:[1,0,0,0],
        contactGeometry:[{a:[0,0,-40],b:[0,0,0],radiusMm:.5,part:'shaft'},
          {a:[0,0,0],b:[0,0,0],radiusMm:1,part:'working'}]},
    },
    centre,
  };
}

test('framing an opened field sees the working column through the aperture from beside the inserted tools',()=>{
  const view=openedExposure(),optics=exposureMicroscope(view),frame=microscopeCamera(optics);
  const target=new THREE.Vector3(...frame.target),eye=new THREE.Vector3(...frame.position);
  assert(validMicroscopeSettings(optics));
  assert.deepEqual(frame.target,view.physics.brain.declaration.centerRasMm);
  const ray=new THREE.Ray(target,eye.clone().sub(target).normalize());
  const entry=ray.at((view.centre[2]-target.z)/ray.direction.z,new THREE.Vector3());
  assert(view.operativeExposureV1.bodies.dura.cells.includes((Math.round(entry.x)*31+Math.round(entry.y))*41+20));
  assert(ray.distanceSqToPoint(new THREE.Vector3(15,15,25))>3/4);
  assert(ray.distanceSqToSegment(new THREE.Vector3(9,15,22),new THREE.Vector3(21,15,22))>3.1**2);
  assert(ray.distanceSqToSegment(new THREE.Vector3(16,15,15),new THREE.Vector3(16,15,55))>.5**2);
  for(const aspect of [479/600,712/778]){
    const camera=new THREE.PerspectiveCamera(microscopeFov(optics),aspect,1,1000);
    camera.position.copy(eye);camera.up.set(...frame.up);camera.lookAt(target);camera.updateMatrixWorld(true);
    for(const point of [view.centre,view.slots.right.position,[9,15,20],[21,15,20],[15,9,20],[15,21,20]]){
      const projected=new THREE.Vector3(...point).project(camera);
      assert(Math.abs(projected.x)<1&&Math.abs(projected.y)<1&&Math.abs(projected.z)<1);
    }
  }
});

test('procedural framing preserves earlier phases and saved optics and can focus the active tip without a patch',()=>{
  const view=openedExposure();
  const opening=view.operativeExposureV1;
  const early={...view,operativeExposureV1:{...opening,accessOpen:false}};
  const legacy=exposureMicroscope(early);
  assert.equal(legacy.angleDeg,18);
  assert.deepEqual(exposureMicroscope({...view,slots:{}}),legacy);
  const explicit={operativeView:'surgeon',microscope:optical,camera:microscopeCamera(optical)};
  assert.strictEqual(defaultSurgeonView(view,explicit),explicit);
  assert.deepEqual(defaultSurgeonView(view,{microscope:optical}).camera,explicit.camera);
  assert.deepEqual(exposureMicroscope({...view,physics:undefined}).target,view.slots.right.position);

  // Releasing the working tool leaves it in the field. The opening still
  // frames the work site and considers both accepted tools as occluders.
  view.slots.right.active=false;
  const released=exposureMicroscope(view);
  assert.deepEqual(released.target,view.physics.brain.declaration.centerRasMm);
  assert.notDeepEqual(released,legacy);
});

test('prepared scalp overview fits the head beyond the source grid in compact and wide panes',()=>{
  const view={scene:{shape:[151,131,187],affine:[[1,0,0,-75],[0,1,0,-65],[0,0,1,-100],[0,0,0,1]]},
    operativeExposureV1:{exteriorNormalRas:[.6,0,.8],preparedExposure:{}}};
  const source={shape:[181,181,241],affine:[[1,0,0,-90],[0,1,0,-75],[0,0,1,-150],[0,0,0,1]],frame:'LPS'};
  const scalp=[[-105,-120,-158],[98,102,105]];
  for(const aspect of [.65,1.35]){
    const frame=exposureOverviewCamera(view,34,aspect,source,scalp);
    const camera=new THREE.PerspectiveCamera(34,aspect,1,2000);
    camera.position.set(...frame.position);camera.up.set(...frame.up);
    camera.lookAt(new THREE.Vector3(...frame.target));camera.updateMatrixWorld(true);
    for(const x of [-105,98])for(const y of [-120,102])for(const z of [-158,105]){
      const p=new THREE.Vector3(x,y,z).project(camera);
      assert(Math.abs(p.x)<1&&Math.abs(p.y)<1&&Math.abs(p.z)<1);
    }
  }
});
test('revised tool working meshes use accepted capsules; jaws never invent a close/release cycle',()=>{
  const slot={instrument:'bipolar_forceps',position:[1,2,3],quaternion:[0,0,0,1],active:true,parameters:{jawOpeningMm:4},contactGeometry:[{a:[-2,0,-2],b:[-2,0,0],radiusMm:.35,part:'working'},{a:[2,0,-2],b:[2,0,0],radiusMm:.35,part:'working'}]};
  const tool={id:slot.instrument,radiusMm:1,shaftRadiusMm:.5,workingLengthMm:40};
  const mesh=surgicalToolMesh(tool,slot);mesh.updateMatrixWorld(true);const before=new THREE.Box3().setFromObject(mesh);
  updateSurgicalToolAnimation(mesh,2,.5);mesh.updateMatrixWorld(true);const after=new THREE.Box3().setFromObject(mesh);
  assert.deepEqual(after.min.toArray(),before.min.toArray());assert.deepEqual(after.max.toArray(),before.max.toArray());
  assert(Math.abs(after.min.x-(1-2-.35))<1e-6);assert(Math.abs(after.max.z-(3+.35))<1e-6);
  assert.deepEqual(mesh.position.toArray(),slot.position);
});

test('a new rehearsal focuses the source when parked, or the accepted working tip once',()=>{
  const parked={position:[-6,0,-50],quaternion:[0,0,0,1],inserted:false};
  const view={slots:{left:parked},scene:{shape:[5,7,9],affine:[[1,0,0,39],[0,2,0,5],[0,0,1,-17],[0,0,0,1]]}};
  const target=[41,9,-12];
  const scene=defaultSurgeonView(view,{});
  assert.deepEqual(scene.microscope.target,[41,11,-13]);
  const focused=defaultSurgeonView(view,{},target);
  assert.equal(focused.operativeView,'surgeon');
  assert.deepEqual(focused.camera.target,target);
  assert(validMicroscopeSettings(focused.microscope));
  view.slots.right={...parked,position:[42,8,-10],active:true,inserted:true};
  assert.strictEqual(defaultSurgeonView(view,focused),focused);
  const fresh=defaultSurgeonView(view,{},target);
  assert.deepEqual(fresh.microscope.target,view.slots.right.position);
  assert.equal(fresh.microscope.inspectionCutaway,false);
  const saved={operativeView:'external',camera:focused.camera};
  assert.strictEqual(defaultSurgeonView(view,saved),saved);
});
