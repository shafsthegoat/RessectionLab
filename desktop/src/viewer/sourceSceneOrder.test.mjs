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
let server,cache,VolumeRenderer;
before(async()=>{
  cache=await fs.mkdtemp(path.join(os.tmpdir(),'source-scene-order-'));
  server=await createServer({root:fileURLToPath(new URL('../../',import.meta.url)),cacheDir:cache,logLevel:'error',server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  VolumeRenderer=(await server.ssrLoadModule('/src/viewer/VolumeRenderer.ts')).VolumeRenderer;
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
