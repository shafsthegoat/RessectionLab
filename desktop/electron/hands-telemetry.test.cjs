'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const net = require('node:net');
const {once} = require('node:events');
const {openHandSources} = require('./sandbox-hand-sources.cjs');
const {validControl, validFrame} = require('./hands-telemetry.cjs');
const frame = () => ({v:1,epochMs:Date.now(),camera:'Test',cameras:['Test'],fps:30,inferenceMs:7,
  scale:3,recording:false,replaying:false,calibration:{step:'check',state:'passed',message:'Ready'},
  hands:[{slot:'left',confidence:.5,landmarks:Array.from({length:21},()=>[10,15,7])}],pens:{}});
test('status is geometry only, controls have an independent narrow schema',()=>{
  assert(validFrame(frame()));
  for(const bad of [{action:'take'},{hands:[{...frame().hands[0],landmarks:[]}]},{camera:3},
    {pens:{left:{position:[0,0,0],quaternion:[0,0,0,0],pen:'A'}}},
    {calibration:{...frame().calibration,checkMm:null}}])assert(!validFrame({...frame(),...bad}));
  assert(validControl({kind:'singlePen'}));
  assert(validControl({kind:'addPen'}));
  assert(!validControl({kind:'addPen',pen:'A'}));
  assert(!validControl({kind:'singlePen',pen:'B'}));
  assert(validControl({kind:'calibrate',step:'desk'}));
  assert(validControl({kind:'apply',slot:'right',enabled:false}));
  for(const c of [{kind:'bring'},{kind:'scale',scale:6},{kind:'record',enabled:true,path:'/tmp'},
    {kind:'apply',slot:'right',enabled:1}])assert(!validControl(c));
});
test('one tracker receives controls, malformed geometry disconnects and stops motion',
  {skip:process.platform==='win32',timeout:5000},async t=>{
    const parent=await fs.mkdtemp('/tmp/rl-tele-'), dir=path.join(parent,'test');
    const controls=[], rows=[], frames=[];
    const sources=await openHandSources(dir,r=>{rows.push(r);return r.kind==='take'?'anchored':'ended';},r=>frames.push(r));
    const tracker=net.connect(path.join(dir,'hands.sock')),left=net.connect(path.join(dir,'left.sock'));
    t.after(async()=>{left.destroy();tracker.destroy();await sources.close();await fs.rmdir(parent);});
    await Promise.all([once(tracker,'connect'),once(left,'connect')]);
    tracker.on('data',s=>controls.push(JSON.parse(s)));
    left.write(JSON.stringify({v:1,kind:'take',seq:1,epochMs:Date.now(),position:[1,2,3],quaternion:[0,0,0,1],
      active:false,jawOpeningMm:null})+'\n');
    await once(left,'data');
    const row=frame(), cmd={kind:'scale',scale:2};
    tracker.write(JSON.stringify({...row,epochMs:row.epochMs-1000})+'\n'+JSON.stringify(row)+'\n');
    sources.control(cmd);
    await new Promise(r=>setTimeout(r,40));
    assert.deepEqual(frames,[row]);assert.deepEqual(controls,[cmd]);
    const stopped=once(left,'close');
    tracker.write('{"kind":"apply"}\n');
    await stopped;
    assert.deepEqual(rows.map(r=>r.kind),['take','end']);
    assert.equal(frames.at(-1),null);
  });

test('the tracker gets only the native jaw range for that hand',()=>{
  for(const maxMm of [null,12,8]) assert(validControl({kind:'jaw',slot:'left',maxMm}));
  for(const maxMm of [0,-1,NaN,100]) assert(!validControl({kind:'jaw',slot:'right',maxMm}));
  assert(!validControl({kind:'jaw',slot:'left',maxMm:12,instrument:'forceps'}));
});

test('interrupt during a pending frame allows a fresh tracker to publish',async t=>{
  const frames=[];
  const channel=require('./hands-telemetry.cjs').telemetry(r=>frames.push(r),()=>{});
  const connect=()=>{
    const socket=new net.Socket();
    channel.server.emit('connection',socket);
    return socket;
  };
  t.after(()=>channel.interrupt());
  connect().emit('data',JSON.stringify(frame())+'\n');
  channel.interrupt();
  const fresh={...frame(),fps:25};
  connect().emit('data',JSON.stringify(fresh)+'\n');
  await new Promise(resolve=>setTimeout(resolve,40));
  assert.deepEqual(frames,[null,fresh]);
});

test('blur clutches and disconnects tools while retaining calibration telemetry',
  {skip:process.platform==='win32',timeout:5000},async t=>{
    const parent=await fs.mkdtemp('/tmp/rl-tele-'), dir=path.join(parent,'test');
    const frames=[];
    const sources=await openHandSources(dir,()=> 'anchored',r=>frames.push(r));
    const tracker=net.connect(path.join(dir,'hands.sock')),right=net.connect(path.join(dir,'right.sock'));
    t.after(async()=>{right.destroy();tracker.destroy();await sources.close();await fs.rmdir(parent);});
    await Promise.all([once(tracker,'connect'),once(right,'connect')]);
    const control=once(tracker,'data'), closed=once(right,'close');
    sources.blur();
    await closed;
    assert.deepEqual(JSON.parse((await control)[0]),{kind:'clutch',enabled:true});
    const next=frame();
    tracker.write(JSON.stringify(next)+'\n');
    await new Promise(resolve=>setTimeout(resolve,40));
    assert.deepEqual(frames,[next]);
  });

test('only bounded pen target feedback is accepted during calibration',()=>{
  const touch={pen:'A',index:0,phase:'hold',progress:.5,cached:false};
  const accepts=changes=>validFrame({...frame(),calibration:{
    step:'tips',state:'busy',message:'Hold.',touch:{...touch,...changes}}});
  assert(accepts({}));
  assert(accepts({cached:true,index:1}));
  assert(accepts({phase:'pivot'}));
  assert(!accepts({phase:'pivot',index:1}));
  for(const bad of [{index:2},{done:[0,0]},{phase:'invalid'},{phase:'retry'},{progress:2},{cached:true},{pen:'C'},{frame:'raw'}]){
    assert(!accepts(bad));
  }
});

test('preview stays off control and telemetry lanes, stale cross commands are rejected',()=>{
  const {validPreview}=require('./hands-preview.cjs');
  const touch={pen:'B',index:1,progress:0,cached:false,phase:'retry'};
  const row={...frame(),calibration:{step:'tips',state:'busy',message:'Lift the tip',touch}};
  assert(validFrame(row));
  assert(!validFrame({...row,jpeg:'raw'}));
  assert(!validFrame({...row,calibration:{...row.calibration,touch:{...touch,spreadMm:[1,NaN,3,4]}}}));
  assert(!validControl({kind:'retouch',pen:'A',index:1}));
  for(const bad of [{pen:'A',index:5},{pen:'A',index:1.2},{pen:'X',index:1},{pen:'B',index:1,jpeg:'x'}])
    assert(!validControl({kind:'retouch',...bad}));
  const p={step:'tips',epochMs:Date.now(),jpeg:'/9j/AAAA'};
  assert(!validPreview(p));
  assert(!validPreview({...p,delta:[NaN,0,1]}));
  assert(!validPreview({...p,jpeg:'data:text/html,hello'}));
});
