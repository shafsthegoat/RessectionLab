import test from 'node:test';
import assert from 'node:assert/strict';
import {hasStop,stopMarks,visibilityWords} from '../src/sandbox-contact-visibility.ts';
import {feltBy} from '../src/sandbox-touch.ts';

const view={position:[0,0,10],target:[0,0,0],up:[0,1,0],verticalFovDeg:90};
const pane={left:50,top:150,width:400,height:200};
const hand={instrument:'cusa',inserted:true,contactLimited:true,stopShaft:'vein',stiffForceN:0.08,
  stopTip:null,instrumentShaft:null,instrumentTip:null,
  stopPoints:{stopShaft:{point:[3,2,0],label:14,shaft:true}}};
const at=Math.hypot(3,2,10);

test('the actual shaft point is projected through covering cortex, without revealing the underlying vessel',()=>{
  const marks=stopMarks(hand,view,pane,(origin,direction)=>{
    assert.deepEqual(origin,view.position);
    assert.deepEqual(direction,[3/at,2/at,-10/at]);
    return {distance:at-2,material:'soft_tissue',object:'source-surface:pial'};
  });
  assert.deepEqual(marks,[{key:'stopShaft',shaft:true,at:[280,230],visibility:'covered',cover:'cortex'}]);
  assert.equal(visibilityWords(marks),'Shaft stop hidden behind the cortex');
  const words=feltBy(hand,null,[{kind:'vein',provenance:'estimated'}]).said;
  assert.match(words,/estimated vein against the shaft/);
  assert.match(words,/tolerance UNKNOWN/);
});

test('a generic vessel cannot establish the visibility of an estimated vein and missing evidence stays unknown',()=>{
  const visible=stopMarks(hand,view,pane,()=>({distance:at,material:'vessel',object:'source-vein'}));
  assert.equal(visible[0].visibility,'visible');
  assert.equal(visibilityWords(visible),'');
  for(const shown of [null,{distance:at,material:'vessel',object:''}]){
    assert.equal(visibilityWords(stopMarks(hand,view,pane,()=>shown)),'Shaft stop not visible in this view');
  }
  const old=stopMarks({...hand,stopPoints:undefined},view,pane,()=>assert.fail());
  assert.equal(old[0].at,null);
  assert.equal(visibilityWords(old),'Shaft stop · visibility UNKNOWN');
});

test('a handpiece can hide a registered contact with no intervening tissue',()=>{
  const hit=()=>({distance:at,material:'vessel',object:'source-vein'});
  const blocked=stopMarks(hand,view,pane,hit,(x,y)=>{
    assert.deepEqual([x,y],[280,230]);
    return at-5;
  });
  assert.equal(visibilityWords(blocked),'Shaft stop hidden behind an instrument');
  for(const front of [null,at,at-.5,at+2])
    assert.equal(visibilityWords(stopMarks(hand,view,pane,hit,()=>front)),'');
  const cortex=()=>({distance:at-2,material:'soft_tissue',object:'source-cortex'});
  assert.equal(visibilityWords(stopMarks(hand,view,pane,cortex,()=>at-5)),'Shaft stop hidden behind the cortex');
});

test('each end uses its own depth and a point outside the frame cannot stick to the edge',()=>{
  for(const point of [[0,0,12],[39,2,0]]) {
    const both={...hand,stopTip:'dura',stopPoints:{...hand.stopPoints,stopTip:{point,label:4,shaft:false}}};
    const out=stopMarks(both,view,pane,()=>({distance:at,material:'vessel',object:'vein'}));
    assert.equal(out.length,2);
    assert.equal(out[0].at,null);
    assert.equal(out[1].visibility,'visible');
    assert.equal(visibilityWords(out),'Tip stop outside the frame');
    assert.match(feltBy(both,null,[{kind:'dura',provenance:'assumed'}]).said,/assumed dura/);
  }
});

test('a placed hold, a withdrawn hand, and an unloaded brush have no persistent stop mark',()=>{
  for(const change of [{held:true,instrument:'brain_retractor',grip:false},{inserted:false},{contactLimited:false,stiffForceN:0.003},{stopShaft:null}]){
    const now={...hand,...change};
    assert.equal(hasStop(now),false);
    assert.deepEqual(stopMarks(now,view,pane,()=>assert.fail()),[]);
  }
  assert.equal(hasStop({...hand,contactLimited:false,stiffForceN:0.005}),true);
});

test('a shaft-limited turn is history once released, with no invented force, current marker or tip travel',async()=>{
  const {lastStop,lastStopText}=await import('../src/sandbox-touch.ts');
  const layers=[{kind:'dura',provenance:'assumed'}];
  const air={instrument:'cusa',inserted:true,position:[0,0,12],quaternion:[1,0,0,0],contact:false,contactLimited:false,
    stopTip:null,stopShaft:null,instrumentTip:null,instrumentShaft:null,stiffForceN:0,stopForceN:0};
  const near={...air,stopShaft:'foldedDura'};
  const turn={...near,contact:true,contactLimited:true,stiffForceN:null};
  assert.equal(lastStop(undefined,near),undefined);
  const kept=lastStop(undefined,turn);
  assert.equal(lastStopText(kept,layers),null);
  const gone=lastStop(kept,air);
  assert.equal(lastStopText(gone,layers),'Last shaft stop · assumed folded dura');
  assert.equal(hasStop(air),false);
  assert.equal(feltBy(air,null,layers).said,null);
  assert.equal(lastStop(gone,{...air,inserted:false}),undefined);
  assert.equal(lastStop(gone,{...air,instrument:'burr'}),undefined);
});
