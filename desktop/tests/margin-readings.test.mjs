import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {decodePose,POSE_SPLIT,POSE_STOP,POSE_INSTRUMENT,acceptedEventSlots} from '../src/surgical-state-stream.ts';
import {feltBy,marginWords,wordedKey} from '../src/sandbox-touch.ts';
import {handRotaryInjury,handOverload,overloadNotice,handCardModel,handForceText} from '../src/sandbox.ts';
import {EpisodeRun} from '../src/surgical-episode-run.ts';

test('a foot report and a measured zero angle stay with the correct instrument',()=>{
  const raw=JSON.parse(readFileSync(new URL('./fixtures/state-stream-frames.json',import.meta.url),'utf8')).frames[2];
  const seed=Buffer.from(raw,'base64'),start=seed.readUInt16LE(6);
  const bytes=new Uint8Array(start+88+2*112),v=new DataView(bytes.buffer);
  bytes.set(seed.subarray(0,start+88));v.setUint32(8,bytes.length-start,true);bytes[start+47]=2;
  v.setUint32(start+80,POSE_SPLIT|POSE_STOP|POSE_INSTRUMENT|(3<<16)|(1<<18),true);
  const slot=start+88;
  for(const [i,fields] of [[0,[0x4000,0x3c00,0x3400,0xbc00]],[1,[0xbc00,0xbc00,0xbc00,0]]]){
    const o=slot+i*112;
    bytes.set(new TextEncoder().encode(i?'right':'left'),o);
    bytes.set(new TextEncoder().encode(i?'cranial_drill':'bone_punch'),o+16);
    v.setFloat64(o+96,1,true);bytes[o+104]=2;
    fields.forEach((value,j)=>v.setUint16(slot+112*i+40+2*j,value,true));
  }
  const f={loopId:'surgical-t',kind:'pose',seq:0,quantum:0,inputSeq:0,bytes};
  const {left:foot,right:burr}=decodePose(f,true).slots;
  assert.equal(foot.instrument,'bone_punch');assert.equal(burr.instrument,'cranial_drill');
  assert.equal(foot.footLoadN,1);assert.equal(foot.softContactN,2);
  assert.equal(foot.footAgainstBone,true);assert.equal(foot.underEdgeMm,.25);
  assert.equal(burr.tableAngleDeg,0);assert.equal(burr.footLoadN,undefined);
  assert.match(marginWords(foot),/foot under edge 0.25 mm · soft contact on foot/);
  assert.match(marginWords(burr),/0° from local perpendicular/);
  assert.equal(marginWords({footAgainstBone:true}),'foot against bone');
  assert.equal(marginWords({}),'');
  assert.notEqual(wordedKey({left:foot}),wordedKey({left:{...foot,underEdgeMm:1}}));
  assert.equal(acceptedEventSlots({left:foot}).left.footLoadN,1);
  assert.equal(handOverload('left','brain_retractor','dura'),'left brain retractor · dura overloaded under the tool');
});

test('overload belongs to the measured hand even across an instrument exchange',async()=>{
  let finish,event;
  const alerts=[],api={
    surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),
    episodeInput:async()=>{queueMicrotask(()=>finish({status:'stopped',stateId:'s1'}));return {accepted:true};},
    onEvent:cb=>{event=cb;return ()=>{};},onStream:()=>()=>{}
  };
  const base={stateId:'s0',removed:[],slots:{left:{instrument:'suction'},right:{instrument:'craniotome'}}};
  const run=new EpisodeRun({id:'e',api,base,onPose:()=>{},onView:()=>{},onGoal:()=>{},
    onOverload:row=>alerts.push(handOverload(row.slot,row.instrument,row.body))});
  const done=run.run('case','s0','branch');
  const send=(live,id='e')=>event({id,event:'live',live});
  send({kind:'started',engine:'native'});
  const row={kind:'overload',revision:12,count:2,slot:'left',instrument:'brain_retractor',body:'dura'};
  send(row,'expired');send({...row,count:0});send({...row,slot:'other'});
  assert.deepEqual(alerts,[]);
  send(row);send({...row,slot:'right',body:'tissue',instrument:'craniotome'});
  assert.deepEqual(alerts,['left brain retractor · dura overloaded under the tool','right craniotome · tissue overloaded under the tool']);
  assert.match(overloadNotice,/Tool and site unknown/);
  run.stop('End test');await done;
});

test('the assigned warning leads either card and a force is printed once',()=>{
  const directInjury=handOverload('left','craniotome','dura');
  for(const selected of [true,false]){
    const card=handCardModel({slot:'left',tool:'Craniotome',directInjury,selected,inserted:true,
      progress:'moving',touching:'foot against bone',depth:'about 2 mm',injury:selected?overloadNotice:null});
    assert.deepEqual(card.lines[0],{kind:'injury',text:directInjury});
    assert.equal(card.lines.filter(x=>x.kind==='injury').length,selected?2:1);
  }
  const h={softContactN:1.25,footLoadN:1.25,softReactionN:1.25,contact:true};
  assert.equal(handForceText(h,null,marginWords(h)),marginWords(h));
  assert.match(handForceText({...h,softReactionN:2},null,marginWords(h)),/ · tissue 2.0 N/);
});

test('a soft foot reading does not obscure what the stiff load measures',()=>{
  const layers=[{kind:'bone',provenance:'estimated'}];
  const h={stiffForceN:4.1,stopTip:null,stopShaft:'bone',instrumentTip:null,instrumentShaft:null,
    underEdgeMm:.25,footLoadN:4.4,softContactN:4.4};
  const words=changes=>feltBy({...h,...changes},null,layers).said;
  assert.equal(words({}),'stopped on estimated bone against the shaft · shaft load 4.1 N · foot under edge 0.25 mm · soft contact on foot 4.4 N');
  assert.match(words({stopTip:'bone'}),/tip and against the shaft · combined stiff load 4.1 N/);
  assert.match(words({stopTip:'bone',stopShaft:null}),/at the tip · tip load 4.1 N/);
  assert.match(words({footLoadN:0,softContactN:0}),/against the shaft · 4.1 N/);
  assert.doesNotMatch(words({stiffForceN:null}),/shaft load/);
});

test('rotary removal leads the card even through exchange, a simultaneous overload and a no-chip message',async()=>{
  let finish,event;
  const injuries=[],api={
    surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),
    episodeInput:async()=>{queueMicrotask(()=>finish({status:'stopped',stateId:'s1'}));return {accepted:true};},
    onEvent:cb=>{event=cb;return ()=>{};},onStream:()=>()=>{}
  };
  const base={stateId:'s0',removed:[],slots:{left:{instrument:'suction'},right:{instrument:'craniotome'}}};
  const run=new EpisodeRun({id:'e',api,base,onPose:()=>{},onView:()=>{},onGoal:()=>{},onRotaryInjury:e=>injuries.push(e)});
  const done=run.run('case','s0','branch');
  const send=(live,id='e')=>event({id,event:'live',live});
  send({kind:'started',engine:'native'});
  const source={revision:21,slot:'left',instrument:'cranial_drill',surface:'burr'};
  const row={kind:'rotaryInjury',...source};
  send(row,'expired');send({...row,slot:'invalid'});send({...row,surface:null});send({...row,revision:NaN});
  assert.deepEqual(injuries,[]);
  send(row);
  assert.deepEqual(injuries,[source]);
  const {slot,instrument,surface}=injuries[0];
  const text=handRotaryInjury(slot,instrument,surface);
  assert.equal(text,'left cranial drill · soft tissue removed under the burr');
  assert.equal(handRotaryInjury('right','craniotome','flute'),'right craniotome · soft tissue removed under the flute');
  const card=handCardModel({slot,selected:false,inserted:true,tool:'Suction',rotaryInjury:text,
    directInjury:'Another overload',effect:{text:'No new chip',tone:'none'}});
  assert.deepEqual(card.lines.slice(0,2),[{kind:'injury',text},{kind:'injury',text:'Another overload'}]);
  run.stop('End test');await done;
});
