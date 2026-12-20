import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {ReleasedInstruments} from './releasedInstruments.ts';

test('a released tool is drawn on its moving centre, persists across tray changes and clears on Reset',()=>{
  const model={instrument:'probe',parts:[{a0:[0,0,-8],b0:[0,0,0],a1:[1,0,0],b1:[0,0,0],radius:1,role:'working',form:'probe-tip'}]};
  const id=2**28, keys=new Int32Array([id]), dt=.025, g=9806.65, disposed=[];
  const scene=new THREE.Group(), tools=new ReleasedInstruments(), remove=object=>disposed.push(object);
  const view={nativeWorldV1:{assembliesV1:[model]},catalog:[{id:'probe',radiusMm:1}],
    releasedInstrumentsV1:{width:5,keys,rows:new Float64Array([0,2,0,0,-4])},slots:{right:{instrument:''}}};
  let previous, mesh;
  for(let i=0;i<=4;i++){
    const t=i*dt, z=104-.5*g*t*t;
    view.rigidBodies={width:13,keys,rows:new Float64Array([5,5,z,1,0,0,0,0,-g*t,0,0,0])};
    if(i===2)view.slots.right.instrument='another';
    tools.update(scene,view,remove);
    const object=tools.drawn.get(id);
    assert.equal(scene.children.length,1);
    assert.equal(object.group,mesh??=scene.children[0]);
    assert.ok(mesh.children.length);
    assert.equal(object.slot.contactGeometry[0].a[0],2);
    assert.deepEqual(mesh.position.toArray(),[5,5,z-4]);
    if(previous)assert.ok(mesh.position.distanceTo(previous)<=g*(t-dt)*dt+.5*g*dt*dt+1e-10);
    previous=mesh.position.clone();
  }
  tools.update(scene,{slots:{}},remove);
  assert.deepEqual(disposed,[mesh]);
  assert.equal(scene.children.length,0);
});
