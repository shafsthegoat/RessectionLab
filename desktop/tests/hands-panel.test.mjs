import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {after,before,test} from 'node:test';
import {fileURLToPath} from 'node:url';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';

let server, HandsPanel, HandsSettings, subscribeHands;
before(async()=>{
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),logLevel:'error',
    server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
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
function settings(changes={}) {
  const commands=[], hidden=[];
  const tree=HandsSettings({frame:{...frame,...changes},onControl:command=>commands.push(command),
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
  assert.match(ready.markup,/Pen A · RMS 0.80 mm · Untracked.*Pen B · RMS 0.90 mm · left hand/);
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

test('the inspector samples the newest frame and drops pending readings on disconnect and unmount',()=>{
  const target=new EventTarget(),frames=[];
  let tick;
  target.setTimeout=(fn,ms)=>{assert.equal(ms,250);tick=fn;return 1;};
  target.clearTimeout=()=>{tick=undefined;};
  const send=detail=>target.dispatchEvent(new CustomEvent('sandbox-hands',{detail}));
  const stop=subscribeHands(target,value=>frames.push(value?.epochMs??null));
  send(frame);
  send({...frame,epochMs:2});
  send({...frame,epochMs:3});
  assert.deepEqual(frames,[1]);
  tick();
  send({...frame,epochMs:4});
  send(null);
  assert.deepEqual(frames,[1,3,null]);
  assert.equal(tick,undefined);
  send({...frame,epochMs:5});
  stop();
  send({...frame,epochMs:6});
  assert.deepEqual(frames,[1,3,null,5]);
  assert.equal(tick,undefined);
});
