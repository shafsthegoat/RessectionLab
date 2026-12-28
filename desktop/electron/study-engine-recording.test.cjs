'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {movieIntervals}=require('./study-engine-recording.cjs');
test('movie uses observed durations, simultaneous boundary updates and a terminal hold',()=>{
  const frames=[{time:6},{time:6},{time:6.125},{time:6.505},{time:6.505},{time:6.55000000001}];
  assert.deepEqual(movieIntervals(frames),[
    {index:1,milliseconds:0,duration:125},{index:2,milliseconds:125,duration:380},
    {index:4,milliseconds:505,duration:45},{index:5,milliseconds:550,duration:1000}]);
  assert.throws(()=>movieIntervals([{time:1},{time:.9}]),/out of order/);
  assert.throws(()=>movieIntervals([{time:NaN}]),/out of order/);
  assert.throws(()=>movieIntervals([]),/No observed/);
});

test('export refuses a substituted boundary, a skipped observation and a premature finish',async()=>{
  const {StudyReplayRecorder}=require('./study-engine-recording.cjs');
  const recorder=new StudyReplayRecorder();
  await recorder.command({id:'expired',command:'cancel'},null);
  recorder.session={id:'capture',caseHash:'case',branchId:'branch',samples:[]};
  await assert.rejects(recorder.command({id:'expired',command:'cancel'},null),/expired/);
  const response={caseHash:'case',branchId:'branch',timeline:[{action:{operation:'apply'},status:'partial',stateBefore:'start',stateAfter:'end'}],
    branches:[{id:'branch',steps:1}],playback:{readOnly:true,position:0,frameIndex:0,frameCount:3,
      observedTimeSeconds:0,frames:[{kind:'action_start'},{kind:'microstep'},{kind:'action_boundary'}]},
    view:{stateId:'substituted',metrics:{targetRemovedMm3:0,nonTargetRemovedMm3:0},slots:{},contact:[],removed:[]}};
  assert.throws(()=>recorder.observe(response),/differs from the archived action/);
  assert.equal(recorder.session.receipt,null);
  response.view.stateId='interior';response.playback.frameIndex=1;recorder.observe(response);
  await assert.rejects(recorder.command({id:'capture',command:'capture',stateId:'interior'},null),/expected next engine frame/);
  await assert.rejects(recorder.command({id:'capture',command:'finish'},null),/did not reach/);
});

test('long source, branch and outcome captions receive a separate strip large enough for every cue',()=>{
  const {captionLayout}=require('./study-engine-recording.cjs');
  const long='UCSF-PDGM-0004 · enhancing_target · 557b567cec | alternate-entry-patient-specific-recording | 77.10 simulated s';
  const rows=[[long,'Action 8/8 · withdraw · action boundary','Target removed 116.0 mm³ · Residual 15556.0 mm³ · Other tissue removed 33.0 mm³']];
  for(const width of [320,1071]){
    const layout=captionLayout(width,rows);
    assert.equal(layout.width%2,0);
    assert.equal(layout.height%2,0);
    assert(layout.cues[0].length>3);
    assert.equal(layout.cues[0].join('').replaceAll(' ',''),rows[0].join('').replaceAll(' ',''));
    assert(layout.height>=layout.cues[0].length*(width>=900?17:15));
  }
});

test('host and practice captions use only their state-bound public assessment, while study exports retain audit metrics',()=>{
  const {observeStudyFrame,replayCaption}=require('./study-engine-recording.cjs');
  const timeline=[{action:{operation:'inspect'},status:'accepted',stateBefore:'a',stateAfter:'b'}];
  for(const mode of ['host','practice','study']){
    const session={caseHash:'case',branchId:'branch',source:'legacy study target source'};
    const view={stateId:'b',scene:{source:{caseId:'Example case'}},slots:{},removed:[1],contact:[],
      originalTargetResidualMm3:803,metrics:{targetRemovedMm3:172,nonTargetRemovedMm3:19}};
    const response={caseHash:'case',branchId:'branch',timeline,view,branches:[{id:'branch',steps:1}],
      cranialPlanning:{selectedBranchId:'branch',alternatives:[{branchId:'branch',finalStateId:'b',
        stopReason:'private_planner_reason',rootId:'private-root'}]},
      playback:{readOnly:true,position:0,frameIndex:1,frameCount:2,frames:[{}, {kind:'action_boundary'}],observedTimeSeconds:1}};
    if(mode==='host')Object.assign(view,{operativeExposureV1:{},operatorObservationV1:{stateId:'b',
      residualEstimateMm3:10,functionalMargin:'UNKNOWN',patientOutcome:'UNKNOWN'}});
    if(mode==='practice')response.practiceEpisode={episodeId:'branch'};
    observeStudyFrame(session,response);
    const cue=()=>replayCaption(session.receipt,session.source,'Action 1 inspect accepted').join('\n');
    if(mode==='study'){
      assert.match(cue(),/Target removed 172.0 mm³/);
      assert.match(cue(),/Residual 803.0 mm³/);
      assert.match(cue(),/private-root/);
      continue;
    }
    assert.match(cue(),mode==='host'?/Residual estimate 10.0 mm³/:/Residual estimate UNKNOWN/);
    assert.doesNotMatch(cue(),/172.0|803.0|19.0|legacy study target|private|Other tissue/);
    assert.equal(session.receipt.targetRemoved,undefined);
    delete view.operativeExposureV1; delete response.practiceEpisode;
    view.operatorObservationV1={stateId:'a',residualEstimateMm3:99,patientOutcome:'prior reading'};
    observeStudyFrame(session,response);
    assert.match(cue(),/Residual estimate UNKNOWN · Functional margin UNKNOWN · Patient outcome UNKNOWN/);
    assert.doesNotMatch(cue(),/prior reading|99.0/);
  }
});

test('pane and full-window captures retain the mode of the matching displayed source and state',async t=>{
  const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),vm=require('node:vm');
  const {StudyReplayRecorder,replayCaption}=require('./study-engine-recording.cjs');
  const directory=await fs.mkdtemp(path.join(os.tmpdir(),'displayed-movie-mode-'));
  t.after(()=>fs.rm(directory,{recursive:true,force:true}));
  const rect={x:20,y:20,width:100,height:100},full={x:0,y:0,width:800,height:600};
  const masks=[false,true];
  for(const area of [rect,full])for(const audit of masks){
    const viewer={dataset:{sourceCaseHash:'case',teachingAudit:String(audit)}};
    const pane={getBoundingClientRect:()=>({left:20,top:20,right:120,bottom:120,width:100,height:100}),
      dataset:{surgicalStateId:'verified'},closest:()=>viewer};
    const context={document:{querySelectorAll:()=>[pane]}};
    const recorder=new StudyReplayRecorder();
    const r={stateId:'verified',time:0,position:0,steps:1,frameIndex:0,frameCount:2,kind:'action_start',operation:'inspect',
      operatorObservation:{residualEstimateMm3:null,functionalMargin:'UNKNOWN',patientOutcome:'UNKNOWN'}};
    recorder.session={id:'capture',caseHash:'case',samples:[],receipt:r,directory};
    const win={getContentBounds:()=>full,webContents:{executeJavaScript:script=>vm.runInNewContext(script,context),
      capturePage:async()=>({isEmpty:()=>false,resize:()=>({toPNG:()=>Buffer.from('test fixture')})})}};
    const args={command:'capture',id:'capture',stateId:'verified',rect:area};
    await recorder.command(args,win);
    const [sample]=recorder.session.samples;
    assert.equal(sample.teachingAudit,audit);
    assert.equal(sample.sourceCaseHash,'case');
    const cue=replayCaption(sample,'case').join('\n');
    assert.match(cue,audit?/Teaching audit · simulator truth visible/:/Operative replay/);
    assert.doesNotMatch(cue,/Target removed|Other tissue/);
    recorder.session.samples=[];
    viewer.dataset.sourceCaseHash='different';
    await assert.rejects(recorder.command(args,win),/does not match the verified source/);
    viewer.dataset.sourceCaseHash='case';
    pane.dataset.surgicalStateId='different';
    await assert.rejects(recorder.command(args,win),/does not match the verified source/);
    pane.dataset.surgicalStateId='verified';
    const capture=win.webContents.capturePage;
    win.webContents.capturePage=async()=>{viewer.dataset.teachingAudit=String(!audit);return capture();};
    await assert.rejects(recorder.command(args,win),/changed during capture/);
  }
});

test('decision readback rejects the preceding painted headline at the next accepted boundary',()=>{
  const vm=require('node:vm');
  const {displayedDecisionPanel}=require('./study-engine-recording.cjs');
  const rect={top:100,bottom:120,width:230};
  const bounds={...rect,toJSON:()=>rect};
  const summary={innerText:'Evidence at this decision'};
  const details={open:false,querySelector:()=>summary,getBoundingClientRect:()=>bounds};
  const heading={innerText:'Recorded choice · Continue resection',getBoundingClientRect:()=>bounds};
  const rationale={innerText:'Action 305 · Planned accessible tissue',getBoundingClientRect:()=>bounds};
  const card={dataset:{recordedAction:'305',recordedChoice:'continue'},querySelector:()=>details,
    querySelectorAll:()=>[heading,rationale]};
  const rail={querySelector:()=>({getBoundingClientRect:()=>({bottom:76})}),
    getBoundingClientRect:()=>({top:0,bottom:700})};
  const context={innerHeight:720,document:{querySelector:()=>({querySelector:()=>card,closest:()=>rail})}};
  const read=evidence=>vm.runInNewContext(`(${displayedDecisionPanel})(379,'stop',${evidence})`,context);

  assert.equal(read(null),null,'a previous decision exists while the accepted state advances');
  card.dataset.recordedAction='379';
  assert.equal(read(null),null,'the same action is insufficient if its choice has not committed');
  card.dataset.recordedChoice='stop';
  assert.equal(read(null),null,'a live marker cannot substitute for the visible rationale');
  heading.innerText='Recorded choice · Stop resection';
  rationale.innerText='Action 379 · Uncertain tissue margin';
  assert.equal(read(null),true);
  const before=read(false);
  assert(before.fullyVisible);
  assert.match(before.headlineText,/Stop resection\n\nAction 379/);
  assert.doesNotMatch(before.displayedText,/Continue resection/);
  assert.equal(read(true),null,'the closed photo cannot serve as expanded evidence');
  rationale.innerText+=' · Covered bleeding is unknown.';
  assert.notDeepEqual(read(false),before,'a headline change invalidates the pre-capture readback');
  details.open=true;
  card.innerText='Recorded choice · Stop resection';
  details.innerText='Evidence at this decision';
  const compact={top:85,bottom:691,width:230};
  details.getBoundingClientRect=()=>({...compact,toJSON:()=>compact});
  assert(read(true).fullyVisible,'a whole disclosure fits with a smaller actual margin');
  compact.bottom=702;
  assert.equal(read(true).fullyVisible,false,'the visible footer is still a hard capture boundary');
});

test('practice HUD capture checks individual rendered reading lines against its backdrop',()=>{
  const vm=require('node:vm');
  const {fieldHudLayout}=require('./study-engine-recording.cjs');
  const rect=(left,top,right,bottom)=>{
    const values={left,top,right,bottom,width:right-left,height:bottom-top};
    return {...values,toJSON:()=>values};
  };
  const summary=rect(615,686,1040,711);
  const line={innerText:'Last surface inspection · action 345 · 29/29 surface columns visible',
    rects:[rect(20,673,675,685),rect(20,688,643,700)],getBoundingClientRect:()=>rect(20,670,1010,706)};
  const pane={querySelector:()=>({getBoundingClientRect:()=>summary}),querySelectorAll:()=>[line]};
  const document={createRange:()=>{
    let current;
    return {selectNodeContents:node=>{current=node;},getClientRects:()=>current.rects};
  }};
  const read=()=>vm.runInNewContext(`(${fieldHudLayout})(pane)`,{pane,document}).observations[0];
  assert.equal(read().overlap,true,'only the second rendered line intersects the HUD');
  line.rects[1]=rect(20,688,610,700);
  assert.equal(read().overlap,false,'the wide span may intersect when none of its text does');
  line.rects=[rect(20,642,675,654),rect(20,658,643,670)];
  assert.equal(read().overlap,false,'both lines now fit above the HUD');
});
