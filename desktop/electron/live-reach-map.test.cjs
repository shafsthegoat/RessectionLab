'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {expectedAt,firstMatches,matchStop,confirmTouch} = require('./live-reach-map.cjs');
const map = {targets:{ras:[[3,4,5],[4,5,6],[7,8,9],[8,9,9]], retainedSamples:[64,64,20,0]},
  structures:[{name:'Vein'}], variants:[{}, {mm:-1}], directions:[{limits:[[0,1,-1,0]],
    classification:'RSBB', shortMm:[null,6,4,null], firstFlip:[0,1,0,0]}]};
const pose = {inserted:true, instrument:'cusa', active:false, distMm:.4, contact:true, contactLimited:true, stiffForceN:0,
  softReactionN:.1, stopTip:null, stopShaft:null, touches:[]};

test('a yielding contact can reach. A stiff stop or missing force cannot be reported as reach',()=>{
  const free=expectedAt(map,0,0);
  assert.ok(matchStop(free,pose,2));
  for(const changes of [{active:true},{active:undefined},{stiffForceN:undefined},{stiffForceN:1},{stopTip:'vein'},
                        {stopShaft:undefined},{distMm:2.1},{distMm:null}])
    assert.equal(matchStop(free,{...pose,...changes},2),false);
  assert.throws(()=>expectedAt(map,0,3));
  assert.throws(()=>expectedAt({...map,structures:[]},0,1));
});
test('a named near vessel needs the matching physical stop, part, load, and distance',()=>{
  const blocked=expectedAt(map,0,1);
  const facts={...pose,distMm:5.84,stopTip:'vein',stiffForceN:8,touches:[{what:'Vein',part:'tip'}]};
  assert.equal(blocked.firstChange.mm,-1);
  assert.ok(matchStop(blocked,facts,2));
  for(const changes of [{stiffForceN:0},{stopTip:'bone'},{stopTip:null},{distMm:4.5},{touches:[{what:'Vein',part:'shaft'}]}])
    assert.equal(matchStop(blocked,{...facts,...changes},2),false);
  assert.ok(matchStop(expectedAt(map,0,2),{...facts,stopTip:null,stopShaft:'vein',distMm:4.3,touches:[{what:'Vein',part:'shaft'}]},2));
});

test('the first hard contact must agree even if more pushes would find the requested point',()=>{
  const free=expectedAt(map,0,0), blocked=expectedAt(map,0,1);
  const first={contact:true,stopTip:'vein',stopShaft:null,stiffForceN:null,dist:6.1};
  const loaded={...pose,stopTip:'vein',stiffForceN:1};
  const reached={end:'arrived',trace:[]}, hit={end:'first stiff contact',trace:[first]};
  assert.ok(firstMatches(free,reached,pose));
  assert.ok(firstMatches(blocked,hit,loaded));
  assert.ok(!firstMatches(free,hit,loaded));
  assert.ok(!firstMatches(blocked,reached,pose));
  for(const overrides of [{stopTip:'bone'},{contact:false},{dist:2},{stopTip:null,stopShaft:'vein'}])
    assert.ok(!firstMatches(blocked,{...hit,trace:[{...first,...overrides}]},loaded));
  for(const overrides of [{stiffForceN:null},{stiffForceN:0},{stopTip:'bone'},{stopTip:null,stopShaft:'vein'}])
    assert.ok(!firstMatches(blocked,hit,{...loaded,...overrides}));
});

test('only the same inactive, unloaded contact can receive a confirmation press',()=>{
  const touch={...pose,stopTip:'vein'}, hit={end:'first stiff contact',trace:[touch]};
  assert.ok(confirmTouch(hit,touch));
  for(const change of [{stiffForceN:null},{stiffForceN:1},{active:true},{contact:false},{stopTip:'bone'},{stopShaft:'vein'},{inserted:false}])
    assert.ok(!confirmTouch(hit,{...touch,...change}));
  assert.ok(!confirmTouch({...hit,end:'arrived'},touch));
});
