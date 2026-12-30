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
