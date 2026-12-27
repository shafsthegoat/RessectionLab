import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {NativeVesselBatches} from './nativeVesselBatches.ts';

function setup() {
  const root = new THREE.Group(), material = new THREE.MeshStandardMaterial({side: THREE.DoubleSide});
  const camera = new THREE.OrthographicCamera(-2, 2, 2, -2, .1, 20);
  camera.updateMatrixWorld();
  const path = (x,z,cell) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute([x-.5,-.5,z,x+.5,-.5,z,x,.5,z],3));
    g.setIndex([0,1,2]);
    g.computeVertexNormals();
    g.computeBoundingSphere();
    const m = new THREE.Mesh(g, material);
    m.castShadow = true;
    m.userData.sourceCells = Int32Array.of(cell,cell,cell);
    root.add(m);
    return m;
  };
  const source = [path(0,-7,73),path(0,-3,32),path(8,-3,89),path(0,-3,35)];
  const batches = new NativeVesselBatches(root);
  const sync = () => {
    batches.sync(source.map(mesh=>({piece:{mesh}})));
    root.updateMatrixWorld(true);
  };
  sync();
  const draw = () => root.children.find(m=>m.name.startsWith('operative-vessel-batch:'));
  return {root,material,batches,source,sync,draw,camera};
}

function selected(mesh,camera,shadow=false){
  if(shadow)mesh.onBeforeShadow(null,null,null,camera);
  else mesh.onBeforeRender(null,null,camera);
  const {drawRange:{start,count},index}=mesh.geometry;
  return [...index.array.slice(start,start+count)];
}

test('native vessel draws keep opaque z and tie order, lamp frustum and exact per-path picks',()=>{
  const {root,camera,draw,source,batches}=setup(), mesh=draw();
  assert.equal(root.children.filter(o=>o.visible).length,1);
  assert.deepEqual(selected(mesh,camera),[3,4,5,9,10,11,0,1,2]);
  const lamp=camera.clone();
  lamp.position.x=8;lamp.updateMatrixWorld();
  assert.deepEqual(selected(mesh,lamp,true),[6,7,8]);
  const index=mesh.geometry.index,version=index.version;
  assert.deepEqual(selected(mesh,camera),[3,4,5,9,10,11,0,1,2]);
  assert.equal(index.version,version);
  const hits=new THREE.Raycaster(new THREE.Vector3(),new THREE.Vector3(0,0,-1)).intersectObjects(source);
  assert.deepEqual(hits.map(h=>h.object.userData.sourceCells[h.face.a]),[32,35,73]);
  assert.equal(hits[0].object,source[1]);
  assert.equal(hits[0].faceIndex,0);
  camera.position.x=8;camera.updateMatrixWorld();
  assert.deepEqual(selected(mesh,camera),[6,7,8]);
  assert.equal(index,mesh.geometry.index);
  batches.dispose();
  assert.ok(source.every(m=>m.parent===root));
});

test('masked exterior faces, layer visibility, transparency and a retired lumen change the correct draw',()=>{
  const {root,camera,source,batches,draw,sync,material}=setup();
  const mesh=draw();
  const position=mesh.geometry.getAttribute('position');
  assert.equal(selected(mesh,camera).length,9);
  source[0].visible=false;
  source[1].geometry.setDrawRange(0,0);
  batches.invalidate();
  assert.deepEqual(selected(mesh,camera),[9,10,11]);
  source[1].geometry.setDrawRange(0,3);
  source[1].geometry.index.array.set([1,2,0]);
  batches.invalidate();
  assert.deepEqual(selected(mesh,camera),[4,5,3,9,10,11]);
  assert.equal(position,mesh.geometry.getAttribute('position'));
  const retired=source.pop();
  retired.removeFromParent();
  sync();
  assert.equal(retired.parent,null);
  assert.deepEqual(selected(draw(),camera),[4,5,3]);
  source[1].geometry.index.array.set([2,0,1]);
  source[1].geometry.index.needsUpdate=true;
  batches.invalidate();
  assert.deepEqual(selected(draw(),camera),[5,3,4]);
  material.transparent=true;
  sync();
  assert.equal(draw(),undefined);
  assert.ok(source.every(m=>m.parent===root));
  material.transparent=false;
  sync();
  assert.deepEqual(selected(draw(),camera),[5,3,4]);
  batches.dispose();
});
