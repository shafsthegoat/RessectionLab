// What the Sandbox panel shows and hides, rendered from the production components with a fake controller. The
// Rehearse panel with the flag off is the one the other disclosure tests already pin.
import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import * as React from 'react';
import {mkdtemp,mkdir,rm} from 'node:fs/promises';
import {createServer} from 'vite';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
let server,cache,Panel,Controls,Tray,Steering;
before(async()=>{
  const output=fileURLToPath(new URL('../../testcases/outputs/sandbox-20261213/m1a/',import.meta.url));await mkdir(output,{recursive:true});cache=await mkdtemp(path.join(output,'test-vite-'));
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({SurgicalPanel:Panel}=await server.ssrLoadModule('/src/SurgicalPanel.tsx'));
  ({SandboxControls:Controls,ToolTray:Tray}=await server.ssrLoadModule('/src/SandboxControls.tsx'));
  ({LiveManipulation:Steering}=await server.ssrLoadModule('/src/LiveManipulation.tsx'));
});
after(async()=>{await server?.close();if(cache)await rm(cache,{recursive:true,force:true});});
function* walk(node,parents=[]){if(Array.isArray(node)){for(const child of node)yield*walk(child,parents);}else if(node?.props){yield {node,parents};yield*walk(node.props.children,[...parents,node]);}}
const nodes=tree=>[...walk(tree)].map(x=>x.node);
const text=node=>Array.isArray(node)?node.map(text).join(''):node?.props?text(node.props.children):typeof node==='string'||typeof node==='number'?String(node):'';
const find=(tree,type,label)=>nodes(tree).find(n=>n.type===type&&(n.props['aria-label']===label||text(n)===label));
const named=(tree,name)=>nodes(tree).find(n=>n.type?.name===name);
const byText=(tree,type,label)=>nodes(tree).find(n=>n.type===type&&text(n).trim()===label);

function controller(sandbox={},slots={}){
  const calls=[],hand={position:[0,0,-5],quaternion:[0,0,0,1],parameters:{},instrument:'cusa',inserted:false,active:false,grip:[]};
  const view={stateId:'accepted',steppingModelV1:{revision:3,worldClockHz:40},
    scene:{sceneId:'scene',shape:[2,2,2],resolutionMm:[1,1,1],affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],regions:[],approximations:[],environment:{target:{initialVolumeMm3:10}}},
    catalog:[{id:'cusa',name:'CUSA / ultrasonic aspirator',category:'Removal',effect:'remove',materials:[],radiusMm:1.5},{id:'bipolar_forceps',name:'Bipolar forceps',category:'Energy',effect:'coagulate',materials:[],radiusMm:1},
      {id:'brain_retractor',name:'Brain retractor',category:'Manipulation',effect:'retract',materials:[],radiusMm:3},{id:'tumor_forceps',name:'Tumor forceps',category:'Manipulation',effect:'grasp',materials:[],radiusMm:1.5}],
    slots:{left:{...hand,instrument:'bipolar_forceps',...slots.left},right:{...hand,...slots.right}},metrics:{elapsedSeconds:0,targetRemovedMm3:0,nonTargetRemovedMm3:0},
    removed:[],moved:[],cuts:[],contact:[],thermal:{},fluid:{},history:[],
    operativeExposureV1:undefined};
  const result={caseHash:'case',branchId:'episode',branches:[{id:'episode',steps:3}],position:3,view,outcome:null,
    practiceEpisode:{episodeId:'episode',parent:{branchId:'main',position:3,stateId:'start',checkpointSeal:'seal'}}};
  return {view,result,calls,preview:null,slot:'right',pose:hand,path:[],parameters:{},pending:false,mode:'navigate',playbackVersion:0,error:null,
    episodeAvailable:true,episode:{episodeId:'episode',message:null,behind:false,last:null,paused:false,simulatedS:4.25},
    sandbox:{active:true,mode:'operate',baselineRetained:true,pausing:false,resetting:false,ending:false,intent:'run',
      status:{run:'running',text:'Running · real time',clock:'4.2 s simulated'},clockS:4.25,toolChanges:{},handNote:()=>null,stoppedOn:()=>null,workingSpaceAt:()=>null,spaceAskable:()=>false,nextNoteFadeMs:()=>null,applying:()=>false,
      chooseTool:(slot,id)=>calls.push(['tool',slot,id]),
      setMode:m=>calls.push('mode:'+m),exchange:(slot,id)=>calls.push(['exchange',slot,id]),pause:()=>calls.push('pause'),resume:()=>calls.push('resume'),
      reset:()=>calls.push('reset'),end:()=>calls.push('end'),leave:()=>calls.push('leave'),begin:()=>{},startIdle:()=>true,practiceResumed:()=>false,...sandbox},
    run:async()=>true,cancel(){},pauseFullCase(){},stopPlayback(){},startPlayback:()=>true,setMode(){},setPose(){},selectSlot:s=>calls.push('select:'+s),
    setParameters(){},clearPreview(){},action:()=>({}),create(){},runEpisodeControl:goal=>calls.push(['goal',goal]),setPlaybackDisplay(){},episodeHand:()=>null};
}
function withHooks(states,fn){
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  const queue=[...states];
  internals.H={useLayoutEffect:()=>{},useMemo:fn=>fn(),useRef:value=>({current:value}),useState:value=>[queue.length?queue.shift():typeof value==='function'?value():value,()=>{}],useEffect:()=>{}};
  try{return fn();}finally{internals.H=previous;}
}
const panel=(c,props={})=>withHooks([],()=>Panel({c,available:true,onFixture(){},...props}));
const controls=(c,states=[])=>withHooks(states,()=>Controls({c,blocked:false,params:{}}));
const trayOf=(c,props={})=>{const el=named(controls(c),'ToolTray');return withHooks([],()=>Tray({...el.props,...props}));};

test('the Sandbox panel keeps hands, steering, exposure and view controls and drops the procedure controls',()=>{
  const c=controller(),tree=panel(c,{sandbox:true,preparedEntry:true});
  const root=find(tree,'section','Surgical instrument toolbox');
  assert.equal(root.props['data-sandbox'],'');
  assert.ok(named(tree,'SandboxControls'));
  for(const label of ['Replay controls','Manual instrument actions','Current rehearsal state','Instrument practice'])
    assert.equal(find(tree,'section',label),undefined,label);
  const all=text(tree);
  for(const gone of ['Place tool','Move tool','Apply tool','Activate tool','Observe interval','Release tool','Jog and commit','Practice from this verified state','Resume saved state','Stepping law','Saved state'])
    assert.ok(!all.includes(gone),gone);
  assert.ok(!named(tree,'ResectionAssessmentPanel')&&!named(tree,'WalkthroughCue')&&!named(tree,'CranialPracticeTask')&&!named(tree,'PracticeControls'));
  assert.ok(nodes(tree).some(n=>n.type==='summary'&&text(n)==='Tool settings'),'collapsed tool settings');
  assert.ok(nodes(tree).some(n=>n.type==='summary'&&text(n)==='Source and model details'),'collapsed source and model details');
  assert.ok(nodes(tree).some(n=>n.type==='summary'&&text(n)==='Field and anatomy display'));
  for(const detail of nodes(tree).filter(n=>n.type==='details'))assert.equal(detail.props.open,undefined,'every disclosure starts closed');
});

test('the Sandbox panel with the flag off is the Rehearse panel',()=>{
  const c=controller(),tree=panel(c,{preparedEntry:true});
  assert.ok(find(tree,'section','Replay controls')||nodes(tree).some(n=>n.props?.['aria-label']==='Replay controls'||n.type==='details'&&text(n.props.children?.[0])==='Replay details'));
  assert.ok(!named(tree,'SandboxControls'));
  assert.ok(named(tree,'PracticeControls'));
});

test('a missing prepared state shows the opening notice, never an invented panel',()=>{
  const c=controller();c.view=null;c.result=null;c.pending=true;
  const tree=panel(c,{sandbox:true});
  assert.match(text(tree),/Opening the prepared field/);
  assert.ok(!named(tree,'SandboxControls'));
});

test('status, Pause and Reset follow the engine state; Operate arms steering only while running',()=>{
  let tree=controls(controller());
  const section=find(tree,'section','Sandbox controls');
  assert.equal(section.props['data-sandbox-run'],'running');
  assert.equal(section.props['data-sandbox-mode'],'operate');
  assert.match(text(nodes(tree).find(n=>n.props?.className==='sandbox-status')),/Running · real time · 4\.2 s simulated/);
  assert.doesNotMatch(text(nodes(tree).find(n=>n.props?.className==='sandbox-status')),/Accepted|Contact limit|refused/i,'the status line carries no outcome words');
  assert.ok(find(tree,'button','Pause')&&!find(tree,'button','Resume'));
  assert.equal(named(tree,'LiveManipulation').props.armed,true);
  tree=controls(controller({status:{run:'paused',text:'Paused',clock:'4.2 s simulated'}}));
  assert.ok(find(tree,'button','Resume')&&!find(tree,'button','Pause'));
  assert.equal(named(tree,'LiveManipulation').props.armed,false,'a paused Sandbox sends no tool input');
  tree=controls(controller({mode:'navigate'}));
  assert.equal(named(tree,'LiveManipulation').props.armed,false,'Navigate sends no tool input');
  assert.match(text(tree),/Navigate: drag orbits the camera/);
  assert.equal(byText(tree,'button','Operate').props['aria-pressed'],false);
  assert.equal(byText(tree,'button','Navigate').props['aria-pressed'],true);
  tree=controls(controller({resetting:true,status:{run:'resetting',text:'Resetting',clock:null}}));
  assert.equal(find(tree,'button','Reset').props.disabled,true);
  assert.equal(named(tree,'LiveManipulation').props.armed,false);
});

test('Reset asks first with the declared sentence and acts only on its own confirmation',()=>{
  const c=controller();
  let tree=controls(c);
  assert.ok(!nodes(tree).some(n=>n.props?.role==='alert'&&text(n).includes('Reset discards')));
  nodes(tree).find(n=>n.type==='button'&&n.props['aria-label']==='Reset').props.onClick();   // asks (state is not re-rendered here)
  assert.deepEqual(c.calls,[],'the first click resets nothing');
  tree=controls(c,[true]);
  const ask=nodes(tree).find(n=>n.props?.role==='alert'&&text(n).includes('Reset discards'));
  assert.ok(ask);
  assert.match(text(ask),/Reset discards everything done in this Sandbox session\./);
  nodes(ask).find(n=>n.type==='button'&&n.props['aria-label']==='Confirm reset').props.onClick();
  assert.deepEqual(c.calls,['reset']);
  tree=controls(controller({baselineRetained:false}));
  assert.equal(find(tree,'button','Reset').props.disabled,true,'no retained start, no reset');
});

/** The panel with state that survives a re-render and its effects run over a fake window, so a question it asks can be followed. */
function mounted(c,props={}){
  const states=[],refs=[],effects=[];let state=0,ref=0,cleanups=[];
  const win=new EventTarget(),globals={window:win,document:Object.assign(new EventTarget(),{hidden:false,querySelector:()=>null,documentElement:{dataset:{}}})};
  const before=Object.fromEntries(Object.keys(globals).map(name=>[name,globalThis[name]]));Object.assign(globalThis,globals);
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  const render=()=>{
    for(const cleanup of cleanups.splice(0))cleanup();
    state=0;ref=0;effects.length=0;
    internals.H={useLayoutEffect:()=>{},useMemo:fn=>fn(),useRef:value=>refs[ref++]??=({current:value}),useEffect:fn=>effects.push(fn),
      useState:initial=>{const i=state++;if(!(i in states))states[i]=typeof initial==='function'?initial():initial;return [states[i],value=>{states[i]=typeof value==='function'?value(states[i]):value;}];}};
    let tree;
    try{tree=Controls({c,blocked:false,params:{},...props});}finally{internals.H=previous;}
    cleanups=effects.map(fn=>fn()).filter(Boolean);
    return tree;
  };
  return {render,key:code=>win.dispatchEvent(Object.assign(new Event('keydown',{cancelable:true}),{code,repeat:false,ctrlKey:false,metaKey:false,altKey:false,shiftKey:false})),
    done(){for(const cleanup of cleanups.splice(0))cleanup();Object.assign(globalThis,before);}};
}

test('a Reset or World question puts both hands down, gives the keyboard to its safe answer and holds the tool keys',()=>{
  const switched=[],world={options:[{id:'intact',label:'Intact head',current:false},{id:'prepared',label:'Prepared exposure (assumed)',current:true}],
    start:null,opening:null,error:null,onSwitch:id=>switched.push(id)};
  for(const question of ['reset','world']){
    const c=controller({native:true,handState:()=>({instrument:'cusa',engine:{id:'other'}})});
    const panel=mounted(c,{world});
    try{
      let tree=panel.render();
      assert.equal(named(tree,'LiveManipulation').props.armed,true);
      const worldPart=()=>{const el=named(tree,'WorldSwitch');return withHooks([],()=>el.type(el.props));};
      if(question==='reset')find(tree,'button','Reset').props.onClick();
      else byText(worldPart(),'button','Intact head').props.onClick();
      tree=panel.render();
      assert.equal(named(tree,'LiveManipulation').props.armed,false,question+': no key or drag reaches a tool while the question is up');
      const keep=byText(question==='reset'?tree:worldPart(),'button','Keep working');
      assert.equal(keep.props.autoFocus,true,question+': Enter and Space answer with the button that changes nothing');
      const calls=c.calls.length;
      for(const code of ['KeyK','KeyM','KeyL','Tab','BracketRight'])panel.key(code);
      assert.equal(c.calls.length,calls,question+': the tool and session keys wait for the answer');
      keep.props.onClick();
      tree=panel.render();
      assert.equal(named(tree,'LiveManipulation').props.armed,true,question+': armed again after the answer');
      panel.key('KeyK');
      assert.equal(c.calls.at(-1),'pause');
      assert.deepEqual(switched,[]);
    }finally{panel.done();}
  }
});

test('each hand card shows its tool, its state, a Withdraw button and no native selector',()=>{
  const c=controller({},{left:{inserted:true,active:true},right:{}});
  const tree=controls(c);
  assert.ok(!nodes(tree).some(n=>n.type==='select'),'no native select in the Sandbox');
  assert.equal(find(tree,'button','Withdraw left hand').props.disabled,false);
  assert.equal(find(tree,'button','Withdraw right hand').props.disabled,true,'a withdrawn hand has nothing to withdraw');
  find(tree,'button','Withdraw left hand').props.onClick({timeStamp:1});
  assert.deepEqual(c.calls.at(-1),['goal',{kind:'withdraw',slot:'left'}]);
});

test('the tool tray lists the episode catalogue by category for the selected hand and one click changes the tool',()=>{
  const c=controller();
  const tray=trayOf(c);
  assert.equal(tray.props['aria-label'],'Right hand tools');
  const groups=nodes(tray).filter(n=>n.props?.role==='group'&&n.type==='div'&&n.props.className==='sandbox-tray-group').map(g=>g.props['aria-label']);
  assert.deepEqual(groups,['Removal','Manipulation','Energy'],'groups follow the tray order of the catalogue categories');
  const tools=nodes(tray).filter(n=>n.type==='button').map(b=>b.props['aria-label']);
  assert.deepEqual(tools,['CUSA / ultrasonic aspirator','Brain retractor','Tumor forceps','Bipolar forceps']);
  const current=nodes(tray).find(n=>n.type==='button'&&n.props['aria-label']==='CUSA / ultrasonic aspirator');
  assert.equal(current.props['aria-pressed'],true);
  assert.match(current.props.className,/is-current/);
  assert.equal(nodes(tray).find(n=>n.type==='button'&&n.props['aria-label']==='Bipolar forceps').props['aria-pressed'],false);
  const bipolar=nodes(tray).find(n=>n.type==='button'&&n.props['aria-label']==='Bipolar forceps');
  bipolar.props.onClick({timeStamp:1});
  assert.deepEqual(c.calls.at(-1),['tool','right','bipolar_forceps']);
  // the other hand's tray follows the selection
  const left=controller();left.slot='left';
  assert.equal(trayOf(left).props['aria-label'],'Left hand tools');
});

test('a native tray click runs the current hand command even when the buttons were reused',()=>{
  const c=controller({native:true}),ref={current:c.sandbox.chooseTool};
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  let memo,prior;
  internals.H={useRef:()=>ref,useLayoutEffect:fn=>fn(),useMemo:(fn,deps)=>{
    if(!prior||deps.some((v,i)=>!Object.is(v,prior[i])))memo=fn();
    prior=deps;return memo;
  }};
  try{
    const button=()=>find(Tray({c,slot:c.slot,disabled:false,reason:null}),'button','Bipolar forceps');
    const first=button();
    c.sandbox.chooseTool=(slot,id)=>c.calls.push(['updated',slot,id]);
    assert.equal(button(),first);
    first.props.onClick({timeStamp:1});
    assert.deepEqual(c.calls,[['updated','right','bipolar_forceps']]);
    c.view.slots.right.instrument='bipolar_forceps';
    assert.equal(button().props['aria-pressed'],true);
  }finally{internals.H=previous;}
});

test('while paused or changing the tray says why it is off; a missing stream is stated, not hidden',()=>{
  let c=controller({status:{run:'paused',text:'Paused',clock:null}});
  let tray=trayOf(c);
  let bipolar=nodes(tray).find(n=>n.type==='button'&&n.props['aria-label']==='Bipolar forceps');
  assert.equal(bipolar.props.disabled,true);
  assert.match(bipolar.props.title,/Resume to change tools/);
  const current=nodes(tray).find(n=>n.type==='button'&&n.props['aria-label']==='CUSA / ultrasonic aspirator');
  assert.equal(current.props.disabled,false,'the current tool stays readable');
  c=controller({toolChanges:{right:{stage:'withdrawing',to:'bipolar_forceps',message:null}}});
  let tree=controls(c);
  assert.equal(text(find(tree,'small','Right hand progress')),'Withdrawing…');
  assert.equal(named(tree,'ToolTray').props.disabled,true,'one change at a time');
  assert.equal(named(tree,'LiveManipulation').props.armed,true,'the other hand stays armed; the changing one is closed inside the steering');
  assert.equal(text(find(trayOf(c),'p','Right hand tool change')),'Withdrawing…');
  tree=controls(controller({toolChanges:{right:{stage:null,to:'bipolar_forceps',message:'Release the held tissue first (press G), then choose the tool.'}}}));
  assert.match(text(find(tree,'small','Right hand tool change stopped')),/Release the held tissue first/);
  c=controller();c.episodeAvailable=false;
  tree=controls(c);
  assert.match(text(tree),/binary state stream/);
  assert.equal(find(tree,'button','Pause').props.disabled,true);
  const old=controller();old.view.steppingModelV1={revision:2};
  assert.match(text(controls(old)),/does not declare the persistent episode/);
});

test('a hand card shows what it holds and its last effect, and the effect text replaces nothing on the status line',()=>{
  const c=controller({handNote:slot=>slot==='right'?{text:'Removed tissue.',tone:'effect',at:1}:null},{right:{instrument:'brain_retractor'}});
  c.view.episodeDisplay={hands:{left:{grip:false,held:false},right:{grip:false,held:true,contact:false,contactLimited:false,outcomeClass:null}}};
  const tree=controls(c);
  assert.match(text(find(tree,'small','Right hand holding')),/^Holding tissue$/);
  assert.equal(find(tree,'small','Left hand holding'),undefined);
  assert.equal(text(find(tree,'small','Right hand last effect')),'Last effect · Removed tissue.');
  const status=panel=>text(nodes(panel).find(n=>n.props?.className==='sandbox-status'));
  assert.equal(status(tree),status(controls(controller())));
  assert.equal(find(tree,'small','Left hand last effect'),undefined);
});

test('a current hold needs the frame even when a newer accepted pose exists',()=>{
  const c=controller({native:true},{right:{instrument:'brain_retractor',inserted:true}}),drawn=held=>{c.view.episodeDisplay={episodeId:'episode',hands:{right:{grip:false,held,contact:true,contactLimited:false,outcomeClass:null}}};};
  const card=held=>find(controls(c,[false,0,{loopId:'episode',quantum:17,inputSeq:9,slots:{right:{instrument:'brain_retractor',inserted:true,active:false,grip:false,held}}}]),'small','Right hand holding');
  drawn(false);
  assert.equal(card(true),undefined);
  drawn(true);
  assert.equal(card(false),undefined);
});

test('Rehearse is unchanged with the Sandbox off: the panel keeps its native controls',()=>{
  const c=controller(),tree=panel(c,{preparedEntry:true});
  assert.ok(!named(tree,'SandboxControls'));
  assert.ok(named(tree,'PracticeControls'));
});

test('each hand card has a Bring button (F) that asks for the working point; the selected hand shows its depth line; a grip that took nothing says so',()=>{
  const c=controller({bring:(slot,point)=>c.calls.push(['bring',slot,point]),handState:()=>null},{right:{instrument:'frazier_suction',inserted:true,active:true}});
  c.view.catalog.push({id:'frazier_suction',name:'Frazier suction',category:'Fluid',effect:'suction',materials:[],radiusMm:1});
  c.view.episodeDisplay={hands:{left:{grip:false,held:false,contact:false,contactLimited:false,outcomeClass:null},right:{grip:false,held:false,contact:false,contactLimited:false,outcomeClass:null}}};
  c.view.physics={suctionTractionV1:{enabled:true,profile:{schema:'resectionlab.suction-traction.v2'}}};
  const cue={of:'right:frazier_suction',cue:{state:'above',text:'3.0 mm above the surface',words:'3.0 mm above the surface',atLimit:false,mm:3},tip:null,material:null};
  const tree=controls(c,[false,0,null,cue]);
  const bring=find(tree,'button','Bring right hand to the working point');
  assert.ok(bring,'a Bring button on the right hand card');assert.ok(find(tree,'button','Bring left hand to the working point'));
  assert.equal(bring.props.disabled,false);
  const had=globalThis.document;globalThis.document={querySelector:()=>null,elementFromPoint:()=>null,querySelectorAll:()=>[]};const hadRaf=globalThis.requestAnimationFrame;globalThis.requestAnimationFrame=()=>0;
  try{bring.props.onClick({timeStamp:1});}finally{if(had===undefined)delete globalThis.document;else globalThis.document=had;if(hadRaf===undefined)delete globalThis.requestAnimationFrame;else globalThis.requestAnimationFrame=hadRaf;}
  assert.deepEqual(c.calls.at(-1),['bring','right',null],'no pointer over the field: the hand\'s own rules choose the point');
  assert.equal(text(find(tree,'small','Right hand depth')),'3.0 mm above the surface','the selected hand shows its depth');
  assert.equal(find(tree,'small','Left hand depth'),undefined,'the other hand shows none');
  assert.equal(find(tree,'small','Right hand depth').props['data-depth-state'],'above');
  assert.equal(text(find(tree,'small','Right hand holding')),'Suction on · nothing gripped');
  assert.equal(find(tree,'small','Left hand holding'),undefined);
  const busy=controller({bring(){},toolChanges:{right:{stage:'moving',to:'',message:null}}});
  busy.view.slots.right.inserted=true;
  assert.equal(text(find(controls(busy),'small','Right hand progress')),'Bringing it to the working point…','the bring says each step on the card');
});

test('a card offers the working space of a resting tool the engine has named nothing against, and not of one switched on',()=>{
  const asked=[],port={handState:()=>null,spaceAskable:slot=>slot==='right',measureSpace:async slot=>{asked.push(slot);}};
  const offer=(more={},active=false)=>find(controls(controller({...port,...more},{right:{instrument:'cusa',inserted:true,active}})),'button','Right hand measure working space');
  const button=offer();assert.equal(text(button),'Measure working space');button.props.onClick();assert.deepEqual(asked,['right']);
  assert.equal(offer({spaceAskable:()=>false}),undefined,'moving, or a tool being changed');
  assert.equal(offer({},true),undefined,'switched on');
});

test('a card says its tool is active while Space applies it, though the engine latches no activation',()=>{
  const out={right:{instrument:'cusa',inserted:true,active:false}},state=tree=>nodes(tree).filter(n=>n.type==='small'&&n.props.className==='sandbox-hand-state').map(text);
  assert.deepEqual(state(controls(controller({handState:()=>null},out))),['Withdrawn','Inserted · inactive']);
  assert.deepEqual(state(controls(controller({handState:()=>null,applying:slot=>slot==='right'},out))),['Withdrawn','Inserted · active']);
});

test('a move asks at send time what it may tell the jaws; the panel hands its tray on unchanged, however late the card is',()=>{
  const c=controller({native:true,handState:()=>null},{right:{instrument:'tumor_forceps',inserted:true}});
  c.view.episodeDisplay={episodeId:'episode',hands:{right:{grip:true,held:true}}};
  const params={jawOpeningMm:2,gripForceN:.5};
  const tree=withHooks([false,0,null],()=>Controls({c,blocked:false,params}));
  assert.equal(named(tree,'LiveManipulation').props.params,params);
  assert.equal(find(tree,'small','Right hand holding'),undefined,'no frame confirms the hold yet');
  const hands=twoHands(),asked=[];
  try{
    hands.c.sandbox.jawParameters=(slot,tray,apply)=>{asked.push([slot,apply]);return {kept:1};};
    hands.down('ArrowUp');
    assert.deepEqual(asked.at(-1),['right',false]);
    assert.deepEqual(hands.loops.at(-1).intent.parameters,{kept:1});
  }finally{hands.done();}
});

test('G closes from the newest pose without steering at a flap',()=>{
  const flap=twoHands(),taken=[];
  try{
    flap.c.view.slots.right={...flap.c.view.slots.right,instrument:'tumor_forceps',position:[0,0,40]};
    flap.c.view.operativeExposureV1={exteriorNormalRas:[0,0,1],bodies:{dura:{gripMm:[0,0,0]}}};
    flap.c.episodeHand=()=>({position:[0,0,2],quaternion:[0,0,0,1],instrument:'tumor_forceps',active:false});
    flap.c.runEpisodeControl=goal=>taken.push(goal);
    flap.down('KeyG');
    assert.deepEqual(taken.map(g=>g.kind),['grasp']);
    assert.deepEqual(taken[0].pose.position,[0,0,6]);
  }finally{flap.done();}
});

test('a hand card clicked gives the keyboard back to the pad at once: a key in the same frame does not go to the box typed in before',()=>{
  const c=controller(),focused=[],frames=[];
  c.selectSlot=()=>{};
  const before=[globalThis.document,globalThis.requestAnimationFrame];
  globalThis.document={querySelector:q=>q==='[aria-label="Manipulation pad"]'?{focus:()=>focused.push(q)}:null};
  globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
  try{
    const card=nodes(controls(c)).find(n=>n.props['data-hand']==='right');
    nodes(card).find(n=>n.props.className==='sandbox-hand-pick').props.onClick({timeStamp:1});
    assert.equal(focused.length,1,'before any frame');
    frames.splice(0).forEach(fn=>fn());
    assert.equal(focused.length,2,'and again after the next frame, for a panel that is renewed by the click');
  }finally{[globalThis.document,globalThis.requestAnimationFrame]=before;for(const k of ['document','requestAnimationFrame'])if(globalThis[k]===undefined)delete globalThis[k];}
});

test('only the current native episode can replace the displayed mounted tool and stamp its card',()=>{
  const c=controller(),pose={loopId:'native',quantum:17,inputSeq:9,slots:{right:{instrument:'brain_retractor',inserted:true,active:false}}};
  const card=()=>nodes(controls(c,[false,0,pose])).find(n=>n.props['data-hand']==='right');
  c.view.episodeDisplay={episodeId:'native',hands:{}};
  assert.equal(card().props['data-engine'],undefined);
  assert.ok(byText(card(),'span','CUSA / ultrasonic aspirator'));
  c.view.nativeWorldV1={};
  const current=card();
  assert.ok(byText(current,'span','Brain retractor'));
  assert.deepEqual(['engine','revision','sequence'].map(k=>current.props['data-'+k]),['native',17,9]);
  c.view.episodeDisplay.episodeId='after-reset';
  assert.equal(card().props['data-engine'],undefined);
  assert.ok(byText(card(),'span','CUSA / ultrasonic aspirator'));
});

test('native cards can show their accepted hand while the first wall installs after Reset',()=>{
  const handState=slot=>({instrument:'brain_retractor',inserted:true,active:false,
    engine:{id:slot==='left'?'retired':'episode',revision:8,inputSeq:6}});
  for(const native of [true,false]){
    const c=controller({native,handState}),tree=controls(c);
    const card=name=>nodes(tree).find(n=>n.props['data-hand']===name);
    assert.equal(card('left').props['data-engine'],undefined);
    assert.equal(card('right').props['data-engine'],native?'episode':undefined);
    if(native){
      assert.equal(card('right').props['data-revision'],8);
      assert.equal(card('right').props['data-sequence'],6);
      assert.equal(card('right').props['data-instrument'],'brain_retractor');
    }
  }
});

/** Mount the production steering over a fake field and pad and collect the first key's intent. */
function steerKey(armed,code,c){
  const sent=[],previews=[],states=[],refs=[],effects=[];let state=0,ref=0;
  const element=()=>Object.assign(new EventTarget(),{dataset:{},focus(){},getAttribute:()=>null,setAttribute(){},removeAttribute(){},
    getBoundingClientRect:()=>({left:0,top:0,right:800,bottom:600,width:800,height:600})});
  const viewport=element(),pad=element();
  viewport.dataset.steerProjection=JSON.stringify({position:[0,0,100],target:[0,0,0],up:[0,1,0],verticalFovDeg:30,heightPx:600});
  const globals={document:Object.assign(new EventTarget(),{hidden:false,querySelector:()=>viewport}),window:new EventTarget(),requestAnimationFrame:()=>1,cancelAnimationFrame(){}};
  const before=Object.fromEntries(Object.keys(globals).map(name=>[name,globalThis[name]]));Object.assign(globalThis,globals);
  Object.assign(c,{setLivePose:pose=>previews.push(pose),runLiveLoop:intent=>{sent.push(intent);return new Promise(()=>{});},liveInput:()=>true});
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  const render=()=>{state=0;ref=0;internals.H={
    useState:initial=>{const i=state++;if(!(i in states))states[i]=i===0&&armed===undefined?true:initial;return [states[i],value=>{states[i]=value;}];},
    useRef:initial=>refs[ref++]??=({current:initial}),useEffect:effect=>effects.push(effect)};
    try{return Steering({c,blocked:false,params:{},armed});}finally{internals.H=previous;}};
  let cleanup;
  try{
    nodes(render()).find(n=>n.props['aria-label']==='Manipulation pad').props.ref.current=pad;
    cleanup=effects[0]();
    pad.dispatchEvent(Object.assign(new Event('keydown',{cancelable:true}),{code,repeat:false}));
    const tree=render();
    return {sent,previews:previews.filter(Boolean).length,line:nodes(tree).some(n=>n.type==='p'&&text(n).startsWith('Requested tip'))};
  }finally{cleanup?.();Object.assign(globalThis,before);}
}

test('native scalpel input across a planned incision keeps the operator’s translation and roll',async()=>{
  const {parseIncisionLine,lineCaptured}=await server.ssrLoadModule('/src/sandbox-line.ts');
  const line=parseIncisionLine({pointsRasMm:[[0,-10,-5],[0,10,-5]],axisRas:[0,0,1]});
  const send=(code,incisionLine)=>{
    const c=controller({native:true,incisionLine},{right:{inserted:true,instrument:'scalpel'}});
    assert.ok(lineCaptured(line,c.view.slots.right.position));
    const {sent}=steerKey(true,code,c);
    assert.equal(sent.length,1);
    return sent[0];
  };
  for(const code of ['ArrowRight','KeyW','KeyQ']){
    const free=send(code,null);
    if(code==='ArrowRight')assert.ok(free.velocityMmPerSecond[0]>0);
    assert.deepEqual(send(code,line),free,code);
  }
});

test('the requested pose is previewed in Rehearse\'s live steering and not in the Sandbox, which sends the same input',()=>{
  function roll(armed){
    const {sent,...shown}=steerKey(armed,'KeyQ',controller({native:true},{right:{inserted:true}}));
    return {sent:sent.length,...shown};
  }
  assert.deepEqual(roll(undefined),{sent:1,previews:1,line:true});
  assert.deepEqual(roll(true),{sent:1,previews:0,line:false});
});

/** The steering mounted over a fake field and pad for both hands: keys go to the hand selected when they go down. */
function twoHands(){
  const loops=[],inputs=[],states=[],refs=[],effects=[],frames=[];let state=0,ref=0;
  const element=()=>Object.assign(new EventTarget(),{dataset:{},focus(){},getAttribute:()=>null,setAttribute(){},removeAttribute(){},
    captured:null,setPointerCapture(id){this.captured=id;},hasPointerCapture(id){return this.captured===id;},releasePointerCapture(){this.captured=null;},
    getBoundingClientRect:()=>({left:0,top:0,right:800,bottom:600,width:800,height:600})});
  const viewport=element(),pad=element();
  viewport.dataset.steerProjection=JSON.stringify({position:[0,0,100],target:[0,0,0],up:[0,1,0],verticalFovDeg:30,heightPx:600});
  const globals={document:Object.assign(new EventTarget(),{hidden:false,querySelector:()=>viewport}),window:new EventTarget(),
    requestAnimationFrame:fn=>{frames.push(fn);return frames.length;},cancelAnimationFrame(){},Node:EventTarget,HTMLCanvasElement:class{}};
  const before=Object.fromEntries(Object.keys(globals).map(name=>[name,globalThis[name]]));Object.assign(globalThis,globals);
  const c=controller({native:true},{left:{instrument:'brain_retractor',inserted:true},right:{inserted:true}});
  c.action=(operation,parameters,duration,slot)=>({slot,operation,parameters});
  Object.assign(c,{setLivePose(){},runLiveLoop:(intent,result,options)=>{let end;const done=new Promise(resolve=>{end=resolve;});loops.push({intent,signal:options.signal,at:options.inputAt,end});return done;},
    liveInput:(intent,signal,at)=>{inputs.push({intent,signal,at});return true;}});
  const internals=React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE,previous=internals.H;
  const render=()=>{state=0;ref=0;internals.H={
    useState:initial=>{const i=state++;if(!(i in states))states[i]=initial;return [states[i],value=>{states[i]=value;}];},
    useRef:initial=>refs[ref++]??=({current:initial}),useEffect:effect=>effects.push(effect)};
    try{return Steering({c,blocked:false,params:{},armed:true});}finally{internals.H=previous;}};
  nodes(render()).find(n=>n.props['aria-label']==='Manipulation pad').props.ref.current=pad;
  const cleanup=effects[0]();
  // `stamp`: the event's own time, where a test follows it to the command.
  const fire=(type,{stamp,isTrusted=false,...more})=>{const event=Object.assign(new Event(type,{cancelable:true}),more);Object.defineProperty(event,'isTrusted',{value:isTrusted});if(stamp!==undefined)Object.defineProperty(event,'timeStamp',{value:stamp});return pad.dispatchEvent(event);};
  return {fire,pad,c,loops,inputs,select:slot=>{c.slot=slot;render();},
    down:code=>fire('keydown',{code,repeat:false}),up:code=>fire('keyup',{code}),
    pointer:(type,more)=>fire(type,{button:0,buttons:1,isPrimary:true,pointerId:1,pointerType:'mouse',...more}),
    tick:()=>frames.splice(0).forEach(fn=>fn(performance.now()+32)),
    done(){cleanup?.();Object.assign(globalThis,before);}};
}
const sentFor=(inputs,signal)=>inputs.filter(x=>x.signal===signal).map(x=>x.intent);

test('each hand keeps what it holds when the other is taken: two gestures at once, and each release reaches its own hand',()=>{
  const hands=twoHands();
  try{
    hands.down('Space');
    assert.equal(hands.loops.length,1);assert.equal(hands.loops[0].intent.slot,'right');assert.equal(hands.loops[0].intent.apply,true);
    hands.select('left');
    hands.down('ArrowUp');
    assert.equal(hands.loops.length,2,'the left hand moves in a gesture of its own');
    assert.equal(hands.loops[1].intent.slot,'left');assert.equal(hands.loops[1].intent.apply,false);
    assert.equal(hands.loops[0].signal.aborted,false,'the right hand is still applying');
    hands.down('Enter');
    assert.equal(sentFor(hands.inputs,hands.loops[1].signal).at(-1).apply,true,'Enter applies the picked hand while Space holds the other');
    hands.up('Space');
    assert.equal(hands.loops[0].signal.aborted,true,'Space was taken by the right hand and releases it');
    assert.equal(hands.loops[1].signal.aborted,false);
    hands.up('Enter');hands.up('ArrowUp');
    assert.equal(hands.loops[1].signal.aborted,true);
  }finally{hands.done();}
});

test('a drag stays with its hand when the other is taken; Escape and lost focus stop both',()=>{
  for(const stop of ['Escape','blur']){
    const hands=twoHands();
    try{
      hands.pointer('pointerdown',{clientX:400,clientY:300});
      hands.pointer('pointermove',{clientX:420,clientY:300});hands.tick();
      assert.equal(hands.loops.at(-1).intent.slot,'right');
      hands.select('left');hands.down('KeyQ');
      assert.equal(hands.loops.at(-1).intent.slot,'left');
      const sent=hands.inputs.length;
      hands.pointer('pointermove',{clientX:450,clientY:300});hands.tick();
      assert.ok(hands.inputs.slice(sent).some(x=>x.intent?.slot==='right'),'the drag still steers the hand that began it');
      if(stop==='Escape')hands.down('Escape');else globalThis.window.dispatchEvent(new Event('blur'));
      assert.ok(hands.loops.every(loop=>loop.signal.aborted),stop);
    }finally{hands.done();}
  }
});

test('the last apply key up switches that tool off at once: under a still drag, with W still down, and after the stroke dwells',()=>{
  for(const [more,done] of [['drag',false],['drag',true],['KeyW',false],['KeyW',true]]){
    const hands=twoHands(),name=more+(done?' after the stroke':' mid stroke');
    try{
      hands.c.sandbox.strokeDone=()=>done;
      if(more==='KeyW')hands.down('KeyW');
      hands.down('Space');
      const right=hands.loops.at(-1);
      assert.equal(right.intent.slot,'right');
      if(more==='drag')hands.pointer('pointerdown',{clientX:300,clientY:300});
      hands.tick();
      hands.select('left');hands.down('ArrowUp');
      const left=hands.loops.at(-1);
      hands.up('Space');
      const last=sentFor(hands.inputs,right.signal).at(-1);
      assert.ok(right.signal.aborted||last&&!last.apply&&!last.stroke,name+': the release itself switches the tool off');
      assert.equal(left.signal.aborted,false,name+': the other hand goes on');
    }finally{hands.done();}
  }
});

test('a drag that has sent nothing yet is put down when its hand is taken for a tool change or a Bring',()=>{
  for(const how of ['told','stage']){
    const hands=twoHands();
    try{
      hands.tick();
      hands.pointer('pointerdown',{clientX:300,clientY:300});
      if(how==='told')globalThis.document.dispatchEvent(new CustomEvent('sandbox-hand-input-end',{detail:{slot:'right'}}));
      else{hands.c.sandbox.toolChanges={right:{stage:'moving',to:'',message:null}};hands.pointer('pointermove',{clientX:330,clientY:300});hands.tick();}
      assert.equal(hands.loops.length,0,how+': nothing is sent for the hand being changed');
      // The change is over: the old press does not steer the hand again, a new one does.
      hands.c.sandbox.toolChanges={};
      hands.pointer('pointermove',{clientX:360,clientY:300});hands.tick();
      assert.equal(hands.loops.length,0,how+': the old drag is gone');
      hands.pointer('pointerdown',{clientX:300,clientY:300});hands.pointer('pointermove',{clientX:330,clientY:300});hands.tick();
      assert.equal(hands.loops.length,1,how+': a fresh drag steers');
    }finally{hands.done();}
  }
});

test('a pivot is kept across hand selection and dropped with its instrument or episode',()=>{
  const replaced={
    'another instrument':h=>{h.c.view.slots.right={...h.c.view.slots.right,instrument:'bipolar_forceps',position:[50,0,0]};h.tick();},
    'through an empty hand':h=>{const tool=h.c.view.slots.right;h.c.view.slots.right={...tool,instrument:undefined};h.tick();h.c.view.slots.right={...tool,instrument:'tumor_forceps',position:[50,0,0]};h.tick();},
    'a new episode':h=>{h.c.episode={...h.c.episode,episodeId:'after-reset'};h.tick();}};
  for(const [name,replace] of [['kept',h=>{h.select('left');h.tick();h.select('right');}],...Object.entries(replaced)]){
    const hands=twoHands();
    try{
      hands.tick();
      hands.down('KeyP');hands.up('KeyP');
      replace(hands);
      hands.down('ArrowUp');
      const sent=hands.loops.at(-1).intent;
      assert.equal(sent.slot,'right');
      assert.equal(!!sent.pivot,name==='kept',name);
    }finally{hands.done();}
  }
});

test('an instrument change ends its own hand\'s input only, and a closed hand takes no key',()=>{
  const hands=twoHands();
  try{
    hands.tick();
    hands.down('ArrowUp');
    hands.select('left');hands.down('ArrowDown');
    hands.c.view.slots.left={...hands.c.view.slots.left,instrument:undefined};
    hands.c.sandbox.toolChanges={left:{stage:'withdrawing',to:'cusa',message:null}};
    hands.tick();
    assert.equal(hands.loops.find(loop=>loop.intent.slot==='left').signal.aborted,true);
    assert.equal(hands.loops.find(loop=>loop.intent.slot==='right').signal.aborted,false);
    const count=hands.loops.length;hands.down('KeyW');
    assert.equal(hands.loops.length,count,'no input for a hand without its instrument');
  }finally{hands.done();}
});

/** The app takes a hand for a command of its own, as the controller says it (use-surgical.ts endHands). */
const taken=(slot,moves)=>document.dispatchEvent(new CustomEvent('sandbox-hand-input-end',{detail:{slot,moves}}));

test('an input that arrives before the next frame never meets the pivot of a replaced tool; the other hand goes on',async t=>{
  // `view`: the installed view names the new tool. `pose`: only the engine's newest pose does, which the target starts from.
  for(const how of ['view','pose','a new episode'])for(const input of ['key','drag','wheel'])await t.test(how+', '+input,()=>{
    const hands=twoHands(),name=how+', '+input;
    try{
      hands.tick();
      hands.down('KeyP');hands.up('KeyP');
      hands.select('left');hands.down('KeyP');hands.up('KeyP');hands.down('ArrowDown');
      const left=hands.loops.at(-1);assert.ok(left.intent.pivot,name);
      taken('right');
      const right=hands.c.view.slots.right,moved={...right,instrument:'bipolar_forceps',position:[50,0,0]};
      if(how==='view')hands.c.view.slots.right=moved;
      else if(how==='pose')hands.c.episodeHand=slot=>slot==='right'?moved:null;
      else hands.c.episode={...hands.c.episode,episodeId:'after-reset'};
      hands.select('right');
      if(input==='key')hands.down('ArrowUp');
      else if(input==='wheel')hands.fire('wheel',{deltaY:-100,deltaMode:0,buttons:0});
      else{hands.pointer('pointerdown',{clientX:300,clientY:300});hands.pointer('pointermove',{clientX:330,clientY:300});}
      const sent=hands.loops.at(-1).intent;
      assert.equal(sent.slot,'right',name);
      assert.equal(sent.pivot,undefined,name+': no pivot of the old tool');
      if(how==='a new episode')return;   // an episode is both hands'
      assert.equal(left.signal.aborted,false,name+': the other hand goes on');
      hands.tick();
      assert.ok(sentFor(hands.inputs,left.signal).at(-1).pivot,name+': with its own pivot');
    }finally{hands.done();}
  });
});

test('a command that carries the tool away ends the pivot behind its tip; a hold in place keeps it',()=>{
  for(const moves of [true,false]){
    const hands=twoHands();
    try{
      hands.tick();
      hands.down('KeyP');hands.up('KeyP');
      taken('right',moves);
      hands.down('ArrowUp');
      assert.equal(!!hands.loops.at(-1).intent.pivot,!moves);
    }finally{hands.done();}
  }
});

test('a drag that has sent nothing yet outlives the other hand\'s exchange, keys and pivot, and stops when its pointer is lost',()=>{
  for(const lost of [false,true]){
    const hands=twoHands();
    try{
      hands.tick();hands.select('left');
      hands.pointer('pointerdown',{clientX:300,clientY:300});hands.tick();
      hands.select('right');
      hands.down('KeyP');hands.up('KeyP');hands.down('KeyQ');hands.up('KeyQ');
      taken('right',true);hands.c.sandbox.toolChanges={right:{stage:'exchanging',to:'bipolar_forceps',message:null}};hands.tick();
      hands.c.view.slots.right={...hands.c.view.slots.right,instrument:'bipolar_forceps'};hands.select('right');hands.tick();
      hands.c.sandbox.toolChanges={};hands.tick();
      assert.equal(hands.pad.hasPointerCapture(1),true,'nothing of the right hand releases the left hand\'s pointer');
      if(lost)hands.pointer('lostpointercapture',{clientX:300,clientY:300});
      const before=hands.loops.length;
      hands.pointer('pointermove',{clientX:330,clientY:300});hands.tick();
      assert.deepEqual(hands.loops.slice(before).map(loop=>[loop.intent.slot,loop.intent.pivot]),lost?[]:[['left',undefined]]);
    }finally{hands.done();}
  }
});

test('a command carries the time of the first input it answers, through a merge, a reversal, a discarded batch and a tool change',async t=>{
  // The page clock stands still but for `clock`: which inputs share a command never depends on how fast this machine is.
  let clock=performance.now();
  Object.defineProperty(performance,'now',{configurable:true,value:()=>clock});
  t.after(()=>{delete performance.now;});
  const start=hands=>{hands.tick();hands.fire('keydown',{code:'ArrowUp',stamp:50});hands.pointer('pointerdown',{clientX:300,clientY:300,stamp:100});};
  const move=(hands,x,stamp,more={})=>hands.pointer('pointermove',{clientX:x,clientY:300,stamp,...more});
  const cases={
    'a drag sample then a key, one command':[hands=>{move(hands,303,111);hands.fire('keydown',{code:'KeyQ',stamp:222});},[111]],
    'a drag sample then a key release, one command':[hands=>{move(hands,303,111);hands.fire('keyup',{code:'ArrowUp',stamp:222});},[111]],
    'a pedal pressed over an unsent sample is timed by itself, and the sample by its own time':[hands=>{move(hands,303,111);hands.fire('keydown',{code:'Space',stamp:222});hands.tick();},[222,111]],
    'a pedal release is timed by itself, and the sample by its own time':[hands=>{hands.fire('keydown',{code:'Space',stamp:105});move(hands,303,111);hands.fire('keyup',{code:'Space',stamp:222});hands.tick();},[105,222,111]],
    'a reversal discards the samples before it':[hands=>{move(hands,303,111);move(hands,300,222);},[222]],
    'a wheel notch and the key after it':[hands=>{hands.fire('wheel',{deltaY:-100,deltaMode:0,buttons:0,stamp:111});hands.fire('keydown',{code:'KeyQ',stamp:222});},[111]],
    'a move the browser merged from several':[hands=>{move(hands,303,130,{getCoalescedEvents:()=>[{timeStamp:111},{timeStamp:120},{timeStamp:130}]});hands.tick();},[111]],
    'the same, and what a held key goes on asking after it':[hands=>{move(hands,303,130,{getCoalescedEvents:()=>[{timeStamp:111},{timeStamp:130}]});hands.tick();clock+=40;hands.tick();},[111,111]],
    'a move that goes nowhere dates nothing':[hands=>{move(hands,300,111);move(hands,303,222);hands.tick();},[222]],
    'one sample alone':[hands=>{move(hands,303,111);hands.tick();},[111]],
    'the other hand is taken between the sample and its command':[hands=>{move(hands,303,111);taken('left',true);move(hands,306,222);hands.tick();},[111]],
  };
  for(const [name,[run,expected]] of Object.entries(cases))await t.test(name,()=>{
    const hands=twoHands();
    try{start(hands);assert.deepEqual(hands.loops.map(loop=>loop.at),[50],name);run(hands);assert.deepEqual(hands.inputs.map(x=>x.at),expected,name);}
    finally{hands.done();}
  });
  await t.test('the first drag of a new tool is not dated by a sample the old one never sent',()=>{
    const hands=twoHands();
    try{
      start(hands);move(hands,303,111);
      taken('right',true);hands.c.view.slots.right={...hands.c.view.slots.right,instrument:'bipolar_forceps',position:[50,0,0]};
      hands.pointer('pointerdown',{clientX:300,clientY:300,stamp:200});move(hands,350,222);hands.tick();
      assert.equal(hands.loops.at(-1).at,222);
    }finally{hands.done();}
  });  await t.test('a quick press, move and release, one command',()=>{
    const hands=twoHands(),mouse={isTrusted:true,pointerType:'mouse',clientY:300};
    try{
      hands.tick();
      hands.pointer('pointerdown',{...mouse,clientX:300,stamp:100});
      hands.pointer('pointermove',{...mouse,clientX:304,buttons:0,stamp:108});
      hands.pointer('pointerup',{...mouse,clientX:304,buttons:0,stamp:112});
      assert.deepEqual(hands.loops.map(loop=>loop.at),[108]);
    }finally{hands.done();}
  });
  await t.test('a drag finished while the one before it still ends, sent after it',async()=>{
    const hands=twoHands();
    try{
      hands.tick();
      hands.pointer('pointerdown',{clientX:300,clientY:300,stamp:100});move(hands,303,110);
      hands.pointer('pointerup',{clientX:305,clientY:300,buttons:0,stamp:120});
      hands.pointer('pointerdown',{clientX:300,clientY:300,stamp:200});move(hands,303,211);move(hands,305,216);
      hands.pointer('pointerup',{clientX:305,clientY:300,buttons:0,stamp:222});
      assert.deepEqual([hands.loops.map(loop=>loop.at),hands.inputs.map(x=>x.at)],[[110],[120]]);
      hands.loops[0].end({reason:'Hold released.'});await Promise.resolve();await Promise.resolve();hands.tick();
      assert.deepEqual(hands.loops.map(loop=>loop.at),[110,211]);
    }finally{hands.done();}
  });
});

test('keys pressed while the last gesture is still ending start the next one at the time of the first of them that is still down',async()=>{
  for(const [gone,expected] of [[false,300],[true,310]]){
    const hands=twoHands();
    try{
      hands.tick();
      hands.fire('keydown',{code:'ArrowUp',stamp:50});hands.fire('keyup',{code:'ArrowUp',stamp:200});
      assert.equal(hands.loops[0].signal.aborted,true);
      hands.fire('keydown',{code:'KeyQ',stamp:300});hands.fire('keydown',{code:'KeyW',stamp:310});
      if(gone)hands.fire('keyup',{code:'KeyQ',stamp:320});
      assert.equal(hands.loops.length,1);
      hands.loops[0].end({reason:'Hold released.'});await Promise.resolve();await Promise.resolve();
      hands.tick();
      assert.deepEqual(hands.loops.map(loop=>loop.at),[50,expected]);
    }finally{hands.done();}
  }
});

test('G switches suction off that stayed on after its release failed, and is a new grip again once it is off',async()=>{
  const hands=twoHands(),sent=[];let on=false;
  try{
    hands.c.view.catalog.push({id:'frazier_suction',name:'Frazier suction',category:'Fluid',effect:'suction',materials:[],radiusMm:1});
    hands.c.view.physics={suctionTractionV1:{enabled:true,profile:{schema:'resectionlab.suction-traction.v2'}}};
    hands.c.view.slots.right={...hands.c.view.slots.right,instrument:'frazier_suction',parameters:{aspiration:1}};
    hands.c.episodeHand=slot=>({...hands.c.view.slots[slot],active:slot==='right'&&on});
    hands.c.runEpisodeControl=(goal,at)=>{sent.push([goal,at]);};
    hands.select('right');hands.tick();
    const g=async(reason,gripNeutralized)=>{
      hands.fire('keydown',{code:'KeyG',stamp:10});on=true;hands.tick();hands.fire('keyup',{code:'KeyG',stamp:20});
      hands.fire('keydown',{code:'KeyG',stamp:25});hands.fire('keyup',{code:'KeyG',stamp:26});   // while it is still being switched off
      hands.loops.at(-1).end({reason,gripNeutralized});await Promise.resolve();await Promise.resolve();
    };
    await g('Grip release failed.',false);
    assert.deepEqual([hands.loops.length,sent],[1,[]]);
    hands.fire('keydown',{code:'KeyG',stamp:300});hands.fire('keyup',{code:'KeyG',stamp:350});
    assert.deepEqual([hands.loops.length,sent],[1,[[{kind:'deactivate',slot:'right'},300]]],'asked once, when the operator says so');
    on=false;
    hands.fire('keydown',{code:'KeyG',stamp:400});
    assert.deepEqual([hands.loops.length,hands.loops.at(-1).at,sent.length],[2,400,1]);
  }finally{hands.done();}
});

test('the visible tray distinguishes a dressing from a grasp and uses the selected hand',()=>{
  const c=controller();
  c.view.catalog.push({id:'navigation_pointer',name:'Navigation pointer',category:'Navigation',effect:'navigate'});
  c.view.catalog.push({id:'dressing_forceps',name:'Dressing forceps',category:'Field materials',effect:'place_dressing'});
  const tray=trayOf(c);
  const dressing=find(tray,'button','Dressing forceps');
  assert.match(text(dressing),/places a dressing/i);
  assert.match(text(find(tray,'button','Navigation pointer')),/reports position/i);
  assert.match(text(find(tray,'button','Tumor forceps')),/grasps/i);
  dressing.props.onClick({timeStamp:1});
  assert.deepEqual(c.calls.at(-1),['tool','right','dressing_forceps']);
});

test('choosing a view or a hand returns to the whole tray, settings keep their scroll position',()=>{
  const root=find(panel(controller(),{sandbox:true,preparedEntry:true}),'section','Surgical instrument toolbox');
  const inspector={scrollTop:520};
  const click=control=>root.props.onClick({target:{closest:selector=>selector.split(',').map(s=>s.trim()).includes(control)?{}:null},
    currentTarget:{closest:selector=>selector==='.case-panel'?inspector:null}});
  click('.surgeon-view input');assert.equal(inspector.scrollTop,520);
  click('.surgeon-view-modes button');assert.equal(inspector.scrollTop,0);
  inspector.scrollTop=180;click('.sandbox-hand-pick');assert.equal(inspector.scrollTop,0);
});

test('the tray stays available to replace a Bring, but not during withdrawal or exchange',()=>{
  for(const stage of ['moving','placing','switching-off','withdrawing','exchanging','deactivating']){
    const c=controller({toolChanges:{right:{stage,to:'',message:null}}});
    const blocked=['withdrawing','exchanging','deactivating'].includes(stage);
    assert.equal(find(trayOf(c),'button','Bipolar forceps').props.disabled,blocked,stage);
  }
});

test('a navigation reading: the card says the reported position and its error, and the panel never the region there or the way to the plan',async()=>{
  const {decodeEpisodeInputEffects}=await server.ssrLoadModule('/src/surgical-episode.ts');
  const effect=decodeEpisodeInputEffects({revision:3,effects:[{inputSeq:4,slot:'right',status:'accepted',operation:'steer',readout:{kind:'navigation',reportedImageRasMm:[12.34,-7.06,81.5],tipRasMm:[11.111,-6.666,80.888],contact:true,
    imageRegion:{regionId:7,name:'PRIVATE REGION',material:'soft_tissue'},distanceToPlannedTumourMm:4.321,nearestPlannedTumourImageRasMm:[1.111,2.222,3.333],registration:{declaredTargetErrorRmsMm:2,evidenceClass:'assumed-research'}}}]})[0];
  const c=controller({pointerReading:{...effect.pointer,slot:'right',index:1}},{right:{instrument:'navigation_pointer',inserted:true}});
  c.view.catalog.push({id:'navigation_pointer',name:'Navigation pointer',category:'Navigation',effect:'navigate',materials:[],radiusMm:1});
  const said=tree=>nodes(tree).filter(n=>n.props['aria-label']==='Right hand navigation').map(text),whole=JSON.stringify(controls(c),(key,value)=>key==='c'||key==='_owner'?undefined:value);
  assert.deepEqual(said(controls(c)),['Navigation · RAS 12.3 / -7.1 / 81.5 mm · declared registration RMS 2.0 mm · uncompensated for shift']);
  for(const word of ['PRIVATE','4.3','1.1','2.2','11.1','umour','umor to'])assert.ok(!text(controls(c)).includes(word)&&!whole.includes('PRIVATE'),word);
  c.view.slots.right.instrument='cusa';assert.deepEqual(said(controls(c)),[],'another tool in the hand: the reading is gone from its card');
});

test('Hands operates the same episode with only its own picker and compact session controls',()=>{
  const c=controller(),tree=panel(c,{sandbox:true,preparedEntry:true,handsMode:true,microscopeControls:'Sandbox camera presets'});
  const root=find(tree,'section','Hands session');
  assert.ok(root);
  assert.doesNotMatch(text(tree),/Tool settings|Source and model details|Field and anatomy|Sandbox camera presets/);
  const props=named(tree,'SandboxControls').props;
  assert.equal(props.handsOnly,true);
  const session=withHooks([],()=>Controls(props));
  assert.ok(named(session,'LiveManipulation').props.armed);
  assert.ok(find(session,'button','Pause')&&find(session,'button','Reset'));
  assert.ok(!named(session,'ToolTray')&&!named(session,'WorldSwitch'));
  assert.ok(!find(session,'button','Inspect cut'));
  assert.equal(nodes(session).filter(n=>n.props.className?.includes('sandbox-hand')).length,0);
});
