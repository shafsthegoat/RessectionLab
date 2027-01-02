import assert from 'node:assert/strict';
import test from 'node:test';
import {DrawnHandFeedback,handReading} from '../src/hands-feedback.ts';

const hand=(x,extra={})=>({instrument:'scalpel',inserted:true,position:[x,0,0],...extra});
const pose=(quantum,x,lagS=0,extra={})=>({loopId:'run',quantum,lagS,slots:{right:hand(x,extra)}});
const frame=poseRevision=>({poseStateId:'episode:run:'+poseRevision,poseRevision,
  slots:{right:{instrument:'scalpel',visible:true}}});

test('a sent target never proves following, and a newer received pose never labels an older drawing',()=>{
  const f=new DrawnHandFeedback();
  f.targets.right=[1,0,0];
  f.accept(pose(1,0));f.accept(pose(2,.4));f.accept(pose(3,.4));f.accept(pose(4,.45,.1));
  function state(n,fresh=true){
    f.draw(frame(n),'right','scalpel',fresh);
    return f.readings.right.state;
  }
  assert.equal(state(0),'Waiting');
  assert.equal(state(1),'Waiting');
  assert.equal(state(2),'Following');
  assert.equal(state(3),'Still');
  assert.equal(state(3,false),'Tracking lost');
  assert.equal(state(4),'Delayed');
  f.accept(pose(5,.45,0,{inserted:false}));
  assert.equal(state(5,false),'Withdrawn');
  f.draw({...frame(5),poseStateId:'episode:unrelated:5'},'right','scalpel',true);
  assert.equal(f.readings.right.state,'Waiting');
  f.draw(frame(5),'right','forceps',true);
  assert.equal(f.readings.right.state,'Waiting');
});

test('label only the drawn load and recent real removals on the correct hand',()=>{
  const f=new DrawnHandFeedback();
  f.targets.right=[3,0,0];
  f.cut('right',7);
  const state=(rev,extra={})=>{
    f.accept(pose(rev,1,0,extra));f.draw(frame(rev),'right','scalpel',true);
    return f.readings.right.state;
  };
  assert.equal(state(2),'Apart');
  assert.equal(state(3,{contactLimited:true}),'Held by tissue');
  assert.equal(state(4,{contact:true,reactionN:8}),'Held by tissue');
  assert.equal(state(5,{contactLimited:true,instrumentTip:'tool'}),'Blocked by tool');
  assert.equal(state(6,{contact:true}),'Apart');
  assert.equal(state(7),'Cutting');
  assert.equal(state(14),'Cutting');
  assert.equal(state(15),'Apart');
  assert.equal(state(1),'Waiting');
});

test('a picture behind the engine still says Cutting while the engine cuts on',()=>{
  const f=new DrawnHandFeedback(),held={contactLimited:true};
  f.targets.right=[3,0,0];
  for(let rev=1;rev<=60;rev++)f.accept(pose(rev,1,0,held));
  for(let rev=10;rev<=60;rev++)f.cut('right',rev);     // the engine is at 60
  const state=rev=>{f.draw(frame(rev),'right','scalpel',true);return f.readings.right.state;};
  assert.equal(state(40),'Cutting','20 ticks behind the newest cut');
  assert.equal(state(9),'Held by tissue','before the first cut');
  f.clear('right');
  f.targets.right=[3,0,0];
  assert.equal(state(41),'Held by tissue');
});

test('distance alone and motion away from the pen cannot show following',()=>{
  const read=(prev,x,target)=>handReading(hand(x),hand(prev),target==null?undefined:[target,0,0],true,4,0).state;
  assert.equal(read(0,0,.01),'Still');
  assert.equal(read(0,.1,0),'Moving');
  assert.equal(read(0,.1,null),'Moving');
  assert.equal(read(0,.1,1.1),'Following');
  assert.equal(read(0,.1,1.11),'Apart');
});
