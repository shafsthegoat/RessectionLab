import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
import * as THREE from 'three';

// The order of the source-surface reply and the first rehearsal state must not change the picture:
// layers chosen by "source surfaces exist" (bed ooze beads, the pool and wet coat on the displayed floor)
// are rebuilt when the source scene arrives after the state. Real renderer methods, CPU-only seams.
let server,cache,VolumeRenderer,OperativeSourceScene,SurgicalWetting;
before(async()=>{
  cache=await fs.mkdtemp(path.join(os.tmpdir(),'source-scene-order-'));
  server=await createServer({root:fileURLToPath(new URL('../../',import.meta.url)),cacheDir:cache,logLevel:'error',server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  VolumeRenderer=(await server.ssrLoadModule('/src/viewer/VolumeRenderer.ts')).VolumeRenderer;
  ({OperativeSourceScene}=await server.ssrLoadModule('/src/viewer/operativeSourceScene.ts'));
  ({SurgicalWetting}=await server.ssrLoadModule('/src/viewer/surgicalFieldOptics.ts'));
});
after(async()=>{await server?.close();if(cache)await fs.rm(cache,{recursive:true,force:true,maxRetries:3,retryDelay:20});});

function rig(){
  const view={stateId:'s1',scene:{sceneId:'scene'},fieldFilmSupportV1:null,vesselBleedingV1:{oozeCells:{1:{}}}};
  const beads=[],fieldCalls=[];
  const scenarios={group:new THREE.Group(),drawBedOoze:true,setWoundSnap(){},setClipping(){},syncSurfaces(){},
    update(){beads.push(this.drawBedOoze);}};
  const floor={triangles:[]};
  const fieldGroup=new THREE.Group();
  const resources={update(_view,_hash,audit,film,coat){fieldCalls.push({audit,coat});return {group:fieldGroup};}};
  const r=Object.assign(Object.create(VolumeRenderer.prototype),{
    surgicalInteraction:{view},scenarios,scene:new THREE.Scene(),affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],
    extraClipPlanes:[],clipPlane:null,scenarioAudit:false,surfaces:new Map(),volume:{caseHash:'h',compartments:[]},
    surgicalFieldResources:resources,surgicalEffects:new THREE.Group(),fieldOptics:null,
    scenarioSurfaces:()=>[],refreshSourceScene(){},updateFieldAppearance(){},requestRender(){}});
  const source={fluidFloorGeometry:()=>floor,nearestVesselPoint:p=>p};
  return {r,view,beads,fieldCalls,floor,fieldGroup,source};
}

test('source scene arriving after the rehearsal state removes the beads and puts the pool on the floor',()=>{
  const {r,view,beads,fieldCalls,floor,fieldGroup,source}=rig();
  // The state is installed first: no source scene yet, so the voxel-era beads are chosen.
  r.updateScenarios(view);
  assert.deepEqual(beads,[true]);
  // Then the asset reply builds the source scene.
  r.sourceScene=source;
  r.afterSourceSceneChange();
  assert.equal(beads.at(-1),false,'beads must be withdrawn once source surfaces draw the ooze');
  assert.equal(fieldCalls.at(-1).coat,floor,'the pool and wet coat must be rebuilt on the displayed floor');
  assert.equal(r.fieldOptics.group,fieldGroup);
  assert.equal(fieldGroup.parent,r.surgicalEffects,'a field built here is installed in the effects group');
});

test('either order gives the same choice of layers',()=>{
  const late=rig(),early=rig();
  late.r.updateScenarios(late.view);late.r.sourceScene=late.source;late.r.afterSourceSceneChange();
  early.r.sourceScene=early.source;early.r.updateScenarios(early.view);
  assert.equal(late.beads.at(-1),early.beads.at(-1));
  assert.equal(late.fieldCalls.at(-1).coat,late.floor);
});

test('a preview state does not rebuild the accepted field',()=>{
  const {r,view,fieldCalls,source}=rig();
  r.surgicalInteraction={view,preview:{...view,stateId:'p'}};
  r.sourceScene=source;r.afterSourceSceneChange();
  assert.equal(fieldCalls.length,0);
});

test('illustrative relief follows the verified pial rest coordinates and the accepted fluid pass',()=>{
  const shape=[8,8,8],affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const layer={name:'Cerebral cortex',displayKind:'grayMatter',color:'#a48980',generatedFinish:true};
  const rest=Float32Array.of(1,1,3, 4,1,3, 1,4,3),triangles=Uint32Array.of(0,1,2);
  const cells=Int32Array.of(75,267,99),digests={positions:'p',triangles:'t',ownerCells:'o'};
  const surface={name:'pial',layers:[layer.name],positions:rest,normals:Float32Array.of(0,0,1,0,0,1,0,0,1),
    triangles,cells,ownerCells:cells,sourceDigests:digests};
  const asset={grid:{shape,affine},surfaces:new Map([['pial',surface]]),tracts:[],vessels:null,outlines:{},pialContactBound:true};
  const packetBytes=Buffer.alloc(16);
  packetBytes.writeUInt32LE(1);
  [4,1,3.25].forEach((value,i)=>packetBytes.writeFloatLE(value,4+4*i));
  const packet={schema:'resectionlab.source-pial-boundary.v1',positionsSha256:digests.positions,trianglesSha256:digests.triangles,
    ownersSha256:digests.ownerCells,positionsByVertexLE:packetBytes.toString('base64')};
  const view={scene:{shape,affine,regions:[]},removed:[],sourcePialBoundaryV1:packet};
  const r=Object.assign(Object.create(VolumeRenderer.prototype),{workspaceSettings:{operativeView:'surgeon',microscope:{}},
    volume:{compartments:[layer]},extraClipPlanes:[],operativeScanSignal:()=>undefined,
    surgicalWetting:new SurgicalWetting(),surgicalInteraction:{view}});
  const build=shared=>new OperativeSourceScene({...asset,pialContactBound:shared},[layer],[0,0,1],
    (name,kind,role)=>r.sourceMaterial(name,kind,role));
  const scene=r.sourceScene=build(true),legacy=build(false);
  const material=scene.pialSourceMesh.material;
  const opacity=material.opacity;
  const wet=new THREE.Data3DTexture(new Uint8Array([255]),1,1,1);
  try{
    const geometry=scene.pialSourceMesh.geometry;
    scene.update(view);
    r.surgicalWetting.update({texture:wet,worldToCell:new THREE.Matrix4(),origin:new THREE.Vector3()},true);
    r.applySourceAppearance();
    const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    material.onBeforeCompile(shader,{});
    assert.match(shader.vertexShader,/uIllustratePia\?\(modelMatrix\*vec4\(sourcePialVoxel,1\.\)\)/);
    assert.equal(shader.vertexShader.match(/attribute vec3 sourcePialVoxel;/g).length,1);
    assert.match(shader.fragmentShader,/smoothstep\(\.045,\.115,piaFootprint\)/);
    assert.equal(shader.uniforms.uIllustratePia.value,true);
    assert.equal(shader.uniforms.uWetFilm.value,0);
    assert.equal(shader.uniforms.uWetVisible.value,true);
    assert.equal(shader.uniforms.uWetDensity.value,wet);
    assert.equal(material.roughness,.55);
    assert.equal(material.opacity,opacity);
    const before=scene.group.children.slice(),samples=scene.headWallSamples();
    assert.deepEqual(scene.group.children,before);
    assert.equal(scene.headWallSamples(),undefined);
    assert.equal(scene.heat.has(material),false);
    const heated=samples.children.find(mesh=>scene.heat.has(mesh.material));
    const warm={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    heated.material.onBeforeCompile(warm,{});
    assert.equal(warm.uniforms.uHeatOn.value,false);
    assert.match(warm.fragmentShader,/uniform highp sampler3D uHeat/);
    assert.equal(samples.children.some(o=>o.material.isShaderMaterial),true);
    const posed=Array.from(geometry.getAttribute('position').array);
    assert.equal(posed[5],3.25);
    assert.deepEqual(geometry.getAttribute('sourcePialVoxel').array,rest);
    assert.deepEqual(geometry.index.array,triangles);

    r.workspaceSettings.microscope.tissueStyle='labels';
    r.applySourceAppearance();
    assert.equal(shader.uniforms.uIllustratePia.value,false);
    assert.equal(shader.uniforms.uGeneratedFinish.value,false);
    assert.deepEqual(geometry.getAttribute('position').array,Float32Array.from(posed));
    delete r.workspaceSettings.microscope.tissueStyle;
    r.workspaceSettings.microscope.inspectionCutaway=true;
    r.applySourceAppearance();
    assert.equal(shader.uniforms.uIllustratePia.value,false);
    assert.deepEqual(geometry.index.array,triangles);
    delete r.workspaceSettings.microscope.inspectionCutaway;
    r.surgicalInteraction.preview=view;
    r.applySourceAppearance();
    assert.equal(shader.uniforms.uIllustratePia.value,false);
    assert.equal(shader.uniforms.uWetFilm.value,.34);
    delete r.surgicalInteraction.preview;
    r.applySourceAppearance();
    assert.equal(shader.uniforms.uIllustratePia.value,true);
    assert.deepEqual(geometry.getAttribute('position').array,Float32Array.from(posed));
    scene.update({...view,sourcePialBoundaryV1:{...packet,ownersSha256:'unbound'}});
    r.applySourceAppearance();
    assert.equal(shader.uniforms.uIllustratePia.value,false);
    assert.equal(material.roughness,.53);
    assert.deepEqual(geometry.getAttribute('position').array,rest);
    assert.deepEqual(geometry.index.array,triangles);
    assert.equal(legacy.pialSourceMesh.material.userData.illustrativePialFinish,undefined);
    assert.equal(legacy.pialSourceMesh.geometry.getAttribute('sourcePialVoxel'),undefined);
    assert.deepEqual(legacy.pialSourceMesh.geometry.getAttribute('position').array,rest);
  }finally{
    scene.dispose();legacy.dispose();wet.dispose();
  }
});

test('native source styling only reuses the same scene, layer settings, clipping and accepted pial binding',()=>{
  const seen=[];
  const scene={sharedPia:true,appearance(...args){seen.push(args.at(-1));}};
  const view={nativeWorldV1:{},episodeDisplay:{episodeId:'session'}};
  const r=Object.assign(Object.create(VolumeRenderer.prototype),{workspaceSettings:{operativeView:'surgeon',microscope:{}},
    volume:{compartments:[]},sourceScene:scene,extraClipPlanes:[],surgicalInteraction:{view},appearanceSignature:'a'});
  const update=()=>r.applySourceAppearance(true);
  update();
  r.surgicalInteraction.view={...view,stateId:'pose'};
  r.workspaceSettings={...r.workspaceSettings};
  update();
  r.visibilitySignature='hidden';update();
  r.appearanceSignature='b';update();
  scene.sharedPia=false;update();
  r.extraClipPlanes=[new THREE.Plane()];update();
  update();
  r.surgicalInteraction.preview=view;update();
  assert.deepEqual(seen,[false,true,false,false,false,false,true,false]);
});

test('a prospective registered surface can acquire scan contrast before the host volume commits',()=>{
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const mri=Float32Array.from({length:512},(_,i)=>i);
  const r=Object.assign(Object.create(VolumeRenderer.prototype),{affine,mriTexture:{},volume:{mri,compartments:[]}});
  assert.equal(r.operativeScanSignal(),undefined);
  const signal=r.operativeScanSignal({mri,compartments:[{displayKind:'grayMatter',mask:new Uint8Array(512).fill(1)}]});
  assert.equal(signal.texture,r.mriTexture);
  assert.deepEqual(signal.window,[25,485]);
});
