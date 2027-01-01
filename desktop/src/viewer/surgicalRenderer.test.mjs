import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
import * as THREE from 'three';
let server,cache,VolumeRenderer,interactionOnlyChange,registerModeledAnatomy,prepareSurface,packAnatomyLabels,IncrementalSurfaceEngine,LabelTextureUpdates,retainSurface,cachedSurface,surgicalFlowGroup,updateSurgicalFlowAnimation,surgicalToolMesh,updateSurgicalToolAnimation;
before(async()=>{
  cache=await fs.mkdtemp(path.join(os.tmpdir(),'surgical-renderer-'));
  server=await createServer({root:fileURLToPath(new URL('../../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom',plugins:[{
    name:'test-conditioning-calls',enforce:'pre',transform(code,id){
      if(!id.endsWith('/surfaceSmoothing.ts'))return;
      const signature='export function fairIndexedSurface(points:Float32Array,indices:Uint32Array,affine:Affine,kind?:string,limits?:Float64Array,audit?:SurfaceIntersectionAudit,filter?:SurfacePolynomialFilter){';
      assert(code.includes(signature),'conditioning call instrumentation must match the actual implementation');
      return code.replace(signature,signature+'\nglobalThis.__resectionLabConditioningCalls=(globalThis.__resectionLabConditioningCalls??0)+1;');
    }
  }]});
  ({VolumeRenderer,interactionOnlyChange}=await server.ssrLoadModule('/src/viewer/VolumeRenderer.ts'));
  ({surgicalFlowGroup,updateSurgicalFlowAnimation}=await server.ssrLoadModule('/src/viewer/surgicalFlowGeometry.ts'));
  ({surgicalToolMesh,updateSurgicalToolAnimation}=await server.ssrLoadModule('/src/viewer/surgicalGeometry.ts'));
  ({registerModeledAnatomy}=await server.ssrLoadModule('/src/viewer/modeledAnatomy.ts'));
  ({prepareSurface}=await server.ssrLoadModule('/src/viewer/prepareSurface.ts'));
  ({packAnatomyLabels}=await server.ssrLoadModule('/src/viewer/labelPacking.ts'));
  ({IncrementalSurfaceEngine}=await server.ssrLoadModule('/src/viewer/incrementalSurface.ts'));
  ({LabelTextureUpdates}=await server.ssrLoadModule('/src/viewer/labelTextureUpdates.ts'));
  ({retainSurface,cachedSurface}=await server.ssrLoadModule('/src/viewer/surfaceCache.ts'));
});
after(async()=>{await server?.close();delete globalThis.__resectionLabConditioningCalls;if(cache)await fs.rm(cache,{recursive:true,force:true});});
const tool=id=>({id,radiusMm:2,shaftRadiusMm:.5,workingLengthMm:40});
const slot=id=>({instrument:id,active:false,parameters:{jawOpeningMm:3},position:[1,2,3],quaternion:[0,0,0,1]});
function interaction(){return {view:{stateId:'accepted',scene:{shape:[3,3,3],resolutionMm:[1,1,1],affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]},
  slots:{left:slot('cusa'),right:slot('micro_scissors')},catalog:[tool('cusa'),tool('micro_scissors')],moved:[],removed:[],contact:[13],cuts:[],thermal:{},fluid:{},history:[]},
  pose:{position:[1,2,3],quaternion:[0,0,0,1]},path:[],parameters:{jawOpeningMm:3},selectedSlot:'left',mode:'navigate',onPose(){},onStroke(){}};}
function renderer(){const r=Object.create(VolumeRenderer.prototype);Object.assign(r,{scene:new THREE.Scene(),camera:new THREE.PerspectiveCamera(),surgicalGroup:null,surgicalGhost:new THREE.Group(),surgicalGhostKey:null,
  surgicalGhostOffset:new THREE.Vector3(),surgicalGizmo:{attach(){},detach(){},setMode(){},setSize(){}},surgicalSlots:new Map(),surgicalEffects:null,surgicalEffectsView:null,surgicalPath:null,surgicalPathSource:null,
  displayWork:{surgicalUpdates:0,toolBuilds:0,effectBuilds:0,pathBufferBuilds:0,ghostOnlyUpdates:0,acceptedPoseUpdates:0,admissionSlices:0},controls:{enabled:true,target:new THREE.Vector3()},requestRender(){}});return r;}
test('the first native publication opens the light baseline without camera movement',()=>{
  const r=renderer(),input=interaction();
  r.camera.position.set(0,0,160);
  r.operativeLight=new THREE.DirectionalLight();r.operativeLight.castShadow=true;
  r.workspaceSettings={operativeView:'surgeon',microscope:{fieldMm:23}};
  r.microscopeOpening=()=>undefined;
  r.updateOperativeLight();
  const direction=()=>r.operativeLight.position.angleTo(r.camera.position)*180/Math.PI;
  assert.ok(direction()<1);
  r.surgicalInteraction=input;
  input.view.nativeWorldV1={};
  r.fitOperativeShadowCamera();
  assert.ok(Math.abs(direction()-6.56634)<.001);
  r.workspaceSettings.microscope.fieldMm=60;
  r.updateOperativeLight();
  assert.ok(Math.abs(direction()-6.56634)<.001);
  r.surgicalInteraction=undefined;
  r.fitOperativeShadowCamera();
  assert.ok(direction()<1.1);
  r.operativeLight.dispose();
});

test('declared exact Q1 body hides only represented rounded anatomy, restores it on exit and leaves source masks intact',()=>{
  const r=renderer(),input=interaction(),mask=Uint8Array.from({length:27},(_,i)=>i===13?1:0),other=Uint8Array.from({length:27},(_,i)=>i===5?1:0);
  r.volume={shape:[3,3,3],compartments:[{name:'body',mask},{name:'other',mask:other}]};r.surfaces=new Map([['body',new THREE.Mesh()],['other',new THREE.Mesh()]]);r.visible={};
  input.view.planarBladeManeuver={contactSurface:{positionsMm:[[1,1,1],[2,1,1],[1,2,1]],triangles:[[0,1,2]],sourceIds:[13]}};
  const bytes=[...mask];r.setSurgical(input);assert.equal(r.surfaces.get('body').visible,false);assert.equal(r.surfaces.get('other').visible,true);assert(r.surgicalEffects.getObjectByName('effect:planar-blade-q1-surface'));assert.deepEqual([...mask],bytes);
  r.setSurgical({...input,view:{...input.view,planarBladeManeuver:undefined}});assert.equal(r.surfaces.get('body').visible,true);assert.equal(r.surgicalEffects.getObjectByName('effect:planar-blade-q1-surface'),undefined);assert.deepEqual([...mask],bytes);
});
test('while a cut is inspected the instrument that holds tissue stays drawn, one that holds nothing does not, and all come back',()=>{
  const r=renderer(),input=interaction(),view=grip=>({...input.view,metrics:{},episodeDisplay:{episodeId:'e',revision:1,stale:[],fieldRevisions:{},slotGeometryPending:[],hands:{left:{grip,held:false},right:{grip:false,held:false}}}});
  r.panes={anatomy:{clientWidth:100,clientHeight:100,dataset:{}}};
  const drawn=()=>['left','right'].map(name=>r.surgicalGroup.visible&&r.surgicalSlots.get(name).group.visible);
  r.setSurgical({...input,view:view(true)});assert.deepEqual(drawn(),[true,true]);
  r.setInstrumentsHidden(true);assert.deepEqual(drawn(),[true,false]);
  r.setSurgical({...input,view:view(true)});assert.deepEqual(drawn(),[true,false],'a new state keeps it so');
  r.setSurgical({...input,view:view(false)});assert.deepEqual(drawn(),[false,false],'the hold is gone');
  r.setInstrumentsHidden(false);assert.deepEqual(drawn(),[true,true]);
});
test('pose-only rehearsal edits retain all accepted geometry and only transform the resident ghost',()=>{
  const r=renderer(),input=interaction(),before=structuredClone(input.view);r.setSurgical(input);
  const accepted=r.surgicalGroup.children.slice(),ghost=r.surgicalGhost.children[0],counts={...r.displayWork};
  const geometries=[];r.surgicalGroup.traverse(o=>{if(o.geometry)geometries.push(o.geometry);});ghost.traverse(o=>{if(o.geometry)geometries.push(o.geometry);});
  let disposed=0;geometries.forEach(g=>g.addEventListener('dispose',()=>disposed++));
  for(let i=0;i<100;i++)r.setSurgical({...input,pose:{position:[i/2,3,4],quaternion:[0,0,1,0]}});
  assert.deepEqual(r.surgicalGroup.children,accepted);assert.equal(r.surgicalGhost.children[0],ghost);assert.equal(disposed,0);
  assert.equal(r.displayWork.toolBuilds,counts.toolBuilds);assert.equal(r.displayWork.effectBuilds,counts.effectBuilds);assert.equal(r.displayWork.pathBufferBuilds,0);
  assert.deepEqual(r.surgicalGhost.position.toArray(),[49.5,3,4]);assert.deepEqual(r.surgicalGhost.quaternion.toArray(),[0,0,1,0]);assert.deepEqual(input.view,before);
});
test('activation updates material and recorded transform; parameter and tool exchange rebuild only affected instrument',()=>{
  const r=renderer(),input=interaction();r.setSurgical(input);const left=r.surgicalSlots.get('left').group,right=r.surgicalSlots.get('right').group,ghost=r.surgicalGhost.children[0];
  const view={...input.view,slots:{...input.view.slots,left:{...input.view.slots.left,active:true,position:[4,5,6]}}};
  r.setSurgical({...input,view});assert.equal(r.surgicalSlots.get('left').group,left);assert.equal(r.surgicalSlots.get('right').group,right);
  assert.equal(left.userData.surgicalAccent.color.getHexString(),'e0b35d');assert.deepEqual(left.position.toArray(),[4,5,6]);
  r.setSurgical({...input,view,parameters:{radiusMm:3}});assert.notEqual(r.surgicalGhost.children[0],ghost);assert.equal(r.surgicalSlots.get('left').group,left);
  r.setSurgical({...input,view,selectedSlot:'right'});assert.equal(r.surgicalGhost.children[0].name,'instrument:micro_scissors');assert.equal(r.surgicalSlots.get('right').group,right);
});
test('scene navigation pointer uses accepted capsules and stays hidden when withdrawn from the operative field',()=>{
  const r=renderer(),input=interaction(),id='navigation_pointer';
  const pointer={...tool(id),radiusMm:1};
  const contactGeometry=[
    {a:[0,0,-40],b:[0,0,-2],radiusMm:.5,part:'shaft'},
    {a:[0,0,-2],b:[0,0,0],radiusMm:1,part:'working'},
  ];
  const accepted={...slot(id),inserted:true,contactGeometry,quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]};
  const view={...input.view,navigationV1:{instrument:pointer},slots:{...input.view.slots,right:accepted}};
  const before=structuredClone(view);
  r.setSurgical({...input,view,selectedSlot:'right',insertedInstrumentsOnly:true,readOnly:true});
  const mesh=r.surgicalSlots.get('right').group;
  assert.equal(mesh.name,'instrument:'+id);
  assert.equal(mesh.userData.physicsContactGeometry,true);
  assert.deepEqual(mesh.position.toArray(),accepted.position);
  assert.deepEqual(mesh.quaternion.toArray(),accepted.quaternion);
  mesh.updateMatrixWorld(true);
  for(const envelope of contactGeometry){
    const capsule=mesh.getObjectByName('instrument:'+envelope.part).children[0];
    const a=new THREE.Vector3(...envelope.a),b=new THREE.Vector3(...envelope.b);
    assert.equal(capsule.geometry.parameters.radius,envelope.radiusMm);
    assert.equal(capsule.geometry.parameters.height,a.distanceTo(b));
    assert(capsule.getWorldPosition(new THREE.Vector3()).distanceTo(mesh.localToWorld(a.lerp(b,.5)))<1e-9);
    assert.equal(capsule.material.depthTest,true);
  }
  assert.equal(r.surgicalGhost.visible,false);
  assert.equal(r.surgicalGhost.children[0].name,'instrument:'+id);
  assert.deepEqual(view,before);
  r.setSurgical({...input,view:{...view,navigationV1:undefined},insertedInstrumentsOnly:true,readOnly:true});
  assert.equal(r.surgicalSlots.has('right'),false);
  const withdrawn={...view,slots:{...view.slots,right:{...accepted,inserted:false}}};
  r.setSurgical({...input,view:withdrawn,insertedInstrumentsOnly:true,readOnly:true});
  assert.equal(r.surgicalSlots.has('right'),false);
});
test('the navigation ball has one distal pole at the accepted tip after rotation',()=>{
  const r=renderer(),input=interaction(),id='navigation_pointer',zero=[0,0,0];
  const parts=[
    {a0:[0,0,-40],b0:[0,0,-1.25],a1:zero,b1:zero,radius:.5,role:'shaft',form:'shaft'},
    {a0:[0,0,-1.25],b0:[0,0,-1.25],a1:zero,b1:zero,radius:1.25,role:'working',form:'probe-tip'},
  ];
  const pointer={...tool(id),radiusMm:1.25,assembly:{instrument:id,profileId:id,parts}};
  const accepted={...slot(id),inserted:true,quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]};
  const view={...input.view,navigationV1:{instrument:pointer},slots:{...input.view.slots,right:accepted}};
  r.setSurgical({...input,view,selectedSlot:'right',insertedInstrumentsOnly:true,readOnly:true});
  const mesh=r.surgicalSlots.get('right').group;
  mesh.updateMatrixWorld(true);
  const pole=new THREE.Vector3(...accepted.position),centre=pole.clone().add(new THREE.Vector3(-1.25,0,0));
  let nearest=Infinity,outer=0;
  mesh.traverse(m=>{
    if(!m.isMesh)return;
    const v=m.geometry.attributes.position;
    for(let i=0;i<v.count;i++){
      const p=new THREE.Vector3().fromBufferAttribute(v,i).applyMatrix4(m.matrixWorld);
      nearest=Math.min(nearest,p.distanceTo(pole));
      if(p.x>centre.x)outer=Math.max(outer,p.distanceTo(centre));
    }
  });
  assert.ok(nearest<1e-6 && Math.abs(outer-1.25)<1e-6);
});
test('observed effective activation colors both tools without mutating latched state and hides the editable ghost',()=>{
  const r=renderer(),input=interaction(),before=structuredClone(input.view);
  r.setSurgical({...input,readOnly:true,effectiveActivation:{left:true,right:false}});
  assert.equal(r.surgicalSlots.get('left').group.userData.surgicalAccent.color.getHexString(),'e0b35d');
  assert.equal(r.surgicalSlots.get('right').group.userData.surgicalAccent.color.getHexString(),'41677a');
  assert.equal(r.surgicalGhost.visible,false);assert.deepEqual(input.view,before);
  r.setSurgical(input);assert.equal(r.surgicalGhost.visible,true);
  assert.equal(r.surgicalSlots.get('left').group.userData.surgicalAccent.color.getHexString(),'41677a');
});
test('settled practice shows only the accepted tool in external and microscope views, preserving explicit edit handles',()=>{
  const r=renderer(),input={...interaction(),practiceHud:{episodeId:'practice'}};
  for(const operativeView of ['external','surgeon']){
    r.workspaceSettings={operativeView};
    for(const [mode,visible] of [['navigate',false],['translate',true],['rotate',true],['draw',true]]){
      r.setSurgical({...input,mode});
      assert.equal(r.surgicalGhost.visible,visible);
      assert.equal(r.surgicalSlots.get('left').group.visible,true);
    }
  }
});
test('draw path grows a reusable bounded-capacity buffer, hides on cancel and releases recorded state on exit',()=>{
  const r=renderer(),input=interaction();r.setSurgical(input);
  const path=Array.from({length:3},(_,i)=>({position:[i,2,3],quaternion:[0,0,0,1]}));r.setSurgical({...input,path});const line=r.surgicalPath,geometry=line.geometry;
  r.setSurgical({...input,path:[...path,{position:[9,8,7],quaternion:[0,0,0,1]}]});assert.equal(r.surgicalPath,line);assert.equal(line.geometry,geometry);
  assert.deepEqual([...geometry.attributes.position.array.slice(9,12)],[9,8,7]);assert.equal(geometry.drawRange.count,4);assert.equal(r.displayWork.pathBufferBuilds,1);
  r.setSurgical({...input,path:[]});assert.equal(line.visible,false);r.setSurgical(null);assert.equal(r.surgicalGroup.children.length,0);assert.equal(r.surgicalSlots.size,0);assert.equal(r.surgicalGhost.visible,false);
});
test('repeated accepted effect changes dispose point buffers and materials as well as meshes and lines',()=>{
  const r=renderer(),input=interaction();let created=0,disposed=0,materialsDisposed=0;
  for(let i=0;i<100;i++){
    const view={...input.view,stateId:'state-'+i,thermal:{13:i+1},fluid:{14:1},debris:{15:1}};
    r.setSurgical({...input,view});
    r.surgicalEffects.traverse(object=>{if(object instanceof THREE.Points){
      created++;let released=false;object.geometry.addEventListener('dispose',()=>{assert(!released);released=true;disposed++;});
      object.material.addEventListener('dispose',()=>materialsDisposed++);
    }});
    const current=r.surgicalEffects.children.filter(object=>object instanceof THREE.Points).length;
    assert.equal(created-disposed,current);
  }
  r.setSurgical(null);assert.equal(disposed,created);assert.equal(materialsDisposed,created);
});
function flowInteraction(){
  const input=interaction(),hash=c=>'sha256:'+c.repeat(64);
  input.view.stateId=hash('a');input.view.scene.sceneId=hash('b');input.view.metrics={elapsedSeconds:.2};
  input.view.scene.affine=[[-2,0,0,10],[0,3,0,20],[0,0,4,30],[0,0,0,1]];
  input.recordedFrame={branchId:'main',position:2,frameIndex:1};
  input.flowDisplay={schema:'resectionlab.recorded-field-transfers.v1',sceneId:hash('b'),actionIndex:2,frameIndex:1,beforeStateId:hash('c'),stateId:hash('a'),startSeconds:0,endSeconds:.2,truncated:false,operations:[
    {kind:'transfer',field:'fluid',provenance:'mixed',fromCell:13,toCell:14,volumeMm3:.5,startSeconds:0,endSeconds:.1},
    {kind:'uptake',field:'debris',provenance:'debris',fromCell:12,toCell:null,volumeMm3:.25,startSeconds:.1,endSeconds:.2},
  ]};return input;
}
test('recorded arrows follow the scene affine and stay local for uptake; visual size does not encode volume',()=>{
  const input=flowInteraction(),before=structuredClone(input.view),group=surgicalFlowGroup(input.view,input.flowDisplay);
  const [shaft,head,local]=group.children,m=new THREE.Matrix4();assert.equal(group.children.length,4);assert(group.children.every(o=>o.isInstancedMesh));
  shaft.getMatrixAt(0,m);const tail=new THREE.Vector3(0,-.5,0).applyMatrix4(m);assert(tail.distanceTo(new THREE.Vector3(8,23,34))<1e-6);
  head.getMatrixAt(0,m);const tip=new THREE.Vector3(0,.5,0).applyMatrix4(m);assert(tip.distanceTo(new THREE.Vector3(8,23,38))<1e-6);
  local.getMatrixAt(0,m);assert.deepEqual(new THREE.Vector3().setFromMatrixPosition(m).toArray(),[8,23,30]);
  assert.equal(local.count,1);assert.equal(shaft.count,1);assert.equal(head.count,1);
  const changed=structuredClone(input.flowDisplay);changed.operations[0].volumeMm3=900;const second=surgicalFlowGroup(input.view,changed);
  for(let i=0;i<3;i++)assert.deepEqual(second.children[i].instanceMatrix.array,group.children[i].instanceMatrix.array);
  assert.deepEqual(input.view,before);
  const unlocated=structuredClone(input.flowDisplay);unlocated.operations=[{...unlocated.operations[0],kind:'escape',fromCell:null,toCell:null}];
  const escaped=surgicalFlowGroup(input.view,unlocated);assert.equal(escaped.children.length,0,'off-grid escape has no invented location');
  const hits=[];group.children.forEach(o=>o.raycast(null,hits));assert.deepEqual(hits,[]);
  for(const g of [group,second])g.traverse(o=>{if(o.isMesh){o.geometry.dispose();o.material.dispose();o.dispose();}});
});

test('ledger droplets retain source positions, quantities and bounded lifetimes without per-frame buffer writes',()=>{
  const input=flowInteraction(),before=structuredClone({view:input.view,flowDisplay:input.flowDisplay}),flow=input.flowDisplay;
  flow.operations.push({kind:'deposit',field:'fluid',provenance:'wound',fromCell:null,toCell:10,volumeMm3:.08,startSeconds:.1,endSeconds:.2});
  const group=surgicalFlowGroup(input.view,flow),droplets=group.getObjectByName('flow:ledger-droplets');
  assert.equal(droplets.count,3);assert.equal(droplets.visible,false);assert.equal(droplets.material.depthTest,false);
  const matrix=new THREE.Matrix4();droplets.getMatrixAt(2,matrix);assert.deepEqual(new THREE.Vector3().setFromMatrixPosition(matrix).toArray(),[8,20,34]);
  assert.deepEqual([...droplets.geometry.attributes.operationDelta.array],[0,0,4,0,0,0,0,0,0]);
  assert.deepEqual([...droplets.geometry.attributes.operationKind.array],[0,2,1]);
  for(const [i,op] of flow.operations.entries())assert(Math.abs((4*Math.PI/3)*(droplets.geometry.attributes.operationRadius.getX(i)/3)**3-op.volumeMm3)<1e-6);
  const positions=droplets.instanceMatrix.array.slice(),version=droplets.instanceMatrix.version;
  const shader={uniforms:{},vertexShader:'#include <begin_vertex>'};droplets.material.onBeforeCompile(shader);
  assert(shader.vertexShader.includes('operationDelta*p'));assert(shader.vertexShader.includes('1.0-step(operationTimes.y,recordedFlowTime)'));
  assert.equal(updateSurgicalFlowAnimation(group,.05),true);assert.equal(shader.uniforms.recordedFlowTime.value,.05);assert.equal(droplets.visible,true);
  assert.equal(updateSurgicalFlowAnimation(group,.2),false);assert.equal(droplets.visible,false);
  assert.equal(updateSurgicalFlowAnimation(group,null),false);assert.equal(shader.uniforms.recordedFlowTime.value,-1);
  assert.deepEqual(droplets.instanceMatrix.array,positions);assert.equal(droplets.instanceMatrix.version,version);
  assert.deepEqual(input.view,before.view);assert.equal(flow.operations[0].volumeMm3,before.flowDisplay.operations[0].volumeMm3);
});
test('retrospective animation never replays on pause, resume, pose edits or scrub without playback',()=>{
  const r=renderer(),input=flowInteraction();input.playbackDisplay={playing:true,speed:.25,startSeconds:0,endSeconds:.2};input.effectiveActivation={left:true,right:true};
  r.setSurgical(input);const animation=r.surgicalAnimation,group=r.surgicalFlow;
  assert(animation);assert.equal(r.advanceSurgicalAnimation(animation.startedAt+400),true);
  assert.equal(group.getObjectByName('flow:ledger-droplets').visible,true);
  r.setSurgical({...input,pose:{...input.pose,position:[5,6,7]}});assert.equal(r.surgicalAnimation,animation);
  assert.deepEqual(r.surgicalSlots.get('left').group.position.toArray(),input.view.slots.left.position);
  r.setSurgical({...input,playbackDisplay:{...input.playbackDisplay,playing:false}});assert.equal(r.advanceSurgicalAnimation(animation.startedAt+500),false);
  assert.equal(group.getObjectByName('flow:ledger-droplets').visible,false);
  r.setSurgical(input);assert.equal(r.surgicalAnimation,null,'resuming does not fabricate another occurrence of a prior interval');
  r.setSurgical({...input,recordedFrame:{...input.recordedFrame,branchId:'other'},playbackDisplay:{...input.playbackDisplay,playing:false}});assert.equal(r.surgicalAnimation,null);
  r.setSurgical({...input,flowDisplay:undefined,playbackDisplay:undefined});assert.equal(r.surgicalFlow,null);assert.equal(r.advanceSurgicalAnimation(performance.now()),false);
});
test('working-part animation respects explicit activation and leaves recorded root poses exact',()=>{
  for(const id of ['micro_scissors','dural_scissors','bipolar_forceps','tumor_forceps','bone_flap_holder','membrane_forceps']){
    const recorded={...slot(id),active:true},group=surgicalToolMesh(tool(id),recorded),jaws=group.children.filter(o=>typeof o.userData.jawBaseX==='number');
    assert.equal(jaws.length,2);const exact=jaws.map(o=>o.position.x),pose=group.matrix.clone();
    updateSurgicalToolAnimation(group,.1,.5);assert(jaws.every((o,i)=>Math.abs(o.position.x)<Math.abs(exact[i])));assert(group.matrix.equals(pose));assert.deepEqual(group.position.toArray(),recorded.position);
    updateSurgicalToolAnimation(group,null,null);assert.deepEqual(jaws.map(o=>o.position.x),exact);
    group.userData.effectiveActive=false;updateSurgicalToolAnimation(group,.1,.5);assert.deepEqual(jaws.map(o=>o.position.x),exact);
  }
  const drill=surgicalToolMesh(tool('cranial_drill'),{...slot('cranial_drill'),active:true,parameters:{rpm:60}}),bit=drill.getObjectByName('instrument:drill-bit');
  updateSurgicalToolAnimation(drill,.25,.5);assert(Math.abs(bit.rotation.z-Math.PI/2)<1e-9);
  updateSurgicalToolAnimation(drill,null,null);assert.equal(bit.rotation.z,0);
  delete drill.userData.recordedRpm;updateSurgicalToolAnimation(drill,.25,.5);assert.equal(bit.rotation.z,0,'missing RPM has no inferred spin');
});
for(const id of ['bone_flap_holder','membrane_forceps'])test(`stock ${id} shares generic forceps while native contact capsules remain exact during playback`,()=>{
  const holder={id,name:'Bone flap holder',category:'Bone',geometry:'forceps',materials:['bone'],effect:'grasp',radiusMm:1.5,shaftRadiusMm:.5,workingLengthMm:40};
  const recorded={...slot(holder.id),active:true,parameters:{radiusMm:1.5,depthMm:2,jawOpeningMm:.35},quaternion:[0,0,1,0]};
  const before=structuredClone(recorded),signature=group=>{group.updateMatrixWorld(true);const meshes=[];group.traverse(o=>{if(o.isMesh)meshes.push([o.geometry.type,o.geometry.parameters,o.matrixWorld.toArray()]);});return meshes;};
  for(const ghost of [false,true]){
    const mesh=surgicalToolMesh(holder,recorded,ghost),reference=surgicalToolMesh({...holder,id:'tumor_forceps'},{...recorded,instrument:'tumor_forceps'},ghost);
    assert.equal(mesh.name,'instrument:'+id);assert.deepEqual(signature(mesh),signature(reference));
    assert.deepEqual(mesh.position.toArray(),recorded.position);assert.deepEqual(mesh.quaternion.toArray(),recorded.quaternion);
    assert.deepEqual(mesh.children.filter(o=>typeof o.userData.jawBaseX==='number').map(o=>o.position.x),[-.175,.175]);
    for(const group of [mesh,reference])group.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
  }
  const contactGeometry=[{a:[0,0,-40],b:[0,0,-2],radiusMm:.5,part:'shaft'},...[-1,1].map(sign=>({a:[sign*.175,0,-2],b:[sign*.175,0,0],radiusMm:.35,part:'working'}))];
  const accepted={...recorded,contactGeometry},mesh=surgicalToolMesh(holder,accepted),nativeBefore=structuredClone(accepted);
  assert.equal(mesh.userData.physicsContactGeometry,true);assert.equal(mesh.children.length,3);
  for(const [index,part] of mesh.children.entries()){
    const capsule=part.children[0],envelope=contactGeometry[index];assert.equal(capsule.geometry.type,'CapsuleGeometry');
    assert.equal(capsule.geometry.parameters.radius,envelope.radiusMm);assert.equal(capsule.geometry.parameters.height,index===0?38:2);
    assert.deepEqual(capsule.position.toArray(),index===0?[0,0,-21]:[index===1?-.175:.175,0,-1]);
  }
  const exact=signature(mesh);updateSurgicalToolAnimation(mesh,.1,.5);assert.deepEqual(signature(mesh),exact,'Recorded native contact geometry does not acquire illustrative jaw closure');
  assert.deepEqual(accepted,nativeBefore);assert.deepEqual(recorded,before);
  mesh.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
});
test('resident recorded transfers retain buffers on pose edits, clear on preview/toggle and release instance allocations',()=>{
  const r=renderer(),input=flowInteraction();r.setSurgical(input);const group=r.surgicalFlow;let disposed=0,instances=0;
  group.traverse(o=>{if(o.isMesh){instances++;o.addEventListener('dispose',()=>disposed++);}});
  for(let i=0;i<10;i++)r.setSurgical({...input,pose:{...input.pose,position:[i,0,0]}});assert.equal(r.surgicalFlow,group);
  assert.throws(()=>r.setSurgical({...input,recordedFrame:{...input.recordedFrame,position:3}}),/demanded frame/);
  assert.equal(r.surgicalInteraction.view,input.view);assert.equal(r.surgicalFlow,group);
  r.setSurgical({...input,preview:input.view});assert.equal(r.surgicalFlow,null);assert.equal(disposed,instances);
  r.setSurgical(input);r.setSurgical({...input,flowDisplay:undefined});assert.equal(r.surgicalFlow,null);
  r.setSurgical(input);r.setSurgical(null);assert.equal(r.surgicalFlow,null);
});
test('3D cutaways clip field markers and transfers across replacement while complete instruments and paths stay visible',()=>{
  const r=renderer(),input=flowInteraction();
  input.view={...input.view,thermal:{13:30},fluid:{14:1},debris:{15:1},cutEdges:[[13,14]]};
  input.path=[{position:[1,2,3],quaternion:[0,0,0,1]},{position:[2,3,4],quaternion:[0,0,0,1]}];
  const before=structuredClone(input.view),axis=new THREE.Plane(new THREE.Vector3(1,0,0),-1),oblique=new THREE.Plane(new THREE.Vector3(0,1,1).normalize(),-2);
  r.clipPlane=axis;r.extraClipPlanes=[oblique];r.setSurgical(input);
  const fieldMaterials=()=>{const materials=[];for(const group of [r.surgicalEffects,r.surgicalFlow])group?.traverse(o=>{
    if(o.isMesh||o.isPoints||o.isLine)materials.push(...(Array.isArray(o.material)?o.material:[o.material]));
  });return materials;};
  assert(r.surgicalEffects.children.some(o=>o.isPoints));assert(r.surgicalEffects.children.some(o=>o.isLine));
  assert(r.surgicalEffects.children.some(o=>o.isMesh),'cut-face evidence exercises mesh clipping');
  assert(fieldMaterials().length>3);for(const m of fieldMaterials())assert.deepEqual(m.clippingPlanes,[oblique,axis]);
  const uncut=[];for(const group of [r.surgicalGhost,r.surgicalPath,...[...r.surgicalSlots.values()].map(s=>s.group)])group.traverse(o=>{
    if(o.material)uncut.push(...(Array.isArray(o.material)?o.material:[o.material]));
  });
  assert(uncut.length>0);assert(uncut.every(m=>m.clippingPlanes===null));
  const oldEffects=r.surgicalEffects;r.setSurgical({...input,view:{...input.view,thermal:{13:31}}});
  assert.notEqual(r.surgicalEffects,oldEffects);for(const m of fieldMaterials())assert.deepEqual(m.clippingPlanes,[oblique,axis]);
  const replacement=new THREE.Plane(new THREE.Vector3(0,0,1),-3);r.clipPlane=null;r.extraClipPlanes=[replacement];r.clipSurgicalFieldEffects();
  for(const m of fieldMaterials())assert.deepEqual(m.clippingPlanes,[replacement]);
  r.extraClipPlanes=[];r.clipSurgicalFieldEffects();for(const m of fieldMaterials())assert.deepEqual(m.clippingPlanes,[]);
  assert(uncut.every(m=>m.clippingPlanes===null));assert.deepEqual(input.view,before);r.setSurgical(null);
});
test('source-surface picking restores smoothed geometry and accepts the first hit inside every active clip plane',()=>{
  const r=Object.create(VolumeRenderer.prototype),source=new THREE.BufferGeometry(),smooth=new THREE.BufferGeometry(),mesh=new THREE.Mesh(smooth,new THREE.MeshBasicMaterial());
  const residual=new THREE.Mesh(smooth,new THREE.MeshBasicMaterial());residual.userData.replayGeometry={source};
  const hit=(x,y,z)=>({point:new THREE.Vector3(x,y,z)}),hits=[hit(1,-1,1),hit(-1,1,1),hit(2,3,4)];let observed=false;
  Object.assign(r,{panes:{anatomy:{getBoundingClientRect:()=>({left:0,top:0,width:100,height:100})}},camera:{},sourcePlane:{visible:false},anatomy:{visible:true},
    surfaces:new Map([['brain',mesh]]),surfaceGeometry:new Map([['brain',{source,smooth}]]),replayGroup:{children:[residual]},
    clipPlane:new THREE.Plane(new THREE.Vector3(1,0,0),0),extraClipPlanes:[new THREE.Plane(new THREE.Vector3(0,1,0),0)],
    pickRay:{setFromCamera(){},intersectObjects(objects){assert(objects.includes(mesh)&&objects.includes(residual));assert.equal(mesh.geometry,source);assert.equal(residual.geometry,source);observed=true;return hits;}}});
  assert.deepEqual(r.pick(50,50),[2,3,4]);assert(observed);assert.equal(mesh.geometry,smooth);assert.equal(residual.geometry,smooth);
  // Independent plane-distance comparator, retaining deeper hits after clipping.
  const expected=hits.find(h=>h.point.x>=0&&h.point.y>=0).point.toArray();assert.deepEqual(r.pick(50,50),expected);
});
test('an exposed lesion keeps its physical depth in either surface path and discloses its label in inspection',()=>{
  const r=Object.create(VolumeRenderer.prototype),camera=new THREE.PerspectiveCamera(30,1,.1,30);
  camera.position.z=8;camera.updateMatrixWorld();
  const plane=(name,z)=>{
    const mesh=new THREE.Mesh(new THREE.PlaneGeometry(4,4),new THREE.MeshStandardMaterial());
    mesh.userData.compartment=name;mesh.position.z=z;mesh.updateMatrixWorld();
    return mesh;
  };
  const rim=plane('Generated rim',2),pial=plane('Pial estimate',0);
  Object.assign(r,{panes:{anatomy:{getBoundingClientRect:()=>({left:0,top:0,width:100,height:100})}},camera,
    sourcePlane:{visible:false},anatomy:{visible:true},surfaceGeometry:new Map(),replayGroup:{children:[]},pickRay:new THREE.Raycaster(),
    volume:{syntheticLesionSignal:true,compartments:[{name:'Generated rim',kind:'tumor'},{name:'Pial estimate',kind:'soft_tissue'}]}});
  for(const source of [false,true]){
    const cellEvents=[];
    r.canvas={dispatchEvent(event){if(event.type==='anatomy-pick-cell')cellEvents.push(event.detail);}};
    r.surfaces=source?new Map():new Map([['Generated rim',rim],['Pial estimate',pial]]);
    rim.userData.sourceSurface=pial.userData.sourceSurface=source;
    r.sourceScene=source?{picks:[rim,pial],resolve:hit=>({cell:17,layer:hit.object.userData.compartment,point:hit.point.toArray()})}:undefined;
    let label;
    const pick=()=>r.pick(50,50,value=>{label=value;});
    r.workspaceSettings={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
    assert.deepEqual(pick(),[0,0,2]);assert.equal(label,null);
    r.pick(50,50);
    assert.deepEqual(cellEvents,[]);
    r.scenarioAudit=true;
    assert.deepEqual(pick(),[0,0,2]);assert.equal(label,'Generated rim');
    if(source)assert.equal(cellEvents.at(-1).cell,17);
    r.scenarioAudit=false;
    r.workspaceSettings.microscope.inspectionCutaway=true;
    assert.deepEqual(pick(),[0,0,2]);assert.equal(label,'Generated rim');
    r.workspaceSettings.microscope={tissueStyle:'operative'};
    r.volume.compartments[0].kind='vessel';
    assert.deepEqual(pick(),[0,0,2]);assert.equal(label,'Generated rim','eligible non-lesion material is unchanged');
    r.volume.compartments[0].kind='tumor';
  }
  r.volume.compartments=[];
  r.surgicalInteraction={view:{scene:{regions:[{name:'Generated rim',material:'tumor'}]}}};
  let event;
  r.canvas={dispatchEvent(e){if(e.type==='anatomy-pick-cell')event=e.detail;}};
  let layer;
  assert.deepEqual(r.pick(50,50,name=>{layer=name;}),[0,0,2]);
  assert.equal(layer,null);
  assert.equal(event,undefined);
  for(const mesh of [pial,rim]){mesh.geometry.dispose();mesh.material.dispose();}
});

test('graphics retry uses the cached recovery extension after the lost context stops exposing extensions',()=>{
  const r=Object.create(VolumeRenderer.prototype);let restored=0,ready=0,lookups=0;
  Object.assign(r,{disposed:false,graphicsRecovery:{restoreContext(){restored++}},renderer:{getContext:()=>({isContextLost:()=>true,getExtension(){lookups++;return null;}})},onGraphicsStatus:()=>ready++});
  r.retryGraphics();assert.equal(restored,1);assert.equal(lookups,0);assert.equal(ready,0);
  r.renderer={getContext:()=>({isContextLost:()=>false})};r.retryGraphics();assert.equal(ready,1);
});
test('source-plane picking follows visible box, oblique and primary cuts',()=>{
  const r=Object.create(VolumeRenderer.prototype),plane=new THREE.Mesh(),point=new THREE.Vector3(1,1,1);
  plane.material={uniforms:{uWorldToVoxel:{value:new THREE.Matrix4()}}};plane.visible=true;
  Object.assign(r,{panes:{anatomy:{getBoundingClientRect:()=>({left:0,top:0,width:100,height:100})}},camera:{},sourcePlane:plane,anatomy:{visible:false},surfaces:new Map(),surfaceGeometry:new Map(),replayGroup:{children:[]},
    volume:{shape:[2,2,2],mri:new Float32Array(8).fill(1)},clipPlane:null,extraClipPlanes:[new THREE.Plane(new THREE.Vector3(1,0,0),-2)],
    pickRay:{setFromCamera(){},intersectObjects(){return [{object:plane,point}];}}});
  assert.equal(r.pick(50,50),null);
  r.extraClipPlanes[0].constant=0;
  assert.deepEqual(r.pick(50,50),[1,1,1]);
  r.clipPlane=new THREE.Plane(new THREE.Vector3(1,0,0),-2);
  assert.equal(r.pick(50,50),null);
});
test('picking skips source-plane pixels discarded by the MRI shader and hidden zero-opacity surfaces',()=>{
  const r=Object.create(VolumeRenderer.prototype),plane=new THREE.Mesh(),source=new THREE.BufferGeometry(),mesh=new THREE.Mesh(source,new THREE.MeshBasicMaterial({opacity:1})),hidden=new THREE.Mesh(source,new THREE.MeshBasicMaterial({opacity:0}));
  plane.material={uniforms:{uWorldToVoxel:{value:new THREE.Matrix4()}}};plane.visible=true;
  const planeHit={object:plane,point:new THREE.Vector3(1,1,1)},deeper={object:mesh,point:new THREE.Vector3(1,1,0)};
  Object.assign(r,{panes:{anatomy:{getBoundingClientRect:()=>({left:0,top:0,width:100,height:100})}},camera:{},sourcePlane:plane,anatomy:{visible:true},
    surfaces:new Map([['source',mesh],['hidden',hidden]]),surfaceGeometry:new Map(),replayGroup:{children:[]},clipPlane:null,extraClipPlanes:[],
    volume:{shape:[3,3,3],mri:new Float32Array(27)},pickRay:{setFromCamera(){},intersectObjects(objects){assert(!objects.includes(hidden));return [planeHit,deeper];}}});
  assert.deepEqual(r.pick(50,50),deeper.point.toArray());r.volume.mri[13]=2;
  assert.deepEqual(r.pick(50,50),planeHit.point.toArray());planeHit.point.set(-.5,1,1);
  assert.deepEqual(r.pick(50,50),deeper.point.toArray());
  // The shader tolerates a tiny edge overhang, clamps before interpolation,
  // and samples x-major source memory rather than texture storage order.
  planeHit.point.set(-.00005,1,1);r.volume.mri.fill(0);r.volume.mri[4]=3;
  assert.deepEqual(r.pick(50,50),planeHit.point.toArray());
  planeHit.point.x=-.0002;assert.deepEqual(r.pick(50,50),deeper.point.toArray());
});
function modeledFixture(){
  const shape=[6,5,4],affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],count=120;
  const source={caseHash:'source',caseId:'source',shape,affine,frame:'RAS+',mri:new Float32Array(count),compartments:[
    {name:'brain',kind:'brain',color:'#aabbcc',mask:new Uint8Array(count).fill(1)},
    {name:'vessel',kind:'vessel',color:'#bb3344',mask:Uint8Array.from({length:count},(_,i)=>Number(i%20===0))}]};
  const r=Object.create(VolumeRenderer.prototype),packed=packAnatomyLabels(source),work={};
  r.vesselDepthSeparation={install(){}};
  const uniforms={uLabels:{value:null},uLayerCount:{value:2},uVisibleBits:{value:3},uLayerEnabled:{value:new Float32Array(128)},uLayerCodes:{value:Array.from({length:128},()=>new THREE.Vector2())}};
  for(const key of ['surgicalUpdates','toolBuilds','effectBuilds','pathBufferBuilds','sourceWorkerBuilds','replayWorkerBuilds','sourceRemeshedLayers','replayRemeshedLayers','workerInputCloneBytes','workerInputTransferBytes','workerResultTransferBytes','modelWorkerBuilds','modelRemeshedLayers','modelRemeshedChunks','modelCommits'])work[key]=0;
  Object.assign(r,{volume:source,affine,bounds:[[0,0,0],[5,4,3]],workspaceSettings:{},extraClipPlanes:[],clipPlane:null,surfaceSmoothing:true,visible:{},
    anatomy:new THREE.Group(),surfaces:new Map(),surfaceGeometry:new Map(),preparedSourceLayers:new Set(),retiredSurfaces:[],
    worker:{terminate(){}},sourceRemaining:0,sourceFailed:false,sourceSurfaceGeneration:0,modelWorker:null,modelWorkerStates:new Map(),modelIdentities:new WeakMap(),modelIdentityCounter:0,modelGeneration:0,modelStage:null,
    labelTexture:new THREE.Data3DTexture(packed.data,4,5,6),labelTextureUpdates:new LabelTextureUpdates(),renderer:{initTexture(){},copyTextureToTexture(){}},labelCodes:packed.codes,displayWork:work,canvas:{dispatchEvent(){}},onSurfaceStatus(){},onError(message){r.lastError=message;},
    materials:()=>[{uniforms}],
    scanVolume:{setLayers(){}},setWorkspaceSettings(){},setSurgical(value){r.installedInteraction=value;r.surgicalInteraction=value;},requestRender(){}});
  for(const layer of source.compartments){r.installSurface(layer,prepareSurface(layer.mask,shape,affine,layer.kind));r.preparedSourceLayers.add(layer.name);}
  const derive=removed=>{const mask=source.compartments[0].mask.slice();removed.forEach(i=>mask[i]=0);const volume={...source,displayIdentity:'modeled-'+removed.join(','),compartments:[{...source.compartments[0],mask},source.compartments[1]]};registerModeledAnatomy(source,volume,'mapping',removed);return volume;};
  return {r,source,derive,uniforms};
}
function submitPreparedState(r){if(r.modelStage?.ready)r.commitModelStage(r.modelStage);r.labelTextureUpdates?.sync(r.renderer,r.labelTexture);r.finishSurgicalFrame();}
function modelWorkerMock(){
  const previous=globalThis.Worker,workers=[];
  globalThis.Worker=class{queue=[];messages=[];engine=new IncrementalSurfaceEngine();constructor(){workers.push(this);}postMessage(value,transfer=[]){const copy=structuredClone(value,{transfer});this.messages.push(copy);this.queue.push(copy);}terminate(){this.terminated=true;}
    flush(){const request=this.queue.shift();if(!request)return;
      let result;if(request.task==='pack')result={task:'pack',jobId:request.jobId,packed:packAnatomyLabels(request.volume)};
      else result=this.engine.prepare(request);
      this.onmessage({data:result});
    }};
  return {workers,restore(){globalThis.Worker=previous;}};
}
test('registered practice omits only replaced model meshes, retains labels and picks, and prepares missing mesh before source withdrawal',()=>{
  const mock=modelWorkerMock(),previousDocument=globalThis.document;
  globalThis.document={documentElement:{dataset:{}}};
  try{
    const {r,source,derive}=modeledFixture();
    r.scene=new THREE.Scene();
    source.compartments[0].provenance='source cortex';
    const positions=new Float32Array([1,1,1,3,1,1,1,3,1]);
    const pial={name:'pial',layers:['brain'],body:null,origin:'test',positions,
      normals:new Float32Array([0,0,1,0,0,1,0,0,1]),triangles:new Uint32Array([0,1,2]),
      cells:new Int32Array([25,65,33]),ownerCells:new Int32Array([25,65,33])};
    const asset={caseHash:source.caseHash,assetName:'registered',scope:'test',grid:{shape:source.shape,affine:source.affine},
      surfaces:new Map([['pial',pial]]),outlines:{},vessels:null,tracts:[],bytes:0,loadMs:0};
    const apply=(volume,stateId,removed,sealed)=>{
      const view={stateId,scene:{shape:source.shape,affine:source.affine,regions:[{id:1,name:'brain',material:'soft_tissue'}]},
        operativeExposureV1:{bodies:{},exteriorNormalRas:[0,0,1]},removed,moved:[]};
      const input={view,practiceHud:{episodeId:'checked'},onDisplayReady:seen=>sealed.push(seen.stateId)};
      assert(r.installSurgicalState(volume,input,true));
      return input;
    };
    const sealed=[];
    const a=derive([22]);
    const vesselMask=a.compartments[1].mask.slice();vesselMask[20]=0;
    a.compartments[1]={...a.compartments[1],mask:vesselMask};registerModeledAnatomy(source,a,'mapping',[20,22]);
    r.setSourceSurfaces({...asset,caseHash:'wrong source'});
    apply(a,'refused',[22],sealed);
    const refused=r.modelWorker;
    assert.match(r.sourceSurfaceRefusal,/another case/);assert.equal(r.modelStage.omitted.size,0);
    assert.equal(refused.messages[0].layerId,'brain');
    r.setSourceSurfaces(asset);
    apply(a,'a',[22],sealed);
    const worker=r.modelWorker;
    assert(refused.terminated);refused.flush();
    assert.deepEqual([...r.modelStage.omitted],['brain']);assert.deepEqual(worker.messages.map(job=>job.layerId),['vessel']);
    assert.equal(r.sourceScene,undefined);
    while(worker.queue.length)worker.flush();
    assert.equal(r.sourceScene,undefined);assert.deepEqual(sealed,[]);
    submitPreparedState(r);
    assert.deepEqual(sealed,['a']);assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(a).data);
    assert(!r.surfaces.has('brain'));assert(r.surfaces.has('vessel'));
    const attached=r.sourceScene,retained=attached.picks.find(mesh=>mesh.name==='source-surface:pial');
    assert(retained);assert.deepEqual([...retained.geometry.getAttribute('position').array],[...positions]);
    assert.deepEqual([...retained.geometry.index.array],[0,1,2]);
    attached.group.updateMatrixWorld(true);
    const ray=new THREE.Raycaster(new THREE.Vector3(1.2,1.2,4),new THREE.Vector3(0,0,-1));
    const [hit]=ray.intersectObject(retained);
    assert.deepEqual(attached.resolve(hit,()=>[1,1,1]),{cell:25,point:[1,1,1],layer:'brain'});
    r.visible.brain=false;r.refreshSourceScene();assert(!attached.picks.includes(retained));
    r.workspaceSettings.operativeView='surgeon';r.refreshSourceScene();assert(attached.picks.includes(retained));
    r.visible.brain=true;r.workspaceSettings.operativeView=undefined;r.refreshSourceScene();

    const b=derive([22,23]);b.compartments[1]=a.compartments[1];registerModeledAnatomy(source,b,'mapping',[20,22,23]);
    const requests=worker.messages.length,input=apply(b,'b',[22,23],sealed);
    assert.equal(worker.messages.length,requests);
    submitPreparedState(r);
    assert.equal(r.sourceScene,attached);assert.deepEqual(sealed,['a','b']);
    assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(b).data);

    r.setSourceSurfaces(null);
    assert.equal(r.sourceScene,attached);assert(!r.surfaces.has('brain'));
    assert(r.installSurgicalState(b,input,true));
    assert.equal(worker.messages.at(-1).layerId,'brain');assert.deepEqual(worker.messages.at(-1).mask,b.compartments[0].mask);
    worker.flush();assert.equal(r.sourceScene,attached);assert(!r.surfaces.has('brain'));
    r.commitModelStage(r.modelStage);
    assert.deepEqual(sealed,['a','b'],'a prior same-ID source fence cannot certify restored fallback geometry');
    r.finishSurgicalFrame();assert.deepEqual(sealed,['a','b','b']);
    assert.equal(r.sourceScene,undefined);assert(r.surfaces.get('brain')?.visible);
    assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(b).data);
  }finally{mock.restore();globalThis.document=previousDocument;}
});
test('only the checked native crop brain passes a conditioning region to the modeled surface worker',async()=>{
  const {modeledVolume}=await server.ssrLoadModule('/src/modeled-volume.ts');
  const mock=modelWorkerMock();try{
    const {r,source}=modeledFixture();
    const [brain]=source.compartments;
    brain.appearanceSource={nativeWallCrop:true,seriesId:'cta',modality:'CTA',shape:source.shape,
      data:source.mri,affine:source.affine,softTissueWindow:[9,107]};
    const view={stateId:'native-local',scene:{shape:source.shape,affine:source.affine,regions:[
      {id:13,name:'brain',material:'soft_tissue',color:brain.color},{id:21,name:'vessel',material:'vessel',color:'#bb3344'}]},
      removed:[12],moved:[]};
    assert.equal(r.installSurgicalState(modeledVolume(source,view),{view}),true);
    const worker=r.modelWorker;
    assert.equal(worker.messages[0].layerId,'brain');
    assert.equal(worker.messages[0].kind,'soft_tissue');
    assert.equal(worker.messages[0].partition.reference.nativeBrainRegion,13);
    assert.equal(worker.messages[0].partition.layerRegion,13);
    assert.equal(brain.mask[12],1);
  }finally{mock.restore();}
});
test('exact unacted inspection source publishes actual tools/state at the frame fence without remeshing its overlapping annotations',async()=>{
  const {modeledVolume,registerSourceInspection}=await server.ssrLoadModule('/src/modeled-volume.ts');
  const mock=modelWorkerMock();try{
    const {r,source}=modeledFixture(),names=source.compartments.map(l=>l.name);
    const hashes=Object.fromEntries(names.map((name,i)=>[name,'sha256:'+String(i+1).repeat(64)]));
    const marker={schema:'resectionlab.cranial-planning-candidate.v1',status:'inspection-only',sourcePatientGroup:'generated',sourceCollectionHash:'generated-collection',targetLayerIds:['brain'],patientTaskAdmission:false,officialTrainClaim:false,annotationAuthority:false,physicalProtectionIndexConstructed:false};
    registerSourceInspection(source,marker,Object.fromEntries(names.map(name=>[name,{maskHash:hashes[name]}])));
    const view={stateId:'actual-unacted',scene:{shape:source.shape,affine:source.affine,regions:names.map((name,i)=>({id:i+1,name,material:name==='brain'?'tumor':'unknown',target:name==='brain'})),source:{caseId:source.caseId,caseHash:source.caseHash,annotationHashes:hashes,adapter:{type:'native-patient-source-inspection',sourceRole:'DEVELOPMENT_CANDIDATE',sourcePatient:'generated',sourceCollectionHash:'generated-collection',physicalProtectionIndexConstructed:false}}},history:[],removed:[],moved:[],slots:{},metrics:{elapsedSeconds:0,targetRemovedMm3:0,nonTargetRemovedMm3:0},protection:{configured:false}};
    const surfaces=[...r.surfaces.values()],geometry=[...r.surfaceGeometry.values()],texture=r.labelTexture,bytes=texture.image.data.slice(),ready=[];
    const input={view,onDisplayReady:value=>ready.push(value)};
    assert.equal(r.installSurgicalState(modeledVolume(source,view),input),true);
    assert.equal(r.installedInteraction,input);assert.equal(r.modelStage,null);assert.equal(mock.workers.length,0);assert.equal(ready.length,0);
    submitPreparedState(r);
    assert.deepEqual(ready,[view]);assert.equal(r.publishedSurgicalView,view);assert.equal(r.volume,source);
    assert.deepEqual([...r.surfaces.values()],surfaces);assert.deepEqual([...r.surfaceGeometry.values()],geometry);
    assert.equal(r.labelTexture,texture);assert.deepEqual(texture.image.data,bytes);assert.equal(r.displayWork.modelRemeshedLayers,0);
  }finally{mock.restore();}
});
test('modeled tissue stages labels/surfaces/tools atomically, reuses unchanged MRI/layers, and backward seek reuses resident geometry',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),a=derive([22]),b=derive([22,23]),oldBrain=r.surfaces.get('brain'),vessel=r.surfaces.get('vessel'),texture=r.labelTexture,sourceCopy=source.compartments[0].mask.slice();
    const ready=[],viewA={stateId:'a'},interactionA={view:viewA,onDisplayReady:view=>ready.push(view)};
    r.installSurgicalState(a,interactionA);const worker=r.modelWorker;assert.equal(worker.queue.length,1);assert.equal(r.volume,source);assert.equal(r.surfaces.get('brain'),oldBrain);assert.equal(ready.length,0);
    worker.flush();assert.equal(r.volume,source,'global fairing alone does not publish partial labels');assert.equal(worker.queue[0].task,'pack');worker.flush();
    assert.equal(r.volume,source,'a completed stage still waits for render submission');assert.equal(ready.length,0);submitPreparedState(r);
    assert.equal(r.volume,a);assert.deepEqual(ready,[viewA]);assert.equal(r.surfaces.get('vessel'),vessel);assert.equal(r.volume.mri,source.mri);assert.equal(r.labelTexture,texture);assert.deepEqual(texture.image.data,packAnatomyLabels(a).data);
    const brainA=r.surfaces.get('brain');r.installSurgicalState(b,{view:{stateId:'b'}});assert.equal(worker.messages.at(-1).mask,undefined);assert.deepEqual([...worker.messages.at(-1).indices],[23]);worker.flush();submitPreparedState(r);
    assert.equal(r.volume,b);assert.equal(r.surfaces.get('vessel'),vessel);assert.equal(r.labelTexture,texture);assert.deepEqual(texture.image.data,packAnatomyLabels(b).data);
    const requests=worker.messages.length;r.installSurgicalState(a,interactionA);submitPreparedState(r);assert.equal(r.volume,a);assert.equal(r.surfaces.get('brain'),brainA);assert.equal(worker.messages.length,requests);assert.deepEqual(source.compartments[0].mask,sourceCopy);
  }finally{mock.restore();}
});
test('modeled installation and native restoration rebind compact and sparse label formats',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive,uniforms}=modeledFixture(),next=derive([22]);
    const packed=packAnatomyLabels(source,true);
    source.packedLabels=packed;
    const compact=new THREE.Data3DTexture(packed.data,4,5,6);compact.format=THREE.RedFormat;
    r.labelTexture=compact;r.labelCodes=packed.codes;uniforms.uLabels.value=compact;
    let disposed=0;compact.addEventListener('dispose',()=>disposed++);
    assert(r.installSurgicalState(next,{view:{stateId:'modeled'}}));
    while(r.modelWorker.queue.length)r.modelWorker.flush();
    assert.equal(r.labelTexture,compact);
    submitPreparedState(r);
    const modeled=r.labelTexture;
    assert.equal(modeled.format,THREE.RGBAFormat);
    assert.equal(uniforms.uLabels.value,modeled);
    assert.equal(disposed,1);
    assert.deepEqual(modeled.image.data,packAnatomyLabels(next).data);
    modeled.addEventListener('dispose',()=>disposed++);
    assert(r.installSurgicalState(source,null));
    while(r.modelWorker?.queue.length)r.modelWorker.flush();
    submitPreparedState(r);
    assert.equal(r.labelTexture.format,THREE.RedFormat);
    assert.equal(uniforms.uLabels.value,r.labelTexture);
    assert.equal(r.labelTexture.image.data,packed.data);
    assert.equal(disposed,2);
  }finally{mock.restore();}
});
for(const withScore of [false,true])test(`modeled native vessels share live positions and indices with ${withScore?'score-bound':'legacy'} lighting`,async()=>{
  const {modeledVolume}=await server.ssrLoadModule('/src/modeled-volume.ts');
  const mock=modelWorkerMock();try{
    const {r,source}=modeledFixture(),layer=source.compartments[1];
    const rest=Float32Array.of(2,0,-.2,3,0,-.2,2,.3,0,3,.3,0),normals=Float32Array.of(0,0,1,0,0,1,0,1,0,0,1,0);
    layer.surface={source:rest,positions:rest,sourceNormals:normals,normals,indices:Uint32Array.of(0,1,2,2,1,3)};
    layer.surfaceDiagnostics={surfaceField:'native-probability'};
    if(withScore)layer.vesselScoreLighting=Float32Array.of(.1,0,1,1,.1,0,1,1,0,1,.1,1,0,1,.1,1);
    r.workspaceSettings={operativeView:'surgeon',layerColor:{vessel:'#a64c45'}};
    const view={stateId:'native',scene:{shape:source.shape,affine:source.affine,regions:[
      {id:1,name:'brain',material:'brain',color:'#aabbcc'},{id:2,name:'vessel',material:'vessel',color:'#bb3344'}]},
      moved:[],removed:[],vesselMechanics:{geometryModeByLabel:{2:'native-probability-wall'},surfaceDisplacements:{}}};
    r.installSurgicalState(modeledVolume(source,view),{view});
    while(r.modelWorker.queue.length)r.modelWorker.flush();submitPreparedState(r);
    assert.equal(r.modelWorker.messages.filter(m=>m.layerId==='vessel').length,0);
    const pair=r.surfaceGeometry.get('vessel'),mesh=r.surfaces.get('vessel'),position=pair.source.getAttribute('position');
    const restBoundary=pair.source.getAttribute('vesselRestNative');
    assert.equal(mesh.material.color.getHexString(),'a64c45');
    assert.equal(pair.smooth.getAttribute('position'),position);
    assert.equal(pair.smooth.getIndex(),pair.source.getIndex());
    assert.equal(pair.smooth.getAttribute('vesselRestNative'),restBoundary);
    assert.notEqual(restBoundary,position);
    assert.equal(restBoundary.array,rest);
    const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    mesh.material.onBeforeCompile(shader,{});
    assert.match(shader.vertexShader,/vVesselRestNative=vesselRestNative/);
    assert.match(shader.fragmentShader,/diffuseColor.rgb=mix\(diffuseColor.rgb,uVesselSourceBoundaryColor,sourceBoundary\)/);
    assert.deepEqual(shader.uniforms.uVesselSourceLastSample.value.toArray(),source.shape.map(n=>n-1));
    assert.notEqual(pair.smooth.getAttribute('normal'),pair.source.getAttribute('normal'));
    const restLighting=pair.smooth.getAttribute('normal').array.slice();
    r.updateAcceptedSurfaces({...view,vesselMechanics:{...view.vesselMechanics,surfaceDisplacements:{40:[0,0,.2]}}});
    assert.equal(pair.source.getAttribute('position'),position);
    assert.equal(pair.smooth.getAttribute('position'),position);
    assert.ok(Math.abs(position.getZ(0))<1e-7);
    assert.equal(restBoundary.getZ(0),Math.fround(-.2));
    r.setSurfaceSmoothing(true);
    assert.equal(mesh.geometry,pair.smooth);
    assert.equal(mesh.geometry.userData.operativeVessel.sourceVolumeBoundary,true);
    assert.equal(mesh.geometry.userData.operativeVessel.normalStyle,withScore?'source-score-gradient-0.30mm':'bounded-lighting');
    r.setSurfaceSmoothing(false);
    assert.equal(mesh.geometry,pair.source);assert.equal(mesh.geometry.userData.operativeVessel.normalStyle,'physical-indexed');
    r.updateAcceptedSurfaces(view);
    assert.deepEqual(position.array,rest);
    assert.deepEqual(pair.smooth.getAttribute('normal').array,restLighting);
  }finally{mock.restore();}
});
test('new read-only tissue surfaces defer picking acceleration while editable boundaries keep eager admission',()=>{
  const mock=modelWorkerMock();try{
    const {r,derive}=modeledFixture(),calls=[];r.picking={install(...args){calls.push(args);}};
    r.installSurgicalState(derive([22]),{view:{stateId:'editable'}});
    while(r.modelWorker.queue.length)r.modelWorker.flush();submitPreparedState(r);
    assert(calls.length>0);assert(calls.every(([, ,eager])=>eager===true));
    calls.length=0;r.installSurgicalState(derive([22,23]),{view:{stateId:'observed'},readOnly:true});
    while(r.modelWorker.queue.length)r.modelWorker.flush();submitPreparedState(r);
    assert.equal(calls.length,1);assert.equal(calls[0][2],false);
    assert.equal(r.volume.compartments[0].mask[23],0,'picking policy cannot change accepted tissue');
  }finally{mock.restore();}
});
test('initial zero-effect mapping releases native GPU pairs, retains later undo pairs, and restores source from its CPU cache',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),baseline=derive([]),cut=derive([22]),delta=derive([22,23]);
    for(const layer of source.compartments)retainSurface(layer.mask,r.affine,layer.kind,prepareSurface(layer.mask,source.shape,r.affine,layer.kind),source.shape);
    const native=r.surfaceGeometry.get('brain'),nativeMesh=r.surfaces.get('brain'),vessel=r.surfaces.get('vessel'),disposed={source:0,smooth:0,material:0};
    native.source.addEventListener('dispose',()=>disposed.source++);native.smooth.addEventListener('dispose',()=>disposed.smooth++);nativeMesh.material.addEventListener('dispose',()=>disposed.material++);
    r.installSurgicalState(baseline,{view:{stateId:'mapped'}});const worker=r.modelWorker;
    assert.equal(worker.messages[0].retainChunks,false);while(worker.queue.length)worker.flush();
    assert.deepEqual(disposed,{source:0,smooth:0,material:0},'source stays complete until the replacement commits');submitPreparedState(r);
    assert.deepEqual(disposed,{source:1,smooth:1,material:1});assert.equal(r.retiredSurfaces.length,0);assert.equal(r.modelWorkerStates.size,0);assert.equal(r.surfaces.get('vessel'),vessel);
    const mappedMesh=r.surfaces.get('brain');r.installSurgicalState(cut,{view:{stateId:'cut'}});
    assert.equal(worker.messages.at(-1).retainChunks,true);assert(worker.messages.at(-1).mask,'first real cut admits the previously deferred chunks');while(worker.queue.length)worker.flush();submitPreparedState(r);
    assert(r.retiredSurfaces.some(entry=>entry.pair.mesh===mappedMesh),'modeled baseline remains reusable after a tissue edit');
    r.installSurgicalState(delta,{view:{stateId:'delta'}});assert.equal(worker.messages.at(-1).mask,undefined);assert.deepEqual([...worker.messages.at(-1).indices],[23]);while(worker.queue.length)worker.flush();submitPreparedState(r);
    const messages=worker.messages.length;r.installSurgicalState(baseline,{view:{stateId:'undo'}});submitPreparedState(r);
    assert.equal(r.surfaces.get('brain'),mappedMesh);assert.equal(worker.messages.length,messages,'undo reuses the retained modeled baseline');
    r.installSurgicalState(source,null);assert.equal(worker.queue[0].task,'pack','source reconstruction uses cached CPU surfaces rather than another extraction');while(worker.queue.length)worker.flush();submitPreparedState(r);
    assert.equal(r.volume,source);assert.notEqual(r.surfaces.get('brain'),nativeMesh);assert.deepEqual(r.surfaceGeometry.get('brain').source.attributes.position.array,native.source.attributes.position.array);
    assert.equal(r.surfaces.get('vessel'),vessel);assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(source).data);assert.deepEqual(disposed,{source:1,smooth:1,material:1});
  }finally{mock.restore();}
});
test('obsolete modeled worker results and failures cannot publish a mixed state; retry keeps original source bytes attached',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),a=derive([22]),b=derive([23]),errors=[],viewB={stateId:'b'};
    r.installSurgicalState(a,{view:{stateId:'a'}});const stale=r.modelWorker;r.installSurgicalState(b,{view:viewB,onDisplayError:(view,error)=>errors.push([view,error])});
    assert.equal(stale.terminated,true);stale.flush();assert.equal(r.volume,source);
    const activeStage=r.modelStage,activeWorker=r.modelWorker;stale.onerror();assert.equal(r.modelStage,activeStage);assert.equal(r.modelWorker,activeWorker);assert.equal(errors.length,0,'obsolete worker errors cannot reject newer state');
    r.lastError='Existing unrelated source error';
    r.modelWorker.onerror();assert.equal(r.volume,source);assert.equal(errors.length,1);assert.match(errors[0][1],/previous accepted state: surface worker failed/);assert.equal(r.lastError,'Existing unrelated source error','handled model failure does not poison or clear generic source/graphics errors');assert.equal(r.modelStage,null);assert.equal(source.mri.byteLength,480);assert.equal(source.compartments[0].mask.byteLength,120);
    const created=mock.workers.length;for(let i=0;i<10;i++)assert.equal(r.installSurgicalState(b,{view:viewB,onDisplayError:()=>{throw Error('Duplicate failure callback');}}),false);
    assert.equal(r.modelStage,null);assert.equal(mock.workers.length,created,'callback rerenders cannot silently retry a failed display');assert.equal(r.volume,source);
    r.installSurgicalState(b,{view:{stateId:'retry'}});const current=r.modelWorker;while(current.queue.length)current.flush();submitPreparedState(r);assert.equal(r.volume,b);assert.equal(r.labelTexture.image.data.length,480);
  }finally{mock.restore();}
});
test('idle model worker failure drops its lost cache and admits a fresh worker for the next tissue change',()=>{
  const mock=modelWorkerMock();try{
    const {r,derive}=modeledFixture(),a=derive([22]);r.installSurgicalState(a,{view:{stateId:'a'}});const worker=r.modelWorker;
    while(worker.queue.length)worker.flush();submitPreparedState(r);assert.equal(r.volume,a);assert(r.modelWorkerStates.size>0);
    worker.onerror();assert.equal(r.modelWorker,null);assert.equal(r.modelWorkerStates.size,0);assert.equal(worker.terminated,true);assert.equal(r.volume,a);assert.equal(r.lastError,undefined);
    r.installSurgicalState(derive([22,23]),{view:{stateId:'b'}});assert.notEqual(r.modelWorker,worker);assert(r.modelWorker.messages[0].mask,'replacement worker receives full source admission');
  }finally{mock.restore();}
});
test('modeled failure still reports a visible generic error for callers without a display callback',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture();r.installSurgicalState(derive([22]),{view:{stateId:'without-handler'}});r.modelWorker.onerror();
    assert.equal(r.volume,source);assert.match(r.lastError,/previous accepted state: surface worker failed/);
  }finally{mock.restore();}
});
test('only the latest tool state publishes after a completed frame and newer tissue preparation retains published effects',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),ready=[],a={stateId:'a'},b={stateId:'b'},c={stateId:'c'},d={stateId:'d'};
    const request=view=>({view,onDisplayReady:reported=>ready.push(reported)});
    r.installSurgicalState(source,request(a));assert.equal(ready.length,0);r.finishSurgicalFrame();assert.deepEqual(ready,[a]);
    r.installSurgicalState(source,request(b));r.installSurgicalState(source,request(c));assert.deepEqual(ready,[a]);r.finishSurgicalFrame();assert.deepEqual(ready,[a,c]);
    const pendingTool=request(d);r.installSurgicalState(source,pendingTool);const tissue={stateId:'tissue'},next=derive([22]);r.installSurgicalState(next,request(tissue));
    assert.equal(r.surgicalInteraction.view,c,'pending tool state was not published and must not leak into the retained display');r.finishSurgicalFrame(pendingTool);assert.deepEqual(ready,[a,c]);
    const worker=r.modelWorker;while(worker.queue.length)worker.flush();assert.equal(r.volume,source);assert.deepEqual(ready,[a,c]);
    r.commitModelStage(r.modelStage);assert.equal(r.volume,next);assert.deepEqual(ready,[a,c],'CPU resource installation is not GPU completion');
    r.finishSurgicalFrame(pendingTool);assert.deepEqual(ready,[a,c],'an old tool fence cannot certify newer tissue');r.finishSurgicalFrame();assert.deepEqual(ready,[a,c,tissue]);
    const previous=r.modelWorker.messages.length;r.installSurgicalState(next,request(tissue));assert.deepEqual(ready,[a,c,tissue,tissue]);assert.equal(r.modelWorker.messages.length,previous,'already published pose update needs no anatomy work');
  }finally{mock.restore();}
});
test('an ordered native unit replaces the installed one directly, never by way of the older published view',()=>{
  const mock=modelWorkerMock(),refs=process.env.RESECTIONLAB_REFERENCE_PATHS;try{
    const run=()=>{
      const {r,derive}=modeledFixture(),installed=[],set=r.setSurgical;
      r.setSurgical=value=>{installed.push(value.view.stateId);set(value);};
      const request=revision=>({view:{stateId:'unit-'+revision,nativeWorldV1:{},episodeDisplay:{episodeId:'L',revision}},onUnitInstalled(){}});
      const first=derive([22]);
      r.installSurgicalState(first,request(1));
      while(r.modelWorker.queue.length)r.modelWorker.flush();
      submitPreparedState(r);
      r.installSurgicalState(first,request(2));   // installed, its frame not yet complete
      const next=derive([22]);installed.length=0;
      r.installSurgicalState(next,request(3));    // the raster changed, but every surface is ready
      return {r,next,installed};
    };
    const {r,next,installed}=run();
    assert.deepEqual(installed,['unit-3']);
    assert.equal(r.volume,next);assert.equal(r.modelStage,null,'committed beside the frame on the GPU');
    process.env.RESECTIONLAB_REFERENCE_PATHS='native-timer-only';
    const reference=run();
    assert.deepEqual(reference.installed,['unit-1']);
    assert.equal(reference.r.modelStage.ready,true,'the reference commits at the next frame');
  }finally{
    mock.restore();
    if(refs===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=refs;
  }
});
test('an installed unit is drawn at once, or once right after an input that waits for it',async()=>{
  const refs=process.env.RESECTIONLAB_REFERENCE_PATHS,saved={};
  for(const name of ['navigator','scheduler','cancelAnimationFrame'])saved[name]=Object.getOwnPropertyDescriptor(globalThis,name);
  const set=(name,value)=>Object.defineProperty(globalThis,name,{configurable:true,writable:true,value});
  let waiting=false;const tasks=[],drawn=[];
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  try{
    set('navigator',{scheduling:{isInputPending:()=>waiting}});
    set('scheduler',{postTask:(task,options)=>{tasks.push([task,options.priority]);return Promise.resolve();}});
    set('cancelAnimationFrame',()=>{});
    const r=renderer();r.render=trigger=>drawn.push(trigger);r.controls={update(){}};
    const install=(current=()=>true)=>{r.frame=7;r.drawInstalled(current);return settle();};
    delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    await install();
    assert.deepEqual([drawn.splice(0),tasks.length],[['install'],0]);
    waiting=true;await install();
    assert.deepEqual([drawn.length,tasks[0][1]],[0,'user-blocking']);
    tasks[0][0]();tasks[0][0]();
    assert.deepEqual(drawn.splice(0),['install'],'the same draw, once');
    await install();r.frame=8;tasks[1][0]();
    assert.deepEqual(drawn,[],'a display refresh that drew first leaves nothing to draw');
    await install(()=>false);tasks[2][0]();
    assert.deepEqual(drawn,[],'a replaced unit is not drawn');
    process.env.RESECTIONLAB_REFERENCE_PATHS='native-draw-before-input';await install();
    assert.deepEqual([drawn,tasks.length],[['install'],3]);
  }finally{
    for(const [name,value] of Object.entries(saved))if(value)Object.defineProperty(globalThis,name,value);else delete globalThis[name];
    if(refs===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=refs;
  }
});
test('an endpoint requires a fence for a submission that captured settled geometry',()=>{
  const r=renderer(),ready=[],view={stateId:'endpoint'},interaction={view,requireSettledGeometry:true,onDisplayReady:v=>ready.push(v)};
  r.surgicalInteraction=interaction;
  r.pendingSurgicalPublication=interaction;
  r.canvas={dispatchEvent(){}};
  r.surgicalDisplayIdentity=()=>({});
  r.finishSurgicalFrame(interaction,12,false);
  assert.deepEqual(ready,[]);
  assert.equal(r.pendingSurgicalPublication,interaction);
  r.finishSurgicalFrame(interaction,13,true);
  assert.deepEqual(ready,[view]);
});
test('mapping reorder rebinds hidden-layer visibility and exact label codes at the same commit',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,uniforms}=modeledFixture();r.visible={brain:true,vessel:false};
    const next={...source,compartments:[source.compartments[1],source.compartments[0]],displayIdentity:'reordered'};registerModeledAnatomy(source,next,'reordered',[]);
    r.installSurgicalState(next,{view:{stateId:'reorder'}});const worker=r.modelWorker;while(worker.queue.length)worker.flush();submitPreparedState(r);
    assert.equal(uniforms.uVisibleBits.value,2);assert.deepEqual([...uniforms.uLayerEnabled.value.slice(0,2)],[0,1]);assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(next).data);
  }finally{mock.restore();}
});
test('OFF admits exact raw source geometry; ON lazily conditions that same tissue without changing cells or effects',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),next=derive([22]),before=source.compartments[0].mask.slice(),ready=[];
    const view={stateId:'raw',slots:{left:{active:true},right:{active:false}},fluid:{23:1},debris:{22:2}},request={view,readOnly:true,effectiveActivation:{left:true,right:false},onDisplayReady:v=>ready.push(v)};
    const conditionedBefore=globalThis.__resectionLabConditioningCalls;
    r.setSurfaceSmoothing(false);r.installSurgicalState(next,request);const worker=r.modelWorker;
    assert.equal(worker.messages[0].smooth,false);while(worker.queue.length)worker.flush();submitPreparedState(r);
    assert.equal(globalThis.__resectionLabConditioningCalls,conditionedBefore,'OFF never invokes the actual fairing/diagnostic implementation');
    const raw=r.surfaceGeometry.get('brain'),reference=prepareSurface(next.compartments[0].mask,next.shape,next.affine,'brain',true),labels=r.labelTexture.image.data.slice();
    assert.equal(raw.smoothingPrepared,false);assert.equal(raw.source,raw.smooth);assert.equal(r.surfaces.get('brain').geometry,raw.source);
    assert.deepEqual(raw.source.attributes.position.array,reference.positions);assert.deepEqual(raw.source.attributes.normal.array,reference.normals);assert.deepEqual(raw.source.index.array,reference.indices);
    assert.equal(cachedSurface(next.compartments[0].mask,r.affine,'brain',next.shape),undefined,'raw buffers never satisfy conditioned cache requests');
    assert.equal(cachedSurface(next.compartments[0].mask,r.affine,'brain',next.shape,false).smoothingPrepared,false);
    assert.deepEqual(ready,[view]);assert.equal(r.installedInteraction,request);
    r.setSurfaceSmoothing(true);assert.equal(r.volume,next);assert.equal(r.modelStage.next,next);assert.equal(worker.messages.at(-1).smooth,true);
    assert.equal(worker.messages.at(-1).mask,undefined,'preference does not discard the resident source-cell cache');assert.equal(worker.messages.at(-1).indices.length,0);
    assert.equal(r.surfaces.get('brain').geometry,raw.source,'current raw tissue stays visible while its smoothing prepares');
    const conditionedOn=globalThis.__resectionLabConditioningCalls;
    while(worker.queue.length)worker.flush();submitPreparedState(r);
    assert.equal(globalThis.__resectionLabConditioningCalls,conditionedOn+1,'ON conditions only the raw displayed layer');
    const smooth=r.surfaceGeometry.get('brain');assert.equal(smooth.smoothingPrepared,true);assert.notEqual(smooth.smooth,smooth.source);
    assert.deepEqual(smooth.source.attributes.position.array,reference.positions);assert.deepEqual(smooth.smooth.attributes.position.array,reference.smoothPositions);
    assert.deepEqual(r.labelTexture.image.data,labels);assert.equal(r.installedInteraction,request);assert.equal(r.volume,next);assert.deepEqual(source.compartments[0].mask,before);
    r.setSurfaceSmoothing(false);const delta=derive([22,23]);r.installSurgicalState(delta,{view:{...view,stateId:'delta'}});
    assert.equal(worker.messages.at(-1).smooth,false);assert.equal(worker.messages.at(-1).mask,undefined);assert.deepEqual([...worker.messages.at(-1).indices],[23]);
    while(worker.queue.length)worker.flush();submitPreparedState(r);assert.equal(r.volume,delta);assert.equal(r.surfaceGeometry.get('brain').smoothingPrepared,false);
  }finally{mock.restore();}
});
test('raw stable source geometry installs active framing and sorting bounds before picking binds',()=>{
  const {r}=modeledFixture();r.surfaceSmoothing=false;let bound=false;
  const buffers={positions:Float32Array.of(1e6,-1e6,1e6,-1,-1,0,1,-1,0,0,1,0),normals:Float32Array.of(0,0,0,0,0,1,0,0,1,0,0,1),indices:Uint32Array.of(1,2,3),smoothingPrepared:false,representation:'stable-source-ids',activeBounds:[[-1,-1,0],[1,1,0]]};
  r.picking={install(mesh,geometry,eager){assert.equal(eager,false);assert.deepEqual(geometry.boundingBox.min.toArray(),[-1,-1,0]);assert.deepEqual(geometry.boundingBox.max.toArray(),[1,1,0]);assert.deepEqual(geometry.boundingSphere.center.toArray(),[0,0,0]);assert(geometry.boundingSphere.radius>=Math.sqrt(2));assert.equal(geometry.userData.sourceIndexing,'stable-source-ids');bound=true;}};
  const pair=r.makeSurface({name:'bone',kind:'bone',color:'#aabbcc',mask:new Uint8Array()},buffers,false);assert(pair);assert(bound);assert.equal(pair.source,pair.smooth);assert.equal(pair.mesh.geometry,pair.source);
  const reference=new THREE.BufferGeometry();reference.setAttribute('position',new THREE.BufferAttribute(buffers.positions.slice(3),3));reference.computeBoundingBox();reference.computeBoundingSphere();
  assert.deepEqual(pair.source.boundingBox,reference.boundingBox);assert.deepEqual(pair.source.boundingSphere.center,reference.boundingSphere.center,'transparent sort centre matches compact active geometry');
  r.anatomy.clear();r.anatomy.add(pair.mesh);pair.mesh.updateWorldMatrix(true,false);
  const expected=reference.boundingBox.clone().applyMatrix4(pair.mesh.matrixWorld);assert.deepEqual(new THREE.Box3().setFromObject(r.anatomy),expected,'complete-bounds camera framing excludes stale slots');
  pair.source.dispose();pair.mesh.material.dispose();reference.dispose();
});
test('mid-flight preference changes cancel the old quality and cannot publish stale target buffers',()=>{
  const mock=modelWorkerMock();try{
    const {r,source,derive}=modeledFixture(),a=derive([22]),b=derive([22,23]),ready=[];
    const viewA={stateId:'a'},viewB={stateId:'b'},request=view=>({view,onDisplayReady:v=>ready.push(v)});
    r.installSurgicalState(a,request(viewA));const staleSmooth=r.modelWorker;r.setSurfaceSmoothing(false);
    const rawWorker=r.modelWorker;assert.notEqual(rawWorker,staleSmooth);assert.equal(staleSmooth.terminated,true);assert.equal(rawWorker.messages[0].smooth,false);
    staleSmooth.flush();assert.equal(r.volume,source);assert.deepEqual(ready,[]);
    r.setSurfaceSmoothing(true);const staleRaw=rawWorker,active=r.modelWorker;assert.equal(staleRaw.terminated,true);assert.equal(active.messages[0].smooth,true);
    staleRaw.flush();assert.equal(r.volume,source);assert.deepEqual(ready,[]);
    r.installSurgicalState(b,request(viewB));const latest=r.modelWorker;assert.equal(active.terminated,true);active.flush();assert.deepEqual(ready,[]);
    while(latest.queue.length)latest.flush();submitPreparedState(r);assert.equal(r.volume,b);assert.deepEqual(ready,[viewB]);assert.equal(r.surfaceGeometry.get('brain').smoothingPrepared,true);
  }finally{mock.restore();}
});

test('interactive approach guides retain source-RAS trajectories and limits, reuse pose edits and dispose on invalidation',()=>{
  const r=renderer(),input=interaction(),before=structuredClone(input.view),pose=position=>({position,quaternion:[0,0,0,1]});
  const route={id:'patient-route',label:'Approach 1',outsidePose:pose([-10,2,3]),entryPose:pose([1,2,3]),targetPose:pose([7,8,9]),metrics:{},actionProgram:[],scope:'Geometry only'};
  const planningOverlay={binding:'source-state',constraints:{target:{centerMm:[7,8,9],radiusMm:2},entry:{centerMm:[1,2,3],radiusMm:4},tool:{instrument:'cusa',radiusMm:1.5},requiredEvidence:[],candidateCount:3,nonTargetClearanceMm:0},routes:[route],selectedId:route.id,limitingStructures:[{name:'Retained brain',positionMm:[4,5,6],reason:'source collision'}]};
  r.setSurgical({...input,planningOverlay});const group=r.planningGroup,line=group.getObjectByName('approach:patient-route');
  assert.deepEqual([...line.geometry.attributes.position.array],[-10,2,3,1,2,3,7,8,9]);
  assert.deepEqual(group.getObjectByName('planning-limit:Retained brain').position.toArray(),[4,5,6]);
  assert.deepEqual(group.getObjectByName('planning-target-region').position.toArray(),[7,8,9]);
  assert.equal(group.getObjectByName('planning-target-region').geometry.parameters.radius,2);
  let created=0,disposed=0;group.traverse(o=>{if(o.geometry){created++;o.geometry.addEventListener('dispose',()=>disposed++);}});
  r.setSurgical({...input,planningOverlay,pose:pose([9,9,9])});assert.equal(r.planningGroup,group);assert.equal(disposed,0);assert.deepEqual(input.view,before);
  r.setSurgical(input);assert.equal(r.planningGroup,null);assert.equal(disposed,created);assert.deepEqual(input.view,before);
});

test('planning display hides only withdrawn tools while retaining canonical poses and restores ordinary instrument rendering',()=>{
  const r=renderer(),input=interaction();input.view.metrics={};input.view.slots.left.inserted=false;input.view.slots.right.inserted=false;
  r.panes={anatomy:{dataset:{}}};r.setSurgical(input);assert.equal(r.surgicalSlots.size,2);
  const before=structuredClone(input.view),planningOverlay={binding:'source-state',constraints:{target:{centerMm:[7,8,9],radiusMm:2},entry:{centerMm:[1,2,3],radiusMm:4},tool:{instrument:'cusa',radiusMm:1.5},requiredEvidence:[],candidateCount:3,nonTargetClearanceMm:0},routes:[],selectedId:null,limitingStructures:[]};
  r.setSurgical({...input,insertedInstrumentsOnly:true});assert.equal(r.surgicalSlots.size,0);
  assert.deepEqual(JSON.parse(r.panes.anatomy.dataset.renderedToolSlots),[]);
  const entering={...input.view,slots:{...input.view.slots,right:{...input.view.slots.right,inserted:true}}};
  r.setSurgical({...input,view:entering,insertedInstrumentsOnly:true});
  assert.deepEqual(JSON.parse(r.panes.anatomy.dataset.renderedToolSlots),['right']);
  r.setSurgical({...input,planningOverlay});assert.equal(r.surgicalSlots.size,0);
  const canonical=JSON.parse(r.panes.anatomy.dataset.acceptedTools);assert.deepEqual(canonical.left.position,input.view.slots.left.position);assert.equal(canonical.left.inserted,false);assert.equal(Object.keys(canonical).length,2);
  const preview={...input.view,stateId:'preview',slots:{...input.view.slots,left:{...input.view.slots.left,inserted:true}}};
  r.setSurgical({...input,planningOverlay,preview});assert.equal(r.surgicalSlots.size,1);assert(r.surgicalSlots.has('left'));assert.deepEqual(input.view,before);
  r.setSurgical(input);assert.equal(r.surgicalSlots.size,2);assert.deepEqual(input.view,before);
  r.setSurgical(null);
  for(const key of ['surgicalStateId','acceptedTools','removedCells','renderedToolSlots'])assert.equal(r.panes.anatomy.dataset[key],undefined);
});

test('recorded cranial guides render exact accepted polylines and overlapping source memberships without draft region spheres',()=>{
 const r=renderer(),input=interaction(),pose=position=>({position,quaternion:[0,0,0,1]});input.view.metrics={};const before=structuredClone(input.view);r.panes={anatomy:{dataset:{}}};
 const route={id:'branch:7',label:'Checked work',outsidePose:pose([0,0,0]),entryPose:pose([0,0,0]),targetPose:pose([9,9,9]),pointsRasMm:[[1,2,3],[2,2,4],[3,2,5]],selected:true,colorIndex:1,metrics:{},actionProgram:[],scope:'Accepted native path'};
 const planningOverlay={binding:'bound-source',constraints:{target:{centerMm:[9,9,9],radiusMm:0},entry:{centerMm:[0,0,0],radiusMm:0},tool:{instrument:'cusa',radiusMm:1.5},requiredEvidence:[],candidateCount:2,nonTargetClearanceMm:0},routes:[route],selectedId:null,limitingStructures:[],recorded:{comparisonSeal:'comparison',geometrySeal:'geometry',policyHash:'policy',selectedBranchId:'branch',scope:'Generated',structures:[{id:'motor-cortex',pointsRasMm:[[2,2,4]]},{id:'corticospinal-tract',pointsRasMm:[[2,2,4]]}],targetPointsRasMm:[[3,2,5]],residualPointsRasMm:[[4,2,5]]}};
 r.setSurgical({...input,planningOverlay});const group=r.planningGroup;
 assert.deepEqual([...group.getObjectByName('approach:branch:7').geometry.attributes.position.array],[1,2,3,2,2,4,3,2,5]);
 assert.equal(group.getObjectByName('planning-target-region'),undefined);assert.equal(group.getObjectByName('planning-entry-region'),undefined);
 const cortex=group.getObjectByName('declared-source:motor-cortex'),cst=group.getObjectByName('declared-source:corticospinal-tract');assert.deepEqual([...cortex.geometry.attributes.position.array],[2,2,4]);assert.deepEqual([...cst.geometry.attributes.position.array],[2,2,4]);assert(cst.renderOrder>cortex.renderOrder);assert(cortex.material.size>cst.material.size);
 assert.equal(r.panes.anatomy.dataset.recordedPolicyHash,'policy');assert.equal(r.panes.anatomy.dataset.recordedSelectedBranch,'branch');assert.equal(r.panes.anatomy.dataset.recordedGeometrySeal,'geometry');assert.deepEqual(input.view,before);
 r.setSurgical(input);assert.equal(r.panes.anatomy.dataset.recordedGeometrySeal,'');assert.equal(r.panes.anatomy.dataset.recordedSelectedBranch,'');
});

test('accepted engine mapping replaces even unchanged native pairs with one shared display partition; edits, raw toggle and exit retain exact source',async()=>{
  const {modeledVolume}=await server.ssrLoadModule('/src/modeled-volume.ts');
  const mock=modelWorkerMock();
  try{
    const {r,source}=modeledFixture(),masks=source.compartments.map(l=>l.mask.slice());
    const regions=source.compartments.map((l,i)=>({name:l.name,id:i+1,material:i?'vessel':'soft_tissue',color:l.color}));
    const view={stateId:'mapped',scene:{shape:source.shape,affine:source.affine,regions},removed:[],moved:[]};
    const volume=modeledVolume(source,view),events=[];
    r.canvas.dispatchEvent=e=>{if(e.type==='anatomy-surface')events.push(e.detail);};
    r.installSurgicalState(volume,{view});
    const worker=r.modelWorker;
    while(worker.queue.length)worker.flush();
    submitPreparedState(r);
    assert.equal(r.volume,volume);assert.equal(events.length,2);
    assert(events.every(e=>e.diagnostics.policy==='engine-shared-implicit-v1'));
    const requests=worker.messages.filter(m=>!m.task);
    assert.equal(requests.length,2);
    assert.deepEqual(requests[0].partition.reference.protectedRegions,[2]);
    assert.equal(requests[1].partition.key,requests[0].partition.key);
    assert.equal(requests[1].partition.reference,undefined);
    const vessel=r.surfaces.get('vessel');
    const nextView={...view,stateId:'cut',removed:[22]},cut=modeledVolume(source,nextView);
    r.installSurgicalState(cut,{view:nextView});
    while(worker.queue.length)worker.flush();
    submitPreparedState(r);
    assert.equal(r.surfaces.get('vessel'),vessel);assert.equal(cut.compartments[0].mask[22],0);
    assert.equal(worker.messages.filter(m=>m.partition?.reference).length,1);
    const brain=r.surfaceGeometry.get('brain'),labels=r.labelTexture.image.data.slice();
    r.setSurfaceSmoothing(false);assert.equal(r.surfaces.get('brain').geometry,brain.source);
    r.setSurfaceSmoothing(true);assert.equal(r.surfaces.get('brain').geometry,brain.smooth);
    assert.deepEqual(r.labelTexture.image.data,labels);
    r.installSurgicalState(source,null);
    while(worker.queue.length)worker.flush();
    submitPreparedState(r);
    assert.equal(r.volume,source);assert.deepEqual(r.labelTexture.image.data,packAnatomyLabels(source).data);
    assert.deepEqual(source.compartments.map(l=>l.mask),masks);
  }finally{mock.restore();}
});

test('surgeon wetting and retained material follow the accepted affine and ledger, clear on suction, and exclude reservoirs',()=>{
  const r=renderer(),input=interaction();
  r.workspaceSettings={operativeView:'surgeon',microscope:{tissueStyle:'illustrative'}};
  const wall=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  r.surfaces=new Map([['wall',wall]]);
  const view={...input.view,scene:{...input.view.scene,affine:[[0,-2,0,10],[1,0,.25,20],[0,0,3,30],[0,0,0,1]]},
    stateId:'irrigated',fluid:{13:3,14:1.5},debris:{14:.75},metrics:{fluidPresentMm3:9.5},sources:[{reservoirMm3:5}]};
  const original=structuredClone(view);
  r.setSurgical({...input,view});
  const optics=r.fieldOptics;
  assert.deepEqual(optics.group.userData.fieldSummary,{stateId:'irrigated',fluidCells:2,debrisCells:1,fluidMm3:4.5,debrisMm3:.75,wetTextureBytes:36,joinedFluidCells:2});
  const texels=optics.texture.image.data;
  assert.deepEqual([...texels.filter(n=>n>0)],[128,64],'normalized by the absolute affine determinant');
  const pool=optics.group.getObjectByName('field:fluid'),m=new THREE.Matrix4();
  pool.getMatrixAt(0,m);pool.updateWorldMatrix(true,false);
  const site=new THREE.Vector3().setFromMatrixPosition(m).applyMatrix4(pool.matrixWorld);
  assert.deepEqual(site.toArray(),[8,21.25,33]);
  assert.deepEqual(site.applyMatrix4(optics.worldToCell).toArray(),[1,1,1]);
  assert.equal(pool.material.depthTest,true);
  assert.equal(r.surgicalEffects.getObjectByName('effect:fluid').visible,false);
  assert.equal(r.surgicalEffects.getObjectByName('effect:contact').visible,false);
  const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
  wall.material.onBeforeCompile(shader,{});
  assert.equal(shader.uniforms.uWetVisible.value,true);
  assert.equal(shader.uniforms.uWetDensity.value,optics.texture);
  assert(shader.fragmentShader.includes('roughnessFactor=mix'));
  r.workspaceSettings.microscope.tissueStyle='labels';r.updateFieldAppearance();
  assert.equal(shader.uniforms.uWetVisible.value,false);assert.equal(optics.group.visible,false);
  assert.equal(r.surgicalEffects.getObjectByName('effect:fluid').visible,true);
  r.workspaceSettings.microscope.tissueStyle='illustrative';r.updateFieldAppearance();
  let disposed=0;optics.texture.addEventListener('dispose',()=>disposed++);
  r.setSurgical({...input,view,pose:{...input.pose,position:[2,3,4]}});
  assert.equal(r.fieldOptics,optics);assert.equal(disposed,0);
  r.setSurgical({...input,view:{...view,stateId:'drained',fluid:{},debris:{},metrics:{fluidPresentMm3:5}}});
  assert.equal(disposed,1);assert.equal(r.fieldOptics,null);
  assert.equal(shader.uniforms.uWetVisible.value,false);assert.equal(shader.uniforms.uWetDensity.value,null);
  assert.deepEqual(view,original);
});
test('a dispersed field keeps every cell footprint without allocating a full-grid wet texture',()=>{
  const r=renderer(),input=interaction(),shape=[400,400,400];
  input.view={...input.view,scene:{...input.view.scene,shape},fluid:{0:1,[400**3-1]:.03}};
  r.workspaceSettings={operativeView:'surgeon'};
  r.setSurgical(input);assert.equal(r.fieldOptics.texture,null);
  assert.equal(r.fieldOptics.group.getObjectByName('field:fluid').count,2);
  assert.equal(r.fieldOptics.group.userData.fieldSummary.fluidMm3,1.03);
});
test('dry microscope materials keep their program and accepted field resources follow independent ledger changes',()=>{
  const r=renderer(),input=interaction();
  r.workspaceSettings={operativeView:'surgeon',microscope:{tissueStyle:'illustrative'}};
  r.volume={caseHash:'one',shape:input.view.scene.shape,compartments:[]};
  const wall=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  r.surfaces=new Map([['wall',wall]]);r.setSurgical(input);
  const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
  wall.material.onBeforeCompile(shader,{});
  const version=wall.material.version,key=wall.material.customProgramCacheKey();
  assert.equal(shader.uniforms.uWetVisible.value,false);

  const irrigated={...input.view,stateId:'irrigated',fluid:{13:.5,14:.6},debris:{15:.25}};
  r.setSurgical({...input,view:irrigated});
  assert.equal(wall.material.version,version);assert.equal(wall.material.customProgramCacheKey(),key);
  const optics=r.fieldOptics,wet=optics.texture;
  const pool=optics.group.getObjectByName('field:free-surface'),fluid=optics.group.getObjectByName('field:fluid');
  const debris=optics.group.getObjectByName('field:debris'),matrixVersion=fluid.instanceMatrix.version;
  let wetReleased=0,fluidReleased=0,debrisReleased=0;
  wet.addEventListener('dispose',()=>wetReleased++);
  fluid.geometry.addEventListener('dispose',()=>fluidReleased++);
  debris.geometry.addEventListener('dispose',()=>debrisReleased++);

  const later=structuredClone(irrigated);later.stateId='withdrew';later.slots.left.inserted=false;
  r.setSurgical({...input,view:later});
  assert.equal(r.fieldOptics,optics);
  assert.equal(optics.group.userData.fieldSummary.stateId,'withdrew');
  const preview={...later,stateId:'proposed',fluid:{16:9}};
  r.setSurgical({...input,view:later,preview});
  assert.equal(r.fieldOptics,null);assert.equal(shader.uniforms.uWetVisible.value,false);
  assert.deepEqual([wetReleased,fluidReleased,debrisReleased],[0,0,0]);
  r.setSurgical({...input,view:irrigated});
  assert.equal(r.fieldOptics,optics);assert.equal(shader.uniforms.uWetDensity.value,wet);

  const newDebris={...later,stateId:'debris',debris:{15:.7}};
  r.setSurgical({...input,view:newDebris});
  assert.equal(r.fieldOptics.texture,wet);assert.equal(fluid.instanceMatrix.version,matrixVersion);
  assert.equal(r.fieldOptics.group.getObjectByName('field:free-surface'),pool);
  assert.notEqual(r.fieldOptics.group.getObjectByName('field:debris'),debris);
  assert.deepEqual([wetReleased,fluidReleased,debrisReleased],[0,0,1]);
  const newDebrisObject=r.fieldOptics.group.getObjectByName('field:debris');
  r.setSurgical({...input,view:{...newDebris,stateId:'suction',fluid:{}}});
  assert.equal(r.fieldOptics.texture,null);assert.equal(shader.uniforms.uWetVisible.value,false);
  assert.equal(r.fieldOptics.group.getObjectByName('field:debris'),newDebrisObject);
  assert.deepEqual([wetReleased,fluidReleased,debrisReleased],[1,1,1]);

  let finalDisposals=0;newDebrisObject.material.addEventListener('dispose',()=>finalDisposals++);
  r.volume={...r.volume,caseHash:'two'};
  r.setSurgical({...input,view:{...newDebris,stateId:'other',fluid:{}}});
  assert.notEqual(r.fieldOptics.group.getObjectByName('field:debris'),newDebrisObject);
  r.setSurgical(null);r.setSurgical(null);assert.equal(finalDisposals,1);
});

test('normal diffusion is transferred once with exact original source, implicit and legacy worker geometry',async()=>{
  const {displaySurfaceNormals}=await server.ssrLoadModule('/src/viewer/displaySurfaceNormals.ts');
  const shape=[36,12,12],affine=[[-.75,.2,0,12],[0,1.1,.08,22],[0,0,1.5,8],[0,0,0,1]];
  const mask=Uint8Array.from({length:shape.reduce((a,b)=>a*b)},(_,i)=>{
    const x=Math.floor(i/144),y=Math.floor(i/12)%12,z=i%12;
    return Number(((x-29)/6)**2+((y-6)/4)**2+((z-6)/4)**2<=1);
  });
  const base={affine,shape,kind:'brain',displayNormalPasses:3};
  let delivered,transfers=0;
  const previous=globalThis.self;
  globalThis.self={postMessage(result,options){transfers=options?.transfer?.length??0;delivered=structuredClone(result,options);}};
  try{
    const check=(result,reference)=>{
      assert.equal(result.error,undefined);assert.equal(result.displayNormalsPrepared,3);assert.equal(typeof result.displayNormalsMs,'number');
      assert.equal(transfers,5,'normal diffusion replaces the display attribute on the wire');
      for(const key of ['positions','indices','normals','smoothPositions'])assert.deepEqual(result[key],reference[key]);
      assert.deepEqual(result.smoothNormals,displaySurfaceNormals(reference.smoothNormals,reference.indices,affine));
    };
    await server.ssrLoadModule('/src/viewer/surface.worker.ts');
    self.onmessage({data:{...base,name:'legacy',mask:mask.slice()}});
    const legacy=prepareSurface(mask,shape,affine,'brain');check(delivered,legacy);
    const fair=delivered;
    retainSurface(mask,affine,'brain',fair,shape);
    assert.equal(cachedSurface(mask,affine,'brain',shape,true),undefined);
    assert.equal(cachedSurface(mask,affine,'brain',shape,true,undefined,3),fair);
    assert.equal(cachedSurface(mask,affine,'brain',shape,true,undefined,10),undefined,'another pass count is not the same lighting');
    self.onmessage({data:{...base,name:'raw',displaySmoothing:false,mask:mask.slice()}});
    assert.equal(delivered.displayNormalsPrepared,undefined);assert.equal(transfers,3);assert.deepEqual(delivered.normals,legacy.normals);

    const owner={owner:Uint16Array.from(mask),protectedRegions:[]};
    await server.ssrLoadModule('/src/viewer/incrementalSurface.worker.ts');
    self.onmessage({data:{...base,jobId:1,layerId:'brain',identity:'start',previousIdentity:'',mask:mask.slice(),partition:{key:'grid',reference:owner}}});
    const implicit=prepareSurface(mask,shape,affine,'brain',true,owner);check(delivered,implicit);
    const index=(31*12+6)*12+6,edited=mask.slice();edited[index]=0;
    self.onmessage({data:{...base,jobId:2,layerId:'brain',identity:'cut',previousIdentity:'start',indices:Uint32Array.of(index),values:Uint8Array.of(0),partition:{key:'grid'}}});
    assert.equal(delivered.work.incremental,true);check(delivered,prepareSurface(edited,shape,affine,'brain',true,owner));
    self.onmessage({data:{...base,jobId:3,layerId:'brain',identity:'undo',previousIdentity:'cut',indices:Uint32Array.of(index),values:Uint8Array.of(1),partition:{key:'grid'}}});
    check(delivered,implicit);
  }finally{globalThis.self=previous;}
});
test('a local accepted movement preserves registered microscope contrast on the remaining anatomy',()=>{
  const r=renderer(),input=interaction(),mesh=new THREE.Mesh();
  mesh.userData.corticalSignalEnabled={value:false};mesh.userData.nativeCortex=false;
  r.surfaces=new Map([['brain',mesh]]);
  r.workspaceSettings={operativeView:'surgeon',microscope:{tissueStyle:'illustrative'}};
  r.setSurgical(input);assert.equal(mesh.userData.corticalSignalEnabled.value,true);
  r.setSurgical({...input,view:{...input.view,moved:[[13,13]],deformation:{13:[.04,0,0]}}});
  assert.equal(mesh.userData.corticalSignalEnabled.value,true);
  r.setSurgical({...input,view:{...input.view,moved:[[13,14]]}});assert.equal(mesh.userData.corticalSignalEnabled.value,true);
  r.setSurgical(input);assert.equal(mesh.userData.corticalSignalEnabled.value,true);
  r.workspaceSettings.microscope.tissueStyle='labels';assert.equal(r.showCorticalSignal(mesh),false);
  r.workspaceSettings={presentation:'segmentation'};assert.equal(r.showCorticalSignal(mesh),false);
  mesh.userData.nativeCortex=true;assert.equal(r.showCorticalSignal(mesh),true);
});
test('declared synthetic MRI contrast stays off retained and cut tissue in the opaque microscope',()=>{
  const r=renderer(),shape=[8,8,8],affine=interaction().view.scene.affine;
  const mri=Float32Array.from({length:512},(_,index)=>index);
  const mriTexture=new THREE.Data3DTexture(mri,...shape);
  const mask=new Uint8Array(mri.length).fill(1);
  const layers=['grayMatter','whiteMatter','tract','tumor'].map(kind=>
    ({name:kind,kind,displayKind:kind,mask,color:'#996666',generatedFinish:true}));
  const bound= {name:'bound cortex',kind:'brain',displayKind:'cerebral-cortex',mask,color:'#996666',
    appearanceSource:{seriesId:'legacy-t1',modality:'T1',data:mri,shape,affine}};
  const volume={syntheticLesionSignal:true,shape,affine,mri,compartments:[...layers,bound]};
  const buffers={positions:new Float32Array([0,0,0,1,0,0,0,1,0]),normals:new Float32Array([0,0,1,0,0,1,0,0,1]),smoothingPrepared:false};
  const settings={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
  Object.assign(r,{volume,affine,mriTexture,defaultWindow:[0,511],corticalSignals:new Map(),extraClipPlanes:[],
    workspaceSettings:settings,scenarioAudit:false});
  r.surfaces=new Map(volume.compartments.map(layer=>[layer.name,r.makeSurface(layer,buffers).mesh]));
  const sourcePieces=[
    ['grayMatter','grayMatter',new THREE.Mesh(undefined,r.sourceMaterial('grayMatter','grayMatter','surface'))],
    ['tumor','tumor',new THREE.Mesh(undefined,r.sourceMaterial('tumor','tumor','surface'))],
    ['grayMatter','soft_tissue',new THREE.Mesh(undefined,r.sourceMaterial('grayMatter','soft_tissue','cavity'))],
  ];
  r.sourceScene={replaced:new Set(),appearance(_visible,apply){for(const [name,kind,mesh] of sourcePieces)apply(mesh,name,kind);}};
  const compileSignal=material=>{
    const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    material.onBeforeCompile(shader,{});
    assert.equal(shader.uniforms.uCorticalScan.value,mriTexture);
    assert.match(shader.fragmentShader,/if\(uCorticalSignalEnabled&&/);
    return shader.uniforms.uCorticalSignalEnabled;
  };
  const voxelMeshes=[...r.surfaces.values()],sourceMeshes=sourcePieces.map(([, ,mesh])=>mesh);
  const meshes=[...voxelMeshes,...sourceMeshes], geometries=meshes.map(mesh=>mesh.geometry);
  const uniforms=meshes.map(mesh=>compileSignal(mesh.material));
  const refresh=()=>{r.updateCorticalSignalAppearance();r.applySourceAppearance();};
  const check=expected=>assert.deepEqual(uniforms.map(uniform=>uniform.value),uniforms.map(()=>expected));
  try{
    check(false);
    for(const key of ['inspectionCutaway','inspectionTransparency']){
      settings.microscope[key]=true;refresh();check(true);
      settings.microscope[key]=false;refresh();check(false);
    }
    r.setScenarioAudit(true);check(true);
    settings.microscope.tissueStyle='labels';refresh();check(false);
    settings.microscope.tissueStyle='operative';
    r.setScenarioAudit(false);check(false);
    r.workspaceSettings={presentation:'segmentation'};refresh();
    assert.equal(uniforms[4].value,true,'source-bound cortex remains available outside operative optics');
    r.workspaceSettings=settings;
    delete volume.syntheticLesionSignal;refresh();check(true);
    assert.deepEqual(meshes.map(mesh=>mesh.geometry),geometries);
    assert.equal(r.volume.mri,mri);
  }finally{
    for(const mesh of meshes){mesh.material.dispose();mesh.geometry.dispose();}
    mriTexture.dispose();
  }
});
test('the submitted conditioned vessel surface keeps accepted displacement after support removal',()=>{
  const r=renderer(),input=interaction(),shape=[3,3,3],name='TOF candidate vessel';
  const owner=new Uint16Array(27),mask=new Uint8Array(27),site=13,support=14;
  owner[site]=2;owner[support]=1;mask[site]=1;
  const source=new THREE.BufferGeometry();
  source.setAttribute('position',new THREE.Float32BufferAttribute([1,1,1.5,.8,1,1.5,1,.8,1.5],3));
  const smooth=source.clone(),mesh=new THREE.Mesh(smooth);
  r.volume={shape,mri:new Float32Array(27),compartments:[{name,kind:'vessel',mask}]};
  r.surfaces=new Map([[name,mesh]]);r.surfaceGeometry=new Map([[name,{source,smooth}]]);
  registerModeledAnatomy({shape,mri:r.volume.mri},r.volume,'mapped',[],{owner,protectedRegions:[2]});
  const schema='resectionlab.generated-glioma-materials.v1',view={...input.view,stateId:'supported',
    scene:{...input.view.scene,source:{procedurePolicySourceClass:'acquired-or-unknown'},
      regions:[{id:1,name:'Pad',material:'soft_tissue'},{id:2,name,material:'vessel'}]},
    physics:{brain:{model:schema,assignment:{schema,kind:'assigned-generated-research',
      vesselMotionModel:'retained-source-segments-v1',vesselAttachments:[[site,support]]}}},
    moved:[[site,site],[support,support]],deformation:{[site]:[0,0,.16],[support]:[0,0,.16]}};
  r.setSurgical({...input,view});
  assert(Math.abs(mesh.geometry.getAttribute('position').getZ(0)-1.66)<1e-6);
  const report=r.displayedVesselMotion(view);
  assert.equal(report[0].layer,name);
  assert.equal(report[0].movedVertices,3);
  assert(Math.abs(report[0].maxSubvoxelVertexOffsetMm-.16)<1e-6);
  const after={...view,stateId:'support-removed',removed:[support],moved:[[site,site]],deformation:{[site]:[0,0,.16]}};
  r.setSurgical({...input,view:after});
  assert.deepEqual(r.displayedVesselMotion(after),report);
  assert.equal(source.getAttribute('position').getZ(0),1.5);
  const stationary={...after,stateId:'resting',moved:[],deformation:{}};
  r.setSurgical({...input,view:stationary});
  assert.deepEqual(r.displayedVesselMotion(stationary),[]);
  assert.equal(mesh.geometry.getAttribute('position').getZ(0),1.5);
});
test('Q1 displacement picks the accepted physical face, preserves an unmodeled island in the same layer and restores on exit',()=>{
  const r=renderer(),input=interaction(),shape=[5,5,5],mask=new Uint8Array(125);
  mask[31]=1;mask[93]=1;
  const layer={name:'body',mask},sourceMesh=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  r.volume={shape,compartments:[layer]};r.anatomy=new THREE.Group();r.affine=input.view.scene.affine;
  r.surfaces=new Map([['body',sourceMesh]]);r.surfaceGeometry=new Map();r.visible={};r.replayGroup=new THREE.Group();
  r.sourcePlane={visible:false};r.panes={anatomy:{dataset:{},getBoundingClientRect:()=>({left:0,top:0,width:100,height:100})}};
  r.pickRay=new THREE.Raycaster();r.camera=new THREE.PerspectiveCamera(30,1,.01,100);
  r.camera.position.set(1,1,9);r.camera.lookAt(1,1,1);r.camera.updateMatrixWorld(true);
  input.view={...input.view,metrics:{},scene:{...input.view.scene,shape},
    planarBladeManeuver:{declarationId:'fixed-domain',contactSurface:{sourceIds:[31],triangles:[[0,1,2]],positionsMm:[[.5,.5,1.425],[1.5,.5,1.425],[1,1.5,1.425]]}}};
  r.setSurgical(input);
  assert.equal(sourceMesh.visible,false);const island=r.planarRemainder.get('body');
  island.geometry.computeBoundingBox();
  assert.deepEqual(island.geometry.boundingBox.min.toArray(),[2.5,2.5,2.5]);
  assert.deepEqual(island.geometry.boundingBox.max.toArray(),[3.5,3.5,3.5]);
  let name;const hit=r.pick(50,50,value=>name=value);
  assert.equal(name,'body');assert(Math.abs(hit[2]-1.425)<1e-6);
  r.setSurgical({...input,view:{...input.view,stateId:'next'}});assert.equal(r.planarRemainder.get('body'),island);
  r.setSurgical({...input,view:{...input.view,planarBladeManeuver:undefined}});
  assert.equal(sourceMesh.visible,true);assert.equal(r.planarRemainder.size,0);
  assert.equal(mask[31]+mask[93],2);
});

function sourceMotionFixture(){
  const {r,derive}=modeledFixture(),volume=derive([22]),owner=new Uint16Array(120),workers=[],ready=[];
  const previous=globalThis.Worker;
  globalThis.Worker=class{
    messages=[];
    constructor(){workers.push(this);}
    postMessage(message){this.messages.push(message);}
    terminate(){this.terminated=true;}
  };
  r.volume=volume;r.workspaceSettings={operativeView:'surgeon'};
  const walls=[{index:4,adjacent:[5],unresolved:[true,false],exterior:false},{index:5,adjacent:[4],unresolved:[false,true],exterior:false}];
  const paths=new Map([4,5,6].map(index=>[index,{id:String(index),pointsRasMm:[[0,0,0],[0,0,1]]}]));
  const newScene=name=>{
    const asset={caseHash:volume.caseHash,name};
    return {asset,picks:[name+'-installed'],prepareVesselMotion(){
      return {plan:{source:{asset,owner,vesselRegions:new Set([2])},walls,paths,removed:new Set()},counts:new Map()};
    }};
  };
  const installScene=scene=>{r.omittedModelLayers=new Set(['brain']);r.setSourceSurfaces(scene.asset);r.sourceScene=scene;};
  const request=(stateId,shift)=>({view:{stateId,scene:{sceneId:'scene'},operativeExposureV1:{},brainShiftV1:shift},practiceHud:{episodeId:'live'},
    onDisplayReady:view=>ready.push(view.stateId)});
  r.setSurgical=function(value,prepared){
    this.surgicalInteraction=value;this.installedInteraction=value;
    this.sourceScene.picks=[value.view.stateId];this.installedMotion=prepared;
  };
  const old=request('old');installScene(newScene('first'));r.setSurgical(old);r.queueSurgicalPublication(old);r.finishSurgicalFrame();
  const flush=async()=>new Promise(resolve=>setImmediate(resolve));
  const complete=(worker,cookMs,receive=worker.onmessage)=>{
    const job=worker.messages.at(-1);
    if(job.type==='shift'){
      const grid={size:[1,1,1],data:new Uint8Array([128,128,129,255])};
      receive({data:{seq:job.seq,type:'shift',grid,cookMs}});
      return;
    }
    const output=job.plan.walls.map(({index})=>({index,positions:new Float32Array([0,0,0]),normals:new Float32Array([1,0,0]),
      indices:new Uint16Array([0,0,0]),cells:new Int32Array([22]),rimTriangles:0}));
    receive({data:{seq:job.seq,type:'vessels',walls:output,cookMs}});
  };
  return {r,newScene,installScene,volume,workers,ready,request,flush,complete,restore(){r.stopSourceMotion(true);globalThis.Worker=previous;}};
}

test('registered source preparation retains old physical picks and acknowledges only a current fenced result',async()=>{
  const f=sourceMotionFixture();
  try{
    const {r,volume,workers,ready,request,newScene,installScene,flush,complete}=f;
    r.installSurgicalState(volume,request('retired-source'),true);
    const obsolete=workers.map(worker=>({worker,receive:worker.onmessage}));
    const previous=r.surgicalInteraction;
    const next=newScene('new');installScene(next);
    assert(obsolete.every(({worker})=>worker.terminated));
    const live=request('live',{started:true,currentPeakMm:1,state:{gravityRasUnit:[1,0,0]},display:{},resolved:{},declaration:{}});
    r.installSurgicalState(volume,live,true);
    assert.equal(r.surgicalInteraction,previous);assert.deepEqual(next.picks,['new-installed']);assert.deepEqual(ready,['old']);
    for(const {worker,receive} of obsolete)complete(worker,1,receive);
    const current=workers.slice(2);
    for(const worker of current.slice(0,2)){
      const {plan}=worker.messages.at(-1);
      assert.deepEqual(Object.keys(plan).sort(),['paths','removed','walls']);
      assert.deepEqual([...plan.paths.keys()],plan.walls.flatMap(wall=>[wall.index,...wall.adjacent]));
      assert.ok([...plan.paths].every(([index,path])=>path.id===String(index)));
    }
    complete(current[2],500);complete(current[1],1);
    await flush();
    assert.equal(r.surgicalInteraction,previous,'independent worker clocks must not order accepted installs');
    complete(current[0],20);await flush();
    assert.equal(r.installedInteraction,live);assert.deepEqual(next.picks,['live']);
    assert.deepEqual(r.installedMotion.vessels.walls.map(wall=>wall.index),[4,5]);
    assert.ok(r.installedMotion.shift.grid);
    assert.deepEqual(ready,['old']);r.finishSurgicalFrame(previous);assert.deepEqual(ready,['old']);
    r.finishSurgicalFrame();assert.deepEqual(ready,['old','live']);
  }finally{f.restore();}
});

test('failure to load source motion workers falls back once and still waits for the GPU fence',async()=>{
  const f=sourceMotionFixture();
  try{
    const {r,volume,workers,ready,request,flush}=f;
    const first=request('fallback'),refreshed={...first,onDisplayReady:view=>ready.push(view.stateId+'-latest')};
    assert(r.installSurgicalState(volume,first,true));
    assert(r.installSurgicalState(volume,refreshed,true));assert.equal(workers.length,2);
    assert.deepEqual(r.sourceScene.picks,['old']);
    workers[0].onerror();await flush();
    assert(workers.every(worker=>worker.terminated));
    assert.equal(r.installedInteraction,refreshed);assert.equal(r.installedMotion,undefined);
    assert.deepEqual(ready,['old']);r.finishSurgicalFrame();assert.deepEqual(ready,['old','fallback-latest']);
  }finally{f.restore();}
});

test('a ghost-only interaction change skips the accepted display and leaves the same picture as a full install',()=>{
  const input=interaction();
  assert.equal(interactionOnlyChange(input,{...input,pose:{position:[9,9,9],quaternion:[0,0,0,1]},parameters:{jawOpeningMm:1},mode:'translate'}),true);
  for(const change of [{view:{...input.view}},{preview:input.view},{outcome:{status:'accepted'}},{selectedSlot:'right'},{readOnly:true},{effectiveActivation:{left:true}}])
    assert.equal(interactionOnlyChange(input,{...input,...change}),false,JSON.stringify(Object.keys(change)));
  const light=renderer(),full=renderer();light.setSurgical(input);full.setSurgical(input);
  const moved={...input,pose:{position:[5,6,7],quaternion:[0,0,1,0]},mode:'translate'};
  light.setSurgical(moved);
  full.surgicalInteraction=null;full.setSurgical(moved);
  assert.equal(light.displayWork.ghostOnlyUpdates,1);
  assert.deepEqual(light.surgicalGhost.position.toArray(),full.surgicalGhost.position.toArray());
  assert.deepEqual(light.surgicalGhost.quaternion.toArray(),full.surgicalGhost.quaternion.toArray());
  assert.equal(light.surgicalGhost.visible,full.surgicalGhost.visible);
  for(const name of ['left','right'])assert.deepEqual(light.surgicalSlots.get(name).group.position.toArray(),full.surgicalSlots.get(name).group.position.toArray());
});
test('an accepted state shows its instrument poses before its tissue admission and keeps the same drawn tools',()=>{
  const r=renderer(),input=interaction();r.setSurgical(input);
  const left=r.surgicalSlots.get('left').group;
  const view={...input.view,stateId:'next',slots:{...input.view.slots,left:{...input.view.slots.left,position:[4,5,6]}}};
  r.showAcceptedPoses({...input,view});
  assert.equal(r.surgicalSlots.get('left').group,left,'no tool is rebuilt');
  assert.deepEqual(left.position.toArray(),[4,5,6]);
  assert.equal(r.surgicalInteraction.view,input.view,'the accepted display is still the installed state');
  const record=r.engineTrace.take(false);assert.equal(record.poseStateId,'next');assert.deepEqual(record.changed,['pose']);
  r.showAcceptedPoses(r.surgicalInteraction,true);
  assert.deepEqual(left.position.toArray(),[1,2,3],'a failed admission restores the installed poses');
  const exchanged={...input.view,stateId:'exchange',slots:{...input.view.slots,left:{...input.view.slots.left,instrument:'micro_scissors',position:[7,7,7]}}};
  r.showAcceptedPoses({...input,view:exchanged});
  assert.deepEqual(left.position.toArray(),[1,2,3],'a tool whose geometry changes waits for the full admission');
});
test('a held manipulation renders every refresh and idles after the declared time',()=>{
  const r=renderer();let scheduled=0,now=1000;
  const raf=globalThis.requestAnimationFrame,clock=performance.now;
  globalThis.requestAnimationFrame=()=>++scheduled;performance.now=()=>now;
  try{
    Object.assign(r,{frame:0,rendering:false,gpuSync:null,disposed:false,graphicsLost:false,anatomyExport:null,continuousHeld:false,continuousUntil:0});
    assert.equal(r.continuousActive(),false);
    r.setLiveActivity(true);assert.equal(scheduled,1);assert.equal(r.continuousActive(),true);
    r.frame=0;r.setLiveActivity(false);now+=700;assert.equal(r.continuousActive(),true,'continues for the idle window');
    now+=100;assert.equal(r.continuousActive(),false,'idle after CONTINUOUS_IDLE_MS');
  }finally{globalThis.requestAnimationFrame=raf;performance.now=clock;}
});
test('accepted pose packets draw the newest engine pose over an older full state until that state arrives',()=>{
  const r=renderer(),input={...interaction(),practiceHud:{episodeId:'e'}};r.volume={caseHash:'case'};r.setSurgical(input);
  const left=r.surgicalSlots.get('left').group,pose=z=>({left:{instrument:'cusa',position:[1,2,z],quaternion:[0,0,0,1],active:true,inserted:true}});
  r.acceptPosePacket({loopId:'L',quantum:2,stateId:'q2',caseHash:'case',slots:pose(9)});
  assert.deepEqual(left.position.toArray(),[1,2,9]);
  r.acceptPosePacket({loopId:'L',quantum:1,stateId:'q1',slots:pose(5)});
  assert.deepEqual(left.position.toArray(),[1,2,9],'an older quantum never replaces a newer pose');
  r.acceptPosePacket({loopId:'L',quantum:3,stateId:'q3',caseHash:'other',slots:pose(4)});
  assert.deepEqual(left.position.toArray(),[1,2,9],'another case is refused');
  const older={...input.view,stateId:'q1',slots:{...input.view.slots,left:{...input.view.slots.left,position:[1,2,5]}}};
  r.setSurgical({...input,view:older});
  assert.deepEqual(left.position.toArray(),[1,2,9],'an older full state keeps the newer accepted pose drawn');
  assert.equal(r.engineTrace.take(true).poseStateId,'q2');
  const caught={...input.view,stateId:'q2',slots:{...input.view.slots,left:{...input.view.slots.left,position:[1,2,9],active:true}}};
  r.setSurgical({...input,view:caught});
  assert.equal(r.posePacket,null,'the full state of the packet clears the override');
  r.acceptPosePacket({loopId:'L',quantum:4,stateId:'q4',slots:pose(11)});r.posePacket=null;// surgical-live-end
  r.setSurgical({...input,view:{...caught,stateId:'q5'}});
  assert.deepEqual(left.position.toArray(),[1,2,9],'after the loop ends a full state is drawn as it is');
});
test('an episode keeps the instrument at its accepted pose while exchange geometry is pending',()=>{
  const r=renderer(),input={...interaction(),practiceHud:{episodeId:'e'}};
  r.volume={caseHash:'case'};
  r.setSurgical(input);
  const left=r.surgicalSlots.get('left').group,right=r.surgicalSlots.get('right').group;
  r.acceptPosePacket({loopId:'L',quantum:4,stateId:'episode:L:pose:4',persistentEpisode:true,slots:{
    left:{instrument:'micro_scissors',position:[1,2,9],quaternion:[0,0,0,1],active:false,inserted:true},
    right:{instrument:'micro_scissors',position:[3,4,5],quaternion:[0,0,0,1],active:false,inserted:true},
  }});
  assert.equal(left.visible,true);
  assert.deepEqual(left.position.toArray(),[1,2,9]);
  assert.equal(r.surgicalSlots.get('left').group,left);
  assert.deepEqual(right.position.toArray(),[3,4,5]);
  r.setSurgical({...input,view:{...input.view,stateId:'episode:L:2'}});
  assert.equal(r.surgicalSlots.get('left').group,left);
  r.setSurgical({...input,view:{...input.view,stateId:'episode:L:3',slots:{...input.view.slots,left:slot('micro_scissors')}}});
  const exchanged=r.surgicalSlots.get('left').group;
  assert.notEqual(exchanged,left);
  assert.equal(exchanged.name,'instrument:micro_scissors');
  assert.deepEqual(exchanged.position.toArray(),[1,2,9]);
  assert.equal(r.engineTrace.take(true).poseRevision,4);
});
test('A4: a native POSE waits for the drawn geometry of its tick, then pose and geometry are installed for one frame together',()=>{
  const r=renderer(),input={...interaction(),practiceHud:{episodeId:'e'}};
  r.volume={caseHash:'case'};
  Object.assign(r,{heldPoses:[],settledEpisode:null,poseHoldsReleased:[]});
  const display=revision=>({episodeId:'L',revision,fieldRevisions:{},stale:[]});
  r.setSurgical({...input,view:{...input.view,stateId:'episode:L:3',episodeDisplay:display(3)}});
  const left=r.surgicalSlots.get('left').group,pose=(quantum,z,geometryRevision)=>({loopId:'L',quantum,stateId:`episode:L:pose:${quantum}`,persistentEpisode:true,geometryRevision,
    slots:{left:{instrument:'cusa',position:[1,2,z],quaternion:[0,0,0,1],active:false,inserted:true}}});
  r.acceptPosePacket(pose(4,7,3));
  assert.deepEqual(left.position.toArray(),[1,2,7],'geometry of revision 3 is drawn: installed at once');
  r.acceptPosePacket(pose(5,8,5));
  r.acceptPosePacket(pose(6,9,6));
  assert.deepEqual(left.position.toArray(),[1,2,7],'the tick 5 field is not drawn: both stay at the older tick');
  assert.equal(r.heldPoses.length,2);
  r.setSurgical({...input,view:{...input.view,stateId:'episode:L:5',episodeDisplay:display(5)}});
  r.releaseHeldPoses();
  assert.deepEqual(left.position.toArray(),[1,2,8],'the newest POSE covered by the drawn FIELD is installed');
  assert.deepEqual(r.heldPoses.map(p=>p.quantum),[6]);
  assert.deepEqual(r.poseHoldsReleased.map(p=>p.quantum),[5]);
  r.acceptPosePacket({...pose(7,10,0),geometryRevision:0});
  assert.deepEqual(left.position.toArray(),[1,2,8],'a later POSE stays behind a held one');
});
test('live microscope steering places the editable pose beside the accepted instrument',()=>{
  const r=renderer(),input={...interaction(),mode:'translate',practiceHud:{episodeId:'e'}};
  r.workspaceSettings={operativeView:'surgeon'};
  r.camera=new THREE.PerspectiveCamera(45,1,.1,1000);
  r.camera.position.set(1,2,50);
  r.camera.updateMatrixWorld();
  r.controls.target=new THREE.Vector3(...input.pose.position);
  r.setSurgical(input);
  const target=r.surgicalGhost.position.clone().project(r.camera);
  assert.ok(Math.abs(target.x-.72)<1e-9&&Math.abs(target.y-.46)<1e-9);
  assert.deepEqual(r.surgicalSlots.get('left').group.position.toArray(),input.pose.position);
  assert.ok(r.surgicalGhost.position.clone().sub(r.surgicalGhostOffset).distanceTo(r.controls.target)<1e-9);
});
test('the live microscope hides withdrawn tools and keeps inserted tools visible',()=>{
  const r=renderer(),input={...interaction(),selectedSlot:'right',mode:'steer',practiceHud:{episodeId:'e'}};
  r.workspaceSettings={operativeView:'surgeon'};
  input.view.episodeDisplay={episodeId:'e',revision:1,fieldRevisions:{}};
  input.view.operativeExposureV1={bodies:{scalp:{seamEdges:[]},bone:{seamEdges:[]},dura:{seamEdges:[]}},exteriorNormalRas:[0,0,1]};
  input.view.catalog=[tool('frazier_suction'),tool('cusa'),tool('brain_retractor')];
  input.view.slots={
    left:{...slot('frazier_suction'),inserted:false,position:[-31,16,125]},
    right:{...slot('cusa'),inserted:true},
  };
  r.setSurgical(input);
  const frazier=r.surgicalSlots.get('left').group,cusa=r.surgicalSlots.get('right').group;
  assert.equal(frazier.visible,false);
  assert.deepEqual(frazier.position.toArray(),[-31,16,125]);
  assert.equal(cusa.visible,true);
  assert.equal(r.surgicalGhost.visible,true);

  const withdrawn={...input.view.slots.right,inserted:false,position:[-4,23,145]};
  r.acceptPosePacket({loopId:'e',quantum:2,stateId:'withdrawn',persistentEpisode:true,slots:{right:withdrawn}});
  assert.equal(frazier.visible,false);
  assert.equal(cusa.visible,false);
  assert.deepEqual(cusa.position.toArray(),withdrawn.position);
  const view={...input.view,stateId:'withdrawn',slots:{...input.view.slots,right:withdrawn}};
  r.setSurgical({...input,view,mode:'navigate'});
  assert.equal(frazier.visible,false);
  assert.equal(cusa.visible,false);

  const withRetractor={...view,stateId:'retractor',slots:{...view.slots,left:{...slot('brain_retractor'),inserted:true}}};
  r.setSurgical({...input,view:withRetractor});
  const retractor=r.surgicalSlots.get('left').group;
  assert.equal(retractor.name,'instrument:brain_retractor');
  assert.equal(retractor.visible,true);
  assert.equal(retractor.children[0].material.opacity,1);
  r.acceptPosePacket({loopId:'e',quantum:3,stateId:'reinserted',persistentEpisode:true,slots:{right:input.view.slots.right}});
  assert.equal(r.surgicalSlots.get('right').group,cusa);
  assert.equal(cusa.visible,true);
  assert.equal(cusa.children[0].material.opacity,1);
  assert.equal(cusa.children[0].material.depthWrite,true);
  assert.equal(retractor.visible,true);
});
test('admission slices run after a presented frame, newest per key, within the slice budget, and hold the settled flag',async()=>{
  const r=renderer(),ran=[];let settled=0;
  Object.assign(r,{disposed:false,admissionSliceTimer:null,deferredStates:[],deferredWaiters:[],panes:{anatomy:{dataset:{}}},onError:e=>{throw Error(e);}});
  r.deferredStates.push({stateId:'s1',acceptedAt:0});
  r.scheduleAdmissionSlice('surfaces',()=>ran.push('old'));
  r.scheduleAdmissionSlice('surfaces',()=>ran.push('surfaces-new'),'tissue');
  r.scheduleAdmissionSlice('cavity',()=>{ran.push('cavity');const until=performance.now()+6;while(performance.now()<until);});
  r.scheduleAdmissionSlice('coat',()=>ran.push('coat'),'liquid');
  assert.equal(r.deferredPending,true);assert.equal(r.panes.anatomy.dataset.deferredPending,'1');
  r.deferredSettled().then(()=>settled++);
  r.engineTrace.take(true);
  r.queueAdmissionSlices();await new Promise(resolve=>setTimeout(resolve,5));
  assert.deepEqual(ran,['surfaces-new','cavity'],'newest per key; a task stops once the budget is spent');
  assert.equal(r.deferredPending,true);assert.equal(settled,0);
  assert.deepEqual(r.engineTrace.take(false).changed.sort(),['geometry','tissue']);
  r.queueAdmissionSlices();await new Promise(resolve=>setTimeout(resolve,5));
  assert.deepEqual(ran,['surfaces-new','cavity','coat']);
  assert.equal(r.deferredPending,false);await Promise.resolve();assert.equal(settled,1);
  assert.equal(r.panes.anatomy.dataset.deferredPending,'0');assert.equal(r.displayWork.admissionSlices,3);
});

test('leaving a native episode detaches its registered field and only that episode can reclaim it',()=>{
  const {r,source,derive}=modeledFixture();
  source.compartments[0].provenance='source cortex';
  const volume=derive([22]);
  const asset={caseHash:source.caseHash,grid:{shape:source.shape,affine:source.affine}};
  r.scene=new THREE.Scene();
  let disposed=0;
  const scene={asset,group:new THREE.Group(),dispose(){disposed++;}};
  r.scene.add(scene.group);
  const view={nativeWorldV1:{},episodeDisplay:{episodeId:'one'}};
  r.sourceScene=scene;
  r.sourceAsset=null;
  r.surgicalInteraction={view};
  r.attachSourceScene(undefined,volume);
  r.surgicalInteraction=null;
  assert.equal(scene.group.parent,null);
  assert.equal(r.episodeSource('one','other'),undefined);
  assert.equal(r.episodeSource('two',source.caseHash),undefined);
  r.sourceAsset=r.episodeSource('one',source.caseHash);
  assert.equal(r.sourceAsset,asset);
  assert.equal(r.buildSourceScene(volume,view),scene);
  r.modelStage={sourceScene:scene,prepared:new Map()};
  r.clearModelStage();
  assert.equal(disposed,0);
  r.attachSourceScene(scene);
  assert.equal(scene.group.parent,r.scene);
  r.sourceAsset=null;
  r.surgicalInteraction={view};
  r.attachSourceScene(undefined,volume);
  r.releaseEpisodeSource('two');
  assert.equal(disposed,0);
  r.releaseEpisodeSource('one');
  assert.equal(disposed,1);
  assert.equal(r.episodeSource('one',source.caseHash),undefined);
});

test('late React effect for an installed native unit leaves its successor and credit pending',()=>{
  const {r,source}=modeledFixture();
  const request=(episodeId,revision)=>({view:{nativeWorldV1:{},episodeDisplay:{episodeId,revision}},onUnitInstalled(){}});
  const prior=request('live',42),successor=request('live',43);
  r.surgicalInteraction=prior;
  r.pendingCorticalState={next:source,interaction:successor,sourceOnly:true};
  const admissions=[];
  r.installAcceptedSurgicalState=(_,value)=>{admissions.push(value);return true;};
  assert(r.installSurgicalState(source,{...prior}));
  assert.equal(r.pendingCorticalState.interaction,successor);
  assert.deepEqual(admissions,[]);
  assert(r.installSurgicalState(source,successor));
  r.surgicalInteraction=successor;r.pendingCorticalState=null;
  assert.equal(r.installSurgicalState(source,prior),false);
  const reset=request('reset',1),preview={...prior,preview:prior.view};
  assert(r.installSurgicalState(source,reset));assert(r.installSurgicalState(source,preview));
  assert.deepEqual(admissions,[successor,reset,preview]);
});

test('direct native credit needs the submitted hands and geometry of that exact publication',()=>{
  const {r}=modeledFixture(),refs=process.env.RESECTIONLAB_REFERENCE_PATHS;
  const receipts=[],request=revision=>({
    view:{nativeWorldV1:{},episodeDisplay:{episodeId:'L',revision}},
    onUnitInstalled:view=>receipts.push(view.episodeDisplay.revision)
  });
  try{
    process.env.RESECTIONLAB_REFERENCE_PATHS='native-first-surface';
    const first=request(8),later=request(9);
    r.surgicalInteraction=first;
    r.queueSurgicalPublication(first);
    r.creditInstalledUnit();
    r.creditInstalledUnit(first);
    assert.deepEqual(receipts,[]);
    r.lastSubmittedSurgicalView=first.view;
    r.creditInstalledUnit(later);
    assert.deepEqual(receipts,[]);
    r.creditInstalledUnit(first);
    assert.deepEqual(receipts,[8]);
    assert.equal(r.pendingSurgicalPublication,first);
    r.surgicalInteraction=later;
    r.sourceScene={episodeWallStatus:{episodeId:'L',fieldRevision:9,pending:true}};
    r.queueSurgicalPublication(later);
    r.lastSubmittedSurgicalView=later.view;
    r.creditInstalledUnit(first);
    r.creditInstalledUnit(later);
    assert.deepEqual(receipts,[8]);
    r.sourceScene.episodeWallStatus.pending=false;
    r.creditInstalledUnit(first);
    assert.deepEqual(receipts,[8]);
    r.creditInstalledUnit(later);
    assert.deepEqual(receipts,[8,9]);
    process.env.RESECTIONLAB_REFERENCE_PATHS='native-first-surface,native-worker-first';
    const worker=request(10);
    r.surgicalInteraction=worker;
    r.queueSurgicalPublication(worker);
    r.creditInstalledUnit(worker);
    assert.deepEqual(receipts,[8,9,10]);
  }finally{
    if(refs===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    else process.env.RESECTIONLAB_REFERENCE_PATHS=refs;
  }
});

test('a deferred depth probe can only read the same submitted native scene and camera', () => {
  const r=Object.create(VolumeRenderer.prototype);
  const view={nativeWorldV1:{},episodeDisplay:{episodeId:'case'}};
  Object.assign(r,{depthSubmission:{serial:12,scene:4,resolved:3},renderSerial:12,sceneRevision:4,
    lastSubmittedSurgicalView:view,surgicalInteraction:{view},gpuSync:{}});
  assert.equal(r.submittedSurface(12,'case'),'microscope:3');
  assert.equal(r.submittedSurface(12,'other'),null);
  assert.equal(r.submittedSurface(11,'case'),null);
  delete r.depthSubmission.resolved;
  assert.equal(r.submittedSurface(12,'case'),'frame:12');
  for(const [k,v] of Object.entries({sceneRevision:5,renderSerial:13,gpuSync:null,graphicsLost:true,disposed:true,
      surgicalInteraction:{view:{...view}},lastSubmittedSurgicalView:null,depthSubmission:undefined})){
    const before=r[k];r[k]=v;assert.equal(r.submittedSurface(12,'case'),null,k);r[k]=before;
  }
});

test('R1: the depth ray is answered again only when the installed scene, the ray or the clip changed', () => {
  const r = Object.create(VolumeRenderer.prototype);
  let rays = 0, distance = 12;
  const region = {name: 'cortex', material: 'brain'};
  Object.assign(r, {pickRay: new THREE.Ray(), sceneRevision: 4, clipPlane: null, extraClipPlanes: [],
    surgicalInteraction: {view: {scene: {regions: [region]}}},
    firstSurfaceHit() { rays++; return {distance, object: {name: 'wall', userData: {compartment: 'cortex'}}}; }});
  const origin = [1, 2, 3], axis = [0, 0, 1];
  const first = r.surfaceAlong(origin, axis);
  assert.deepEqual(first, {distance: 12, material: 'brain', object: 'wall'});
  first.distance = -1;                                   // a caller's edit never reaches the held answer
  assert.deepEqual(r.surfaceAlong(origin, axis), {distance: 12, material: 'brain', object: 'wall'});
  assert.equal(rays, 1);
  distance = 9; r.sceneRevision++;                       // an installation, pose or camera change
  assert.equal(r.surfaceAlong(origin, axis).distance, 9);
  assert.equal(r.surfaceAlong([1, 2, 3.5], axis).distance, 9);   // the tip moved
  assert.equal(rays, 3);
  r.clipPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 2);  // a clip change recomputes even at one revision
  r.surfaceAlong([1, 2, 3.5], axis);
  assert.equal(rays, 4);
  r.requestedSourceMotion = {};                          // moving source geometry: always recomputed
  r.surfaceAlong([1, 2, 3.5], axis); r.surfaceAlong([1, 2, 3.5], axis);
  assert.equal(rays, 6);
});

test('A4: heat leaves hands free but a cut holds both its own pose and every later heat pose',()=>{
  const r=renderer(),input={...interaction(),practiceHud:{episodeId:'e'}};
  Object.assign(r,{volume:{caseHash:'case'},heldPoses:[],settledEpisode:null,poseHoldsReleased:[]});
  const install=revision=>{
    const episodeDisplay={episodeId:'L',revision,fieldRevisions:{},stale:[]};
    r.setSurgical({...input,view:{...input.view,stateId:`episode:L:${revision}`,episodeDisplay}});
    r.releaseHeldPoses();
  };
  const step=(quantum,geometryRevision)=>r.acceptPosePacket({loopId:'L',quantum,persistentEpisode:true,
    geometryRevision,stateId:`episode:L:pose:${quantum}`,
    slots:{left:{instrument:'cusa',position:[1,2,quantum],quaternion:[0,0,0,1],active:false,inserted:true}}});
  install(1);
  const z=()=>r.surgicalSlots.get('left').group.position.z;
  step(2,1);step(3,1);
  assert.equal(z(),3);
  step(4,4);step(5,4);step(6,4);
  assert.equal(z(),3);
  assert.deepEqual(r.heldPoses.map(p=>p.quantum),[4,5,6]);
  install(4);
  assert.equal(z(),6);
  assert.equal(r.heldPoses.length,0);
  step(7,7); // first tick after a reset
  assert.equal(z(),6);
  install(7);
  assert.equal(z(),7);
});
