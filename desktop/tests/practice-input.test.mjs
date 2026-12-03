import assert from 'node:assert/strict';
import test from 'node:test';
import {checkPracticeReceipt, cusaPassiveConfigureAction, cutBoundarySetupIssue, jogPracticePose, localTissueConfigureAction, matchesPracticeParent, matchesResumedState, steppingRequest, practiceHoldPose, practiceHoldStop, practiceDrag, practiceJogKey, practiceStartIssue, practiceViewportMode, practiceWithdrawalAction, practiceWithdrawalPose, savedPracticeEpisode} from '../src/practice-input.ts';

const pose = {position:[2,3,4], quaternion:[0,0,0,1]};
test('jogs follow instrument axes, depth, angle and a bounded drag without changing the input pose', () => {
  assert.deepEqual(jogPracticePose(pose, practiceJogKey('PageDown')).position, [2,3,4.5]);
  const tilted = jogPracticePose(pose, practiceJogKey('ArrowRight', true));
  assert.deepEqual(tilted.position, pose.position);
  const advanced = jogPracticePose(tilted, practiceJogKey('PageDown'));
  assert(advanced.position[0] > 2 && advanced.position[2] > 4);
  const {offset} = practiceDrag(500, 600, false);
  assert(Math.abs(Math.hypot(...offset)-4) < 1e-10);
  assert.deepEqual(practiceDrag(0,-80,true).offset, [0,0,4]);
  assert.deepEqual(pose, {position:[2,3,4], quaternion:[0,0,0,1]});
  assert.equal(practiceJogKey('Home'), null);
});

const checkpoint = {branchId:'recorded', position:107, caseHash:'source', view:{scene:{sceneId:'scene'},stateId:'state'},
  practiceAdmission:{available:true,checkpointSeal:'sealed'}};
const child = {...checkpoint, branchId:'practice-unique',
  practiceEpisode:{schema:'resectionlab.surgical-practice.v1',episodeId:'practice-unique',
    parent:{branchId:'recorded',position:107,caseHash:'source',sceneId:'scene',stateId:'state',checkpointSeal:'sealed'}}};
test('recordings, unverified imports, previews and microsteps cannot become practice through renderer input', () => {
  assert.equal(practiceStartIssue(checkpoint,false,false),null);
  for (const args of [[checkpoint,true,false], [checkpoint,false,true], [{...checkpoint,playback:{}},false,false],
    [{...checkpoint,verification:{readOnly:true}},false,false], [{...checkpoint,practiceAdmission:{}},false,false]]) {
    assert(practiceStartIssue(...args));
  }
});
test('local tissue configure records cut-boundary revision only after opt-in on an uncarved removal field', () => {
  const plainView = {metrics: {}};
  const view = {removalModelV1: {model: 'removalFieldV1', revision: 1}, metrics: {removalFieldV1RemovedMm3: 0}};
  const center = [1, 2, 3];
  const ordinary = {slot: 'left', operation: 'configure', duration: 1,
    tissueMechanics: {revision: 3, centerRasMm: center, halfWidthMm: 6, cellsPerElement: 2}};
  assert.deepEqual(localTissueConfigureAction(plainView, 'left', center, 2, false), ordinary);
  assert.deepEqual(localTissueConfigureAction(view, 'left', center, 2, false), ordinary);
  assert.equal(cutBoundarySetupIssue(view), null);
  const optIn = localTissueConfigureAction(view, 'left', center, 2, true);
  assert.deepEqual(optIn, {...ordinary, tissueMechanics: {...ordinary.tissueMechanics, cutBoundaryRevision: 1}});
  assert.notEqual(optIn.tissueMechanics.centerRasMm, center);

  const operative = {...view, operativeExposureV1: {}, physics: {
    suctionTractionV1: {enabled: true, profile: {schema: 'resectionlab.suction-traction.v2'}}}};
  assert.deepEqual(localTissueConfigureAction(operative, 'left', center, 2, true, true),
    {...ordinary, tissueMechanics: {...ordinary.tissueMechanics, cutBoundaryRevision: 1, frazierContactRevision: 1}});
  assert.equal(localTissueConfigureAction(operative, 'left', center, 2, false, true), null);
  assert.equal(localTissueConfigureAction({...operative, operativeExposureV1: undefined}, 'left', center, 2, true, true), null);
  assert.equal(localTissueConfigureAction({...operative, physics: {}}, 'left', center, 2, true, true), null);

  assert.match(cutBoundarySetupIssue(plainView), /Enable the sub-cell removal field/);
  assert.equal(localTissueConfigureAction(plainView, 'left', center, 2, true), null);
  const usedField = {...view, metrics: {removalFieldV1RemovedMm3: 1e-9}};
  assert.match(cutBoundarySetupIssue(usedField), /before any sub-cell cutting/);
  assert.equal(localTissueConfigureAction(usedField, 'left', center, 2, true), null);
  for (const volume of [undefined, '0', NaN, -1]) {
    const unconfirmed = {...view, metrics: {removalFieldV1RemovedMm3: volume}};
    assert.match(cutBoundarySetupIssue(unconfirmed), /no confirmed sub-cell removal total/);
    assert.equal(localTissueConfigureAction(unconfirmed, 'left', center, 2, true), null);
  }
});
test('passive blunt contact is optional and requires the operative registered pia packet', () => {
  const point = [3, 4, 5];
  const view = {metrics: {}, operativeExposureV1: {},
    sourcePialBoundaryV1: {schema: 'resectionlab.source-pial-boundary.v1'}};
  assert.equal(localTissueConfigureAction(view, 'right', point, 2, false).tissueMechanics.passiveContactRevision, undefined);
  assert.deepEqual(localTissueConfigureAction(view, 'right', point, 2, false, false, true).tissueMechanics,
    {revision: 3, centerRasMm: point, halfWidthMm: 6, cellsPerElement: 2, passiveContactRevision: 1});
  assert.equal(localTissueConfigureAction({...view, sourcePialBoundaryV1: undefined}, 'right', point, 2, false, false, true), null);
  assert.equal(localTissueConfigureAction({...view, operativeExposureV1: undefined}, 'right', point, 2, false, false, true), null);
});
test('inactive CUSA setup is optional and requires an eligible resting instrument state', () => {
  const view={cusaPassiveContactModel:{revision:0},slots:{right:{inserted:false,active:false}},holds:{}};
  assert.deepEqual(cusaPassiveConfigureAction(view,'right'),
    {slot:'right',operation:'configure',duration:1,cusaPassiveContactRevision:1});
  for(const other of [
    {...view,cusaPassiveContactModel:undefined},
    {...view,cusaPassiveContactModel:{revision:1}},
    {...view,slots:{right:{inserted:true,active:false}}},
    {...view,slots:{right:{inserted:false,active:true}}},
    {...view,holds:{left:{cells:[1]}}},
  ]) assert.equal(cusaPassiveConfigureAction(other,'right'),null);
});
test('child publication requires the bound original source, parent, checkpoint seal and a new editable episode', () => {
  assert(matchesPracticeParent(checkpoint,child));
  for (const patch of [{caseHash:'other'}, {readOnly:true}, {playback:{}}, {position:106}, {branchId:checkpoint.branchId},
    {view:{...child.view,stateId:'unrelated'}}, {view:{...child.view,scene:{sceneId:'other'}}}]) {
    assert.equal(matchesPracticeParent(checkpoint,{...child,...patch}),false);
  }
  for (const patch of [{branchId:'other'},{position:108},{sceneId:'other'},{stateId:'other'},{checkpointSeal:'other'}]) {
    assert.equal(matchesPracticeParent(checkpoint,{...child,practiceEpisode:{...child.practiceEpisode,
      parent:{...child.practiceEpisode.parent,...patch}}}),false);
  }
});

test('a declared stepping law is the child\'s first recorded action and is never silently assumed', () => {
  const declaration={status:'accepted',action:{slot:'left',operation:'configure',steppingRevision:2,worldClockHz:40}};
  const model={schema:'resectionlab.stepping-model.v1',revision:2,worldClockHz:40,worldTicks:0,label:'Stepping revision 2 · world clock 40 Hz'};
  const declared={...child,position:108,timeline:Array(107).fill(null).concat([declaration]),view:{...child.view,stateId:'configured',steppingModelV1:model}};
  assert(matchesPracticeParent(checkpoint,declared,40));
  assert.equal(matchesPracticeParent(checkpoint,declared),false,'a revision-2 child is not a legacy child');
  assert.equal(matchesPracticeParent(checkpoint,declared,20),false,'the declared rate must match the request');
  assert.equal(matchesPracticeParent(checkpoint,child,40),false,'a legacy child cannot satisfy a revision-2 request');
  assert.equal(matchesPracticeParent(checkpoint,{...declared,timeline:Array(108).fill(declaration).fill(null,107)},40),false);
  assert.deepEqual(steppingRequest('legacy'),{});
  assert.deepEqual(steppingRequest('r2-20'),{steppingRevision:2,worldClockHz:20});
});
test('a resumed saved state is accepted only with its unverified label and its own checkpoint', () => {
  const resumed={schema:'resectionlab.saved-state-resume.v1',replayVerified:false,sourceBranchId:'recorded',position:107,
    stateId:'state',episodeId:'practice-unique',label:'Resumed from a saved state, not replay-verified'};
  const legacy={...child,savedStateResume:resumed};
  assert(matchesResumedState(legacy));
  for (const patch of [{savedStateResume:undefined},{savedStateResume:{...resumed,replayVerified:true}},
    {savedStateResume:{...resumed,episodeId:'other'}},{savedStateResume:{...resumed,stateId:'other'}},{readOnly:true},{position:108}])
    assert.equal(matchesResumedState({...legacy,...patch}),false);
  assert.equal(matchesResumedState(legacy,20),false);
  const model={schema:'resectionlab.stepping-model.v1',revision:2,worldClockHz:20,worldTicks:0,label:'Stepping revision 2 · world clock 20 Hz'};
  const declared={...legacy,position:108,timeline:[{status:'accepted',action:{slot:'left',operation:'configure',steppingRevision:2,worldClockHz:20}}],
    view:{...legacy.view,stateId:'configured',steppingModelV1:model}};
  assert(matchesResumedState(declared,20));
  assert.equal(matchesResumedState(declared),false);
  assert.equal(matchesResumedState(declared,40),false);
  // A saved state recorded under the requested laws resumes under them with no new declaration row.
  const removalModelV1={schema:'resectionlab.removal-model.v1',model:'removalFieldV1',revision:1,subSamplesPerAxis:4,fragmentationMarginMm:.5,label:'Removal field'};
  const fluidLawModelV1={schema:'resectionlab.fluid-law-model.v1',revision:2,label:'Fluid law 2 · hydrostatic bodies'};
  const inherited={...legacy,view:{...legacy.view,steppingModelV1:model,removalModelV1,fluidLawModelV1}};
  assert(matchesResumedState(inherited,20,true,true));
  assert(matchesResumedState(inherited,20));
  assert(matchesResumedState(inherited),'absence of a requested law retains the saved checkpoint law');
  assert.equal(matchesResumedState(inherited,40,true,true),false,'the inherited rate must match the request');
  assert.equal(matchesResumedState({...inherited,view:{...inherited.view,fluidLawModelV1:undefined}},20,true,true),false);
  assert.equal(matchesResumedState({...inherited,position:108},20,true,true),false);
  const mixed={...inherited,position:108,view:{...inherited.view,stateId:'configured'},timeline:[
    {status:'accepted',action:{slot:'left',operation:'configure',fluidLawRevision:2}}]};
  assert(matchesResumedState(mixed,20,true,true),'the new fluid law follows inherited stepping and removal laws');
  assert.equal(matchesResumedState(mixed,20,true,false),false);
  assert.equal(matchesResumedState({...mixed,timeline:[{...mixed.timeline[0],status:'rejected'}]},20,true,true),false);
});

test('saved child navigation is limited to its active branch and cannot grant write authority', () => {
  const branchId=child.branchId;
  assert(savedPracticeEpisode({surgical_toolbox:{branchId,practiceEpisodeId:branchId}}));
  assert(savedPracticeEpisode({surgical_toolbox:{branchId,practiceEpisodes:{[branchId]:child.practiceEpisode}}}));
  assert(!savedPracticeEpisode({surgical_toolbox:{branchId,practiceEpisodeId:'other'}}));
  assert(!savedPracticeEpisode({surgical_toolbox:{branchId:'main'}}));
});
test('observed practice frames retain the source denominator and can report their own state quantities',()=>{
  const accepted={...child,practiceMetrics:{originalTargetVolumeMm3:27,nonTargetBrainRemovedMm3:1}};
  const observed={...accepted,readOnly:true,playback:{},view:{...accepted.view,stateId:'frame'},practiceMetrics:{originalTargetVolumeMm3:27,nonTargetBrainRemovedMm3:0}};
  assert.doesNotThrow(()=>checkPracticeReceipt(accepted,observed));
  for(const patch of [{practiceEpisode:null},{branchId:'sibling'},{practiceMetrics:undefined},{practiceMetrics:{originalTargetVolumeMm3:28}}])
    assert.throws(()=>checkPracticeReceipt(accepted,{...observed,...patch}));
});
test('checked withdrawal uses the exterior pose of this hand and instrument at the shown checkpoint',()=>{
  const row = (slot, operation, more={}, status='accepted') => ({status,action:{slot,operation,...more}});
  const history=[row('left','place',{pose}),row('right','place',{pose:{...pose,position:[20,20,20]}}),
    row('left','exchange',{},'rejected'),row('left','apply',{},'partial'),row('left','exchange'),row('left','place',{path:[pose]})];
  const at = position => ({position,view:{history}});
  assert.deepEqual(practiceWithdrawalPose(at(4),'left'),pose);
  assert.equal(practiceWithdrawalPose(at(5),'left'),undefined);
  assert.deepEqual(practiceWithdrawalPose(at(6),'left'),pose);
  assert.deepEqual(practiceWithdrawalPose(at(6),'right').position,[20,20,20]);
});
test('an inserted revision-2 operative hand can request ordinary axial withdrawal without prior placement history',()=>{
  const slot={...pose,instrument:'frazier_suction',inserted:true,active:false,grip:[]};
  const view={history:[],slots:{right:slot},steppingModelV1:{revision:2},operativeExposureV1:{bodies:{}}};
  const result={position:282,view};
  const action={slot:'right',operation:'withdraw',duration:1};
  assert.deepEqual(practiceWithdrawalAction(result,'right',1),action);
  assert.deepEqual(practiceWithdrawalAction(result,'right',1,pose),{...action,pose});
  for(const patch of [{inserted:false},{active:true},{grip:[1]}]) {
    assert.equal(practiceWithdrawalAction({...result,view:{...view,slots:{right:{...slot,...patch}}}},'right',1),null);
  }
  assert.equal(practiceWithdrawalAction({...result,view:{...view,holds:{right:{cells:[1]}}}},'right',1),null);
  assert.equal(practiceWithdrawalAction({...result,view:{...view,operativeExposureV1:{bodies:{dura:{heldBy:'right'}}}}},'right',1),null);
  assert.equal(practiceWithdrawalAction({...result,view:{...view,operativeExposureV1:{bodies:{},objects:[{heldBy:'right'}]}}},'right',1),null);
  assert.equal(practiceWithdrawalAction({...result,view:{...view,operativeExposureV1:undefined}},'right',1),null);
});
test('transient jog handles disappear at publication, including partial endpoints, while chosen gizmos remain available',()=>{
  const draft=jogPracticePose(pose,practiceJogKey('PageDown'));
  assert.equal(practiceViewportMode('navigate',draft,pose,false),'translate');
  assert.equal(practiceViewportMode('navigate',jogPracticePose(pose,practiceJogKey('ArrowRight',true)),pose,false),'translate');
  const partial={...draft,position:[2,3,4.2]};
  assert.equal(practiceViewportMode('navigate',draft,partial,true),'navigate');
  assert.equal(practiceViewportMode('navigate',partial,partial,false),'navigate');
  assert.equal(practiceViewportMode('navigate',{...pose,quaternion:[0,0,0,-1]},pose,false),'navigate');
  for(const mode of ['rotate','translate','draw']) {
    assert.equal(practiceViewportMode(mode,draft,pose,false),mode);
    assert.equal(practiceViewportMode(mode,partial,partial,true),mode);
  }
});

test('continuous inputs use one half millimeter along the accepted shaft and stop at an engine or identity boundary',()=>{
  const side={position:[2,3,4],quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]};
  assert(Math.abs(practiceHoldPose('advance',side).position[0]-2.5)<1e-7);
  assert(Math.abs(practiceHoldPose('retract',side).position[0]-1.5)<1e-7);
  assert.deepEqual(practiceHoldPose('apply',side).position,side.position);
  const outcome={status:'accepted',completedFraction:1,events:[],reason:null};
  const next={...child,position:child.position+1,view:{...child.view,stateId:'accepted-step'},outcome};
  assert.equal(practiceHoldStop(child,next),null);
  for(const patch of [{branchId:'other'},{readOnly:true},{position:child.position},{view:child.view},
    {outcome:{...outcome,reason:'TISSUE_ASPIRATION_IN_PROGRESS'}},{outcome:{...outcome,status:'partial'}},
    {outcome:{...outcome,status:'rejected'}},{outcome:{...outcome,events:[{kind:'contact_stop'}]}}])
    assert(practiceHoldStop(child,{...next,...patch}));
});
test('a declared removal field is the row after the stepping law and needs revision 2', () => {
  const stepping={status:'accepted',action:{slot:'left',operation:'configure',steppingRevision:2,worldClockHz:40}};
  const field={status:'accepted',action:{slot:'left',operation:'configure',removalField:{schema:'resectionlab.removal-field.v1',revision:1}}};
  const model={schema:'resectionlab.stepping-model.v1',revision:2,worldClockHz:40,worldTicks:0,label:'Stepping revision 2 · world clock 40 Hz'};
  const removal={schema:'resectionlab.removal-model.v1',model:'removalFieldV1',revision:1,subSamplesPerAxis:4,fragmentationMarginMm:1,label:'Removal field · 4×4×4 sub-samples per cell'};
  const both={...child,position:109,timeline:Array(107).fill(null).concat([stepping,field]),view:{...child.view,stateId:'configured',steppingModelV1:model,removalModelV1:removal}};
  assert(matchesPracticeParent(checkpoint,both,40,true));
  assert.equal(matchesPracticeParent(checkpoint,both,40),false,'a removal-field child is not a whole-cell child');
  assert.equal(matchesPracticeParent(checkpoint,{...both,view:{...both.view,removalModelV1:undefined}},40,true),false);
  assert.equal(matchesPracticeParent(checkpoint,{...both,timeline:Array(107).fill(null).concat([field,stepping])},40,true),false);
  const onlyStepping={...child,position:108,timeline:Array(107).fill(null).concat([stepping]),view:{...child.view,stateId:'configured',steppingModelV1:model}};
  assert.equal(matchesPracticeParent(checkpoint,onlyStepping,40,true),false,'a requested field must be declared');
  assert.deepEqual(steppingRequest('r2-40',true),{steppingRevision:2,worldClockHz:40,removalField:true});
  assert.deepEqual(steppingRequest('legacy',true),{},'a legacy episode never declares the field');
  // Fluid law 2 is declared last, after the stepping law and the field.
  const law={status:'accepted',action:{slot:'left',operation:'configure',fluidLawRevision:2}};
  const fluidLawModelV1={schema:'resectionlab.fluid-law-model.v1',revision:2,label:'Fluid law 2 · hydrostatic bodies'};
  const all={...both,position:110,timeline:Array(107).fill(null).concat([stepping,field,law]),view:{...both.view,fluidLawModelV1}};
  assert(matchesPracticeParent(checkpoint,all,40,true,true));
  assert.equal(matchesPracticeParent(checkpoint,all,40,true),false,'a fluid-law child is not a legacy-law child');
  assert.equal(matchesPracticeParent(checkpoint,both,40,true,true),false,'a requested law must be declared');
  assert.equal(matchesPracticeParent(checkpoint,{...all,timeline:Array(107).fill(null).concat([stepping,law,field])},40,true,true),false);
  const lawOnly={...onlyStepping,position:109,timeline:Array(107).fill(null).concat([stepping,law]),view:{...onlyStepping.view,fluidLawModelV1}};
  assert(matchesPracticeParent(checkpoint,lawOnly,40,false,true));
  assert.deepEqual(steppingRequest('r2-40',false,true),{steppingRevision:2,worldClockHz:40,fluidLawRevision:2});
  assert.deepEqual(steppingRequest('legacy',true,true),{},'a legacy episode never declares the law');
  assert.deepEqual(steppingRequest('r2-40',true,3),{steppingRevision:2,worldClockHz:40,removalField:true,fluidLawRevision:3});
  const local = {...all, timeline:[...all.timeline.slice(0,-1), {...law,action:{...law.action,fluidLawRevision:3}}],
    view:{...all.view,fluidLawModelV1:{...fluidLawModelV1,revision:3}}};
  assert(matchesPracticeParent(checkpoint,local,40,true,3));
  assert.equal(matchesPracticeParent(checkpoint,local,40,true,2),false);
});
