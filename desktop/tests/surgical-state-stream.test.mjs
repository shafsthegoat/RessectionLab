import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {FieldStreamDecoder,decodePose,POSE_CONTACT} from '../src/surgical-state-stream.ts';
import {SurgicalViewDeltaStore,surgicalViewChange} from '../src/surgical-view-delta.ts';

// Frames written by the Python encoder (tests/test_surgical_state_stream.py golden_frames keeps this file current).
const golden=JSON.parse(readFileSync(new URL('./fixtures/state-stream-frames.json',import.meta.url),'utf8'));
const frames=golden.frames.map((text,i)=>{
  const bytes=new Uint8Array(Buffer.from(text,'base64'));
  // Offset the bytes inside a larger buffer: a forwarded frame need not start at an aligned address.
  const shifted=new Uint8Array(bytes.length+3);shifted.set(bytes,3);
  return {loopId:'surgical-t',kind:['field','field','pose'][i],seq:0,quantum:0,inputSeq:0,bytes:i===1?shifted.subarray(3):bytes};
});

test('FIELD frames from the Python encoder rebuild the full views through the view-delta store',()=>{
  const decoder=new FieldStreamDecoder(),store=new SurgicalViewDeltaStore();
  const first=decoder.decode(frames[0]);
  assert.equal(first.header.full,true);assert.equal(first.header.token,'vd1:t:1');assert.equal(first.header.buildMs,2.5);
  const held=store.accept(first.reply,'','case');
  assert.deepEqual(held.view,golden.views[0]);
  const second=decoder.decode(frames[1]);
  assert.equal(second.header.base,'vd1:t:1');assert.equal(second.header.skipped,2);assert.equal(second.header.full,false);
  assert.deepEqual(Array.from(second.arrays.pialRowsChanged),[0,4,10]);
  assert.deepEqual(Array.from(second.arrays.removedAdded),[8]);
  const merged=store.accept(second.reply,'vd1:t:1','case');
  assert.deepEqual(merged.view,golden.views[1]);
  assert.deepEqual(merged.view.removedAdded,[8]);assert.deepEqual(merged.view.removalFieldV1Changed,[8,77]);
  assert.ok(surgicalViewChange(merged.view).changed.includes('sourcePialBoundaryV1'));
});

test('a FIELD frame whose base this decoder never held is refused, never applied to another view',()=>{
  const decoder=new FieldStreamDecoder();
  assert.throws(()=>decoder.decode(frames[1]),/STATE_STREAM_INVALID/);
  const bad={...frames[0],bytes:frames[0].bytes.slice()};bad.bytes[0]=0;
  assert.throws(()=>decoder.decode(bad),/STATE_STREAM_INVALID/);
});

test('a POSE frame carries the engine pose bit for bit',()=>{
  const pose=decodePose(frames[2]);
  assert.equal(pose.poseSeq,4);assert.equal(pose.quantum,3);assert.equal(pose.inputSeq,2);
  assert.equal(pose.stateId,'sha256:'+'02'.repeat(32));assert.equal(pose.status,'accepted');assert.equal(pose.operation,'apply');
  assert.equal(pose.outcomeClass,'contact-stop');assert.equal(pose.worldTicks,130);assert.equal(pose.flags&POSE_CONTACT,0);
  assert.deepEqual(pose.slots.right,{instrument:'cusa',position:[1.5,-2.25,3.125],quaternion:[0,0,.6,.8],active:true,inserted:true,grip:false,held:false,contact:false});
  assert.equal(pose.committedEpochMs,1700000000000.5);assert.equal(pose.startEpochMs,1699999999800.25);
});
