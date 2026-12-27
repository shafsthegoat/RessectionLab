// What the hand cards and the tag say against what the viewer has drawn: the production Sandbox controls, mounted with a
// small hook runner (no DOM library here), fed the accepted-pose and frame events the app sends.
import test,{before,after,afterEach} from 'node:test';
import assert from 'node:assert/strict';
import * as React from 'react';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';

let server,cache,Controls;
/** Mounted controls; their timers are stopped after each test, passed or not. */
const mounted=[];
afterEach(()=>{for(const unmount of mounted.splice(0))unmount();});
const globals={document:Object.assign(new EventTarget(),{hidden:false,querySelector:()=>null,elementFromPoint:()=>null}),window:new EventTarget(),
  requestAnimationFrame:()=>1,cancelAnimationFrame(){}};
const held=Object.fromEntries(Object.keys(globals).map(name=>[name,Object.getOwnPropertyDescriptor(globalThis,name)]));
before(async()=>{
  cache=await mkdtemp(path.join(tmpdir(),'sandbox-drawn-'));
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({SandboxControls:Controls}=await server.ssrLoadModule('/src/SandboxControls.tsx'));
  for(const [name,value] of Object.entries(globals))Object.defineProperty(globalThis,name,{value,configurable:true,writable:true});
});
after(async()=>{
  for(const [name,descriptor] of Object.entries(held))descriptor?Object.defineProperty(globalThis,name,descriptor):delete globalThis[name];
  await server?.close();if(cache)await rm(cache,{recursive:true,force:true});
});

/** Runs a component's hooks across renders: state and refs kept, effects run when their dependencies change. */
function mount(Component,props){
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,cells=[];
  let index=0,pending=[],dirty=true,tree;
  const same=(a,b)=>!!a&&!!b&&a.length===b.length&&a.every((v,i)=>Object.is(v,b[i]));
  const effect=(fn,deps)=>{const cell=cells[index++]??={};if(!deps||!same(cell.deps,deps)){cell.deps=deps;pending.push(()=>{cell.cleanup?.();cell.cleanup=fn();});}};
  const hooks={useRef:value=>cells[index++]??={current:value},useMemo:fn=>{index++;return fn();},useEffect:effect,useLayoutEffect:effect,
    useState:value=>{const cell=cells[index++]??={value:typeof value==='function'?value():value};
      cell.set??=next=>{const v=typeof next==='function'?next(cell.value):next;if(!Object.is(v,cell.value)){cell.value=v;dirty=true;}};return [cell.value,cell.set];}};
  const render=()=>{
    while(dirty){
      dirty=false;index=0;const previous=internals.H;internals.H=hooks;
      try{tree=Component(props);}finally{internals.H=previous;}
      const run=pending;pending=[];for(const fn of run)fn();
    }
    return tree;
  };
  render();
  return {tree:render,redraw:()=>{dirty=true;render();},unmount:()=>{for(const cell of cells)cell?.cleanup?.();}};
}
function* walk(node){if(Array.isArray(node))for(const child of node)yield*walk(child);else if(node?.props){yield node;yield*walk(node.props.children);}}
const text=node=>Array.isArray(node)?node.map(text).join(''):node?.props?text(node.props.children):typeof node==='string'||typeof node==='number'?String(node):'';

const layers=['vein','artery','skull','dura'].map(kind=>({kind,provenance:'estimated'}));
const tool=(id,name,effect='remove')=>({id,name,category:'Removal',effect,materials:[],radiusMm:1.5});
/** The accepted pose of one hand, POSE revision 4. */
const hand=(patch={})=>({instrument:'cusa',position:[0,0,0],quaternion:[0,0,0,1],active:false,inserted:true,grip:false,held:false,contact:false,contactLimited:false,
  reactionN:0,softReactionN:0,stopForceN:0,placedReactionN:0,stiffForceN:0,stopTip:null,stopShaft:null,instrumentTip:null,instrumentShaft:null,...patch});
const vein=(stiffForceN,patch={})=>hand({contact:true,stopShaft:'vein',stiffForceN,stopForceN:stiffForceN??1,...patch});

function session({selected='right'}={}){
  const state={slot:selected,live:{left:hand({instrument:'frazier_suction'}),right:hand()}};
  const view={stateId:'accepted',steppingModelV1:{revision:3},nativeWorldV1:{},episodeDisplay:{episodeId:'native',hands:{}},
    catalog:[tool('cusa','CUSA'),tool('frazier_suction','Frazier sucker'),tool('tumor_forceps','Tumor forceps','grasp')],
    slots:{left:{...hand({instrument:'frazier_suction'}),parameters:{},grip:[]},right:{...hand(),parameters:{},grip:[]}}};
  const c={view,slot:selected,pending:false,error:null,episodeAvailable:true,episode:{episodeId:'native'},parameters:{},episodeHand:()=>null,selectSlot(){},runEpisodeControl(){},
    sandbox:{native:true,mode:'operate',status:{run:'running',text:'Running',clock:null},baselineRetained:true,pausing:false,resetting:false,ending:false,clockS:1,toolChanges:{},
      layers,incisionLine:null,handState:slot=>({...state.live[slot],engine:{id:'native',revision:1,inputSeq:1}}),handNote:()=>null,stoppedOn:()=>null,workingSpaceAt:()=>null,
      spaceAskable:()=>false,applying:()=>false,nextNoteFadeMs:()=>null,setMode(){},chooseTool(){},pause(){},resume(){},reset(){},placedInstrument:()=>null,measureSpace(){}}};
  const app=mount(Controls,{c,blocked:false,params:{}});
  mounted.push(app.unmount);
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const accept=async(quantum,slots)=>{
    const all={left:state.live.left,right:state.live.right,...slots};state.live=all;
    document.dispatchEvent(new CustomEvent('surgical-accepted-pose',{detail:{loopId:'native',quantum,inputSeq:quantum,slots:all}}));
    await settle();
  };
  /** The viewer submits a frame drawn with the poses of `poseRevision`. */
  const draw=async(poseRevision,drawn={})=>{
    document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{poseStateId:'episode:native:'+poseRevision,poseRevision,
      slots:{left:{instrument:'frazier_suction',visible:true,...drawn.left},right:{instrument:'cusa',visible:true,...drawn.right}}}}}));
    await settle();
  };
  const nodes=()=>[...walk(app.tree())];
  const line=label=>{const node=nodes().find(n=>n.props['aria-label']===label);return node?text(node):'';};
  return {state,c,accept,draw,line,right:()=>line('Right hand depth'),left:()=>line('Left hand touching'),
    depthState:()=>nodes().find(n=>n.props['aria-label']===(c.slot==='right'?'Right':'Left')+' hand depth')?.props['data-depth-state'],
    // A choice made in the panel: the props changed, nothing inside them did.
    redraw:()=>app.redraw(),
    tag:()=>nodes().find(n=>n.type?.name==='DepthChip')?.props.cue.text??''};
}

test('a name and its force come and go on the card and the tag with the pose the viewer draws, not with the newest accepted one',async()=>{
  const s=session();
  await s.accept(1,{right:hand()});await s.draw(1);
  assert.doesNotMatch(s.right()+s.tag(),/vein/);
  await s.accept(2,{right:vein(6.08984375)});
  assert.doesNotMatch(s.right()+s.tag(),/vein/,'the tool is not yet drawn against it');
  await s.draw(2);
  for(const words of [s.right(),s.tag()])assert.match(words,/estimated vein against the shaft · 6\.1 N · estimated vein loaded · tolerance UNKNOWN/);
  // Released, while the previous pose is still on screen.
  await s.accept(3,{right:hand()});
  for(const words of [s.right(),s.tag()])assert.match(words,/6\.1 N · estimated vein loaded/,'the drawn tool is still on it');
  await s.draw(3);
  assert.doesNotMatch(s.right()+s.tag(),/vein|6\.1/);
});

test('a force that changes is written with the frame that draws it, however soon after the last change, soft contact included',async()=>{
  const s=session();
  await s.accept(1,{right:vein(1.146484375),left:hand({instrument:'frazier_suction'})});await s.draw(1);
  assert.match(s.right(),/1\.1 N/);assert.equal(s.left(),'');
  await s.accept(2,{right:vein(7.453125),left:hand({instrument:'frazier_suction',contact:true,softReactionN:.42,stopForceN:.42})});await s.draw(2);
  assert.match(s.right(),/7\.5 N/);assert.match(s.tag(),/7\.5 N/);
  assert.equal(s.left(),'Tissue 0.42 N','onset of a soft contact alone, the other hand');
  await s.accept(3,{left:hand({instrument:'frazier_suction',contact:true,softReactionN:1.5,stopForceN:1.5})});await s.draw(3);
  assert.equal(s.left(),'Tissue 1.5 N');
  await s.accept(4,{left:hand({instrument:'frazier_suction'})});await s.draw(4);
  assert.equal(s.left(),'','a released soft contact leaves at once');
  // The last pose before a pause: no later pose comes, and the card holds its value.
  await s.accept(5,{right:vein(.58)});await s.draw(5);await s.draw(5);
  assert.match(s.right(),/0\.58 N/);
});

test('a frame naming a pose this page no longer holds keeps the words, and before any drawn pose the accepted one is said',async()=>{
  const s=session();
  await s.accept(1,{right:vein(.3)});
  assert.match(s.right(),/0\.30 N/,'no frame of this episode yet');
  await s.draw(1);await s.accept(2,{right:vein(.9)});await s.draw(999);
  assert.match(s.right(),/0\.30 N/);
  await s.draw(2);
  assert.match(s.right(),/0\.90 N/);
});

test('the other tool’s name never takes the drawn contact of the tool it replaced',async()=>{
  const s=session();
  await s.accept(1,{right:vein(.3)});await s.draw(1);
  await s.accept(2,{right:hand({instrument:'tumor_forceps',inserted:false})});
  assert.doesNotMatch(s.right()+s.tag(),/vein/);
});

/** The displayed surface 4.2 mm ahead of any tip along its shaft (`mm`), as the viewer's ray would find it. */
function surface(t,mm){
  const probe=event=>{if(event.detail.kind==='along')event.detail.reply({distance:10+mm,material:'brain',object:'field'});};
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>document.removeEventListener('operative-surface-probe',probe));
}
const later=(ms=200)=>new Promise(resolve=>setTimeout(resolve,ms));

test('the newly picked hand takes no depth, limit or tag from the other one',async t=>{
  surface(t,4.2);
  const s=session();
  await s.accept(1,{right:hand({contact:true,contactLimited:true}),left:hand({instrument:'frazier_suction',inserted:false})});await s.draw(1);await later();
  assert.match(s.right(),/held at the contact limit/);
  assert.match(s.tag(),/held at the contact limit/i);
  s.c.slot='left';s.redraw();
  assert.equal(s.line('Left hand depth'),'','a withdrawn hand has no depth, no contact and no limit');
  assert.equal(s.tag(),'');
  // And the other way: the distance of the hand just left is not the next one's before it is measured.
  await s.accept(2,{left:hand({instrument:'frazier_suction'}),right:hand({inserted:false})});await s.draw(2);await later();
  assert.match(s.line('Left hand depth'),/4\.2 mm ahead/);
  s.c.slot='right';s.redraw();
  assert.doesNotMatch(s.line('Right hand depth')+s.tag(),/mm ahead|Touching|contact limit/);
});

test('contact and the contact limit are said for the tick whose flags say them, and a surface close ahead is a distance, not a contact',async t=>{
  surface(t,.3);
  const s=session();
  await s.accept(1,{right:hand({contact:true,contactLimited:true})});await s.draw(1);await later();
  assert.equal(s.right(),'Touching · held at the contact limit');
  await s.accept(2,{right:hand()});await s.draw(2);
  assert.equal(s.right(),'Surface 0.3 mm ahead','the flags dropped and the words with them, at once');
  assert.equal(s.tag(),'Surface 0.3 mm ahead');
  assert.equal(s.depthState(),'above');
  // A shaft against bone with the surface ahead: the line says touching and so does its state, which the drivers read.
  await s.accept(3,{right:hand({stopShaft:'bone'})});await s.draw(3);
  assert.match(s.right(),/touching estimated bone against the shaft/);
  assert.equal(s.depthState(),'touching');
});

test('the tag stays inside the field and clear of the time and residual readout under it',async()=>{
  const {chipTop}=await server.ssrLoadModule('/src/SandboxDepth.tsx');
  const chip={left:500,right:680,height:66},readout={left:560,right:790,top:655};
  assert.equal(chipTop(300,chip,690,readout),300);
  assert.equal(chipTop(640,chip,690,readout),585,'above the readout it would cover');
  assert.equal(chipTop(640,{...chip,left:100,right:280},690,readout),624,'beside it, only kept inside the field');
  assert.equal(chipTop(640,chip,690),624,'no readout drawn');
});
