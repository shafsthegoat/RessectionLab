import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {decodePose,POSE_SPLIT,POSE_STOP,POSE_INSTRUMENT,acceptedEventSlots} from '../src/surgical-state-stream.ts';

test('POSE 8 reads the two hands and a parked instrument and rejects invalid or unnamed points',()=>{
  const raw=JSON.parse(readFileSync(new URL('./fixtures/state-stream-frames.json',import.meta.url),'utf8')).frames[2];
  const seed=Buffer.from(raw,'base64'),start=seed.readUInt16LE(6),a=start+88,b=a+112,end=b+112;
  const bytes=new Uint8Array(end+2*16+36),view=new DataView(bytes.buffer);
  bytes.set(seed.subarray(0,start+88));view.setUint32(8,bytes.length-start,true);bytes[start+47]=2;
  view.setUint32(start+80,POSE_SPLIT|POSE_STOP|POSE_INSTRUMENT|(1<<20)|(1<<25),true);
  for(const offset of [a,b]){
    bytes.set(new TextEncoder().encode(offset===a?'left':'right'),offset);
    bytes.set(new TextEncoder().encode('cusa'),offset+16);
    view.setFloat64(offset+96,1,true);bytes[offset+104]=2;
  }
  bytes[a+10]=2;bytes[b+11]=5;
  for(const off of [end,end+16]){
    [-5.25,2,7].forEach((x,i)=>view.setFloat32(off+i*4,x,true));
    view.setUint16(off+12,off===end?6:18,true);
    bytes[off+14]=Number(off>end);
  }
  view.setUint32(end+32,91,true);
  const frame={loopId:'surgical-t',kind:'pose',seq:0,quantum:0,inputSeq:0,bytes};
  const {slots,left}=decodePose(frame,true);
  assert.equal(left[0].id,91);
  assert.deepEqual(slots.left.stopPoints,{stopTip:{point:[-5.25,2,7],shaft:false,label:6}});
  assert.deepEqual(acceptedEventSlots(slots).right.stopPoints,{stopShaft:{point:[-5.25,2,7],shaft:true,label:18}});
  bytes[b+11]=0;
  assert.throws(()=>decodePose(frame,true),/witness/);
  bytes[b+11]=5;
  view.setFloat32(end,NaN,true);
  assert.throws(()=>decodePose(frame,true),/witness/);
});
