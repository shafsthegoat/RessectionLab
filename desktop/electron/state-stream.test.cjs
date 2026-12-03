'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {StreamFrameReader}=require('./sidecar.cjs');

// One resectionlab.state-stream.v1 frame (src/resectionlab/surgical_state_stream.py frame()).
function frame(kind,loopId,seq,quantum,inputSeq,payload){
  const loop=Buffer.from(loopId),headerBytes=32+loop.length+((8-(32+loop.length)%8)%8);
  const head=Buffer.alloc(headerBytes);
  head.write('RLS1',0,'latin1');head.writeUInt16LE(kind,4);head.writeUInt16LE(headerBytes,6);head.writeUInt32LE(payload.length,8);
  head.writeUInt32LE(seq,12);head.writeUInt32LE(quantum,16);head.writeUInt16LE(loop.length,20);head.writeBigUInt64LE(BigInt(inputSeq),24);
  loop.copy(head,32);
  return Buffer.concat([head,payload]);
}

test('frames split at every byte boundary are cut out whole and in order',()=>{
  const frames=[frame(1,'surgical-a',1,0,1,Buffer.alloc(304,7)),frame(2,'surgical-a',1,0,1,Buffer.alloc(5000,3)),frame(3,'surgical-a',1,1,2,Buffer.alloc(0))];
  const all=Buffer.concat(frames);
  for(const stride of [1,7,31,64,4096,all.length]){
    const got=[];const reader=new StreamFrameReader(f=>got.push(f));
    for(let i=0;i<all.length;i+=stride)reader.push(all.subarray(i,i+stride));
    assert.deepEqual(got.map(f=>[f.kind,f.seq,f.quantum,f.inputSeq,f.loopId,f.bytes.length]),
      [['pose',1,0,1,'surgical-a',frames[0].length],['field',1,0,1,'surgical-a',frames[1].length],['end',1,1,2,'surgical-a',frames[2].length]]);
    assert.ok(got.every((f,i)=>Buffer.from(f.bytes).equals(frames[i])));
    assert.equal(reader.bytes,0);
  }
});

test('a bad magic, kind or size ends the stream before any payload is forwarded',()=>{
  for(const mutate of [b=>b.write('XXXX',0,'latin1'),b=>b.writeUInt16LE(9,4),b=>b.writeUInt32LE(65*1024*1024,8),b=>b.writeUInt16LE(200,20)]){
    const bad=frame(1,'surgical-a',1,0,1,Buffer.alloc(8));mutate(bad);
    const got=[];const reader=new StreamFrameReader(f=>got.push(f));
    assert.throws(()=>reader.push(bad),/STATE_STREAM_INVALID/);
    reader.push(frame(1,'surgical-a',2,0,1,Buffer.alloc(8)));
    assert.deepEqual(got,[]);
  }
});
