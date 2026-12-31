import test from 'node:test';
import assert from 'node:assert/strict';
import {Quaternion,Vector3} from 'three';
import {HandsGrip,gripSource} from '../src/hands-grip.ts';
import {deskMapping} from '../src/desk-mapping.mjs';

const tray=([x])=>x<0?'pointer':x<30?'forceps':undefined;
function hand({slot='right',x=10,gap=8,roll=0,confidence=.95}={}){
  const landmarks=Array.from({length:21},()=>[0,0,0]);
  landmarks[9]=[0,80,0];
  landmarks[5]=[30,80,0];
  landmarks[17]=[-30,80,0];
  landmarks[4]=[-gap/2,120,0];
  landmarks[8]=[gap/2,120,0];
  return {slot,confidence,landmarks:landmarks.map(p=>new Vector3(...p)
    .applyAxisAngle(new Vector3(0,1,0),roll).add(new Vector3(x,0,5)).toArray())};
}
function setup(t,onSample){
  const rows=[],grips=[],hovers=[];
  let now=1000;
  t.mock.method(performance,'now',()=>now);
  t.mock.timers.enable({apis:['setTimeout']});
  const controller=new HandsGrip({
    hover:(slot,tool)=>hovers.push([slot,tool]),
    grip:(slot,tool,point)=>grips.push([slot,tool,point]),
    sample:row=>{rows.push(row);onSample?.(row);},
  });
  function frame(options={},extra={},hit=tray,dt=20){
    now+=dt;
    controller.process({epochMs:performance.timeOrigin+now,calibration:{step:'check',state:'passed'},
      scale:3,camera:'one',hands:[hand(options)],pens:{},...extra},hit);
  }
  function pinch(){
    frame({gap:40});
    for(let i=0;i<5;i++)frame();
  }
  function start(){
    pinch();
    controller.startReady('right');
    frame();
  }
  return {frame,pinch,start,controller,grips,rows,hovers};
}

test('pickup requires an open hand over one tile followed by a continuous 80 ms pinch',t=>{
  const {frame,pinch,grips,hovers,controller}=setup(t);
  frame({gap:40},{},null);
  for(let i=0;i<6;i++)frame(); // Tray opened over an already closed hand.
  frame({gap:40});
  frame();
  for(let i=0;i<6;i++)frame({x:-10}); // Crossed tile boundary mid-pinch.
  frame({gap:40});
  for(let i=0;i<4;i++)frame();
  frame({gap:24});
  frame();
  assert.deepEqual(grips,[]);
  assert.deepEqual(hovers,[['right','forceps'],['right','pointer'],['right','forceps']]);
  pinch();
  assert.deepEqual(grips,[['right','forceps',[10,120,5]]]);
  assert.deepEqual(hovers.at(-1),['right',undefined]);
  assert.equal(controller.held('right'),'forceps');
});

test('neutral follows insertion, then desk translation and palm rotation steer without power, jaws or actions',t=>{
  const {frame,pinch,controller,rows,grips}=setup(t);
  pinch();
  frame({x:35});
  assert.deepEqual(rows,[]);
  controller.startReady('right');
  frame({x:39},{},null);
  const [take]=rows;
  assert.equal(take.kind,'take');
  assert.equal(take.mapping,'direct');
  assert.equal(take.frame,'desk');
  assert.equal(take.scale,3);
  assert.equal(take.speedMmPerSecond,15);
  assert.deepEqual(take.position,[39,120,5]);
  frame({x:42,roll:.12,gap:28},{epochMs:performance.timeOrigin+performance.now()+8},null);
  const sample=rows[1];
  assert.equal(sample.kind,'sample');
  assert.equal(sample.inputAt-take.inputAt,8);
  const registration=deskMapping(take,{position:[1,2,3],quaternion:[0,0,0,1]},
    {position:[0,0,1],target:[0,0,0],up:[0,1,0]});
  const mapped=registration.pose(sample);
  assert.deepEqual(mapped.position,[2,2,3]);
  assert.ok(Math.abs(mapped.quaternion[1]-Math.sin(.06))<1e-9);
  frame({gap:35,x:64},{epochMs:performance.timeOrigin+performance.now()+4});
  frame({gap:35,x:75});
  assert.deepEqual(rows.map(r=>r.kind),['take','sample','end']);
  assert.deepEqual(rows.at(-1).position,sample.position);
  assert.equal(rows.at(-1).inputAt-sample.inputAt,16);
  assert.deepEqual(grips.at(-1),['right',undefined,undefined]);
  for(const [i,row] of rows.entries()){
    assert.equal(row.v,2);
    assert.equal(row.source,gripSource);
    assert.equal(row.seq,i+1);
    assert.equal(row.active,false);
    assert.equal(row.jawOpeningMm,null);
    assert.equal(row.action,undefined);
  }
});

test('bounded movement leaves no backlog, and a tracking discontinuity releases the tool',t=>{
  const {start,frame,rows,controller}=setup(t);
  start();
  frame({x:26,roll:.7});
  frame({x:26,roll:.7});
  assert.equal(rows[1].position[0],13);
  assert.ok(new Quaternion(...rows[1].quaternion).angleTo(new Quaternion())<.27);
  assert.deepEqual(rows[2].position,rows[1].position);
  assert.deepEqual(rows[2].quaternion,rows[1].quaternion);
  frame({x:23,roll:.6});
  assert.equal(rows[3].position[0],10);
  frame({x:100});
  assert.equal(rows.at(-1).kind,'end');
  assert.equal(controller.held('right'),undefined);
});

test('interruptions release once and never renew ownership from a closed hand',t=>{
  const {start,frame,rows,controller}=setup(t);
  for(const interrupt of [
    ()=>controller.cancel(),()=>controller.process(null),()=>frame({},{replaying:true}),
    ()=>frame({},{calibration:{step:'check',state:'busy'}}),()=>frame({},{error:'offline'}),
    ()=>frame({},{scale:2}),()=>frame({},{camera:'two'}),()=>frame({},{hands:[]}),
    ()=>frame({confidence:.49}),()=>frame({},{pens:{right:{pen:'A'}}}),
    ()=>frame({},{epochMs:performance.timeOrigin+performance.now()}),
    ()=>frame({},{epochMs:performance.timeOrigin+performance.now()+25}),
    ()=>frame({},{epochMs:performance.timeOrigin+performance.now()-110}),
    ()=>frame({},{},tray,101),()=>t.mock.timers.tick(101),
    ()=>controller.receipt({...rows.at(-1),status:'not-owner'}),
  ]){
    rows.length=0;
    start();
    interrupt();
    assert.equal(controller.held('right'),undefined,String(interrupt));
    for(let i=0;i<6;i++)frame();
    assert.deepEqual(rows.map(row=>row.kind),['take','end'],String(interrupt));
  }
});

test('a late ready callback after release cannot take ownership, and silence expires pending insertion',t=>{
  const {frame,pinch,controller,rows}=setup(t);
  pinch();
  frame({gap:40});
  controller.startReady('right');
  frame();
  assert.deepEqual(rows,[]);
  pinch();
  t.mock.timers.tick(101);
  assert.equal(controller.held('right'),undefined);
});

test('only a transient not-visible take is retried, only during the initial draw window',t=>{
  const {frame,start,controller,rows}=setup(t);
  start();
  controller.receipt({...rows[0],status:'not-visible'});
  frame({x:16});
  assert.equal(rows[1].kind,'take');
  assert.equal(rows[1].position[0],16);
  controller.receipt({...rows[0],status:'watchdog'});
  controller.receipt({...rows[1],status:'anchored'});
  frame();
  assert.equal(rows[2].kind,'sample');
  controller.receipt({...rows[2],status:'watchdog'});
  assert.equal(rows[3].kind,'end');
  start();
  for(let i=0;i<14;i++){
    controller.receipt({...rows.at(-1),status:'not-visible'});
    frame();
  }
  assert.equal(controller.held('right'),undefined);
});

test('a pen arriving on one hand leaves the other grip alone',t=>{
  const {frame,controller,rows}=setup(t);
  function both(gap,pens={}){
    frame({},{hands:[hand({gap}),hand({slot:'left',x:-10,gap})],pens});
  }
  both(40);
  for(let i=0;i<5;i++)both(8);
  controller.startReady('left');
  controller.startReady('right');
  both(8);
  both(8,{left:{pen:'B'}});
  assert.equal(controller.held('left'),undefined);
  assert.equal(controller.held('right'),'forceps');
  assert.deepEqual(rows.map(r=>[r.slot,r.kind]),[
    ['left','take'],['right','take'],['left','end'],['right','sample'],
  ]);
});

test('a synchronous refusal clears ownership before the end receipt and cannot affect a later pickup',t=>{
  const {controller,start,rows,grips}=setup(t,row=>{
    if(row.seq<=2)controller.receipt({...row,status:row.kind==='take'?'unavailable':'not-owner'});
  });
  start();
  assert.deepEqual(rows.map(row=>row.kind),['take','end']);
  assert.equal(grips.length,2);
  start();
  controller.receipt({...rows[0],status:'watchdog'});
  controller.receipt({...rows.at(-1),source:'pen',status:'watchdog'});
  assert.equal(controller.held('right'),'forceps');
});
