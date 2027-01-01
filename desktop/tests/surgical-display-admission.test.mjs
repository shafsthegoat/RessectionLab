import assert from 'node:assert/strict';
import {test} from 'node:test';
import {SurgicalDisplayAdmission} from '../src/surgical-display-admission.ts';

test('only exact desired view commits; same-ID previews and superseded callbacks cannot publish',()=>{
  const gate=new SurgicalDisplayAdmission(),accepted={stateId:'same'},preview={stateId:'same'};
  const initial=gate.expect('source',1,accepted);
  assert.equal(gate.commit(initial,structuredClone(accepted)),false);
  assert.equal(gate.commit(initial,accepted),true);
  assert.equal(gate.commit(initial,accepted),false,'repeated same-view callbacks cannot cause a render loop');
  const proposed=gate.expect('source',1,preview);
  assert.equal(gate.isCurrent(initial,accepted),false);
  assert.equal(gate.commit(initial,accepted),false);
  assert.equal(gate.commit(proposed,preview),true);
  const cancel=gate.expect('source',1,accepted);
  assert.equal(gate.commit(proposed,preview),false);
  assert.equal(gate.commit(cancel,accepted),true,'cancel restores the previously accepted display atomically');
});
test('case and request generations invalidate completed work even when view object is reused',()=>{
  const gate=new SurgicalDisplayAdmission(),view={stateId:'same'};
  const old=gate.expect('source',1,view),newGeneration=gate.expect('source',2,view);
  assert.equal(gate.commit(old,view),false);assert.equal(gate.commit(newGeneration,view),true);
  const other=gate.expect('other-source',2,view);
  assert.equal(gate.commit(newGeneration,view),false);assert.equal(gate.commit(other,view),true);
  gate.invalidate();assert.equal(gate.commit(other,view),false);
  assert.equal(gate.commit(gate.expect('other-source',3,null),null),false);
});

test('native motion may bypass controls only while raster and displayed hand state agree',async()=>{
  const {sameNativeControls}=await import('../src/surgical-display-admission.ts');
  const hand={instrument:'cusa',inserted:true,active:false,position:[1,2,3],parameters:{power:.4}};
  const display={episodeId:'a',revision:1,hands:{left:{held:false}},slotGeometryPending:[],slotGeometryRevisions:{left:1}};
  const a={scene:{},moved:[],slots:{left:hand},episodeDisplay:display};
  const b={...a,slots:{left:{...hand,position:[5,2,3]}},episodeDisplay:{...display,revision:2}};
  assert.equal(sameNativeControls(a,b),true);
  for(const delta of [{inserted:false},{instrument:'bipolar'},{active:true},{parameters:{power:.3}}])
    assert.equal(sameNativeControls(a,{...b,slots:{left:{...hand,...delta}}}),false);
  for(const delta of [{episodeId:'b'},{hands:{left:{held:true}}},{slotGeometryPending:['left']},{slotGeometryRevisions:{left:2}}])
    assert.equal(sameNativeControls(a,{...b,episodeDisplay:{...display,...delta}}),false);
  // A new force or outcome reaches the cards with the pose. Only running suction words its outcome from the view.
  const reading=(delta,slot={})=>({...a,slots:{left:{...hand,...slot}},episodeDisplay:{...display,hands:{left:{held:false,...delta}}}});
  assert.equal(sameNativeControls(reading({reactionN:.1}),reading({reactionN:.2})),true);
  assert.equal(sameNativeControls(reading({outcomeClass:'accepted'},{active:true}),reading({outcomeClass:'contact-stop'},{active:true})),true);
  for(const delta of [{contact:true},{contactLimited:true},{grip:true},{placed:true}])
    assert.equal(sameNativeControls(reading({reactionN:.1}),reading({reactionN:.1,...delta})),false);
  const suction={instrument:'frazier_suction',active:true};
  assert.equal(sameNativeControls(reading({outcomeClass:'accepted'},suction),reading({outcomeClass:'contact-stop'},suction)),false);
  for(const delta of [{moved:[]},{scene:{}},{removed:[1]},{operativeExposureV1:{}},{vesselMechanics:{}}])
    assert.equal(sameNativeControls(a,{...b,...delta}),false);
});
