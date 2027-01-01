'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {summarize,installMeter} = require('./measure-hands.cjs');
const vm = require('node:vm');
const {workload} = require('./hands-workload.cjs');
const {readHandFile} = require('./sandbox-hand-stream.cjs');

test('H1 repeats the same desk packets, a 10 mm draw, a 20 s hold and a 170 ms gap', () => {
  for(const fast of [false,true]){
    const {packets,phases}=workload(fast);
    assert.deepEqual(workload(fast).packets,packets);
    const {rows}=readHandFile(packets.map(r=>JSON.stringify(r)).join('\n'));
    const mark=name=>phases.find(p=>p.name===name);
    const start=rows[mark('draw1').seq-2],end=rows[mark('press').seq-2];
    assert.ok(Math.abs(Math.hypot(...end.position.slice(0,2).map((v,i)=>v-start.position[i]))/3-10)<.01);
    assert.equal(rows[mark('hold').seq-2].position[2],1);
    assert.ok(rows.every(r=>!r.position || r.position[2]>=0));
    assert.equal(mark('gap').t-mark('hold').t,20000);
    assert.equal(mark('reacquire').t-mark('gap').t,170);
    assert.equal(rows.filter(r=>r.kind==='take').length,3);
    assert.equal(rows.at(-1).kind,'end');
  }
});

test('frame events require the matching GPU completion and an engine episode', () => {
  const listeners = {};
  const window = {addEventListener:(event,fn)=>listeners[event]=fn};
  vm.runInNewContext('('+installMeter+')()', {window,performance:{timeOrigin:100},
    document:{querySelectorAll:()=>[{dataset:{handSlot:'right',handState:'Cutting'}}],addEventListener:(event,fn)=>listeners[event]=fn}});
  const gpu = (serial,completed=true)=>listeners['anatomy-gpu']({detail:{serial,completed,completionAt:12}});
  for (const serial of [1,2,3])
    listeners['anatomy-frame']({detail:{serial,engineFrame:{poseStateId:'episode:active:1',poseRevision:1},bothHandsEpochMs:106}});
  gpu(1,false); gpu(2); gpu(2); gpu(4);
  assert.deepEqual(JSON.parse(JSON.stringify(window.__handsCompletedFrames())),[['active',1,106,112,null,{right:'Cutting'}]]);
  listeners['sandbox-hands']({detail:{epochMs:108}});
  assert.deepEqual([...window.__handsObservations()],[108]);
  assert.equal(window.__handsCompletedFrames().length,0);
});

test('the whole native tick population and unique two-hand observations own the budget', () => {
  const meta={sceneDigest:'scene',episodeId:'active',stats:{ticks:3,wallSeconds:2},log:[]};
  const log={episodeId:'active',ticks:3,tickMs:[3,1,2]};
  const trace=[{at:100,sumMiB:null},{at:500,sumMiB:301},{at:600,sumMiB:123},
    {observations:[50,101,101,130,133,134,1200]},
    {episodeId:'active',responseMs:{p95:72},measured:5},
    {frames:[['another',1,0,0],['active',1,1,100,'pose1'],['active',1,1,120,'pose1'],
             ['active',2,null,140,'pose1'],['active',3,2,1100,'pose2']]}];
  const families={episodeId:'active',ticks:log.tickMs.map((tickMs,i)=>({revision:i+1,tickMs,activeWall:i/40}))};
  const read = (m=meta, t=log,b='baseline')=>summarize(m,t,trace,b,1,families);
  const run=read();
  assert.equal('engineHz' in run,false);
  assert.equal(run.physicsHz,40);
  assert.equal(run.completedFps,3);
  assert.equal(run.drawnPoseHz,2);
  assert.equal(run.trackerHz,4);
  assert.equal(run.inputToDrawP95Ms,72);
  assert.equal(run.inputToDrawSamples,5);
  assert.equal(summarize(meta,log,[],'baseline',1).physicsHz,null);
  assert.throws(()=>summarize(meta,log,trace,'baseline',1,{...families,ticks:[]}),/Family trace/);
  assert.equal(run.overlayHz,2);
  assert.equal(run.durationS,1);
  assert.equal(run.tickP95Ms,2.9);
  assert.equal(run.peakMiB,301);
  assert.notEqual(run.caseId,read(meta,log,'another').caseId);
  assert.equal(read({...meta,log:[[1,2,{command:'pause'}]]}).durationS,null);
  assert.equal(read(meta,{...log,tickMs:null}).tickP95Ms,null);
  assert.throws(()=>read(meta,{...log,tickMs:[1]}),/Tick trace/);
  assert.throws(()=>read({...meta,log:[[1,1,{goal:{parameters:{poseSampleRevision:2,steeringRevision:2}}}]]}),/revision/);
});
