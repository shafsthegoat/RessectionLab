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

let server,cache,Controls,acceptedEventSlots;
/** Mounted controls; their timers are stopped after each test, passed or not. */
const mounted=[];
afterEach(()=>{for(const unmount of mounted.splice(0))unmount();});
const globals={document:Object.assign(new EventTarget(),{hidden:false,querySelector:()=>null,elementFromPoint:()=>null}),window:new EventTarget(),
  requestAnimationFrame:()=>1,cancelAnimationFrame(){}};
const held=Object.fromEntries(Object.keys(globals).map(name=>[name,Object.getOwnPropertyDescriptor(globalThis,name)]));
before(async()=>{
  cache=await mkdtemp(path.join(tmpdir(),'sandbox-drawn-'));
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({acceptedEventSlots}=await server.ssrLoadModule('/src/surgical-state-stream.ts'));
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
  let serial=0;
  const submitted=({detail:d})=>{
    if(d.kind==='submitted')d.reply(d.serial===serial&&d.episodeId==='native'?
      (state.surface===undefined?'frame:'+serial:state.surface):null);
  };
  document.addEventListener('operative-surface-probe',submitted);
  mounted.push(()=>document.removeEventListener('operative-surface-probe',submitted));
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const accept=async(quantum,slots)=>{
    const all={left:state.live.left,right:state.live.right,...slots};state.live=all;
    document.dispatchEvent(new CustomEvent('surgical-accepted-pose',{detail:{loopId:'native',quantum,inputSeq:quantum,slots:acceptedEventSlots(all)}}));
    await settle();
  };
  /** The viewer submits a frame drawn with the poses of `poseRevision`. */
  const draw=async(poseRevision,drawn={})=>{
    document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{serial:++serial,engineFrame:{poseStateId:'episode:native:'+poseRevision,poseRevision,
      slots:{left:{instrument:'frazier_suction',visible:true,...drawn.left},right:{instrument:'cusa',visible:true,...drawn.right}}}}}));
    await settle();
  };
  const nodes=()=>[...walk(app.tree())];
  const line=label=>{const node=nodes().find(n=>n.props['aria-label']===label);return node?text(node):'';};
  return {state,c,accept,draw,line,notice:()=>text(nodes().find(n=>n.props['aria-label']==='Inspect cut'&&n.props.role==='status')),right:()=>line('Right hand depth'),left:()=>line('Left hand touching'),
    depthState:()=>nodes().find(n=>n.props['aria-label']===(c.slot==='right'?'Right':'Left')+' hand depth')?.props['data-depth-state'],
    // A choice made in the panel: the props changed, nothing inside them did.
    redraw:()=>app.redraw(),unmount:app.unmount,
    tip:()=>nodes().find(n=>n.type?.name==='DepthChip')?.props.tip,
    tag:()=>nodes().find(n=>n.type?.name==='DepthChip')?.props.cue.text??''};
}

test('a line in hand reports drawn tissue force before parking, including on the unselected card',async()=>{
  const s=session(),instrument='scalp_hook',label='Left hand line load';
  s.c.view.catalog.push(tool(instrument,'Scalp hook on an elastic','retract'));
  await s.accept(1,{left:hand({instrument})});
  await s.draw(1,{left:{instrument,stayForceN:5.61}});
  assert.match(s.line(label),/Line in hand · 5\.6 N/);
  await s.draw(1,{left:{instrument,stayForceN:0}});
  assert.match(s.line(label),/no load/);
  await s.draw(1,{left:{instrument}});
  assert.equal(s.line(label),'');
  await s.draw(2,{left:{instrument,stayForceN:9}});
  assert.equal(s.line(label),'','unmatched pose');
  await s.accept(3,{left:hand({instrument,held:true,placedReactionN:2})});
  await s.draw(3,{left:{instrument,stayForceN:9}});
  assert.equal(s.line(label),'');
  assert.match(s.line('Left hand holding'),/2\.0 N/);
});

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

test('a missing frame match clears contact until the next match',async()=>{
  const s=session();
  await s.accept(1,{right:vein(.3)});
  assert.doesNotMatch(s.right(),/vein/);
  await s.draw(1);await s.accept(2,{right:vein(.9)});await s.draw(999);
  assert.match(s.right(),/unknown/i);
  await s.draw(2);
  assert.match(s.right(),/0\.90 N/);
  document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{poseStateId:'episode:native:2',poseRevision:2}}}));
  await later(0);
  assert.match(s.right(),/unknown/i);
  assert.doesNotMatch(s.right()+s.tag(),/vein/);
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

test('native depth waits for submission, can reuse a settled ray, and expires with the field or camera',async t=>{
  let count=0,clearance=4.2,obscured=false;
  const before=document.querySelector;
  const pane={dataset:{steerProjection:JSON.stringify({position:[0,0,100],target:[0,0,0],up:[0,1,0],verticalFovDeg:30})},
    getBoundingClientRect:()=>({left:0,top:0,width:400,height:300})};
  document.querySelector=()=>pane;
  const probe=({detail:d})=>{
    if(d.kind==='along'){count++;d.reply({distance:10+clearance,material:'brain',object:'field'});}
    if(d.kind==='under')d.reply(obscured?[0,0,5]:null);
  };
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>{document.querySelector=before;document.removeEventListener('operative-surface-probe',probe);});
  const s=session();
  s.state.surface='microscope:9';
  await s.accept(1,{right:hand()});
  const first=s.draw(1);
  assert.equal(count,0,'the anatomy-frame listener has returned without tracing a ray');
  await first;
  assert.equal(count,1);assert.match(s.right(),/4\.2 mm/);assert.ok(s.tip());
  await s.draw(1,{right:{visible:false}});
  assert.equal(count,1);assert.equal(s.tip(),null);
  await s.accept(2,{right:hand({position:[.1,0,0]})});
  clearance=2;await s.draw(2);
  assert.equal(count,2);assert.match(s.right(),/2\.0 mm/);
  s.state.surface='microscope:10';
  clearance=1;await s.draw(2);
  assert.equal(count,3);assert.match(s.right(),/1\.0 mm/);
  pane.dataset.steerProjection=JSON.stringify({...JSON.parse(pane.dataset.steerProjection),verticalFovDeg:32});
  obscured=true;
  await s.draw(2);assert.equal(count,4);assert.equal(s.tip(),null);assert.doesNotMatch(s.right(),/mm/);
  obscured=false;await s.draw(2);assert.equal(count,4);
  s.state.surface=null;
  await s.accept(3,{right:vein(1.2)});await s.draw(3);
  assert.equal(count,4);assert.match(s.right(),/vein.*1\.2 N/);assert.doesNotMatch(s.right(),/mm/);assert.equal(s.tip(),null);
});

test('a replaced frame, hand switch, episode switch or unmount retires a queued depth query',async t=>{
  let count=0;
  const probe=({detail:d})=>{if(d.kind==='along'){count++;d.reply({distance:12,material:'brain',object:'field'});}};
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>document.removeEventListener('operative-surface-probe',probe));
  const s=session();
  await s.accept(1,{right:hand()});await s.accept(2,{right:hand({inserted:false})});
  await Promise.all([s.draw(1),s.draw(2)]);
  assert.equal(count,0);assert.doesNotMatch(s.right(),/mm/);
  const change=s.draw(1);s.c.slot='left';s.redraw();await change;
  assert.equal(count,0);assert.doesNotMatch(s.line('Left hand depth'),/mm/);
  await s.draw(1);assert.equal(count,1);assert.match(s.line('Left hand depth'),/2\.0 mm/);
  const active=s.draw(1);
  document.dispatchEvent(new CustomEvent('anatomy-frame',{detail:{engineFrame:{poseStateId:'episode:other:1',poseRevision:1}}}));
  await active;assert.equal(count,1);assert.doesNotMatch(s.line('Left hand depth'),/mm/);
  const last=s.draw(1);s.unmount();await last;assert.equal(count,1);
});

test('native-depth-sync keeps the synchronous probe selectable',async t=>{
  const previous=window.resectionApi;
  window.resectionApi={viewerReferencePaths:['native-depth-sync']};
  let count=0;
  const probe=({detail:d})=>{if(d.kind==='along'){count++;d.reply({distance:12,material:'brain',object:'field'});}};
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>{window.resectionApi=previous;document.removeEventListener('operative-surface-probe',probe);});
  const s=session();
  await s.accept(1,{right:hand()});
  const first=s.draw(1);
  assert.equal(count,1);
  await first;assert.match(s.right(),/2\.0 mm/);
});

test('a drill says how deep its face is in the bone, measures the surface ahead from its face, and keeps the depth when it is withdrawn',async t=>{
  // The uncut bone lies at z = 0 and the drawn surface at the bottom of the bore, z = -4. The drill points down, its face 2 mm ahead of its pose.
  const probe=({detail:{kind,origin,reply}})=>{if(kind==='uncutBone')reply(origin[2]);if(kind==='along')reply({distance:origin[2]+4,material:'bone',object:'field'});};
  document.addEventListener('operative-surface-probe',probe);t.after(()=>document.removeEventListener('operative-surface-probe',probe));
  const s=session(),drill=(z,patch={})=>hand({instrument:'cranial_drill',position:[0,0,z],quaternion:[1,0,0,0],...patch}),shown={right:{instrument:'cranial_drill'}};
  s.c.view.catalog.push({...tool('cranial_drill','Cranial drill'),geometry:'burr',radiusMm:2});
  const bore=()=>s.line('Right hand bore depth');
  await s.accept(1,{right:drill(5)});await s.draw(1,shown);
  assert.equal(bore(),'');
  await s.accept(2,{right:drill(-1)});await s.draw(2,shown);
  assert.equal(bore(),'Burr 3.0 mm below the bone surface it entered');
  assert.match(s.right(),/Surface 1\.0 mm ahead/);
  await s.accept(3,{right:drill(-2,{contact:true,stopTip:'bone',stiffForceN:4,stopForceN:4})});await s.draw(3,shown);
  assert.equal(bore(),'Burr 4.0 mm below the bone surface it entered');
  assert.match(s.right(),/stopped on estimated bone at the tip · 4\.0 N/i);assert.doesNotMatch(s.right(),/ahead/,'the face stands on it');
  s.state.surface=null;await s.draw(3,shown);
  assert.equal(bore(),'','no stale bore depth when the scene changes before the probe');
  s.state.surface=undefined;
  await s.draw(3);
  assert.equal(bore(),'','the displayed tool does not match the inserted burr');
  await s.accept(4,{right:drill(60,{inserted:false})});await s.draw(4);
  assert.equal(bore(),'Last bore 4.0 mm below the bone surface');
  await s.accept(1,{right:drill(5)});await s.draw(1,shown);
  assert.equal(bore(),'','another start');
});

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

test('the contact limit stays with the grazing hand across a change of selection',async()=>{
  const s=session();
  await s.accept(1,{right:vein(null),left:hand({instrument:'frazier_suction',contact:true,contactLimited:true,stopShaft:'bone'})});
  await s.draw(1);
  assert.match(s.left(),/bone against the shaft · no load · held at the contact limit/);
  assert.match(s.right(),/force unknown · estimated vein may be loaded/);
  assert.doesNotMatch(s.right()+s.tag(),/contact limit/);
  s.c.slot='left';s.redraw();await s.draw(1);
  assert.match(s.line('Left hand depth'),/bone against the shaft · no load · held at the contact limit/);
  assert.doesNotMatch(s.line('Right hand touching'),/contact limit/);
});

test('contact and the contact limit are said for the tick whose flags say them, and a surface close ahead is a distance, not a contact',async t=>{
  surface(t,.3);
  const s=session();
  await s.accept(1,{right:hand({contact:true,contactLimited:true})});await s.draw(1);await later();
  assert.equal(s.right(),'Touching · held at the contact limit');
  await s.accept(2,{right:hand()});await s.draw(2);
  assert.equal(s.right(),'Surface 0.3 mm ahead on axis only','the flags dropped and the words with them, at once');
  assert.equal(s.tag(),s.right());
  assert.equal(s.depthState(),'above');
  // A shaft against bone with the surface ahead: the line says touching and so does its state, which the drivers read.
  await s.accept(3,{right:hand({stopShaft:'bone'})});await s.draw(3);
  assert.match(s.right(),/touching estimated bone against the shaft/);
  assert.equal(s.tag(),s.right());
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

test('distance and grip follow the drawn pose together, including a skipped frame',async t=>{
  const probe=e=>{if(e.detail.kind==='along')e.detail.reply({distance:5-e.detail.origin[2],material:'brain',object:'field'});};
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>document.removeEventListener('operative-surface-probe',probe));
  const s=session();
  await s.accept(1,{right:hand()});await s.draw(1);
  await s.accept(2,{right:hand({position:[0,0,1]})});
  await s.accept(3,{right:hand({position:[0,0,4],grip:true,held:true})});await later();
  assert.match(s.right(),/5.0 mm ahead/);
  assert.equal(s.line('Right hand holding'),'');
  await s.draw(2);assert.match(s.tag(),/4.0 mm ahead/);
  await s.draw(3);assert.match(s.tag(),/1.0 mm ahead/);assert.match(s.line('Right hand holding'),/Holding/);
  await s.draw(999);assert.match(s.right(),/unknown/i);assert.equal(s.tag(),'');assert.equal(s.line('Right hand holding'),'');
});

test('a blade describes the observed translation in its rolled plane',async()=>{
  const s=session();
  s.c.view.catalog.push(tool('scalpel','Scalpel','incise'));
  const show=async(q,x,quaternion=[0,0,0,1])=>{
    await s.accept(q,{right:hand({instrument:'scalpel',position:[x,0,0],quaternion})});
    await s.draw(q,{right:{instrument:'scalpel'}});
  };
  await show(1,0);await show(2,1);assert.match(s.line('Right hand blade'),/edge leads/i);
  await show(3,2,[0,0,Math.SQRT1_2,Math.SQRT1_2]);assert.match(s.line('Right hand blade'),/flat is across/i);
  await show(4,2);assert.doesNotMatch(s.line('Right hand blade'),/leads|across/i);
  // At a stiff stop the idle contact solver can rock the blade by a few hundredths.
  for(const [q,x] of [[5,2.0001],[6,2.041],[7,2.01]]){
    await show(q,x,[0,0,Math.SQRT1_2,Math.SQRT1_2]);
    assert.doesNotMatch(s.line('Right hand blade'),/leads|across|roll/i);
  }
  await show(8,2.09,[0,0,Math.SQRT1_2,Math.SQRT1_2]);
  assert.match(s.line('Right hand blade'),/flat is across/i);
});

test('a tip behind the displayed surface has no positive clearance or projected marker',async t=>{
  const prior=document.querySelector;
  document.querySelector=()=>({dataset:{steerProjection:JSON.stringify({position:[0,0,100],target:[0,0,0],up:[0,1,0],verticalFovDeg:30})},
    getBoundingClientRect:()=>({left:0,top:0,width:400,height:300})});
  let distance=10.6;
  const probe=e=>e.detail.reply(e.detail.kind==='under'?[0,0,5]:{distance,material:'brain',object:'field'});
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>{document.querySelector=prior;document.removeEventListener('operative-surface-probe',probe);});
  const s=session();
  await s.accept(1,{right:hand()});await s.draw(1);
  assert.doesNotMatch(s.right(),/ahead/);assert.equal(s.tag(),'');
  distance=7;await s.accept(2,{right:hand({contact:true})});await s.draw(2);
  assert.equal(s.right(),'Touching');assert.doesNotMatch(s.tag(),/mm/);
});

test('a failed inspection of an old cut stops describing the field on the next hand input',()=>{
  const s=session();
  for(const state of ['hidden','none']){
    document.dispatchEvent(new CustomEvent('operative-inspect-state',{detail:{state}}));
    assert.ok(s.notice());
    document.dispatchEvent(new CustomEvent('operative-hand-input',{detail:{slot:'left'}}));
    assert.equal(s.notice(),'');
  }
});

test('the native depth line measures from the closed cutting face in the drawn pose, even after tilt and exchange',async t=>{
  const s=session(), drill={instrument:'cranial_drill'};
  s.c.view.catalog.push(tool(drill.instrument,'Cranial drill','burr'));
  const tube={start:[0,0,-2],end:[0,0,2],outerRadius:2,innerRadius:.1,openBore:false};
  s.c.view.nativeWorldV1.assembliesV1=[{...drill,parts:[],flatTube:tube},
    {instrument:'cusa',parts:[],flatTube:{...tube,openBore:true}}];
  s.redraw();
  // Plane at z=2.1. The ray always starts 10 mm behind the tracked point.
  const probe=e=>{
    const {kind,origin,direction,reply}=e.detail;
    if(kind==='along')reply({distance:(2.1-origin[2])/direction[2],material:'skull',object:'field'});
  };
  document.addEventListener('operative-surface-probe',probe);
  t.after(()=>document.removeEventListener('operative-surface-probe',probe));
  await s.accept(1,{right:hand(drill)});await s.draw(1,{right:drill});
  assert.equal(s.right(),'Surface 0.1 mm ahead on axis only');
  const q=[0,Math.sin(Math.PI/6),0,Math.cos(Math.PI/6)];
  await s.accept(2,{right:hand({...drill,quaternion:q})});await s.draw(2,{right:drill});
  assert.equal(s.right(),'Surface 2.2 mm ahead on axis only');
  await s.accept(3,{right:hand()});await s.draw(3);
  assert.equal(s.right(),'Surface 2.1 mm ahead on axis only');
});

test('jaws report attached, free or mixed holds at the drawn revision even without surface contact',async()=>{
  const s=session(), card=()=>s.line('Right hand holding'), draw=n=>s.draw(n,{right:{instrument:'tumor_forceps'}});
  const jaws=fields=>hand({instrument:'tumor_forceps',grip:true,held:true,gripReactionN:.016,...fields});
  await s.accept(1,{right:jaws({gripContents:'attached'})});await draw(1);
  assert.match(card(),/Attached tissue · 0.02 N/);
  await s.accept(2,{right:jaws({gripContents:'free'})});
  assert.match(card(),/Attached tissue/);
  await draw(2);assert.match(card(),/Free piece · 0.02 N/);
  await s.accept(3,{right:jaws({gripContents:'mixed'})});await draw(3);
  assert.match(card(),/Attached tissue and free piece/);
  await s.accept(4,{right:jaws({gripContents:undefined})});await draw(4);
  assert.equal(card(),'Jaws gripping');
  await s.accept(5,{right:jaws({grip:false,held:false})});await draw(5);
  assert.equal(card(),'');
});
