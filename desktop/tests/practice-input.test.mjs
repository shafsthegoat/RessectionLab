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
  const withdrawn={active:false,inserted:false};
  const inspection={...legacy,readOnly:true,preparedViewOnlyReason:'SHAFT_COLLISION',practiceAdmission:{available:false},
    view:{...legacy.view,operativeExposureV1:{preparedExposure:{}},slots:{left:withdrawn,right:withdrawn}}};
  assert(matchesResumedState(inspection));
  for(const patch of [{readOnly:false},{practiceAdmission:{available:true}},{verification:{readOnly:true}},
    {view:{...inspection.view,stateId:'other'}},{view:{...inspection.view,operativeExposureV1:undefined}},
    {view:{...inspection.view,slots:{left:withdrawn,right:{...withdrawn,inserted:true}}}}])
    assert.equal(matchesResumedState({...inspection,...patch}),false);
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
  // Stepping revision 3: inherited from a revision-3 saved state, or the rate-free upgrade of a revision-2 one.
  const model3={...model,revision:3,worldClockHz:40,label:'Stepping revision 3 · world clock 40 Hz'};
  const inherited3={...legacy,view:{...legacy.view,steppingModelV1:model3}};
  assert(matchesResumedState(inherited3,40,false,false,3));
  assert.equal(matchesResumedState(inherited3,40),false,'a revision-3 state does not satisfy a revision-2 request');
  const upgraded={...legacy,position:108,timeline:[{status:'accepted',action:{slot:'left',operation:'configure',steppingRevision:3}}],
    view:{...legacy.view,stateId:'upgraded',steppingModelV1:model3}};
  assert(matchesResumedState(upgraded,40,false,false,3));
  assert.equal(matchesResumedState({...upgraded,timeline:[{status:'accepted',action:{slot:'left',operation:'configure',steppingRevision:3,worldClockHz:20}}]},40,false,false,3),false);
  assert.deepEqual(steppingRequest('r3-40'),{steppingRevision:3,worldClockHz:40});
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
  assert.equal(practiceViewportMode('navigate',draft,pose,false,true),'navigate','a running episode moves the hands itself: no editing handles over the field');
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

// Integrated configuration (generated scene: identity affine, 1 mm cells; no patient anatomy).
import {cellToRas, integratedCentreUnknown, integratedNextAction, integratedOrder, integratedPatchCentre, integratedRemovalField, integratedSetupIssue, integratedStatus,
  integratedVesselPaths, practiceFieldTargets, practiceSolverReading, practiceStartRequest, rasToIndex} from '../src/practice-input.ts';
const identity = [[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
const integratedView = (extra = {}) => ({stateId:'s0', scene:{sceneId:'generated', affine:identity, shape:[40,40,40], resolutionMm:[1,1,1], regions:[{id:1,name:'generated target',material:'tumor',target:true,color:'#f00'}]},
  slots:{left:{instrument:'frazier_suction',inserted:false,active:false},right:{instrument:'cusa',inserted:false,active:false}}, holds:{},
  steppingModelV1:{revision:2,worldClockHz:40}, catalog:[{id:'cusa',effect:'aspirate'},{id:'brain_retractor',effect:'retract'}], metrics:{},
  physics:{brain:{model:'tissueMechanicsV3',declaration:{revision:3,centerRasMm:[20,20,20],halfWidthMm:6,cellsPerElement:2,cutBoundaryRevision:1}}},
  cusaPassiveContactModel:{revision:0},
  vesselLumenV1:{segments:[{id:'far',pointsRasMm:[[0,0,0],[2,2,2]],cut:null},{id:'near',pointsRasMm:[[21,20,20],[30,20,20]],cut:null},
    {id:'opened',pointsRasMm:[[20,21,20]],cut:{}}]},
  cusaV4:{removalFieldV1:{revision:1,declaration:{revision:1}}}, ...extra});
const configureRow = action => ({status:'accepted', action:{slot:'right',operation:'configure',duration:1,...action}});

test('the integrated configuration starts under stepping revision 2 only and keeps the current choice selectable', () => {
  assert.deepEqual(practiceStartRequest('integrated','legacy',true,3),{steppingRevision:2,worldClockHz:40});
  assert.deepEqual(practiceStartRequest('current','r2-40',true,3),steppingRequest('r2-40',true,3));
  assert.deepEqual(practiceStartRequest('current','legacy'),{});
});

test('integrated declarations follow the engine order, one recorded configure action each, until all are active', () => {
  let view = integratedView(), rows = [];
  const sent = [];
  for (let i = 0; i < 10; i++) {
    const next = integratedNextAction(view, rows, 'right', [0,0,0]);
    if (!next) break;
    assert(!('issue' in next), next.issue);
    sent.push(next.item);
    const action = next.action;
    assert.equal(action.operation, 'configure');
    rows = [...rows, {status:'accepted', action}];
    // The engine's state after acceptance (what the view would then carry).
    if (action.removalField) view = {...view, cusaV4:{removalFieldV1:{revision:2, declaration:{...action.removalField, tipStrokeMm:.355}}}};
    if (action.tissueMechanics) view = {...view, physics:{brain:{model:'tissueMechanicsV3', declaration:action.tissueMechanics}}};
    if (action.cusaPassiveContactRevision) view = {...view, cusaPassiveContactModel:{revision:1}};
    if (action.fluidLawRevision) view = {...view, fluidLawModelV1:{revision:4}};
  }
  assert.deepEqual(sent, integratedOrder);
  assert.deepEqual(rows[0].action.removalField, {...integratedRemovalField});
  assert.deepEqual(rows[1].action.tissueMechanics, {revision:4, centerRasMm:[20,20,20], halfWidthMm:6, cellsPerElement:2,
    cutBoundaryRevision:1, frazierContactRevision:1, passiveContactRevision:1, shiftMembershipRevision:1, persistenceRevision:1,
    tubeContactRevision:2}, 'the patch keeps the declared centre');
  assert.deepEqual(rows[3].action.embeddedVessels, {revision:1, paths:['near'], marginMm:6}, 'only uncut paths through the patch');
  assert.deepEqual(rows[4].action.membranes, {revision:1, arachnoid:{centerRasMm:[20,20,20], radiusMm:6}});
  const status = integratedStatus(view, rows);
  assert(status.complete);
  assert.deepEqual(status.items.filter(i => i.evidence === 'receipt').map(i => i.item), ['embeddedVessels','membranes']);
});

test('a state that carries a different law is still sent to the engine and a refusal is not an active item', () => {
  const view = integratedView({fluidLawModelV1:{revision:2}});
  const status = integratedStatus(view, []);
  assert.deepEqual(status.items.find(i => i.item === 'removalField2'), {item:'removalField2', state:'different', evidence:'state', detail:'revision 1'});
  assert.equal(status.items.find(i => i.item === 'fluidLaw4').state, 'different');
  assert.equal(integratedNextAction(view, [], 'right', [0,0,0]).item, 'removalField2', 'the engine decides an upgrade');
  const refused = [{status:'rejected', reason:'EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH', action:{slot:'right',operation:'configure',embeddedVessels:{revision:1,paths:['near']}}}];
  assert.equal(integratedStatus(view, refused).items.find(i => i.item === 'embeddedVessels').state, 'absent');
  assert.equal(integratedStatus(view, [configureRow({membranes:{revision:1}})]).items.find(i => i.item === 'membranes').state, 'active');
});

test('desktop preconditions: withdrawn instruments, stepping revision 2, a vessel through the patch', () => {
  assert.equal(integratedSetupIssue(integratedView()), null);
  assert.match(integratedSetupIssue(integratedView({slots:{right:{inserted:true,active:false}}})), /Withdraw both/);
  assert.match(integratedSetupIssue(integratedView({holds:{left:{cells:[1]}}})), /Withdraw both/);
  assert.match(integratedSetupIssue(integratedView({steppingModelV1:undefined})), /stepping revision 2/);
  const tissue = {physics:{brain:{model:'tissueMechanicsV3',declaration:{revision:4,centerRasMm:[20,20,20],halfWidthMm:6,cellsPerElement:2,
    cutBoundaryRevision:1,frazierContactRevision:1,passiveContactRevision:1,shiftMembershipRevision:1,persistenceRevision:1,tubeContactRevision:2}}}};
  const ready = integratedView({...tissue, cusaPassiveContactModel:{revision:1}, vesselLumenV1:{segments:[]},
    cusaV4:{removalFieldV1:{revision:2,declaration:{...integratedRemovalField}}}});
  // No uncut lumen within reach of the patch centre: embedded vessels are not applicable there, counted complete, and
  // the sequence goes on to membranes at the same centre (the work site is never moved to find a vessel).
  const vessels = integratedStatus(ready, []).items.find(i => i.item === 'embeddedVessels');
  assert.deepEqual(vessels, {item:'embeddedVessels', state:'not-applicable', evidence:null, detail:'nearest lumen none in this case; reach 12 mm'});
  assert.deepEqual(integratedNextAction(ready, [], 'right', null).action.membranes, {revision:1, arachnoid:{centerRasMm:[20,20,20], radiusMm:6}});
  const far = integratedView({...tissue, vesselLumenV1:{segments:[{id:'far',pointsRasMm:[[0,0,0],[2,2,2]],cut:null}]}});
  assert.match(integratedStatus(far, []).items.find(i => i.item === 'embeddedVessels').detail, /^nearest lumen 31\.2 mm; reach 12 mm$/);
  const done = integratedView({...tissue, cusaPassiveContactModel:{revision:1}, vesselLumenV1:{segments:[]}, fluidLawModelV1:{revision:4},
    cusaV4:{removalFieldV1:{revision:2,declaration:{...integratedRemovalField}}}});
  assert(integratedStatus(done, [configureRow({membranes:{revision:1}})]).complete, 'not applicable counts as complete');
  const oldTissue = integratedStatus({...done, physics:{brain:{model:'tissueMechanicsV3',declaration:{revision:4,centerRasMm:[20,20,20],
    halfWidthMm:6,cellsPerElement:2,cutBoundaryRevision:1,frazierContactRevision:1,passiveContactRevision:1}}}}, [configureRow({membranes:{revision:1}})]);
  assert.deepEqual(oldTissue.items.find(i => i.item === 'tissueMechanics4'),
    {item:'tissueMechanics4', state:'different', evidence:'state', detail:'revision 4 · shift membership absent · persistence absent · tube contact absent'});
  assert(!oldTissue.complete, 'a state missing shiftMembershipRevision is not complete');
  // A start prepared under the earlier configuration (shift membership, no persistence or tube contact) is not complete.
  const earlier = integratedStatus({...done, physics:{brain:{model:'tissueMechanicsV3',declaration:{revision:4,centerRasMm:[20,20,20],
    halfWidthMm:6,cellsPerElement:2,cutBoundaryRevision:1,frazierContactRevision:1,passiveContactRevision:1,shiftMembershipRevision:1}}}},
    [configureRow({membranes:{revision:1}})]);
  assert.deepEqual(earlier.items.find(i => i.item === 'tissueMechanics4').detail, 'revision 4 · shift membership 1 · persistence absent · tube contact absent');
  const resumed = integratedStatus({...done, steppingModelV1:{revision:3,worldClockHz:40},
    vesselLumenV1:{segments:[{id:'near',pointsRasMm:[[21,20,20],[30,20,20]],cut:null}]},
    declaredModelsV1:{embeddedVesselsV1:{revision:1,paths:['near']},membranesV1:{revision:1}}}, []);
  assert(resumed.complete, 'resumed episode reads embeddedVessels and membranes from declaredModelsV1');
  assert.equal(resumed.items.find(i => i.item === 'embeddedVessels').evidence, 'state');
  assert.equal(resumed.items.find(i => i.item === 'membranes').evidence, 'state');
  const noRods = {...done,
    vesselLumenV1:{segments:[{id:'near',pointsRasMm:[[21,20,20],[30,20,20]],cut:null}]},
    declaredModelsV1:{membranesV1:{revision:1}}};
  assert.equal(integratedStatus(noRods, []).items.find(i => i.item === 'embeddedVessels').state, 'absent');
  const prepared = {...noRods, operativeExposureV1:{preparedExposure:{mode:'supported-bodies'}}};
  assert.equal(integratedStatus(prepared, []).items.find(i => i.item === 'embeddedVessels').state, 'not-applicable');
  // Patch centre: the declared centre, else a landmark passed in, else null (UNKNOWN). Never the dura flap's centroid,
  // never a tool pose.
  const open = integratedView({physics:{}, operativeExposureV1:{bodies:{dura:{cells:[(10*40+10)*40+10,(12*40+10)*40+10]}}}});
  assert.equal(integratedPatchCentre(open), null, 'the flap centroid is not a centre');
  assert.deepEqual(integratedPatchCentre(open, [1,2,3]), [1,2,3]);
  assert.deepEqual(integratedPatchCentre(ready, [1,2,3]), [20,20,20], 'a declared centre wins');
  // With the centre UNKNOWN the removal field and the fluid law are still declared, nothing from Hex8 onward.
  let unknown = integratedView({physics:{}, slots:{left:{inserted:false,active:false},right:{inserted:true,active:false}}});
  assert.equal(integratedStatus(unknown, []).patchCentre, null);
  assert.equal(integratedStatus(unknown, []).items.find(i => i.item === 'embeddedVessels').state, 'absent', 'no centre, no not-applicable');
  const sent = [];
  for (let i = 0; i < 6; i++) {
    const next = integratedNextAction(unknown, [], 'right', null);
    if (!next || 'issue' in next) { sent.push(next); break; }
    sent.push(next.item);
    if (next.action.removalField) unknown = {...unknown, cusaV4:{removalFieldV1:{revision:2, declaration:{...next.action.removalField}}}};
    if (next.action.fluidLawRevision) unknown = {...unknown, fluidLawModelV1:{revision:4}};
    assert(!next.action.tissueMechanics && !next.action.membranes && !next.action.embeddedVessels && !next.action.cusaPassiveContactRevision);
  }
  assert.deepEqual(sent, ['removalField2', 'fluidLaw4', {item:'tissueMechanics4', issue:integratedCentreUnknown}]);
  assert(!integratedStatus(unknown, []).complete);
  // A tool pose is never used: the slot's pose plays no part (the inserted right tool above changed nothing).
  assert.deepEqual(integratedVesselPaths(integratedView(), [20,20,20]), ['near']);
  assert.deepEqual(integratedVesselPaths(integratedView(), [20,20,20], .5, 0), [], 'the patch reach bounds the search');
  const short = integratedView({vesselLumenV1:{segments:[{id:'stub',pointsRasMm:[[20,20,20],[20.4,20,20]],cut:null},
    {id:'near',pointsRasMm:[[21,20,20],[30,20,20]],cut:null}]}});
  assert.deepEqual(integratedVesselPaths(short, [20,20,20]), ['near'], 'a path shorter than two rod nodes is refused by the engine');
});

test('field targets and the solver reading publish engine quantities in the scene frame or UNKNOWN', () => {
  const affine = [[2,0,0,10],[0,1,0,0],[0,0,1,-5],[0,0,0,1]];
  assert.deepEqual(cellToRas(affine,[4,5,6],(1*5+2)*6+3), [12,2,-2]);
  assert.deepEqual(rasToIndex(affine,[12,2,-2]).map(v => +v.toFixed(9)), [1,2,3]);
  const view = integratedView({displayFieldPoolsV1:{gravityRasUnit:[0,0,-1],pools:[{cells:1,volumeMm3:1,topCellRasMm:[1,1,1],freeSurfaceHeightMm:0},
    {cells:3,volumeMm3:3,topCellRasMm:[2,2,2],freeSurfaceHeightMm:0}]},
    vesselBleedingV1:{wounds:{w:{id:'w',rateMm3PerSecond:2,sealFraction:0,cells:[0,2]},sealed:{id:'sealed',rateMm3PerSecond:0,sealFraction:1,cells:[1]}}}});
  const targets = practiceFieldTargets(view);
  assert.deepEqual(targets.pools.map(p => p.volumeMm3), [3,1]);
  assert.deepEqual(targets.bleeding, [{id:'w',rateMm3PerSecond:2,sealFraction:0,centroidRasMm:[0,0,1]}]);
  assert.deepEqual(targets.hands.right, {instrument:'cusa',inserted:false,active:false,held:false});
  assert.deepEqual(targets.instruments.map(t => t.effect), ['aspirate','retract']);
  const unknown = practiceFieldTargets(integratedView());
  assert.equal(unknown.pools, null); assert.equal(unknown.bleeding, null); assert.equal(unknown.removalFieldRemovedMm3, null);
  assert.deepEqual(practiceSolverReading({stateId:'x',physics:{brain:{model:'tissueMechanicsV3',declaration:{revision:4},lastTick:{iterations:3,relativeResidual:1e-9}}}}),
    {stateId:'x',revision:4,iterations:3,relativeResidual:1e-9,acceptedIncrementFraction:null});
  assert.equal(practiceSolverReading({stateId:'x',physics:{}}), null);
});

test('vessel lumen in reach of the working centre, the clock, history length and the liquid held are published', async () => {
  const {practiceLumenNear} = await import('../src/practice-input.ts');
  const view = integratedView({metrics: {elapsedSeconds: 12.5}, history: [{}, {}], fluid: {'3': 1.5, '9': .5}});
  const t = practiceFieldTargets(view);
  assert.deepEqual(t.workCentreRasMm, [20, 20, 20], 'the declared tissue patch centre');
  assert.deepEqual(t.lumenNear.map(r => r.id), ['near'], 'opened and far paths are not offered');
  assert.equal(t.lumenNear[0].distanceMm, 1);
  assert.equal(t.elapsedSeconds, 12.5); assert.equal(t.historyLength, 2); assert.equal(t.fluidHeldMm3, 2);
  assert.equal(practiceLumenNear(view, null), null);
  assert.equal(practiceLumenNear({}, [0, 0, 0]), null, 'no lumen record is UNKNOWN, not an empty field');
  assert.strictEqual(practiceLumenNear(view, [20, 20, 20]), practiceLumenNear(view, [20, 20, 20]), 'computed once per record and centre');
  assert.equal(practiceFieldTargets({...view, holds: {left: {cells: [1, 2]}}}).hands.left.heldCells, 2);
});
