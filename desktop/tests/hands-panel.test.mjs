import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {after,before,test} from 'node:test';
import {fileURLToPath} from 'node:url';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';

let server, HandsPanel, HandsSettings, subscribeHands, OperatingControls;
before(async()=>{
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),logLevel:'error',
    server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({OperatingControls}=await server.ssrLoadModule('/src/HandsOperating.tsx'));
  ({HandsPanel,HandsSettings,subscribeHands}=await server.ssrLoadModule('/src/HandsPanel.tsx'));
});
after(()=>server?.close());

const app=readFileSync(new URL('../src/App.tsx',import.meta.url),'utf8');
test('Hands shares the Sandbox rail and episode, and can open directly at launch',()=>{
  assert.match(app,/id: 'sandbox'[^\n]*\n\s*\{id: 'hands'/);
  assert.match(app,/api\?\.sandboxLaunch \|\| api\?\.handsLaunch/);
  assert.match(app,/setHandsRequested\(!!api\?\.handsLaunch\)/);
  assert.match(app,/if \(item.id === 'hands'\) \{ void enterSandbox\(false,true\); return; \}/);
  assert.match(app,/setHandsRequested\(useHands\);[\s\S]*?if \(sandbox\) \{ setWorkbenchTab\('rehearsal'\); setCasePanel\(true\); return; \}/);
  assert.match(app,/handsMode = sandboxShowing && handsRequested/);
  assert.match(app,/handsMode&&<HandsPanel/);
  assert.match(app,/enterSandbox\(true,handsRequested\)/);
});

test('disconnected and ordinary launches show the relevant tracker instructions',()=>{
  const panel=available=>renderToStaticMarkup(React.createElement(HandsPanel,{available,onControl(){}}));
  assert.match(panel(false),/--hands --hand-sources DIR/);
  assert.match(panel(true),/Tracker disconnected.*--sockets DIR/);
  assert.doesNotMatch(panel(true),/<button/);
});

const frame={
  v:1,epochMs:1,cameras:['iPhone'],camera:'iPhone',fps:29.8,inferenceMs:7.4,
  hands:[],pens:{},scale:3,recording:false,replaying:false,
  calibration:{step:'camera',state:'passed',message:'Camera ready.'},
};
function settings(changes={},loaded=false) {
  const commands=[], hidden=[];
  const tree=HandsSettings({loaded,frame:{...frame,...changes},onControl:command=>commands.push(command),
    hideAtTip:true,onHideAtTip:hide=>hidden.push(hide)});
  const nodes=node=>Array.isArray(node) ? node.flatMap(nodes) : React.isValidElement(node)
    ? [node,...nodes(node.props.children)] : [];
  const controls=type=>nodes(tree).filter(node=>node.type===type).map(node=>node.props);
  const button=label=>controls('button').find(props=>props.children===label);
  return {commands,hidden,controls,button,markup:renderToStaticMarkup(tree)};
}

test('camera selection, ordered calibration, busy progress and retries follow tracker state',()=>{
  const camera=settings({camera:null,calibration:{step:'camera',state:'ready',message:'Choose a camera.'}});
  assert.equal(camera.controls('select')[0].disabled,false);
  camera.controls('select')[0].onChange({currentTarget:{value:'iPhone'}});
  assert.deepEqual(camera.commands,[{kind:'camera',name:'iPhone'}]);
  const idle=settings({fps:0,camera:null,cameras:[],calibration:{step:'camera',state:'ready',message:'Choose a camera.'}});
  assert.match(idle.markup,/No cameras found.*Connect the camera and restart the tracker/);
  assert.equal(idle.controls('select')[0].disabled,true);
  assert.equal(idle.button('Replay').disabled,false);
  const steps=['camera','intrinsics','desk','tips','volume','check'];
  for(const [index,step] of steps.entries()){
    const wizard=settings({calibration:{step,state:'passed',message:'Saved.'}});
    assert.match(wizard.markup,new RegExp(`${index+1} of 6`));
    if(step==='check')continue;
    const next=wizard.controls('button').find(props=>props.children.startsWith?.('Next'));
    next.onClick();
    assert.deepEqual(wizard.commands,[{kind:'calibrate',step:steps[index+1]}]);
  }
  const busy=settings({fps:0,calibration:{step:'intrinsics',state:'busy',views:33,rmsPx:0.42,message:'Tilt the board.'}});
  assert.match(busy.markup,/Waiting for camera frames.*<details open="">/);
  assert.match(busy.markup,/Tilt the board.*33 board views · RMS 0.42 px/);
  assert.deepEqual(busy.controls('button').filter(props=>!props.disabled).map(props=>props.children),['Restart step']);
  busy.button('Restart step').onClick();
  assert.deepEqual(busy.commands,[{kind:'calibrate',step:'intrinsics'}]);
  const failed=settings({calibration:{step:'check',state:'failed',checkMm:2.3,message:'Touch the corner again.'}});
  assert.match(failed.markup,/Failed.*Tip error 2.30 mm/);
  assert.equal(failed.button('Record').disabled,true);
  failed.controls('button')[0].onClick();
  assert.deepEqual(failed.commands,[{kind:'calibrate',step:'check'}]);
});

test('calibrated pens, scale and overlay settings remain visible with the recording controls',()=>{
  const calibration={step:'check',state:'passed',date:new Date().toISOString(),checkMm:1.25,tipMm:{A:0.8,B:0.9},message:'Passed.'};
  const ready=settings({calibration,pens:{left:{pen:'B'}}});
  assert.match(ready.markup,/29.8 fps · 7.4 ms inference/);
  assert.match(ready.markup,/Just saved · Tip error 1.25 mm/);
  assert.match(ready.markup,/Pen A · IDs 0–4 · RMS 0.80 mm · Untracked.*Pen B · IDs 10–14 · RMS 0.90 mm · left hand/);
  assert.match(ready.markup,/Left pedal.*<kbd>C<\/kbd>.*Middle pedal.*<kbd>G<\/kbd>.*Right pedal.*<kbd>Space<\/kbd>.*<kbd>X<\/kbd> extract/);
  assert.match(ready.markup,/<kbd>C<\/kbd> \+ <kbd>Space<\/kbd>.*right hand to orbit.*zoom/);
  assert.match(ready.markup,/200 × 150 mm desk area.*stays fixed to the patient.*Work plane.*Tab.*Dashed edges/);
  assert.match(ready.markup,/far tray.*beyond the far crosses.*bare left thumb and index finger.*forceps/);
  assert.match(ready.markup,/Blue.*Below 0.005 N.*Amber.*0.005 N to below 0.1 N.*Red.*0.1 N or more.*No ring · Unknown/);
  const scale=ready.controls('select')[1];
  assert.equal(scale.value,3);
  scale.onChange({currentTarget:{value:'5'}});
  ready.controls('input')[0].onChange({currentTarget:{checked:false}});
  ready.button('Record').onClick();
  ready.button('Replay').onClick();
  assert.deepEqual(ready.hidden,[false]);
  assert.deepEqual(ready.commands,[{kind:'scale',scale:5},{kind:'record',enabled:true},{kind:'replay',enabled:true}]);
  const recording=settings({calibration,recording:true});
  assert.ok(recording.button('Replay').disabled);
  recording.button('Stop recording').onClick();
  assert.deepEqual(recording.commands,[{kind:'record',enabled:false}]);
  const replay=settings({camera:null,cameras:[],replaying:true});
  assert.ok(replay.button('Record').disabled);
  replay.button('Stop replay').onClick();
  assert.deepEqual(replay.commands,[{kind:'replay',enabled:false}]);
});

test('Pen B calibration offers a one-pen session only after A',()=>{
  const check=pen=>settings({calibration:{state:'busy',step:'tips',message:'Check',touch:{pen,index:1,cached:true,progress:0}}});
  assert.doesNotMatch(check('A').markup,/Use Pen A only/);
  const second=check('B');
  second.button('Use Pen A only').onClick();
  assert.deepEqual(second.commands,[{kind:'singlePen'}]);
});

test('Hands puts direct placement and per-marker tray selection above tracking details',()=>{
  const calls=[];
  const props={frame:{...frame,calibration:{step:'check',state:'passed',center:[0,0,0]}},
    c:{view:{catalog:[{id:'scalpel',name:'Scalpel',effect:'incise'},{id:'forceps',name:'Forceps',effect:'grasp'}]},
      sandbox:{native:true,mode:'operate',status:{run:'running'},toolChanges:{}}},
    assignments:{B:'forceps'},op:{resting:()=>false,bladeSlot:()=>undefined,pending:{},waiting:{},failed:{},state:{mounts:{},resting:{}},
      choose:(...args)=>calls.push(args),tray:(...args)=>calls.push(args)}};
  const tree=OperatingControls(props);
  const markup=renderToStaticMarkup(tree);
  assert.match(markup,/Pen A.*Equip Scalpel.*Pen B.*Forceps.*Place here.*3D tool tray/);
  assert.doesNotMatch(markup,/Bring|<select|Sandbox/);
  assert.match(markup,/<details class="hands-setup"><summary>Tools &amp; settings/);
  assert.match(markup,/3D tool tray.*Work plane/);
  const buttons=n=>Array.isArray(n)?n.flatMap(buttons):!n?.props?[]:n.type==='button'?[n.props]:buttons(n.props.children);
  const button=label=>buttons(tree).find(p=>p['aria-label']===label);
  button('Place Scalpel in pen A').onClick();
  button('Change instrument for pen B').onClick();
  button('Place Forceps in pen B').onClick();
  assert.deepEqual(calls,[['A','scalpel'],[true,'B'],['B','forceps']]);
  props.frame.calibration.tipMm={A:.8};
  assert.doesNotMatch(renderToStaticMarkup(OperatingControls(props)),/Pen B/);
  delete props.frame.calibration.tipMm;
  props.frame.replaying=true;
  assert.ok(buttons(OperatingControls(props)).every(p=>p.disabled));
  props.frame.replaying=false;
  props.op.waiting.B='forceps';
  props.op.state.mounts.left={carrier:'A',instrument:'scalpel'};
  assert.match(renderToStaticMarkup(OperatingControls(props)),/Set down.*Lift pen into view.*Cancel/);
  props.op.state.mounts={right:{carrier:'A',instrument:'scalpel'}};
  props.frame.pens={right:{pen:'A',position:[1,2,30],quaternion:[1,0,0,0]}};
  props.frame.epochMs=Date.now();
  props.op.feedback={readings:{right:{state:'Following',sentence:'The tip is moving with the pen.'}}};
  props.assignments.A='scalpel';
  const armed=renderToStaticMarkup(OperatingControls(props));
  assert.match(armed,/Following · right.*Reposition.*Set down/);
  assert.match(armed,/Draw along the blade edge.*even with Space released/);
  assert.doesNotMatch(armed,/cut simulated tissue/);
  props.op.cutAt={right:performance.now()};
  assert.match(renderToStaticMarkup(OperatingControls(props)),/Pen A cut simulated tissue/);
  props.op.cutAt.right-=4500;
  assert.doesNotMatch(renderToStaticMarkup(OperatingControls(props)),/cut simulated tissue/);
  delete props.op.waiting.B;
  props.frame.calibration.tipMm={A:.8};
  const mounted=renderToStaticMarkup(OperatingControls(props));
  assert.match(mounted,/Scalpel.*Pen A.*Following · right/);
  assert.doesNotMatch(mounted,/Choose a tool|Pen B|hands-picker|type="checkbox" checked/);
  props.frame.pens={};
  const lost=renderToStaticMarkup(OperatingControls(props));
  assert.doesNotMatch(lost,/Following/);
  assert.match(lost,/Tracking lost.*Show the pen in your right hand/);
  props.op.state.mounts={};
  const parked=renderToStaticMarkup(OperatingControls(props));
  assert.match(parked,/<h2>Scalpel<\/h2>.*Place here/);
  assert.match(parked,/type="checkbox" checked/);
  props.c.episode={inputBehind:'Simulation behind · 1.2 s'};
  assert.match(renderToStaticMarkup(OperatingControls(props)),/Simulation behind · 1.2 s.*Stop drawing.*Lift straight up/);
});

test('the work plane editor supplies six labelled axes, units and an explicit return path',()=>{
  const offsets={x:6,y:-2,depth:12,tilt:15,roll:-30,turn:90};
  const props={frame:{...frame,calibration:{step:'check',state:'passed',center:[0,0,0]}},
    c:{sandbox:{native:true,mode:'operate',status:{run:'running'},toolChanges:{}}},
    assignments:{},op:{resting:()=>false,bladeSlot:()=>undefined,pending:{},waiting:{},failed:{},
      state:{area:{offsets},mounts:{},resting:{},editingPlane:true}}};
  const markup=renderToStaticMarkup(OperatingControls(props));
  assert.equal(markup.match(/type="range"/g).length,6);
  for(const value of ['12 mm deeper','6 mm right','2 mm back','15° up','30° down','90° clockwise'])
    assert.ok(markup.includes('aria-valuetext="'+value+'"'));
  assert.match(markup,/Reset work plane.*Shallower.*Deeper.*Tilt far edge.*Tilt right edge.*Cancel.*Done/);
  assert.doesNotMatch(markup,/Equip Scalpel|Choose a tool|3D tool tray/);
  props.op.state.editingPlane=false;
  assert.match(renderToStaticMarkup(OperatingControls(props)),/12 mm deeper/);
  props.frame.recording=true;
  assert.match(renderToStaticMarkup(OperatingControls(props)),/hands-open-plane" disabled/);
});

test('the inspector samples the newest frame and drops pending readings on disconnect and unmount',()=>{
  const target=new EventTarget(),frames=[];
  let tick;
  target.setTimeout=(fn,ms)=>{assert.equal(ms,250);tick=fn;return 1;};
  target.clearTimeout=()=>{tick=undefined;};
  const send=detail=>target.dispatchEvent(new CustomEvent('sandbox-hands',{detail}));
  const current={current:null};
  const stop=subscribeHands(target,value=>frames.push(value?.epochMs??null),current);
  send(frame);
  send({...frame,epochMs:2});
  send({...frame,epochMs:3});
  assert.deepEqual(frames,[1]);
  assert.equal(current.current.epochMs,3);
  tick();
  send({...frame,epochMs:4});
  send(null);
  assert.equal(current.current,null);
  assert.deepEqual(frames,[1,3,null]);
  assert.equal(tick,undefined);
  send({...frame,epochMs:5});
  stop();
  send({...frame,epochMs:6});
  assert.deepEqual(frames,[1,3,null,5]);
  assert.equal(tick,undefined);
});

test('checkerboard guides a single hold, preserves the other pen and offers cached rechecks',()=>{
  const touch={pen:'B',index:0,phase:'pivot',progress:.6,cached:false};
  const calibration={step:'tips',state:'busy',message:'Keep the tip planted. Rock the cube gently left and right.',touch};
  const panel=settings({calibration});
  assert.match(panel.markup,/Pen B · Pivot on corner.*1 of 2/);
  assert.match(panel.markup,/Calibration progress.*value="0.6"/);
  assert.equal((panel.markup.match(/✓/g)??[]).length,0);
  assert.doesNotMatch(panel.markup,/Restart step|Motion scale|Hide hands over tool tips|Record|Replay|Uncalibrated/);
  panel.controls('button').find(b=>[].concat(b.children).join('')==='Redo pen B').onClick();
  assert.deepEqual(panel.commands,[{kind:'calibrate',step:'tips'}]);
  const saved=settings({fps:0,calibration:{...calibration,touch:{...touch,cached:true,index:1}}});
  assert.match(saved.markup,/Check saved fit.*target 2/);
  saved.button('Reconnect camera').onClick();
  assert.deepEqual(saved.commands,[{kind:'camera',name:'iPhone'}]);
});

test('the independent touch stays live without a retry button',()=>{
  const touch={pen:'A',index:1,progress:0,cached:false,phase:'retry'};
  const panel=settings({calibration:{step:'tips',state:'busy',message:'Lift and retouch.',touch}});
  assert.match(panel.markup,/Check tip.*2 of 2.*✓.*Lift and retouch/);
  assert.doesNotMatch(panel.markup,/Retry cross|Paused|Review holds/);
});

test('calibration has no shaft estimate and reports only a completed check',async()=>{
  const {TipDifference}=await server.ssrLoadModule('/src/CalibrationPreview.tsx');
  const show=delta=>renderToStaticMarkup(React.createElement(TipDifference,{delta}));
  assert.equal(show(undefined),'');
  assert.match(show([-3,4,-12]),/Last check.*3.0 mm left.*4.0 mm far.*12.0 mm below/);
  const touch={pen:'B',index:0,phase:'pivot',progress:.4,cached:false};
  const {markup}=settings({calibration:{step:'tips',state:'busy',message:'Rock side to side',touch}});
  assert.match(markup,/circle r="10" fill="none" stroke="var\(--teal\)" stroke-width="1"/);
  assert.doesNotMatch(markup,/Shaft|Estimated tip|Height unknown/);
});

test('a checked single pen needs no second fit and offers Pen B separately',()=>{
  const calibration={state:'passed',step:'check',tipMm:{A:.4},center:[0,0,0],message:'Pen A ready'};
  const ready=settings({calibration});
  assert.doesNotMatch(ready.markup,/Pen B · IDs/);
  ready.button('Add Pen B').onClick();
  assert.deepEqual(ready.commands,[{kind:'addPen'}]);
  assert.ok(settings({calibration,recording:true}).button('Add Pen B').disabled);
  const loaded=settings({calibration},true);
  assert.ok(loaded.button('Add Pen B').disabled&&loaded.button('Recalibrate').disabled);
  assert.ok(loaded.controls('select').every(e=>e.disabled));
  assert.equal(loaded.button('Record').disabled,false);
  assert.equal(settings({calibration:{...calibration,tipMm:{A:.4,B:.6}}}).button('Add Pen B'),undefined);
  const setup=renderToStaticMarkup(OperatingControls({frame:{...frame,calibration},
    assignments:{},c:{sandbox:{mode:'operate',status:{run:'running'}}},op:null}));
  assert.match(setup,/Camera.*Calibrated.*Pen A.*Verified.*Patient.*Not set.*Pick place on head/);
  assert.doesNotMatch(setup,/Pen B/);
});
