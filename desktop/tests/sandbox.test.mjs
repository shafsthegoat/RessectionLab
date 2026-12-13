// The Sandbox mode of Rehearse (src/sandbox.ts): which worlds open, what an exchange waits for, the status line, the
// retained baseline and, above all, the order of every transition: a hand input always ends before the engine is asked
// to pause, reset or end, so no instrument stays energised and no steering goal outlives its state.
import assert from 'node:assert/strict';
import test from 'node:test';
import {exchangeBlock,matchesResetBaseline,SandboxLifecycle,sandboxBaselineOf,sandboxHotkey,sandboxStatus,sandboxWorld} from '../src/sandbox.ts';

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

test('an exchange names what blocks it instead of failing silently',()=>{
  assert.equal(exchangeBlock({inserted:false,active:false},{grip:false,held:false}),null);
  assert.match(exchangeBlock({inserted:true,active:false},{grip:false,held:false}),/withdraw it/);
  assert.match(exchangeBlock({inserted:true,active:true},{grip:false,held:true}),/deactivate it, release the held tissue, withdraw it/);
  assert.match(exchangeBlock({inserted:false,active:false},{grip:true,held:false}),/release the held tissue/);
  assert.match(exchangeBlock(undefined,undefined),/unavailable/);
});

test('hotkeys belong to the Sandbox only when no field owns the key',()=>{
  const key=(code,extra={})=>({code,ctrlKey:false,metaKey:false,altKey:false,repeat:false,target:{tagName:'DIV'},...extra});
  assert.equal(sandboxHotkey(key('KeyM')),'mode');
  assert.equal(sandboxHotkey(key('KeyK')),'pause');
  assert.equal(sandboxHotkey(key('KeyM',{metaKey:true})),null);
  assert.equal(sandboxHotkey(key('KeyK',{repeat:true})),null);
  assert.equal(sandboxHotkey(key('KeyK',{target:{tagName:'SELECT'}})),null);
  assert.equal(sandboxHotkey(key('KeyK',{target:{tagName:'input'}})),null);
  for(const steering of ['Space','KeyW','KeyS','KeyQ','KeyE','KeyP','KeyG','Escape','ArrowUp'])assert.equal(sandboxHotkey(key(steering)),null,steering);
});

test('the status line follows the engine state and is honest about time',()=>{
  const status=(episode,over={})=>sandboxStatus({episode,intent:'run',pausing:false,resetting:false,ending:false,...over});
  assert.deepEqual(status(null),{run:'starting',text:'Starting…',clock:null});
  assert.equal(status({paused:false,behind:false,simulatedS:12.34}).text,'Running · real time');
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
