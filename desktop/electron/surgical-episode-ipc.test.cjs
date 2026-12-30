'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const { SurgicalEpisodeIpc } = require('./surgical-episode-ipc.cjs');
const { operatorEpisodeArgs, surgicalTransportLimitMs } = require('./surgical-timeout.cjs');

test('a long operator take keeps its requested duration across episode admission and transport',async()=>{
  const sent=[];
  const ipc=new SurgicalEpisodeIpc({request:(...args)=>{sent.push(args);return {status:'stopped'};}});
  const original={requestId:'long',sandbox:true};
  await ipc.run({},operatorEpisodeArgs(original,21600));
  assert.deepEqual(sent[0],['surgicalEpisode',{...original,maxWallSeconds:21720},21780000]);
  assert.equal(operatorEpisodeArgs(original,1800),original);
  assert.equal(operatorEpisodeArgs(original,21601),original);
  assert.equal(operatorEpisodeArgs({...original,maxWallSeconds:45},21600).maxWallSeconds,45);
  assert.equal(operatorEpisodeArgs({sandbox:false},21600).maxWallSeconds,undefined);
  assert.equal(surgicalTransportLimitMs('surgicalEpisode',original),3600000);
  assert.equal(surgicalTransportLimitMs('surgicalEpisode',{sandbox:false,maxWallSeconds:21720}),3600000);
  assert.equal(surgicalTransportLimitMs('surgicalEpisode',{sandbox:true,maxWallSeconds:21721}),3600000);
});

function fixture() {
  const sent = [], inputs = [], changes = [];
  const owner = {isDestroyed:() => false,send:(channel,frame) => sent.push({channel,frame})};
  let finish;
  const ipc = new SurgicalEpisodeIpc({
    request:(op,args) => {
      if(op==='surgicalEpisode')return new Promise(resolve=>{finish=resolve;});
      inputs.push({op,args});return Promise.resolve({accepted:true,episodeId:args.episodeId,inputSeq:inputs.length});
    },
    changed:() => changes.push(true),
    report:error => {throw error;},
  });
  const done=ipc.run(owner,{requestId:'ep',caseHash:'case'});
  return {sent,inputs,changes,owner,ipc,done,finish:(commits=[])=>finish({status:'stopped',commits})};
}

test('the owning renderer gets its episode, and dirty commits precede a navigation decision',async()=>{
  const f=fixture();
  assert.equal(f.ipc.running,true);
  assert.equal(await f.ipc.input({}, {episodeId:'ep',command:'setGoal'}).then(x=>x.accepted),false);
  assert.equal(f.ipc.event({id:'another',op:'surgicalEpisode',event:'live',live:{kind:'commit'}}),true);
  f.ipc.event({id:'ep',op:'surgicalEpisode',event:'live',live:{kind:'commit'}});
  assert.equal(f.changes.length,1);
  const permits=[];
  const navigation=f.ipc.withStopped('Open case.',()=>permits.push('prompt'));
  await new Promise(setImmediate);
  assert.deepEqual(permits,[]);
  assert.equal(f.inputs.at(-1).args.command,'stopEpisode');
  assert.deepEqual(await f.ipc.input(f.owner,{episodeId:'ep',command:'setGoal'}),{episodeId:'ep',accepted:false,inputSeq:null});
  f.ipc.frame({loopId:'ep',seq:4,kind:'end'});
  f.finish();
  await f.done;
  await navigation;
  assert.deepEqual(permits,['prompt']);
  assert.equal(f.ipc.running,false);
});

test('pause and resume reach the episode mailbox without a payload, from the owner and while it runs',async()=>{
  const f=fixture();
  assert.equal(await f.ipc.input({},{episodeId:'ep',command:'pauseEpisode'}).then(x=>x.accepted),false);
  assert.equal(await f.ipc.input(f.owner,{episodeId:'ep',command:'pauseEpisode',goal:{kind:'apply'},slot:'left'}).then(x=>x.accepted),true);
  assert.deepEqual(f.inputs.at(-1).args,{episodeId:'ep',command:'pauseEpisode'});
  assert.equal(await f.ipc.input(f.owner,{episodeId:'ep',command:'resumeEpisode',reason:'x'}).then(x=>x.accepted),true);
  assert.deepEqual(f.inputs.at(-1).args,{episodeId:'ep',command:'resumeEpisode'});
  assert.equal(await f.ipc.input(f.owner,{episodeId:'other',command:'resumeEpisode'}).then(x=>x.accepted),false);
  const ending=f.ipc.disconnect(f.owner,'Done.');
  assert.equal(f.inputs.at(-1).args.command,'stopEpisode');
  assert.equal(await f.ipc.input(f.owner,{episodeId:'ep',command:'resumeEpisode'}).then(x=>x.accepted),false);
  f.finish();await ending;await f.done;
});

test('renderer loss drops its deliveries and still stops and records trailing commits',async()=>{
  const f=fixture();
  f.ipc.frame({loopId:'ep',seq:1,kind:'field'});
  f.ipc.frame({loopId:'ep',seq:2,kind:'field'});
  const ending=f.ipc.disconnect(f.owner,'Renderer lost.');
  f.ipc.event({id:'ep',op:'surgicalEpisode',event:'live',live:{kind:'commit'}});
  f.ipc.frame({loopId:'ep',seq:3,kind:'pose'});
  assert.equal(f.changes.length,1);
  assert.deepEqual(f.sent.map(x=>x.frame.seq),[1]);
  assert.equal(f.inputs.at(-1).args.episodeId,'ep');
  f.finish();
  await ending;
  await f.done;
  assert.equal(f.ipc.running,false);
});

test('a renderer disappearing during send stops the episode before further delivery',async()=>{
  const f=fixture();
  f.owner.send=()=>{throw Error('Render frame was disposed');};
  try{
    assert.equal(f.ipc.frame({loopId:'ep',seq:1,kind:'unit'},()=>assert.fail('failed UNIT was reported as copied')),true);
    assert.equal(f.inputs.at(-1).args.command,'stopEpisode');
    assert.doesNotThrow(()=>f.ipc.frame({loopId:'ep',seq:2,kind:'pose'}));
  }finally{f.finish();await f.done;}
});

test('FIELD IPC holds only the outstanding and newest waiting delivery, retaining the terminal flush',async()=>{
  const f=fixture();
  for(const seq of [1,2,3])f.ipc.frame({loopId:'ep',seq,kind:'field'});
  f.ipc.frame({loopId:'ep',seq:3,kind:'pose'});
  assert.deepEqual(f.sent.map(x=>[x.frame.kind,x.frame.seq]),[['field',1],['pose',3]]);
  assert.equal(f.ipc.consumed({},'ep',1),false);
  assert.equal(f.ipc.consumed(f.owner,'ep',2),false);
  assert.equal(f.ipc.consumed(f.owner,'ep',1),true);
  assert.equal(f.sent.at(-1).frame.seq,3);
  f.ipc.frame({loopId:'ep',seq:4,kind:'field'});
  f.ipc.frame({loopId:'ep',seq:4,kind:'end'});
  f.finish();
  let returned=false;
  void f.done.then(()=>{returned=true;});
  await new Promise(setImmediate);
  assert.equal(returned,false);
  assert.equal(f.ipc.consumed(f.owner,'ep',3),true);
  assert.deepEqual(f.sent.map(x=>x.frame.kind),['field','pose','field','field']);
  assert.equal(f.ipc.consumed(f.owner,'ep',4),true);
  await f.done;
  assert.equal(f.sent.at(-1).frame.kind,'end');
});

test('only a native owner discarding the display can bypass an outstanding FIELD on stop',async()=>{
  for(const native of [true,false]){
    const f=fixture();
    f.ipc.event({id:'ep',op:'surgicalEpisode',event:'live',live:{kind:'started',engine:native?'native':'python'}});
    f.ipc.frame({loopId:'ep',seq:1,kind:'field'});
    f.ipc.frame({loopId:'ep',seq:2,kind:'field'});
    const stop={episodeId:'ep',command:'stopEpisode',reason:'Reset',discardDisplay:true};
    assert.equal((await f.ipc.input({},stop)).accepted,false);
    await f.ipc.input(f.owner,stop);
    assert.equal('discardDisplay' in f.inputs.at(-1).args,false);
    if(native)
      assert.equal(f.ipc.frame({loopId:'ep',seq:3,kind:'unit'},()=>assert.fail('discarded UNIT was reported as copied')),true);
    f.ipc.frame({loopId:'ep',seq:3,kind:'field'});
    f.ipc.frame({loopId:'ep',seq:4,kind:'end'});
    f.finish();
    if(!native){
      assert.equal(f.ipc.consumed(f.owner,'ep',1),true);
      assert.equal(f.ipc.consumed(f.owner,'ep',3),true);
    }
    await f.done;
    assert.deepEqual(f.sent.filter(x=>x.frame.kind==='field').map(x=>x.frame.seq),native?[1]:[1,3]);
    assert.equal(f.sent.at(-1).frame.kind,'end');
  }
});

test('every unit travels in order without an IPC consumption ack and END follows the final FIELD',async()=>{
  const f=fixture();
  const copied=[];
  for(const [seq,kind] of ['unit','unit','unit','field','end'].entries())
    assert.equal(f.ipc.frame({loopId:'ep',kind,seq:seq+1},()=>copied.push(f.sent.at(-1).frame.seq)),true);
  assert.deepEqual(copied,[1,2,3]);
  assert.deepEqual(f.sent.map(s=>s.frame.seq),[1,2,3,4]);
  assert.equal(f.ipc.consumed(f.owner,'ep',4),true);
  assert.deepEqual(f.sent.map(s=>s.frame.seq),[1,2,3,4,5]);
  f.finish();await f.done;
});
