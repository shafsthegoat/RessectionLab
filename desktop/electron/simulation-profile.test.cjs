'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {launchProfile,applyLaunchProfile}=require('./simulation-profile.cjs');
const {handsSteering,resolveSteering}=require('./sandbox-hand-sources.cjs');

test('Sandbox and Hands choose a profile by name, without manufacturing override flags',()=>{
  for (const [args,name] of [[[],'research'],[['--sandbox'],'research'],[['--hands'],'rehearse'],
    [['--hands','--profile','research'],'research'],[['--sandbox','--profile=rehearse'],'rehearse']]) {
    const env={};
    applyLaunchProfile(env,args);
    assert.deepEqual(env,{RESECTIONLAB_SIMULATION_PROFILE:name});
    assert.equal(handsSteering(args,'',env),name==='rehearse'?2:1);
  }
});

test('unambiguous names only, separate from renderer CPU profiling',()=>{
  assert.equal(launchProfile(['--cpu-profile','--profile-gesture','cut-a'],{}).name,'research');
  for(const args of [['--profile'],['--profile='],['--profile','Research'],['--profile','--hands'],
      ['--profile=research','--profile','rehearse'],['--steering-1','--steering-2']])
    assert.throws(()=>launchProfile(args,{}));
  assert.throws(()=>launchProfile([],{RESECTIONLAB_NATIVE_STEERING:'3'}));
});

test('the retired Hands blade flag cannot inject an override into either profile',()=>{
  for(const name of ['research','rehearse']){
    const env={};
    applyLaunchProfile(env,['--hands','--profile',name,'--edge-balance-2']);
    assert.deepEqual(env,{RESECTIONLAB_SIMULATION_PROFILE:name});
  }
});

test('ordinary Sandbox accepts the same declared takes with named and implicit Research',()=>{
  for(const [args,env] of [[[],{}],[['--sandbox','--profile','research'],{}],[[],{RESECTIONLAB_SIMULATION_PROFILE:'research'}]]) {
    for(const [source,expected] of [[{},{}],[{speedMmPerSecond:5},{speedMmPerSecond:5}],
      [{steeringRevision:2},{steeringRevision:2,speedMmPerSecond:60}],
      [{steeringRevision:2,speedMmPerSecond:15},{steeringRevision:2,speedMmPerSecond:15}]]) {
      const row={...source};
      resolveSteering(row,args,'',env);
      assert.deepEqual(row,expected);
    }
  }
});

test('explicit overrides win and a profile never accelerates a slower take',()=>{
  const env={RESECTIONLAB_NATIVE_STEERING:'1',RESECTIONLAB_NATIVE_EDGE_BALANCE:'1',RESECTIONLAB_NATIVE_INPUT_ADMISSION:'5'};
  const args=['--hands','--profile=rehearse','--steering-2'];
  applyLaunchProfile(env,args);
  assert.equal(handsSteering(args,'',env),1);
  assert.equal(env.RESECTIONLAB_NATIVE_INPUT_ADMISSION,'5');
  assert.equal(env.RESECTIONLAB_NATIVE_EDGE_BALANCE,'1');
  for(const command of [['--hands','--profile=research'],['--hands','--steering-1'],['--sandbox','--steering-1']]) {
    const row={steeringRevision:2,speedMmPerSecond:60};
    assert.equal(resolveSteering(row,command,'',{}),true);
    assert.deepEqual(row,{speedMmPerSecond:15});
  }
  const old={speedMmPerSecond:5};
  assert.equal(resolveSteering(old,args,'',{}),false);
  assert.deepEqual(old,{speedMmPerSecond:5});
  const slow={steeringRevision:2,speedMmPerSecond:5};
  assert.equal(resolveSteering(slow,args,'native-steering-1',{}),true);
  assert.deepEqual(slow,{speedMmPerSecond:5});
});
