import assert from 'node:assert/strict';
import test from 'node:test';
import {scenarioReadout,mappingText,latestNavigation,latestOperatorReading,observedSlots,bleedingSummary,practiceStatus} from '../operative-scenarios.ts';
import {mappingSites,woundEmitters,injuryMarkGrid,TissueMarks} from './operativeScenarioScene.ts';
import {bloodShare,fieldLiquidAppearance,SurgicalFieldResources} from './surgicalFieldOptics.ts';
import {nearestLayers,tipProximity,workingTip} from './tipProximity.ts';

const shape=[10,10,10],affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
const cell=(x,y,z)=>(x*shape[1]+y)*shape[2]+z;
const base=()=>({scene:{shape,affine,regions:[]},observations:[],metrics:{},slots:{},removed:[]});
const mapping=(result,families,extra={})=>({kind:'model-estimate',category:'mapping',probe:'subcortical',position:[4,4,4],result,parameters:{amplitudeMa:8},
  effectiveCurrentMa:8,estimatedReachMm:7.9,uncertaintyMm:1.37,families,unknownFamilies:[],
  tracts:[{id:'cst_left',regionName:'Corticospinal tract (tract)',family:'motor',estimatedDistanceMm:6.2}],...extra});

test('teaching audit accounts separately for assigned axial flow and wound discharge',()=>{
  const path={id:'path-4',sourcePathIndex:4,flowStatus:'assumed-research',hydraulicArcMm:[1,4],
    signedFlowMm3PerSecond:-.25,openPorts:[{modeledFlowMm3PerSecond:.2,generatedMm3:2}]};
  const view={...base(),vesselBleedingV1:{wounds:{},bloodLossMm3:3,rateMm3PerSecond:0},
    vesselLumenV1:{coverage:{boundPaths:2,sourcePaths:3,excludedPaths:1},segments:[
      path,{...path,id:'unassigned',flowStatus:'unknown',signedFlowMm3PerSecond:null,openPorts:[]}]}};
  assert.doesNotMatch(scenarioReadout(view).map(x=>x.text).join(' '),/downstream axial flow|wound outflow/);
  assert.equal(practiceStatus(view).bloodLoss,'');
  assert.deepEqual(scenarioReadout(view,null,true).filter(x=>x.key.startsWith('lumen-flow')).map(x=>x.text),
    ['Assumed pressure · path 4 · arc 1.0–4.0 mm · downstream axial flow -0.25 mm³/s · modeled wound outflow 0.2 mm³/s']);
  assert.equal(practiceStatus(view,undefined,true).bloodLoss,'loss 5.0 mm³');
  assert.equal(practiceStatus(view,undefined,true).urgent.text,'Modeled vessel outflow 0.2 mm³/s');
});

test('historical wound loss is retained while unsupported present outflow stays unknown',()=>{
  const lost={id:'path-lost',sourcePathIndex:4,continuity:'source-wall-support-removed',flowStatus:'unknown',hydraulicArcMm:[1,4],
    signedFlowMm3PerSecond:null,openPorts:[{modeledFlowMm3PerSecond:null,generatedMm3:2}]};
  const retained={id:'path-retained',sourcePathIndex:7,flowStatus:'assumed-research',hydraulicArcMm:[2,3],
    signedFlowMm3PerSecond:.3,openPorts:[{modeledFlowMm3PerSecond:.2,generatedMm3:1}]};
  const state=segments=>({...base(),vesselBleedingV1:{wounds:{},bloodLossMm3:3,rateMm3PerSecond:0},
    vesselLumenV1:{coverage:{boundPaths:2,sourcePaths:3,excludedPaths:1},segments}});
  const lostView=state([lost]);
  assert.deepEqual(scenarioReadout(lostView),scenarioReadout(state([retained])));
  assert.equal(practiceStatus(lostView).bloodLoss,'');
  assert.equal(practiceStatus(lostView).urgent,null);
  assert.equal(scenarioReadout(lostView,null,true).find(row=>row.key==='lumen-flow-path-lost').text,'Vessel path 4 · modeled wound outflow UNKNOWN');
  assert.equal(practiceStatus(lostView,undefined,true).bloodLoss,'loss 5.0 mm³');
  assert.equal(practiceStatus(lostView,undefined,true).urgent.text,'Modeled vessel outflow UNKNOWN');
  const mixed=state([lost,retained]);
  assert.equal(practiceStatus(mixed,undefined,true).bloodLoss,'loss 6.0 mm³');
  assert.equal(practiceStatus(mixed,undefined,true).urgent.text,'Known modeled vessel outflow 0.2 mm³/s · total UNKNOWN');
});

test('a timed surface observation shows change only from the two observed samples',()=>{
  const sample={elapsedSeconds:10,visibleColumns:27,centerObscured:false,mixedFluidMm3:2.58,hardwareOccludedColumns:1};
  const row={kind:'surface-fluid-inspection',actionNumber:377,radiusMm:3,sampleColumns:29,before:sample,
    after:{...sample,elapsedSeconds:30,mixedFluidMm3:3.41}};
  const text=()=>scenarioReadout({...base(),observations:[row]}).find(x=>x.key==='local-field').text;
  assert.match(text(),/2.58 → 3.41 mm³ in 20 s · 27\/29 surface columns visible · 1 blocked by hardware/);
  row.before={...sample,mixedFluidMm3:null};
  assert.doesNotMatch(text(),/→/);
});

test('operative vessel readout reports modeled coverage without revealing hidden cuts or assumed flow',()=>{
  const view={...base(),vesselLumenV1:{coverage:{boundPaths:70,sourcePaths:100,excludedPaths:30},segments:[
    {id:'hidden-wound',cut:{before:{segmentIndex:0,fraction:.4},after:{segmentIndex:0,fraction:.5}},
      flowStatus:'assumed-research',signedFlowMm3PerSecond:12.4,openPorts:[{cell:30}]}]}};
  assert.deepEqual(scenarioReadout(view).map(line=>line.text),[
    'Source vessel estimate · 70/100 fitted paths map to vessel cells · wall geometry UNKNOWN on 30 paths · patient flow UNKNOWN',
  ]);
  const removed={...view,vesselLumenV1:{...view.vesselLumenV1,segments:[
    {id:'lost',continuity:'source-wall-support-removed'},{id:'incomplete',continuity:'source-wall-support-incomplete'}]}};
  assert.deepEqual(scenarioReadout(removed),scenarioReadout(view));
  assert.match(scenarioReadout(removed,null,true).find(row=>row.key==='vessel-retained-coverage').text,/without support 1.*with partial support 1.*affected flow UNKNOWN/);
  assert.deepEqual(scenarioReadout(base()),[]);
});

test('mapping text says model estimate, names the tract and never calls no response safe',()=>{
  const response=mappingText(mapping('model_estimate_response',{motor:{result:'model_estimate_response',nearestTract:'cst_left',estimatedDistanceMm:6.2}}),true);
  assert.match(response,/^Model estimate at 8\.0 mA: motor response likely, CST within ~6\.2 mm \(±1\.4 mm\)$/);
  const silent=mappingText(mapping('model_estimate_no_response',{motor:{result:'model_estimate_no_response',nearestTract:'cst_left',estimatedDistanceMm:12}}),true);
  assert.match(silent,/no motor response/);assert.match(silent,/not evidence of safety/);assert.doesNotMatch(silent,/safe\b(?! ty)/);
  const unknown=mappingText(mapping('unknown',{motor:{result:'unknown',reason:'The scene declares no tract evidence for this function family.'}},{tracts:[]}),true);
  assert.equal(unknown,'UNKNOWN: no tract evidence');
  const outside=mappingText(mapping('unknown',{motor:{result:'unknown',reason:'The tip is outside declared tract coverage: no retained motor tract within 20 mm.'}}),true);
  assert.equal(outside,'UNKNOWN: tip outside the declared tract coverage');
});

test('navigation reads the latest screen reading and separates rehearsal truth',()=>{
  const view={...base(),observations:[{kind:'navigation',reportedImageRasMm:[1,2,3],imageRegion:{regionId:3,name:'Cortex',material:'soft_tissue'},distanceToPlannedTumourMm:14.25}],
    navigationV1:{privilegedTruth:{readings:[{tipRasMm:[1,2,1],registrationErrorMm:[0,0,2],navigationErrorMm:6.4,nearestTumourEdge:{discrepancyMm:4.1},trueDistanceToRemainingTumourMm:9.8}]}}};
  assert.equal(latestNavigation(view).index,1);
  const lines=scenarioReadout(view,null,true);
  assert.deepEqual(lines.map(l=>l.tone),['navigation','truth']);
  assert.equal(lines[0].text,'Navigation · image shows Cortex · 14.3 mm to nearest preoperative tumour voxel centre · uncompensated for shift');
  assert.equal(lines[1].text,'Rehearsal truth · navigation off 6.4 mm · tumour actually 9.8 mm away · edge moved 4.1 mm');
});

test('navigation names the engine tissue under the tip, apart from the preoperative image label, else UNKNOWN',()=>{
  const reading={kind:'navigation',reportedImageRasMm:[1,2,3],imageRegion:{regionId:4,name:'Skull cortical bone',material:'bone'},distanceToPlannedTumourMm:14.25};
  const view={...base(),stateId:'s',observations:[reading],
    navigationTipV1:{schema:'resectionlab.navigation-tip.v1',stateId:'s',reading:1,tissue:{name:'Cerebral cortex',material:'soft_tissue'},provenance:'p'}};
  assert.equal(scenarioReadout(view,null,true)[0].text,
    'Navigation · tip on Cerebral cortex · preoperative image at the reported position shows Skull cortical bone · 14.3 mm to nearest preoperative tumour voxel centre · uncompensated for shift');
  const unknown={...view,navigationTipV1:{...view.navigationTipV1,tissue:null}};
  assert.match(scenarioReadout(unknown,null,true)[0].text,/^Navigation · tip on UNKNOWN · /);
  // A packet of another state is not used.
  assert.match(scenarioReadout({...view,navigationTipV1:{...view.navigationTipV1,stateId:'old'}},null,true)[0].text,/^Navigation · image shows Skull cortical bone/);
});

test('brain shift, bleeding with kind UNKNOWN and injury lines',()=>{
  const view={...base(),
    brainShiftV1:{started:true,currentPeakMm:2.5,declaration:{peakSagMm:5,settlingSteps:6},state:{level:3,settlingSteps:6},plannedTargetRasMm:[0,0,0],shiftedTargetRasMm:[0,0,1.2]},
    vesselBleedingV1:{wounds:{a:{kind:'uncertain',sealFraction:0,lossMm3:400,rateMm3PerSecond:20,cells:[1]},b:{kind:'vein',sealFraction:0,lossMm3:100,rateMm3PerSecond:5,cells:[2]}},
      bloodLossMm3:500,lossByKindMm3:{},tumourOozeMm3:0,rateMm3PerSecond:25,depositedMm3:500},
    surgicalInjuryV1:{contused:[1,2],lacerated:[3],vesselInjured:[4],totalsMm3:{contused:2,lacerated:1,vessel:1},avulsions:0,eventCount:2,events:[{structures:['cst']}]}};
  const text=scenarioReadout(view,null,true).map(l=>l.text);
  assert.equal(text[0],'Brain shift scenario · peak 2.5 mm (settling to 5.0 mm) · target moved 1.2 mm');
  assert.equal(text[1],'Bleeding · 2 open wounds (1 venous, 1 kind UNKNOWN) · loss 0.50 mL · 1.5 mL/min · UNKNOWN kind bled at the arterial law (0.40 mL)');
  assert.match(text[2],/^Injury recorded · contused 2 mm³ · lacerated 1 mm³ · 1 vessel cells · cst$/);
  assert.equal(bleedingSummary(view.vesselBleedingV1).unknown,1);
  assert.deepEqual(scenarioReadout({...base(),brainShiftV1:{...view.brainShiftV1,started:false}},null,true).map(l=>l.text),['Brain shift scenario · begins at dural opening']);
});

test('teaching audit distinguishes slow tumour-bed ooze from sealed vascular wounds',()=>{
  const ooze={wounds:{},bloodLossMm3:9.957,tumourOozeMm3:9.957,rateMm3PerSecond:.055124,
    oozeCells:{3:[1,1,3,0,0,.4],5:[1,1,5,1,0,.3]}};
  const view={...base(),metrics:{elapsedSeconds:994},vesselBleedingV1:ooze};
  const line=v=>scenarioReadout(v,null,true).find(row=>row.key==='bleed').text;
  assert.equal(line(view),'Bleeding · modelled tumour-bed ooze · 1 active site · loss 10.0 mm³ · 0.0551 mm³/s');
  assert.equal(practiceStatus(view,undefined,true).urgent.text,'Bleeding 0.0551 mm³/s');
  assert.equal(scenarioReadout(view).some(row=>row.key==='bleed'),false);
  assert.equal(practiceStatus(view).urgent,null);
  const sealed={kind:'vein',sealFraction:1,rateMm3PerSecond:0,lossMm3:2};
  assert.match(line({...view,vesselBleedingV1:{...ooze,wounds:{v:sealed}}}),/vascular wounds sealed · modelled tumour-bed ooze/);
  assert.doesNotMatch(line({...view,vesselBleedingV1:{...ooze,rateMm3PerSecond:0,oozeCells:{}}}),/active site|sealed|mm³\/s/);
});

test('practice status is one line: clock, target removal, blood loss and the most urgent finding',()=>{
  const nav={observations:[{kind:'navigation',reportedImageRasMm:[1,2,3],imageRegion:null}],
    navigationV1:{privilegedTruth:{readings:[{tipRasMm:[1,2,1],registrationErrorMm:[0,0,2],navigationErrorMm:5.7}]}}};
  const bleeding={wounds:{a:{kind:'uncertain',sealFraction:0,lossMm3:1500,rateMm3PerSecond:76,cells:[1]}},bloodLossMm3:1500,lossByKindMm3:{},tumourOozeMm3:0,rateMm3PerSecond:76,depositedMm3:0};
  const injury={contused:[],lacerated:[3],vesselInjured:[],totalsMm3:{contused:0,lacerated:141,vessel:0},avulsions:0,eventCount:1,events:[{structures:['Artery','Cortex']}]};
  const view={...base(),...nav,metrics:{elapsedSeconds:908.5},originalTargetResidualMm3:10272,vesselBleedingV1:bleeding,surgicalInjuryV1:injury};
  assert.deepEqual(practiceStatus(view,13696,true),{elapsed:'15:08',removed:'25% of target',bloodLoss:'loss 1.5 mL',
    urgent:{tone:'bleeding',text:'Bleeding 4.6 mL/min',detail:'1 open · kind UNKNOWN'}});
  const sealed={...bleeding,wounds:{a:{...bleeding.wounds.a,sealFraction:1}},rateMm3PerSecond:0};
  assert.deepEqual(practiceStatus({...view,vesselBleedingV1:sealed},13696,true).urgent,{tone:'injury',text:'Injury · lacerated 141 mm³',detail:'Artery +1'});
  assert.deepEqual(practiceStatus({...view,vesselBleedingV1:sealed,surgicalInjuryV1:undefined},13696,true).urgent,{tone:'navigation',text:'Rehearsal truth · navigation off 5.7 mm'});
  const bare=practiceStatus({...base(),metrics:{}},null,true);
  assert.deepEqual(bare,{elapsed:'time unknown',removed:'target removal unknown',bloodLoss:'blood loss not modelled',urgent:null});
});

test('the C++ world says from its own ledger when a vessel bleeds, holds or is sealed',()=>{
  // woundsV1 rows: column 3 outflow mm³/s, column 8 sealed
  const wounds=(...rows)=>({width:12,keys:rows.map((_,i)=>i+1),rows:Float64Array.from(rows.flatMap(([flow,sealed])=>[0,0,0,flow,.2,70,0,0,sealed,0,0,1]))});
  const fluidLedgerV1={width:12,keys:[0],rows:Float64Array.from([0,20,893.3,0,732.9,180.4,160.4,20,0,0,0,0])};
  const view={...base(),nativeWorldV1:{},fluidLedgerV1,woundsV1:wounds([77.2,0])};
  const bleeding={flowing:true,text:'A vessel is open and bleeding, modelled 77\u00a0mm³/s · 893\u00a0mm³ bled, 160\u00a0mm³ in the field'};
  assert.deepEqual(practiceStatus(view).vessel,bleeding);
  assert.equal(practiceStatus(view,undefined,true).bloodLoss,'loss 0.89 mL');
  assert.deepEqual(practiceStatus({...view,woundsV1:wounds([0,1],[77.2,0])}).vessel,bleeding);
  assert.deepEqual(practiceStatus({...view,woundsV1:wounds([0,0],[0,1])}).vessel,{flowing:false,text:'A cut vessel is open · no flow now'});
  assert.deepEqual(practiceStatus({...view,woundsV1:wounds([0,1])},undefined,true).vessel,{flowing:false,text:'The cut vessel is sealed'});
  assert.equal(practiceStatus({...view,woundsV1:undefined}).vessel,undefined);
  // a Python episode keeps its own wording
  assert.equal(practiceStatus({...view,nativeWorldV1:undefined},undefined,true).bloodLoss,'blood loss not modelled');
});

test('mapping sites and wound emitters come from the view',()=>{
  const view={...base(),observations:[mapping('unknown',{}),mapping('model_estimate_response',{})],
    vesselBleedingV1:{wounds:{a:{id:'a',kind:'artery',sealFraction:.2,cells:[cell(1,1,1),cell(3,1,1)],rateMm3PerSecond:3,calibreMm:1.4},
      s:{id:'s',kind:'vein',sealFraction:1,cells:[cell(5,5,5)]}}}};
  const sites=mappingSites(view);
  assert.deepEqual(sites.map(s=>[s.result,s.latest,s.reachMm]),[['unknown',false,null],['model_estimate_response',true,7.9]]);
  const wounds=woundEmitters(view,p=>[p[0],p[1],p[2]-1]);
  assert.equal(wounds.length,1);assert.deepEqual(wounds[0].position,[2,1,0]);assert.equal(wounds[0].arterial,true);
});

test('mapping markers require a registered image position and a sensed contact when declared',()=>{
  const rows=[
    mapping('unknown',{}, {position:[7,5,4],contactDetected:true}),
    mapping('unknown',{}, {position:[6,5,4],contactDetected:false}),
    mapping('unknown',{}, {position:null,contactDetected:true,imageAssociation:'unregistered'}),
  ];
  assert.deepEqual(mappingSites({...base(),observations:rows}).map(s=>s.position),[[7,5,4]]);
});

test('pooled blood occludes once it dominates the retained fluid',()=>{
  const view={...base(),metrics:{fluidAddedMm3:100},vesselBleedingV1:{depositedMm3:80}};
  assert.equal(bloodShare(view),.8);
  assert.equal(fieldLiquidAppearance(.8).opaque,true);assert.equal(fieldLiquidAppearance(.8).opacity,1);
  assert.equal(fieldLiquidAppearance(.2).opaque,false);
  assert.equal(bloodShare({...view,vesselBleedingV1:undefined}),0);
});

test('remote bleeding cannot tint an unchanged local fluid pool in the operator field',()=>{
  const view={...base(),stateId:'bed',operativeExposureV1:{},fluid:{14:1.2,40:.1},metrics:{fluidAddedMm3:100},vesselBleedingV1:{depositedMm3:0}};
  const field=new SurgicalFieldResources();
  try {
    const pool=()=>field.retained.group.getObjectByName('field:fluid');
    field.update(view);
    const local=pool(),color=local.material.color.getHex();
    const alpha=local.geometry.getAttribute('color');
    assert.equal(alpha.getW(0),1);
    assert.ok(alpha.getW(1)<.5);
    const elsewhere={...view,stateId:'other site',vesselBleedingV1:{depositedMm3:80}};
    field.update(elsewhere);
    assert.equal(pool(),local);
    assert.equal(pool().material.color.getHex(),color);
    assert.equal(pool().material.transparent,true);
    field.update(elsewhere,undefined,true);
    assert.notEqual(pool().material.color.getHex(),color);
    assert.equal(pool().material.opacity,1);
    field.update(elsewhere);
    assert.equal(pool().material.color.getHex(),color);
  } finally {field.clear()}
});

test('certified modeled blood tints only the existing depth-tested liquid at its own accepted state',()=>{
  const view={...base(),scene:{...base().scene,sceneId:'scene'},stateId:'state',operativeExposureV1:{},
    fluid:{[cell(3,3,3)]:.08,[cell(3,4,3)]:.5,[cell(7,7,7)]:.25}};
  const field=new SurgicalFieldResources();
  const visual=()=>field.retained.group.children.map(mesh=>({
    name:mesh.name,color:mesh.material.color.getHex(),transparent:mesh.material.transparent,
    depthTest:mesh.material.depthTest,depthWrite:mesh.material.depthWrite,
    alphaAndTint:Array.from(mesh.geometry.getAttribute('color').array),
    positions:Array.from(mesh.geometry.getAttribute('position').array),
    matrices:mesh.isInstancedMesh?Array.from(mesh.instanceMatrix.array):null,
  }));
  try {
    field.update(view);
    const neutral=visual(), evidence={revision:1,sceneId:'scene',stateId:'state',source:'modeled-blood'};
    for (const trial of [{...evidence,stateId:'previous'},{...evidence,sceneId:'other'},
                         {...evidence,revision:2},{...evidence,source:null}]){
      field.update({...view,fieldCompositionV1:trial});
      assert.deepEqual(visual(),neutral);
    }
    field.update({...view,fieldCompositionV1:evidence});
    assert.equal(field.retained.group.userData.fieldSummary.fluidOrigin,'modeled blood only');
    assert(neutral.every(mesh=>mesh.depthTest));
    assert.deepEqual(visual(),neutral.map(mesh=>({...mesh,color:0x7e1f1a})));
    field.update({...view,stateId:'after rinse',fieldCompositionV1:evidence});
    assert.deepEqual(visual(),neutral);
  } finally {field.clear()}
});

test('bed ooze stays on active, emitting physical faces and ceases when sealed',async()=>{
  const THREE=await import('three');
  const {OperativeScenarioScene,OOZE_LIFT_MM}=await import('./operativeScenarioScene.ts');
  const scene=new OperativeScenarioScene(),matrix=new THREE.Matrix4();
  const source=cell(4,4,4),row=[2,1,cell(5,4,4),0,0,.001];
  const set=(entry)=>scene.update({...base(),vesselBleedingV1:{wounds:{},oozeCells:{[source]:entry}}},affine,new Map());
  try {
    set(row);
    const film=scene.group.getObjectByName('scenario:active-bed-ooze');
    assert.equal(film.count,1);
    // A welling bead of dark, opaque, wet venous blood standing just proud of the emitting face.
    assert.equal(film.material.roughness,.18);
    assert.equal(film.material.emissive.getHex(),0);
    assert.equal(film.material.transparent,false);
    assert.equal(film.material.depthTest,true);
    assert.ok(film.material.color.r>2*film.material.color.g);
    film.getMatrixAt(0,matrix);
    const at=new THREE.Vector3().setFromMatrixPosition(matrix).toArray();
    assert.ok(Math.abs(at[0]-4.5-OOZE_LIFT_MM)<1e-6&&Math.abs(at[1]-4)<1e-6&&Math.abs(at[2]-4)<1e-6,String(at));
    scene.update({...base(),vesselBleedingV1:{wounds:{},oozeCells:{[source]:row},oozeSourceRasMm:{[source]:[6,4,4]}}},affine,new Map());
    scene.group.getObjectByName('scenario:active-bed-ooze').getMatrixAt(0,matrix);
    const moved=new THREE.Vector3().setFromMatrixPosition(matrix).toArray();
    assert.ok(Math.abs(moved[0]-6.5-OOZE_LIFT_MM)<1e-6&&Math.abs(moved[1]-4)<1e-6&&Math.abs(moved[2]-4)<1e-6,String(moved));
    set([2,1,cell(5,4,4),1,0,.001]);assert.equal(scene.group.getObjectByName('scenario:active-bed-ooze'),undefined);
    set([2,1,cell(5,4,4),0,0,0]);assert.equal(scene.group.getObjectByName('scenario:active-bed-ooze'),undefined);
  } finally {scene.dispose()}
});

test('operator source cues write depth before the overlying mixed-fluid layer',async()=>{
  const {OperativeScenarioScene}=await import('./operativeScenarioScene.ts');
  const field=new SurgicalFieldResources(),scene=new OperativeScenarioScene();
  const source=cell(2,2,1),over=cell(2,2,3);
  const view={...base(),stateId:'covered-wall',fluid:{[over]:1},operativeExposureV1:{},
    vesselBleedingV1:{oozeCells:{[source]:[32,1,source,0,0,.1]},wounds:{
      a:{id:'a',kind:'artery',sealFraction:0,cells:[source],rateMm3PerSecond:1},
      v:{id:'v',kind:'vein',sealFraction:0,cells:[source],rateMm3PerSecond:1}}}};
  try {
    field.update(view);scene.update(view,affine,new Map());
    const fluid=field.retained.group.getObjectByName('field:fluid');
    assert.equal(fluid.geometry.getAttribute('color').getW(0),1);
    for (const name of ['scenario:wound-arterial','scenario:wound-venous','scenario:active-bed-ooze']) {
      const source=scene.group.getObjectByName(name);
      assert.ok(source.renderOrder<fluid.renderOrder);
      assert.equal(source.material.depthWrite,true);
      assert.equal(source.material.depthTest,true);
    }
  } finally {scene.dispose();field.clear();}
});

test('injury marks cover contused and lacerated cells on the source grid',()=>{
  const grid=injuryMarkGrid({contused:[cell(4,4,4)],lacerated:[cell(5,4,4)]},shape);
  const at=(x,y,z,c)=>grid.data[(((x-grid.origin[0])*grid.size[1]+(y-grid.origin[1]))*grid.size[2]+(z-grid.origin[2]))*4+c];
  assert.equal(at(4,4,4,0),255);assert.equal(at(5,4,4,1),255);assert.equal(at(4,4,4,1),0);
  assert.equal(injuryMarkGrid({contused:[],lacerated:[]},shape),null);
});

test('injury marks follow accepted occupancy after removal and history seeks', () => {
  const contused = [cell(3,4,4), cell(4,4,4), cell(5,4,4)];
  const lacerated = [cell(6,4,4), cell(7,4,4)];
  const marks = new TissueMarks();
  marks.update({contused, lacerated}, shape, [contused[0], lacerated[0]]);
  const first = marks.uniforms.uMarks.value;
  const firstGrid = injuryMarkGrid({contused:contused.slice(1), lacerated:lacerated.slice(0,1)}, shape);
  assert.deepEqual(first.image.data, firstGrid.data);
  // The visible marks still end at the same index and have the same count after the seek.
  marks.update({contused, lacerated}, shape, [contused[1], lacerated[0]]);
  assert.notEqual(marks.uniforms.uMarks.value, first);
  const nextGrid = injuryMarkGrid({contused:[contused[0], contused[2]], lacerated:lacerated.slice(0,1)}, shape);
  assert.deepEqual(marks.uniforms.uMarks.value.image.data, nextGrid.data);
  marks.update({contused, lacerated:[]}, shape, contused);
  assert.equal(marks.uniforms.uMarksOn.value, false);
  assert.equal(marks.uniforms.uMarks.value, null);
});

test('tip proximity uses the working tip, skips removed cells and carries the tip into the source frame',()=>{
  const tract=new Uint8Array(1000),vessel=new Uint8Array(1000);tract[cell(5,5,8)]=1;vessel[cell(5,5,2)]=1;vessel[cell(5,5,4)]=1;
  const layers=[{name:'Corticospinal tract (tract)',mask:tract,group:'tract'},{name:'Artery',mask:vessel,group:'vessel'}];
  const slots={left:{instrument:'cusa',position:[5,5,5],inserted:false},right:{instrument:'bipolar_forceps',position:[5,5,5],inserted:true}};
  assert.equal(workingTip(slots,'left').slot,'right');
  const near=tipProximity(slots,'left',layers,shape,affine,{removed:new Set([cell(5,5,4)])});
  assert.deepEqual([near.tract,near.vessel],[{name:'Corticospinal tract',distanceMm:3},{name:'Artery',distanceMm:3}]);
  const shifted=tipProximity(slots,'right',layers,shape,affine,{toSource:p=>[p[0],p[1],p[2]+2]});
  assert.equal(shifted.tract.distanceMm,1);
  assert.deepEqual(nearestLayers([5,5,5],layers,shape,affine,.5),[]);
});

test('target contour follows the target seen along the opening axis',async()=>{
  const {targetContour}=await import('./operativeScenarioScene.ts');
  const points=[];
  for(let i=0;i<4000;i++){const t=Math.acos(1-2*((i+.5)/4000)),f=Math.PI*(1+Math.sqrt(5))*i;
    points.push(5+3*Math.sin(t)*Math.cos(f),5+3*Math.sin(t)*Math.sin(f),5+3*Math.cos(t));}
  const contour=targetContour([new Float32Array(points)],affine,[0,0,1]);
  for(const p of contour.loop){assert.ok(Math.abs(Math.hypot(p[0]-5,p[1]-5)-3)<.15);assert.ok(Math.abs(p[2]-2)<.01);}
  assert.equal(contour.extremes.length,72);
});

test('operator view is invariant to latent wounds, residual, shifted target and navigation truth',()=>{
  const readings=[{kind:'navigation',reportedImageRasMm:[1,2,3],imageRegion:{name:'Cortex'},distanceToPlannedTumourMm:14},
    mapping('model_estimate_response',{motor:{result:'model_estimate_response',nearestTract:'cst_left',estimatedDistanceMm:6.2}}),
    {kind:'surface-fluid-inspection',actionNumber:8,radiusMm:4,sampleColumns:12,
      after:{elapsedSeconds:30,centerObscured:true,visibleColumns:8,mixedFluidMm3:3.5}}];
  const clean={...base(),metrics:{elapsedSeconds:30},observations:readings};
  const latent={...clean,originalTargetResidualMm3:123,
    vesselBleedingV1:{wounds:{a:{kind:'uncertain',sealFraction:0,lossMm3:500,cells:[3]}},bloodLossMm3:500,rateMm3PerSecond:20},
    navigationV1:{privilegedTruth:{readings:[{navigationErrorMm:98,trueDistanceToRemainingTumourMm:97}]}},
    brainShiftV1:{started:true,currentPeakMm:3,declaration:{settlingSteps:6},state:{level:6,settlingSteps:6},
      plannedTargetRasMm:[0,0,0],shiftedTargetRasMm:[0,1,2]}};
  const near={instrument:'cusa',tract:{name:'Hidden CST',distanceMm:1},searchMm:20,vessel:null};
  assert.deepEqual(scenarioReadout(latent,near),scenarioReadout(clean));
  assert.deepEqual(practiceStatus(latent,300),practiceStatus(clean));
  assert.equal(latestNavigation(latent).truth,null);
  assert.match(scenarioReadout(latent).map(l=>l.text).join(' '),/UNKNOWN.*3.5 mm³ visible mixed fluid.*centre obscured/);
  assert.match(scenarioReadout(latent,near,true).map(l=>l.text).join(' '),/navigation off 98.0 mm/);
});

test('the ordinary HUD reports only the accepted passive contact at the installed state',()=>{
  const view={...base(),stateId:'current',surgicalInjuryV1:{eventCount:35,totalsMm3:{lacerated:100},events:[]}};
  const status=outcome=>practiceStatus(view,undefined,false,outcome).urgent;
  const receipt={stateId:'current',status:'accepted',passiveContact:{slot:'right',parts:['tip']}};
  assert.deepEqual(status(receipt),{tone:'contact',text:'Tip contacted tissue'});
  assert.equal(status({...receipt,passiveContact:{slot:'right',parts:['shaft']}}).text,'Shaft contacted tissue');
  assert.equal(status({...receipt,passiveContact:{slot:'right',parts:['shaft','tip']}}).text,'Tip and shaft contacted tissue');
  for(const stale of [null,{...receipt,stateId:'old'},{...receipt,status:'partial'},{...receipt,status:'rejected'},
    {...receipt,passiveContact:undefined,events:[{kind:'contusion',mechanism:'blunt',cells:123}]}]){
    assert.equal(status(stale),null);
  }
  assert.equal(practiceStatus(base(),undefined,false,{...receipt,stateId:undefined}).urgent,null);
  assert.equal(practiceStatus(view,undefined,true,receipt).urgent.text,'Injury · lacerated 100 mm³');
});

test('inactive CUSA proximity preserves the hardware distinction and selected hand',()=>{
  const view={...base(),stateId:'shown',cusaPassiveContactModel:{revision:1},slots:{right:{instrument:'cusa'}}};
  const outcome={status:'accepted',stateId:'shown',passiveContact:{slot:'right',parts:[],cusaEffectProximity:true}};
  const shown=(hand='right',result=outcome,state=view)=>practiceStatus(state,undefined,false,result,hand).urgent;
  assert.deepEqual(shown(),{tone:'contact',text:'Inactive CUSA effect range near tissue',cusaEffectProximity:true});
  assert.equal(shown('left'),null);
  assert.equal(shown('right',{...outcome,stateId:'other'}),null);
  assert.equal(shown('right',{...outcome,stateId:undefined},{...view,stateId:undefined}),null);
  assert.equal(shown('right',outcome,{...view,cusaPassiveContactModel:{revision:0}}),null);
  assert.deepEqual(shown('right',{...outcome,passiveContact:{...outcome.passiveContact,parts:['shaft']}}),{
    tone:'contact',text:'Shaft contacted tissue',detail:'Inactive CUSA effect range near tissue',cusaEffectProximity:true});
  assert.deepEqual(shown('right',{...outcome,passiveContact:{slot:'right',parts:['tip']}}),{
    tone:'contact',text:'Inactive CUSA contact guard engaged'});
});

test('only registered preoperative tract estimates accompany an unknown patient response',()=>{
  const sample=mapping('unknown',{}, {imageAssociation:'registered-preoperative'});
  assert.match(mappingText(sample),/functional response UNKNOWN.*preoperative Corticospinal tract.*6.2 mm/);
  assert.equal(mappingText({...sample,imageAssociation:'unregistered'}),'Patient functional response UNKNOWN');
});

test('the episode hand readout uses only hand state published in POSE',()=>{
  const view={...base(),stateId:'episode:practice:12',operativeExposureV1:{},
    slots:{left:{instrument:'retractor',active:true,inserted:true},
      right:{instrument:'cusa',active:false,inserted:false,grip:[1],parameters:{rpm:500}}},
    operatorObservationV1:{stateId:'previous',slots:{right:{instrument:'drill',active:true,inserted:true}}},
    episodeDisplay:{hands:{right:{contact:null}}}};
  assert.deepEqual(observedSlots(view),{right:{instrument:'cusa',active:false,inserted:false}});
  assert.deepEqual(observedSlots({...view,episodeDisplay:{hands:{}}}),{});
  assert.deepEqual(observedSlots(view,true),view.slots);
});

test('episode teaching audit labels the checkpoint removal and injury',()=>{
  const view={...base(),originalTargetResidualMm3:15,episodeDisplay:{elapsedSeconds:2,
    stale:['originalTargetResidualMm3','surgicalInjuryV1']},
    surgicalInjuryV1:{eventCount:1,events:[{structures:['tissue']}],totalsMm3:{lacerated:2,contused:0},vesselInjured:[]}};
  const status=practiceStatus(view,20,true);
  assert.match(status.removed,/at checkpoint/);
  assert.match(status.urgent.text,/at checkpoint/);
  assert.match(scenarioReadout(view,null,true).find(line=>line.key==='injury').text,/at checkpoint/);
});

test('host rehearsal reads only the state-bound operator projection, including missing readings',()=>{
  const rawNav={kind:'navigation',reportedImageRasMm:[9,9,9],imageRegion:{name:'Private'},distanceToPlannedTumourMm:99};
  const rawMap=mapping('model_estimate_response',{}, {imageAssociation:'registered-preoperative'});
  const rawField={kind:'surface-fluid-inspection',actionNumber:9,radiusMm:99,sampleColumns:1,after:{mixedFluidMm3:99}};
  const baseView={...base(),stateId:'displayed',operativeExposureV1:{},observations:[rawNav,rawMap,rawField],
    slots:{left:{instrument:'drill',active:true}},metrics:{elapsedSeconds:99}};
  const empty={stateId:'displayed',elapsedSeconds:33,slots:{right:{instrument:'pointer',active:false}},
    navigation:null,mapping:{},fieldInspection:null};
  for(const operatorObservationV1 of [undefined,null,{...empty,stateId:'previous'},empty]){
    const v={...baseView,operatorObservationV1};
    assert.deepEqual(scenarioReadout(v),[]);
    assert.equal(latestNavigation(v),null);
    assert.equal(latestOperatorReading(v),null);
    assert.equal(practiceStatus(v).elapsed,operatorObservationV1===empty?'0:33':'time unknown');
    assert.deepEqual(observedSlots(v),operatorObservationV1===empty?empty.slots:{});
  }
  const cortical={...rawMap,result:'unknown',probe:'cortical',observationIndex:1,tracts:[]};
  const subcortical={...cortical,probe:'subcortical',observationIndex:4,tracts:[{regionName:'Arcuate',estimatedDistanceMm:5}]};
  const nav={...rawNav,reportedImageRasMm:[1,2,3],observationIndex:3,imageRegion:{name:'Reported'},registration:{declaredTargetErrorRmsMm:1.5}};
  const field={...rawField,observationIndex:2,radiusMm:4,actionNumber:6,after:{mixedFluidMm3:2,centerObscured:false,visibleColumns:1}};
  const v={...baseView,operatorObservationV1:{...empty,navigation:nav,mapping:{subcortical,cortical},fieldInspection:field}};
  const lines=scenarioReadout(v);
  assert.deepEqual(latestNavigation(v).reading.reportedImageRasMm,[1,2,3]);
  assert.deepEqual(latestOperatorReading(v),subcortical);
  assert.match(lines.find(l=>l.key==='nav').text,/Reported.*registration RMS 1.5 mm/);
  assert.match(lines.find(l=>l.key==='map').text,/functional response UNKNOWN.*Arcuate 5.0 mm/);
  assert.match(lines.find(l=>l.key==='local-field').text,/action 6.*4 mm radius.*2.0 mm³ visible mixed fluid/);
  field.sameSightlineDepth={priorActionNumber:3,deeperMm:9};
  assert.match(scenarioReadout(v).find(l=>l.key==='local-field').text,/axial surface 9.0 mm deeper than at action 3 \(includes tissue motion\)/);
  assert.doesNotMatch(scenarioReadout(v,null,true).find(l=>l.key==='local-field').text,/axial surface/);
  field.sameSightlineDepth.deeperMm=-1;
  assert.match(scenarioReadout(v).find(l=>l.key==='local-field').text,/1.0 mm shallower/);
  field.before={...field.after,mixedFluidMm3:1,elapsedSeconds:0,assessableColumns:[[2,3,9]]};
  field.after={...field.after,elapsedSeconds:20,assessableColumns:[[3,2,9]]};
  const changed=scenarioReadout(v).find(l=>l.key==='local-field').text;
  assert.match(changed,/2.0 mm³ visible mixed fluid at the final observation · measured area changed/);
  assert.doesNotMatch(changed,/→/);
  field.after.assessableColumns=[[2,3,null]];
  assert.match(scenarioReadout(v).find(l=>l.key==='local-field').text,/1 → 2 mm³ in 20 s/);
  assert.match(scenarioReadout(v,null,true).find(l=>l.key==='nav').text,/Private/);
});

test('suction grip feedback uses only the displayed operator observation and distinguishes the release boundary',()=>{
  const stateId='boundary';
  const view={...base(),stateId,operativeExposureV1:{},holds:{left:{cells:[8263]}},
    history:[{events:[{kind:'suction_hold_released',slot:'left',loadN:38}]}]};
  const operatorObservationV1={stateId,navigation:null,mapping:{},fieldInspection:null};
  const line=(grip,observedState=stateId)=>scenarioReadout({...view,operatorObservationV1:{
    ...operatorObservationV1,stateId:observedState,suctionGrip:{left:grip}}}).find(item=>item.tone==='suction');
  assert.equal(scenarioReadout(view).find(item=>item.tone==='suction'),undefined);
  assert.equal(line({engaged:true},'old-state'),undefined);
  assert.equal(line({engaged:true}).text,'Simulated left suction · grip engaged at this state');
  const release=line({engaged:false,release:{reason:'hold-force-exceeded',actionNumber:356,elapsedSeconds:341.24}});
  assert.equal(release.text,'Simulated left suction · grip released under load · action 356 at 341.2 s');
  assert.equal(line({engaged:false,release:{reason:'vacuum-off',actionNumber:357,elapsedSeconds:342}}).text,
    'Simulated left suction · grip released with vacuum off · action 357 at 342.0 s');
  assert.equal(line({engaged:false,release:{reason:'support-removed',actionNumber:358,elapsedSeconds:342.1}}).text,
    'Simulated left suction · grip released after supporting tissue was removed · action 358 at 342.1 s');
  assert.equal(line({engaged:false}).text,'Simulated left suction · no grip at this state');
  const cutWall={...view,physics:{brain:{declaration:{frazierContactRevision:1}}}};
  const cutWallLines=scenarioReadout({...cutWall,operatorObservationV1:{...operatorObservationV1,suctionGrip:{left:{engaged:false}}}});
  assert.equal(cutWallLines.find(item=>item.tone==='suction').text,
    'Simulated left cut-wall suction · no grip at this state · grip requires supported, edited tissue');
  assert.equal(scenarioReadout(cutWall).find(item=>item.tone==='suction'),undefined);
});

test('teaching contours and probe tags disappear when returning to operator view while brain deformation persists',async()=>{
  const {readFileSync}=await import('node:fs');
  const THREE=await import('three');
  const {OperativeScenarioScene}=await import('./operativeScenarioScene.ts');
  const shifted=JSON.parse(readFileSync(new URL('./fixtures/brain-shift-generated.json',import.meta.url)));
  const targetId=shifted.view.display.regionIds[0];
  const view={...base(),scene:{...base().scene,regions:[{name:'target',id:targetId,target:true}]},
    brainShiftV1:shifted.view,observations:[mapping('unknown',{})],
    vesselBleedingV1:{wounds:{a:{id:'a',kind:'artery',sealFraction:0,cells:[cell(1,1,1)],rateMm3PerSecond:4}}}};
  const mesh=new THREE.Mesh(new THREE.SphereGeometry(3,96,48),new THREE.MeshStandardMaterial());
  const surfaces=new Map([['target',mesh]]);
  const scene=new OperativeScenarioScene();
  try {
    for(const audit of [false,true,false]){
      scene.update(view,shifted.affine,surfaces,audit);
      assert.equal(scene.shifts('target'),true);
      assert.equal(!!scene.group.getObjectByName('scenario:shifted-target-outline'),audit);
      assert.equal(!!scene.group.getObjectByName('scenario:planned-target-outline'),audit);
      assert.equal(!!scene.group.getObjectByName('scenario:mapping-site'),audit);
      assert.equal(scene.group.getObjectByName('scenario:wound-arterial').material.depthTest,!audit);
    }
  } finally {scene.dispose();mesh.geometry.dispose();mesh.material.dispose();}
});
