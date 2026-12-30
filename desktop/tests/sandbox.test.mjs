// The Sandbox mode of Rehearse (src/sandbox.ts): which worlds open, the status line, the
// retained baseline and, above all, the order of every transition: a hand input always ends before the engine is asked
// to pause, reset or end, so no instrument stays energised and no steering goal outlives its state.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {PREPARED_FIELD_OPENING,isSandboxStart,plainReason,preparedFieldNotice,startEditsOf,plannedOpeningSite,sandboxEntryWorld,sandboxStartInfo,sandboxWorldOptions,workingPoint,keepEngineFault,matchesResetBaseline,retryAfterEngineExit,sandboxEngineStopped,SandboxLifecycle,sandboxBaselineOf,sandboxHotkey,sandboxStatus,sandboxWorld,withinMs} from '../src/sandbox.ts';

const world=patch=>sandboxWorld({hasCase:true,viewingPrepared:false,studyBound:false,opening:false,notCached:false,savedPackage:false,...patch});

test('a prepared start opens; every other case says what is missing and offers Plan only for a study',()=>{
  assert.equal(world({viewingPrepared:true}).kind,'ready');
  assert.equal(world({hasCase:false}).reason,'no-case');
  assert.equal(world({studyBound:true,notCached:true}).offersPlan,true);
  assert.match(world({studyBound:true,notCached:true}).message,/Prepare it for rehearsal in Plan/);
  assert.equal(world({studyBound:true}).kind,'opening');
  assert.equal(world({opening:true}).kind,'opening');
  const saved=world({savedPackage:true});
  assert.equal(saved.reason,'saved-package');assert.equal(saved.offersPlan,false);
  assert.match(saved.message,/prepared starts only/);
  assert.equal(world({}).reason,'no-prepared-start');
});

test('hotkeys belong to the Sandbox only when no field owns the key',()=>{
  const key=(code,extra={})=>({code,ctrlKey:false,metaKey:false,altKey:false,repeat:false,target:{tagName:'DIV'},...extra});
  assert.equal(sandboxHotkey(key('KeyM')),'mode');
  assert.equal(sandboxHotkey(key('KeyK')),'pause');
  assert.equal(sandboxHotkey(key('KeyI')),'inspect');
  assert.equal(sandboxHotkey(key('KeyL')),'letGo');
  assert.equal(sandboxHotkey(key('KeyL',{repeat:true})),null);
  assert.equal(sandboxHotkey(key('KeyL',{target:{tagName:'input'}})),null);
  assert.equal(sandboxHotkey(key('KeyI',{target:{tagName:'INPUT'}})),null);
  assert.equal(sandboxHotkey(key('KeyM',{metaKey:true})),null);
  assert.equal(sandboxHotkey(key('KeyK',{repeat:true})),null);
  assert.equal(sandboxHotkey(key('KeyK',{target:{tagName:'SELECT'}})),null);
  assert.equal(sandboxHotkey(key('KeyK',{target:{tagName:'input'}})),null);
  for(const steering of ['Space','KeyW','KeyS','KeyQ','KeyE','KeyP','KeyG','Escape','ArrowUp'])assert.equal(sandboxHotkey(key(steering)),null,steering);
  // On the field a held Tab is consumed without switching again; Shift+Tab and Tab on a button stay keyboard navigation.
  const field={tagName:'DIV',getAttribute:name=>name==='role'?'application':null};
  assert.equal(sandboxHotkey(key('Tab',{target:field})),'hand');
  assert.equal(sandboxHotkey(key('Tab',{target:field,repeat:true})),'stay');
  assert.equal(sandboxHotkey(key('Tab',{target:field,shiftKey:true})),null);
  assert.equal(sandboxHotkey(key('Tab',{target:{tagName:'BUTTON',getAttribute:()=>null},repeat:true})),null);
});

test('the status line follows the engine state and is honest about time',()=>{
  const status=(episode,over={})=>sandboxStatus({episode,intent:'run',pausing:false,resetting:false,ending:false,...over});
  assert.deepEqual(status(null),{run:'starting',text:'Starting…',clock:null});
  assert.equal(status({paused:false,behind:false,simulatedS:12.34}).text,'Running · real time');
  assert.equal(status({behind:false},{started:{}}).text,'Running · real time · Python engine');
  assert.equal(status({paused:true,behind:false},{started:{engine:'native'}}).text,'Paused · C++ engine');
  assert.equal(status({paused:false,behind:false,simulatedS:12.34}).clock,'12.3 s simulated');
  assert.equal(status({paused:false,behind:true,simulatedS:1}).text,'Running · slower than real time');
  assert.equal(status({paused:true,behind:false,simulatedS:3}).run,'paused');
  assert.equal(status({paused:false,behind:false,simulatedS:3},{pausing:true}).run,'pausing');
  assert.equal(status({paused:false,behind:false,simulatedS:3},{pausing:true}).text,'Pausing…');
  assert.equal(status(null,{intent:'paused'}).text,'Paused','a stopped episode reads simply Paused');
  assert.equal(status(null,{intent:'paused',clockS:41.26}).clock,'41.3 s simulated','and keeps the session clock');
  assert.equal(status({paused:true,behind:false,simulatedS:2},{clockS:41.26}).clock,'41.3 s simulated','the session clock wins over the episode clock');
  assert.equal(status(null,{resetting:true}).text,'Resetting…');
  assert.equal(status({paused:false,behind:false,simulatedS:3},{resetting:true}).clock,null);
  assert.equal(status({paused:false,behind:false,simulatedS:null}).clock,null);
});

const prepared=(episodeId,over={})=>({caseHash:'case',branchId:episodeId,position:7,readOnly:false,
  practiceEpisode:{episodeId,parent:{checkpointSeal:'seal',branchId:'main',position:7,stateId:'start'}},
  savedStateResume:{replayVerified:false,episodeId,position:7,stateId:'start',sourceBranchId:'main'},
  practiceMetrics:{originalTargetVolumeMm3:12,nonTargetBrainRemovedMm3:0},view:{stateId:'start'},...over});

test('a reset reply must be the retained start under a new episode id',()=>{
  const baseline=sandboxBaselineOf(prepared('episode-1'));
  assert.deepEqual(baseline,{caseHash:'case',stateId:'start',position:7,checkpointSeal:'seal',originalTargetVolumeMm3:12});
  assert.equal(sandboxBaselineOf({...prepared('e'),savedStateResume:undefined}),null);
  assert.equal(sandboxBaselineOf(prepared('e',{savedStateResume:{replayVerified:true}})),null);
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2')),true);
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-1')),false,'the same episode id is not a reset');
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2',{view:{stateId:'later'}})),false,'a different state id');
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2',{position:9})),false);
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2',{caseHash:'other'})),false);
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2',{practiceMetrics:{originalTargetVolumeMm3:99}})),false,'another target');
  assert.equal(matchesResetBaseline(baseline,'episode-1',{...prepared('episode-2'),practiceEpisode:{...prepared('episode-2').practiceEpisode,parent:{checkpointSeal:'x'}}}),false);
  assert.equal(matchesResetBaseline(baseline,'episode-1',prepared('episode-2',{readOnly:true})),false);
});

// A port that records the order of what the lifecycle asks of the hook and the engine.
function port({running=true,resetOk=true}={}){
  const calls=[];
  const out={calls,
    endHands:reason=>calls.push('endHands:'+reason),
    pauseEngine:()=>{calls.push('pause');return running;},
    resumeEngine:()=>{calls.push('resume');return running;},
    discardAndStop:async reason=>{calls.push('stop:'+reason);},
    resetToBaseline:async()=>{calls.push('reset');return resetOk;},
    startIdle:()=>{calls.push('startIdle');return true;}};
  return out;
}

test('pause, leaving the tab and navigate end the hands before anything else',()=>{
  for(const [name,act,expected] of [
    ['pause',l=>l.pause(),['endHands:Paused.','pause']],
    ['leave the tab',l=>l.leave(),['endHands:Left the Sandbox.','pause']],
    ['navigate',l=>l.navigate(),['endHands:Navigate mode.']],
    ['exchange',l=>l.exchange('left'),['endHands:Exchange left.']]]){
    const p=port(),lifecycle=new SandboxLifecycle(p);
    act(lifecycle);
    assert.deepEqual(p.calls,expected,name);
  }
});

test('resume asks the engine, and starts a fresh idle episode when none is running',()=>{
  let p=port(),lifecycle=new SandboxLifecycle(p);
  assert.equal(lifecycle.resume(),true);assert.deepEqual(p.calls,['resume']);
  p=port({running:false});lifecycle=new SandboxLifecycle(p);
  assert.equal(lifecycle.resume(),true);assert.deepEqual(p.calls,['resume','startIdle']);
});

test('reset ends the hands, stops the episode without inspecting it, restores the baseline, then runs idle again',async()=>{
  const p=port(),lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.reset(),true);
  assert.deepEqual(p.calls,['endHands:Reset.','stop:Reset.','reset','startIdle']);
  // repeatedly, and while paused or with a goal active (the hands end first in every case)
  assert.equal(await lifecycle.reset(),true);
  assert.equal(await lifecycle.reset(),true);
  assert.equal(p.calls.filter(c=>c==='reset').length,3);
  assert.deepEqual(p.calls.filter(c=>c.startsWith('endHands')),['endHands:Reset.','endHands:Reset.','endHands:Reset.']);
});

test('a failed reset does not start an episode on a state it did not restore, and the lifecycle stays usable',async()=>{
  const p=port({resetOk:false}),lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.reset(),false);
  assert.ok(!p.calls.includes('startIdle'));
  assert.equal(lifecycle.working,false);
  assert.equal(await lifecycle.reset(),false);
});

test('transitions never overlap',async()=>{
  const p=port();let release;
  p.discardAndStop=()=>new Promise(resolve=>{release=resolve;});
  const lifecycle=new SandboxLifecycle(p);
  const first=lifecycle.reset();
  assert.equal(lifecycle.working,true);
  assert.equal(await lifecycle.reset(),false);
  assert.equal(await lifecycle.end(),false);
  release();
  assert.equal(await first,true);
  assert.equal(lifecycle.working,false);
});

test('ending the session returns the baseline and starts nothing',async()=>{
  const p=port(),lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.end(),true);
  assert.deepEqual(p.calls,['endHands:Sandbox ended.','stop:Sandbox ended.','reset']);
});

import {sandboxAutoStart} from '../src/sandbox.ts';
const start=(over={})=>sandboxAutoStart({visible:true,intent:'run',running:false,resetting:false,ending:false,baselineRetained:true,lastEnd:null,restarts:[],now:100000,...over});

test('the idle episode starts by itself once the prepared state is resumed and visible, with no goal',()=>{
  assert.equal(start().start,true);
  assert.equal(start({running:true}).start,false,'one episode at a time');
  assert.equal(start({visible:false}).start,false,'a hidden Sandbox does not run');
  assert.equal(start({intent:'paused'}).start,false,'the user paused');
  assert.equal(start({resetting:true}).start,false);
  assert.equal(start({ending:true}).start,false);
  assert.equal(start({baselineRetained:false}).start,false,'no prepared start was resumed yet');
});

test('an episode that ends on its own (wall budget) restarts on the same state; a failed one or a loop does not',()=>{
  assert.equal(start({lastEnd:{at:5000,clean:true}}).start,true);
  assert.equal(start({lastEnd:{at:5000,clean:false}}).start,false,'a failed episode is shown, not retried');
  const recent=[95000,96000,97000,98000];
  assert.equal(start({lastEnd:{at:5000,clean:true},restarts:recent}).start,false,'four restarts in ten seconds');
  assert.equal(start({lastEnd:{at:5000,clean:true},restarts:[50000,51000,52000,53000]}).start,true,'old restarts expire');
  assert.deepEqual(start({lastEnd:{at:5000,clean:true},restarts:[50000,99000]}).restarts,[99000]);
});

// --- milestone A: a stable lifecycle -----------------------------------------------------------------------------------
test('D1: a failed open, a stopped episode and a wait that never ends are stated, not shown as "Starting…"',async()=>{
  assert.equal(world({studyBound:true,openFailed:true}).kind,'failed','the open failed: no more "Opening…"');
  assert.equal(world({studyBound:true,openFailed:true,opening:true}).kind,'opening','a retry in flight is opening again');
  const status=sandboxStatus({episode:null,intent:'run',pausing:false,resetting:false,ending:false,fault:true});
  assert.deepEqual([status.run,status.text],['failed','Stopped']);
  assert.equal(start({fault:true}).start,false,'a fault is not restarted behind the message');
  await assert.rejects(withinMs(new Promise(()=>{}),20,'The reset state did not appear in time.'),/did not appear in time/);
  assert.equal(await withinMs(Promise.resolve(7),1000,'late'),7);
  const panel=readFileSync(new URL('../src/SandboxControls.tsx',import.meta.url),'utf8');
  assert.match(panel,/role="alert" aria-label="Sandbox problem"/);
  assert.match(panel,/>Retry<\/button>/);assert.match(panel,/>Leave Sandbox<\/button>/);
});

test('D2: one owner holds the transition for the session; a second request is refused or coalesced, never concurrent',async()=>{
  const p=port();let release;
  p.discardAndStop=()=>new Promise(resolve=>{release=resolve;});
  const lifecycle=new SandboxLifecycle(p);
  const first=lifecycle.reset();
  lifecycle.bind(port());   // a render rebinds the closures; it must not drop the transition
  assert.equal(lifecycle.working,true);
  p.calls.length=0;
  assert.equal(lifecycle.resume(),false);assert.equal(lifecycle.exchange('left'),false);assert.equal(lifecycle.bring('left'),false);assert.equal(lifecycle.navigate(),false);
  assert.equal(await lifecycle.end(),false);assert.equal(await lifecycle.reset(),false);
  assert.equal(lifecycle.pause(),true,'a pause or leaving the tab meanwhile is coalesced');
  assert.deepEqual(p.calls,[],'nothing reached the engine');
  release();
  assert.equal(await first,true);
  assert.ok(!p.calls.includes('startIdle'),'the reset finishes paused: no idle episode behind the user\'s pause');
  const hook=readFileSync(new URL('../src/use-surgical.ts',import.meta.url),'utf8');
  assert.doesNotMatch(hook,/lifecycle\.current=new SandboxLifecycle/,'not recreated in the render');
  assert.match(hook,/lifecycle\.current\?\?=new SandboxLifecycle\(/);
});

test('D3: ending needs the episode stopped and the prepared start restored, and says why when it cannot',async()=>{
  let p=port({resetOk:false}),lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.end(),false);
  assert.equal(lifecycle.failure.step,'restore');
  p=port();p.discardAndStop=async()=>false;lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.end(),false);
  assert.equal(lifecycle.failure.step,'stop');assert.ok(!p.calls.includes('reset'),'nothing is restored under a running episode');
  assert.equal(lifecycle.working,false,'Retry can run again');
  p=port();lifecycle=new SandboxLifecycle(p);
  assert.equal(await lifecycle.end(),true);assert.equal(lifecycle.failure,null);
  const app=readFileSync(new URL('../src/App.tsx',import.meta.url),'utf8');
  const end=app.slice(app.indexOf('async function endSandboxForRehearse'),app.indexOf('async function leaveSandboxDiscarding'));
  assert.ok(end.indexOf('if (why)')>0&&end.indexOf('if (why)')<end.indexOf('setSandbox(false)'),'Rehearse only after a successful end');
  assert.match(app,/Leave anyway \(discard the Sandbox session\)/);
  assert.match(app,/await api!\.sandboxReopen!\(/,'the case is loaded again');
});

test('D4: a reset that fails anywhere ends in a stated failure, with nothing left running and Retry possible',async()=>{
  for(const [name,patch,step] of [['refused',{resetToBaseline:async()=>{throw new Error('PRACTICE_BASELINE_MISSING');}},'restore'],
    ['display never installs',{resetToBaseline:async()=>{throw new Error('The reset state could not be displayed.');}},'restore'],
    ['old episode would not stop',{discardAndStop:async()=>false},'stop'],
    ['idle episode will not start',{startIdle:()=>false},'start']]){
    const p={...port(),...patch},lifecycle=new SandboxLifecycle(p);
    assert.equal(await lifecycle.reset(),false,name);
    assert.equal(lifecycle.failure.step,step,name);
    assert.equal(lifecycle.working,false,name+': not stuck');
  }
  const lifecycle=new SandboxLifecycle({...port(),resetToBaseline:async()=>{throw new Error('The reset returned no state.');}});
  await lifecycle.reset();
  assert.match(lifecycle.failure.message,/returned no state/,'the engine\'s words reach the panel');
  const hook=readFileSync(new URL('../src/use-surgical.ts',import.meta.url),'utf8');
  assert.match(hook,/leaveEpisode\('Display failed\.'\);installing\.current\?\.settle\(false\)/,'a display that fails settles the waiting reset');
  assert.match(hook,/setFault\(null\);installing\.current\?\.settle\(false\);installing\.current=null;lifecycle\.current=null;/,'a new source drops the session\'s transition');
});

test('D5: a pause, reset or end moves the epoch, so a bring or tool change begun before it sends nothing more',async()=>{
  const lifecycle=new SandboxLifecycle(port());
  const at=lifecycle.epoch;
  lifecycle.navigate();lifecycle.exchange('left');assert.equal(lifecycle.epoch,at,'ending hand inputs does not end a sequence');
  lifecycle.pause();assert.equal(lifecycle.epoch,at+1);
  await lifecycle.reset();assert.equal(lifecycle.epoch,at+2);
  await lifecycle.end();assert.equal(lifecycle.epoch,at+3);
  const hook=readFileSync(new URL('../src/use-surgical.ts',import.meta.url),'utf8');
  assert.match(hook,/if\(stale\(\)\|\|episode\.current!==owner\|\|owner\.run\.paused\)\{resolve\(\{ok:false,status:'cancelled',reason:null\}\);return;\}/);
  assert.match(hook,/if\(!fromLifecycle&&lifecycle\.current\?\.working\)return null;/,'no episode starts under a reset or end');
});

test('an engine exit is its own fault with its own words; no later failure replaces it',()=>{
  assert.equal(sandboxEngineStopped,'The research engine stopped. Retry restarts it and reopens the prepared field; what you did in this Sandbox session is lost.');
  const engine={kind:'engine',message:sandboxEngineStopped},later={kind:'start',message:'The episode ended and its last state could not be shown.'};
  assert.equal(keepEngineFault(engine,later),engine);
  assert.equal(keepEngineFault(null,later),later);
  assert.equal(keepEngineFault(engine,null),null,'Retry clears it');
  assert.equal(keepEngineFault(later,engine),engine);
});

test('Retry after an engine exit restarts the engine first, then reopens the prepared field; a restart that fails stops there',async()=>{
  const steps=[];
  assert.equal(await retryAfterEngineExit({restart:async()=>{steps.push('restart');},reopen:async()=>{steps.push('reopen');}}),null);
  assert.deepEqual(steps,['restart','reopen']);
  const failed=[];
  const message=await retryAfterEngineExit({restart:async()=>{throw new Error('The local research engine keeps stopping (3 restarts within 60 seconds); restart RessectionLab to retry.');},reopen:async()=>{failed.push('reopen');}});
  assert.match(message,/could not be restarted\. .*keeps stopping.*restart RessectionLab/);
  assert.deepEqual(failed,[]);
  const hook=readFileSync(new URL('../src/use-surgical.ts',import.meta.url),'utf8'),app=readFileSync(new URL('../src/App.tsx',import.meta.url),'utf8');
  assert.match(hook,/\.event==='engineStopped'&&current\.current\.sandbox!==false\)setFault\(\{kind:'engine',message:sandboxEngineStopped\}\)/,'the exit is shown at once');
  assert.match(app,/retryAfterEngineExit\(\{restart: \(\) => api!\.ping\(\), reopen: reopenForSandbox\}\)/);
});

const intactMetadata={integrated_rehearsal:{stage:'intact_opening_planned',label:'Intact head · opening planned, not performed · 0 opening actions',openingActions:0,
  openingPlan:{performed:false,boneRadiusMm:24,duralMarginMm:7,pilotCenterRasMm:[-17,-6,102.5]}}};

test('both starts are Sandbox starts; an intact head names what is planned and not done, never opened',()=>{
  assert.equal(isSandboxStart(intactMetadata),true);
  assert.equal(isSandboxStart({integrated_rehearsal:{stage:'prepared_exposure_assumed'}}),true);
  assert.equal(isSandboxStart({integrated_rehearsal:{stage:'conditional_post_scalp_exposure'}}),false);
  const info=sandboxStartInfo(intactMetadata);
  assert.equal(info.kind,'intact');assert.equal(info.label,'Intact head · opening planned, not performed · 0 opening actions');
  assert.match(info.planLine,/^Planned, not done: scalp incision, burr hole, bone flap and dural opening \(bone flap Ø 48 mm, dural margin 7 mm\)\. .*UNKNOWN/);
  assert.doesNotMatch(info.label+' '+info.planLine,/\bopened\b/);
  assert.equal(sandboxStartInfo({integrated_rehearsal:{stage:'prepared_exposure_assumed'}}).planLine,null);
  assert.equal(sandboxStartInfo({}),null);
});

test('a prepared field declared on an intact start never reads as an intact head or as surgery',()=>{
  const edits=startEditsOf({startEdits:{revision:1,solids:3,digest:'sha256:1'}});
  assert.equal(startEditsOf({}),null);assert.equal(startEditsOf(undefined),null);
  for(const plan of [true,false]){
    const info=sandboxStartInfo(intactMetadata,plan,edits);
    assert.equal(info.kind,'prepared');assert.equal(info.declared,true);
    assert.match(info.label,/^Prepared exposure/);assert.match(info.planLine,/Straight box edges, no scalp flap\. Not an operated opening\./);
    assert.doesNotMatch(info.label+' '+info.planLine,/intact|planned/i);
  }
  assert.equal(sandboxStartInfo(intactMetadata,true,null).kind,'intact');
  assert.equal(preparedFieldNotice(edits,true),PREPARED_FIELD_OPENING);
  assert.match(preparedFieldNotice(edits,false),/only in the Sandbox/);
  assert.equal(preparedFieldNotice(null,true),undefined);
});

test('the World switch is offered only with a sibling, intact first, and entering opens the intact world',()=>{
  assert.deepEqual(sandboxWorldOptions('prepared',[]),[]);
  assert.deepEqual(sandboxWorldOptions(null,['intact']),[]);
  assert.deepEqual(sandboxWorldOptions('prepared',['intact']).map(o=>[o.id,o.label,o.current]),[['intact','Intact head',false],['prepared','Prepared exposure (assumed)',true]]);
  assert.equal(sandboxEntryWorld('prepared',['intact']),'intact');
  assert.equal(sandboxEntryWorld('intact',['prepared']),null);
  assert.equal(sandboxEntryWorld('prepared',[]),null);
});

test('an opening tool that stopped on an intact head says which layer is in the way',()=>{
  assert.equal(plainReason('OPERATIVE_INTRACRANIAL_ACCESS_CLOSED'),'the scalp incision is not complete here');
  assert.equal(plainReason('Incise scalp around the calvarial contour: unexpected partial: OPERATIVE_INTRACRANIAL_ACCESS_CLOSED'),'the scalp incision is not complete here');
  assert.equal(plainReason('OPERATIVE_SKULL_COVERED'),'the skull is still covered by scalp');
  assert.equal(plainReason('OPERATIVE_BODY_STILL_ATTACHED'),'this flap is still attached');
  assert.equal(plainReason('SOME_NEW_CODE'),'some new code');
});

test('F on an intact head with no pointer or tip goes to the planned opening on the scalp, before the parked hand',()=>{
  const surface=(from,axis)=>[from[0]+axis[0]*28,from[1]+axis[1]*28,from[2]+axis[2]*28];
  const site=plannedOpeningSite({pilotCenterRasMm:[0,0,100]},[0,0,1],surface);
  assert.deepEqual(site,[0,0,102]);
  assert.equal(plannedOpeningSite({pilotCenterRasMm:[0,0,100]},null,surface),null);
  assert.equal(plannedOpeningSite({},[0,0,1],surface),null);
  const parked={position:[50,0,150],quaternion:[0,0,0,1]};
  assert.deepEqual(workingPoint({planned:site,site:parked}),{point:[0,0,102],source:'planned-opening'});
  assert.equal(workingPoint({planned:site,pointer:[1,2,3],site:parked}).source,'pointer');
  assert.equal(workingPoint({planned:null,site:parked}).source,'prepared-site');
});

test('sibling Sandbox worlds are found through their receipts beside the open start, the same patient and plan only',async()=>{
  const {mkdtempSync,mkdirSync,writeFileSync}=await import('node:fs');const {tmpdir}=await import('node:os');const {join}=await import('node:path');
  const {createRequire}=await import('node:module');const {findWorlds}=createRequire(import.meta.url)('../electron/sandbox-worlds.cjs');
  const root=mkdtempSync(join(tmpdir(),'worlds-'));
  const make=(name,receipt,files)=>{mkdirSync(join(root,name));writeFileSync(join(root,name,'prepared-start.json'),JSON.stringify({schema:'resectionlab.prepared-start.v1',configurationDigest:'sha256:c',...receipt}));for(const f of files)writeFileSync(join(root,name,f),'x');};
  make('ptnt1-corridor',{},['cusa-standoff.ressectionlab','editable-start.ressectionlab']);
  make('ptnt1-intact',{kind:'intact',stage:'intact_opening_planned'},['intact-start.ressectionlab','editable-start.ressectionlab']);
  make('ptnt2-intact',{kind:'intact'},['intact-start.ressectionlab']);
  make('ptnt1-other-plan',{kind:'intact',configurationDigest:'sha256:d'},['intact-start.ressectionlab']);
  const found=await findWorlds(join(root,'ptnt1-corridor','cusa-standoff.ressectionlab'));
  assert.equal(found.current,'prepared');assert.deepEqual(found.siblings.map(s=>[s.world,s.path.slice(root.length+1)]),[['intact',join('ptnt1-intact','intact-start.ressectionlab')]]);
  assert.equal((await findWorlds(join(root,'ptnt1-intact','intact-start.ressectionlab'))).siblings[0].path.endsWith(join('ptnt1-corridor','cusa-standoff.ressectionlab')),true);
  assert.equal(await findWorlds(join(root,'nowhere','x.ressectionlab')).catch(()=>null),null);
  // Several builds of one patient side by side: the intact head of the same case comes last, which is the one the caller keeps.
  make('ptnt1-prepared-field',{caseHash:'sha256:a',startFile:'prepared-field.ressectionlab'},['prepared-field.ressectionlab']);
  make('ptnt1-a-intact',{caseHash:'sha256:a',kind:'intact'},['intact-start.ressectionlab']);
  const of=(await findWorlds(join(root,'ptnt1-prepared-field','prepared-field.ressectionlab'))).siblings.filter(s=>s.world==='intact');
  assert.equal(of.length,2);assert.equal(of.at(-1).path,join(root,'ptnt1-a-intact','intact-start.ressectionlab'));assert.deepEqual(Object.keys(of[0]),['world','path']);
});

test('the hand card says what the tissue pushes back whenever the tool touches something (POSE revision 2, O1)',async()=>{
  const {tissueText,newtons}=await import('../src/sandbox.ts');
  assert.equal(tissueText(undefined,true),null);            // revision 1 stream: no field, nothing said
  assert.equal(tissueText(0,false),null);                   // touching nothing
  assert.equal(tissueText(.013,true),'tissue 0.01 N');
  assert.equal(tissueText(.0057,true),'tissue 0.006 N');
  assert.equal(tissueText(0,true),'tissue 0.000 N');        // touching, nothing pushing back yet
  assert.equal(tissueText(4.2,false),'tissue 4.2 N');
  assert.equal(newtons(.1),'0.10 N');assert.equal(newtons(4),'4.0 N');
});

test('a placed instrument says what the engine has: its load, or no load and what it rests on (POSE revision 3, O1)',async()=>{
  const {placedHoldText,PLACED_LOAD_THRESHOLD_N}=await import('../src/sandbox.ts');
  // The x2 case: a brain retractor placed by G on a vein (stiff, no tissue loaded): placed reaction 2.3 mN.
  assert.equal(placedHoldText('Brain retractor',.0023,false,'Vein'),'Brain retractor placed, resting on Vein · 0.002 N on tissue');
  assert.equal(placedHoldText('Brain retractor',0,true),'Brain retractor left in the field · no load on tissue');
  assert.equal(placedHoldText('Brain retractor',.0004,false),'Brain retractor placed · <0.001 N on tissue','a load that is there is never none');
  // Loaded: holding, with the load as the tissue relaxes.
  assert.equal(placedHoldText('Brain retractor',.8,false),'Holding tissue · 0.80 N · moving or withdrawing this hand takes it back, another tool leaves it');
  assert.equal(placedHoldText('Brain retractor',PLACED_LOAD_THRESHOLD_N,false),'Holding tissue · 0.005 N · moving or withdrawing this hand takes it back, another tool leaves it','from 5 mN the user is told before moving it');
  assert.equal(placedHoldText('Brain retractor',.35,true),'Brain retractor stays in the field holding tissue · 0.35 N');
  // An older stream (no field): the earlier words.
  assert.equal(placedHoldText('Brain retractor',undefined,true),'Brain retractor stays in the field holding tissue');
  assert.equal(placedHoldText('Brain retractor',undefined,false),'Holding tissue');
});

test('the hand card says what stops the tool and what the tissue pushes back, split (POSE revision 3, O1)',async()=>{
  const {handForceText,stoppedOnWords,workingSpaceText}=await import('../src/sandbox.ts');
  const at=(what,part,kind='stiff')=>({what,part,kind,depthMm:.4});
  assert.equal(stoppedOnWords([at('Cerebral cortex','tip','soft'),at('Vein','tip')]),'Vein at the tip','what does not give way comes first');
  assert.equal(stoppedOnWords([at('Vein')]),'Vein');assert.equal(stoppedOnWords([]),null);assert.equal(stoppedOnWords(undefined),null);
  assert.equal(stoppedOnWords([at('Vein','tip'),at('Tumour rim','tip','soft'),at('Skull cortical bone','shaft')]),'Vein at the tip and Skull cortical bone against the shaft');
  assert.equal(stoppedOnWords([at('Vessel (angiography)','shaft')]),'Vessel (angiography) against the shaft');
  // The working space at a resting tip: both readings and what limits the most directions.
  const space=(volumeMm3,...limits)=>({defined:true,volumeMm3,directions:limits.map((names,i)=>({azimuthDeg:i*45,leanDeg:30,limit:names.map(what=>({what,part:'shaft'}))}))});
  assert.equal(workingSpaceText(space(727.7,['Vein'],['Vein','Skull cortical bone'],[]),space(183.6,['Cerebral cortex'])),
    'Working space at the tip 728 mm³, 184 mm³ without leaning on tissue · limited most by Vein');
  assert.equal(workingSpaceText(space(400,[],[]),{defined:false,blockedBy:[{what:'Cerebral cortex',part:'shaft'}]}),'Working space at the tip 400 mm³, none without leaning on tissue · nothing stiff limits a lean of up to 30°');
  // A tool clear of everything about its tip has nothing to name, and the line says so (leans are tried to 80 degrees).
  const open={defined:true,volumeMm3:11400,directions:[0,90,180,270].map(azimuthDeg=>({azimuthDeg,leanDeg:80,limit:[]}))};
  assert.equal(workingSpaceText(open,open),'Working space at the tip 11400 mm³, 11400 mm³ without leaning on tissue · nothing limits a lean of up to 80°');
  assert.equal(workingSpaceText({defined:false,blockedBy:[{what:'Vein',part:'tip'}]},{defined:false,blockedBy:[]}),'No working space at the tip: Vein at the tip');
  assert.equal(workingSpaceText(undefined,undefined),null);
  // A vessel the case declares an estimate is said to be one, wherever a card names it; bone is an estimate too and keeps its name.
  const {estimatedWords}=await import('../src/sandbox.ts');
  const layer=(name,kind,provenance='estimated')=>({name,kind,provenance}),refusal='Cannot cut here. a vessel blocks the cutter before it can reach tissue it can fragment. Point nearby and press F.';
  const case_=[layer('Vein','vein'),layer('Artery','artery'),layer('Vessel (angiography)','artery'),layer('Skull cortical bone','skull')],said=estimatedWords(case_);
  assert.equal(said(stoppedOnWords([at('Vein','tip'),at('Skull cortical bone','shaft')])),'estimated vein at the tip and Skull cortical bone against the shaft');
  assert.equal(said(stoppedOnWords([at('Vessel (angiography)','shaft'),at('Artery','tip')])),'estimated artery at the tip and estimated vessel (angiography) against the shaft');
  assert.equal(said(workingSpaceText(space(727.7,['Vein']),space(183.6,['Cerebral cortex']))),'Working space at the tip 728 mm³, 184 mm³ without leaning on tissue · limited most by estimated vein');
  assert.equal(said('in the way: Vein (3 of 12 ways)'),'in the way: estimated vein (3 of 12 ways)');
  assert.equal(said(refusal),'Cannot cut here. an estimated vessel blocks the cutter before it can reach tissue it can fragment. Point nearby and press F.');
  // A supplied vessel is not called an estimate, and the refusal that names no vessel then says nothing about which it met.
  const mixed=estimatedWords([...case_,layer('Sinus','sinus','source-provided')]);
  assert.equal(mixed('Vein against the shaft, Sinus at the tip'),'estimated vein against the shaft, Sinus at the tip');
  assert.equal(mixed(refusal),refusal);assert.equal(estimatedWords(undefined)(refusal),refusal);assert.equal(said(null),null);
  const {cardDepthText}=await import('../src/sandbox.ts');
  const touching={words:'Touching',atLimit:true};
  assert.equal(cardDepthText(touching,'stopped on Vein at the tip · 10.0 N',true),'Touching · stopped on Vein at the tip · 10.0 N');
  assert.equal(cardDepthText(touching,'tissue 0.07 N',false),'Touching · held at the contact limit · tissue 0.07 N');
  assert.equal(cardDepthText({words:null,atLimit:false},null,false),null);
  const unmeasured=why=>({defined:false,notMeasured:why});
  assert.equal(workingSpaceText(unmeasured('budget'),unmeasured('budget')),'Working space not measured: it took too long here.');
  assert.equal(workingSpaceText(unmeasured('input'),unmeasured('input')),'Working space not measured: a tool was used.');
  assert.equal(workingSpaceText(space(400,[],[]),unmeasured('budget')),'Working space at the tip 400 mm³, not measured without leaning on tissue · nothing stiff limits a lean of up to 30°');
  // A stiff stop: what it is stopped on and the force the stop balances; the soft reaction after it when worth saying.
  assert.equal(handForceText({contact:true,softReactionN:.0004,stopForceN:2.5},'Vein'),'stopped on Vein · 2.5 N · tissue <0.001 N');
  assert.equal(handForceText({contact:true,softReactionN:0,stopForceN:2.5},'Vein'),'stopped on Vein · 2.5 N');
  assert.equal(handForceText({contact:true,softReactionN:.013,stopForceN:2.5},'Vein'),'stopped on Vein · 2.5 N · tissue 0.01 N');
  assert.equal(handForceText({contact:true,softReactionN:0,stopForceN:.8},null),'stopped on something stiff · 0.80 N');
  // Soft contact alone: the tissue's reaction.
  assert.equal(handForceText({contact:true,softReactionN:.013,stopForceN:0},null),'tissue 0.01 N');
  assert.equal(handForceText({contact:false,softReactionN:0,stopForceN:0},null),null);
  assert.equal(handForceText({contact:true,softReactionN:.0002,stopForceN:0},null),'tissue <0.001 N','a grazing touch that loads still says so');
  // With no stop force nothing is stopped: at the contact limit the card says what the hand is against, else the tissue's reaction.
  assert.equal(handForceText({contact:true,contactLimited:true,softReactionN:.0002,stopForceN:0},'Vein against the shaft'),'in contact with Vein against the shaft · tissue <0.001 N');
  assert.equal(handForceText({contact:true,contactLimited:true,softReactionN:.0007,stopForceN:.0002},null),'tissue <0.001 N');
  // A revision 2 stream: its one reaction.
  assert.equal(handForceText({contact:true,reactionN:.013},null),'tissue 0.01 N');
});

test('the tag beside the tip names what stops the tool as the card does, not only that a limit was reached',async()=>{
  const {depthTag,depthWords,depthCue,handForceText}=await import('../src/sandbox.ts');
  const cue=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:null}),tag=(forces,on)=>depthTag(cue,depthWords(cue,forces,!!on).text,forces,on);
  const vein={contact:true,contactLimited:true,softReactionN:.013,stopForceN:.85};
  assert.equal(tag(vein,'Vein at the tip').text,'Stopped on Vein at the tip · 0.85 N');
  assert.equal(handForceText(vein,'Vein at the tip'),'stopped on Vein at the tip · 0.85 N · tissue 0.01 N','the same words as the card');
  assert.equal(tag({...vein,stopForceN:0},'Dura (assumed) against the shaft').text,'Held at the contact limit · in contact with Dura (assumed) against the shaft','a lean held by its turning is no stop');
  assert.equal(tag(vein,null).text,'Stopped on something stiff · 0.85 N');
  assert.equal(depthTag(depthCue({inserted:true,contact:false,aboveMm:9}),'9.0 mm above the surface',vein,'Vein against the shaft').state,'touching');
  assert.equal(tag({contact:true,softReactionN:.004,stopForceN:0},null).text,'Touching','a soft touch is no stop: the depth words stay');
  assert.equal(tag(undefined,'Vein').text,cue.text,'a stream without the split keeps the depth words');
});

test('a stop is said only when it carries force of its own: the tissue load is never worded as a stop',async()=>{
  const {handForceText,depthTag,depthWords,depthCue}=await import('../src/sandbox.ts');
  // The CUSA grazing something stiff (film of December 26): the hand's whole force is reported as the stop's, and it is the tissue's load.
  const inside=depthCue({inserted:true,contact:true,aboveMm:-1.8,trustInside:true});
  for(const [softReactionN,stopForceN,said] of [[.01,.01,'tissue 0.01 N'],[.0076,.0099,'tissue 0.008 N'],[.016,.0205,'tissue 0.02 N']]){
    const h={contact:true,softReactionN,stopForceN};
    assert.equal(handForceText(h,null),said);
    assert.equal(handForceText(h,'Vein at the tip'),said,'a kept name does not make it a stop');
    assert.equal(depthTag(inside,inside.text,h,'Vein at the tip').text,'1.8 mm past the drawn surface on axis');
    assert.equal(depthWords(inside,h,false).text,'1.8 mm past the drawn surface on axis','nothing stops the hand, so the depth is still said');
  }
  assert.equal(handForceText({contact:true,softReactionN:.02,stopForceN:2.1},'Vein at the tip'),'stopped on Vein at the tip · 2.1 N · tissue 0.02 N');
  assert.equal(depthTag(inside,inside.text,{contact:true,softReactionN:.02,stopForceN:2.1},null).text,'Stopped on something stiff · 2.1 N');
});

test('at the contact limit the words say the hand is held, with no distance to the surface ahead beside them',async()=>{
  const {depthCue,depthWords,depthTag,cardDepthText}=await import('../src/sandbox.ts');
  const cue=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:6.8}),none={contact:true,contactLimited:true,softReactionN:0,stopForceN:0};
  assert.equal(depthTag(cue,depthWords(cue,none,false).text,none,null).text,'Touching · held at the contact limit');
  assert.equal(cardDepthText(cue,'tissue 0.01 N',false),'Touching · held at the contact limit · tissue 0.01 N');
  assert.equal(cue.words,'Touching at the side · surface 6.8 mm ahead on axis only','without the limit, as before');
  assert.equal(depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:-1,trustInside:true}).text,'1.0 mm past the drawn surface on axis · held at the contact limit');
});

test('the depth words defer to the engine forces: nothing is inside tissue on a stiff stop, and a soft touch is not a limit',async()=>{
  const {depthWords,depthCue}=await import('../src/sandbox.ts');
  const cue=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:-7.4,trustInside:true});
  const said=(...args)=>{const {text,limited}=depthWords(...args);return {text,limited};};
  assert.deepEqual(said(cue,{stopForceN:10,softReactionN:.02},true),{text:'Touching · held at the contact limit',limited:true});
  const touch=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:null});
  assert.deepEqual(said(touch,{stopForceN:0,softReactionN:.004},false),{text:'Touching',limited:false});
  assert.deepEqual(said(touch,{stopForceN:0,softReactionN:.004},true),{text:touch.text,limited:true},'a turn held by something stiff is a limit');
  assert.deepEqual(said(touch,{stopForceN:0,softReactionN:0},false),{text:touch.text,limited:true},'nothing soft pushes back: the flag stands');
  assert.equal(depthWords(cue,{stopForceN:0,softReactionN:.02},false).text,'7.4 mm past the drawn surface on axis');
  assert.equal(depthWords(touch,undefined,false).text,touch.text,'without forces the flag stands');
});

test('overload flags can coexist with removal and do not identify a hand',async()=>{
  const {overloadCells,overloadNotice,handCardModel}=await import('../src/sandbox.ts');
  assert.equal(overloadCells(undefined),0);
  assert.equal(overloadCells({rows:Uint32Array.of(256,0, 16,0, 272,1),width:2}),2,'cause 256 alone or with others');
  assert.match(overloadNotice,/pressure or strain.*Tool and site unknown/i);
  assert.doesNotMatch(overloadNotice,/nothing removed/);
  const card=handCardModel({slot:'left',tool:'t',inserted:true,active:false,holding:null,progress:null,stopped:'s',depth:null,injury:overloadNotice,effect:null,selected:false});
  assert.deepEqual(card.lines.map(l=>l.kind),['stopped','injury'],'shown on the unselected hand too');
});

test('the card and the tag say what each tool touches from the tick: tip and shaft, anatomy and instrument, stop or touch, and the force or that it is unknown',async()=>{
  const {touchOf,touchText,feltBy,besideTouch,touchDepthText,touchTag,wordedKey,touchingLine}=await import('../src/sandbox-touch.ts');
  const {handForceText,depthWords,depthCue}=await import('../src/sandbox.ts');
  const layer=(kind,provenance='estimated')=>({kind,provenance}),case_=[layer('skull'),layer('diploe'),layer('dura','assumed'),layer('scalp'),layer('galea'),layer('vein'),layer('artery')];
  const nothing={stiffForceN:0,stopTip:null,stopShaft:null,instrumentTip:null,instrumentShaft:null};
  const tick=patch=>({contact:true,softReactionN:0,stopForceN:0,...nothing,...patch});
  const said=(patch,layers=case_,resting=false)=>{const h=tick(patch),touch=touchOf(h,layers);return touch&&touchText(h,touch,resting);};
  // A stream without the fields: the late query words the card, as before. With them and nothing named: nothing stiff is said, whatever the query kept.
  assert.equal(touchOf({softReactionN:.1,stopForceN:.3},case_),undefined);
  assert.deepEqual(feltBy({softReactionN:0,stopForceN:2},{on:'Vein at the tip',stiff:true},case_),{said:undefined,on:'Vein at the tip',stiff:true,stopped:true});
  assert.equal(touchOf(tick({}),case_),null);
  assert.deepEqual(feltBy(tick({softReactionN:.013,stopForceN:.02}),{on:'Vein at the tip',stiff:true},case_),{said:null,on:null,stiff:false,stopped:false},'an old name is not kept');
  assert.equal(handForceText(tick({softReactionN:.013,stopForceN:.02}),null,null),'tissue 0.01 N','a soft load, not a stop');
  // A stop carries the stiff things' own force; a touch with no load is still named; a force that is there, however small, is written, and an
  // unresolved one is unknown: neither is zero.
  assert.equal(said({stopTip:'bone',stiffForceN:.83,stopForceN:.85,softReactionN:.02}),'stopped on estimated bone at the tip · 0.83 N');
  assert.equal(said({stopShaft:'vein'}),'touching estimated vein against the shaft · no load');
  assert.equal(said({stopShaft:'vein',stiffForceN:.004}),'touching estimated vein against the shaft · 0.004 N · estimated vein loaded · tolerance UNKNOWN');
  assert.equal(said({stopShaft:'bone',stiffForceN:.0002}),'touching estimated bone against the shaft · <0.001 N');
  assert.equal(said({stopShaft:'vein',stiffForceN:null}),'touching estimated vein against the shaft · force unknown · estimated vein tolerance UNKNOWN');
  assert.equal(said({stopTip:'bone',stiffForceN:null,stopForceN:1.2}),'stopped on estimated bone at the tip · force unknown','the hand pushes past the tissue');
  assert.equal(said({stopTip:'bone',stiffForceN:null,stopForceN:1.2},case_,true),'touching estimated bone at the tip · force unknown','a placed instrument is not a stopped hand');
  const blade=patch=>feltBy(tick({stopShaft:'vein',stiffForceN:null,stopForceN:1,instrument:'brain_retractor',...patch}),null,case_).said;
  assert.equal(blade({held:true}),'touching estimated vein against the shaft · force unknown · estimated vein tolerance UNKNOWN','a blade holding where it was placed');
  assert.equal(blade({held:false}),'stopped on estimated vein against the shaft · force unknown · estimated vein may be loaded · tolerance UNKNOWN','the same blade pushed by the hand');
  assert.notEqual(wordedKey({left:tick({held:true,instrument:'brain_retractor',stopShaft:'vein'})}),wordedKey({left:tick({stopShaft:'vein'})}));
  // Anatomy and the other instrument are named apart, and one force for two things is theirs together.
  assert.equal(said({stopTip:'dura',instrumentShaft:'otherInstrument',stiffForceN:.4}),'stopped on assumed dura at the tip, the other instrument against the shaft · 0.40 N together');
  assert.equal(said({stopShaft:'vein',instrumentShaft:'placedInstrument',stiffForceN:null}),'touching estimated vein and the holding instrument against the shaft · force unknown · estimated vein tolerance UNKNOWN');
  assert.equal(said({stopTip:'scalp',stopShaft:'scalp'}),'touching estimated scalp at the tip and against the shaft · no load');
  // A free piece has no place on the tool and no force of its own here; a contact limit is met against nothing; a code this page does not know is still met.
  assert.equal(said({stopTip:'looseBody'}),'touching a loose piece · force unknown','its push is not given');
  assert.equal(said({stopTip:'contactLimit'}),'held at the contact limit','no body is made up for it');
  assert.equal(said({stopShaft:undefined,stiffForceN:null}),'touching something this view cannot name against the shaft · force unknown');
  // Estimated and assumed are the layers' provenance, never the name: a supplied layer, a mixed kind and an unlisted one keep the plain word.
  assert.equal(said({stopTip:'bone'},[layer('skull','source-provided')]),'touching bone at the tip · no load');
  assert.equal(said({stopTip:'bone'},[layer('skull'),layer('diploe','source-provided')]),'touching bone (mixed sources) at the tip · no load');
  assert.equal(said({stopTip:'artery'},[]),'touching artery at the tip · no load');
  assert.equal(said({stopTip:'vessel'}),'touching estimated vessel at the tip · no load','vein or artery unknown');
  assert.equal(said({stopTip:'vessel'},[...case_,layer('sinus','source-provided')]),'touching vessel (mixed sources) at the tip · no load');
  assert.equal(said({stopTip:'tissue'}),'touching stiff tissue at the tip · no load');
  assert.equal(said({stopTip:'foldedDura'}),'touching assumed folded dura at the tip · no load');
  // Two findings the engine has open (commit c5b887c2): the card renders what it says. Both are expected to change with the native fix.
  // 1. A shaft held by its turn reports a small force where it should report UNKNOWN.
  assert.equal(said({stopShaft:'bone',stiffForceN:.012,stopForceN:.02}),'stopped on estimated bone against the shaft · 0.01 N');
  // 2. A tool stopped by a loose piece over bone names the bone.
  assert.equal(said({stopTip:'bone',stiffForceN:.6,stopForceN:.6}),'stopped on estimated bone at the tip · 0.60 N');
  // The card's lines and the tag. The names replace the depth words' "Touching"; the surface still ahead and the contact limit stay.
  assert.equal(besideTouch('Touching'),null);assert.equal(besideTouch('Touching at the side · surface 2.0 mm ahead on axis only'),'Surface 2.0 mm ahead on axis only');
  assert.equal(besideTouch('Surface 4.0 mm ahead on axis only'),'Surface 4.0 mm ahead on axis only');
  const vein=tick({stopShaft:'vein',stiffForceN:null,softReactionN:.02}),felt=feltBy(vein,null,case_),forces=handForceText(vein,null,felt.said);
  assert.equal(forces,'touching estimated vein against the shaft · force unknown · estimated vein tolerance UNKNOWN · tissue 0.02 N');
  const side=depthCue({inserted:true,contact:true,aboveMm:6});assert.equal(side.words,'Touching at the side · surface 6.0 mm ahead on axis only');
  assert.equal(touchDepthText(depthWords(side,vein,felt.stiff,felt.stopped),felt,forces),'Surface 6.0 mm ahead on axis only · '+forces);
  assert.equal(touchTag(side,depthWords(side,vein,felt.stiff,felt.stopped),felt,forces).text,'Surface 6.0 mm ahead on axis only · '+forces);
  assert.equal(touchingLine(forces),'Touching estimated vein against the shaft · force unknown · estimated vein tolerance UNKNOWN · tissue 0.02 N');assert.equal(touchingLine(null),null);
  const clear=depthCue({inserted:true,contact:false,aboveMm:9}),loose=tick({contact:false,stopShaft:'bone'}),of=feltBy(loose,null,case_);
  const tag=touchTag(clear,depthWords(clear,loose,of.stiff,of.stopped),of,handForceText(loose,null,of.said));
  assert.deepEqual([tag.state,tag.text],['touching','Surface 9.0 mm ahead on axis only · touching estimated bone against the shaft · no load']);
  // Contact ended: the next tick names nothing, and the tag is the depth words again.
  const gone=tick({contact:false}),after=feltBy(gone,{on:'bone against the shaft',stiff:true},case_);
  assert.equal(touchTag(clear,depthWords(clear,gone,after.stiff,after.stopped),after,handForceText(gone,after.on,after.said)).text,'Surface 9.0 mm ahead on axis only');
  const limit=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:null}),turned=tick({contactLimited:true,stopShaft:'bone',stiffForceN:null}),by=feltBy(turned,null,case_);
  assert.equal(touchDepthText(depthWords(limit,turned,by.stiff,by.stopped),by,handForceText(turned,null,by.said)),'touching estimated bone against the shaft · force unknown · held at the contact limit');
  // Redrawn at once for any change of the words: what is named, a force as written, and a force that is not quite zero.
  const key=patch=>wordedKey({left:tick(patch),right:tick({})});
  assert.equal(key({stopTip:'bone',stiffForceN:.801}),key({stopTip:'bone',stiffForceN:.804}),'the same words');
  for(const other of [{stiffForceN:.9},{stiffForceN:0},{stopShaft:'vein',stiffForceN:.8},{instrumentTip:'otherInstrument',stiffForceN:.8},{stiffForceN:null}])
    assert.notEqual(key({stopTip:'bone',stiffForceN:.8}),key({stopTip:'bone',...other}));
  assert.notEqual(key({stopTip:'bone',stiffForceN:.8}),key({}),'the name leaves with its contact');
  for(const [from,to] of [[0,.0001],[.0042,.0052]])assert.notEqual(key({stopTip:'bone',stiffForceN:from}),key({stopTip:'bone',stiffForceN:to}));
  assert.notEqual(key({softReactionN:0}),key({softReactionN:.0002}),'the onset of a soft load');
  assert.notEqual(key({softReactionN:1.5}),key({softReactionN:7.453125}));
  assert.notEqual(key({softReactionN:.0012}),key({softReactionN:.00069}),'"<0.001 N" is other words than "0.001 N"');
  assert.notEqual(key({stiffForceN:null,stopShaft:undefined}),key({stiffForceN:null,stopShaft:null}),'a body this view cannot name appears');
});

test('a vessel under load is said to be loaded with its tolerance UNKNOWN, on the card and on the tag; a touch without load stays a touch',async()=>{
  const {feltBy,touchingLine,touchTag}=await import('../src/sandbox-touch.ts');
  const {handForceText,depthWords,depthCue}=await import('../src/sandbox.ts');
  const layers=['vein','artery','skull'].map(kind=>({kind,provenance:'estimated'}));
  const tick=patch=>({contact:true,softReactionN:0,stopForceN:0,stiffForceN:0,stopTip:null,stopShaft:null,instrumentTip:null,instrumentShaft:null,...patch});
  const said=(patch,own=layers)=>feltBy(tick(patch),null,own).said;
  // Loaded with a published force, at either end, moving on or resting where it was placed.
  assert.equal(said({stopShaft:'vein',stiffForceN:2.1,stopForceN:2.2}),'stopped on estimated vein against the shaft · 2.1 N · estimated vein loaded · tolerance UNKNOWN');
  assert.equal(said({stopTip:'artery',stiffForceN:.02,stopForceN:.02}),'stopped on estimated artery at the tip · 0.02 N · estimated artery loaded · tolerance UNKNOWN');
  assert.equal(said({stopShaft:'vein',stiffForceN:.3,held:true,instrument:'brain_retractor'}),'touching estimated vein against the shaft · 0.30 N · estimated vein loaded · tolerance UNKNOWN');
  // A supplied vessel is not called an estimate, and its tolerance is no better known.
  assert.equal(said({stopTip:'vein',stiffForceN:1},[{kind:'vein',provenance:'source-provided'}]),'stopped on vein at the tip · 1.0 N · vein loaded · tolerance UNKNOWN');
  // One force for several things is not divided: the vessel may bear it.
  assert.equal(said({stopTip:'bone',stopShaft:'vein',stiffForceN:2.1}),
    'stopped on estimated bone at the tip, estimated vein against the shaft · 2.1 N together · estimated vein may be loaded · tolerance UNKNOWN');
  assert.equal(said({stopTip:'vein',stopShaft:'vein',stiffForceN:.5}),'stopped on estimated vein at the tip and against the shaft · 0.50 N · estimated vein loaded · tolerance UNKNOWN');
  assert.match(said({stopTip:'artery',stopShaft:'vein',stiffForceN:.5}),/ · estimated artery and estimated vein may be loaded · tolerance UNKNOWN$/);
  // No load is a touch; nothing else named is said to have a tolerance.
  assert.equal(said({stopShaft:'vein',stiffForceN:0}),'touching estimated vein against the shaft · no load');
  // Any load at all on a vessel is said with its warning, below the 5 mN that makes a stop.
  assert.equal(said({stopShaft:'vein',stiffForceN:.004}),'touching estimated vein against the shaft · 0.004 N · estimated vein loaded · tolerance UNKNOWN');
  assert.equal(said({stopTip:'artery',stiffForceN:.00005}),'touching estimated artery at the tip · <0.001 N · estimated artery loaded · tolerance UNKNOWN');
  assert.equal(said({stopTip:'bone',stopShaft:'vein',stiffForceN:.004}),
    'touching estimated bone at the tip, estimated vein against the shaft · 0.004 N together · estimated vein may be loaded · tolerance UNKNOWN');
  assert.equal(said({stopTip:'bone',stiffForceN:2.1}),'stopped on estimated bone at the tip · 2.1 N');
  // The card of the other hand and the tag say it in the same words.
  const h=tick({stopShaft:'vein',stiffForceN:2.1,stopForceN:2.2}),felt=feltBy(h,null,layers),forces=handForceText(h,null,felt.said),cue=depthCue({inserted:true,contact:true,aboveMm:null});
  assert.match(touchingLine(forces),/vein loaded · tolerance UNKNOWN$/);
  assert.match(touchTag(cue,depthWords(cue,h,felt.stiff,felt.stopped),felt,forces).text,/2\.1 N · estimated vein loaded · tolerance UNKNOWN$/);
});

test('a hand still drawn with the tool it gave up is said so until the new one is drawn',async()=>{
  const {stillDrawn}=await import('../src/sandbox-touch.ts');
  assert.equal(stillDrawn({instrument:'scalpel',visible:true},'tumor_forceps'),'scalpel');
  assert.equal(stillDrawn({instrument:'scalpel',visible:false,inView:true},'tumor_forceps'),'scalpel','the tip is off screen and the tool is not');
  assert.equal(stillDrawn({instrument:'scalpel',visible:false},'tumor_forceps'),null,'nothing of it is on screen');
  assert.equal(stillDrawn({instrument:'tumor_forceps',visible:true},'tumor_forceps'),null);
  assert.equal(stillDrawn(undefined,'tumor_forceps'),null);
});

test('the depth tag beside the tip stays whole inside the field, however near the edge the tip is',async()=>{
  const {depthChipPosition,depthChipBox,drawnTip}=await import('../src/sandbox.ts');
  const field={left:300,right:780,top:90,bottom:690};
  for(const tip of [[310,95],[775,685],[900,900],[0,0],[500,300]]){
    const {x,y,before}=depthChipPosition(field,tip),left=before?x-depthChipBox.width:x;
    assert.ok(left>=field.left&&left+depthChipBox.width<=field.right&&y>=field.top&&y+depthChipBox.height<=field.bottom,String(tip));
  }
  assert.deepEqual(depthChipPosition(field,[400,300]),{before:false,x:446,y:330},'down and to the right of the tip where there is room');
  assert.deepEqual(depthChipPosition(field,[760,300]),{before:true,x:736,y:330},'its right edge stays by a tip near the right of the field');
  // The tag follows its tool: none where the pane draws no tip.
  const drawn=(ndc,shown=true)=>({ndc,drawn:shown});
  assert.deepEqual(drawnTip(drawn([0,.5]),null,480,600),[240,150],'where the viewer drew the tip');
  assert.equal(drawnTip(drawn([1.2,0]),[100,100],480,600),null,'the tool has left the pane, whatever a newer pose projects to');
  assert.equal(drawnTip(drawn([0,0],false),[100,100],480,600),null,'not drawn');
  assert.deepEqual(drawnTip(undefined,[100,100],480,600),[100,100],'a world that publishes no drawn tips');
  assert.equal(drawnTip(undefined,[500,100],480,600),null);assert.equal(drawnTip(undefined,null,480,600),null);
});

test('a force is never written as none while it is there, nor rounded up to a threshold that is acted on',async()=>{
  const {newtons,handForceText}=await import('../src/sandbox.ts');
  const soft=softReactionN=>handForceText({softReactionN,stopForceN:softReactionN,contact:true},null,null);
  assert.equal(soft(.0004),'tissue <0.001 N','a soft touch and its bound');
  assert.equal(soft(.0012),'tissue 0.001 N');
  assert.equal(soft(0),null);
  assert.deepEqual([.0965,.09996,.004996,.1,.005,.83,2.1,.0042].map(newtons),['0.096 N','0.099 N','0.0049 N','0.10 N','0.005 N','0.83 N','2.1 N','0.004 N']);
});

test('a Bring or a last effect names what the tick names: no late or kept answer stands in for a tick that names nothing or a tool that has left',async()=>{
  const {namedNow,stopNote}=await import('../src/sandbox-touch.ts');
  const layers=['vein','skull'].map(kind=>({kind,provenance:'estimated'}));
  const tick=patch=>({stiffForceN:0,stopTip:null,stopShaft:null,instrumentTip:null,instrumentShaft:null,...patch});
  let asked=0;
  /** The engine's query, answering late with the mate that has since been withdrawn. */
  const ask=()=>{asked++;return new Promise(resolve=>setTimeout(resolve,5,'the other instrument against the shaft, Vein at the tip'));};
  assert.equal(await namedNow(tick({}),layers,ask),null,'the tick names nothing');
  assert.equal(await namedNow(tick({stopShaft:'vein'}),layers,ask),'estimated vein against the shaft','the withdrawn mate is not in it');
  assert.equal(asked,0,'a stream with the tick fields asks nothing');
  assert.equal(await namedNow({softReactionN:.1},layers,ask),'the other instrument against the shaft, Vein at the tip','an older stream is worded from the query');
  assert.equal(stopNote(tick({stopTip:'contactLimit'}),layers,null),'Stopped at contact.');
  assert.equal(stopNote(tick({stopTip:'bone'}),layers,'Stopped on Vein at the tip.'),'Stopped at contact · it was on estimated bone at the tip.');
  assert.equal(stopNote(tick({}),layers,'Stopped on the other instrument.'),'Stopped at contact.','a kept answer is not said');
  assert.equal(stopNote({softReactionN:0},layers,'Stopped on Vein at the tip.'),'Stopped on Vein at the tip.');
  assert.equal(stopNote(undefined,layers,null),'Stopped at contact.');
});

test('a hand held at its limit with nothing named says so on either card and the tag, once, whatever the tissue pushes',async()=>{
  const {feltBy,touchingLine,touchDepthText,touchTag}=await import('../src/sandbox-touch.ts');
  const {handForceText,depthWords,depthCue}=await import('../src/sandbox.ts');
  for(const softReactionN of [0,.2]){
    const h={contact:true,contactLimited:false,softReactionN,stopForceN:softReactionN,stiffForceN:0,stopTip:'contactLimit',stopShaft:null,instrumentTip:null,instrumentShaft:null};
    const felt=feltBy(h,null,[]),forces=handForceText(h,null,felt.said),cue=depthCue({inserted:true,contact:true,aboveMm:null,exact:true});
    const said=softReactionN?'held at the contact limit · tissue 0.20 N':'held at the contact limit';
    assert.equal(touchingLine(forces).toLowerCase(),said.toLowerCase(),'the other hand');
    assert.equal(felt.stopped,false);
    assert.equal(touchDepthText(depthWords(cue,h,felt.stiff,felt.stopped),felt,forces),said);
    assert.equal(touchTag(cue,depthWords(cue,h,felt.stiff,felt.stopped),felt,forces).text.toLowerCase(),said.toLowerCase());
    // With the pose's own flag too, it is still said once.
    const flagged={...h,contactLimited:true},both=depthCue({inserted:true,contact:true,contactLimited:true,aboveMm:null,exact:true});
    assert.equal(touchDepthText(depthWords(both,flagged,felt.stiff,felt.stopped),felt,forces).split('contact limit').length,2);
  }
});

test('the Unassisted intact start does not even read the authored plan',()=>{
  const ir={stage:'intact_opening_planned',get openingPlan(){throw Error('read hidden plan');}};
  assert.equal(sandboxStartInfo({integrated_rehearsal:ir},false).label,'Intact head');
});

test('the card keeps what stopped the tip last, how far back that was, and says no more than the hand met', async()=>{
  const {lastStop,lastStopText}=await import('../src/sandbox-touch.ts');
  const layers=[{kind:'bone',provenance:'estimated'}];
  const down=[1,0,0,0];   // the shaft along -z
  const at=(x,z,patch={})=>({instrument:'scalpel',inserted:true,position:[x,0,z],quaternion:down,contact:true,softReactionN:1,stiffForceN:0,stopTip:null,...patch});
  const onBone={stopTip:'bone',stiffForceN:5};
  let kept=lastStop(undefined,at(0,0));
  assert.equal(lastStopText(kept,layers),null,'nothing stiff was met');
  kept=lastStop(kept,at(3,0,onBone));
  assert.equal(lastStopText(kept,layers),null,'the tool stands on it: the depth line says so');
  kept=lastStop(kept,at(7,0));kept=lastStop(kept,at(13,0,{stopTip:'bone',stiffForceN:0}));
  assert.equal(lastStopText(kept,layers),'Last stopped by estimated bone 10 mm back','touching without load is no stop');
  kept=lastStop(kept,at(13,8));
  assert.equal(lastStopText(kept,layers),'Last stopped by estimated bone 10 mm back','drawn out along the shaft it has gone no further');
  for(let i=0;i<40;i++)kept=lastStop(kept,at(13,30,{contact:false,softReactionN:0}));
  assert.equal(lastStopText(kept,layers),'Last stopped by estimated bone 10 mm before it left the tissue');
  assert.equal(lastStopText(lastStop(kept,undefined),layers),lastStopText(kept,layers),'a frame without the hand forgets nothing');
  assert.equal(lastStop(kept,at(40,0)),undefined,'a new place is a new start');
  assert.equal(lastStop(kept,at(13,0,{instrument:'elevator'})),undefined);
  // A blade drawn along bone: the engine does not divide what the bone and the cut push, and the card calls it stopped all the same.
  const drawn={stopTip:'bone',stiffForceN:null,softReactionN:1,stopForceN:4};
  assert.equal(lastStopText(lastStop(lastStop(undefined,at(3,0,drawn)),at(9,0)),layers),'Last stopped by estimated bone 6 mm back');
  assert.equal(lastStop(undefined,at(3,0,{...drawn,stopForceN:1})),undefined,'all of the push is the tissue\'s');
  let end=lastStop(undefined,at(3,0,onBone));end=lastStop(end,at(3,20,{contact:false,softReactionN:0}));
  assert.equal(lastStopText(end,layers),'Stopped by estimated bone until it left the tissue');
});
