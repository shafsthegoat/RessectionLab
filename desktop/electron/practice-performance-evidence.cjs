'use strict';

const path = require('node:path');
const {setTimeout:delay}=require('node:timers/promises');
const assert=require('node:assert/strict');

const epoch = () => performance.timeOrigin + performance.now();

function observeSidecar(main) {
  const { Sidecar } = require(path.join(path.dirname(main), 'sidecar.cjs'));
  const instances = new Set();
  const stages = [];
  const lifecycle = [];
  const request = Sidecar.prototype.request;
  const emit = Sidecar.prototype.emit;
  let peakPending = 0;
  Sidecar.prototype.request = function (operation, args, ...rest) {
    instances.add(this);
    const reply = request.call(this, operation, args, ...rest);
    peakPending = Math.max(peakPending, this.pending.size);
    return reply;
  };
  Sidecar.prototype.emit = function (event, ...args) {
    const row = args[0];
    if (event === 'rehearsalTiming') stages.push(row);
    if (event === 'event' && row.op === 'surgicalRehearsal')
      lifecycle.push({ id: row.id, event: row.event, atEpochMs: epoch() });
    return emit.call(this, event, ...args);
  };
  return {
    stages, lifecycle,
    peakPending: () => peakPending,
    pids: () => [...instances].map(sidecar => sidecar.child.pid),
    stop: async () => Promise.all([...instances].map(sidecar => sidecar.stop())),
  };
}

async function alignRendererClock(js) {
  const samples = [];
  for (let i = 0; i < 7; i++) {
    const before = epoch();
    const renderer = await js('performance.now()');
    const after = epoch();
    // The sandboxed Chromium renderer can quantize performance.now().
    const clockResolutionAllowanceMs = .2;
    samples.push({ low: before - renderer - clockResolutionAllowanceMs,
      high: after - renderer + clockResolutionAllowanceMs });
  }
  const low = Math.max(...samples.map(sample => sample.low));
  const high = Math.min(...samples.map(sample => sample.high));
  if(low>high)return {valid:false,samples};
  return {valid:true,low,high,offset:(low + high) / 2,maxErrorMs:(high - low) / 2,samples};
}

// Installed in the ordinary renderer, with cheap event listeners. Artifact
// writing and independent geometry/state comparisons run after the fence.
function installPerformanceEvidence() {
  const data = window.practicePerformance = {
    active: false, input: null, frames: [], fences: [], publications: [],
    work: [], gpuTimers: [], motions: [],
  };
  const capture = (type, rows, convert) => document.addEventListener(type, event => {
    if (!data.active) return;
    rows.push(convert(event.detail, performance.now(), event.target));
  });
  capture('anatomy-frame', data.frames, (d, noticed, canvas) => {
    const pane=canvas.closest('.rl-viewer')?.querySelector('[data-accepted-tools]');
    return {
    at: d.at, submittedAt:d.submittedAt, noticed, serial: d.serial, cpuMs: d.cpuMs, source: d.sourceCaseHash,
    stateId: d.surgicalStateId, displayIdentity: d.displayIdentity, surgicalFrame: d.surgicalFrame,
    modelGeneration: d.modelGeneration, sourceSurfaceGeneration: d.sourceSurfaceGeneration,
    sceneId: d.sceneId, preview: d.preview, interactive: d.interactive, camera: d.cameraState,
    operativeView:pane?.dataset.operativeView,interactionMode:pane?.dataset.practiceInteraction,
    sourceShape: d.sourceShape, resources: d.resources, drawStatistics: d.drawStatistics,
    field: d.fieldOptics, displayWork: d.displayWork, labelUploads: d.labelUploads,
    renderStages: d.renderStages, surgicalAppearance:d.surgicalAppearance, fieldWork:d.fieldWork,
    estimatedAllocation: d.estimatedAllocation, surfaceCache: d.surfaceCache, workers: d.workers,
    surfaceQuality:d.surfaceQuality,sourceSurfaces:d.sourceSurfaces,
    };
  });
  capture('anatomy-gpu', data.fences, (d, at) => ({
    at, serial: d.serial, source: d.sourceCaseHash, stateId: d.surgicalStateId,
    displayIdentity: d.displayIdentity, surgicalFrame: d.surgicalFrame,
    modelGeneration: d.modelGeneration, sourceSurfaceGeneration: d.sourceSurfaceGeneration,
    sceneId: d.sceneId, preview: d.preview, completed: d.completed, pollMs: d.completionPollMs,
    fenceSubmittedAt:d.fenceSubmittedAt,completionAt:d.completionAt,fenceAfterSubmitMs:d.fenceAfterSubmitMs,
  }));
  capture('anatomy-surgical-display', data.publications, (d, at) => ({
    at, serial: d.frameSerial, source: d.sourceCaseHash, stateId: d.surgicalStateId,
    displayIdentity:d.displayIdentity, modelGeneration:d.modelGeneration, preview:d.preview,
  }));
  capture('anatomy-work', data.work, (d, at) => ({ at, ...d }));
  capture('anatomy-gpu-time', data.gpuTimers, (d, at) => ({ at, ...d }));
  const receive = event => {
    if (!event.isTrusted || !data.active) return;
    if (event.type === 'pointermove') {
      if (data.motion)data.motions.push({at:performance.now(),x:event.clientX,y:event.clientY,buttons:event.buttons});
      return;
    }
    if (data.input?.expected!==event.type||data.input.trusted)return;
    const target = event.target.closest?.('button,select,input');
    const label = target?.getAttribute('aria-label') || target?.textContent.trim();
    if (label===data.input.label)
      data.input.trusted = { type: event.type, label, key: event.key, at: performance.now(), eventAt: event.timeStamp };
  };
  for (const type of ['click', 'keydown', 'pointerdown', 'pointermove'])
    document.addEventListener(type, receive, true);
}

function findCompletion(trace, input, source, stateId, before = Infinity) {
  const publication = trace.publications.find(item =>
    item.at >= input.at && item.at < before && item.source === source && item.stateId === stateId && !item.preview);
  if (!publication) return null;
  const fence = trace.fences.find(item => item.serial === publication.serial &&
    item.stateId === stateId && item.source === source && item.completed &&
    item.at >= input.at && item.at <= publication.at && !item.preview);
  const frame = trace.frames.find(item => item.serial === publication.serial &&
    item.stateId === stateId && item.source === source &&
    item.at >= input.at && item.at <= publication.at && !item.preview);
  if(frame&&fence&&(frame.displayIdentity!==fence.displayIdentity||
    frame.modelGeneration!==fence.modelGeneration||frame.sceneId!==fence.sceneId))return null;
  if(frame&&publication.displayIdentity!==undefined&&frame.displayIdentity!==publication.displayIdentity)return null;
  if(frame&&publication.modelGeneration!==undefined&&frame.modelGeneration!==publication.modelGeneration)return null;
  return frame && fence ? { frame, fence, publication } : null;
}

function viewerFramebuffer() {
  const pane=document.querySelector('[data-accepted-tools]');
  const canvas=pane?.closest('.rl-viewer')?.querySelector('canvas.rl-viewer-canvas');
  if(!canvas)throw Error('Missing operative viewer canvas');
  const bounds=canvas.getBoundingClientRect();
  const gl=canvas.getContext('webgl2');
  if(!gl||gl.isContextLost())throw Error('Missing live operative WebGL drawing buffer');
  return {dpr:devicePixelRatio,canvasCss:{width:bounds.width,height:bounds.height},
    canvasPixels:{width:canvas.width,height:canvas.height},
    drawingBuffer:{width:gl.drawingBufferWidth,height:gl.drawingBufferHeight},
    drawingBufferPerCssPixel:{x:gl.drawingBufferWidth/bounds.width,y:gl.drawingBufferHeight/bounds.height}};
}

function beginGesture() {
  const data=window.practicePerformance;
  const start={frameIndex:data.frames.length,fenceIndex:data.fences.length,motionIndex:data.motions.length};
  const panel=document.querySelector('[data-practice-proposed-position]');
  const pose=()=>({at:performance.now(),proposed:JSON.parse(panel.dataset.practiceProposedPosition),
    accepted:JSON.parse(panel.dataset.practiceAcceptedPosition),stateId:panel.dataset.practiceStateId});
  data.poseChanges=[pose()];
  data.poseObserver=new MutationObserver(()=>data.poseChanges.push(pose()));
  data.poseObserver.observe(panel,{attributes:true,attributeFilter:['data-practice-proposed-position',
    'data-practice-accepted-position','data-practice-state-id']});
  data.motion=true;
  return start;
}

function endGesture(start,identity) {
  const data=window.practicePerformance;
  data.motion=false;
  data.poseObserver.disconnect();
  delete data.poseObserver;
  const poses=data.poseChanges;
  delete data.poseChanges;
  const moves=data.motions.slice(start.motionIndex).filter(row=>row.buttons===1);
  const first=moves[0]?.at,last=moves.at(-1)?.at;
  const frames=data.frames.slice(start.frameIndex).filter(row=>row.at>=first&&row.at<=last&&row.source===identity.source);
  const usesAccepted=frames.every(row=>row.stateId===identity.stateId);
  const serials=new Set(frames.map(row=>row.serial));
  const relevant=data.fences.slice(start.fenceIndex).filter(row=>row.source===identity.source&&serials.has(row.serial));
  const completed=relevant.filter(row=>row.completed&&row.stateId===identity.stateId);
  const intervals=rows=>rows.slice(1).map((row,i)=>row.at-rows[i].at);
  return { first,last,poses,receivedMoves:moves.length,usesAccepted,
    renderSerials:frames.map(row=>row.serial),completedSerials:completed.map(row=>row.serial),
    failedFenceSerials:relevant.filter(row=>!row.completed).map(row=>row.serial),
    sourceMismatches:relevant.filter(row=>row.stateId!==identity.stateId).length,
    deliveredIntervalsMs:intervals(moves),submissionIntervalsMs:intervals(frames),completedIntervalsMs:intervals(completed),
    submittedCameras:frames.map(row=>row.camera),
    internalSurfaceTargets:[...new Set(frames.filter(row=>row.surfaceQuality).map(row=>JSON.stringify(row.surfaceQuality)))]
      .map(row=>JSON.parse(row)),
    proposedTransformSerials:frames.filter(row=>row.interactionMode==='translate').map(row=>row.serial) };
}

async function sampleGesture({ js, send, point, identity, kind }) {
  const {x,y}=point;
  const invoke=(type,extra)=>send('dispatchMouseEvent',{type,x,y,...extra});
  await invoke('mouseMoved');
  const start=await js(`(${beginGesture.toString()})()`);
  await invoke('mousePressed',{button:'left',buttons:1,clickCount:1});
  const scheduledStart=performance.now(),moves=240,intervalMs=1000/60,outstandingLimit=8;
  const sent=[],skipped=[],pending=[],errors=[];
  let outstanding=0,peakOutstanding=0;
  for(let i=1;i<=moves;i++){
    const due=i*intervalMs;
    const until=scheduledStart+due-performance.now();
    if(until>0)await delay(until);
    if(outstanding===outstandingLimit){skipped.push(i);continue;}
    const moved=performance.now()-scheduledStart;
    sent.push({i,dueMs:due,dispatchMs:moved});
    outstanding++;
    peakOutstanding=Math.max(peakOutstanding,outstanding);
    pending.push(invoke('mouseMoved',{x:x+Math.round(Math.sin(i*Math.PI/30)*27),
      y:y+Math.round(Math.sin(i*Math.PI/40)*9),buttons:1})
      .catch(error=>errors.push(String(error))).finally(()=>{outstanding--;}));
  }
  await Promise.all(pending);
  await invoke('mouseReleased',{button:'left',buttons:0,clickCount:1});
  await delay(150);
  assert.deepEqual(errors,[]);
  const observed=await js(`(${endGesture.toString()})(${JSON.stringify(start)},${JSON.stringify(identity)})`);
  assert(observed.receivedMoves>1&&observed.completedSerials.length>1,'Need trusted motion and matching GPU observations');
  assert(observed.usesAccepted&&observed.sourceMismatches===0,'A gesture rendered the wrong accepted state');
  assert(observed.poses.every(row=>row.stateId===identity.stateId&&
    JSON.stringify(row.accepted)===JSON.stringify(observed.poses[0].accepted)));
  if(kind==='proposal'){
    assert(observed.poses.some(row=>JSON.stringify(row.proposed)!==JSON.stringify(row.accepted)),
      'Gesture must move the proposed instrument');
    assert(observed.proposedTransformSerials.length,'No frame submitted while the proposed transform was active');
  }
  else assert(new Set(observed.submittedCameras.map(camera=>JSON.stringify(camera))).size>1,
    'Gesture must move the actual submitted camera');
  return {kind,scheduledMoves:moves,intervalMs,sent,skipped,peakOutstanding,lostBeforeDelivery:sent.length-observed.receivedMoves,...observed};
}

async function runManualInputControl(ui,setupPosition) {
  const {click,key,mouse,press,byName,point,js,read,report}=ui;
  await click('right hand');
  const origin=read().witness, anatomy=read().anatomyDigest, slot='right';
  const tip=state=>state.tools[slot].position;
  const distance=(a,b)=>Math.hypot(...a.map((n,i)=>n-b[i]));
  assert.equal(origin.position,setupPosition);
  assert.equal(origin.tools[slot].instrument,'scalpel');
  assert.equal(origin.tools[slot].inserted,false,'Start with the scalpel parked outside tissue');
  const jogs=[];
  for(const direction of ['ArrowRight','ArrowLeft','ArrowRight','ArrowLeft']){
    const before=read().witness;
    await mouse(await point(byName('Instrument jog pad')));
    await key(direction,direction,direction==='ArrowRight'?39:37);
    const {proposed,keyInput}=await js(`({proposed:JSON.parse(document.querySelector('[data-practice-proposed-position]').dataset.practiceProposedPosition),
      keyInput:window.manualEvidence.inputs.findLast(e=>e.type==='keydown'&&e.label==='Instrument jog pad')})`);
    assert.equal(keyInput?.key,direction,'Missing trusted keyboard jog');
    assert(Math.abs(distance(proposed,tip(before))-.5)<1e-6);
    const accepted=await press('Move tool');
    assert(distance(proposed,tip(accepted))<1e-6);
    jogs.push({direction,proposed,keyInput,stateId:accepted.stateId,clickToVisibleMs:report.actions.at(-1).visibleMs});
  }
  assert(distance(tip(read().witness),tip(origin))<1e-6);
  await click('Hold controls');
  const holds=[];
  for(const label of ['Hold to advance','Hold to retract']) holds.push(await runHeldStroke(ui,label));
  const end=read().witness;
  assert(distance(tip(end),tip(origin))<1e-6);
  assert.equal(read().anatomyDigest,anatomy,'Manual exterior motion changed the tissue state');
  return {originStateId:origin.stateId,finalStateId:end.stateId,anatomyDigest:anatomy,
    initialTip:tip(origin),finalTip:tip(end),jogs,holds};
}

async function runHeldStroke(ui,label) {
  const {point,byName,read,js,send,wait,report}=ui;
  const slot='right',stationary=label==='Hold to apply';
  const tip=state=>state.tools[slot].position;
  const distance=(a,b)=>Math.hypot(...a.map((n,i)=>n-b[i]));
  const {x,y}=await point(byName(label));
  const rows=[];
  let before=read().witness,release;
  await js(`(()=>{
    const panel=document.querySelector('[data-practice-proposed-position]'),data=window.practicePerformance;
    data.holdProposals=[];
    data.holdObserver=new MutationObserver(()=>{
      if(panel.dataset.practiceProposedPosition!==panel.dataset.practiceAcceptedPosition)
        data.holdProposals.push({at:performance.now(),before:panel.dataset.practiceStateId,
          position:JSON.parse(panel.dataset.practiceProposedPosition)});
    });
    data.holdObserver.observe(panel,{attributes:true,attributeFilter:['data-practice-proposed-position']});
  })()`);
  ui.observe((action,outcome,witness,received,ipcMs,request)=>{
    const result={requested:action,status:outcome.status,completedFraction:outcome.completedFraction,
      eventKinds:[...new Set(outcome.events.map(e=>e.kind))],events:outcome.events,witness,backendResponseEpochMs:received,ipcMs};
    ui.checkAction(before,witness,result,action);
    assert.equal(request.expectedStateId,before.stateId);
    assert.equal(result.status,'accepted');
    assert.equal(action.operation,stationary?'apply':'move');assert.equal(action.slot,slot);
    assert.equal(action.duration,.1);assert.equal(action.path?.length,1);
    assert(distance(action.path[0].position,tip(witness))<1e-6);
    const alignment=action.path[0].quaternion.reduce((sum,n,i)=>sum+n*before.tools[slot].quaternion[i],0);
    assert(Math.abs(1-Math.abs(alignment))<1e-8,'Held motion rotated the instrument');
    assert.deepEqual(witness.tools.left,before.tools.left);
    assert(Math.abs(distance(tip(before),tip(witness))-(stationary?0:.5))<1e-6);
    rows.push({label,heldInput:true,before:before.stateId,result,requestId:request.requestId});
    before=witness;
    // Release after the third authoritative receipt, before its GPU acknowledgement
    // can re-arm another tick. Earlier release would cancel a pending engine step.
    if(rows.length===3){
      release=send('dispatchMouseEvent',{type:'mouseReleased',button:'left',buttons:0,clickCount:1,x,y});
      return release;
    }
  });
  await send('dispatchMouseEvent',{type:'mouseMoved',x,y});
  await ui.armInput('pointerdown',label);
  try {
    await send('dispatchMouseEvent',{type:'mousePressed',button:'left',buttons:1,clickCount:1,x,y});
    await wait(()=>rows.length>=3,label+' accepted ticks',12000);
    await release;
    await ui.snapshot(before);
    await wait(()=>js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold==='idle'"),label+' release');
  } finally {
    if(!release) await send('dispatchMouseEvent',{type:'mouseReleased',button:'left',buttons:0,clickCount:1,x,y});
    ui.observe(null);
  }
  assert.equal(rows.length,3);
  const {input,proposals}=await js(`(()=>{const d=window.practicePerformance;d.holdObserver.disconnect();
    delete d.holdObserver;return {input:d.input.trusted,proposals:d.holdProposals};})()`);
  assert.equal(input?.type,'pointerdown');assert.equal(input.label,label);
  for(const row of rows){
    const w=row.result.witness;
    const proposal=proposals.find(p=>p.before===row.before && distance(p.position,tip(w))<1e-6);
    if(!stationary) assert(proposal,'Missing displayed held proposal for '+row.before);
    const matched=await ui.completion(proposal??input,{caseHash:w.caseHash,stateId:w.stateId});
    row.heldEvidence={proposal,frame:matched.frame,fence:matched.fence,publication:matched.publication,
      proposalToVisibleMs:proposal?matched.fence.at-proposal.at:null};
    row.display={camera:matched.frame.camera};
    report.actions.push(row);
  }
  return {label,input,steps:rows.length,inputToFirstVisibleMs:rows[0].heldEvidence.fence.at-input.at,
    proposalToVisibleMs:rows.map(row=>row.heldEvidence.proposalToVisibleMs),visibleIntervalsMs:rows.slice(1).map((row,i)=>row.heldEvidence.fence.at-rows[i].heldEvidence.fence.at),
    states:rows.map(row=>row.result.witness.stateId)};
}

module.exports = { runHeldStroke, runManualInputControl, alignRendererClock, epoch, findCompletion, installPerformanceEvidence, observeSidecar, sampleGesture, viewerFramebuffer };
