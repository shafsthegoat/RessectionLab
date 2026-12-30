// The live operator's bridge ends a command when a hand's card says that tissue was changed with no power on (electron/sandbox-operator.cjs, `trouble`).
// Here every sentence the page itself makes for that card is put to it: only a removal, or a held piece that tore, may end one.
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {depthCue,effectNote,goalNote,handCardModel,handOverload,HandNotes,holdEndText} from '../src/sandbox.ts';
const {trouble}=createRequire(import.meta.url)('../electron/sandbox-operator.cjs');

const card=(...lines)=>({hands:{right:{tool:'Cranial drill',state:'Inserted · inactive',lines}}});
const last=note=>({kind:'effect',text:note.text,tone:note.tone,...(note.tone==='refused'?{refused:true}:{})});
const ended=(now,before=[])=>trouble(card(...before),card(...now));
test('a later forward gap does not clear the last mechanical cut, a shaft load or an attributed injury',()=>{
  const model={slot:'right',selected:true,tool:'Scalpel',inserted:true,active:false};
  const depth=depthCue({inserted:true,contact:false,aboveMm:2.6,exact:true}).text;
  assert.equal(depth,'Surface 2.6 mm ahead on axis only');
  const pose=handCardModel({...model,depth}).lines;
  assert.equal(ended(pose),null);
  for(const text of ['Removed tissue.','Cut tissue.','Delivered 0.3 N · Removed about 0.1 mm³ of tissue.']){
    const lines=handCardModel({...model,depth,effect:{text,tone:'effect'}}).lines;
    assert.equal(lines[0].text,'Last effect · '+text);
    assert.match(ended(lines,pose),/changed with no power on/);
    assert.equal(ended(lines,lines),null);
  }
  const touching=depthCue({inserted:true,contact:true,aboveMm:4.8,exact:true}).text;
  assert.match(touching,/Touching at the side .*4.8 mm ahead on axis only/);
  const note=handOverload('right','periosteal_elevator','scalp');
  const alert=handCardModel({...model,tool:'Periosteal elevator',depth:touching,directInjury:note}).lines;
  assert.equal(alert[0].text,'Recorded · right periosteal elevator · scalp overloaded');
  assert.match(ended(alert,pose),/scalp overloaded/);
  assert.equal(ended([{...alert[0]},...pose],alert),null);
});

const source=readFileSync(new URL('../src/sandbox.ts',import.meta.url),'utf8');
const codes=[...new Set([...source.matchAll(/\b([A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+)\b/g)].map(m=>m[1]))];
const effects=['remove','coagulate','suction','irrigate','retract','grasp','probe','burr','kerf','incise','transect','sheet_cut','dissect','elevate','apply_clip','place_dressing','punch'];

test('an inspection after a cut changes nothing (K3, session 244, request 17)',()=>{
  const before=[{kind:'effect',tone:'effect',text:'Removed about 1.8 mm³ of tissue. Last feed · 0.34 N thrust · 0.16 mm/s.'},{kind:'depth',text:'stopped on estimated bone at the tip · 2.1 N · tissue 0.77 N'}];
  for(const seen of ['Cut bone visible','Assumed dura visible','Floor unclear'])
    assert.equal(ended([{kind:'inspection',text:'At inspection · '+seen},{kind:'depth',text:'Surface 7.0 mm ahead along the shaft'}],before),null,seen);
  // K3's control: a cut that comes with the inspection still ends the command.
  assert.match(ended([{kind:'inspection',text:'At inspection · Cut bone visible'},{kind:'effect',tone:'effect',text:'Cut tissue.'}],before),/no power on.*Cut tissue/);
});

test('no stop, refusal of the material, goal or end of a hold reads as a removal, whatever words are in it',()=>{
  assert.ok(codes.length>60,'the codes are read from the page: '+codes.length);
  let said=0;
  const quiet=(note,what)=>{ if(!note||note.tone==='refused')return; said++; assert.equal(ended([last(note)]),null,`${what}: ${note.text}`); };
  for(const code of codes)for(const effect of effects)for(const operation of ['apply','activate','move'])for(const field of ['noEffectReason','noRemovalReason'])
    quiet(effectNote({status:'applied',operation,[field]:code},{effect,id:'cranial_drill'}),`${code} ${effect} ${operation}`);
  quiet(effectNote({status:'applied',operation:'move',contactStop:true}),'contact');
  for(const goal of ['hold','release','grasp','extract','activate','deactivate','exchange','withdraw','letGo','move'])for(const status of ['done','partial','failed','cancelled'])
    for(const outcomeClass of [null,'contact-stop','contact-limit'])for(const reason of [null,...codes])for(const none of [false,true])quiet(goalNote({goal,status,outcomeClass,reason},none),`${goal} ${status} ${reason}`);
  for(const code of codes)if(code!=='GRIP_TEAR')quiet({text:holdEndText(code,false),tone:'none'},code);
  assert.ok(said>1000,String(said));
  for(const text of ['Last feed · 0.00 N thrust · 0.40 mm/s. Stopped with the guard foot against bone. Back off and check the opening.','Nothing happened: the tool did not press hard enough to cut this tissue.','Stopped with the punch foot against the cut edge.'])
    for(const tone of ['effect','none'])assert.equal(ended([{kind:'effect',tone,text}]),null,text);
});

test('every removal the card can say is one, once: also with a stop, a feed or another press after it',()=>{
  const cut={status:'applied',operation:'apply',removedSubSamples:9,removedCells:0},notes=new HandNotes();
  notes.press('right',true,0); notes.takeEffect('right',cut,effectNote(cut),10,.015625);
  const first=last(notes.get('right',10));
  assert.match(ended([first]),/^tissue was changed with no power on \(right hand\): Removed about 0\.1 mm³/);
  // The same removal with something said after it is the same removal; more of it is not.
  const idle={status:'applied',operation:'apply',noRemovalReason:'BELOW_CUTTING_LOAD'}; notes.takeEffect('right',idle,effectNote(idle),20,.015625);
  const then=last(notes.get('right',20)); assert.notEqual(then.text,first.text); assert.match(then.text,/ cut /); assert.equal(ended([then],[first]),null,then.text);
  assert.equal(ended([{...first,text:first.text+' Last feed · 0.34 N thrust · 0.16 mm/s.'}],[first]),null);
  for(let i=0;i<6;i++)notes.takeEffect('right',cut,effectNote(cut),30+i,.015625);
  assert.match(ended([last(notes.get('right',40))],[first]),/no power on/);
  for(const [note,why] of [[effectNote(cut),'a removal alone'],[effectNote({...cut,electricalJ:3}),'with heat'],...['remove','incise','transect','sheet_cut','kerf'].map(effect=>[effectNote({status:'applied',operation:'apply',materialChanged:true},{effect}),effect]),
    [effectNote({status:'applied',operation:'apply',removedSubSamples:4},{effect:'punch'}),'a punch'],[{text:'Cut along 8 mm.',tone:'effect'},'a blade'],[{text:'Removed under 0.1 mm³ of tissue. Then stopped with the guard foot against bone.',tone:'effect'},'with a stop'],[{text:holdEndText('GRIP_TEAR',false),tone:'none'},'a tear']])
    assert.match(ended([last(note)])??'',/no power on/,`${why}: ${note.text}`);
});

test('what a blade, scissors, an elevator or a forceps does by being moved ends nothing in the hand that is moved, and everything else on that card still does',()=>{
  const moves={status:'applied',operation:'move'},applies={status:'applied',operation:'apply',materialChanged:true};
  // [effect of the tool in the catalogue, its name, a sentence of the page]
  const said=[['incise','Scalpel',effectNote({...moves,removedSubSamples:3})],['incise','Scalpel',effectNote(applies,{effect:'incise'})],['incise','Scalpel',{text:'Cut along 8 mm.',tone:'effect'}],
    ['transect','Micro scissors',effectNote(applies,{effect:'transect'})],['sheet_cut','Dural scissors',effectNote(applies,{effect:'sheet_cut'})],['elevate','Periosteal elevator',effectNote({...moves,removedCells:2})],
    ['dissect','Microsurgical dissector',effectNote({...moves,removedCells:2})],['grasp','Tumor forceps',{text:holdEndText('GRIP_TEAR',false),tone:'none'}]];
  const put=(tool,works,moved,...lines)=>({hands:{left:{tool,state:'Inserted · inactive',lines:[]},right:{tool,state:'Inserted · inactive',lines}},works:{left:works,right:works},moved});
  for(const [works,tool,note] of said){
    const was=put(tool,works,[]),line=last(note);
    assert.equal(trouble(was,put(tool,works,['right'],line)),null,`${tool}: ${note.text}`);
    for(const moved of [[],['left']])assert.match(trouble(was,put(tool,works,moved,line)),/no power on \(right hand\)/,`${tool}, moved ${moved}: ${note.text}`);
    assert.match(trouble(was,put(tool,'retract',['right'],line)),/no power on/,note.text);
    // Held tissue that is lost with it still ends the command, as the loss of the hold.
    assert.match(trouble({...was,hands:{...was.hands,right:{...was.hands.right,lines:[{kind:'holding',text:'Attached tissue · 0.8 N'}]}}},put(tool,works,['right'],line)),/no longer holds/,tool);
    for(const [text,ends] of [['Simulation behind. Motion not started. Release and retry.',/^refused, simulation behind/],['Refused: outside the exposed region.',/^refused/]])assert.match(trouble(was,put(tool,works,['right'],line,{kind:'effect',tone:'refused',text,refused:true})),ends);
    assert.match(trouble(was,put(tool,works,['right'],line,{kind:'injury',text:'Simulated vessel injury'})),/vessel injury/);
  }
});
