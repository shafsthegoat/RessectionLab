'use strict';

// electron record-surgical-walkthrough.cjs CASE EMPTY_OUTPUT SHOT_PLAN.json
// The ordinary Export observed replay component makes every native seek.
// Only its media sink is replaced to capture a widescreen, chaptered film.
const assert=require('node:assert/strict');
const {createHash,randomUUID}=require('node:crypto');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {app,dialog,ipcMain,nativeImage}=require('electron');
const {displayedDecisionPanel,fieldHudLayout,observeStudyFrame}=require('./study-engine-recording.cjs');
const {inputScript}=require('./verify-eden-planning-helpers.cjs');
const {nativeWallMotionReceipt,matchedNativeWallReceipt,nativeWallReviewReceipt}=require('./native-wall-recording.cjs');
const cameraMath=import('./walkthrough-camera.mjs');
const repo=path.resolve(__dirname,'../..');
const caseFile=fs.realpathSync(process.argv[2]);
const output=path.resolve(process.argv[3]);
const planFile=fs.realpathSync(process.argv[4]);
const plan=JSON.parse(fs.readFileSync(planFile,'utf8'));
const sweep=plan.pairedMicroscopeSweep;
if(sweep){
  assert(!plan.reviewBoundaries&&!plan.manualFieldCheck,'The optical sweep belongs to a replay film');
  assert([sweep.before?.action,sweep.after?.action].every(n=>Number.isSafeInteger(n)&&n>0)&&sweep.before.action<sweep.after.action);
  assert(sweep.focusRasMm?.length===3&&sweep.focusRasMm.every(Number.isFinite));
}
// Shot plans use one-based action numbers; the native replay cursor uses zero-based positions.
const excerpts=plan.captureActions?.map(n=>n-1);
if(excerpts){
  assert(!plan.reviewBoundaries&&plan.sourceFileSha256&&plan.branchId&&Array.isArray(plan.actions));
  assert(excerpts.length>0&&excerpts.every((n,i)=>Number.isSafeInteger(n)&&n>=0&&n<plan.actions.length&&
    (i===0||n>excerpts[i-1])),'Choose ordered, distinct recorded actions for the film');
}
const recordNativeWalls=!!(plan.matchedAnatomy||plan.reviewNativeWalls);
if(!Array.isArray(plan.chapters)||!plan.chapters.length||!plan.caseHash)throw Error('A source-bound shot plan is required');
const parent=fs.realpathSync(path.dirname(output));
const localEvidence=fs.realpathSync(path.join(repo,'testcases/outputs'));
if(parent!==localEvidence&&!parent.startsWith(localEvidence+path.sep)){
  let external=parent;
  while(!fs.existsSync(path.join(external,'.ressectionlab-data-root.json'))&&path.dirname(external)!==external)
    external=path.dirname(external);
  const qc=path.join(external,'qc');
  assert(parent===qc||parent.startsWith(qc+path.sep),'Choose an ignored test output or verified external QC directory.');
  execFileSync(path.join(repo,'.venv/bin/python'),['-c',
    'from resectionlab.data_root import checked_root; import sys; checked_root(sys.argv[1])',external],{cwd:repo});
}
assert(!fs.existsSync(output),'Choose a fresh output directory');
fs.mkdirSync(output);
const digest=data=>createHash('sha256').update(data).digest('hex');
const report={caseFile,sourceFileSha256:digest(fs.readFileSync(caseFile)),plan,chapters:plan.chapters,frames:[],
  rendererAsset:null,windowEverVisible:false,mode:'Offline capture of accepted native observations by the production replay exporter'};
if(plan.sourceFileSha256)assert.equal(report.sourceFileSha256,plan.sourceFileSha256,'Shot plan requires its recorded source file');
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'rslab-walkthrough-'));
app.setPath('userData',profile);
if(process.platform==='darwin')app.setActivationPolicy('accessory');
process.argv.push('--case',caseFile,'--automation-hidden');
delete process.env.RESSECTIONLAB_DEV_URL;
dialog.showMessageBox=async(...args)=>{throw Error('Unexpected app dialog '+args.at(-1).title);};
const save=()=>fs.writeFileSync(path.join(output,'capture.json'),JSON.stringify(report,null,2)+'\n');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let lastNativeRequest,backendFailure,latest,authority,windowRef,ui,sinkDone=false,overview,position=-1,activeChapter=-1,previous=null;
let nativeWallScene;
const spool=fs.openSync(path.join(output,'frames.mjpg'),'wx');
let bytes=0;
function append(image,info){
  assert(!image.isEmpty(),'Empty compositor frame');
  const dimensions=image.getSize();
  const resized=image.resize({width:Math.min(dimensions.width,1920),quality:'best'});
  const data=resized.toJPEG(93),frame={...info,offset:bytes,bytes:data.length,width:resized.getSize().width,height:resized.getSize().height};
  fs.writeSync(spool,data);bytes+=data.length;report.frames.push(frame);return frame;
}
function windowPng(image){
  const [width,height]=report.windowSize,pixels=image.getSize();
  assert(pixels.width>=width&&pixels.height>=height&&pixels.width*height===pixels.height*width,'Window capture size differs');
  return image.resize({width,height,quality:'best'}).toPNG();
}
function chapterFor(n){
  const i=plan.chapters.findIndex(c=>n>=c.first&&n<=c.last);
  if(i<0)throw Error('No shot plan for accepted action '+n);
  return i;
}
async function applyShot(chapter,stateId,override){
  if(!override&&chapter===activeChapter)return;
  const shot=override??plan.chapters[chapter];
  if(shot.focusAction){
    const source=(authority?.actions??latest?.timeline)?.[shot.focusAction-1];
    assert(source&&source.stateAfter===shot.focusSourceState,'Optical reference must match a verified action');
    if(shot.focusSource==='inspected field site')assert.deepEqual(shot.focusPoint,source.action.bedSiteRasMm);
  }
  activeChapter=override?-1:chapter;
  const accepted=await ui.pane(stateId);
  if(shot.focus==='opening')await ui.click('Frame operative opening');
  if(shot.azimuthDeg!=null)await ui.range('Angle direction',shot.azimuthDeg);
  if(shot.workingDistanceMm!=null)await ui.range('Working distance',shot.workingDistanceMm);
  if(shot.fieldMm!=null)await ui.range('Field / magnification',shot.fieldMm);
  if(shot.angleDeg!=null)await ui.range('Viewing angle',shot.angleDeg);
  if(shot.focusPoint||shot.focusHand){
    const hand=shot.focusHand,expected=shot.focusPoint??accepted.tools[hand]?.position;
    assert(expected&&expected.length===3,'The optical reference must be an accepted hand');
    let matching=false;
    for(let attempt=0;attempt<6&&!matching;attempt++){
      if(shot.focusPoint){
        await ui.focusPoint(expected);
      }else await ui.click('Center field on '+hand+' accepted tip');
      await ui.paint();
      const shown=await ui.pane(stateId);
      matching=expected.every((v,i)=>Math.abs(v-shown.camera.target[i])<1e-5);
      if(!matching)await delay(80);
    }
    assert(matching,'Camera did not center on its registered optical focus');
  }
  if(shot.offsetMm!=null)await ui.range('Focus plane offset',shot.offsetMm);
  if(shot.clearParked&&latest.view.operativeExposureV1?.exteriorNormalRas){
    const shown=await ui.pane(stateId),slots=latest.view.slots;
    const targets=[...Object.values(slots).filter(t=>t.inserted).map(t=>t.position),...(shot.workingPoints??[])];
    const raisedSheet=Object.entries(latest.view.operativeExposureV1.bodies)
      .filter(([name,b])=>name!=='bone'&&b.angleRad>.45)
      .flatMap(([,b])=>b.centersMm.filter((_,i)=>i%Math.max(1,Math.floor(b.centersMm.length/400))===0));
    const opticalSlots={...slots};
    for(const [side,pose] of Object.entries(shot.withdrawnPoses??{})){
      opticalSlots[side+' at withdrawal']={...slots[side],...pose,inserted:false};
    }
    const {clearWorkingView}=await cameraMath;
    const option=clearWorkingView({raisedSheet,supportPair:shot.supportPair,camera:shown.camera,fieldMm:shown.fieldMm,aspect:shown.rect.width/shown.rect.height,
      azimuthDeg:shot.azimuthDeg,outward:latest.view.operativeExposureV1.exteriorNormalRas,slots:opticalSlots,targets});
    await ui.range('Angle direction',option.azimuthDeg);
    (report.opticalChoices??=[]).push({chapter,stateId,targets,...option});
  }
  if(!report.presentationChecked){
    report.presentationChecked=true;
    if(await ui.exists('Expand operative field'))await ui.click('Expand operative field');
    else if(plan.requirePresentation&&!await ui.exists('Restore operative workspace'))
      throw Error('This shot plan requires the operative presentation control.');
  }
  if(shot.expectedCamera){
    await ui.paint();
    const shown=await ui.pane(stateId,undefined,{expectedCamera:shot.expectedCamera});
    if(shot.fieldMm!=null)assert.equal(shown.fieldMm,shot.fieldMm);
  }
}

async function prepareMicroscopeSweep(chapter,receipt,mark){
  assert.equal(mark.stateId,receipt.stateId);
  for(const {action,stateId} of [sweep.before,sweep.after]){
    const signed=authority.actions[action-1];
    assert(signed?.status==='accepted'&&signed.action.operation==='inspect'&&signed.stateAfter===stateId);
    assert(signed.action.bedSiteRasMm?.length===3&&signed.action.bedSiteRasMm.every(Number.isFinite));
    if(action===sweep.before.action)assert.deepEqual(signed.action.bedSiteRasMm,sweep.focusRasMm);
  }
  assert.equal(Object.keys(receipt.tools).length,2);
  assert(Object.values(receipt.tools).every(tool=>!tool.inserted),'Both hands must be withdrawn for the optical sweep');
  assert(Object.values(latest.playback.effectiveActivation).every(active=>!active));
  const publicView=latest.view.operatorObservationV1;
  assert.equal(publicView?.stateId,receipt.stateId);
  assert.equal(publicView.fieldInspection?.actionNumber,mark.action);
  assert.deepEqual(publicView.fieldInspection.aimRasMm,authority.actions[receipt.position].action.bedSiteRasMm);
  assert.equal(latest.view.operativeExposureV1?.accessOpen,true);
  const exterior=latest.view.operativeExposureV1?.exteriorNormalRas;
  assert(exterior?.length===3&&exterior.every(Number.isFinite)&&Math.hypot(...exterior)>.5);
  const {microscopeSweepCamera}=await cameraMath;
  const camera=(angle,azimuth)=>microscopeSweepCamera(sweep.focusRasMm,exterior,angle,azimuth);
  await applyShot(chapter,receipt.stateId,{focusPoint:sweep.focusRasMm,focusSource:'inspected field site',
    focusAction:sweep.before.action,focusSourceState:sweep.before.stateId,
    fieldMm:22,workingDistanceMm:160,offsetMm:0,angleDeg:0,azimuthDeg:45,expectedCamera:camera(0,45)});
  return camera;
}

async function captureMicroscopeSweep(receipt,row,camera,latestSurfaceReading){
  // At zero tilt, changing azimuth leaves the initial lens unchanged.
  await ui.range('Angle direction',-135);
  let lastSerial=row.gpuSerial;
  for(let angleDeg=1;angleDeg<=20;angleDeg++){
    await ui.range('Viewing angle',angleDeg);
    const drawOptions={opaqueField:true,latestSurfaceReading,afterGpuSerial:lastSerial,expectedCamera:camera(angleDeg,-135)};
    await ui.pane(receipt.stateId,receipt,drawOptions);
    await ui.paint();
    const shown=await ui.pane(receipt.stateId,receipt,drawOptions);
    assert.deepEqual(shown.tools,receipt.tools);
    assert.equal(shown.fieldMm,22);
    assert(!shown.inspection&&shown.view==='surgeon');
    const [width,height]=report.windowSize;
    assert.deepEqual(shown.rect,{x:0,y:0,width,height});
    const image=await windowRef.webContents.capturePage(shown.rect,{stayHidden:true,stayAwake:true});
    assert.equal(authority.receipt,receipt);
    lastSerial=shown.gpuSerial;
    append(image,{microscopeSweep:{boundary:receipt.position+1,angleDeg,azimuthDeg:-135},
      caseHash:plan.caseHash,branchId:receipt.branchId,time:receipt.time,stateId:receipt.stateId,
      chapter:row.chapter,tools:receipt.tools,active:row.active,exposure:row.exposure,
      camera:shown.camera,gpuSerial:shown.gpuSerial,renderedFrame:shown.renderedFrame,fieldMm:shown.fieldMm,
      fieldPresentation:{label:shown.fieldLabel,readout:shown.fieldReadout},
      ...(plan.requireOperatorMode?{teachingAudit:shown.teachingAudit}:{}),
      ...(plan.requireSourceSurfaces?{sourceSurfaces:shown.sourceSurfaces}:{})});
  }
}

const originalHandle=ipcMain.handle.bind(ipcMain);
ipcMain.handle=(name,handler)=>originalHandle(name,async(...args)=>{
  if(name==='research:recordEngineMovie'){
    const request=args[1];
    if(request.command==='begin'){
      assert.equal(request.caseHash,plan.caseHash);
      assert.equal(request.branchId,report.branchId);
      authority={caseHash:request.caseHash,branchId:request.branchId,id:randomUUID()};
      return excerpts?{id:authority.id,positions:excerpts}:authority.id;
    }
    assert.equal(request.id,authority?.id);
    if(request.command==='cancel') {if(!sinkDone)report.exportCancelled=true;return;}
    if(request.command==='finish'){
      assert(previous&&previous.position===(excerpts?.at(-1)??(authority.steps-1))&&previous.frameIndex+1===previous.frameCount);
      sinkDone=true;return {captured:report.frames.length,simulatedSeconds:previous.time};
    }
    assert.equal(request.command,'capture');
    const receipt=authority.receipt;
    assert(receipt && receipt.stateId===request.stateId);
    const nextAction=!previous||previous.frameIndex+1===previous.frameCount;
    const expectedPosition=excerpts?excerpts[report.actions?.length??0]:previous?previous.position+Number(nextAction):0;
    assert.equal(receipt.position,expectedPosition);
    assert.equal(receipt.frameIndex,nextAction?0:previous.frameIndex+1);
    if(previous)assert(receipt.time>=previous.time-1e-8);
    previous=receipt;
    // An optional partial first cut stops at an actual action endpoint.
    if(sinkDone)return;
    const chapter=chapterFor(receipt.position);
    const mark=sweep&&receipt.frameIndex+1===receipt.frameCount&&
      [sweep.before,sweep.after].find(boundary=>boundary.action===receipt.position+1);
    const sweepCamera=mark?await prepareMicroscopeSweep(chapter,receipt,mark):null;
    if(!sweepCamera)await applyShot(chapter,receipt.stateId);
    const paneStart=performance.now();
    const observation=latest.view.operatorObservationV1;
    const field=observation?.fieldInspection;
    const latestSurfaceReading=field&&observation.stateId===receipt.stateId&&
      [observation.navigation,...Object.values(observation.mapping??{})].every(reading=>
        !reading||reading.observationIndex<=field.observationIndex)?field.actionNumber:null;
    const gripProof=receipt.frameIndex+1===receipt.frameCount?plan.suctionProof?.[receipt.position+1]:null;
    let requiredGrip=null;
    if(gripProof){
      assert.equal(observation?.stateId,receipt.stateId);
      const grip=observation.suctionGrip?.[gripProof.hand];
      assert.equal(grip?.engaged,gripProof.engaged);
      const prefix='Simulated '+gripProof.hand+' suction · ';
      if(gripProof.engaged)requiredGrip=prefix+'grip engaged at this state';
      else{
        const release=grip.release;
        assert.equal(release?.reason,gripProof.reason);
        assert.equal(release.actionNumber,receipt.position+1);
        const status={'hold-force-exceeded':'grip released under load','vacuum-off':'grip released with vacuum off',
          'vacuum-reduced':'grip released after vacuum reduction'};
        requiredGrip=prefix+status[release.reason]+' · action '+release.actionNumber+' at '+release.elapsedSeconds.toFixed(1)+' s';
      }
    }
    let pane=await ui.pane(receipt.stateId,receipt);
    if((excerpts&&plan.requirePresentation)||sweepCamera){
      // The canvas GPU fence can precede the Electron compositor's updated
      // React readout. Let the accepted DOM publish and paint before capture.
      await ui.paint();
      pane=await ui.pane(receipt.stateId,receipt,{opaqueField:true,latestSurfaceReading,requiredGrip});
      await ui.paint();
      pane=await ui.pane(receipt.stateId,receipt,{opaqueField:true,latestSurfaceReading,requiredGrip});
    }
    const paneWaitMs=performance.now()-paneStart;
    assert.equal(pane.view,'surgeon','Ordinary microscope required');
    assert(!pane.inspection,'Inspection-only rendering cannot enter an operative chapter');
    assert.deepEqual(pane.tools,receipt.tools);
    const exposure=latest.view.operativeExposureV1;
    if(exposure){
      assert(pane.exposure,'Accepted operative bodies must be drawn.');
      assert.deepEqual(pane.exposure.edges,Object.fromEntries(Object.entries(exposure.bodies).map(([name,b])=>[name,b.cutCount])));
      assert.deepEqual(pane.exposure.objects,exposure.objects.filter(o=>o.status!=='retrieved').map(o=>o.id));
    }
    const captureStart=performance.now();
    const image=await windowRef.webContents.capturePage(pane.rect,{stayHidden:true,stayAwake:true});
    const capturedAt=performance.now();
    assert.equal(authority.receipt,receipt);
    const row=append(image,{...receipt,chapter,tool:authority.actions[receipt.position].action.instrument??
      receipt.tools[authority.actions[receipt.position].action.slot]?.instrument,slot:authority.actions[receipt.position].action.slot,
      timing:{paneWaitMs,capturePageMs:capturedAt-captureStart,nativeRequestMs:lastNativeRequest?.elapsedMs??null,
        requestToCaptureMs:lastNativeRequest?capturedAt-lastNativeRequest.start:null},
      active:latest.playback.effectiveActivation,
      measures:Object.fromEntries(['brainMaxDisplacementMm','fluidAddedMm3','fluidPresentMm3','fluidEscapedMm3',
        'fluidRemovedMm3','debrisMm3','debrisRemovedMm3'].map(k=>[k,latest.view.metrics[k]??null])),
      sourcePorts:Object.fromEntries(Object.entries(latest.view.vascularGraphV1?.ports??{}).map(([id,v])=>
        [id,{sealFraction:v.sealFraction,compressionFraction:v.compressionFraction}])),
      aspiratedSolidMm3:latest.view.cusaV3?.aspiratedSolidMm3??null,
      jawMm:Object.fromEntries(Object.entries(latest.view.slots).map(([k,t])=>[k,t.parameters?.jawOpeningMm??null])),
      exposure:exposure?{bodies:Object.fromEntries(Object.entries(exposure.bodies).map(([name,b])=>[name,
          {angleRad:b.angleRad,heldBy:b.heldBy,status:b.status,cutCount:b.cutCount}])),
          objects:exposure.objects.map(o=>({id:o.id,kind:o.kind,status:o.status})),accessOpen:exposure.accessOpen,complete:exposure.complete}:null,
      camera:pane.camera,gpuSerial:pane.gpuSerial,renderedFrame:pane.renderedFrame,fieldMm:pane.fieldMm,field:pane.field,exteriorSkin:pane.exposure?.exteriorSkin??null,
      ...((excerpts&&plan.requirePresentation)||sweepCamera?{fieldPresentation:{label:pane.fieldLabel,readout:pane.fieldReadout,
        ...(pane.hudLayout?{hudLayout:pane.hudLayout}:{})}}:{}),
      ...(requiredGrip?{suctionDisplay:pane.suctionDisplay}:{}),
      ...(plan.requireOperatorMode?{teachingAudit:pane.teachingAudit}:{}),
      ...(plan.requireSourceSurfaces?{sourceSurfaces:pane.sourceSurfaces}:{}),
      ...(recordNativeWalls?nativeWallMotionReceipt(pane,latest.view,nativeWallScene):{})});
    if(position!==receipt.position){
      position=receipt.position;
      console.log('Exporting action',position+1,'of',authority.steps);
    }
    if(receipt.frameIndex+1===receipt.frameCount){
      if(plan.actions)assert.equal(plan.actions[receipt.position].stateAfter,receipt.stateId,'Shot plan action identity differs from the saved branch');
      if(!report.actions)report.actions=[];
      report.actions.push({position:receipt.position,stateId:receipt.stateId,lastCaptured:report.frames.length-1,time:row.time,
        native:authority.actions[receipt.position]});
      if(excerpts||plan.stills?.includes(receipt.position)||receipt.position===plan.chapters[chapter].last)
        fs.writeFileSync(path.join(output,'action-'+String(receipt.position+1).padStart(3,'0')+'.png'),image.toPNG());
      if(excerpts){
        const windowImage=await windowRef.webContents.capturePage(undefined,{stayHidden:true,stayAwake:true});
        assert.equal(authority.receipt,receipt);
        const windowStill='window-'+String(receipt.position+1).padStart(3,'0')+'.png';
        fs.writeFileSync(path.join(output,windowStill),windowPng(windowImage));
        report.actions.at(-1).windowStill=windowStill;
      }
      if(sweepCamera)await captureMicroscopeSweep(receipt,row,sweepCamera,latestSurfaceReading);
      const index=receipt.position+1,match=plan.matchBefore?.[index];
      if(match){
        assert.equal(receipt.stateId,match.stateId,'Comparison requires the exact earlier native state');
        assert.equal(plan.caseHash,match.caseHash);
        const previousImage=match.beforeFile?path.resolve(path.dirname(planFile),match.beforeFile):null;
        if(previousImage&&fs.existsSync(previousImage))
          assert.equal(digest(fs.readFileSync(previousImage)),match.beforeSha256);
        await applyShot(chapter,receipt.stateId,match.shot);
        const drawn=await ui.pane(receipt.stateId);
        assert.equal(drawn.fieldMm,match.fieldMm);
        for(const key of ['position','target','up'])
          assert(drawn.camera[key].every((v,j)=>Math.abs(v-match.camera[key][j])<1e-5),'Unmatched comparison camera '+key);
        const proof=await windowRef.webContents.capturePage(drawn.rect,{stayHidden:true,stayAwake:true});
        const afterFile=path.join(output,'same-camera-'+index+'.png'),pixels=proof.toPNG();
        fs.writeFileSync(afterFile,pixels);
        (report.matchedFrames??={})[index]={stateId:receipt.stateId,caseHash:plan.caseHash,
          camera:drawn.camera,fieldMm:drawn.fieldMm,gpuSerial:drawn.gpuSerial,beforeFile:previousImage,
          beforeSha256:match.beforeSha256,afterFile,afterSha256:digest(pixels),beforeRenderer:match.beforeRenderer,
          afterRenderer:report.rendererAsset,exteriorSkin:drawn.exposure?.exteriorSkin??null};
        fs.writeFileSync(path.join(output,'same-camera-'+index+'.json'),JSON.stringify(report.matchedFrames[index],null,2)+'\n');
      }
      if(excerpts||plan.stills?.includes(receipt.position)||receipt.position===plan.chapters[chapter].last){
        fs.appendFileSync(path.join(output,'review-states.jsonl'),JSON.stringify({action:index,stateId:receipt.stateId,
          tools:receipt.tools,source:plan.caseHash,title:plan.chapters[chapter].title,camera:row.camera,fieldMm:row.fieldMm,
          exposure:row.exposure,measures:row.measures,field:row.field})+'\n');
      }
      if(!excerpts&&receipt.position===plan.chapters.at(-1).last&&receipt.position+1<authority.steps){
        sinkDone=true;
        await ui.click('Cancel movie export');
      }
    }
    return;
  }
  const nativeStarted=performance.now();
  let result;
  try{
    result=await handler(...args);
  }catch(error){
    if(name==='research:surgicalRehearsal'){
      backendFailure=String(error.message??error);
      console.error('Native rehearsal refused the request:',backendFailure);
    }
    throw error;
  }
  if(name==='research:surgicalRehearsal'&&result?.view){
    latest=result;
    lastNativeRequest={start:nativeStarted,elapsedMs:performance.now()-nativeStarted};
    if(authority)observeStudyFrame(authority,result);
  }
  return result;
});
app.on('browser-window-created',(_,win)=>{
  windowRef=win;
  win.on('show',()=>{report.windowEverVisible=true;win.hide();});
  win.webContents.once('did-finish-load',async()=>{
    const wc=win.webContents,js=code=>wc.executeJavaScript(code,true);
    const label=text=>`[...document.querySelectorAll('button,summary')].find(e=>e.getAttribute('aria-label')===${JSON.stringify(text)}||e.textContent.trim()===${JSON.stringify(text)}||e.innerText.trim()===${JSON.stringify(text)}||e.querySelector('strong')?.textContent.trim()===${JSON.stringify(text)})`;
    async function wait(fn,name,ms=120000){
      const end=Date.now()+ms;
      let nextLog=Date.now()+15000;
      do{
        if(backendFailure)throw Error(backendFailure);
        if(await fn())return;
        if(Date.now()>=nextLog){
          console.log('Waiting for',name);
          nextLog=Date.now()+30000;
        }
        await delay(25);
      }while(Date.now()<end);
      throw Error('Timed out waiting for '+name);
    }
    async function click(name){
      await wait(()=>js(`!!(${label(name)}) && !(${label(name)}).disabled`),name);
      await js(`(()=>{const e=${label(name)};for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;e.click()})()`);
    }
    async function pane(stateId,receipt,{inspectionWorkspace=false,materialIdentity=null,opaqueField=false,latestSurfaceReading=null,requiredGrip=null,auditStill=false,expectedCamera=null,afterGpuSerial=null}={}){
      const observed=receipt?{branchId:receipt.branchId,position:receipt.position,frameIndex:receipt.frameIndex}:null;
      const capture=()=>js(`(()=>{const p=document.querySelector('[data-accepted-tools]'),v=p?.closest('.rl-viewer'),w=window.walkthrough;
        if(!p||p.dataset.surgicalStateId!==${JSON.stringify(stateId)}||v.dataset.surfacesPending!=='0'||v.dataset.rendererReady!=='true'||
           w.id!==p.dataset.surgicalStateId||w.source!==${JSON.stringify(plan.caseHash)})return null;
        const observed=${JSON.stringify(observed)},renderedFrame=w.frame?.surgicalFrame;
        if(observed&&!Object.keys(observed).every(k=>renderedFrame?.[k]===observed[k]))return null;
        const materialIdentity=${JSON.stringify(materialIdentity)};
        let materialSection=null;
        if(materialIdentity&&typeof window.resectionApi?.inspectMaterialSection==='function'){
          const request=w.frame?.materialSection?.request;
          const status=p.querySelector('[data-material-section-status]')?.dataset.materialSectionStatus;
          if(status!=='ready'||!request||!Object.keys(materialIdentity).every(k=>request[k]===materialIdentity[k])||
            request.frameIndex!=null||document.querySelector('.operation-track'))return null;
          materialSection={status,request};
        }
        const sourceSurfaces=w.frame?.sourceSurfaces;
        if(${!!plan.requireSourceSurfaces}&&!(sourceSurfaces?.visibleTriangles>0))return null;
        const optical=JSON.parse(p.dataset.opticalCamera||'null');
        if(!optical||!w.camera||!['target','position','up'].every(k=>optical[k].every((v,i)=>Math.abs(v-w.camera[k][i])<1e-5)))return null;
        const expectedCamera=${JSON.stringify(expectedCamera)};
        const afterGpuSerial=${afterGpuSerial};
        if(afterGpuSerial!==null&&w.serial<=afterGpuSerial||expectedCamera&&!['target','position','up'].every(k=>
          Math.hypot(...w.camera[k].map((v,i)=>v-expectedCamera[k][i]))<1e-5))return null;
        const readout=p.querySelector('.field-presentation-readout');
        const fieldLabel=readout?.querySelector('span')?.textContent??null;
        const fieldReadout=readout?.querySelector('.field-observation')?.textContent??null;
        if(${opaqueField}&&fieldLabel!=='Opaque microscope')return null;
        const latestSurfaceReading=${JSON.stringify(latestSurfaceReading)};
        if(latestSurfaceReading!==null&&!fieldReadout?.startsWith('Last surface inspection · action '+latestSurfaceReading+' · '))return null;
        const hudLayout=${opaqueField}?(${fieldHudLayout})(p):null;
        const r=p.getBoundingClientRect();const x=Math.ceil(r.left),y=Math.ceil(r.top);
        const requiredGrip=${JSON.stringify(requiredGrip)};
        const grip=requiredGrip&&[...p.querySelectorAll('.field-observation,.practice-hud > summary small')].find(e=>e.textContent===requiredGrip);
        const gripRect=grip?.getBoundingClientRect();
        if(requiredGrip&&(!gripRect||!gripRect.width||!gripRect.height||gripRect.left<r.left||gripRect.right>r.right||
          gripRect.top<r.top||gripRect.bottom>r.bottom||gripRect.bottom>innerHeight))return null;
        return {rect:{x,y,width:Math.floor(r.right)-x,height:Math.floor(r.bottom)-y},
          id:p.dataset.surgicalStateId,camera:optical,gpuSerial:w.serial,tools:JSON.parse(p.dataset.acceptedTools),sourceSurfaces,renderedFrame,
          fieldLabel,fieldReadout,hudLayout,materialSection,suctionDisplay:gripRect?{text:requiredGrip,rect:gripRect.toJSON()}:null,
          fieldMm:Number(document.querySelector('[aria-label="Field / magnification"]')?.value),view:p.dataset.operativeView,
          teachingAudit:v.dataset.teachingAudit==='false'?false:v.dataset.teachingAudit==='true'?true:null,
          inspection:!!document.querySelector('.surgeon-view strong[role=status]')?.textContent?.includes('INSPECTION ONLY'),
          ...(${recordNativeWalls}?{nativeVessels:w.frame?.operativeVesselSurfaces??[]}:{}),
          field:w.frame?.fieldOptics??null,exposure:JSON.parse(p.dataset.exposureGeometry||'null')};
      })()`);
      let found;
      try{await wait(async()=>!!(found=await capture()),'source-bound completed GPU frame '+stateId,120000);}
      catch(error){
        const status=await js(`(()=>{const p=document.querySelector('[data-accepted-tools]'),v=p?.closest('.rl-viewer'),w=window.walkthrough;
          return {domState:p?.dataset.surgicalStateId,ready:v?.dataset.rendererReady,pending:v?.dataset.surfacesPending,
            gpuState:w.id,gpuSource:w.source,gpuSerial:w.serial,view:p?.dataset.operativeView,sourceSurfaces:w.frame?.sourceSurfaces,
            materialStatus:p?.querySelector('[data-material-section-status]')?.dataset.materialSectionStatus,
            submittedMaterial:w.frame?.materialSection?.request,
            gpuCamera:w.camera,domCamera:p?.dataset.opticalCamera,lastGpu:w.lastGpu??null,
            lastSubmission:w.lastSubmission??null,recordedFrame:w.frame?.surgicalFrame}})()`);
        throw Error(error.message+' · '+JSON.stringify(status));
      }
      assert(inspectionWorkspace ? found.rect.width>=200&&found.rect.height>=160 : found.rect.width>=400&&found.rect.height>=300);
      assert(!found.hudLayout?.observations.some(line=>line.overlap),
        'Practice HUD obscures a rendered field reading: '+JSON.stringify(found.hudLayout));
      if(plan.requireOperatorMode)assert.equal(found.teachingAudit,auditStill,'The captured teaching disclosure differs from the requested presentation');
      return found;
    }
    const paint=()=>js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');
    async function sliceFooterProof(png){
      const slices=await js(`(()=>{
        const rect=el=>el.getBoundingClientRect().toJSON();
        const element=el=>({rect:rect(el),text:el.textContent.trim(),color:getComputedStyle(el).color});
        return [...document.querySelectorAll('.rl-viewer-slice-footer')].filter(el=>el.getBoundingClientRect().width>0).map(footer=>{
          const pane=footer.closest('.rl-viewer-slice'),note=footer.querySelector('.rl-viewer-slice-note');
          const rule=footer.querySelector('.rl-viewer-scale i');
          const text=document.createRange();text.selectNodeContents(note);
          return {plane:pane.querySelector('.rl-viewer-plane-title').textContent.trim(),pane:rect(pane),
            scale:element(footer.querySelector('.rl-viewer-scale')),provenance:element(note),
            orientation:element(footer.querySelector('.rl-orientation-bottom')),
            scaleRule:{rect:rect(rule),color:getComputedStyle(rule).borderBottomColor},
            provenanceLines:[...text.getClientRects()].map(r=>r.toJSON())};
        });
      })()`);
      if(!slices.length&&!plan.requireSliceFooter)return null;
      assert.deepEqual(slices.map(s=>s.plane).sort(),['Axial','Coronal','Sagittal']);
      const [width,height]=report.windowSize,pixels=nativeImage.createFromBuffer(png).toBitmap();
      assert.equal(pixels.length,width*height*4);
      const inside=(r,p)=>r.left>=p.left-1&&r.top>=p.top-1&&r.right<=p.right+1&&r.bottom<=p.bottom+1;
      const disjoint=(a,b)=>a.right<=b.left||a.left>=b.right||a.bottom<=b.top||a.top>=b.bottom;
      const viewport={left:0,top:0,right:width,bottom:height};
      const colorAt=(x,y)=>[...pixels.subarray((y*width+x)*4,(y*width+x)*4+3)];
      const visibleInk=item=>{
        const [red,green,blue]=item.color.match(/\d+/g).map(Number),box=item.rect;
        const candidateColors=[[red,green,blue],[blue,green,red]];
        let samples=0;
        for(let y=Math.max(2,Math.floor(box.top));y<Math.min(height-2,Math.ceil(box.bottom));y++){
          for(let x=Math.max(2,Math.floor(box.left));x<Math.min(width-2,Math.ceil(box.right));x++){
            const rgb=colorAt(x,y);
            const neighbors=[colorAt(x-2,y),colorAt(x+2,y),colorAt(x,y-2),colorAt(x,y+2)];
            const fits=neighbors.some(backdrop=>{
              const delta=rgb.map((v,i)=>v-backdrop[i]);
              if(Math.abs((delta[0]+2*delta[1]+delta[2])/4)<9)return false;
              return candidateColors.some(color=>{
                const ink=color.map((v,i)=>v-backdrop[i]);
                const length=ink.reduce((sum,v)=>sum+v*v,0);
                if(length===0)return false;
                const opacity=ink.reduce((sum,v,i)=>sum+v*delta[i],0)/length;
                return opacity>=.10&&opacity<=1.15&&delta.every((v,i)=>Math.abs(v-opacity*ink[i])<=15);
              });
            });
            if(fits)samples++;
          }
        }
        return samples;
      };
      for(const slice of slices){
        const items=[slice.scale,slice.provenance,slice.orientation];
        assert.match(slice.scale.text,/^\d+(?:\.\d+)? mm$/);
        assert.match(slice.provenance.text,/IMAGE|SOURCE/);
        assert(slice.orientation.text&&slice.provenanceLines.length);
        assert(slice.provenanceLines.every(r=>inside(r,slice.provenance.rect)));
        for(const [i,item] of items.entries()){
          const r=item.rect;
          assert(r.width>0&&r.height>0&&inside(r,slice.pane)&&inside(r,viewport));
          assert(items.slice(i+1).every(other=>disjoint(r,other.rect)),slice.plane+' source footer overlaps');
          item.visibleInkPixels=visibleInk(item);
        }
        assert(inside(slice.scaleRule.rect,slice.scale.rect));
        slice.scaleRule.visibleInkPixels=visibleInk(slice.scaleRule);
      }
      return slices;
    }
    const focusPoint=async(coords)=>{
      for(const [i,axis] of ['R','A','S'].entries()){
        await js(inputScript('Microscope focus '+axis,coords[i]));
        await paint();
      }
      await click('Apply microscope focus');
    };
    async function captureInspectionSection(origin){
      const {entryRasMm,targetRasMm}=plan.preoperativeSection;
      assert([entryRasMm,targetRasMm].every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)));
      // Disclosure widgets can repaint without changing the WebGL scene.
      // Let a hidden-window capture flush the compositor before keeping pixels.
      const settledWindow=async()=>{
        const options={stayHidden:true,stayAwake:true};
        let last=await wc.capturePage(undefined,options);
        for(let attempt=0;attempt<4;attempt++){
          await paint();
          const shown=await wc.capturePage(undefined,options);
          if(last.toBitmap().equals(shown.toBitmap()))return shown;
          last=shown;
        }
        throw Error('The preoperative inspection compositor has not settled');
      };
      const before=await pane(origin);
      const controls=['Viewing angle','Angle direction','Field / magnification','Focus plane offset','Working distance','Operative light'];
      const previous=await js(`Object.fromEntries(${JSON.stringify([...controls,...['R','A','S'].map(k=>'Microscope focus '+k)])}.map(name=>
        [name,Number(document.querySelector('input[aria-label="'+name+'"]').value)]))`);
      const wasExpanded=await ui.exists('Restore operative workspace');
      if(wasExpanded)await click('Restore operative workspace');
      await click('Frame operative opening');
      await ui.range('Viewing angle',0);
      await ui.range('Angle direction',0);
      await ui.range('Field / magnification',72);
      await focusPoint(targetRasMm);
      await click('Inspection cutaway');
      await wait(()=>js(`document.querySelector('[data-operative-depth-state]')?.dataset.operativeDepthState===${JSON.stringify(origin)}`),'registered depth section');
      const locatorOpen=await js("!!document.querySelector('.operative-source-locator-fold')?.open");
      const toggleLocator=()=>js("document.querySelector('.operative-source-locator-fold>summary').click()");
      if(!locatorOpen)await toggleLocator();
      await ui.paint();
      const materialIdentity={caseHash:plan.caseHash,sceneId:report.sceneId,branchId:report.branchId,stateId:origin,position:0};
      const sectionPane=()=>pane(origin,null,{inspectionWorkspace:true,materialIdentity});
      const drawn=await sectionPane();
      assert(drawn.inspection&&drawn.gpuSerial>before.gpuSerial&&drawn.camera.target.every((v,i)=>Math.abs(v-targetRasMm[i])<1e-4));
      const unit=p=>p.map(v=>v/Math.hypot(...p));
      const axis=unit(entryRasMm.map((v,i)=>v-targetRasMm[i]));
      const optical=unit(drawn.camera.position.map((v,i)=>v-drawn.camera.target[i]));
      const axisCosine=axis.reduce((sum,v,i)=>sum+v*optical[i],0);
      assert(axisCosine>.995,'The microscope section must follow the registered entry to target');
      const context=await js(`(()=>{
        const section=document.querySelector('[data-operative-depth-state]'),locator=document.querySelector('[data-operative-locator-state]');
        const raster=section.querySelector('canvas');
        const rgba=raster.getContext('2d').getImageData(0,0,raster.width,raster.height).data;
        const intensities=new Set();for(let i=0;i<rgba.length;i+=4)intensities.add(rgba[i]);
        const bounds=element=>{const r=element.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom}};
        const labels=[...section.querySelectorAll('li span')];
        const focus=section.querySelector('li[aria-current=location]');
        return {sectionBounds:bounds(section),locatorBounds:bounds(locator),
          focusBand:focus&&{name:focus.querySelector('span').textContent,depthMm:focus.querySelector('small').textContent},
          fullAxisLabelsVisible:labels.every(s=>s.scrollWidth<=s.clientWidth+1&&s.scrollHeight<=s.clientHeight+1),
          axisLabels:[...section.querySelectorAll('li')].map(li=>({name:li.querySelector('span').textContent,depthMm:li.querySelector('small').textContent})),
          caption:section.querySelector('figcaption').innerText,depthNote:section.querySelector('.operative-depth-note').innerText,
          raster:[raster.width,raster.height],distinctRedIntensities:intensities.size,
          locatorSource:locator?.dataset.sourceCase,locatorState:locator?.dataset.operativeLocatorState,
          locatorInside:locator?.dataset.focusInside==='true',locatorVisible:!!locator?.closest('details')?.open,
          displayStatus:document.querySelector('.surgeon-view strong[role=status]')?.textContent};
      })()`);
      assert(context.axisLabels.length&&context.distinctRedIntensities>16&&context.locatorVisible&&context.locatorInside);
      assert.equal(context.locatorSource,plan.caseHash);assert.equal(context.locatorState,origin);
      assert(context.focusBand&&context.depthNote.includes(context.focusBand.name),'The chosen target must have a displayed source depth band');
      assert(context.fullAxisLabelsVisible&&context.sectionBounds.top>=context.locatorBounds.bottom&&
        context.sectionBounds.bottom<=report.windowSize[1],'The complete source-section table and locator must be readable');
      const full=await settledWindow();
      const capturedSection=await sectionPane();
      assert.deepEqual(capturedSection.camera,drawn.camera);
      assert.deepEqual(capturedSection.materialSection,drawn.materialSection);
      context.materialSection=capturedSection.materialSection;
      const file='preoperative-source-section.png';
      const png=windowPng(full);
      fs.writeFileSync(path.join(output,file),png);
      context.sliceFooters=await sliceFooterProof(png);
      if(!locatorOpen)await toggleLocator();
      const legend=await js("!!document.querySelector('.engine-anatomy-fold>summary')");
      if(legend){
        const keyOpen=await js("document.querySelector('.engine-anatomy-fold').open");
        if(!keyOpen)await js("document.querySelector('.engine-anatomy-fold>summary').click()");
        const keyLayout=()=>js(`(()=>{
          const key=document.querySelector('.engine-anatomy-key'),section=document.querySelector('[data-operative-depth-state]');
          const locator=document.querySelector('[data-operative-locator-state]');
          const bounds=element=>element.getBoundingClientRect().toJSON();
          const labels=[...(key?.querySelectorAll('button,.engine-source-swatch')??[])]
            .map(element=>({text:element.textContent.trim(),rect:bounds(element)}));
          const parts=[...section.querySelectorAll('figcaption,.operative-depth-image,.operative-depth-key,.operative-depth-note')]
            .map(element=>({part:element.className||element.tagName,rect:bounds(element)}));
          if(locator?.closest('details')?.open)parts.push({part:'source locator',rect:bounds(locator)});
          const overlaps=labels.flatMap(label=>parts.filter(({rect})=>label.rect.left<rect.right&&label.rect.right>rect.left&&
            label.rect.top<rect.bottom&&label.rect.bottom>rect.top).map(part=>({label:label.text,part:part.part})));
          return {labels,parts,overlaps,locatorOpen:!!locator?.closest('details')?.open};
        })()`);
        await ui.paint();
        let layout=await keyLayout();
        // Opening the normal locator moves the depth card below its source
        // card, clear of the wider label key on compact windows.
        if(layout.overlaps.length&&!layout.locatorOpen){
          await toggleLocator();
          await ui.paint();
          layout=await keyLayout();
        }
        if(plan.requireSliceFooter)assert.equal(layout.overlaps.length,0,'An operative layer label obscures source depth or locator evidence');
        context.depthScroll=await js(`(()=>{
          const list=document.querySelector('.operative-depth-key'),focus=list.querySelector('li[aria-current=location]');
          const bounds=e=>e.getBoundingClientRect();
          list.scrollTop+=bounds(focus).top-bounds(list).top-(list.clientHeight-focus.offsetHeight)/2;
          return {top:list.scrollTop,extent:list.scrollHeight,view:list.clientHeight,focusBounds:bounds(focus).toJSON(),
            focusInView:bounds(focus).top>=bounds(list).top-1&&bounds(focus).bottom<=bounds(list).bottom+1};
        })()`);
        assert(context.depthScroll.focusInView,'The operator must be able to scroll to the focus band');
        await ui.paint();
        context.caseLayerKey=await js(`[...document.querySelectorAll('.engine-anatomy-key button[data-region]')].map(b=>({
          name:b.dataset.region,label:b.textContent.trim(),description:b.title}))`);
        if(context.caseLayerKey.length){
          const keyed=await sectionPane();
          assert(keyed.inspection&&latest.position===0&&!latest.playback&&latest.view.stateId===origin&&latest.branchId===report.branchId);
          assert.deepEqual(keyed.camera,drawn.camera);
          assert.deepEqual(keyed.materialSection,drawn.materialSection);
          assert(await js("document.querySelector('.engine-anatomy-fold')?.open"));
          const keyImage=await settledWindow();
          assert(await js("document.querySelector('.engine-anatomy-fold')?.open"));
          const finalKey=await sectionPane();
          assert.deepEqual(finalKey.camera,keyed.camera);
          assert.deepEqual(finalKey.materialSection,keyed.materialSection);
          context.keyLayout=await keyLayout();
          assert.deepEqual(context.keyLayout,layout);
          const keyPng=windowPng(keyImage);
          context.keySliceFooters=await sliceFooterProof(keyPng);
          context.keyFile='preoperative-source-layers.png';
          context.keyFileSha256=digest(keyPng);
          context.keyGpuSerial=finalKey.gpuSerial;
          fs.writeFileSync(path.join(output,context.keyFile),keyPng);
          if(plan.filmPreoperativeSection){
            const [width,height]=report.windowSize;
            append(keyImage.resize({width,height,quality:'best'}),{preoperativeSection:true,chapter:-1,time:0,
              boundary:0,stateId:origin,branchId:latest.branchId,caseHash:latest.caseHash,camera:keyed.camera,
              gpuSerial:finalKey.gpuSerial,sourceSurfaces:finalKey.sourceSurfaces,sourceStill:context.keyFile,
              ...(plan.requireOperatorMode?{teachingAudit:keyed.teachingAudit}:{}),
              sourceStillSha256:context.keyFileSha256,depthNote:context.depthNote,focusBand:context.focusBand});
          }
        }
        if(!keyOpen)await js("document.querySelector('.engine-anatomy-fold>summary').click()");
        if(!locatorOpen&&layout.locatorOpen)await toggleLocator();
      }
      await click('Surgeon / Microscope');
      await focusPoint(['R','A','S'].map(axis=>previous['Microscope focus '+axis]));
      for(const control of controls)await ui.range(control,previous[control]);
      if(wasExpanded)await click('Expand operative field');
      await ui.paint();
      const restored=await pane(origin);
      assert(!restored.inspection&&restored.view==='surgeon'&&restored.gpuSerial>drawn.gpuSerial);
      assert(['position','target','up'].every(k=>before.camera[k].every((v,i)=>Math.abs(v-restored.camera[k][i])<1e-4)));
      return {...context,entryRasMm,targetRasMm,axisCosine,stateId:origin,caseHash:plan.caseHash,camera:drawn.camera,
        gpuSerial:drawn.gpuSerial,sourceSurfaces:drawn.sourceSurfaces,file,sha256:digest(png),
        restoredOpaqueCamera:true,initialGpuSerial:before.gpuSerial,restoredGpuSerial:restored.gpuSerial};
    }
    async function captureDecisionPanels(){
      if(await ui.exists('Restore operative workspace'))await click('Restore operative workspace');
      await click('Surgeon / Microscope');
      await click('Frame operative opening');
      report.decisionPanels=[];
      for(const boundary of plan.decisionActions){
        const id=plan.actions[boundary-1].stateAfter;
        await js(inputScript('Surgical timeline',boundary));
        await wait(()=>latest.position===boundary&&!latest.playback&&latest.view.stateId===id,'recorded assessment boundary');
        const shot=plan.chapters.find(c=>c.last===boundary-1);
        if(shot?.focusPoint){
          await ui.range('Viewing angle',shot.angleDeg);
          await ui.range('Angle direction',shot.azimuthDeg);
          await ui.range('Field / magnification',shot.fieldMm);
          await focusPoint(shot.focusPoint);
        }
        const view=latest.view,assessment=view.resectionAssessmentV1;
        assert.equal(assessment?.actionNumber,boundary);
        assert.equal(view.operatorObservationV1?.stateId,id);
        const readDecision=(evidence,scroll=false)=>js('('+displayedDecisionPanel.toString()+')('+
          [boundary,assessment.decision,evidence,scroll].map(value=>JSON.stringify(value)).join(',')+')');
        await wait(()=>readDecision(null),'recorded margin decision for action '+boundary);
        const decisionStill=async(evidence)=>{
          assert(await readDecision(evidence,true),'Decision card changed before positioning for action '+boundary);
          await paint();
          const shown=await pane(id,null,{inspectionWorkspace:true});
          await paint();
          const before=await readDecision(evidence);
          assert(before?.fullyVisible,'Decision text is clipped or no longer current: '+JSON.stringify(before));
          if(evidence)assert(before.evidenceText.includes('preoperative image')||before.evidenceText.includes('Navigation reading UNKNOWN'));
          assert.equal(latest.view.stateId,id);
          assert.equal(latest.position,boundary);
          const png=windowPng(await wc.capturePage(undefined,{stayHidden:true,stayAwake:true}));
          const position=await readDecision(evidence);
          assert.deepEqual(position,before,'Decision text changed during the compositor capture');
          assert.equal(latest.view.stateId,id);
          assert.equal(latest.position,boundary);
          const file='decision-'+String(boundary).padStart(3,'0')+(evidence?'-evidence':'')+'.png';
          fs.writeFileSync(path.join(output,file),png);
          return {...position,file,sha256:digest(png),stateId:id,camera:shown.camera,
            gpuSerial:shown.gpuSerial,teachingAudit:shown.teachingAudit,sliceFooters:await sliceFooterProof(png)};
        };
        const headline=await decisionStill(false),evidence=await decisionStill(true);
        const text=evidence.displayedText;
        assert(text.includes('UNKNOWN')&&headline.headlineText===evidence.headlineText);
        report.decisionPanels.push({...headline,boundary,decision:assessment.decision,reason:assessment.reason,
          headlineText:headline.displayedText,displayedText:text,evidence,
          publicEvidence:view.operatorObservationV1.decisionEvidence});
      }
    }
    async function captureFluidModeComparison(boundary){
      if(await ui.exists('Restore operative workspace'))await click('Restore operative workspace');
      await click('Surgeon / Microscope');
      await click('Frame operative opening');
      const id=plan.actions[boundary-1].stateAfter;
      await js(inputScript('Surgical timeline',boundary));
      await wait(()=>latest.position===boundary&&!latest.playback&&latest.view.stateId===id,'accepted fluid audit boundary');
      const nativeBleeding=latest.view.vesselBleedingV1;
      const rate=nativeBleeding?.rateMm3PerSecond;
      const sites=Object.values(nativeBleeding?.oozeCells??{}).filter(row=>row[1]>0&&!row[3]).length;
      assert(rate>0&&rate*.06<.05&&sites>0);
      const rateLabel=Number(rate.toPrecision(3))+' mm³/s';
      const siteLabel=sites+' active '+(sites===1?'site':'sites');
      assert.deepEqual({sites,rateLabel},plan.fluidModeComparisonExpected);
      const auditToggle=`[...document.querySelectorAll('.rl-viewer label')].find(e=>e.textContent.includes('Teaching audit · show simulated truth'))?.querySelector('input')`;
      const bleedLine=`document.querySelector('.rl-viewer .operative-scenarios [data-tone="bleeding"]')`;
      report.fluidModeComparison=[];
      for(const teachingAudit of [false,true]){
        await js(`(()=>{
          const input=${auditToggle};if(!input)throw Error('Teaching audit control unavailable in the linked workspace');
          for(let p=input.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;
          if(input.checked!==${teachingAudit})input.click();
        })()`);
        await wait(()=>js(`!!document.querySelector('.rl-viewer[data-teaching-audit="${teachingAudit}"]')`),'selected fluid evidence disclosure');
        if(teachingAudit){
          await wait(()=>js(`(${bleedLine})?.textContent.includes(${JSON.stringify(siteLabel)})&&
            (${bleedLine})?.textContent.includes(${JSON.stringify(rateLabel)})`),'visible native low-flow teaching readout');
          await js(`(${bleedLine}).scrollIntoView({block:'nearest'})`);
        }else assert(!await js(`!!(${bleedLine})`));
        await paint();
        const presented=await pane(id,null,{inspectionWorkspace:true,auditStill:teachingAudit});
        await paint();
        const line=await js(`(()=>{const e=${bleedLine};return e&&{text:e.textContent,rect:e.getBoundingClientRect().toJSON()}})()`);
        assert.equal(!!line,teachingAudit);
        if(line){
          assert(line.rect.width>0&&line.rect.top>=0&&line.rect.bottom<=report.windowSize[1]);
          assert(line.text.includes(siteLabel)&&line.text.includes(rateLabel));
          assert(!line.text.includes('0.0 mL/min'));
        }
        const png=windowPng(await wc.capturePage(undefined,{stayHidden:true,stayAwake:true}));
        const file='fluid-'+boundary+(teachingAudit?'-teaching':'-operator')+'.png';
        fs.writeFileSync(path.join(output,file),png);
        assert.equal(latest.view.stateId,id);
        report.fluidModeComparison.push({boundary,stateId:id,teachingAudit,camera:presented.camera,
          gpuSerial:presented.gpuSerial,file,sha256:digest(png),line});
      }
      const [operator,audit]=report.fluidModeComparison;
      assert(['position','target','up'].every(k=>operator.camera[k].every((v,i)=>Math.abs(v-audit.camera[k][i])<1e-5)));
      report.fluidModeNativeReceipt={boundary,stateId:id,rateMm3PerSecond:rate,activeSites:sites};
      await js(`(${auditToggle}).click()`);
    }
    ui={click,paint,focusPoint,exists:name=>js(`!!(${label(name)})`),range:async(name,value)=>{
      const input=`document.querySelector('[aria-label=${JSON.stringify(name)}]')`;
      const current=await js(`Number(${input}?.value)`);
      if(current!==value)await js(inputScript(name,value));
      await wait(()=>js(`Number(${input}?.value)===${value}`),name);
      await js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');
    },pane};
    try{
      wc.setBackgroundThrottling(false);wc.debugger.attach('1.3');
      const [width,height]=plan.windowSize??[1920,1080];
      assert(Number.isInteger(width)&&Number.isInteger(height)&&width>=1050&&height>=720&&width<=1920&&height<=1080,'Unsupported capture window');
      assert(plan.reviewBoundaries||[[1050,720],[1440,900],[1920,1080]].some(([w,h])=>w===width&&h===height),'Unsupported film window');
      report.windowSize=[width,height];
      await wc.debugger.sendCommand('Emulation.setDeviceMetricsOverride',{width,height,mobile:false,deviceScaleFactor:1});
      win.setContentSize(width,height);
      await js(`window.walkthrough={submitted:new Map()};
        document.addEventListener('anatomy-frame',({detail:d})=>{
          const w=window.walkthrough;w.submitted.set(d.serial,d);
          w.lastSubmission={serial:d.serial,stateId:d.surgicalStateId,preview:d.preview,source:d.sourceCaseHash,
            frame:d.surgicalFrame,visibleTriangles:d.sourceSurfaces?.visibleTriangles};
          if(w.submitted.size>8)w.submitted.delete(w.submitted.keys().next().value);
        });
        document.addEventListener('anatomy-gpu',({detail:d})=>{
          const w=window.walkthrough,frame=w.submitted.get(d.serial);
          w.lastGpu={serial:d.serial,stateId:d.surgicalStateId,completed:d.completed,matchingSubmission:!!frame};
          if(d.completed&&frame&&!frame.preview&&frame.sourceCaseHash===d.sourceCaseHash&&frame.surgicalStateId===d.surgicalStateId&&
            frame.displayIdentity===d.displayIdentity&&frame.modelGeneration===d.modelGeneration&&frame.sourceSurfaceGeneration===d.sourceSurfaceGeneration){
            w.id=d.surgicalStateId;w.source=d.sourceCaseHash;w.serial=d.serial;w.frame=frame;w.camera=frame.cameraState;
          }
        });`);
      report.rendererAsset=await js("document.querySelector('script[type=module][src]')?.src.split('/').pop()");
      report.rendererSha256=digest(fs.readFileSync(path.join(repo,'desktop/dist/assets',report.rendererAsset)));
      report.appVersion=app.getVersion();report.electronVersion=process.versions.electron;
      report.gpu=app.getGPUFeatureStatus();
      assert(report.gpu.webgl==='enabled'||report.gpu.webgl2==='enabled');
      if(recordNativeWalls)
        await wait(()=>js("document.querySelector('.rl-viewer')?.dataset.rendererReady==='true'"),'loaded native TOF case');
      await click('Rehearse');
      const coldLimit=Math.max(300000,(plan.actions?.length??0)*2500);
      await wait(()=>js("!!document.querySelector('[aria-label=\"Surgical timeline\"]')"),'rehearsal',coldLimit);
      for(const button of ['Verify saved replay','Verify replay for planning']){
        if(await js(`!!(${label(button)}) && !(${label(button)}).disabled`))await click(button);
      }
      if(await ui.exists('Rehearse/edit stage'))await click('Rehearse/edit stage');
      await wait(()=>latest?.view?.stateId&&latest?.caseHash===plan.caseHash&&!latest.verification?.readOnly,'verified episode',coldLimit);
      if(plan.branchId&&latest.branchId!==plan.branchId){
        await js(inputScript('Surgical branch',plan.branchId));
        await wait(()=>latest.branchId===plan.branchId,'selected branch');
      }
      report.branchId=latest.branchId;report.sceneId=latest.view.scene.sceneId;
      if(recordNativeWalls)nativeWallScene=latest.view.scene;
      report.instruments=Object.fromEntries(latest.view.catalog.map(tool=>[tool.id,tool.name]));
      report.sourceCaseHash=latest.caseHash;report.steps=latest.branches.find(b=>b.id===latest.branchId).steps;
      assert(plan.chapters[0].first===0 && plan.chapters.at(-1).last<report.steps);
      if(plan.manualFieldCheck){
        await click('Surgeon / Microscope');
        await click('Frame operative opening');
        await paint();
        assert(!plan.decisionActions&&!plan.reviewBoundaries);
        if(latest.position!==report.steps){
          await js(inputScript('Surgical timeline',report.steps));
          await wait(()=>latest.position===report.steps&&!latest.playback,'editable checkpoint endpoint');
        }
        const {exerciseFieldControls}=require('./record-field-controls.cjs');
        report.manualFieldCheck=await exerciseFieldControls({spec:plan.manualFieldCheck,plan,latest:()=>latest,
          js,click,wait,paint,pane,focusPoint,range:ui.range,photo:async name=>{
            const file=name+'.png',png=windowPng(await wc.capturePage(undefined,{stayHidden:true,stayAwake:true}));
            fs.writeFileSync(path.join(output,file),png);
            return {file,sha256:digest(png)};
          }});
        assert(!win.isVisible()&&!report.windowEverVisible);
        assert.equal(digest(fs.readFileSync(caseFile)),report.sourceFileSha256);
        report.mode='Manual operator controls on the verified checkpoint, using unsaved in-memory actions';
        report.passed=true;save();app.exit(0);return;
      }
      await js(inputScript('Surgical timeline',0));
      await wait(()=>latest.position===0&&!latest.playback,'origin',300000);
      const origin=latest.view.stateId;report.origin=origin;
      if(!await ui.exists('External anatomy view'))await click('Surgeon / Microscope');
      const external=await ui.exists('External scalp overview')?'External scalp overview':'External anatomy view';
      if(plan.requireOpaqueOverview)assert.equal(external,'External scalp overview');
      await click(external);
      await wait(()=>js("document.querySelector('[data-accepted-tools]')?.dataset.operativeView==='external'"),'exterior');
      if(plan.requireOpaqueOverview){
        if(await ui.exists('Expand operative field'))await click('Expand operative field');
        await wait(()=>js("document.querySelector('.field-presentation-readout')?.innerText.includes('External scalp overview')"),'opaque external scalp presentation');
      }
      overview=await pane(origin);
      if(plan.matchedAnatomy)report.anatomyWallProof={
        nativeVessels:overview.nativeVessels,collisionGeometryByLabel:latest.view.vesselMechanics?.geometryModeByLabel??{}};
      const img=await wc.capturePage(overview.rect,{stayHidden:true,stayAwake:true});
      append(img,{chapter:-1,stateId:origin,time:0,overview:true,camera:overview.camera,gpuSerial:overview.gpuSerial,tools:overview.tools,
        ...(plan.requireOperatorMode?{teachingAudit:overview.teachingAudit}:{})});
      fs.writeFileSync(path.join(output,'overview.png'),img.toPNG());
      await click('Surgeon / Microscope');
      await wait(()=>js("document.querySelector('[data-accepted-tools]')?.dataset.operativeView==='surgeon'"),'microscope');
      if(plan.chapters[0].focus==='opening')await click('Frame operative opening');
      report.initialCamera=(await pane(origin)).camera;
      if(plan.preoperativeSection)report.preoperativeSection=await captureInspectionSection(origin);
      if(plan.matchedAnatomy){
        await applyShot(0,origin);
        const matched=await pane(origin);
        const photo=await wc.capturePage(matched.rect,{stayHidden:true,stayAwake:true});
        const anatomyPixels=img.toPNG(),operativePixels=photo.toPNG();
        report.matchedBifurcation=matchedNativeWallReceipt(plan,origin,overview,matched,anatomyPixels,operativePixels);
        fs.writeFileSync(path.join(output,'anatomy-close-up.png'),anatomyPixels);
        fs.writeFileSync(path.join(output,'operative-close-up.png'),operativePixels);
        report.initialCamera=matched.camera;
        activeChapter=-1;
      }
      if(plan.reviewBoundaries){
        report.review=[];
        for(const boundary of plan.reviewBoundaries){
          assert(Number.isInteger(boundary)&&boundary>0&&boundary<=report.steps);
          await js(inputScript('Surgical timeline',boundary));
          await wait(()=>latest.position===boundary&&!latest.playback,'accepted boundary '+boundary);
          const stateId=latest.view.stateId;
          assert.equal(latest.timeline[boundary-1].stateAfter,stateId);
          await applyShot(chapterFor(boundary-1),stateId);
          const drawn=await pane(stateId);
          const tools=Object.fromEntries(Object.entries(latest.view.slots).map(([slot,t])=>[slot,
            {instrument:t.instrument,position:t.position,quaternion:t.quaternion,inserted:t.inserted}]));
          assert.deepEqual(drawn.tools,tools);
          assert.equal(drawn.view,'surgeon');assert(!drawn.inspection);
          if(plan.reviewNativeWalls?.[boundary]){
            await ui.paint();
            await delay(120);
            Object.assign(drawn,await pane(stateId));
          }
          const fieldImage=await wc.capturePage(drawn.rect,{stayHidden:true,stayAwake:true});
          fs.writeFileSync(path.join(output,'action-'+String(boundary).padStart(3,'0')+'.png'),fieldImage.toPNG());
          report.review.push({boundary,stateId,tools,camera:drawn.camera,gpuSerial:drawn.gpuSerial,fieldMm:drawn.fieldMm,exposure:drawn.exposure,
            ...(plan.requireSourceSurfaces?{sourceSurfaces:drawn.sourceSurfaces}:{}),
            ...(plan.requireOperatorMode?{teachingAudit:drawn.teachingAudit}:{}),
            ...(recordNativeWalls?nativeWallReviewReceipt(plan,boundary,drawn,report.review[0]?.camera,latest.view,nativeWallScene,fieldImage.toPNG()):{})});
          if(plan.reviewFullWindow){
            const fullWindow=windowPng(await wc.capturePage(undefined,{stayHidden:true,stayAwake:true}));
            const shown=await pane(stateId);
            assert.equal(shown.id,stateId);
            assert.deepEqual(shown.camera,drawn.camera);
            const file='window-'+String(boundary).padStart(3,'0')+'.png';
            fs.writeFileSync(path.join(output,file),fullWindow);
            Object.assign(report.review.at(-1),{windowStill:file,windowStillSha256:digest(fullWindow)});
          }
          console.log('Reviewed accepted boundary',boundary);
        }
        assert(!win.isVisible()&&!report.windowEverVisible);
        assert.equal(digest(fs.readFileSync(caseFile)),report.sourceFileSha256);
        report.mode='Review stills at verified accepted action boundaries';
        report.completeEpisode=false;report.passed=true;save();app.exit(0);return;
      }
      if(plan.approachZoom){
        const finalField=plan.chapters[0].fieldMm??38;
        const wide=Number(plan.approachZoom.fromMm);
        assert(wide>=finalField&&wide<=120);
        const count=16;
        for(let i=0;i<count;i++){
          const t=i/(count-1),ease=t*t*(3-2*t);
          await ui.range('Field / magnification',Math.round(wide+(finalField-wide)*ease));
          const shown=await pane(origin);
          const image=await wc.capturePage(shown.rect,{stayHidden:true,stayAwake:true});
          append(image,{chapter:-1,view:shown.view,fieldMm:shown.fieldMm,stateId:origin,time:0,
            opticalTransition:true,camera:shown.camera,gpuSerial:shown.gpuSerial,tools:shown.tools,
            ...(plan.requireOperatorMode?{teachingAudit:shown.teachingAudit}:{})});
        }
      }
      await click('Export observed replay');
      await wait(async()=>{
        if(sinkDone)return true;
        if(report.exportCancelled)throw Error('Export cancelled: '+await js("document.querySelector('[aria-label=\"Replay export status\"]')?.textContent"));
        const msg=await js("document.querySelector('[aria-label=\"Replay export status\"]')?.textContent");
        if(authority&&msg&&!/Choosing|Captured|Encoding/.test(msg))throw Error(msg);
        return false;
      },'native movie export',Math.max(1800000,report.steps*30000));
      assert(!win.isVisible()&&!report.windowEverVisible);
      assert.equal(digest(fs.readFileSync(caseFile)),report.sourceFileSha256);
      if(excerpts)assert.deepEqual(report.actions.map(action=>action.position),excerpts);
      else assert.equal(report.actions.length,plan.chapters.at(-1).last+1);
      if(sweep)assert.equal(report.frames.filter(frame=>frame.microscopeSweep).length,40);
      for(const shot of plan.chapters.filter(s=>s.focusAction&&s.focusSource==='accepted instrument tip'&&
        report.actions.some(a=>a.position>=s.first&&a.position<=s.last))){
        const source=authority.actions[shot.focusAction-1];
        const endpoint=report.actions.find(a=>a.position===shot.focusAction-1);
        const displayed=endpoint&&report.frames[endpoint.lastCaptured].tools[source.action.slot]?.position;
        // A partial path may have stopped short of its requested last pose. Its
        // displayed hand or recorded physical contact is the applicable witness.
        const candidates=[displayed,source.contactPosition];
        if(source.status==='accepted')candidates.push(source.recordedPathEndpoints?.at(-1)?.position,source.action.pose?.position);
        assert(candidates.some(p=>p?.length===3&&p.every((v,i)=>Math.abs(v-shot.focusPoint[i])<1e-5)),
          'Registered site focus does not match the physical tool endpoint at action '+shot.focusAction);
      }
      if(plan.decisionActions){
        await wait(()=>latest.position===0&&!latest.playback,'restored export cursor');
        await captureDecisionPanels();
      }
      if(plan.fluidModeComparisonBoundary){
        if(!plan.decisionActions)await wait(()=>latest.position===0&&!latest.playback,'restored export cursor');
        await captureFluidModeComparison(plan.fluidModeComparisonBoundary);
      }
      report.completeEpisode=report.actions.length===report.steps;
      if(excerpts)report.mode='Selected actions from the saved episode, including their recorded microsteps';
      report.spoolBytes=bytes;report.passed=true;save();app.exit(0);
    }catch(error){
      report.error=String(error.stack??error);report.body=await js('document.body.innerText.slice(0,16000)').catch(()=>null);
      fs.writeFileSync(path.join(output,'failure.png'),(await wc.capturePage(undefined,{stayHidden:true,stayAwake:true})).toPNG());
      save();console.error(report.error);app.exit(1);
    }
  });
});
app.on('quit',()=>{fs.closeSync(spool);fs.rmSync(profile,{recursive:true,force:true});});
require('./main.cjs');
