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
  ArrowRight: ['ArrowRight', 39], ArrowUp: ['ArrowUp', 38], ArrowDown: ['ArrowDown', 40], Tab: ['Tab', 9], KeyX: ['x', 88], ShiftLeft: ['Shift', 16]};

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
    return {id:r.id,paused:r.paused,poses:r.log.poses.length,sent:r.log.sent.filter(s=>s.command==='setGoal').length,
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
    out.start = {ui: start, episodeId: startEpisode.id, removal: startRemoval, right: startEpisode.newest?.right, left: startEpisode.newest?.left};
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
    const goalsSince = at => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?r.log.sent.filter(s=>s.at>=${at}&&s.command==='setGoal'&&s.slot).map(s=>({slot:s.slot,kind:s.goal.kind,instrument:s.goal.instrument??null,hasPath:!!(s.goal.path||s.goal.pose),refused:!!s.refused,refusal:s.refusalReason??null})):[]})()`);
    const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass}))`);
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
      const graspAt = await now();
      await press('Tumor forceps');
      await wait(async () => (await pose('left'))?.instrument === 'tumor_forceps', 'tumor forceps exchanged into the left hand from the tray', 60000);
      await holdKey('KeyW', 2500);
      await delay(600);
      await holdKey('KeyG', 120);
      await wait(async () => (await goalEnds(graspAt)).some(g => g.slot === 'left' && g.goal === 'grasp'), 'grasp goal ended', 20000);
      await delay(800);
      const grasped = await pose('left'), graspSent = (await goalsSince(graspAt)).find(g => g.kind === 'grasp');
      const graspEnd = (await goalEnds(graspAt)).find(g => g.goal === 'grasp');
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
  out.passed = !out.error && Object.values(out.checks).every(Boolean);
  return out;
}

module.exports = {sandbox,installScript:install,run,episodeCoverage,cutRevisitCoverage,classifyEpisodeInputs,reversePressMs};
