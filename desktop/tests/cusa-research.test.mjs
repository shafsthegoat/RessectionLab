import test from 'node:test';
import assert from 'node:assert/strict';
import {aspirationParameterSpecs,cusaActionParameters,cusaContactModel,cusaParameterSpecs,suctionActionParameters} from '../src/cusa-research.ts';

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

test('new manual suction grips use the shift-aware revision only on compatible actions and states',()=>{
  const tool={instrument:'frazier_suction',parameters:{}};
  const model={enabled:true,profile:{schema:'resectionlab.suction-traction.v2',defaultAspiration:.3}};
  const view={operativeExposureV1:{},brainShiftV1:{},holds:{},slots:{left:tool,right:tool},
    physics:{suctionTractionV1:model}};
  for(const slot of ['left','right']){
    assert.deepEqual(suctionActionParameters(view,slot,'activate',{}),{suctionTractionShiftRevision:1});
    assert.deepEqual(suctionActionParameters(view,slot,'apply',{aspiration:.2}),{aspiration:.2,suctionTractionShiftRevision:1});
  }
  for(const operation of ['deactivate','withdraw','exchange','move','inspect'])
    assert.deepEqual(suctionActionParameters(view,'left',operation,{aspiration:.2,suctionTractionShiftRevision:1}),{aspiration:.2});
  const latched=parameters=>({...view,slots:{...view.slots,left:{...tool,parameters}}});
  assert.deepEqual(suctionActionParameters(latched({aspiration:0}),'left','activate',{}),{});
  assert.deepEqual(suctionActionParameters(latched({suctionTractionShiftRevision:1}),'left','apply',{aspiration:.2}),{aspiration:.2});
  assert.deepEqual(suctionActionParameters(view,'left','apply',{aspiration:0}),{aspiration:0});
  for(const legacy of [
    {...view,holds:{left:{cells:[1]}}},
    {...view,holds:undefined},
    {...view,slots:{left:{instrument:'cusa'}}},
    {...view,brainShiftV1:undefined},
    {...view,operativeExposureV1:undefined},
    {...view,physics:{}},
    {...view,physics:{suctionTractionV1:{...model,profile:{...model.profile,schema:'resectionlab.suction-traction.v1'}}}},
    {...view,physics:{suctionTractionV1:{...model,profile:{...model.profile,holdFrameRevision:1}}}},
  ])assert.deepEqual(suctionActionParameters(legacy,'left','activate',{aspiration:.2}),{aspiration:.2});
});
