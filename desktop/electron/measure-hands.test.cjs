'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {summarize,installMeter} = require('./measure-hands.cjs');
const vm = require('node:vm');

test('frame events require the matching GPU completion and an engine episode', () => {
  const listeners = {};
  const window = {};
  vm.runInNewContext('('+installMeter+')()', {window,performance:{timeOrigin:100},
    document:{addEventListener:(event,fn)=>listeners[event]=fn}});
  const gpu = (serial,completed=true)=>listeners['anatomy-gpu']({detail:{serial,completed,completionAt:12}});
  for (const serial of [1,2,3])
    listeners['anatomy-frame']({detail:{serial,engineFrame:{poseStateId:'episode:active:1',poseRevision:1},bothHandsEpochMs:106}});
  gpu(1,false); gpu(2); gpu(2); gpu(4);
  assert.deepEqual(JSON.parse(JSON.stringify(window.__handsCompletedFrames())),[['active',1,106,112]]);
  assert.equal(window.__handsCompletedFrames().length,0);
});

test('the whole native tick population and unique two-hand observations own the budget', () => {
  const meta={sceneDigest:'scene',episodeId:'active',stats:{ticks:3,wallSeconds:2},log:[]};
  const log={episodeId:'active',ticks:3,tickMs:[3,1,2]};
  const trace=[{at:100,sumMiB:null},{at:500,sumMiB:301},{at:600,sumMiB:123},
    {frames:[['another',1,0,0],['active',1,1,100],['active',1,1,120],
             ['active',2,null,140],['active',3,2,1100]]}];
  const read = (m=meta, t=log,b='baseline')=>summarize(m,t,trace,b,1);
  const run=read();
  assert.equal(run.engineHz,3);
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
