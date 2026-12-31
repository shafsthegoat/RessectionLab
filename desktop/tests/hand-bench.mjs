// The production hook (use-surgical) and the production steering (LiveManipulation) together, over a fake native episode
// bridge: POSE frames move ahead of the panel's view, and every command reaches a recorded mailbox. Used by
// sandbox-hand-stream.test.mjs and sandbox-two-hands.test.mjs.
import {before,after} from 'node:test';
import assert from 'node:assert/strict';
import * as React from 'react';
import {mkdtemp,mkdir,rm} from 'node:fs/promises';
import {createServer} from 'vite';
import {fileURLToPath} from 'node:url';
import path from 'node:path';

let server,cache,useSurgical,Steering,display;
before(async()=>{
  const output=fileURLToPath(new URL('../../testcases/outputs/fullcase-20261228/H2/',import.meta.url));await mkdir(output,{recursive:true});cache=await mkdtemp(path.join(output,'test-vite-'));
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({useSurgical}=await server.ssrLoadModule('/src/use-surgical.ts'));
  display=await server.ssrLoadModule('/src/field-display.ts');
  ({LiveManipulation:Steering}=await server.ssrLoadModule('/src/LiveManipulation.tsx'));
});
after(async()=>{await server?.close();if(cache)await rm(cache,{recursive:true,force:true});});

const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const same=(a,b)=>a&&b&&a.length===b.length&&a.every((v,i)=>Object.is(v,b[i]));
/** One component's hooks, kept between renders; `effects` run when their dependencies change. */
function component(){
  const slots=[],layout=[],effects=[];let index=0,dirty=false;
  const effect=queue=>(fn,deps)=>{const i=index++;if(!slots[i]||!same(slots[i].deps,deps)){const old=slots[i];slots[i]={deps,cleanup:old?.cleanup};queue.push(()=>{old?.cleanup?.();slots[i].cleanup=fn();});}};
  const dispatcher={
    useRef(value){const i=index++;return slots[i]??=({current:value});},
    useState(value){const i=index++;if(!(i in slots))slots[i]=typeof value==='function'?value():value;return [slots[i],v=>{slots[i]=typeof v==='function'?v(slots[i]):v;dirty=true;}];},
    useMemo(fn,deps){const i=index++;if(!slots[i]||!same(slots[i].deps,deps))slots[i]={value:fn(),deps};return slots[i].value;},
    useLayoutEffect:effect(layout),useEffect:effect(effects),
  };
  return {render(draw){let result;const previous=internals.H;do{dirty=false;index=0;internals.H=dispatcher;try{result=draw();}finally{internals.H=previous;}
    for(const run of layout.splice(0))run();for(const run of effects.splice(0))run();}while(dirty);return result;},
    close(){for(const item of slots)item?.cleanup?.();}};
}
const pad=length=>(8-length%8)%8;
/** An `RLS1` pose frame: revision 1, one 112-byte row per hand. */
function poseFrame(loop,quantum,inputSeq,hands){
  const names=Object.keys(hands),payload=Buffer.alloc(88+112*names.length);payload[47]=names.length;
  names.forEach((name,i)=>{const at=88+112*i,h=hands[name];payload.write(name,at,'utf8');payload.write(h.instrument,at+16,'utf8');
    if(h.jawBits!=null){payload.writeUInt32LE(payload.readUInt32LE(80)|2048,80);payload.writeUInt16LE(h.jawBits,at+14);}
    if(h.stopTip!=null){payload.writeUInt32LE(payload.readUInt32LE(80)|1024,80);payload[at+10]=h.stopTip;}
    h.position.forEach((v,k)=>payload.writeDoubleLE(v,at+48+8*k));(h.quaternion??[0,0,0,1]).forEach((v,k)=>payload.writeDoubleLE(v,at+72+8*k));
    payload[at+104]=(h.active?1:0)|(h.inserted?2:0)|(h.grip?4:0)|(h.held?8:0);payload[at+105]=255;});
  payload.writeDoubleLE(quantum/40,0);payload.writeDoubleLE(100+quantum/40,8);
  const id=Buffer.from(loop),head=32+id.length+pad(32+id.length),out=Buffer.alloc(head+payload.length);
  out.write('RLS1',0,'latin1');out.writeUInt16LE(1,4);out.writeUInt16LE(head,6);out.writeUInt32LE(payload.length,8);
  out.writeUInt32LE(quantum,12);out.writeUInt32LE(quantum,16);out.writeUInt16LE(id.length,20);out.writeBigUInt64LE(BigInt(inputSeq),24);
  id.copy(out,32);payload.copy(out,head);
  return {loopId:loop,kind:'pose',seq:quantum,quantum,inputSeq,bytes:new Uint8Array(out)};
}

/** An opened native Sandbox episode with both hands in the field, the steering mounted over a fake field and pad. The panel's
 * view keeps the poses it opened with: only POSE frames move. */
export async function bench({right='tumor_forceps',left='cusa',traySeed={jawOpeningMm:2},episodeDisplay,sandboxWorkingSite,operativeExposureV1,nativeWorld,unassisted=false,inserted=true,plan=null,handsMode=false}={}){
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],regions=[{id:1,name:'brain',material:'soft_tissue',color:'#ccc',target:false}];
  const source={caseHash:'case',shape:[2,2,2],affine,frame:'RAS+',mri:new Float32Array(8),compartments:[{name:'brain',kind:'soft_tissue',color:'#ccc',mask:new Uint8Array(8).fill(1)}]};
  const hand={position:[0,0,0],quaternion:[0,0,0,1],parameters:{},inserted,active:false,grip:[]};
  const tool=(id,effect,geometry)=>({id,name:id,category:'x',effect,geometry,materials:[],radiusMm:1.5});
  const view={stateId:'editable',steppingModelV1:{revision:3,worldClockHz:40},scene:{sceneId:'scene',shape:source.shape,resolutionMm:[1,1,1],affine,regions},
    operativeExposureV1,catalog:[tool('tumor_forceps','grasp','forceps'),tool('cusa','remove','cusa'),tool('brain_retractor','retract','retractor')],
    slots:{left:{...hand,instrument:left},right:{...hand,instrument:right,parameters:{...traySeed}}},metrics:{elapsedSeconds:0},removed:[],moved:[],history:[],flapComponents:[],...(episodeDisplay?{episodeDisplay}:{})};
  if(right==='scalpel'||left==='scalpel')view.catalog.push(tool('scalpel','incise','blade'));
  const result={caseHash:'case',branchId:'episode',position:1,branches:[{id:'episode',steps:1}],view,outcome:null,
    practiceEpisode:{episodeId:'episode',parent:{branchId:'main',position:0,stateId:'editable',checkpointSeal:'seal'}}};
  const posted=[],listeners=[];let stream=null;
  const api={sandboxWorkingSite,async surgicalRehearsal(){return result;},surgicalEpisode:()=>new Promise(()=>{}),
    async episodeInput(args){posted.push(args);return {episodeId:args.episodeId,accepted:true,inputSeq:posted.length};},
    episodeFieldConsumed(){},onEvent:cb=>{listeners.push(cb);return()=>{};},onStream:cb=>{stream=cb;return()=>{};}};
  const element=()=>Object.assign(new EventTarget(),{dataset:{},focus(){},getAttribute:()=>null,setAttribute(){},removeAttribute(){},
    captured:new Set(),setPointerCapture(id){this.captured.add(id);},releasePointerCapture(id){this.captured.delete(id);},hasPointerCapture(id){return this.captured.has(id);},contains:node=>node===viewport,
    getBoundingClientRect:()=>({left:0,top:0,right:800,bottom:600,width:800,height:600})});
  const viewport=element(),padElement=element(),frames=[];
  viewport.dataset.steerProjection=JSON.stringify({position:[0,0,100],target:[0,0,0],up:[0,1,0],verticalFovDeg:30,heightPx:600});
  const document=Object.assign(new EventTarget(),{hidden:false,documentElement:{dataset:{}},querySelector:()=>viewport});
  const globals={document,window:new EventTarget(),requestAnimationFrame:fn=>{frames.push(fn);return frames.length;},cancelAnimationFrame(){},Node:EventTarget,HTMLCanvasElement:class{}};
  const before=Object.fromEntries(Object.keys(globals).map(name=>[name,globalThis[name]]));Object.assign(globalThis,globals);
  const hook=component(),steering=component();let c;
  const tray=()=>({jawOpeningMm:c.parameters.jawOpeningMm??2});
  if(unassisted)display.showSandboxField(true);
  let visibility='away';
  const hands=()=>useSurgical(source,api,true,false,false,false,visibility,plan);
  const sync=()=>{c=hook.render(hands);
    // The pad's ref is set inside the draw, before the steering's effect runs.
    steering.render(()=>{const walk=node=>{if(Array.isArray(node))node.forEach(walk);else if(node?.props){if(node.props['aria-label']==='Manipulation pad')node.props.ref.current=padElement;walk(node.props.children);}};
      walk(Steering({c,blocked:false,params:tray(),armed:true}));});
    return c;};
  c=hook.render(hands);await flush();
  c=hook.render(hands);c.interaction.onDisplayReady(c.interaction.view);c=sync();
  let quantum=0;
  const state={left:{instrument:left,position:[0,0,0],inserted},right:{instrument:right,position:[0,0,0],inserted}};
  c.selectSlot('right');c=sync();
  // The first command starts the episode; a no-op release of an idle hand does.
  c.runEpisodeControl({kind:'deactivate',slot:'left'},1);
  const id=posted[0].episodeId,emit=live=>{for(const cb of listeners)cb({id,event:'live',live});};
  emit({kind:'started',engine:'native',nativeWorld});await flush();
  /** One POSE frame, after changing the named hands. */
  const pose=(changes={})=>{for(const [name,change] of Object.entries(changes))Object.assign(state[name],change);
    quantum++;stream(poseFrame(id,quantum,posted.length,state));c=sync();};
  /** The engine ends the newest goal of this kind of the hand. */
  const end=(slot,kind,status='done',outcomeClass='accepted')=>{const seq=posted.map((p,i)=>p.command==='setGoal'&&p.goal.slot===slot&&p.goal.kind===kind?i+1:0).reduce((a,b)=>Math.max(a,b),0);
    assert.ok(seq,`a ${kind} of the ${slot} hand was sent`);
    emit({kind:'goal',slot,goal:kind,status,outcomeClass,revision:quantum+1,inputSeq:seq,setSeq:seq});};
  const fire=(type,more)=>{padElement.dispatchEvent(Object.assign(new Event(type,{cancelable:true}),{repeat:false,...more}));c=sync();};
  pose();end('left','deactivate');pose();await flush();
  if(handsMode){
    visibility='visible';
    window.document=document;
    document.hasFocus=()=>true;
    document.documentElement.dataset.handsMode='show';
    c=sync();
  }
  return {posted,pose,end,sync,emit,
    operation:async port=>{
      const {HandsOperation}=await server.ssrLoadModule('/src/hands-operation.ts');
      return new HandsOperation({controller:()=>c,win:window,changed(){},...port});
    },
    c:()=>c,
    select(slot){c.selectSlot(slot);c=sync();},
    async settle(){await flush();await flush();c=sync();},
    down:(code,more)=>fire('keydown',{code,...more}),up:code=>fire('keyup',{code}),
    /** A primary pointer event on the operative field. */
    pointer(type,x,y,more={}){viewport.dispatchEvent(Object.assign(new Event(type,{cancelable:true}),{button:0,buttons:type==='pointerup'?0:1,isPrimary:true,pointerId:1,pointerType:'mouse',clientX:x,clientY:y,shiftKey:false,...more}));c=sync();},
    /** The engine refuses the newest goal of the hand before doing anything of it. */
    async refuse(slot,reason='SIMULATION_BEHIND',upTo=posted.length){const seq=posted.slice(0,upTo).map((p,i)=>p.command==='setGoal'&&p.goal.slot===slot?i+1:0).reduce((a,b)=>Math.max(a,b),0);
      assert.ok(seq,`a goal of the ${slot} hand was sent`);
      emit({kind:'inputEffects',revision:null,effects:[{inputSeq:seq,slot,status:'refused',revision:null,noEffectReason:reason}]});await flush();await flush();c=sync();},
    /** The commands of one hand from `from` on: a goal as kind[+apply][+motion], or 'cancel'. */
    said(slot,from=0){return posted.slice(from).flatMap(p=>p.command==='setGoal'&&p.goal.slot===slot?[p.goal.kind+(p.goal.apply?'+apply':'')+(p.goal.velocityMmPerSecond?'+moving':'')]:p.command==='cancelGoal'&&p.slot===slot?['cancel']:[]);},
    tick(){frames.splice(0).forEach(fn=>fn(performance.now()+32));c=sync();},
    goals:(slot,kind)=>posted.filter(p=>p.command==='setGoal'&&p.goal.slot===slot&&(!kind||p.goal.kind===kind)).map(p=>p.goal),
    /** What the moves of a hand sent from `from` on told its jaws: a number, or 'kept' for nothing. */
    jaws(slot,from=0){return posted.slice(from).filter(p=>p.command==='setGoal'&&p.goal.slot===slot&&['steer','move'].includes(p.goal.kind))
      .map(p=>p.goal.parameters?.jawOpeningMm??'kept');},
    close(){steering.close();hook.close();if(unassisted)display.showSandboxField(false);Object.assign(globalThis,before);}};
}
/** One short arrow move: down, a frame, up. */
export async function nudge(b){await b.settle();b.down('ArrowUp');b.tick();b.pose();b.up('ArrowUp');await b.settle();}
/** G on an empty hand, and the engine takes hold. */
export async function take(b,slot='right'){b.down('KeyG');b.up('KeyG');await b.settle();b.pose({[slot]:{grip:true,held:true}});b.end(slot,'grasp');b.pose();await b.settle();}
/** G on a loaded hand; the engine has not answered yet. */
export function release(b){b.down('KeyG');b.up('KeyG');}
export async function released(b,slot='right'){b.pose({[slot]:{grip:false,held:false}});b.end(slot,'release');b.pose();await b.settle();}
