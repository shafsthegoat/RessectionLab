import test from 'node:test';
import assert from 'node:assert/strict';
import {aspirationParameterSpecs,cusaActionParameters,cusaContactModel,cusaParameterSpecs} from '../src/cusa-research.ts';

test('CUSA fraction controls require the explicit new scene model',()=>{
  assert.equal(cusaContactModel({physics:{profile:{schema:'resectionlab.tissue-physics.v2'}}}),null);
  assert.equal(cusaContactModel({physics:{cusaV3:{enabled:true,profile:{schema:'other'}}}}),null);
  const model={enabled:true,profile:{schema:'resectionlab.cusa-contact.v3'}};
  assert.equal(cusaContactModel({physics:{cusaV3:model}}),model);
  assert.equal(cusaParameterSpecs.power.max,1);
  assert.equal(cusaParameterSpecs.radiusMm.min,cusaParameterSpecs.radiusMm.max);
});

test('manual CUSA requests preserve historical admission and retain V2 duty',()=>{
  const parameters={radiusMm:1.5,power:.8,duty:.5};
  const legacy={physics:{cusaV3:{enabled:true,profile:{schema:'resectionlab.cusa-contact.v3'}}},scene:{},slots:{left:{instrument:'cusa'}}};
  assert.deepEqual(cusaActionParameters(legacy,'left',parameters),{radiusMm:1.5,power:.8});
  assert.deepEqual(parameters,{radiusMm:1.5,power:.8,duty:.5},'UI drafts stay caller-owned');
  const v2={...legacy,physics:{...legacy.physics,profile:{schema:'resectionlab.tissue-physics.v2'}}};
  assert.equal(cusaActionParameters(v2,'left',parameters),parameters);
  assert.equal(cusaActionParameters({...legacy,slots:{left:{instrument:'cranial_drill'}}},'left',parameters),parameters);
});

test('selective CUSA exposes the declared defaults and sends its settings to the engine',()=>{
  const model={enabled:true,profile:{schema:'resectionlab.cusa-selective.v4',defaultAmplitude:.35,
    defaultAspiration:.7,defaultIrrigationMlPerMinute:5}};
  const view={physics:{cusaV3:{enabled:true,profile:{schema:'resectionlab.cusa-contact.v3'}},cusaV4:model},
    slots:{right:{instrument:'cusa'}}};
  assert.equal(cusaContactModel(view),model);
  const controls=aspirationParameterSpecs(view,'cusa');
  const defaults=Object.fromEntries(Object.entries(controls).map(([key, spec])=>[key,spec.default]));
  assert.deepEqual(defaults,{amplitude:.35,aspiration:.7,irrigation:5,duty:1});
  assert.equal(controls.irrigation.max,30);
  assert.deepEqual(cusaActionParameters(view,'right',{...defaults,duty:.4}),{...defaults,duty:.4});
});

test('vacuum controls follow the selected instrument and its live suction declaration',()=>{
  const scene={physics:{suctionTractionV1:{enabled:true,profile:{schema:'resectionlab.suction-traction.v2',defaultAspiration:.3}}}};
  const settings=aspirationParameterSpecs({scene},'frazier_suction');
  assert.deepEqual(settings.aspiration,{label:'Suction vacuum fraction',min:0,max:1,default:.3});
  assert.deepEqual(aspirationParameterSpecs({scene},'cusa'),{});
  assert.deepEqual(aspirationParameterSpecs({scene},'bipolar_forceps'),{});
  const legacy={enabled:true,profile:{schema:'resectionlab.suction-traction.v1',defaultAspiration:.3}};
  assert.deepEqual(aspirationParameterSpecs({physics:{suctionTractionV1:legacy}},'frazier_suction'),{});
});
