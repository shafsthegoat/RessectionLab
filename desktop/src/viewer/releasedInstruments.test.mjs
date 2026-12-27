import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {InstrumentsInField,leftRows,releasedRows} from './releasedInstruments.ts';

test('a released tool is drawn on its moving centre, persists across tray changes and clears on Reset',()=>{
  const model={instrument:'probe',parts:[{a0:[0,0,-8],b0:[0,0,0],a1:[1,0,0],b1:[0,0,0],radius:1,role:'working',form:'probe-tip'}]};
  const id=2**28, keys=new Int32Array([id]), dt=.025, g=9806.65, disposed=[];
  const scene=new THREE.Group(), tools=new InstrumentsInField('rigidBody'), remove=object=>disposed.push(object);
  const view={nativeWorldV1:{assembliesV1:[model]},catalog:[{id:'probe',radiusMm:1}],
    releasedInstrumentsV1:{width:5,keys,rows:new Float64Array([0,2,0,0,-4])},slots:{right:{instrument:''}}};
  let previous, mesh;
  for(let i=0;i<=4;i++){
    const t=i*dt, z=104-.5*g*t*t;
    view.rigidBodies={width:13,keys,rows:new Float64Array([5,5,z,1,0,0,0,0,-g*t,0,0,0])};
    if(i===2)view.slots.right.instrument='another';
    tools.show(scene,view,releasedRows(view),remove);
    const object=tools.drawn.get(id);
    assert.equal(scene.children.length,1);
    assert.equal(object.group,mesh??=scene.children[0]);
    assert.ok(mesh.children.length);
    // The part's rear end stands at x = 1 mm per mm of the 2 mm opening.
    const at=mesh.children[0].geometry.getAttribute('position');let rear=Infinity,x;
    for(let j=0;j<at.count;j++)if(at.getZ(j)<rear){rear=at.getZ(j);x=at.getX(j);}
    assert.ok(Math.abs(x-2)<.5,'the jaws keep the opening the tool was let go with');
    assert.deepEqual(mesh.position.toArray(),[5,5,z-4]);
    if(previous)assert.ok(mesh.position.distanceTo(previous)<=g*(t-dt)*dt+.5*g*dt*dt+1e-10);
    previous=mesh.position.clone();
  }
  tools.show(scene,{slots:{}},releasedRows({slots:{}}),remove);
  assert.deepEqual(disposed,[mesh]);
  assert.equal(scene.children.length,0);
});

test('an instrument left in the field is drawn at the pose the engine gives it until the engine drops its row',()=>{
  const model={instrument:'probe',parts:[{a0:[0,0,-8],b0:[0,0,0],a1:[0,0,0],b1:[0,0,0],radius:1,role:'working',form:'probe-tip'}]};
  const scene=new THREE.Group(),tools=new InstrumentsInField('leftInstrument'),disposed=[];
  const view={nativeWorldV1:{assembliesV1:[{instrument:'other',parts:[]},model]},catalog:[{id:'probe',radiusMm:1}],slots:{}};
  const row={id:3,index:1,jawOpeningMm:0,position:[1,2,3],quaternion:[0,0,0,1]},remove=object=>disposed.push(object);
  tools.show(scene,view,leftRows([row]),remove);
  const [mesh]=scene.children;
  assert.deepEqual([mesh.name,mesh.userData.leftInstrument,mesh.position.toArray()],['instrument:probe',3,[1,2,3]]);
  // It creeps when its arm yields: the same mesh follows.
  tools.show(scene,view,leftRows([{...row,position:[1,2,2.5]}]),remove);
  assert.equal(scene.children[0],mesh);assert.deepEqual(mesh.position.toArray(),[1,2,2.5]);
  tools.show(scene,view,leftRows(undefined),remove);
  assert.deepEqual(disposed,[mesh]);assert.equal(scene.children.length,0);
});
