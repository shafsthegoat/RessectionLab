// The renderer side of the persistent episode (src/surgical-episode.ts), on generated frames: the FIELD consumer's
// bases, goals sent per display frame without waiting, the drawn tool pose (engine pose; labelled interpolation that
// never passes the newest pose), the pending goal and the response meter. The cross-stack proof against the Python
// reference consumer is tests/surgical-episode-crossstack.mjs.
import assert from 'node:assert/strict';
import test from 'node:test';
import {tmpdir} from 'node:os';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {SessionTrace} from '../electron/sandbox-session-trace.cjs';
import {sessionAccounting,sessionInputRows,summarizeEpisode} from '../electron/live-episode-session.cjs';
import {archivedRemoval,operatorInputClocks,stepRemovals} from '../electron/live-session-accounting.cjs';
import {decodeEpisodeField,decodeEpisodeInputEffects,episodeInstruments,episodeOutcomeText,episodeView,episodeViewFields,episodeWall,EpisodeFieldConsumer,EpisodeGoalSender,EpisodeMaterialWall,EpisodePoseTrack,EpisodeResponseMeter,EpisodeViewFields,goalOfAction,goalOfIntent} from '../src/surgical-episode.ts';
import {EpisodeRun} from '../src/surgical-episode-run.ts';
import {engineWalls} from '../src/viewer/nativeWallRecord.ts';

const pad=n=>(8-n%8)%8;
function frame(kind,seq,inputSeq,payload,loop='episode-t'){
  const id=Buffer.from(loop),headerBytes=32+id.length+pad(32+id.length),out=Buffer.alloc(headerBytes+payload.length);
  out.write('RLS1',0,'latin1');out.writeUInt16LE(kind,4);out.writeUInt16LE(headerBytes,6);out.writeUInt32LE(payload.length,8);
  out.writeUInt32LE(seq,12);out.writeUInt32LE(seq,16);out.writeUInt16LE(id.length,20);out.writeBigUInt64LE(BigInt(inputSeq),24);
  id.copy(out,32);Buffer.from(payload).copy(out,headerBytes);
  return {loopId:loop,kind:kind===1?'pose':'field',seq,quantum:seq,inputSeq,bytes:new Uint8Array(out)};
}
const section=(code,dtype,count,body)=>{const h=Buffer.alloc(16);h.writeUInt16LE(code,0);h.writeUInt16LE(dtype,2);h.writeUInt32LE(count,4);
  h.writeBigUInt64LE(BigInt(body.length+pad(body.length)),8);return Buffer.concat([h,body,Buffer.alloc(pad(body.length))]);};
const i32=values=>Buffer.from(Int32Array.from(values).buffer);
// A record of the removed-cell field (id 2, keyed, int32, width 0): FULL or KEYED against `base`.
function removedRecord(revision,{full,keys=[],deleted=[],rows,base=0}){
  const h=Buffer.alloc(32);h.writeUInt16LE(2,0);h[2]=full?0:2;h[3]=2;h.writeUInt32LE(0,4);
  h.writeUInt32LE(full?full.length:rows,8);h.writeUInt32LE(revision,12);h.writeUInt32LE(full?0:base,16);
  h.writeUInt32LE(full?full.length:keys.length,20);h.writeUInt32LE(full?0:deleted.length,24);
  const parts=full?[i32(full),Buffer.alloc(pad(4*full.length))]:[i32(keys),Buffer.alloc(pad(4*keys.length)),i32(deleted),Buffer.alloc(pad(4*deleted.length))];
  return section(32,1,32+parts.reduce((a,p)=>a+p.length,0),Buffer.concat([h,...parts]));
}
function fieldFrame(revision,base,records,{final=false,inputSeq=0,cortex}={}){
  const json=Buffer.from(JSON.stringify({schema:'resectionlab.episode-stream.v1',revision,base,fieldRevisions:{},cortex}));
  const token=Buffer.from(String(revision)),baseToken=Buffer.from(String(base)),head=Buffer.alloc(64);
  const sections=[section(1,1,json.length,json),...records];
  head.writeUInt32LE(revision,0);head.writeUInt32LE(sections.length,4);head.writeUInt32LE(final?2:0,8);
  head.writeUInt16LE(token.length,48);head.writeUInt16LE(baseToken.length,50);
  const tokens=Buffer.concat([token,baseToken]);
  return frame(2,revision,inputSeq,Buffer.concat([head,tokens,Buffer.alloc(pad(tokens.length)),...sections]));
}
function poseFrame(revision,inputSeq,position,simulatedS=revision/40,{flags=1,outcome=255,globalFlags=0,instrument='cusa'}={}){
  const p=Buffer.alloc(88+112);p.writeDoubleLE(simulatedS,0);p[47]=1;
  p.write('right',88,'utf8');p.write(instrument,104,'utf8');
  [...position,0,0,0,1].forEach((v,k)=>p.writeDoubleLE(v,88+48+8*k));
  p.writeUInt32LE(globalFlags,80);p[88+104]=flags;p[88+105]=outcome;
  return frame(1,revision,inputSeq,p);
}
const removed=consumer=>Array.from(consumer.buffers.get(2)?.keys??[]);

test('field messages apply to the base they name; older ones are skipped; an unknown base is refused', () => {
  const consumer=new EpisodeFieldConsumer();
  const m3=decodeEpisodeField(fieldFrame(3,0,[removedRecord(3,{full:[4,9]})],{inputSeq:2}));
  assert.equal(m3.inputSeq,2);
  assert.deepEqual(consumer.take(m3),{revision:3,changed:[2],final:false});
  // Message 5 is against base 3 (acknowledged); message 7 is lost; message 9 is against base 3 again (the ack of 5
  // had not arrived): both apply to the buffers of 3, which the consumer kept although it applied 5 on top.
  consumer.take(decodeEpisodeField(fieldFrame(5,3,[removedRecord(5,{keys:[11],rows:3,base:3})])));
  assert.deepEqual(removed(consumer),[4,9,11]);
  consumer.take(decodeEpisodeField(fieldFrame(9,3,[removedRecord(9,{keys:[2,12],deleted:[9],rows:3,base:3})])));
  assert.deepEqual(removed(consumer),[2,4,12]);
  assert.equal(consumer.take(decodeEpisodeField(fieldFrame(8,5,[]))),null);
  // Base 9 acknowledged: bases older than it are dropped.
  consumer.take(decodeEpisodeField(fieldFrame(10,9,[removedRecord(10,{keys:[],deleted:[2],rows:2,base:9})],{final:true})));
  assert.deepEqual(removed(consumer),[4,12]);
  assert.throws(()=>consumer.take(decodeEpisodeField(fieldFrame(11,3,[]))),/EPISODE_STREAM_BASE/);
});

test('a stagnant field acknowledgement base stops accepting an unbounded history',()=>{
  const consumer=new EpisodeFieldConsumer();
  for(let revision=1;revision<=64;revision++)assert(consumer.take(decodeEpisodeField(fieldFrame(revision,0,[]))));
  assert.throws(()=>consumer.take(decodeEpisodeField(fieldFrame(65,0,[]))),/acknowledgement base.*advance/i);
});

test('a skipped cortical sample carries its field changes against the same acknowledged base',()=>{
  const consumer=new EpisodeFieldConsumer();
  const sample=(revision,base,fields,cells)=>decodeEpisodeField(fieldFrame(revision,base,
    [removedRecord(revision,{full:cells})],{cortex:{revision,fields}}));
  consumer.take(sample(1,0,{brainShiftV1:{level:0},sourceVacancyV1:null,cutBoundaryTransportV1:{origin:[0,0,0]}},[1]));
  // Sample 2 was coalesced. Sample 3 supplies both changes against sample 1.
  consumer.take(sample(3,1,{brainShiftV1:{level:1},cutBoundaryTransportV1:{origin:[2,0,0]}},[1,2]));
  assert.deepEqual(consumer.cortex,{revision:3,fields:{
    brainShiftV1:{level:1},sourceVacancyV1:null,cutBoundaryTransportV1:{origin:[2,0,0]}}});
  assert.deepEqual(removed(consumer),[1,2]);
  consumer.take(decodeEpisodeField(fieldFrame(4,3,[])));
  assert.equal(consumer.cortex.revision,3);
  assert.throws(()=>new EpisodeFieldConsumer().take(sample(5,0,{sourceVacancyV1:null},[])),/cortical sample base/);
  assert.deepEqual(removed(consumer),[1,2]);
});

test('goals go out once per display frame per changed hand', () => {
  const posted=[];let t=0;
  const sender=new EpisodeGoalSender((c,entry)=>{posted.push(c);entry.seq=posted.length;return true;},()=>t);
  const move=z=>({kind:'move',slot:'right',pose:{position:[0,0,z],quaternion:[0,0,0,1]},speedMmPerSecond:5});
  assert.equal(sender.frame({right:move(1)}).length,1);
  t=16;assert.equal(sender.frame({right:move(1)}).length,0);           // unchanged: nothing sent
  t=32;assert.equal(sender.frame({right:move(2),left:null}).length,1); // left had nothing: nothing to cancel
  sender.ack(7);
  t=48;const [cancel]=sender.frame({right:null});
  assert.equal(cancel.command,'cancelGoal');
  assert.deepEqual(sender.sent.map(s=>[s.seq,s.command]),[[1,'setGoal'],[2,'setGoal'],[3,'episodeAck'],[4,'cancelGoal']]);
  assert.equal(sender.ack(8).seq,5);
  assert.equal(sender.frame({}).length,0);
  assert.equal(sender.lastGoal('right'),null); // cancelled
  const [next]=sender.frame({right:move(3)});
  assert.equal(sender.lastGoal('right'),next);
  assert.equal(next.seq,6);
});

test('the tool is drawn at the engine pose; interpolation is labelled and never passes the newest pose', () => {
  const track=new EpisodePoseTrack();
  track.take(poseFrame(1,0,[0,0,0]),1000);
  assert.deepEqual(track.drawn('right',1010,true).interpolated,null);   // one pose: nothing to interpolate
  track.take(poseFrame(2,1,[0,0,4]),1025);
  assert.equal(track.take(poseFrame(2,1,[9,9,9]),1030),null);           // not newer: ignored
  const exact=track.drawn('right',1030);
  assert.deepEqual([exact.position,exact.revision,exact.interpolated],[[0,0,4],2,null]);
  const half=track.drawn('right',1037.5,true);
  assert.deepEqual(half.position,[0,0,2]);
  assert.deepEqual(half.interpolated,{from:1,to:2,t:.5});
  assert.deepEqual(track.drawn('right',5000,true).position,[0,0,4]);  // clamped at the newest engine pose
});

test('a slow drive does not hold the process that writes a session record, and the pages stay in order',async t=>{
  const fs=(await import('node:fs')).default,h={longTasks:[],fieldStages:[],renderTasks:[],bandTasks:[]},s={poses:[],fences:[],stale:[],reduced:[],held:[],drawn:[],poseHolds:[]};
  const pages=new SessionTrace(tmpdir(),code=>runInNewContext(code,{performance,setTimeout,window:{__episodeHarness:h,__sandboxSession:s}}),[]);
  t.after(()=>pages.close());
  const write=fs.promises.writeFile;let writing=0;
  t.mock.method(fs.promises,'writeFile',async(...a)=>{writing++;await new Promise(done=>setTimeout(done,writing===1?120:5));return write(...a);});
  t.mock.method(fs,'writeFileSync',()=>{throw Error('a synchronous write');});
  h.frameTiming=[{serial:1,checks:{count:2}}];
  s.fences.push(1);const first=pages.write();s.fences.push(2);
  let turns=0;const beat=setInterval(()=>turns++,5);t.after(()=>clearInterval(beat));
  await new Promise(done=>setTimeout(done,20));s.fences.push(3);
  h.frameTiming.push({serial:1,gpuMs:12});const second=pages.write();
  await Promise.all([first,second]);clearInterval(beat);
  assert.ok(turns>5,'other work went on while the first page was being written');
  t.mock.restoreAll();
  const {trace,tasks}=await pages.read(EpisodeResponseMeter,()=>({}),false);
  assert.deepEqual(trace.fences,[1,2,3]);
  assert.deepEqual(tasks.frameTiming,[{serial:1,checks:{count:2}},{serial:1,gpuMs:12}]);
  assert.equal(h.frameTiming.length,0);
});

test('a session record waits for the drawn answer of an input given just before it is read',async t=>{
  const h={longTasks:[],fieldStages:[],renderTasks:[],bandTasks:[]},log={sent:[],fields:[],rates:[],poses:[],refused:0};
  const s={poses:[],fences:[],stale:[],reduced:[],held:[],drawn:[],poseHolds:[]},run={id:'a',log,meter:new EpisodeResponseMeter(log,{},'a'),poses:{newest:{inputSeq:4,quantum:9}}};
  run.meter.native=true;
  const pages=new SessionTrace(tmpdir(),code=>runInNewContext(code,{performance,setTimeout,window:{__episodeHarness:h,__sandboxSession:s},__resectionlabEpisode:run}),[]);
  t.after(()=>pages.close());
  log.sent.push({command:'setGoal',slot:'right',seq:5,at:0},{command:'episodeAck',seq:6});
  h.completedPose={episodeId:'earlier',revision:900};
  let read=false;const written=pages.write('before reset 1').then(()=>{read=true;});
  await new Promise(done=>setTimeout(done,20));assert.equal(read,false,'the engine has not applied the last input');
  run.poses.newest={inputSeq:5,quantum:10};h.completedPose={episodeId:'a',revision:9};
  await new Promise(done=>setTimeout(done,20));assert.equal(read,false,'its tick is not drawn yet');
  h.completedPose={episodeId:'a',revision:11};
  await written;
  await pages.write();   // a periodic page never waits
});

test('session trace joins a resumed episode once, keeping late rates and ordered evidence across Reset', async t=>{
  const h={longTasks:[],fieldStages:[],renderTasks:[],bandTasks:[]};
  const s={poses:[],fences:[],stale:[],reduced:[],held:[],drawn:[],poseHolds:[]};
  const ctx={performance,window:{__episodeHarness:h,__sandboxSession:s}},relay=[];
  const pages=new SessionTrace(tmpdir(),code=>runInNewContext(code,ctx),relay);
  t.after(()=>pages.close());
  const begin=id=>{
    const log={sent:[],fields:[],rates:[],poses:[],refused:0};
    const meter=new EpisodeResponseMeter(log,{},id);
    meter.native=true;
    ctx.__resectionlabEpisode={id,meter,log};
  };
  const emit=(revision,label)=>{
    const {log}=ctx.__resectionlabEpisode;
    log.rates.push({nativeLatency:{revision}});
    log.sent.push({command:'episodeAck'});
    s.fences.push(revision);
    h.fieldStages.push({revision});
    relay.push({revision});
    return pages.write(label);
  };
  begin('first');
  await emit(1,'before leaving');
  await emit(2);
  await emit(3,'before reset 1');
  s.native={first:[{revision:4}]};
  await emit(4);
  assert.equal(s.native.first,undefined);
  begin('next');
  await emit(5,'end');
  const {trace,tasks,episodes}=await pages.read(EpisodeResponseMeter,summarizeEpisode,true);
  assert.deepEqual(trace.fences,[1,2,3,4,5]);
  assert.deepEqual(tasks.stages,tasks.relay);
  assert.deepEqual(tasks.stages.map(r=>r.revision),trace.fences);
  assert.equal(episodes.get('first').sent,3);
  assert.equal(episodes.get('next').sent,1);
  assert.deepEqual(episodes.get('first').latency.native.map(r=>r.revision),[1,2,3,4]);
  assert.deepEqual(episodes.get('next').latency.native.map(r=>r.revision),[5]);
});

test('native meter pages preserve a split fence, effect, wall revision and every match', () => {
  const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=1;return true;},()=>5);
  sender.frame({right:{kind:'steer',slot:'right',velocityMmPerSecond:[0,0,1]}},0);
  const reference=new EpisodeResponseMeter(sender),paged=new EpisodeResponseMeter(sender),joined=new EpisodeResponseMeter(sender);
  const track=new EpisodePoseTrack();
  const drain=()=>joined.appendHistory(structuredClone(paged.takeHistory()));
  for(let i=1;i<=5;i++){
    const pose=track.take(poseFrame(i,i===1?0:1,[0,0,i*.1]),10*i);
    for(const meter of [reference,paged]){
      meter.native=true;
      meter.pose(pose,10*i);
      meter.publication('pose',i,{rendererAt:10*i});
      meter.publication('field',i,{rendererAt:10*i+1});
      meter.field(i,10*i+1);
      meter.appliedField(i,10*i+2,i<=3?1:4);
      if(i>1)meter.effect({inputSeq:1,slot:'right',status:'accepted',movedMm:.1,revision:i});
      meter.frame(i,{episodeId:pose.loopId,at:10*i+3,poseRevision:i,fieldRevision:i,slots:pose.slots,removal:null});
    }
    drain();
    for(const meter of [reference,paged])meter.fence(i,10*i+5);
  }
  drain();
  Object.assign(joined,paged.measurementState());
  assert.deepEqual(joined.summary(),reference.summary());
  assert.deepEqual(joined.latencyTrace(),reference.latencyTrace());
  assert.equal(paged.latencyTrace().completed.length,0);
});

test('the meter requires drawn motion after the mailbox sequence and measures from the input timestamp', () => {
  let t=0,seq=0;const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=++seq;return true;},()=>t),meter=new EpisodeResponseMeter(sender);
  const goal={kind:'steer',slot:'right',velocityMmPerSecond:[0,0,1]};
  t=5;sender.frame({right:goal},0);                  // seq 1
  t=100;sender.frame({right:null});                  // seq 2, never consumed below
  const track=new EpisodePoseTrack(),slots={};
  const pose=(r,seq,at,z)=>{const p=track.take(poseFrame(r,seq,[0,0,z]),at);meter.pose(p,at);slots[r]=p.slots;};
  pose(1,0,10,0);pose(2,1,35,0);pose(3,1,60,.4);pose(4,1,85,.4);
  meter.field(2,40);
  // Tick 2 consumed seq 1 and held the tip still. Only the frame that drew tick 3 matches.
  [[1,33,1,0],[2,50,2,0],[3,67,3,0],[4,84,3,2]].forEach(([serial,at,r,fieldRevision])=>{
    meter.frame(serial,{episodeId:'episode-t',at,poseRevision:r,fieldRevision,slots:slots[r],removal:null});meter.fence(serial,at+20);
  });
  const s=meter.summary();
  assert.equal(s.inputs,2);
  assert.equal(s.responseMs.p50,87);
  assert.deepEqual(s.unmatched,[{seq:2,command:'cancelGoal',slot:'right',reason:'no matching physical change in a fenced frame'}]);
  assert.equal(Math.round(s.tickRate),40);           // 3 ticks over 75 ms
  assert.equal(Math.round(s.displayFps),59);
  assert.deepEqual(s.staleGeometry,{frames:1,of:4,unsettled:0,maxWaitMs:27});  // frame 3 (67) still drew field 0; field 2 waited 27 ms
});

test('the physical meter rejects removal from another hand, an older capture or another episode',()=>{
  const hand=(active=false)=>({instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active,inserted:true,visible:true,outcomeClass:'cutting-dwell'});
  for(const [mode,expected] of [['other-hand',0],['old-removal',0],['old-wall',0],['other-episode',0],['right-removal',1]]){
    let time=0,seq=0;
    const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=++seq;return true;},()=>time);
    const meter=new EpisodeResponseMeter(sender,{right:hand(),left:hand()},'ep');
    time=1;
    if(mode==='other-hand')sender.once({kind:'apply',slot:'left'});
    sender.once({kind:'apply',slot:'right'});
    const slots={right:hand(),left:hand(mode==='other-hand')};
    meter.pose({loopId:'ep',quantum:1,inputSeq:0,slots,simulatedS:.025},2);
    meter.pose({loopId:'ep',quantum:2,inputSeq:seq,slots,simulatedS:.05},4);
    meter.frame(1,{episodeId:'ep',poseRevision:1,fieldRevision:1,at:0,slots,removal:{subSamples:0,cells:1,revision:1}});
    meter.fence(1,1);
    meter.frame(2,{episodeId:mode==='other-episode'?'different':'ep',poseRevision:2,fieldRevision:2,at:5,slots,
      wallRevision:mode==='old-wall'?1:2,removal:{subSamples:0,cells:2,revision:mode==='old-removal'?1:2}});
    meter.fence(2,8);
    assert.equal(meter.summary().measured,expected,mode);
  }
});

test('the episode meter uses per-hand sub-cell evidence and waits for the matching wall fence',()=>{
  const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=sender.sent.length+1;return true;},()=>5);
  const slot={position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true};
  const meter=new EpisodeResponseMeter(sender,{left:slot,right:slot},'ep');
  meter.hasInputEffects=true;
  sender.once({kind:'apply',slot:'left'},1);
  sender.once({kind:'apply',slot:'right'},2).dispatchedAt=5;
  meter.rendererEpochOffset=1000;
  meter.input(2,{revision:3,owedTicks:4,mailboxEpochMs:1005.5,tickStartEpochMs:1006,tickEndEpochMs:1007});
  meter.pose({loopId:'ep',quantum:3,inputSeq:2,simulatedS:.075,committedEpochMs:1007,slots:{}},7.5);
  meter.publication('pose',3,{publishedEpochMs:1007,mainReceivedEpochMs:1007.25,rendererAt:7.5});
  meter.publication('field',4,{publishedEpochMs:1007.5,mainReceivedEpochMs:1007.75,rendererAt:8});
  meter.appliedField(4,8.25);
  const right={inputSeq:2,slot:'right',status:'accepted',removedSubSamples:6,removedCells:0,removedByLabel:{Tumor:4,Cortex:2}};
  const left={inputSeq:1,slot:'left',status:'accepted',noEffectReason:'NO_TISSUE_IN_CUTTING_REGION',
    aspiratedMm3:.5,liquidChanged:false,materialChanged:false};
  for(const effect of decodeEpisodeInputEffects({revision:3,effects:[left,right]}))meter.effect(effect);
  // The displayed cell total is unchanged. Revision 3 contributes a traceable,
  // visible cut only once that revision's wall is installed and fenced.
  for(const serial of [1,2]){
    meter.frame(serial,{episodeId:'ep',poseRevision:4,at:8.5+serial,fieldRevision:4,wallRevision:serial+1,frameStartedAt:8.5,
      poseAdmittedAt:7.75,
      slots:{},removal:{subSamples:null,cells:10,revision:1}});
    meter.fence(serial,10+serial);
  }
  const {matches,commandEvidence} = meter.summary();
  assert.deepEqual(matches.map(m=>[m.slot,m.frameSerial,m.revision]),[['right',2,3]]);
  const {hops,owedTicks,consumedRevision}=matches[0].timing;
  assert.deepEqual([hops.sendToMailbox,hops.tick,hops.effectToFieldPublish,hops.fieldToApply,hops.submitToFence,
    owedTicks,consumedRevision],[.5,1,.5,.25,1.5,4,3]);
  assert.deepEqual(commandEvidence.map(row=>row.classificationEvidence.classification),['no-effect-by-law','applied']);
  assert.throws(()=>decodeEpisodeInputEffects({revision:3,effects:[{...right,removedSubSamples:-1}]}),/effect value/);
  assert.deepEqual(decodeEpisodeInputEffects({revision:3,effects:[right]})[0].removedByLabel,{Tumor:4,Cortex:2});
  assert.throws(()=>decodeEpisodeInputEffects({revision:3,effects:[{...right,removedByLabel:{Tumor:.5}}]}),/effect value/);
});

test('a completed activation may first be fenced after its goal ended; a refused one and a move may not',()=>{
  const hand=(active=false,z=0)=>({instrument:'cusa',position:[0,0,z],quaternion:[0,0,0,1],active,inserted:true,visible:true,outcomeClass:null});
  for(const [mode,expected] of [['activate-done',1],['activate-refused',0],['move-done',0]]){
    let time=0,seq=0;
    const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=++seq;return true;},()=>time);
    const meter=new EpisodeResponseMeter(sender,{right:hand()},'ep');
    time=1;
    sender.once(mode==='move-done'?{kind:'move',slot:'right',pose:{position:[0,0,1],quaternion:[0,0,0,1]}}:{kind:'activate',slot:'right'});
    const after={right:mode==='move-done'?hand(false,1):hand(true)};
    meter.pose({loopId:'ep',quantum:1,inputSeq:0,slots:{right:hand()},simulatedS:.025},2);
    meter.pose({loopId:'ep',quantum:2,inputSeq:seq,slots:{right:hand()},simulatedS:.05},4);
    meter.pose({loopId:'ep',quantum:3,inputSeq:seq,slots:after,simulatedS:.075},6);
    // The goal ended at revision 2; the first fenced frame that shows its effect draws revision 3.
    meter.goal({setSeq:seq,inputSeq:seq,status:mode==='activate-refused'?'refused':'done',revision:2});
    meter.frame(1,{episodeId:'ep',poseRevision:2,fieldRevision:0,at:5,slots:{right:hand()},removal:null});meter.fence(1,6);
    meter.frame(2,{episodeId:'ep',poseRevision:3,fieldRevision:0,at:7,slots:after,removal:null});meter.fence(2,9);
    const summary=meter.summary();
    assert.equal(summary.measured,expected,mode);
    if(expected)assert.equal(summary.responseMs.p50,8,mode);
  }
});

test('an exchange can first match the POSE after the between-tick action',()=>{
  const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=1;return true;},()=>3);
  const track=new EpisodePoseTrack();
  const before=track.take(poseFrame(1,0,[0,0,0]),1);
  const after=track.take(poseFrame(2,1,[0,0,0],.05,{instrument:'frazier_suction'}),4);
  const meter=new EpisodeResponseMeter(sender,before.slots,before.loopId);
  meter.hasInputEffects=true;
  sender.once({kind:'exchange',slot:'right',instrument:'frazier_suction'},2);
  meter.pose(before,1);meter.pose(after,4);
  meter.goal({setSeq:1,inputSeq:1,status:'accepted',revision:1});
  meter.effect({inputSeq:1,slot:'right',revision:2,status:'accepted',toolStateChanged:true});
  meter.frame(1,{episodeId:before.loopId,poseRevision:2,fieldRevision:0,at:5,slots:after.slots,removal:null});
  meter.fence(1,6);
  assert.deepEqual(meter.summary().matches.map(row=>[row.kind,row.ms,row.revision]),[['exchange',4,2]]);
});

test('episode POSE distinguishes per-hand contact and absent outcomes from state contact',()=>{
  const track=new EpisodePoseTrack();
  let pose=track.take(poseFrame(1,1,[0,0,0],.025,{flags:16|32,outcome:2,globalFlags:8}),0);
  assert.deepEqual([pose.slots.right.contact,pose.slots.right.contactLimited,pose.slots.right.outcomeClass],[true,true,'contact-limit']);
  pose=track.take(poseFrame(2,2,[0,0,0],.05,{globalFlags:8}),25);
  assert.deepEqual([pose.slots.right.contact,pose.slots.right.contactLimited,pose.slots.right.outcomeClass],[false,false,null]);
});

// A dense pial record (field 1, u32 width 4) in FULL form.
function pialRecord(revision,rows){
  const h=Buffer.alloc(32);h.writeUInt16LE(1,0);h[2]=0;h[3]=3;h.writeUInt32LE(4,4);h.writeUInt32LE(rows.length,8);h.writeUInt32LE(revision,12);
  h.writeUInt32LE(rows.length,20);
  const body=Buffer.alloc(16*rows.length);rows.forEach(([id,x,y,z],r)=>{body.writeUInt32LE(id,16*r);body.writeFloatLE(x,16*r+4);body.writeFloatLE(y,16*r+8);body.writeFloatLE(z,16*r+12);});
  return section(32,3,32+body.length,Buffer.concat([h,body]));
}
const packetOf=rows=>{const b=Buffer.alloc(16*rows.length);rows.forEach(([id,x,y,z],r)=>{b.writeUInt32LE(id,16*r);b.writeFloatLE(x,16*r+4);b.writeFloatLE(y,16*r+8);b.writeFloatLE(z,16*r+12);});
  return {schema:'resectionlab.source-pial-boundary.v1',positionsSha256:'p',trianglesSha256:'t',ownersSha256:'o',positionsByVertexLE:b.toString('base64')};};
const rowsOf=packet=>{const b=Buffer.from(packet.positionsByVertexLE,'base64'),out=[];for(let o=0;o<b.length;o+=16)out.push([b.readUInt32LE(o),b.readFloatLE(o+4),b.readFloatLE(o+8),b.readFloatLE(o+12)]);return out;};

test('controls map to goals: held input, panel actions, refusals shown by outcome class', () => {
  const pose={position:[1,2,3],quaternion:[0,0,0,1]};
  assert.deepEqual(goalOfIntent({kind:'steer',slot:'right',target:pose,apply:true,parameters:{amplitude:.5}}),
    {kind:'move',slot:'right',pose,apply:true,parameters:{amplitude:.5}});
  assert.deepEqual(goalOfIntent({kind:'steer',slot:'left',target:null,apply:true,parameters:{}}),{kind:'apply',slot:'left',parameters:{}});
  assert.deepEqual(goalOfIntent({kind:'steer',slot:'right',target:null,holdPosition:true,apply:true,stroke:'feed',speedMmPerSecond:5,parameters:{amplitude:.5}}),
    {kind:'move',slot:'right',stroke:'feed',apply:true,speedMmPerSecond:5,parameters:{amplitude:.5}},'the engine chooses where a stroke ends');
  assert.equal(goalOfIntent({kind:'steer',slot:'left',target:null,apply:false,parameters:{}}),null);      // still: no goal
  assert.equal(goalOfIntent({kind:'grip',slot:'left',target:null,parameters:{aspiration:.5}}),null);
  assert.deepEqual(goalOfIntent({kind:'grip',slot:'left',target:pose,parameters:{aspiration:.5}}),
    {kind:'move',slot:'left',pose,apply:false,parameters:{aspiration:.5}});
  assert.equal(goalOfIntent({kind:'steer',slot:'third',target:pose}),undefined);
  assert.deepEqual(goalOfAction({slot:'left',operation:'exchange',instrument:'bipolar',duration:.025}),{kind:'exchange',slot:'left',instrument:'bipolar'});
  assert.deepEqual(goalOfAction({slot:'left',operation:'place',path:[pose],duration:.025}),{kind:'place',slot:'left',pose,parameters:{}});
  assert.deepEqual(goalOfAction({slot:'right',operation:'apply',duration:2}),{kind:'apply',slot:'right',parameters:{},seconds:2});
  for(const action of [{operation:'apply',path:[pose]}, {operation:'apply',pose}, {operation:'hold',path:[pose]},
    {operation:'place',path:[pose,pose],duration:.025}, {operation:'place',pose,duration:1}, {operation:'move',pose},
    {operation:'activate'}, {operation:'withdraw'}, {operation:'apply',duration:.04}]){
    assert.equal(goalOfAction({slot:'right',duration:2,...action}),undefined,JSON.stringify(action));
  }
  assert.equal(goalOfAction({slot:'right',operation:'inspect',duration:1}),undefined);                  // ends the episode instead
  assert.equal(episodeOutcomeText({goal:'hold',status:'done',outcomeClass:'refused-other'}),'No purchase. Refused.');
  assert.equal(episodeOutcomeText({goal:'hold',status:'done',outcomeClass:'accepted'}),'Accepted.');
  assert.equal(episodeOutcomeText({goal:'move',status:'partial',outcomeClass:'contact-stop'}),'Stopped at contact.');
  assert.equal(episodeOutcomeText({goal:'move',status:'replaced',outcomeClass:null}),null);
  assert.match(episodeOutcomeText({goal:'deactivate',status:'replaced',outcomeClass:null}),/replaced/i);
});

test('the episode view: stream pial rows over the start packet, ascending; hands from the newest pose', () => {
  const consumer=new EpisodeFieldConsumer();
  consumer.take(decodeEpisodeField(fieldFrame(4,0,[pialRecord(4,[[9,1,1,1],[2,5,5,5]]),removedRecord(4,{full:[7]})])));
  const start=packetOf([[2,0,0,0],[5,3,3,3]]);
  const fields=episodeViewFields(consumer.buffers,[1,2],start);
  assert.deepEqual(rowsOf(fields.sourcePialBoundaryV1),[[2,5,5,5],[5,3,3,3],[9,1,1,1]]);
  assert.deepEqual(fields.removed,[7]);
  const track=new EpisodePoseTrack();track.take(poseFrame(4,3,[0,0,7]),0);
  const base={stateId:'s0',removed:[],materialBoundaryV1:{},slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:false,parameters:{a:1}}}};
  const view=episodeView(base,fields,track.newest,'ep',4);
  assert.deepEqual([view.stateId,view.slots.right.position,view.slots.right.parameters,view.removed],['episode:ep:4',[0,0,7],{a:1},[7]]);
  assert.ok(view.episodeDisplay.stale.includes('materialBoundaryV1'));
});

test('the ordered JSON lane applies per-field patches and removes absent start-view fields',()=>{
  const viewFields=new EpisodeViewFields();
  const initial={pressure:4,rows:[{v:1},{v:2}]};
  assert.equal(viewFields.take({name:'vesselBleedingV1',revision:4,value:initial}),true);
  assert.equal(viewFields.take({name:'thermal',revision:3,value:{34:38}}),true);
  assert.equal(viewFields.take({name:'vesselBleedingV1',revision:5,patch:[[['rows',0,'v'],3],[['pressure']]]}),true);
  assert.deepEqual(viewFields.fields.vesselBleedingV1,{rows:[{v:3},{v:2}]});
  assert.equal(initial.rows[0].v,1);
  assert.equal(initial.rows[1],viewFields.fields.vesselBleedingV1.rows[1]);
  assert.equal(viewFields.take({name:'vesselBleedingV1',revision:4,absent:true}),false);
  assert.equal(viewFields.take({name:'vesselBleedingV1',revision:6,absent:true}),true);
  const displayed=episodeView({slots:{},stateId:'s0',vesselBleedingV1:initial},viewFields.fields,null,'ep',1);
  assert.equal(displayed.vesselBleedingV1,undefined);
  assert.equal(displayed.episodeDisplay.stale.includes('vesselBleedingV1'),false);
  assert.throws(()=>viewFields.take({name:'cuts',revision:7,patch:[]}),/patch base/);
});

test('the exposure bodies of the stream replace the start view\'s and a patch leaves the untouched bodies the same objects',()=>{
  const body=(status,cut)=>({status,cutCount:cut,edgeCount:4,seamEdges:Array.from({length:cut},(_,i)=>[i,i+1]),heldBy:null,centersMm:[[0,0,0],[1,0,0]]});
  const start={bodies:{scalp:body('attached',0),dura:body('attached',0)}};
  const viewFields=new EpisodeViewFields();
  const base={slots:{},stateId:'s0',operativeExposureV1:start};
  const first=episodeView(base,viewFields.fields,null,'ep',1);
  assert.equal(first.operativeExposureV1,start);
  assert.ok(first.episodeDisplay.stale.includes('operativeExposureV1'));
  assert.equal(viewFields.take({name:'operativeExposureV1',revision:2,value:start}),true);
  const before=viewFields.fields.operativeExposureV1;
  assert.equal(viewFields.take({name:'operativeExposureV1',revision:3,patch:[[['bodies','scalp'],body('incised',2)],[['bodies','dura','heldBy'],'left']]}),true);
  const after=episodeView(base,viewFields.fields,null,'ep',3,undefined,viewFields.revisions);
  assert.equal(after.episodeDisplay.stale.includes('operativeExposureV1'),false);
  assert.deepEqual([after.operativeExposureV1.bodies.scalp.status,after.operativeExposureV1.bodies.scalp.cutCount,after.operativeExposureV1.bodies.dura.heldBy],['incised',2,'left']);
  assert.notEqual(after.operativeExposureV1,before);
  assert.equal(before.bodies.scalp.status,'attached');
  assert.equal(after.operativeExposureV1.bodies.dura.centersMm,before.bodies.dura.centersMm);
  assert.equal(after.episodeDisplay.fieldRevisions.operativeExposureV1,3);
});

test('started catalogue separates the initial overrides from the defaults on exchange',()=>{
  const tool=id=>({name:id,id,radiusMm:1,parameterLimits:{power:[0,10]},defaultParameters:{power:1}});
  const instruments=episodeInstruments({instruments:{cusa:tool('cusa'),bipolar:tool('bipolar')},
    slots:{right:{instrument:'cusa',parameters:{power:5}}}},[]);
  const base={stateId:'s0',slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],parameters:{radiusMm:2}}}};
  const track=new EpisodePoseTrack(),pose=track.take(poseFrame(1,1,[0,0,0]),0);
  assert.equal(episodeView(base,{},pose,'ep',0,instruments).slots.right.parameters.power,5);
  const exchanged={...pose,slots:{right:{...pose.slots.right,instrument:'bipolar'}}};
  const view=episodeView(base,{},exchanged,'ep',0,instruments);
  assert.deepEqual(view.slots.right.parameters,{power:1});
  assert.deepEqual(view.catalog.find(t=>t.id==='bipolar').parameters.power,{min:0,max:10,default:1});
});

test('the keyed wall record uses the declared layout and preserves its own revision',()=>{
  const meta={wordBits:32,pialDistanceQuantumMm:.01,subSamplesPerAxis:2,materialBoundary:'pia-clipped-v3',
    schema:'resectionlab.material-boundary-view.v3',declaration:{materialBoundary:'pia-clipped-v3'},wallLayout:'label-wall-v1',wallRowWords:7};
  const h=Buffer.alloc(32),keys=Buffer.alloc(8),payload=Buffer.alloc(28);
  h.writeUInt16LE(6,0);h[3]=3;h.writeUInt32LE(7,4);h.writeUInt32LE(1,8);
  h.writeUInt32LE(3,12);h.writeUInt32LE(1,20);
  keys.writeInt32LE(22,0);
  const f=Buffer.from([0,127,128,255,10,11,12,13]),carrier=Buffer.from([255,254,4,5,6,7,8,63]);
  payload.writeUInt32LE(13|65536|262144,0);
  f.copy(payload,4);payload.fill(127,12,20);carrier.copy(payload,20);
  const row=Buffer.concat([h,keys,payload]),encoded=fieldFrame(9,0,[section(32,1,row.length,row)]);
  assert.throws(()=>decodeEpisodeField(encoded,6),/record header/);
  const consumer=new EpisodeFieldConsumer();
  consumer.take(decodeEpisodeField(encoded,7));
  const held=consumer.buffers.get(6),wall=new EpisodeMaterialWall(episodeWall(meta));
  assert.equal(held.revision,3);
  assert.deepEqual(wall.view(held,'episode-wall:3').rows,[[22,13,true,f.toString('base64'),null,carrier.toString('base64')]]);
  assert.equal(wall.view(held,'canonical').bandDigest,'canonical');
  h[2]=2;h.writeUInt32LE(10,12);h.writeUInt32LE(3,16);h.writeUInt32LE(1,24);
  keys.writeInt32LE(23,0);
  const deleted=Buffer.alloc(8);deleted.writeInt32LE(22,0);
  const delta=Buffer.concat([h,keys,payload,deleted]);
  consumer.take(decodeEpisodeField(fieldFrame(12,9,[section(32,1,delta.length,delta)]),7));
  assert.deepEqual(wall.view(consumer.buffers.get(6),'episode-wall:10').rows,
    [[23,13,true,f.toString('base64'),null,carrier.toString('base64')]]);
  const old=new EpisodeMaterialWall(episodeWall({...meta,schema:'resectionlab.material-boundary-view.v1',
    materialBoundary:'pia-clipped-v1',declaration:{materialBoundary:'pia-clipped-v1'},wallLayout:'material-mask-v1',wallRowWords:6}));
  assert.deepEqual(old.view({field:6,width:6,rows:1,keys:Int32Array.of(9),
    data:Uint32Array.of(7|65536|131072|262144,0,0,0,0,0)},'legacy').rows,[[9,7,null,null]]);
});

test('mailbox replies number only their own commands, even when replies arrive out of order', () => {
  const sender=new EpisodeGoalSender(()=>true,()=>0);
  const a=sender.ack(1),b=sender.ack(2),c=sender.send({command:'saveEpisode',path:'/x'});
  sender.numbered(c,6);
  sender.refused(b);
  assert.deepEqual([a.seq,b.seq,c.seq],[null,null,6]);
  sender.numbered(a,5);
  assert.deepEqual([a.seq,c.seq,sender.ack(3).seq],[5,6,null]);
});

test('a run: goals and acknowledgements to the mailbox, views from applied fields, goal ends, stop', async () => {
  const posted=[],listeners={event:null,stream:null};let finish;
  const api={
    surgicalEpisode:args=>{posted.push(['start',args]);return new Promise(r=>{finish=r;});},
    episodeInput:async args=>{posted.push([args.command,args]);if(args.command==='stopEpisode')queueMicrotask(()=>finish({status:'stopped',reason:args.reason,stateId:'s1'}));return {episodeId:args.episodeId,accepted:true,inputSeq:posted.length-1};},
    onEvent:cb=>{listeners.event=cb;return()=>{listeners.event=null;};},
    onStream:cb=>{listeners.stream=cb;return()=>{listeners.stream=null;};}};
  const views=[],goals=[];
  const base={stateId:'s0',removed:[],slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1]}}};
  const run=new EpisodeRun({api,base,id:'episode-t',onView:v=>views.push(v),onPose:()=>{},onGoal:e=>goals.push(e)});
  const done=run.run('case','s0','branch');
  assert.equal(posted[0][1].stateStream,true);
  listeners.event({id:'episode-t',event:'live',live:{kind:'started'}});
  const [command]=run.goals({right:{kind:'move',slot:'right',pose:{position:[0,0,1],quaternion:[0,0,0,1]}}});
  listeners.stream(poseFrame(1,1,[0,0,.5]));
  listeners.stream(fieldFrame(1,0,[removedRecord(1,{full:[3]})],{inputSeq:1}));
  listeners.stream(fieldFrame(2,0,[removedRecord(2,{full:[3,4]})],{inputSeq:1}));  // both waiting: only 2 applied
  await new Promise(r=>setTimeout(r,0));
  assert.deepEqual(views.at(-1).removed,[3,4]);
  assert.deepEqual(views.at(-1).slots.right.position,[0,0,.5]);
  assert.deepEqual(run.log.fields.map(f=>[f.revision,f.skipped]),[[1,1],[2,0]]);
  assert.deepEqual(posted.filter(p=>p[0]==='episodeAck').map(p=>p[1].revision),[2]);
  listeners.event({id:'episode-t',event:'live',live:{kind:'goal',revision:2,slot:'right',goal:'hold',status:'done',outcomeClass:'refused-other',setSeq:1,inputSeq:1}});
  assert.equal(command.seq,1);
  assert.equal(episodeOutcomeText(goals[0]),'No purchase. Refused.');
  assert.equal(goals[0].setSeq,command.seq);
  run.stop('Leave.');
  const summary=await done;
  assert.equal(summary.stateId,'s1');
  assert.equal(run.finished,true);
  assert.equal(listeners.stream,null);
  assert.deepEqual(posted.map(p=>p[0]),['start','setGoal','episodeAck','stopEpisode']);
});

function episodeFixture(baseExtra={}){
  const posted=[],outcomes=[],views=[],consumed=[],immediate=[];
  let event,stream,finish;
  const base={stateId:'s0',removed:[],slots:{right:{instrument:'cusa',active:true,inserted:true,position:[0,0,0],quaternion:[0,0,0,1]}},...baseExtra};
  const api={surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),
    episodeInput:async args=>{posted.push(args);return {episodeId:args.episodeId,accepted:true,inputSeq:posted.length};},
    episodeFieldConsumed:async args=>{consumed.push(args.revision);return true;},
    onEvent:cb=>{event=cb;return()=>{};},onStream:cb=>{stream=cb;return()=>{};}};
  const run=new EpisodeRun({api,base,id:'episode-t',onView:(view,_,motion)=>{views.push(view);immediate.push(motion);},onPose:()=>{},onGoal:e=>outcomes.push(e)});
  const done=run.run('case','s0','branch');
  return {run,posted,outcomes,views,consumed,immediate,field:frame=>stream(frame),
    event:live=>event({id:'episode-t',event:'live',live}),
    pose:(revision,seq,flags=2,instrument='cusa',position=[0,0,0])=>stream(poseFrame(revision,seq,position,revision/40,{flags,instrument})),
    goal:(revision,setSeq,goal,status='done',outcomeClass='accepted')=>event({id:'episode-t',event:'live',live:
      {kind:'goal',revision,slot:'right',goal,status,outcomeClass,setSeq,inputSeq:setSeq}}),
    stop:()=>{finish({status:'stopped',stateId:'s1'});return done;}};
}

test('only native goals send the ordinary press and release times across the app queue',async()=>{
  for(const engine of ['native','python']){
    const f=episodeFixture();
    try{
      f.event({kind:'started',engine});
      const at=performance.now()-35;
      f.run.goals({right:{slot:'right',kind:'steer',velocityMmPerSecond:[0,5,0]}},at);
      f.run.goals({right:null},at+25);
      assert.deepEqual(f.posted.map(p=>p.command),['setGoal','cancelGoal']);
      assert.deepEqual(f.posted.map(p=>p.inputEpochMs),engine==='native'?
        [performance.timeOrigin+at,performance.timeOrigin+(at+25)]:[undefined,undefined]);
    }finally{await f.stop();}
  }
});

test('native FIELD waits for its own settled display and a resend supersedes the pending acknowledgement',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started',engine:'native'});
    const acks=()=>f.posted.filter(p=>p.command==='episodeAck').map(p=>p.revision);
    const send=async revision=>{
      f.field(fieldFrame(revision,0,[removedRecord(revision,{full:[revision]})]));
      await new Promise(r=>setTimeout(r,0));
      return f.views.at(-1);
    };
    const first=await send(1);
    assert(f.run.awaitingDisplay(first));
    const latest=await send(21);
    f.run.displayReady(first);
    f.run.displayReady({...latest,episodeDisplay:{...latest.episodeDisplay,episodeId:'other'}});
    assert.deepEqual(acks(),[]);
    f.run.displayReady(latest);
    f.run.displayReady(latest);
    assert.deepEqual(acks(),[21]);
    assert.equal(f.run.awaitingDisplay(latest),false);
  }finally{await f.stop();}
});

test('native signed FIELD can advance the base before display without displacing the admitted view',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started',engine:'native',materialBoundary:{wordBits:32,pialDistanceQuantumMm:.001,
      subSamplesPerAxis:4,nativeCutFront:1,materialBoundary:'pia-clipped-v2',
      declaration:{materialBoundary:'pia-clipped-v2'},wallLayout:'material-mask-v1',wallRowWords:35}});
    const acks=()=>f.posted.filter(p=>p.command==='episodeAck').map(p=>p.revision);
    const receive=async revision=>{
      f.field(fieldFrame(revision,0,[removedRecord(revision,{full:[revision]})]));
      await new Promise(r=>setTimeout(r,0));
      return f.views.at(-1);
    };
    await new Promise(r=>setTimeout(r,0));
    assert.equal(f.views.length,0);
    const first=await receive(1);
    assert.deepEqual(acks(),[1]);
    f.run.admitDisplay(first);
    await receive(2);
    const latest=await receive(3);
    assert(f.run.awaitingDisplay(first));
    assert(!f.run.awaitingDisplay(latest));
    f.run.displayReady(first);
    f.run.admitDisplay(latest);
    f.run.displayReady(first);
    assert(f.run.awaitingDisplay(latest));
    f.run.displayReady(latest);
    assert.deepEqual(acks(),[1,2,3]);
    f.field(fieldFrame(4,3,[]));
    await new Promise(r=>setTimeout(r,0));
    const motion=f.views.at(-1);
    f.run.admitDisplay(motion);
    f.run.displayReady(latest);
    assert.deepEqual(acks(),[1,2,3]);
    f.run.displayReady(motion);
    assert.deepEqual(acks(),[1,2,3,4]);
  }finally{await f.stop();}
});

test('first applied sample materializes empty sparse fields against a wet, displaced checkpoint',async()=>{
  for(const movedPublished of [false,true]){
    const f=episodeFixture({fluid:{3:1},deformation:{5:[1,2,3]},moved:[[1,2]]});
    try{
      f.event({kind:'started',movedPublished});
      f.field(fieldFrame(2,0,[]));
      await new Promise(r=>setTimeout(r,0));
      const view=f.views.at(-1);
      assert.deepEqual(view.fluid,{});
      assert.deepEqual(view.deformation,{});
      assert.deepEqual(view.moved,movedPublished?[]:[[1,2]]);
      assert.equal(view.episodeDisplay.fieldRevisions.fluid,2);
      assert.equal(view.episodeDisplay.fieldRevisions.moved,movedPublished?2:0);
    }finally{await f.stop();}
  }
});

test('an exchange awaits a matching slot descriptor with no rollback of POSE or original overrides',async()=>{
  const f=episodeFixture({slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],parameters:{radiusMm:17}}}});
  try{
    f.event({kind:'started'});
    f.pose(3,0,2,'frazier_suction',[1,0,0]);
    await new Promise(r=>setTimeout(r,0));
    assert.deepEqual(f.posted.map(p=>p.fields),[['slots']]);
    assert.deepEqual(f.views.at(-1).episodeDisplay.slotGeometryPending,['right']);
    f.pose(4,1,2,'cusa',[2,0,0]);
    f.event({kind:'view',inputSeq:1,revision:3,view:{stateId:'episode:episode-t:3',slots:{right:{instrument:'frazier_suction'}}}});
    await new Promise(r=>setTimeout(r,0));
    assert.deepEqual(f.views.at(-1).episodeDisplay.slotGeometryPending,['right']);
    assert.equal(f.views.at(-1).slots.right.parameters.radiusMm,undefined);
    assert.deepEqual(f.posted.map(p=>p.fields),[['slots'],['slots']]);
    f.pose(5,2,2,'cusa',[3,0,0]);
    f.event({kind:'view',inputSeq:2,revision:4,view:{stateId:'episode:episode-t:4',slots:{right:{instrument:'cusa',
      position:[2,0,0],quaternion:[0,0,0,1],parameters:{radiusMm:1},contactGeometry:[{radiusMm:1}]}}}});
    await new Promise(setImmediate);
    assert.deepEqual(f.run.pendingSlotGeometry,[]);
    await new Promise(r=>setTimeout(r,0));
    const view=f.views.at(-1);
    assert.deepEqual(view.episodeDisplay.slotGeometryPending,[]);
    assert.equal(view.episodeDisplay.slotGeometryRevisions.right,4);
    assert.deepEqual(view.slots.right.position,[3,0,0]);
    assert.equal(view.slots.right.contactGeometry[0].radiusMm,1);
  }finally{await f.stop();}
});

test('deactivate cannot be overwritten by motion or cancellation while its tick is pending',async()=>{
  const f=episodeFixture(),move=x=>({kind:'move',slot:'right',pose:{position:[x,0,0],quaternion:[0,0,0,1]}});
  try{
    f.run.once({kind:'deactivate',slot:'right'});
    f.run.goals({right:move(1)});
    f.run.goals({right:null});
    f.run.once(move(2));
    f.run.once(move(3));
    assert.deepEqual(f.posted.map(x=>x.goal?.kind),['deactivate']);
    f.goal(7,1,'deactivate');
    await new Promise(setImmediate);
    assert.equal(f.posted.length,1,'wait for the confirming pose after the matching event');
    f.pose(7,1);
    assert.deepEqual(f.posted.map(x=>x.goal?.kind),['deactivate','move']);
    assert.equal(f.posted[1].goal.pose.position[0],3);
  }finally{await f.stop();}
});

test('a replaced release is visible and discards the queued motion',async()=>{
  const f=episodeFixture();
  try{
    f.run.once({kind:'release',slot:'right'});
    f.run.once({kind:'move',slot:'right'});
    f.goal(7,1,'release','replaced',null);
    f.pose(7,2);
    await new Promise(setImmediate);
    assert.deepEqual(f.posted.map(x=>x.goal?.kind),['release']);
    assert.match(episodeOutcomeText(f.outcomes.at(-1)),/replaced/i);
  }finally{await f.stop();}
});

test('an unchanged last drag target attaches to its sent entry and can be steered again',async()=>{
  const f=episodeFixture(),goal={kind:'move',slot:'right',pose:{position:[1,0,0],quaternion:[0,0,0,1]}};
  try{
    const [first]=f.run.goals({right:goal});
    f.goal(3,1,'move');
    await new Promise(setImmediate);
    let ended;
    f.run.finishGoal('right',goal,e=>{ended=e;});
    assert.equal(ended.setSeq,first.seq);
    assert.equal(f.posted.length,1);
    assert.equal(f.run.goals({right:goal}).length,1,'finishing retires the held entry');
  }finally{await f.stop();}
});

test('a requested view can arrive before its acknowledgement and leaves the stream base alone',async()=>{
  let onEvent,finish,receipt;
  const posted=[];
  const api={
    surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),
    episodeInput:args=>{
      posted.push(args);
      if(args.command==='requestView')return new Promise(resolve=>{receipt=resolve;});
      return Promise.resolve({episodeId:'e',accepted:true,inputSeq:3});
    },
    onEvent:callback=>{onEvent=callback;return()=>{};},
    onStream:()=>()=>{},
  };
  const run=new EpisodeRun({api,base:{stateId:'s0',slots:{},removed:[]},id:'e',onView:()=>{},onPose:()=>{},onGoal:()=>{}});
  const running=run.run('c','s0','branch');
  onEvent({id:'e',event:'live',live:{kind:'started'}});
  const first=run.requestView(['metrics']);
  const second=run.requestView(['cuts']);
  assert.equal(await first,null);
  const view={stateId:'episode:e:20',cuts:[]};
  onEvent({id:'e',event:'live',live:{kind:'view',revision:20,inputSeq:2,view}});
  receipt({episodeId:'e',accepted:true,inputSeq:2});
  assert.deepEqual(await second,{revision:20,inputSeq:2,view});
  assert.deepEqual(posted.map(p=>p.command),['requestView','requestView']);
  assert.equal(run.consumer.revision,0);
  finish({status:'stopped',stateId:'s1'});
  await running;
});

// --- Sandbox: pause, resume and a detached run (docs/desktop-workflow.md, "Sandbox") ---------------------------------
test('pause and resume are mailbox commands; the run follows the engine events, never its own request',async()=>{
  const f=episodeFixture();
  try{
    const pausedBefore=f.run.paused;
    f.event({kind:'started'});
    const pause=f.run.pause(),resume=f.run.resume();
    assert.ok(pause&&resume);
    await new Promise(setImmediate);
    assert.deepEqual(f.posted.map(x=>x.command),['pauseEpisode','resumeEpisode']);
    assert.equal(f.posted[0].episodeId,'episode-t');
    assert.deepEqual(Object.keys(f.posted[0]).sort(),['command','episodeId'],'a pause carries no payload');
    assert.equal(pausedBefore,false);
    assert.equal(f.run.paused,false,'a request alone does not pause the display state');
    f.event({kind:'paused',revision:12,inputSeq:2,simSeconds:.3,deactivated:['right']});
    assert.equal(f.run.paused,true);
    f.event({kind:'resumed',revision:12,inputSeq:3});
    assert.equal(f.run.paused,false);
  }finally{await f.stop();}
});

test('the engine cancelled every goal on pause: the same goal asked again is sent again',async()=>{
  const f=episodeFixture(),move={kind:'move',slot:'right',pose:{position:[0,0,1],quaternion:[0,0,0,1]}};
  try{
    f.event({kind:'started'});
    f.run.goals({right:move});
    f.run.goals({right:move});
    await new Promise(setImmediate);
    assert.equal(f.posted.filter(x=>x.command==='setGoal').length,1,'an unchanged goal is sent once');
    f.event({kind:'paused',revision:3,inputSeq:2,simSeconds:.1,deactivated:[]});
    f.event({kind:'resumed',revision:3,inputSeq:3});
    f.run.goals({right:move});
    await new Promise(setImmediate);
    assert.equal(f.posted.filter(x=>x.command==='setGoal').length,2,'sent again after the pause');
  }finally{await f.stop();}
});

test('a paused or resumed event reaches the owner with the engine clock and the hands it released',async()=>{
  const seen=[];
  const posted=[];let event,finish;
  const api={surgicalEpisode:()=>new Promise(r=>{finish=r;}),episodeInput:async a=>{posted.push(a);return {episodeId:a.episodeId,accepted:true,inputSeq:posted.length};},
    onEvent:cb=>{event=cb;return()=>{};},onStream:()=>()=>{}};
  const run=new EpisodeRun({api,base:{stateId:'s0',removed:[],slots:{}},id:'episode-t',onView(){},onPose(){},onGoal(){},onControl:e=>seen.push(e)});
  const done=run.run('case','s0','branch');
  event({id:'episode-t',event:'live',live:{kind:'started'}});
  event({id:'episode-t',event:'live',live:{kind:'paused',revision:9,inputSeq:4,simSeconds:.225,deactivated:['right','bogus',7]}});
  event({id:'other',event:'live',live:{kind:'resumed',revision:9,inputSeq:5}});
  event({id:'episode-t',event:'live',live:{kind:'resumed',revision:9,inputSeq:5}});
  assert.deepEqual(seen,[{kind:'paused',revision:9,inputSeq:4,simulatedS:.225,deactivated:['right','bogus']},
    {kind:'resumed',revision:9,inputSeq:5,simulatedS:null,deactivated:[]}],'another episode\'s event is not ours');
  run.stop();finish({status:'stopped',stateId:'s1'});await done;
});

test('a powered stroke learns the end the engine chose and is done when its goal is; a refusal reaches the owner',async()=>{
  const answers=[],posted=[];let event,finish;
  const api={surgicalEpisode:()=>new Promise(r=>{finish=r;}),episodeInput:async a=>{posted.push(a);return {episodeId:a.episodeId,accepted:true,inputSeq:posted.length};},
    onEvent:cb=>{event=cb;return()=>{};},onStream:()=>()=>{}};
  const run=new EpisodeRun({api,base:{stateId:'s0',removed:[],slots:{}},id:'episode-t',onView(){},onPose(){},onGoal(){},onStroke:(slot,a)=>answers.push([slot,a.status])});
  const live=e=>event({id:'episode-t',event:'live',live:e}),goal={kind:'move',slot:'right',stroke:'touch',apply:true,parameters:{}};
  const done=run.run('case','s0','branch');
  live({kind:'started'});
  run.goals({right:goal});
  live({kind:'stroke',inputSeq:1,slot:'right',answer:{status:'stroke',end:[0,0,1],quaternion:[0,0,0,1]}});
  await new Promise(setImmediate);
  assert.deepEqual(run.log.sent[0].goal.pose,{position:[0,0,1],quaternion:[0,0,0,1]});
  assert.equal(run.goals({right:goal}).length,0,'the same press is not sent again');
  assert.equal(run.strokeDone('right'),false);
  live({kind:'goal',revision:4,slot:'right',goal:'move',status:'done',outcomeClass:'accepted',inputSeq:1,setSeq:1});
  assert.equal(run.strokeDone('right'),true);
  run.goals({right:{...goal,stroke:'feed'}});
  await new Promise(setImmediate);
  assert.equal(run.strokeDone('right'),false,'a deeper feed is a new stroke');
  live({kind:'stroke',inputSeq:2,slot:'right',answer:{status:'refused',reason:'a vessel is in the way'}});
  assert.deepEqual(answers,[['right','stroke'],['right','refused']]);
  run.stop();finish({status:'stopped',stateId:'s1'});await done;
});

test('after pause and stop the run refuses new commands: nothing is sent to a finished episode',async()=>{
  const f=episodeFixture();
  f.event({kind:'started'});
  await f.stop();
  assert.equal(f.run.pause(),null);
  assert.equal(f.run.resume(),null);
});

test('native Reset between delivery and scheduled flush releases the FIELD and abandons further display',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started',engine:'native'});
    f.field(fieldFrame(1,0,[removedRecord(1,{full:[3]})]));
    f.run.detach();
    f.run.stop('Reset');
    f.field(fieldFrame(2,0,[removedRecord(2,{full:[4]})]));
    await new Promise(r=>setTimeout(r,0));
    assert.deepEqual(f.consumed,[1,2]);
    assert.equal(f.posted.find(row=>row.command==='stopEpisode').discardDisplay,true);
    assert.equal(f.views.length,0);
  }finally{await f.stop();}
});

test('a detached run (a reset is installing another state) acknowledges FIELD frames and applies nothing',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started'});
    f.pose(1,0);
    f.field(fieldFrame(1,0,[removedRecord(1,{full:[3]})]));
    await new Promise(r=>setTimeout(r,0));
    const shown=f.views.length;
    assert.ok(shown>0);
    f.run.detach();
    f.field(fieldFrame(2,0,[removedRecord(2,{full:[3,4]})]));
    f.pose(2,0);
    await new Promise(r=>setTimeout(r,0));
    assert.equal(f.views.length,shown,'no view after the detach');
    assert.equal(f.run.discarded,true);
  }finally{await f.stop();}
});

test('a new episode id ignores every frame and event of the episode a reset replaced',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started'});
    f.pose(1,0);
    f.field(fieldFrame(1,0,[removedRecord(1,{full:[3]})]));
    await new Promise(r=>setTimeout(r,0));
    const poses=f.run.log.poses.length,views=f.views.length;
    // frames and events that carry the previous episode's id (a reset installed a new one)
    f.field({...poseFrame(2,0,[0,0,0]),loopId:'episode-old'});
    f.field({...fieldFrame(2,0,[removedRecord(2,{full:[9]})]),loopId:'episode-old'});
    await new Promise(r=>setTimeout(r,0));
    assert.equal(f.run.log.poses.length,poses);
    assert.equal(f.views.length,views);
    assert.deepEqual(f.views.at(-1).removed,[3]);
  }finally{await f.stop();}
});

test('D5: a pause discards the activation and motion queued behind a hand\'s safety transition, and keeps a queued deactivate',async()=>{
  const f=episodeFixture(),move={kind:'move',slot:'right',pose:{position:[0,0,1],quaternion:[0,0,0,1]}};
  try{
    f.run.once({kind:'release',slot:'right'});
    f.run.once({kind:'activate',slot:'right'});
    f.run.once({kind:'deactivate',slot:'right'});
    f.run.once(move);
    assert.ok(f.run.pause());
    f.goal(7,1,'release');await new Promise(setImmediate);f.pose(7,1,2,'cusa',[0,0,0]);
    await new Promise(setImmediate);
    const sent=f.posted.map(x=>x.goal?.kind??x.command);
    assert.ok(!sent.includes('activate'),'no activation after the engine paused: '+sent);
    assert.ok(!sent.includes('move'),'no motion either: '+sent);
    assert.deepEqual(sent.filter(k=>k!=='pauseEpisode'),['release','deactivate'],'the safer transitions still go');
  }finally{await f.stop();}
});

test('native uncut MASK delta stays sparse and a late reader can still recover all rows',async()=>{
  const {nativeBandEdits,materialBoundaryOf}=await import('../src/viewer/materialBoundarySurface.ts');
  const meta=episodeWall({wordBits:32,pialDistanceQuantumMm:.001,uncutDistanceQuantumMm:.004,subSamplesPerAxis:4,
    nativeCutFront:1,materialBoundary:'pia-clipped-v2',schema:'resectionlab.material-boundary-view.v2',
    declaration:{materialBoundary:'pia-clipped-v2'},wallLayout:'material-mask-v1',wallRowWords:35});
  const consumer=new EpisodeFieldConsumer(),wall=new EpisodeMaterialWall(meta);
  const take=(revision,base,keys,deleted,rows)=>{
    const data=new Uint32Array(35*keys.length);
    keys.forEach((key,i)=>{data[i*35]=7|65536|131072;data[i*35+19]=key;});
    consumer.take({revision,base,records:[{field:6,op:base?2:0,width:35,rows,base,revision,keys:Int32Array.from(keys),
      deleted:Int32Array.from(deleted),data}]});
    return wall.view(consumer.buffers.get(6),'wall-'+revision);
  };
  const a=take(1,0,[10,12],[],2),b=take(2,1,[13],[10],2);
  const d=nativeBandEdits.get(b);
  assert.equal(materialBoundaryOf({materialBoundaryV1:b}),b);
  assert.deepEqual(d.drop,[10]);assert.deepEqual(d.set.map(r=>r[0]),[13]);
  assert.equal(d.base,a.bandDigest);
  const c=take(3,2,[14],[],3);
  assert.deepEqual(c.rows.map(r=>r[0]),[12,13,14]);
  assert.deepEqual(b.rows.map(r=>r[0]),[12,13]);
  assert.equal(Buffer.from(b.rows[1][4],'base64')[0],13);
});

function nativeMeter(kind,params={}){
  const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=sender.sent.length+1;return true;},()=>1);
  const start={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:false,visible:false};
  const meter=new EpisodeResponseMeter(sender,{right:start},'ep');
  meter.hasInputEffects=true;
  meter.native=true;
  sender.once({kind,slot:'right',...params},0);
  const effect=details=>meter.effect({inputSeq:1,revision:1,slot:'right',status:'accepted',operation:kind,...details});
  const draw=(revision,seq,changes,shown={})=>{
    const slot={...start,...changes};
    meter.pose({loopId:'ep',quantum:revision,inputSeq:seq,slots:{right:slot},simulatedS:revision/40},revision*25);
    meter.frame(revision,{episodeId:'ep',at:revision*25+2,poseRevision:revision,fieldRevision:revision,slots:{right:{...slot,...shown}},removal:null});
    meter.fence(revision,revision*25+10);
  };
  return {sender,meter,effect,draw};
}

const trackedGoal=(seq,x)=>({pose:{position:[x,0,0],quaternion:[0,0,0,1]},
  parameters:{poseSampleRevision:2,poseSampleAxes:1,poseSampleSeq:seq,steeringRevision:2}});
const trackedHand=x=>({instrument:'cusa',position:[x,0,0],quaternion:[0,0,0,1],active:false,inserted:true,jawOpeningMm:0});

test('a drawn sample unloading measured contact gets no directed credit for moving away',()=>{
  // A reversal under load. The tip moved about 12 µm and ended 4 µm farther from its target.
  const before=[0,0,0],after=[-.004,.011,0],target=[1,0,0];
  const check=({prior={},current={},shown={},row={},goal={},skip=false,second=false,transport='acknowledged',
    from=before,to=after,want=target}={})=>{
    const request=trackedGoal(42,0);
    request.pose.position=want;
    const {sender,meter,effect,draw}=nativeMeter('move',{...request,...goal});
    sender.sent[0].transport=transport;
    draw(0,0,{...trackedHand(0),position:from,contact:true,contactLimited:true,stopForceN:1.908203125,...prior},{visible:true});
    const acceptedHand={...trackedHand(0),position:to};
    const accepted={acceptedHand,movedMm:Math.hypot(...from.map((v,i)=>v-to[i])),noRemovalReason:'BELOW_CUTTING_LOAD',...row};
    effect(accepted);
    if(second)effect({...accepted,revision:2});
    if(!skip)draw(1,1,{...acceptedHand,contact:true,stopForceN:1.7255859375,...current},{visible:true,...shown});
    return meter.summary();
  };
  const answer=check(),input=answer.commandEvidence[0];
  for(const evidence of [input.classificationEvidence,input.firstVisibleEvidence,input.fieldOrCardEvidence,input.responseEvidence]){
    assert.equal(evidence.classification,'no-effect-by-law');
    assert.match(evidence.reason,/^CONTACT_UNLOADING:/);
    assert.equal(evidence.sample.stopBeforeN,1.908203125);
    assert.equal(evidence.sample.stopAfterN,1.7255859375);
    assert.ok(evidence.sample.approachMm<-.0039);
  }
  assert.deepEqual([input.ms,input.firstVisibleMs,input.fieldOrCardMs,input.responseMs],[null,null,null,null]);
  assert.deepEqual(answer.engineResponse,[]);
  // A3's µm floor and A8's strictly directed movement remain distinct.
  const slight=check({from:[0,0,0],to:[.0008,.005,0],want:[1,0,0]}).commandEvidence[0];
  assert.equal(slight.classificationEvidence.classification,'no-effect-by-law');
  assert.equal(slight.responseEvidence.classification,'applied');
  const clear=check({from:[0,0,0],to:[.01,0,0],want:[1,0,0]}).commandEvidence[0];
  assert.equal(clear.classificationEvidence.classification,'applied');
  assert.equal(clear.responseEvidence.classification,'applied');
  for(const failure of [
    {prior:{stopForceN:undefined}}, {current:{stopForceN:0}}, {current:{stopForceN:undefined}}, {shown:{visible:false}},
    {shown:{position:before}}, {row:{acceptedHand:trackedHand(3)}}, {skip:true}, {second:true},
    {row:{removedCells:1}}, {row:{materialChanged:true}}, {row:{rotated:true}}, {row:{toolStateChanged:true}},
    {transport:'send-failed'},
  ])assert.equal(check(failure).commandEvidence[0].responseEvidence.classification,'unexplained',JSON.stringify(failure));
  // The stop held the tip before and after: what is missing is only the proof that its load fell.
  for(const held of [{prior:{contactLimited:false}},{current:{stopForceN:2.}},{goal:{parameters:{}}}])
    assert.match(check(held).commandEvidence[0].responseEvidence.reason,/^HELD_BY_STOP:/,JSON.stringify(held));
});

test('an accepted sample cancelled and superseded on the same tick requires proof of both and a later matching frame',()=>{
  // Free A and B: the pose stream skipped the outgoing sample and its immediate replacement.
  const check=({cancel={},outcome={},replacement={},shown={},noFrame=false,noReplacement=false,noCancel=false,
    noFinalEffect=false,old={},frameSeq=4,replacementStatus='replaced',immediate=false}={})=>{
    const {meter,sender,effect,draw}=nativeMeter('move',trackedGoal(88,.052));
    sender.frame({right:null},1);
    sender.once({kind:'move',slot:'right',...trackedGoal(90,0)},2);
    sender.once({kind:'move',slot:'right',...trackedGoal(91,-.078)},3);
    for(const command of sender.sent)command.transport='acknowledged';
    draw(0,0,trackedHand(0),{visible:true});
    effect({acceptedHand:trackedHand(.052),movedMm:.052,...old});
    meter.goal({setSeq:1,inputSeq:2,revision:2,status:'cancelled',...outcome});
    if(!noCancel)effect({inputSeq:2,setSeq:1,revision:2,status:'cancelled',noEffectReason:'CANCELLED_GOAL',...cancel});
    if(!noReplacement)effect({inputSeq:3,revision:2,acceptedHand:trackedHand(0),movedMm:.052,...replacement});
    meter.goal({setSeq:3,inputSeq:3,revision:3,status:replacementStatus});
    if(immediate)draw(2,3,trackedHand(0),{visible:true});
    if(!noFinalEffect)effect({inputSeq:4,revision:3,acceptedHand:trackedHand(-.078),movedMm:.078});
    if(!noFrame)draw(3,frameSeq,trackedHand(-.078),{visible:true,...shown});
    return meter.summary().commandEvidence[0];
  };
  const input=check();
  for(const evidence of [input.classificationEvidence,input.firstVisibleEvidence,input.fieldOrCardEvidence,input.responseEvidence]){
    assert.equal(evidence.classification,'superseded');
    assert.match(evidence.reason,/^SAMPLE_SUPERSEDED_AFTER_CANCEL:/);
    assert.deepEqual(evidence.sample,{revision:1,frameSerial:3,drawnRevision:3,cancelSeq:2,replacementSeq:3,drawnSeq:4});
  }
  assert.deepEqual([input.ms,input.firstVisibleMs,input.fieldOrCardMs,input.responseMs],[null,null,null,null]);
  assert.equal(check({immediate:true}).responseEvidence.classification,'superseded');
  for(const failure of [
    {noFrame:true},{noReplacement:true},{noCancel:true},{noFinalEffect:true},{frameSeq:3},
    {replacementStatus:'done'},
    {shown:{visible:false}},{shown:{position:[-.079,0,0]}},{cancel:{setSeq:7}},{cancel:{revision:1}},
    {outcome:{status:'done'}},{outcome:{inputSeq:4}},{replacement:{revision:3}},{replacement:{status:'refused'}},
    {replacement:{slot:'left'}},{old:{movedMm:0}},{old:{removedSubSamples:1}},
  ])assert.equal(check(failure).responseEvidence.classification,'unexplained',JSON.stringify(failure));
});

test('R2: a bipolar apply that moved only passively answers the engine-response meter with its drawn heat',()=>{
  const {meter,effect,draw}=nativeMeter('apply');
  const acceptedHand={instrument:'cusa',position:[0,0,.017],quaternion:[0,0,0,1],active:true,inserted:true};
  effect({electricalJ:.125,movedMm:.017,acceptedHand});
  draw(1,1,{position:[0,0,.017],active:true,inserted:true},{visible:true,inView:true});
  const result=meter.summary(),evidence=result.commandEvidence[0];
  assert.equal(evidence.responseEvidence.classification,'applied');
  assert.deepEqual(result.engineResponse.map(m=>[m.seq,m.via,m.revision]),[[1,'heat',1]]);
  // Without delivered energy the passive motion alone still answers nothing for an apply.
  const quiet=nativeMeter('apply');
  quiet.effect({electricalJ:0,movedMm:.017,acceptedHand});
  quiet.draw(1,1,{position:[0,0,.017],active:true,inserted:true},{visible:true,inView:true});
  assert.deepEqual(quiet.meter.summary().engineResponse,[]);
});

test('jaws that open or close at a standing tip are timed to the first frame that draws them so',()=>{
  const answer=({drawn=1.5,changed=true}={})=>{
    const pose={position:[0,0,0],quaternion:[0,0,0,1]},{meter,effect,draw}=nativeMeter('move',{pose,parameters:{jawOpeningMm:1.5}});
    const hand={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true};
    meter.startSlots.right={...hand,jawOpeningMm:2};
    effect({movedMm:0,acceptedHand:{...hand,jawOpeningMm:1.5},...(changed?{toolStateChanged:true}:{noEffectReason:'NO_POSE_CHANGE'})});
    draw(1,1,{inserted:true,jawOpeningMm:1.5},{visible:true,inView:true,jawOpeningMm:2});      // the pose is there, the drawn jaws are not yet
    draw(2,1,{inserted:true,jawOpeningMm:1.5},{visible:true,inView:true,jawOpeningMm:drawn});
    return meter.summary();
  };
  const seen=answer();
  assert.deepEqual(seen.commandEvidence.map(e=>e.classificationEvidence.classification),['applied']);
  assert.deepEqual(seen.firstVisible.map(m=>[m.seq,m.ms,m.frameSerial]),[[1,60,2]],'not the frame before, which has the pose and the old opening');
  assert.equal(answer({drawn:2}).commandEvidence[0].classificationEvidence.classification,'unexplained','jaws never drawn at the new opening are a display miss');
});

test('a move of a tool already at its target answers with that reason, and one that did approach stays a display miss',()=>{
  const outcome=(z,rest={},target=.001)=>{
    const {meter,effect,draw}=nativeMeter('move',{pose:{position:[0,0,target],quaternion:[0,0,0,1]}});
    const hand={instrument:'cusa',position:[0,0,z],quaternion:[0,0,0,1],active:false,inserted:true};
    effect({movedMm:Math.abs(z),acceptedHand:hand,noEffectReason:'TARGET_ALREADY_REACHED',...rest});
    draw(1,1,{position:[0,0,0],inserted:true},{visible:true,inView:true});
    return meter.summary().commandEvidence[0].classificationEvidence.classification;
  };
  assert.equal(outcome(-.0086),'no-effect-by-law','contact pushed it 0.009 mm back');
  assert.equal(outcome(1,{},2),'unexplained','it approached and no frame drew it');
  assert.equal(outcome(-.0086,{removedCells:1}),'unexplained','a cut is never explained away');
  assert.equal(outcome(-.0086,{noEffectReason:undefined}),'unexplained','the engine gave no reason');
});

test('a move that a stop holds off or that contact carries back says so, and one that no frame drew stays a display miss',()=>{
  const outcome=(before,to,{rest={},drawn=to}={})=>{
    const {sender,meter,effect,draw}=nativeMeter('move',{pose:{position:[0,0,-4],quaternion:[0,0,0,1]}});
    sender.sent[0].transport='acknowledged';
    const hand=position=>({instrument:'scalpel',position,quaternion:[0,0,0,1],active:false,inserted:true});
    meter.startSlots.right={...hand([0,0,0]),...before};
    effect({movedMm:Math.hypot(...to),acceptedHand:hand(to),noRemovalReason:'BLADE_FLAT_ACROSS_CUT',...rest});
    draw(1,1,{...hand(to),stopForceN:before.stopForceN},{visible:true,inView:true,position:drawn});
    return meter.summary().commandEvidence[0].classificationEvidence.reason.split(':')[0];
  };
  const onBone={stopForceN:8.6,reactionN:8.6},over={stopForceN:0,reactionN:39,contactLimited:true},limit={rest:{contactStop:'CONTACT_FORCE_LIMIT'}};
  assert.equal(outcome(onBone,[.03,0,.005]),'HELD_BY_STOP');
  assert.equal(outcome(over,[0,0,.33],limit),'CONTACT_RECOVERY');
  const open='fenced pose without the requested physical change';
  assert.equal(outcome({},[0,0,.33]),open,'nothing held it: still open');
  assert.equal(outcome(over,[0,0,.33]),open,'contact did not say it stopped the tool');
  assert.equal(outcome(onBone,[.03,0,.005],{rest:{removedCells:1}}),'removal without a settled wall fence','a cut is never explained away');
  assert.equal(outcome(onBone,[.03,0,.005],{drawn:[0,0,0]}),'installed hand differs from accepted POSE','it was never drawn where it went');
});

test('a cutting tool the tissue carried against the asked direction answers with the reason it removed nothing',()=>{
  const answer=reason=>{
    const {meter,effect,draw}=nativeMeter('steer',{apply:true,velocityMmPerSecond:[0,0,5]});
    const acceptedHand={instrument:'cusa',position:[0,0,-.1],quaternion:[0,0,0,1],active:false,inserted:true};
    effect({movedMm:.1,acceptedHand,...reason&&{noRemovalReason:reason}});
    draw(1,1,{position:[0,0,-.1],inserted:true},{visible:true,inView:true});
    return meter.summary().commandEvidence[0].responseEvidence;
  };
  assert.deepEqual(answer('NO_TISSUE_IN_CUTTING_REGION'),{classification:'no-effect-by-law',reason:'NO_TISSUE_IN_CUTTING_REGION'});
  assert.equal(answer(null).classification,'unexplained');  // without a stated reason it stays open
});

test('a cut is drawn with the completed content of its revision, also while a newer unit already waits',()=>{
  const {meter,effect}=nativeMeter('steer');
  effect({removedSubSamples:4,movedMm:.1});
  const finish=(serial,content,settled,wall)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*25-5,poseRevision:1,fieldRevision:settled,contentRevision:content,wallRevision:wall,geometryStale:true,slots:{},removal:null});
    meter.fence(serial,serial*25);
  };
  finish(1,null,null,1);      // stale, and no evidence of what was drawn
  finish(2,0,null,1);         // complete, but an older revision
  finish(3,1,null,0);         // its content without its wall
  assert.equal(meter.summary().measured,0);
  finish(4,1,null,1);
  finish(5,1,1,1);            // settled later: not the first completed frame that drew it
  const [match]=meter.summary().matches;
  assert.deepEqual([match.effect,match.ms,match.timing.fieldRevision],['removal',100,1]);
});

test('a steer whose tool never reaches the picture is outside the view, one drawn in part is not',()=>{
  const classOf=inView=>{
    const {meter,effect,draw}=nativeMeter('steer');
    effect({movedMm:.125});
    const accepted={position:[0,0,.125],inserted:true};
    draw(1,1,accepted,{visible:false,hidden:'tip off screen',inView:false});
    draw(2,1,accepted,{visible:false,hidden:'tip off screen',inView});
    return meter.summary().commandEvidence[0].firstVisibleEvidence.classification;
  };
  assert.equal(classOf(false),'outside-view');
  assert.equal(classOf(true),'applied');
  assert.equal(classOf(undefined),'unexplained','no evidence about the mesh is not evidence of absence');
});

test('R2: a steer of a parked tool that the surgeon view does not draw is outside the view, an inserted one stays a display miss',()=>{
  const classOf=meter=>meter.summary().commandEvidence[0].classificationEvidence.classification;
  for(const inserted of [false,true]){
    const {meter,effect,draw}=nativeMeter('steer');
    const acceptedHand={instrument:'cusa',position:[0,0,.125],quaternion:[0,0,0,1],active:false,inserted};
    effect({acceptedHand,movedMm:.125});
    draw(1,1,{position:[0,0,.125],inserted},{visible:false,hidden:'hidden mesh'});
    assert.equal(meter.summary().measured,0);
    assert.equal(classOf(meter),inserted?'unexplained':'outside-view',inserted?'inserted':'parked');
  }
});

test('native placement and activation require the changed state in a visible, completed frame',()=>{
  for(const kind of ['place','activate']){
    const {meter,effect,draw}=nativeMeter(kind);
    effect({movedMm:kind==='place'?1:0});
    draw(1,1,{inserted:true,active:true,position:[0,0,1]});
    assert.equal(meter.summary().measured,0,'parked mesh cannot prove a visible effect');
    draw(2,1,{inserted:true,active:true,position:[0,0,1],visible:true});
    assert.equal(meter.summary().responseMs.p50,60);
  }
});

test('a placement or exchange the viewer says lies outside the frame is counted as outside the view, never as a measured response',()=>{
  const classOf=meter=>meter.summary().commandEvidence[0].classificationEvidence.classification;
  const offScreen={visible:false,hidden:'tip off screen'};
  for(const [kind,params,changes] of [['place',{},{inserted:true,position:[0,0,1]}],['exchange',{instrument:'frazier_suction'},{instrument:'frazier_suction'}]]){
    const {meter,effect,draw}=nativeMeter(kind,params);
    effect(kind==='place'?{movedMm:1}:{toolStateChanged:true});
    if(kind==='exchange')meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
    draw(1,1,changes,offScreen);
    assert.equal(meter.summary().measured,0,'no response is measured from a drawing nobody can see');
    assert.equal(classOf(meter),'outside-view',kind);
    // a mesh the viewer failed to draw, or a hand with no stated reason, stays a display miss
    const missing=nativeMeter(kind,params);
    missing.effect(kind==='place'?{movedMm:1}:{toolStateChanged:true});
    if(kind==='exchange')missing.meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
    missing.draw(1,1,changes,{visible:false,hidden:'hidden mesh'});
    assert.equal(classOf(missing.meter),'unexplained',kind+' hidden mesh');
    const plain=nativeMeter(kind,params);
    plain.effect(kind==='place'?{movedMm:1}:{toolStateChanged:true});
    if(kind==='exchange')plain.meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
    plain.draw(1,1,changes);
    assert.equal(classOf(plain.meter),'unexplained',kind+' parked mesh');
    // and a later visible frame measures it as an ordinary applied input
    draw(2,1,changes,{visible:true});
    assert.equal(classOf(meter),'applied',kind+' when drawn');
  }
  // a move outside the frame is not a placement: it stays unexplained
  const move=nativeMeter('move',{pose:{position:[0,0,1],quaternion:[0,0,0,1]}});
  move.effect({movedMm:1});
  move.draw(1,1,{inserted:true,position:[0,0,1]},offScreen);
  assert.equal(classOf(move.meter),'unexplained');
});

test('A4 first visible response: a move drawn with its shaft in view counts beside the tip-in-view match; a tool out of view does not',()=>{
  const goal={pose:{position:[0,0,1],quaternion:[0,0,0,1]}};
  const shaft=nativeMeter('move',goal);
  shaft.effect({movedMm:1});
  shaft.draw(1,1,{inserted:true,position:[0,0,.5]},{visible:false,hidden:'tip off screen',inView:true});
  let result=shaft.meter.summary(),row=result.commandEvidence[0];
  assert.equal(row.ms,null,'A3 tip-in-view quantity is unchanged');
  assert.equal(row.firstVisibleMs,35);
  assert.equal(row.firstVisibleEvidence.classification,'applied');
  assert.equal(row.classificationEvidence.classification,'unexplained');
  shaft.draw(2,1,{inserted:true,position:[0,0,1]},{visible:true});
  result=shaft.meter.summary();row=result.commandEvidence[0];
  assert.equal(row.ms,60);
  assert.equal(row.firstVisibleMs,35,'the earlier visible frame stays the first');
  const away=nativeMeter('move',goal);
  away.effect({movedMm:1});
  away.draw(1,1,{inserted:true,position:[0,0,.5]},{visible:false,hidden:'tip off screen',inView:false});
  assert.equal(away.meter.summary().commandEvidence[0].firstVisibleMs,null,'nothing of the tool is drawn in view');
});

test('letting go ends steering while the pointer is still down, until exchange or refusal',()=>{
  const sender=new EpisodeGoalSender(()=>true,()=>1);
  const move={kind:'steer',slot:'right',velocityMmPerSecond:[0,0,4]};
  sender.frame({right:move});
  const release=sender.once({slot:'right',kind:'letGo'});
  assert.deepEqual(sender.frame({right:move}),[]);
  assert.deepEqual(sender.frame({right:null}),[]);
  assert.equal(sender.frame({left:{...move,slot:'left'}}).length,1);
  sender.refused(release);
  assert.equal(sender.frame({right:move}).length,1);
  sender.once({slot:'right',kind:'letGo'});
  sender.once({slot:'right',kind:'exchange',instrument:'cusa'});
  assert.equal(sender.frame({right:move}).length,1);
});

test('Let go counts only the accepted empty hand stamped on this input',()=>{
  for(const changed of [true,false]){
    const {meter,effect,draw}=nativeMeter('letGo');
    const card=(serial,revision,instrument,tool)=>{
      meter.frame(serial,{episodeId:'ep',at:serial*10,poseRevision:revision,fieldRevision:revision,slots:{},removal:null,
        cards:{right:{revision,inputSeq:revision,tool,instrument,state:instrument?'Withdrawn':'Choose a tool'}}});
      meter.fence(serial,serial*10);
    };
    card(0,0,'cusa','CUSA');
    effect({toolStateChanged:changed});
    meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
    draw(1,1,{instrument:''});
    card(4,1,'','Empty');
    const row=meter.summary().commandEvidence[0];
    assert.equal(row.responseMs,changed?40:null);
  }
});

test('A4 first visible response of an exchange: the old tool leaving the view while the new one is mounted out of view',()=>{
  const {meter,effect,draw}=nativeMeter('exchange',{instrument:'frazier_suction'});
  effect({toolStateChanged:true});
  meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
  meter.frame(0,{episodeId:'ep',at:1,poseRevision:0,fieldRevision:0,slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,visible:true}},removal:null});
  meter.pose({loopId:'ep',quantum:0,inputSeq:0,slots:{right:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true}},simulatedS:0},0);
  meter.fence(0,5);
  draw(1,1,{instrument:'frazier_suction'},{visible:false,hidden:'hidden mesh'});
  const row=meter.summary().commandEvidence[0];
  assert.equal(row.ms,null);
  assert.equal(row.firstVisibleMs,35);
});

test('A4 first visible response of a placement survives a superseded POSE: the insertion drawn with the next move counts',()=>{
  const {meter,sender,effect,draw}=nativeMeter('place');
  effect({movedMm:1});
  sender.once({slot:'right',kind:'move',pose:{position:[0,0,3],quaternion:[0,0,0,1]}},10);
  draw(2,2,{inserted:true,position:[0,0,2]},{visible:true});
  const row=meter.summary().commandEvidence.find(c=>c.seq===1);
  assert.equal(row.ms,null,'A3 window: the drawn POSE belongs to the next command');
  assert.equal(row.firstVisibleMs,60);
  const away=nativeMeter('place');
  away.effect({movedMm:1});
  away.sender.once({slot:'right',kind:'withdraw'},10);
  away.draw(2,2,{inserted:false,position:[0,0,2]},{visible:true});
  assert.equal(away.meter.summary().commandEvidence.find(c=>c.seq===1).firstVisibleMs,null,'a later withdrawal ends what the placement can claim');
});

test('native exchange waits through placement until the correct instrument mesh is visible',()=>{
  const {meter,sender,effect,draw}=nativeMeter('exchange',{instrument:'frazier_suction'});
  effect({toolStateChanged:true});
  meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
  draw(1,1,{instrument:'frazier_suction'});
  sender.once({slot:'right',kind:'place'},20);
  const inserted={instrument:'frazier_suction',inserted:true,visible:true};
  draw(2,2,inserted,{instrument:'cusa'});
  assert.equal(meter.summary().measured,0);
  draw(3,2,inserted);
  assert.equal(meter.summary().matches.find(row=>row.seq===1)?.ms,85);
});

test('native force cap without motion is explained, but cannot hide undrawn motion',()=>{
  for(const movedMm of [0,.4]){
    const {meter,effect}=nativeMeter('move');
    effect({status:'partial',contactStop:'CONTACT_FORCE_LIMIT',movedMm});
    const result=meter.summary();
    assert.equal(result.measured,0);
    assert.equal(result.commandEvidence[0].classificationEvidence.classification,movedMm?'unexplained':'no-effect-by-law');
  }
});

test('a powered tool held still against something stiff is explained by the mix of reasons the engine gave',()=>{
  const {meter,effect}=nativeMeter('steer',{velocityMmPerSecond:[0,0,5],apply:true});
  effect({operation:'apply',movedMm:0,noEffectReason:'NO_TISSUE_IN_CUTTING_REGION'});
  effect({operation:'apply',movedMm:0,revision:2,status:'partial',contactStop:'CONTACT_FORCE_LIMIT'});
  assert.deepEqual(meter.summary().commandEvidence[0].classificationEvidence,{classification:'no-effect-by-law',reason:'CONTACT_FORCE_LIMIT'});
});

test('a cutting move held by contact for its whole length is explained though the engine reports millionths of a millimetre',()=>{
  const answer=movedMm=>{
    const {meter,effect}=nativeMeter('move',{pose:{position:[0,0,2],quaternion:[0,0,0,1]},apply:true});
    const row={operation:'apply',movedMm,noRemovalReason:'NO_TISSUE_IN_CUTTING_REGION',
      acceptedHand:{instrument:'cusa',position:[0,0,movedMm],quaternion:[0,0,0,1],active:false,inserted:false}};
    effect(row);effect({...row,revision:2,status:'partial',contactStop:'CONTACT_FORCE_LIMIT'});
    return meter.summary().commandEvidence[0];
  };
  assert.deepEqual(answer(4.5e-10).classificationEvidence,{classification:'no-effect-by-law',reason:'CONTACT_FORCE_LIMIT'});
  assert.equal(answer(4.5e-10).responseEvidence.classification,'no-effect-by-law');
  assert.equal(answer(.4).classificationEvidence.classification,'unexplained','travel that no frame drew stays a display miss');
});

test('an apply whose tool the tissue carried within the tick of the next command is explained once that pose is drawn',()=>{
  const answer=(at,rest={},shown={visible:true,inView:true})=>{
    const {sender,meter,effect,draw}=nativeMeter('apply');
    sender.once({kind:'steer',slot:'right',velocityMmPerSecond:[0,0,5]},.4);
    const acceptedHand={instrument:'cusa',position:[0,0,.02],quaternion:[0,0,0,1],active:false,inserted:true};
    effect({movedMm:.02,acceptedHand,noRemovalReason:'BELOW_CUTTING_LOAD',...rest});
    if(at!==null)draw(1,2,{position:[0,0,at],inserted:true},shown);
    return meter.summary().commandEvidence[0].responseEvidence;
  };
  assert.equal(answer(.02).classification,'no-effect-by-law');
  assert.match(answer(.02).reason,/^BELOW_CUTTING_LOAD: the tissue carried the tool/);
  assert.equal(answer(null).classification,'unexplained','the pose was never drawn');
  assert.equal(answer(0).classification,'unexplained','it was drawn somewhere else');
  assert.equal(answer(.02,{},{visible:false,hidden:'hidden mesh'}).classification,'unexplained','the tool was not on screen');
  assert.equal(answer(.02,{removedSubSamples:1}).classification,'unexplained','a cut is never explained away');
  assert.equal(answer(.02,{noRemovalReason:undefined}).classification,'unexplained','the engine gave no reason');
});

test('a move the engine refused in the same tick does not take the drawn motion from the steer before it',()=>{
  for(const status of ['refused','done']){
    const {sender,meter,effect,draw}=nativeMeter('steer',{velocityMmPerSecond:[0,0,5]});
    sender.once({slot:'right',kind:'move',pose:{position:[0,0,-9],quaternion:[0,0,0,1]}},10);
    draw(0,0,{inserted:true},{visible:true,inView:true});
    effect({movedMm:.02,acceptedHand:{instrument:'cusa',position:[0,0,.02],quaternion:[0,0,0,1],active:false,inserted:true}});
    meter.goal({kind:'goal',setSeq:2,inputSeq:2,slot:'right',goal:'move',status,revision:1});
    draw(1,2,{position:[0,0,.02],inserted:true},{visible:true,inView:true});
    assert.equal(meter.summary().commandEvidence[0].classificationEvidence.classification,status==='refused'?'applied':'unexplained');
  }
});

test('a steer the next command replaced before a frame drew it is timed to the frame that first shows the tool there',()=>{
  const shown={visible:true,inView:true},answer=(...frames)=>{
    const {sender,meter,effect,draw}=nativeMeter('steer',{velocityMmPerSecond:[0,0,5]});
    sender.once({slot:'right',kind:'move',pose:{position:[0,0,-9],quaternion:[0,0,0,1]}},10);
    draw(0,0,{inserted:true},shown);
    effect({movedMm:.02,acceptedHand:{instrument:'cusa',position:[0,0,.02],quaternion:[0,0,0,1],active:false,inserted:true}});
    for(const [revision,at,drawn=at] of frames)draw(revision,2,{position:[0,0,at],inserted:true},{...shown,position:[0,0,drawn]});
    const result=meter.summary(),row=result.commandEvidence[0];
    return {row,response:result.engineResponse.filter(m=>m.seq===1).map(m=>m.ms)};
  };
  // The next command took the hand one tick after the steer moved it.
  const under=answer([2,.021]);
  assert.deepEqual([under.row.ms,under.row.firstVisibleMs,under.row.fieldOrCardMs,under.row.responseMs,under.response],[60,60,60,60,[60]]);
  for(const evidence of [under.row.classificationEvidence,under.row.firstVisibleEvidence,under.row.responseEvidence]){
    assert.equal(evidence.classification,'applied');
    assert.match(evidence.reason,/^drawn under the next command/);
  }
  // No frame of the session drew it.
  assert.equal(answer().row.classificationEvidence.classification,'unexplained');
  const evidence=answer([2,0]).row.firstVisibleEvidence.motion;
  assert.deepEqual(evidence.velocity,[0,0,5]);
  assert.deepEqual(evidence.before.position,[0,0,0]);
  assert.equal(evidence.fencedInWindow,0);
  assert.equal(evidence.firstSerial,null);
  assert.deepEqual(answer([2,0]).response,[],'the next command had already taken the tool back');
  // A completed frame that still shows the old place is not the answer: the later one that shows the new place is.
  assert.deepEqual(answer([2,.02,0],[3,.02]).response,[85]);
});

test('a move or steer replaced before any frame drew it is superseded, from the recorded cases of held lean keys; a command the engine never accepted is not',()=>{
  // Three held presses of 2026-12-26 that lean the cutter's handle while it stands out of the picture: command, the next command, the tick that took it,
  // the accepted pose's quaternion by POSE revision, and the revisions the completed frames drew. No frame drew the command's own tick.
  const cases={
    'stiff-leaned 293.5 s':{seq:11472,next:11474,revision:11020,quaternions:{11019:[.846217,.515742,.126122,.044943],11020:[.84524,.516261,.129511,.047651],11021:[.844269,.516758,.132818,.050294]},drawn:[11019,11021]},
    'long-leaned2 197.0 s':{seq:7395,next:7397,revision:7119,quaternions:{7118:[.924981,.34474,.059745,.14831],7119:[.924058,.344863,.06548,.151323],7120:[.923377,.344942,.069562,.153465]},drawn:[7118,7120]},
    'long-leaned2 333.7 s':{seq:12779,next:12781,revision:12588,quaternions:{12587:[.923356,.341738,.07737,.156981],12588:[.922666,.341795,.081202,.158968],12589:[.921932,.341847,.085171,.161023]},drawn:[12587,12589]},
  };
  const answer=({seq,next,revision,quaternions,drawn},{kind='move',effect={},status='replaced',shown={visible:false,hidden:'tip off screen',inView:false},frames=drawn}={})=>{
    const numbers=[seq,next],sender=new EpisodeGoalSender((_,entry)=>{entry.seq=numbers[sender.sent.length];return true;},()=>1);
    // Recorded to six places: made unit again, as the engine's are.
    const unit=q=>q.map(v=>v/Math.hypot(...q)),hand=r=>({instrument:'cusa',position:[4.03055,6.643776,120.631622],quaternion:unit(quaternions[r]),active:false,inserted:true});
    const meter=new EpisodeResponseMeter(sender,{right:hand(revision-1)},'ep');
    meter.hasInputEffects=true;meter.native=true;
    sender.once({kind,slot:'right'},0);sender.once({kind,slot:'right'},12);
    for(const r of [revision-1,revision,revision+1])meter.pose({loopId:'ep',quantum:r,inputSeq:r<revision?seq-1:r>revision?next:seq,slots:{right:hand(r)},simulatedS:r/40},(r-revision+1)*25);
    if(effect)meter.effect({inputSeq:seq,revision,slot:'right',status:'accepted',operation:kind,movedMm:0,rotated:true,acceptedHand:hand(revision),noRemovalReason:'NO_TISSUE_IN_CUTTING_REGION',...effect});
    meter.goal({inputSeq:seq,setSeq:seq,slot:'right',goal:kind,status,revision:revision+1});
    for(const [i,r] of frames.entries()){
      meter.frame(i+1,{episodeId:'ep',at:30+i*25,poseRevision:r,fieldRevision:r,slots:{right:{...hand(r),...shown}},removal:null});
      meter.fence(i+1,38+i*25);
    }
    return meter.summary().commandEvidence[0];
  };
  for(const [name,recorded] of Object.entries(cases))for(const kind of ['move','steer']){
    const row=answer(recorded,{kind});
    for(const evidence of [row.classificationEvidence,row.firstVisibleEvidence,row.fieldOrCardEvidence,row.responseEvidence]){
      assert.equal(evidence.classification,'superseded',`${name} ${kind}`);
      assert.match(evidence.reason,/^REPLACED_BEFORE_DRAWN/);
    }
    assert.deepEqual([row.ms,row.responseMs],[null,null],'no response time: nothing drew it');
  }
  const recorded=cases['stiff-leaned 293.5 s'],classOf=options=>answer(recorded,options).classificationEvidence.classification;
  assert.equal(classOf({effect:null}),'unexplained','the engine never accepted it');
  assert.equal(classOf({effect:{status:'partial',noEffectReason:'TARGET_ALREADY_REACHED'}}),'unexplained','an effect row without effect');
  assert.equal(classOf({status:'done'}),'unexplained','the record does not show a later command replaced it');
  assert.equal(classOf({frames:[recorded.drawn[0]]}),'unexplained','the picture never went past its tick');
  assert.equal(classOf({shown:{visible:false,hidden:'hidden mesh'}}),'unexplained','a tool the viewer failed to draw');
  assert.equal(classOf({shown:{visible:true,inView:true}}),'superseded','drawn where the later command put it');
  assert.equal(classOf({shown:{visible:true,inView:true,quaternion:[.846217,.515742,.126122,.044943].map((v,_,q)=>v/Math.hypot(...q))}}),'unexplained','the frame disagrees with its pose');
});

test('native motion can survive cancellation but a later move cannot lend its pose to an earlier command',()=>{
  for(const replacement of [true,false]){
    const {meter,sender,effect,draw}=nativeMeter('move');
    const acceptedHand={position:[0,0,2],quaternion:[0,0,0,1],active:false,inserted:true,instrument:'cusa'};
    effect({acceptedHand,movedMm:2});
    meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
    if(replacement)sender.once({slot:'right',kind:'move'},20);
    else sender.frame({right:null},20);
    draw(2,2,{...acceptedHand,visible:true});
    assert.equal(meter.summary().matches.some(r=>r.seq===1),!replacement);
  }
});

test('native removal takes precedence over movement and requires its own wall fence',()=>{
  for(const kind of ['apply','hold','grasp']){
    const {meter,effect,draw}=nativeMeter(kind);
    const hand={visible:true,inserted:true,position:[0,0,2]};
    effect({movedMm:2,removedSubSamples:1,materialChanged:true});
    draw(1,1,hand);
    assert.equal(meter.summary().measured,0);
    meter.frame(2,{episodeId:'ep',at:53,poseRevision:1,fieldRevision:2,wallRevision:1,slots:{right:hand},removal:null});
    meter.fence(2,65);
    assert.equal(meter.summary().matches[0].effect,'removal');
  }
});

test('a liquid command needs a changed, settled liquid drawing at or after its fluid revision',()=>{
  const {meter,effect}=nativeMeter('apply');
  effect({liquidChanged:true,irrigatedMm3:1});
  const finish=(serial,revision,drawn)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*25-5,poseRevision:revision,fieldRevision:revision,liquid:{revision,drawn},slots:{},removal:null});
    meter.fence(serial,serial*25);
  };
  finish(0,0,'dry');finish(1,0,'film');finish(2,1,'dry');
  assert.equal(meter.summary().measured,0);
  finish(3,2,'level');
  assert.equal(meter.summary().matches[0].ms,75);
});

test('R2: a delivered bipolar dose without travel is drawn with the first completed frame of its tick',()=>{
  const {meter,effect}=nativeMeter('apply');
  effect({electricalJ:.125,movedMm:.0003});
  const finish=(serial,revision,content)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*25-5,poseRevision:revision,fieldRevision:revision,contentRevision:content,slots:{},removal:null});
    meter.fence(serial,serial*25);
  };
  finish(0,0,0);
  assert.equal(meter.summary().measured,0);
  finish(1,1,0);              // the field is the tick's, but the drawn content is older: not yet
  assert.equal(meter.summary().measured,0);
  finish(2,1,1);
  const result=meter.summary();
  assert.equal(result.matches[0].effect,'heat');
  assert.equal(result.matches[0].ms,50);
  // No energy delivered: nothing to draw, as before.
  const quiet=nativeMeter('apply');
  quiet.effect({electricalJ:0,movedMm:.0003});
  quiet.meter.frame(1,{episodeId:'ep',at:20,poseRevision:1,fieldRevision:1,contentRevision:1,slots:{},removal:null});
  quiet.meter.fence(1,25);
  assert.equal(quiet.meter.summary().measured,0);
});

test('fenced native cuts release only the matching admitted view and leave no pending ack',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started',engine:'native',fenceCutFields:true,materialBoundary:{wordBits:32,pialDistanceQuantumMm:.001,
      subSamplesPerAxis:4,nativeCutFront:1,materialBoundary:'pia-clipped-v2',
      declaration:{materialBoundary:'pia-clipped-v2'},wallLayout:'material-mask-v1',wallRowWords:35}});
    const acks=()=>f.posted.filter(p=>p.command==='episodeAck').map(p=>p.revision);
    f.field(fieldFrame(1,0,[removedRecord(1,{full:[1]})]));
    await new Promise(r=>setTimeout(r,0));
    const first=f.views.at(-1);
    f.run.admitDisplay(first);
    f.run.displayReady({...first});
    assert.deepEqual(acks(),[]);
    f.run.displayReady(first);
    f.run.displayReady(first);
    assert.deepEqual(acks(),[1]);
  }finally{await f.stop();}
});

function nativeUnit(revision,base,records,poseRevision=revision){
  const pose=poseFrame(poseRevision,0,[revision,0,0]),field=fieldFrame(revision,base,records);
  return {...frame(4,revision,0,Buffer.concat([pose.bytes,field.bytes])),kind:'unit'};
}

test('native units before started and during a cut install in order, one credit per installed pair',async()=>{
  const f=episodeFixture();
  try{
    f.field(nativeUnit(1,0,[removedRecord(1,{full:[5]})]));
    f.field(nativeUnit(3,1,[removedRecord(3,{keys:[8],rows:2,base:1})]));
    assert.equal(f.views.length,0);
    f.event({kind:'started',engine:'native',unitWindow:2});
    const ack=()=>f.posted.filter(p=>p.command==='episodeAck').map(p=>p.revision);
    assert.deepEqual(f.views.map(v=>[v.episodeDisplay.revision,v.slots.right.position[0],v.removed]),[[1,1,[5]],[3,3,[5,8]]]);
    assert.deepEqual(f.consumed,[]);
    assert.deepEqual(ack(),[]);
    assert.equal(f.run.unitInstalled(f.views[1]),false);
    assert.equal(f.run.unitInstalled(f.views[0]),true);
    assert.equal(f.run.unitInstalled(f.views[0]),false);
    f.field(nativeUnit(4,3,[pialRecord(4,[[1,2,3,4]])]));
    assert.deepEqual(f.immediate,[false,false,true]);
    assert.equal(f.run.unitInstalled(f.views[1]),true);
    assert.equal(f.run.unitInstalled(f.views[2]),true);
    f.run.displayReady(f.views[0]);
    assert.deepEqual(ack(),[1,3,4]);
    f.field(fieldFrame(5,4,[],{final:true}));
    await new Promise(r=>setTimeout(r,0));
    assert.equal(f.run.consumer.revision,5);
    assert.deepEqual(f.consumed,[5]);
  }finally{await f.stop();}
});

test('a refused cavity wall is reported at once, then once in 40 units until one can be used',async()=>{
  const f=episodeFixture();
  try{
    f.event({kind:'started',engine:'native',unitWindow:1});
    const wall=refused=>{
      const view={schema:'resectionlab.material-boundary-view.v2',materialBoundary:'pia-clipped-v2',wordBits:32,shape:[1,1,1],affine:[],bandDigest:'d',
        subSamplesPerAxis:4,rows:[]};
      engineWalls.set(view,{base:'x',record:new ArrayBuffer(0),refused});
      return view;
    };
    const reasons=[];
    for(let i=1;i<=85;i++){
      f.field(nativeUnit(i,i-1,[]));
      const view=f.views.at(-1);
      view.materialBoundaryV1=wall(i===83?undefined:'broken');
      assert.ok(f.run.unitInstalled(view));
      if(f.posted.at(-1).reason)reasons.push([i,f.posted.at(-1).reason]);
    }
    assert.deepEqual(reasons,[1,41,81,84].map(i=>[i,'broken']));
  }finally{await f.stop();}
});

test('ordered delivery rejects unequal ticks, an unannounced stream, gaps in the base and overflow',async()=>{
  for(const [engine,unit,match] of [
    ['native',nativeUnit(2,1,[],3),/unit tick/],
    ['python',nativeUnit(1,0,[]),/unexpected unit/],
    ['native',nativeUnit(3,0,[]),/missing or out-of-order/],
    ['native',nativeUnit(4,3,[]),/unexpected unit/],
  ]){
    const f=episodeFixture();
    try{
      f.event({kind:'started',engine,...(engine==='native'?{unitWindow:2}:{})});
      if(engine==='native')f.field(nativeUnit(1,0,[]));
      if(unit.seq===4)f.field(nativeUnit(3,1,[]));
      f.field(unit);
      assert.match(f.run.failed,match);
    }finally{await f.stop();}
  }
});

test('a lazy native wall does not retain the chain of earlier keyed buffers',async()=>{
  const {queryObjects}=await import('node:v8');
  class OldWall {}
  const meta=episodeWall({wordBits:32,pialDistanceQuantumMm:.001,uncutDistanceQuantumMm:.004,subSamplesPerAxis:4,
    nativeCutFront:1,materialBoundary:'pia-clipped-v2',schema:'resectionlab.material-boundary-view.v2',
    declaration:{materialBoundary:'pia-clipped-v2'},wallLayout:'material-mask-v1',wallRowWords:35});
  const consumer=new EpisodeFieldConsumer(),wall=new EpisodeMaterialWall(meta);
  function advance(revision){
    const data=new Uint32Array(35);data[0]=7|65536|131072;data[19]=revision;
    consumer.take({revision,base:revision-1,records:[{field:6,op:revision===1?0:2,width:35,rows:1,base:revision-1,revision,
      keys:Int32Array.of(11),deleted:new Int32Array(),data}]});
    const buffer=consumer.buffers.get(6);
    if(revision<=12)Object.setPrototypeOf(buffer,OldWall.prototype);
    return wall.view(buffer,'wall-'+revision);
  }
  for(let i=1;i<=14;i++)advance(i);
  assert.equal(queryObjects(OldWall,{format:'count'}),0);
  const current=wall.view(consumer.buffers.get(6),'wall-14');
  assert.equal(Buffer.from(current.rows[0][4],'base64')[0],14);
});

test('a native key held at contact sends one steer until direction or power changes', () => {
  const sender = new EpisodeGoalSender(() => true);
  const key = (z, apply) => goalOfIntent({kind:'steer', slot:'right', velocityMmPerSecond:[0,0,z], speedMmPerSecond:5, apply});
  for (let i=0; i<40; i++) sender.frame({right:key(-5,false)});
  sender.frame({right:key(-5,true)});
  sender.frame({right:key(5,true)});
  sender.frame({right:null});
  assert.deepEqual(sender.sent.map(s=>s.goal?.kind ?? s.command), ['steer','steer','steer','cancelGoal']);
});

test('field or card requires a presented engine change for an already parked hand',()=>{
  const {meter,effect,draw}=nativeMeter('exchange',{instrument:'frazier_suction'});
  effect({toolStateChanged:true});
  meter.goal({inputSeq:1,setSeq:1,status:'done',revision:1});
  const hand={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:false,visible:false,hidden:'hidden mesh'};
  const card=(serial,revision,inputSeq,tool)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*10,poseRevision:0,fieldRevision:0,slots:{right:hand},removal:null,
      cards:{right:{revision,inputSeq,tool,instrument:tool==='CUSA'?'cusa':'frazier_suction',state:'Withdrawn'}}});
  };
  card(0,0,0,'CUSA');meter.fence(0,0);
  draw(1,1,{instrument:'frazier_suction'},{hidden:'hidden mesh'});
  card(2,0,0,'Frazier');meter.fence(2,25);
  card(3,1,0,'Frazier');meter.fence(3,34);
  card(4,1,1,'Frazier');
  const row=()=>meter.summary().commandEvidence[0];
  assert.equal(row().fieldOrCardMs,null,'optimistic label, wrong sequence and unfenced DOM cannot count');
  meter.fence(4,49);
  assert.equal(row().fieldOrCardMs,49);
  assert.equal(row().ms,null);
  assert.equal(row().firstVisibleMs,null);
});

function stationaryGrip(kind,initialHolding){
  const {meter,effect,draw}=nativeMeter(kind);
  const hand={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,visible:true,inView:true};
  const card=(serial,revision,inputSeq,holding)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*10,poseRevision:0,fieldRevision:0,slots:{right:hand},removal:null,
      cards:{right:{revision,inputSeq,tool:'CUSA',instrument:'cusa',state:'Inserted · inactive',...holding&&{holding}}}});
    meter.fence(serial,serial&&serial*10+5);
  };
  effect({toolStateChanged:true,movedMm:0,acceptedHand:{instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true}});
  card(0,0,0,initialHolding);
  draw(1,1,{inserted:true},{visible:true,inView:true});
  card(4,1,1,initialHolding);
  return {card,row:()=>meter.summary().commandEvidence[0]};
}

test('a release that moves nothing is applied when the card stops saying the hand holds, and stays unexplained while it still does',()=>{
  const {card,row}=stationaryGrip('release','Jaws gripping');
  assert.equal(row().classificationEvidence.classification,'unexplained','the card still says it holds');
  card(5,1,1,null);
  assert.equal(row().classificationEvidence.classification,'applied');
  assert.equal(row().firstVisibleEvidence.classification,'applied');
  assert.deepEqual([row().ms,row().firstVisibleMs,row().fieldOrCardMs,row().responseMs],[null,null,55,55],'nothing moved in the field: only the card has a time');
});

test('a hold taken where the tool stands is applied when the card says the hand holds, and stays unexplained until it does',()=>{
  const {card,row}=stationaryGrip('hold',null);
  assert.equal(row().classificationEvidence.classification,'unexplained','the card does not say it holds yet');
  card(5,1,1,'Holding tissue · 0.01 N');
  assert.equal(row().classificationEvidence.classification,'applied');
  assert.match(row().classificationEvidence.reason,/took the hold without moving the tool/);
  assert.deepEqual([row().ms,row().firstVisibleMs,row().fieldOrCardMs,row().responseMs],[null,null,55,55],'nothing moved in the field: only the card has a time');
});

test('field or card uses the engine depth sample only if no vertex was visible at input',()=>{
  for(const inView of [true,false]){
    const {meter,effect,draw}=nativeMeter('move',{pose:{position:[0,0,2],quaternion:[0,0,0,1]}});
    const hand={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,visible:false,hidden:'tip off screen',inView};
    const card=(serial,revision,text)=>{
      meter.frame(serial,{episodeId:'ep',at:serial*20,poseRevision:0,fieldRevision:0,slots:{right:hand},removal:null,
        cards:{right:{revision:0,inputSeq:0,instrument:'cusa',tool:'CUSA',state:'Inserted',depth:{revision,inputSeq:revision,text}}}});
      meter.fence(serial,serial*20);
    };
    card(0,0,'3 mm above');
    effect({movedMm:1});
    draw(1,1,{inserted:true,position:[0,0,1]},{visible:false,hidden:'tip off screen',inView:false});
    card(2,1,'3 mm above');
    assert.equal(meter.summary().commandEvidence[0].fieldOrCardMs,inView?35:null);
    card(3,1,'2 mm above');
    const row=meter.summary().commandEvidence[0];
    assert.equal(row.firstVisibleMs,inView?35:null,'leaving the view counts for A4');
    assert.equal(row.fieldOrCardMs,inView?35:60);
  }
});

test('ordered native masks reuse only expired storage and keep complete views for late readers',async()=>{
  const {nativeBandEdits}=await import('../src/viewer/materialBoundarySurface.ts');
  const meta=episodeWall({wordBits:32,pialDistanceQuantumMm:.001,uncutDistanceQuantumMm:.004,subSamplesPerAxis:4,
    nativeCutFront:1,materialBoundary:'pia-clipped-v2',schema:'resectionlab.material-boundary-view.v2',
    declaration:{materialBoundary:'pia-clipped-v2'},wallLayout:'material-mask-v1',wallRowWords:35});
  const consumer=new EpisodeFieldConsumer(),wall=new EpisodeMaterialWall(meta),views=[],stores=new Set();
  const want=new EpisodeFieldConsumer();
  const row=(key,revision)=>{
    const data=new Uint32Array(35);data[0]=key|65536|131072;data[19]=revision;
    return data;
  };
  for(let revision=1;revision<=30;revision++){
    const base=revision-1,before=consumer.buffers.get(6),snapshot=before?.data.slice();
    const size=revision<8?3:revision<18?9:2;
    const keys=revision===1||revision===8?Array.from({length:size},(_,i)=>revision+i):[revision,revision+size-1];
    const deleted=revision===1?[]:revision===18?[17,20,21,22,23,24,25]:[base];
    const message={revision,base,records:[{field:6,op:revision===1?0:2,width:35,rows:size,base,revision,
      keys:Int32Array.from(keys),deleted:Int32Array.from(deleted),data:Uint32Array.from(keys.flatMap(k=>[...row(k,revision)]))}]};
    consumer.take(message,true);
    want.take(message);
    const buffer=consumer.buffers.get(6),expected=want.buffers.get(6);
    if(before)assert.deepEqual(before.data,snapshot,'named base stays immutable');
    assert.deepEqual(buffer.data.slice(0,size*35),expected.data.slice(0,size*35));
    if(revision>=12)stores.add(buffer.data);
    const view=wall.view(buffer,'wall-'+revision);
    if(base)assert.equal(nativeBandEdits.get(view).base,'wall-'+base);
    views.push([view,new EpisodeMaterialWall(meta).view(expected,view.bandDigest)]);
  }
  assert.equal(stores.size,3,'base, latest and spare');
  for(const [view,expected] of views)assert.deepEqual(view.rows,expected.rows);
  const current=consumer.buffers.get(6),snapshot=current.data.slice();
  assert.throws(()=>consumer.take({revision:31,base:29,records:[]},true),/out-of-order/);
  assert.throws(()=>consumer.take({revision:31,base:30,records:[{field:6,op:2,width:35,rows:1,base:30,revision:31,
    keys:Int32Array.of(31),deleted:new Int32Array(),data:row(31,31)}]},true),/record key count/);
  assert.deepEqual(current.data,snapshot);
  consumer.take({revision:31,base:30,records:[]},true);
  assert.equal(consumer.buffers.get(6),current);
  assert.equal(consumer.retainedFields.buffers,2);
  assert.equal(consumer.retainedFields.bytes[6],2*current.data.byteLength+current.keys.byteLength);
  consumer.release();
  assert.deepEqual(consumer.retainedFields,{bases:0,buffers:0,bytes:{}});
});

test('only the ordered native decoder adopts a detached full deformation record',()=>{
  const rec={field:4,op:0,width:3,rows:1,revision:1,base:0,keys:Int32Array.of(7),data:Float64Array.of(1,2,3)};
  const message={revision:1,base:0,records:[rec]};
  for(const ordered of [false,true]){
    const consumer=new EpisodeFieldConsumer();
    consumer.take(message,ordered);
    const b=consumer.buffers.get(4);
    assert.equal(b.data===rec.data,ordered);
    assert.equal(b.keys===rec.keys,ordered);
    const view=episodeViewFields(consumer.buffers,[4]);
    consumer.take({revision:2,base:1,records:[{...rec,revision:2,base:1,op:2,deleted:new Int32Array(),
      data:Float64Array.of(9,8,7)}]},ordered);
    assert.deepEqual(view.deformation,{7:[1,2,3]});
    assert.deepEqual([...rec.data],[1,2,3]);
  }
});

test('ordered native heat and dose adopt detached columns and never mutate earlier bases',()=>{
  for(const [field,width,name] of [[13,3,'temperatureV1'],[10,1,'coagulationV1']]){
    const rec={field,op:0,width,rows:1,revision:1,base:0,keys:Int32Array.of(7),data:new Float64Array(width).fill(3)};
    const consumer=new EpisodeFieldConsumer();
    consumer.take({revision:1,base:0,records:[rec]},true);
    const b=consumer.buffers.get(field),view=episodeViewFields(consumer.buffers,[field])[name];
    assert.equal(b.data,rec.data);
    assert.equal(b.keys,rec.keys);
    consumer.take({revision:2,base:1,records:[{...rec,revision:2,base:1,op:2,deleted:new Int32Array(),
      data:new Float64Array(width).fill(9)}]},true);
    assert.equal(consumer.buffers.get(field).data[0],9);
    assert.equal(b.data[0],3);
    assert.equal(view.rows[0],3);
  }
});

test('only ordered native views share immutable FULL and KEYED columns through release',()=>{
  for(const ordered of [false,true])for(const [field,name,Type,width] of [
    [10,'coagulationV1',Float64Array,1],[12,'detachedCells',Uint32Array,1],[17,'bodyCellsV1',Uint32Array,3],
  ]){
    const wide=(...rows)=>Type.from(rows.flatMap(v=>[v,1,2].slice(0,width)));
    const consumer=new EpisodeFieldConsumer();
    // The bodies of the rows (7, 8, 9) stand somewhere throughout.
    consumer.take({revision:1,base:0,records:[{field:11,width:13,revision:1,base:0,op:0,rows:3,keys:Int32Array.of(7,8,9),data:new Float64Array(39)}]},ordered);
    const take=rec=>{
      consumer.take({revision:rec.revision,base:rec.base,records:[{field,width,...rec}]},ordered);
      const b=consumer.buffers.get(field),view=episodeViewFields(consumer.buffers,[field])[name];
      assert.equal(view.keys.buffer===b.keys.buffer,ordered);
      assert.equal(view.rows.buffer===b.data.buffer,ordered);
      return view;
    };
    const first=take({revision:2,base:1,op:0,rows:2,keys:Int32Array.of(1,2),data:wide(7,8)});
    const next=take({revision:3,base:2,op:2,rows:2,keys:Int32Array.of(3),deleted:Int32Array.of(1),data:wide(9)});
    consumer.take({revision:4,base:3,records:[{field,width,revision:4,base:3,op:3,rows:0}]},ordered);
    assert.equal(episodeViewFields(consumer.buffers,[field])[name],undefined);
    consumer.release();
    assert.deepEqual(first,{keys:Int32Array.of(1,2),rows:wide(7,8),width});
    assert.deepEqual(next,{keys:Int32Array.of(2,3),rows:wide(8,9),width});
  }
});

test('an ordered deformation overlay shares only identical triples and omits removed cells',()=>{
  const prior={11:[0,2,3],15:[4,5,6],17:[7,8,9]};
  const buffers=new Map([[4,{field:4,width:3,rows:3,keys:Int32Array.of(11,15,20),
    data:Float64Array.of(-0,2,3,4,5,6,7,8,9)}]]);
  const next=episodeViewFields(buffers,[4],undefined,false,null,prior).deformation;
  assert.deepEqual(next,{11:[-0,2,3],15:[4,5,6],20:[7,8,9]});
  assert.equal(next[15],prior[15]);
  assert.notEqual(next[11],prior[11]);
});

test('first engine response requires this stroke, and keeps the later removal in all three older meters',()=>{
  const {meter,draw,effect}=nativeMeter('steer',{apply:true,velocityMmPerSecond:[0,0,5]});
  const hand={instrument:'cusa',active:false,inserted:true,position:[0,0,.125],quaternion:[0,0,0,1]};
  effect({operation:'apply',movedMm:.125,acceptedHand:hand});
  draw(1,1,hand,{visible:true});
  effect({revision:2,operation:'apply',removedSubSamples:8});
  draw(2,1,{...hand,position:[0,0,.25]},{visible:true});
  meter.frame(3,{episodeId:'ep',at:70,poseRevision:2,fieldRevision:2,wallRevision:2,slots:null,removal:null});
  meter.fence(3,82);
  const result=meter.summary(),row=result.commandEvidence[0];
  assert.equal(row.responseMs,35);
  assert.deepEqual([row.ms,row.firstVisibleMs,row.fieldOrCardMs],[82,82,82]);
  assert.deepEqual(result.engineResponse.map(m=>[m.seq,m.via,m.revision,m.effectRevision]),[[1,'motion',1,2]]);
});

test('an apply with no travel or effect never borrows motion from an earlier goal',()=>{
  for(const kind of ['apply','steer']){
    const {meter,draw,effect}=nativeMeter(kind,{apply:true,velocityMmPerSecond:[0,0,5]});
    draw(1,0,{position:[0,0,.1]},{visible:true});
    effect({operation:'apply',revision:2,movedMm:0});
    draw(2,1,{position:[0,0,.2]},{visible:true});
    assert.equal(meter.summary().commandEvidence[0].responseMs,null);
    assert.deepEqual(meter.summary().engineResponse,[]);
  }
});

test('withdrawal can show engine depth before the tool leaves, only at the sampled pose',()=>{
  const {meter,draw,effect}=nativeMeter('withdraw');
  const hand={instrument:'cusa',active:false,inserted:true,position:[0,0,1],quaternion:[0,0,0,1]};
  const depth=(serial,revision,inputSeq,text)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*10,poseRevision:0,fieldRevision:0,slots:{right:{...hand,visible:false}},removal:null,
      cards:{right:{revision:0,inputSeq:0,instrument:'cusa',tool:'CUSA',state:'Inserted',depth:{revision,inputSeq,text}}}});
    meter.fence(serial,serial ? serial*10+1 : 0);
  };
  depth(0,0,0,'Touching');
  effect({operation:'move',movedMm:1,acceptedHand:hand});
  draw(1,1,hand,{visible:false,hidden:'tip off screen',inView:false});
  depth(4,1,0,'1 mm above');
  assert.equal(meter.summary().commandEvidence[0].responseMs,null);
  depth(5,1,1,'1 mm above');
  assert.equal(meter.summary().commandEvidence[0].responseMs,51);
  assert.equal(meter.summary().commandEvidence[0].fieldOrCardMs,null);
});

test('a stamped tool label can precede an in-view exchange without changing A7',()=>{
  const {meter,effect,draw}=nativeMeter('exchange',{instrument:'frazier_suction'});
  const hand={instrument:'cusa',inserted:false,active:false,position:[0,0,0],quaternion:[0,0,0,1],inView:true};
  const card=(serial,revision,tool,instrument)=>{
    meter.frame(serial,{episodeId:'ep',at:serial*10,poseRevision:0,fieldRevision:0,slots:{right:hand},removal:null,
      cards:{right:{revision,inputSeq:revision,tool,instrument,state:'Withdrawn'}}});
    meter.fence(serial,serial*10);
  };
  card(0,0,'CUSA','cusa');
  effect({toolStateChanged:true});
  draw(1,1,{instrument:'frazier_suction'},{hidden:'hidden mesh'});
  card(3,1,'Frazier','frazier_suction');
  draw(2,1,{instrument:'frazier_suction'},{visible:true});
  const row=meter.summary().commandEvidence[0];
  assert.equal(row.responseMs,30);
  assert.equal(row.fieldOrCardMs,35);
});

test('a powered stroke cannot use the other hand, an earlier sequence, or contrary travel',()=>{
  for(const change of [{slot:'left'},{inputSeq:2},{movedMm:0},{opposite:true}]){
    const {meter,effect,draw}=nativeMeter('steer',{apply:true,velocityMmPerSecond:[0,0,5]});
    const hand={instrument:'cusa',inserted:true,active:false,position:[0,0,change.opposite?-.1:.1],quaternion:[0,0,0,1]};
    effect({movedMm:.1,acceptedHand:hand,...change});
    draw(1,1,hand,{visible:true});
    assert.equal(meter.summary().commandEvidence[0].responseMs,null);
  }
});

test('a card can fence before the first wall and cannot become a geometry sample',()=>{
  const {meter,effect}=nativeMeter('exchange',{instrument:'frazier_suction'});
  const card=(serial,at,revision,instrument)=>{
    meter.frame(serial,{episodeId:'ep',at,poseRevision:-1,fieldRevision:null,slots:null,removal:null,cardOnly:true,
      cards:{right:{revision,inputSeq:revision,tool:instrument,instrument,state:'Withdrawn'}}});
    meter.fence(serial,at);
  };
  card(1,0,0,'cusa');
  effect({toolStateChanged:true});
  meter.pose({loopId:'ep',quantum:1,inputSeq:1,slots:{right:{instrument:'frazier_suction',
    inserted:false,active:false,position:[0,0,0],quaternion:[0,0,0,1]}}},20);
  card(2,32,1,'frazier_suction');
  const row=meter.summary().commandEvidence[0];
  assert.deepEqual([row.ms,row.firstVisibleMs,row.fieldOrCardMs,row.responseMs],[null,null,null,32]);
  assert.equal(meter.latencyTrace().completed.length,0);
  assert.equal(meter.latencyTrace().earlyCards.length,2);
});

test('a release that withdraws a placed tool is shown when the drawn tool leaves the field (A11)',()=>{
  for(const visibleBefore of [true,false]){
    const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=sender.sent.length+1;return true;},()=>100);
    const placed={instrument:'brain_retractor',position:[0,0,1],quaternion:[0,0,0,1],active:false,inserted:true,visible:true};
    const meter=new EpisodeResponseMeter(sender,{left:placed},'ep');
    meter.hasInputEffects=true;meter.native=true;
    const draw=(revision,seq,slot,at)=>{
      meter.pose({loopId:'ep',quantum:revision,inputSeq:seq,slots:{left:slot},simulatedS:revision/40},at);
      meter.frame(revision,{episodeId:'ep',at:at+2,poseRevision:revision,fieldRevision:revision,slots:{left:slot},removal:null});
      meter.fence(revision,at+10);
    };
    draw(1,0,{...placed,visible:visibleBefore},50);
    sender.once({kind:'release',slot:'left'},100);
    meter.effect({inputSeq:1,revision:2,slot:'left',status:'accepted',operation:'release',movedMm:0,toolStateChanged:true});
    draw(2,1,{...placed,inserted:false,visible:false,hidden:'hidden mesh'},150);
    const evidence=meter.summary().commandEvidence[0];
    assert.equal(evidence.firstVisibleMs,visibleBefore?60:null,'only a tool that was drawn can be seen leaving');
  }
});

test('a sub-micrometre move with the engine reason is no effect by law, not an unexplained miss (A11)',()=>{
  const {meter,effect,draw}=nativeMeter('apply');
  effect({movedMm:7e-6,noEffectReason:'NO_LIQUID_AT_MOUTH'});
  draw(1,1,{inserted:true,position:[0,0,7e-6]},{visible:true});
  const evidence=meter.summary().commandEvidence[0].classificationEvidence;
  assert.deepEqual(evidence,{classification:'no-effect-by-law',reason:'NO_LIQUID_AT_MOUTH'});
});

test('an input followed at once by a stop, with no effect row, is cancelled by that stop (A12)',()=>{
  const {meter,sender,draw}=nativeMeter('move',{pose:{position:[0,0,1],quaternion:[0,0,0,1]}});
  sender.send({command:'stopEpisode',reason:'Reset.'});
  draw(1,0,{inserted:false},{visible:false,hidden:'hidden mesh'});
  const evidence=meter.summary().commandEvidence[0].classificationEvidence;
  assert.equal(evidence.classification,'cancelled');
  const lone=nativeMeter('move',{pose:{position:[0,0,1],quaternion:[0,0,0,1]}});
  lone.draw(1,0,{inserted:false},{visible:false,hidden:'hidden mesh'});
  assert.equal(lone.meter.summary().commandEvidence[0].classificationEvidence.classification,'unexplained');
});

test('withdrawing a tool that is already withdrawn is an explained no-op, not a display miss (A12)',()=>{
  const {meter,effect,draw}=nativeMeter('withdraw');
  effect({movedMm:0.0000004});
  draw(1,1,{inserted:false},{visible:false,hidden:'hidden mesh'});
  const evidence=meter.summary().commandEvidence[0].classificationEvidence;
  assert.equal(evidence.classification,'no-effect-by-law');
  assert.match(evidence.reason,/ALREADY_WITHDRAWN/);
  // a move of the same hidden tool is not a withdrawal: it keeps its own accounting
  const moved=nativeMeter('move',{pose:{position:[0,0,1],quaternion:[0,0,0,1]}});
  moved.draw(1,0,{inserted:false},{visible:false,hidden:'hidden mesh'});
  assert.equal(moved.meter.summary().commandEvidence[0].classificationEvidence.classification,'unexplained');
});

test('a stationary apply that delivered nothing is explained by the engine removal reason (A12)',()=>{
  const {meter,effect,draw}=nativeMeter('apply');
  effect({movedMm:0.00037,removedSubSamples:0,removedCells:0,noRemovalReason:'NO_ELECTRODE_HEAT_DELIVERED'});
  draw(1,1,{inserted:true},{visible:true});
  const evidence=meter.summary().commandEvidence[0].classificationEvidence;
  assert.equal(evidence.classification,'no-effect-by-law');
  assert.equal(evidence.reason,'NO_ELECTRODE_HEAT_DELIVERED');
  // a removal reason does not hide drawable travel: that apply still needs its drawn change
  const moved=nativeMeter('apply');
  moved.effect({movedMm:0.4,noRemovalReason:'NO_ELECTRODE_HEAT_DELIVERED'});
  moved.draw(1,1,{inserted:true},{visible:true});
  assert.notEqual(moved.meter.summary().commandEvidence[0].classificationEvidence.classification,'no-effect-by-law');
});

test('withdrawing an inserted tool that is not drawn is outside the view, even though it moves (A12)',()=>{
  const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=sender.sent.length+1;return true;},()=>1);
  const start={instrument:'cranial_drill',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,visible:false};
  const run=hiddenBefore=>{
    const meter=new EpisodeResponseMeter(sender,{right:start},'ep');
    meter.hasInputEffects=true;meter.native=true;
    // the completed frame before the input: the inserted drill not drawn, or drawn
    meter.pose({loopId:'ep',quantum:0,inputSeq:0,slots:{right:start},simulatedS:0},-20);
    meter.frame(0,{episodeId:'ep',at:-18,poseRevision:0,fieldRevision:0,
      slots:{right:hiddenBefore?{...start,visible:false,hidden:'hidden mesh'}:{...start,visible:true,inView:true}},removal:null,
      cards:{right:{revision:0,inputSeq:0,instrument:'cranial_drill',tool:'Drill',state:'Inserted'}}});
    meter.fence(0,-10);
    sender.once({kind:'withdraw',slot:'right'},0);
    const seq=sender.sent.at(-1).seq;
    meter.effect({inputSeq:seq,revision:1,slot:'right',status:'accepted',operation:'withdraw',movedMm:3});
    const slot={...start,inserted:false,position:[0,0,3]};
    meter.pose({loopId:'ep',quantum:1,inputSeq:seq,slots:{right:slot},simulatedS:.025},25);
    meter.frame(1,{episodeId:'ep',at:27,poseRevision:1,fieldRevision:1,slots:{right:{...slot,visible:false,hidden:'hidden mesh'}},removal:null,
      cards:{right:{revision:1,inputSeq:seq,instrument:'cranial_drill',tool:'Drill',state:'Withdrawn'}}});
    meter.fence(1,35);
    const row=meter.summary().commandEvidence.at(-1);
    return {...row.classificationEvidence,responseMs:row.responseMs,response:row.responseEvidence.classification};
  };
  const hidden=run(true);
  assert.equal(hidden.classification,'outside-view');
  assert.match(hidden.reason,/not drawn when it was withdrawn/);
  // the card that says it is out marks the end of the withdrawal, not an answer to the key
  assert.deepEqual([hidden.responseMs,hidden.response],[null,'outside-view']);
  // a drawn tool that is withdrawn is not hidden by this rule
  const shown=run(false);
  assert.notEqual(shown.reason,hidden.reason);
  assert.equal(shown.responseMs,35);
});

test('ordered vectors and fluid keep immutable keyed columns through a later merge and release',async()=>{
  const {vectorRows,fluidRows}=await import('../src/viewer/nativeFieldRows.ts');
  const consumer=new EpisodeFieldConsumer();
  const initial=(field,width,data)=>({field,op:0,width,revision:1,base:0,rows:2,keys:Int32Array.of(0,1234567),data:Float64Array.from(data)});
  const records=[initial(4,3,[0,-0,1,2,3,4]),initial(5,1,[1,2])];
  consumer.take({revision:1,base:0,records},true);
  const a=episodeViewFields(consumer.buffers,[4,5]);
  const old=vectorRows(a.deformation);
  assert.equal(old.values,records[0].data);
  assert.equal(fluidRows(a.fluid).values,records[1].data);
  assert.equal(old.offset(1234567),3);
  assert.equal(old.offset(1),-1);
  assert.deepEqual(Object.keys(a.deformation),['0','1234567']);
  assert.equal(Object.hasOwn(a.deformation,'0'),true);
  const update=records.map(r=>({...r,revision:2,base:1,op:2,keys:Int32Array.of(8),deleted:Int32Array.of(1234567),
    data:r.data.slice(0,r.width)}));
  consumer.take({revision:2,base:1,records:update},true);
  const b=episodeViewFields(consumer.buffers,[4,5],undefined,false,null,a.deformation);
  consumer.release();
  assert.deepEqual(a.deformation,{0:[0,-0,1],1234567:[2,3,4]});
  assert.deepEqual(b.deformation,{0:[0,-0,1],8:[0,-0,1]});
  assert.deepEqual(a.fluid,{0:1,1234567:2});
  assert.deepEqual(b.fluid,{0:1,8:1});
  assert.equal(vectorRows(b.deformation).changed(old),1);
});

test('a free body that lost its pose on the way leaves the drawn state alone, and the complete unit is still taken',()=>{
  const consumer=new EpisodeFieldConsumer(),id=2**20;
  const record=(field,width,revision,keys,data)=>({field,op:0,width,revision,base:0,rows:keys.length,keys:Int32Array.from(keys),data});
  consumer.take({revision:1,base:0,records:[record(11,13,1,[7],new Float64Array(13))]},true);
  const before=[...consumer.buffers];
  const cells=record(17,3,2,[40,41],Uint32Array.of(id,1,0,id,1,0)),poses=record(11,13,2,[7,id],new Float64Array(26));
  assert.throws(()=>consumer.take({revision:2,base:1,records:[cells]},true),/free body 1048576 without a pose/);
  assert.deepEqual([consumer.revision,[...consumer.buffers]],[1,before]);
  assert.deepEqual(consumer.take({revision:2,base:1,records:[cells,poses]},true).changed.sort(),[11,17]);
  // A pose that goes while its body stays is as incomplete as one that never came.
  assert.throws(()=>consumer.take({revision:3,base:2,records:[record(11,13,3,[7],new Float64Array(13))]},true),/without a pose/);
  assert.equal(consumer.revision,2);
});

test('the serialized meter says of each hand\'s command whether an input event timed it, and when its tool was drawn',()=>{
  for(const slot of ['left','right']){
    const sender=new EpisodeGoalSender((_,entry)=>{entry.seq=sender.sent.length+1;return true;},()=>9);
    const start={instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,visible:true};
    const meter=new EpisodeResponseMeter(sender,{[slot]:start},'ep');
    meter.hasInputEffects=true;meter.native=true;
    sender.once({kind:'move',slot,pose:{position:[0,0,1],quaternion:[0,0,0,1]}},2);
    const hand={...start,position:[0,0,1]};
    meter.effect({inputSeq:1,revision:1,slot,status:'accepted',operation:'move',movedMm:1,acceptedHand:hand});
    meter.pose({loopId:'ep',quantum:1,inputSeq:1,slots:{[slot]:hand},simulatedS:.025},25);
    meter.frame(1,{episodeId:'ep',at:27,poseRevision:1,fieldRevision:1,slots:{[slot]:{...hand,inView:true}},removal:null});
    meter.fence(1,35);
    sender.frame({[slot]:null});
    const out=JSON.parse(JSON.stringify(meter.summary()));
    assert.deepEqual(out.commandEvidence.map(row=>[row.slot,row.eventTimed]),[[slot,true],[slot,false]],slot);
    assert.deepEqual(out.drawnTool.map(m=>[m.slot,m.seq,m.ms]),[[slot,1,33]],slot);
  }
});

test('a command the mailbox never took is lost, one the safety queue refused says so, and neither hides behind an applied sibling',async()=>{
  // The bridge answers by what is sent: a rejected call, a negative receipt, or a sequence.
  let seq=0,finish,event;
  const answers=new Map([['left:move','reject'],['right:steer','refuse'],['right:deactivate','reject']]);
  const api={surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),
    episodeInput:async args=>{
      const answer=answers.get((args.goal?.slot??args.slot)+':'+args.goal?.kind);
      if(answer==='reject')throw new Error('channel closed');
      return {episodeId:args.episodeId,accepted:answer!=='refuse',inputSeq:answer==='refuse'?null:++seq};
    },
    onEvent:cb=>{event=cb;return()=>{};},onStream:()=>()=>{}};
  const run=new EpisodeRun({api,base:{stateId:'s0',removed:[],slots:{}},id:'episode-t',onView(){},onPose(){},onGoal(){}});
  run.meter.native=run.meter.hasInputEffects=true;
  const done=run.run('case','s0','branch'),settle=()=>new Promise(resolve=>setTimeout(resolve,0));
  event({id:'episode-t',event:'live',live:{kind:'started'}});
  const pose={position:[0,0,1],quaternion:[0,0,0,1]};
  run.once({kind:'apply',slot:'left'},100);run.once({kind:'move',slot:'left',pose},100);       // one press: an accepted command and a rejected one
  run.once({kind:'steer',slot:'right',velocityMmPerSecond:[0,0,1]},200);await settle();      // negative receipt
  run.once({kind:'deactivate',slot:'right'},300);await settle();                             // the safety step itself fails to send
  run.once({kind:'withdraw',slot:'right'},400);await settle();                               // and what follows it is refused here
  const evidence=JSON.parse(JSON.stringify(run.meter.summary().commandEvidence));
  assert.deepEqual(evidence.map(row=>[row.slot,row.inputAt,row.transport]),[['left',100,'acknowledged'],['left',100,'send-failed'],
    ['right',200,'mailbox-refused'],['right',300,'send-failed'],['right',400,'safety-blocked']]);
  const rows=sessionInputRows([{episodeId:'e',meter:{commandEvidence:evidence}}]),accounting=sessionAccounting(rows);
  assert.deepEqual([accounting.lost,accounting.lostCommands],[3,3]);
  assert.deepEqual([accounting.hands.left.lostCommands,accounting.hands.right.lostCommands],[1,2]);
  assert.match(rows.at(-1).evidence,/SAFETY_TRANSITION_FAILED/);
  // The loss is the same whichever response a view classifies the press by.
  assert.equal(sessionAccounting(rows.map(row=>({...row,classification:'applied',evidence:'drawn'}))).lost,3);
  run.stop('done');finish({status:'stopped',reason:'done',stateId:'s1'});await done;
});

test('a command refused behind a failed safety step swallows nothing after it: each later one is recorded, and the first after a recovery is sent',async()=>{
  const pose={position:[0,0,1],quaternion:[0,0,0,1]},move={kind:'move',slot:'left',pose},settle=()=>new Promise(resolve=>setTimeout(resolve,0));
  for(const blocked of [{kind:'letGo',slot:'left'},move]){
    let seq=0,broken=true;const calls=[];
    const api={episodeInput:async args=>{calls.push((args.goal?.slot??args.slot)+':'+(args.goal?.kind??args.command));
      return broken?{episodeId:args.episodeId,accepted:false}:{episodeId:args.episodeId,accepted:true,inputSeq:++seq};}};
    const run=new EpisodeRun({api,base:{stateId:'s0',removed:[],slots:{}},id:'episode-t',onView(){},onPose(){},onGoal(){}});
    run.once({kind:'deactivate',slot:'left'},100);await settle();     // the safety step fails
    run.once(blocked,125);
    run.goals({left:move},190);run.goals({left:move},200);            // two presses that ask for the same
    run.goals({right:{...move,slot:'right'}},210);await settle();
    assert.deepEqual(run.log.sent.map(row=>[row.slot,row.goal?.kind,row.inputAt,row.transport]),[['left','deactivate',100,'mailbox-refused'],
      ['left',blocked.kind,125,'safety-blocked'],['left','move',190,'safety-blocked'],['left','move',200,'safety-blocked'],['right','move',210,'mailbox-refused']],blocked.kind);
    assert.deepEqual(calls,['left:deactivate','right:move'],blocked.kind+': nothing of the blocked hand goes out, power is not retried, and the other hand is not blocked');
    // The way out is the hand's own next safety step; what is asked behind it goes out when that is done.
    broken=false;calls.length=0;
    run.once({kind:'release',slot:'left'},300);
    const sent=run.goals({left:move},310);
    assert.deepEqual([sent.length,sent[0]?.transport,sent[0]?.refused],[1,undefined,undefined],blocked.kind);
    assert.deepEqual(run.goals({left:move},320),[],'an unrefused goal is held as before');
  }
});

test('the removal of a step and of a take comes from the archived command effects, after the page meter was emptied', () => {
  const goal = (seq, slot, at) => ({at, inputAt: at, seq, slot, command: 'episodeGoal', goal: {kind: 'apply', slot}, eventTimed: true});
  const sent = [goal(1, 'right', 100), goal(2, 'left', 200), goal(3, 'right', 900)];
  const effect = (inputSeq, revision, removedSubSamples, removedByLabel) => ({inputSeq, slot: inputSeq === 2 ? 'left' : 'right', revision, status: 'accepted', operation: 'apply', movedMm: 0,
    removedSubSamples, ...(removedByLabel ? {removedByLabel, removalLaw: 'sharpEdge'} : {noRemovalReason: 'NO_MATERIAL_IN_REACH'})});
  const page = new EpisodeResponseMeter({sent}, {}, 'e1'); page.native = page.hasInputEffects = true;
  page.effect(effect(1, 5, 40, {skin: 30, fat: 10}));
  const history = [page.takeHistory()];
  page.effect(effect(1, 6, 69, {fat: 69})); page.effect(effect(2, 7, 3, {vessels: 3})); page.effect(effect(3, 9, 0));
  history.push(page.takeHistory());
  assert.equal(page.summary().commandEvidence.reduce((a, c) => a + (c.engineEffects ?? []).length, 0), 0, 'the page meter keeps nothing of them');
  const meter = EpisodeResponseMeter.fromMeasurement(page.measurementState(), sent);
  for (const h of history) meter.appendHistory(h);
  const episodes = [JSON.parse(JSON.stringify(summarizeEpisode({id: 'e1', meter, log: {sent, rates: [], poses: [], fields: []}}, false)))];
  const take = archivedRemoval(episodes);
  assert.deepEqual([take.removedSubSamples, take.commands, take.commandsThatRemoved, take.unlabelledSubSamples], [112, 3, 2, 0]);
  assert.deepEqual(take.removedByLabel, {skin: 30, fat: 79, vessels: 3});
  assert.deepEqual([take.laws, take.reasons], [{sharpEdge: 112}, {NO_MATERIAL_IN_REACH: 1}]);
  assert.equal(archivedRemoval(episodes, {slot: 'left'}).removedSubSamples, 3);
  assert.equal(archivedRemoval(episodes, {from: 300, to: 400}), null, 'no archived command is not zero');
  const run = (id, start, end) => ({id, ok: true, reason: null, start, end});
  const steps = stepRemovals([run('p', 50, 1000), run('b', 50, 150), run('d', 150, 250), run('a', 300, 400)], episodes, new Set(['b', 'd']));
  assert.deepEqual([steps.p.removed, steps.p.ok], [112, true], "the operator's step reports what was taken out");
  assert.deepEqual([steps.b.removed, steps.b.ok], [109, true]);
  assert.deepEqual([steps.d.removed, steps.d.ok], [3, false], 'a cutting step is judged on the right hand');
  assert.deepEqual([steps.a.removed, steps.a.ok], [null, true]);
});

test('every input of a live operator is timed to its first drawn tool and its first drawn effect, or says why not', () => {
  const heard = [{command: 1, at: 100, type: 'keydown', code: 'KeyW'}, {command: 2, at: 200, type: 'keydown', code: 'ShiftLeft'}, {command: 3, at: 300, type: 'keydown', code: 'Space'}];
  const command = (seq, inputAt, reason, eventTimed = true) => ({seq, slot: 'right', inputAt, eventTimed, responseEvidence: {classification: 'applied', reason}});
  const episode = {latency: {commands: [command(5, 100, 'ok'), command(6, 100, 'ok'), command(7, 300, 'NO_MATERIAL_IN_REACH'), command(8, 999, 'ok')],
    drawnTool: [{seq: 6, inputAt: 100, ms: 90, frameSerial: 12, effect: 'move'}, {seq: 5, inputAt: 100, ms: 48, frameSerial: 11, effect: 'move'}],
    firstVisible: [{seq: 6, inputAt: 100, ms: 130, frameSerial: 14, effect: 'removal'}]}};
  const {rows, summary} = operatorInputClocks(heard, [episode]);
  assert.deepEqual([rows[0].engineCommands, rows[0].tool.ms, rows[0].tool.frame, rows[0].physical.ms, rows[0].physical.effect, rows[0].reason], [2, 48, 11, 130, 'removal', undefined]);
  assert.equal(rows[1].reason, 'no engine command came of it');
  assert.deepEqual([rows[2].tool, rows[2].reason], [null, 'NO_MATERIAL_IN_REACH']);
  assert.deepEqual(summary, {inputs: 3, withEngineCommand: 2, drawnToolMs: {timed: 1, p50: 48, p95: 48, max: 48}, physicalEffectMs: {timed: 1, p50: 130, p95: 130, max: 130},
    notTimed: {NO_MATERIAL_IN_REACH: 1}, commandsOfNoHeardInput: 1});
  assert.equal(operatorInputClocks(heard, [{latency: {...episode.latency, commands: [command(5, 100, 'ok', false)], drawnTool: [], firstVisible: []}}]).rows[0].reason, 'its command has no event time');
});

test('only an opted-in real-time Sandbox requests independent poses and the ordered reference wins',async()=>{
  const preload=readFileSync(new URL('../electron/preload.cjs',import.meta.url),'utf8');
  const before=globalThis.window;
  try{
    for(const [flag,sandbox,realTime,reference,expected] of [
      [undefined,true,true,'',undefined],['0',true,true,'',undefined],['1',true,true,'',1],
      ['1',false,true,'',undefined],['1',true,false,'',undefined],['1',true,true,'episode-ordered-unit',undefined],
    ]){
      globalThis.window={};
      let request;
      runInNewContext(preload,{
        process:{argv:['--rl-episode-stream'],env:{RESECTIONLAB_SANDBOX_POSE_LANE:flag,RESECTIONLAB_REFERENCE_PATHS:reference}},
        require:()=>({contextBridge:{exposeInMainWorld:(name,value)=>{window[name]=value;}},
          ipcRenderer:{invoke:async(channel,args)=>{assert.equal(channel,'research:surgicalEpisode');request=args;return null;}}}),
      });
      const api={surgicalEpisode:window.resectionApi.surgicalEpisode,onEvent:()=>()=>{},onStream:()=>()=>{}};
      const run=new EpisodeRun({api,sandbox,id:'episode-t',base:{slots:{},removed:[]},onView(){},onGoal(){},onPose(){}});
      await run.run('case','s0','branch',realTime);
      assert.equal(request.poseLaneVersion,expected);
    }
  }finally{
    if(before===undefined)delete globalThis.window;
    else globalThis.window=before;
  }
});

function orderedPose(tick,dependency,generation=1){
  const p=poseFrame(tick,0,[tick,0,0]);
  const v=new DataView(p.bytes.buffer,p.bytes.byteOffset,p.bytes.byteLength);
  v.setUint16(22,generation,true);
  v.setUint32(v.getUint16(6,true)+84,dependency,true);
  return p;
}

function poseUnit(pose,base,records=[]){
  const field=fieldFrame(pose.seq,base,records);
  return {...frame(4,pose.seq,pose.inputSeq,Buffer.concat([pose.bytes,field.bytes])),kind:'unit'};
}

test('ordered pose delivery advances both before started and while a unit awaits its first draw',async()=>{
  const f=episodeFixture(),observed=[];
  f.run.onPose=pose=>observed.push([pose.quantum,pose.geometryRevision,pose.poseGeneration]);
  try{
    const p=orderedPose(1,1);
    f.field(p);f.field(poseUnit(p,0,[removedRecord(1,{full:[1]})]));
    f.event({kind:'started',engine:'native',unitWindow:1,poseLaneVersion:1});
    for(let tick=2;tick<=5;tick++)f.field(orderedPose(tick,tick<4?1:4));
    assert.deepEqual(observed,[[1,1,1],[2,1,1],[3,1,1],[4,4,1],[5,4,1]]);
    assert.equal(f.views.length,1);
    const ack=()=>f.posted.filter(p=>p.command==='episodeAck').map(p=>p.revision);
    assert.deepEqual(ack(),[]);
    assert.equal(f.run.unitInstalled(f.views[0]),true);
    f.field(poseUnit(orderedPose(5,4),1,[removedRecord(4,{keys:[8],rows:2,base:1})]));
    assert.equal(observed.length,5);
    assert.deepEqual(f.views[1].removed,[1,8]);
    assert.equal(f.run.unitInstalled(f.views[1]),true);
    assert.deepEqual(ack(),[1,5]);
    // A full pair can bridge an overflow gap. An unpaired pose cannot.
    f.field(poseUnit(orderedPose(10,10,2),5));
    assert.deepEqual(observed.at(-1),[10,10,2]);
    assert.equal(f.run.unitInstalled(f.views[2]),true);
    f.field(orderedPose(11,10,2));
    assert.deepEqual(observed.at(-1),[11,10,2]);
    assert.equal(f.run.log.failure,undefined);
  }finally{await f.stop();}
});

test('a pose cannot cross a gap alone, discard a cut dependency, or reuse geometry from a previous generation',async()=>{
  for(const [body,reason] of [
    [[orderedPose(1,1),orderedPose(3,1)],'order'],
    [[orderedPose(1,1),orderedPose(2,2),orderedPose(3,1)],'geometry'],
    [[orderedPose(1,1),orderedPose(2,1,2)],'geometry'],
    [[orderedPose(1,1,2),orderedPose(2,2,1)],'order'],
    [[orderedPose(1,2)],'geometry'],
  ]){
    const f=episodeFixture();
    try{
      f.event({kind:'started',engine:'native',unitWindow:1,poseLaneVersion:1});
      for(const frame of body)f.field(frame);
      assert.match(f.run.log.failure,new RegExp(reason));
    }finally{await f.stop();}
  }
});

test('simultaneous hand samples keep separate commands, drawn times and silent hands', () => {
  const event = (slot, at=10) => ({type:'hand sample',slot,at});
  const command = (slot,seq,inputAt=10) => ({slot,seq,inputAt,eventTimed:true});
  const episode = {latency:{
    commands:[command('left',1),command('right',2),command('left',3,30),command('right',4,60)],
    drawnTool:[{slot:'left',seq:1,inputAt:10,ms:190},{slot:'right',seq:2,inputAt:10,ms:27}],
    firstVisible:[{seq:1,inputAt:10,ms:208},{seq:3,inputAt:30,ms:34}],
  }};
  const {rows,summary} = operatorInputClocks([event('left'),event('right'),event('left',30),event('right',30)], [episode]);
  assert.deepEqual(rows.map(r=>[r.engineCommands,r.tool?.ms,r.physical?.ms]),
    [[1,190,208],[1,27,undefined],[1,undefined,34],[0,undefined,undefined]]);
  assert.equal(summary.drawnToolMs.p95,190);
  assert.equal(summary.commandsOfNoHeardInput,1);
  const other = {latency:{commands:[command('right',5,30)],drawnTool:[{seq:5,inputAt:30,ms:16}]}};
  const single = operatorInputClocks([event('left',30)],[other]);
  assert.equal(single.rows[0].engineCommands,0);
  assert.equal(single.summary.commandsOfNoHeardInput,1);
});
