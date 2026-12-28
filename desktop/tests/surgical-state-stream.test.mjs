import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {FieldStreamDecoder,decodePose,POSE_CONTACT,POSE_REACTION,POSE_SPLIT,POSE_STOP,POSE_INSTRUMENT,STOP_BODIES,half,applyRecord,coalesceRecords,RECORD_FULL,RECORD_RANGES,RECORD_KEYED,
  FIELD_PIAL_POSITIONS,FIELD_REMOVED,FIELD_DEFORMATION,FIELD_FLUID} from '../src/surgical-state-stream.ts';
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

test('a POSE record of layout revision 1 decodes unchanged and revision 2 adds each slot\'s reaction (O1)',()=>{
  // The golden frame is revision 1 (no POSE_REACTION flag), as every recorded unit stream before December 21.
  const old=decodePose(frames[2],true);
  assert.equal(old.flags&POSE_REACTION,0);assert.equal('reactionN' in old.slots.right,false);
  // Revision 2: the flag in the POSE word at 80 and an f32 at slot byte 108 (revision 1's zero padding); same size.
  const bytes=frames[2].bytes.slice(),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength),payload=view.getUint16(6,true);
  view.setUint32(payload+80,view.getUint32(payload+80,true)|POSE_REACTION,true);
  const slots=bytes[payload+47];
  for(let i=0;i<slots;i++)view.setFloat32(payload+88+i*112+108,.0125*(i+1),true);
  const pose=decodePose({...frames[2],bytes},true);
  assert.equal(bytes.byteLength,frames[2].bytes.byteLength);
  assert.deepEqual(Object.values(pose.slots).map(s=>s.reactionN),Array.from({length:slots},(_,i)=>Math.fround(.0125*(i+1))));
  assert.deepEqual({...pose.slots.right,reactionN:undefined},{...old.slots.right,reactionN:undefined});
  assert.equal('placedReactionN' in pose.slots.right,false);
  // Revision 3: under POSE_SPLIT bytes 106-111 of a slot are three half floats (soft reaction, stop force, placed load);
  // same size, POSE_REACTION clear (a revision 2 decoder ignores them), reactionN derived.
  view.setUint32(payload+80,(view.getUint32(payload+80,true)|POSE_SPLIT)&~POSE_REACTION,true);
  view.setUint16(payload+88+106,0x2266,true);view.setUint16(payload+88+108,0x4100,true);view.setUint16(payload+88+110,0x3a66,true);
  const placed=decodePose({...frames[2],bytes},true),first=Object.values(placed.slots)[0];
  assert.deepEqual([first.softReactionN,first.stopForceN,first.placedReactionN,first.reactionN],[half(0x2266),2.5,half(0x3a66),2.5]);
  assert.ok(Math.abs(first.softReactionN-.0125)<1e-5&&Math.abs(first.placedReactionN-.8)<1e-3);
  // Revision 4: under POSE_STOP the unused end of a slot's name (bytes 8-13) is the stiff contacts' force and what stops the tool; a record
  // without the flag, with or without those bytes, reads as before.
  view.setUint16(payload+88+8,0x3e00,true);bytes[payload+88+10]=STOP_BODIES.indexOf('bone');bytes[payload+88+11]=STOP_BODIES.indexOf('vein');bytes[payload+88+13]=STOP_BODIES.indexOf('otherInstrument');
  assert.deepEqual(decodePose({...frames[2],bytes},true).slots,placed.slots);
  view.setUint32(payload+80,view.getUint32(payload+80,true)|POSE_STOP,true);
  const stops=decodePose({...frames[2],bytes},true).slots;
  assert.deepEqual(Object.values(stops)[0],{...first,stiffForceN:1.5,stopTip:'bone',stopShaft:'vein',instrumentTip:null,instrumentShaft:'otherInstrument'});assert.deepEqual(Object.keys(stops),Object.keys(placed.slots));
  view.setUint16(payload+88+8,0x7e00,true);assert.equal(Object.values(decodePose({...frames[2],bytes},true).slots)[0].stiffForceN,null,'UNKNOWN');
  bytes[payload+88+10]=200;assert.equal(Object.values(decodePose({...frames[2],bytes},true).slots)[0].stopTip,undefined,'an unknown code is not nothing');
  // Revision 5: under POSE_INSTRUMENT bytes 14-15 are the jaws' opening, bit 128 says that the engine drove the tool, and 36-byte rows of the
  // instruments left in the field follow the slots. Without the flag none of it is read, and a longer record is refused.
  bytes[payload+88+10]=0;view.setUint16(payload+88+14,0x4366,true);bytes[payload+88+104]|=128;
  const plain=decodePose({...frames[2],bytes},true);
  assert.equal('jawOpeningMm' in Object.values(plain.slots)[0],false);assert.equal('left' in plain,false);
  const longer=new Uint8Array(bytes.length+36),row=new DataView(longer.buffer,bytes.length);longer.set(bytes);
  row.setUint32(0,7,true);row.setUint16(4,2,true);row.setUint16(6,0x4000,true);[1.5,-2.25,90.125,0,.5,0,.5].forEach((v,i)=>row.setFloat32(8+4*i,v,true));
  const size=new DataView(longer.buffer);size.setUint32(8,size.getUint32(8,true)+36,true);
  assert.throws(()=>decodePose({...frames[2],bytes:longer},true),/pose size/);
  view.setUint32(payload+80,view.getUint32(payload+80,true)|POSE_INSTRUMENT,true);longer.set(bytes.subarray(payload+80,payload+84),payload+80);
  const drawn=decodePose({...frames[2],bytes},true),jawed=Object.values(drawn.slots);
  assert.equal('gripContents' in jawed[0],false);
  // The native publication distinguishes attached, free and mixed grips. Contact can be zero throughout.
  const held = bytes.slice(), gripView = new DataView(held.buffer);
  held[payload+88+104]|=4;
  gripView.setUint16(payload+88+6,0x2400,true);
  for(const [code,contents] of [[1,'attached'],[2,'free'],[3,'mixed']]){
    gripView.setUint32(payload+80,view.getUint32(payload+80,true)|(code<<12),true);
    const hand=Object.values(decodePose({...frames[2],bytes:held},true).slots)[0];
    assert.deepEqual([hand.gripContents,hand.gripReactionN],[contents,half(0x2400)]);
  }
  assert.deepEqual([jawed[0].jawOpeningMm,jawed[0].driven,drawn.left],[half(0x4366),true,[]]);
  const resting=decodePose({...frames[2],bytes:longer},true);
  assert.deepEqual(resting.slots,drawn.slots);
  assert.deepEqual(resting.left,[{id:7,index:2,jawOpeningMm:2,position:[1.5,-2.25,90.125],quaternion:[0,.5,0,.5]}]);
  assert.equal(half(0x3c00),1);assert.equal(half(0),0);assert.equal(half(0x0001),2**-24);
});

test('typed field records edit one persistent buffer per field in place, by range and by key',()=>{
  const decoder=new FieldStreamDecoder();
  const first=decoder.decode(frames[0]);
  assert.ok(first.records.every(r=>r.op===RECORD_FULL));
  const pial=decoder.buffers.get(FIELD_PIAL_POSITIONS);
  const storage=pial.data;
  const second=decoder.decode(frames[1]);
  const byField=new Map(second.records.map(r=>[r.field,r]));
  assert.equal(byField.get(FIELD_PIAL_POSITIONS).op,RECORD_RANGES);
  assert.deepEqual(Array.from(byField.get(FIELD_PIAL_POSITIONS).ranges),[0,1,4,1,10,1]);
  assert.equal(byField.get(FIELD_REMOVED).op,RECORD_KEYED);            // an added cell: one upserted key
  assert.deepEqual(Array.from(byField.get(FIELD_REMOVED).keys),[8]);
  assert.equal(decoder.buffers.get(FIELD_PIAL_POSITIONS),pial);         // the same persistent buffer object ...
  assert.equal(pial.data,storage);                                      // ... edited in its own storage
  assert.equal(pial.revision,2);
  assert.deepEqual(Array.from(decoder.buffers.get(FIELD_REMOVED).keys),[3,5,8]);
});

test('keyed replacements allocate only the live rows and preserve their acknowledged base',()=>{
  const field=FIELD_DEFORMATION,width=3;
  const base=applyRecord(undefined,{field,width,op:RECORD_FULL,revision:1,base:0,rows:2,
    keys:Int32Array.of(4,9),data:Float64Array.of(1,2,3,4,5,6)});
  const edit={field,width,op:RECORD_KEYED,revision:2,base:1,rows:2,keys:Int32Array.of(4,8),
    data:Float64Array.of(9,8,7,6,5,4),deleted:Int32Array.of(9)};
  const next=applyRecord({...base},edit);
  assert.deepEqual(next.keys,edit.keys);
  assert.deepEqual(next.data,edit.data);
  assert.equal(next.keys.buffer.byteLength,8);
  assert.equal(next.data.buffer.byteLength,48);
  assert.deepEqual(base.keys,Int32Array.of(4,9));
  assert.deepEqual(base.data.subarray(0,6),Float64Array.of(1,2,3,4,5,6));
  for(const rows of [1,3,0xffffffff])assert.throws(()=>applyRecord({...base},{...edit,rows}),/record key count/);
});

test('coalesced records equal applying them in order (union of ranges or keys, latest rows)',()=>{
  let seed=7;const rand=n=>{seed=(seed*1103515245+12345)%2147483648;return seed%n;};
  const dense=(field,w,rows)=>{const data=new (field===FIELD_PIAL_POSITIONS?Uint32Array:Int32Array)(rows*w);for(let i=0;i<data.length;i++)data[i]=rand(9);return data;};
  for(const [field,w,keyed] of [[FIELD_PIAL_POSITIONS,4,false],[FIELD_REMOVED,0,true],[FIELD_DEFORMATION,3,true],[FIELD_FLUID,1,true]]){
    for(let trial=0;trial<40;trial++){
      const full={field,op:RECORD_FULL,width:w,rows:0,revision:1,base:0};
      if(keyed){const keys=Int32Array.from([...new Set(Array.from({length:rand(8)},()=>rand(20)))].sort((a,b)=>a-b));
        Object.assign(full,{rows:keys.length,keys,data:Float64Array.from({length:keys.length*w},()=>rand(5))});}
      else{full.rows=rand(10);full.data=dense(field,w,full.rows);}
      const edits=[];let rows=full.rows,keys=keyed?Array.from(full.keys):null;
      for(let r=2;r<5;r++){
        if(keyed){
          const up=[...new Set(Array.from({length:rand(5)},()=>rand(20)))].sort((a,b)=>a-b);
          const del=[...new Set(Array.from({length:rand(3)},()=>rand(20)))].filter(k=>!up.includes(k)).sort((a,b)=>a-b);
          const after=new Set(keys);up.forEach(k=>after.add(k));del.forEach(k=>after.delete(k));keys=[...after];
          edits.push({field,op:RECORD_KEYED,width:w,rows:after.size,revision:r,base:r-1,keys:Int32Array.from(up),
            data:Float64Array.from({length:up.length*w},()=>rand(5)),deleted:Int32Array.from(del)});
        }else{
          const next=rand(10),ranges=[],start=Math.min(rows,next);
          for(let i=0;i<start;i++)if(rand(3)===0)ranges.push(i,1);
          if(next>start)ranges.push(start,next-start);
          const n=ranges.reduce((t,v,i)=>i%2?t+v:t,0);
          edits.push({field,op:RECORD_RANGES,width:w,rows:next,revision:r,base:r-1,ranges:Uint32Array.from(ranges),data:dense(field,w,n)});
          rows=next;
        }
      }
      let stepwise=applyRecord(undefined,full);
      for(const e of edits)stepwise=applyRecord(stepwise,e);
      let merged=edits[0];for(const e of edits.slice(1))merged=coalesceRecords(merged,e);
      const once=applyRecord(applyRecord(undefined,full),merged);
      assert.equal(once.revision,stepwise.revision);assert.equal(once.rows,stepwise.rows);
      assert.deepEqual(Array.from(once.data.subarray(0,once.rows*w)),Array.from(stepwise.data.subarray(0,stepwise.rows*w)));
      if(keyed)assert.deepEqual(Array.from(once.keys.subarray(0,once.rows)),Array.from(stepwise.keys.subarray(0,stepwise.rows)));
    }
  }
});

test('a record that edits a revision the decoder does not hold is refused',()=>{
  const decoder=new FieldStreamDecoder();
  decoder.decode(frames[0]);
  decoder.buffers.get(FIELD_REMOVED).revision=99;
  assert.throws(()=>decoder.decode(frames[1]),/record base revision/);
});
