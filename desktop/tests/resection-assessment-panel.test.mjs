import assert from 'node:assert/strict';
import {mkdtemp, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';

test('reopened decision displays the sampled site and reading available then', async () => {
  const cacheDir = await mkdtemp(path.join(os.tmpdir(), 'resection-assessment-'));
  const server = await createServer({root:fileURLToPath(new URL('../', import.meta.url)), cacheDir,
    logLevel:'error', optimizeDeps:{noDiscovery:true,include:[]},
    server:{middlewareMode:true, hmr:false, ws:false}, appType:'custom'});
  try {
    const {ResectionAssessmentPanel} = await server.ssrLoadModule('/src/ResectionAssessmentPanel.tsx');
    const sample = {elapsedSeconds:10, surfaceRasMm:null, centerObscured:true, visibleColumns:9, obscuredColumns:1, mixedFluidMm3:1.5};
    const field = {kind:'surface-fluid-inspection', actionNumber:9, radiusMm:3, sampleColumns:10,
      before:sample, after:{...sample, elapsedSeconds:12}};
    const pointer = {observationIndex:0, imageRegion:{name:'Skull estimate'}, reportedImageRasMm:[25.19,-8.21,70.17],
      distanceToPlannedTumourMm:8.2, registration:{declaredTargetErrorRmsMm:2}, shiftCompensation:'none: preoperative image only'};
    const bound = {navigation:pointer, fieldInspection:field, mapping:{}};
    const view = {stateId:'verified-state', observations:[{kind:'navigation', imageRegion:{name:'hidden simulator truth'}}],
      operatorObservationV1:{stateId:'verified-state', decisionEvidence:bound, fieldInspection:field,
        navigation:{...pointer,imageRegion:{name:'later position'},reportedImageRasMm:[32,11,5]}},
      navigationV1:{privilegedTruth:{note:'hidden simulator truth'}},
      resectionAssessmentV1:{decision:'stop', reason:'uncertain-margin', actionNumber:10,
        fieldObservationIndex:1, navigationObservationIndex:0, mappingObservationIndices:{}}};
    const show = props => renderToStaticMarkup(React.createElement(ResectionAssessmentPanel,
      {view, busy:false, aim:[0,0,0], onInspect:()=>{}, ...props}));
    const recorded = show({});
    for (const text of ['Stop resection', 'Uncertain tissue margin', 'UNKNOWN',
      'Last recorded pointer sample 1 · image label Skull estimate', 'sample stays fixed as the operative view moves',
      'Registered preoperative image RAS 25.2, -8.2, 70.2 mm',
      '8.2 mm to the nearest voxel centre in the preoperative tumour mask',
      'Assumed RMS registration error 2.0 mm', 'Brain shift uncompensated',
      'action 9', '1.5 mm³', 'obscured by mixed fluid', 'Blood fraction and deeper bleeding UNKNOWN']) {
      assert.ok(recorded.includes(text), text);
    }
    for (const text of ['later position', '32.0, 11.0, 5.0 mm', 'to the planned target',
      'hidden simulator truth', 'Record decision', 'Assess resection margin']) {
      assert.ok(!recorded.includes(text), text);
    }
    const initial = {observations:[]};
    assert.equal(show({view:initial}), '');
    assert.match(show({view:initial, onRecord:()=>{}}), /Assess resection margin/);
    const stale = show({view:{...view,stateId:'different-boundary'}});
    assert.ok(stale.includes('Navigation reading UNKNOWN') && !stale.includes('Skull estimate'));
    const legacy = show({view:{...view,operatorObservationV1:{...view.operatorObservationV1,
      decisionEvidence:{navigation:{observationIndex:0, imageRegion:null}, mapping:{}, fieldInspection:null}}}});
    const legacyEvidence = legacy.match(/Evidence at this decision<\/summary>([\s\S]*?)<\/details>/)?.[1];
    assert.ok(legacyEvidence);
    assert.match(legacyEvidence,/Last recorded pointer sample 1 · outside the preoperative image/);
    assert.match(legacyEvidence,/Registered preoperative image RAS UNKNOWN/);
    assert.match(legacyEvidence,/Distance to the preoperative tumour mask UNKNOWN/);
    assert.match(legacyEvidence,/Registration error UNKNOWN/);
    assert.match(legacyEvidence,/Brain shift compensation UNKNOWN/);
    assert.doesNotMatch(legacyEvidence,/NaN|\d\.\d s|action \d+/i);
    const site = {observationIndex:4,faceRasMm:[11.25,7.5,-2.],approachPose:{position:[11.25,7.5,45],quaternion:[1,0,0,0]}};
    const dressingView = {...view,operatorObservationV1:{...view.operatorObservationV1,dressingSite:site}};
    const controls = {onRecord:()=>{},dressing:{align:()=>{},place:()=>{},exterior:true}};
    const offered = show({view:dressingView,...controls});
    assert.match(offered,/Inspected surface · physical RAS 11.3, 7.5, -2.0 mm/);
    assert.match(offered,/Place retained haemostatic dressing/);
    assert.doesNotMatch(show({view:dressingView}),/Place retained haemostatic dressing/);
    assert.doesNotMatch(show({view:{...dressingView,stateId:'stale'},...controls}),/Place retained haemostatic dressing/);
    const unavailable = show({view:{...dressingView,operatorObservationV1:{...dressingView.operatorObservationV1,dressingSite:null}},...controls});
    assert.match(unavailable,/Inspect a visible tissue surface/);
    assert.match(unavailable,/<button disabled="">Place retained haemostatic dressing/);
    const counted = show({view:{...view,operatorObservationV1:{...view.operatorObservationV1,dressingSite:null,intendedRetainedHemostats:1}},...controls});
    assert.match(counted,/Haemostatic dressings intentionally retained · 1/);
    assert.doesNotMatch(counted,/Place retained haemostatic dressing/);
    const contactMarkup = flag => show({view:{...view,operatorObservationV1:{...view.operatorObservationV1,
      bipolarContact:{slot:'right',actionNumber:12,contactDetected:flag}}},onCheckContact:()=>{}});
    assert.match(contactMarkup(true),/Both electrodes contacted modeled tissue/);
    assert.match(contactMarkup(false),/Bilateral tissue contact unconfirmed/);
    assert.match(contactMarkup(false),/Check bipolar contact at zero power/);
    const covered = {...field,fieldOpticsRevision:2,after:{...sample,centerHardwareOccluded:true,hardwareOccludedColumns:10,
      mixedFluidMm3:null,visibleColumns:0,elapsedSeconds:12}};
    const supplied = {kind:'mapping',probe:'cortical',observationIndex:1,result:'supplied_evidence',parameters:{},
      imageAssociation:'unregistered',position:[15,15,15],unknownFamilies:[],tracts:[],
      evidence:[{task:'naming',result:'no response',source:'synthetic fixture'}]};
    const registered = {...supplied,probe:'subcortical',observationIndex:2,result:'unknown',evidence:[],
      imageAssociation:'registered-preoperative',position:[24.3,-9,68.7],unknownFamilies:['motor']};
    const hardware = show({view:{...view,operatorObservationV1:{...view.operatorObservationV1,
      decisionEvidence:{...bound,fieldInspection:covered,mapping:{cortical:supplied,subcortical:registered}}}}});
    for (const text of ['obscured by operative hardware','blocked 10 columns','result no response','source synthetic fixture',
      'subcortical stimulation, sample 3 · registered preoperative image site RAS 24.3, -9.0, 68.7 mm',
      'Patient functional response UNKNOWN','UNKNOWN for motor'])
      assert.ok(hardware.includes(text), text);
    assert.doesNotMatch(hardware,/15\.0, 15\.0, 15\.0 mm/);
  } finally {
    await server.close();
    await rm(cacheDir, {recursive:true, force:true});
  }
});
