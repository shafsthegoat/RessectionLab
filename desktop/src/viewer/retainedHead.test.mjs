import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {RetainedHead} from './retainedHead.ts';
import {nativeBandEdits} from './materialBoundarySurface.ts';

const shape = [7, 8, 9];
const id = (x, y, z) => (x*shape[1]+y)*shape[2]+z;
const affine = [[0, -2, 0, 11], [1, 0, 0, 2], [0, 0, 1, -1], [0,0,0,1]];
const label = 6, labels = new Set([label]), key = id(3,4,2);
function pick(geometry, x = 3, y = 4) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(geometry.positions, 3));
  g.setIndex(new THREE.BufferAttribute(geometry.indices, 1));
  const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  const hit = new THREE.Raycaster(new THREE.Vector3(x, y, 9), new THREE.Vector3(0,0,-1)).intersectObject(mesh)[0];
  g.dispose(); mesh.material.dispose();
  return hit?.point.z;
}

test('revisited empty material stays open, even between adjacent sheets and across an unrelated native edit', () => {
  const owner = new Uint16Array(7*8*9), sheet = new RetainedHead();
  for (let x=0; x<7; x++) for (let y=0; y<8; y++) owner[id(x,y,2)] = label;
  const absent = new Set();
  const band = {bandDigest: 'a', subSamplesPerAxis: 4, rows: []};
  sheet.update(owner, labels, absent, undefined, band);
  assert.equal(pick(sheet.build(shape, affine).fixed), 2.5);
  const cut = {...band, bandDigest: 'b', rows: [[key, label, [0, 0], null]]};
  nativeBandEdits.set(cut, {base: 'a', set: cut.rows, drop: []});
  assert.ok(sheet.update(owner, labels, absent, undefined, cut));
  const geometry = sheet.build(shape, affine);
  assert.equal(pick(geometry.fixed), undefined);
  assert.equal(pick(geometry.fixed, 3.55), 2.5);
  const away = {...band, bandDigest: 'c', get rows(){throw Error('unrelated edit reread');}};
  nativeBandEdits.set(away, {base: 'b', set: [[-2,label,[0,0],null], [1,4,[0,0],null]], drop: []});
  assert.equal(sheet.update(owner, labels, absent, undefined, away), false);
  assert.equal(pick(sheet.build(shape, affine).fixed), undefined);
  assert.ok(sheet.update(owner, labels, absent, undefined, band));
  assert.equal(pick(sheet.build(shape, affine).fixed), 2.5);
  assert.ok(sheet.update(owner, labels, new Set([key]), undefined, band));
  assert.equal(pick(sheet.build(shape, affine).fixed), undefined);
});

test('a reflected leaf is drawn at its body centres in the declared RAS frame, with the same missing samples', () => {
  const owner = new Uint16Array(7*8*9), sheet = new RetainedHead();
  owner[key] = label;
  const body = {cells: [key], centersMm: [[9,4,4]]};
  const band = {bandDigest:'x', subSamplesPerAxis: 4, rows: [[key,label,[0x33333333,0x33333333],null]]};
  assert.ok(sheet.update(owner, labels, new Set(), body, band));
  const {fixed, posed} = sheet.build(shape, affine);
  assert.equal(pick(fixed), undefined);
  assert.equal(pick(posed), undefined);
  assert.equal(pick(posed,2,1), 5);
  assert.equal(pick(posed,2,1.51), undefined);
  assert.ok(posed.cells.every(c => c === key));
  assert.ok(posed.normals.every(Number.isFinite));
});

test('the first subcell, including bit 63, determines depth, even at a full neighbour', () => {
  const owner = new Uint16Array(7*8*9), sheet = new RetainedHead();
  owner[key] = owner[key-1] = label;
  const band = {bandDigest:'x', subSamplesPerAxis: 4, rows: [[key,label,[0,0x80000000],null]]};
  sheet.update(owner, labels, new Set(), undefined, band);
  const g = sheet.build(shape, affine).fixed;
  assert.equal(pick(g,3.3,4.3), 2.5);
  assert.equal(pick(g,3.3,4.2), 1.5);
  assert.equal(pick(g,2.8,3.8), 1.5);
  assert.equal(pick(g,2.1,3.8), undefined);
});

test('the triangles of a sparse retained plane reproduce every sub-sample column on a return visit',()=>{
  const owner = new Uint16Array(7*8*9);
  owner[key] = label;
  const full = 0xffffffff;
  let bits = 0x34aef211n;
  for(let round=0;round<11;round++){
    bits = (bits*6364136223846793005n + 1442695040888963407n) & ((1n<<64n)-1n);
    const row = Buffer.alloc(12);
    row.writeUInt32LE(key);
    row.writeBigUInt64LE(bits,4);
    const g = RetainedHead.rest(owner,labels,row.toString('base64')).build(shape,affine).fixed;
    assert.ok(g.faceCells.every(c=>c===key));
    assert.equal(g.faceCells.length*3,g.indices.length);
    for(let x=0;x<4;x++)for(let y=0;y<4;y++){
      const column = Number((bits >> BigInt(x*16+y*4)) & 15n);
      const z = column ? 1.5+(1+Math.floor(Math.log2(column)))/4 : undefined;
      assert.equal(pick(g,2.625+x/4,3.625+y/4),z);
    }
  }
  const invalid=Buffer.alloc(12);
  invalid.writeUInt32LE(full);
  assert.throws(()=>RetainedHead.rest(owner,labels,invalid.toString('base64')),/outside grid/);
  assert.throws(()=>RetainedHead.rest(owner,labels,'AQ=='),/Partial native/);
});

test('a hidden lesion has no outer triangles of its own until an overlying column is physically absent',async()=>{
  const {retainedBrain} = await import('./retainedBrain.ts');
  const owner = new Uint16Array(7*8*9);
  for(let x=2;x<=4;x++)for(let y=3;y<=5;y++)for(let z=1;z<=3;z++)owner[id(x,y,z)]=1;
  owner[key]=2;
  const cover = new Set([1,2]), lesion=new Set([2]);
  const atRest = retainedBrain(owner,cover,lesion,'',shape,affine);
  assert.deepEqual([...atRest.keys()],[0]);
  assert.equal(pick(atRest.get(0)),3.5);
  const row=Buffer.alloc(12);
  row.writeUInt32LE(key+1);
  const uncovered = retainedBrain(owner,cover,lesion,row.toString('base64'),shape,affine);
  const rim=uncovered.get(2);
  assert.equal(pick(rim),2.5);
  assert.equal(pick(uncovered.get(0)),.5);
  assert.equal(pick(rim,3.6),undefined);
  assert.ok(rim.faceCells.every(c=>c===key));
  assert.deepEqual([...rim.faceCells],[key,key]);
  for(const g of uncovered.values())for(let i=0;i<g.normals.length;i+=3)
    assert.ok(Math.abs(Math.hypot(...g.normals.slice(i,i+3))-1)<1e-5);
});

test('the estimated vein above the oblique shaft starts at its physical x=14 edge',()=>{
  // Same coupon and RAS frame as test_physics_contact.vessel_scene.
  const size=[24,24,22], owner=new Uint16Array(24*24*22);
  for(let x=16;x<18;x++)for(let y=0;y<24;y++)for(let z=16;z<18;z++)owner[(x*24+y)*22+z]=2;
  const matrix=[[1,0,0,-1.5],[0,1,0,-1.5],[0,0,1,-1.5],[0,0,0,1]];
  const part=RetainedHead.rest(owner,new Set([2]),'').build(size,matrix).fixed;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(part.positions,3));
  g.setIndex(new THREE.BufferAttribute(part.indices,1));
  const mesh = new THREE.Mesh(g,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
  mesh.position.setScalar(-1.5);mesh.updateMatrixWorld();
  const probe = z => new THREE.Raycaster(new THREE.Vector3(9,10,z),new THREE.Vector3(1,0,0)).intersectObject(mesh)[0];
  assert.equal(probe(6),undefined);
  const hit=probe(15);
  assert.equal(hit.point.x,14);
  assert.equal(owner[part.faceCells[hit.faceIndex]],2);
  g.dispose();mesh.material.dispose();
});

test('an equivalent full band or duplicate body publication does not rebuild the head',()=>{
  const owner = new Uint16Array(7*8*9), sheet = new RetainedHead();
  owner[key] = label;
  const body = {cells:[key], centersMm:[[9,4,4]]};
  const band = {subSamplesPerAxis:4, rows:[[key,label,[255,0],null]]};
  const update = (b, rows=band) => sheet.update(owner,labels,new Set(),b,rows);
  assert.equal(update(body),true);
  assert.equal(update(structuredClone(body),structuredClone(band)),false);
  assert.equal(update({...body,centersMm:[[9,4,4.001]]}),true);
  assert.equal(update(body),true);
  assert.equal(update(body,{...band,rows:[]}),true);
  assert.equal(update({...body,removedCells:[key]}),true);
  assert.equal(pick(sheet.build(shape,affine).posed,2,1),undefined);
  assert.equal(update(body),true);
});

test('returning over a displaced cavity admits the wall through a clipped retained triangle',async()=>{
  const {retainedHitVisible}=await import('./retainedBrain.ts');
  const {nativeProbeHits}=await import('./sourcePickingBvh.ts');
  const camera=new THREE.Raycaster(new THREE.Vector3(0,0,10),new THREE.Vector3(0,0,-1));
  const sheet=new THREE.Mesh(new THREE.PlaneGeometry(5,5),new THREE.MeshBasicMaterial());
  const wall=new THREE.Mesh(new THREE.PlaneGeometry(5,5),new THREE.MeshBasicMaterial());
  const rest=sheet.geometry.getAttribute('position').clone();
  sheet.geometry.setAttribute('sourcePialVoxel',rest);
  sheet.position.z=6;
  wall.position.z=2;
  for(const mesh of [sheet,wall])mesh.updateMatrixWorld();
  const clip={field:null,gated:()=>true,removed:point=>Math.abs(point[2])<.001};
  Object.assign(sheet.userData,{removalClip:clip,retainedCortex:true});
  const front=()=>nativeProbeHits(camera,[sheet,wall],retainedHitVisible).find(retainedHitVisible)?.point.z;
  assert.equal(front(),6);
  clip.field={};
  assert.equal(front(),2);
  camera.ray.origin.set(0,7,10);
  assert.equal(front(),undefined);
  camera.ray.origin.set(0,0,10);
  assert.equal(front(),2);
  clip.gated=()=>false;
  assert.equal(front(),6);
  for(const mesh of [sheet,wall]){mesh.geometry.dispose();mesh.material.dispose();}
});

test('retained shading flags opaque microscope pixels only, preserving prior finishes and ordinary transparency',async()=>{
  const {retainedFinish}=await import('./retainedFinish.ts');
  const material=new THREE.MeshStandardMaterial();
  let prior=0;
  material.onBeforeRender=()=>prior++;
  material.onBeforeCompile=shader=>{shader.uniforms.previous=true;};
  retainedFinish(material);
  const shader={uniforms:{},fragmentShader:'#include <dithering_fragment>'};
  material.onBeforeCompile(shader,{});
  assert.ok(shader.uniforms.previous);
  assert.match(shader.fragmentShader,/if\(uRetainedCoverage\) gl_FragColor.a=2/);
  const tagged=target=>{
    material.onBeforeRender({getRenderTarget:()=>target});
    return shader.uniforms.uRetainedCoverage.value;
  };
  const target={texture:{userData:{retainedCoverage:true}}};
  assert.equal(tagged(null),false);
  assert.equal(tagged({texture:{userData:{}}}),false);
  assert.equal(tagged(target),true);
  material.transparent=true;
  assert.equal(tagged(target),false);
  material.transparent=false;material.opacity=.6;
  assert.equal(tagged(target),false);
  assert.equal(prior,5);
  material.dispose();
});

test('draw-only culling expands for moving cortex and restores the pick index even on a failed draw',async(t)=>{
  const {NativeDrawRanges}=await import('./nativeDrawRanges.ts');
  let ranges=new NativeDrawRanges();
  const scene=new THREE.Scene();
  const camera=new THREE.OrthographicCamera(-2,2,2,-2,.1,100);
  const g=new THREE.BufferGeometry();
  g.setAttribute('position',new THREE.Float32BufferAttribute(
    [0,0,-4,1,0,-4,0,1,-4, 8,0,-4,9,0,-4,8,1,-4],3));
  const indices=Array.from({length:180000},(_,i)=>i%3+(i>=90000?3:0));
  g.setIndex(indices);
  const mesh=new THREE.Mesh(g,new THREE.MeshBasicMaterial());
  Object.assign(mesh.userData,{sourceSurface:true,retainedFaces:new Int32Array(60000),retainedCortex:true});
  scene.add(mesh);
  let tick=0, count;
  t.mock.method(performance,'now',()=>tick);
  const draw=(margin,fail=false)=>ranges.render(scene,camera,{margin},()=>{
    count=mesh.geometry.index.count;
    if(fail)throw Error('rejected draw');
  });
  draw(0);
  assert.equal(count,indices.length);
  tick=300;
  assert.throws(()=>draw(0,true),/rejected draw/);
  assert.ok(count>=90000&&count<indices.length);
  assert.equal(mesh.geometry,g);
  assert.equal(mesh.geometry.index.count,indices.length);
  draw(10);
  assert.equal(count,indices.length);
  tick=600;
  draw(10);
  assert.equal(count,indices.length);
  assert.equal(mesh.geometry,g);
  // A sheet of the head, posed where it is drawn, says itself how far it may be from its rest.
  ranges=new NativeDrawRanges();
  mesh.userData.retainedCortex=false;
  let moved=0;
  mesh.userData.headMargin=()=>moved;
  draw(0);tick=900;draw(0);
  assert.ok(count<indices.length);
  moved=10;
  draw(0);tick=1200;draw(0);
  assert.equal(count,indices.length);
  mesh.material.dispose();g.dispose();
});

test('registration changes membrane lighting only where supported, including the underside',async()=>{
  const {sheetLighting}=await import('./retainedNormals.ts');
  const owner=new Uint16Array(7*8*9);
  owner[key]=label;
  const {fixed}=RetainedHead.rest(owner,labels,'').build(shape,affine);
  const before=structuredClone(fixed), normal=Float32Array.of(0,0,1);
  sheetLighting(fixed,Int32Array.of(key-1),normal);
  assert.deepEqual(fixed,before);
  sheetLighting(fixed,Int32Array.of(key),normal);
  assert.deepEqual(fixed.positions,before.positions);
  assert.deepEqual(fixed.indices,before.indices);
  assert.deepEqual(fixed.faceCells,before.faceCells);
  for(let k=2;k<fixed.normals.length;k+=3){
    assert.equal(Math.sign(fixed.normals[k]),Math.sign(before.normals[k]));
    assert.ok(Math.abs(fixed.normals[k])>Math.abs(before.normals[k]));
    assert.ok(Math.abs(Math.hypot(...fixed.normals.slice(k-2,k+1))-1)<1e-5);
  }
});
