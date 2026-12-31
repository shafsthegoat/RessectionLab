import assert from 'node:assert/strict';
import test from 'node:test';
import {bench} from './hand-bench.mjs';
import {acceptsTake,emptyStation,stationState} from '../src/hands-routing.ts';
import {pickupPose,registerDesk,restingPen} from '../src/hands-position.ts';
import {HandsOperation} from '../src/hands-operation.ts';
import bridge from '../electron/sandbox-hand-sources.cjs';

const nib={position:[115,83,30],quaternion:[1,0,0,0],pen:'A'};
const center=[100,80,0];
const frame=(pens={},extra={})=>({pens,scale:3,hands:[],epochMs:Date.now(),camera:'phone',
  calibration:{step:'check',state:'passed',center},...extra});
const send=(win,key,detail)=>win.dispatchEvent(new CustomEvent(key,{detail}));

test('the visible surface, desk offsets and actual pen angle determine a fresh placement on an intact case',()=>{
  const view={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
  const area=registerDesk(frame(),undefined,view,(eye,axis)=>{
    assert.deepEqual(eye,[0,0,300]);
    assert.deepEqual(axis,[0,0,-1]);
    return {distance:204};
  });
  const place=pickupPose(frame(),nib.position,nib.quaternion,area);
  assert.deepEqual(place.position,[5,1,103]);
  assert.deepEqual(place.quaternion,nib.quaternion);
  assert.equal(pickupPose(frame(),nib.position,undefined,null),null);
  assert.equal(registerDesk(frame(),undefined,view,()=>({distance:NaN})),undefined);
  const next=registerDesk(frame({}, {scale:1}),area,null);
  assert.deepEqual(next.desk.point(center),area.desk.point(center));
  assert.deepEqual(next.desk.point(nib.position),[15,3,123]);
  assert.equal(registerDesk(frame(),area,null),area);
  const resting={...nib,quaternion:[Math.SQRT1_2,0,0,Math.SQRT1_2],position:[115,83,5]};
  assert.ok(restingPen(resting,center));
  assert.ok(restingPen({...nib,position:[115,156,11]},center));
  assert.ok(!restingPen({...nib,position:[115,83,5]},center));
});

test('the transport accepts marker identity only on physical desk takes, and a wrist alone cannot inherit a different pen',()=>{
  const take={v:2,kind:'take',seq:1,epochMs:1000,frame:'desk',active:false,jawOpeningMm:null,...nib};
  assert(bridge.validRow(take));
  for(const extra of [{pen:'C'},{frame:'ras'},{v:1},{kind:'sample'}])assert(!bridge.validRow({...take,...extra}));
  assert(!bridge.validRow(take,true));
  const state=emptyStation(),row={...take,slot:'left'};
  assert(!acceptsTake(state,row,'cusa'));
  state.mounts.left={carrier:'A',instrument:'cusa'};
  assert(acceptsTake(state,row,'cusa'));
  assert(!acceptsTake(state,{...row,pen:'B'},'cusa'));
  assert(!acceptsTake(state,row,'scalpel'));
  state.tray=true;
  assert(!acceptsTake(state,row,'cusa'));
  assert(!acceptsTake(state,{slot:'left'},'cusa'));
});

for(const action of ['Set down','Work plane'])test('only the mounted marker can steer a placed tool until '+action,async()=>{
  const b=await bench({handsMode:true,inserted:false});
  let op;
  try{
    const choices=[],receipts=[];
    window.addEventListener('sandbox-hand-receipt',e=>receipts.push(e.detail.status));
    op=await b.operation({latest:()=>frame({right:nib}),assign:(...args)=>choices.push(args)});
    op.choose('A','cusa');
    await b.settle();
    assert.deepEqual(choices,[['A','cusa']]);
    assert.deepEqual(b.said('right'),['exchange']);
    b.pose({right:{instrument:'cusa'}});b.end('right','exchange');await b.settle();
    const goal=b.goals('right','place').at(-1);
    assert.deepEqual(goal.pose.position,[5,1,10]);
    b.pose({right:{inserted:true,...goal.pose}});b.end('right','place');await b.settle();
    assert.deepEqual(op.state.mounts.right,{carrier:'A',instrument:'cusa'});
    send(document,'anatomy-frame',{engineFrame:{slots:{right:{...goal.pose,instrument:'cusa',inserted:true,visible:true}}}});
    const sample=(seq,extra)=>send(window,'sandbox-hand-sample',{v:2,source:'tracker-right',slot:'right',seq,
      inputAt:performance.now(),tMs:seq*20,active:false,jawOpeningMm:null,...extra});
    const take={...nib,kind:'take',frame:'desk',scale:3};
    sample(1,{...take,pen:'B'});
    sample(2,take);
    sample(3,{kind:'sample',position:[116,83,30],quaternion:nib.quaternion});
    assert.deepEqual(receipts,['not-armed','anchored','steered']);
    if(action==='Work plane'){
      op.editPlane();
      assert(op.state.editingPlane);
      op.previewPlane({...op.state.area.offsets,depth:8,tilt:45});
    }else op.park('A');
    await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    sample(4,take);
    assert.equal(receipts.at(-1),'not-armed');
    if(action==='Work plane'){
      op.finishPlane(true);
      sample(5,take);
      assert.equal(receipts.at(-1),'not-armed');
      assert.equal(b.said('right').at(-1),'cancel');
    }
    assert.equal(b.c().sandbox.handState('right').inserted,true);
  }finally{op?.dispose();b.close();}
});

function setup(t){
  let at=1000,current=frame();
  t.mock.method(performance,'now',()=>at);
  t.mock.method(Date,'now',()=>performance.timeOrigin+at);
  t.mock.timers.enable({apis:['setTimeout']});
  const win=new EventTarget(),assignments={},requests=[],samples=[],cancels=[];
  win.document=Object.assign(new EventTarget(),{hasFocus:()=>true});
  win.addEventListener('sandbox-hand-sample',event=>samples.push(event.detail));
  const hands={left:{},right:{}},catalog=[{id:'scalpel'},{id:'forceps'}];
  const c={episode:{episodeId:'active'},view:{catalog},selectSlot(slot){c.slot=slot;},sandbox:{
    native:true,status:{run:'running'},mode:'operate',handBusy:()=>false,
    handState:slot=>hands[slot],cancelBring:slot=>cancels.push(slot),
    equipHandsTool:(slot,instrument,pose)=>new Promise(resolve=>{
      requests.push({slot,instrument,pose,finish(ok=true){
        if(ok)hands[slot]={...pose,instrument,inserted:true};
        resolve(ok);
      }});
    }),
  }};
  const op=new HandsOperation({win,latest:()=>current,controller:()=>c,changed(){},
    assign:(pen,id)=>assignments[pen]=id},(_,position,quaternion)=>({position,quaternion:quaternion??nib.quaternion}));
  const feed=(pens={},hands=[],extra={})=>{
    at+=20;
    current=frame(pens,{hands,...extra});
    send(win,'sandbox-hands',current);
  };
  feed();
  t.after(()=>{op.dispose();assert.equal(stationState(win),undefined);});
  return {op,win,feed,assignments,requests,hands,cancels,samples,c};
}

test('a lost pen can withdraw only its own resident scalpel, with steering stopped first',async t=>{
  const {op,c,feed,requests,hands}=setup(t);
  const actions=[];
  c.runEpisodeControl=goal=>{
    assert.equal(op.state.mounts.right,undefined);
    actions.push(goal);
  };
  feed({right:nib});
  op.choose('A','scalpel');
  assert.equal(op.bladeSlot('A'),undefined);
  requests[0].finish();await Promise.resolve();
  feed();
  assert.equal(op.bladeSlot('A'),'right');
  op.withdraw('B');
  hands.right.held=true;
  op.withdraw('A');
  assert.deepEqual(actions,[]);
  hands.right.held=false;
  op.withdraw('A');
  assert.deepEqual(actions,[{kind:'withdraw',slot:'right'}]);
  hands.right.inserted=false;
  assert.equal(op.bladeSlot('A'),undefined);
});

test('a tray click waits for its marker and survives a single occluded frame, but an old completion cannot reclaim a parked pen',async t=>{
  const {op,win,feed,assignments,requests,cancels}=setup(t);
  op.tray(true,'B');
  send(win,'hands-tray-pick','scalpel');
  assert.deepEqual(assignments,{B:'scalpel'});
  assert(!op.state.tray);
  feed({right:nib});
  feed({left:{...nib,pen:'B',position:[112,158,5]}});
  assert.equal(requests.length,0);
  feed({left:{...nib,pen:'B'}});
  feed();
  assert.equal(requests[0].slot,'left');
  assert.deepEqual(cancels,[]);
  requests[0].finish();await Promise.resolve();
  assert.equal(op.state.mounts.left.carrier,'B');
  feed({left:{...nib,pen:'B'}});
  op.choose('B','forceps');
  op.park('B');
  requests[1].finish();await Promise.resolve();
  assert.deepEqual(cancels,['left']);
  assert.deepEqual(op.state.mounts,{});
});

test('bare pickup on a freed wrist leaves the pen floating, consumes neutral samples only, and releases on open',async t=>{
  const {op,feed,requests,samples}=setup(t);
  feed({right:nib});
  op.choose('A','scalpel');
  requests[0].finish();await Promise.resolve();
  feed();
  op.tray(true);
  const fingers=gap=>{
    const landmarks=Array.from({length:21},()=>[100,-10,10]);
    landmarks[5]=[120,40,10];landmarks[9]=[100,40,10];landmarks[17]=[80,40,10];
    landmarks[4]=[100-gap/2,50,20];landmarks[8]=[100+gap/2,50,20];
    const flat={...nib,position:[115,83,5],quaternion:[Math.SQRT1_2,0,0,Math.SQRT1_2]};
    feed({right:flat},[{slot:'right',confidence:.9,landmarks}]);
  };
  fingers(32);
  assert.equal(op.state.hover,'forceps');
  for(let i=0;i<5;i++)fingers(5);
  assert(!op.state.tray);
  assert.equal(requests[1].instrument,'forceps');
  assert.deepEqual(samples,[]);
  requests[1].finish();await Promise.resolve();
  assert.deepEqual(op.state.resting.A,{instrument:'scalpel',position:nib.position,quaternion:nib.quaternion});
  fingers(5);fingers(6);fingers(26);
  assert.deepEqual(samples.map(s=>s.kind),['take','sample','end']);
  assert(samples.every(s=>!s.active&&s.jawOpeningMm===null));
  assert(!op.state.mounts.right);
  feed({right:nib});
  op.choose('A','scalpel');
  requests[2].finish();await Promise.resolve();
  assert(!op.state.resting.A);
});

test('refusal, clutch, tracking loss and focus loss cannot grant a pending take',async t=>{
  const {op,win,feed,requests,cancels}=setup(t);
  feed({right:nib});
  op.choose('A','scalpel');
  requests[0].finish(false);await Promise.resolve();
  assert.equal(op.failed.A,'right');
  assert(!op.state.mounts.right);
  op.choose('A','scalpel');
  for(let i=0;i<7;i++)feed();
  assert.deepEqual(cancels,['right']);
  op.choose('A','scalpel');
  win.dispatchEvent(new Event('blur'));
  feed({right:nib});
  assert.equal(requests.length,2);
  send(win,'hands-frozen',true);
  op.choose('A','scalpel');
  feed({right:nib});
  assert.equal(requests.length,2);
  feed({},[],{replaying:true});
  assert.deepEqual(op.waiting,{});
  assert.deepEqual(op.state.mounts,{});
});

test('choosing both tools before lifting either pen keeps both requests independent',async t=>{
  const {win,op,feed,requests}=setup(t);
  op.choose('A','scalpel');
  op.tray(true,'B');
  feed({left:nib});
  assert.equal(requests.length,0);
  for(const key of ['ArrowRight','ArrowRight','Enter'])win.dispatchEvent(Object.assign(new Event('keydown'),{key}));
  assert.deepEqual(op.waiting,{A:'scalpel',B:'forceps'});
  feed({left:nib,right:{...nib,pen:'B'}});
  assert.deepEqual(requests.map(r=>[r.slot,r.instrument]),[['left','scalpel'],['right','forceps']]);
  requests[1].finish();
  requests[0].finish();
  await Promise.resolve();
  assert.equal(op.state.mounts.left.carrier,'A');
  assert.equal(op.state.mounts.right.carrier,'B');
  op.park('A');
  assert.equal(op.state.mounts.right.carrier,'B');
});

test('Reposition during a missed marker or a wrist switch never queues a delayed placement',async t=>{
  const {op,win,feed,requests}=setup(t);
  feed({right:nib});
  op.choose('A','scalpel');
  requests[0].finish();await Promise.resolve();
  const mounted=op.state.mounts.right;
  const stopped=[];
  win.document.addEventListener('hands-park',e=>stopped.push(e.detail.slot));
  for(const pens of [{},{left:nib},{right:{...nib,pen:'B'}}]){
    feed(pens);
    op.choose('A','scalpel');
    assert.equal(op.state.mounts.right,mounted);
    assert.deepEqual(op.waiting,{});
    assert.match(op.message,/stays connected.*right hand/);
    feed({right:nib});
    assert.equal(requests.length,1);
  }
  assert.deepEqual(stopped,['right','right','right']);
  op.choose('A','scalpel');
  assert.equal(requests.length,2);
  // A failed request with no proof that the tool stayed put never restores input.
  requests[1].finish(false);await Promise.resolve();
  assert.equal(op.failed.A,'right');
  assert.deepEqual(op.state.mounts,{});
});

for(const blocked of ['tissue','simulation behind'])test('blocked Reposition on '+blocked+' keeps the same pen but ends its input',async()=>{
  const b=await bench({handsMode:true,right:'scalpel',inserted:false});
  let op;
  try{
    const receipts=[];
    window.addEventListener('sandbox-hand-receipt',e=>receipts.push(e.detail.status));
    let obstruction=false;
    document.addEventListener('operative-surface-probe',event=>{
      if(obstruction)event.detail.reply({distance:249});
    });
    op=await b.operation({latest:()=>frame({right:nib}),assign(){}});
    op.choose('A','scalpel');await b.settle();
    const place=b.goals('right','place').at(-1);
    b.pose({right:{inserted:true,...place.pose}});
    b.end('right','place');await b.settle();
    const mounted=op.state.mounts.right;
    const drawn={...place.pose,instrument:'scalpel',inserted:true,visible:true};
    send(document,'anatomy-frame',{engineFrame:{slots:{right:drawn}}});
    const sample=(seq,extra)=>send(window,'sandbox-hand-sample',{v:2,source:'camera',slot:'right',seq,
      inputAt:performance.now(),tMs:seq*20,active:false,jawOpeningMm:null,...extra});
    const take={...nib,kind:'take',frame:'desk',scale:3};
    const move={kind:'sample',position:[116,83,30],quaternion:nib.quaternion};
    sample(1,take);sample(2,move);await b.settle();
    assert.deepEqual(receipts,['anchored','steered']);
    obstruction=blocked==='tissue';
    op.choose('A','scalpel');
    sample(3,take);
    assert.equal(receipts.at(-1),'not-armed');
    await b.settle();
    if(!obstruction){
      await b.refuse('right');
      b.end('right','withdraw','refused','refused');
    }
    await b.settle();
    assert.equal(op.state.mounts.right,mounted);
    assert.deepEqual(op.failed,{});
    assert.match(op.message,obstruction?/stays connected.*cross the tissue/:/stays connected.*wait for real time/);
    assert.equal(b.goals('right','withdraw').length,obstruction?0:1);
    assert.equal(b.goals('right','place').length,1);
    sample(4,move);sample(5,{...take,pen:'B'});sample(6,take);
    assert.deepEqual(receipts.slice(-3),['not-owner','not-armed','anchored']);
    assert.equal(b.goals('right','move').length,1,'no motion on recovery or neutral take');
    sample(7,move);await b.settle();
    assert.equal(receipts.at(-1),'steered');
    assert.equal(b.goals('right','move').length,2);
    assert(!b.goals('right','move').at(-1).apply);
    // Set down is explicit. The same refusal must not mount an unowned pen.
    op.park('A');
    obstruction=true;
    op.choose('A','scalpel');await b.settle();
    assert.deepEqual(op.state.mounts,{});
    assert.equal(op.failed.A,'right');
  }finally{op?.dispose();b.close();}
});

test('cut feedback requires a mounted scalpel and a positive removal from this episode',async t=>{
  const {op,feed,requests,win}=setup(t);
  const effect=(slot,cells,episodeId='active')=>send(win.document,'surgical-episode-removal',{
    episodeId,removed:[{slot,cells,subSamples:0}]});
  feed({right:nib});
  op.choose('A','scalpel');
  effect('right',1);
  requests[0].finish();await Promise.resolve();
  effect('right',0);
  effect('right',1,'prior');
  effect('left',1);
  assert.deepEqual(op.cutAt,{});
  effect('right',1);
  assert.equal(op.cutAt.right,performance.now());
  op.park('A');
  assert.deepEqual(op.cutAt,{});
});

test('a scale edit keeps the registration center and disconnects both pens',async t=>{
  const {op,feed,requests}=setup(t);
  const view={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
  const area=op.state.area=registerDesk(frame(),undefined,view,()=>({distance:204}));
  const pens={right:nib,left:{...nib,pen:'B'}};
  feed(pens);
  op.choose('A','scalpel');op.choose('B','forceps');
  for(const r of requests)r.finish();
  await Promise.resolve();
  assert.equal(Object.keys(op.state.mounts).length,2);
  feed(pens,[],{scale:1});
  assert.deepEqual(op.state.mounts,{});
  assert.deepEqual(op.state.area.desk.point(center),area.desk.point(center));
  assert.deepEqual(op.state.area.desk.point(nib.position),[15,3,123]);
});

test('a single scalpel pickup follows wireless Pen A through a draw, expiry and a fresh take on the same desk',async t=>{
  const b=await bench({handsMode:true,right:'scalpel',inserted:false});
  let op;
  try{
    const receipts=[];
    window.addEventListener('sandbox-hand-receipt',e=>receipts.push(e.detail));
    document.addEventListener('operative-surface-probe',e=>{
      // Center ray hits z=3. The tool clearance probe sees no obstruction.
      if(e.detail.origin?.[2]===100)e.detail.reply({distance:97});
    });
    op=await b.operation({latest:()=>frame({right:nib}),assign(){}});
    op.choose('A','scalpel');await b.settle();
    const place=b.goals('right','place').at(-1);
    assert.deepEqual(place.pose.position,[5,1,10]);
    b.pose({right:{inserted:true,...place.pose}});
    b.end('right','place');await b.settle();
    const drawn={...place.pose,instrument:'scalpel',inserted:true,visible:true};
    send(document,'anatomy-frame',{engineFrame:{slots:{right:drawn}}});
    let at=1000,seq=0;
    t.mock.method(performance,'now',()=>at);
    t.mock.timers.enable({apis:['setTimeout']});
    function next(kind,x,z=30,delay=40,active=false){
      at+=delay;t.mock.timers.tick(delay);
      const extra=kind==='take'?{pen:'A',frame:'desk',scale:3,steeringRevision:2,speedMmPerSecond:60}:{};
      send(window,'sandbox-hand-sample',{v:2,source:'camera',slot:'right',seq:++seq,
        inputAt:at-86,tMs:at,kind,active,jawOpeningMm:null,position:[x,83,z],quaternion:nib.quaternion,...extra});
      return receipts.at(-1);
    }
    assert.equal(next('take',115).status,'anchored');
    // The previous command expires during processing, but both the current
    // camera sample and the gap between acquisitions are fresh.
    for(let i=1;i<=12;i++){
      const result=next('sample',115,30-i*2);
      assert.equal(result.status,'steered');
      assert.deepEqual(result.target.position.slice(0,2),[5,1]);
      assert.ok(Math.abs(result.target.position[2]-(30-i*2)/3)<1e-9);
      await b.settle();
    }
    const moves=b.goals('right','move');
    assert.equal(moves.length,12);
    assert(moves.every(g=>g.speedMmPerSecond===60 && g.parameters.poseSampleRevision===2 && !g.apply));
    assert.deepEqual(moves.at(-1).pose.position,[5,1,2]);
    assert.equal(next('sample',118,6,25,true).status,'steered');
    await b.settle();
    assert.equal(b.goals('right','move').at(-1).apply,true);
    at+=35;t.mock.timers.tick(35);await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    assert.equal(next('sample',119,6).status,'not-owner');
    document.querySelector().dataset.steerProjection=JSON.stringify({position:[200,0,0],target:[0,0,0],up:[0,0,1]});
    assert.equal(next('take',121,6).status,'anchored');
    assert.deepEqual(next('sample',124,6).target.position,[8,1,2]);
    at+=121;t.mock.timers.tick(121);await b.settle();
    assert.equal(receipts.at(-1).status,'watchdog');
    assert.equal(b.said('right').at(-1),'cancel');
    assert.equal(next('sample',125,6).status,'not-owner');
    assert.equal(next('take',125,6).status,'anchored');
    assert.equal(b.goals('right','place').length,1);
    op.park('A');await b.settle();
    assert.equal(next('sample',126,6).status,'not-owner');
  }finally{op?.dispose();b.close();}
});

test('editing parks both pens, blocks all takes and cancels queued pickup without moving any native tool',async t=>{
  const {op,feed,requests,hands,win}=setup(t);
  const view={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
  const start=op.state.area=registerDesk(frame(),undefined,view,()=>({distance:204}));
  const pens={right:nib,left:{...nib,pen:'B'}};
  feed(pens);
  op.choose('A','scalpel');op.choose('B','forceps');
  op.editPlane();
  assert(!op.state.editingPlane,'cannot edit in the middle of placement');
  for(const r of requests)r.finish();
  await Promise.resolve();
  hands.left.grip=true;
  op.editPlane();
  assert(!op.state.editingPlane);
  assert.match(op.message,/Release the hold/);
  hands.left.grip=false;
  const parked=[];
  win.document.addEventListener('hands-park',e=>parked.push(e.detail.slot));
  op.editPlane();
  assert.deepEqual(parked,['left','right']);
  assert.deepEqual(op.state.mounts,{});
  assert(op.state.editingPlane);
  for(const extra of [{pen:'A'},{source:'bare-hand'},{}])
    assert(!acceptsTake(op.state,{slot:'right',...extra},'scalpel'));
  op.previewPlane({...start.offsets,depth:12,turn:90});
  assert.deepEqual(op.state.area.desk.point(center),[0,0,81]);
  op.choose('A','scalpel');
  op.tray(true);
  assert(!op.state.tray);
  feed(pens);
  assert.equal(requests.length,2);
  op.finishPlane(true);
  const committed=op.state.area;
  assert.equal(committed.offsets.depth,12);
  assert(!op.state.editingPlane);
  assert(!acceptsTake(op.state,{slot:'right',pen:'A'},'scalpel'));
  op.editPlane();
  op.previewPlane(start.offsets);
  op.finishPlane(false);
  assert.equal(op.state.area,committed);
  feed({});
  op.choose('A','scalpel');
  assert(op.waiting.A);
  op.editPlane();
  feed(pens);
  assert.deepEqual(op.waiting,{});
  op.finishPlane(true);
  feed(pens);
  assert.equal(requests.length,2);
});

test('a tracking error, recording or replay cancels the preview and prevents a new one',t=>{
  const {op,feed}=setup(t);
  const view={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
  const start=op.state.area=registerDesk(frame(),undefined,view,()=>({distance:204}));
  for(const change of [{error:'Camera lost'},{recording:true},{replaying:true}]){
    feed({});
    op.editPlane();
    op.previewPlane({...start.offsets,depth:7});
    assert.equal(op.state.area.offsets.depth,7);
    feed({},[],change);
    assert(!op.state.editingPlane);
    assert.equal(op.state.area,start);
    op.editPlane();
    assert(!op.state.editingPlane);
  }
});

test('only the committed plane returns to the same episode and calibration, without reviving a mount',async()=>{
  const b=await bench({handsMode:true,right:'scalpel',inserted:false});
  let op;
  try{
    const current=frame({right:nib});
    current.calibration.date='2026-12-30T10:00:00Z';
    const open=()=>b.operation({latest:()=>current,assign(){}});
    op=await open();
    const original=op.state.area;
    op.editPlane();
    op.previewPlane({...original.offsets,depth:11,tilt:-7});
    op.finishPlane(true);
    const committed=op.state.area;
    op.editPlane();op.previewPlane(original.offsets);
    op.dispose();
    document.querySelector().dataset.steerProjection=JSON.stringify({position:[120,0,0],target:[0,0,0],up:[0,0,1]});
    op=await open();
    assert.equal(op.state.area,committed);
    assert.deepEqual(op.state.mounts,{});
    assert(!op.state.editingPlane);
    op.dispose();
    current.calibration.date='2026-12-30T10:05:00Z';
    op=await open();
    assert.deepEqual(op.state.area.offsets,original.offsets);
    assert.notDeepEqual(op.state.area.view,original.view);
  }finally{op?.dispose();b.close();}
});

test('a refusal stays on its own hand until a successful placement, and receipts cannot make it follow',async t=>{
  const {op,feed,requests,win}=setup(t);
  const refuse=(episodeId,slot)=>send(win.document,'surgical-episode-goal',{
    episodeId,slot,goal:'move',status:'refused',reason:'SIMULATION_BEHIND'});
  feed({right:nib});op.choose('A','scalpel');requests[0].finish();await Promise.resolve();
  send(win,'sandbox-hand-receipt',{slot:'right',status:'steered'});
  assert.equal(op.feedback.readings.right,undefined);
  refuse('prior','right');refuse('active','left');
  assert.deepEqual(op.refusals,{});
  send(win,'sandbox-hand-receipt',{slot:'right',status:'gap'});
  assert.match(op.refusals.A,/gap in tracking/);
  send(win,'sandbox-hand-receipt',{slot:'right',status:'not-owner'});
  send(win,'sandbox-hand-receipt',{slot:'right',status:'anchored'});
  assert.match(op.refusals.A,/Skipped input while/);
  refuse('active','right');
  assert.match(op.refusals.A,/Simulation behind/);
  assert.equal(op.refusals.B,undefined);
  feed({right:nib});
  op.choose('A','scalpel');
  assert.match(op.refusals.A,/Simulation behind/);
  requests[1].finish();await Promise.resolve();
  assert.deepEqual(op.refusals,{});
});

test('a surface pick never equips, a miss preserves the previous registration and load locks both editors',async t=>{
  const {op,feed,win,requests,hands}=setup(t);
  feed({right:nib});
  assert.ok(op.canPick());
  const view={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
  const area=registerDesk(frame(),undefined,view,()=>({distance:204}));
  op.pickMode(true);
  assert.ok(op.state.picking);
  op.choose('A','scalpel');
  assert.equal(requests.length,0);
  op.pickSurface(114,215,(_,x,y)=>{assert.deepEqual([x,y],[114,215]);return area;});
  assert.equal(op.state.picking,false);
  assert.equal(op.state.area,area);
  op.pickMode(true);
  op.pickSurface(115,216,()=>undefined);
  assert.equal(op.state.area,area);
  assert.match(op.message,/visible surface/);
  win.dispatchEvent(Object.assign(new Event('keydown'),{key:'Escape'}));
  assert.equal(op.state.picking,false);
  op.choose('A','scalpel');
  assert.equal(op.canPick(),false);
  requests[0].finish();await Promise.resolve();
  assert.equal(op.canPick(),false);
  hands.right.contact=true;
  op.park('A');
  op.pickMode(true);
  assert.equal(op.state.picking,false);
  op.editPlane();
  assert.ok(!op.state.editingPlane);
  assert.match(op.message,/Lift clear/);
  feed({right:nib});
  assert.equal(op.state.area,area);
  hands.right.contact=false;
  assert.equal(op.canPick(),true);
});
