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
    const bound = {navigation:{observationIndex:0, imageRegion:{name:'earlier margin'}}, fieldInspection:field, mapping:{}};
    const view = {stateId:'verified-state', observations:[{kind:'navigation', imageRegion:{name:'hidden simulator truth'}}],
      operatorObservationV1:{stateId:'verified-state', decisionEvidence:bound, fieldInspection:field,
        navigation:{imageRegion:{name:'later position'}}}, navigationV1:{privilegedTruth:{note:'hidden simulator truth'}},
      resectionAssessmentV1:{decision:'stop', reason:'uncertain-margin', actionNumber:10,
        fieldObservationIndex:1, navigationObservationIndex:0, mappingObservationIndices:{}}};
    const show = props => renderToStaticMarkup(React.createElement(ResectionAssessmentPanel,
      {view, busy:false, aim:[0,0,0], onInspect:()=>{}, ...props}));
    const recorded = show({});
    for (const text of ['Stop resection', 'Uncertain tissue margin', 'UNKNOWN', 'earlier margin',
      'action 9', '1.5 mm³', 'obscured by mixed fluid', 'Blood fraction and deeper bleeding UNKNOWN']) {
      assert.ok(recorded.includes(text), text);
    }
    for (const text of ['later position', 'hidden simulator truth', 'Record decision', 'Assess resection margin']) {
      assert.ok(!recorded.includes(text), text);
    }
    const initial = {observations:[]};
    assert.equal(show({view:initial}), '');
    assert.match(show({view:initial, onRecord:()=>{}}), /Assess resection margin/);
    const stale = show({view:{...view,stateId:'different-boundary'}});
    assert.ok(stale.includes('Navigation reading UNKNOWN') && !stale.includes('earlier margin'));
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
      unknownFamilies:[],tracts:[],evidence:[{task:'naming',result:'no response',source:'synthetic fixture'}]};
    const hardware = show({view:{...view,operatorObservationV1:{...view.operatorObservationV1,
      decisionEvidence:{...bound,fieldInspection:covered,mapping:{cortical:supplied}}}}});
    for (const text of ['obscured by operative hardware','blocked 10 columns','result no response','source synthetic fixture'])
      assert.ok(hardware.includes(text), text);
  } finally {
    await server.close();
    await rm(cacheDir, {recursive:true, force:true});
  }
});
