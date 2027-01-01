// Both hands' keys, pointer and goals through the production hook and steering over a fake episode bridge: what a refused
// motion may still do, what Escape and a second G do to a stroke under way, and that one hand's keys and tool change leave
// the other's alone. Read from the commands the engine's mailbox received.
import test from 'node:test';
import assert from 'node:assert/strict';
import {bench,nudge} from './hand-bench.mjs';

const energised=said=>said.length>0&&/\+apply|^activate/.test(said.at(-1));
const twoCusas=()=>bench({left:'cusa',right:'cusa',traySeed:{}});

for(const power of ['Space','Enter'])test(`a motion refused for "Simulation behind" is not asked again, powered, by ${power} pressed with its key still down`,async()=>{
  const b=await twoCusas();
  try{
    await b.settle();b.down('KeyW');b.tick();b.pose();await b.settle();
    assert.deepEqual(b.said('right'),['steer+moving']);
    await b.refuse('right');
    assert.deepEqual(b.said('right'),['steer+moving','cancel'],'the refused hand is put down');
    assert.match(b.c().sandbox.handNote('right')?.text??'',/Simulation behind\. Motion not started\. Release and retry\./);
    const from=b.posted.length;
    b.down(power);b.tick();b.pose();await b.settle();
    assert.ok(b.goals('right').slice(-1)[0].stroke!=='feed','the refused feed is not started');
    b.up('KeyW');b.tick();b.up(power);await b.settle();
    assert.equal(energised(b.said('right',from)),false,b.said('right',from).join(' '));
  }finally{b.close();}
});

test('control: a refusal that answers an older command than the hand\'s newest leaves the held keys alone',async()=>{
  const b=await twoCusas();
  try{
    await b.settle();b.down('KeyW');b.tick();b.pose();await b.settle();
    const older=b.posted.length;
    b.down('ArrowUp');b.tick();b.pose();await b.settle();
    const sent=b.said('right').length;assert.ok(sent>=2,'a newer goal went out');
    await b.refuse('right','SIMULATION_BEHIND',older);
    assert.equal(b.said('right').length,sent,'nothing is cancelled');
    b.up('ArrowUp');b.up('KeyW');await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
  }finally{b.close();}
});

test('Escape stops a grasp whose closing stroke is still under way, and the jaws are told nothing by the next move',async()=>{
  const b=await bench();
  try{
    await b.settle();b.down('KeyG');b.up('KeyG');await b.settle();
    b.down('Escape');b.up('Escape');await b.settle();
    assert.deepEqual(b.said('right'),['grasp','cancel']);
    b.end('right','grasp','cancelled','accepted');b.pose();await b.settle();
    assert.match(b.c().sandbox.handNote('right')?.text??'',/cancelled/i);
    const from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],['kept']);
  }finally{b.close();}
});

test('control: Escape after the grasp has ended sends no cancel of it',async()=>{
  const b=await bench();
  try{
    await b.settle();b.down('KeyG');b.up('KeyG');await b.settle();b.pose({right:{grip:true,held:true}});b.end('right','grasp');b.pose();await b.settle();
    b.down('Escape');b.up('Escape');await b.settle();
    assert.deepEqual(b.said('right'),['grasp']);
  }finally{b.close();}
});

test('G again during closure cancels motion without releasing a possible purchase',async()=>{
  const b=await bench();
  try{
    await b.settle();b.down('KeyG');b.up('KeyG');await b.settle();b.pose({right:{position:[0,0,1.5]}});await b.settle();
    b.down('KeyG');b.up('KeyG');await b.settle();
    assert.deepEqual(b.said('right'),['grasp','cancel']);
  }finally{b.close();}
});

test('control: G after a stroke that took nothing has ended takes again',async()=>{
  const b=await bench();
  try{
    await b.settle();b.down('KeyG');b.up('KeyG');await b.settle();b.end('right','grasp');b.pose();await b.settle();
    b.down('KeyG');b.up('KeyG');await b.settle();
    assert.deepEqual(b.said('right'),['grasp','grasp']);
  }finally{b.close();}
});

test('Space or Enter let go before the engine has answered leaves nothing energised',async()=>{
  for(const power of ['Space','Enter']){
    const b=await twoCusas();
    try{
      await b.settle();b.down(power);b.up(power);await b.settle();b.tick();await b.settle();
      assert.equal(b.said('right').at(-1),'cancel',b.said('right').join(' '));
      assert.equal(energised(b.said('right')),false);
    }finally{b.close();}
  }
});

test('both hands overlapping: translation, tilt, roll, G and both apply keys each stay with the hand that took them and end with their key',async()=>{
  const b=await bench({left:'tumor_forceps',right:'cusa',traySeed:{}});
  try{
    b.select('right');await b.settle();
    b.down('Space');b.down('KeyW');b.tick();b.pose();await b.settle();
    b.select('left');b.down('ArrowUp');b.tick();b.pose();await b.settle();
    b.down('ShiftLeft');b.down('ArrowLeft');b.tick();b.pose();b.up('ArrowLeft');b.up('ShiftLeft');b.down('KeyQ');b.tick();b.pose();await b.settle();
    const right=b.said('right').length;
    b.down('KeyG');b.up('KeyG');await b.settle();
    assert.deepEqual(b.said('left').slice(-1),['grasp']);
    assert.equal(b.said('right').length,right,'the other hand is not asked anything by these');
    assert.ok(energised(b.said('right')),'and stays on while its keys are down');
    const left=b.said('left').length;
    b.up('KeyW');b.up('Space');await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    assert.equal(b.said('left').length,left,'keys of the first hand end only its own input');
    b.down('Enter');b.tick();b.pose();await b.settle();
    b.up('ArrowUp');b.up('KeyQ');b.up('Enter');b.tick();await b.settle();
    for(const hand of ['left','right'])assert.equal(energised(b.said(hand)),false,hand+': '+b.said(hand).join(' '));
    const after=b.posted.length;b.tick();b.tick();await b.settle();
    assert.equal(b.posted.length,after,'no key is left down');
  }finally{b.close();}
});

test('a tool change of one hand leaves the other\'s Space and W running until their keys are let go',async()=>{
  const b=await bench({left:'tumor_forceps',right:'cusa',traySeed:{}});
  try{
    b.select('right');await b.settle();b.down('Space');b.down('KeyW');b.tick();b.pose();await b.settle();
    const right=b.said('right').join();
    void b.c().sandbox.chooseTool('left','brain_retractor',7);await b.settle();b.tick();b.pose();await b.settle();
    assert.equal(b.said('right').join(),right);
    assert.ok(energised(b.said('right')));
    b.up('KeyW');b.up('Space');await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    // The exchange is ended here (its withdrawal refused), so that nothing of it waits on after the test.
    b.end('left','withdraw','refused','refused-tool');b.pose();await b.settle();
  }finally{b.close();}
});

test('the other hand taken while a drag is down: the drag stays with its hand, the keys go to the other, and both end',async()=>{
  const b=await bench({left:'tumor_forceps',right:'cusa',traySeed:{}});
  try{
    b.select('right');await b.settle();
    b.pointer('pointerdown',400,300);b.pointer('pointermove',420,300);b.tick();await b.settle();
    assert.deepEqual(b.said('right'),['move']);
    const from=b.posted.length;
    b.select('left');b.down('ArrowUp');b.tick();b.pose({right:{position:[1,0,0]}});await b.settle();
    assert.deepEqual(b.said('left',from),['steer+moving']);
    b.pointer('pointermove',440,300);b.tick();await b.settle();
    assert.ok(b.said('right').every(s=>s==='move'),'the drag still steers the first hand');
    assert.deepEqual(b.said('left',from),['steer+moving']);
    b.pointer('pointerup',440,300);b.up('ArrowUp');await b.settle();
    b.end('right','move');b.pose();await b.settle();
    for(const hand of ['left','right'])assert.equal(energised(b.said(hand)),false);
    assert.equal(b.said('left').at(-1),'cancel');
    const after=b.posted.length;b.tick();b.pointer('pointermove',460,300,{buttons:0});b.tick();await b.settle();
    assert.equal(b.posted.length,after,'nothing follows the released pointer');
  }finally{b.close();}
});

test('the 3D view\'s time is the status line\'s running clock, not the time of the last installed view',async()=>{
  const b=await bench({episodeDisplay:{elapsedSeconds:0,hands:{}}});
  try{
    for(let i=0;i<120;i++)b.pose();
    await new Promise(resolve=>setTimeout(resolve,270));b.pose();b.sync();
    const running=b.c().sandbox.clockS;
    assert.ok(running>2.9,'the clock runs: '+running);
    assert.equal(b.c().interaction.view.episodeDisplay.elapsedSeconds,running);
    assert.match(b.c().sandbox.status.clock,new RegExp('^'+running.toFixed(1)));
  }finally{b.close();}
});

test('a refused push still allows the other hand to steer and the loaded hand to back out and withdraw',async()=>{
  const b=await twoCusas();
  try{
    await b.settle();b.down('KeyW');b.tick();b.pose();await b.settle();
    await b.refuse('right');b.up('KeyW');
    const from=b.posted.length;
    b.select('left');b.down('ArrowUp');b.tick();b.pose();await b.settle();
    b.select('right');b.down('KeyS');b.tick();b.pose();await b.settle();
    assert.ok(b.said('left',from).includes('steer+moving'));
    assert.ok(b.said('right',from).includes('steer+moving'));
    assert.ok(b.goals('right','steer').at(-1).velocityMmPerSecond[2]<0);
    b.up('KeyS');b.c().runEpisodeControl({kind:'withdraw',slot:'right'},performance.now());
    await b.settle();
    assert.equal(b.said('right',from).at(-1),'withdraw');
    assert.ok(!b.said('left',from).includes('cancel'));
    b.up('ArrowUp');
  }finally{b.close();}
});

const siteAt=point=>({status:'site',siteRasMm:point,outwardRasUnit:[0,0,-1],surface:'Scalp skin'});
test('Escape cancels a pending Bring without steering to a late site or cancelling the opposite hand',async()=>{
  let answer;
  const b=await bench({sandboxWorkingSite:()=>new Promise(resolve=>{answer=resolve;})});
  try{
    b.select('left');b.down('ArrowUp');b.tick();b.pose();await b.settle();
    b.select('right');const from=b.posted.length;
    const request=b.c().sandbox.bring('right',[0,0,4],performance.now());
    await b.settle();b.down('Escape');b.up('Escape');await b.settle();
    assert.equal(b.c().sandbox.toolChanges.right?.stage,null);
    assert.match(b.c().sandbox.toolChanges.right.message,/cancelled by input/);
    assert.equal(await request,false);answer(siteAt([0,0,4]));await b.settle();
    assert.deepEqual(b.said('right',from),['cancel']);
    assert.ok(!b.said('left',from).includes('cancel'));
    b.up('ArrowUp');
  }finally{b.close();}
});

test('Escape cancels a moving Bring started on the other card without retiring the selected hand',async()=>{
  const b=await bench({sandboxWorkingSite:async q=>siteAt(q.pointRasMm)});
  try{
    b.select('left');b.down('ArrowUp');b.tick();b.pose();await b.settle();
    const from=b.posted.length;
    const request=b.c().sandbox.bring('right',[0,0,4],performance.now());
    await b.settle();b.down('Escape');b.up('Escape');await b.settle();
    assert.deepEqual(b.said('right',from),['move','cancel']);
    assert.equal(await request,false);
    assert.ok(!b.said('left',from).includes('cancel'));
    b.up('ArrowUp');
  }finally{b.close();}
});

test('native F asks for the pointer even near a legacy flap grip, S interrupts the move immediately',async()=>{
  const asked=[],point=[2,1,4];
  const b=await bench({operativeExposureV1:{exteriorNormalRas:[0,0,-1],bodies:Object.fromEntries(["scalp","dura","bone"].map(name=>[name,{gripMm:[11,1,4],cells:[],centersMm:[]}]))},
    sandboxWorkingSite:async q=>{asked.push(q);return siteAt(q.pointRasMm);}});
  try{
    const from=b.posted.length;
    const request=b.c().sandbox.bring('right',point,performance.now());await b.settle();
    assert.deepEqual(asked[0]?.pointRasMm,point);
    assert.deepEqual(b.goals('right','move').at(-1)?.pose.position,[2,1,0]);
    b.down('KeyS');b.tick();b.pose();await b.settle();
    assert.equal(await request,false);
    assert.deepEqual(b.said('right',from),['move','cancel','steer+moving']);
    b.up('KeyS');
  }finally{b.close();}
});

test('a pointed Bring that meets yielding tissue ends without a continuous press',async()=>{
  const b=await bench({nativeWorld:{steerPress:true},sandboxWorkingSite:async q=>({...siteAt(q.pointRasMm),
    standoffMm:14,touchBackMm:10,yielding:['Scalp skin']})});
  try{
    const from=b.posted.length;
    const result=b.c().sandbox.bring('right',[0,0,14],performance.now());await b.settle();
    b.select('left');await nudge(b);assert.ok(b.said('left',from).includes('steer+moving'));
    b.end('right','move');b.pose();await b.settle();
    assert.deepEqual(b.said('right',from),['move']);
    assert.equal(await result,true);
    assert.equal(b.c().sandbox.toolChanges.right?.stage??null,null);
  }finally{b.close();}
});

test('where a Bring stopped is judged from the pose of the tick it ended on, not from one held up before it',async()=>{
  const b=await bench({sandboxWorkingSite:async q=>siteAt(q.pointRasMm)});
  try{
    const result=b.c().sandbox.bring('right',[0,0,4],performance.now());await b.settle();
    const goal=b.goals('right','move').at(-1);assert.ok(goal);
    b.pose({right:{position:[0,0,-9]}});
    b.end('right','move');await b.settle();
    assert.equal(b.c().sandbox.toolChanges.right?.message??null,null,'the last pose has not come yet: nothing is said');
    b.pose({right:{position:goal.pose.position}});await b.settle();
    assert.equal(await result,true);
    assert.equal(b.c().sandbox.toolChanges.right?.message??null,null);
  }finally{b.close();}
});

test('a site that never answers times out with the tool unmoved and frees its own hand',async()=>{
  const b=await bench({sandboxWorkingSite:()=>new Promise(()=>{})});
  try{
    const from=b.posted.length;
    assert.equal(await b.c().sandbox.bring('right',[0,0,4],performance.now()),false);
    await b.settle();
    assert.match(b.c().sandbox.toolChanges.right.message,/timed out/);
    assert.equal(b.c().sandbox.handBusy('right'),false);
    assert.deepEqual(b.said('right',from),[]);
  }finally{b.close();}
});

test('a tray choice supersedes an active Bring without resuming its trip or stopping the other hand',async()=>{
  const b=await bench({sandboxWorkingSite:async q=>siteAt(q.pointRasMm)});
  try{
    b.select('left');b.down('ArrowUp');b.tick();b.pose();await b.settle();
    b.select('right');const from=b.posted.length;
    const approach=b.c().sandbox.bring('right',[4,0,4],performance.now());await b.settle();
    const change=b.c().sandbox.chooseTool('right','brain_retractor',performance.now());await b.settle();
    assert.deepEqual(b.said('right',from),['move','cancel','withdraw']);
    assert.equal(await approach,false);
    assert.equal(b.c().sandbox.toolChanges.right.stage,'withdrawing');
    b.pose({right:{inserted:false}});b.end('right','withdraw');await b.settle();
    b.pose({right:{instrument:'brain_retractor'}});b.end('right','exchange','accepted');await b.settle();
    assert.equal(await change,true);
    assert.deepEqual(b.said('right',from),['move','cancel','withdraw','exchange']);
    assert.equal(b.c().sandbox.handBusy('right'),false);
    assert.ok(!b.said('left',from).includes('cancel'));b.up('ArrowUp');
  }finally{b.close();}
});

for(const returning of [false,true])test(`switching tools during ${returning?'a tray return':'a first Bring'} ignores late clearance`,async()=>{
  let answer;
  const b=await bench({inserted:returning,sandboxWorkingSite:()=>new Promise(resolve=>{answer=resolve;})});
  try{
    const approach=returning?b.c().sandbox.chooseTool('right','brain_retractor',performance.now()):b.c().sandbox.bring('right',[0,0,4],performance.now());
    await b.settle();
    if(returning){
      b.pose({right:{inserted:false}});b.end('right','withdraw');await b.settle();
      b.pose({right:{instrument:'brain_retractor'}});b.end('right','exchange','accepted');await b.settle();
      assert.equal(b.c().sandbox.toolChanges.right.stage,'moving');
    }
    const from=b.posted.length;
    const change=b.c().sandbox.chooseTool('right','cusa',performance.now());await b.settle();
    assert.deepEqual(b.said('right',from),['cancel','exchange']);
    answer(siteAt([0,0,4]));await b.settle();
    assert.equal(b.c().sandbox.toolChanges.right.stage,'exchanging');
    b.pose({right:{instrument:'cusa'}});b.end('right','exchange','accepted');await b.settle();
    assert.equal(await change,true);assert.equal(await approach,false);
    assert.deepEqual(b.said('right',from),['cancel','exchange']);
    assert.equal(b.c().sandbox.toolChanges.right?.message??null,null);
  }finally{b.close();}
});

test('a key that stops a Bring does not also drive the tool; the next press of it does',async()=>{
  for(const key of ['KeyW','ArrowUp','Space','KeyQ']){
    const b=await bench({sandboxWorkingSite:async q=>siteAt(q.pointRasMm)});
    try{
      const from=b.posted.length;
      const request=b.c().sandbox.bring('right',[2,1,4],performance.now());await b.settle();
      b.down(key);b.tick();b.pose();await b.settle();
      assert.equal(await request,false,key);
      assert.deepEqual(b.said('right',from),['move','cancel'],key);
      b.up(key);await b.settle();
      const next=b.posted.length;
      b.down(key);b.tick();b.pose();await b.settle();
      assert.ok(b.said('right',next).some(said=>/^(steer|apply|move)/.test(said)),key+' '+b.said('right',next));
      b.up(key);
    }finally{b.close();}
  }
});

for (const key of ['KeyS','ArrowLeft']) test('a fresh '+key+' supersedes an unfinished positional drag without waiting for arrival',async()=>{
  const b=await bench({right:'scalpel',traySeed:{}});
  try{
    b.pointer('pointerdown',400,300);
    b.pointer('pointermove',425,300);
    b.pointer('pointerup',432,300);
    await b.settle();
    assert.ok(b.goals('right','move').length);
    const from=b.posted.length;
    b.down(key);b.tick();await b.settle();
    const next=b.said('right',from);
    assert.ok(next.includes('steer+moving'),JSON.stringify(next));
    assert.deepEqual(b.said('left',from),[]);
    b.up(key);await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
  }finally{b.close();}
});

for(const turn of [[0,4],[-3,0]])test('a fresh pointer stroke can redirect a stalled blade by '+turn+' without Escape',async t=>{
  const b=await bench({right:'scalpel',nativeWorld:{strokeRevision:4},traySeed:{}});
  try{
    const now=performance.now.bind(performance);let elapsed=0;
    t.mock.method(performance,'now',()=>now()+elapsed);
    b.pointer('pointerdown',400,300);b.pointer('pointermove',425,300);b.pointer('pointerup',432,300);
    await b.settle();
    assert.ok(b.goals('right','move').length);
    const from=b.posted.length;
    // No goal end. The final target of the old stroke lies across the flat.
    elapsed+=1200;
    b.pointer('pointerdown',432,300);b.pointer('pointermove',432+turn[0],300+turn[1]);
    await b.settle();
    assert.deepEqual(b.said('right',from),['cancel','move']);
    const goal=b.posted.at(-1).goal;
    assert.equal(goal.parameters.stroke,4);
    assert.equal(!!goal.apply,false);
    assert.ok(turn[0]?goal.pose.position[0]<0:Math.abs(goal.pose.position[0])<1e-6);
    b.pointer('pointerup',432+turn[0],300+turn[1]);b.down('Escape');b.up('Escape');
    await b.settle();const end=b.posted.length;
    b.tick();await b.settle();
    assert.deepEqual(b.said('right',end),[]);
    assert.deepEqual(b.said('left',from),[]);
  }finally{b.close();}
});

test('Option scales only its hand’s native translation, including combined pressure and a live reversal',async()=>{
  const b=await bench({right:'scalpel',nativeWorld:{strokeRevision:5},traySeed:{}});
  try{
    const latest=slot=>b.goals(slot,'steer').at(-1);
    const speed=slot=>Math.hypot(...latest(slot).velocityMmPerSecond);
    b.down('AltLeft');b.down('KeyW');b.down('ArrowRight');b.tick();await b.settle();
    assert.ok(Math.abs(speed('right')-1)<1e-6);
    const g=latest('right');
    assert.equal(g.parameters.stroke,5);assert.equal(!!g.apply,false);
    assert.ok(Math.abs(g.velocityMmPerSecond[2])>.4&&g.velocityMmPerSecond[0]>.4);
    b.select('left');b.down('ArrowUp');b.tick();await b.settle();
    assert.ok(Math.abs(speed('left')-5)<1e-6);
    b.select('right');b.up('ArrowRight');b.down('ArrowLeft');b.tick();await b.settle();
    assert.ok(latest('right').velocityMmPerSecond[0]<-.4);
    b.up('AltLeft');b.tick();await b.settle();
    assert.ok(Math.abs(speed('right')-5)<1e-6);
    b.up('KeyW');b.up('ArrowLeft');await b.settle();
    assert.equal(b.said('right').at(-1),'cancel');
    assert.equal(b.said('left').at(-1),'steer+moving');b.up('ArrowUp');
  }finally{b.close();}
});

test('only the released endpoint of a revision 5 blade carries strokeEnd',async()=>{
  for (const strokeRevision of [4,5]) {
    const b=await bench({right:'scalpel',nativeWorld:{strokeRevision},traySeed:{}});
    try{
      b.pointer('pointerdown',400,300);b.pointer('pointermove',420,300);b.tick();await b.settle();
      assert.equal(b.goals('right','move').at(-1).parameters.strokeEnd,undefined);
      b.pointer('pointerup',423,300);await b.settle();
      assert.equal(b.goals('right','move').at(-1).parameters.strokeEnd,strokeRevision===5?1:undefined);
    }finally{b.close();}
  }
});
