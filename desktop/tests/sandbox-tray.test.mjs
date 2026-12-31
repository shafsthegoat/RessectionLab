// The Sandbox's tool tray, the keys of a hand, the last effect of a hand and the session clock (src/sandbox.ts): everything
// that decides what a person sees at the hand, without the engine.
import assert from 'node:assert/strict';
import test from 'node:test';
import {adjacentTool,answersAppliedTool,changeTool,effectNote,extractGoal,goalNote,handHolds,holdEndText,HandNotes,regionWords,handKeys,handKeysText,holdingText,heldWhat,noteForBodyHold,plainReason,sandboxClock,
  sandboxHotkey,refusalSentence,SessionClock,PLACED_LOAD_THRESHOLD_N,takeGoal,takeStroke,advanceAlongShaft,toolChangeText,toolGroups} from '../src/sandbox.ts';

import {behindText,handCardModel,inputBehind} from '../src/sandbox.ts';

test('a delayed simulation warns on the native threshold and explains a refused motion on its hand',()=>{
  const started={rateHz:40,nativeWorld:{inputAdmissionRevision:2,inputAdmission:{warnTicks:4}}};
  assert.deepEqual([3,4,39,40,3].map(n=>inputBehind(n/40,started)),[false,true,true,true,false]);
  for(const revision of [3,4,5,6]){
    started.nativeWorld.inputAdmissionRevision=revision;
    assert.deepEqual([3,4,39,40,452,3].map(n=>inputBehind(n/40,started)),[false,true,true,true,true,false]);
  }
  assert.equal(inputBehind(2,{}),false);
  assert.deepEqual([3,4,13,40].map(n=>behindText(n/40,started)),[null,'Simulation behind · 0.1 s','Simulation behind · 0.3 s','Simulation behind · 1.0 s']);
  const effect=effectNote({status:'refused',noEffectReason:'SIMULATION_BEHIND'});
  assert.deepEqual(goalNote({goal:'steer',status:'refused',reason:'SIMULATION_BEHIND'}),effect);
  const card=handCardModel({slot:'right',tool:'Dissector',inserted:true,active:false,progress:'Bringing',effect});
  assert.equal(card.lines[0].text,'Simulation behind. Motion not started. Release and retry.');
  assert.equal(card.lines[0].tone,'refused');
  assert.equal(card.lines.filter(line=>line.kind==='effect').length,1);
});

const catalog=[
  {id:'cranial_drill',name:'Cranial drill',category:'Bone',effect:'burr'},{id:'cusa',name:'CUSA / ultrasonic aspirator',category:'Removal',effect:'remove'},
  {id:'brain_retractor',name:'Brain retractor',category:'Manipulation',effect:'retract'},{id:'scalpel',name:'Scalpel',category:'Cutting',effect:'incise'},
  {id:'tumor_forceps',name:'Tumor forceps',category:'Manipulation',effect:'grasp'},{id:'frazier_suction',name:'Frazier suction',category:'Fluid',effect:'suction'},
  {id:'bipolar_forceps',name:'Bipolar forceps',category:'Energy',effect:'coagulate'},{id:'odd',name:'Odd tool',category:'Experimental',effect:'x'},
  {id:'needle_driver',name:'Needle driver',category:'Closure',effect:'approximate'},{id:'dissector',name:'Microsurgical dissector',category:'Separation',effect:'dissect'}];

test('the tray groups the catalogue by its own categories in surgical order, and names no tool itself',()=>{
  const groups=toolGroups(catalog);
  assert.deepEqual(groups.map(g=>g.category),['Bone','Removal','Cutting','Separation','Manipulation','Fluid','Energy','Closure','Experimental']);
  assert.deepEqual(groups.find(g=>g.category==='Manipulation').tools.map(t=>t.id),['brain_retractor','tumor_forceps']);
  assert.equal(groups.find(g=>g.category==='Removal').tools[0].short,'CUSA');
  assert.equal(groups.find(g=>g.category==='Removal').tools[0].name,'CUSA / ultrasonic aspirator');
  assert.deepEqual(toolGroups([]),[]);
  assert.deepEqual(toolGroups([{id:'a',name:'A',category:''}]).map(g=>g.category),['Other']);
});

test('the bracket keys step through the tray in order and wrap',()=>{
  const groups=toolGroups(catalog),ids=groups.flatMap(g=>g.tools.map(t=>t.id));
  assert.equal(adjacentTool(groups,ids[0],1),ids[1]);
  assert.equal(adjacentTool(groups,ids[0],-1),ids.at(-1));
  assert.equal(adjacentTool(groups,ids.at(-1),1),ids[0]);
  assert.equal(adjacentTool(groups,'gone',1),ids[0]);
  assert.equal(adjacentTool([],'x',1),null);
});

test('Tab takes the other hand from the field or the steering pad only, never from a control that owns it',()=>{
  const key=(code,target,extra={})=>({code,ctrlKey:false,metaKey:false,altKey:false,repeat:false,target,...extra});
  const el=(tag,attrs={})=>({tagName:tag,getAttribute:name=>attrs[name]??null});
  assert.equal(sandboxHotkey(key('Tab',el('BODY'))),'hand');
  assert.equal(sandboxHotkey(key('Tab',el('DIV',{role:'application'}))),'hand');
  assert.equal(sandboxHotkey(key('Tab',el('DIV',{'data-operative-steering':''}))),'hand');
  assert.equal(sandboxHotkey(key('Tab',el('BUTTON'))),null,'a focused button keeps ordinary keyboard navigation');
  assert.equal(sandboxHotkey(key('Tab',el('SELECT'))),null);
  assert.equal(sandboxHotkey(key('Tab',el('BODY'),{shiftKey:true})),null);
  assert.equal(sandboxHotkey(key('Tab',el('BODY'),{repeat:true})),'stay','a held Tab is consumed: no second switch, no focus move');
  assert.equal(sandboxHotkey(key('BracketRight',el('BODY'))),'toolNext');
  assert.equal(sandboxHotkey(key('BracketLeft',el('DIV'))),'toolPrevious');
  assert.equal(sandboxHotkey(key('KeyK',el('BODY'))),'pause');
});

test('G, X and Space follow what the catalogue says each tool is',()=>{
  const tool=id=>catalog.find(t=>t.id===id);
  const retractor=handKeys(tool('brain_retractor'),false),forceps=handKeys(tool('tumor_forceps'),false),frazier=handKeys(tool('frazier_suction'),true);
  const frazierOff=handKeys(tool('frazier_suction'),false),cusa=handKeys(tool('cusa'),false),unknown=handKeys(undefined,false);
  assert.equal(retractor.take.type,'hold');assert.equal(retractor.extract,false);
  assert.equal(forceps.take.type,'grasp');assert.equal(forceps.extract,true);
  assert.equal(frazier.take.type,'suction');assert.equal(frazier.take.momentary,true);
  assert.equal(frazierOff.take,null,'suction grip needs the declared traction model');
  assert.equal(cusa.take,null);assert.equal(cusa.extract,false);assert.equal(unknown.take,null);
  assert.equal(cusa.apply,'removes tissue');assert.equal(handKeys(tool('bipolar_forceps'),false).apply,'coagulates');
  // retractor hold: the goal names no path; with the hand's accepted pose it carries the closing stroke along the shaft
  const hold=takeGoal(retractor,'left',false,{});
  assert.deepEqual(hold,{kind:'hold',slot:'left'});
  assert.ok(!('path' in hold)&&!('pose' in hold));
  const identity={position:[1,2,3],quaternion:[0,0,0,1]},turned={position:[0,0,0],quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]};
  assert.deepEqual(takeGoal(retractor,'left',false,{},identity),{kind:'hold',slot:'left',
    pose:{position:[1,2,3+takeStroke.advanceMm],quaternion:[0,0,0,1]},speedMmPerSecond:takeStroke.speedMmPerSecond});
  const ahead=advanceAlongShaft(turned,2).position;
  assert.ok(Math.abs(ahead[0]-2)<1e-12&&Math.abs(ahead[1])<1e-12&&Math.abs(ahead[2])<1e-12,'the shaft is the tool +z');
  assert.deepEqual(takeGoal(retractor,'left',true,{},identity),{kind:'release',slot:'left'},'G again releases');
  // a retractor whose card already reads tissue load is held where it stands; with less than the card's threshold it still advances
  assert.deepEqual(takeGoal(retractor,'left',false,{},identity,PLACED_LOAD_THRESHOLD_N),{kind:'hold',slot:'left'});
  const hook=handKeys({effect:'stay',id:'scalp_hook'},true);
  assert.deepEqual(takeGoal(hook,'left',false,{},identity),{kind:'hold',slot:'left'},'the arm takes a hook where the hand is, with no closing stroke');
  assert.match(handKeysText(hook,false),/hooks the tissue at the tip.*G leaves it on the self-retaining arm/);
  assert.ok(takeGoal(retractor,'left',false,{},identity,PLACED_LOAD_THRESHOLD_N*.9).pose);
  assert.ok(takeGoal(forceps,'right',false,{},identity,.05).pose,'a grasp keeps its closing stroke');
  // grasp closes the jaws (the engine grasps at <= 0.5 mm) whatever opening the tool rests at; X extracts only while held
  assert.deepEqual(takeGoal(forceps,'right',false,{jawOpeningMm:2.5}),{kind:'grasp',slot:'right',parameters:{jawOpeningMm:0}});
  assert.deepEqual(takeGoal(forceps,'right',false,{jawOpeningMm:2.5},identity).pose.position,[1,2,3+takeStroke.advanceMm]);
  assert.deepEqual(handKeys(tool('bipolar_forceps'),false).closing,{},'the bipolar coagulates at its aperture: shut, nothing lies between the tips');assert.deepEqual(forceps.closing,{jawOpeningMm:0});assert.deepEqual(cusa.closing,{});
  assert.deepEqual(takeGoal(forceps,'right',true,{jawOpeningMm:2.5}),{kind:'release',slot:'right'});
  assert.equal(extractGoal(forceps,'right',false),null);
  assert.deepEqual(extractGoal(forceps,'right',true),{kind:'extract',slot:'right'});
  assert.equal(extractGoal(retractor,'left',true),null,'a retractor does not extract');
  assert.equal(takeGoal(frazier,'left',false,{}),null,'suction grip is a held key owned by LiveManipulation');
  assert.equal(takeGoal(cusa,'left',false,{}),null);
  assert.match(handKeysText(forceps,false),/Space \(hold\) grasps · G grasps tissue at the tip · X extracts what is grasped · F brings the tool/);
  assert.match(handKeysText(retractor,true),/G releases/);
  assert.match(handKeysText(frazier,false),/G \(hold\) grips tissue/);
  assert.match(handKeysText(frazier,false,true),/nothing gripped yet/,'the G hint follows the state: suction on, nothing taken');
  assert.match(handKeysText(frazier,true,true),/Release G to let go/);
});

test('a hand that holds something says so, from the engine pose flags',()=>{
  const retractor=handKeys(catalog.find(t=>t.id==='brain_retractor'),false);
  assert.equal(holdingText('Brain retractor',retractor,{grip:false,held:true}),'Holding tissue');
  assert.equal(holdingText('Membrane forceps',handKeys(catalog.find(t=>t.id==='tumor_forceps'),false),{grip:false,held:true},'the dural flap'),'Holding the dural flap');
  assert.equal(holdingText('Brain retractor',retractor,{grip:false,held:false}),null);
  assert.equal(holdingText('CUSA / ultrasonic aspirator',handKeys(catalog[1],false),{grip:true,held:false}),'Holding tissue');
  const frazier=handKeys({id:'frazier_suction',effect:'suction'},true);
  assert.equal(holdingText('Frazier suction',frazier,{grip:false,held:false},null,true),'Suction on · nothing gripped','a grip that takes nothing says so');
  assert.equal(holdingText('Frazier suction',frazier,{grip:false,held:false},null,false),null,'with the suction off there is nothing to say');
  assert.equal(holdingText('Frazier suction',frazier,{grip:true,held:true},null,true),'Holding tissue');
  assert.equal(holdingText('Brain retractor',retractor,{grip:false,held:false},null,true),null,'a retractor that took nothing is told by the Hold-taken note');
  assert.equal(holdingText('x',retractor,undefined),null);
});

test('X and G act on the newest engine hold, not on the drawn field that trails it',()=>{
  const free={grip:false,held:false},holds={grip:false,held:true};
  assert.equal(handHolds(free,holds,'tissue'),false,'a grip lost since the drawn field');
  assert.equal(handHolds(holds,free,null),true,'a grip taken since the drawn field');
  assert.equal(handHolds(free,free,'the dural flap'),true,'a flap is held through its exposure body');
  assert.equal(handHolds(null,holds,null),true);assert.equal(handHolds(null,undefined,null),false);
});

test('the answer to an applied tool replaces the note of a stopped tool change; the stopped move itself does not',()=>{
  const row=(operation,over={})=>({inputSeq:1,slot:'right',revision:5,status:'accepted',operation,...over});
  const answers=(effect,tool)=>answersAppliedTool(effect,effectNote(effect,tool));
  assert.equal(answers(row('apply',{noEffectReason:'NO_ELECTRODE_HEAT_DELIVERED'}),{effect:'coagulate'}),true);
  assert.equal(answers(row('apply',{removedCells:3}),{effect:'remove'}),true);
  assert.equal(answers(row('apply',{status:'refused',noEffectReason:'NO_CUTTER_FEED'})),true);
  assert.equal(answers(row('move',{contactStop:'CONTACT_FORCE_LIMIT'})),false,'the interrupted bring reports this itself');
  assert.equal(answers(row('apply',{status:'cancelled'})),false);
});

test('the last effect of a hand reads what physically happened, from the engine rows',()=>{
  const row=over=>({inputSeq:1,slot:'right',revision:5,status:'accepted',operation:'apply',...over});
  assert.equal(effectNote(row({removedSubSamples:12,removedCells:0}),{effect:'remove'}).text,'Removed tissue.');
  // O1: the flat of a blade across the cut is told on a steer (move) row, ahead of the contact stop, with the keys that turn it.
  assert.equal(effectNote({...row({}),operation:'move',noRemovalReason:'BLADE_FLAT_ACROSS_CUT',contactStop:'CONTACT_FORCE_LIMIT'},{effect:'cut'}).text,
    'Nothing cut: the flat of the blade is across the cut: turn the blade into the line with Q or E.');
  assert.equal(effectNote(row({removedCells:3,aspiratedMm3:.4567}),{effect:'remove'}).text,'Removed tissue · aspirated 0.46 mm³.');
  assert.equal(effectNote(row({aspiratedMm3:1.2}),{effect:'suction'}).text,'Aspirated 1.20 mm³.');
  assert.deepEqual(effectNote(row({noEffectReason:'No compatible structure intersected by the working tip'}),{effect:'coagulate'}),
    {text:'Nothing happened: No compatible structure intersected by the working tip.',tone:'none',nothing:'No compatible structure intersected by the working tip',idle:true,pastIt:false});
  assert.equal(effectNote(row({noEffectReason:'NO_TISSUE_IN_CUTTING_REGION'}),{effect:'remove'}).text,'Nothing happened: no tissue in the cutting region.');
  assert.equal(effectNote(row({noEffectReason:'NO_CUTTER_FEED'})).text,'Nothing happened: the cutter did not advance.');
  assert.equal(effectNote(row({noEffectReason:'NO_LIQUID_AT_MOUTH'})).text,'Nothing happened: no liquid at the suction mouth.');
  assert.equal(effectNote(row({electricalJ:.125,materialChanged:true}),{effect:'coagulate'}).text,'Delivered 0.125 J of heat.');
  assert.equal(effectNote(row({movedMm:.00059,noRemovalReason:'NO_ELECTRODE_HEAT_DELIVERED'}),{effect:'coagulate'}).text,
    'Nothing happened: the electrodes delivered no heat.');
  assert.equal(effectNote(row({status:'refused',noEffectReason:'TOOL_HAS_NO_JAWS',operation:'move'})).text,'Refused: this tool has no jaws.');
  assert.equal(effectNote(row({status:'refused',noEffectReason:'EPISODE_PAUSED',operation:undefined})).text,'Refused: the session is paused.');
  assert.equal(effectNote(row({status:'refused',noEffectReason:'The hand must be withdrawn before an exchange',operation:'exchange'})).tone,'refused');
  assert.equal(effectNote(row({operation:'move',movedMm:.4,contactStop:'Contact limit reached.'})).text,'Stopped at contact.');
  assert.equal(effectNote(row({operation:'move',movedMm:.4})),null,'a plain move is not an effect worth saying');
  assert.equal(effectNote(row({operation:'move',noEffectReason:'TARGET_ALREADY_REACHED'})),null);
  assert.equal(effectNote(row({status:'cancelled'})),null);assert.equal(effectNote(row({status:'superseded'})),null);
  assert.equal(effectNote(row({toolStateChanged:true}),{effect:'coagulate'}).text,'Coagulated tissue.');
  assert.equal(effectNote(row({}),{effect:'coagulate'}).text,'Coagulated tissue.');
  assert.equal(effectNote(row({}),{effect:'dissect'}).text,'Applied · nothing measurable changed.');
});

test('a discrete goal says what it did; a refusal carries the engine reason in plain words',()=>{
  const done=goal=>goalNote({goal,status:'done',outcomeClass:'accepted'});
  assert.equal(done('letGo').text,'Instrument released.');
  assert.equal(done('hold').text,'Hold taken.');assert.equal(done('grasp').text,'Grasp taken.');assert.equal(done('release').text,'Released.');
  assert.equal(done('extract').text,'Extracted.');assert.equal(done('exchange').text,'Instrument exchanged.');
  assert.equal(done('move'),null,'a steering goal that ended normally says nothing');
  assert.equal(goalNote({goal:'hold',status:'done',outcomeClass:'accepted'},true).text,'Hold requested · nothing was held.');
  assert.deepEqual(goalNote({goal:'grasp',status:'refused',outcomeClass:'refused-other',reason:'EPISODE_GOAL_INVALID: kind'}),{text:'Refused: kind.',tone:'refused'});
  assert.equal(goalNote({goal:'exchange',status:'refused',outcomeClass:'refused-tool',reason:null}).text,'Refused: the instrument is not in the right state.');
  assert.equal(goalNote({goal:'move',status:'cancelled',outcomeClass:null}),null);
  assert.equal(goalNote({goal:'move',status:'done',outcomeClass:'contact-stop'}).text,'Stopped at contact.');
  assert.equal(plainReason('TOOL_STATE_ALREADY_SET'),'the instrument was already in that state');
  assert.equal(plainReason('SOME_NEW_CODE'),'some new code');
  assert.equal(plainReason('EPISODE_X: the thing failed'),'the thing failed');
  assert.equal(plainReason(null),'the engine gave no reason');
});

test('an effect shows for a few seconds and then fades to neutral; a repeat only refreshes it',()=>{
  const notes=new HandNotes();
  assert.equal(notes.take('right',{text:'Removed tissue.',tone:'effect'},1000),true);
  assert.equal(notes.get('right',1000+HandNotes.fadeMs-1).text,'Removed tissue.');
  assert.equal(notes.get('right',1000+HandNotes.fadeMs),null,'faded');
  assert.equal(notes.get('left',1000),null,'the other hand is neutral');
  assert.equal(notes.take('right',{text:'Removed tissue.',tone:'effect'},9000),true,'after a fade the same words are news again');
  assert.equal(notes.take('right',{text:'Removed tissue.',tone:'effect'},10000),false,'a repeat while showing is not a change');
  assert.equal(notes.get('right',10000+HandNotes.fadeMs-1).text,'Removed tissue.','and it refreshed the time');
  assert.equal(notes.take('right',null,10500),false);
  assert.equal(notes.nextFade(10000),HandNotes.fadeMs);
  notes.clear();assert.equal(notes.get('right',10000),null);assert.equal(notes.nextFade(10000),null);
});

// --- the one-click tool change ------------------------------------------------------------------------------------------
function fake(hand,results={}){
  const calls=[],progress=[],state={...hand};
  const port={hand:()=>({...state}),
    async send(goal){calls.push(goal.kind);const r=results[goal.kind]??{ok:true,status:'done',reason:null};
      if(r.ok&&goal.kind==='withdraw')state.inserted=false;if(r.ok&&goal.kind==='exchange')state.instrument=goal.instrument;
      if(r.ok&&goal.kind==='deactivate')state.active=false;return r;},
    async whenHand(_slot,ready){return ready({...state});}};
  return {port,calls,progress,run:(to='bipolar_forceps')=>changeTool(port,'right',to,stage=>progress.push(stage),id=>id==='cusa'?'CUSA':id)};
}
const inserted={instrument:'cusa',inserted:true,active:false,grip:false,held:false};

test('an inserted hand is withdrawn first and then exchanged, saying each step',async()=>{
  const t=fake(inserted),result=await t.run();
  assert.deepEqual(t.calls,['withdraw','exchange']);
  assert.deepEqual(t.progress,['withdrawing','exchanging']);
  assert.deepEqual(result,{ok:true,message:null});
  assert.equal(toolChangeText.withdrawing,'Withdrawing…');assert.equal(toolChangeText.exchanging,'Exchanging…');
});

test('a withdrawn hand exchanges at once; an active one is switched off first; the same tool is nothing to do',async()=>{
  let t=fake({...inserted,inserted:false});await t.run();assert.deepEqual(t.calls,['exchange']);
  t=fake({...inserted,active:true});await t.run();assert.deepEqual(t.calls,['deactivate','withdraw','exchange']);assert.deepEqual(t.progress,['deactivating','withdrawing','exchanging']);
  t=fake(inserted);assert.deepEqual(await t.run('cusa'),{ok:true,message:null});assert.deepEqual(t.calls,[]);
  assert.equal((await changeTool({hand:()=>null},'left','cusa',()=>{})).ok,false);
});

test('a hand that holds tissue is not changed: it says what to do first and sends nothing',async()=>{
  for(const held of [{held:true},{grip:true}]){
    const t=fake({...inserted,...held}),result=await t.run();
    assert.equal(result.ok,false);assert.match(result.message,/Release the held tissue first \(press G\)/);
    assert.deepEqual(t.calls,[]);
  }
});

test('an engine refusal is told in its own words and says where the hand was left',async()=>{
  let t=fake(inserted,{withdraw:{ok:false,status:'refused',reason:'WITHDRAW_BLOCKED_BY_CONTACT'}}),r=await t.run();
  assert.deepEqual(t.calls,['withdraw']);
  assert.match(r.message,/right hand could not withdraw: withdraw blocked by contact\./);
  assert.match(r.message,/CUSA has not moved and is still in the field/);
  t=fake({...inserted,inserted:false},{exchange:{ok:false,status:'refused',reason:'Instrument is not in the catalogue'}});r=await t.run();
  assert.match(r.message,/right hand could not change tools: Instrument is not in the catalogue\./);
  assert.match(r.message,/withdrawn and still holds the CUSA/);
  t=fake({...inserted,active:true},{deactivate:{ok:false,status:'refused',reason:null}});r=await t.run();
  assert.deepEqual(t.calls,['deactivate']);assert.match(r.message,/could not switch off: the engine gave no reason\./);
});

test('a change stopped partway by Pause or Reset says so instead of failing silently',async()=>{
  const t=fake(inserted,{withdraw:{ok:false,status:'cancelled',reason:null}}),r=await t.run();
  assert.equal(r.ok,false);assert.match(r.message,/^Stopped while withdrawing\. The CUSA has not moved/);
  const u=fake({...inserted,inserted:false},{exchange:{ok:false,status:'replaced',reason:null}});
  assert.match((await u.run()).message,/^Stopped while exchanging\./);
  const stuck=fake(inserted);stuck.port.whenHand=async()=>false;
  assert.match((await stuck.run()).message,/still reads as inserted/);
});

// --- the session clock --------------------------------------------------------------------------------------------------
test('the Sandbox clock is monotonic across pause, leaving, an episode restart, and zero again only after a reset',()=>{
  const clock=new SessionClock();
  // The engine's cumulative clock is 3600 s at the prepared start; the first episode's own clock starts at 0.
  assert.ok(Math.abs(clock.take({elapsedSeconds:3600.025,simulatedS:.025})-.025)<1e-9);
  assert.ok(Math.abs(clock.take({elapsedSeconds:3612,simulatedS:11.975})-12)<1e-9);
  assert.ok(Math.abs(clock.read(3612)-12)<1e-9,'the viewer chip reads the same seconds as the panel');
  // pause: no ticks, the same poses; leaving and coming back keeps the episode (or restarts it on the same state)
  assert.ok(Math.abs(clock.take({elapsedSeconds:3612,simulatedS:11.975})-12)<1e-9);
  // the wall budget ended the episode and a new one starts on the same state: its own clock restarts at 0 but the session's goes on
  assert.ok(Math.abs(clock.take({elapsedSeconds:3612.025,simulatedS:.025})-12.025)<1e-9,'a restarted episode continues the session clock');
  assert.ok(Math.abs(clock.take({elapsedSeconds:3630,simulatedS:18})-30)<1e-9);
  // a reset returns to the prepared start (the engine's clock is 3600 again) under a new episode
  clock.reset();
  assert.equal(clock.read(3600),null,'unknown until the first pose of the new episode');
  assert.ok(Math.abs(clock.take({elapsedSeconds:3600.025,simulatedS:.025})-.025)<1e-9,'back to zero');
  assert.equal(sandboxClock(5,10),0,'never negative');
  assert.equal(sandboxClock(null,10),null);assert.equal(sandboxClock(5,undefined),null);
});

test('G is never silent: a hold stroke stopped at the tissue says whether it held, and why not',()=>{
  const partial=reason=>({goal:'hold',status:'partial',outcomeClass:'contact-limit',reason});
  assert.equal(goalNote(partial('TUBE_CONTACT_LIMIT'),false).text,'Hold taken.','the stroke ended at a contact limit but the hand holds');
  assert.equal(goalNote(partial('UNSUPPORTED_MATERIAL'),true).text,'Nothing was held: this tool does not act on this tissue here.');
  assert.equal(goalNote({goal:'hold',status:'partial',outcomeClass:'contact-limit'},true).text,'Nothing was held: the tool stopped at contact before the hold formed.');
  assert.equal(goalNote({goal:'grasp',status:'partial',outcomeClass:'contact-limit',reason:'X_CODE'},true).tone,'none');
  assert.equal(goalNote({goal:'hold',status:'done',outcomeClass:'accepted',reason:'NO_RETAINED_MATERIAL_OR_LIQUID_CHANGE'},true).text,'Hold requested · nothing was held: nothing was removed or aspirated.');
  assert.equal(goalNote({goal:'move',status:'partial',outcomeClass:'contact-limit'}).text,'Contact limit reached.');
});

test('a flap held through its exposure body is named from the stream field and the grasp note says it was taken',()=>{
  const view={holds:{},operativeExposureV1:{bodies:{dura:{heldBy:'right'},scalp:{heldBy:null}},objects:[]}};
  assert.equal(heldWhat(view,'right'),'the dural flap');
  assert.equal(heldWhat(view,'left'),null);
  const nothing=goalNote({goal:'grasp',status:'done',outcomeClass:'accepted'},true);
  assert.equal(noteForBodyHold(nothing,heldWhat(view,'right')).text,'Grasp taken.');
  assert.equal(noteForBodyHold(nothing,null).text,nothing.text);
  const other={text:'Released.',tone:'effect'};
  assert.equal(noteForBodyHold(other,'the dural flap'),other);
});

// --- the native world keeps a placed instrument across a tool change ---------------------------------------------------------
function nativeFake(hand){
  const calls=[],remembered={},state={...hand,position:[10,2,60],quaternion:[0,0,0,1]};
  const port={hand:()=>({...state}),keepsPlaced:true,
    placedLeft:slot=>remembered[slot]??null,rememberPlaced:(slot,placed)=>{if(placed)remembered[slot]=placed;else delete remembered[slot];},
    async send(goal){calls.push(goal.kind+(goal.instrument?':'+goal.instrument:''));
      if(goal.kind==='exchange'){state.instrument=goal.instrument;state.inserted=false;state.held=false;state.placed=true;}
      if(goal.kind==='place'){state.inserted=true;state.placed=false;state.held=true;}
      return {ok:true,status:'done',reason:null};},
    async whenHand(_slot,ready){return ready({...state});}};
  return {port,calls,remembered,state};
}
test('a native hand that holds with a placed instrument changes tool without release or withdrawal and remembers what it left',async()=>{
  const t=nativeFake({instrument:'brain_retractor',inserted:true,active:false,grip:false,held:true}),stages=[];
  const result=await changeTool(t.port,'left','tumor_forceps',s=>stages.push(s),id=>id);
  assert.deepEqual(result,{ok:true,message:null});
  assert.deepEqual(t.calls,['exchange:tumor_forceps'],'no deactivate, no withdraw, no release');
  assert.deepEqual(stages,['exchanging']);
  assert.equal(t.remembered.left.instrument,'brain_retractor');
  assert.deepEqual(t.remembered.left.pose.position,[10,2,60],'where it holds, for taking it back');
});
test('choosing the instrument a hand left in the field takes it back where it holds',async()=>{
  const t=nativeFake({instrument:'tumor_forceps',inserted:true,active:false,grip:false,held:false,placed:true});
  t.remembered.left={instrument:'brain_retractor',pose:{position:[10,2,60],quaternion:[0,0,0,1]}};
  t.port.send=(send=>async goal=>{const r=await send(goal);if(goal.kind==='withdraw')t.state.inserted=false;return r;})(t.port.send);
  const result=await changeTool(t.port,'left','brain_retractor',()=>{},id=>id);
  assert.deepEqual(result,{ok:true,message:null});
  assert.deepEqual(t.calls,['withdraw','exchange:brain_retractor','place'],'the forceps are withdrawn first, then the retractor is exchanged in and placed where it holds');
  assert.equal(t.remembered.left,undefined,'taken back: nothing left in the field');
});
test('a jaw grip is still released first on the native world, and the Python engine never takes the placed route',async()=>{
  const g=nativeFake({instrument:'tumor_forceps',inserted:true,active:false,grip:true,held:true});
  assert.match((await changeTool(g.port,'left','cusa',()=>{})).message,/Release the held tissue first/);
  assert.deepEqual(g.calls,[]);
  const py=nativeFake({instrument:'brain_retractor',inserted:true,active:false,grip:false,held:true});
  py.port.keepsPlaced=false;
  assert.match((await changeTool(py.port,'left','cusa',()=>{})).message,/Release the held tissue first/);
});
test('a native force-capped stop is told as something in the way',()=>{
  const text=refusalSentence('right','move','CONTACT_FORCE_LIMIT',{inserted:true,holding:true});
  assert.match(text,/stopped against something in its way; the left instrument may be what it met/);
});

test('a later native pose can lose a grasp after a successful close',()=>{
  const notes=new HandNotes();
  notes.take('left',goalNote({goal:'grasp',status:'done',outcomeClass:'accepted'}),100);
  assert.equal(notes.reconcileGrasp('left',{grip:true,held:false},125),false);
  assert.equal(notes.reconcileGrasp('left',{grip:false,held:false},150),true);
  assert.match(notes.get('left',150).text,/Grip lost/);
  assert.equal(notes.get('left',100+HandNotes.fadeMs),null);
  notes.take('left',goalNote({goal:'release',status:'done',outcomeClass:'accepted'}),7000);
  assert.equal(notes.reconcileGrasp('left',{grip:false,held:false},7025),false);
});

test('an apply the engine has no answer for is said in a user\'s words: withdrawn, or not possible here',()=>{
  const effect={slot:'right',operation:'apply',status:'accepted'};
  assert.equal(effectNote({...effect,noEffectReason:'TOOL_NOT_INSERTED'},{effect:'irrigate'}).text,'Nothing happened: the instrument is withdrawn. Bring it to the working point first (F).');
  assert.equal(effectNote({...effect,noEffectReason:'NOT_YET_NATIVE'},{effect:'probe'}).text,'Nothing happened: this tool cannot do that here.');
  assert.equal(goalNote({goal:'hold',status:'refused',outcomeClass:'refused-other',reason:'NOT_YET_NATIVE'}).text.includes('native'),false);
});

test('a press says what it took by region, largest first, and marks the tumour label and the vessels as the estimates they are', () => {
  const layer = (name, kind, provenance = 'estimated') => ({name, kind, provenance});
  const named = regionWords([layer('Cerebral cortex', 'grayMatter'), layer('Cerebral white matter', 'whiteMatter'), layer('Tumour rim', 'tumor'), layer('Vein', 'vein'), layer('Artery', 'artery', 'source-provided')]);
  assert.deepEqual(['Cerebral cortex', 'Cerebral white matter', 'Tumour rim', 'Vein', 'Artery', 'Unlisted'].map(named), ['cortex', 'white matter', 'estimated tumour rim', 'estimated vein', 'artery', 'unlisted']);
  const row = byLabel => ({inputSeq: 7, slot: 'right', revision: 1, status: 'accepted', operation: 'apply', removedByLabel: byLabel, removedCells: 1,
    removedSubSamples: Object.values(byLabel).reduce((a, b) => a + b, 0), materialChanged: true});
  const notes = new HandNotes(), say = (effect, now) => { notes.takeEffect('right', effect, effectNote(effect, {effect: 'remove'}, true), now, 1 / 64, named); return notes.get('right', now).text; };
  notes.press('right', true, 0);
  assert.equal(say(row({'Cerebral cortex': 13}), 10), 'Removed about 0.2 mm³: 0.2 cortex.');
  assert.equal(say(row({'Tumour rim': 179}), 20), 'Removed about 3.0 mm³: 2.8 estimated tumour rim, 0.2 cortex.', 'the press adds up, and the largest is first');
  notes.press('right', false, 30);
  notes.press('right', true, 5000);
  assert.equal(say(row({'Cerebral cortex': 3}), 5010), 'Removed under 0.1 mm³ of tissue.', 'too little to divide, and the last press is not carried over');
  // The unassisted display names no region: a press says its volume alone.
  const plain = new HandNotes(), taken = row({'Tumour rim': 179, 'Cerebral cortex': 13});
  plain.press('right', true, 0);
  plain.takeEffect('right', taken, effectNote(taken, {effect: 'remove'}, true), 10, 1 / 64, null);
  assert.equal(plain.get('right', 10).text, 'Removed about 3.0 mm³ of tissue.');
  // A blade says how far it has cut: no planned length to compare it with.
  const blade = new HandNotes(), stroke = {...row({'Scalp': 64}), movedMm: 4.2};
  blade.press('right', true, 0);
  for (const now of [10, 20, 30]) blade.takeEffect('right', stroke, effectNote(stroke, {effect: 'incise'}, true), now, 1 / 64, null, true);
  assert.equal(blade.get('right', 30).text, 'Cut along 13 mm.');
});

test('the card says what a whole press did: a stroke whose earlier ticks cut never ends as "Nothing happened"', () => {
  // the rows of one Space press as the engine reports them: in the air, cutting, then past the tissue it took
  const cusa = {effect: 'remove'};
  const row = more => ({inputSeq: 7, slot: 'right', revision: 1, status: 'accepted', operation: 'apply', ...more});
  const air = row({noRemovalReason: 'NO_TISSUE_IN_CUTTING_REGION', noEffectReason: 'NO_TISSUE_IN_CUTTING_REGION'});
  const cut = row({removedSubSamples: 920, removedCells: 8, materialChanged: true});
  const notes = new HandNotes(), say = (effect, now) => { notes.takeEffect('right', effect, effectNote(effect, cusa, true), now, 1 / 64); return notes.get('right', now).text; };
  notes.press('right', true, 0);
  assert.equal(say(air, 10), 'Nothing removed yet: no tissue in the cutting region.');
  assert.equal(say(cut, 20), 'Removed about 14 mm³ of tissue.');
  assert.equal(say(cut, 30), 'Removed about 29 mm³ of tissue.', 'the press adds up');
  assert.equal(say(air, 40), 'Removed about 29 mm³ of tissue. The cutter is now past it.');
  assert.equal(say(row({noRemovalReason: 'BELOW_CUTTING_LOAD', noEffectReason: 'BELOW_CUTTING_LOAD'}), 50),
    'Removed about 29 mm³ of tissue. Then the tool did not press hard enough to cut this tissue.');
  assert.equal(say(row({contactStop: 'CONTACT_FORCE_LIMIT'}), 60), 'Removed about 29 mm³ of tissue. Then stopped at contact.');
  notes.press('right', false, 70);
  notes.take('right', goalNote({goal: 'move', status: 'partial', outcomeClass: 'contact-stop'}), 80);   // the goal's end, after the release
  assert.equal(notes.get('right', 80).text, 'Removed about 29 mm³ of tissue. Then stopped at contact.');
  assert.match(say(air, 90), /^Removed about 29 mm³ of tissue\./, 'the last ticks of the press still count');

  // the next press starts from nothing, and one that removed nothing at all says so once it has ended
  notes.press('right', true, 5000);
  assert.equal(say(air, 5010), 'Nothing removed yet: no tissue in the cutting region.');
  notes.press('right', false, 5020);
  assert.equal(notes.get('right', 5020).text, 'Nothing happened: no tissue in the cutting region.');
  // a steer long after the press does not carry it
  assert.equal(say(row({operation: 'move', contactStop: 'CONTACT_FORCE_LIMIT'}), 8000), 'Stopped at contact.');
});

test('a press of a tool is open from the first applied input to the release, and the card is said again at both ends',()=>{
  const notes=new HandNotes();
  assert.equal(notes.applying('right'),false);
  assert.equal(notes.press('right',false,0),false,'a move alone opens none');
  assert.equal(notes.press('right',true,10),true);assert.equal(notes.applying('right'),true);
  assert.equal(notes.press('right',true,20),false,'the next input of the same press changes nothing');
  assert.equal(notes.applying('left'),false);
  assert.equal(notes.press('right',false,30),true);assert.equal(notes.applying('right'),false);
  assert.equal(notes.press('right',true,40),true);notes.clear();assert.equal(notes.applying('right'),false,'a Reset ends it');
});

test('the card says what a whole suction press drew, not one tick of it',()=>{
  const notes=new HandNotes();
  const row=more=>({inputSeq:9,slot:'right',revision:1,status:'accepted',operation:'apply',...more});
  const say=(effect,now)=>{notes.takeEffect('right',effect,effectNote(effect,{effect:'suction'}),now);return notes.get('right',now).text;};
  notes.press('right',true,0);
  assert.equal(say(row({aspiratedMm3:10.63,liquidChanged:true}),10),'Aspirated 10.63 mm³.');
  assert.equal(say(row({aspiratedMm3:2.13,liquidChanged:true}),20),'Aspirated 12.76 mm³.');
  assert.equal(say(row({liquidChanged:true}),25),'Aspirated 12.76 mm³.','a tick that drew nothing leaves the total');
  assert.equal(say(row({noEffectReason:'NO_LIQUID_AT_MOUTH'}),30),'Aspirated 12.76 mm³. Then no liquid at the suction mouth.');
  notes.press('right',false,40);
  notes.take('right',goalNote({goal:'move',status:'partial',outcomeClass:'contact-stop'}),50);
  assert.equal(notes.get('right',50).text,'Aspirated 12.76 mm³. Then stopped at contact.');
  notes.press('right',true,5000);
  assert.equal(say(row({aspiratedMm3:1,liquidChanged:true}),5010),'Aspirated 1.00 mm³.','the next press starts from nothing');
});

test('releasing and letting go of a loaded retractor are said truthfully',()=>{
  const released='Hold released. The blade still stands against the tissue: draw it back to let the tissue settle.';
  assert.equal(goalNote({goal:'release',status:'done',outcomeClass:'accepted'},false,'retract').text,released);
  // The engine's report of the same hold ending replaces that note on the card: it says the same two facts, not only "released".
  assert.equal(holdEndText('RELEASED',true),released);
  assert.equal(holdEndText('RELEASED',false),'Hold ended · released.','another tool, or one no longer in this hand');
  assert.equal(holdEndText('PICKED_UP',true),'Hold ended · picked up.');
  assert.equal(goalNote({goal:'release',status:'done',outcomeClass:'accepted'},false,'grasp').text,'Released.');
  assert.equal(goalNote({goal:'release',status:'refused',outcomeClass:'refused-other',reason:'ON_ITS_ARM'}).text,
    'Refused: the retractor holding the tissue stays on its arm; choose it again in this hand, bring it there, then release.');
  assert.equal(goalNote({goal:'letGo',status:'refused',outcomeClass:'refused-other',reason:'HOLDS_TISSUE_ASIDE'}).text,'Refused: this tool is holding tissue aside; draw it back first.');
});

test('a stalled rotary tool reports the part that met bone and never recommends more load',()=>{
  const row={operation:'apply',status:'accepted',noRemovalReason:'BELOW_CUTTING_LOAD'};
  for(const [code,part] of [['ROUTER_FOOT_ON_BONE','guard foot'],['ROUTER_POST_ON_BONE','guard post'],
    ['ROUTER_FLUTE_ON_BONE','flute'],['BURR_ON_BONE','burr']]){
    const effect={...row,noRemovalReason:code,contactStop:'CONTACT_FORCE_LIMIT'};
    const note=effectNote(effect,{effect:'kerf'});
    assert.match(note.text,new RegExp(part+'.*bone'));
    assert.equal(note.stop,true);
    const notes=new HandNotes();
    notes.press('right',true,0);
    const cut={operation:'apply',status:'accepted',removedSubSamples:64};
    notes.takeEffect('right',cut,effectNote(cut),20,1/64);
    notes.takeEffect('right',effect,note,50,1/64);
    assert.match(notes.get('right',50).text,new RegExp('Removed .*'+part+'.*bone'));
  }
  for(const [code,part] of [['FOOT','guard foot'],['POST','guard post'],['FLUTE','flute'],['HEAD','burr']]){
    const note=effectNote({...row,noRemovalReason:code+'_ON_STIFF'},{effect:'kerf'});
    assert.equal(note.text,'Stopped with the '+part+' against stiff tissue.');
    assert.equal(note.stop,true);
  }
  for(const tool of [{effect:'kerf'},{effect:'burr'},{effect:'remove',id:'cranial_drill'}])
    assert.equal(effectNote(row,tool).nothing,'no new chip at the cutting edge');
  assert.match(effectNote(row,{effect:'incise'}).text,/press hard enough/);
  assert.match(effectNote({...row,status:'refused',noEffectReason:'SIMULATION_BEHIND'},{effect:'kerf'}).text,/Simulation behind/);
});

test('the punch uses Apply alone and reports overload separately from a bite',()=>{
  const tool={id:'bone_punch',name:'Kerrison punch',effect:'punch',category:'Bone'};
  const keys=handKeys(tool,false);
  assert.deepEqual(keys.closing,{jawOpeningMm:0});
  assert.equal(keys.take,null);
  assert.equal(toolGroups([tool])[0].tools[0].action,'bites between the jaws');
  const outcome={operation:'apply',status:'accepted'};
  assert.equal(effectNote({...outcome,noRemovalReason:'PUNCH_CLOSED'},tool),null);
  assert.equal(effectNote({...outcome,noRemovalReason:'PUNCH_TOO_THICK'},tool).nothing,'bite too thick');
  assert.equal(effectNote({...outcome,noRemovalReason:'PUNCH_OVER_CAPACITY'},tool).nothing,'bite exceeds jaw force');
  assert.match(effectNote({...outcome,removedSubSamples:1},tool).text,/Took a bite/);
});

test('a light cut and a slowing feed are reported together, without inferring an exit', async()=>{
  const {decodeEpisodeInputEffects}=await import('../src/surgical-episode.ts');
  const notes=new HandNotes();
  notes.press('right',true,0);
  const cut={operation:'apply',inputSeq:5,status:'accepted',slot:'right',removedSubSamples:12,thrustN:.484,feedMmPerSecond:.211};
  const decode=e=>decodeEpisodeInputEffects({revision:15,effects:[e]})[0];
  const say=(effect,t)=>{
    const e=decode(effect);
    notes.takeEffect('right',e,effectNote(e,{effect:'burr'}),t,1/64);
    return notes.get('right',t).text;
  };
  assert.match(say(cut,10),/Last feed · 0.48 N thrust · 0.21 mm\/s/);
  const idle={operation:'apply',inputSeq:6,status:'accepted',slot:'right',noRemovalReason:'BELOW_CUTTING_LOAD'};
  assert.match(say(idle,35),/Last feed · 0.48 N thrust · 0.21 mm\/s/);
  assert.doesNotMatch(say(idle,60),/breakthrough|through|dura|safe/i);
  assert.match(say({...cut,feedMmPerSecond:4},85),/4.00 mm\/s/);
  notes.press('right',false,100);
  notes.press('right',true,200);
  assert.doesNotMatch(say(idle,225),/thrust|feed/);
  assert.throws(()=>decode({...cut,feedMmPerSecond:-1}),/input effect value/);
  assert.throws(()=>decode({...cut,thrustN:NaN}),/input effect value/);
});

test('moving through the bed updates feed even on a tick with no new chip',()=>{
  const notes=new HandNotes(),tool={effect:'burr'},moving={operation:'apply',status:'accepted'};
  notes.press('right',true,0);
  const say=(e,t)=>{
    notes.takeEffect('right',e,effectNote(e,tool),t,1/64);
    return notes.get('right',t).text;
  };
  say({...moving,removedSubSamples:416,thrustN:7.44,feedMmPerSecond:3.18},25);
  const bed={...moving,thrustN:.12,feedMmPerSecond:6,noRemovalReason:'BELOW_CUTTING_LOAD'};
  const result=say(bed,100);
  assert.match(result,/Last feed · 0.12 N thrust · 6.00 mm\/s/);
  assert.match(result,/6.5 mm³/);
  notes.press('right',false,120);
  notes.press('right',true,180);
  assert.match(say(bed,210),/Last feed · 0.12 N thrust · 6.00 mm\/s/);
  notes.press('right',false,230);
  assert.match(notes.get('right',240).text,/0.12 N thrust/);
});

test('a specific guard stop survives empty ticks of that press only until the cutter removes material again',()=>{
  for(const [slot,part,reason,change] of [
    ['left','guard post against bone','ROUTER_POST_ON_BONE','roll'],
    ['right','guard foot against stiff tissue','FOOT_ON_STIFF','opening'],
  ]){
    const notes=new HandNotes(), tool={id:'craniotome',effect:'kerf'};
    const say=(t,fields)=>{
      const e={slot,status:'accepted',operation:'apply',...fields};
      notes.takeEffect(slot,e,effectNote(e,tool),t,1/64,null);
      return notes.get(slot,t).text;
    };
    const chip={removedSubSamples:64,thrustN:1.2,feedMmPerSecond:3};
    const idle={noRemovalReason:'BELOW_CUTTING_LOAD'};
    notes.press(slot,true,0);
    say(20,chip);
    assert.match(say(2375,{noRemovalReason:reason}),new RegExp(part+'.*'+change));
    for(const at of [2400,4875]){
      const text=say(at,idle);
      assert.match(text,new RegExp('Removed .*Last feed .*'+part+'.*'+change));
      assert.doesNotMatch(text,/harder|more load|through|closed cut/);
    }
    assert.match(say(4900,{noRemovalReason:'ROUTER_FLUTE_ON_BONE'}),/flute against bone/);
    assert.doesNotMatch(say(4925,idle),/guard/);
    assert.doesNotMatch(say(4950,chip),/guard|flute/);
    assert.doesNotMatch(say(4975,idle),/guard|flute/);
    notes.press(slot,false,5000);notes.press(slot,true,5100);
    say(5125,{noRemovalReason:reason});
    assert.match(say(5150,idle),new RegExp(part+'.*'+change));
    assert.match(say(5175,{status:'refused',noEffectReason:'SIMULATION_BEHIND'}),/Simulation behind/);
    say(5200,{noRemovalReason:'NO_TISSUE_IN_CUTTING_REGION'});
    assert.doesNotMatch(say(5225,idle),/guard|flute/);
    say(5250,{noRemovalReason:reason});
    notes.press(slot,false,5275);notes.press(slot,true,5300);
    assert.doesNotMatch(say(5325,idle),/guard|flute/);
  }
});
