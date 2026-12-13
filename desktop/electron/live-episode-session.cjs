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
  ArrowRight: ['ArrowRight', 39], ArrowUp: ['ArrowUp', 38], ArrowDown: ['ArrowDown', 40]};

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
  document.addEventListener('anatomy-frame',e=>{const run=globalThis.__resectionlabEpisode,d=e.detail,eng=d.engineFrame;
    if(!run||run.finished||!eng)return;
    const pose=/^episode:([^:]+):/.exec(eng.poseStateId??'');
    if(pose?.[1]!==run.id)return;
    for(const row of d.sourceAsync??[])h.bandTasks.push(row);
    if(d.cpuMs>=8)h.renderTasks.push({at:d.at,ms:d.cpuMs,revision:eng.poseRevision,...d.renderStages,
      labelUploads:d.labelUploads,resources:d.resources,displayWork:d.displayWork,surgicalAppearance:d.surgicalAppearance});
    h.resources={gpu:d.resources,estimatedAllocation:d.estimatedAllocation};
    const m=/^episode:[^:]+:(\\d+)(?::\\d+)?$/.exec(eng.settledStateId??'');
    run.meter.frame(d.serial,{episodeId:pose[1],at:d.submittedAt,poseAdmittedAt:d.episodePoseAdmittedAt,frameStartedAt:d.at,poseRevision:eng.poseRevision??-1,
      fieldRevision:m?Number(m[1]):eng.settledStateId?0:null,wallRevision:d.episodeWall?.wallRevision,geometryStale:d.episodeGeometryStale,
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

const classes = ['applied', 'superseded', 'cancelled', 'refused', 'no-effect-by-law', 'unexplained'];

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

module.exports = {run,episodeCoverage,cutRevisitCoverage,classifyEpisodeInputs,reversePressMs};
