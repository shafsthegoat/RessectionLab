'use strict';
// Page side of the hidden live harness: scripts installed in the renderer, and the episode summary they share with the reader.

// Page side: feed the run's meter with the viewer's frames (the POSE revision and FIELD revision each draws) and fences.
const install = `(()=>{if(window.__episodeHarness)return;const h=window.__episodeHarness={frames:0,fences:0,goals:[],ends:[],holdsEnded:[],stale:{},motion:{},
  wall:{sampledFrames:0,staleFrames:0,pendingFrames:0,maxAgeTicks:0},exchanges:[],longTasks:[],fieldStages:[],renderTasks:[],bandTasks:[],frameTiming:[]};
  const dependencies=new Map();
  let dependencyLoop;
  document.documentElement.dataset.episodeHarness='';
  const observer=new PerformanceObserver(list=>{for(const e of list.getEntries())h.longTasks.push({at:e.startTime,ms:e.duration});});
  observer.observe({type:'longtask'});
  // A hold the engine ended by itself (lost material, clamp force), as the renderer receives it.
  window.resectionApi?.onEvent?.(e=>{if(e?.event==='live'&&e.live?.kind==='holdEnded')h.holdsEnded.push({at:performance.now(),episodeId:e.id,slot:e.live.slot,reason:e.live.reason});});
  document.addEventListener('surgical-accepted-pose',e=>{
    const {loopId,quantum,slots,receivedAt,geometryRevision}=e.detail;
    if(loopId!==dependencyLoop){dependencies.clear();dependencyLoop=loopId;}
    if(Number.isInteger(geometryRevision)){
      dependencies.set(quantum,geometryRevision);
      if(dependencies.size>512)dependencies.delete(dependencies.keys().next().value);
    }
    // Only --cut-revisit needs a past tip position indexed by the accepted cut revision.
    if(h.rightPoses&&slots.right?.inserted) {
      if(h.poseEpisode!==loopId){h.rightPoses.clear();h.poseEpisode=loopId;}
      h.rightPoses.set(quantum,slots.right.position);
    }
    if(slots.right?.contact&&h.firstRightContact?.episodeId!==loopId)
      h.firstRightContact={episodeId:loopId,revision:quantum,at:receivedAt};
  });
  // Read the actual committed DOM before submission's matching GPU fence.
  // Progress messages and unmounted/occluded-by-scroll rows are not evidence.
  // The ancestors that can cut a row off, found once a row: asking every ancestor on every frame made most of the page's DOM garbage.
  const clips=new WeakMap(),clipping=node=>{let list=clips.get(node);if(!list){clips.set(node,list=[]);
    for(let p=node.parentElement;p;p=p.parentElement)if(getComputedStyle(p).overflowY!=='visible')list.push(p);}return list;};
  const shown=node=>{
    if(!node?.checkVisibility({visibilityProperty:true,opacityProperty:true}))return false;
    const r=node.getBoundingClientRect();
    if(r.width<=0||r.height<=0||r.bottom<=0||r.top>=innerHeight||r.right<=0||r.left>=innerWidth)return false;
    for(const p of clipping(node))if(p.scrollHeight>p.clientHeight){
      const b=p.getBoundingClientRect();
      if(r.bottom<=b.top||r.top>=b.bottom)return false;
    }
    return true;
  };
  const cards=id=>{
    const readings={};
    for(const card of document.querySelectorAll('.sandbox-hand[data-engine]')){
      if(card.dataset.engine!==id)continue;
      const tool=card.querySelector('.sandbox-hand-pick span'),state=card.querySelector('.sandbox-hand-state'),holding=card.querySelector('.sandbox-holding'),depth=card.querySelector('.sandbox-depth');
      const stamp=node=>({revision:Number(node.dataset.revision),inputSeq:Number(node.dataset.sequence)});
      readings[card.dataset.hand]={...stamp(card),instrument:card.dataset.instrument,
        tool:shown(tool)?tool.textContent:'',state:shown(state)?state.textContent:'',...(holding&&shown(holding)?{holding:holding.textContent}:{}),
        ...(depth?.dataset.engine===id&&shown(depth)?{depth:{...stamp(depth),text:depth.textContent}}:{})};
    }
    return readings;
  };
  document.addEventListener('anatomy-frame',e=>{const run=globalThis.__resectionlabEpisode,d=e.detail,eng=d.engineFrame;
    if(!run||run.finished)return;
    const pose=/^episode:([^:]+):/.exec(eng?.poseStateId??'');
    if(pose?.[1]!==run.id){
      if(run.meter.native){
        const seen=cards(run.id);
        if(Object.keys(seen).length)run.meter.frame(d.serial,{episodeId:run.id,cards:seen,cardOnly:true,
          at:d.submittedAt,frameStartedAt:d.at,poseRevision:-1,fieldRevision:null,slots:null,removal:null});
      }
      return;
    }
    for(const row of d.sourceAsync??[])h.bandTasks.push(row);
    if(d.cpuMs>=8)h.renderTasks.push({at:d.at,ms:d.cpuMs,revision:eng.poseRevision,...d.renderStages,
      labelUploads:d.labelUploads,resources:d.resources,displayWork:d.displayWork,surgicalAppearance:d.surgicalAppearance});
    h.resources={gpu:d.resources,estimatedAllocation:d.estimatedAllocation};
    const m=/^episode:[^:]+:(\\d+)(?::\\d+)?$/.exec(eng.settledStateId??'');
    run.meter.frame(d.serial,{episodeId:pose[1],cards:run.meter.native?cards(run.id):undefined,at:d.submittedAt,poseAdmittedAt:d.episodePoseAdmittedAt,frameStartedAt:d.at,poseRevision:eng.poseRevision??-1,
      requiredGeometry:dependencyLoop===pose[1]?dependencies.get(eng.poseRevision):undefined,
      wallFieldRevision:d.episodeWall?.episodeId===pose[1]?d.episodeWall.fieldRevision:undefined,
      trigger:d.trigger,gpuTimingSupported:d.gpuTimingSupported,
      fieldRevision:m?Number(m[1]):eng.settledStateId?0:null,wallRevision:d.episodeWall?.wallRevision,geometryStale:d.episodeGeometryStale,
      contentRevision:d.episodeContent?.episodeId===pose[1]?d.episodeContent.revision:null,
      contentLiquidPending:!!d.fieldOptics?.liquidPending,
      ...((eng.settledStateId||d.episodeContent?.episodeId===pose[1])&&d.episodeFluidRevision!=null&&d.fieldOptics&&!d.fieldOptics.liquidPending?
        {liquid:{revision:d.episodeFluidRevision,drawn:JSON.stringify((d.fieldOptics.levelBodies??[])
          .map(b=>[b.id,b.drawn,b.levelMm,b.cells,b.bloodShare]))}}:{}),
      slots:eng.slots,removal:eng.settledStateId?eng.removal:null});
    h.submittedPose={serial:d.serial,episodeId:run.id,revision:eng.poseRevision??-1};
    if(eng.slots?.right)h.lastDrawnFrame={serial:d.serial,poseRevision:eng.poseRevision,
      wallRevision:d.episodeWall?.wallRevision,settled:!!eng.settledStateId,slots:eng.slots,removal:eng.removal};
    if(eng.poseRevision!==null)for(const [slot,hand] of Object.entries(eng.slots??{})){
      const s=h.motion[slot]??={position:hand.position,maxMm:0};
      s.maxMm=Math.max(s.maxMm,Math.hypot(...hand.position.map((p,i)=>p-s.position[i])));
      const g=h.gesture;
      if(g?.slot===slot){
        g.position??=hand.position;
        g.maxMm=Math.max(g.maxMm,Math.hypot(...hand.position.map((p,i)=>p-g.position[i])));
      }
    }
    for(const field of JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.episodeStale??'[]')){
      const s=h.stale[field]??={from:d.submittedAt,last:d.submittedAt,frames:0};s.last=d.submittedAt;s.frames++;
    }
    h.frames++;});
  document.addEventListener('anatomy-gpu',e=>{const run=globalThis.__resectionlabEpisode;if(run&&!run.finished&&e.detail.completed!==false){run.meter.fence(e.detail.serial,e.detail.completionAt);h.fences++;
    const {serial,checks,duringInstall,fenceSubmittedAt,completionAt}=e.detail;
    if(checks)h.frameTiming.push({serial,checks,duringInstall,fenceSubmittedAt,completionAt});
    if(h.submittedPose?.serial===serial)h.completedPose=h.submittedPose;}});
  document.addEventListener('anatomy-gpu-time',e=>{
    const {serial,milliseconds}=e.detail;
    if(Number.isFinite(milliseconds)&&globalThis.__resectionlabEpisode?.meter.native)h.frameTiming.push({serial,gpuMs:milliseconds});
  });
  document.addEventListener('anatomy-gpu',e=>{const run=globalThis.__resectionlabEpisode,wall=e.detail.episodeWall;
    if(!run||run.finished||!e.detail.completed||wall?.episodeId!==run.id)return;
    if(wall.pending)h.wall.pendingFrames++;
    if(wall.ageTicks!==null){h.wall.sampledFrames++;if(wall.ageTicks>0)h.wall.staleFrames++;
      h.wall.maxAgeTicks=Math.max(h.wall.maxAgeTicks,wall.ageTicks);}});
  document.addEventListener('change',e=>{
    if(e.target instanceof HTMLSelectElement&&e.target.getAttribute('aria-label')==='Practice instrument')
      h.exchanges.push({trusted:e.isTrusted,inputAt:e.timeStamp,instrument:e.target.value});
  },true);
  document.addEventListener('surgical-episode-goal',e=>h.goals.push({...e.detail,at:performance.now()}));
  h.strokes=[];document.addEventListener('surgical-episode-stroke',e=>h.strokes.push(e.detail));
  h.bring=[];for(const name of ['surgical-episode-working-site','surgical-bring-plan','surgical-bring-result','surgical-episode-contact'])document.addEventListener(name,e=>h.bring.push({event:name,...e.detail}));
  // Each request for a tool (the Bring key, a tray button), and what the cards and the destination ring then say, stamped once the page has
  // painted it. Read from the document for a few seconds after a request only.
  h.asks=[];h.answers=[];
  let asking=0,said='';
  const ask=(kind,e,tool)=>{asking=performance.now()+8000;h.asks.push({kind,at:e.timeStamp,...(tool?{tool}:{})});};
  document.addEventListener('keydown',e=>{if(e.code==='KeyF'&&!e.repeat)ask('bring',e);},true);
  document.addEventListener('click',e=>{const tool=e.target.closest?.('.sandbox-tool');if(tool)ask('exchange',e,tool.getAttribute('aria-label'));},true);
  new MutationObserver(()=>{
    if(performance.now()>asking)return;
    const hands=Object.fromEntries([...document.querySelectorAll('.sandbox-hand')].map(card=>[card.dataset.hand,{
      tool:card.querySelector('.sandbox-hand-pick span')?.textContent??'',progress:card.querySelector('.sandbox-progress')?.textContent??null,
      stopped:card.querySelector('.sandbox-reason[role=alert]')?.textContent??null,
      ring:!!document.querySelector('[data-arriving="'+card.dataset.hand+'"]:not([hidden])')}]));
    const now=JSON.stringify(hands);
    if(now===said)return;
    said=now;
    requestAnimationFrame(()=>setTimeout(()=>h.answers.push({at:performance.now(),hands}),0));
  }).observe(document.documentElement,{childList:true,subtree:true,characterData:true});
  document.addEventListener('surgical-accepted-field',e=>{h.lastView=e.detail.view;});
  h.readRun=()=>{
    const run=globalThis.__resectionlabEpisode;
    if(!run)return null;
    if(h.clock?.valid)run.meter.rendererEpochOffset=h.clock.offset;
    const l=run.log,{frames,fences,motion,stale,wall,longTasks}=h;
    const fieldStages=h.fieldStages.filter(t=>t.at>=l.startedAt&&(!t.episodeId||t.episodeId===run.id));
    const renderTasks=h.renderTasks.filter(t=>t.at>=l.startedAt);
    const bandTasks=h.bandTasks.filter(t=>t.doneAt>=l.startedAt);
    const overlaps=(task,stage)=>stage.at<task.at+task.ms&&stage.at+stage.ms>task.at;
    return {episodeId:run.id,meter:run.meter.summary(),sent:l.sent.length,refused:l.refused,poses:l.poses.length,
      behindPoses:l.poses.filter(p=>p.behind).length,fields:l.fields.filter(f=>!f.skipped).length,fieldsSkipped:l.fields.filter(f=>f.skipped).length,
      fieldApplyMs:l.fields.filter(f=>!f.skipped).map(f=>f.applyMs),goals:l.goals.length,rates:l.rates,started:l.started??null,
      fieldApplications:l.fields.map(row=>({...row,stages:fieldStages.filter(stage=>stage.revision===row.revision||
        stage.revision===undefined&&overlaps(row,stage))})),fieldStages,bandTasks,
      firstRightContact:h.firstRightContact?.episodeId===run.id?h.firstRightContact:null,
      failure:l.failure??run.failed??null,harness:{frames,fences,motion,stale,wall,longTasks:longTasks.filter(t=>t.at>=l.startedAt)
        .map(t=>({...t,fields:fieldStages.filter(s=>overlaps(t,s)),render:renderTasks.filter(s=>overlaps(t,s)),
          bands:bandTasks.filter(s=>overlaps(t,{at:s.doneAt-(s.mainMs??0),ms:(s.mainMs??0)+(s.followMs??0)}))}))},
      sentInputs:l.sent.map(({at,seq,slot,goal,refused})=>({at,seq,slot,kind:goal?.kind??null,refused:!!refused}))};
  };
  document.addEventListener('surgical-episode-end',e=>{
    const end={episodeId:e.detail.episodeId,summary:e.detail.summary,failure:e.detail.failure,at:performance.now()};
    h.ends.push(end);
    if(end.failure||end.summary?.status==='failed')h.failedRun??=h.readRun();
  });
  return true;})()`;

// The page and the post-session reader use exactly the same classification.
function summarizeEpisode(run, latency, mixed = false) {
  const l = run.log;
  const began = performance.now(), summary = run.meter.summary();
  const effect = e => ({status: e.status, movedMm: e.movedMm, removedSubSamples: e.removedSubSamples, removedCells: e.removedCells,
    aspiratedMm3: e.aspiratedMm3, irrigatedMm3: e.irrigatedMm3, noEffectReason: e.noEffectReason, contactStop: e.contactStop, outcomeClass: e.outcomeClass,
    removedByLabel: e.removedByLabel, removalLaw: e.removalLaw, noRemovalReason: e.noRemovalReason,
    ...(mixed ? {revision: e.revision, operation: e.operation, instrument: e.acceptedHand?.instrument,
      ...(e.contactStop && e.acceptedHand?.instrument === 'cranial_drill' ? {acceptedHand: e.acceptedHand} : {})} : {})});
  return {episodeId: run.id, startedAt: l.startedAt, finished: run.finished, paused: run.paused, readMs: 0, sent: l.sent.length, refused: l.refused,
    ...(latency ? {latency: {...run.meter.latencyTrace(), matches: summary.matches, drawnTool: summary.drawnTool, firstVisible: summary.firstVisible, fieldOrCard: summary.fieldOrCard, ...(run.meter.native ? {engineResponse: summary.engineResponse} : {}), cutDisplay: summary.cutDisplay, fields: l.fields,
      commands: summary.commandEvidence.map(({seq, slot, inputAt, sentAt, kind, eventTimed, transport, responseEvidence, classificationEvidence, engineEffects, outcome, next}) =>
        ({seq, slot, inputAt, sentAt, kind, eventTimed, transport, responseEvidence, classificationEvidence, first: engineEffects?.[0], last: engineEffects?.at(-1), outcome, next})),
      native: l.rates.flatMap(row => row.nativeLatency ?? [])}} : {}),
    poses: l.poses.length, behindPoses: l.poses.filter(p => p.behind).length,
    rates: l.rates.map(r => ({at: r.at, ticksPerSecond: r.ticksPerSecond, simulatedOverWall: r.simulatedOverWall, behindTicks: r.behindTicks,
      tickMs: r.tickMs && {p50: r.tickMs.p50, p95: r.tickMs.p95, max: r.tickMs.max}, publishMs: r.publishMs && {p50: r.publishMs.p50, p95: r.publishMs.p95, max: r.publishMs.max}})),
    meter: {inputs: summary.inputs, measured: summary.measured, commands: summary.commands, responseMs: summary.responseMs, staleGeometry: summary.staleGeometry,
      displayFps: summary.displayFps, tickRate: summary.tickRate, simulatedOverWall: summary.simulatedOverWall, unmatched: summary.unmatched,
      commandEvidence: summary.commandEvidence.map(c => ({seq: c.seq, slot: c.slot, kind: c.kind, inputAt: c.inputAt, sentAt: c.sentAt, ms: c.ms, reason: c.reason,
        classificationEvidence: c.classificationEvidence, firstVisibleMs: c.firstVisibleMs, firstVisibleEvidence: c.firstVisibleEvidence,
        responseMs: c.responseMs, responseEvidence: c.responseEvidence,
        fieldOrCardEvidence: c.fieldOrCardEvidence, fieldOrCardMs: c.fieldOrCardMs, effects: (c.engineEffects ?? []).map(effect),
        outcome: c.outcome && {status: c.outcome.status, outcomeClass: c.outcome.outcomeClass, reason: String(c.outcome.reason ?? '').slice(0, 120)}}))},
    summarizeMs: performance.now() - began};
}

/** Page side of the session record: accepted poses, fenced frames and stale frames with their renderer times, the run's meter
 * reduced to what the aggregation needs, and a requestView that returns a digest. Runs in the renderer. */
function installSessionRecorder(latency = false, summarize = summarizeEpisode) {
  if (window.__sandboxSession) return true;
  const s = window.__sandboxSession = {fences: [], stale: [], reduced: [], poses: [], loops: [], staleSerials: new Set(), reducedSerials: new Set()};
  if (latency) {
    document.documentElement.dataset.episodeLatency = '';
    // The last rate can arrive between harvest and the terminal summary.
    s.native = {};
    s.work = [];
    document.addEventListener('anatomy-work', ({detail}) => {
      if (detail.kind.startsWith('modeled-') || detail.kind === 'source-motion-preparation')
        s.work.push({at:performance.now(), ...detail});
    });
    document.addEventListener('surgical-episode-end', e => {
      const run = globalThis.__resectionlabEpisode;
      if (run?.id === e.detail.episodeId) s.native[run.id] = run.log.rates.flatMap(row => row.nativeLatency ?? []);
    });
  }
  const loopIndex = id => { let i = s.loops.indexOf(id); if (i < 0) { i = s.loops.length; s.loops.push(id); } return i; };
  document.addEventListener('surgical-accepted-pose', e => { const d = e.detail; s.poses.push([d.receivedAt, loopIndex(d.loopId), d.quantum, d.simulatedS, d.lagS]); });
  document.addEventListener('anatomy-frame', e => { if (e.detail.episodeGeometryStale) s.staleSerials.add(e.detail.serial);
    // Drawn at the reduced resolution of a moving view (drag, wheel, flight), not at the resolution of the working picture.
    if (e.detail.interactive) s.reducedSerials.add(e.detail.serial);
    // A4: a frame presented while a newer POSE waits for its geometry (both held at the older tick), and each held POSE's wait when released.
    const hold = e.detail.episodePoseHold;
    if (hold?.held) s.heldSerials.set(e.detail.serial, hold.held);
    // Every frame's drawn tick and wall revision, with the episode they count in (a Reset starts both again).
    const tick = e.detail.engineFrame;
    if (tick?.poseRevision && tick.poseStateId?.startsWith('episode:'))
      s.drawnSerials.set(e.detail.serial, [loopIndex(tick.poseStateId.split(':')[1]), tick.poseRevision, e.detail.episodeWall?.wallRevision ?? null]);
    for (const r of hold?.released ?? []) s.poseHolds.push([r.at, r.quantum, r.geometryRevision, r.heldMs]); });
  s.heldSerials = new Map(); s.held = []; s.poseHolds = [];
  s.drawnSerials = new Map(); s.drawn = [];
  /** On request (a stream of hand poses is played): what both hands did, on the page's clock. `handPoses`: every pose the engine published, when the
   * page had it and at which simulated time, with its hold and its forces (null: the engine gave none). `handFrames`: the pose each completed frame showed, from its submission to its GPU fence. They meet at `loop` and `revision`. */
  s.recordHands = () => {
    if (s.handPoses) return;
    s.handPoses = []; s.handFrames = [];
    const waiting = new Map(), row = (h, more) => ({instrument: h.instrument, position: [...h.position], quaternion: [...h.quaternion], active: !!h.active, inserted: !!h.inserted, ...more});
    const both = (slots, more) => Object.fromEntries(Object.entries(slots ?? {}).filter(([, h]) => h?.position && h.quaternion).map(([slot, h]) => [slot, row(h, more(h))]));
    document.addEventListener('surgical-accepted-pose', ({detail: d}) => s.handPoses.push({at: d.receivedAt, loop: loopIndex(d.loopId), revision: d.quantum, simulatedS: d.simulatedS, inputSeq: d.inputSeq ?? null,
      slots: both(d.slots, h => ({jawOpeningMm: h.jawOpeningMm ?? null, grip: h.grip ?? null, held: h.held ?? null,
        contactLimited: h.contactLimited ?? null, softReactionN: h.softReactionN ?? null, stopForceN: h.stopForceN ?? null, reactionN: h.reactionN ?? null}))}));
    document.addEventListener('anatomy-frame', ({detail: d}) => {
      const e = d.engineFrame;
      if (e?.poseStateId?.startsWith('episode:') && e.poseRevision != null) waiting.set(d.serial, {serial: d.serial, startedAt: d.at, submittedAt: d.submittedAt, loop: loopIndex(e.poseStateId.split(':')[1]), revision: e.poseRevision, slots: both(e.slots, h => ({visible: !!h.visible, jawOpeningMm: h.jawOpeningMm ?? null}))});
    });
    document.addEventListener('anatomy-gpu', ({detail: d}) => {
      const frame = waiting.get(d.serial);
      if (!frame) return;
      waiting.delete(d.serial);
      if (d.completed !== false && Number.isFinite(d.completionAt)) s.handFrames.push({...frame, completedAt: d.completionAt});
    });
  };
  // Each episode's first frame that draws it whole (wall, liquid and removal of one revision, nothing pending), at its GPU fence. After a
  // Reset this is when the baseline is back on the screen; `running` comes earlier.
  s.firstComplete = {};
  const whole = new Map();
  document.addEventListener('anatomy-frame', ({detail: d}) => {
    const id = d.episodeContent?.episodeId;
    if (!id || s.firstComplete[id] || d.episodeGeometryStale || d.fieldOptics?.liquidPending) return;
    whole.set(d.serial, {episodeId: id, revision: d.episodeContent.revision, removal: d.engineFrame?.removal ?? null});
  });
  document.addEventListener('anatomy-gpu', ({detail: d}) => {
    const row = whole.get(d.serial);
    if (!row || d.completed === false || !Number.isFinite(d.completionAt)) return;
    s.firstComplete[row.episodeId] ??= {...row, at: d.completionAt};
    whole.clear();
  });
  document.addEventListener('anatomy-gpu', e => {
    const d = e.detail;
    if (d.completed === false || !Number.isFinite(d.completionAt)) return;
    s.fences.push(d.completionAt);
    if (s.staleSerials.has(d.serial)) s.stale.push(d.completionAt);
    s.staleSerials.delete(d.serial);
    if (s.reducedSerials.delete(d.serial)) s.reduced.push(d.completionAt);
    const drawn = s.drawnSerials.get(d.serial);
    if (drawn) { s.drawn.push([d.completionAt, ...drawn]); s.drawnSerials.delete(d.serial); }
    const held = s.heldSerials.get(d.serial);
    if (held) { s.held.push([d.completionAt, held.quantum, held.drawn, held.geometryRevision, held.settled]); s.heldSerials.delete(d.serial); }
  });
  // The engine's own removal counters as they arrive (the app dispatches them from the inputEffects rows in harness mode).
  s.removed = [];
  document.addEventListener('surgical-episode-removal', e => { for (const r of e.detail.removed) s.removed.push([performance.now(), r.slot, r.subSamples, r.cells]); });
  s.removedSince = (at, slot) => s.removed.filter(r => r[0] >= at && (!slot || r[1] === slot)).reduce((a, r) => ({subSamples: a.subSamples + r[2], cells: a.cells + r[3]}), {subSamples: 0, cells: 0});
  s.read = () => {
    const run = s.ending ?? globalThis.__resectionlabEpisode;
    s.ending = null;
    if (!run) return null;
    const h = window.__episodeHarness;
    if (h.clock?.valid) run.meter.rendererEpochOffset = h.clock.offset;
    return summarize(run, latency);
  };
  s.view = async (fields, limitMs = 120000) => {
    const run = globalThis.__resectionlabEpisode;
    if (!run || run.finished) return {error: 'no running episode'};
    const began = performance.now();
    let timer;
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve('timeout'), limitMs); });
    const event = await Promise.race([run.requestView(fields), timeout]);
    clearTimeout(timer);
    const ms = performance.now() - began;
    if (event === 'timeout' || !event) return {error: event ?? 'requestView refused', ms};
    if (event.error) return {error: event.error.code + ': ' + event.error.message, ms};
    const v = event.view ?? {}, field = v.cusaV4?.removalFieldV1;
    const number = x => typeof x === 'number' ? x : Number.isFinite(x?.volumeMm3) ? x.volumeMm3 : Number.isFinite(x?.volume) ? x.volume : 0;
    return {ms, revision: event.revision, stateId: v.stateId, removed: v.removed ?? null, removedSubSamples: field?.removedSubSamples ?? null,
      holds: Object.fromEntries(Object.entries(v.holds ?? {}).map(([key, hold]) => [key, hold?.cells ?? []])),
      fluidMm3: v.fluid ? Object.values(v.fluid).reduce((a, x) => a + number(x), 0) : null, fluidCells: v.fluid ? Object.keys(v.fluid).length : null,
      exposure: v.operativeExposureV1 ? Object.fromEntries(Object.entries(v.operativeExposureV1.bodies ?? {}).map(([k, b]) => [k, {heldBy: b.heldBy, status: b.status}])) : null,
      native: v.nativeWorldV1 ?? null, viewKeys: Object.keys(v), at: performance.now()};
  };
  return true;
}

module.exports = {install, summarizeEpisode, installSessionRecorder};
