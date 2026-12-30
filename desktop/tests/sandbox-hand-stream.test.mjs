// The production hook and the production steering together, over a fake episode bridge whose POSE frames move ahead of
// the panel's view: what G reaches from, and what a move tells a grasping tool's jaws after each way of taking and
// releasing. Read from the commands the engine's mailbox received.
import test from 'node:test';
import assert from 'node:assert/strict';
import {bench,nudge,take,release,released} from './hand-bench.mjs';

test('G reaches from the engine\'s newest pose, not from the panel\'s older one',async()=>{
  const b=await bench();
  try{
    b.pose({right:{position:[0,0,5]}});
    b.down('KeyG');b.up('KeyG');
    const [grasp]=b.goals('right','grasp');
    assert.deepEqual(grasp.pose.position,[0,0,9],'4 mm on along the shaft from where the tool is');
  }finally{b.close();}
});

test('G with a motion key still down stops the hand and reaches from the newest pose',async()=>{
  const b=await bench();
  try{
    b.down('ArrowUp');b.tick();b.pose({right:{position:[0,2,0]}});
    const from=b.posted.length;
    b.down('KeyG');
    assert.deepEqual(b.goals('right','grasp')[0].pose.position,[0,2,4]);
    b.tick();b.tick();
    assert.deepEqual(b.jaws('right',from),[],'the held arrow moves nothing any more');
    b.up('KeyG');b.up('ArrowUp');
  }finally{b.close();}
});

test('control: a hand that has taken nothing sends the tray\'s jaw opening with its move',async()=>{
  const b=await bench();
  try{await nudge(b);assert.deepEqual([...new Set(b.jaws('right'))],[2]);}finally{b.close();}
});

test('after a release no move tells the jaws anything: pressed before the engine has answered, one tick later and five ticks later',async()=>{
  for(const ticks of [0,1,5]){
    const b=await bench();
    try{
      await take(b);
      release(b);
      const from=b.posted.length;
      if(ticks){await released(b);for(let i=0;i<ticks;i++)b.pose();}
      b.down('KeyS');b.tick();
      if(!ticks){await released(b);b.tick();}
      // The jaws close on tissue again only if a move says so: the next frames after it, with the engine's grip flags
      // up once more, still say nothing.
      b.pose({right:{grip:true}});b.tick();b.pose({right:{grip:false}});b.tick();
      b.up('KeyS');await b.settle();await nudge(b);
      const jaws=b.jaws('right',from);
      assert.ok(jaws.length>=2,'the moves were sent');
      assert.deepEqual([...new Set(jaws)],['kept'],`after ${ticks} ticks`);
    }finally{b.close();}
  }
});

test('a grip just taken is not opened by a move sent before the engine reports it, nor while it is held',async()=>{
  const b=await bench();
  try{
    b.down('KeyG');b.up('KeyG');await b.settle();
    let from=b.posted.length;
    await nudge(b);
    assert.ok(b.jaws('right',from).every(j=>j==='kept'||j===0),'during the closing stroke');
    b.pose({right:{grip:true,held:true}});await b.settle();
    from=b.posted.length;await nudge(b);
    assert.ok(b.jaws('right',from).length&&b.jaws('right',from).every(j=>j==='kept'||j===0),'while held');
  }finally{b.close();}
});

test('a grip the engine drops by itself (slip, tear) is not followed by a closing move',async()=>{
  const b=await bench();
  try{
    await take(b);
    b.pose({right:{grip:false,held:false}});await b.settle();
    const from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],['kept']);
  }finally{b.close();}
});

test('a take that gripped nothing leaves the tray\'s jaw opening with the moves again',async()=>{
  const b=await bench();
  try{
    b.down('KeyG');b.up('KeyG');await b.settle();b.end('right','grasp');b.pose();await b.settle();
    const from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],[2]);
  }finally{b.close();}
});

test('a jaw opening the surgeon sets after a release is sent; while holding it is not',async()=>{
  const b=await bench();
  try{
    await take(b);
    b.c().setParameters({jawOpeningMm:3});b.sync();
    let from=b.posted.length;await nudge(b);
    assert.ok(b.jaws('right',from).every(j=>j==='kept'||j===0),'holding');
    release(b);await released(b);
    from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],['kept'],'the value set while holding is not applied afterwards');
    b.c().setParameters({jawOpeningMm:4.5});b.sync();
    from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],[4.5]);
  }finally{b.close();}
});

test('a regrasp after a release holds again, and its release keeps the jaws again',async()=>{
  const b=await bench();
  try{
    await take(b);release(b);await released(b);
    await take(b);
    assert.equal(b.goals('right','grasp').length,2);
    let from=b.posted.length;await nudge(b);
    assert.ok(b.jaws('right',from).every(j=>j==='kept'||j===0));
    release(b);await released(b);
    from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],['kept']);
  }finally{b.close();}
});

test('one hand\'s release says nothing about the other\'s jaws while both are steered',async()=>{
  const b=await bench({left:'tumor_forceps'});
  try{
    b.select('left');await take(b,'left');
    b.down('ArrowUp');b.tick();   // the loaded hand is being steered
    b.select('right');
    let from=b.posted.length;await (async()=>{b.down('KeyS');b.tick();b.pose();b.up('KeyS');await b.settle();})();
    assert.deepEqual([...new Set(b.jaws('right',from))],[2],'the empty hand sends its tray value beside a loaded one');
    b.up('ArrowUp');await b.settle();
    b.select('left');release(b);
    const released_=b.posted.length;await released(b,'left');
    from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('left',from))],['kept']);
    b.select('right');from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],[2]);
    assert.ok(released_);
  }finally{b.close();}
});

test('X, Let go and a tool change end what a move may not say; a new instrument takes the tray\'s value',async()=>{
  for(const how of ['extract','letGo']){
    const b=await bench();
    try{
      await take(b);
      if(how==='extract'){b.down('KeyX');b.up('KeyX');}else b.c().runEpisodeControl({kind:'letGo',slot:'right'},5);
      b.pose({right:{grip:false,held:false}});b.end('right',how);b.pose();await b.settle();
      if(how==='extract'){const from=b.posted.length;await nudge(b);assert.deepEqual([...new Set(b.jaws('right',from))],['kept'],how);}
      else{
        b.pose({right:{instrument:'',inserted:false}});
        b.c().sandbox.exchange('right','tumor_forceps',6);b.pose({right:{instrument:'tumor_forceps',inserted:true,position:[0,0,1]}});await b.settle();
        const from=b.posted.length;await nudge(b);assert.deepEqual([...new Set(b.jaws('right',from))],[2],how);
      }
    }finally{b.close();}
  }
});

test('G ignores nearby grip cells and Escape stops the single closing stroke',async()=>{
  for(const x of [6,8,14,null]){
    const b=await bench();
    try{
      if(x!==null)b.c().view.operativeExposureV1={exteriorNormalRas:[0,0,-1],objects:[],bodies:{dura:{cells:[],centersMm:[],gripMm:[x,0,0]},scalp:{cells:[],centersMm:[]},bone:{cells:[],centersMm:[]}}};
      b.down('KeyG');b.up('KeyG');await b.settle();
      b.down('Escape');b.up('Escape');await b.settle();
      assert.deepEqual(b.said('right'),['grasp','cancel']);
      assert.deepEqual(b.goals('right')[0].pose.position,[0,0,4]);
      b.end('right','grasp','cancelled');b.pose();await b.settle();
      assert.deepEqual(b.said('right'),['grasp','cancel']);
    }finally{b.close();}
  }
});

test('Alt leaves movement and Escape available without a marked line',async()=>{
  const b=await bench();
  try{
    b.down('ArrowUp',{altKey:true});b.tick();await b.settle();
    b.down('Escape',{altKey:true});await b.settle();
    assert.deepEqual(b.said('right'),['steer+moving','cancel']);
  }finally{b.close();}
});

test('G waits for the confirming pose even if the end event is already here',async()=>{
  for(const held of [true,false]){
    const b=await bench();
    try{
      release(b);await b.settle();b.end('right','grasp');await b.settle();
      assert.equal(b.c().sandbox.strokePending('right'),'grasp');
      release(b);await b.settle();
      assert.deepEqual(b.said('right'),['grasp']);
      b.pose({right:{held,grip:held}});await b.settle();
      assert.equal(b.c().sandbox.strokePending('right'),null);
      release(b);assert.equal(b.said('right').at(-1),held?'release':'grasp');
    }finally{b.close();}
  }
});

test('refused exchange keeps the released jaws and the setting shows the measured opening',async()=>{
  const b=await bench({traySeed:{jawOpeningMm:0}});
  try{
    b.c().setParameters({jawOpeningMm:0});b.sync();
    await take(b);release(b);await released(b);b.pose({right:{jawBits:0x4200}});
    b.c().runEpisodeControl({kind:'exchange',slot:'right',instrument:'cusa'},5);await b.settle();
    b.end('right','exchange','refused','refused-tool');b.pose();await b.settle();
    const from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],['kept']);
    assert.equal(b.c().parameters.jawOpeningMm,3);
    b.c().setParameters({jawOpeningMm:0});b.sync();
    assert.equal(b.c().parameters.jawOpeningMm,0);
  }finally{b.close();}
});

test('an early contact effect does not borrow the preceding pose’s vein',async()=>{
  const b=await bench();
  try{
    b.pose({right:{stopTip:5}});
    b.emit({kind:'inputEffects',revision:4,effects:[{inputSeq:1,slot:'right',status:'partial',revision:4,contactStop:'CONTACT_FORCE_LIMIT'}]});
    await b.settle();
    assert.equal(b.c().sandbox.handNote('right')?.text,'Stopped at contact.');
  }finally{b.close();}
});

test('an empty take reported before its sequence acknowledgement returns to the tray opening',async()=>{
  const b=await bench();
  try{
    release(b);b.end('right','grasp');b.pose();await b.settle();
    assert.equal(b.c().sandbox.strokePending('right'),null);
    const from=b.posted.length;await nudge(b);
    assert.deepEqual([...new Set(b.jaws('right',from))],[2]);
  }finally{b.close();}
});

test('Unassisted on an intact start never reads a plan or offers an unpointed pilot site',async()=>{
  const reads=[],plan=new Proxy({},{get:(_,name)=>{reads.push(name);}});
  const b=await bench({unassisted:true,plan,inserted:false});
  try{
    const from=b.posted.length;
    assert.equal(b.c().sandbox.incisionLine,null);
    assert.equal(b.c().sandbox.openingPlan,null);
    assert.equal(await b.c().sandbox.bring('right',null,performance.now()),false);
    await b.settle();
    assert.match(b.c().sandbox.toolChanges.right.message,/no working point/);
    assert.deepEqual(b.said('right',from),[]);
    assert.deepEqual(reads,[]);
  }finally{b.close();}
});

test('first Unassisted exchange outside the field neither asks about a site nor reports a failed approach',async()=>{
  let asked=0;
  const b=await bench({unassisted:true,inserted:false,sandboxWorkingSite:async()=>{asked++;}});
  try{
    const from=b.posted.length;
    const done=b.c().sandbox.chooseTool('right','cusa',performance.now());
    await b.settle();b.end('right','exchange','accepted');b.pose({right:{instrument:'cusa'}});
    assert.equal(await done,true);await b.settle();
    assert.equal(asked,0);
    assert.deepEqual(b.said('right',from),['exchange']);
    assert.equal(b.c().sandbox.toolChanges.right?.message??null,null);
    assert.match(b.c().sandbox.handNote('right')?.text??'',/exchanged/i);
  }finally{b.close();}
});

test('a scalpel moved over the picture asks for the stroke law its session declares, and for none where none is declared',async()=>{
  const asked=async nativeWorld=>{
    const b=await bench({right:'scalpel',nativeWorld});
    try{
      await b.settle();b.down('ArrowRight');b.tick();b.pose();b.up('ArrowRight');await b.settle();
      b.pointer('pointerdown',400,300);b.pointer('pointermove',430,300);b.tick();b.pose();b.pointer('pointerup',430,300);await b.settle();
      const moved=b.goals('right').filter(g=>g.kind==='steer'||g.kind==='move');assert.ok(moved.length>=2,'both ways of moving it were sent');
      return [...new Set(moved.map(g=>g.parameters?.stroke??'none'))];
    }finally{b.close();}
  };
  assert.deepEqual(await asked({}),['none']);
  assert.deepEqual(await asked({strokeRevision:4}),[4]);
});
