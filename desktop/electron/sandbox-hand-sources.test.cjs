'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const net = require('node:net');
const path = require('node:path');
const vm = require('node:vm');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {openHandSources} = require('./sandbox-hand-sources.cjs');

const local = {skip: process.platform === 'win32', timeout:5000};
const sample = (seq, kind='sample', extra={}) => ({v:1, seq, kind,
  epochMs:Date.now(), ...(kind === 'end' ? {} :
    {active:false, jawOpeningMm:null, position:[100,0,-1], quaternion:[0,0,0,1]}), ...extra});
async function setup(t, receive) {
  const dir = await fs.mkdtemp('/tmp/rl-hands-'), directory = path.join(dir,'pair');
  const got = [], clients = [];
  const sources = await openHandSources(directory, async row => {
    got.push(row);
    return receive ? receive(row) : ({take:'anchored',sample:'steered',end:'ended'})[row.kind];
  });
  t.after(async () => {
    for (const socket of clients) socket.destroy();
    await sources.close();
    assert.deepEqual(await fs.readdir(dir),[]);
    await fs.rmdir(dir);
  });
  async function connect(slot) {
    const socket = net.connect(path.join(directory,slot+'.sock'));
    clients.push(socket);
    await once(socket,'connect');
    const lines = createInterface({input:socket})[Symbol.asyncIterator]();
    async function request(row) {
      socket.write(JSON.stringify(row)+'\n');
      const {done,value} = await lines.next();
      if (done) return null;
      const reply = JSON.parse(value);
      assert.equal(reply.seq,row.seq);
      return reply;
    }
    return {socket, request, async send(row) {
      const reply = await request(row);
      if (!reply) return 'closed';
      assert.deepEqual(Object.keys(reply),['seq','status']);
      return reply.status;
    }};
  }
  return {directory,connect,got,sources};
}

const anchor = {position:[1,2,3],quaternion:[0,0,0,1]};
const view = {position:[0,0,10],target:[0,0,0],up:[0,1,0]};
const v2 = (seq,kind,extra) => sample(seq,kind,{v:2,...extra});
test('only a successful v2 take returns the drawn pose and view',local,async t=>{
  const {connect,got}=await setup(t,row=>{
    if (row.kind === 'take' && row.v === 2) return {status:'anchored',caseId:'private',
      anchor:{...anchor,instrument:'private'},view:{...view,heightPx:800}};
    if (row.action) return row.action === 'extract' ? 'ineligible' : 'control';
    return {take:'anchored',sample:'steered',end:'ended'}[row.kind];
  });
  const peer=await connect('right');
  assert.equal(await peer.send(sample(1,'take')),'anchored');
  const take=v2(2,'take',{frame:'desk',scale:3,speedMmPerSecond:15});
  assert.deepEqual(await peer.request(take),{seq:2,status:'anchored',anchor,view});
  assert.deepEqual(got[1],{...take,slot:'right',source:got[0].source,mapping:'direct',
    tMs:take.epochMs-got[0].epochMs});
  assert.equal(await peer.send(v2(3,'sample',{action:'take'})),'control');
  assert.equal(await peer.send(v2(4,'sample',{action:'release'})),'control');
  assert.equal(await peer.send(v2(5,'sample',{action:'extract'})),'ineligible');
  assert.equal(await peer.send(v2(6,'sample',{active:true})),'steered');
  assert.equal(await peer.send(v2(7,'end')),'ended');
  assert.equal(got[2].action,'take');
  assert.equal(got[3].action,'release');
  assert.equal(got[4].action,'extract');
});

test('v2 rejects misplaced options, non-neutral actions and invalid scales',local,async t=>{
  const {connect,got}=await setup(t);
  for (const extra of [{speedMmPerSecond:10},{speedMmPerSecond:60},{steeringRevision:1},
      {steeringRevision:3},{steeringRevision:'2'},{steeringRevision:2,speedMmPerSecond:20},
      {frame:'screen'},{frame:null},{scale:1},
      {frame:'ras',scale:2},{frame:'desk',scale:0.9},{frame:'desk',scale:5.1},
      {frame:'desk',scale:'3'},{action:'release'},{mapping:'direct'},{slot:'right'}]) {
    const peer=await connect('right');
    assert.equal(await peer.send(v2(1,'take',extra)),'closed');
  }
  for (const extra of [{speedMmPerSecond:5},{steeringRevision:2},{frame:'desk'},{scale:2},{action:'press'},
      {active:true,action:'take'},{kind:'end',action:'take'}]) {
    const peer=await connect('left');
    assert.equal(await peer.send(v2(1,'sample',extra)),'closed');
  }
  for (const extra of [{speedMmPerSecond:15},{steeringRevision:2,kind:'take'},{frame:'desk'},{action:'take'}]) {
    const peer=await connect('left');
    assert.equal(await peer.send(sample(1,'sample',extra)),'closed');
  }
  assert.equal(got.length,0);
});

test('steering revision is opt-in per take and the reference path preserves explicit slower speeds',local,async t=>{
  const paths=process.env.RESECTIONLAB_REFERENCE_PATHS;
  t.after(()=>{
    if (paths===undefined) delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    else process.env.RESECTIONLAB_REFERENCE_PATHS=paths;
  });
  process.env.RESECTIONLAB_REFERENCE_PATHS='native-steering-10';
  const {connect,got}=await setup(t,()=>({status:'anchored',anchor,view}));
  const peer=await connect('right');
  const take = async (seq,options) => {
    assert.equal((await peer.request(v2(seq,'take',options))).status,'anchored');
    return [got.at(-1).steeringRevision,got.at(-1).speedMmPerSecond];
  };
  assert.deepEqual(await take(1,{steeringRevision:2}),[2,60]);
  assert.deepEqual(await take(2,{steeringRevision:2,speedMmPerSecond:5}),[2,5]);
  assert.deepEqual(await take(3,{speedMmPerSecond:15}),[undefined,15]);
  process.env.RESECTIONLAB_REFERENCE_PATHS='other, native-steering-1 ';
  assert.deepEqual(await take(4,{steeringRevision:2,speedMmPerSecond:60}),[undefined,15]);
  assert.deepEqual(await take(5,{steeringRevision:2,speedMmPerSecond:5}),[undefined,5]);
  assert.deepEqual(await take(6,{steeringRevision:2}),[undefined,15]);
});

test('a mismatched version or malformed anchor stops the v2 owner',local,async t=>{
  const {connect,got}=await setup(t,row=>row.kind === 'end' ? 'ended' :
    {status:'anchored',anchor,view:row.slot==='right'?view:{...view,up:[0,0]}});
  const right=await connect('right');
  assert.equal((await right.request(v2(1,'take'))).status,'anchored');
  assert.equal(await right.send(sample(2)),'closed');
  const left=await connect('left');
  assert.equal(await left.send(v2(1,'take')),'closed');
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(got.map(row=>[row.v,row.kind]),[[2,'take'],[2,'end'],[2,'take'],[2,'end']]);
});

test('preload sends only matched synchronous receipt fields and preserves acquisition time',async()=>{
  const page = new EventTarget(), replies=[];
  let receive,preview;
  const ipcRenderer = {
    on(name,handler) {
      if(name==='research:hands-frame')return;
      if(name==='research:hands-preview'){preview=handler;return;}
      assert.equal(name,'research:hand-sample'); receive=handler;
    },
    send(name,id,reply) { assert.equal(name,'research:hand-receipt'); replies.push([id,reply]); }
  };
  const preload=await fs.readFile(path.join(__dirname,'preload.cjs'),'utf8');
  vm.runInNewContext(preload,{process:{argv:['--rl-hand-sources']},window:page,CustomEvent,performance,
    require:()=>({ipcRenderer,contextBridge:{exposeInMainWorld(){}}})});
  page.addEventListener('sandbox-hand-sample',({detail})=>{
    assert.equal(detail.inputAt,100);
    assert.equal(detail.epochMs,undefined);
    const status=detail.kind==='take'?'anchored':'steered';
    page.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{...detail,...anchor,status,
      view:{...view,heightPx:800},caseId:'private'}}));
    page.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{...detail,seq:99,status:'jump'}}));
  });
  const row={slot:'right',source:'A',epochMs:performance.timeOrigin+100};
  let shown;
  page.addEventListener('sandbox-hands-preview',e=>{shown=e.detail;});
  preview(null,{step:'desk'});
  assert.equal(shown.step,'desk');
  assert.equal(replies.length,0);
  receive(null,1,{...sample(1,'take'),...row});
  receive(null,2,{...v2(2,'take'),...row});
  receive(null,3,{...v2(3,'sample'),...row});
  assert.deepEqual(structuredClone(replies),[[1,'anchored'],[2,{status:'anchored',anchor,view}],[3,'steered']]);
});

test('local clock corrections preserve fresh, stale and future acquisitions across the IPC queue',async()=>{
  const page=new EventTarget(), handlers=new Map(), sent=[];
  const ipcRenderer={on:(name,fn)=>handlers.set(name,fn),send(){},
    invoke:(name,args)=>sent.push([name,args.inputEpochMs])};
  const origin=1_700_000_000_000;
  let api,pose,frame,step=0,now=1000.5;
  const preload=await fs.readFile(path.join(__dirname,'preload.cjs'),'utf8');
  vm.runInNewContext(preload,{
    process:{argv:['--rl-hand-sources','--rl-episode-stream']},window:page,CustomEvent,
    performance:{timeOrigin:origin,now:()=>now},Date:{now:()=>Math.floor(origin+step+now)},
    require:()=>({ipcRenderer,contextBridge:{exposeInMainWorld(_name,value){api=value;}}})
  });
  page.addEventListener('sandbox-hand-sample',e=>{pose=e.detail;});
  page.addEventListener('sandbox-hands',e=>{frame=e.detail;});
  for(step of [0,163,-164,0])for(const age of [20,121,-5]){
    const epochMs=origin+now+step-age;
    handlers.get('research:hand-sample')(null,1,{...v2(1,'take'),epochMs});
    handlers.get('research:hands-frame')(null,{epochMs});
    assert.equal(frame.epochMs,epochMs);
    assert.equal(now-frame.acquisitionAt,age);
    assert.equal(now-pose.inputAt,age);
    now+=35;
    api.episodeInput({inputEpochMs:origin+pose.inputAt});
    assert.deepEqual(sent.at(-1),['research:episodeInput',epochMs]);
  }
});

test('two private sockets preserve clock, tool, power and independent source lifetimes',local,async t=>{
  const {directory,connect,got,sources}=await setup(t);
  assert.equal((await fs.stat(directory)).mode & 0o777, 0o700);
  await assert.rejects(openHandSources(directory,()=>{}),{code:'EEXIST'});
  const a=await connect('left'), b=await connect('right');
  assert.equal(await a.send(sample(1,'take')),'anchored');
  assert.equal(await b.send(sample(1,'take')),'anchored');
  assert.notEqual(got[0].source,got[1].source);
  assert.deepEqual(got.map(r=>[r.slot,r.mapping,r.tMs]),[['left','direct',0],['right','direct',0]]);
  const input=sample(2,'sample',{active:true,jawOpeningMm:1.2});
  assert.equal(await b.send(input),'steered');
  assert.equal(got.at(-1).epochMs,input.epochMs);
  assert.equal(got.at(-1).jawOpeningMm,1.2);
  assert.equal(got.at(-1).active,true);
  const c=await connect('left');
  assert.equal(await c.send(sample(1,'sample',{active:true})),'not-owner');
  const closed=once(a.socket,'close');
  assert.equal(await c.send(sample(2,'take',{position:[-500,0,0]})),'anchored');
  await closed;
  assert.equal(got.filter(r=>r.kind==='end').length,0);
  const old=got.at(-1).source;
  c.socket.destroy();
  assert.equal(await b.send(sample(3)),'steered');
  assert.equal(await b.send(sample(4,'end')),'ended');
  sources.interrupt();
  await new Promise(r=>setImmediate(r));
  assert.deepEqual(got.filter(r=>r.kind==='end').map(r=>r.source).sort(),[old,got[1].source].sort());
});

test('an expired packet ends only its own source and permits a fresh neutral origin',local,async t=>{
  const {connect,got}=await setup(t);
  const peer=await connect('right');
  assert.equal(await peer.send(sample(1,'take')),'anchored');
  await new Promise(r=>setTimeout(r,145));
  assert.equal(await peer.send(sample(2,'sample',{active:true,epochMs:Date.now()-130})),'gap');
  assert.equal(await peer.send(sample(3,'sample',{active:true})),'not-owner');
  assert.equal(await peer.send(sample(4,'take')),'anchored');
  assert.deepEqual(got.map(r=>r.kind),['take','end','take']);
});

test('a fresh Unix acquisition is independent of the process clock origin',local,async t=>{
  const {connect,got}=await setup(t);
  const peer=await connect('left'), wall=Date.now();
  // Compare the same measured sample twice without waiting for the clock.
  t.mock.method(Date,'now',()=>wall);
  t.mock.method(performance,'now',()=>wall-performance.timeOrigin-4);
  assert.equal(await peer.send(sample(1,'take',{epochMs:wall})),'anchored');
  assert.equal(await peer.send(sample(2,'sample',{epochMs:wall+1,active:true})),'steered');
  assert.equal(await peer.send(sample(3,'sample',{epochMs:wall+2,active:true})),'gap');
  assert.deepEqual(got.map(r=>[r.kind,r.epochMs]),[['take',wall],['sample',wall+1],['end',wall+1]]);
});

test('an implausible end timestamp cannot leave an active owner without a stop',local,async t=>{
  const {connect,got}=await setup(t);
  const peer=await connect('right'), wall=Date.now();
  t.mock.method(Date,'now',()=>wall);
  assert.equal(await peer.send(sample(1,'take')),'anchored');
  assert.equal(await peer.send(sample(2,'sample',{active:true})),'steered');
  assert.equal(await peer.send(sample(3,'end',{epochMs:wall+60000})),'ended');
  assert.deepEqual(got.map(r=>[r.kind,r.seq,r.epochMs]),[['take',1,wall],['sample',2,wall],['end',3,wall]]);
});

test('a delivered sample keeps its age and cannot refresh an expired pose',local,async t=>{
  const {connect,got}=await setup(t);
  const wall=Date.now();
  t.mock.method(Date,'now',()=>wall);
  const peer=await connect('left');
  assert.equal(await peer.send(sample(1,'take',{epochMs:wall-121})),'gap');
  assert.equal(await peer.send(sample(2,'take',{epochMs:wall-120})),'anchored');
  assert.equal(got[0].epochMs,wall-120);
});

test('invalid frames, source injection and a non-neutral transfer never become goals',local,async t=>{
  const {connect,got}=await setup(t);
  for (const extra of [{slot:'left'},{source:'hardware'},{kind:'seek'},{active:true},{jawOpeningMm:1},
                       {seq:0},{position:[0,null,1]},{quaternion:[0,0,0,0]},{action:'take'},{mapping:'return'}]) {
    const c=await connect('right');
    assert.equal(await c.send(sample(1,'take',extra)),'closed');
  }
  for (const bad of ['x'.repeat(1025),'bad\n']) {
    const c=await connect('right'), closed=once(c.socket,'close');
    c.socket.write(bad);
    await closed;
  }
  assert.equal(got.length,0);
  const valid=await connect('right');
  assert.equal(await valid.send(sample(1,'take')),'anchored');
  assert.equal(await valid.send(sample(1)),'closed');
  assert.deepEqual(got.map(r=>r.kind),['take','end']);
});

test('a stalled receiver cannot build up a stream of old commands or block its mate',local,async t=>{
  let unblock;
  const wait=new Promise(resolve=>{unblock=resolve;});
  const {connect,got}=await setup(t,r=>r.slot==='left'?wait:'anchored');
  const a=await connect('left'),b=await connect('right');
  a.socket.write(JSON.stringify(sample(1,'take'))+'\n');
  assert.equal(await b.send(sample(1,'take')),'anchored');
  const closed=once(a.socket,'close');
  a.socket.write(Array.from({length:16},(_,i)=>JSON.stringify(sample(i+2,'sample',{active:true}))+'\n').join(''));
  await closed;
  unblock('anchored');
  await new Promise(r=>setImmediate(r));
  assert.ok(!got.some(r=>r.active));
  assert.equal(got.filter(r=>r.kind==='end'&&r.slot==='left').length,1);
});

test('generated Hands takes default to fast steering without changing undeclared inputs',()=>{
  const {handsSteering,resolveSteering}=require('./sandbox-hand-sources.cjs');
  assert.equal(handsSteering(['--hands'],''),2);
  assert.equal(handsSteering(['--hands','--steering-1'],''),1);
  assert.equal(handsSteering(['--hands','--steering-2'],'other, native-steering-1 '),1);
  assert.equal(handsSteering(['--sandbox'],''),1);
  const old={kind:'take',speedMmPerSecond:15};
  assert.equal(resolveSteering(old),false);
  assert.deepEqual(old,{kind:'take',speedMmPerSecond:15});
});
