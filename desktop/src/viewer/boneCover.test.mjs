import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {BoneCover,hiddenIn,isBoneCover} from './boneCover.ts';
import {NativeDrawRanges,drawnFirst} from './nativeDrawRanges.ts';
import {NativeVesselBatches} from './nativeVesselBatches.ts';
import {CavityClip} from './cavityClip.ts';

// Bone at z=0 over x<0, seen by an orthographic eye and lamp from +z.
const SIZE=80, TILES=SIZE/4;
function orthographic(x=0){
  const camera=new THREE.OrthographicCamera(-10,10,10,-10,0,20);
  camera.position.set(x,0,10);camera.updateMatrixWorld();
  return camera;
}
const projection=c=>new THREE.Matrix4().multiplyMatrices(c.projectionMatrix,c.matrixWorldInverse);
const half=()=>Float32Array.from({length:TILES*TILES},(_,i)=>i%TILES<TILES/2?.5:1);
const view=(tiles=half())=>({matrix:projection(orthographic()),width:TILES,height:TILES,across:TILES,up:TILES,tiles});

test('a box is hidden only behind bone that fills every tile around it',()=>{
  const v=view(),hidden=(box,margin=0)=>hiddenIn(v,v.matrix,box,0,margin);
  assert.equal(hidden([-6,-1,-3,-5,1,-2]),true);
  assert.equal(hidden([-6,-1,1,-5,1,2]),false,'in front of the bone');
  assert.equal(hidden([-6,-1,-3,-5,1,.1]),false,'through the bone');
  assert.equal(hidden([5,-1,-3,6,1,-2]),false,'beside the bone');
  assert.equal(hidden([-2,-1,-3,-.5,1,-2]),false,'one open tile beside it is enough');
  assert.equal(hidden([-6,-1,-3,-5,1,-2],2.5),false,'it may have moved in front');
  assert.equal(hidden([-6,-1,-3,-5,1,-2],1.5),true);
  const eye=new THREE.PerspectiveCamera(40,1,.1,100);
  eye.updateMatrixWorld();
  assert.equal(hiddenIn(v,projection(eye),[-1,-1,-1,1,1,1],0,0),false,'around the eye');
});

test('bone hides only while it is opaque, unmoved and whole',()=>{
  const mesh=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  mesh.geometry.setAttribute('position',new THREE.Float32BufferAttribute(9,3)).setIndex([0,1,2]);
  mesh.name='source-surface:skullOuter';
  assert.equal(isBoneCover(mesh),true);
  for(const [key,value] of [['transparent',true],['opacity',.5],['depthWrite',false],['visible',false],['alphaTest',.5],['clippingPlanes',[new THREE.Plane()]]]){
    const was=mesh.material[key];mesh.material[key]=value;
    assert.equal(isBoneCover(mesh),false,key);
    mesh.material[key]=was;
  }
  mesh.userData.nativeFollow=true;assert.equal(isBoneCover(mesh),false);mesh.userData.nativeFollow=false;
  mesh.name='source-surface:skin';assert.equal(isBoneCover(mesh),false);
  const cover=new BoneCover(),clip=new CavityClip(),views=[projection(orthographic())];
  mesh.userData.removalClip=clip;
  const begin=()=>cover.begin([mesh],views,undefined,SIZE,SIZE,0);
  const changes={
    drilled:()=>clip.patchNative(new Map([[0,null]]),[4,4,4],false),
    edited:()=>{mesh.geometry.index.needsUpdate=true;},
    reshaped:()=>{mesh.geometry.getAttribute('position').needsUpdate=true;},
    lifted:()=>{mesh.position.z=1;mesh.updateMatrixWorld();},
    unlit:()=>{mesh.castShadow=!mesh.castShadow;},
    turned:()=>{views[0]=projection(orthographic(.01));},
  };
  begin();
  for(const [name,change] of Object.entries(changes)){
    cover.revision=1;begin();assert.equal(cover.revision,1);
    change();begin();assert.equal(cover.revision,0,name);
  }
  cover.dispose();
});

test('eye and lamp each leave out what the bone hides from them, and a sheet that moves is whole again',t=>{
  let clock=0;t.mock.method(performance,'now',()=>clock);
  const scene=new THREE.Scene(),camera=orthographic(),lamp=new THREE.DirectionalLight(),mesh=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  lamp.castShadow=true;lamp.position.set(0,0,10);
  Object.assign(lamp.shadow.camera,{left:-10,right:10,top:10,bottom:-10,near:0,far:20});lamp.shadow.camera.updateProjectionMatrix();
  let moved=0;
  Object.assign(mesh.userData,{sourceSurface:true,retainedFaces:true,headMargin:()=>moved});
  mesh.castShadow=true;
  scene.add(lamp,lamp.target,mesh);
  // Two runs of blocks under the two halves of the view, 4 behind the bone's plane.
  const each=300*96*3,g=mesh.geometry;
  g.setAttribute('position',new THREE.Float32BufferAttribute([-6,6].flatMap(x=>[x,0,-4,x+.5,0,-4,x,.5,-4]),3));
  g.setIndex(new THREE.BufferAttribute(Uint32Array.from({length:2*each},(_,i)=>3*Math.floor(i/each)+i%3),1));
  const cover={revision:0,eye:view(),lamp:view(half().map(()=>.5)),begin(){},wants:()=>false};
  const ranges=new NativeDrawRanges();
  const draw=()=>{
    clock+=500;let out;
    ranges.render(scene,camera,undefined,()=>{
      const pick=(hook,...a)=>{mesh[hook](...a);const {start,count}=mesh.geometry.drawRange;return [...new Set(mesh.geometry.index.array.subarray(start,Math.min(start+count,2*each)))];};
      out={visible:mesh.visible,cast:mesh.castShadow,eye:pick('onBeforeRender'),lamp:mesh.castShadow?pick('onBeforeShadow'):[]};
    },cover,[SIZE,SIZE],()=>{});
    assert.equal(mesh.geometry,g);assert.equal(mesh.castShadow,true);assert.equal(mesh.visible,true);
    assert.ok(!Object.hasOwn(mesh,'onBeforeRender')||mesh.onBeforeRender===THREE.Object3D.prototype.onBeforeRender);
    return out;
  };
  draw();
  assert.deepEqual(draw().eye,[0,1,2,3,4,5],'nothing is left out without a reading');
  cover.revision=1;
  draw();
  const seen=draw();
  assert.deepEqual(seen.eye,[3,4,5]);
  assert.equal(seen.cast,false,'the lamp sees none of it');
  moved=6;
  assert.deepEqual(draw().eye,[0,1,2,3,4,5],'it may stand in front of the bone now');
  moved=0;cover.revision=0;
  assert.deepEqual(draw().eye,[0,1,2,3,4,5]);
  cover.eye=cover.lamp;cover.revision=2;
  draw();draw();
  assert.equal(draw().visible,false,'hidden from both');
});

test('a vessel under the bone is left out of each pass on its own',()=>{
  const root=new THREE.Scene(),material=new THREE.MeshStandardMaterial(),paths=[-6,6].map(x=>{
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute([x,0,-4,x+.5,0,-4,x,.5,-4],3));
    g.setAttribute('normal',new THREE.Float32BufferAttribute(9,3));
    g.setIndex([0,1,2]);g.computeBoundingSphere();
    const mesh=new THREE.Mesh(g,material);mesh.castShadow=true;root.add(mesh);
    return {piece:{mesh}};
  });
  root.updateMatrixWorld(true);
  const batches=new NativeVesselBatches(root);batches.sync(paths);
  const batch=root.children.find(o=>o.name.startsWith('operative-vessel-batch'));
  batch.updateMatrixWorld(true);
  const eye=orthographic(),lamp=orthographic(),cover={revision:0,eye:view(),lamp:view(half().fill(1))};
  root.userData.boneCover=cover;
  const count=hook=>{hook==='eye'?batch.onBeforeRender(null,root,eye):batch.onBeforeShadow(null,batch,eye,lamp);return batch.geometry.drawRange.count;};
  assert.equal(count('eye'),6);
  cover.revision=1;
  assert.equal(count('eye'),3);
  assert.equal(count('lamp'),6);
  cover.revision=0;
  assert.equal(count('eye'),6);
  batches.dispose();
});

test('the bone flap is drawn first, and surfaces that share a depth keep their turn',()=>{
  const scene=new THREE.Scene(),camera=orthographic(),meshes=Object.fromEntries(['source-surface:skin','source-flap:scalp-underside','source-retained-flap:skullOuter','source-retained-flap:dura',
    'source-surface:skin-context','source-retained:skullOuter','source-retained:dura','source-surface:pial'].map(name=>{
    const mesh=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());mesh.name=name;scene.add(mesh);return [name,mesh];
  }));
  let drawn;
  const ranges=new NativeDrawRanges(),draw=()=>ranges.render(scene,camera,undefined,()=>{drawn=Object.values(meshes).map(m=>m.renderOrder);});
  draw();
  assert.deepEqual(drawn,[0,0,-1,0,0,0,0,0]);
  assert.ok(Object.values(meshes).every(m=>m.renderOrder===0),'the scene itself is left as it was');
  const flap=meshes['source-retained-flap:skullOuter'];
  flap.material.transparent=true;assert.equal(drawnFirst(flap),false);
  flap.material.transparent=false;flap.renderOrder=1;assert.equal(drawnFirst(flap),false);flap.renderOrder=0;
  assert.throws(()=>ranges.render(scene,camera,undefined,()=>{throw new Error('draw failed');}),/draw failed/);
  assert.ok(Object.values(meshes).every(m=>m.renderOrder===0));
});
