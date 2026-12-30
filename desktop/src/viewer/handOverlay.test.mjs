import assert from 'node:assert/strict';
import test from 'node:test';
import {Group,PerspectiveCamera,Vector3,Matrix4} from 'three';
import {HandOverlay} from './handOverlay.ts';
import {deskMapping} from '../desk-mapping.mjs';

test('two independent translucent hands share the frozen pen transform, expire and protect tips',()=>{
  const overlay=new HandOverlay(), tool=new Group(), camera=new PerspectiveCamera(60,1,.1,500);
  camera.position.z=100;
  const drawn=new Map([['right',{group:tool}]]), center=new Vector3();
  const neutral={position:[0,0,0],quaternion:[0,0,0,1]};
  const desk=deskMapping({...neutral,scale:3},neutral,{position:[0,0,100],target:[0,0,0],up:[0,1,0]});
  const target={...neutral,position:[1,0,0]};
  overlay.enabled=true;overlay.hideAtTip=false;
  overlay.registers.right={desk,target};
  overlay.frame={epochMs:Date.now(),scale:3,calibration:{center:[0,0,0]},
    hands:['left','right'].map((slot,i)=>({slot,confidence:.3+i*.6,
      landmarks:Array.from({length:21},(_,k)=>[3*k,0,0])}))};
  overlay.draw(camera,center,drawn,true);
  const {left,right}=overlay.hands;
  assert(overlay.group.visible);
  assert.equal(overlay.bothHandsEpochMs,overlay.frame.epochMs);
  assert(left.material.opacity<right.material.opacity);
  assert.equal(left.bones.count,20);assert.equal(right.joints.count,21);
  const matrix=new Matrix4();right.joints.getMatrixAt(10,matrix);
  assert.equal(matrix.elements[12],10);
  assert.equal(overlay.ghost('right',drawn),null);
  target.position[0]=1.01;
  assert.equal(overlay.ghost('right',drawn),target);
  overlay.hideAtTip=true;
  overlay.draw(camera,center,drawn,true);
  assert(right.joints.count<21 && left.bones.count<20);
  overlay.frame.epochMs-=200;overlay.draw(camera,center,drawn,true);
  assert(!overlay.group.visible);
  assert.equal(overlay.bothHandsEpochMs,null);
  overlay.dispose();
});

test('load rings follow reported forces on the actual tool even when the camera loses tracking',()=>{
  const overlay=new HandOverlay(), tool=new Group(), camera=new PerspectiveCamera(60,1,.1,500);
  const ring=overlay.hands.left.ring;
  camera.position.z=100;overlay.enabled=true;
  tool.position.set(2,3,4);
  const draw=reactionN=>overlay.draw(camera,new Vector3(),new Map([['left',{group:tool}]]),true,{left:{reactionN}});
  for(const [n,colour] of [[0,0x80c8ef],[.005,0xf9c462],[.1,0xff695f]]){
    draw(n);
    assert.equal(ring.visible,true);
    assert.equal(ring.material.color.getHex(),colour);
    assert.deepEqual(ring.position.toArray(),[2,3,4]);
  }
  draw(undefined);assert(!ring.visible);
  tool.userData.parked=true;draw(1);assert(!ring.visible);
  overlay.dispose();
});
