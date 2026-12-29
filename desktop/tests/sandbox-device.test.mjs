import test from 'node:test';
import assert from 'node:assert/strict';
import {bench} from './hand-bench.mjs';

async function open() {
  const b=await bench(), receipts=[], anchors=[];
  const slots=Object.fromEntries(['left','right'].map(slot=>[slot,{...b.c().view.slots[slot],visible:true}]));
  document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{slots}}}));
  window.addEventListener('sandbox-hand-receipt',e=>receipts.push(e.detail));
  window.addEventListener('sandbox-hand-anchor',e=>anchors.push(e.detail));
  let seq=0;
  const send=(slot,x,extra={})=>{
    const row={v:1,slot,source:'test',seq:++seq,tMs:seq*20,inputAt:performance.now(),active:false,jawOpeningMm:null,
      ...(x==null?{kind:'take'}:{kind:'sample',position:[x,0,0],quaternion:[0,0,0,1]}),...extra};
    window.dispatchEvent(new CustomEvent('sandbox-hand-sample',{detail:row}));
    return receipts.at(-1);
  };
  return {b,send,receipts,anchors};
}

test('two unselected sources share a sample clock and can activate independently, with analog jaws and tool roll',async()=>{
  const {b,send,anchors}=await open();
  try {
    send('left');send('right');
    assert.equal(anchors.length,2);
    const inputAt=performance.now(),q=[0,0,Math.sin(.03),Math.cos(.03)];
    send('left',.4,{inputAt,active:true,quaternion:q});send('right',-.3,{inputAt,jawOpeningMm:.73});
    await b.settle();
    assert.equal(b.goals('left','move').at(-1).apply,true);
    assert.deepEqual(b.goals('left','move').at(-1).pose.quaternion,q);
    assert.deepEqual(b.jaws('right'),[.73]);
    assert.equal(b.goals('right','move').at(-1).parameters.jawMotionRevision,1);
    assert.equal(b.goals('right','move').at(-1).apply,false);
    send('left',0,{kind:'end'});await b.settle();
    assert.equal(b.said('left').at(-1),'cancel');
    assert.equal(b.said('right').at(-1),'move');
  } finally {b.close();}
});

test('takeover, malformed and stale packets, contact, manual and engine interruptions isolate the streams',async()=>{
  const {b,send}=await open();
  try {
    assert.equal(send('right',1,{quaternion:[0,0,0,0]}).status,'invalid');
    assert.equal(send('left',1,{position:[0,0,NaN]}).status,'invalid');
    assert.equal(send('left',null,{speedMmPerSecond:16}).status,'invalid');
    send('right');send('left');send('right',1);send('left',-.2);
    b.pose({right:{position:[.3,0,0]}});
    send('right',null,{source:'other'});
    assert.equal(send('right',1).status,'not-owner');
    send('right',.4,{source:'other'});
    assert.equal(send('right',5,{source:'other'}).status,'jump');
    assert.equal(send('right',.5,{source:'other'}).status,'not-owner');
    assert.equal(b.said('left').at(-1),'move');
    send('right');send('right',.2);
    await b.settle();await b.refuse('right');
    assert.equal(send('right',.3).status,'not-owner');
    assert.equal(b.said('left').at(-1),'move');
    send('right');send('right',.2);
    b.down('KeyS');b.tick();await b.settle();
    assert.equal(send('right',.3).status,'not-owner');
    b.up('KeyS');b.down('Escape');
    assert.equal(send('left',-.1).status,'not-owner');
  } finally {b.close();}
});

test('no more samples stops the powered tool without releasing a mechanical hold',async()=>{
  const {b,send,receipts}=await open();
  try {
    send('left');send('left',.1,{active:true});
    await new Promise(resolve=>setTimeout(resolve,155));
    assert.equal(receipts.at(-1).status,'watchdog');
    assert.equal(b.said('left').at(-1),'cancel');
    assert.equal(send('left',.2).status,'not-owner');
  } finally {b.close();}
});

test('G and X edges are discrete and cannot regrasp on a duplicated release',async()=>{
  const {b,send}=await open();
  try {
    send('right');send('right',0,{action:'take'});await b.settle();
    assert.equal(b.said('right').at(-1),'grasp');
    b.pose({right:{held:true,grip:true}});b.end('right','grasp');b.pose();await b.settle();
    send('right',0,{action:'release'});await b.settle();
    assert.equal(b.said('right').at(-1),'release');
    b.pose({right:{held:false,grip:false}});b.end('right','release');b.pose();await b.settle();
    assert.equal(send('right',0,{action:'release'}).status,'ineligible');
    assert.equal(send('right',0,{action:'extract'}).status,'ineligible');
    assert.deepEqual(b.said('right'),['grasp','release']);
  } finally {b.close();}
});

// Feed the unmodified page the previous tick's POSE. A free speed limit and a rigid stop
// are intentional. The actual native coupon checks contact and the separate angular cap.
for (const speed of [5,15]) for (const ms of [100,200,600]) for (const stop of [false,true])
test(`3 mm and 20 degrees over ${ms} ms, ${speed} mm/s, ${stop?'contact':'free'} return without old forward debt`,async()=>{
  const {b,send}=await open();
  const q=(a,k)=>[0,0,k*Math.sin(a*Math.PI/360),Math.cos(a*Math.PI/360)];
  const slots=[['left',1],['right',-1]];
  try {
    const n=ms/25,peak=Math.min(3,speed*ms/1000,stop ? .3875 : Infinity),roll=Math.min(20,30*ms/1000);
    for(const [slot] of slots)send(slot,null,{speedMmPerSecond:speed});
    for(let i=1;i<=n;i++) {
      for(const [slot,k] of slots)send(slot,k*3*i/n,{quaternion:q(20*i/n,k)});
      b.pose(Object.fromEntries(slots.map(([slot,k])=>[slot,{position:[k*Math.min(peak,i*speed/40),0,0],quaternion:q(Math.min(roll,i*.75),k)}])));
    }
    for(const [slot,k] of slots) {
      send(slot,k*3*(n-1)/n,{quaternion:q(20*(n-1)/n,k)});
      const goal=b.goals(slot,'move').at(-1);
      assert.equal(goal.speedMmPerSecond,speed);
      assert.ok(k*goal.pose.position[0]<peak-1e-6 && k*goal.pose.position[0]>=0);
      assert.ok(k*goal.pose.quaternion[2]<q(roll,1)[2]-1e-6 && k*goal.pose.quaternion[2]>=0);
    }
    for(let i=n-2;i>=0;i--) {
      for(const [slot,k] of slots)send(slot,k*3*i/n,{quaternion:q(20*i/n,k)});
      b.pose(Object.fromEntries(slots.map(([slot,k])=>[slot,{position:[k*peak*i/n,0,0],quaternion:q(roll*i/n,k)}])));
    }
    for(const [slot] of slots) {
      const end=b.goals(slot,'move').at(-1).pose;
      assert.ok(Math.abs(end.position[0])<1e-8 && Math.abs(end.quaternion[2])<1e-8);
    }
  } finally {b.close();}
});

test('the return path cannot change during a gesture',async()=>{
  const {b,send}=await open();
  try {
    for (const returnPathRevision of [null,true,'2',0,1.5,3])
      assert.equal(send('left',null,{returnPathRevision}).status,'invalid');
    assert.equal(send('left',null,{returnPathRevision:2}).status,'anchored');
    assert.equal(send('left',.2,{returnPathRevision:1}).status,'invalid');
  } finally { b.close(); }
});

test('a released spring already travelled part of the way home on the first retreat',async()=>{
  for(const returnPathRevision of [undefined,1,2]){
    const {b,send}=await open();
    try {
      const slot='right',pose=x=>b.pose({right:{position:[x,0,0]}});
      send(slot,null,{returnPathRevision});
      for(let i=1;i<=24;i++){
        send(slot,i/8);
        pose(Math.min(.3875,i/8));
      }
      send(slot,2.875);
      const goal=()=>b.goals(slot,'move').at(-1).pose.position[0];
      assert.ok(Math.abs(goal()-.3875*23/24)<1e-6);
      // 20 N at the turn. The first tick releases the lean, moving
      // farther back than the interpolated target. The wall is fixed.
      let tip=.2625;
      for(let i=22;i>=0;i--){
        pose(tip); send(slot,i/8);
        const target=goal();
        if(returnPathRevision===2) {
          assert.ok(target<=tip+1e-6 && target>=-1e-6, 'forward from '+tip+' to '+target);
          assert.ok(Math.abs(target-.2625*i/23)<1e-6);
        } else assert.ok(Math.abs(target-.3875*i/24)<1e-6);
        tip=target;
      }
      assert.ok(Math.abs(tip)<1e-6);
    } finally {b.close();}
  }
});

test('one sample cannot renew old travel through a held pose, roll, jaw opening or pedal',async()=>{
  const {b,send}=await open();
  try {
    assert.equal(send('right',undefined,{poseSampleRevision:3}).status,'invalid');
    send('right',undefined,{poseSampleRevision:2,jawMotionRevision:2});
    assert.equal(send('right',0,{poseSampleRevision:1}).status,'invalid');
    send('right',2);
    send('right',3); // both requests reach the same 1.5 mm leash
    await b.settle();
    const moves=()=>b.goals('right','move');
    assert.deepEqual(moves().map(g=>g.parameters.poseSampleAxes),[1,1]);
    assert.notEqual(moves()[0].parameters.poseSampleSeq,moves()[1].parameters.poseSampleSeq);
    b.pose({right:{position:[.125,0,0]}});
    assert.equal(send('right',3).status,'unchanged');
    assert.equal(send('right',3,{quaternion:[0,0,0,-1]}).status,'unchanged');
    await b.settle();
    assert.equal(moves().length,2);
    const quaternion=[0,0,Math.sin(.03),Math.cos(.03)];
    send('right',3,{quaternion});
    send('right',3,{quaternion,jawOpeningMm:.5});
    send('right',3,{quaternion,active:true});
    await b.settle();
    assert.deepEqual(moves().slice(2).map(g=>g.parameters.poseSampleAxes),[2,0,0]);
    assert.equal(moves().at(-2).parameters.jawOpeningMm,.5);
    assert.equal(moves().at(-1).apply,true);
    send('right',3,{quaternion});
    send('right',2.8,{quaternion});
    await b.settle();
    assert.equal(moves().at(-1).parameters.poseSampleAxes,1);
    assert.equal(moves().at(-1).apply,false);
  } finally {b.close();}
});

test('stationary aperture is explicit and a later null never reopens held tissue from the old tray',async()=>{
  const {b,send}=await open();
  try {
    send('right');send('right',0,{jawOpeningMm:.65});await b.settle();
    const jaw=b.goals('right','move').at(-1);
    assert.deepEqual(jaw.pose.position,[0,0,0]);
    assert.equal(jaw.apply,false);
    assert.equal(jaw.parameters.jawMotionRevision,1);
    assert.equal(jaw.parameters.jawOpeningMm,.65);
    b.pose({right:{held:true,grip:true}});
    send('right',.1);
    send('right',.1,{jawOpeningMm:2.5});await b.settle();
    assert.deepEqual(b.jaws('right'),[.65,'kept',2.5]);
    assert.equal(b.goals('right','move').at(-2).parameters.jawMotionRevision,undefined);
  } finally {b.close();}
});

test('a 40 Hz aperture jump is an explicit revision 2 target, not a hand teleport',async()=>{
  const {b,send}=await open();
  try {
    assert.equal(send('right',undefined,{jawMotionRevision:3}).status,'invalid');
    send('right',undefined,{tMs:0,jawMotionRevision:2});
    assert.equal(send('right',0,{jawMotionRevision:1}).status,'invalid');
    send('right',0,{tMs:25,jawOpeningMm:0});
    send('right',0,{tMs:50,jawOpeningMm:6});
    send('right',0,{tMs:75,jawOpeningMm:1});
    await b.settle();
    assert.deepEqual(b.goals('right','move').map(g=>[g.parameters.jawMotionRevision,g.parameters.jawOpeningMm]),
      [[2,0],[2,6],[2,1]]);
  } finally {b.close();}
});

test('a small sideways tremor cannot mask a return from a stop along the reach',async()=>{
  const {b,send}=await open();
  try {
    send('left');send('right');
    for(const slot of ['left','right']){
      send(slot,.78,{position:[.78,-.03,0]});
      send(slot,.8);
    }
    b.pose({left:{position:[.5,0,0]},right:{position:[.5,0,0]}});
    // The last two increments have a positive dot product on both sides.
    send('left',.78,{position:[.78,.03,0]});
    send('right',.82,{position:[.82,.03,0]});
    await b.settle();
    const end=slot=>b.goals(slot,'move').at(-1).pose.position;
    assert.ok(end('left')[0]<.5 && end('left')[0]>.45);
    assert.equal(end('left')[1],.03);
    assert.deepEqual(end('right'),[.82,.03,0]);
  } finally {b.close();}
});

test('a device cannot select either laboratory comparison or change mapping in flight',async()=>{
  const {b,send}=await open();
  try {
    for(const mapping of ['absolute','incremental','other',null])
      assert.equal(send('right',null,{mapping}).status,'invalid');
    assert.equal(send('right',null,{mapping:'return'}).status,'anchored');
    assert.equal(send('right',.2,{mapping:'absolute'}).status,'invalid');
  } finally { b.close(); }
});

test('the generated free and contact comparison takes reach the real page adapter',async()=>{
  const {play}=await import('../electron/sandbox-hand-stream.cjs');
  const {trial}=await import('../electron/hand-trials.cjs');
  for(const kind of ['free','contact']){
    const {b,receipts}=await open();
    try {
      window.__sandboxSession={recordHands(){}};
      const rows=trial(kind,41,b.c().view.slots);
      const takes=rows.filter(r=>r.kind==='take' && r.slot==='left');
      for(const mapping of ['absolute','incremental']){
        const take=takes.find(t=>t.mapping===mapping);
        await play([{...take,tMs:0}],false,true);
        assert.deepEqual(receipts.slice(-2).map(r=>r.status),['anchored','ended']);
      }
    } finally { b.close(); }
  }
});

// Axial projections from the 40 Hz live pilot. Each row gives the published revision,
// the command's tick, and the visible reach. A negative tick was superseded there.
for (const [duration,seq,rows] of [
  [200,410,[[1024,1026,2.625],[1025,1027,2.999998],[1026,1028,2.624983],[1026,-1030,2.624983],
    [1028,1030,2.196427],[1028,1031,2.196427],[1029,-1032,2.196399],[1030,1032,1.821363]]],
  [600,444,[[1077,1080,2.749890],[1079,1081,2.999853],[1080,1082,2.635049],[1081,1083,2.869264]]],
]) test(`pending samples never extend a retreat at ${duration} ms`,async()=>{
  const {b,send}=await open();
  try {
    const n=duration/25;
    send('right',null,{speedMmPerSecond:15,poseSampleRevision:2,returnPathRevision:2});
    for(let i=1;i<=n;i++) {
      b.pose({right:{position:[Math.max(0,3*(i-2)/n),0,0]}});
      send('right',3*i/n);
    }
    let previous=3;
    for(const [i,[revision,tick,reach]] of rows.entries()){
      b.pose({right:{position:[reach,0,0]}});
      const target=send('right',3*(n-i-1)/n).target.position[0];
      assert.ok(target<=previous+1e-6,`sample ${seq+i}, published ${revision}, tick ${tick}: ${previous} -> ${target}`);
      previous=target;
    }
  } finally { b.close(); }
});


test('a burst of Return poses has one current target and no catch-up after interruption',async()=>{
  const {b,send,receipts}=await open();
  try {
    for(const poseSampleRevision of [1,2]){
      send('left',null,{poseSampleRevision,returnPathRevision:2});
      for(let i=1;i<=16;i++)send('left',i/16);
      b.pose({left:{position:[.5,0,0]}});
      let prior=.5;
      for(let i=15;i>=0;i--){
        const r=send('left',i/16);
        assert.ok(r.target.position[0]<=prior);
        prior=r.target.position[0];
      }
      assert.equal(prior,0);
      assert.equal(send('left',0,{kind:'end'}).status,'ended');
      assert.equal(b.said('left').at(-1),'cancel');
      assert.equal(send('left',.1).status,'not-owner');
      send('left',null,{poseSampleRevision,returnPathRevision:2});
      send('left',.15);
      await new Promise(resolve=>setTimeout(resolve,155));
      assert.equal(receipts.at(-1).status,'watchdog');
      assert.equal(b.said('left').at(-1),'cancel');
    }
  } finally { b.close(); }
});

test('an old outward publication cannot leash a returning hand forward again',async()=>{
  for (const lag of [0,1,2,3,4]){
    const {b,send}=await open();
    try {
      send('right',null,{returnPathRevision:2,speedMmPerSecond:15});
      const path=[0];
      let target=0;
      // The controller moves 3 mm in 8 ticks and returns over the next 8.
      // Each publication may trail the last integrated position by 0–4 ticks.
      for(let i=1;i<=22;i++){
        const here=path[Math.max(0,i-1-lag)];
        b.pose({right:{position:[here,0,0]}});
        const prior=target, count=b.goals('right','move').length;
        const receipt=send('right',Math.max(0,Math.min(i,16-i))*.375);
        target=receipt.target.position[0];
        if(receipt.reason==='pending-retreat'){
          assert.equal(b.goals('right','move').length,count);
          assert.equal(target,prior);
        } else assert.ok(Math.abs(target-here)<=1.5+1e-8);
        if(i>8)assert.ok(target<=prior+1e-8,`delay ${lag}, tick ${i}: ${prior} -> ${target}`);
        const last=path.at(-1);
        path.push(last+Math.max(-.375,Math.min(.375,target-last)));
      }
      assert.ok(Math.abs(path.at(-1))<.001);
    } finally {b.close();}
  }
});

test('only the opted-in tracker declares bounded spring release on its goal',async()=>{
  for(const poseSampleRevision of [1,2])for(const returnPathRevision of [undefined,1,2]){
    const {b,send}=await open();
    try {
      send('right',null,{poseSampleRevision,returnPathRevision});
      send('right',.5);
      const goal=b.goals('right','move').at(-1);
      assert.equal(goal.parameters?.trackedReturnRevision,returnPathRevision===2?2:undefined);
    } finally {b.close();}
  }
});
