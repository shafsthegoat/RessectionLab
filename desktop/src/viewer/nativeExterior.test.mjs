import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {NativeExteriorPass} from './nativeExterior.ts';
import {NativeDrawRanges} from './nativeDrawRanges.ts';
import {BoneCover} from './boneCover.ts';

test('the exterior pane is put back from a copy only while nothing in it has changed',()=>{
  const pane=new THREE.Vector4(20,40,200,160),scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(),log=[];
  const renderer={getPixelRatio:()=>2,getCurrentViewport:v=>v.copy(pane),
    render:what=>log.push(what===scene?'draw':'copy back'),copyFramebufferToTexture:(texture,at)=>log.push(`keep ${texture.image.width}x${texture.image.height} at ${at.x},${at.y}`)};
  const cover=new BoneCover(),pass=new NativeExteriorPass(new NativeDrawRanges(),cover);
  const frame=revision=>{log.length=0;pass.render(renderer,scene,camera,pane.z/2,pane.w/2,()=>{},undefined,revision,()=>{});return log.join();};
  assert.equal(frame(1),'draw','a view seen for the first time is not worth a copy');
  assert.equal(frame(1),'draw,keep 200x160 at 20,40');
  assert.equal(frame(1),'copy back');
  camera.position.x+=1e-14;
  assert.equal(frame(1),'copy back','last-bit drift of a resting camera');
  assert.equal(frame(2),'draw,keep 200x160 at 20,40','another scene');
  assert.equal(frame(undefined),'draw','something moves on its own');
  assert.equal(frame(2),'draw,keep 200x160 at 20,40','and what it left is not trusted');
  camera.position.x+=1;
  assert.equal(frame(2),'draw');
  assert.equal(frame(2),'draw,keep 200x160 at 20,40');
  pane.x=0;
  assert.equal(frame(2),'draw','the pane moved on the canvas');
  frame(2);pane.z=220;
  assert.equal(frame(2),'draw','the pane changed size');
  assert.equal(frame(2),'draw,keep 220x160 at 0,40');
  assert.equal(pass.estimatedTargetBytes,4*220*160);
  renderer.render=()=>{throw new Error('draw failed');};
  assert.throws(()=>frame(3),/draw failed/);
  renderer.render=()=>log.push('draw');
  assert.equal(frame(2),'draw,keep 220x160 at 0,40','a failed draw keeps nothing');
  pass.dispose();cover.dispose();
});
