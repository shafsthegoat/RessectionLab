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

for(const rev of [1,2]) for(const transition of ['keyboard','neutral handoff']) {
  test('an unloaded jaw stays where device samples left it on '+transition+' revision '+rev,async()=>{
    const {b,send}=await open();
    try {
      send('right',undefined,{poseSampleRevision:rev,jawMotionRevision:rev});
      const opening=rev===1?3.8:1.4;
      send('right',.1,{jawOpeningMm:opening});await b.settle();
      assert.equal(b.jaws('right').at(-1),opening);
      b.pose({right:{jawBits:rev===1?0x439a:0x3d9a,held:false,grip:false}});
      if(transition==='keyboard'){
        send('right',null,{kind:'end'});await b.settle();
        b.down('KeyW');b.tick();await b.settle();b.up('KeyW');
      }else{
        send('right',undefined,{source:'next'});send('right',.2,{source:'next'});await b.settle();
      }
      assert.equal(b.jaws('right').at(-1),'kept');
    } finally {b.close();}
  });
}

for(const interrupted of ['left','right'])test('operator file loses only the '+interrupted+' stream until a neutral retake',async()=>{
  const {play}=await import('../electron/sandbox-hand-stream.cjs');
  const {b}=await open(),other=interrupted==='left'?'right':'left';
  try {
    window.__sandboxSession={recordHands(){}};
    const rows=[];
    for(let i=0;i<=15;i++){
      for(const slot of [interrupted,other]){
        if(slot===interrupted&&i>1&&i<10)continue;
        const anchor=i===0||(slot===interrupted&&i===12);
        const source=slot===interrupted&&i>=12?'B':'A';
        rows.push({v:1,tMs:i*20,seq:i+1,source,slot,kind:anchor?'take':'sample',jawOpeningMm:null,
          active:!anchor&&slot===interrupted&&i<12,position:[i/50,0,0],quaternion:[0,0,0,1]});
      }
    }
    const trace=await play(rows);
    assert.equal(trace.stopped,null);
    assert.ok(trace.receipts.some(r=>r.slot===interrupted&&r.status==='watchdog'));
    assert.ok(trace.receipts.some(r=>r.slot===other&&r.seq===11&&r.status==='steered'));
    assert.ok(!trace.dispatched.some(r=>r.slot===interrupted&&r.seq===11));
    assert.ok(trace.receipts.some(r=>r.slot===interrupted&&r.source==='B'&&r.status==='steered'));
    assert.equal(b.said(other).filter(x=>x==='cancel').length,1);
    const order=b.said(interrupted);
    assert.ok(order.indexOf('cancel')>0);
    assert.ok(order.slice(order.indexOf('cancel')+1).includes('move'));
    assert.ok(!order.slice(order.indexOf('cancel')+1).some(x=>x.includes('apply')));
  } finally {b.close();}
});

const direct = (x=0) => ({mapping:'direct',position:[x,0,0],quaternion:[0,0,0,1]});

test('direct registration preserves displacement through a reversal without a leash or a finger assist',async()=>{
  const {b,send}=await open();
  try {
    assert.equal(send('right',null,{mapping:'direct'}).status,'invalid');
    for(const bad of [{active:true},{jawOpeningMm:1},{poseSampleRevision:1},{jawMotionRevision:1},{returnPathRevision:2}])
      assert.equal(send('right',null,{...direct(),...bad}).status,'invalid');
    assert.equal(send('right',null,direct(200)).status,'anchored');
    assert.equal(send('left',null,direct(-50)).status,'anchored');
    assert.equal(send('right',200,{action:'extract'}).status,'invalid');
    assert.equal(send('right',200).status,'unchanged');
    assert.equal(b.goals('right','move').length,0);
    send('right',204);
    send('left',-51,{active:true});
    b.pose({right:{position:[.125,0,0]}});
    send('right',203,{active:true,jawOpeningMm:.65});
    const q=[0,0,Math.sin(.03),Math.cos(.03)];
    send('right',203,{active:true,quaternion:q});
    send('right',203,{active:true,quaternion:q});
    await b.settle();
    const moves=b.goals('right','move');
    assert.deepEqual(moves.map(g=>g.pose.position[0]),[4,3,3,3]);
    assert.deepEqual(moves.map(g=>g.parameters.poseSampleAxes),[1,1,2,0]);
    assert.deepEqual(moves.map(g=>g.apply),[false,true,true,true]);
    assert.deepEqual(moves.map(g=>g.parameters.jawOpeningMm),[undefined,.65,undefined,undefined]);
    assert.equal(moves[1].parameters.jawMotionRevision,2);
    assert.ok(moves.every(g=>g.parameters.poseSampleMaxAgeMs===120 && g.parameters.poseSampleRevision===2 &&
      g.parameters.releasePush===0 && g.parameters.trackedReturnRevision===undefined && g.parameters.stroke===undefined));
    assert.ok(Math.abs(moves[2].pose.quaternion[2]-q[2])<1e-12);
    assert.equal(send('right',203,{quaternion:q}).status,'unchanged');
    await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    assert.equal(b.said('left').at(-1),'move+apply');
    assert.equal(send('right',203,{quaternion:q,active:true}).status,'steered');
    assert.equal(b.goals('right','move').at(-1).parameters.poseSampleAxes,0);
    assert.equal(send('right',208).status,'jump');
  } finally {b.close();}
});

test('direct retake discards the old origin and never revives an ended owner',async()=>{
  const {b,send}=await open();
  try {
    const earlier=performance.now()-4;
    send('left',null,direct());
    send('left',1,{active:true});
    send('left',null,{...direct(-300),source:'new'});
    assert.equal(send('left',1.1,{active:true}).status,'not-owner');
    assert.equal(send('left',-300,{source:'new'}).status,'unchanged');
    assert.equal(send('left',-299.75,{source:'new'}).status,'steered');
    send('left',0,{source:'new',kind:'end'});
    assert.equal(send('left',null,{...direct(),inputAt:earlier}).status,'out-of-order');
    assert.equal(send('left',0,{active:true,source:'new'}).status,'not-owner');
    await b.settle();
    assert.deepEqual(b.goals('left','move').map(g=>g.pose.position[0]),[1,.25]);
    assert.equal(b.said('left').at(-1),'cancel');
  } finally {b.close();}
});

const deskTake = {v:2,...direct(100),frame:'desk'};
// Looking down -R with +S up: the image axes and the viewer are +A, +S, +R.
const sideView = {position:[111,12,13],target:[11,12,13],up:[1,0,1]};

test('50 Hz desk samples move the requested right tool 10 mm across the frozen image',async t=>{
  const {b,send}=await open();
  try {
    const field=document.querySelector('[data-steer-projection]'), original=field.dataset.steerProjection;
    field.dataset.steerProjection=JSON.stringify({...sideView,heightPx:600,verticalFovDeg:30});
    const anchor={...b.c().view.slots.right,visible:true,position:[7,8,9]};
    document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{slots:{right:anchor}}}}));
    const start=performance.now();
    let ms=0;
    t.mock.method(performance,'now',()=>start+ms);
    const receipt=send('right',null,{...deskTake,scale:3,speedMmPerSecond:15,tMs:0});
    assert.equal(receipt.status,'anchored');
    assert.deepEqual(receipt.position,anchor.position);
    assert.deepEqual(receipt.quaternion,anchor.quaternion);
    assert.deepEqual(receipt.view,sideView);
    field.dataset.steerProjection=original;
    for(ms=20;ms<=1000;ms+=20) {
      const r=send('right',100+30*ms/1000,{v:2,tMs:ms});
      assert.equal(r.status,'steered');
      assert.equal(r.view,undefined);
    }
    const moves=b.goals('right','move');
    assert.equal(moves.length,50);
    for(const [i,goal] of moves.entries()) {
      assert.equal(goal.speedMmPerSecond,15);
      const [x,y,z]=goal.pose.position;
      assert.ok(Math.hypot(x-7,y-8-(i+1)/5,z-9)<1e-8);
    }
    // An orbit only changes the basis on a fresh take. RAS stays 1:1.
    assert.equal(send('right',null,{...deskTake,scale:2.5}).status,'anchored');
    assert.deepEqual(send('right',102.5,{v:2}).target.position,[8,8,9]);
    assert.equal(send('right',null,{v:2,...direct(10)}).status,'anchored');
    assert.deepEqual(send('right',12,{v:2}).target.position,[9,8,9]);
    assert.equal(b.goals('right','move').at(-1).speedMmPerSecond,5);
  } finally {b.close();}
});

test('desk depth points toward the viewer and turns rotate about the mapped axes without scaling',async()=>{
  const {b,send}=await open();
  try {
    document.querySelector('[data-steer-projection]').dataset.steerProjection=JSON.stringify(sideView);
    const k=Math.SQRT1_2, s=k*Math.sin(Math.PI/36), c=k*Math.cos(Math.PI/36);
    const anchor={...b.c().view.slots.right,visible:true,quaternion:[0,0,k,k]};
    document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{slots:{right:anchor}}}}));
    assert.equal(send('right',null,{...deskTake,quaternion:[k,0,0,k]}).status,'anchored');
    // A ten degree desk-Z turn from a non-identity pen pose turns the tool around RAS X.
    const r=send('right',0,{v:2,position:[101,2,3],quaternion:[c,s,s,c]});
    assert.ok(r.target.position.every((v,i)=>Math.abs(v-[1,1/3,2/3][i])<1e-8));
    assert.ok(r.target.quaternion.every((v,i)=>Math.abs(v-[s,-s,c,c][i])<1e-8));
    assert.equal(b.goals('right','move').at(-1).parameters.poseSampleAxes,3);
    // A scaled-down jump still ends the source at the raw acquisition boundary.
    assert.equal(send('right',106,{v:2,position:[106,2,3],quaternion:[c,s,s,c]}).status,'jump');
    assert.equal(send('right',102,{v:2}).status,'not-owner');
  } finally {b.close();}
});

test('v2 takes validate the view, version, frame, registration and speed before granting control',async()=>{
  const {b,send}=await open();
  try {
    for(const bad of [{frame:null},{frame:'unknown'},{frame:'ras',scale:1},{scale:0},{scale:5.01},{scale:'3'},
      {speedMmPerSecond:null},{speedMmPerSecond:10},{mapping:'return'},{position:undefined},{action:'take'},{v:1}])
      assert.equal(send('left',null,{...deskTake,...bad}).status,'invalid');
    const field=document.querySelector('[data-steer-projection]'), original=field.dataset.steerProjection;
    for(const invalid of [undefined,'{',JSON.stringify({...sideView,up:[1,0,0]})]){
      field.dataset.steerProjection=invalid;
      assert.equal(send('left',null,deskTake).status,'unavailable');
    }
    const old=send('left',null,direct());
    assert.equal(old.status,'anchored');
    assert.equal(old.view,undefined);
    assert.equal(send('left',0,{v:2,action:'take'}).status,'invalid');
    field.dataset.steerProjection=original;
    assert.equal(send('left',null,{...deskTake,mapping:undefined}).status,'anchored');
    for(const bad of [{v:1},{v:1,kind:'end'},{frame:'ras'},{scale:2},{speedMmPerSecond:5},{action:'other'},{action:'release',active:true}])
      assert.equal(send('left',100,{v:2,...bad}).status,'invalid');
    assert.equal(send('left',101,{v:2}).status,'steered');
    assert.equal(send('left',0,{v:2,kind:'end'}).status,'ended');
  } finally {b.close();}
});

test('v2 actions reach the same one-shot controls as G and X, only on inactive samples',async()=>{
  for(const action of ['release','extract']) {
    const {b,send}=await open();
    try {
      send('right',null,deskTake);
      assert.equal(send('right',100,{v:2,action:'take',active:true}).status,'invalid');
      assert.equal(send('right',100,{v:2,action:'take'}).status,'control');
      await b.settle();
      b.pose({right:{held:true,grip:true}});b.end('right','grasp');b.pose();await b.settle();
      assert.equal(send('right',100,{v:2,action}).status,'control');
      await b.settle();
      b.pose({right:{held:false,grip:false}});b.end('right',action);b.pose();await b.settle();
      assert.equal(send('right',100,{v:2,action}).status,'ineligible');
      assert.deepEqual(b.said('right'),['grasp',action]);
    } finally {b.close();}
  }
});

test('fast steering is declared by a v2 take and bounds jumps by acquisition interval',async t=>{
  const {b,send}=await open();
  try {
    let at=performance.now();
    t.mock.method(performance,'now',()=>at);
    const fast={v:2,...direct(0),steeringRevision:2};
    for(const bad of [{v:1},{steeringRevision:1},{steeringRevision:3},{steeringRevision:undefined,speedMmPerSecond:60},
      {speedMmPerSecond:61}])assert.equal(send('right',null,{...fast,...bad}).status,'invalid');
    assert.equal(send('right',null,fast).status,'anchored');
    at+=40;
    assert.equal(send('right',7,{v:2,steeringRevision:2}).status,'invalid');
    const turn=deg=>[0,0,Math.sin(deg*Math.PI/360),Math.cos(deg*Math.PI/360)];
    assert.equal(send('right',7,{v:2,quaternion:turn(38)}).status,'steered');
    const move=b.goals('right','move').at(-1);
    assert.equal(move.speedMmPerSecond,60);
    assert.equal(move.angularDegPerSecond,240);
    assert.equal(move.parameters.steeringRevision,2);
    assert.equal(move.parameters.poseSampleRevision,2);
    assert.equal(move.parameters.poseSampleAxes,3);
    assert.equal(move.parameters.poseSampleMaxAgeMs,120);
    at+=10;
    assert.equal(send('right',9.1,{v:2,quaternion:turn(38)}).status,'jump');
    assert.equal(send('right',null,{...fast,speedMmPerSecond:15}).status,'anchored');
    at+=10;
    assert.equal(send('right',2,{v:2,quaternion:turn(10)}).status,'steered');
    assert.equal(b.goals('right','move').at(-1).speedMmPerSecond,15);
    at+=10;
    assert.equal(send('right',2,{v:2,quaternion:turn(21)}).status,'jump');
    assert.equal(send('right',null,{v:2,...direct(0)}).status,'anchored');
    at+=40;
    assert.equal(send('right',5,{v:2}).status,'jump');
  } finally { b.close(); }
});
