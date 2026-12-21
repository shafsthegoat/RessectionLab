'use strict';
// --episode of verify-live-practice.cjs: one persistent revision-3 episode (src/surgical-episode-run.ts) driven through
// the production controls for --duration seconds, hidden. Both hands move freely (live manipulation keys), the cutter
// applies, the other hand grips (G) when it can, the panel activates and deactivates, withdraws and re-enters, and
// exchanges an instrument; every goal's end is recorded with its operator outcome class (a hold the engine
// could not take shows "No purchase."). Measured from the renderer's own record (EpisodeRun.log and .meter):
//   responseMs       production input to the GPU fence of a frame drawing its engine-accepted physical consequence
//   unmatched        inputs with no attributable change in a fenced frame
//   displayFps       fenced frames per second; tickRate and simulatedOverWall from the POSE stream
//   staleGeometry    fenced frames drawing an older FIELD revision than one received a frame interval before
//   memory           process working sets and JS heap every 10 s (growth first two samples to last two)
// Nothing here moves a tool or changes a state except through the production controls.
const assert = require('node:assert/strict');
const {loadavg} = require('node:os');
const {gestureSchedule, shaft} = require('./live-scenario.cjs');
const {alignRendererClock} = require('./practice-performance-evidence.cjs');

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const keyCodes = {KeyW: ['w', 87], KeyS: ['s', 83], KeyG: ['g', 71], Space: [' ', 32], ArrowLeft: ['ArrowLeft', 37],
  ArrowRight: ['ArrowRight', 39], ArrowUp: ['ArrowUp', 38], ArrowDown: ['ArrowDown', 40], Tab: ['Tab', 9], KeyX: ['x', 88], ShiftLeft: ['Shift', 16], KeyF: ['f', 70], KeyK: ['k', 75],
  KeyL: ['l', 76], KeyQ: ['q', 81], KeyE: ['e', 69], KeyI: ['i', 73], KeyR: ['r', 82]};

// Page side: feed the run's meter with the viewer's frames (the POSE revision and FIELD revision each draws) and fences.
const install = `(()=>{if(window.__episodeHarness)return;const h=window.__episodeHarness={frames:0,fences:0,goals:[],ends:[],stale:{},motion:{},
  wall:{sampledFrames:0,staleFrames:0,pendingFrames:0,maxAgeTicks:0},exchanges:[],longTasks:[],fieldStages:[],renderTasks:[],bandTasks:[]};
  document.documentElement.dataset.episodeHarness='';
  const observer=new PerformanceObserver(list=>{for(const e of list.getEntries())h.longTasks.push({at:e.startTime,ms:e.duration});});
  observer.observe({type:'longtask'});
  const fields=new PerformanceObserver(list=>{for(const e of list.getEntries())if(e.name.startsWith('episode-field:'))
    h.fieldStages.push({stage:e.name.slice(14),at:e.startTime,ms:e.duration,...e.detail});});
  fields.observe({type:'measure'});
  document.addEventListener('surgical-accepted-pose',e=>{
    const {loopId,quantum,slots,receivedAt}=e.detail;
    if(h.rightPoses&&slots.right?.inserted) {
      if(h.poseEpisode!==loopId){h.rightPoses.clear();h.poseEpisode=loopId;}
      h.rightPoses.set(quantum,slots.right.position);
    }
    if(slots.right?.contact&&h.firstRightContact?.episodeId!==loopId)
      h.firstRightContact={episodeId:loopId,revision:quantum,at:receivedAt};
  });
  // Read the actual committed DOM before submission's matching GPU fence.
  // Progress messages and unmounted/occluded-by-scroll rows are not evidence.
  const shown=node=>{
    if(!node?.checkVisibility({visibilityProperty:true,opacityProperty:true}))return false;
    const r=node.getBoundingClientRect();
    if(r.width<=0||r.height<=0||r.bottom<=0||r.top>=innerHeight||r.right<=0||r.left>=innerWidth)return false;
    for(let p=node.parentElement;p;p=p.parentElement)if(p.scrollHeight>p.clientHeight&&getComputedStyle(p).overflowY!=='visible'){
      const b=p.getBoundingClientRect();
      if(r.bottom<=b.top||r.top>=b.bottom)return false;
    }
    return true;
  };
  const cards=id=>{
    const readings={};
    for(const card of document.querySelectorAll('.sandbox-hand[data-engine]')){
      if(card.dataset.engine!==id)continue;
      const tool=card.querySelector('.sandbox-hand-pick span'),state=card.querySelector('.sandbox-hand-state'),depth=card.querySelector('.sandbox-depth');
      const stamp=node=>({revision:Number(node.dataset.revision),inputSeq:Number(node.dataset.sequence)});
      readings[card.dataset.hand]={...stamp(card),instrument:card.dataset.instrument,
        tool:shown(tool)?tool.textContent:'',state:shown(state)?state.textContent:'',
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
      fieldRevision:m?Number(m[1]):eng.settledStateId?0:null,wallRevision:d.episodeWall?.wallRevision,geometryStale:d.episodeGeometryStale,
      contentRevision:d.episodeContent?.episodeId===pose[1]?d.episodeContent.revision:null,
      contentLiquidPending:!!d.fieldOptics?.liquidPending,
      ...(eng.settledStateId&&d.episodeFluidRevision!=null&&d.fieldOptics&&!d.fieldOptics.liquidPending?
        {liquid:{revision:d.episodeFluidRevision,drawn:JSON.stringify((d.fieldOptics.levelBodies??[])
          .map(b=>[b.id,b.drawn,b.levelMm,b.cells,b.bloodShare]))}}:{}),
      slots:eng.slots,removal:eng.settledStateId?eng.removal:null});
    if(h.rightPoses&&eng.slots?.right)h.lastDrawnFrame={serial:d.serial,poseRevision:eng.poseRevision,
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
  document.addEventListener('anatomy-gpu',e=>{const run=globalThis.__resectionlabEpisode;if(run&&!run.finished&&e.detail.completed!==false){run.meter.fence(e.detail.serial,e.detail.completionAt);h.fences++;}});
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

function episodeCoverage({measured,phases,outcomes}) {
  const episodeId=measured?.episodeId;
  const matches=(measured?.meter?.matches??[]).filter(row=>row.episodeId===episodeId&&Number.isSafeInteger(row.seq)&&row.seq>0);
  const performed=phases.filter(p=>/^(left|right)-\d+$/.test(p.name));
  const matchesPhase=(phase,effect)=>matches.some(row=>row.slot===phase.slot&&row.effect===effect&&row.inputAt>=phase.start&&row.inputAt<=phase.end);
  const required=['activate-0','deactivate-0','left-withdraw-0','withdraw-1','return-to-field'];
  for(const {phase} of outcomes)if(/^(park-active|activate|deactivate)-/.test(phase)&&!required.includes(phase))required.push(phase);
  const covered=Object.fromEntries(required.map(phase=>{
    const goal=outcomes.find(o=>o.phase===phase&&o.episodeId===episodeId&&o.outcomeClass==='accepted');
    return [phase,!!goal&&matches.some(row=>row.seq===goal.setSeq&&row.slot===goal.slot)];
  }));
  for(const phase of performed)covered[phase.name]=matchesPhase(phase,'move');
  for(const slot of ['left','right'])if(!performed.some(p=>p.slot===slot))covered[`${slot} steering`]=false;
  covered.carving=performed.some(phase=>phase.act&&matchesPhase(phase,'removal'));
  const missing=Object.keys(covered).filter(key=>!covered[key]);
  return {passed:!!episodeId&&(measured?.meter?.measured??0)>0&&matches.length>0&&!missing.length,passedCount:Object.keys(covered).length-missing.length,
    requiredCount:Object.keys(covered).length,covered,missing};
}

function cutRevisitCoverage({measured, phases, milestones, recording, outcomes}) {
  const removalTimes = name => {
    const phase = phases.find(phase => phase.name === name);
    return phase ? (measured?.meter.matches ?? []).filter(row => row.episodeId === measured?.episodeId &&
      row.slot === 'right' && row.effect === 'removal' && row.inputAt >= phase.start && row.inputAt <= phase.end)
      .map(row => row.inputAt) : [];
  };
  const first = removalTimes('right-0'), revisit = removalTimes('right-2');
  return first.length >= 2 && Math.max(...first) - Math.min(...first) >= 10000 && revisit.length > 0 &&
    milestones?.find(mark => mark.name === 'idle-end')?.idleSimSeconds >= 10 && recording?.failures === 0 &&
    outcomes?.some(o=>o.phase==='withdraw-after-revisit'&&o.episodeId===measured?.episodeId&&
      o.slot==='right'&&o.outcomeClass==='accepted'&&o.handCard?.matched) &&
    ['contact','mid-cut','withdrawn','idle-end','revisit','after-revisit'].every(name =>
      ['operative','oblique'].every(view => recording.milestoneStills.some(still => still.name === name && still.view === view)));
}

// A contact stop can consume an entire forward key press. Reversing for
// the full requested time then carries the working end back into air.
function reversePressMs(requested, start, displayed) {
  if(!start?.inserted||!displayed?.inserted)return requested;
  const advance=shaft(start.quaternion).reduce((d,v,i)=>d+v*(displayed.position[i]-start.position[i]),0);
  return advance<4 ? Math.min(200,requested) : requested;
}

const classes = ['applied', 'superseded', 'cancelled', 'refused', 'no-effect-by-law', 'outside-view', 'unexplained'];

/** Classify the same inputs used for latency and keep the evidence for every command sharing their timestamp. */
function classifyEpisodeInputs(evidence) {
  const inputs = new Map();
  const commands = evidence.map(row => {
    const {classification, reason: evidence} = row.classificationEvidence ??
      {classification: 'unexplained', reason: row.reason};
    const classified = {...row, classification, evidence};
    const key = row.slot + ':' + row.inputAt;
    const group = inputs.get(key) ?? [];
    group.push(classified);
    inputs.set(key, group);
    return classified;
  });
  const rows = [...inputs.values()].map(group => {
    const matched = group.filter(row => row.classification === 'applied').sort((a, b) => a.ms - b.ms)[0];
    const selected = matched ?? group.find(row => row.classification === 'unexplained') ?? group[0];
    const {seq, slot, kind, inputAt, classification, evidence} = selected;
    return {seq, slot, kind, inputAt, classification, evidence, commandSeqs: group.map(row => row.seq)};
  });
  const counts = list => Object.fromEntries(classes.map(key => [key, list.filter(row => row.classification === key).length]));
  return {counts: counts(rows), commandCounts: counts(commands), inputs: rows, commands,
    unexplained: rows.filter(row => row.classification === 'unexplained')};
}

async function run({js, q, press, point, until, wait, send, byName, hand, number, snapshot, appMetrics, durationS, seed, log,
  cutRevisit = false, onMilestone}) {
  const exchangeExternal = process.env.RESSECTIONLAB_EPISODE_EXCHANGE_EXTERNAL === '1';
  const out = {durationS, seed, loadStart:loadavg(), exchangeExternal, phases: [], outcomes: [], memory: [], episodes: [], error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1]});
  const now = () => js('performance.now()');
  const enabled = label => js(`!!(${byName(label)}) && !(${byName(label)}).matches(':disabled')`);
  const episodeId = () => js('globalThis.__resectionlabEpisode&&!globalThis.__resectionlabEpisode.finished?globalThis.__resectionlabEpisode.id:null');
  const section = "document.querySelector('[aria-label=\"Live manipulation\"]')";
  const handCard = slot => js(`([...document.querySelectorAll('.surgical-slots button')].find(b=>b.querySelector('strong')?.textContent.trim()===${q(slot+' hand')})?.textContent??'')`);
  const checkHandCard = async (slot, label) => {
    try { await wait(async () => (await handCard(slot)).includes(label), slot + ' hand card shows ' + label, 5000); }
    catch { return {expected: label, displayed: await handCard(slot), matched: false}; }
    return {expected: label, displayed: await handCard(slot), matched: true};
  };
  const handState = slot => js(`(()=>{const run=globalThis.__resectionlabEpisode,p=run&&!run.finished?run.poses.newest:null,s=p?.slots[${q(slot)}];
    return s?{instrument:s.instrument,active:s.active,inserted:s.inserted,grip:s.grip,held:s.held,position:s.position}:null})()`);
  await js(install);
  if(cutRevisit)await js('void(window.__episodeHarness.rightPoses=new Map())');
  const {valid, offset, maxErrorMs} = await alignRendererClock(js);
  out.latencyClock = {valid, offset, maxErrorMs};
  await js(`window.__episodeHarness.clock=${q(out.latencyClock)}`);
  const checkFailure = async () => {
    const end = await js(`window.__episodeHarness.ends.find(e=>e.failure||e.summary?.status==='failed')??null`);
    if (end) throw Error(end.failure ?? end.summary?.failure?.message ?? 'The sidecar episode failed.');
  };
  // Match a commanded control to its goal end in the same run, including replies that predate the IPC receipt.
  const outcome = async (slot, kinds, since, limit = 20000) => {
    const begun = Date.now();
    for (;;) {
      const row = await js(`(()=>{
        const run=globalThis.__resectionlabEpisode;
        const entry=run?.log.sent.find(s=>s.at>=${since}&&s.slot===${q(slot)}&&s.seq!==null&&${q(kinds)}.includes(s.goal?.kind));
        return entry?window.__episodeHarness.goals.find(g=>g.episodeId===run.id&&g.setSeq===entry.seq&&g.slot===entry.slot)??null:null;
      })()`);
      if (row || Date.now() - begun > limit) return row;
      const end = await js(`window.__episodeHarness.ends.find(e=>e.at>=${since}&&(e.failure||e.summary?.status==='failed'))??null`);
      if(end)throw Error(end.failure??end.summary?.failure?.message??'The sidecar episode failed.');
      await delay(50);
    }
  };
  const record = (phase, row, extra = {}) => {
    const r = {phase, at: row?.at ?? null, episodeId:row?.episodeId??null,setSeq:row?.setSeq??null,
      ...extra, goal: row?.goal ?? null, status: row?.status ?? 'no goal end', outcomeClass: row?.outcomeClass ?? null};
    out.outcomes.push(r);
    log('episode', phase, r.goal ?? '-', r.status, r.outcomeClass ?? '');
    return r;
  };
  const selectLive = async () => {
    if (!await js(`!!(${byName('Live manipulation')})`)) return false;
    await press('Live manipulation');
    return true;
  };
  const liveMode = async () => {
    if (!await selectLive()) return false;
    await until(`!!(${byName('Take instrument')}) && !(${byName('Take instrument')}).matches(':disabled')`, 10000);
    await press('Take instrument');
    await until(`(${section})?.dataset.steerEngaged==='on'`, 10000);
    const padExpr = `document.querySelector('[aria-label="Manipulation pad"]')`;
    const pad = await point(padExpr);
    await until(`document.activeElement===${padExpr}`, 5000);
    await send('dispatchMouseEvent', {type: 'mouseMoved', x: pad.x, y: pad.y});
    return true;
  };
  const putDown = async () => { if (await js(`(${section})?.dataset.steerEngaged==='on'`)) await press('Put down instrument'); };
  const milestone = async (name, evidence = {}) => {
    (out.milestones ??= []).push({name, at: await now(), ...evidence});
    await onMilestone?.(name);
  };
  // One held gesture of seeded key changes (live-scenario.gestureSchedule), all keys released at the end.
  const gesture = async (name, slot, ms, act, gesSeed, grip = false) => {
    await checkFailure();
    await hand(slot);
    if (!await liveMode()) return out.phases.push({name, slot, skipped: 'live manipulation unavailable'});
    const row = {name, slot, act, start: await now()}, down = new Set();
    await js(`window.__episodeHarness.gesture={slot:${q(slot)},position:null,maxMm:0}`);
    try {
      // The last cutting position may now be empty. Release the first forward
      // press on visible removal, a stop, or a bounded excursion through that void.
      const returning = cutRevisit && name === 'right-2';
      const removal = () => js('window.__episodeHarness.lastDrawnFrame?.removal');
      const baseline = returning && await removal();
      const drawnHand=()=>js('window.__episodeHarness.lastDrawnFrame?.slots.right??null');
      const firstPass=cutRevisit && name==='right-0' && await drawnHand();
      for (const step of gestureSchedule(ms, {act, seed: gesSeed})) {
        let holdMs=step.waitMs;
        if(firstPass && step.code==='KeyS' && !step.down && down.has('KeyS')){
          const current=await drawnHand();
          holdMs=reversePressMs(step.waitMs,firstPass,current);
          (row.reversals??=[]).push({requestedMs:step.waitMs,holdMs,position:current?.position});
        }
        await delay(holdMs);
        if (!step.code || !keyCodes[step.code]) continue;
        if (baseline && step.code === 'KeyW' && !step.down && down.has('KeyW') && !row.returnAdvance) {
          const start=Date.now();
          for (;;) {
            const current=await js(`(()=>{
              const h=window.__episodeHarness;
              return {removal:h.lastDrawnFrame?.removal,travel:h.gesture.maxMm,
                stopped:h.goals.some(g=>g.at>=${row.start}&&g.slot==='right'&&g.outcomeClass==='refused')
                  || ${section}?.dataset.steerEngaged!=='on'};
            })()`);
            if (current.stopped || current.travel >= 3 || Date.now()-start >= 1200 ||
                current.removal?.subSamples > baseline.subSamples || current.removal?.cells > baseline.cells) {
              row.returnAdvance={baseline,...current,extraMs:Date.now()-start};
              break;
            }
            await delay(50);
          }
        }
        await keyTo(step.code, step.down);
        if (step.down) down.add(step.code); else down.delete(step.code);
        if(holdMs<step.waitMs)await delay(step.waitMs-holdMs);
        if (cutRevisit && name === 'right-0') {
          if (!out.milestones?.some(mark => mark.name === 'contact')) {
            const contact = await js('window.__episodeHarness.firstRightContact??null');
            if (contact) await milestone('contact', {contact});
          }
          if (!out.milestones?.some(mark => mark.name === 'mid-cut') && await now() - row.start >= ms / 2)
            await milestone('mid-cut');
        }
      }
    } finally { for (const code of [...down, 'Space', 'KeyW', 'KeyS']) await keyTo(code, false).catch(() => {}); }
    row.maxMm=await js('window.__episodeHarness.gesture.maxMm');
    await js('void(window.__episodeHarness.gesture=null)');
    if (grip && await js(`(${section})?.textContent.includes('Hold G')`)) {
      const at = await now();
      await keyTo('KeyG', true); await delay(1500);
      record(name + '-grip', await outcome(slot, ['activate'], at), {slot});
      const released = await now();
      await keyTo('KeyG', false);
      record(name + '-grip-release', await outcome(slot, ['deactivate'], released), {slot});
    }
    await putDown();
    row.end = await now();
    out.phases.push(row);
    await checkFailure();
  };
  // A live panel control as a goal of the episode.
  const panel = async (phase, slot, label, kinds) => {
    await checkFailure();
    await hand(slot);
    // Without live manipulation the same control would record an ordinary step and no episode would start.
    assert.ok(await selectLive(), 'Live manipulation is not offered by the practice panel, so the episode cannot start');
    try { await wait(() => enabled(label), label + ' available', 7000); }
    catch { return record(phase, null, {slot, control: label, unavailable: true}); }
    const at = await now();
    await press(label);
    const result = record(phase, await outcome(slot, kinds, at), {slot, control: label});
    if(result.status==='no goal end')result.hand=await handState(slot);
    if (result.outcomeClass==='accepted'&&(result.goal==='activate'||result.goal==='deactivate')) {
      await wait(async () => (await handState(slot))?.active === (result.goal==='activate'), slot + ' activation POSE', 12000);
    }
    return result;
  };
  const exchange = async (phase, slot, instrument) => {
    await checkFailure();
    await hand(slot); await selectLive();
    try { await wait(() => enabled('Practice instrument'), 'instrument exchange available', 10000); }
    catch { return record(phase, null, {slot, instrument, unavailable: true}); }
    if(exchangeExternal){
      await press('External anatomy view');
      await until("document.querySelector('[data-accepted-tools]')?.dataset.operativeView==='external'", 10000);
      await delay(300);
    }
    const select = byName('Practice instrument');
    await point(select);
    const option = await js(`(()=>{
      const e=${select},options=[...e.options],target=options.find(o=>o.value===${q(instrument)});
      const label=target?.label.trim(),key=label?.[0]?.toLowerCase();
      if(!key||!/[a-z]/.test(key))return null;
      const ordered=[...options.slice(e.selectedIndex+1),...options.slice(0,e.selectedIndex+1)];
      if(ordered.find(o=>!o.disabled&&o.label.trim().toLowerCase().startsWith(key))!==target)return null;
      e.focus();
      return {label,key,at:performance.now()};
    })()`);
    if(!option)return record(phase, null, {slot, instrument, unavailable:true});
    const code = 'Key' + option.key.toUpperCase(), vk = code.charCodeAt(3);
    await send('dispatchKeyEvent', {type:'keyDown',key:option.key,code,text:option.key,
      windowsVirtualKeyCode:vk,nativeVirtualKeyCode:vk});
    await send('dispatchKeyEvent', {type:'keyUp',key:option.key,code,windowsVirtualKeyCode:vk,nativeVirtualKeyCode:vk});
    const input = await js(`window.__episodeHarness.exchanges.find(e=>e.inputAt>=${option.at}&&e.instrument===${q(instrument)})??null`);
    const result = input?.trusted ? await outcome(slot, ['exchange'], option.at) : null;
    return record(phase, result, {slot, instrument, input, label:option.label, external:exchangeExternal});
  };
  const sampleMemory = async () => {
    const renderer = await js(`({heap:performance.memory?{used:performance.memory.usedJSHeapSize,total:performance.memory.totalJSHeapSize}:null,
      fields:globalThis.__resectionlabEpisode?.consumer.retainedFields??null,resources:window.__episodeHarness.resources??null})`);
    // Read the inspected renderer without triggering a collection or a heap snapshot.
    const debug = require('electron').webContents.getAllWebContents().find(contents => contents.debugger.isAttached())?.debugger;
    const v8 = await debug?.sendCommand('Runtime.getHeapUsage').catch(() => null);
    out.memory.push({...appMetrics(), at: await now(), ...renderer, v8: v8 ?? null});
  };
  const proposeTip = async target => {
    const details = byName('Pose, stroke and tool settings');
    if (await js(`(${details})?.parentElement.open===false`)) await press('Pose, stroke and tool settings');
    for(const [i,axis] of ['R','A','S'].entries())await number('Tool position '+axis,+target[i].toFixed(5));
  };
  const started = Date.now(), until_ = started + durationS * 1000;
  const memoryTimer = setInterval(() => { sampleMemory().catch(() => {}); }, 10000);
  try {
    await sampleMemory();
    out.startDisplay=await snapshot();
    // A saved checkpoint can have an active hand. The app intentionally blocks taking it until it is inactive.
    for (const slot of ['right', 'left']) {
      await hand(slot);
      if (await enabled('Deactivate tool')) {
        const end = await panel('park-active-' + slot, slot, 'Deactivate tool', ['deactivate']);
        assert.equal(end.outcomeClass, 'accepted', 'Could not deactivate the saved ' + slot + ' instrument');
        await wait(async () => (await handState(slot))?.active === false, slot + ' inactive POSE', 10000);
      }
    }
    const catalog = await js(`[...(${byName('Practice instrument')})?.options??[]].map(o=>o.value)`);
    const leftStart = await js(`(${byName('left hand')})?1:0`) ? (await (async () => { await hand('left'); return js(`(${byName('Practice instrument')})?.value`); })()) : null;
    const other = catalog.find(id => id !== leftStart && /bipolar|suction|frazier/i.test(id)) ?? catalog.find(id => id !== leftStart) ?? null;
    const targets = await js(`JSON.parse(document.querySelector('[aria-label="Current rehearsal state"]')?.dataset.fieldTargets??'null')`);
    const cutter = out.startDisplay?.tools?.right;
    if (targets?.removalFieldRemovedMm3 === 0 && targets.workCentreRasMm && cutter?.inserted && cutter.quaternion) {
      const axis = shaft(cutter.quaternion);
      const distance = axis.reduce((d, v, i) => d + v * (targets.workCentreRasMm[i] - cutter.position[i]), 0);
      if (distance > .25) {
        await hand('right');
        assert.ok(await selectLive(), 'Live manipulation is unavailable for the prepared approach');
        await proposeTip(cutter.position.map((v, i) => v + axis[i] * distance));
        const approach = await panel('inactive-approach', 'right', 'Move tool', ['move']);
        if(cutRevisit&&approach.outcomeClass==='accepted'){
          await wait(async()=>{
            const accepted=(await handState('right'))?.position;
            if(accepted)approach.travelMm=Math.hypot(...accepted.map((v,i)=>v-cutter.position[i]));
            return approach.travelMm>.1;
          },'drawn tool approach moved',5000).catch(()=>{});
        }
      }
    }
    for (let cycle = 0; cutRevisit ? cycle <= 1 : Date.now() < until_; cycle++) {
      log('episode cycle', cycle, Math.round((Date.now() - started) / 1000), 's');
      if(!cutRevisit || cycle===0)
        await gesture(`right-${cycle}`, 'right', cutRevisit ? 18000 : 8000, cycle % 2 === 0, seed + cycle);
      if (!cutRevisit && Date.now() >= until_ && cycle>1) break;
      if (!cutRevisit) {
        if (leftStart) await gesture(`left-${cycle}`, 'left', 5000, false, seed + 1000 + cycle, true);
        const activation = await panel(`activate-${cycle}`, 'right', 'Activate tool', ['activate']);
        if (activation.status === 'refused') {
          // A refused safety transition holds movement until the ordinary Release tool control; the refusal still fails coverage.
          const release = await panel(`recover-${cycle}`, 'right', 'Release tool', ['release']);
          assert.equal(release.outcomeClass, 'accepted', 'Release after a refused activation failed');
          assert.ok(await js("globalThis.__resectionlabEpisode.waitForSafety('right')"));
        } else {
          await delay(1000);
          await panel(`deactivate-${cycle}`, 'right', 'Deactivate tool', ['deactivate']);
        }
      }
      if (cycle === 1) {
        // Place at the withdrawn exterior pose first. Return through a checked move toward the previous tip.
        const target=cutRevisit ? await js(`(()=>{
          const h=window.__episodeHarness, run=h.readRun();
          const cuts=run?.meter?.matches.filter(row=>row.slot==='right'&&row.effect==='removal'&&h.rightPoses.has(row.revision));
          return cuts?.length?h.rightPoses.get(cuts.at(-1).revision):null;
        })()`) : (await handState('right'))?.position;
        if(cutRevisit)assert.ok(target,'The cutting pass has no accepted pose with recorded removal');
        const w = await panel(`withdraw-${cycle}`, 'right', 'Withdraw tool', ['withdraw']);
        if (w.outcomeClass==='accepted') {
          await wait(async () => (await handState('right'))?.inserted===false, 'right withdrawn', 30000);
          w.handCard = await checkHandCard('right', 'Withdrawn');
          if(cutRevisit){
            await milestone('withdrawn');
            const simulationTime=()=>js('globalThis.__resectionlabEpisode?.poses.newest?.elapsedSeconds??null');
            const idleStart=await simulationTime();
            assert.equal(typeof idleStart,'number');
            await delay(10000);
            await wait(async()=>(await simulationTime())-idleStart>=10,'10 simulated idle seconds',45000);
            await milestone('idle-end',{idleSimSeconds:(await simulationTime())-idleStart});
          }
        }
        if (w.outcomeClass==='accepted'&&target) {
          const exterior=(await handState('right')).position;
          await proposeTip(exterior);
          const placed=await panel('exterior-placement','right','Place tool',['place']);
          if(placed.outcomeClass==='accepted'){
            // Exterior placement deliberately leaves the instrument withdrawn. A checked move inserts it.
            await wait(async()=>(await handState('right'))?.inserted===false,'right at the exterior placement',10000);
            await proposeTip(target);
            const since=await now();
            await press('Move tool');
            const end=record('return-to-field',await outcome('right',['move'],since,30000),{slot:'right'});
            if(end.outcomeClass==='accepted')await wait(async () => (await handState('right'))?.inserted===true, 'right reinserted', 5000);
            const position=(await handState('right'))?.position??exterior;
            end.inserted=(await handState('right'))?.inserted===true;
            end.travelTowardFieldMm=Math.hypot(...exterior.map((v,i)=>v-target[i]))-Math.hypot(...position.map((v,i)=>v-target[i]));
            if(end.inserted)end.handCard = await checkHandCard('right', 'Inserted');
            if(cutRevisit&&end.inserted){
              await until(`(()=>{
                const hand=window.__episodeHarness.lastDrawnFrame?.slots.right,want=${q(position)};
                return hand?.inserted&&Math.hypot(...hand.position.map((v,i)=>v-want[i]))<.25;
              })()`,10000);
              await milestone('revisit',{target,accepted:position});
              await gesture('right-2','right',6500,true,seed+2);
              const final=await panel('withdraw-after-revisit','right','Withdraw tool',['withdraw']);
              if(final.outcomeClass==='accepted'){
                await until(`(()=>{const f=window.__episodeHarness.lastDrawnFrame;
                  return f?.settled&&f.slots.right.inserted===false&&!f.slots.right.visible})()`,30000);
                final.handCard=await checkHandCard('right','Withdrawn');
                await milestone('after-revisit');
              }
            }
          }
        }
      }
      if (!cutRevisit && cycle === 0 && other && leftStart) {
        await hand('left'); await selectLive();
        const w=await panel(`left-withdraw-${cycle}`, 'left', 'Withdraw tool', ['withdraw']);
        if(w.outcomeClass==='accepted'){
          await wait(async () => (await handState('left'))?.inserted===false, 'left withdrawn', 30000);
          const ex=await exchange(`exchange-${cycle}`, 'left', other);
          if(ex.outcomeClass==='accepted'){
            await wait(async () => (await handState('left'))?.instrument===other, 'left exchanged', 15000);
            ex.handCard=await checkHandCard('left', ex.label);
            ex.confirmed=ex.input?.trusted===true&&ex.handCard.matched;
          }
          if(exchangeExternal){
            await delay(600);
            await press('Surgeon / Microscope');
          }
        }
      }
      const id = await episodeId();
      if (id && !out.episodes.includes(id)) out.episodes.push(id);
    }
  } catch (error) {
    out.error = String(error.stack ?? error);
  } finally { clearInterval(memoryTimer); }
  await sampleMemory().catch(() => {});
  // The run's own record before it ends: meter summary, goal ends, poses, fields, rate events.
  const measurement = await js(`window.__episodeHarness.failedRun??window.__episodeHarness.readRun()`);
  const {sentInputs, ...measured} = measurement ?? {};
  out.measured = measurement ? measured : null;
  out.sent = sentInputs ?? [];
  if (out.measured?.meter?.commandEvidence) {
    out.loadEnd = loadavg();
    out.inputAccounting = classifyEpisodeInputs(out.measured.meter.commandEvidence);
    delete out.measured.meter.commandEvidence;
  }
  out.coverage=episodeCoverage(out);
  // Leave: the production control ends the episode; its committed endpoint is inspected and shown.
  const stop = await js(`!!(${byName('Stop live practice')})`) ? 'Stop live practice' : 'End episode';
  if (await js(`!!(${byName(stop)})`)) {
    const at = await now();
    await press(stop);
    await wait(() => js(`window.__episodeHarness.ends.some(e=>e.at>=${at})`), 'episode end', 45000).catch(() => {});
  }
  out.ends = await js('window.__episodeHarness.ends');
  if (measured?.episodeId) {
    const seen = Math.max(-1, ...measured.fieldApplications.map(row=>row.revision));
    out.terminalFieldApplications = await js(`(()=>{
      const run=globalThis.__resectionlabEpisode;
      if(run?.id!==${q(measured.episodeId)})return [];
      return run.log.fields.filter(row=>row.revision>${seen}).map(row=>({...row,
        stages:window.__episodeHarness.fieldStages.filter(stage=>stage.revision===row.revision)}));
    })()`);
  }
  if(out.ends.at(-1)?.summary?.stateId){
    const stateId=out.ends.at(-1).summary.stateId;
    try{
      await wait(async()=>{
        const d=await snapshot();
        return d.stateId===stateId&&d.panelStateId===stateId&&d.deferredPending!=='1';
      },'committed endpoint drawn',50000);
      out.endDisplay=await snapshot();
    }catch(error){out.error??=String(error);}
  }
  // Mean of the last two samples minus the first two (MiB), per process kind and JS heap.
  const mem = out.memory;
  if (mem.length > 2) {
    const firstMinute = mem.slice(0,2), lastMinute = mem.slice(-2);
    const mean = (rows, f) => {
      const values = rows.map(f).filter(Number.isFinite);
      return values.length ? values.reduce((sum,value)=>sum+value,0) / values.length : null;
    };
    const growth = f => {
      const first = mean(firstMinute, f), last = mean(lastMinute, f);
      return {first,last,growth:first===null||last===null?null:last-first};
    };
    out.memoryGrowth = {minutes: (mem.at(-1).at - mem[0].at) / 60000,
      ...Object.fromEntries(['renderer', 'gpu', 'main', 'sidecar'].map(k => [k + 'MiB', growth(m => m[k])])),
      heapMiB: growth(m => m.heap?.used / 2 ** 20),
      v8HeapMiB: growth(m => m.v8?.usedSize / 2 ** 20),
      v8BackingMiB: growth(m => m.v8?.backingStorageSize / 2 ** 20)};
  }
  return out;
}


/** --sandbox of verify-live-practice.cjs: the Sandbox mode of Rehearse driven through its production controls with trusted
 * CDP input. The app was launched with `--sandbox` on a prepared start, so the idle episode is already running (the episode
 * harness `install` was put in the page before it started). Steps, in order: five seconds with no input; a trusted drag, a
 * held advance to contact and a held apply; Pause (clock frozen three seconds) and Resume; two hands (Tab, the tool tray by
 * trusted click, a retained retractor hold while the right hand cuts, a tray change that withdraws first, the card's reason
 * for a tool that did nothing, the fade); leaving the tab and returning (the clock continues, the state is kept); Reset (the
 * starting state id, clock zero, holds gone, the cut gone from the view); a second cut and Reset; Reset while paused. Every result is a named check; nothing is inferred from a state the user could not see. */
async function sandbox({js, q, press, until, wait, send, byName, choose, hand, shot, ipcRows, log, idleSeconds = 5}) {
  const out = {steps: [], checks: {}, stills: [], error: null, idleSeconds};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1]});
  const check = (name, value, evidence) => { out.checks[name] = !!value; out.steps.push({name, passed: !!value, ...(evidence === undefined ? {} : {evidence})});
    log('sandbox', name, value ? 'ok' : 'FAILED'); return !!value; };
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,
    baseline:s.dataset.sandboxBaseline,episode:s.dataset.episodeId??null,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;
    return {id:r.id,engine:r.log.started?(r.log.started.engine??'python'):null,paused:r.paused,poses:r.log.poses.length,sent:r.log.sent.filter(s=>s.command==='setGoal').length,
      newest:n?{revision:n.quantum,simulatedS:n.simulatedS,flags:n.flags,right:n.slots.right,left:n.slots.left}:null}})()`);
  const removal = () => js('window.__episodeHarness.lastDrawnFrame?.removal??null');
  // The engine's own removal effects matched to drawn frames (the episode meter), counted per episode.
  const removalEffects = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?r.meter.summary().matches.filter(m=>m.effect==='removal'&&m.episodeId===r.id).length:0})()`);
  const steering = () => js(`document.querySelector('[aria-label="Live manipulation"]')?.dataset.steerEngaged??null`);
  const exists = label => js(`!!(${byName(label)})`);
  const running = async () => (await ui())?.run === 'running';
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();
    return {x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)}})()`);
  const mouse = (type, x, y, buttons = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons, clickCount: type === 'mouseMoved' ? 0 : 1});
  const now = () => js('performance.now()');
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  try {
    await js('void(window.__episodeHarness.rightPoses=new Map())');   // the harness draws-frame record needs it
    await wait(async () => (await running()) && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    const start = await ui(), startEpisode = await episode(), startRemoval = await removal();
    out.start = {ui: start, episodeId: startEpisode.id, engine: startEpisode.engine, removal: startRemoval, right: startEpisode.newest?.right, left: startEpisode.newest?.left};
    check('opensRunning', start.run === 'running' && start.baseline === 'retained' && start.mode === 'operate', start);
    check('noSaveOrAddData', !await exists('Save') && !await exists('Add data'));
    check('replayAndProcedureControlsHidden', !await js(`/Replay controls|Place tool|Move tool|Apply tool|Activate tool|Observe interval|Jog and commit|Resume saved state/.test(document.querySelector('.surgical-panel')?.innerText??'')`));
    check('operateTakesInstrumentWithoutClick', !await exists('Take instrument') && await steering() === 'on', {steering: await steering()});
    await still('01-start');

    // 1. Physics evolves with no input.
    const idle0 = await episode(), t0 = await now();
    await delay(idleSeconds * 1000);
    const idle1 = await episode(), seconds = (await now() - t0) / 1000;
    const advanced = idle1.newest.simulatedS - idle0.newest.simulatedS, poseCount = idle1.poses - idle0.poses;
    out.idle = {wallSeconds: seconds, simulatedSeconds: advanced, poses: poseCount, ticksPerSecond: poseCount / seconds,
      simulatedOverWall: advanced / seconds, goalsSent: idle1.sent};
    check('idleTicksWithNoInput', poseCount >= 20 && advanced >= 1 && idle1.sent === 0, out.idle);
    check('statusShowsClock', /simulated/.test((await ui()).text), (await ui()).text);
    await still('02-idle');

    // 2. Steer: a trusted drag, a held advance to contact, a held apply.
    const cut = async label => {
      await hand('right');
      const before = await removal(), effects0 = await removalEffects(), pose0 = (await episode()).newest.right.position;
      const p = await field();
      await mouse('mouseMoved', p.x, p.y);
      await mouse('mousePressed', p.x, p.y, 1);
      // The recorded standoff plan's own small drags (7 px steps), then a short advance and a held apply while advancing.
      for (const dx of [7, 7, 14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x + 14, p.y, 0);
      await delay(400);
      const dragged = Math.hypot(...(await episode()).newest.right.position.map((v, i) => v - pose0[i]));
      await keyTo('KeyW', true);
      await delay(600);
      await keyTo('Space', true);
      await delay(3500);
      await keyTo('Space', false);
      await keyTo('KeyW', false);
      const contact = !!(await js('window.__episodeHarness.firstRightContact?.at'));
      await keyTo('KeyS', true); await delay(1100); await keyTo('KeyS', false);
      await delay(1500);
      const after = await removal();
      const effect = {label, dragMm: dragged, contact, engineRemovalEffects: (await removalEffects()) - effects0, removedSubSamples: (after?.subSamples ?? 0) - (before?.subSamples ?? 0), removedCells: (after?.cells ?? 0) - (before?.cells ?? 0), before, after};
      if (out.start.engine === 'native') effect.stroke = await js('window.__episodeHarness.strokes.at(-1)');
      out.steps.push({name: label, ...effect});
      return effect;
    };
    const first = await cut('cut-1');
    check('trustedDragMovedTool', first.dragMm > .2, first);
    check('heldApplyCut', first.engineRemovalEffects > 0 || first.removedSubSamples > 0 || first.removedCells > 0, first);
    await still('03-cut');

    // 3. Pause, frozen clock, Resume.
    const beforePause = await episode();
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused' && (await episode())?.paused === true, 'engine paused event', 15000);
    const p0 = await episode();
    await delay(3000);
    const p1 = await episode();
    check('pausedByEngineEvent', (await ui()).run === 'paused' && p1.paused === true, await ui());
    check('clockFrozenThreeSeconds', p1.newest.simulatedS === p0.newest.simulatedS && p1.poses === p0.poses && p1.newest.revision === p0.newest.revision, {p0, p1});
    check('noToolEnergisedWhilePaused', !p1.newest.right.active && !p1.newest.left.active && await steering() === 'off', {right: p1.newest.right.active, left: p1.newest.left.active, steering: await steering()});
    check('pausedHidesNothingButShowsResume', await exists('Resume') && !await exists('Pause'));
    await still('04-paused');
    await press('Resume');
    await wait(async () => (await ui())?.run === 'running' && (await episode())?.paused === false, 'engine resumed event', 15000);
    await delay(1500);
    const resumed = await episode();
    out.pause = {pausedAt: p0.newest.simulatedS, resumedAfterOneAndAHalfSeconds: resumed.newest.simulatedS, sentBefore: beforePause.sent};
    check('resumeContinuesWithoutCatchUp', resumed.newest.simulatedS > p0.newest.simulatedS && resumed.newest.simulatedS - p0.newest.simulatedS < 4, out.pause);
    check('resumeRearmsSteering', await steering() === 'on');
    await still('05-resumed');

    // 4. Two hands in one session, with trusted input only: Tab takes the left hand, the retractor comes from the tray and a
    // G hold is kept while the right hand cuts again; the right hand then changes to bipolar through the tray (the app
    // withdraws it first), and Space with nothing at its tips says why nothing happened on the hand's card.
    const handCard = (slot, what) => js(`(()=>{const e=document.querySelector('[aria-label="${slot} hand ${what}"]');return e?e.textContent.trim():null})()`);
    const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
    const pose = async slot => (await episode())?.newest?.[slot];
    const goalsSince = at => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?r.log.sent.filter(s=>s.at>=${at}&&s.command==='setGoal'&&s.slot).map(s=>({slot:s.slot,kind:s.goal.kind,instrument:s.goal.instrument??null,hasPath:!!s.goal.path,hasStroke:!!s.goal.pose,refused:!!s.refused,refusal:s.refusalReason??null})):[]})()`);
    const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null}))`);
    const watch = (selector, key) => js(`(()=>{window.__watch??={};const seen=window.__watch[${q(key)}]=new Set();(window.__watchStop??={})[${q(key)}]?.();
      const read=()=>{const e=document.querySelector(${q(selector)});if(e)seen.add(e.textContent.trim())};
      const observer=new MutationObserver(read);observer.observe(document.body,{subtree:true,childList:true,characterData:true});
      const timer=setInterval(read,25);window.__watchStop[${q(key)}]=()=>{observer.disconnect();clearInterval(timer)};return true})()`);
    const watched = key => js(`(()=>{window.__watchStop?.[${q(key)}]?.();return [...(window.__watch?.[${q(key)}]??[])]})()`);
    const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
    out.twoHands = {};
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === 'left hand', 'Tab selects the left hand', 10000);
    check('tabTakesTheLeftHand', true, {selected: await selectedHand()});
    check('tabLeavesNoGoalOnTheRightHand', !(await pose('right')).active, {right: (await pose('right'))});
    const leftBefore = await pose('left');
    out.twoHands.leftBefore = leftBefore.instrument;
    const toolAt = await now();
    await press('Brain retractor');
    await wait(async () => (await pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged into the left hand from the tray', 30000);
    // The change ends with the app bringing the new tool to the working point; steering before that would replace its goals.
    await wait(() => js(`!document.querySelector('[aria-label="Left hand progress"]')`), 'left tool change finished', 60000);
    const toolGoals = await goalsSince(toolAt);
    out.twoHands.retractorGoals = toolGoals;
    check('trayClickExchangedLeftHand', toolGoals.some(g => g.slot === 'left' && g.kind === 'exchange' && g.instrument === 'brain_retractor') && (await selectedHand()) === 'left hand', toolGoals);
    await wait(() => js(`document.querySelector('[aria-label="Left hand"]')?.textContent.includes('Brain retractor')`), 'left card names the retractor', 10000);
    await still('06-tray-retractor');
    // Bring the retractor into the field (a trusted drag, then a held advance) and take the hold with G.
    {
      const p = await field();
      await mouse('mouseMoved', p.x, p.y); await mouse('mousePressed', p.x, p.y, 1);
      for (const dx of [7, 7, 14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x + 14, p.y, 0);
      await delay(400);
      // Advance until the retractor touches tissue (up to ten seconds), so the hold has something to take.
      for (let i = 0; i < 8 && !(await pose('left')).contact; i++) await holdKey('KeyW', 1000);
      // The blade lies across the field above the tissue. Tilt the shaft about its tip (Shift and an arrow), then advance along
      // the new axis, which carries the tip into depth; try one tilt, then the other, until the blade meets tissue.
      const tilted = {};
      for (const tilt of ['ArrowUp', 'ArrowDown']) {
        if ((await pose('left')).contact) break;
        await keyTo('ShiftLeft', true); await holdKey(tilt, 2000); await keyTo('ShiftLeft', false);
        tilted[tilt] = true;
        for (let i = 0; i < 8 && !(await pose('left')).contact; i++) await holdKey('KeyW', 1000);
        if (!(await pose('left')).contact) {
          for (let i = 0; i < 8; i++) await holdKey('KeyS', 1000);
          await keyTo('ShiftLeft', true); await holdKey(tilt === 'ArrowUp' ? 'ArrowDown' : 'ArrowUp', 2000); await keyTo('ShiftLeft', false);
        }
      }
      out.twoHands.leftTilts = tilted;
      await delay(800);
      out.twoHands.leftContactBeforeHold = (await pose('left')).contact;
    }
    const holdAt = await now();
    await holdKey('KeyG', 120);
    await wait(async () => (await goalEnds(holdAt)).some(g => g.slot === 'left' && g.goal === 'hold'), 'hold goal ended', 20000);
    await delay(1000);
    const holdGoal = (await goalsSince(holdAt)).find(g => g.kind === 'hold'), holdEnd = (await goalEnds(holdAt)).find(g => g.goal === 'hold');
    const leftHeld = await pose('left');
    out.twoHands.hold = {sent: holdGoal, end: holdEnd, held: leftHeld.held, grip: leftHeld.grip, card: await handCard('Left', 'holding'), effect: await handCard('Left', 'last effect')};
    check('holdGoalWithoutPath', !!holdGoal && !holdGoal.hasPath && !holdGoal.refused, out.twoHands.hold);
    check('holdCardIsHonest', leftHeld.held ? /Holding/.test(out.twoHands.hold.card ?? '') : /nothing was held|Refused/.test(out.twoHands.hold.effect ?? ''), out.twoHands.hold);
    await still('07-hold');
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === 'right hand', 'Tab selects the right hand again', 10000);
    const withHold = await cut('cut-with-hold');
    const leftAfter = await pose('left');
    out.twoHands.cutWithHold = {removedSubSamples: withHold.removedSubSamples, effects: withHold.engineRemovalEffects, leftHeld: leftAfter.held, leftBefore: leftHeld.held};
    check('rightCutsWhileLeftHolds', (withHold.engineRemovalEffects > 0 || withHold.removedSubSamples > 0 || withHold.removedCells > 0) && leftAfter.held === leftHeld.held, out.twoHands.cutWithHold);
    out.twoHands.rightEffect = await handCard('Right', 'last effect');
    await still('08-cut-with-hold');
    // Right hand to bipolar through the tray: the app withdraws it first and says each step.
    const swapAt = await now();
    await watch('[aria-label="Right hand progress"]', 'rightProgress');
    await press('Bipolar forceps');
    await wait(async () => (await pose('right'))?.instrument === 'bipolar_forceps', 'bipolar exchanged into the right hand from the tray', 60000);
    await wait(() => js(`!document.querySelector('[aria-label="Right hand progress"]')`), 'right tool change finished', 60000);
    const progress = await watched('rightProgress'), swapGoals = (await goalsSince(swapAt)).filter(g => g.slot === 'right').map(g => g.kind);
    out.twoHands.swap = {goals: swapGoals, progress, stillHeld: (await pose('left')).held};
    check('trayWithdrawsThenExchanges', JSON.stringify(swapGoals.filter(k => k === 'withdraw' || k === 'exchange')) === '["withdraw","exchange"]', out.twoHands.swap);
    check('trayShowsEachStep', progress.includes('Withdrawing…') && progress.includes('Exchanging…'), progress);
    check('otherHandKeepsItsHoldDuringTheSwap', out.twoHands.swap.stillHeld === leftHeld.held, out.twoHands.swap);
    await still('09-bipolar');
    // Space with nothing between the tips: the card says why nothing happened, in the engine's words.
    {
      await delay(500);
      const p = await field();
      await mouse('mouseMoved', p.x, p.y); await mouse('mousePressed', p.x, p.y, 1);
      for (const dx of [-7, -7, -14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x - 14, p.y, 0);
      await holdKey('KeyW', 2500);
      await keyTo('Space', true); await delay(1800);
    }
    out.twoHands.bipolarEffect = await handCard('Right', 'last effect');
    out.twoHands.bipolarRows = await js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?[...r.effectsBySeq.values()].filter(e=>e.slot==='right').slice(-8):null})()`);
    out.twoHands.bipolarPose = await pose('right');
    await keyTo('Space', false);
    check('noEffectReasonOnTheCard', /Nothing happened|Refused|Coagulated/.test(out.twoHands.bipolarEffect ?? ''), out.twoHands.bipolarEffect);
    check('statusLineCarriesNoOutcomeWords', !/Accepted|Contact limit|Refused|Nothing happened/.test((await ui()).text), (await ui()).text);
    await still('10-bipolar-space');
    await delay(7000);
    check('effectFadesToNeutral', (await handCard('Right', 'last effect')) === null, await handCard('Right', 'last effect'));

    // 4b. Leave for Anatomy and come back: the clock continues from where it was, and the state is retained.
    const clockSeconds = () => js(`(()=>{const v=document.querySelector('[aria-label="Sandbox controls"]')?.dataset.simSeconds;return v===undefined?null:Number(v)})()`);
    const chip = () => js(`document.querySelector('.practice-hud summary span')?.textContent.trim()??null`);
    const chipText = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused', 'paused before leaving', 15000);
    await delay(500);
    const beforeLeave = {clock: await clockSeconds(), chip: await chip(), right: (await pose('right')).instrument, left: (await pose('left')), id: (await episode()).id};
    out.leave = {before: beforeLeave};
    check('chipAndPanelAgreeWhilePaused', beforeLeave.chip === chipText(beforeLeave.clock), beforeLeave);
    check('clockIsSessionTimeNotEpisodeTime', beforeLeave.clock > 20, beforeLeave);
    await press('3D workspace');
    await delay(2500);
    check('noSandboxControlsInAnatomy', !await js('!!document.querySelector("[aria-label=\\"Sandbox controls\\"]")'));
    await press('Sandbox');
    await wait(async () => (await ui())?.run === 'paused', 'back in the Sandbox, paused', 20000);
    const returned = await ui();
    out.leave.returned = returned.text;
    check('returnedStateReadsSimplyPaused', /^Paused\b(?! ·.*stopped)/.test(returned.text) && !/simulation stopped/.test(returned.text), returned.text);
    check('returnShowsResume', await exists('Resume'));
    const clockReturned = await clockSeconds();
    check('clockKeptAcrossLeaving', Math.abs(clockReturned - beforeLeave.clock) < 1.5, {before: beforeLeave.clock, after: clockReturned});
    await press('Resume');
    await wait(async () => (await ui())?.run === 'running', 'running after return', 20000);
    await delay(2500);
    const afterResume = {clock: await clockSeconds(), right: (await pose('right'))?.instrument, left: await pose('left'), chip: await chip()};
    out.leave.after = afterResume;
    check('clockContinuesAfterReturn', afterResume.clock > clockReturned && afterResume.clock - clockReturned < 8, {clockReturned, afterResume});
    check('stateRetainedAcrossLeaving', afterResume.right === 'bipolar_forceps' && afterResume.left.instrument === 'brain_retractor' && afterResume.left.held === beforeLeave.left.held, {beforeLeave, afterResume});
    check('chipAndPanelAgreeRunning', Math.abs(afterResume.clock - (Number(afterResume.chip.split(':')[0]) * 60 + Number(afterResume.chip.split(':')[1]))) < 2.5, afterResume);
    await still('11-returned');

    // 4c. Grasp and extract, now that the engine accepts both goals: the left hand changes to the tumor forceps through the tray,
    // G takes a grasp and X extracts what it holds (with nothing held X says so and sends nothing).
    {
      await keyTo('Tab', true); await keyTo('Tab', false);
      await wait(async () => (await selectedHand()) === 'left hand', 'Tab selects the left hand for the grasp', 10000);
      // After the retained-hold checks, clear the grasp corridor. Exchanging under load
      // would leave the old blade at the very site the forceps are asked to enter.
      // G belongs to the manipulation pad. Use it before the withdraw button takes focus.
      if (out.start.engine === 'native' && (await pose('left')).held) {
        await holdKey('KeyG', 120);
        await wait(async () => !(await pose('left')).held, 'retractor released before grasp', 20000);
      }
      if (out.start.engine === 'native' && (await pose('right')).inserted) {
        await press('Withdraw right hand');
        await wait(async () => !(await pose('right')).inserted, 'bipolar withdrawn before grasp', 30000);
        await wait(() => js(`!document.querySelector(".sandbox-hand-pick:disabled")`), 'withdrawal finished', 30000);
      }
      const graspAt = await now();
      await press('Tumor forceps');
      await wait(async () => (await pose('left'))?.instrument === 'tumor_forceps', 'tumor forceps exchanged into the left hand from the tray', 60000);
      await wait(() => js(`!document.querySelector('[aria-label="Left hand progress"]')`), 'left tool change finished', 60000);
      if (out.start.engine === 'native') {
        out.twoHands.graspApproach = {sites: await js(`window.__episodeHarness.bring.filter(e=>e.at>=${graspAt})`), ends: await goalEnds(graspAt),
          left: await pose('left'), right: await pose('right'), card: await handCard('Left', 'tool change stopped')};
        assert.ok(out.twoHands.graspApproach.left.inserted, out.twoHands.graspApproach.card ?? 'forceps did not arrive');
        // The old working line runs into the cavity just cut with the right hand.
        // Move the open jaws to its neighbour before the full W advance and G.
        await holdKey('ArrowUp', 600);
        await delay(300);
        out.twoHands.graspApproach.adjacent = await pose('left');
      }
      await holdKey('KeyW', 2500);
      await delay(600);
      await holdKey('KeyG', 120);
      await wait(async () => (await goalEnds(graspAt)).some(g => g.slot === 'left' && g.goal === 'grasp'), 'grasp goal ended', 20000);
      await delay(800);
      const grasped = await pose('left'), graspSent = (await goalsSince(graspAt)).find(g => g.kind === 'grasp');
      const graspEnd = (await goalEnds(graspAt)).find(g => g.goal === 'grasp');
      if (out.start.engine === 'native') out.twoHands.graspApproach.afterG = grasped;
      const extractAt = await now();
      await holdKey('KeyX', 120);
      await delay(1500);
      const extractSent = (await goalsSince(extractAt)).find(g => g.kind === 'extract');
      out.twoHands.grasp = {sent: graspSent, end: graspEnd, held: grasped.held, card: await handCard('Left', 'holding'), effect: await handCard('Left', 'last effect'),
        extractSent, extractEnd: (await goalEnds(extractAt)).find(g => g.goal === 'extract') ?? null, padMessage: await js(`document.querySelector('.practice-hold-status')?.textContent??null`)};
      check('graspGoalAcceptedByTheEngine', !!graspSent && !graspSent.refused && !!graspEnd && graspEnd.status !== 'refused', out.twoHands.grasp);
      check('extractOnlyWhileHeld', grasped.held ? !!extractSent && !extractSent.refused : !extractSent && /Grasp tissue first/.test(out.twoHands.grasp.padMessage ?? ''), out.twoHands.grasp);
      check('graspCardIsHonest', grasped.held ? /Holding/.test(out.twoHands.grasp.card ?? '') : /nothing was grasped|Refused/.test(out.twoHands.grasp.effect ?? ''), out.twoHands.grasp);
      await still('11b-grasp');
      await keyTo('Tab', true); await keyTo('Tab', false);
      await wait(async () => (await selectedHand()) === 'right hand', 'Tab back to the right hand', 10000);
    }

    // 5. Reset (state id of the start, cut gone, new episode), cut again, reset again.
    const startStateId = ipcRows().find(r => r.command === 'resumeSavedState')?.stateId;
    const reset = async (name, {paused = false} = {}) => {
      const before = await episode(), rows = ipcRows().filter(r => r.command === 'resetPractice').length;
      await press('Reset');
      check(name + 'Asks', await js(`/Reset discards everything done in this Sandbox session\./.test(document.querySelector('[aria-label="Sandbox controls"]')?.innerText??'')`));
      await press('Confirm reset');
      await wait(() => ipcRows().filter(r => r.command === 'resetPractice').length > rows, name + ' reply', 120000);
      await wait(async () => { const u = await ui(), e = await episode(); return u?.run === 'running' && e?.id && e.id !== before.id && !!e.newest; }, name + ' running again', 180000);
      await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")'), name + ' viewer settled', 120000);
      await delay(1500);
      const reply = ipcRows().filter(r => r.command === 'resetPractice').at(-1), now_ = await episode(), r = await removal();
      const row = {name, previousEpisode: before.id, episode: now_.id, replyStateId: reply.stateId, startStateId, removal: r, startRemoval: out.start.removal,
        newest: {left: now_.newest.left.instrument, right: now_.newest.right.instrument}, mode: (await ui()).mode, wasPaused: paused};
      out.steps.push(row);
      check(name + 'StateIdIsStart', reply.stateId === startStateId && !!startStateId, row);
      check(name + 'NewEpisodeId', now_.id !== before.id, row);
      check(name + 'CutGoneFromView', (r?.subSamples ?? 0) === (out.start.removal?.subSamples ?? 0) && (r?.cells ?? 0) === (out.start.removal?.cells ?? 0), row);
      check(name + 'InstrumentsAsAtStart', row.newest.left === out.start.left.instrument && row.newest.right === out.start.right.instrument, row);
      check(name + 'OperateRestored', row.mode === 'operate' && await steering() === 'on', row);
      const clockNow = await js(`(()=>{const v=document.querySelector('[aria-label="Sandbox controls"]')?.dataset.simSeconds;return v===undefined?null:Number(v)})()`);
      row.clock = clockNow; row.holds = {left: now_.newest.left.held || now_.newest.left.grip, right: now_.newest.right.held || now_.newest.right.grip};
      row.holdingText = await js(`[...document.querySelectorAll('.sandbox-holding')].map(e=>e.textContent)`);
      check(name + 'ClockBackToZero', clockNow !== null && clockNow < 6, row);
      check(name + 'HoldsGone', !row.holds.left && !row.holds.right && !row.holdingText.length, row);
      return row;
    };
    await reset('reset1');
    await still('13-reset-1');
    const second = await cut('cut-2');
    check('cutAgainAfterReset', second.engineRemovalEffects > 0 || second.removedSubSamples > 0 || second.removedCells > 0, second);
    await still('14-cut-2');
    await reset('reset2');
    await still('15-reset-2');

    // 6. Reset while paused.
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused', 'paused before reset', 15000);
    await reset('resetWhilePaused', {paused: true});
    await still('12-reset-paused');
    const refused = ipcRows().filter(r => r.command === 'resetPractice' && !r.stateId).length;
    check('noRefusedResets', refused === 0, refused);
  } catch (error) { out.error = String(error.stack ?? error); check('sessionCompleted', false, out.error); }
  // A requested native run can fall back to Python. Keep the actual engine and field omissions across resets.
  out.episodes = await js(`window.__episodeHarness.ends.map(({episodeId,summary})=>({episodeId,
    engine:summary?(summary.engine??'python'):null,ticks:summary?.ticks??null,unsupportedFields:summary?.unsupportedFields??null,
    nativeGate:summary?.nativeGate??null}))`).catch(() => null);
  const expected = process.env.RESECTIONLAB_SANDBOX_WORLD === 'python' ? 'python' : 'native';
  check('sandboxEngine', out.start?.engine === expected && out.start.ui.text.includes(expected === 'native' ? 'C++ engine' : 'Python engine') &&
    out.episodes?.length > 0 && out.episodes.every(e => e.engine === expected), {expected, started: out.start?.engine});
  out.passed = !out.error && Object.values(out.checks).every(Boolean);
  return out;
}


// ---- Free Sandbox session (--sandbox --session) ---------------------------------------------------------------------------
// A programme of minutes on the production Sandbox controls, measured with the episode's own meter. Everything the app is
// asked to do is a trusted mouse or keyboard event (tray clicks, Tab, Space, G, X, W/S, arrows, drags, the wheel, K through the
// Pause button, Reset and its inline confirmation). Targets come from the poses the engine accepted. The records are the
// renderer's (accepted poses, GPU fences, long tasks) and the episode's (goal ends, engine effects, one-second rate rows); the
// persistence rows come from the engine through the episode's requestView command, not from pixels.

// The page and the post-session reader use exactly the same classification.
function summarizeEpisode(run, latency, mixed = false) {
  const l = run.log;
  const began = performance.now(), summary = run.meter.summary();
  const effect = e => ({status: e.status, movedMm: e.movedMm, removedSubSamples: e.removedSubSamples, removedCells: e.removedCells,
    aspiratedMm3: e.aspiratedMm3, irrigatedMm3: e.irrigatedMm3, noEffectReason: e.noEffectReason, contactStop: e.contactStop, outcomeClass: e.outcomeClass,
    ...(mixed ? {revision: e.revision, operation: e.operation, removalLaw: e.removalLaw, noRemovalReason: e.noRemovalReason, instrument: e.acceptedHand?.instrument,
      ...(e.contactStop && e.acceptedHand?.instrument === 'cranial_drill' ? {acceptedHand: e.acceptedHand} : {})} : {})});
  return {episodeId: run.id, startedAt: l.startedAt, finished: run.finished, paused: run.paused, readMs: 0, sent: l.sent.length, refused: l.refused,
    ...(latency ? {latency: {...run.meter.latencyTrace(), matches: summary.matches, firstVisible: summary.firstVisible, fieldOrCard: summary.fieldOrCard, ...(run.meter.native ? {engineResponse: summary.engineResponse} : {}), cutDisplay: summary.cutDisplay, fields: l.fields,
      commands: summary.commandEvidence.map(({seq, slot, inputAt, sentAt, kind, classificationEvidence, engineEffects, outcome, next}) =>
        ({seq, slot, inputAt, sentAt, kind, classificationEvidence, first: engineEffects?.[0], last: engineEffects?.at(-1), outcome, next})),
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
  const s = window.__sandboxSession = {fences: [], stale: [], poses: [], loops: [], staleSerials: new Set()};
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
    // A4: a frame presented while a newer POSE waits for its geometry (both held at the older tick), and each held POSE's wait when released.
    const hold = e.detail.episodePoseHold;
    if (hold?.held) s.heldSerials.set(e.detail.serial, hold.held);
    for (const r of hold?.released ?? []) s.poseHolds.push([r.at, r.quantum, r.geometryRevision, r.heldMs]); });
  s.heldSerials = new Map(); s.held = []; s.poseHolds = [];
  document.addEventListener('anatomy-gpu', e => {
    const d = e.detail;
    if (d.completed === false || !Number.isFinite(d.completionAt)) return;
    s.fences.push(d.completionAt);
    if (s.staleSerials.has(d.serial)) s.stale.push(d.completionAt);
    s.staleSerials.delete(d.serial);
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

/** The inputs of harvested episodes as one row each: the classification of the episode's own accounting and, for an applied input, the
 * shortest input-to-fence time of its commands. */
function sessionInputRows(episodes) {
  const rows = [];
  for (const episode of episodes) {
    const evidence = episode.meter?.commandEvidence ?? [];
    const {inputs} = classifyEpisodeInputs(evidence);
    const times = new Map(evidence.map(c => [c.seq, c]));
    const meters = ['firstVisible', 'fieldOrCard', 'response'].filter(key => evidence.some(c => c[key + 'Evidence']))
      .map(key => [key, classifyEpisodeInputs(evidence.map(c => ({...c, ms: c[key + 'Ms'] ?? null,
        classificationEvidence: c[key + 'Evidence'] ?? c.firstVisibleEvidence ?? c.classificationEvidence}))).inputs]);
    const elapsed = (input, key) => {
      if (input.classification !== 'applied') return null;
      const values = input.commandSeqs.map(seq => times.get(seq)?.[key]).filter(Number.isFinite);
      return values.length ? Math.min(...values) : null;
    };
    for (const [i, input] of inputs.entries()) {
      const row = {episode: episode.episodeId, seq: input.seq, slot: input.slot, kind: input.kind, inputAt: input.inputAt,
        classification: input.classification, evidence: input.evidence, ms: elapsed(input, 'ms')};
      for (const [key, readings] of meters) {
        row[key + 'Classification'] = readings[i].classification;
        row[key + 'Evidence'] = readings[i].evidence;
        row[key + 'Ms'] = elapsed(readings[i], key + 'Ms');
      }
      rows.push(row);
    }
  }
  return rows;
}
const LOST_REASONS = /MAILBOX_REFUSED|no mailbox sequence/;
/** The input accounting of a session: every class, and the inputs the app dropped (refused by the mailbox) or could not explain. */
function sessionAccounting(rows) {
  const counts = Object.fromEntries(classes.map(key => [key, rows.filter(row => row.classification === key).length]));
  const lost = rows.filter(row => row.classification === 'refused' && LOST_REASONS.test(String(row.evidence ?? '')));
  const unexplained = rows.filter(row => row.classification === 'unexplained');
  const kinds = Object.entries(rows.reduce((a, row) => ({...a, [row.kind]: (a[row.kind] ?? 0) + 1}), {}));
  return {n: rows.length, counts, lost: lost.length, unexplained: unexplained.length, kinds: Object.fromEntries(kinds),
    lostRows: lost.slice(0, 20), unexplainedRows: unexplained.slice(0, 40)};
}

const SESSION_TOOLS = {cusa: 'CUSA / ultrasonic aspirator', brain_retractor: 'Brain retractor', frazier_suction: 'Frazier suction',
  irrigation: 'Irrigation', micro_scissors: 'Micro scissors', bipolar_forceps: 'Bipolar forceps', tumor_forceps: 'Tumor forceps', cranial_drill: 'Cranial drill',
  craniotome: 'Craniotome', bone_flap_holder: 'Bone flap holder', dural_scissors: 'Dural scissors', periosteal_elevator: 'Periosteal elevator', scalpel: 'Scalpel'};
const arrowFor = deg => { const a = ((deg % 360) + 360) % 360; return a < 45 || a >= 315 ? 'ArrowRight' : a < 135 ? 'ArrowUp' : a < 225 ? 'ArrowLeft' : 'ArrowDown'; };
const sub3 = (a, b) => a.map((v, i) => v - b[i]);
const dot3 = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);
const norm3 = a => Math.hypot(...a);
const lateralOf = (v, axis) => { const d = dot3(v, axis); return v.map((x, i) => x - d * axis[i]); };

const isBoneSurface = hit => hit?.material === 'bone' || /^source-surface:skull(?:Outer|Inner)$/.test(hit?.object ?? '');

function boneStop(aligned, effect, observedHand) {
  if (!isBoneSurface(aligned?.hit) || effect?.operation !== 'move' || effect.contactStop !== 'CONTACT_FORCE_LIMIT' ||
      !(effect.revision > aligned.revision)) return null;
  const hand = effect.acceptedHand ?? observedHand;
  if (!hand?.inserted || hand.active || hand.instrument !== 'cranial_drill') return null;
  const travel = sub3(hand.position, aligned.position);
  const travelMm = dot3(travel, aligned.ray);
  const distanceMm = norm3(sub3(travel, aligned.ray.map(x => x * aligned.hit.distance)));
  return travelMm >= .25 && distanceMm <= 4 ? {revision: effect.revision, position: hand.position, travelMm, distanceMm} : null;
}

function wetTarget(view, tip) {
  const dot = (a, b) => a.reduce((total, value, i) => total + value * b[i], 0);
  const {shape, affine} = view?.scene ?? {};
  const {bodies, upRasUnit: up, cellVerticalExtentMm: extent} = view?.fluidBodiesV2 ?? {};
  if (!shape || !affine || !bodies?.length || !up || !(extent > 0)) return null;
  const [, ny, nz] = shape;
  let best = null;
  for (const body of bodies) {
    for (const cell of body.cells) {
      const v = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
      const centre = affine.slice(0, 3).map(row => dot(v, row) + row[3]);
      const depth = body.levelMm - dot(centre, up);
      if (!(depth > -extent / 2) || !(view.fluid?.[cell] > 0)) continue;
      // A target within this wet cell, just below the drawn level. The native tool effect verifies aspiration.
      const offset = Math.max(-.49 * extent, Math.min(.49 * extent, depth - .25));
      const point = centre.map((x, i) => x + offset * up[i]);
      const distanceMm = Math.hypot(...point.map((x, i) => x - tip[i]));
      if (distanceMm <= 12 && (!best || distanceMm < best.distanceMm)) best = {cell, point, distanceMm, levelMm: body.levelMm};
    }
  }
  return best;
}

// A vessel can be beneath the displayed surface. Only use retained samples
// of the native wall. Negative keys are gap extensions without an owner.
function nearbyVesselSamples(view, centre) {
  const wall = view.materialBoundaryV1;
  if (!wall?.nativeCutFront || wall.subSamplesPerAxis !== 4) return [];
  const vessels = new Set(view.scene.regions.filter(r => r.material === 'vessel').map(r => r.id));
  const [, ny, nz] = wall.shape, nearby = [];
  for (const [cell, label, mask] of wall.rows) {
    if (cell < 0 || !vessels.has(label)) continue;
    const ijk = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
    if (mask !== null) {
      let sub = -1, best = Infinity;
      for (let k = 0; k < 64; k++) if ((mask[k >>> 5] >>> (k & 31)) & 1) {
        const distance = ((k >> 4) - 1.5) ** 2 + (((k >> 2) & 3) - 1.5) ** 2 + ((k & 3) - 1.5) ** 2;
        if (distance < best) { best = distance; sub = k; }
      }
      if (sub < 0) continue;
      for (let i = 0; i < 3; i++) ijk[i] += (((sub >> (4 - 2 * i)) & 3) - 1.5) / 4;
    }
    const position = wall.affine.slice(0, 3).map(([a, b, c, d], i) =>
      a * ijk[0] + b * ijk[1] + c * ijk[2] + d + (view.deformation?.[cell]?.[i] ?? 0));
    const distance = Math.hypot(...position.map((v, i) => v - centre[i]));
    if (distance <= 18) nearby.push({cell, position, distance});
  }
  return nearby.sort((a, b) => a.distance - b.distance || a.cell - b.cell).slice(0, 16);
}

// Keep a single witness per episode for bleeding from any tool. The
// separate scissors check below must still match its own input window.
function observeBleeding(records, view, at) {
  const {episodeId, revision} = view.episodeDisplay ?? {};
  const ledger = view.fluidLedgerV1, wounds = view.woundsV1;
  if (!episodeId || ledger?.width !== 12 || !Number.isFinite(ledger.rows[2])) return;
  const bled = ledger.rows[2];
  const record = records[episodeId] ??= {baseline: bled, start: revision, peak: bled};
  record.peak = Math.max(record.peak, bled);
  if (record.flow || !(revision > record.start && bled > record.baseline) || wounds?.width !== 12) return;
  for (let i = 0; i < wounds.keys.length; i++) {
    const offset = i * 12, rate = wounds.rows[offset + 3];
    if (rate > 0 && wounds.rows[offset + 8] === 0) {
      record.flow = {at, revision, id: wounds.keys[i], rateMm3PerS: rate, bledMm3: bled - record.baseline};
      break;
    }
  }
}

function mixedSessionCoverage(attempt, episodes, fluidTrials = [], bleedTrials = []) {
  const effects = (episodeId, range) => {
    if (range?.end == null) return [];
    return (episodes.find(e => e.episodeId === episodeId)?.meter?.commandEvidence ?? [])
      .filter(c => c.slot === 'right' && c.inputAt >= range.start && c.inputAt <= range.end)
      .flatMap(c => (c.effects ?? []).map(effect => ({...effect, seq: c.seq})));
  };
  const result = (status, evidence) => ({status, ...evidence});
  const episode = episodes.find(e => e.episodeId === attempt?.episodeId);
  const stops = effects(attempt?.episodeId, attempt?.impact)
    .filter(e => e.operation === 'move' && e.contactStop === 'CONTACT_FORCE_LIMIT');
  const impact = attempt?.impact?.forceLimit;
  const matchedStop = impact && stops.find(e => {
    if (e.seq !== impact.seq || e.revision !== impact.revision) return false;
    return boneStop(attempt.aligned, e, impact.hand);
  });
  const hardImpact = result(matchedStop ? 'PASS' : episode && attempt?.impact?.end != null ? 'FAIL' : 'NOT MEASURED',
    {boneContact: impact?.boneContact ?? null, stopRows: stops.length, lastStop: stops.at(-1) ?? null, matchedStop: matchedStop ?? null});
  const powered = effects(attempt?.episodeId, attempt?.drill).filter(e => e.operation === 'apply' &&
    (!e.instrument || e.instrument === 'cranial_drill'));
  const rotary = powered.filter(e => e.removalLaw === 'rotaryCutter' && (e.removedSubSamples > 0 || e.removedCells > 0));
  const counts = rotary.reduce((a, e) => ({subSamples: a.subSamples + (e.removedSubSamples ?? 0), cells: a.cells + (e.removedCells ?? 0)}), {subSamples: 0, cells: 0});
  // The powered feed is judged on its own target: rotary removal after the unpowered bone contact, whether that contact is the matched
  // force-limit stop or the recorded touch of the probed bone (the impact row judges the force limit itself).
  const contactRevision = matchedStop?.revision ?? attempt?.impact?.touch?.revision ?? null;
  const drill = result(contactRevision !== null && rotary.some(e => e.revision > contactRevision) ? 'PASS' : episode && attempt?.drill?.end != null ? 'FAIL' : 'NOT MEASURED',
    {...counts, rotaryRows: rotary.length, firstRotary: rotary[0] ?? null, applyRows: powered.length, contactRevision,
      contactFrom: matchedStop ? 'force-limit stop' : attempt?.impact?.touch ? 'bone touch' : null,
      noRemovalReasons: [...new Set(powered.map(e => e.noRemovalReason ?? e.noEffectReason).filter(Boolean))],
      materialEvidence: 'The drill drove on a probed bone line. The rotary counts describe all material removed by the tool.'});
  const sum = (evidence, instrument, field) => evidence.filter(e => e.operation === 'apply' && (!e.instrument || e.instrument === instrument))
    .reduce((total, e) => total + (e[field] ?? 0), 0);
  const pairs = fluidTrials.filter(t => episodes.some(e => e.episodeId === t.episodeId)).map(t => ({
    cycle: t.cycle, episodeId: t.episodeId,
    irrigatedMm3: sum(effects(t.episodeId, t.irrigation), 'irrigation', 'irrigatedMm3'),
    aspiratedMm3: sum(effects(t.episodeId, t.suction), 'frazier_suction', 'aspiratedMm3'),
  }));
  const paired = pairs.find(p => p.irrigatedMm3 > 0 && p.aspiratedMm3 > 0);
  const liquid = result(paired ? 'PASS' : pairs.length ? 'FAIL' : 'NOT MEASURED', {paired: paired ?? null, pairs,
    irrigatedMm3: pairs.reduce((total, pair) => total + pair.irrigatedMm3, 0),
    aspiratedMm3: pairs.reduce((total, pair) => total + pair.aspiratedMm3, 0)});
  const wounds = bleedTrials.filter(t => episodes.some(e => e.episodeId === t.episodeId)).map(t => {
    const cut = effects(t.episodeId, t.closing).find(e => e.operation === 'apply' && (!e.instrument || e.instrument === 'micro_scissors') &&
      e.removalLaw === 'sharpEdge' && (e.removedSubSamples > 0 || e.removedCells > 0));
    const {before, after, target} = t;
    if (!cut || !before || !after || !target || before.episodeId !== t.episodeId || after.episodeId !== t.episodeId ||
        !(before.revision < cut.revision) ||
        !['injury', 'wounds', 'ledger'].every(field => (after.fieldRevisions?.[field] ?? 0) >= cut.revision)) return null;
    const injury = after.vesselCells.find(cell => !before.vesselCells.includes(cell));
    const wound = after.wounds.find(w => !before.wounds.some(prior => prior.id === w.id) && !w.sealed && w.flow > 0 &&
      norm3(sub3(w.position, target.position)) <= 8);
    const bledMm3 = after.bledMm3 - before.bledMm3;
    return injury !== undefined && wound && bledMm3 > 0 ? {episodeId: t.episodeId, cycle: t.cycle, cut, injury, wound, bledMm3,
      targetSource: target.scene ? 'scene' : 'display'} : null;
  });
  const bleeding = result(wounds.some(Boolean) ? 'PASS' : bleedTrials.some(t => t.closing?.end != null && t.after) ? 'FAIL' : 'NOT MEASURED',
    {evidence: wounds.find(Boolean) ?? null});
  const rows = {hardImpact, drill, liquid, bleeding};
  return {...rows, passed: Object.values(rows).every(row => row.status === 'PASS')};
}

/** The arrow-key velocities (mm per second) from two measured presses, and the key times that move the tip by `delta`. */
function arrowSolve(e1, e2, delta) {
  const a11 = dot3(e1, e1), a12 = dot3(e1, e2), a22 = dot3(e2, e2), b1 = dot3(e1, delta), b2 = dot3(e2, delta);
  const det = a11 * a22 - a12 * a12;
  if (!(Math.abs(det) > 1e-9)) return null;
  return {right: (b1 * a22 - b2 * a12) / det, up: (a11 * b2 - a12 * b1) / det};
}

/** Key times (s) a, b, c with a*e1 + b*e2 + c*e3 = delta, or null when the three directions do not span space. */
function solve3([e1, e2, e3], delta) {
  const det = (a, b, c) => a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
  const d = det(e1, e2, e3), scale = norm3(e1) * norm3(e2) * norm3(e3);
  if (!(scale > 0) || Math.abs(d) < 1e-3 * scale) return null;
  return [det(delta, e2, e3) / d, det(e1, delta, e3) / d, det(e1, e2, delta) / d];
}

class SessionOver extends Error {}


// ---- Sandbox usability check (--sandbox --usability) -------------------------------------------------------------------------
// The batch of December 13 (F, the two-hand sentences, the depth cue, the hold texts) on the production controls with trusted input
// only: (1) the left hand from the tray to the retractor, F, advance to "touching", G; (2) the right hand to the membrane forceps with the
// pointer over the dural flap, F, advance, G, X or G to release. Each step records what the cards and the cue said. Nothing is faked: a
// hold that did not form is reported as it is.
/** The operative camera as the field drew it (`data-steer-projection`) and its pane, read from the page. */
const fieldCamera = js => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
  const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
  const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
  return {position:pr.position,forward:f,up:u,right:r,fov:pr.verticalFovDeg,width:rect.width,height:rect.height,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
/** An independent check of the approach rule (sandbox.ts `clearanceRule`: centre disc 0.2 of the pane height; shaft 35-80 mm half-width 2.5 mm,
 * handle to 190 mm half-width 9 mm): whether the instrument whose tip is at `tip` with shaft `axis` keeps the central region around `point` clear. */
function centreClearance(cam, point, tip, axis) {
  const px = p => { const rel = sub3(p, cam.position), depth = dot3(rel, cam.forward); if (!(depth > 1)) return null;
    const scale = (cam.height / 2) / Math.tan(cam.fov * Math.PI / 360) / depth; return {x: dot3(rel, cam.right) * scale, y: -dot3(rel, cam.up) * scale, scale}; };
  const at = px(point);
  if (!at) return {clear: true, marginPx: null, note: 'working point not in front of the camera'};
  const radius = .2 * cam.height, n = axis.map(v => v / norm3(axis));
  let margin = Infinity;
  for (let s = 35; s <= 190; s += 5) {
    const p = px(tip.map((v, i) => v - n[i] * s));
    if (!p) continue;
    margin = Math.min(margin, Math.hypot(p.x - at.x, p.y - at.y) - (s <= 80 ? 2.5 : 9) * p.scale - radius);
  }
  return {clear: margin >= 0, marginPx: Number.isFinite(margin) ? Math.round(margin) : null, radiusPx: Math.round(radius)};
}
async function sandboxUsability({js, q, press, until, wait, send, shot, ipcRows, log, size}) {
  const out = {steps: [], stills: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y, buttons = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons, clickCount: type === 'mouseMoved' ? 0 : 1});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{revision:n.quantum,simulatedS:n.simulatedS,right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const text = (label) => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const card = slot => js(`(()=>{const n=l=>{const e=document.querySelector('[aria-label="'+l+'"]');return e?e.textContent.trim():null};
    const cap=${q(slot[0].toUpperCase() + slot.slice(1))}+' hand';
    return {holding:n(cap+' holding'),depth:n(cap+' depth'),depthState:document.querySelector('[aria-label="'+cap+' depth"]')?.dataset.depthState??null,
      effect:n(cap+' last effect'),progress:n(cap+' progress'),stopped:n(cap+' tool change stopped'),keys:n('Keys of the selected tool'),
      chip:document.querySelector('.sandbox-depth-chip')?.textContent??null,chipState:document.querySelector('.sandbox-depth-chip')?.dataset.depthState??null,
      pad:document.querySelector('.practice-hold-status')?.textContent??null}})()`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null,at:g.at}))`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2),w:r.width,h:r.height,left:r.left,top:r.top}})()`);
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const step = (name, row) => { out.steps.push({name, ...row}); log('usability', name, JSON.stringify(row).slice(0, 300)); return row; };
  const selectHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 10000);
  };
  // The tool-change sequence of a hand ends when its progress line is gone and the new tool is in place.
  const changeDone = (slot, instrument) => wait(async () => {
    const c = await card(slot);
    return (await pose(slot))?.instrument === instrument && !c.progress;
  }, slot + ' tool change finished', 90000);
  // Advance with W until the cue says touching (or inside), recording what it said on the way.
  const advanceToTouching = async slot => {
    const seen = [], t0 = await now();
    for (let i = 0; i < 60; i++) {
      const c = await card(slot);
      if (!seen.length || seen.at(-1).text !== c.depth) seen.push({t: Math.round(await now() - t0), text: c.depth, state: c.depthState, chip: c.chip});
      if (c.depthState === 'touching' || c.depthState === 'inside') break;
      await holdKey('KeyW', 450); await delay(150);
    }
    return seen;
  };
  const tipOver = async slot => { const p = await pose(slot); return p ? {position: p.position, inserted: p.inserted, contact: p.contact, held: p.held, grip: p.grip, active: p.active, instrument: p.instrument} : null; };
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js(`document.addEventListener('surgical-episode-bodyhold',e=>(window.__bodyHoldLog??=[]).push(e.detail))`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    const start = await episode();
    step('start', {left: await tipOver('left'), right: await tipOver('right'), cards: {left: await card('left'), right: await card('right')}});
    await still('u01-start');

    // (1) The left hand: Tab, tray -> Brain retractor (the new tool is brought to the working point by the change itself), then F again.
    await selectHand('left');
    const toolAt = await now();
    await press('Brain retractor');
    await wait(async () => (await pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
    const exchangedAt = await now();
    const exchangeEnd = (await goalEnds(toolAt)).find(g => g.slot === 'left' && g.goal === 'exchange');
    await changeDone('left', 'brain_retractor');
    const brought = await tipOver('left');
    step('tray-retractor', {exchangeEndedAt: exchangeEnd?.at ?? null, broughtAfterExchangeS: (await now() - (exchangeEnd?.at ?? exchangedAt)) / 1000, goals: (await goalEnds(toolAt)).map(g => `${g.slot}:${g.goal}:${g.status}`),
      left: brought, rightTip: (await pose('right'))?.position, distToRightTip: brought?.position && (await pose('right'))?.position ? dist(brought.position, (await pose('right')).position) : null, card: await card('left')});
    await still('u02-retractor-brought');
    // F with the pointer outside the field: the hand's last tip / the other hand / the prepared site.
    const fAt = await now();
    await mouse('mouseMoved', 5, size[1] - 5);
    await holdKey('KeyF', 80);
    await delay(700);
    await wait(async () => !(await card('left')).progress, 'bring finished', 60000);
    const leftAt = await tipOver('left'), cam = await fieldCamera(js);
    // The working point of the left hand is the surface 4 mm ahead of its tip along the shaft; its own tip stands in for it here.
    step('F-left', {goals: (await goalEnds(fAt)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), left: leftAt, card: await card('left'),
      centre: leftAt?.position ? centreClearance(cam, leftAt.position, leftAt.position, shaft((await pose('left')).quaternion)) : null,
      note: await text('Left hand last effect')});
    // Advance to touching.
    const seen = await advanceToTouching('left');
    const beforeG = {cue: await card('left'), pose: await tipOver('left')};
    step('advance-left', {cueTrace: seen, atTouch: beforeG});
    await still('u03-left-touching');
    const holdAt = await now();
    await holdKey('KeyG', 120);
    await wait(async () => (await goalEnds(holdAt)).some(g => g.slot === 'left' && (g.goal === 'hold' || g.goal === 'grasp')), 'hold goal ended', 30000).catch(() => {});
    await delay(1200);
    const afterHold = await pose('left');
    step('G-left', {goals: await goalEnds(holdAt), held: afterHold?.held, grip: afterHold?.grip, cardAtG: beforeG.cue, cardAfter: await card('left')});
    await still('u04-left-hold');
    // Release if held, then withdraw the left hand so the right hand's tray change is not blocked by it.
    if (afterHold?.held || afterHold?.grip) { await holdKey('KeyG', 120); await delay(800); }

    // (2) The right hand: tray -> Membrane forceps, the pointer over the reflected dural flap, F, advance, G.
    await selectHand('right');
    const t2 = await now();
    await press('Membrane forceps');
    // The engine may refuse the CUSA's way out while the left blade is across it; the card says which hand to withdraw first. Follow it.
    await wait(async () => (await pose('right'))?.instrument === 'membrane_forceps' || !!(await card('right')).stopped, 'right tool change finished or stopped', 90000).catch(() => {});
    const stoppedCard = await card('right');
    if (stoppedCard.stopped) {
      step('tray-membrane-refused', {goals: (await goalEnds(t2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), sentence: stoppedCard.stopped, card: stoppedCard});
      await still('u04b-refusal');
      await selectHand('left');
      await press('Withdraw left hand');
      await wait(async () => (await pose('left'))?.inserted === false, 'left withdrawn', 60000);
      step('left-withdrawn', {left: await tipOver('left'), card: await card('left')});
      await selectHand('right');
      await press('Membrane forceps');
    }
    await wait(async () => (await pose('right'))?.instrument === 'membrane_forceps', 'membrane forceps exchanged', 90000).catch(e => step('tray-membrane', {error: String(e)}));
    await changeDone('right', 'membrane_forceps').catch(() => {});
    step('tray-membrane', {goals: (await goalEnds(t2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), right: await tipOver('right'), card: await card('right')});
    // Where the dural flap is on screen: the exposure body's centres through the field's camera.
    const flap = await js(`(()=>{const v=window.__episodeHarness.lastView,body=v?.operativeExposureV1?.bodies?.dura;if(!body)return null;
      const c=body.centersMm,n=c.length;if(!n)return {status:body.status,cells:0};const m=[0,1,2].map(i=>c.reduce((s,p)=>s+p[i],0)/n);
      const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
      const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
      const f=norm(sub(pr.target,pr.position)),u0=pr.up,u=norm(sub(u0,f.map(x=>x*dot(u0,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
      const rel=sub(m,pr.position),depth=dot(rel,f),scale=(rect.height/2)/Math.tan(pr.verticalFovDeg*Math.PI/360)/depth;
      return {status:body.status,cells:n,heldBy:body.heldBy,centreMm:m,px:[rect.left+rect.width/2+dot(rel,r)*scale,rect.top+rect.height/2-dot(rel,u)*scale],rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
    // The pixels of the field whose picked surface point (the viewer's own probe) lies at a dural cell: the pointer goes over the flap itself.
    // The pixels near the projection of the grip whose picked surface point (the viewer's own probe) lies at a dural cell: the pointer goes over the flap
    // itself. A 7 x 7 neighbourhood, one probe per 25 ms, so the episode is never starved (a dense scan of the whole pane starved it).
    const onFlap = flap?.cells ? await js(`(async()=>{const body=window.__episodeHarness.lastView.operativeExposureV1.bodies.dura,c=body.centersMm,g=body.gripMm,
      el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect(),out=[];
      const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
      const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
      const rel=sub(g,pr.position),depth=dot(rel,f),scale=(rect.height/2)/Math.tan(pr.verticalFovDeg*Math.PI/360)/depth;
      const gx=rect.left+rect.width/2+dot(rel,r)*scale,gy=rect.top+rect.height/2-dot(rel,u)*scale;
      for(let j=-3;j<=3;j++)for(let i=-3;i<=3;i++){const x=Math.min(rect.right-20,Math.max(rect.left+20,gx+i*18)),y=Math.min(rect.bottom-20,Math.max(rect.top+20,gy+j*18));let hit=null;
        document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:p=>{hit=p}}}));
        if(hit){let best=1e9;for(const q of c){const d=Math.hypot(q[0]-hit[0],q[1]-hit[1],q[2]-hit[2]);if(d<best)best=d;}
          if(best<2.2)out.push({x:Math.round(x),y:Math.round(y),mm:+best.toFixed(2),r:Math.hypot(hit[0]-g[0],hit[1]-g[1],hit[2]-g[2])});}
        await new Promise(r=>setTimeout(r,25));}
      return out.sort((a,b)=>a.r-b.r).slice(0,12)})()`) : [];
    const gripMm = await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.gripMm??null`);
    step('flap', {...(flap ?? {error: 'no dural body in the exposure'}), gripMm, pixelsOnFlap: onFlap.length, firstPixels: onFlap.slice(0, 4)});
    if (flap?.px) {
      const pick = onFlap[0];
      const x = pick ? pick.x : Math.round(Math.min(flap.rect[2] - 20, Math.max(flap.rect[0] + 20, flap.px[0]))), y = pick ? pick.y : Math.round(Math.min(flap.rect[3] - 20, Math.max(flap.rect[1] + 20, flap.px[1])));
      step('flap-pointer', {pointer: [x, y], from: pick ? 'a pixel whose picked surface point lies at a dural cell' : 'the projection of the flap centre (no pixel picked a dural cell)'});
      await mouse('mouseMoved', x, y); await delay(300);
      const f2 = await now();
      await holdKey('KeyF', 80);
      await delay(700);
      await wait(async () => !(await card('right')).progress, 'right bring finished', 60000);
      const atFlap = await tipOver('right');
      step('F-right-flap', {pointer: [x, y], goals: (await goalEnds(f2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), right: atFlap, card: await card('right'),
        tipToGripMm: gripMm && atFlap?.position ? dist(atFlap.position, gripMm) : null, pickedGripMm: onFlap[0]?.r ?? null, note: await text('Right hand last effect')});
      await still('u05-right-at-flap');
      // The grasp of a flap is taken from the stand-off: F put the tip 4 mm over the grip, the hint says "G takes the grip", and the closing stroke goes to
      // 1 mm past it. (Advancing with W first is not the flow: on the new start the forceps carries on through the flap and the cue never says touching at it.)
      step('keys-at-grip', {keys: (await card('right')).keys});
      const g2 = await now();
      await holdKey('KeyG', 120);
      await wait(async () => (await goalEnds(g2)).some(g => g.slot === 'right' && g.goal === 'grasp'), 'grasp goal ended', 30000).catch(() => {});
      await delay(1500);
      const held2 = await pose('right'), flapAfter = await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.heldBy??null`);
      step('G-right', {goals: await goalEnds(g2), held: held2?.held, grip: held2?.grip, duraHeldBy: flapAfter, card: await card('right'),
        duraStatus: await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.status??null`),
        tipToGripMm: gripMm && held2?.position ? dist(held2.position, gripMm) : null,
        displayedHeldBy: await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.heldBy??null`),
        graspEffects: await js(`window.__episodeHarness.goals.filter(g=>g.goal==='grasp'&&g.slot==='right').map(g=>({setSeq:g.setSeq,status:g.status,reason:g.reason??null,effect:globalThis.__resectionlabEpisode?.effectOf(g.setSeq)??null,
          hand:globalThis.__resectionlabEpisode?.poses.newest?.slots?.right&&{held:globalThis.__resectionlabEpisode.poses.newest.slots.right.held,grip:globalThis.__resectionlabEpisode.poses.newest.slots.right.grip}}))`)});
      // The card learns of a flap held through the exposure bodies from the engine a moment after the grasp ends (a requestView of the exposure).
      const learnedAt = await now();
      await wait(async () => /flap/.test((await card('right')).holding ?? ''), 'the card says what the right hand holds', 15000).catch(() => {});
      step('G-right-card', {holding: (await card('right')).holding, effect: (await card('right')).effect, learnedAfterMs: Math.round(await now() - learnedAt), bodyHoldLog: await js('window.__bodyHoldLog??null'), keys: (await card('right')).keys,
        engineHeldBy: (await js(`window.__sandboxSession.view(['operativeExposureV1'])`).catch(() => null))?.exposure?.dura ?? null});
      await still('u06-right-grasp');
      if (/flap/.test((await card('right')).holding ?? '')) {
        // X is not offered for a flap (the engine's extraction takes only retained tissue): the hint does not list it and the key says so.
        const x2 = await now();
        await holdKey('KeyX', 120); await delay(1200);
        step('X-right', {hintHasX: /X extracts/.test((await card('right')).keys ?? ''), goals: (await goalEnds(x2)).filter(g => g.goal === 'extract'), status: await js(`document.querySelector('.practice-hold-status')?.textContent??null`)});
        const r2 = await now();
        await holdKey('KeyG', 120);
        await wait(async () => (await goalEnds(r2)).some(g => g.slot === 'right' && g.goal === 'release'), 'release goal ended', 20000).catch(() => {});
        await delay(1500);
        const truth = await js(`window.__sandboxSession.view(['operativeExposureV1'])`).catch(() => null);
        step('G-release', {goals: await goalEnds(r2), card: await card('right'), engineDura: truth?.exposure?.dura ?? null});
        await still('u07-right-released');
      }
    }
    // (3) A refusal in words: withdraw the right hand while the left one is inserted across its way, when the engine says so.
    const w = await now();
    await selectHand('left');
    step('final', {left: await tipOver('left'), right: await tipOver('right'), cards: {left: await card('left'), right: await card('right')}, ui: await ui()});
    await still('u08-final');
  } catch (error) {
    out.error = String(error.stack ?? error); log('usability', 'FAILED', out.error);
    // What the page saw up to the failure: the goals of both hands with their ends, and the renderer's long tasks.
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null})),
      longTasks:(window.__episodeHarness.longTasks??[]).slice(-30).map(t=>({at:Math.round(t.at),ms:Math.round(t.ms)})),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

// --sandbox --bring-check intact|exposed: Bring (F, the app's own control) to places the pointer is on that are not registered pial sites (unit W1).
// intact: the right hand's scalpel to the scalp under the pointer at three places. exposed: the CUSA cuts a short cavity, is withdrawn, and the
// left hand's suction is brought to the cavity floor under the pointer. Each Bring is timed from the key to the end of the card's progress line, the tip's
// distance to the pointed surface point is read from the accepted poses, and a still is taken.
async function sandboxBring({js, q, press, wait, send, shot, log, size, world}) {
  const out = {world, steps: [], stills: [], brings: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: 0, clickCount: 0});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const cap = slot => slot[0].toUpperCase() + slot.slice(1) + ' hand';
  const text = label => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const progress = slot => text(cap(slot) + ' progress');
  const stopped = slot => text(cap(slot) + ' tool change stopped');
  const effect = slot => text(cap(slot) + ' last effect');
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const selectHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 10000);
  };
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null,at:Math.round(g.at)}))`);
  const events = from => js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({...e,at:Math.round(e.at)}))`);
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {left:r.left,top:r.top,w:r.width,h:r.height}})()`);
  const camera = () => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
    const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
    const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
    return {position:pr.position,forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const step = (name, row) => { out.steps.push({name, ...row}); log('bring-check', name, JSON.stringify(row).slice(0, 360)); return row; };
  const pixelOf = (cam, point) => {
    const rel = point.map((v, i) => v - cam.position[i]), dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), depth = dot(rel, cam.forward);
    const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
    return {x: (cam.rect[0] + cam.rect[2]) / 2 + dot(rel, cam.right) * scale, y: (cam.rect[1] + cam.rect[3]) / 2 - dot(rel, cam.up) * scale};
  };
  /** F with the pointer on pixel `px`: from the key to the card's progress line going away (the hand brought), the plan the app made, the tip at the end. */
  const bring = async (slot, px, label) => {
    const from = (await js('(window.__episodeHarness.bring??[]).length')), t0 = await now(), goalFrom = t0;
    const under = await surfaceAt(Math.round(px.x), Math.round(px.y));
    await mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(200);
    const keyAt = await now();
    await holdKey('KeyF', 60);
    await delay(500);
    let sawProgress = false;
    await wait(async () => {
      const p = await progress(slot);
      if (p) { sawProgress = true; return false; }
      return (await events(from)).some(e => e.event === 'surgical-bring-result') || (!sawProgress && (await now()) - keyAt > 3000);
    }, label + ' brought', 60000);
    const endAt = await now(), tip = await pose(slot), log_ = await events(from);
    const plan = log_.find(e => e.event === 'surgical-bring-plan'), site = log_.find(e => e.event === 'surgical-episode-working-site'), result = log_.findLast(e => e.event === 'surgical-bring-result');
    // the tool at the surface: its tip's distance to the surface point it was brought to (the stand-off is 4 mm) and how long the key to the tip at the stand-off took
    const reached = plan?.point && tip?.position ? dist(tip.position, plan.point) : null;
    const row = {label, slot, pointer: [Math.round(px.x), Math.round(px.y)], pointedRasMm: under, keyToEndS: (endAt - keyAt) / 1000, sawProgress,
      source: plan?.source ?? null, surface: site?.answer?.surface ?? plan?.surface ?? null, answer: site?.answer ?? null, planPoint: plan?.point ?? null, standoff: plan?.standoff ?? null,
      bringResult: result ? {ok: result.ok, message: result.message, reachedMm: result.reachedMm} : null, tip: tip ? {position: tip.position, inserted: tip.inserted, contact: tip.contact, instrument: tip.instrument} : null,
      tipToPointMm: reached, card: {effect: await effect(slot), stopped: await stopped(slot), progress: await progress(slot)}, goals: await goalEnds(goalFrom)};
    out.brings.push(row);
    return row;
  };
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    step('start', {right: await pose('right'), left: await pose('left'), ui: await ui()});
    await still('w1-start');
    const f = await field();
    // Places in the pane that the app's own pick reads as surfaces at least 20 mm apart.
    const grid = [[.5, .5], [.32, .38], [.68, .62], [.4, .72], [.64, .3], [.5, .25], [.5, .78], [.25, .6], [.75, .45]];
    const picked = [];
    for (const [fx, fy] of grid) {
      const px = {x: f.left + f.w * fx, y: f.top + f.h * fy}, hit = await surfaceAt(Math.round(px.x), Math.round(px.y));
      if (hit && picked.every(p => dist(p.hit, hit) >= 20)) picked.push({px, hit});
      if (picked.length === 3) break;
    }
    step('places', {picked: picked.map(p => ({px: [Math.round(p.px.x), Math.round(p.px.y)], hit: p.hit}))});
    if (world === 'intact') {
      await selectHand('right');
      for (let i = 0; i < picked.length; i++) {
        const row = await bring('right', picked[i].px, 'scalpel to the scalp, place ' + (i + 1));
        step('F-scalpel-' + (i + 1), row);
        await delay(800);
        await still('w1b-intact-scalpel-' + (i + 1));
      }
    } else {
      // The CUSA at its stand-off cuts a short cavity (Space applies, W feeds), is withdrawn, and the left hand's suction goes to the floor.
      await selectHand('right');
      const before = await pose('right');
      // 'exposed': one pass of the cutter and a raster of three rows (a narrow pocket). 'wide': the same strokes repeated at two depths in six rows 280 ms of ArrowUp
      // apart, a pocket wide enough for the suction's shaft; the extent is measured from the tip's own accepted poses, 5 mm of cutter tube more than they span.
      const trace = [];
      const sample = async () => { const p = await pose('right'); if (p?.position) trace.push(p.position); };
      const rowsOf = 3, passes = 1, up = 700;
      const plunges = [];   // the tip's accepted pose at the bottom of each plunge of the wide pocket
      if (world === 'wide') {
        // ordinary CUSA strokes: 3 x 3 plunges 1.6 mm apart (the tube is about 2.4 mm across, so neighbours overlap): Space and W for 4 s, S back out (Space off), then an arrow key
        // until the tip has moved 1.6 mm across the corridor, serpentine, so the openings run together into one pocket.
        const hold = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
        const stepAcross = async code => {
          const from = (await pose('right'))?.position;
          await keyTo(code, true);
          for (let i = 0; i < 40; i++) { await delay(100); const p = (await pose('right'))?.position; if (p && from && dist(p, from) >= 1.6) break; }
          await keyTo(code, false); await delay(200);
        };
        for (let row = 0; row < 3; row++) {
          for (let col = 0; col < 3; col++) {
            await keyTo('Space', true); await delay(250); await keyTo('KeyW', true); await delay(4000); await keyTo('KeyW', false); await keyTo('Space', false);
            await delay(300);
            const bottom = (await pose('right'))?.position; if (bottom) { plunges.push(bottom); trace.push(bottom); }
            await hold('KeyS', 4400); await delay(200);
            if (col < 2) await stepAcross(row % 2 ? 'ArrowLeft' : 'ArrowRight');
          }
          if (row < 2) await stepAcross('ArrowUp');
        }
      } else {
        await keyTo('Space', true); await delay(300);
        for (let pass = 0; pass < passes; pass++) {
          await holdKey('KeyW', 2000); await sample();
          for (let row = 0; row < rowsOf; row++) {
            const code = (row + pass) % 2 ? 'ArrowLeft' : 'ArrowRight';
            await keyTo(code, true);
            for (let t = 0; t < 2200; t += 300) { await delay(300); await sample(); }
            await keyTo(code, false);
            await holdKey('ArrowUp', up); await sample();
          }
        }
        await keyTo('Space', false);
      }
      await delay(800);
      const after = await pose('right');
      const axis0 = [-0.20436, 0.23227, 0.95094], mean = trace.reduce((m, p) => m.map((v, i) => v + p[i] / trace.length), [0, 0, 0]);
      const rel = trace.map(p => p.map((v, i) => v - mean[i])), depthAxis = rel.map(p => p.reduce((s2, v, i) => s2 + v * axis0[i], 0));
      const lateral = rel.map((p, k) => p.map((v, i) => v - depthAxis[k] * axis0[i]));
      // two lateral axes: the principal directions of the tip's travel across the corridor
      const dot = (a2, b2) => a2.reduce((s2, v, i) => s2 + v * b2[i], 0);
      const e1 = (() => { const c = [0, 0, 1]; const n = dot(c, axis0); const v = c.map((x, i) => x - n * axis0[i]); const l = Math.hypot(...v); return v.map(x => x / l); })();
      const e2 = [axis0[1] * e1[2] - axis0[2] * e1[1], axis0[2] * e1[0] - axis0[0] * e1[2], axis0[0] * e1[1] - axis0[1] * e1[0]];
      const span = e => { const v = lateral.map(p => dot(p, e)); return Math.max(...v) - Math.min(...v); };
      step('cut', {before: before?.position, after: after?.position, feedMm: before?.position && after?.position ? dist(before.position, after.position) : null, effect: await effect('right'),
        tipSpanMm: [span(e1), span(e2)], depthSpanMm: Math.max(...depthAxis) - Math.min(...depthAxis), samples: trace.length,
        approximateOpeningMm: [span(e1) + 2.4, span(e2) + 2.4]});
      // The pocket's own floor and wall (wide): the app's pick nearest the middle plunge's bottom, and nearest a point beside the corner plunge's bottom 2 mm up the wall.
      const near = async target => {
        const cam2 = await camera(), c0 = pixelOf(cam2, target);
        const got = await js(`(()=>{const c=${q(c0)},t=${q(target)};let best=null;
          for(let dx=-60;dx<=60;dx+=6)for(let dy=-60;dy<=60;dy+=6){const x=Math.round(c.x+dx),y=Math.round(c.y+dy);let p=null;
            document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));
            if(p){const d=Math.hypot(p[0]-t[0],p[1]-t[1],p[2]-t[2]);if(!best||d<best.d)best={d,x,y,p};}}
          return best})()`);
        return got;
      };
      let wide = null;
      if (world === 'wide' && plunges.length >= 5) {
        const middle = plunges[4], corner = plunges[0], aim = [-0.20436, 0.23227, 0.95094];
        const outwardFromMiddle = corner.map((v, i) => v - middle[i]), len = Math.hypot(...outwardFromMiddle);
        const wallTarget = corner.map((v, i) => v + outwardFromMiddle[i] / len * 1.4 + aim[i] * 2.5);
        wide = {floor: await near(middle.map((v, i) => v + aim[i] * .6)), wall: await near(wallTarget), middle, corner, wallTarget};
      }
      // wide only: first with the CUSA still in the bore (the other instrument is the obstacle), then with it withdrawn by the ordinary Withdraw button.
      let blocked = null;
      if (wide && wide.floor) {
        await selectHand('left');
        blocked = await bring('left', {x: wide.floor.x, y: wide.floor.y}, 'suction to the cavity floor with the CUSA still in the bore');
        step('F-suction-floor-cusa-in-bore', blocked);
        await delay(600);
        await still('w1b-' + world + '-blocked-by-cusa');
        await selectHand('right');
      }
      await press('Withdraw right hand');
      await wait(async () => (await pose('right'))?.inserted === false, 'right withdrawn', 60000);
      await delay(1000);
      await still('w1b-' + world + '-cavity');
      // The cavity floor: of 48 x 48 places in the pane, the one whose displayed surface (the app's own pick) lies deepest below the surface 60 px around it; the wall:
      // the place in the pane, within 14 mm of that floor, whose height lies nearest half way between the floor and the rim around it.
      const deepest = wide ? {depth: null, x: wide.floor?.x, y: wide.floor?.y, p: wide.floor?.p, floorErrMm: wide.floor?.d, wall: wide.wall ? {x: wide.wall.x, y: wide.wall.y, p: wide.wall.p, errMm: wide.wall.d} : null, plunges: plunges.length}
        : await js(`(()=>{const f=${q(f)},up=[-0.20436,0.23227,0.95094],N=48,grid=[];
        const probe=(x,y)=>{let p=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));return p};
        for(let i=0;i<N;i++){grid.push([]);for(let j=0;j<N;j++){const x=Math.round(f.left+f.w*(i+.5)/N),y=Math.round(f.top+f.h*(j+.5)/N),p=probe(x,y);
          grid[i].push(p?{x,y,p,h:p[0]*up[0]+p[1]*up[1]+p[2]*up[2]}:null);}}
        let best=null;const R=2;
        for(let i=R;i<N-R;i++)for(let j=R;j<N-R;j++){const c=grid[i][j];if(!c)continue;
          const ring=[grid[i-R][j],grid[i+R][j],grid[i][j-R],grid[i][j+R]];if(ring.some(r=>!r))continue;
          const depth=ring.reduce((m,r)=>Math.max(m,r.h),-1e9)-c.h;
          if(!best||depth>best.depth)best={depth,x:c.x,y:c.y,p:c.p,h:c.h,i,j};}
        let wall=null;
        if(best){const rim=best.h+best.depth,mid=best.h+best.depth/2;
          for(let i=0;i<N;i++)for(let j=0;j<N;j++){const c=grid[i][j];if(!c)continue;
            const d=Math.hypot(c.p[0]-best.p[0],c.p[1]-best.p[1],c.p[2]-best.p[2]);if(d>14||d<2.5)continue;
            const err=Math.abs(c.h-mid);if(c.h>=best.h+.5&&c.h<=rim-.5&&(!wall||err<wall.err))wall={err,x:c.x,y:c.y,p:c.p,h:c.h};}}
        return {...best,wall}})()`);
      step('floor', {deepest});
      const px = {x: deepest.x, y: deepest.y};
      await selectHand('left');
      const row = await bring('left', px, 'suction to the cavity floor');
      step('F-suction-floor', row);
      await delay(800);
      await still('w1b-' + world + '-suction-floor');
      if (deepest.wall) {
        const wallRow = await bring('left', {x: deepest.wall.x, y: deepest.wall.y}, 'suction to the cavity wall');
        step('F-suction-wall', wallRow);
        await delay(800);
        await still('w1b-' + world + '-suction-wall');
      }
    }
  } catch (error) {
    out.error = String(error.stack ?? error); log('bring-check', 'FAILED', out.error);
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null})),bring:window.__episodeHarness.bring.slice(-12),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

// --sandbox --access-check STAGE: "see it, cannot reach it, change the exposure, reach it" through the production controls (unit X1). STAGE names what to run
// (census, steer, ...); every step records the hand cards' exact text, the status line, the episode's tick windows, load and swap, and a still.
async function sandboxAccess({js, q, press, wait, send, shot, log, size, stage, options = {}}) {
  const os = require('node:os'), {execSync} = require('node:child_process');
  const out = {stage, steps: [], stills: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: 0, clickCount: 0});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const cap = slot => slot[0].toUpperCase() + slot.slice(1) + ' hand';
  const text = label => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const cardText = slot => js(`(()=>{const c=[...document.querySelectorAll('.sandbox-hand')].find(e=>e.querySelector('.sandbox-hand-pick strong')?.textContent.trim().toLowerCase().startsWith(${q(slot)}));
    return c?[...c.querySelectorAll('small')].map(e=>e.textContent.trim()).filter(Boolean):null})()`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button, .sandbox-hand-pick')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const selectHand = async slot => {
    const want = slot + ' hand';
    const cur = async () => (await js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`));
    if ((await cur()) === want) return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    // Tab takes the other hand from the field or the page; a button the user just clicked keeps Tab for keyboard navigation (sandboxHotkey), so the user
    // clicks the hand's card instead: the same click a user makes.
    try { await wait(async () => (await cur()) === want, 'Tab selects the ' + slot + ' hand', 1500); return; } catch {}
    const r = await js(`(()=>{const b=[...document.querySelectorAll('.sandbox-hand-pick')].find(e=>e.querySelector('strong')?.textContent.trim().toLowerCase().startsWith(${q(slot)}));if(!b)return null;const r=b.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`);
    if (r) for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await send('dispatchMouseEvent', {type, x: r.x, y: r.y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: type === 'mousePressed' ? 1 : 0, clickCount: type === 'mouseMoved' ? 0 : 1});
    await wait(async () => (await cur()) === want, 'the ' + slot + ' hand card selects the hand', 10000);
  };
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {left:r.left,top:r.top,w:r.width,h:r.height}})()`);
  const camera = () => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
    const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
    const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
    return {position:pr.position,target:pr.target,forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const pixelOf = (cam, point) => {
    const rel = point.map((v, i) => v - cam.position[i]), dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), depth = dot(rel, cam.forward);
    const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
    return {x: (cam.rect[0] + cam.rect[2]) / 2 + dot(rel, cam.right) * scale, y: (cam.rect[1] + cam.rect[3]) / 2 - dot(rel, cam.up) * scale};
  };
  /** The episode's rate windows since `from` (renderer ms): the tick percentiles the engine reported, the machine's load and swap. */
  const rates = async from => {
    const rows = await js(`(globalThis.__resectionlabEpisode?.log?.rates??[]).filter(r=>r.at>=${from}).map(r=>({at:Math.round(r.at),tps:r.ticksPerSecond,tick:r.tickMs,behind:r.behindTicks}))`).catch(() => []);
    const p = key => rows.map(r => r.tick?.[key]).filter(Number.isFinite).sort((a, b) => a - b);
    const median = a => a.length ? a[Math.floor(a.length / 2)] : null;
    // the worst 10 s window: the largest p95 among the reports whose times fall within some 10 s span (a report covers about 2 s)
    let worst = null;
    for (const r of rows) { const span = rows.filter(x => x.at >= r.at && x.at < r.at + 10000), v = Math.max(...span.map(x => x.tick?.p95 ?? 0)); if (!worst || v > worst.p95) worst = {from: r.at, p95: v, windows: span.length}; }
    let swap = null; try { swap = execSync('sysctl -n vm.swapusage').toString().trim(); } catch {}
    return {windows: rows.length, tickP50Ms: median(p('p50')), tickP95Ms: median(p('p95')), tickP95MaxMs: p('p95').at(-1) ?? null, worst10s: worst, tpsMedian: median(rows.map(r => r.tps).filter(Number.isFinite).sort((a, b) => a - b)),
      behindMax: Math.max(0, ...rows.map(r => r.behind ?? 0)), load: os.loadavg().map(v => +v.toFixed(2)), swap};
  };
  let stepFrom = 0;
  const begin = async () => { stepFrom = await now(); };
  /** Record a step: the two hand cards' exact text, the status line, tick windows since `begin`, then a still. */
  const step = async (name, extra = {}, stillName = null) => {
    const row = {name, ...extra, cards: {left: await cardText('left'), right: await cardText('right')}, status: (await ui())?.text ?? null, tick: await rates(stepFrom),
      hands: {left: await pose('left'), right: await pose('right')}};
    if (stillName) row.still = (await still(stillName))?.app ?? null;
    out.steps.push(row); log('access-check', name, JSON.stringify(row.cards).slice(0, 300), JSON.stringify(row.tick).slice(0, 200));
    if (options.logSteps) log('access-step-json', JSON.stringify(row));   // the whole row on the log: a run stopped by its time limit keeps its steps
    return row;
  };
  const probeGrid = (f, n) => js(`(()=>{const f=${q(f)},N=${n},pts=[];for(let j=0;j<N;j++)for(let i=0;i<N;i++){const x=Math.round(f.left+f.w*(i+.5)/N),y=Math.round(f.top+f.h*(j+.5)/N);let p=null;
    document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));if(p)pts.push([x,y,p[0],p[1],p[2]]);}return pts})()`);
  const api = {js, q, press, wait, send, shot, log, size, out, keyTo, holdKey, mouse, now, ui, pose, cardText, selectHand, surfaceAt, field, camera, dist, still, pixelOf, rates, begin, step, probeGrid, options, text, cap,
    effect: slot => text(cap(slot) + ' last effect'), depth: slot => text(cap(slot) + ' depth')};
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    await begin();
    const stages = {census: accessCensus, layers: accessLayers, ghost: accessGhost, reach: accessReach, progress: accessProgress, retract: accessRetract, both: accessBoth, bone: accessBone, dura: accessDura, access: accessAccess, toolchange: accessToolChange,
      physical: accessPhysical, point: accessPoint, tilt: accessTilt, retain: accessRetain, bimanual: accessBimanual, holdprobe: accessHoldProbe, demo: accessDemo};
    if (!stages[stage]) throw Error('Unknown access-check stage ' + stage);
    await stages[stage](api);
  } catch (error) {
    out.error = String(error.stack ?? error); log('access-check', 'FAILED', out.error);
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null})).slice(-30),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

/** Stage census: what the working view draws. A grid of the app's own picks over the field (the point of every place the pointer can take), the camera, and a still;
 * which of the places are tumour is read from the engine's scene afterwards (probe/classify.py), never assumed here. */
async function accessCensus(a) {
  const f = await a.field(), cam = await a.camera();
  const n = a.options.grid ?? 90;
  const grid = await a.probeGrid(f, n);
  await a.step('start: the working view as it opens', {pickCount: grid.length, gridN: n, camera: cam, field: f}, 'x1-start');
  a.out.census = {grid, field: f, camera: cam, n};
}


/** Stage layers: what the Layers control offers (names and states), tumour switched on if there is such a layer, then the picks again (census) and a still. */
async function accessLayers(a) {
  const {js, press, q} = a;
  await a.begin();
  await press('Layers');
  await delay(800);
  const listing = await js(`(()=>{const boxes=[...document.querySelectorAll('input[type=checkbox],[role=switch],[role=checkbox]')].map(e=>({label:(e.getAttribute('aria-label')||e.closest('label')?.textContent||e.parentElement?.textContent||'').trim().slice(0,80),checked:e.checked??e.getAttribute('aria-checked'),role:e.getAttribute('role')||e.type}));return boxes})()`);
  a.out.layers = listing;
  await a.step('Layers panel opened', {listing}, 'x1-layers-open');
  const tumour = listing.find(b => /tumo/i.test(b.label));
  if (tumour) {
    await js(`(()=>{const b=[...document.querySelectorAll('input[type=checkbox],[role=switch],[role=checkbox]')].find(e=>/tumo/i.test((e.getAttribute('aria-label')||e.closest('label')?.textContent||e.parentElement?.textContent||'')));if(b&&!b.checked)b.click();})()`);
    await delay(2500);
  }
  await press('Layers').catch(() => {});
  await delay(1200);
  const f = await a.field(), cam = await a.camera();
  const grid = await a.probeGrid(f, a.options.grid ?? 90);
  await a.step('after the tumour layer is switched on', {tumourLayer: tumour ?? null, pickCount: grid.length}, 'x1-layers-tumour');
  a.out.census = {grid, field: f, camera: cam, n: a.options.grid ?? 90};
}


/** Stage ghost: the Layers control's "Inspection-only transparency / hidden anatomy" switched on (the ordinary way to see the tumour under the bone), then the picks. */
async function accessGhost(a) {
  const {js, press} = a;
  await a.begin();
  await press('Layers'); await delay(600);
  await js(`(()=>{const b=[...document.querySelectorAll('input[type=checkbox]')].find(e=>/hidden anatomy/i.test(e.closest('label')?.textContent||e.parentElement?.textContent||''));if(b&&!b.checked)b.click();})()`);
  await delay(2500);
  await press('Layers').catch(() => {}); await delay(1500);
  const f = await a.field(), cam = await a.camera(), n = a.options.grid ?? 90;
  const grid = await a.probeGrid(f, n);
  await a.step('hidden anatomy shown (inspection transparency on)', {pickCount: grid.length}, 'x1-ghost');
  a.out.census = {grid, field: f, camera: cam, n};
}


const axisOfPose = p => { const [x, y, z, w] = p.quaternion; return [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]; };
/** Steer a hand's tool by hand toward a RAS point with the steering keys only (arrows across the shaft, W along it), from the accepted poses: calibrate the arrows, line the
 * shaft up with the target, advance until the tool stops (contact flag, no progress) or arrives. Returns the trace and the end state. */
async function steerByHand(a, slot, target, {maxAdvanceMs = 40000, tolMm = 1.2} = {}) {
  const {keyTo, holdKey, pose, dist} = a;
  await a.selectHand(slot);
  const sub = (u, v) => u.map((x, i) => x - v[i]), dot = (u, v) => u.reduce((s, x, i) => s + x * v[i], 0);
  const cal = {};
  for (const [name, plus, minus] of [['right', 'ArrowRight', 'ArrowLeft'], ['up', 'ArrowUp', 'ArrowDown']]) {
    const before = (await pose(slot)).position;
    await holdKey(plus, 300); await delay(150);
    const mid = (await pose(slot)).position;
    await holdKey(minus, 300); await delay(150);
    cal[name] = sub(mid, before).map(v => v / .3);
  }
  const trace = [];
  const lateralOf = (delta, axis) => { const d = dot(delta, axis); return delta.map((v, i) => v - d * axis[i]); };
  for (let i = 0; i < 14; i++) {
    const p = await pose(slot), axis = axisOfPose(p), delta = lateralOf(sub(target, p.position), axis);
    const err = Math.hypot(...delta);
    trace.push({phase: 'align', i, tip: p.position, lateralErrMm: err, dist: dist(p.position, target), contact: !!p.contact});
    if (err <= tolMm) break;
    const t = arrowSolve(cal.right, cal.up, delta);
    if (!t) break;
    for (const [code, seconds] of [[t.right >= 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(t.right)], [t.up >= 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(t.up)]]) {
      let left = Math.min(seconds, 4) * 1000;
      while (left > 30) { const c = Math.min(left, 600); await holdKey(code, c); left -= c; await delay(100); }
    }
    await delay(200);
  }
  const began = Date.now();
  let last = null, still = 0, end = null;
  while (Date.now() - began < maxAdvanceMs) {
    const p = await pose(slot), d = dist(p.position, target), ahead = dot(sub(target, p.position), axisOfPose(p));
    trace.push({phase: 'advance', tip: p.position, dist: d, ahead, contact: !!p.contact, limited: !!p.contactLimited, effect: await a.effect(slot), depth: await a.depth(slot)});
    if (d <= tolMm || ahead <= 0) { end = 'arrived'; break; }
    if (last !== null && last - d < .15) { if (++still >= 3) { end = p.contact || p.contactLimited ? 'stopped in contact' : 'stopped (no progress)'; break; } } else still = 0;
    last = d;
    await holdKey('KeyW', 350); await delay(250);
  }
  const p = await pose(slot);
  return {end: end ?? 'time', tip: p.position, quaternion: p.quaternion, axis: axisOfPose(p), distToTargetMm: dist(p.position, target), contact: !!p.contact, contactLimited: !!p.contactLimited, trace, cal};
}

/** Stage reach (items 1 and 2): for target tumour surface points that the working view does not let the pointer take (under the bone rim), what the engine says about
 * the way to each (the bridge query the F key uses: the answer and the sentence the card shows), and what happens when the user steers the CUSA toward it by hand. */
async function accessReach(a) {
  const {js, q} = a;
  const targets = a.options.targets ?? [{name: 'T2 tumour under the bone rim', ras: [4.3, -4.7, 88.5]}, {name: 'T1 tumour behind the cortex', ras: [1.4, 12.1, 84.8]}];
  const hash = a.options.caseHash;   // the prepared start's own case hash (prepared-start.json), passed by the runner
  a.out.caseHash = hash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  for (const target of targets) {
    for (const slot of ['right', 'left']) {
      await a.begin();
      const t0 = await a.now(), answer = await ask(target.ras, slot), ms = (await a.now()) - t0;
      await a.step(`ask: can the ${slot} hand reach ${target.name}`, {target, slot, answer, askMs: ms});
    }
  }
  const T = targets[0];
  await a.begin();
  await a.step('the CUSA before steering', {target: T});
  const result = await steerByHand(a, 'right', T.ras);
  await delay(2500);   // the stop is named by the engine's touching answer a moment after the stop
  const contactEvents = await js(`(window.__episodeHarness.bring??[]).filter(e=>e.event==='surgical-episode-contact').slice(-4)`);
  await a.step(`steered by hand toward ${T.name}: ${result.end}`, {target: T, steer: {...result, trace: result.trace.slice(-12)}, effect: await a.effect('right'), depth: await a.depth('right'), contactEvents}, 'x1-steered-stop');
}


/** The reach of a hand over a fixed sample of tumour surface points, by the engine's own bridge query (what the F key asks): per point clear / pressing / the refusal code. */
async function reachOver(a, ask, sample, slot) {
  const rows = [];
  for (const point of sample) {
    let answer = null;
    try { answer = await ask(point, slot); } catch (error) { answer = {status: 'error', reason: String(error.message ?? error)}; }
    rows.push(answer?.status === 'site' ? (answer.yielding?.length ? 'pressing' : 'clear') : (answer?.code ?? answer?.status ?? 'none'));
  }
  const tally = {}; for (const r of rows) tally[r] = (tally[r] ?? 0) + 1;
  return {rows, tally, offered: rows.filter(r => r === 'clear' || r === 'pressing').length, clear: rows.filter(r => r === 'clear').length};
}

/** Stage progress (item 5 and the working-space numbers of 3d): the CUSA removes tissue in three plunges along its own axis; before and after each, the hand's reach over the
 * fixed sample of tumour surface points, the deepest the tool has been, the picks of the working view (tumour area is classified offline) and the cards. */
async function accessProgress(a) {
  const {js, q} = a;
  const sample = a.options.sample, hash = a.options.caseHash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  const f = await a.field(), n = a.options.grid ?? 60;
  const start = await a.pose('right'), axis = axisOfPose(start);
  const depthOf = p => -((p[0] - start.position[0]) * axis[0] + (p[1] - start.position[1]) * axis[1] + (p[2] - start.position[2]) * axis[2]) * -1;
  const snapshot = async (label) => {
    await a.begin();
    const t0 = await a.now(), reach = await reachOver(a, ask, sample, 'right'), ms = (await a.now()) - t0;
    const grid = await a.probeGrid(f, n);
    const tip = (await a.pose('right')).position;
    a.out.stages = a.out.stages ?? {}; a.out.stages[label] = {reach, grid, tip, deepestAlongAxisMm: depthOf(tip), countMs: ms};
    await a.step(label, {reach: {tally: reach.tally, offered: reach.offered, clear: reach.clear}, deepestAlongAxisMm: depthOf(tip), tip, countMs: ms, picks: grid.length}, 'x1-' + label.replace(/\W+/g, '-'));
  };
  await snapshot('stage 0 before any removal');
  await a.selectHand('right');
  for (let stage = 1; stage <= 3; stage++) {
    await a.begin();
    await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(a.options.plungeMs ?? 2600); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
    await delay(900);
    await snapshot(`stage ${stage} after CUSA plunge ${stage}`);
  }
}


/** Stage toolchange (W2): the CUSA cuts three plunges (a bore narrower than the suction), then the right hand's tray changes it to the Frazier suction: the new tool is asked for by
 * place with strict ways only and, with none, stays withdrawn with the refusal on the card. Cards, hand poses and the episode's tick windows at the change, +30 s and +60 s. */
async function accessToolChange(a) {
  const {js, press, wait} = a;
  await a.selectHand('right');
  for (let stage = 1; stage <= 3; stage++) {
    await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(a.options.plungeMs ?? 2600); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
    await delay(900);
  }
  await a.begin();
  await a.step('cusa in the bore', {}, 'w2-cusa-in-bore');
  await a.begin();
  const t0 = await a.now();
  await press('Frazier suction');
  await wait(async () => (await a.pose('right'))?.instrument === 'frazier_suction' || !!(await a.text(a.cap('right') + ' tool change stopped')), 'suction exchanged or stopped', 120000);
  await wait(() => js(`!document.querySelector('[aria-label="Right hand progress"]')`), 'right change finished', 120000);
  await delay(1000);
  await a.step('after the tool change', {changeMs: (await a.now()) - t0, stopped: await a.text(a.cap('right') + ' tool change stopped'), effect: await a.text(a.cap('right') + ' last effect')}, 'w2-toolchange-no-strict-way');
  for (const s of [30, 60]) { await delay(30000); await a.step('+' + s + ' s', {stopped: await a.text(a.cap('right') + ' tool change stopped')}, s === 60 ? 'w2-toolchange-plus60' : null); }
}

/** The soft tissue's displacement field as the app holds it (the FIELD stream's deformation rows: a displacement in mm for each moved cell), trimmed to the cells that moved. */
const deformationDump = js => js(`(()=>{const b=globalThis.__resectionlabEpisode?.consumer?.buffers?.get(4);if(!b||!b.keys)return null;const keys=[...b.keys],rows=b.rows,out={keys:[],rows:[]};
  for(let i=0;i<keys.length;i++){const d=Math.hypot(rows[3*i],rows[3*i+1],rows[3*i+2]);if(d>0.02){out.keys.push(keys[i]);out.rows.push(rows[3*i],rows[3*i+1],rows[3*i+2]);}}
  return {count:keys.length,moved:out.keys.length,keys:out.keys.slice(0,6000),rows:out.rows.slice(0,18000)}})()`);

/** Stage retract (3d): the left hand takes the brain retractor to the cortex beside the CUSA's column, advances to touching and holds; before and after, the reach over the fixed
 * sample, the picks of the view, and the soft tissue's displacement field. The hold stays loaded while the right hand works. */
async function accessRetract(a) {
  const {js, q, press, wait} = a;
  const sample = a.options.sample, hash = a.options.caseHash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  const f = await a.field(), n = a.options.grid ?? 60;
  const snap = async label => {
    await a.begin();
    const t0 = await a.now(), reach = await reachOver(a, ask, sample, 'right'), ms = (await a.now()) - t0;
    const grid = await a.probeGrid(f, n), deform = await deformationDump(js);
    a.out.stages = a.out.stages ?? {}; a.out.stages[label] = {reach, grid, deform, countMs: ms};
    await a.step(label, {reach: {tally: reach.tally, offered: reach.offered, clear: reach.clear}, moved: deform?.moved ?? null, countMs: ms, picks: grid.length}, 'x1-' + label.replace(/\W+/g, '-'));
  };
  await snap('before retraction');
  // the cortex beside the column: the working point of the CUSA (4 mm ahead of its tip), a pick 55 px to one side
  const tip = await a.pose('right'), axis = axisOfPose(tip);
  const work = tip.position.map((v, i) => v + 4 * axis[i]);
  const cam = await a.camera(), c0 = a.pixelOf(cam, work);
  let target = null;
  for (const dx of [-70, 70, -100, 100, -50, 50]) {
    const hit = await a.surfaceAt(Math.round(c0.x + dx), Math.round(c0.y));
    if (hit && a.dist(hit, work) > 4 && a.dist(hit, work) < 14) { target = {x: Math.round(c0.x + dx), y: Math.round(c0.y), ras: hit}; break; }
  }
  if (!target) throw Error('no cortex beside the column to retract');
  a.out.retractAt = target;
  // First as a user would try it: the CUSA stands at its working point in the opening and the left hand takes the retractor (the tray change brings it to the working point).
  await a.begin();
  await a.selectHand('left');
  await press('Brain retractor');
  await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await delay(1500);
  await a.step('the retractor taken with the CUSA in the opening: what the card says', {left: await a.pose('left')}, 'x1-retractor-blocked');
  // Then as a surgeon would: the CUSA is withdrawn, the retractor placed on the cortex beside the column and held, the CUSA brought back.
  await a.begin();
  await a.selectHand('right');
  await press('Withdraw right hand');
  await wait(async () => (await a.pose('right'))?.inserted === false, 'right withdrawn', 60000);
  await a.selectHand('left');
  await a.mouse('mouseMoved', target.x, target.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'retractor brought', 90000);
  await a.step('the CUSA withdrawn; the retractor brought to the cortex beside the column', {target, left: await a.pose('left')}, 'x1-retractor-brought');
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try {
    while (Date.now() - began < 30000) {
      const p = await a.pose('left'), d = await a.depth('left');
      if (p?.contact || /Touching|inside/.test(d ?? '')) break;
      await delay(120);
    }
  } finally { await a.keyTo('KeyW', false); }
  await a.holdKey('KeyG', 150);
  await wait(async () => { const p = await a.pose('left'); return !!(p?.held || p?.grip); }, 'the retractor holds', 20000).catch(() => {});
  await delay(2500);
  await a.step('the retractor holds the cortex', {left: await a.pose('left')}, 'x1-retractor-holding');
  // the CUSA comes back to the working point beside the retractor
  await a.begin();
  await a.selectHand('right');
  const cam2 = await a.camera(), c1 = a.pixelOf(cam2, work);
  await a.mouse('mouseMoved', Math.round(c1.x), Math.round(c1.y)); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing|Moving out/.test(t)), 'CUSA brought back', 90000);
  await delay(1500);
  await a.step('the CUSA brought back to the working point beside the held retractor', {right: await a.pose('right')}, 'x1-retractor-cusa-back');
  await snap('after retraction (hold kept)');
}

/** Stage both (item 4): the suction (left) is brought to the CUSA's own working point with the CUSA at its stand-off: the engine's answer names the other instrument where it is in the way
 * and gives the shaft clearance of the way it chose; then the CUSA removes tissue with the suction in the cavity and the two hands' contacts are named. */
async function accessBoth(a) {
  const {js, q, wait} = a;
  const hash = a.options.caseHash;
  const tip = await a.pose('right'), axis = axisOfPose(tip), work = tip.position.map((v, i) => v + 4 * axis[i]);
  const cam = await a.camera(), px = a.pixelOf(cam, work);
  const hit = await a.surfaceAt(Math.round(px.x), Math.round(px.y));
  await a.begin();
  await a.step('the CUSA at its working point; the suction withdrawn', {work, pointer: px, hit}, 'x1-both-start');
  await a.selectHand('left');
  const from = await js('(window.__episodeHarness.bring??[]).length');
  await a.mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(250);
  await a.begin();
  const t0 = await a.now();
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'suction brought', 90000);
  const events = await js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({...e,at:Math.round(e.at)}))`);
  await a.step('F for the suction at the CUSA\'s working point', {keyToEndS: ((await a.now()) - t0) / 1000, events}, 'x1-both-suction-brought');
  await delay(1500);
  const touch = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'left',touching:true})`);
  const touchRight = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'right',touching:true})`);
  await a.step('both instruments in the field: what each touches', {touchLeft: touch, touchRight}, 'x1-both-in-field');
  // the CUSA removes tissue with the suction in the cavity
  await a.begin();
  await a.selectHand('right');
  await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(2400); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
  await delay(1200);
  const touch2 = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'left',touching:true})`);
  await a.step('the CUSA has removed tissue with the suction in the cavity', {touchLeft: touch2}, 'x1-both-working');
}


/** The material under a pixel by the app's own along-ray probe (region material of the first displayed surface: bone, membrane, soft_tissue, tumor, vessel). */
async function pickMaterial(a, px, cam) {
  const cx = (cam.rect[0] + cam.rect[2]) / 2, cy = (cam.rect[1] + cam.rect[3]) / 2, scale = Math.tan(cam.fov * Math.PI / 360) / ((cam.rect[3] - cam.rect[1]) / 2);
  const dir = cam.forward.map((v, i) => v + (px.x - cx) * scale * cam.right[i] - (px.y - cy) * scale * cam.up[i]), len = Math.hypot(...dir);
  return a.js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:${a.q(cam.position)},direction:${a.q(dir.map(v => v / len))},reply:v=>{out=v}}}));return out})()`);
}
/** The displayed place of a given material nearest a RAS point: a grid of picks, each classified by the along-ray probe. */
async function nearestOfMaterial(a, material, near) {
  const f = await a.field(), cam = await a.camera(), n = 36;
  let best = null;
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const px = {x: Math.round(f.left + f.w * (i + .5) / n), y: Math.round(f.top + f.h * (j + .5) / n)};
    const hit = await a.surfaceAt(px.x, px.y);
    if (!hit) continue;
    const d = a.dist(hit, near);
    if (best && d >= best.d) continue;
    const m = await pickMaterial(a, px, cam);
    if (m?.material === material) best = {d, px, ras: hit, object: m.object};
  }
  return best;
}

/** Stage bone (3b): the CUSA's side of the window, the cranial drill taken and brought to the exposed bone nearest the hidden target, applied; what the cards say and whether the
 * engine's answer for the target changes. Records exactly where the ordinary controls fail. */
async function accessBone(a) {
  const {js, q, press, wait} = a;
  const hash = a.options.caseHash, T = a.options.target ?? [4.3, -4.7, 88.5];
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  await a.begin();
  await a.step('target before', {target: T, answer: await ask(T, 'right')});
  const bone = await nearestOfMaterial(a, 'bone', T);
  a.out.boneTarget = bone;
  await a.step('exposed bone nearest the target', {bone}, 'x1-bone-target');
  if (!bone) throw Error('no exposed bone in the view');
  await a.selectHand('right');
  await a.begin();
  await press('Cranial drill');
  await wait(async () => (await a.pose('right'))?.instrument === 'cranial_drill', 'drill exchanged', 90000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await a.step('the cranial drill taken', {right: await a.pose('right')}, 'x1-bone-drill-taken');
  await a.mouse('mouseMoved', bone.px.x, bone.px.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'drill brought', 90000);
  await a.step('the drill brought to the bone', {bone, right: await a.pose('right')}, 'x1-bone-drill-brought');
  await a.begin();
  await a.keyTo('Space', true); await delay(300); await a.keyTo('KeyW', true); await delay(a.options.drillMs ?? 6000); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
  await delay(1200);
  await a.step('the drill applied to the bone for a few seconds', {effect: await a.effect('right'), right: await a.pose('right')}, 'x1-bone-drilled');
  await a.step('target after', {target: T, answer: await ask(T, 'right')});
}

/** Stage dura (3c): the dural scissors taken and brought to the dura edge nearest the target, closed several times along the edge. */
async function accessDura(a) {
  const {js, q, press, wait} = a;
  const hash = a.options.caseHash, T = a.options.target ?? [4.3, -4.7, 88.5];
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  await a.begin();
  await a.step('target before', {target: T, answer: await ask(T, 'right')});
  const dura = await nearestOfMaterial(a, 'membrane', T);
  a.out.duraTarget = dura;
  await a.step('exposed dura nearest the target', {dura}, 'x1-dura-target');
  if (!dura) throw Error('no exposed dura in the view');
  await a.selectHand('right');
  await a.begin();
  await press('Dural scissors');
  await wait(async () => (await a.pose('right'))?.instrument === 'dural_scissors', 'scissors exchanged', 90000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await a.mouse('mouseMoved', dura.px.x, dura.px.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'scissors brought', 90000);
  await a.step('the dural scissors brought to the dura', {dura, right: await a.pose('right')}, 'x1-dura-scissors-brought');
  await a.begin();
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try { while (Date.now() - began < 20000) { const p = await a.pose('right'), d = await a.depth('right'); if (p?.contact || /Touching|inside/.test(d ?? '')) break; await delay(120); } } finally { await a.keyTo('KeyW', false); }
  for (let i = 0; i < 4; i++) { await a.holdKey('Space', 700); await delay(500); await a.holdKey('KeyW', 400); await delay(300); }
  await delay(1200);
  await a.step('the scissors closed four times at the dura', {effect: await a.effect('right'), right: await a.pose('right')}, 'x1-dura-cut');
  await a.step('target after', {target: T, answer: await ask(T, 'right')});
}

/** Stage access: the regression of the demonstration, items 1, 2a, 2b and 3d in one run: the refusal of an unreachable tumour point with its obstacles named, the CUSA steered
 * toward the hidden point and the name of what stopped it, the retractor placed and held with the CUSA withdrawn, the CUSA brought back and the reach counted before and after.
 * Verdicts at the end; the duration is in out.durationS. */
async function accessAccess(a) {
  const t0 = Date.now(), {js, q} = a;
  await accessReach(a);
  const stopStep = a.out.steps.find(s => s.steer);
  await accessRetract(a);
  const refused = a.out.steps.find(s => s.answer && s.answer.status === 'refused');
  const steps = a.out.steps;
  const holdStep = steps.find(s => s.name === 'the retractor holds the cortex');
  const before = a.out.stages?.['before retraction']?.reach, after = a.out.stages?.['after retraction (hold kept)']?.reach;
  const named = (stopStep?.cards?.right ?? []).concat(stopStep?.contactEvents?.map(e => e.text) ?? []).some(t => /Stopped on /.test(t ?? ''));
  a.out.verdicts = {
    refusalNamesObstacles: !!refused && /in the way: .+ of \d+ ways/.test(refused.answer.reason ?? ''),
    steeredStopIsNamed: named,
    retractorHeld: !!(holdStep?.left?.held || holdStep?.left?.grip),
    reachCountedBeforeAfter: !!before && !!after, offeredBefore: before?.offered ?? null, offeredAfter: after?.offered ?? null,
  };
  a.out.durationS = (Date.now() - t0) / 1000;
}

// ---- unit X2: the physical facts of "see it, cannot reach it, change the exposure, reach it" -----------------------------------------------------------------
// Every fact below is read from the engine's state after ordinary inputs: the accepted POSE (the tool's tip and axis, its contact flags), the read-only touching
// query on a copy of the world (what the posed tool touches, by region), the engine's requested view (removed cells, holds, placed instruments and their load) and the
// FIELD stream's displacement rows. The Bring query's answer is recorded beside them and labelled as the query; it is never the verdict.

/** What the working view draws under a pixel: the app's own pick (the point) and the material of the first displayed surface along the camera ray through it. */
async function drawnAt(a, px) {
  const cam = await a.camera(), point = await a.surfaceAt(Math.round(px.x), Math.round(px.y));
  const along = await pickMaterial(a, px, cam);
  return {pixel: [Math.round(px.x), Math.round(px.y)], point, material: along?.material ?? null, object: along?.object ?? null};
}

/** The drawn places of a material in the working view: a grid of the app's own along-ray picks, thinned to places `spacingMm` apart. */
async function drawnPlaces(a, material, {n = 40, spacingMm = 2.5, max = 40} = {}) {
  const f = await a.field(), cam = await a.camera(), out = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const px = {x: Math.round(f.left + f.w * (i + .5) / n), y: Math.round(f.top + f.h * (j + .5) / n)};
    const m = await pickMaterial(a, px, cam);
    if (m?.material !== material) continue;
    const point = await a.surfaceAt(px.x, px.y);
    if (point && out.every(o => a.dist(o.point, point) >= spacingMm)) out.push({pixel: [px.x, px.y], point, object: m.object});
  }
  return out.slice(0, max);
}

/** The engine's requested view (removed cells, holds, placed instruments with their load): engine state at a tick boundary. */
const engineView = (a, fields = ['removed', 'holds', 'nativeWorldV1']) => a.js(`window.__sandboxSession.view(${a.q(fields)}).then(v=>({ms:v.ms,error:v.error??null,stateId:v.stateId??null,
  removed:v.removed??null,removedSubSamples:v.removedSubSamples??null,holds:v.holds??null,placed:(v.native?.placed??[]).map(p=>({id:p.id,instrument:p.instrument,owner:p.owner,attached:p.attached,holdingForceN:p.holdingForceN,reactionN:p.reactionN})),digest:v.native?.digest??null}))`);

/** What a hand's posed tool touches now (the touching query on a copy of the world): region, class, reach into it (mm). */
const touching = (a, slot, point) => a.js(`window.resectionApi.sandboxWorkingSite({caseHash:${a.q(a.options.caseHash)},pointRasMm:${a.q(point)},slot:${a.q(slot)},touching:true})`).catch(e => ({error: String(e)}));
/** The Bring query (what F asks) for a point: recorded as the QUERY, never as the physical verdict. */
const askQuery = (a, slot, point) => a.js(`window.resectionApi.sandboxWorkingSite({caseHash:${a.q(a.options.caseHash)},pointRasMm:${a.q(point)},slot:${a.q(slot)}})`).catch(e => ({error: String(e)}));

/** F with the pointer on `px` for the selected hand: waits for the card's progress line to go and the hand to settle; returns the engine's tip and what the app planned. */
async function bringAt(a, slot, px) {
  const {js} = a;
  await a.selectHand(slot);
  const from = await js('(window.__episodeHarness.bring??[]).length'), t0 = await a.now();
  await a.mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(250);
  await a.holdKey('KeyF', 60); await delay(600);
  const progress = () => a.text(a.cap(slot) + ' progress');
  let saw = false;
  await a.wait(async () => { const p = await progress(); if (p) { saw = true; return false; }
    const ev = await js(`(window.__episodeHarness.bring??[]).slice(${from}).some(e=>e.event==='surgical-bring-result')`);
    return ev || (!saw && (await a.now()) - t0 > 3500); }, 'Bring settled', 90000);
  await delay(900);
  const events = await js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({event:e.event,ok:e.ok,message:e.message,reachedMm:e.reachedMm,point:e.point,standoff:e.standoff,source:e.source,surface:e.surface,
    answer:e.answer?{status:e.answer.status,code:e.answer.code,reason:e.answer.reason,surface:e.answer.surface,rule:e.answer.rule,yielding:e.answer.yielding,siteRasMm:e.answer.siteRasMm,approachRasUnit:e.answer.approachRasUnit,distanceFromPointMm:e.answer.distanceFromPointMm,source:e.answer.source}:undefined,
    text:e.text,contacts:e.contacts,at:Math.round(e.at)}))`);
  return {keyToEndS: ((await a.now()) - t0) / 1000, events, hand: await a.pose(slot)};
}

/** The hand's tool advanced along its own axis with W (no Space: nothing is cut) until its tip is within `tolMm` of `target`, passes it, or stops (no progress). */
async function advanceTo(a, slot, target, {tolMm = 2, maxMs = 15000, stepMs = 300} = {}) {
  const sub = (u, v) => u.map((x, i) => x - v[i]), dot = (u, v) => u.reduce((s, x, i) => s + x * v[i], 0);
  await a.selectHand(slot);
  const began = Date.now(), trace = [];
  let last = null, still = 0, end = 'time';
  while (Date.now() - began < maxMs) {
    const p = await a.pose(slot), d = a.dist(p.position, target), ahead = dot(sub(target, p.position), axisOfPose(p));
    trace.push({tip: p.position.map(v => +v.toFixed(2)), d: +d.toFixed(2), ahead: +ahead.toFixed(2), contact: !!p.contact, limited: !!p.contactLimited});
    if (d <= tolMm) { end = 'arrived'; break; }
    if (ahead <= -tolMm) { end = 'passed beside it'; break; }
    if (last !== null && last - d < .1) { if (++still >= 3) { end = p.contact || p.contactLimited ? 'stopped in contact' : 'stopped (no progress)'; break; } } else still = 0;
    last = d;
    await a.holdKey('KeyW', stepMs); await delay(200);
  }
  await delay(1500);   // the touching name is asked by the app a moment after a stop
  const p = await a.pose(slot);
  return {end, tip: p.position, axis: axisOfPose(p), distMm: a.dist(p.position, target), contact: !!p.contact, contactLimited: !!p.contactLimited, trace: trace.slice(-8)};
}

/** The physical facts of one hand at one target: tip distance, contact flags, what it touches (touching query), the card's text. */
async function handFacts(a, slot, target) {
  const p = await a.pose(slot);
  const touch = await touching(a, slot, target);
  return {tip: p?.position ?? null, reactionN: p?.reactionN ?? null, axis: p ? axisOfPose(p) : null, distMm: p ? a.dist(p.position, target) : null, contact: !!p?.contact, contactLimited: !!p?.contactLimited,
    inserted: p?.inserted ?? null, instrument: p?.instrument ?? null, held: !!p?.held, grip: !!p?.grip, placed: !!p?.placed,
    touches: Array.isArray(touch?.contacts) ? touch.contacts : (touch?.contacts ?? touch), card: await a.cardText(slot), effect: await a.effect(slot), depth: await a.depth(slot)};
}

/** The camera orbited by the user's gesture: Shift + right-drag in the field by (dx, dy) pixels, in short moves. */
async function orbit(a, dx, dy) {
  const f = await a.field(), x0 = Math.round(f.left + f.w * .5), y0 = Math.round(f.top + f.h * .5), n = Math.max(4, Math.ceil(Math.hypot(dx, dy) / 12));
  const ev = (type, x, y, buttons) => a.send('dispatchMouseEvent', {type, x, y, button: 'right', buttons, modifiers: 8, clickCount: type === 'mouseMoved' ? 0 : 1});
  await a.keyTo('ShiftLeft', true);
  await ev('mousePressed', x0, y0, 2);
  for (let i = 1; i <= n; i++) { await ev('mouseMoved', Math.round(x0 + dx * i / n), Math.round(y0 + dy * i / n), 2); await delay(25); }
  await ev('mouseReleased', x0 + dx, y0 + dy, 0);
  await a.keyTo('ShiftLeft', false);
  await delay(1200);
  return a.camera();
}

/** The point's pixel in the present view, refined to the nearest pixel whose own pick is drawn on `material` and within `tolMm` of the point; null when none (not drawn). */
async function pixelDrawing(a, point, material = 'tumor', tolMm = 1.5) {
  const cam = await a.camera(), c = a.pixelOf(cam, point);
  let best = null;
  for (let r = 0; r <= 12; r += 3) for (let dy = -r; dy <= r; dy += 3) for (let dx = -r; dx <= r; dx += 3) {
    if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
    const px = {x: Math.round(c.x + dx), y: Math.round(c.y + dy)}, d = await drawnAt(a, px);
    if (!d.point) continue;
    const e = a.dist(d.point, point);
    if (e <= tolMm && (material === null || d.material === material) && (!best || e < best.errMm)) best = {...d, errMm: e};
  }
  return best;
}

/** The deformation rows near points: the largest displacement (mm) of a moved cell within `radiusMm` of each point, and the maximum over all rows. Needs the scene's
 * cell -> RAS map, which the renderer does not hold: the rows are dumped and reduced offline (probe/displacement.py) against the same cells. */
const deformationRows = a => deformationDump(a.js);

/** The working view the run began in: when the camera has left it (Inspect cut flies the view when a tool leaves a cavity), I (the ordinary toggle) returns it. */
async function ensureView(a) {
  const same = c => a.out.view0 && a.dist(c.position, a.out.view0.position) < 1 && a.dist(c.target ?? c.position, a.out.view0.target ?? a.out.view0.position) < 1;
  if (!a.out.view0) { a.out.view0 = await a.camera(); return true; }
  for (let i = 0; i < 2; i++) {
    if (same(await a.camera())) return true;
    await a.holdKey('KeyI', 60); await delay(1800);
  }
  const ok = same(await a.camera());
  a.out.viewRestores = (a.out.viewRestores ?? 0) + 1;
  return ok;
}
/** Touches the target's own material (the touching query lists it within the skin): the physical test that the tool is AT the tumour, not on what covers it. */
const touchesTumour = facts => Array.isArray(facts.touches) && facts.touches.some(c => /Tumou?r/i.test(c.what ?? '') && (c.depthMm ?? -1) >= -0.6);

/** Stage physical (item 2 census): every drawn place of tumour in the present view (the app's own along-ray pick reads 'tumor'), the hand brought by F with the pointer
 * on it and then fed along its axis with W, the tip's distance to the drawn point read from the engine's pose: physically reached or stopped, and on what. */
async function accessPhysical(a) {
  const slot = a.options.slot ?? 'right';
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  await a.begin();
  await ensureView(a);
  const places = a.options.places ?? await drawnPlaces(a, 'tumor', {n: a.options.grid ?? 40, spacingMm: a.options.spacingMm ?? 3, max: a.options.max ?? 14});
  await a.step('drawn tumour places in the view', {places, camera: await a.camera()}, 'x2-physical-start');
  a.out.places = [];
  for (const [k, place] of places.entries()) {
    await a.begin();
    const viewOk = await ensureView(a);
    const drawn = await drawnAt(a, {x: place.pixel[0], y: place.pixel[1]}), T = drawn.point ?? place.point;
    const brought = await bringAt(a, slot, {x: place.pixel[0], y: place.pixel[1]});
    const afterBring = await handFacts(a, slot, T);
    const fed = await advanceTo(a, slot, T, {maxMs: a.options.feedMs ?? 9000});
    const facts = await handFacts(a, slot, T);
    const row = {k, pixel: place.pixel, drawn, target: T, brought: {keyToEndS: brought.keyToEndS, events: brought.events.slice(-6)}, afterBring: {distMm: afterBring.distMm, card: afterBring.card, touches: afterBring.touches},
      fed: {end: fed.end, distMm: fed.distMm, trace: fed.trace}, facts, viewOk, reached: facts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(facts)};
    a.out.places.push(row);
    await a.step(`place ${k}: ${row.reached ? 'reached' : 'not reached'} (${facts.distMm.toFixed(1)} mm)`, {place: row}, k < (a.options.stills ?? 3) ? `x2-physical-${k}` : null);
  }
}

/** Stage point (item 2 for chosen places, and the start of items 3 to 5): the drawn check, F, the feed along the axis, the steering by hand, the names of what stops the
 * tool; for each hand in `slots`. Options: targets [{name, ras}] (the point; its pixel is found where the view draws it), orbit [dx, dy]. */
async function accessPoint(a) {
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  a.out.targets = [];
  for (const target of a.options.targets) {
    for (const slot of a.options.slots ?? ['right', 'left']) {
      await a.begin();
      const viewOk = await ensureView(a);
      const px = await pixelDrawing(a, target.ras, a.options.material ?? 'tumor');
      const row = {name: target.name, slot, drawn: px, viewOk};
      if (!px) { a.out.targets.push(row); await a.step(`${target.name}: not drawn in this view`, {row}); continue; }
      const T = px.point;
      row.query = await askQuery(a, slot, T);
      const brought = await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
      row.brought = {keyToEndS: brought.keyToEndS, events: brought.events.slice(-6), facts: await handFacts(a, slot, T)};
      row.fed = await advanceTo(a, slot, T, {maxMs: 9000});
      row.fedFacts = await handFacts(a, slot, T);
      row.reachedAfterFeed = row.fedFacts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(row.fedFacts);
      await a.step(`${target.name}, ${slot} hand: F then W`, {row: {...row, query: {status: row.query?.status, code: row.query?.code, reason: row.query?.reason, surface: row.query?.surface, yielding: row.query?.yielding}}}, `x2-point-${target.name}-${slot}-fed`.replace(/\W+/g, '-'));
      if (!row.reachedAfterFeed && a.options.steer !== false) {
        row.steer = await steerByHand(a, slot, T, {maxAdvanceMs: 20000, tolMm: a.options.tolMm ?? 2});
        row.steer.trace = row.steer.trace.slice(-6);
        await delay(2500);
        row.steerFacts = await handFacts(a, slot, T);
        row.reachedAfterSteer = row.steerFacts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(row.steerFacts);
        await a.step(`${target.name}, ${slot} hand: steered by hand toward it`, {row: {steer: row.steer, steerFacts: row.steerFacts}}, `x2-point-${target.name}-${slot}-steered`.replace(/\W+/g, '-'));
      }
      a.out.targets.push(row);
      if (a.options.withdrawBetween !== false) { await a.selectHand(slot); await a.press('Withdraw ' + slot + ' hand').catch(() => {}); await delay(2500); }
    }
  }
}

/** Shift + an arrow held `ms`: the hand's tool tilts about its tip (the keys the hint names). Returns the axis change in degrees. */
async function tiltHand(a, slot, arrow, ms) {
  await a.selectHand(slot);
  const before = axisOfPose(await a.pose(slot));
  await a.keyTo('ShiftLeft', true); await a.holdKey(arrow, ms); await a.keyTo('ShiftLeft', false);
  await delay(500);
  const after = axisOfPose(await a.pose(slot));
  return Math.acos(Math.max(-1, Math.min(1, before.reduce((s, v, i) => s + v * after[i], 0)))) * 180 / Math.PI;
}

/** Stage tilt (item 3a): from the stop of item 2 at one target, the user tilts the hand (Shift + arrows: which and how long), lines the tip up again with the arrows,
 * feeds it with W; repeated over a fan of tilts. The physical working freedom is the count of the tried tilts whose tip reaches the point. */
async function accessTilt(a) {
  const slot = a.options.slot ?? 'right', target = a.options.target;
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  await ensureView(a);
  const px = await pixelDrawing(a, target.ras, 'tumor');
  if (!px) throw Error('the target is not drawn in this view');
  const T = px.point;
  a.out.target = {name: target.name, drawn: px};
  await a.begin();
  const brought = await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
  const fed = await advanceTo(a, slot, T, {maxMs: 9000});
  const base = await handFacts(a, slot, T);
  await a.step('before: F then W', {T, brought: brought.events.slice(-4), fed, base}, 'x2-tilt-before');
  a.out.tries = [];
  const fan = a.options.fan ?? [['ArrowLeft', 900], ['ArrowRight', 900], ['ArrowUp', 900], ['ArrowDown', 900], ['ArrowLeft', 1800], ['ArrowRight', 1800], ['ArrowUp', 1800], ['ArrowDown', 1800]];
  for (const [arrow, ms] of fan) {
    await a.begin();
    // back out 6 mm (S), tilt, then the same steering a user does: arrows to line up, W to feed
    await a.selectHand(slot); await a.holdKey('KeyS', 1200); await delay(300);
    const deg = await tiltHand(a, slot, arrow, ms);
    const steer = await steerByHand(a, slot, T, {maxAdvanceMs: 16000, tolMm: a.options.tolMm ?? 2});
    await delay(2000);
    const facts = await handFacts(a, slot, T);
    const row = {keys: `Shift+${arrow} ${ms} ms`, tiltDeg: deg, end: steer.end, distMm: facts.distMm, reached: facts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(facts), facts};
    a.out.tries.push(row);
    await a.step(`tilt Shift+${arrow} ${ms} ms (${deg.toFixed(0)} deg): ${row.reached ? 'reached' : 'stopped'} at ${facts.distMm.toFixed(1)} mm`, {row}, row.reached ? `x2-tilt-reached-${a.out.tries.length}` : null);
    if (row.reached && a.options.removeOnReach !== false && !a.out.removal) {
      a.out.removal = await cusaStroke(a, slot, T);
      await a.step('CUSA stroke at the reached point', {removal: a.out.removal}, 'x2-tilt-removed');
      if (a.options.stopOnReach !== false) break;
    }
    // back to the base pose for the next try: Bring again (F at the same pixel)
    await ensureView(a);
    await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
  }
  a.out.freedom = {tried: a.out.tries.length, reached: a.out.tries.filter(t => t.reached).length};
}

/** A CUSA stroke at the tip: Space held with a short feed (W); the removed cells and sub-samples are read from the engine's view before and after. */
async function cusaStroke(a, slot, T, {feedMs = 900, holdMs = 2500} = {}) {
  const before = await engineView(a);
  await a.selectHand(slot);
  await a.keyTo('Space', true); await delay(300);
  await a.keyTo('KeyW', true); await delay(feedMs); await a.keyTo('KeyW', false);
  await delay(holdMs); await a.keyTo('Space', false);
  await delay(1500);
  const after = await engineView(a);
  const had = new Set(before.removed ?? []);
  const added = (after.removed ?? []).filter(c => !had.has(c));
  return {target: T, tip: (await a.pose(slot)).position, removedCellsAdded: added, removedCellsAddedCount: added.length,
    subSamplesBefore: before.removedSubSamples, subSamplesAfter: after.removedSubSamples, effect: await a.effect(slot), card: await a.cardText(slot), stateId: after.stateId};
}

/** Stage retract (items 3b and 4): the CUSA is withdrawn, the left hand's brain retractor is brought to the obstructing cortex (option `retractAt`: a RAS point; its
 * pixel is where the view draws it), fed to contact and its hold taken (G); the left hand takes the suction (the retractor stays, loaded); the CUSA is brought to the
 * target and fed; a stroke removes tumour; the hold is let go (the left hand takes the retractor back and releases); the tissue's recovery is sampled; the removal is
 * read again after a tool exchange and after leaving for another site and returning; the target is tried again without the retractor. */
async function accessRetain(a) {
  const {press, wait} = a, T0 = a.options.target.ras, slot = 'right';
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  const drawnT = await pixelDrawing(a, T0, 'tumor');
  if (!drawnT) throw Error('target not drawn');
  const T = drawnT.point;
  a.out.target = {drawn: drawnT};
  const rec = async (label, extra = {}, still = null) => {
    const view = await engineView(a), deform = await deformationRows(a);
    const row = {label, view: {removedCount: view.removed?.length ?? null, removedSubSamples: view.removedSubSamples, holds: view.holds, placed: view.placed, stateId: view.stateId},
      deform, right: await handFacts(a, 'right', T), left: await handFacts(a, 'left', T), at: Date.now(), ...extra};
    a.out.records = a.out.records ?? []; a.out.records.push({...row, removed: view.removed});
    await a.step(label, {record: {...row, deform: {count: deform?.count, moved: deform?.moved}}}, still);
    return row;
  };
  await a.begin();
  // before: the CUSA brought and fed to the target (the stop of item 2)
  await bringAt(a, slot, {x: drawnT.pixel[0], y: drawnT.pixel[1]});
  await advanceTo(a, slot, T, {maxMs: 9000});
  await rec('before: the CUSA brought and fed toward the target', {query: await askQuery(a, slot, T)}, 'x2-retain-before');
  // the CUSA is withdrawn; the retractor taken in the left hand and brought to the cortex to retract
  await a.selectHand('right'); await press('Withdraw right hand'); await wait(async () => (await a.pose('right'))?.inserted === false, 'right withdrawn', 60000);
  await a.selectHand('left');
  if ((await a.pose('left'))?.instrument !== 'brain_retractor') {
    await press('Brain retractor');
    await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
    await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  }
  const R = await pixelDrawing(a, a.options.retractAt, null, 2.5);
  if (!R) throw Error('the cortex to retract is not drawn');
  a.out.retractAt = R;
  await bringAt(a, 'left', {x: R.pixel[0], y: R.pixel[1]});
  // tilt the blade toward the side it pushes (option `push`: [arrow, ms] with Shift), feed to contact, then press on (W) and hold (G)
  if (a.options.push) { await a.keyTo('ShiftLeft', true); await a.holdKey(a.options.push[0], a.options.push[1]); await a.keyTo('ShiftLeft', false); await delay(400); }
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try { while (Date.now() - began < 20000) { const p = await a.pose('left'); if (p?.contact) break; await delay(100); } } finally { await a.keyTo('KeyW', false); }
  if (a.options.pressMs) await a.holdKey('KeyW', a.options.pressMs);
  if (a.options.sweep) for (const [arrow, ms] of a.options.sweep) await a.holdKey(arrow, ms);   // the blade swept across: arrows move it, the cortex comes with it
  await a.holdKey('KeyG', 150);
  await wait(async () => { const p = await a.pose('left'); return !!(p?.held || p?.grip); }, 'the retractor holds', 20000).catch(() => {});
  await delay(2500);
  await rec('the retractor holds the cortex', {}, 'x2-retain-holding');
  // the left hand takes another tool: the retractor stays in the field, loaded
  await press(a.options.otherLeft ?? 'Frazier suction');
  await wait(async () => (await a.pose('left'))?.instrument !== 'brain_retractor', 'left hand changed tool', 90000).catch(() => {});
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await delay(2000);
  await ensureView(a);
  const T1 = (await pixelDrawing(a, T, 'tumor', 4)) ?? drawnT;   // the target may have moved under the retraction: where the view draws it now
  await rec('the left hand took another tool; the retractor stays', {targetNow: T1}, 'x2-retain-left-free');
  // the CUSA to the same point
  await a.selectHand('right');
  await bringAt(a, slot, {x: T1.pixel[0], y: T1.pixel[1]});
  const fed = await advanceTo(a, slot, T1.point, {maxMs: 12000});
  const reach = await rec('after retraction: the CUSA brought and fed to the target', {fed, query: await askQuery(a, slot, T1.point)}, 'x2-retain-reached');
  a.out.reached = reach.right.distMm <= (a.options.tolMm ?? 2);
  // removal there
  a.out.removal = await cusaStroke(a, slot, T1.point);
  await rec('after a CUSA stroke at the target', {removal: {count: a.out.removal.removedCellsAddedCount, subSamplesBefore: a.out.removal.subSamplesBefore, subSamplesAfter: a.out.removal.subSamplesAfter}}, 'x2-retain-removed');
  // release: the CUSA withdraws, the left hand takes the retractor back (the tray) and lets go (G)
  await a.selectHand('right'); await press('Withdraw right hand').catch(() => {}); await delay(2000);
  await a.selectHand('left');
  await press('Brain retractor');
  await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor' && !(await a.pose('left'))?.placed, 'the retractor taken back', 90000).catch(() => {});
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await rec('the left hand has the retractor back (still holding)');
  await a.holdKey('KeyG', 150); await delay(400);
  await a.selectHand('left'); await press('Withdraw left hand').catch(() => {});
  const released = Date.now();
  a.out.recovery = [];
  for (const t of [0, 1000, 2500, 5000, 9000, 15000]) {
    while (Date.now() - released < t) await delay(100);
    a.out.recovery.push({t, deform: await deformationRows(a)});
  }
  await rec('15 s after the hold was let go', {}, 'x2-retain-released');
  // persistence: a tool exchange, then leaving for another site and returning
  await a.selectHand('right');
  await press('Frazier suction'); await delay(4000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await press('CUSA'); await delay(4000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await rec('after a tool exchange (CUSA, suction, CUSA)');
  if (a.options.siteB) {
    const B = await pixelDrawing(a, a.options.siteB, null, 3);
    if (B) await bringAt(a, slot, {x: B.pixel[0], y: B.pixel[1]});
    await rec('at another site B', {B}, 'x2-retain-at-B');
  }
  await ensureView(a);
  const T2 = (await pixelDrawing(a, T1.point, null, 4)) ?? T1;
  await bringAt(a, slot, {x: T2.pixel[0], y: T2.pixel[1]});
  const fed2 = await advanceTo(a, slot, T1.point, {maxMs: 12000});
  const back = await rec('back at the target without the retractor: F then W', {fed: fed2, drawnNow: T2, query: await askQuery(a, slot, T1.point)}, 'x2-retain-back');
  // the cells the stroke emptied, read again in every later record of the engine's view
  const added = a.out.removal.removedCellsAdded;
  const keptIn = label => { const r = a.out.records.find(x => x.label === label) ?? a.out.records.at(-1); const s = new Set(r.removed ?? []); return added.filter(c => s.has(c)).length; };
  a.out.persistence = {strokeEmptied: added.length, keptAfterRelease: keptIn('15 s after the hold was let go'), keptAfterExchange: keptIn('after a tool exchange (CUSA, suction, CUSA)'),
    keptAtReturn: keptIn(a.out.records.at(-1).label), reachableWithoutRetractor: back.right.distMm <= (a.options.tolMm ?? 2), distWithoutRetractorMm: back.right.distMm};
}

/** Stage bimanual (item 5): at a reached point (option target), the CUSA (right) fed there, then the suction (left) brought by F to the same pixel: what stops it (card,
 * touching query: the other instrument's shaft named), then the suction tilted away (Shift + arrow) and fed beside it; the CUSA removes with the suction in the cavity;
 * the minimum gap between the shafts is read from the touching query (an instrument within the skin is listed with its gap). */
async function accessBimanual(a) {
  const T0 = a.options.target.ras;
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  const d = await pixelDrawing(a, T0, 'tumor');
  if (!d) throw Error('target not drawn');
  const T = d.point;
  await a.begin();
  await bringAt(a, 'right', {x: d.pixel[0], y: d.pixel[1]});
  await advanceTo(a, 'right', T, {maxMs: 9000});
  await a.step('the CUSA at the point', {right: await handFacts(a, 'right', T)}, 'x2-both-cusa');
  const brought = await bringAt(a, 'left', {x: d.pixel[0], y: d.pixel[1]});
  const fed = await advanceTo(a, 'left', T, {maxMs: 9000});
  await delay(2000);
  await a.step('the suction brought to the same point', {brought: brought.events.slice(-4), fed, left: await handFacts(a, 'left', T), right: await handFacts(a, 'right', T)}, 'x2-both-interfere');
  a.out.resolve = [];
  for (const [arrow, ms] of a.options.fan ?? [['ArrowLeft', 1200], ['ArrowRight', 1200], ['ArrowUp', 1200], ['ArrowDown', 1200]]) {
    await a.selectHand('left'); await a.holdKey('KeyS', 1200);
    const deg = await tiltHand(a, 'left', arrow, ms);
    const steer = await steerByHand(a, 'left', T, {maxAdvanceMs: 12000, tolMm: 4});
    await delay(2000);
    const left = await handFacts(a, 'left', T);
    a.out.resolve.push({keys: `Shift+${arrow} ${ms} ms`, deg, end: steer.end, left});
    await a.step(`suction tilted Shift+${arrow} (${deg.toFixed(0)} deg): ${left.distMm.toFixed(1)} mm from the point`, {left}, null);
    if (left.distMm <= 4) break;
    await bringAt(a, 'left', {x: d.pixel[0], y: d.pixel[1]});
  }
  a.out.removal = await cusaStroke(a, 'right', T);
  await a.step('the CUSA removes with the suction beside it', {removal: {count: a.out.removal.removedCellsAddedCount}, left: await handFacts(a, 'left', T), right: await handFacts(a, 'right', T)}, 'x2-both-working');
}

/** The placed instruments and their load from the engine's view (nativeWorldV1.placed: holdingForceN, reactionN), and the left pose's hold bits. */
async function holdState(a, label, extra = {}) {
  const v = await engineView(a), p = await a.pose('left'), d = await deformationDump(a.js);
  const mag = r => Array.isArray(r) ? Math.hypot(...r) : (typeof r === 'number' ? r : null);
  const row = {label, at: Date.now(), handReactionN: p?.reactionN ?? null, held: !!p?.held, grip: !!p?.grip, placed: !!p?.placed, contact: !!p?.contact, limited: !!p?.contactLimited, instrument: p?.instrument, tip: p?.position,
    placedTools: (v.placed ?? []).map(x => ({...x, reactionMagN: mag(x.reactionN)})), holds: v.holds, moved: d?.moved ?? null, maxDisplacementMm: d && d.rows.length ? Math.max(...Array.from({length: d.rows.length / 3}, (_, i) => Math.hypot(d.rows[3 * i], d.rows[3 * i + 1], d.rows[3 * i + 2]))) : 0,
    card: await a.cardText('left'), effect: await a.effect('left'), ...extra};
  (a.out.holdRows ??= []).push(row);
  await a.step('hold: ' + label, {hold: row});
  return row;
}

/** Stage holdprobe (the lead's request of December 21): ordinary-control sequences for a LOADED brain-retractor hold, read from the engine. options.runs is a list of
 * sequences; each is a list of steps: 'tray:NAME' (Tab to the left hand, the tray button), 'withdraw:SLOT' (the hand's Withdraw button), 'point:at' (F with the pointer
 * on where the view draws options.at), 'W:MS' / 'S:MS' / 'ArrowLeft:MS' ... (a key held), 'G' (the hold key), 'wait:S', 'state:LABEL' (the engine's view: placed
 * instruments with their reaction and holding force, the hold bits, the displacement rows, what the left tool touches, the card), 'reset' (the Reset button). */
async function accessHoldProbe(a) {
  const {press, wait} = a;
  await ensureView(a);
  const P = await pixelDrawing(a, a.options.at, null, 3);
  a.out.at = P;
  const settle = slot => wait(async () => !(await a.cardText(slot))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  a.out.runs = [];
  for (const [n, seq] of a.options.runs.entries()) {
    const run = {n, seq, rows: []}; a.out.runs.push(run);
    let touchAt = null;
    for (const stepSpec of seq) {
      const [op, arg] = stepSpec.split(':');
      if (op === 'tray') { await a.selectHand('left'); await press(arg); await settle('left'); await delay(1500); }
      else if (op === 'withdraw') { await a.selectHand(arg); await press('Withdraw ' + arg + ' hand').catch(() => {}); await delay(2500); }
      else if (op === 'point') { await ensureView(a); const b = await bringAt(a, 'left', {x: P.pixel[0], y: P.pixel[1]}); run.rows.push({step: stepSpec, bring: b.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok')}); }
      else if (op === 'G') { await a.selectHand('left'); await a.holdKey('KeyG', 120); await delay(2500); }
      else if (op === 'wait') { await delay(Number(arg) * 1000); }
      else if (op === 'reset') { await press('Reset'); await delay(800); await press('Confirm reset').catch(() => {}); await delay(1500);
        await wait(async () => (await a.ui())?.run === 'running' && !!(await a.pose('left')), 'running after Reset', 240000); await delay(3000); }
      else if (op === 'state') {
        const p = await a.pose('left'), touch = p?.inserted ? await touching(a, 'left', p.position) : null;
        if (op === 'state' && arg === 'touch') touchAt = p?.position ?? null;
        const row = await holdState(a, `run ${n}: ${arg}`, {touches: touch?.contacts ?? touch, travelFromTouchMm: touchAt && p ? a.dist(p.position, touchAt) : null});
        run.rows.push({step: stepSpec, held: row.held, placed: row.placed, contact: row.contact, limited: row.limited, placedTools: row.placedTools, maxDisplacementMm: row.maxDisplacementMm, moved: row.moved, card: row.card, touches: row.touches, travelFromTouchMm: row.travelFromTouchMm});
        if (arg && arg.startsWith('still')) await a.still('x2-holdprobe-' + n + '-' + arg);
      }
      else { await a.selectHand('left'); await a.holdKey(op === 'W' ? 'KeyW' : op === 'S' ? 'KeyS' : op, Number(arg)); await delay(600); }
    }
  }
}

/** Stage demo (X2, the walk-through checked end to end): one drawn tumour place (options.target), ordinary controls only, every verdict read from the engine.
 * 1 the CUSA brought by F and fed by W: where it stops and on what; 2 the CUSA withdrawn, the left hand's brain retractor pointed onto the cortex beside it (options.at) and
 * pushed with W (held by the hand: its reaction from the POSE slot); 3 the CUSA brought again and fed: reached or not; 4 a CUSA stroke (Space with a short W feed):
 * the cells the engine emptied; 5 the left hand withdraws the retractor: the drawn surface at the target over 10 s, the emptied cells again; 6 a tool exchange of the right
 * hand and a visit to another place (options.siteB) and back: the emptied cells again and the reach without the retractor. */
async function accessDemo(a) {
  const {press, wait} = a, tol = a.options.tolMm ?? 2, t0 = Date.now();
  await ensureView(a);
  const settle = slot => wait(async () => !(await a.cardText(slot))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  const drawn = await pixelDrawing(a, a.options.target, 'tumor');
  if (!drawn) throw Error('the target is not drawn as tumour in the working view');
  const T = drawn.point, px = {x: drawn.pixel[0], y: drawn.pixel[1]};
  const facts = async (slot, label, extra = {}, still = null) => {
    const f = await handFacts(a, slot, T);
    const row = {label, slot, distMm: f.distMm, reachedTumour: f.distMm <= tol && touchesTumour(f), ...f, ...extra};
    (a.out.demo ??= []).push(row);
    await a.step('demo: ' + label, {demo: row}, still);
    return row;
  };
  a.out.target = {drawn, query: await askQuery(a, 'right', T)};
  // 1 the CUSA toward the drawn tumour
  await a.begin();
  const b1 = await bringAt(a, 'right', px);
  const f1 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 8000});
  const before = await facts('right', '1 the CUSA brought (F) and fed (W) toward the drawn tumour', {bring: b1.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f1}, 'x2-demo-1-cusa-stopped');
  // 2 the retractor
  await a.begin();
  await a.selectHand('right'); await press('Withdraw right hand').catch(() => {}); await delay(2500);
  await a.selectHand('left'); await press('Brain retractor'); await settle('left'); await delay(1200);
  await ensureView(a);
  const R = await pixelDrawing(a, a.options.at, null, 3);
  if (!R) throw Error('the cortex to retract is not drawn');
  const surfaceBefore = await a.surfaceAt(px.x, px.y);
  const b2 = await bringAt(a, 'left', {x: R.pixel[0], y: R.pixel[1]});
  const touchTip = (await a.pose('left')).position;
  await a.holdKey('KeyW', a.options.pushMs ?? 1000); await delay(1500);
  const surfaceRetracted = await a.surfaceAt(px.x, px.y);
  const retract = await facts('left', '2 the retractor pointed onto the cortex (F) and pushed (W) by the left hand', {at: R, bring: b2.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'),
    bladeTravelMm: a.dist((await a.pose('left')).position, touchTip), drawnSurfaceAtTargetMovedMm: surfaceBefore && surfaceRetracted ? a.dist(surfaceBefore, surfaceRetracted) : null,
    targetDrawnNow: await drawnAt(a, px)}, 'x2-demo-2-retracted');
  // 3 the CUSA again
  await a.begin();
  const T3 = (await pixelDrawing(a, T, 'tumor', 4)) ?? drawn;
  const b3 = await bringAt(a, 'right', {x: T3.pixel[0], y: T3.pixel[1]});
  const f3 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 9000});
  const after = await facts('right', '3 with the retraction held: the CUSA brought (F) and fed (W) again', {bring: b3.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f3, drawnNow: T3,
    query: await askQuery(a, 'right', T)}, 'x2-demo-3-cusa-again');
  // 4 removal
  await a.begin();
  const removal = await cusaStroke(a, 'right', T, {feedMs: a.options.feedMs ?? 900, holdMs: a.options.strokeMs ?? 2500});
  const nearMm = removal.tip ? a.dist(removal.tip, T) : null;
  await facts('right', '4 a CUSA stroke (Space held, W 0.9 s)', {removed: {count: removal.removedCellsAddedCount, cells: removal.removedCellsAdded, subSamplesBefore: removal.subSamplesBefore, subSamplesAfter: removal.subSamplesAfter, tipToTargetMm: nearMm}}, 'x2-demo-4-removed');
  // 5 release
  await a.begin();
  await a.selectHand('left'); await press('Withdraw left hand').catch(() => {});
  const released = Date.now(), recovery = [];
  for (const t of [500, 2500, 5000, 10000]) { while (Date.now() - released < t) await delay(100); recovery.push({t, surface: await a.surfaceAt(px.x, px.y)}); }
  const kept = async () => { const v = await engineView(a); const s = new Set(v.removed ?? []); return removal.removedCellsAdded.filter(c => s.has(c)).length; };
  await facts('right', '5 10 s after the left hand withdrew the retractor', {recovery: recovery.map(r => ({t: r.t, movedFromRetractedMm: r.surface && surfaceRetracted ? a.dist(r.surface, surfaceRetracted) : null, fromBeforeMm: r.surface && surfaceBefore ? a.dist(r.surface, surfaceBefore) : null})),
    keptAfterRelease: await kept()}, 'x2-demo-5-released');
  // 6 tool exchange, another place and back
  await a.begin();
  await a.selectHand('right'); await press('Frazier suction'); await settle('right'); await delay(1500);
  await press('CUSA'); await settle('right'); await delay(1500);
  const keptAfterExchange = await kept();
  await ensureView(a);
  if (a.options.siteB) { const B = await pixelDrawing(a, a.options.siteB, null, 3); if (B) await bringAt(a, 'right', {x: B.pixel[0], y: B.pixel[1]}); }
  await ensureView(a);
  const T6 = (await pixelDrawing(a, T, null, 4)) ?? drawn;
  const b6 = await bringAt(a, 'right', {x: T6.pixel[0], y: T6.pixel[1]});
  const f6 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 9000});
  const back = await facts('right', '6 after a tool exchange and a visit to B, back without the retractor: F and W', {bring: b6.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f6,
    keptAfterExchange, keptAtReturn: await kept(), drawnNow: T6, query: await askQuery(a, 'right', T)}, 'x2-demo-6-back');
  a.out.verdicts = {drawn: drawn.material === 'tumor', inaccessibleBefore: !before.reachedTumour, stopBeforeMm: before.distMm, retractorLoadedN: retract.reactionN, reachedAfter: after.reachedTumour, tipAfterMm: after.distMm,
    removedAtTarget: removal.removedCellsAddedCount, keptAfterRelease: (a.out.demo.find(r => r.label.startsWith('5')) ?? {}).keptAfterRelease, keptAfterExchange, keptAtReturn: back.keptAtReturn, reachedWithoutRetractor: back.reachedTumour};
  a.out.durationS = (Date.now() - t0) / 1000;
}

async function sandboxSession(ctx) {
  // R2: the contact steps of the mixed programme (held steers, loaded cutting), only with the harness's --contact-steps.
  const contactSteps = !!ctx.mixed && process.argv.includes('--contact-steps');
  const {js, q, press, until, wait, send, ipcRows, log, appMetrics, durationS, seed, size, steps: stepFilter = null, shot = null, persist = () => {}, launch = null} = ctx;
  // With --contact-steps the session also keeps its pictures: the first wet field, loaded cut and bleeding, and the end.
  // Each records the view mode and the liquid the world holds (bodies, wounds); a still taken in a cut inspection is repeated in the working view.
  const contactStill = async name => {
    if (!contactSteps || !shot || (out.contactStills ??= {})[name]) return;
    const state = () => js(`(()=>{const f=globalThis.__resectionlabEpisode?.fieldsView??{},b=f.fluidBodiesV2,w=f.vesselBleedingV1;
      return {inspecting:document.querySelector('button[aria-label="Inspect cut"]')?.getAttribute('aria-pressed')==='true',
        liquid:b?.bodies?.map(x=>({cells:x.cells.length,cellRange:x.cells.length?[Math.min(...x.cells),Math.max(...x.cells)]:null,mm3:x.volumeMm3,level:x.levelMm,blood:x.bloodShare,settled:x.settled}))??null,
        camera:JSON.parse(document.querySelector('[data-optical-camera]')?.dataset.opticalCamera??'null'),tips:JSON.parse(document.querySelector('[data-tool-tips]')?.dataset.toolTips??'null'),
        wounds:w?Object.values(w.wounds).map(x=>({rate:x.rateMm3PerSecond,sealed:x.sealFraction>=1,at:x.positionRas})):
          f.woundsV1?Array.from(f.woundsV1.keys,(id,i)=>{const r=f.woundsV1.rows,o=12*i;return {id,at:[r[o],r[o+1],r[o+2]],rate:r[o+3],sealed:r[o+8]>=1};}):null};})()`).catch(() => null);
    const row = out.contactStills[name] = {at: await now(), state: await state(), ...await shot('session-' + name).catch(error => ({error: String(error.message ?? error)}))};
    if (row.state?.inspecting) {
      await js(`document.querySelector('button[aria-label="Inspect cut"]')?.click()`).catch(() => null);
      await delay_(1200);
      row.working = {state: await state(), ...await shot('session-' + name + '-working').catch(error => ({error: String(error.message ?? error)}))};
    }
  };
  const metricsLib = require('./live-render-metrics.cjs'), scenarioLib = require('./live-scenario.cjs');
  const {execFileSync} = require('node:child_process');
  const wanted = id => !stepFilter || id === 'a' || stepFilter.includes(id);
  const out = {schema: 'resectionlab.sandbox-session.v1', requestedS: durationS, seed, size, record: !!ctx.record,
    ...(ctx.mixed ? {mixed: true} : {}), steps: {}, phases: [], excluded: [], cycles: [],
    exchanges: [], hands: [], persistenceViews: [], resets: [], holds: [], sites: [], timings: {launchToRunningS: launch?.toRunningS ?? null}, log: [], error: null, completed: false};
  const note = (...a) => { const line = a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' '); out.log.push(line.length > 400 ? line.slice(0, 400) : line); log('session', ...a); };
  const delay_ = ms => new Promise(resolve => setTimeout(resolve, ms));
  const down = new Set();
  const key = async (code, isDown) => {
    await send('dispatchKeyEvent', {type: isDown ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0], windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1]});
    if (isDown) down.add(code); else down.delete(code);
  };
  // A Frazier grip is a held key: it stays down across hand changes until the programme lets it go.
  const grip = {on: false};
  const releaseAll = async (except = []) => { for (const code of [...down]) if (!except.includes(code) && !(grip.on && code === 'KeyG')) await key(code, false).catch(() => {}); };
  const holdKey = async (code, ms) => { await key(code, true); await delay_(ms); await key(code, false); };
  const mouse = (type, x, y, buttons = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons, clickCount: type === 'mouseMoved' ? 0 : 1});
  const now = () => js('performance.now()');
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)}})()`);
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,baseline:s.dataset.sandboxBaseline,
    clock:s.dataset.simSeconds===undefined?null:Number(s.dataset.simSeconds),text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;
    return {id:r.id,paused:r.paused,poses:r.log.poses.length,sent:r.log.sent.filter(s=>s.command==='setGoal').length,newest:n?{revision:n.quantum,simulatedS:n.simulatedS,right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot] ?? null;
  // The engine may be behind. A pose is current once it has consumed the newest input this run sent.
  const lastSeq = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;let m=0;for(const x of r.log.sent)if(x.command==='setGoal'&&x.seq!==null&&x.seq>m)m=x.seq;return m})()`);
  const consumedSeq = () => js('globalThis.__resectionlabEpisode?.poses.newest?.inputSeq??null');
  const settled = async (maxMs = 8000) => {
    const seq = await lastSeq(), began = Date.now();
    for (;;) {
      const n = await consumedSeq();
      if (n !== null && seq !== null && n >= seq) return true;
      if (Date.now() - began > maxMs) return false;
      await delay_(60);
    }
  };
  // A goal's end (a hold, a grasp) is told on the ordered event lane; the POSE lane can be behind it. The state a goal made is read from the first pose
  // at or after the revision it ended at, never from whatever pose the page has when the event arrives.
  const poseAtLeast = async (revision, maxMs = 8000) => {
    const began = Date.now();
    for (;;) {
      const e = await episode();
      if (Number.isFinite(revision) && (e?.newest?.revision ?? 0) >= revision) return true;
      if (!Number.isFinite(revision) || Date.now() - began > maxMs) return false;
      await delay_(50);
    }
  };
  const freshPose = async (slot, maxMs = 8000) => { const ok = await settled(maxMs); await delay_(150); const p = await pose(slot); return p && {...p, settled: ok}; };
  const removal = () => js('window.__episodeHarness.lastDrawnFrame?.removal??null');
  const handsNow = async label => {
    const e = await episode(), row = {label, at: await now()};
    for (const slot of ['left', 'right']) { const p = e?.newest?.[slot]; row[slot] = p && {instrument: p.instrument, inserted: p.inserted, active: p.active, held: p.held, grip: p.grip, contact: p.contact, position: p.position?.map(v => Math.round(v * 10) / 10),
      depthMm: siteState.A0 && p.position ? Math.round(depthOf(p.position, siteState.A0) * 10) / 10 : null}; }
    out.hands.push(row);
    return row;
  };
  const exists = label => js(`!!(${ctx.byName(label)})`);
  const enabled = label => js(`!!(${ctx.byName(label)})&&!(${ctx.byName(label)}).matches(':disabled')`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const card = (slot, what) => js(`(()=>{const e=document.querySelector('[aria-label="${slot} hand ${what}"]');return e?e.textContent.trim():null})()`);
  const padFocused = () => js(`document.activeElement===document.querySelector('[aria-label="Manipulation pad"]')`);
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,revision:g.revision}))`);
  const until_ = () => start.wall + durationS * 1000;
  const start = {wall: 0, t: 0};
  const guard = () => { if (Date.now() >= until_()) throw new SessionOver('The requested duration ended.'); };
  const sleep = async ms => { const end = Date.now() + ms; while (Date.now() < end) { guard(); await delay_(Math.min(100, end - Date.now())); } };

  const phase = async (name, stepId, fn, {excluded = false} = {}) => {
    const a = await now();
    try { return await fn(); }
    finally { const b = await now(); out.phases.push({phase: name, step: stepId, start: a, end: b}); if (excluded) out.excluded.push([a, b]); }
  };
  // A step is recorded when it ends; the steps that cut are judged again at the end of the session on the engine's own effect rows
  // (the removal the drawn frame shows can be seconds behind an engine that is behind).
  const stepRuns = [], REMOVAL_STEPS = new Set(['b', 'd', 'f', 'g']);
  const record = (id, ok, reason) => {
    const mine = out.phases.filter(p => p.step === id).at(-1);
    stepRuns.push({id, ok: !!ok, reason: reason ?? null, cycle: out.cycles.at(-1)?.index ?? null, start: mine?.start ?? null, end: mine?.end ?? null});
    note('step', id, ok ? 'ok' : 'FAILED', reason ?? '');
  };
  const finalizeSteps = episodesList => {
    const effects = episodesList.flatMap(e => (e.meter?.commandEvidence ?? []).filter(c => c.slot === 'right').map(c => ({inputAt: c.inputAt,
      removed: (c.effects ?? []).reduce((a, x) => a + (x.removedSubSamples ?? 0) + (x.removedCells ?? 0), 0)})));
    const steps = {};
    for (const run of stepRuns) {
      const removed = REMOVAL_STEPS.has(run.id) && run.start !== null ? effects.filter(x => x.inputAt >= run.start && x.inputAt <= run.end).reduce((a, x) => a + x.removed, 0) : null;
      run.removed = removed;
      const ok = run.ok && (removed === null || removed > 0);
      const reason = run.ok && removed === 0 ? 'the engine reported no removal for its strokes' : run.reason;
      const row = steps[run.id] ??= {attempted: true, count: 0, okCount: 0, failCount: 0, ok: null, reasons: [], removed: 0};
      row.count++; row.removed += removed ?? 0;
      if (ok) row.okCount++; else { row.failCount++; if (reason && !row.reasons.includes(reason)) row.reasons.push(reason); }
      row.ok = row.okCount > 0 ? true : false;
    }
    out.stepRuns = stepRuns;
    return steps;
  };

  // ---- primitives (trusted input only) ----
  const takeHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await releaseAll();
    await key('Tab', true); await key('Tab', false);
    try { await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 4000); }
    catch { await ctx.hand(slot); }
  };
  const dragField = async (dx, dy, steps = 3, stepMs = 275) => {
    const p = await field();
    await mouse('mouseMoved', p.x, p.y); await mouse('mousePressed', p.x, p.y, 1);
    for (let i = 1; i <= steps; i++) { await mouse('mouseMoved', Math.round(p.x + dx * i / steps), Math.round(p.y + dy * i / steps), 1); await delay_(stepMs); }
    await mouse('mouseReleased', Math.round(p.x + dx), Math.round(p.y + dy), 0);
    await delay_(300);
  };
  const wheel = async deltaY => { const p = await field(); await mouse('mouseMoved', p.x, p.y); await send('dispatchMouseEvent', {type: 'mouseWheel', x: p.x, y: p.y, deltaX: 0, deltaY}); await delay_(300); };
  const waitIdleChange = (slot, limit = 90000) => wait(async () => !(await js(`!!document.querySelector('[aria-label="${slot[0].toUpperCase() + slot.slice(1)} hand progress"]')`)), slot + ' tool change finished', limit);
  /** Withdraw a hand through its own button when it holds nothing: a tool left in the field can block the other hand's way out. */
  const clearHand = async (slot, remaining = ms => ms) => {
    const p = await pose(slot);
    if (!p?.inserted || p.held || p.grip) return {skipped: true, inserted: !!p?.inserted, holding: !!(p?.held || p?.grip)};
    const label = 'Withdraw ' + slot + ' hand', t0 = await now();
    try {
      await wait(() => enabled(label), label + ' enabled', remaining(10000));
      await press(label);
      await wait(async () => !(await pose(slot))?.inserted, slot + ' hand withdrawn', remaining(12000));
      return {ok: true, ms: (await now()) - t0};
    } catch (error) { return {ok: false, reason: String(error.message ?? error).split('\n')[0], ms: (await now()) - t0}; }
  };
  const trayExchange = async (slot, instrument, remaining = ms => ms) => {
    const name = SESSION_TOOLS[instrument] ?? instrument;
    await takeHand(slot);
    if ((await pose(slot))?.instrument === instrument) return {instrument, skipped: true};
    if (slot === 'right') { const cleared = await clearHand('left', remaining); if (!cleared.skipped) out.exchanges.push({slot: 'left', cleared, at: await now()}); await takeHand(slot); }
    const goals = [];
    const t0 = await now();
    await wait(() => enabled(name), name + ' enabled in the tray', remaining(20000));
    const row = await phase('exchange', null, async () => {
      await press(name);
      await wait(async () => {
        if ((await pose(slot))?.instrument === instrument) return true;
        const stopped = await card(slot[0].toUpperCase() + slot.slice(1), 'tool change stopped');
        if (stopped) throw Error(name + ' was not taken: ' + stopped);
        return false;
      }, name + ' exchanged into the ' + slot + ' hand', remaining(90000));
      await waitIdleChange(slot, remaining(90000));
      await delay_(250);
      return {instrument, slot, ms: (await now()) - t0, stopped: await card(slot[0].toUpperCase() + slot.slice(1), 'tool change stopped')};
    });
    out.exchanges.push({...row, at: t0});
    await handsNow('after exchange ' + instrument);
    return row;
  };
  const siteState = {A0: null, cal: null, A0episode: null};
  const depthOf = (pos, ref) => dot3(sub3(pos, ref.position), shaft(ref.quaternion));
  const retreat = async (ref, tolMm = .4, budgetMs = 40000) => {
    const began = Date.now();
    for (let i = 0; i < 16; i++) {
      guard();
      const p = await freshPose('right', 6000);
      if (!p?.inserted || depthOf(p.position, ref) <= tolMm) return {depthMm: p ? depthOf(p.position, ref) : null, chunks: i, settled: p?.settled};
      if (Date.now() - began > budgetMs) return {depthMm: depthOf(p.position, ref), chunks: i, settled: p.settled, overBudget: true};
      await holdKey('KeyS', Math.min(1200, Math.max(300, Math.round(depthOf(p.position, ref) / 5 * 1000))));
    }
    return {depthMm: depthOf((await pose('right')).position, ref), chunks: 16};
  };
  const calibrate = async (slot = 'right') => {
    const cal = {};
    const axis = shaft((await freshPose(slot, 8000)).quaternion);
    for (const [name, plus, minus] of [['right', 'ArrowRight', 'ArrowLeft'], ['up', 'ArrowUp', 'ArrowDown']]) {
      const before = (await freshPose(slot, 8000)).position;
      await holdKey(plus, 300);
      const mid = (await freshPose(slot, 8000)).position;
      await holdKey(minus, 300);
      cal[name] = lateralOf(sub3(mid, before), axis).map(v => v / .3);
    }
    cal.speedMmPerS = [norm3(cal.right), norm3(cal.up)];
    return cal;
  };
  /** The velocity (mm/s) of W: where the key really takes the tip, not where the shaft quaternion says. */
  const calibrateAxial = async slot => {
    const before = (await freshPose(slot, 8000)).position;
    await holdKey('KeyW', 300);
    const mid = (await freshPose(slot, 8000)).position;
    await holdKey('KeyS', 300);
    return sub3(mid, before).map(v => v / .3);
  };
  /** Servo the right tip's lateral position to `target` with arrow presses, from the poses the engine accepted. */
  const moveLateralTo = async (targetOf, tolMm = 1, budgetMs = 60000) => {
    const began = Date.now();
    const ref = siteState.A0, axis = shaft(ref.quaternion);
    const cal = siteState.cal = await calibrate('right');
    if (cal.speedMmPerS.some(v => !(v > .3))) return {ok: false, reason: 'arrow keys did not move the tip', cal};
    const target = targetOf(cal);
    if (!target) return {ok: false, reason: 'arrow directions could not be calibrated', cal};
    let error = null;
    for (let i = 0; i < 12; i++) {
      guard();
      const fresh = await freshPose('right', 8000), p = fresh.position, delta = lateralOf(sub3(target, p), axis);
      error = norm3(delta);
      if (error <= tolMm) return {ok: true, errorMm: error, iterations: i, cal, settled: fresh.settled};
      if (Date.now() - began > budgetMs) return {ok: false, errorMm: error, iterations: i, cal, reason: 'over its time budget', settled: fresh.settled};
      const t = arrowSolve(cal.right, cal.up, delta);
      if (!t) return {ok: false, reason: 'arrow directions are parallel', cal};
      for (const [code, seconds] of [[t.right >= 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(t.right)], [t.up >= 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(t.up)]]) {
        let left = Math.min(seconds, 4) * 1000;
        while (left > 30) { guard(); const chunk = Math.min(left, 700); await holdKey(code, chunk); left -= chunk; await delay_(120); }
      }
    }
    const p = (await freshPose('right', 8000)).position;
    return {ok: norm3(lateralOf(sub3(target, p), axis)) <= tolMm * 1.5, errorMm: norm3(lateralOf(sub3(target, p), axis)), iterations: 12, cal};
  };
  // ---- F: bring to the working point (the app's own sequence of place and move goals) ----
  const cap = slot => slot[0].toUpperCase() + slot.slice(1);
  const depthStateOf = slot => js(`document.querySelector('[aria-label="${cap(slot)} hand depth"]')?.dataset.depthState??null`);
  /** Press F for a hand (trusted key). With no pixel the pointer is parked outside the field, so the working point is the hand's last tip, the
   * other hand's tip or the prepared site; with a pixel it is the surface under it. Resolves when the card has no progress line left. */
  const bringAt = async (slot, px = null, budgetMs = 60000) => {
    await takeHand(slot);
    await releaseAll();
    const at = px ?? {x: 5, y: size[1] - 5}, t0 = await now();
    const logFrom = await js('window.__episodeHarness?.bring?.length??0').catch(() => 0);
    await mouse('mouseMoved', Math.round(at.x), Math.round(at.y)); await delay_(150);
    await holdKey('KeyF', 60);
    await delay_(600);
    await wait(async () => !(await card(cap(slot), 'progress')), slot + ' brought to the working point', budgetMs);
    const stopped = await card(cap(slot), 'tool change stopped');
    const p = await freshPose(slot, 6000);
    const row = {slot, pointer: px ? [Math.round(px.x), Math.round(px.y)] : null, ok: !stopped && !!p?.inserted, stopped, ms: (await now()) - t0, effect: await effectText(slot),
      plan: await js(`(window.__episodeHarness?.bring??[]).slice(${logFrom}).map(e=>({...e,at:Math.round(e.at)}))`).catch(() => null)};
    out.brings = (out.brings ?? []).concat([row]);
    return {...row, pose: p};
  };
  // Keep exact card text and planner source: even a pointed Bring can be drawn back out on first contact.
  const bringOutcome = (step, result, target = null, action = 'Bring') => {
    const plan = result.plan?.find(event => event.from);
    const card = result.stopped ?? result.effect ?? null;
    const short = /(\d+(?:\.\d+)?) mm short/.exec(card ?? '');
    const shortMm = short ? Number(short[1]) : null;
    const status = result.pose?.inserted && shortMm !== null ? 'short and held'
      : result.stopped ? 'refused' : result.ok ? 'reached' : 'unfinished';
    const row = {step, cycle: out.cycles.at(-1)?.index, action, tool: result.pose?.instrument ?? result.instrument,
      pointer: result.pointer ?? null, source: plan?.from ?? null, target: plan?.target ?? target,
      status, card, shortMm, inserted: result.pose?.inserted ?? null, position: result.pose?.position ?? null};
    (out.bringOutcomes ??= []).push(row);
    return row;
  };
  const cutBring = async (step, px, target, prior = null) => {
    const result = await bringAt('right', px);
    if (result.ok && prior?.status === 'refused') {
      const pointed = result.plan?.some(event => event.from === 'pointer');
      prior.recovery = {status: pointed ? 'recovered by pointing' : 'recovered by unpointed F'};
    }
    return {...result, outcome: ctx.mixed ? bringOutcome(step, result, target) : null};
  };
  /** After a tool change the app brings the new tool to the working point itself; a hand still outside the field is brought by F. */
  const enterField = async (slot, budgetMs = 60000, step = null) => {
    const began = Date.now(), ref = siteState.A0;
    let p = await freshPose(slot, 6000);
    if (!p) return {ok: false, reason: 'no pose'};
    let via = 'tool change';
    if (!p.inserted) {
      const r = await bringAt(slot, null, budgetMs);
      p = r.pose ?? p;
      via = 'F';
      if (!r.ok) {
        const outcome = ctx.mixed && step ? bringOutcome(step, r, null, 'unpointed F') : null;
        return {ok: false, via, stopped: r.stopped, ms: Date.now() - began, outcome};
      }
      if (ctx.mixed && step) bringOutcome(step, r, null, 'unpointed F');
    }
    return {ok: !!p.inserted, via, depthMm: slot === 'right' && ref && p.position ? depthOf(p.position, ref) : null, ms: Date.now() - began};
  };
  /** Advance with W held until the hand's depth cue says touching (or inside), as a surgeon would before taking a hold: the key stays down and the cue is
   * read every 120 ms, so the tip is not left waiting on chunks of 450 ms plus pauses. */
  const advanceToTouching = async (slot, maxMs = 30000, keepAdvancing = false) => {
    const began = Date.now(), seen = [];
    await key('KeyW', true);
    try {
      for (;;) {
        guard();
        const state = await depthStateOf(slot), text = await card(cap(slot), 'depth');
        if (!seen.length || seen.at(-1).text !== text) seen.push({t: Date.now() - began, text, state});
        if (state === 'touching' || state === 'inside') return {ok: true, state, trace: seen, ms: Date.now() - began};
        // The engine's own per-hand contact flag in the POSE stream says touching too. On the native world the card's cue can stay at "above the surface" while the
        // blade goes on into the tissue (the December 14 holds were taken 30 to 40 mm below the surface): the flag is what the world reports, so it ends the advance.
        const flagged = await pose(slot);
        if (Date.now() - began > 300 && flagged?.inserted && flagged.contact) return {ok: true, state: 'contact', trace: seen, ms: Date.now() - began};
        // The engine's own stop at a contact limit is touching too (the cue reads the displayed surface and can still say "above" for a wide blade).
        if (Date.now() - began > 1500 && /Contact limit reached|Stopped at contact/.test(await effectText(slot) ?? '')) return {ok: true, state: 'contact-limit', trace: seen, ms: Date.now() - began};
        if (Date.now() - began > maxMs) return {ok: false, state, trace: seen, ms: Date.now() - began};
        await delay_(120);
      }
    } finally { if (!keepAdvancing) await key('KeyW', false); }
  };
  /** The pane pixel of a RAS point in the operative camera, and the camera's image axes (for placing the pointer). */
  /** The tissue a cutter standing at `ref` works: the engine's stand-off (4 mm) ahead of the tip along its shaft. */
  const workSurface = ref => { const a = shaft(ref.quaternion); return ref.position.map((v, i) => v + 4 * a[i]); };
  const camera = () => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
    const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
    const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
    return {position:pr.position,forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
  const pixelOf = (cam, point) => {
    const rel = sub3(point, cam.position), depth = dot3(rel, cam.forward);
    const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
    const x = (cam.rect[0] + cam.rect[2]) / 2 + dot3(rel, cam.right) * scale, y = (cam.rect[1] + cam.rect[3]) / 2 - dot3(rel, cam.up) * scale;
    return {x: Math.min(cam.rect[2] - 30, Math.max(cam.rect[0] + 30, x)), y: Math.min(cam.rect[3] - 30, Math.max(cam.rect[1] + 30, y))};
  };
  /** The displayed operative surface under a pixel (RAS mm), as the app's own probe answers it (the F key takes this point as the working point), or null. */
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  /** The pixel to point at so that the surface under it lies at `target` across the corridor (the tool comes down the shaft axis of `ref`, so only the
   * position across that axis is aimed at): the pixel of the target to begin with, then Newton steps on two probes of the app's own surface pick, as a
   * hand would steer a cursor until what is under it is the place it means. A pixel is never invented: with no surface to read it returns the first guess. */
  const aimAtInner = async (target, ref, {tolMm = 0.7, steps = 3} = {}) => {
    const axis = shaft(ref.quaternion), origin = workSurface(ref);
    const e1 = norm3(lateralOf([1, 0, 0], axis)) > 1e-3 ? lateralOf([1, 0, 0], axis) : lateralOf([0, 1, 0], axis);
    const u = e1.map(v => v / norm3(e1)), w = [axis[1] * u[2] - axis[2] * u[1], axis[2] * u[0] - axis[0] * u[2], axis[0] * u[1] - axis[1] * u[0]];
    const across = p => [dot3(sub3(p, origin), u), dot3(sub3(p, origin), w)];
    const want = across(target), cam = await camera();
    let px = pixelOf(cam, target);
    const first = {...px}, trace = [];
    const pickAcross = async at => { const p = await surfaceAt(Math.round(at.x), Math.round(at.y)); return p ? across(p) : null; };
    let q = await pickAcross(px);
    if (!q) return {px: first, aimed: false, trace};
    let best = {px, err: Math.hypot(q[0] - want[0], q[1] - want[1])};
    trace.push({px: [Math.round(px.x), Math.round(px.y)], err: best.err});
    const d = 24, qx = await pickAcross({x: px.x + d, y: px.y}), qy = await pickAcross({x: px.x, y: px.y + d});
    if (!qx || !qy) return {px: first, aimed: false, trace};
    const J = [[(qx[0] - q[0]) / d, (qy[0] - q[0]) / d], [(qx[1] - q[1]) / d, (qy[1] - q[1]) / d]], det = J[0][0] * J[1][1] - J[0][1] * J[1][0];
    if (!(Math.abs(det) > 1e-6)) return {px: first, aimed: false, trace};
    for (let i = 0; i < steps && best.err > tolMm; i++) {
      const r = [want[0] - q[0], want[1] - q[1]];
      px = {x: px.x + (J[1][1] * r[0] - J[0][1] * r[1]) / det, y: px.y + (-J[1][0] * r[0] + J[0][0] * r[1]) / det};
      px = {x: Math.min(cam.rect[2] - 30, Math.max(cam.rect[0] + 30, px.x)), y: Math.min(cam.rect[3] - 30, Math.max(cam.rect[1] + 30, px.y))};
      q = await pickAcross(px);
      if (!q) break;
      const err = Math.hypot(q[0] - want[0], q[1] - want[1]);
      trace.push({px: [Math.round(px.x), Math.round(px.y)], err});
      if (err < best.err) best = {px: {...px}, err};
    }
    return {px: best.px, aimed: true, errMm: best.err, trace};
  };
  const aimAt = async (target, ref, options) => {
    try { return await aimAtInner(target, ref, options); }
    catch (error) { if (error instanceof SessionOver) throw error; return {px: pixelOf(await camera(), target), aimed: false, error: String(error.message ?? error).split('\n')[0]}; }
  };
  const effectText = slot => card(slot[0].toUpperCase() + slot.slice(1), 'last effect');
  // Space asks the native world before moving. Give the actual stroke its entire
  // requested duration and preserve a refused query as the step's failure.
  let native = false;
  const startCut = async () => {
    const at = await now();
    await key('Space', true);
    if (!native) return 0;
    const read = () => js(`window.__episodeHarness.strokes.find(e=>e.slot==='right'&&e.at>=${at})??null`);
    await wait(async () => !!await read(), 'native stroke answer', 10000);
    const query = await read();
    (out.strokes ??= []).push(query);
    if (query.answer?.status !== 'stroke') throw new Error(query.answer?.reason ?? 'the engine could not check the stroke');
    // At 5 mm/s the first fragmentable sample can be deeper than a timed nudge.
    // Keep every requested interval and extend it when necessary to reach that face.
    return Math.ceil(1000 * Math.min(query.answer.travelMm, query.answer.firstMm + .25) / 5);
  };
  /** One CUSA stroke: a nudge by drag, an advance with Space held from 0.6 s (the proven cut of the Sandbox check), a lateral sweep, a dwell, a back-out
   * of the same length so the tip returns toward its standoff. Nothing here waits on the engine's poses, which can be seconds behind. */
  const stroke = async spec => {
    guard();
    const rad = spec.azimuthDeg * Math.PI / 180;
    await dragField(Math.round(Math.cos(rad) * spec.nudgePx), -Math.round(Math.sin(rad) * spec.nudgePx));
    const before = await removal();
    const forwardMs = 2000 + spec.advanceMs;
    await key('KeyW', true);
    await delay_(600);
    const feedMs = Math.max(forwardMs - 600, await startCut());
    await delay_(feedMs);
    await key('KeyW', false);
    await holdKeyWith(arrowFor(spec.azimuthDeg), spec.sweepMs);
    await delay_(Math.round(spec.dwellMs * .7));
    await key('KeyS', true); await delay_(Math.round((600 + feedMs) * .85)); await key('KeyS', false);
    await key('Space', false);
    await delay_(Math.round(spec.restMs * .7));
    const after = await removal();
    return {effect: await effectText('right'), subSamples: (after?.subSamples ?? 0) - (before?.subSamples ?? 0), cells: (after?.cells ?? 0) - (before?.cells ?? 0)};
  };
  const holdKeyWith = async (code, ms) => { await key(code, true); await delay_(ms); await key(code, false); };
  const strokes = async (specs, label) => {
    const rows = [];
    try { for (const spec of specs) rows.push(await stroke(spec)); }
    finally { await releaseAll(); }
    const gain = rows.reduce((a, r) => a + Math.max(r.subSamples, r.cells), 0);
    note(label, rows.length + ' strokes', 'removal +' + gain, rows.map(r => r.effect ?? '-').join(' | '));
    return {rows, gain};
  };
  /** A cut deeper than the cavity that is there (G4b): advance with W held, Space off, until the cue says touching (the cavity floor), then W and Space
   * held for `deepenMs` (a further 1 to 2 mm of tissue), a small sweep, a dwell and the back-out. It is judged on the engine's own removal counters
   * (`removedSince`, the inputEffects rows), and one more `deepenMs` is tried when the first removed nothing. */
  const deepStroke = async spec => {
    guard();
    const rad = spec.azimuthDeg * Math.PI / 180, began = await now();
    await dragField(Math.round(Math.cos(rad) * spec.nudgePx), -Math.round(Math.sin(rad) * spec.nudgePx));
    const reach = await advanceToTouching('right', spec.approachMs, native);
    const tReach = Date.now();
    let removed = {subSamples: 0, cells: 0}, tries = 0;
    if (!native) await key('KeyW', true);
    const feedMs = Math.max(spec.deepenMs, await startCut());
    try {
      for (; tries < 2; tries++) {
        await delay_(tries ? spec.deepenMs : feedMs);
        removed = await js(`window.__sandboxSession.removedSince(${began},'right')`);
        if (removed.subSamples > 0 || removed.cells > 0) { tries++; break; }
      }
    } finally { await key('KeyW', false); }
    await holdKeyWith(arrowFor(spec.azimuthDeg), spec.sweepMs);
    await delay_(Math.round(spec.dwellMs * .7));
    await key('KeyS', true); await delay_(Math.round((Date.now() - tReach + (reach.ms ?? 0)) * .85)); await key('KeyS', false);
    await key('Space', false);
    await delay_(Math.round(spec.restMs * .7));
    removed = await js(`window.__sandboxSession.removedSince(${began},'right')`);
    return {effect: await effectText('right'), reach: {ok: reach.ok, state: reach.state, ms: reach.ms}, deepenTries: tries, deepenMm: spec.deepenMm,
      subSamples: removed.subSamples, cells: removed.cells};
  };
  const deepStrokes = async (spec, label) => {
    let row;
    try { row = await deepStroke(spec); } finally { await releaseAll(); }
    row.verdict = scenarioLib.judgeDeepCut(row);
    out.deepStrokes = (out.deepStrokes ?? []).concat([{label, ...row}]);
    note(label, `touching ${row.reach.state ?? 'not reached'} in ${Math.round(row.reach.ms)} ms, +${row.deepenMm} mm`, `removal ${row.subSamples} sub-samples / ${row.cells} cells (engine rows)`, row.effect ?? '-');
    return {rows: [row], gain: Math.max(row.subSamples, row.cells)};
  };
  /** Servo a hand's tip to a 3D target with the velocities its arrow keys and W really have (measured by short presses), from the poses the engine accepted. */
  const approach = async (slot, target, {tolMm = 3, budgetMs = 60000} = {}) => {
    const began = Date.now();
    let cal = null, last = null;
    for (let i = 0; i < 12; i++) {
      guard();
      const p = await freshPose(slot, 8000);
      if (!p) return {ok: false, reason: 'no pose'};
      const delta = sub3(target, p.position);
      last = {errorMm: norm3(delta), contact: !!p.contact, iteration: i, settled: p.settled};
      if (p.contact || last.errorMm <= tolMm) return {ok: true, ...last, ms: Date.now() - began};
      if (Date.now() - began > budgetMs) return {ok: false, ...last, reason: 'over its time budget', ms: Date.now() - began};
      if (!cal) { cal = await calibrate(slot); cal.w = await calibrateAxial(slot); cal.axes = [cal.right, cal.up, cal.w]; continue; }
      const t = solve3(cal.axes, delta);
      if (!t) return {ok: false, ...last, reason: 'the key directions are degenerate', cal};
      const plan = [[t[0] >= 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(t[0])], [t[1] >= 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(t[1])], [t[2] >= 0 ? 'KeyW' : 'KeyS', Math.abs(t[2])]];
      for (const [code, seconds] of plan) {
        let left = Math.min(seconds, 6) * 1000;
        while (left > 30) { guard(); const chunk = Math.min(left, 700); await holdKey(code, chunk); left -= chunk; await delay_(100); }
      }
    }
    return {ok: false, ...last, reason: 'did not converge'};
  };
  /** Bring the other hand's tool into contact: a drag, a held advance, then tilts if the blade lies over the tissue. */
  const reachContact = async (slot, maxMs) => {
    const began = Date.now(), over = () => Date.now() - began > maxMs;
    const contact = async () => !!(await freshPose(slot, 5000))?.contact;
    await dragField(28, 0);
    for (let i = 0; i < 40 && !over() && !(await contact()); i++) { guard(); await holdKey('KeyW', 1500); }
    for (const tilt of ['ArrowUp', 'ArrowDown']) {
      if (over() || await contact()) break;
      await key('ShiftLeft', true); await holdKey(tilt, 2000); await key('ShiftLeft', false);
      for (let i = 0; i < 8 && !over() && !(await contact()); i++) { guard(); await holdKey('KeyW', 1000); }
      if (!(await contact()) && !over()) {
        for (let i = 0; i < 8; i++) await holdKey('KeyS', 1000);
        await key('ShiftLeft', true); await holdKey(tilt === 'ArrowUp' ? 'ArrowDown' : 'ArrowUp', 2000); await key('ShiftLeft', false);
      }
    }
    await delay_(500);
    return {contact: await contact(), ms: Date.now() - began};
  };

  // ---- the engine's view (requestView) ----
  const capturedHeaps = new Set();
  const viewDigest = async (label, fields = ['removed', 'holds', 'fluid', 'cusaV4', 'nativeWorldV1']) => {
    const view = await phase('probe', null, () => js(`window.__sandboxSession.view(${q(fields)})`));
    const row = {label, at: await now(), ms: view.ms ?? null, error: view.error ?? null, stateId: view.stateId ?? null, revision: view.revision ?? null,
      removedCells: view.removed?.length ?? null, removedSubSamples: view.removedSubSamples ?? null, fluidMm3: view.fluidMm3 ?? null, fluidCells: view.fluidCells ?? null,
      holds: Object.fromEntries(Object.entries(view.holds ?? {}).map(([k, v]) => [k, v.length])), viewKeys: view.viewKeys ?? null,
      native: view.native ? {digest: view.native.digest, baselineDigest: view.native.baselineDigest, ticks: view.native.ticks, placed: view.native.placed?.length ?? 0, fluidLedger: view.native.fluidLedger} : null};
    out.persistenceViews.push(row);
    // Explicit heap diagnostics only. Snapshotting stops the renderer and collects
    // garbage, so never use this run for timings or for the memory-slope gate.
    if (ctx.heapSnapshot && !ctx.resetCycles) {
      const site = label.startsWith('after reset ') ? 'after-reset' : label;
      if (['baseline', 'leaving-A', 'back-at-A', 'after-reset'].includes(site) && !capturedHeaps.has(site)) {
        capturedHeaps.add(site);
        out.heapDiagnostics = true;
        row.beforeSnapshot = await ctx.heapUsage?.();
        await ctx.heapSnapshot(site);
        row.afterSnapshot = await ctx.heapUsage?.();
      }
    }
    note('view', label, view.error ?? `${row.removedCells} cells, ${row.removedSubSamples} sub-samples, holds ${JSON.stringify(row.holds)}, liquid ${row.fluidMm3}, ${Math.round(row.ms)} ms`);
    return view.error ? null : {...view, removed: view.removed ?? [], clockS: (await ui())?.clock ?? null};
  };

  // ---- harvest the run's records (before a Reset, before leaving, at the end) ----
  let pages, pageTimer, episodes = new Map();
  const harvest = async label => {
    if (pages) return pages.write(label);
    const data = await js('window.__sandboxSession.read()');
    if (data) { episodes.set(data.episodeId, {...data, harvestedAt: await now(), label}); note('harvest', label, data.episodeId.slice(-8), data.sent + ' goals, ' + Math.round(data.summarizeMs) + ' ms'); }
    return data;
  };

  // ---- memory, environment ----
  const memory = [];
  const retained = async () => ({
    mainProcess: process.memoryUsage(),
    // Unlike performance.memory this separates ArrayBuffer backing storage
    // from the inspected renderer heap and does not force a collection.
    v8: await ctx.heapUsage?.(),
    ...await js(`({heap:performance.memory?{used:performance.memory.usedJSHeapSize}:null,at:performance.now(),
      actionTraceFrames:window.practicePerformance?.frames.length??null,
      fields:globalThis.__resectionlabEpisode?.consumer.retainedFields??null,resources:window.__episodeHarness.resources??null})`),
  });
  const sampleMemory = async () => {
    const {heap, ...sample} = await retained();
    memory.push({...appMetrics(), ...sample, jsHeapMiB: heap ? heap.used / 2 ** 20 : null});
  };
  const environment = () => {
    let swap = null;
    try { const s = execFileSync('/usr/sbin/sysctl', ['-n', 'vm.swapusage'], {encoding: 'utf8'}).trim(); const m = /used = ([\d.]+)M/.exec(s); swap = {text: s, usedMiB: m ? Number(m[1]) : null}; } catch { /* unavailable */ }
    return {at: new Date().toISOString(), loadAverage: loadavg(), swap};
  };

  // ---- the programme ----
  const programme = scenarioLib.sandboxProgramme(seed, Math.ceil(durationS / 60) + 2);
  const persistenceCycles = [], resetViews = [];
  let resetBaseline = null;
  let leftOnce = false, sinceStartOrReset = null, resetCount = 0;
  const cutterId = {value: null};

  const stepA = async spec => phase('idle', 'a', async () => {
    await releaseAll();
    const before = await episode(), t0 = await now();
    await sleep(spec.idleS * 1000);
    const after = await episode(), seconds = ((await now()) - t0) / 1000;
    const advanced = (after?.newest?.simulatedS ?? 0) - (before?.newest?.simulatedS ?? 0), goals = (after?.sent ?? 0) - (before?.sent ?? 0);
    out.cycles.at(-1).idle = {seconds, simulatedS: advanced, goalsSent: goals};
    record('a', goals === 0 && advanced >= seconds * .8, goals ? goals + ' goals were sent while idle' : advanced < seconds * .8 ? `only ${advanced.toFixed(1)} simulated s in ${seconds.toFixed(1)} s` : null);
  });
  // A move with nothing else happening (A4): the right hand is drawn back 1.5 s, then lateral arrow presses of 250 ms with 350 ms between them,
  // left and right in turn, until the session's duration ends. No cut, hold, liquid or tool change.
  const stepM = async () => phase('move', 'm', async () => {
    await releaseAll();
    await takeHand('right');
    await holdKey('KeyS', 1500); await delay_(400);
    for (let i = 0; ; i++) { guard(); await holdKey(i % 2 ? 'ArrowRight' : 'ArrowLeft', 250); await delay_(350); }
  });
  const stepB = async spec => {
    const r = await phase('cut', 'b', async () => {
      const swapped = await trayExchange('right', cutterId.value);
      await takeHand('right');
      const exchangeRefusal = ctx.mixed && swapped.stopped
        ? bringOutcome('b', {...swapped, pose: await pose('right')}, null, 'tray exchange') : null;
      const entry = swapped.skipped ? null : await enterField('right', undefined, 'b');
      if (entry) out.cutterEntry = entry;
      if (entry?.ok && entry.via === 'F' && exchangeRefusal?.status === 'refused') exchangeRefusal.recovery = {status: 'recovered by unpointed F'};
      if (native && siteState.A0 && out.cycles.at(-1)?.index > 0) {
        // A tray change can return to the previous tool's last working point,
        // which need not be the original entry above A.
        const start = await pose('right');
        if (norm3(sub3(start.position, siteState.A0.position)) > 1.) {
          const aim = await aimAt(workSurface(siteState.A0), siteState.A0);
          const arrival = await cutBring('b', aim.px, workSurface(siteState.A0), entry?.outcome ?? exchangeRefusal);
          if (!arrival.ok) throw new Error(arrival.stopped ?? 'could not return to the entry at A');
        }
      }
      // One wheel-depth gesture in every cycle: a few notches in, the same out, with the pointer over the field.
      { await wheel(-100); await wheel(-100); await wheel(100); await wheel(100); out.wheelGesture = true; out.wheelGestures = (out.wheelGestures ?? 0) + 1; }
      return strokes(spec.siteA, 'A strokes');
    });
    record('b', true, null);
    return r;
  };
  const stepC = async spec => {
    const tried = [];
    let formed = null;
    const before = await pose('left');
    if (before?.held || before?.grip) {
      out.holds.push({cycle: out.cycles.at(-1)?.index, formed: before.instrument, retainedFromEarlier: true});
      record('c', true, null);
      return {tool: before.instrument, frazierDown: grip.on};
    }
    await phase('hold', 'c', async () => {
      for (const tool of spec.hold.tools) {
        guard();
        const row = {tool};
        tried.push(row);
        let frazierDown = false;
        try {
          await takeHand('left');
          await trayExchange('left', tool);
          await handsNow('before reaching with the ' + tool);
          // The tray change brought the tool to the working point; a hand still outside is brought by F. Then advance until the cue says touching.
          row.entry = await enterField('left');
          // The hold is taken at 6 mm to the image-left of site A (the cutter's tip), on tissue clear of the opening's rim: the engine's contact law stops a wide
          // blade that meets the rim (UNSUPPORTED_MATERIAL), which a 12 mm offset toward the rim did on the December 13 start.
          if (siteState.A0?.position) {
            const cam = await camera();
            // The native world's tools are solid against each other, so the retractor's shaft can block the other hand's way to A (December 14: at 6 mm
            // the hold forms and the right hand's entries are often stopped at contact; at 8.5 and 11 mm the hold did not form in the first cycle). The offset
            // stays 6 mm on both engines; the blocked entries are recorded, not hidden.
            const holdOffsetMm = 6;
            row.holdOffsetMm = holdOffsetMm;
            const holdAt = async side => {
              const target = workSurface(siteState.A0).map((v, i) => v + side * holdOffsetMm * cam.right[i]);
              const aimed = await aimAt(target, siteState.A0);
              (out.aims ??= []).push({step: 'c', cycle: out.cycles.at(-1)?.index, side, target, ...aimed});
              return bringAt('left', aimed.px).then(r => ({ok: r.ok, stopped: r.stopped, ms: r.ms, side})).catch(e => ({error: String(e.message ?? e).split('\n')[0], side}));
            };
            // The image-left entry at this exposure repeatedly stalls on the rim.
            const firstSide = native ? 1 : -1;
            row.holdPoint = await holdAt(firstSide);
            // A retractor that the bring stopped (what stopped it is on the card: the engine's contact limit, or the clearance query's own refusal) is
            // drawn back out by the app. It is never asked to hold from outside the head: the sequence re-plans once to the other side of A, and when
            // that site is not reachable either it stops with the reason.
            if (!row.holdPoint.ok) {
              row.replanned = await holdAt(-firstSide);
              if (!row.replanned.ok) throw new Error('no reachable hold site beside A: ' + [row.holdPoint, row.replanned].map(r => r.stopped ?? r.error ?? 'stopped').join(' / '));
            }
          }
          row.reach = await advanceToTouching('left', 12000);
          await handsNow('after reaching with the ' + tool);
          const at = await now();
          if (tool === 'frazier_suction') { await key('KeyG', true); frazierDown = true; grip.on = true; await delay_(spec.hold.holdMs); }
          else { await holdKey('KeyG', 120); try { await wait(async () => (await goalEnds(at)).some(g => g.slot === 'left' && g.goal === 'hold'), 'hold goal ended', 20000); } catch { /* reported below */ } await delay_(900); }
          if (tool !== 'frazier_suction') {
            const ended = (await goalEnds(at)).find(g => g.slot === 'left' && g.goal === 'hold');
            row.endRevision = ended?.revision ?? null;
            row.poseCaughtUp = await poseAtLeast(ended?.revision);
            row.poseTrace = [];
            for (let k = 0; k < 8; k++) { const e = await episode(), l = e?.newest?.left; row.poseTrace.push({revision: e?.newest?.revision, held: l?.held, grip: l?.grip, contact: l?.contact, placed: l?.placed ?? null}); await delay_(100); }
          }
          const p = await pose('left');
          Object.assign(row, {cueAtG: row.reach?.state ?? null, held: !!(p?.held || p?.grip), holding: await card('Left', 'holding'), effect: await effectText('left'), ends: (await goalEnds(at)).filter(g => g.slot === 'left')});
          row.poseAfter = p ? {held: p.held, grip: p.grip, contact: p.contact, placed: p.placed ?? null, at: await now()} : null;
        } catch (error) {
          if (error instanceof SessionOver) throw error;
          row.error = String(error.message ?? error).split('\n')[0].slice(0, 600);
          if (ctx.shot) row.shot = await ctx.shot('session-c-error-' + tool).catch(() => null);
          row.held = false;
        }
        if (row.held) { formed = {tool, frazierDown}; break; }
        if (frazierDown) { grip.on = false; await key('KeyG', false).catch(() => {}); }
        row.cleared = await clearHand('left');
      }
    });
    out.holds.push({cycle: out.cycles.at(-1)?.index, tried, formed: formed?.tool ?? null});
    if (formed) out.holdKind = formed.tool;
    // --contact-steps (R2): sustained manipulation, about 20 small steers of the holding hand, back and forth, so the clock of a held tool
    // moved under load has enough matched inputs. Off by default: the seed-comparable programme is unchanged.
    if (formed && contactSteps) await phase('hold', 'c', async () => {
      await takeHand('left');
      const codes = ['ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown'];
      for (let k = 0; k < 20; k++) { guard(); await holdKeyWith(codes[(k % 2) + 2 * ((k >> 3) % 2)], 140); await delay_(260); }
      await releaseAll();
      const p = await pose('left');
      (out.contactSteps ??= []).push({step: 'held steers', cycle: out.cycles.at(-1)?.index, steers: 20, holdKept: !!(p?.held || p?.grip)});
    });
    record('c', !!formed, formed ? null : 'no hold formed: ' + tried.map(t => `${t.tool} ${t.error ?? t.holding ?? t.effect ?? 'nothing held'}`).join('; '));
    return formed;
  };
  const stepD = async (spec, formed) => {
    const r = await phase('hold-cut', 'd', async () => {
      await takeHand('right');
      const first = await deepStrokes(spec.holdCut, 'cut deeper with the hold');
      // --contact-steps (R2): loaded cutting, about 30 s more of deeper CUSA strokes beside the holding retractor, seeded from this cycle's stroke.
      if (!contactSteps) return first;
      const began = Date.now();
      for (let k = 1; Date.now() - began < 30000; k++) {
        guard();
        const extra = await deepStrokes({...spec.holdCut, azimuthDeg: (spec.holdCut.azimuthDeg + 137 * k) % 360}, 'loaded cut ' + k);
        first.rows.push(...extra.rows); first.gain += extra.gain;
      }
      (out.contactSteps ??= []).push({step: 'loaded cut', cycle: out.cycles.at(-1)?.index, strokes: first.rows.length, seconds: (Date.now() - began) / 1000});
      await contactStill('loaded-cut');
      return first;
    });
    const p = await pose('left'), still = !!(p?.held || p?.grip);
    record('d', !!formed && still, !formed ? 'there was no retained hold' : !still ? 'the hold was lost during the cut' : null);
    return {...r, holdKept: still};
  };
  // The app already exposes these accepted native fields to the viewer.
  const mixedField = (read, args = null) => js(`(() => {
    const view = window.__episodeHarness?.lastView;
    const run = globalThis.__resectionlabEpisode;
    return run && view?.episodeDisplay?.episodeId === run.id ? (${read})(view, ${q(args)}) : null;
  })()`);
  const mixedNativeEvidence = () => mixedField(view => {
    const {episodeId, revision, fieldRevisions} = view.episodeDisplay;
    const {fluidLedgerV1: ledger, woundsV1: wounds, injuryV1: injury} = view;
    if (!ledger || ledger.width !== 12) return null;
    return {episodeId, revision, fieldRevisions: {ledger: fieldRevisions.fluidLedgerV1, wounds: fieldRevisions.woundsV1,
      injury: fieldRevisions.injuryV1}, bledMm3: ledger.rows[2], aspiratedMm3: ledger.rows[3],
      vesselCells: injury?.width === 2 ? Array.from(injury.keys).filter((_, i) => injury.rows[i * 2 + 1] === 1) : [],
      wounds: wounds?.width === 12 ? Array.from(wounds.keys, (id, i) => {
        const offset = i * 12, row = wounds.rows;
        return {id, position: Array.from(row.subarray(offset, offset + 3)), flow: row[offset + 3], sealed: row[offset + 8] === 1};
      }) : []};
  });
  // Correct a short move from the poses the engine accepted. Native arrows use the camera's axes and W/S use the shaft.
  const mixedSteerTo = async (target, remaining, {iterations = 3, pressMs = 1800} = {}) => {
    const speed = 5; // mm/s from the production manipulation control
    let p;
    for (let i = 0; i < iterations; i++) {
      p = await freshPose('right', remaining(1000));
      if (!p?.inserted || !p.settled || p.active) break;
      const delta = sub3(target, p.position);
      if (norm3(delta) <= .65) break;
      const cameraNow = await camera();
      const t = solve3([cameraNow.right, cameraNow.up, shaft(p.quaternion)], delta);
      if (!t) break;
      const moves = [[t[0], 'ArrowLeft', 'ArrowRight'], [t[1], 'ArrowDown', 'ArrowUp']];
      const axial = [t[2], 'KeyS', 'KeyW'];
      if (t[2] < 0) moves.unshift(axial); else moves.push(axial);
      for (const [mm, negative, positive] of moves) {
        if (Math.abs(mm) >= .3) await holdKey(mm < 0 ? negative : positive, remaining(Math.min(pressMs, Math.abs(mm) / speed * 1000)));
      }
    }
    return p;
  };
  const mixedBudget = limit => {
    const deadline = Math.min(until_(), Date.now() + limit);
    return ms => {
      guard();
      if (Date.now() >= deadline) throw Error('Mixed exercise reached its time bound');
      return Math.min(ms, deadline - Date.now());
    };
  };
  const stepE = async spec => {
    const result = {};
    const trial = ctx.mixed && native ? {episodeId: (await episode())?.id, cycle: out.cycles.at(-1).index} : null;
    if (trial) (out.mixedFluid ??= []).push(trial);
    await phase('fluid', 'e', async () => {
      await takeHand('right');
      for (const [tool, approachMs, spaceMs, key_] of [['irrigation', spec.fluid.approachMs, spec.fluid.irrigateMs, 'irrigation'], ['frazier_suction', spec.fluid.approachMs, spec.fluid.aspirateMs, 'suction']]) {
        guard();
        await trayExchange('right', tool);
        await takeHand('right');
        result[key_ + 'Entry'] = await enterField('right');
        const hand = trial && key_ === 'suction' ? await pose('right') : null;
        const wet = hand?.inserted ? await mixedField(wetTarget, hand.position) : null;
        if (wet) {
          trial.target = wet;
          try { await mixedSteerTo(wet.point, mixedBudget(9000)); }
          catch (error) {
            if (error instanceof SessionOver) throw error;
            trial.aimError = String(error.message ?? error).split('\n')[0];
          }
        } else await holdKey('KeyW', approachMs);
        if (trial && (await pose('right'))?.instrument === tool) trial[key_] = {start: await now()};
        await key('Space', true); await delay_(spaceMs);
        result[key_] = {effect: await effectText('right'), pose: (await pose('right'))?.active, tip: (await pose('right'))?.position};
        await key('Space', false);
        if (trial?.[key_]) trial[key_].end = await now();
        await delay_(300);
        // The liquid the world holds after this tool (the ledger the revisit check reads), so a check that read 0 mm³ at both ends can be told from irrigant that
        // was never held: read directly, not as a phase of its own.
        result[key_].ledgerMm3 = await js(`window.__sandboxSession.view(['fluid','nativeWorldV1']).then(v=>v.fluidMm3??null,()=>null)`).catch(() => null);
        if (key_ === 'irrigation') await contactStill('wet-field');
      }
      if (trial && result.irrigation?.ledgerMm3 > 0 && result.suction?.ledgerMm3 === 0) {
        // Keep real liquid in the field for the original A to B to A persistence measurement.
        const remaining = mixedBudget(16000);
        try {
          await trayExchange('right', 'irrigation', remaining);
          await takeHand('right');
          const entry = await enterField('right', remaining(4500));
          if (entry.ok) {
            await holdKey('KeyW', remaining(spec.fluid.approachMs));
            await holdKey('Space', remaining(spec.fluid.irrigateMs));
            trial.replenished = true;
          }
        } catch (error) {
          if (error instanceof SessionOver) throw error;
          trial.replenishError = String(error.message ?? error).split('\n')[0];
        } finally { await releaseAll(); }
      }
      const back = await trayExchange('right', cutterId.value);
      await takeHand('right');
      if (!back.skipped) result.cutterEntry = await enterField('right');
    });
    record('e', !!result.irrigation && !!result.suction, null);
    out.fluid = result;
    return result;
  };
  // A step that needs the cutter at the standoff first makes sure it is there (it is outside the field after any tool change).
  const ensureInField = async step => {
    await takeHand('right');
    const p = await freshPose('right', 6000);
    if (p && !p.inserted) return enterField('right', undefined, step);
    return null;
  };
  const stepF = async (spec, ref) => {
    const result = {};
    await phase('cut', 'f', async () => {
      await takeHand('right');
      result.entry = await ensureInField('f');
      const axis = shaft(ref.quaternion);
      const rad = spec.siteB.azimuthDeg * Math.PI / 180;
      // B is a seeded distance from A in the image plane: F with the pointer over the surface there brings the cutter to its stand-off.
      const cam = await camera();
      // Keep B at the seeded radius. With a retained blade take the transverse
      // direction across its line to A. Reflecting straight away from the blade
      // hit the opposite rim. Prefer the anterior side of the exposed corridor.
      let radial = cam.right.map((v,i) => Math.cos(rad) * v + Math.sin(rad) * cam.up[i]);
      const mate = native ? await pose('left') : null;
      if (mate?.inserted && (mate.held || mate.grip)) {
        const [x,y,z] = sub3(mate.position, ref.position);
        const across = [y*axis[2]-z*axis[1], z*axis[0]-x*axis[2], x*axis[1]-y*axis[0]];
        const length = norm3(across);
        if (length > .01) radial = across.map(v => v * (across[1] < 0 ? -1 : 1) / length);
      }
      const siteB3 = ref.position.map((v, i) => v + spec.siteB.distanceMm * radial[i]);
      const aimed = await aimAt(siteB3, ref);
      (out.aims ??= []).push({step: 'f', cycle: out.cycles.at(-1)?.index, target: siteB3, ...aimed});
      const brought = await cutBring('f', aimed.px, siteB3, result.entry?.outcome);
      const p = (await pose('right')).position;
      result.reachedMm = norm3(lateralOf(sub3(p, ref.position), axis));
      result.requestedMm = spec.siteB.distanceMm;
      const moved = {ok: brought.ok, errorMm: Math.abs(result.reachedMm - spec.siteB.distanceMm), reason: brought.stopped ?? undefined};
      result.move = {ok: moved.ok, errorMm: moved.errorMm, reason: moved.reason, viaF: true};
      if (native && !moved.ok) throw new Error(moved.reason ?? 'the cutter did not reach B');
      if (!moved.ok) return;
      const r = await strokes(spec.siteB.strokes, 'B strokes');
      result.gain = r.gain;
    });
    const near = result.reachedMm >= 5 && result.reachedMm <= 11;
    record('f', near, result.error ?? (near ? null : `reached ${result.reachedMm?.toFixed?.(1)} mm from A, not 6 to 10`));
    out.sites.push({cycle: out.cycles.at(-1)?.index, siteB: result});
    return result;
  };
  const bringRecoveryTrial = !!ctx.mixed && process.argv.includes('--bring-recovery-trial');
  // Measure ordinary recovery after a pointed Bring stops short or draws the hand back out.
  // It runs after the revisit result has been recorded and cannot supply its cut or persistence evidence.
  const trialReturn = async (ref, from, px, refusal) => {
    const remaining = mixedBudget(30000);
    const axis = shaft(ref.quaternion);
    const measure = p => {
      const delta = p?.inserted ? sub3(p.position, ref.position) : null;
      return {lateralMm: delta ? norm3(lateralOf(delta, axis)) : null, axialMm: delta ? dot3(delta, axis) : null};
    };
    const reached = m => m.lateralMm !== null && m.lateralMm <= 3 && Math.abs(m.axialMm) <= 5;
    const trial = refusal.recovery = {status: 'not recovered'};
    try {
      let hand = await pose('right');
      if (!hand?.inserted) {
        const target = refusal.target ?? workSurface(ref);
        // A camera flight can change what lies under the old pixel. Point at the same site in the current view.
        const pick = await surfaceAt(Math.round(px.x), Math.round(px.y));
        const samePixel = pick && norm3(lateralOf(sub3(pick, target), axis)) <= 1;
        const aimed = samePixel ? px : (await aimAt(target, ref)).px;
        const pointed = await bringAt('right', aimed, remaining(12000));
        const attempt = bringOutcome('g', pointed, target, 'point again');
        const aimErrorMm = attempt.source === 'pointer' && attempt.target ? norm3(lateralOf(sub3(attempt.target, target), axis)) : null;
        trial.pointed = {...attempt, aimErrorMm, ...measure(pointed.pose)};
        if (pointed.ok && aimErrorMm !== null && aimErrorMm <= 1 && reached(trial.pointed)) {
          trial.status = 'recovered by pointing';
          return;
        }
        hand = pointed.pose;
      }
      if (!hand?.inserted) {
        const refRight = (await camera()).right;
        const nearby = from?.inserted ? workSurface(from) : workSurface(ref).map((v, i) => v + 6 * refRight[i]);
        const alternate = await aimAt(nearby, ref);
        const brought = await bringAt('right', alternate.px, remaining(12000));
        trial.alternate = bringOutcome('g', brought, nearby, from?.inserted ? 'point at the site just left' : 'point beside A');
        hand = brought.pose;
      }
      if (!hand?.inserted) return;
      await mixedSteerTo(ref.position, remaining);
      hand = await freshPose('right', remaining(1200));
      trial.steering = {...measure(hand), position: hand?.position ?? null, card: await effectText('right')};
      if (reached(trial.steering)) trial.status = 'recovered by steering';
    } catch (error) {
      if (error instanceof SessionOver) throw error;
      trial.error = String(error.message ?? error).split('\n')[0];
    } finally {
      await releaseAll();
      note('g recovery trial', trial.status, trial.error ?? '');
    }
  };
  const stepG = async (spec, ref, views) => {
    const result = {};
    await phase('cut', 'g', async () => {
      await takeHand('right');
      result.entry = await ensureInField('g');
      // Back to A: F with the pointer over A's own pixel.
      const cam = await camera();
      // A is the tissue the cutter worked, which is the stand-off clear of the tip (the same 4 mm the engine's site answer keeps): the pixel of the tip itself
      // lies along the camera ray 4 mm above that tissue and the surface under it is up to 4 mm tan(angle to the shaft) from A.
      const aimed = await aimAt(workSurface(ref), ref);
      (out.aims ??= []).push({step: 'g', cycle: out.cycles.at(-1)?.index, target: workSurface(ref), ...aimed});
      const from = await pose('right');
      const brought = await cutBring('g', aimed.px, workSurface(ref), result.entry?.outcome);
      if (bringRecoveryTrial && brought.stopped && brought.outcome)
        result.trial = {from, px: aimed.px, refusal: brought.outcome};
      // A pixel can land on the cavity wall beside A. Correct that lateral
      // miss at the stand-off, before W would carry the face onto a vessel.
      // Use the camera axes and the native held-key speed. Measure the result
      // from the hand itself, including any resistance during the correction.
      let pa = (await pose('right'))?.position;
      const axis = shaft(ref.quaternion);
      if (native && brought.ok && pa) {
        const delta = lateralOf(sub3(ref.position, pa), axis);
        const offset = arrowSolve(lateralOf(cam.right, axis), lateralOf(cam.up, axis), delta);
        if (offset && norm3(delta) > .4 && norm3(delta) <= 3) {
          const correction = {cycle: out.cycles.at(-1)?.index, before: pa, offset};
          (out.returnCorrections ??= []).push(correction);
          for (const [mm, plus, minus] of [[offset.right, 'ArrowRight', 'ArrowLeft'], [offset.up, 'ArrowUp', 'ArrowDown']]) {
            if (Math.abs(mm) < .25) continue;
            await holdKey(mm > 0 ? plus : minus, Math.round(Math.abs(mm) * 1000 / 5));
            await delay_(150);
          }
          pa = (await freshPose('right', 8000))?.position;
          correction.after = pa;
        }
      }
      const errMm = pa ? norm3(lateralOf(sub3(pa, ref.position), axis)) : null;
      const moved = {ok: brought.ok && errMm !== null && errMm <= 3, errorMm: errMm, reason: brought.stopped ?? (errMm > 3 ? 'F brought it ' + errMm.toFixed(1) + ' mm from A' : undefined)};
      result.move = {ok: moved.ok, errorMm: moved.errorMm, reason: moved.reason, viaF: true};
      views.back = await viewDigest('back-at-A');
      if (!moved.ok) return;
      const r = await deepStrokes(spec.revisit, 'deeper cut back at A');
      result.gain = r.gain;
      await delay_(600);
      if ((out.cycles.at(-1)?.index ?? 0) === 0) views.after = await viewDigest('after-cut-at-A');
    });
    record('g', !!result.move?.ok, result.move?.ok ? null : 'did not return to A: ' + (result.move?.reason ?? `error ${result.move?.errorMm?.toFixed?.(1)} mm`));
    if (result.trial) await phase('bring-recovery-trial', null, () => trialReturn(ref, result.trial.from, result.trial.px, result.trial.refusal));
    return result;
  };
  // Grasp and extract (first cycle): the left hand releases its hold, takes the tumor forceps through the tray (the app brings them to the working
  // point), advances to touching, takes a grasp with G and, when it holds something, extracts with X. Nothing is faked: with nothing held X is not sent.
  const stepX = async () => {
    const result = {};
    await phase('hold', 'x', async () => {
      await takeHand('left');
      const before = await pose('left');
      if (before?.held || before?.grip) {
        const r0 = await now();
        await holdKey('KeyG', 120);
        try { await wait(async () => (await goalEnds(r0)).some(g => g.slot === 'left' && g.goal === 'release'), 'release goal ended', 20000); } catch { /* reported below */ }
        await poseAtLeast((await goalEnds(r0)).find(g => g.slot === 'left' && g.goal === 'release')?.revision);
        await delay_(300); result.released = !(await pose('left'))?.held;
      }
      await trayExchange('left', 'tumor_forceps');
      await takeHand('left');
      result.entry = await enterField('left');
      result.reach = await advanceToTouching('left', 12000);
      const at = await now();
      await holdKey('KeyG', 120);
      try { await wait(async () => (await goalEnds(at)).some(g => g.slot === 'left' && g.goal === 'grasp'), 'grasp goal ended', 20000); } catch { /* reported below */ }
      await poseAtLeast((await goalEnds(at)).find(g => g.slot === 'left' && g.goal === 'grasp')?.revision);
      await delay_(300);
      const p = await pose('left');
      result.held = !!(p?.held || p?.grip);
      result.holding = await card('Left', 'holding');
      result.effect = await effectText('left');
      if (result.held) {
        const x0 = await now();
        await holdKey('KeyX', 120); await delay_(1500);
        result.extract = {sent: (await goalEnds(x0)).filter(g => g.goal === 'extract'), heldAfter: !!(await pose('left'))?.held, effect: await effectText('left')};
      } else result.extract = {sent: [], notApplicable: true, reason: `nothing was grasped (${result.effect ?? result.holding ?? 'no effect text'}), so there is nothing to extract and X was not sent`};
      // A grasp the extraction did not take (the engine refuses X while the tissue is still attached) is let go (G) before the forceps are withdrawn: the
      // withdrawal is refused while the hand holds, and forceps left holding at A block the other hand's way to it in every later cycle.
      const holding = await pose('left');
      if (holding?.held || holding?.grip) {
        const r1 = await now();
        await holdKey('KeyG', 120);
        try { await wait(async () => (await goalEnds(r1)).some(g => g.slot === 'left' && g.goal === 'release'), 'release goal ended', 20000); } catch { /* reported below */ }
        await poseAtLeast((await goalEnds(r1)).find(g => g.slot === 'left' && g.goal === 'release')?.revision);
        await delay_(300);
        result.releasedAfter = !(await pose('left'))?.held;
      }
      result.cleared = await clearHand('left');
    });
    out.graspExtract = result;
    out.graspExtracts = (out.graspExtracts ?? []).concat([{cycle: out.cycles.at(-1)?.index ?? null, held: result.held, notApplicable: !!result.extract?.notApplicable, reason: result.extract?.reason ?? null,
      extractSent: result.extract?.sent?.length ?? 0, heldAfter: result.extract?.heldAfter ?? null}]);
    record('x', true, null);
    return result;
  };
  const stepBleeding = async () => {
    const trial = {episodeId: (await episode())?.id, cycle: out.cycles.at(-1).index};
    (out.mixedBleeding ??= []).push(trial);
    const remaining = mixedBudget(70000);
    await phase('bleeding', null, async () => {
      try {
        const ref = siteState.A0;
        if (!ref?.position) throw Error('No operative site for a vessel approach');
        const cam = await camera(), origin = pixelOf(cam, workSurface(ref));
        const [left, top, right, bottom] = cam.rect;
        const scale = Math.tan(cam.fov * Math.PI / 360) / ((bottom - top) / 2);
        const centre = [(left + right) / 2, (top + bottom) / 2];
        const rays = [0, 12, 24, 36, 48, 60].flatMap(radius => (radius ? [0, 1, 2, 3, 4, 5, 6, 7] : [0]).map(i => {
          const angle = i * Math.PI / 4;
          const x = origin.x + radius * Math.cos(angle), y = origin.y + radius * Math.sin(angle);
          const delta = cam.forward.map((v, axis) => v + (x - centre[0]) * scale * cam.right[axis] - (y - centre[1]) * scale * cam.up[axis]);
          const length = norm3(delta);
          return {x, y, direction: delta.map(v => v / length)};
        })).filter(({x, y}) => x >= left && x < right && y >= top && y < bottom);
        // Use the same ray probe that reads the displayed surfaces.
        // The scene's nearest bleed-capable vessel first (physics_vessel_targets); a displayed vessel may be a vein, which
        // does not bleed at the site's height.
        trial.target = ctx.sceneVessels?.length ? {position: ctx.sceneVessels[0].rasMm, scene: ctx.sceneVessels[0]} : await js(`(() => {
          const origin = ${q(cam.position)};
          for (const ray of ${q(rays)}) {
            let hit = null;
            document.dispatchEvent(new CustomEvent('operative-surface-probe',
              {detail:{kind:'along',origin,direction:ray.direction,reply:value=>{hit=value}}}));
            if (hit?.material === 'vessel' || /^(source-vessels:|operative-vessel-lumen:)/.test(hit?.object ?? '')) {
              return {...ray, hit, position:origin.map((value,i)=>value+hit.distance*ray.direction[i])};
            }
          }
          return null;
        })()`);
        if (!trial.target) {
          const candidates = await mixedField(nearbyVesselSamples, workSurface(ref)) ?? [];
          trial.retainedCandidates = candidates.length;
          for (const sample of candidates) {
            const px = pixelOf(cam, sample.position);
            const surface = await surfaceAt(px.x, px.y);
            if (surface) {
              trial.target = {...px, ...sample, surface};
              break;
            }
          }
        }
        // A vessel in a sulcus is not on the displayed surface: the scene's nearest bleed-capable vessel (positive pressure at
        // the site's height, physics_vessel_targets) is reached by steering (arrows and W), as a user would, not by Bring.
        if (!trial.target && ctx.sceneVessels?.length) trial.target = {position: ctx.sceneVessels[0].rasMm, scene: ctx.sceneVessels[0]};
        if (!trial.target) throw Error('No registered vessel was reachable near the displayed surface');
        await trayExchange('right', 'micro_scissors', remaining);
        if (trial.target.scene) {
          trial.entry = await enterField('right', remaining(12000));
          if (!trial.entry.ok) throw Error(trial.entry.stopped ?? 'The scissors did not enter the field');
          trial.before = await mixedNativeEvidence();
          const p = await freshPose('right', remaining(1200));
          const axis = shaft(p.quaternion);
          // Take the long lateral leg in clear space, then advance along the shaft. On a compact pane
          // the old three-by-three loop spent the whole exercise reissuing short moves on the same leg.
          for (const [stage, depth] of [['stand-off', -13.5], ['vessel', 1.5]]) {
            const target = trial.target.position.map((v, i) => v + axis[i] * depth);
            trial.approachStage = stage;
            await mixedSteerTo(target, remaining, {iterations: 5, pressMs: 4000});
            const accepted = await freshPose('right', remaining(1200));
            const position = accepted?.position ?? null;
            (trial.approach ??= []).push({stage, target, position, errorMm: position ? norm3(sub3(target, position)) : null,
              effect: await effectText('right')});
            if (!accepted?.inserted || !accepted.settled) throw Error('The scissors did not settle at the ' + stage);
            trial.reached = position;
          }
        } else {
          // 12 s: a Bring from outside the field takes 8 to 10 s (it travels at the hand's 15 mm/s), and 7.5 s timed out before it arrived (W1).
          const brought = await bringAt('right', trial.target, remaining(12000));
          trial.entry = {ok: brought.ok, stopped: brought.stopped};
          if (!brought.ok || brought.pose?.instrument !== 'micro_scissors') throw Error(brought.stopped ?? 'The scissors did not enter the field');
          // A point 1 mm behind the tip lies along the distal scissor edges.
          const axis = shaft(brought.pose.quaternion);
          await mixedSteerTo(trial.target.position.map((v, i) => v + axis[i]), remaining);
          const p = await freshPose('right', remaining(1200));
          if (!p?.inserted || !p.settled || norm3(sub3(p.position, trial.target.position)) > 2)
            throw Error('The open scissors did not reach the displayed vessel');
          trial.before = await mixedNativeEvidence();
        }
        if (!trial.before || trial.before.episodeId !== trial.episodeId) throw Error('No native wound and liquid baseline was available');
        trial.closing = {start: await now()};
        try { await holdKey('Space', remaining(550)); }
        finally { trial.closing.end = await now(); }
        try {
          await wait(async () => {
            trial.after = await mixedNativeEvidence();
            return trial.after?.episodeId === trial.episodeId && trial.after.bledMm3 > trial.before.bledMm3;
          }, 'native wound outflow after scissors closure', remaining(2800));
        } finally { await holdKey('KeyS', remaining(600)); }
        // Aspirate the pool at the wound with the Frazier, then coagulate the wound with the bipolar pressed on its bed.
        const wound = (trial.after?.wounds ?? []).find(w => !w.sealed && w.flow > 0);
        if (wound) {
          const steerTo = async (point, k = 3) => { let q; for (let i = 0; i < k; i++) q = await mixedSteerTo(point, remaining); return q; };
          await trayExchange('right', 'frazier_suction', remaining);
          await enterField('right', remaining(8000));
          let q = await freshPose('right', remaining(1200));
          let axis = shaft(q.quaternion);
          await steerTo(wound.position.map((v, i) => v - axis[i] * 6));
          await steerTo(wound.position.map((v, i) => v - axis[i] * .5));
          const before = (await mixedNativeEvidence())?.aspiratedMm3 ?? null;
          await key('Space', true); await delay_(Math.min(4000, remaining(4000))); await key('Space', false);
          trial.aspiration = {before, after: (await mixedNativeEvidence())?.aspiratedMm3 ?? null};
          await holdKey('KeyS', remaining(600));
          await trayExchange('right', 'bipolar_forceps', remaining);
          await enterField('right', remaining(8000));
          q = await freshPose('right', remaining(1200));
          axis = shaft(q.quaternion);
          await steerTo(wound.position.map((v, i) => v - axis[i] * 6));
          await steerTo(wound.position.map((v, i) => v + axis[i] * .5), 2);
          for (let i = 0; i < 6; i++) {
            await key('KeyW', true); await delay_(200); await key('Space', true); await delay_(1500);
            await key('Space', false); await key('KeyW', false); await delay_(300);
            if ((await mixedNativeEvidence())?.wounds?.find(w => w.id === wound.id)?.sealed) break;
          }
          trial.sealedAt = await now();
          trial.sealed = (await mixedNativeEvidence())?.wounds?.find(w => w.id === wound.id)?.sealed ?? false;
          await holdKey('KeyS', remaining(600));
        }
      } catch (error) {
        trial.error = String(error.message ?? error).split('\n')[0];
        if (error instanceof SessionOver) throw error;
      } finally {
        await releaseAll();
        note('bleeding exercise', trial.error ?? 'scissors closure and native outflow observed');
      }
    });
    await contactStill('bleeding');
  };

  const stepH = async spec => {
    const result = {};
    await phase('bipolar', 'h', async () => {
      await trayExchange('right', 'bipolar_forceps');
      await takeHand('right');
      result.entry = await enterField('right');
      await holdKey('KeyW', spec.bipolar.approachMs);
      await key('Space', true); await delay_(spec.bipolar.spaceMs); result.effect = await effectText('right'); await key('Space', false);
      await delay_(500);
    });
    record('h', true, null);
    out.bipolar = result;
    return result;
  };
  const stepBone = async () => {
    const attempt = out.mixedAttempt = {episodeId: (await episode())?.id ?? null, cycle: out.cycles.at(-1).index};
    if (!native) { attempt.error = 'Native episode evidence is unavailable'; return; }
    // Keep the rest of the programme running if the tray, bone approach or contact is unavailable.
    const deadline = Math.min(until_(), Date.now() + 50000);
    const remaining = limit => {
      guard();
      const ms = deadline - Date.now();
      if (ms <= 0) throw Error('Bone exercise reached its 50 s time bound');
      return Math.min(limit, ms);
    };
    const probe = (origins, direction) => js(`(${q(origins)}).map(origin=>{
      let hit=null;
      document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin,direction:${q(direction)},reply:value=>{hit=value}}}));
      return hit;
    })`);
    try {
      await phase('bone-approach', null, async () => {
        const exchange = await trayExchange('right', 'cranial_drill', remaining);
        await takeHand('right');
        let p = await freshPose('right', remaining(3000));
        const exchangeRefusal = exchange.stopped ? bringOutcome('bone', {...exchange, pose: p}, null, 'tray exchange') : null;
        const visibleBone = async () => {
          const cam = await camera(), near = workSurface(siteState.A0);
          const [left, top, right, bottom] = cam.rect;
          const centre = [(left + right) / 2, (top + bottom) / 2];
          const scale = Math.tan(cam.fov * Math.PI / 360) / ((bottom - top) / 2);
          // Each ray comes from a pixel the user can point at. Sample the whole pane so a narrow view does
          // not clip the search around the operative site. Choose the closest visible bone to A in RAS.
          const rays = [];
          for (let y = Math.ceil(top) + 12; y < bottom - 12; y += 16) {
            for (let x = Math.ceil(left) + 12; x < right - 12; x += 16) {
              const direction = cam.forward.map((v, j) => v + (x - centre[0]) * scale * cam.right[j] - (y - centre[1]) * scale * cam.up[j]);
              const length = norm3(direction);
              rays.push({x, y, direction: direction.map(v => v / length)});
            }
          }
          const found = await js(`(() => {
            const origin = ${q(cam.position)}, near = ${q(near)}, isBone = ${isBoneSurface};
            const field = document.querySelector('[data-accepted-tools][data-steer-projection]');
            const materials = {};
            let best = null;
            for (const {x, y, direction} of ${q(rays)}) {
              const under = document.elementFromPoint(x, y);
              if (!under || !field?.contains(under) || under.closest('button')) continue;
              let hit = null;
              document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin,direction,reply:value=>{hit=value}}}));
              if (!hit) continue;
              const material = hit.material ?? hit.object ?? 'unlabelled';
              materials[material] = (materials[material] ?? 0) + 1;
              if (!isBone(hit)) continue;
              const position = origin.map((v, i) => v + direction[i] * hit.distance);
              const distance = Math.hypot(...position.map((v, i) => v - near[i]));
              if (!best || distance < best.distance) best = {x, y, position, distance, material: hit.material, object: hit.object};
            }
            return {bone:best,materials};
          })()`);
          return {...found, near, camera: cam, rays: rays.length};
        };
        const pointAtBone = async () => {
          const views = [await visibleBone()];
          if (!views[0].bone) {
            // Look across the rim with the same Shift + right drag a user has in Operate mode.
            const {x, y} = await field(), endX = x + 105, endY = y - 55;
            const orbit = (type, x, y, buttons) => send('dispatchMouseEvent',
              {type, x, y, button: type === 'mouseMoved' ? 'none' : 'right', buttons, modifiers: 8, clickCount: type === 'mouseMoved' ? 0 : 1});
            await orbit('mousePressed', x, y, 2);
            try { await orbit('mouseMoved', endX, endY, 2); }
            finally { await orbit('mouseReleased', endX, endY, 0); }
            await delay_(remaining(700));
            views.push(await visibleBone());
          }
          const bone = views.at(-1).bone;
          attempt.pointed = {bone, views};
          if (!bone) throw Error('No exposed bone could be pointed at in the working view or after looking across the rim');
          const brought = await bringAt('right', bone, remaining(12000));
          attempt.pointed.bring = bringOutcome('bone', brought, bone.position, 'point at exposed bone');
          if (!brought.pose?.inserted || brought.pose.instrument !== 'cranial_drill' ||
              (!brought.ok && attempt.pointed.bring.status !== 'short and held'))
            throw Error(brought.stopped ?? 'The pointed drill did not enter the field');
          return brought.pose;
        };
        if (!p?.inserted) p = await pointAtBone();
        const shaftLine = async () => {
          // Back out along the drill's own shaft before moving across the exposed opening.
          await holdKey('KeyS', remaining(attempt.pointed ? 1000 : 3500));
          p = await freshPose('right', remaining(3000));
          if (!p?.inserted || p.active || p.contact) throw Error('The unpowered drill could not retract into clear space');
          const axis = shaft(p.quaternion), cam = await camera();
          const origins = [0, 3, 6, 12, 18, 24, 30, 36].flatMap(radius => (radius ? [0, 1, 2, 3, 4, 5, 6, 7] : [0]).map(i => {
            const offset = cam.right.map((x, a) => radius * (x * Math.cos(i * Math.PI / 4) + cam.up[a] * Math.sin(i * Math.PI / 4)));
            const across = lateralOf(offset, axis);
            return p.position.map((x, a) => x + across[a]);
          }));
          const hits = await probe(origins, axis);
          const i = hits.findIndex(hit => isBoneSurface(hit) && hit.distance >= 2 && hit.distance <= 30);
          return {axis, cam, target: origins[i], hit: hits[i]};
        };
        let line = await shaftLine();
        if (!line.target && !attempt.pointed) {
          p = await pointAtBone();
          line = await shaftLine();
        }
        const {axis, cam, target, hit: targetHit} = line;
        if (!target) throw Error('No exposed bone was visible on a reachable shaft line');
        attempt.target = {origin: target, axis, hit: targetHit};
        // Read back the engine's accepted motion after each pair of trusted arrow presses.
        for (let i = 0; i < 4; i++) {
          const delta = lateralOf(sub3(target, p.position), axis);
          if (norm3(delta) <= .8) break;
          const keys = arrowSolve(lateralOf(cam.right, axis), lateralOf(cam.up, axis), delta);
          if (!keys) throw Error('The microscope plane could not steer across the drill shaft');
          for (const [mm, negative, positive] of [[keys.right, 'ArrowLeft', 'ArrowRight'], [keys.up, 'ArrowDown', 'ArrowUp']]) {
            if (Math.abs(mm) >= .3) await holdKey(mm < 0 ? negative : positive, remaining(Math.min(4000, Math.abs(mm) * 200)));
          }
          p = await freshPose('right', remaining(2400));
          if (!p?.inserted || p.contact) throw Error('The drill met an obstruction on the lateral approach');
        }
        const at = await episode(), hand = at?.newest?.right, ray = shaft(hand.quaternion);
        const [hit] = await probe([hand.position], ray);
        if (!isBoneSurface(hit) || !(hit.distance >= 1 && hit.distance <= 30)) throw Error('The accepted drill shaft did not point at exposed bone');
        attempt.aligned = {position: hand.position, ray, revision: at.newest.revision, hit};
        if (exchangeRefusal && attempt.pointed?.bring) exchangeRefusal.recovery = {status: 'recovered by pointing'};
      });
      await phase('hard-impact', null, async () => {
        const aligned = attempt.aligned;
        const bone = aligned.position.map((x, i) => x + aligned.ray[i] * aligned.hit.distance);
        const impact = attempt.impact = {start: await now()};
        await key('KeyW', true);
        try {
          await wait(async () => {
            const state = await js(`(() => {
              const run = globalThis.__resectionlabEpisode;
              if (run?.id !== ${q(attempt.episodeId)}) return null;
              const sent = run.log.sent.find(row => row.slot === 'right' && row.inputAt >= ${q(impact.start)} &&
                row.goal?.kind === 'steer' && !row.goal.apply && row.seq !== null);
              return {seq: sent?.seq ?? null, effect: run.effectOf(sent?.seq ?? null) ?? null,
                revision: run.poses.newest?.quantum, hand: run.poses.newest?.slots.right};
            })()`);
            const p = state?.hand;
            if (!p?.inserted || p.active || p.instrument !== 'cranial_drill' || state.revision <= aligned.revision) return false;
            const distanceMm = norm3(sub3(p.position, bone));
            const travelMm = dot3(sub3(p.position, aligned.position), aligned.ray);
            if (p.contact && distanceMm <= 4 && travelMm >= .25) impact.touch = {revision: state.revision, position: p.position, distanceMm, travelMm};
            const exactHand = state.revision === state.effect?.revision ? p : undefined;
            const contact = boneStop(aligned, state.effect, exactHand);
            if (!contact) return false;
            impact.forceLimit = {seq: state.seq, revision: state.effect.revision, hand: state.effect.acceptedHand ?? exactHand, boneContact: contact};
            return true;
          }, 'the unpowered drill force limit on the probed bone approach', remaining(10000));
        } catch (error) {
          // Finish the drill workload after a generic stop too. It cannot satisfy the force-limit gate.
          if (!impact.touch) throw error;
          impact.stopError = String(error.message ?? error).split('\n')[0];
        } finally { impact.end = await now(); }
      });
      await phase('drill', null, async () => {
        const drill = attempt.drill = {start: await now()};
        // W is still held at the stop. Space powers the ordinary drill feed on the same shaft line.
        try {
          await key('Space', true);
          await sleep(remaining(2200));
          drill.effect = await effectText('right');
        } finally { drill.end = await now(); await releaseAll(); }
      });
      await holdKey('KeyS', remaining(1200));
      // The drilled bore as drawn (B1: the margins of the opening), outside the timed feed.
      if (shot) { const row = await shot('mixed-drill-bore').catch(() => null); attempt.boreStill = row?.field ?? null; }
    } catch (error) {
      attempt.error = String(error.message ?? error).split('\n')[0];
      if (error instanceof SessionOver) throw error;
    } finally {
      await releaseAll();
      note('bone exercise', attempt.error ?? 'unpowered contact and powered feed sent');
    }
  };
  const stepI = async (spec, cycleIndex = 1) => {
    const result = {};
    await phase('pause', 'i', async () => {
      await releaseAll();
      const t0 = await now();
      // Every cycle pauses with the K key (trusted) and resumes with it too, except after the visit to Anatomy (the one-time leave), which resumes by its button.
      const viaKey = true;
      out.pauseKeys = (out.pauseKeys ?? 0) + 1;
      if (viaKey) { await mouse('mouseMoved', 5, size[1] - 5); await holdKey('KeyK', 60); out.pauseKey = true; } else await press('Pause');
      await wait(async () => (await ui())?.run === 'paused' && (await episode())?.paused === true, 'engine paused event', 20000);
      result.pausedMs = (await now()) - t0;
      const p0 = await episode();
      if (!leftOnce) {
        leftOnce = true;
        await harvest('before leaving');
        await press('3D workspace');
        await delay_(2500);
        result.leftTab = !(await js('!!document.querySelector("[aria-label=\\"Sandbox controls\\"]")'));
        await press('Sandbox');
        await wait(async () => (await ui())?.run === 'paused', 'back in the Sandbox, paused', 30000);
        result.returnedText = (await ui())?.text;
        result.leftAndReturned = result.leftTab;
      } else await sleep_(spec.pauseS * 1000);
      const p1 = await episode();
      result.frozen = !!p0?.newest && !!p1?.newest && p0.newest.simulatedS === p1.newest.simulatedS;
      const t1 = await now();
      if (viaKey && !result.leftAndReturned) await holdKey('KeyK', 60); else await press('Resume');
      await wait(async () => (await ui())?.run === 'running' && (await episode())?.paused === false, 'engine resumed', 30000);
      result.resumedMs = (await now()) - t1;
    }, {excluded: true});
    if (result.leftAndReturned) out.leftAndReturned = true;
    record('i', result.frozen !== false && !!result.resumedMs, result.frozen === false ? 'the clock moved while paused' : null);
    out.pause = result;
    return result;
  };
  const sleep_ = async ms => { await delay_(ms); };
  const stepJ = async name => {
    const result = {name};
    await phase('reset', 'j', async () => {
      await releaseAll();
      await harvest('before reset ' + name);
      const before = await episode(), rows = ipcRows().filter(r => r.command === 'resetPractice').length;
      const t0 = await now();
      await press('Reset');
      result.asked = await js(`/Reset discards everything done in this Sandbox session\\./.test(document.querySelector('[aria-label="Sandbox controls"]')?.innerText??'')`);
      await press('Confirm reset');
      await wait(() => ipcRows().filter(r => r.command === 'resetPractice').length > rows, 'reset reply', 120000);
      await wait(async () => { const u = await ui(), e = await episode(); return u?.run === 'running' && e?.id && e.id !== before.id && !!e.newest; }, 'running again after the reset', 180000);
      result.runningMs = (await now()) - t0;
      await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")'), 'viewer settled after the reset', 120000);
      result.settledMs = (await now()) - t0;
      const reply = ipcRows().filter(r => r.command === 'resetPractice').at(-1);
      result.replyStateId = reply?.stateId ?? null;
      result.baselineStateId = ipcRows().find(r => r.command === 'resumeSavedState')?.stateId ?? null;
    }, {excluded: true});
    const view = await viewDigest('after reset ' + name);
    result.clockS = view?.clockS ?? (await ui())?.clock ?? null;
    resetViews.push({name, view, result});
    out.resets.push(result);
    resetCount++;
    siteState.A0 = null; siteState.cal = null;
    record('j', !!result.runningMs, null);
    return result;
  };

  // ---- ten warmed resets (--reset-cycles N): the same short scripted cut (step b) before each Reset, every process measured after each one ----
  // Sampling every process synchronously stopped the Electron relay
  // (including install credits) for the full duration of each sample.
  const footprint = require('node:util').promisify(require('node:child_process').execFile);
  const footprintMiB = async pid => {
    try {
      const {stdout: text} = await footprint('/usr/bin/footprint', ['-p', String(pid)], {encoding: 'utf8', timeout: 30000});
      const m = /Footprint:\s*([\d.]+)\s*(KB|MB|GB)/.exec(text);
      return m ? Number(m[1]) * ({KB: 1 / 1024, MB: 1, GB: 1024}[m[2]]) : null;
    } catch { return null; }
  };
  const processFootprints = async () => {
    const p = ctx.processes?.() ?? {app: [], sidecar: []}, byType = {};
    const add = async (type, pid) => { const v = await footprintMiB(pid); if (v !== null) byType[type] = (byType[type] ?? 0) + v; };
    for (const proc of p.app) await add(proc.type === 'Tab' ? 'renderer' : proc.type === 'GPU' ? 'gpu' : proc.type === 'Browser' ? 'main' : proc.type.toLowerCase(), proc.pid);
    for (const pid of p.sidecar) await add('sidecar', pid);
    const rounded = Object.fromEntries(Object.entries(byType).map(([k, v]) => [k, Math.round(v * 10) / 10]));
    return {...rounded, sumMiB: Math.round(Object.values(byType).reduce((a, v) => a + v, 0) * 10) / 10};
  };
  // Physical footprint (macOS `footprint`, the owner's gate: app plus engine) of every process, at the start, every 30 s and at the end.
  out.footprints = [];
  let sampling = Promise.resolve();
  const sampleFootprint = () => {
    const at = Date.now();
    sampling = sampling.then(async () => {
      try { out.footprints.push({at, ...await processFootprints()}); } catch { /* the measure is optional */ }
    });
    return sampling;
  };
  const resetCycles = async count => {
    const spec = programme[0];
    out.resetCycles = [];
    await takeHand('right');
    siteState.A0 = await pose('right');
    for (let i = 0; i <= count; i++) {          // cycle 0 is the warm-up: its growth is not counted
      guard();
      const row = {cycle: i, warmUp: i === 0};
      try {
        await stepB(spec);
        row.removedBefore = (await js('window.__episodeHarness.lastDrawnFrame?.removal??null'));
        const r = await stepJ('reset ' + (i + 1));
        siteState.A0 = await pose('right');
        Object.assign(row, {resetToRunningMs: r.runningMs, resetToVisibleMs: r.settledMs});
        const view = out.persistenceViews.at(-1);
        row.afterReset = {removedCells: view?.removedCells ?? null, removedSubSamples: view?.removedSubSamples ?? null, holds: view?.holds ?? null,
          baselineDigest: view?.native?.baselineDigest ?? null, digest: view?.native?.digest ?? null};
      } catch (error) { if (error instanceof SessionOver) throw error; row.error = String(error.message ?? error).split('\n')[0]; await recoverState(); }
      await delay_(2500);
      await sampling;
      row.footprint = await processFootprints();
      row.workingSet = appMetrics();
      row.retained = await retained();
      // Snapshotting forces collection. Only a separate diagnostic run may do this.
      if (ctx.heapSnapshot && (i === 0 || i === count)) {
        out.heapDiagnostics = true;
        out.indicative = true;
        await ctx.heapSnapshot(i);
      }
      out.resetCycles.push(row);
      note('reset-cycle', i, row.error ?? `visible ${Math.round(row.resetToVisibleMs)} ms, footprint ${row.footprint.sumMiB} MiB`);
      persist(out);
    }
  };

  // ---- run ----
  let consecutiveErrors = 0;
  const recoverState = async () => { await releaseAll(); try { if ((await ui())?.run === 'paused') { await press('Resume'); await wait(async () => (await ui())?.run === 'running', 'running after recovery', 30000); } } catch { /* the next step reports it */ } };
  const latency = process.env.RESSECTIONLAB_EPISODE_LATENCY === '1';
  try {
    await js(`(${installSessionRecorder.toString()})(${latency}, (run, latency) => (${summarizeEpisode})(run, latency, ${!!ctx.mixed}))`);
    if (ctx.mixed) await js(`(() => {
      const records = window.__sandboxSession.blood = Object.create(null);
      const observe = ${observeBleeding};
      document.addEventListener('surgical-accepted-field', e => observe(records, e.detail.view, performance.now()));
    })()`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    const clock = await alignRendererClock(js);
    await js(`window.__episodeHarness.clock=${q(clock)}`);
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    // The controls can say running before the episode receives started.
    // Wait for the first accepted pose to identify native reliably. Only
    // the action verifier uses practicePerformance for findCompletion.
    // EpisodeResponseMeter continues to record every frame and fence.
    native = await js(`globalThis.__resectionlabEpisode.log.started.engine==='native'`);
    if (native) await js('window.practicePerformance.active=false');
    if (native && ctx.traceDirectory) {
      const {SessionTrace} = require('./sandbox-session-trace.cjs');
      pages = new SessionTrace(ctx.traceDirectory, js, ctx.relay);
      // A failed background page rejects the ordered chain. Harvest awaits it.
      pageTimer = setInterval(() => pages.write().catch(() => {}), 2000);
    }
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay_(1500);
    out.environmentStart = environment();
    const startSwap = out.environmentStart.swap?.usedMiB, startLoad = out.environmentStart.loadAverage[0];
    out.indicative = (Number.isFinite(startSwap) && startSwap > 2048) || startLoad > 4;
    resetBaseline = await viewDigest('baseline');
    out.baselineView = out.persistenceViews.find(v => v.label === 'baseline') ?? null;
    // The cutter's id and tray name come from the start state, not from a list.
    await takeHand('right');
    cutterId.value = (await pose('right'))?.instrument;
    SESSION_TOOLS[cutterId.value] ??= await js(`document.querySelector('[aria-label="Right tools"] button[aria-pressed="true"]')?.getAttribute('aria-label')??null`);
    start.wall = Date.now(); start.t = await now();
    out.startedAt = start.t;
    sinceStartOrReset = Date.now();
    await sampleMemory();
    await handsNow('session start');
    sampleFootprint();
    let ticks = 0;
    const timer = setInterval(() => { sampleMemory().catch(() => {}); if (++ticks % 6 === 0) sampleFootprint(); }, 5000);
    try {
      if (ctx.resetCycles > 0) await resetCycles(ctx.resetCycles);
      else for (let c = 0; c < programme.length; c++) {
        const spec = programme[c];
        out.cycles.push({index: c, startedAt: await now()});
        const views = {};
        let formed = null;
        const run = async (id, fn) => {
          if (!wanted(id)) return null;
          guard();
          try { const r = await fn(); consecutiveErrors = 0; persist(out); return r; }
          catch (error) {
            if (error instanceof SessionOver) throw error;
            consecutiveErrors++;
            record(id, false, String(error.message ?? error).split('\n')[0].slice(0, 200));
            await recoverState();
            if (consecutiveErrors >= 4) throw Error('Four steps in a row failed: ' + String(error.message ?? error).split('\n')[0]);
            return null;
          }
        };
        // The Resets of the session (live-scenario.resetPlan): two in a row at about 45 % and one more at about 85 % of the duration (one at 60 % under
        // 180 s). A Reset is taken at the first step boundary after its time, never between f and g (the A to B to A block).
        const resets = async () => {
          if (!wanted('j')) return;
          for (;;) {
            const elapsed = (Date.now() - start.wall) / 1000;
            if (!scenarioLib.resetsDue(durationS, elapsed, resetCount)) return;
            await run('j', () => stepJ('reset ' + (resetCount + 1)));
            sinceStartOrReset = Date.now();
            grip.on = false; await key('KeyG', false).catch(() => {});
            // The prepared field is back and the cutter is at its standoff again: that pose is site A for what is left of the cycle.
            siteState.A0 = await pose('right');
            if (out.resets.length <= (out.resetsTaken ?? 0)) return;   // a Reset that failed is not retried in a loop
            out.resetsTaken = out.resets.length;
          }
        };
        await resets();
        await run('a', () => stepA(spec));
        // --steps m (development aid, never part of the programme): free moves of the right hand away from tissue, for the fixed path of a move.
        if (stepFilter?.includes('m')) await run('m', () => stepM());
        // --steps o (unit B1): the skull opening on the intact head with the ordinary controls (sandbox-opening.cjs), once.
        if (stepFilter?.includes('o') && c === 0) await run('o', () => require('./sandbox-opening.cjs').opening({js, q, key, holdKey, releaseAll, mouse, now, pose,
          freshPose, camera, pixelOf, surfaceAt, trayExchange, takeHand, bringAt, card, note, phase, sleep, out, shaft, shot}, ctx.opening));
        if (stepFilter?.includes('o')) break;   // the opening is one programme: the session ends after it
        if (!siteState.A0) { siteState.A0 = await pose('right'); out.sites.push({cycle: c, A0: {position: siteState.A0?.position, quaternion: siteState.A0?.quaternion}}); }
        let ref = siteState.A0;
        // No Reset between b and f: what a, b, c, d and e did at A is what the revisit reads back (removal, hold, liquid), and a Reset taken there
        // would leave the persistence rows nothing to measure. A due Reset waits for the end of the A to B to A block (December 14: it was after
        // b, c, d and e as well).
        await run('b', () => stepB(spec));
        ref = siteState.A0;
        formed = await run('c', () => stepC(spec));
        ref = siteState.A0;
        await run('d', () => stepD(spec, formed));
        ref = siteState.A0;
        await run('e', () => stepE(spec));
        ref = siteState.A0;
        views.leave = await viewDigest('leaving-A').catch(() => null);
        await run('f', () => stepF(spec, ref));
        await run('g', () => stepG(spec, ref, views));
        await resets();
        if (wanted('x')) await run('x', () => stepX());
        if (ctx.mixed && native && c < 2 && !out.mixedBleeding?.some(t => t.after?.bledMm3 > t.before?.bledMm3))
          await stepBleeding();
        await run('h', () => stepH(spec));
        await run('i', () => stepI(spec, c));
        if (ctx.mixed && c < 2 && !out.mixedAttempt?.drill) {
          if (out.mixedAttempt) (out.failedApproaches ??= []).push(out.mixedAttempt);
          await stepBone();
        }
        await resets();
        persist(out);
        persistenceCycles.push(views);
        out.cycles.at(-1).endedAt = await now();
        persist(out);
      }
    } catch (error) {
      if (!(error instanceof SessionOver)) { out.error = String(error.stack ?? error); }
    } finally { clearInterval(timer); await releaseAll(); }
  } catch (error) { out.error = String(error.stack ?? error); }
  // ---- the end: records, aggregation, gates ----
  try {
    await releaseAll();
    out.end = {at: await now(), wallS: (Date.now() - start.wall) / 1000};
    await contactStill('end');
    if (ctx.mixed) out.nativeBleeding = await js('window.__sandboxSession.blood');
    await sampleMemory().catch(() => {});
    out.environmentEnd = environment();
    await sampleFootprint();
    // Key-up can post a final goal and cancellation. Keep the native meter alive until their
    // outcomes drain. Frame collection still stops when this run finishes.
    const drain = await js(`(()=>{const run=globalThis.__resectionlabEpisode;
      if(!run?.meter.native)return false;
      window.__sandboxSession.ending=run;return true;})()`);
    if (!drain) await harvest('end');
    // End the session cleanly (G4d): the last episode is stopped through its own run (not paused first: `live_tick_profile.py --recorded` refuses a trace that holds a pauseEpisode command), so its terminal summary (with the control trace and
    // the publication profile when RESECTIONLAB_EPISODE_CONTROL_TRACE / _PUBLICATION_PROFILE are set) reaches the page and live.json before the sidecar is shut down.
    const lastRun = await episode().catch(() => null);
    out.stop = {episodeId: lastRun?.id ?? null, clean: false, error: null};
    if (lastRun?.id) {
      try {
        if (drain) {
          await js(`void globalThis.__resectionlabEndSession('Sandbox session ended by the harness').then(
            ()=>{window.__sandboxSession.endpoint='ready'},err=>{window.__sandboxSession.endpoint=String(err)})`);
        } else await js(`globalThis.__resectionlabEpisode?.stop('Sandbox session ended by the harness')`);
        await wait(() => js(`window.__episodeHarness.ends.some(e=>e.episodeId===${q(lastRun.id)})`), 'episode end', 90000);
        if (drain) {
          await wait(() => js('!!window.__sandboxSession.endpoint'), 'episode endpoint', 90000);
          const endpoint = await js('window.__sandboxSession.endpoint');
          if (endpoint !== 'ready') throw new Error(endpoint);
        }
        out.stop.clean = await js(`(()=>{const e=window.__episodeHarness.ends.find(e=>e.episodeId===${q(lastRun.id)});return !!e&&!e.failure&&e.summary?.status==='stopped'})()`);
      } catch (error) { out.stop.error = String(error.message ?? error).split('\n')[0]; }
    }
    clearInterval(pageTimer);
    if (drain) await harvest('end');
    out.ends = await js('window.__episodeHarness.ends').catch(() => []);
    const trace = await js(`(()=>{const s=window.__sandboxSession;return {fences:s.fences,stale:s.stale,held:s.held,poseHolds:s.poseHolds,poses:s.poses,loops:s.loops,longTasks:window.__episodeHarness.longTasks}})()`);
    let archived;
    if (pages) {
      const {EpisodeResponseMeter} = await import('../src/surgical-episode.ts');
      archived = await pages.read(EpisodeResponseMeter, (run, timing) => summarizeEpisode(run, timing, ctx.mixed), latency);
      episodes = archived.episodes;
      for (const [name, rows] of Object.entries(archived.trace)) trace[name] = rows.concat(trace[name]);
    }
    const sessionEpisodes = [...episodes.values()];
    const rows = sessionInputRows(sessionEpisodes);
    const poses = trace.poses.map(([at, episode, quantum, simulatedS, lagS]) => ({at, episode, quantum, simulatedS, lagS}));
    const rates = sessionEpisodes.flatMap(e => e.rates);
    const data = {poses, fences: trace.fences, longTasks: trace.longTasks, stale: trace.stale, rates, inputs: rows};
    const t0 = out.startedAt ?? 0, t1 = out.end.at, excluded = out.excluded;
    const phaseOf = range => { const names = [...new Set(out.phases.map(p => p.phase))]; let best = null, bestMs = 0;
      for (const name of names) { const ms = out.phases.filter(p => p.phase === name).reduce((a, p) => a + Math.max(0, Math.min(p.end, range[1]) - Math.max(p.start, range[0])), 0); if (ms > bestMs) { best = name; bestMs = ms; } } return best; };
    out.windows = metricsLib.sessionWindows(data, t0, t1, excluded, phaseOf);
    // The persistence views (phase `probe`) fork the engine: the windows they fall in are marked so the summary can show the gates with and without them.
    const probeRanges = out.phases.filter(p => p.phase === 'probe' && p.start >= t0).map(p => [p.start, p.end]);
    for (const w of out.windows) { const a = t0 + w.start, b = t0 + w.end; w.probe = probeRanges.some(([x, y]) => x < b && y > a); }
    out.probeRanges = probeRanges.map(([a, b]) => [Math.round(a - t0), Math.round(b - t0)]);
    out.phaseMetrics = metricsLib.sessionPhaseMetrics(data, out.phases.filter(p => p.start >= t0), excluded);
    out.thirds = metricsLib.sessionThirds(data, t0, t1, excluded);
    out.total = metricsLib.sessionRangeMetrics(data, [[t0, t1]], excluded);
    // The gate counts stale frames by the meter's own rule (a frame flagged stale, or one waiting on a newer field published more than a frame earlier).
    out.total.staleFrames = sessionEpisodes.reduce((a, e) => a + (e.meter?.staleGeometry?.frames ?? 0), 0);
    out.total.staleOf = sessionEpisodes.reduce((a, e) => a + (e.meter?.staleGeometry?.of ?? 0), 0);
    // A4: the presentation rule's holds (VolumeRenderer.releaseHeldPoses): fenced frames that kept both pose and geometry at an older tick while a newer
    // POSE waited for its geometry, and how long each released POSE waited.
    { const waits = (trace.poseHolds ?? []).map(r => r[3]).filter(Number.isFinite).sort((a, b) => a - b), q = p => waits.length ? waits[Math.min(waits.length - 1, Math.ceil(p * waits.length) - 1)] : null;
      out.total.poseHold = {frames: (trace.held ?? []).length, of: trace.fences.length, released: waits.length, heldMs: {p50: q(.5), p95: q(.95), max: q(1)}}; }
    out.backlog = metricsLib.backlogTrend(out.windows);
    out.memorySamples = memory;
    out.memory = metricsLib.memorySlopes(memory, t0);
    out.accounting = sessionAccounting(rows);
    // A4: the accounting by first visible response (the owner's gate); `accounting` keeps A3's tip-in-view classification.
    if (rows.some(row => row.firstVisibleClassification !== undefined))
      out.firstVisibleAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.firstVisibleClassification ?? row.classification,
        evidence: row.firstVisibleEvidence ?? row.evidence, ms: row.firstVisibleMs ?? null})));
    if (rows.some(row => row.fieldOrCardClassification !== undefined))
      out.fieldOrCardAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.fieldOrCardClassification ?? row.classification,
        evidence: row.fieldOrCardEvidence ?? row.evidence, ms: row.fieldOrCardMs ?? null})));
    if (rows.some(row => row.responseClassification !== undefined))
      out.responseAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.responseClassification ?? row.classification,
        evidence: row.responseEvidence ?? row.evidence, ms: row.responseMs ?? null})));
    out.inputKinds = out.accounting.kinds;
    out.engineReports = sessionEpisodes.map(e => ({episodeId: e.episodeId, label: e.label, sent: e.sent, poses: e.poses, behindPoses: e.behindPoses, meter: {inputs: e.meter.inputs, measured: e.meter.measured, staleGeometry: e.meter.staleGeometry, displayFps: e.meter.displayFps, tickRate: e.meter.tickRate, simulatedOverWall: e.meter.simulatedOverWall}, summarizeMs: e.summarizeMs}));
    out.trace = {poses: poses.length, fences: trace.fences.length, stale: trace.stale.length, longTasks: trace.longTasks.length, rates: rates.length, inputs: rows.length};
    out.rawTrace = {...trace, rates, inputs: rows};
    if (latency) {
      const {native, ...tasks} = await js(`(()=>{const h=window.__episodeHarness;
        return {native:window.__sandboxSession.native,work:window.__sandboxSession.work,clock:h.clock,bands:h.bandTasks,render:h.renderTasks,stages:h.fieldStages}})()`);
      if (archived) {
        for (const [name, rows] of Object.entries(archived.tasks)) tasks[name] = rows.concat(tasks[name] ?? []);
      }
      out.rawTrace.latency = {...tasks, episodes: sessionEpisodes.map(e => ({episodeId:e.episodeId, ...e.latency,
        native:archived ? e.latency.native.concat(native[e.episodeId] ?? []) : native[e.episodeId] ?? e.latency?.native,
        tail:out.ends.find(end => end.episodeId === e.episodeId)?.summary?.nativeLatency}))};
      // Per-frame writer rows belong to the raw trace, not a second copy in the summary.
      for (const end of out.ends) if (end.summary?.nativeLatency?.pipe) {
        const {pipe, ...rest} = end.summary.nativeLatency;
        end.summary.nativeLatency = {...rest, pipeFrames: pipe.length};
      }
    }
    // persistence
    const toDigest = view => view && {removed: view.removed, removedSubSamples: view.removedSubSamples, holds: view.holds, fluidMm3: view.fluidMm3, clockS: view.clockS, stateId: view.stateId, native: view.native ? {digest: view.native.digest, baselineDigest: view.native.baselineDigest} : null};
    const rowsPerCycle = persistenceCycles.map(v => scenarioLib.evaluatePersistence({leave: v.leave && toDigest(v.leave), back: v.back && toDigest(v.back), after: v.after && toDigest(v.after)})
      .filter(row => row.id !== 'persistence-reset'));
    const resetRows = scenarioLib.evaluatePersistence({baseline: resetBaseline && toDigest(resetBaseline), resets: out.resets.map(r => ({name: r.name, replyStateId: r.replyStateId, baselineStateId: r.baselineStateId, clockS: r.clockS,
        view: toDigest(resetViews.find(x => x.name === r.name)?.view) ?? {removed: [], holds: {}}}))}).filter(r => r.id === 'persistence-reset');
    out.persistence = scenarioLib.combinePersistence(rowsPerCycle, resetRows);
    out.steps = finalizeSteps(sessionEpisodes);
    out.programme = {steps: out.steps, holdKind: out.holdKind ?? null, resets: out.resets.length, resetsRequired: wanted('j') ? scenarioLib.resetPlan(durationS).length : 0,
      leftAndReturned: !!out.leftAndReturned, revisit: !!out.steps.g?.okCount, requestedSteps: stepFilter};
    out.completed = !out.error && out.end.wallS >= durationS - 2;
    out.gates = scenarioLib.evaluateSessionGates({requestedS: durationS, completed: out.completed, error: out.error, programme: out.programme, total: out.total, windows: out.windows,
      backlog: out.backlog, memory: out.memory, accounting: out.accounting, firstVisibleAccounting: out.firstVisibleAccounting, fieldOrCardAccounting: out.fieldOrCardAccounting, responseAccounting: out.responseAccounting, persistence: out.persistence});
    const totalNoProbe = metricsLib.sessionRangeMetrics(data, [[t0, t1]], excluded.concat(probeRanges));
    totalNoProbe.staleFrames = out.total.staleFrames; totalNoProbe.staleOf = out.total.staleOf;
    out.gatesWithoutProbe = scenarioLib.evaluateSessionGates({requestedS: durationS, completed: out.completed, error: out.error, programme: out.programme, total: totalNoProbe,
      windows: out.windows.filter(w => !w.probe), backlog: metricsLib.backlogTrend(out.windows.filter(w => !w.probe)), memory: out.memory,
      accounting: out.accounting, firstVisibleAccounting: out.firstVisibleAccounting, fieldOrCardAccounting: out.fieldOrCardAccounting, responseAccounting: out.responseAccounting, persistence: out.persistence});
    if (ctx.mixed) {
      const mixed = out.mixedCoverage = mixedSessionCoverage(out.mixedAttempt, sessionEpisodes, out.mixedFluid, out.mixedBleeding);
      const {hardImpact, drill, liquid, bleeding} = mixed, note = out.mixedAttempt?.error ?? out.mixedAttempt?.impact?.stopError ?? (!out.mixedAttempt ? 'Bone exercise was not reached' : '');
      const extra = [
        {id: 'mixed-impact', gate: 'Unpowered drill impact at the bone surface', status: hardImpact.status, target: 'native force limit at the probed bone',
          measured: `${hardImpact.stopRows} force-limit rows${hardImpact.boneContact ? `, ${hardImpact.boneContact.distanceMm.toFixed(2)} mm from the probed bone` : ''}`, note},
        {id: 'mixed-drill', gate: 'Powered drill feed on the bone approach', status: drill.status, target: 'rotary removal after the unpowered bone contact',
          measured: `${drill.subSamples} sub-samples / ${drill.cells} cells across ${drill.rotaryRows} rotary rows`, note: note || drill.noRemovalReasons.join(', ')},
        {id: 'mixed-liquid', gate: 'Real irrigation and aspiration', status: liquid.status, target: 'positive native irrigation and Frazier aspiration in the same cycle',
          measured: liquid.pairs.map(pair => `cycle ${pair.cycle}: ${pair.irrigatedMm3.toFixed(3)} mm³ in / ${pair.aspiratedMm3.toFixed(3)} mm³ out`).join(', ') || 'no fluid pair'},
        {id: 'mixed-bleeding', gate: 'Bleeding after scissors closure', status: bleeding.status, target: 'new native vessel injury, open wound and positive bled volume',
          // The keys are the app's; the target is not: a scene-chosen vessel lies under cover where a user cannot see it.
          measured: bleeding.evidence ? `${bleeding.evidence.bledMm3.toFixed(3)} mm³ from wound ${bleeding.evidence.wound.id}` +
            (bleeding.evidence.targetSource === 'scene' ? ' (target chosen from the scene vessel table, which a user cannot see)' : '') : 'no matched bleeding event',
          note: out.mixedBleeding?.at(-1)?.error},
      ];
      out.gates.push(...extra);
      out.gatesWithoutProbe.push(...extra);
    }
    out.gateLines = scenarioLib.sessionGateText(out.gates);
    out.probeWindows = out.windows.filter(w => w.probe).length;
  } catch (error) { out.error ??= 'aggregation failed: ' + String(error.stack ?? error); out.completed = false; }
  finally {
    clearInterval(pageTimer);
    if (pages) { await pages.pending.catch(() => {}); pages.close(); }
  }
  return out;
}

module.exports = {summarizeEpisode,sandbox,sandboxUsability,sandboxBring,sandboxAccess,sandboxSession,installScript:install,installSessionRecorder,run,episodeCoverage,cutRevisitCoverage,classifyEpisodeInputs,reversePressMs,
  sessionInputRows,sessionAccounting,mixedSessionCoverage,wetTarget,nearbyVesselSamples,observeBleeding,arrowSolve,arrowFor,solve3};
