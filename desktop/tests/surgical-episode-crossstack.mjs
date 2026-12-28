/** A generated episode stream (registered-cortex coupon; testcases/.../harness/episode/make_fixture.py writes it) through
 * the desktop's episode consumer: the FIELD messages the reference consumer took, in order, must leave the same field
 * buffers, byte for byte; every POSE decodes, its input seq is a goal the runner had applied.
 * usage: node --experimental-strip-types tests/surgical-episode-crossstack.mjs fixture.json */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import * as episode from '../src/surgical-episode.ts';
const {decodeEpisodeField,EpisodeFieldConsumer,EpisodePoseTrack}=episode;
const [path]=process.argv.slice(2);
assert(path,'Usage: surgical-episode-crossstack.mjs fixture.json');
if(path==='--frazier-commands'){
  const poses=JSON.parse(fs.readFileSync(0,'utf8'));
  const intent={kind:'grip',slot:'right',parameters:{aspiration:.8},speedMmPerSecond:4};
  const activation=episode.suctionGripTransition('right',intent.parameters,true);
  const release=episode.suctionGripTransition('right',{},false);
  console.log(JSON.stringify([activation,...poses.map(target=>episode.goalOfIntent({...intent,target})),release]));
  process.exit(0);
}
const f=JSON.parse(fs.readFileSync(path,'utf8'));
const frameOf=(entry,i)=>{const bytes=new Uint8Array(Buffer.from(entry.b64,'base64'));
  const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  return {loopId:f.episodeId,kind:entry.kind,seq:v.getUint32(12,true),quantum:v.getUint32(16,true),inputSeq:Number(v.getBigUint64(24,true)),bytes,index:i};};
const frames=f.frames.map(frameOf);
if(f.schema==='episode-frazier-fixture.v1'){
  const track=new EpisodePoseTrack(),seen=[];
  for(const frame of frames){
    const pose=track.take(frame,frame.index);
    assert(pose);
    const hand=pose.slots.right;
    if(hand.active&&hand.held)seen.push(frame.inputSeq);
  }
  assert(seen.some(seq=>seq>f.activateSequence&&seq<f.releaseSequence),'motion under suction acquired the coupon');
  assert.equal(track.newest.inputSeq,f.releaseSequence);
  assert.equal(track.newest.slots.right.active,false);
  assert.equal(track.newest.slots.right.held,false);
  assert.equal(track.newest.slots.right.grip,false);
  console.log(JSON.stringify({status:'PASS',scope:'generated Frazier coupon acquisition and release',poses:frames.length,
    firstAcquiredInput:seen[0],releaseInput:f.releaseSequence}));
  process.exit(0);
}
const consumer=new EpisodeFieldConsumer(),track=new EpisodePoseTrack();
const taken=new Set(f.taken);
let fields=0,poses=0,skipped=0;
for(const frame of frames){
  if(frame.kind==='pose'){assert(track.take(frame,frame.index));poses++;continue;}
  const message=decodeEpisodeField(frame);fields++;
  assert.equal(message.inputSeq,frame.inputSeq);
  if(!taken.has(frame.index)){skipped++;continue;}
  assert(consumer.take(message),`message ${message.revision} applies`);
}
assert.equal(consumer.revision,f.consumerRevision);
const bytes=a=>Buffer.from(a.buffer,a.byteOffset,a.byteLength);
assert.deepEqual([...consumer.buffers.keys()].sort(),Object.keys(f.consumerBuffers).map(Number).sort());
for(const [field,want] of Object.entries(f.consumerBuffers)){
  const got=consumer.buffers.get(Number(field));
  assert.equal(got.revision,want.revision,`field ${field} revision`);
  assert(bytes(got.data.subarray(0,got.rows*got.width)).equals(Buffer.from(want.data,'base64')),`field ${field} data bytes`);
  if(want.keys!==undefined)assert(bytes(got.keys.subarray(0,got.rows)).equals(Buffer.from(want.keys,'base64')),`field ${field} key bytes`);
}
const goalSeqs=new Set([0,...f.goals.map(g=>g.seq)]);
assert(frames.filter(x=>x.kind==='pose').every(x=>goalSeqs.has(x.inputSeq)));
console.log(JSON.stringify({status:'PASS',scope:'episode FIELD records and POSE frames, generated coupon stream',poses,fields,taken:taken.size,skipped,
  revision:consumer.revision,fieldsHeld:[...consumer.buffers.keys()],newestPose:track.newest?.quantum}));
