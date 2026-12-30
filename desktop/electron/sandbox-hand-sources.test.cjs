'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const net = require('node:net');
const path = require('node:path');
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
    return {socket, async send(row) {
      socket.write(JSON.stringify(row)+'\n');
      const {done,value} = await lines.next();
      if (done) return 'closed';
      const reply = JSON.parse(value);
      assert.deepEqual(Object.keys(reply),['seq','status']);
      assert.equal(reply.seq,row.seq);
      return reply.status;
    }};
  }
  return {directory,connect,got,sources};
}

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
