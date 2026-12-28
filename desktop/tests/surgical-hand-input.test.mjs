// What the production hook sends for the two hands' held input, over a fake episode bridge: which command ends which
// hand's gesture, and with what input stamp.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as React from 'react';
import {useSurgical} from '../src/use-surgical.ts';
import {EpisodeGoalSender} from '../src/surgical-episode.ts';

function hookHarness(){
  const slots=[],layout=[],effects=[];let index=0,dirty=false;
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  const same=(a,b)=>a&&b&&a.length===b.length&&a.every((v,i)=>Object.is(v,b[i]));
  const effect=queue=>(fn,deps)=>{const i=index++;if(!slots[i]||!same(slots[i].deps,deps)){const old=slots[i];slots[i]={deps,cleanup:old?.cleanup};queue.push(()=>{old?.cleanup?.();slots[i].cleanup=fn();});}};
  const dispatcher={
    useRef(value){const i=index++;return slots[i]??=({current:value});},
    useState(value){const i=index++;if(!(i in slots))slots[i]=typeof value==='function'?value():value;return [slots[i],v=>{slots[i]=typeof v==='function'?v(slots[i]):v;dirty=true;}];},
    useMemo(fn,deps){const i=index++;if(!slots[i]||!same(slots[i].deps,deps))slots[i]={value:fn(),deps};return slots[i].value;},
    useLayoutEffect:effect(layout),useEffect:effect(effects),
  };
  return {render(source,api){let result;do{dirty=false;index=0;internals.H=dispatcher;try{result=useSurgical(source,api,true,false,false,false,false);}finally{internals.H=previous;}
    for(const run of layout.splice(0))run();for(const run of effects.splice(0))run();}while(dirty);return result;},
    close(){for(const item of slots)item?.cleanup?.();internals.H=previous;}};
}

const flush=()=>new Promise(resolve=>setImmediate(resolve));
const pad=length=>(8-length%8)%8;
/** An `RLS1` pose frame (episode stream contract): revision 1, one 112-byte row per hand with the tool inserted. */
function poseFrame(loop,hands){
  const payload=Buffer.alloc(88+112*hands.length);payload[47]=hands.length;
  hands.forEach((name,i)=>{const at=88+112*i;payload.write(name,at,'utf8');payload.write('cusa',at+16,'utf8');payload.writeDoubleLE(1,at+48+48);payload[at+104]=1;payload[at+105]=255;});
  const id=Buffer.from(loop),head=32+id.length+pad(32+id.length),out=Buffer.alloc(head+payload.length);
  out.write('RLS1',0,'latin1');out.writeUInt16LE(1,4);out.writeUInt16LE(head,6);out.writeUInt32LE(payload.length,8);
  out.writeUInt32LE(1,12);out.writeUInt32LE(1,16);out.writeUInt16LE(id.length,20);out.writeBigUInt64LE(1n,24);
  id.copy(out,32);payload.copy(out,head);
  return {loopId:loop,kind:'pose',seq:1,quantum:1,inputSeq:1,bytes:new Uint8Array(out)};
}

/** An opened stepping-revision-3 session on a practice branch; `posted` is what the hook put in the engine's mailbox. */
async function session(){
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],regions=[{id:1,name:'brain',material:'soft_tissue',color:'#ccc',target:false}];
  const source={caseHash:'case',shape:[2,2,2],affine,frame:'RAS+',mri:new Float32Array(8),compartments:[{name:'brain',kind:'soft_tissue',color:'#ccc',mask:new Uint8Array(8).fill(1)}]};
  const hand={position:[0,0,0],quaternion:[0,0,0,1],parameters:{},instrument:'cusa',inserted:true,active:false,grip:[]};
  const view={stateId:'editable',steppingModelV1:{revision:3,worldClockHz:40},scene:{sceneId:'scene',shape:source.shape,resolutionMm:[1,1,1],affine,regions},catalog:[],
    slots:{left:{...hand},right:{...hand}},metrics:{elapsedSeconds:0},removed:[],moved:[],history:[],flapComponents:[]};
  const result={caseHash:'case',branchId:'episode',position:1,branches:[{id:'episode',steps:1}],view,outcome:null,
    practiceEpisode:{episodeId:'episode',parent:{branchId:'main',position:0,stateId:'editable',checkpointSeal:'seal'}}};
  const posted=[],sent=[];let listener=null,stream=null;
  const api={async surgicalRehearsal(){return result;},surgicalEpisode:()=>new Promise(()=>{}),
    async episodeInput(args){posted.push(args);return {episodeId:args.episodeId,accepted:true,inputSeq:posted.length};},
    episodeFieldConsumed(){},onEvent:cb=>{listener=cb;return()=>{};},onStream:cb=>{stream=cb;return()=>{};}};
  const document=Object.assign(new EventTarget(),{documentElement:{dataset:{}},querySelector:()=>null}),before={document:globalThis.document,window:globalThis.window,raf:globalThis.requestAnimationFrame,caf:globalThis.cancelAnimationFrame};
  Object.assign(globalThis,{document,window:new EventTarget(),requestAnimationFrame:()=>1,cancelAnimationFrame(){}});
  const push=EpisodeGoalSender.prototype.push;
  EpisodeGoalSender.prototype.push=function(...args){const entry=push.apply(this,args);if(entry)sent.push(entry);return entry;};
  const harness=hookHarness(),render=()=>harness.render(source,api);
  render();await flush();
  let c=render();c.interaction.onDisplayReady(c.interaction.view);c=render();
  const move=(slot,extra={})=>({kind:'steer',slot,parameters:{},apply:true,velocityMmPerSecond:[0,0,-1],speedMmPerSecond:2,...extra});
  return {posted,render,move,c:()=>render(),
    /** The sender's own record of what it posted, with its stamps. */
    sent:()=>sent,
    start(slot,at){const controller=new AbortController(),done=render().runLiveLoop(move(slot),render().result??undefined,{signal:controller.signal,inputAt:at});return {controller,done};},
    /** One accepted pose of both hands on the state stream, both inserted and idle. */
    pose(){const id=posted[0].episodeId;listener({id,event:'live',live:{kind:'started'}});stream(poseFrame(id,['left','right']));},
    commands:()=>posted.filter(p=>p.command==='setGoal'||p.command==='cancelGoal').map(p=>p.command==='setGoal'?p.goal.slot+':'+p.goal.kind:p.slot+':cancel'),
    close(){harness.close();EpisodeGoalSender.prototype.push=push;Object.assign(globalThis,{document:before.document,window:before.window,requestAnimationFrame:before.raf,cancelAnimationFrame:before.caf});}};
}

test('a Bring and a tray change take their own hand at once: its input is put down and it is busy before anything is planned',async()=>{
  for(const [name,take] of [['Bring',c=>c.sandbox.bring('right',null,30)],['tray change',c=>c.sandbox.chooseTool('right','bipolar_forceps',30)]]){
    const s=await session();
    try{
      const right=s.start('right',10),left=s.start('left',11);
      s.pose();await flush();
      const ended=[];globalThis.document.addEventListener('sandbox-hand-input-end',event=>ended.push(event.detail.slot));
      void take(s.c());
      assert.deepEqual(ended,['right'],name+': the steering is told in the same turn');
      assert.ok(s.c().sandbox.toolChanges.right?.stage,name+': the hand is busy before any goal or plan has answered');
      assert.equal(s.c().sandbox.toolChanges.left,undefined,name+': the other hand is not');
      assert.equal((await right.done).reason!==undefined,true);
      assert.equal(s.c().liveInput(s.move('left',{velocityMmPerSecond:[1,0,0]}),left.controller.signal,31),true,name+': the other hand goes on');
    }finally{s.close();}
  }
});

test('the command that ends a hand\'s held input carries the stamp of the input that asked for it',async()=>{
  for(const [name,take] of [['Withdraw',c=>c.runEpisodeControl({kind:'withdraw',slot:'right'},40)],['Bring',c=>void c.sandbox.bring('right',null,40)],
    ['tray change',c=>void c.sandbox.chooseTool('right','bipolar_forceps',40)],['direct exchange',c=>c.sandbox.exchange('right','bipolar_forceps',40)],
    ['pause',c=>c.sandbox.pause(40)],['Navigate',c=>c.sandbox.setMode('navigate',40)]]){
    const s=await session();
    try{
      s.start('right',10);s.pose();await flush();
      const seen=[];globalThis.document.addEventListener('sandbox-hand-input-end',()=>seen.push(1));
      take(s.c());
      const cancel=s.sent().find(x=>x.command==='cancelGoal'&&x.slot==='right');
      assert.ok(cancel,name+': the held input is cancelled');
      assert.deepEqual([cancel.inputAt,cancel.eventTimed],[40,true],name);
    }finally{s.close();}
  }
});

test('a hand\'s Withdraw ends what that hand holds first, and no later update or release of it follows; the other hand goes on',async()=>{
  const s=await session();
  try{
    const right=s.start('right',10),left=s.start('left',11);
    assert.deepEqual(s.commands(),['right:steer','left:steer']);
    s.c().runEpisodeControl({kind:'withdraw',slot:'right'},20);
    assert.equal((await right.done).reason,'Replaced.','the right gesture is over');
    assert.deepEqual(s.commands().slice(2),['right:cancel','right:withdraw']);
    // The keys are still down: the steering's next update and its key release arrive for the ended gesture.
    assert.equal(s.c().liveInput(s.move('right'),right.controller.signal,21),false);
    s.c().liveInput(null,right.controller.signal,22);right.controller.abort();
    assert.equal(s.commands().length,4,'nothing of the old gesture reaches the engine after Withdraw');
    assert.equal(s.c().liveInput(s.move('left',{velocityMmPerSecond:[1,0,0]}),left.controller.signal,23),true);
    assert.equal(s.commands().at(-1),'left:steer');
  }finally{s.close();}
});

test('the steering is told which commands carry the tool away, and reads the instrument with the newest pose',async()=>{
  const s=await session();
  try{
    assert.equal(s.c().episodeHand('right'),null,'no episode, no engine pose');
    s.start('right',10);s.pose();await flush();
    assert.equal(s.c().episodeHand('right').instrument,'cusa');
    const told=[];globalThis.document.addEventListener('sandbox-hand-input-end',event=>told.push([event.detail.slot,event.detail.moves]));
    for(const kind of ['hold','grasp','release','deactivate','extract','withdraw','letGo'])s.c().runEpisodeControl({kind,slot:'right'},20);
    s.c().sandbox.setMode('navigate',30);
    assert.deepEqual(told,[['right',false],['right',false],['right',false],['right',false],['right',true],['right',true],['right',true],[null,false]]);
    void s.c().sandbox.bring('right',null,40);
    assert.deepEqual(told.at(-1),['right',true]);
  }finally{s.close();}
});

test('closing the panel retires the watchdog of an unanswered tray goal',async()=>{
  const s=await session(),timers=[],cleared=[],schedule=globalThis.setTimeout,clear=globalThis.clearTimeout;
  globalThis.clearTimeout=t=>{if(timers.includes(t))cleared.push(t);clear(t);};
  globalThis.setTimeout=(fn,ms,...args)=>{
    const t=schedule(fn,ms,...args);
    if(ms===90000)timers.push(t);
    return t;
  };
  try{
    s.start('right',10);s.pose();await flush();
    void s.c().sandbox.chooseTool('right','bipolar_forceps',40);await flush();
    assert.equal(timers.length,1);
    s.close();await flush();
    assert.deepEqual(cleared,timers);
  }finally{globalThis.setTimeout=schedule;globalThis.clearTimeout=clear;timers.forEach(clearTimeout);}
});
