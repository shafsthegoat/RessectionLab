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
        b.c().sandbox.exchange('right','tumor_forceps',6);b.pose({right:{instrument:'tumor_forceps',position:[0,0,1]}});await b.settle();
        const from=b.posted.length;await nudge(b);assert.deepEqual([...new Set(b.jaws('right',from))],[2],how);
      }
    }finally{b.close();}
  }
});
