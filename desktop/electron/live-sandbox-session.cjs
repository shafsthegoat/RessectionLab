'use strict';
// The timed --session programme of the hidden Sandbox harness, judged against the frame, input and memory gates.

const {loadavg} = require('node:os');
const {shaft} = require('./live-scenario.cjs');
const {operatorInputClocks, archivedRemoval, stepRemovals, sessionInputRows, sessionAccounting, isBoneSurface, boneStop, wetTarget, nearbyVesselSamples, observeBleeding, mixedSessionCoverage} = require('./live-session-accounting.cjs');
const {summarizeEpisode, installSessionRecorder} = require('./live-session-page.cjs');
const {delay: delay_, keyCodes, SESSION_TOOLS, arrowFor, sub3, dot3, norm3, lateralOf, fieldCamera, pixelOf: projectPixel, workingPixel, SessionOver, arrowSolve, solve3} = require('./live-session-tools.cjs');
const {alignRendererClock} = require('./practice-performance-evidence.cjs');
const {cardStop, stopsAt} = require('./live-card-stop.cjs');
const {footprintRow, footprintRounds, processLedger} = require('./session-footprint.cjs');

async function sandboxSession(ctx) {
  // R2: the contact steps of the mixed programme (held steers, loaded cutting), only with the harness's --contact-steps.
  const contactSteps = !!ctx.mixed && process.argv.includes('--contact-steps');
  // One continuous operation instead of the cycles (`operation` below), without a Reset, a scene-chosen vessel or bone.
  const operation = process.argv.includes('--operation');
  if (operation && (ctx.mixed || ctx.steps || ctx.resetCycles > 0)) throw Error('--operation is a programme of its own: not with --mixed-session, --steps or --reset-cycles');
  // Three kinds of run with the same steps and inputs, named in the summary (`runKind`). `verification` looks for its places in the drawn view
  // (`visiblePlace`), keeps stills and checks: seconds of ray picks and captures on the page, during which the picture stands still. `--places-from FILE`
  // (that run's live.json) points at the same places again and leaves all of that out, so the page does only the operator's work and the driver's reads of
  // the hand cards and poses: `film` with --record or RESECTIONLAB_NATIVE_RECORD_DIR, otherwise `timed`, the only one whose times count.
  const placesFrom = operation && process.argv.includes('--places-from') ? process.argv[process.argv.indexOf('--places-from') + 1] : null;
  if (!placesFrom && process.argv.includes('--places-from')) throw Error('--places-from FILE goes with --operation');
  if (operation && !placesFrom && process.argv.includes('--record')) throw Error('film the operation with --places-from VERIFICATION_RUN/live.json: the checks of a verification run stop the picture');
  // `--retractor leaned|upright`: which of two ways the retractor is placed (`WAYS`), and the cutter's working space read from its card at two places before, under and after the hold.
  // Without it the operation is the leaned way with no such reading.
  const retractor = process.argv.includes('--retractor') ? process.argv[process.argv.indexOf('--retractor') + 1] : null;
  // `--retractor none` with --target is the baseline of the two: the same operation with the left hand empty. The hold and its release are pauses as long as they took (26 and 12 s), the readings and attempts stay, and
  // the cuts of the loaded step are made with nothing held: twelve, as many as either way made in its film, at the places the same rule finds in the picture as it stands.
  const unheld = retractor === 'none', UNHELD = {cuts: 12, holdS: 26, releaseS: 12, when: {'before the retractor': 'nothing held, first attempt', 'under the hold': 'nothing held, second attempt', 'after the loaded cuts': 'after the unheld cuts',
    'after the release': 'after the second pause'}};
  if (process.argv.includes('--retractor') && !(operation && ['leaned', 'upright', 'none'].includes(retractor))) throw Error('--retractor leaned|upright|none goes with --operation');
  if (unheld && (!process.argv.includes('--target') || process.argv.includes('--cross'))) throw Error('--retractor none goes with --target and without --cross');
  // `--target X,Y` with --retractor: the two ways compared at one place of the working view, a pixel chosen before the first run: a cut face drawn in the colour of the tumour label. At every reading the
  // cutter is brought there (nowhere beside it), its card read and a powered cut tried; the session ends after a last look instead of going on with late cavity work.
  const target = process.argv.includes('--target') ? (([x, y]) => ({x, y}))(process.argv[process.argv.indexOf('--target') + 1].split(',').map(Number)) : null;
  if (process.argv.includes('--target') && !(retractor && target.x > 0 && target.y > 0)) throw Error('--target X,Y goes with --operation --retractor');
  // `--cross` with --target: both ways in one session on one cavity, the way named first and then the other: an attempt with nothing held, then for each way the hold, an attempt under it, the release and an attempt again. No loaded cuts.
  const cross = process.argv.includes('--cross') && !!target;
  // `--rest N` with --target: does the hold change the card's working space? The cutter is brought to the target once, by the same rule, and left resting there switched off, with no cut made there; then N times
  // the hold, a reading, the release and a reading, with the right hand not touched again. Where the tissue carries the tool or leaves it, the record says so and nothing is corrected. With `none` the same pauses with the left hand empty.
  const resting = process.argv.includes('--rest') ? Number(process.argv[process.argv.indexOf('--rest') + 1]) : 0;
  // `--recut` with --rest: after the last release the trough is carried on above its last row, in tissue not yet cut.
  const recut = process.argv.includes('--recut');
  if (recut && !resting) throw Error('--recut goes with --rest');
  if (process.argv.includes('--rest') && !(resting > 0 && target && !cross)) throw Error('--rest N goes with --target and without --cross');
  // The places of a run made the other way serve the target's comparison: the same trough, without the places that way took for its hold.
  const known = placesFrom ? JSON.parse(require('node:fs').readFileSync(placesFrom, 'utf8')).sandboxSession : null, otherWay = !!known && (known.retractor ?? null) !== retractor;
  if (otherWay && !target) throw Error('--places-from and --retractor name different ways');
  const knownPlaces = known?.places?.filter(row => !(otherWay || cross || resting) || !['wall drawn aside', 'shelf'].includes(row.name)) ?? null;
  if (placesFrom && !knownPlaces?.length) throw Error('no places in ' + placesFrom + ': it is not a verification run');
  const mapWorkingView = process.argv.includes('--map-working-view');
  // The engine takes its hand commands from a recording, each at its tick (`RESECTIONLAB_NATIVE_REPLAY_INPUTS`): the driver sets the working view, waits
  // for the last tick and reads the state there. `--switch NAMES` with `--switch-phase 0|1` changes viewer paths every `--switch-ticks` ticks (200).
  const replaying = !!process.env.RESECTIONLAB_NATIVE_REPLAY_INPUTS;
  const value = name => process.argv.includes(name) ? process.argv[process.argv.indexOf(name) + 1] : null;
  const switched = value('--switch')?.split(',') ?? null, switchTicks = Number(value('--switch-ticks') ?? 200), switchPhase = Number(value('--switch-phase') ?? 0);
  if (switched && !(replaying && switchTicks > 0 && [0, 1].includes(switchPhase))) throw Error('--switch goes with a replayed recording, --switch-ticks above 0 and --switch-phase 0 or 1');
  if (mapWorkingView && !(known?.view?.after && resting && target))
    throw Error('--map-working-view requires a recorded working camera, --rest and --target');
  const runKind = !placesFrom ? 'verification' : process.argv.includes('--record') || process.env.RESECTIONLAB_NATIVE_RECORD_DIR ? 'film' : 'timed';
  const {js, q, press, wait, send, ipcRows, log, appMetrics, durationS, seed, size, steps: stepFilter = null, shot = null, persist = () => {}, launch = null, film = null} = ctx;
  // With --contact-steps the session also keeps its pictures: the first wet field, loaded cut and bleeding, and the end. --operation
  // keeps the field before the load, under it, after the release and on the return.
  // Each records the view mode and the liquid the world holds (bodies, wounds); a still taken in a cut inspection is repeated in the working view.
  const contactStill = async name => {
    if (!(contactSteps || operation) || placesFrom || !shot || (out.contactStills ??= {})[name]) return;
    const state = () => js(`(()=>{const f=globalThis.__resectionlabEpisode?.fieldsView??{},b=f.fluidBodiesV2,w=f.vesselBleedingV1;
      return {inspecting:document.querySelector('button[aria-label="Inspect cut"]')?.getAttribute('aria-pressed')==='true',
        liquid:b?.bodies?.map(x=>({cells:x.cells.length,cellRange:x.cells.length?[Math.min(...x.cells),Math.max(...x.cells)]:null,mm3:x.volumeMm3,level:x.levelMm,blood:x.bloodShare,settled:x.settled}))??null,
        camera:JSON.parse(document.querySelector('[data-optical-camera]')?.dataset.opticalCamera??'null'),tips:JSON.parse(document.querySelector('[data-tool-tips]')?.dataset.toolTips??'null'),
        wounds:w?Object.values(w.wounds).map(x=>({rate:x.rateMm3PerSecond,sealed:x.sealFraction>=1,at:x.positionRas})):
          f.woundsV1?Array.from(f.woundsV1.keys,(id,i)=>{const r=f.woundsV1.rows,o=12*i;return {id,at:[r[o],r[o+1],r[o+2]],rate:r[o+3],sealed:r[o+8]>=1};}):null};})()`).catch(() => null);
    // Only the current tissue at full resolution is a picture of the step: the last frame says whether it drew older tissue or a moving view.
    const stale = () => js(`(()=>{if(!window.__stillFrame){window.__stillFrame={};document.addEventListener('anatomy-frame',e=>{window.__stillFrame={old:!!e.detail.episodeGeometryStale,moving:!!e.detail.interactive}});}
      const f=window.__stillFrame;return f.old||f.moving||/previous accepted display/.test(document.body.innerText)})()`);
    let current = 0;
    for (const from = Date.now(); current < 3 && Date.now() - from < 8000;) { current = await stale() ? 0 : current + 1; await delay_(150); }
    const row = out.contactStills[name] = {at: await now(), current: current >= 3, state: await state(), ...await shot('session-' + name).catch(error => ({error: String(error.message ?? error)}))};
    if (row.state?.inspecting) {
      await js(`document.querySelector('button[aria-label="Inspect cut"]')?.click()`).catch(() => null);
      await delay_(1200);
      row.working = {state: await state(), ...await shot('session-' + name + '-working').catch(error => ({error: String(error.message ?? error)}))};
    }
    if (operation) row.bed = await bedInView('still ' + name);
  };
  const metricsLib = require('./live-render-metrics.cjs'), scenarioLib = require('./live-scenario.cjs');
  const {execFileSync} = require('node:child_process');
  const wanted = id => operation ? id !== 'j' : !stepFilter || id === 'a' || stepFilter.includes(id);
  const out = {schema: 'resectionlab.sandbox-session.v1', requestedS: durationS, seed, size, record: !!ctx.record,
    ...(ctx.mixed ? {mixed: true} : {}), ...(operation ? {operation: true, runKind, ...(placesFrom ? {placesFrom} : {}), ...(retractor ? {retractor, spaces: [], ...(target ? {target, attempts: [], ...(cross ? {cross: true} : {}), ...(recut ? {recut} : {}), ...(resting ? {resting} : {})} : {})} : {}), places: []} : {}), steps: {}, phases: [], excluded: [], cycles: [],
    // Which fields of an --operation record chose what was done next, and which only check it afterwards.
    ...(operation ? {readings: {steering: 'the hand cards and their depth words, the drawn surfaces and camera, the tools as drawn, the clock',
      placesFrom: "the operator's own earlier choice of places, of the side the wall was drawn to and of how the retractor's handle was leaned for it, made in the verification run from the card and the picture; a timed run or a film repeats that operation and does not read the bed",
      stillsBed: 'the bed in the stills taken with the cutter in the field (after the loaded cuts, after release, on return, at the end) is read through it: a check, not what the operator sees at that moment',
      checkingOnly: ['subSamples', 'cells', 'drawn', 'removed', 'verdict', 'softN', 'stopN', 'holdN', 'placedN', 'poseAfter', 'ends', 'plan', 'strokes', 'hands', 'persistenceViews', 'exchangeInHand.before/after', 'contactStills.state']}} : {}),
    exchanges: [], hands: [], persistenceViews: [], resets: [], holds: [], sites: [], timings: {launchToRunningS: launch?.toRunningS ?? null}, log: [], error: null, completed: false};
  const note = (...a) => { const line = a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' '); out.log.push(line.length > 400 ? line.slice(0, 400) : line); log('session', ...a); };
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
  const enginePose = async slot => (await episode())?.newest?.[slot] ?? null;
  /** A hand's tool. --operation steers by what an operator sees: the tool as the last frame drew it, and whether the hand holds by its card's words. The engine's
   * contact flag and forces are not in it: those are `enginePose`, for the record only. */
  const openingRun = stepFilter?.includes('o');
  const extraction = process.argv.includes('--extract-pixel');
  if (extraction && stepFilter?.join() !== 'x') throw Error('--extract-pixel X,Y requires --steps x');
  const pose = extraction || operation ? slot => js(`(()=>{const p=(window.__episodeHarness.lastDrawnFrame?.slots??(${extraction}?null:JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'null')))?.[${q(slot)}],
    said=document.querySelector('[aria-label="${cap(slot)} hand holding"]')?.textContent??'';
    return p?{instrument:p.instrument,inserted:p.inserted,position:p.position,quaternion:p.quaternion,jaw:p.jawOpeningMm??null,held:!!said&&!/nothing gripped/.test(said)}:null})()`) : openingRun || ctx.handStream ? slot => require('./sandbox-opening.cjs').drawnHand(js, slot) : enginePose;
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
  const freshPose = async (slot, maxMs = 8000) => {
    if (operation || openingRun || extraction || ctx.handStream) {   // the tool as drawn, once it has stood still in the picture for 0.4 s
      const began = Date.now();
      let p = await pose(slot), since = began;
      while (p && (!openingRun || p.inserted) && Date.now() - since < 400 && Date.now() - began < maxMs) {
        await delay_(60);
        const next = await pose(slot);
        if (!next || (openingRun && !next.inserted) || norm3(sub3(next.position, p.position)) > .05 || next.quaternion.some((v, i) => Math.abs(v - p.quaternion[i]) > .002)) { p = next; since = Date.now(); }
      }
      return p && pose(slot);
    }
    const ok = await settled(maxMs); await delay_(150); const p = await pose(slot); return p && {...p, settled: ok};
  };
  const removal = () => js('window.__episodeHarness.lastDrawnFrame?.removal??null');
  const handsNow = async label => {
    const e = await episode(), row = {label, at: await now()};
    for (const slot of ['left', 'right']) { const p = e?.newest?.[slot]; row[slot] = p && {instrument: p.instrument, inserted: p.inserted, active: p.active, held: p.held, grip: p.grip, contact: p.contact, position: p.position?.map(v => Math.round(v * 10) / 10),
      depthMm: siteState.A0 && p.position ? Math.round(depthOf(p.position, siteState.A0) * 10) / 10 : null}; }
    out.hands.push(row);
    return row;
  };
  const enabled = label => js(`!!(${ctx.byName(label)})&&!(${ctx.byName(label)}).matches(':disabled')`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const card = (slot, what) => js(`(()=>{const e=document.querySelector('[aria-label="${slot} hand ${what}"]');return e?e.textContent.trim():null})()`);
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,revision:g.revision}))`);
  // --operation lasts at least the duration; on a slow machine up to 180 s longer, until its last step has been reached.
  const until_ = () => start.wall + durationS * 1000 + (operation && !stepRuns.some(run => run.id === 'k') ? 180000 : 0);
  const start = {wall: 0, t: 0};
  const guard = () => { if (Date.now() >= until_()) throw new SessionOver('The requested duration ended.'); };
  const sleep = async ms => { const end = Date.now() + ms; while (Date.now() < end) { guard(); await delay_(Math.min(100, end - Date.now())); } };

  const phase = async (name, stepId, fn, {excluded = false} = {}) => {
    const a = await now();
    try { return await fn(); }
    finally { const b = await now(); out.phases.push({phase: name, step: stepId, start: a, end: b}); if (excluded) out.excluded.push([a, b]); }
  };
  // A step is recorded when it ends; its removal is read at the end of the session from the engine's archived effect rows (stepRemovals)
  // (the removal the drawn frame shows can be seconds behind an engine that is behind).
  const stepRuns = [], REMOVAL_STEPS = new Set(['b', 'd', 'f', 'g', 'k']);
  const record = (id, ok, reason) => {
    const mine = out.phases.filter(p => p.step === id).at(-1);
    stepRuns.push({id, ok: !!ok, reason: reason ?? null, cycle: out.cycles.at(-1)?.index ?? null, start: mine?.start ?? null, end: mine?.end ?? null});
    note('step', id, ok ? 'ok' : 'FAILED', reason ?? '');
  };
  // ---- primitives (trusted input only) ----
  const takeHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await releaseAll();
    await key('Tab', true); await key('Tab', false);
    try { await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 4000); }
    catch { await ctx.hand(slot); }
  };
  const dragField = async (dx, dy) => {
    const p = await field(), steps = 3, stepMs = 275;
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
  /** --operation: a place is looked for with the cutter withdrawn: the surface picks see through an instrument, an operator does not. */
  const cutterOut = async () => { const {ok, reason} = await clearHand('right'); if (ok === false) throw new Error('the cutter was not withdrawn before looking: ' + reason); };
  const trayExchange = async (slot, instrument, remaining = ms => ms) => {
    const name = SESSION_TOOLS[instrument] ?? instrument;
    await takeHand(slot);
    if ((await pose(slot))?.instrument === instrument) return {instrument, skipped: true};
    if (slot === 'right') { const cleared = await clearHand('left', remaining); if (!cleared.skipped) out.exchanges.push({slot: 'left', cleared, at: await now()}); await takeHand(slot); }
    const t0 = await now();
    await wait(() => enabled(name), name + ' enabled in the tray', remaining(20000));
    const row = await phase('exchange', null, async () => {
      await press(name);
      await wait(async () => {
        if ((await pose(slot))?.instrument === instrument) return true;
        const stopped = await card(slot[0].toUpperCase() + slot.slice(1), 'tool change stopped');
        // The card can also say why the tool now in the hand stays withdrawn: the exchange itself is done.
        if (stopped && (await pose(slot))?.instrument !== instrument) throw Error(name + ' was not taken: ' + stopped);
        return !!stopped;
      }, name + ' exchanged into the ' + slot + ' hand', remaining(90000));
      await waitIdleChange(slot, remaining(90000));
      await delay_(250);
      return {instrument, slot, ms: (await now()) - t0, stopped: await card(slot[0].toUpperCase() + slot.slice(1), 'tool change stopped')};
    });
    out.exchanges.push({...row, at: t0});
    await handsNow('after exchange ' + instrument);
    return row;
  };
  const siteState = {A0: null};
  const round = () => cross ? ', ' + siteState.way : resting ? ', cycle ' + siteState.cycle : '';
  const depthOf = (pos, ref) => dot3(sub3(pos, ref.position), shaft(ref.quaternion));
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
  const cutBring = async (step, px, target, prior = null, beside = [[0, 0], [1, 0], [-1, 0], [0, 1]]) => {
    let result = await bringAt('right', px);
    // Asked while the hand still moved (a late picture on a busy machine): the card says to wait for it and try again.
    for (let k = 0; operation && k < 10 && /still moving/.test(result.stopped ?? ''); k++) { await sleep(1500); result = await bringAt('right', px); }
    // Stopped on the way: the card says to clear the tool by hand and press F again, so it is withdrawn and the same place pointed at once more. Where the
    // card still says to point at another place, 2 mm to either side and then below it is tried.
    const blocked = () => operation && !result.ok && /stopped (against something|[\d.]+ mm short)/.test(result.stopped ?? '');
    if (blocked()) {
      const first = result.stopped, step2 = 2 * pxPerMm(await camera());
      for (const [right, down] of beside) {
        await clearHand('right');
        result = {...await bringAt('right', {x: Math.round(px.x + right * step2), y: Math.round(px.y + down * step2)}), first, besideMm: [2 * right, -2 * down]};
        if (!blocked()) break;
      }
      note('step ' + step + ' brought the cutter again after: ' + first);
    }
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
  /** Hold W and read the depth cue every 120 ms until contact or timeout. */
  const advanceToTouching = async (slot, maxMs = 30000, keepAdvancing = false) => {
    const began = Date.now(), seen = [];
    await key('KeyW', true);
    try {
      for (;;) {
        guard();
        const text = await card(cap(slot), 'depth');
        // --operation: the card's words. Its `inside` state is set before the card says anything, and its "Touching" is the engine's contact flag as shown.
        const state = !operation && !ctx.handStream ? await depthStateOf(slot) : /past the drawn surface/.test(text ?? '') ? 'inside' : /touching|stopped on|[\d.]+ N/i.test(text ?? '') ? 'touching' : null;
        if (!seen.length || seen.at(-1).text !== text) seen.push({t: Date.now() - began, text, state});
        if (state === 'touching' || state === 'inside') return {ok: true, state, trace: seen, ms: Date.now() - began};
        // A wide blade can touch tissue while the displayed depth still reads above the surface.
        const flagged = operation || ctx.handStream ? null : await pose(slot);
        if (Date.now() - began > 300 && flagged?.inserted && flagged.contact) return {ok: true, state: 'contact', trace: seen, ms: Date.now() - began};
        // The engine's own stop at a contact limit is touching too (the cue reads the displayed surface and can still say "above" for a wide blade).
        if (Date.now() - began > 1500 && /Contact limit reached|Stopped at contact/.test(await effectText(slot) ?? '')) return {ok: true, state: 'contact-limit', trace: seen, ms: Date.now() - began};
        if (Date.now() - began > maxMs) return {ok: false, state, trace: seen, ms: Date.now() - began};
        await delay_(120);
      }
    } finally { if (!keepAdvancing) await key('KeyW', false); }
  };
  /** Press on with W as a surgeon reading the hand card would: until it says the tissue pushes back (`loadN`, the card's own threshold for a load) or that
   * the tool is stopped on something stiff (from 0.1 N), or for `maxMs`. Only the card's words decide; the engine's forces are recorded beside them. */
  const pressToLoad = async slot => {
    const began = Date.now(), loadN = .005, maxMs = 3000;
    let p = null, state = null;
    await key('KeyW', true);
    try {
      while (!state) {
        guard();
        await delay_(80);
        const text = await card(cap(slot), 'depth') ?? '', shown = what => Number(new RegExp(what + ' ([\\d.]+) N').exec(text)?.[1] ?? 0);
        p = await pose(slot);
        state = stopsAt(text, .1) ? 'stiff' : shown('tissue') >= loadN ? 'loaded' : Date.now() - began > maxMs ? 'no load' : null;
      }
    } finally { await key('KeyW', false); }
    const row = {state, softN: p?.softReactionN ?? null, stopN: p?.stopForceN ?? null, card: await card(cap(slot), 'depth'), ms: Date.now() - began};
    await delay_(600); // the card is judged on what it says of a hand that rests, against the engine's forces of the same moment
    p = await pose(slot);
    row.settled = {softN: p?.softReactionN ?? null, stopN: p?.stopForceN ?? null, card: await card(cap(slot), 'depth')};
    return row;
  };
  /** The tissue a cutter standing at `ref` works: the engine's stand-off (4 mm) ahead of the tip along its shaft. */
  const workSurface = ref => { const a = shaft(ref.quaternion); return ref.position.map((v, i) => v + 4 * a[i]); };
  const camera = () => fieldCamera(js);
  const pixelOf = (cam, point) => {
    const {x, y} = projectPixel(cam, point);
    return {x: Math.min(cam.rect[2] - 30, Math.max(cam.rect[0] + 30, x)), y: Math.min(cam.rect[3] - 30, Math.max(cam.rect[1] + 30, y))};
  };
  const pxPerMm = cam => (cam.rect[3] - cam.rect[1]) / 2 / Math.tan(cam.fov * Math.PI / 360) / dot3(sub3(workSurface(siteState.A0), cam.position), cam.forward);
  /** The displayed operative surface under a pixel (RAS mm), as the app's own probe answers it (the F key takes this point as the working point), or null. */
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  /** --operation: the drawn surface on a fixed grid of the working view (29 x 29 rays about half a millimetre apart round the cavity's middle). The first
   * one is taken before any cut; from then on `bedInView` says what the picture shows of the cavity: cut faces (the cavity wall as drawn; uncut tumour is drawn like cortex and counts as such) more than
   * 2 mm behind that first surface, uncut tissue pressed that far in, and the cavity's width in its middle 4 mm. The picks do not see the instruments, so what the
   * retractor hides is left out, by the shape the page draws it from (the engine's own: a blade 6 mm wide and 5 mm long on a 1 mm shaft). */
  const surfaceGrid = async (half = 14, apartMm = .55, at = siteState.middle) => {
    const cam = await camera(), step = Math.max(3, Math.round(apartMm * siteState.scale));
    const left = await pose('left'), turn = ([x, y, z, w], [a, b, c]) => { const t = [2 * (y * c - z * b), 2 * (z * a - x * c), 2 * (x * b - y * a)]; return [a + w * t[0] + y * t[2] - z * t[1], b + w * t[1] + z * t[0] - x * t[2], c + w * t[2] + x * t[1] - y * t[0]]; };
    const drawn = left?.inserted && left.instrument === 'brain_retractor' ? await js(`(()=>{const r=globalThis.__resectionlabEpisode,s=r?.slotGeometry.left?.slot??r?.base.slots.left;return s?.instrument==='brain_retractor'?s.contactGeometry??null:null})()`) : [];
    if (!drawn) throw new Error('the page has no shape for the retractor in the left hand');
    const solid = drawn.map(({a, b, radiusMm}) => [...[a, b].map(p => sub3(left.position.map((v, i) => v + turn(left.quaternion, p)[i]), cam.position)), radiusMm, Math.ceil(2 * norm3(sub3(b, a)) / radiusMm) || 1]);
    const rows = await js(`(async()=>{const c=${q(cam)},solid=${q(solid)},rows=[],k=(c.rect[3]-c.rect[1])/2/Math.tan(c.fov*Math.PI/360),cx=(c.rect[0]+c.rect[2])/2,cy=(c.rect[1]+c.rect[3])/2;
      for(let j=-${half};j<=${half};j++)for(let i=-${half};i<=${half};i++){if(${half < 14 || cross}&&rows.length%5===4)await new Promise(r=>setTimeout(r,16));const x=${Math.round(at.x)}+${step}*i,y=${Math.round(at.y)}+${step}*j,d=c.forward.map((f,a)=>f+(x-cx)/k*c.right[a]-(y-cy)/k*c.up[a]),l=Math.hypot(...d);let hit=null;
        document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:c.position,direction:d.map(v=>v/l),reply:h=>{hit=h}}}));
        // The ray passes a part of the retractor nearer than its radius: points half a radius apart along each.
        const u=d.map(v=>v/l),hidden=solid.some(([a,b,r,N])=>{for(let n=0;n<=N;n++){const p=a.map((v,m)=>v+(b[m]-v)*n/N),t=p.reduce((s,v,m)=>s+v*u[m],0);if(t>0&&(!hit||t<hit.distance)&&Math.hypot(...p.map((v,m)=>v-t*u[m]))<r)return true}return false});
        rows.push(hit&&!hidden?[hit.distance,/cavity-wall/.test(hit.object)?1:['soft_tissue','tumor','functional_region'].includes(hit.material)?0:-1,c.position.map((v,m)=>v+u[m]*hit.distance)]:null);}
      return rows;})()`);
    return {rows, stepMm: step / siteState.scale, px: n => ({x: Math.round(at.x) + step * (n % (2 * half + 1) - half), y: Math.round(at.y) + step * (Math.floor(n / (2 * half + 1)) - half)})};
  };
  /** --operation: the pixel an operator points the cutter at under the hold, looked for in this run's own view each time: a cut face in sight, with soft
   * tissue in sight a millimetre round it (no vessel, dura, bone or blade) and none of those seen within 1.5 mm of the line the cutter's shaft (radius 1 mm) will take, as it was
   * drawn at A: the eye looks from beside the shaft, so a place in sight can lie under a folded flap. Nearest to the place first cut at and 1.5 mm or more from every place where a cut took
   * nothing. The rays are few and a few at a time, so that looking does not hold up a timed run's frames. Null when no such place is in sight. */
  const tissueInView = async () => {
    const found = scenarioLib.nextPlace(await surfaceGrid(5, 1), {near: siteState.chosen, refused: siteState.spent, axis: shaft(siteState.A0.quaternion), cutOnly: true});
    (out.loadedPlaces ??= []).push({at: await now(), ...found, spent: siteState.spent.length});
    return found.place;
  };
  /** --operation: the cutter pointed at another place when its card refuses the cut at `refused[0]` and says to point nearby: withdrawn for a look, then F at the nearest place to the first that the picture shows as
   * tissue the cutter can work (`nextPlace`), cut or uncut, within 4 mm to each side and 1.5 mm or more from every place already refused, a refused F included. Nine places in all; false when there is no other. */
  const pointNearby = async (step, refused) => {
    while (refused.length < 9) {
      await cutterOut();
      const grid = await surfaceGrid(5, 1, refused[0]), found = scenarioLib.nextPlace(grid, {near: refused[0], refused, axis: shaft(siteState.A0.quaternion)});
      const row = {step, at: await now(), ...found, refused: refused.length, picks: grid.rows.map(pick => pick ? '#01'[pick[1] + 1] : '.').join('')};   // the view as it was read, row by row: 0 uncut, 1 cut, # vessel, dura, bone or flap, . nothing or metal
      (out.nearbyPlaces ??= []).push(row);
      if (!found.place) return false;
      refused.push(found.place);
      const {ok, stopped, effect, besideMm, steered} = await cutterTo(step, found.place, [[0, 0]]);
      Object.assign(row, {ok, card: stopped ?? effect, besideMm, steered});
      if (ok) return true;
    }
    return false;
  };
  /** --operation: where the trough's rows lie, read from the picture before any cut: in each row the stretch of soft tissue in sight, nearest to the place chosen, where no drawn vessel,
   * dura, bone or flap comes within 1.5 mm of the line of the cutter's shaft (radius 1 mm). A row is swept at that stretch's right end: the wall drawn aside first is the left one, and the
   * tissue left standing there has to carry it. A row without such a stretch is left out. */
  const stripRows = () => {
    if (!siteState.uncut) throw new Error('these places have no rows for the trough, and there is no picture of the uncut strip');
    const {rows, stepMm} = siteState.uncut, axis = shaft(siteState.A0.quaternion), solid = rows.filter(row => row?.[1] === -1).map(row => row[2]);
    const open = n => rows[n]?.[1] >= 0 && !solid.some(p => dot3(sub3(rows[n][2], p), axis) > 0 && norm3(lateralOf(sub3(p, rows[n][2]), axis)) < 1.5);
    return Array.from({length: CAVITY.rows}, (_, row) => {
      const first = 29 * (14 + Math.round(((CAVITY.rows - 1) / 2 - row) * CAVITY.stepMm / stepMm)), columns = Array.from({length: 29}, (_, i) => i).filter(i => open(first + i));
      if (!columns.length) return null;
      let left = columns.reduce((a, b) => Math.abs(b - 14) < Math.abs(a - 14) ? b : a), right = left;
      while (columns.includes(right + 1)) right++;
      while (columns.includes(left - 1)) left--;
      const sweepMm = Math.min(CAVITY.sweepMm, (right - left) * stepMm);
      return {point: rows[first + Math.round(right - sweepMm / 2 / stepMm)][2], sweepMm, openMm: (right - left) * stepMm};
    }).filter(Boolean);
  };
  /** Three seconds of picks, so only the run that chooses the places takes them: a film or a timed run says nothing about the bed (null). */
  const bedInView = async (label, look = false) => {
    if (placesFrom && !(cross && look) || !siteState.middle) return null;   // --cross looks at the bed between the holds; no hold is judged by it there
    return phase('surface', null, async () => {
      const grid = await surfaceGrid();
      if (!siteState.uncut) { siteState.uncut = grid; return null; }
      const deeper = grid.rows.map((row, n) => row && siteState.uncut.rows[n] ? row[0] - siteState.uncut.rows[n][0] : null), mm = grid.stepMm;
      const area = test => Math.round(grid.rows.filter((row, n) => row && test(row[1], deeper[n])).length * mm * mm * 10) / 10;
      const widths = Array.from({length: 29}, (_, j) => j).filter(j => Math.abs(j - 14) * mm <= 2)
        .map(j => grid.rows.slice(29 * j, 29 * j + 29).filter((row, i) => row?.[1] === 1 && deeper[29 * j + i] > 1).length * mm).sort((x, y) => x - y);
      const bed = {label, at: await now(), bedMm2: area((cut, d) => cut === 1 && d > 2), pressedInMm2: area((cut, d) => cut === 0 && d > 2), widthMm: Math.round(widths[widths.length >> 1] * 10) / 10};
      // A shelf: tissue left standing across the trough, less than 2 mm deep between deeper cut faces above and below it in the picture. Pointed at where most of it is.
      const deep = n => grid.rows[n]?.[1] === 1 && deeper[n] > 2, soft = n => grid.rows[n]?.[1] >= 0, reach = [1, 2, 3, 4, 5, 6, 7];
      const shelf = grid.rows.map((_, n) => soft(n) && deeper[n] !== null && deeper[n] <= 2 && [29, -29].every(way => reach.some(k => deep(n + k * way))));
      const near = [-2, -1, 0, 1, 2].flatMap(j => [-2, -1, 0, 1, 2].map(i => 29 * j + i)), most = shelf.map((on, n) => on && near.every(d => soft(n + d)) ? near.filter(d => shelf[n + d]).length : 0);
      const at = most.indexOf(Math.max(...most));
      bed.shelfMm2 = Math.round(shelf.filter(Boolean).length * mm * mm * 10) / 10;
      bed.shelf = most[at] >= 6 ? grid.px(at) : null;
      (out.bedInView ??= []).push(bed);
      note('bed in view, ' + label, `cut faces > 2 mm deep ${bed.bedMm2} mm²`, `uncut tissue pressed in > 2 mm ${bed.pressedInMm2} mm²`, `width ${bed.widthMm} mm`);
      return bed;
    }, {excluded: true}).catch(error => ({label, error: String(error.message ?? error)}));
  };
  /** --operation: the pixel an operator would point at, read from the working view alone: soft tissue drawn within `reachMm` of `near`, as far as possible
   * from the drawn vessel, dura and bone. With `opening` only tissue at least 2 mm deeper than the cortex round it counts (a cavity, or what a retraction
   * opened); with `roomMm` only a place with that much more tissue straight above it in the picture, none of it falling more than 2.5 mm away or toward
   * the eye. Return null if the view shows no such wall. */
  const visiblePlace = async (name, near, {opening = false, reachMm = 6, roomMm = 0} = {}) => {
    const nth = out.places.filter(row => row.name === name).length, known = knownPlaces?.filter(row => row.name === name);
    if (known) {
      const place = known[Math.min(nth, known.length - 1)]?.place ?? null;
      out.places.push({name, at: await now(), place});
      return place;
    }
    const cam = await camera(), cell = Math.max(3, Math.round(.37 * pxPerMm(cam)));
    const found = await js(`(()=>{const c=${q(cam)},s=${cell},h=${Math.round(reachMm * pxPerMm(cam) / cell)},N=2*h+1,k=(c.rect[3]-c.rect[1])/2/Math.tan(c.fov*Math.PI/360),cx=(c.rect[0]+c.rect[2])/2,cy=(c.rect[1]+c.rect[3])/2,z=[],px=[],eye=c.position,ahead=${q(workSurface(siteState.A0))}.reduce((a,v,i)=>a+(v-eye[i])*c.forward[i],0),
        up=Math.round(${roomMm}*k/ahead/s),rows=N+up;
      for(let j=-h-up;j<=h;j++)for(let i=-h;i<=h;i++){const x=${Math.round(near.x)}+s*i,y=${Math.round(near.y)}+s*j,d=c.forward.map((f,a)=>f+(x-cx)/k*c.right[a]-(y-cy)/k*c.up[a]),l=Math.hypot(...d);let hit=null;
        document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:c.position,direction:d.map(v=>v/l),reply:h=>{hit=h}}}));
        px.push([x,y]);z.push(hit&&!['vessel','membrane','bone'].includes(hit.material)?hit.distance:null);}
      const tissue=z.filter(v=>v!==null).sort((a,b)=>a-b);if(tissue.length<20)return null;const cortex=tissue[Math.floor(tissue.length*.25)],open=z.map(v=>v!==null&&(${!opening}||v>cortex+2));
      let best=null;const fits=open.map((o,n)=>{if(!o||n<up*N)return false;for(let m=1;m<=up;m++)if(!open[n-m*N]||Math.abs(z[n-m*N]-z[n])>2.5)return false;return true});
      fits.forEach((o,n)=>{const i=n%N,j=(n-i)/N;if(!o)return;
        let r=Math.min(i+1,j+1,N-i,rows-j);fits.forEach((p,m)=>{if(!p){const a=m%N,b=(m-a)/N;r=Math.min(r,Math.hypot(a-i,b-j))}});
        const score=r-.15*Math.hypot(i-h,j-up-h);if(!best||score>best.score)best={score,r,x:px[n][0],y:px[n][1],deeperMm:z[n]-cortex}});
      return best&&{x:best.x,y:best.y,clearPx:best.r*s,deeperMm:best.deeperMm,openPx:open.filter(Boolean).length*s*s};})()`);
    out.places.push({name, at: await now(), place: found});
    return found;
  };
  /** The opening at A as the view shows it, or null. */
  const middleOfOpening = async name => visiblePlace(name, pixelOf(await camera(), workSurface(siteState.A0)), {opening: true});
  /** The pixel to point at so that the surface under it lies at `target` across the corridor (the tool comes down the shaft axis of `ref`, so only the
   * position across that axis is aimed at): the pixel of the target to begin with, then Newton steps on two probes of the app's own surface pick, as a
   * hand would steer a cursor until what is under it is the place it means. A pixel is never invented: with no surface to read it returns the first guess. */
  const aimAtInner = async (target, ref) => {
    const axis = shaft(ref.quaternion), origin = workSurface(ref), tolMm = 0.7, steps = 3;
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
  const aimAt = async (target, ref) => {
    try { return await aimAtInner(target, ref); }
    catch (error) { if (error instanceof SessionOver) throw error; return {px: pixelOf(await camera(), target), aimed: false, error: String(error.message ?? error).split('\n')[0]}; }
  };
  const effectText = slot => card(slot[0].toUpperCase() + slot.slice(1), 'last effect');
  // Space asks the native world before moving. Give the actual stroke its entire
  // requested duration and preserve a refused query as the step's failure.
  let native = false;
  const startCut = async () => {
    // Space with another tool in the hand asks no question of the engine: name the tool instead of waiting for an answer.
    const tool = native ? (await pose('right'))?.instrument : null;
    if (tool && tool !== cutterId.value) throw new Error('the right hand holds the ' + tool + ', not the cutter');
    const refusal = () => card('Right', 'tool change stopped'), told = operation ? {refusal: await refusal(), effect: await effectText('right')} : null;
    const at = await now();
    await key('Space', true);
    if (!native) return 0;
    if (operation) {
      // The card alone says whether the cutter cuts: a refusal stands on it, or its last line begins to speak of this press. A refusal left from the press before
      // counts again when it has not gone in 3 s; a card that says nothing in 1 s is no refusal, and the stroke goes on and is judged by what it says later.
      let words = null;
      for (const began = Date.now(); Date.now() - began < 3000; await delay_(60)) {
        const effect = await effectText('right');
        words = await refusal();
        if (words && words !== told.refusal) break;
        if (!words && (told.refusal || effect && effect !== told.effect || Date.now() - began > 1000)) return 0;
      }
      throw new Error(words ?? 'the card says nothing of the stroke');
    }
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
    await dragField(Math.round(Math.cos(rad) * spec.nudgePx * closer), -Math.round(Math.sin(rad) * spec.nudgePx * closer));
    const before = await removal();
    const forwardMs = 2000 + spec.advanceMs;
    await key('KeyW', true);
    await delay_(600);
    const feedMs = Math.max(forwardMs - 600, await startCut());
    await delay_(feedMs);
    await key('KeyW', false);
    await holdKey(arrowFor(spec.azimuthDeg), spec.sweepMs);
    await delay_(Math.round(spec.dwellMs * .7));
    await key('KeyS', true); await delay_(Math.round((600 + feedMs) * .85)); await key('KeyS', false);
    await key('Space', false);
    await delay_(Math.round(spec.restMs * .7));
    const after = await removal();
    return {effect: await effectText('right'), subSamples: (after?.subSamples ?? 0) - (before?.subSamples ?? 0), cells: (after?.cells ?? 0) - (before?.cells ?? 0)};
  };
  /** --operation: a key held until the tool in view has gone `mm`, or its card says it is stopped on something stiff. The clock only ends a move that goes
   * nowhere: on a busy machine the tool is late, not short. The shortest press (0.3 mm) is a 60 ms tap of
   * the key: the picture shows the tool later than the engine moves it, and a press stopped by it lets the blade back too far for the load the hold must have. `enough` ends it earlier on the card's words. Elsewhere the key is held for the time 5 mm/s
   * takes. */
  const moveBy = async (slot, code, mm, enough = () => false, slide = false) => {
    const from = operation ? (await pose(slot))?.position : null, began = Date.now();
    if (!from || mm <= .3) { await holdKey(code, mm * 1000 / 5); return {movedMm: null, stopped: null}; }
    let gone = 0, text = null, best = 0, moved = Date.now();
    await key(code, true);
    try {
      while (gone < mm - .2 && Date.now() - began < Math.max(3000, mm * 1000)) {
        guard();
        await delay_(50);
        const at = (await pose(slot))?.position;
        if (at) gone = norm3(sub3(at, from));
        if (gone > best + .1) { best = gone; moved = Date.now(); }
        text = await card(cap(slot), 'depth') ?? '';
        // A cutter sweeping along bone goes on while it slides (`slide`): it is stopped when it also stands still.
        if ((!slide || Date.now() - moved > 250) && stopsAt(text, .1) || enough(text)) break;
      }
    } finally { await key(code, false); }
    return {movedMm: gone, stopped: text};
  };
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
    await dragField(Math.round(Math.cos(rad) * spec.nudgePx * closer), -Math.round(Math.sin(rad) * spec.nudgePx * closer));
    const reach = await advanceToTouching('right', spec.approachMs, native);
    const tReach = Date.now(), floor = operation ? (await pose('right'))?.position ?? null : null;
    let removed = {subSamples: 0, cells: 0}, tries = 0;
    const drawn = async () => { const now_ = await removal(); return now_?.cells ?? 0; }, seenBefore = operation ? await drawn() : 0;
    // --operation: what the card says of this press. The line left from the press before it is not counted.
    const told = operation ? await effectText('right') : null;
    let said = null;
    const cutOnCard = async () => { const text = await effectText('right'); if (text && text !== told) said = text; return cutMm3(said) > 0; };
    if (!native) await key('KeyW', true);
    const feedMs = Math.max(spec.deepenMs, await startCut());
    try {
      // --operation: until the card says a cut and the tip has gone the wanted depth into it. In an opened cavity it can have 4 to 8 mm to go before
      // it meets tissue, so it gives up 8 mm on, where it stands still, or after 30 s.
      for (let last = 0, still = Date.now(), gone = 0; floor && gone < 8 && Date.now() - still < 3000 && Date.now() - tReach < 30000;) {
        guard();
        await delay_(120);
        const at = (await pose('right'))?.position, cut = await cutOnCard();
        if (at) gone = norm3(sub3(at, floor));
        if (Math.abs(gone - last) > .2) { last = gone; still = Date.now(); }
        if (gone >= spec.deepenMm && cut) break;
      }
      for (; !floor && tries < 2; tries++) {
        await delay_(tries ? spec.deepenMs : feedMs);
        removed = await js(`window.__sandboxSession.removedSince(${began},'right')`);
        if (removed.subSamples > 0 || removed.cells > 0) { tries++; break; }
      }
    } finally { await key('KeyW', false); }
    await holdKey(arrowFor(spec.azimuthDeg), spec.sweepMs);
    await delay_(Math.round(spec.dwellMs * .7));
    if (floor) await moveBy('right', 'KeyS', norm3(sub3((await pose('right')).position, floor)) + 4);
    else { await key('KeyS', true); await delay_(Math.round((Date.now() - tReach + (reach.ms ?? 0)) * .85)); await key('KeyS', false); }
    await key('Space', false);
    await delay_(Math.round(spec.restMs * .7));
    removed = await js(`window.__sandboxSession.removedSince(${began},'right')`);
    if (operation) await cutOnCard();
    return {effect: operation ? said : await effectText('right'), reach: {ok: reach.ok, state: reach.state, ms: reach.ms}, deepenTries: tries, deepenMm: spec.deepenMm,
      subSamples: removed.subSamples, cells: removed.cells, ...(operation ? {drawn: await drawn() - seenBefore} : {})};
  };
  const deepStrokes = async (spec, label) => {
    let row;
    try { row = await deepStroke(spec); } finally { await releaseAll(); }
    row.verdict = scenarioLib.judgeDeepCut(row);
    out.deepStrokes = (out.deepStrokes ?? []).concat([{label, ...row}]);
    note(label, `touching ${row.reach.state ?? 'not reached'} in ${Math.round(row.reach.ms)} ms, +${row.deepenMm} mm`, `removal ${row.subSamples} sub-samples / ${row.cells} cells (engine rows)`, row.effect ?? '-');
    return {rows: [row], gain: operation ? cutMm3(row.effect) : Math.max(row.subSamples, row.cells)};   // --operation: the card's words; the engine's counts stay in the row to check them
  };
  /** --operation: a press cut when the hand card says it removed at least 1 mm3; how much it says, or 0. */
  const removedMm3 = text => Number(/Removed about ([\d.]+) mm/.exec(text ?? '')?.[1] ?? 0), cutMm3 = text => removedMm3(text) >= 1 ? removedMm3(text) : 0;
  const CAVITY = {rows: 6, stepMm: 1.6, sweepMm: 2}, BLADE = {handleLowestDeg: -20, loadN: .01, openedMm2: 3, wideMm: 6, thickMm: 1, clearMm: .75},   // an operator's choices at this exposure, not laws
    // Where the retractor's handle leans in the view, degrees from straight at the eye, how far under the place pointed at the blade is taken, and how far the wall is asked aside.
    // Leaned: under the line of sight. Upright: nearly along the corridor, as the placement study found it (record 24), and drawn on until the card names a stop. There the arrow that draws
    // the wall also takes the blade deeper, 0.3 mm a millimetre, so it starts less deep.
    WAYS = {leaned: {rightDeg: 0, upDeg: -10, deepMm: 3.5, asideMm: 5}, upright: {rightDeg: 17.5, upDeg: -2.5, deepMm: 1.6, asideMm: 10}};
  /** --operation: a cavity long enough for the retractor's blade (6 mm) to lie along its wall. W and Space take the tip in, then it goes from side to side
   * with the arrow keys, a little deeper at each turn, in rows up the exposed strip, close enough together to leave no bridge between them. A row where the card says the cutter cannot cut is
   * left out. The rows lie where the picture shows the strip (`stripRows`); the hands' keys and the clock are all it uses besides. */
  const openCavity = async (spec, label) => {
    const before = await removal(), began = await now(), leftOut = [], lanes = siteState.lanes, by = (code, mm) => moveBy('right', code, mm, undefined, true);
    let onCard = 0;
    try {
      for (let row = 0; row < lanes.length; row++) {
        guard();
        if (row) await by('KeyS', 9);
        const half = lanes[row].sweepMm / 2, at = await freshPose('right', 5000);
        await steerOver(lanes[row].point, at.position, shaft(at.quaternion), await camera(), 10);
        await advanceToTouching('right', spec.approachMs, true);
        try { await startCut(); await delay_(300); }
        catch (error) {
          if (leftOut.length === lanes.length - 1 || error instanceof SessionOver) throw error;
          await key('Space', false);
          leftOut.push({row, card: await card('Right', 'tool change stopped') ?? String(error.message ?? error).split('\n')[0]});
          continue;
        } finally { await key('KeyW', false); }
        await by('ArrowLeft', half);
        for (let turn = 0; turn < 4; turn++) {
          guard();
          await by(turn % 2 ? 'ArrowLeft' : 'ArrowRight', 2 * half);
          await by('KeyW', 1.7);
        }
        await by('ArrowRight', half);
        onCard += cutMm3(await effectText('right'));   // the card counts one press, a row
        await key('Space', false);
      }
      await by('KeyS', 11);
    } finally { await releaseAll(); }
    await delay_(300);
    const after = await removal(), engine = await js(`window.__sandboxSession.removedSince(${began},'right')`);
    const result = {effect: await effectText('right'), cardMm3: onCard, drawn: (after?.cells ?? 0) - (before?.cells ?? 0), subSamples: engine.subSamples, leftOut, seconds: ((await now()) - began) / 1000};
    out.cavity = {label, ...result};
    note(label, 'card ' + Math.round(onCard) + ' mm³', 'drawn cells ' + result.drawn, 'engine sub-samples ' + result.subSamples, Math.round(result.seconds) + ' s');
    return {rows: [result], gain: onCard};
  };
  /** The load the hand card reads on a tool from tissue, N. */
  const tissueN = text => Number(/tissue ([\d.]+) N/.exec(text ?? '')?.[1] ?? 0);
  /** Draw a hand's tool with a key for `mm`, or until its card says it is stopped on something stiff. */
  const drawAside = async (slot, code, mm, enough) => {
    const from = (await freshPose(slot, 5000)).position, {stopped: text} = await moveBy(slot, code, mm, enough);
    const to = await freshPose(slot, 5000), engine = await enginePose(slot);
    return {code, askedMm: mm, movedMm: norm3(sub3(to.position, from)), softN: engine?.softReactionN ?? null, stopN: engine?.stopForceN ?? null, card: await card(cap(slot), 'depth'), stopped: text};
  };
  /** G takes the left hand's hold; whether it did is read from the card and the pose afterwards. */
  const takeHoldG = async since => {
    await holdKey('KeyG', 120);
    if (operation) try { await wait(async () => (await pose('left'))?.held || /nothing was held|^Refused/i.test(await effectText('left') ?? ''), 'the card says what G did', 20000); } catch { /* the caller reads the card */ }
    else try { await wait(async () => (await goalEnds(since)).some(g => g.slot === 'left' && g.goal === 'hold'), 'hold goal ended', 20000); } catch { /* the caller reads the card */ }
    await delay_(900);   // the card renews its forces at most every quarter second; it is not waited for any longer than this
  };
  /** --operation: G lets the left hand's hold go; the card stops saying that the hand holds. */
  const letHoldGo = async () => { await holdKey('KeyG', 120); await wait(async () => !(await pose('left'))?.held, 'the card says the hold is let go', 20000); };
  /** Turn a hand's tool with held keys until `done(quaternion)`, 6 s at most: Q or E rolls it, an arrow with Shift leans its handle that way. */
  const turnTool = async (slot, code, done) => {
    const began = Date.now();
    let turned = began, last = null;
    if (done((await freshPose(slot, 5000)).quaternion)) return;
    if (code.startsWith('Arrow')) await key('ShiftLeft', true);
    await key(code, true);
    try {
      for (let at; Date.now() - began < 6000 && Date.now() - turned < 700;) {   // a tool that no longer turns is stopped
        guard();
        await delay_(50);
        at = (await pose(slot)).quaternion;
        if (done(at)) break;
        if (!last || at.some((v, i) => Math.abs(v - last[i]) > .002)) { last = at; turned = Date.now(); }
      }
    }
    finally { await key(code, false); if (code.startsWith('Arrow')) await key('ShiftLeft', false); }
    await delay_(200);
  };
  /** The way across a tool's shaft that Q and E turn. */
  const acrossShaft = ([x, y, z, w]) => [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)];
  /** --operation: how far to move the retractor's line in the view (mm right, up) so that no vessel, dura, bone or flap drawn before the first cut comes within 0.75 mm of the blade on its way to
   * `goal`: the arrow keys place it to 0.4 mm and the picture was read every 0.55 mm. The shortest such move that keeps the blade over the trough, up to 2 mm across it and 1.5 mm along it; null when there is none. */
  const bladeMove = (quaternion, goal, cam) => {
    const axis = shaft(quaternion), across = acrossShaft(quaternion), near = siteState.solid.map(p => sub3(p, goal)).filter(p => dot3(p, axis) < 0), steps = n => Array.from({length: 2 * n + 1}, (_, i) => (i - n) / 4);
    const clear = ([right, up]) => near.every(p => {
      const side = lateralOf(p.map((v, i) => v - right * cam.right[i] - up * cam.up[i]), axis), wide = dot3(side, across);
      return Math.hypot(Math.max(0, Math.abs(wide) - BLADE.wideMm / 2), Math.max(0, Math.sqrt(Math.max(0, dot3(side, side) - wide * wide)) - BLADE.thickMm / 2)) >= BLADE.clearMm;
    });
    return steps(8).flatMap(right => steps(6).map(up => [right, up])).sort((a, b) => Math.hypot(...a) - Math.hypot(...b)).find(clear) ?? null;
  };
  /** Where a tool's handle points in the view, degrees from straight at the eye. */
  const handleLean = (quaternion, cam) => {
    const handle = shaft(quaternion).map(v => -v), out_ = -dot3(handle, cam.forward), deg = axis => Math.atan2(dot3(handle, axis), out_) * 180 / Math.PI;
    return {right: deg(cam.right), up: deg(cam.up)};
  };
  /** A cut where the first line may be closed. When the hand card says it cannot cut there, an operator does not push on: the tip is drawn back a
   * little, moved sideways inside the cavity with the arrow keys and the cut asked for again, 1.5 mm to each side and then 3 mm. The card's words are
   * all it goes by. `vesselLimits` keeps every line a vessel closed, with what became of it; the vessel is never forced. With `again` the hand does not feel its way
   * sideways, where each sweep would carry it further off: it looks and points anew, and false says that nothing more is in sight. */
  const cutAround = async (spec, label, cut = deepStrokes, done = () => false, again = null) => {
    const from = (await pose('right'))?.position ?? null, refused = [];
    let at = [0, 0], last = null;
    for (const to of [[0, 0], [1.5, 0], [-1.5, 0], [0, 1.5], [0, -1.5], [3, 0], [-3, 0], [0, 3], [0, -3]]) {
      guard();
      if (refused.length && done()) { for (const row of refused) row.outcome = 'no further line was needed'; break; }
      const where = again ? 'at another place in view' : `${to.join(' / ')} mm aside`;
      if (refused.length && again) { if (!await again()) break; }
      else if (refused.length) {
        await moveBy('right', 'KeyS', 2);
        for (const [mm, plus, minus] of [[to[0] - at[0], 'ArrowRight', 'ArrowLeft'], [to[1] - at[1], 'ArrowUp', 'ArrowDown']])
          if (mm) await moveBy('right', mm > 0 ? plus : minus, Math.abs(mm));
        at = to;
      }
      let words = null, result = null;
      try { result = await cut(spec, refused.length ? `${label}, ${where}` : label); }
      catch (error) {
        if (error instanceof SessionOver) throw error;
        words = await card('Right', 'tool change stopped');
        if (!native || !/^Cannot cut here/.test(words ?? '')) throw error;
        last = error;
      }
      // A cut that took nothing is no line either (--operation: less than 1 mm3 on the card): try beside it.
      if (result && !(result.gain > 0) && native) words = result.rows.at(-1)?.effect ?? 'nothing was removed';
      else if (result) {
        for (const row of refused) row.outcome = `went on ${where}${again ? '' : ' (image right / up)'}, ${result.gain} removed`;
        return result;
      }
      const row = {label, cycle: out.cycles.at(-1)?.index, asideMm: again ? null : to, from, tip: (await pose('right'))?.position ?? null, card: words, outcome: again ? 'no place in view took a cut' : 'no open line within 3 mm'};
      refused.push(row);
      (/vessel/.test(words) ? out.vesselLimits ??= [] : out.closedLines ??= []).push(row);
    }
    throw last ?? new Error(again ? 'no cut at a place in view took tissue' : 'no cut within 3 mm took tissue');
  };
  /** The cutter's tip, standing off at `from`, steered with the arrow keys until its shaft's line passes over `point`; null when it need not or is too far. */
  const steerOver = async (point, from, axis, cam, maxMm) => {
    const delta = lateralOf(sub3(point, from), axis), offset = arrowSolve(lateralOf(cam.right, axis), lateralOf(cam.up, axis), delta);
    if (!offset || norm3(delta) <= .4 || norm3(delta) > maxMm) return null;
    // F can set the tip down on the edge of the folded dura beside the place. The card then reads a stop and every arrow press would end at once, so the tip is drawn back 3 mm first.
    if (operation && stopsAt(await card('Right', 'depth'), .1)) { await holdKey('KeyS', 600); await delay_(400); }
    for (const [mm, plus, minus] of [[offset.right, 'ArrowRight', 'ArrowLeft'], [offset.up, 'ArrowUp', 'ArrowDown']]) {
      if (Math.abs(mm) < .25) continue;
      await moveBy('right', mm > 0 ? plus : minus, Math.abs(mm));
      await delay_(150);
    }
    return {before: from, offset, after: (await freshPose('right', 8000))?.position};
  };
  /** --operation: the cutter brought to the tissue under a pixel of the opening. F may take a registered site up to 4 mm beside it there: when the card says so the tip is
   * steered back over the place, as the card asks. */
  const cutterTo = async (step, px, beside = undefined) => {
    const point = await surfaceAt(px.x, px.y), brought = await cutBring(step, px, point ?? workSurface(siteState.A0), null, beside), at = await freshPose('right', 5000);
    brought.besideMm = Number(/registered site, ([\d.]+) mm from the place pointed at/.exec(brought.effect ?? '')?.[1] ?? 0);
    if (brought.ok && brought.besideMm && point && at) brought.steered = await steerOver(point, at.position, shaft(at.quaternion), await camera(), 10);
    return brought;
  };
  /** --target: where the picture shows the target now, looked for with the cutter withdrawn, in a still of the window: the pixel in the moss green a cut tumour face is drawn in (the label's
   * colour, not a claim about its look) nearest to the pixel chosen before the first run, at most 0.75 mm from it, as far as the hold moves the tissue there. It is always sought from that first pixel, never from where it
   * was last seen, so that the place cannot wander to an easier one. Where no green is that near, the first pixel itself is pointed at and the attempt says that the target is not in sight. `greenMm2`: the green within 3 mm. */
  const targetInView = async () => {
    await cutterOut();
    const still = await shot(`target-${out.attempts.length + 1}`), image = require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, still.app));
    const {width, height} = image.getSize(), k = width / size[0], reach = Math.round(3 * pxPerMm(await camera()) * k);
    const {best, count} = scenarioLib.nearestGreen(image.toBitmap(), width, height, [Math.round(target.x * k), Math.round(target.y * k)], reach);
    return {...(best ? {x: Math.round(best[0] / k), y: Math.round(best[1] / k)} : target), inSight: !!best, greenMm2: Math.round(count / (pxPerMm(await camera()) * k) ** 2 * 100) / 100, still: still.app};
  };
  /** --target: the view pulled back with Navigate and the wheel until the cutter's tip and the place where something stops it are both in the picture, 3 s there, and the working view again. */
  const pullBack = async (places, always = true, least = 0) => {
    const before = await camera(), began = Date.now(), nav = async name => { await press(name); await wait(() => js(`[...document.querySelectorAll('button[aria-pressed="true"]')].some(b=>b.textContent.trim()===${q(name)})`), name + ' mode', 5000); };
    const seen = cam => places.every(at => { const rel = sub3(at, cam.position), k = Math.tan(cam.fov * Math.PI / 360) * dot3(rel, cam.forward), wide = (cam.rect[2] - cam.rect[0]) / (cam.rect[3] - cam.rect[1]); return k > 0 && Math.abs(dot3(rel, cam.up)) < .85 * k && Math.abs(dot3(rel, cam.right)) < .85 * k * wide; });
    let notches = 0;
    if (!always && seen(before)) return null;
    if (least || !seen(before)) {
      await nav('Navigate');
      while (notches < 10 && (notches < least || !seen(await camera()))) { await wheel(140); notches++; }
    }
    const inPicture = seen(await camera());
    await delay_(3000);
    if (notches) { for (let k = 0; k < notches; k++) await wheel(-140); await nav('Operate'); await delay_(300); }
    return {notches, inPicture, seconds: (Date.now() - began) / 1000, backMm: norm3(sub3((await camera()).position, before.position))};
  };
  /** --target: the app's own way to the target was refused, and its card says to steer by hand. The tool goes in at A, the open place beside the target where the strokes begin, and is drawn back 20 mm, out
   * of the opening and further while the card still names something against it. There its handle is leaned (Shift and an arrow) to a line on which the picture shows 1.5 mm free all along the shaft (the blade's 0.75 where there is none), past the
   * vessels, dura, bone and flaps in the whole view and past the retractor as drawn now: first the line that last reached the target in this session with the retractor in, or out, as it is now, else the nearest, and
   * the line that worked in the other case before giving up; then it is steered over the target and taken
   * in with W. For a line on another side of the retractor it goes in at the open place on that side. It has arrived within 1.5 mm of the target.
   * Otherwise the card is kept and another line tried, three in all, each 15 degrees or more from those before and past another side of the retractor. A line the handle did not
   * reach within 5 degrees is no try; it is kept as a side not reached. The same rule whichever way the retractor is held. */
  const steerIn = async px => {
    const legs = [], point = await surfaceAt(px.x, px.y), cam = await camera();
    await clearHand('right');
    const brought = await cutterTo('c', siteState.chosen), left = await pose('left');
    legs.push({did: 'F at A', stopped: brought.stopped ?? null, card: await card('Right', 'depth'), tip: (await freshPose('right', 5000))?.position});
    if (!brought.ok || !point) return {ok: false, legs, stopped: brought.stopped ?? 'nothing is drawn under the target'};
    const on = (at, axis, mm) => at.map((v, i) => v + mm * axis[i]), blade = left?.inserted ? Array.from({length: 60}, (_, t) => on(left.position, shaft(left.quaternion), -t)) : [];
    const metal = [...blade, ...blade.slice(0, 6).flatMap(at => [-3, -2, -1, 1, 2, 3].map(mm => on(at, acrossShaft(left.quaternion), mm)))], solid = [...siteState.solid, ...siteState.wide];
    const clearMm = (right, up) => {
      const toHand = on(on(cam.forward.map(v => -v), cam.right, Math.tan(right * Math.PI / 180)), cam.up, Math.tan(up * Math.PI / 180)), axis = toHand.map(v => v / norm3(toHand));
      return Math.min(...[...metal, ...solid].map(at => sub3(at, point)).filter(at => dot3(at, axis) > 0).map(at => norm3(lateralOf(at, axis)))) - 1;   // the cutter's shaft is 2 mm thick
    };
    const mate = blade.length ? handleLean(left.quaternion, cam) : null;
    const sideOf = line => !mate ? null : Math.abs(line.right - mate.right) > Math.abs(line.up - mate.up) ? line.right > mate.right ? 'right of it' : 'left of it' : line.up > mate.up ? 'above it' : 'below it';
    const lines = Array.from({length: 21 * 21}, (_, n) => ({right: 2.5 * (n % 21) - 10, up: 2.5 * Math.floor(n / 21) - 25})).map(line => ({...line, clear: clearMm(line.right, line.up), side: sideOf(line)})), asked = [], tried = [], kept = siteState.wayIn ??= {};
    const places = [siteState.chosen, siteState.middle, knownPlaces?.find(row => row.name === 'B')?.place].filter(Boolean), blunt = async () => /against the shaft|at the tip|stopped on/.test(await card('Right', 'depth') ?? '');
    // The open place that lies furthest to the line's side of the retractor: to get there from the other side the cutter would have to pass through the retractor's shaft.
    const entry = line => { if (!mate) return siteState.chosen; const at = pixelOf(cam, left.position), far = px_ => (px_.x - at.x) * (line.right - mate.right) - (px_.y - at.y) * (line.up - mate.up); return places.reduce((a, b) => far(b) > far(a) ? b : a); };
    let stands = siteState.chosen;
    const from = handleLean((await freshPose('right', 5000)).quaternion, cam);
    for (let k = 0; k < 6 && tried.length < 3; k++) {
      const {line, free} = scenarioLib.nextLine(lines, {from, mate: !!mate, kept, asked, tried, clearMm: [1.5, BLADE.clearMm]});
      if (!line) { legs.push({did: `line ${k + 1}`, none: `the picture shows no free line 15 degrees from those tried${mate ? ' on another side of the retractor' : ''}`, freeLines: free}); break; }
      asked.push(line);
      if (entry(line) !== stands) {
        await clearHand('right');
        const {ok, stopped} = await cutterTo('c', stands = entry(line));
        if (!ok) { legs.push({did: `line ${k + 1}`, line, none: 'side not reached: ' + stopped}); stands = null; continue; }
      }
      // Leaned only where nothing touches the shaft or the tip: 20 mm back, and up to 25 mm more while the card names something.
      await moveBy('right', 'KeyS', 20, undefined, true);
      for (let more = 0; more < 5 && await blunt(); more++) await moveBy('right', 'KeyS', 5, undefined, true);
      if (await blunt()) { await clearHand('right'); await cutterTo('c', stands ??= siteState.chosen); await moveBy('right', 'KeyS', 20, undefined, true); }
      const free_ = !await blunt();
      for (const [axis, plus, minus] of [['up', 'ArrowUp', 'ArrowDown'], ['right', 'ArrowRight', 'ArrowLeft']]) {
        const now_ = handleLean((await freshPose('right', 5000)).quaternion, cam), way = Math.sign(line[axis] - now_[axis]);
        if (Math.abs(line[axis] - now_[axis]) > 1.5) await turnTool('right', way > 0 ? plus : minus, turned => (handleLean(turned, cam)[axis] - line[axis]) * way >= 0);
      }
      let at = await freshPose('right', 5000);
      const lean = handleLean(at.quaternion, cam);
      if (Math.hypot(lean.right - line.right, lean.up - line.up) > 5) {   // the handle did not get there: no try of that line
        const words = await card('Right', 'depth') ?? '';
        legs.push({did: `line ${k + 1}`, line, lean, clearBefore: free_, none: 'side not reached: ' + words, pulledBack: await pullBack([at.position], false)});
        note('steered by hand:', `asked for the handle ${line.right}° right, ${line.up}° up, it stands ${lean.right.toFixed(0)}° right, ${lean.up.toFixed(0)}° up`, words);
        continue;
      }
      const steered = await steerOver(point, at.position, shaft(at.quaternion), cam, 25);
      tried.push({...lean, side: line.side});
      at = await freshPose('right', 5000);
      const {stopped: text} = await moveBy('right', 'KeyW', dot3(sub3(point, at.position), shaft(at.quaternion)) + .5, undefined, true);
      at = await freshPose('right', 5000);
      const to = sub3(point, at.position), aheadMm = dot3(to, shaft(at.quaternion)), words = await card('Right', 'depth') ?? text ?? '';
      const leg = {did: `line ${k + 1}`, line, freeLines: free, lean, steered: steered?.offset ?? null, shortMm: norm3(to), aheadMm, tip: at.position, axis: shaft(at.quaternion), tick: (await episode())?.newest?.revision ?? null, card: words};
      legs.push(leg);
      note('steered by hand:', `handle ${lean.right.toFixed(0)}° right, ${lean.up.toFixed(0)}° up${line.side ? ', ' + line.side : ''}, ${line.clear.toFixed(1)} mm free in the picture`, `${leg.shortMm.toFixed(1)} mm from the target`, words);
      if (leg.shortMm <= 1.5) { kept[mate ? 'in' : 'out'] = lean; return {ok: true, legs, point, shortMm: leg.shortMm}; }
      // The tip can stand behind the retractor in the picture: then the view is pulled back too, so that both shafts show, and the leg says whether it still is.
      const behind = cam_ => { const ray = sub3(at.position, cam_.position), far = norm3(ray), dir = ray.map(v => v / far); return metal.some(p => { const rel = sub3(p, cam_.position); return dot3(rel, dir) < far - 1 && norm3(lateralOf(rel, dir)) < 1; }); };
      const least = (leg.tipHidden = behind(cam)) ? 5 : 0;
      // What stops it is far up the shaft: the point of the shaft nearest to the retractor when the card names it, else to what the picture shows stiff.
      if (/against the shaft|instrument/.test(words)) {
        const near = /instrument/.test(words) ? metal : solid, gap = at_ => Math.min(...near.map(p => norm3(sub3(p, at_))));
        leg.pulledBack = await pullBack([at.position, Array.from({length: 41}, (_, t) => on(at.position, leg.axis, -t)).map(p => [p, gap(p)]).sort((a, b) => a[1] - b[1])[0][0]], true, least);
      } else leg.pulledBack = await pullBack([at.position], !!least, least);
    }
    const last = legs.filter(leg => leg.shortMm !== undefined).sort((a, b) => a.shortMm - b.shortMm)[0];
    if (!last) return {ok: false, legs, shortMm: null, stopped: 'steered by hand, no free line could be reached: ' + legs.at(-1).none};
    return {ok: false, legs, shortMm: last.shortMm, stopped: `steered by hand, ${last.shortMm.toFixed(1)} mm short at the nearest: ${last.card}`};
  };
  /** --target: the powered attempt after the card was read there: W and Space until the card says a cut, the tool stands still for 1.5 s or 4 s have gone; then 4 mm back. A bring that stopped short is no
   * place to cut from: its card is the answer. The engine's own count and the poses only check the record. */
  const tryTarget = async (row, aim) => {
    const from = await now(), tick = async () => (await episode())?.newest?.revision ?? null, tried = {when: row.when, ticks: [row.tick], way: siteState.way ?? retractor, at: row.at, sessionS: Math.round((Date.now() - start.wall) / 100) / 10, px: row.px, inSight: aim.inSight, greenMm2: aim.greenMm2, still: aim.still, brought: !!row.ok, offered: row.offered ?? null, hand: row.hand ?? null, stopped: row.stopped,
      shortMm: row.hand ? row.hand.shortMm : row.ok ? 0 : null, touch: row.touch ?? await card('Right', 'depth'), space: row.line ?? row.error ?? null, holding: await card('Left', 'holding'), powered: false, cardMm3: 0};
    out.attempts.push(tried);
    if (row.ok) {
      await delay_(1000);
      const told = await effectText('right'), rest = (await freshPose('right', 5000)).position;
      let said = null, best = 0;
      try {
        let still = Date.now();
        await key('KeyW', true);
        await startCut();
        tried.powered = true;
        for (const began = Date.now(); Date.now() - began < 4000 && Date.now() - still < 1500 && !cutMm3(said); await delay_(100)) {
          const gone = norm3(sub3((await pose('right')).position, rest)), text = await effectText('right');
          if (gone > best + .1) { best = gone; still = Date.now(); }
          tried.atStop = await card('Right', 'depth');
          if (text && text !== told) said = text;
        }
        await key('KeyW', false);
      } catch (error) { if (error instanceof SessionOver) throw error; tried.refused = await card('Right', 'tool change stopped') ?? String(error.message ?? error).split('\n')[0]; }
      finally { await releaseAll(); }
      const tip = await freshPose('right', 5000);
      await delay_(700);
      const text = await effectText('right');
      if (text && text !== told) said = text;
      Object.assign(tried, {advancedMm: best, effect: said, cardMm3: removedMm3(said)});
      tried.tip = tip.position; tried.shaft = shaft(tip.quaternion); tried.endMm = row.hand ? norm3(sub3(row.hand.point, tip.position)) : null;   // from where the target was drawn before the cut
      const engine = await enginePose('right');
      tried.check = {...await js(`window.__sandboxSession.removedSince(${from},'right')`), stopN: engine?.stopForceN ?? null, softN: engine?.softReactionN ?? null};
      tried.ticks.push(await tick());
      await moveBy('right', 'KeyS', 4, undefined, true);
    } else { const at = await freshPose('right', 5000); tried.tip = at?.position ?? null; tried.shaft = at && shaft(at.quaternion); tried.ticks.push(await tick()); }
    note(`target ${row.when}:`, aim.inSight ? `in sight at ${row.px.x}, ${row.px.y}` : 'not in sight, the original pixel', tried.stopped ?? tried.refused ?? tried.effect ?? 'nothing removed', tried.atStop ?? '');
  };
  /** --target: Inspect cut, a few seconds of it, and back: the view returns to the one the places were chosen in. */
  const inspectCut = async when => {
    if (!target) return;
    const before = await camera(), button = `document.querySelector('button[aria-label="Inspect cut"]')`;
    await js(`${button}?.click()`); await delay_(5000);
    const says = await js(`document.querySelector('p[aria-label="Inspect cut"]')?.textContent??null`), on = await js(`${button}?.getAttribute('aria-pressed')==='true'`);
    if (on) { await js(`${button}?.click()`); await delay_(1500); }
    (out.inspections ??= []).push({when, at: await now(), says, on, backMm: norm3(sub3((await camera()).position, before.position))});
  };
  /** --retractor: the cutter's working space as its card gives it, at the same two places of the trough each time (pixels chosen before the retractor enters): the tip is brought to
   * each, rested on it switched off, and the card's button pressed. What the card answers is kept as it stands, a refusal too. The pose beside it says whether two readings compare: the page's
   * own rule for one pose, 0.8 mm and 5 degrees. */
  const readSpaces = stage => !retractor ? null : phase('space', null, async () => {
    const when = unheld ? stage.replace(/^[^,]*/, name => UNHELD.when[name] ?? name) : stage, stays = resting && out.spaces[0];   // --rest: the tool stands where the first reading left it
    await takeHand('right');
    const aim = stays ? stays.px : target && await targetInView();
    if (target) siteState.wide ??= (await surfaceGrid(13, 2)).rows.filter(row => row?.[1] === -1).map(row => row[2]);   // the stiff parts of the whole view, once: at the first reading, before the retractor enters
    for (const [place, at] of target ? [['target', aim]] : [['A', siteState.chosen], ['trough middle', siteState.middle]]) {
      const row = {when, place, at: await now(), px: {x: Math.round(at.x), y: Math.round(at.y)}}, first = out.spaces.find(r => r.place === place && r.tip);
      out.spaces.push(row);
      try {
        if (target) row.tick = (await episode())?.newest?.revision ?? null;
        let {ok, stopped, besideMm} = stays || await cutterTo('c', row.px, target ? [] : undefined);
        if (target && !ok && !stays) { row.offered = stopped; row.hand = await steerIn(row.px); ({ok, stopped} = row.hand); }
        Object.assign(row, {ok, besideMm, stopped});
        if (ok) {
          if (!stays) row.reach = (await advanceToTouching('right', 12000)).state;
          const button = 'Right hand measure working space', space = () => card('Right', 'working space');
          await wait(() => enabled(button), 'the card offers the working space', 6000);
          row.touch = await card('Right', 'depth');
          const {position, quaternion} = await freshPose('right', 5000);
          Object.assign(row, {tip: position, shaft: shaft(quaternion), tissueN: tissueN(row.touch), holding: await card('Left', 'holding')});
          await press(button);
          if (stays) await delay_(300);   // the answer before this one can still be on the card
          await wait(async () => !/^Measuring/.test(await space() ?? 'Measuring'), 'the working space is answered', 6000);
          row.line = await space();
          if (first) {
            row.fromFirst = {mm: norm3(sub3(row.tip, first.tip)), deg: Math.acos(Math.min(1, dot3(row.shaft, first.shaft))) * 180 / Math.PI};
            row.compares = row.fromFirst.mm <= .8 && row.fromFirst.deg <= 5;
          }
        }
      } catch (error) { if (error instanceof SessionOver) throw error; row.error = String(error.message ?? error).split('\n')[0]; row.touch ??= await card('Right', 'depth'); }
      if (resting) {   // also where the card gave no reading: where the tool is drawn, what is drawn under the target's pixel, the hold's card and a still
        const {position, quaternion} = await freshPose('right', 5000), touch = await card('Right', 'depth');   // read again here: just after the change of hand the card can still say what it said of the other
        Object.assign(row, {touch, tissueN: tissueN(touch), tip: row.tip ?? position, shaft: row.shaft ?? shaft(quaternion), holding: await card('Left', 'holding'), drawnAt: await surfaceAt(row.px.x, row.px.y), still: (await shot('rest-' + out.spaces.length)).app});
      }
      note(`working space ${when}, ${place}:`, row.line ?? row.stopped ?? row.error, row.touch ?? '', row.fromFirst ? `${row.fromFirst.mm.toFixed(1)} mm and ${row.fromFirst.deg.toFixed(0)}° from the first reading` : '');
      if (target && !resting) await tryTarget(row, aim);
    }
  });
  /** --operation: tissue left standing across the trough hides the bed however far the wall is drawn, so an operator cuts it away; the cutter leaves the opening again. */
  const cutShelf = async (place, spec) => {
    const row = {at: await now(), place};
    (out.shelves ??= []).push(row);
    out.places.push({name: 'shelf', at: row.at, place});
    await takeHand('right');
    const {ok, stopped, besideMm, steered} = await cutterTo('c', place);
    Object.assign(row, {ok, stopped, besideMm, steered});
    try { row.gain = (await cutAround(spec.holdCut, 'shelf across the trough')).gain; }
    catch (error) { if (error instanceof SessionOver) throw error; row.error = String(error.message ?? error).split('\n')[0]; }
    await clearHand('right');
    await takeHand('left');
  };
  // ---- the engine's view (requestView) ----
  const capturedHeaps = new Set();
  const viewDigest = async (label, fields = ['removed', 'holds', 'fluid', 'cusaV4', 'nativeWorldV1']) => {
    if (placesFrom && out.startedAt) return null;   // a whole-state read no operator causes; the verification run has these rows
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
    try { const s = execFileSync('/usr/sbin/sysctl', ['-n', 'vm.swapusage'], {encoding: 'utf8', timeout: 2000}).trim(); const m = /used = ([\d.]+)M/.exec(s); swap = {text: s, usedMiB: m ? Number(m[1]) : null}; } catch { /* unavailable */ }
    return {at: new Date().toISOString(), loadAverage: loadavg(), swap};
  };

  // ---- the programme ----
  const programme = scenarioLib.sandboxProgramme(seed, Math.ceil(durationS / 60) + 2);
  const persistenceCycles = [], resetViews = [];
  let resetBaseline = null;
  let leftOnce = false, resetCount = 0;
  const cutterId = {value: null};

  /** --operation: the view an operator works in. The whole craniotomy fills the pane at first and a 3 mm retraction is 30 pixels of it, so the view is
   * brought closer once with Navigate and the wheel, and stays there for the whole run. */
  let closer = 1;
  const comeCloser = async () => {
    const mode = name => js(`[...document.querySelectorAll('button[aria-pressed="true"]')].some(b=>b.textContent.trim()===${q(name)})`);
    const before = await camera(), scale = c => 1 / dot3(sub3(workSurface(siteState.A0), c.position), c.forward);
    await press('Navigate'); await wait(() => mode('Navigate'), 'Navigate mode', 5000);
    // By the view, not by notches: on a display of twice the pixel density one notch goes twice as far.
    for (let i = 0; i < 20 && scale(await camera()) < 1.75 * scale(before); i++) { await wheel(-140); if (target) await delay_(600); }
    await press('Operate'); await wait(() => mode('Operate'), 'Operate mode', 5000);
    await delay_(300);
    const after = await camera();
    closer = scale(after) / scale(before);
    out.view = {closer, before, after, pxPerMm: pxPerMm(after)};
    if (mapWorkingView && !out.workingProjection) {
      // The marked site and target were chosen in the compact window.
      // Project once before excavation, never search the result for a more
      // favourable site. The recorded stroke and obstacle points stay in mm.
      const source = known.view.after, anchor = knownPlaces.find(row => row.name === 'A')?.place?.rows?.[0]?.point;
      if (!anchor) throw Error('Missing the original RAS working plane at A');
      const samples = [];
      for (const {name, place} of knownPlaces) {
        if (!place || !Number.isFinite(place.x) || !Number.isFinite(place.y)) continue;
        const sample = workingPixel(source, after, anchor, place);
        samples.push({name, ...sample});
        Object.assign(place, sample.chosen);
      }
      const mark = workingPixel(source, after, anchor, target);
      out.workingProjection = {from: known.size, anchorRasMm: anchor, samples, target: mark};
      Object.assign(target, mark.chosen);
    }
  };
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
      if (!operation) return strokes(spec.siteA, 'A strokes');
      // A is a place an operator would choose in the picture: exposed cortex, clear of the drawn vein and of the dura, with a wall above it to draw aside.
      await cutterOut();
      const near = pixelOf(await camera(), workSurface(siteState.A0)), place = await visiblePlace('A', near, {roomMm: (CAVITY.rows - 1) * CAVITY.stepMm}) ?? await visiblePlace('A without room', near);
      if (!place) throw new Error('the working view shows no exposed cortex to begin at');
      siteState.chosen = place;
      siteState.scale = pxPerMm(await camera());   // one scale for every grid, so that later looks fall on the pixels of the uncut one
      siteState.middle = {x: place.x, y: place.y - (CAVITY.rows - 1) / 2 * CAVITY.stepMm * siteState.scale};   // the blade is pointed at the cavity's middle
      siteState.entry = await surfaceAt(siteState.middle.x, siteState.middle.y);   // the surface before any cut over the trough's middle, where the blade's tip goes in
      await bedInView('uncut', true);
      const arrival = await cutBring('b', place, workSurface(siteState.A0));
      if (!arrival.ok) throw new Error(arrival.stopped ?? 'the cutter did not reach the place pointed at');
      siteState.A0 = await freshPose('right', 6000);
      out.sites.push({cycle: out.cycles.at(-1)?.index, chosen: place, A0: {position: siteState.A0.position, quaternion: siteState.A0.quaternion}});
      siteState.lanes = place.rows ??= stripRows();   // kept with the place, for a timed run or a film
      siteState.solid = place.solid ??= siteState.uncut?.rows.filter(row => row?.[1] === -1).map(row => row[2].map(v => Math.round(v * 100) / 100)) ?? [];   // the drawn vessels, dura, bone and flaps
      if (!siteState.lanes.length) throw new Error('the picture shows no tissue the cutter could reach clear of vessels, dura, bone and flaps');
      return cutAround(spec.holdCut, 'cavity at A', openCavity);
    });
    record('b', true, null);
    return r;
  };
  const stepC = async (spec, first = true) => {
    const tried = [];
    let formed = null;
    const before = await pose('left');
    if (before?.held || before?.grip) {
      out.holds.push({cycle: out.cycles.at(-1)?.index, formed: before.instrument, retainedFromEarlier: true});
      record('c', true, null);
      return {tool: before.instrument, frazierDown: grip.on};
    }
    if (first) await readSpaces('before the retractor');
    if (unheld) tried.push({tool: 'nothing held'});
    await phase('hold', 'c', async () => {
      if (unheld) { if (!resting) await cutterOut(); await sleep(UNHELD.holdS * 1000); }
      for (const tool of unheld ? [] : operation ? spec.hold.tools.slice(0, 1) : spec.hold.tools) {
        guard();
        const row = {tool};
        tried.push(row);
        let frazierDown = false;
        try {
          // Clear the cutter so its shaft and handpiece cannot stop the blade before it loads tissue.
          if (native && !resting) row.cutterOut = await clearHand('right');
          for (const shelf of operation ? knownPlaces?.filter(at => at.name === 'shelf') ?? [] : []) await cutShelf(shelf.place, spec);
          await contactStill('before-load');
          siteState.before = out.contactStills?.['before-load']?.bed;
          await takeHand('left');
          await trayExchange('left', tool);
          await handsNow('before reaching with the ' + tool);
          // The tray change brought the tool to the working point; a hand still outside is brought by F. Then advance until the cue says touching.
          row.entry = await enterField('left');
          // A wide blade meeting the opening rim stops with UNSUPPORTED_MATERIAL.
          if (siteState.A0?.position) {
            const cam = await camera();
            out.holdCamera ??= cam;
            // The native world's tools are solid against each other: at 9 mm the cutter still works beside the blade without touching it.
            const holdOffsetMm = operation ? 0 : native ? 9 : 6;
            row.holdOffsetMm = holdOffsetMm;
            // The handle is leaned 10 degrees below the line of sight (on it, it would stand before the bed; leaned up first, it came against the folded scalp) and turned
            // straight at the eye, so that the blade shows its edge (the upright way: `WAYS`). Where the picture shows that it does not turn there it is lowered 10 degrees more and turned again.
            // Where the card names scalp or bone against the shaft on the way in, the other wall is tried. A timed run or a film starts with the way that held in the verification run.
            const earlier = operation ? knownPlaces?.find(at => at.name === 'wall drawn aside')?.place : null, met = text => /(scalp|galea|bone)[^·]* against the shaft/i.exec(text ?? '')?.[0] ?? null;
            let way = {...WAYS[siteState.way ?? retractor ?? 'leaned'], ...earlier?.handle};
            const lower = at => ({...at, upDeg: at.upDeg - 10});
            const holdAt = async ([right, up]) => {
              const target = workSurface(siteState.A0).map((v, i) => v + holdOffsetMm * (right * cam.right[i] + up * cam.up[i]));
              const cavity = operation ? siteState.middle : null, aimed = cavity ? {px: cavity} : await aimAt(target, siteState.A0);
              (out.aims ??= []).push({step: 'c', cycle: out.cycles.at(-1)?.index, side: [right, up], target, ...aimed});
              const bringBlade = () => bringAt('left', aimed.px).then(r => ({ok: r.ok, stopped: r.stopped, ms: r.ms, side: [right, up]}))
                .catch(e => ({error: String(e.message ?? e).split('\n')[0], side: [right, up]}));
              let place = await bringBlade();
              // The tray change can leave the blade over the very place pointed at, and the card says so: draw it back and point again.
              if (operation && /own instrument/.test(place.stopped ?? '')) { const cleared = await clearHand('left'); place = {...await bringBlade(), cleared}; }
              if (!place.ok) return place;
              place.reach = await advanceToTouching('left', 12000);
              if (operation) {
                // The cavity is longer than wide (3 to 5 mm between dura and bone here): a 6 mm blade across it presses both rims in and opens nothing. So the
                // blade's handle is leaned below the line of sight, the blade turned with E until its face lies along the long wall and its edge toward the eye, and only then taken in.
                await moveBy('left', 'KeyS', 3);
                const lean = async () => handleLean((await freshPose('left', 5000)).quaternion, cam);
                for (place.turns = [];; way = lower(way)) {
                  const up_ = Math.sign(way.upDeg - (await lean()).up);
                  await turnTool('left', up_ > 0 ? 'ArrowUp' : 'ArrowDown', now_ => (handleLean(now_, cam).up - way.upDeg) * up_ >= 0);
                  const off = (await lean()).right - way.rightDeg, back = Math.sign(off);
                  if (Math.abs(off) > 3) await turnTool('left', back > 0 ? 'ArrowLeft' : 'ArrowRight', now_ => (handleLean(now_, cam).right - way.rightDeg) * back <= 0);
                  place.way = way;
                  place.turns.push({...way, handle: await lean(), card: await effectText('left')});
                  if (Math.abs(place.turns.at(-1).handle.right - way.rightDeg) <= 5 || way.upDeg <= BLADE.handleLowestDeg) break;
                }
                const faceOff = quaternion => dot3(acrossShaft(quaternion), cam.right), from = faceOff((await freshPose('left', 5000)).quaternion);
                if (Math.abs(from) > .1) await turnTool('left', 'KeyE', now_ => faceOff(now_) * from <= 0 || Math.abs(faceOff(now_)) < .04);
                const turned = (await freshPose('left', 5000)).quaternion;
                place.turned = {faceOffDeg: Math.asin(faceOff(turned)) * 180 / Math.PI, handle: handleLean(turned, cam)};
                // Turned and leaned, the blade is no longer over the cavity: the arrow keys bring it to the line that ends under the place first pointed at, as deep as the way asks, moved clear of what
                // the picture shows of vessels, dura, bone and flaps where such a line is found.
                const under = siteState.entry.map((v, i) => v + way.deepMm * cam.forward[i]), [toRight, toUp] = (place.moved = bladeMove(turned, under, cam)) ?? [0, 0];
                const goal = under.map((v, i) => v + toRight * cam.right[i] + toUp * cam.up[i]), offLine = async () => {
                  const now_ = await freshPose('left', 5000), in_ = shaft(now_.quaternion), rest = sub3(goal, now_.position), mm = dot3(rest, cam.forward) / dot3(in_, cam.forward);
                  return {right: dot3(rest, cam.right) - mm * dot3(in_, cam.right), up: dot3(rest, cam.up) - mm * dot3(in_, cam.up), mm};
                };
                place.offLine = [await offLine()];
                for (let k = 0; k < 2; k++) {
                  const off = place.offLine.at(-1);
                  if (Math.abs(off.right) > .4) await moveBy('left', off.right > 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(off.right));
                  if (Math.abs(off.up) > .4) await moveBy('left', off.up > 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(off.up));
                  place.offLine.push(await offLine());
                }
                // Stopped on something stiff no more than 1.5 mm short, it is in the trough: it is lifted off that and used. Stopped sooner, it is drawn back out
                // and tried beside that line.
                place.lines = [];
                for (const line of [[0, 0], [0, 1.5], [0, -1.5], [1, 0]]) {
                  const last = place.lines.at(-1), step = line.map((v, i) => v - (last?.at[i] ?? 0));
                  if (last) {
                    await moveBy('left', 'KeyS', last.insertedMm);
                    for (const [mm, plus, minus] of [[step[0], 'ArrowRight', 'ArrowLeft'], [step[1], 'ArrowUp', 'ArrowDown']]) if (mm) await moveBy('left', mm > 0 ? plus : minus, Math.abs(mm));
                  }
                  // A blade that stands on the floor (0.3 N on the card) is not pressed in: it is lifted until the card says the tissue has let it go.
                  const into = await drawAside('left', 'KeyW', Math.max(1, (await offLine()).mm), text => tissueN(text) >= .3), stiff = stopsAt(into.stopped, .1), shortMm = (await offLine()).mm;
                  place.lines.push({at: line, stiff, card: into.card, insertedMm: into.movedMm, shortMm});
                  if (shortMm > 1.5) {
                    await delay_(700);
                    if (place.met = met(await card('Left', 'depth'))) return place;
                    if (stiff) continue;
                  }
                  if (stiff) place.lifted = await drawAside('left', 'KeyS', .5);
                  else if (tissueN(into.card) >= .1) place.lifted = await moveBy('left', 'KeyS', 3, text => tissueN(text) < .05);
                  break;
                }
                // The wall is drawn away from the cavity's middle, as far as the way asks and then on a millimetre at a time, 3 mm at most, until the card reads a load.
                const wall = right > 0 ? 'ArrowRight' : 'ArrowLeft';
                place.aside = [await drawAside('left', wall, way.asideMm)];
                while (place.aside.length < 4 && tissueN(place.aside.at(-1).card) < BLADE.loadN && !stopsAt(place.aside.at(-1).stopped, .1)) place.aside.push(await drawAside('left', wall, 1));
                // The hold rests on soft tissue only: while the card gives a stop force in newtons the blade is let back by the shortest press, about 0.3 mm. The
                // card may still name what the blade is in contact with after that, with no stop force; that name alone does not send the blade further back.
                const ease = right > 0 ? 'ArrowLeft' : 'ArrowRight', pushed = async () => {
                  for (const began = Date.now();; await sleep(100)) {
                    if (cardStop(await card(cap('left'), 'depth')).kind === 'none') return false;
                    if (Date.now() - began > 600) return true;
                  }
                };
                // Let back too far for the load the hold must have, it is drawn by the shortest press and let back again, three times at most.
                place.letBack = [];
                const letBack = async () => { for (let n = 0; n < 7 && await pushed(); n++) place.letBack.push(await drawAside('left', ease, .3)); };
                await letBack();
                for (let k = 0; k < 3 && tissueN(await card(cap('left'), 'depth')) < BLADE.loadN; k++) { place.aside.push(await drawAside('left', wall, .3)); await letBack(); }
                siteState.ease = {code: ease, mm: place.aside.reduce((sum, row) => sum + row.movedMm, 0) - place.letBack.reduce((sum, row) => sum + row.movedMm, 0)};
                // Held with G where it stands, since it carries the wall. Judged then, by the load the card reads on the hold and, where the run reads it, by the
                // picture: more of the bed must be in view than before the blade.
                siteState.holdAt = await now();
                await takeHoldG(siteState.holdAt);
                const held = await card('Left', 'holding'), before = siteState.before;
                place.loadN = Number(/([\d.]+) N/.exec(held ?? '')?.[1] ?? 0);
                place.holding = held;
                place.bed = await bedInView('blade drawn aside and held');
                const opened = !(place.bed?.bedMm2 >= 0 && before?.bedMm2 >= 0) || place.bed.bedMm2 >= before.bedMm2 + BLADE.openedMm2;
                place.press = {state: place.loadN < BLADE.loadN ? 'no load on the card' : opened ? 'loaded' : 'loaded, but it does not open the bed'};
                if (place.press.state === 'loaded') out.places.push({name: 'wall drawn aside', at: await now(), place: {side: [right, up], handle: way}});
                else {
                  await letHoldGo();
                  await drawAside('left', siteState.ease.code, siteState.ease.mm);
                  await moveBy('left', 'KeyS', 8);
                }
              } else if (native) place.press = await pressToLoad('left');
              return place;
            };
            // Below and above A in the image, along the exposed cortex, then on either side toward the dura, then closer, until the blade rests on tissue that yields: a blade that meets a vessel, the dura or
            // the other tool is stopped there (the card says on what), and a surgeon tries the next place. The image-left entry at this exposure
            // repeatedly stalls on the rim. A retractor the bring stopped is drawn back out by the app and is never asked to hold from outside the head.
            const side = native ? 1 : -1, known = earlier?.side, places = operation ? known ? [known] : [[-1, 0], [1, 0]] : native ? [[0, -1], [0, 1], [side, 0], [-side, 0], [0, -.7], [0, .7]] : [[side, 0], [-side, 0]];
            row.places = [];
            for (const at of places) {
              row.places.push(await holdAt(at));
              if (native ? row.places.at(-1).press?.state === 'loaded' : row.places.at(-1).ok) break;
              // A loaded hold that uncovered less than it should: the blade comes out and the operator looks. A shelf across the trough is cut away and the same wall drawn
              // once more, judged against the bed as it is after that cut. A second failure is the step's.
              if (!/does not open the bed/.test(row.places.at(-1).press?.state ?? '')) continue;
              await clearHand('left');
              siteState.before = await bedInView('after a hold that opened too little');
              if (!siteState.before?.shelf) continue;
              for (let k = 0; k < 3 && siteState.before?.shelf; k++) { await cutShelf(siteState.before.shelf, spec); siteState.before = await bedInView('shelf cut away'); }
              row.places.push(await holdAt(at));
              break;
            }
            row.holdPoint = row.places.at(-1);
            if (operation && row.holdPoint.press?.state !== 'loaded') throw new Error('retraction does not open the bed here: ' + row.places.map(at => at.press?.state ?? at.met ?? at.stopped ?? at.error).join(' / '));
            if (!row.holdPoint.ok && !row.places.some(at => at.ok)) throw new Error('no reachable hold site beside A: ' + row.places.map(at => at.stopped ?? at.error ?? 'stopped').join(' / '));
            row.reach = row.holdPoint.reach;
          }
          row.reach ??= await advanceToTouching('left', 12000);
          // --contact-steps (R2): sustained manipulation, about 20 small steers of the loaded blade, back and forth, so the clock of a tool moved under
          // load has enough matched inputs. Before G: moving a placed tool takes it back into the hand (the engine's rule), which ended every hold here.
          if (contactSteps) {
            const codes = ['ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown'], from = await pose('left');
            for (let k = 0; k < 20; k++) { guard(); await holdKey(codes[(k % 2) + 2 * ((k >> 3) % 2)], 140); await delay_(260); }
            const to = await pose('left');
            (out.contactSteps ??= []).push({step: 'loaded steers', cycle: out.cycles.at(-1)?.index, steers: 20, softN: [from?.softReactionN ?? null, to?.softReactionN ?? null]});
          }
          await handsNow('after reaching with the ' + tool);
          const at = operation ? siteState.holdAt : await now();
          if (tool === 'frazier_suction') { await key('KeyG', true); frazierDown = true; grip.on = true; await delay_(spec.hold.holdMs); }
          else if (!operation) await takeHoldG(at);
          if (tool !== 'frazier_suction' && !operation) {
            const ended = (await goalEnds(at)).find(g => g.slot === 'left' && g.goal === 'hold');
            row.endRevision = ended?.revision ?? null;
            row.poseCaughtUp = await poseAtLeast(ended?.revision);
            row.poseTrace = [];
            for (let k = 0; k < 8; k++) { const e = await episode(), l = e?.newest?.left; row.poseTrace.push({revision: e?.newest?.revision, held: l?.held, grip: l?.grip, contact: l?.contact, placed: l?.placed ?? null}); await delay_(100); }
          }
          const shown = await pose('left'), p = operation ? await enginePose('left') : shown;   // the hand holds when its card says so; the engine's load and flags are kept beside it
          Object.assign(row, {cueAtG: row.reach?.state ?? null, held: !!(shown?.held || shown?.grip), holdN: p?.placedReactionN ?? null, holding: await card('Left', 'holding'), effect: await effectText('left'), ends: (await goalEnds(at)).filter(g => g.slot === 'left')});
          row.poseAfter = p ? {held: p.held, grip: p.grip, contact: p.contact, placed: p.placed ?? null, at: await now()} : null;
        } catch (error) {
          if (error instanceof SessionOver) throw error;
          row.error = String(error.message ?? error).split('\n')[0].slice(0, 600);
          if (ctx.shot) row.shot = await ctx.shot('session-c-error-' + tool).catch(() => null);
          row.held = false;
        }
        if (row.held) { formed = {tool, frazierDown, holdN: row.holdN}; break; }
        if (frazierDown) { grip.on = false; await key('KeyG', false).catch(() => {}); }
        row.cleared = await clearHand('left');
      }
    });
    out.holds.push({cycle: out.cycles.at(-1)?.index, tried, formed: formed?.tool ?? null});
    if (formed) out.holdKind = formed.tool;
    if (formed || unheld) { await contactStill('under-load'); if (cross) await bedInView(`under the ${siteState.way} hold`, true);
    await readSpaces('under the hold' + round()); }
    // Pointed at the cut: F without a pointer aims at the withdrawn tip, in the open.
    if (native && siteState.A0 && !resting) await phase('hold', 'c', async () => {
      const at = workSurface(siteState.A0), opening = operation ? siteState.cutAt = (siteState.spent = [], await tissueInView()) ?? siteState.chosen : null;   // tissue in sight beside the blade, nearest to the place first cut at
      const aim = opening ? {px: opening} : await aimAt(at, siteState.A0), {ok, stopped, ms, besideMm, steered} = opening ? await cutterTo('c', opening) : await cutBring('c', aim.px, at);
      tried.at(-1).cutterBack = {ok, stopped, ms, opening, besideMm, steered};
    });
    if (unheld) return null;
    const slack = native && formed?.tool === 'brain_retractor' && !(formed.holdN >= .005) ? `the hold carries no load: ${tried.at(-1).holding ?? formed.holdN}` : null;
    record('c', !!formed && !slack, formed ? slack : 'no hold formed: ' + tried.map(t => `${t.tool} ${t.error ?? t.holding ?? t.effect ?? 'nothing held'}`).join('; '));
    return formed;
  };
  /** What the hand card counted over a series of cuts, mm3. */
  const cardMm3 = r => r.rows.reduce((sum, row) => sum + removedMm3(row.effect), 0);
  const stepD = async (spec, formed) => {
    const load = async () => { const e = await episode(), l = e?.newest?.left, shown = operation ? await pose('left') : l; return {revision: e?.newest?.revision ?? null, placedN: l?.placedReactionN ?? null, held: !!(shown?.held || shown?.grip)}; };
    const loads = [await load()];
    (out.holdLoads ??= []).push({cycle: out.cycles.at(-1)?.index, loads});
    let loadedS = 0;
    const r = await phase('hold-cut', 'd', async () => {
      await takeHand('right');
      // The sustained cuts go on from another direction when no line is open around one place.
      const loadedMs = operation ? 60000 : contactSteps ? 30000 : 0;
      // The cutter leaves the field for a look and comes back, to the place it left when nothing else is in sight. That time is not loaded cutting.
      let lookingMs = 0;
      const lookAgain = async () => {
        const from = Date.now();
        try {
          siteState.spent.push(siteState.cutAt);
          await cutterOut();
          const px = await tissueInView(), {besideMm, steered} = await cutterTo('d', siteState.cutAt = px ?? siteState.cutAt);
          Object.assign(out.loadedPlaces.at(-1), {besideMm, steered});
          return !!px;
        } finally { lookingMs += Date.now() - from; }
      };
      const tryStrokes = async (spec_, label) => {
        try { return await cutAround(spec_, label, deepStrokes, enoughCut, operation ? lookAgain : null); }
        catch (error) {
          if (error instanceof SessionOver || !(formed || unheld) || !loadedMs) throw error;
          (out.refusedStrokes ??= []).push({label, reason: String(error.message ?? error).split('\n')[0]});
          return {rows: [], gain: 0};
        }
      };
      let first = null;
      const began = Date.now(), elapsed = () => Date.now() - began, cutting = () => elapsed() - lookingMs;
      // Enough was cut under the load: --operation then looks for no further line beside a closed one.
      const enoughCut = () => operation && !!first && cutting() >= loadedMs && cardMm3(first) >= 10;
      first = await tryStrokes(spec.holdCut, unheld ? 'cut deeper with nothing held' : 'cut deeper with the hold');
      loads.push(await load());
      // Loaded cutting: deeper CUSA strokes beside the holding retractor from the first one, for 60 s (--operation) or 30 s (--contact-steps), seeded from this cycle's stroke.
      if (!loadedMs) return first;
      // --operation goes on until the card has counted the 10 mm3 the step asks for, for 120 s at most, looks included.
      for (let k = 1; (unheld ? first.rows.length < UNHELD.cuts : cutting() < loadedMs || operation && cardMm3(first) < 10) && (!operation || elapsed() < 2 * loadedMs) && (unheld || loads.every(row => row.held)); k++) {   // a stroke takes 8 to 12 s
        guard();
        const extra = await tryStrokes({...spec.holdCut, azimuthDeg: (spec.holdCut.azimuthDeg + 137 * k) % 360}, (unheld ? 'unheld cut ' : 'loaded cut ') + k);
        first.rows.push(...extra.rows); first.gain += extra.gain;
        loads.push(await load());
      }
      (out.contactSteps ??= []).push({step: unheld ? 'unheld cut' : 'loaded cut', cycle: out.cycles.at(-1)?.index, strokes: first.rows.length, seconds: loadedS = cutting() / 1000, lookingS: lookingMs / 1000});
      await contactStill('loaded-cut');
      return first;
    });
    const p = await pose('left'), still = !!(p?.held || p?.grip) && loads.every(row => row.held);
    // --operation: less than 60 s of loaded cutting, or a card that adds up to less than 10 mm3, is not the cutting under a hold that the step asks for.
    const removedMm3 = cardMm3(r), enough = !operation || removedMm3 >= 10 && loadedS >= 60;
    if (operation) out.loadedCutMm3 = removedMm3;
    if (formed && still || unheld) await readSpaces('after the loaded cuts');
    if (unheld) { record('d', r.rows.length >= UNHELD.cuts, `${r.rows.length} of ${UNHELD.cuts} cuts were made with nothing held`); return r; }
    record('d', !!formed && still && enough, !formed ? 'there was no retained hold' : !still ? 'the hold was lost during the cut' : enough ? null : `only ${removedMm3.toFixed(1)} mm³ removed in ${loadedS.toFixed(0)} s of cutting under the hold`);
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
  // A step that needs the cutter at the standoff first makes sure it is in the hand (a refused tool change leaves the last tool there) and in the field.
  const ensureInField = async step => {
    await trayExchange('right', cutterId.value);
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
      // One continuous operation goes on down the exposed strip, away from the rim that the wall was drawn toward.
      if (operation) radial = cam.up.map(v => -v);
      if (operation) await cutterOut();
      const siteB3 = ref.position.map((v, i) => v + spec.siteB.distanceMm * radial[i]);
      const seen = operation ? await visiblePlace('B', pixelOf(cam, workSurface({...ref, position: siteB3})), {reachMm: 3.7}) : null, aimed = seen ? {px: seen} : await aimAt(siteB3, ref);
      (out.aims ??= []).push({step: 'f', cycle: out.cycles.at(-1)?.index, target: siteB3, ...aimed});
      const brought = await cutBring('f', aimed.px, siteB3, result.entry?.outcome);
      const p = (await pose('right')).position;
      result.reachedMm = norm3(lateralOf(sub3(p, ref.position), axis));
      result.requestedMm = spec.siteB.distanceMm;
      const moved = {ok: brought.ok, errorMm: Math.abs(result.reachedMm - spec.siteB.distanceMm), reason: brought.stopped ?? undefined};
      result.move = {ok: moved.ok, errorMm: moved.errorMm, reason: moved.reason, viaF: true};
      if (native && !moved.ok) throw new Error(moved.reason ?? 'the cutter did not reach B');
      if (!moved.ok) return;
      const pointed = [aimed.px], r = operation ? await cutAround({...spec.revisit, azimuthDeg: spec.siteB.strokes[0].azimuthDeg}, 'B strokes', deepStrokes, undefined, () => pointNearby('f', pointed))
        : await cutAround(spec.siteB.strokes, 'B strokes', strokes);
      result.gain = r.gain;
    });
    const furthest = operation ? 16 : 11, near = result.reachedMm >= 5 && result.reachedMm <= furthest;   // the operation's second site is wherever the strip is open further down
    record('f', near, result.error ?? (near ? null : `reached ${result.reachedMm?.toFixed?.(1)} mm from A, not 5 to ${furthest}`));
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
      const cavity = operation ? siteState.chosen : null, aimed = cavity ? {px: cavity} : await aimAt(workSurface(ref), ref);
      (out.aims ??= []).push({step: 'g', cycle: out.cycles.at(-1)?.index, target: workSurface(ref), ...aimed});
      const from = await pose('right');
      const brought = await cutBring('g', aimed.px, workSurface(ref), result.entry?.outcome);
      if (bringRecoveryTrial && brought.stopped && brought.outcome)
        result.trial = {from, px: aimed.px, refusal: brought.outcome};
      // A pixel can land on the cavity wall beside A. Correct that lateral
      // miss at the stand-off, before W would carry the face onto a vessel.
      // Use the camera axes and the native held-key speed. Measure the result
      // from the hand itself, including any resistance during the correction.
      // --operation points into a deep cavity, where the app may take a registered site several millimetres beside: the tip is steered back over A.
      let pa = (await pose('right'))?.position;
      const axis = shaft(ref.quaternion);
      if (native && brought.ok && pa) {
        const correction = await steerOver(ref.position, pa, axis, cam, operation ? 10 : 3);
        if (correction) {
          (out.returnCorrections ??= []).push({cycle: out.cycles.at(-1)?.index, ...correction});
          pa = correction.after;
        }
      }
      const errMm = pa ? norm3(lateralOf(sub3(pa, ref.position), axis)) : null;
      const moved = {ok: brought.ok && errMm !== null && errMm <= 3, errorMm: errMm, reason: brought.stopped ?? (errMm > 3 ? 'F brought it ' + errMm.toFixed(1) + ' mm from A' : undefined)};
      result.move = {ok: moved.ok, errorMm: moved.errorMm, reason: moved.reason, viaF: true};
      views.back = await viewDigest('back-at-A');
      if (!moved.ok) return;
      const r = await cutAround(spec.revisit, 'deeper cut back at A');
      result.gain = r.gain;
      await delay_(600);
      if ((out.cycles.at(-1)?.index ?? 0) === 0) views.after = await viewDigest('after-cut-at-A');
    });
    record('g', !!result.move?.ok, result.move?.ok ? null : 'did not return to A: ' + (result.move?.reason ?? `error ${result.move?.errorMm?.toFixed?.(1)} mm`));
    if (result.trial) await phase('bring-recovery-trial', null, () => trialReturn(ref, result.trial.from, result.trial.px, result.trial.refusal));
    return result;
  };
  // --operation: the hold is let go (G), the blade drawn out of the field and the tissue watched for 6 s. What comes back is read from the displayed
  // surface under the place the blade pressed.
  const stepR = async () => {
    if (unheld) { await phase('hold', 'r', () => sleep(UNHELD.releaseS * 1000)); return void await readSpaces('after the release' + round()); }
    const result = {surface: []};
    await phase('hold', 'r', async () => {
      await takeHand('left');
      const at = await pose('left'), px = at?.position ? pixelOf(await camera(), at.position) : null, t0 = await now();
      const read = async when => { if (px && !placesFrom) result.surface.push({when, ms: (await now()) - t0, ras: await surfaceAt(Math.round(px.x), Math.round(px.y))}); };
      await read('held');
      await letHoldGo();
      await delay_(300);
      result.released = !(await pose('left'))?.held;
      // The blade is back in the hand, still loaded: it goes back the way it was drawn and only then out along its shaft.
      if ((await freshPose('left', 5000))?.inserted) {
        result.easedBack = siteState.ease && await drawAside('left', siteState.ease.code, siteState.ease.mm);
        await read('eased back');
      }
      result.cleared = await clearHand('left');
      for (let k = 0; k < 6; k++) { await read('released'); await sleep(1000); }
      // --cross: the tissue is watched until two looks at the bed agree (0.3 mm2 and 0.1 mm of its width), 40 s at most, so that the next hold does not start on tissue still coming back.
      for (let last = null, from = Date.now(); cross && Date.now() - from < 40000; await sleep(3000)) {
        const bed = await bedInView(`released, ${siteState.way}`, true);
        if (last && bed && Math.abs(bed.bedMm2 - last.bedMm2) <= .3 && Math.abs(bed.widthMm - last.widthMm) <= .1) break;
        last = bed;
      }
      await read('released');
      await contactStill('after-release');
    });
    const out_ = !(await pose('left'))?.inserted;
    record('r', result.released && out_, !result.released ? 'G did not let the hold go' : out_ ? null : result.cleared?.reason ?? 'the blade stayed in the field');
    out.release = result;
    await readSpaces('after the release' + round());
  };
  // --operation: cutter, suction, cutter in one hand. The cavity the first cutter left must still be there for the second.
  const stepT = async spec => {
    const result = {};
    await phase('fluid', 't', async () => {
      if (target) { await cutterOut(); await cutBring('t', await middleOfOpening('before the tool change') ?? siteState.chosen); }   // the last attempt can have left the tip in the open, where the next tool is brought to
      const cavity = async () => placesFrom ? (await removal())?.cells ?? null : (await viewDigest('tool exchange'))?.removedSubSamples ?? null;
      // The tool change brings the tool to the hand's last tip, which can hang in the open: then point at the cavity and press F.
      const enter = async () => {
        const entry = await enterField('right');
        if (entry.ok || !siteState.A0) return entry;
        await cutterOut();
        const again = await cutBring('t', await middleOfOpening('tool change at A') ?? (await aimAt(workSurface(siteState.A0), siteState.A0)).px);
        return {...entry, ok: again.ok, stopped: again.stopped, pointed: true};
      };
      result.before = await cavity();
      result.suction = await trayExchange('right', 'frazier_suction');
      result.entry = await enter();
      await advanceToTouching('right', 15000);
      await holdKey('Space', spec.fluid.aspirateMs);
      result.suctionEffect = await effectText('right');
      result.cutter = await trayExchange('right', cutterId.value);
      result.back = await enter();
      result.after = await cavity();
    });
    out.exchangeInHand = result;
    record('t', result.entry?.ok && result.back?.ok && result.before !== null && result.after >= result.before,
      !result.entry?.ok || !result.back?.ok ? 'a tool did not reach the field: ' + (result.entry?.stopped ?? result.back?.stopped ?? 'no reason given')
        : `the cavity was ${result.before} ${placesFrom ? 'drawn cells' : 'sub-samples'} before and ${result.after} after`);
  };
  /** --operation: one continuous run on one field, in the order an operator would work. Late cavity work goes on until the duration ends. Every place is
   * a pixel of the working view beside where the operator's own tool worked, and every decision is read from the hand cards, the drawn surfaces and the tools as drawn; the engine's
   * values in the record only check it (`readings`). */
  const OPERATION_STEPS = [['a', 'idle'], ['b', 'CUSA strokes at site A'], ['c', 'retractor pressed and held with G'], ['d', 'at least 60 s of CUSA cuts beside the loaded hold'],
    ['r', 'hold released, tissue watched'], ['t', 'CUSA, suction, CUSA in one hand'], ['f', 'cut at site B'], ['g', 'return to A and cut deeper'], ['k', 'late cavity work']].filter(([id]) => !(unheld && 'cr'.includes(id))).map(([id, name]) => ({id, name: unheld && id === 'd' ? `${UNHELD.cuts} CUSA cuts with nothing held` : name}));
  const replay = async () => {
    const recorded = JSON.parse(require('node:fs').readFileSync(require('node:path').join(process.env.RESECTIONLAB_NATIVE_REPLAY_INPUTS, 'recording.json'), 'utf8'));
    siteState.A0 = await pose('right');
    await phase('view', null, comeCloser);
    const row = out.replay = {revision: recorded.revision, recordedDigest: recorded.finalDigest, firstCommand: recorded.log[0][0], viewAt: (await episode()).newest.revision,
      switched, switchTicks, switchPhase};
    if (row.viewAt >= row.firstCommand) throw Error('the working view was set after the first recorded command');
    if (switched) await js(`(() => {
      const s=window.__sandboxSession,names=${q(switched)},rows=s.switches=[];let on=false;
      document.addEventListener('surgical-accepted-pose',e=>{
        const revision=e.detail.quantum,next=(Math.floor(revision/${switchTicks})+${switchPhase})%2===1;
        if(next===on&&rows.length)return;
        on=next;globalThis.__resectionlabSwitchPaths(on?names:[]);rows.push([performance.now(),revision,on]);
      });
    })()`);
    await phase('operate', null, () => wait(async () => ((await episode())?.newest?.revision ?? 0) >= recorded.revision, 'the end of the recording', (durationS + 60) * 1000));
    await sleep(1500);
    if (switched) {
      row.switches = await js('window.__sandboxSession.switches');
      await js('globalThis.__resectionlabSwitchPaths([])');
    }
    // The states of two runs are the same work only if they have one digest.
    row.digest = (await js(`window.__sandboxSession.view(['nativeWorldV1'])`)).native?.digest ?? null;
    // At rest on the last state: each switchable path, drawn in full, against the current one.
    if (process.argv.includes('--check-switches') && shot) {
      row.stills = [];
      for (const name of [null, ...value('--check-switches').split(','), null]) {
        await js(`globalThis.__resectionlabSwitchPaths(${q([...name ? [name] : [], 'native-full-redraw'])})`);
        await sleep(1200);
        row.stills.push({name, ...await shot('switch-' + row.stills.length + '-' + (name ?? 'current'))});
      }
      await js('globalThis.__resectionlabSwitchPaths([])');
    }
    out.compared = true;
  };
  const operate = async (spec, run, views) => {
    await phase('view', null, comeCloser);
    await run('b', () => stepB(spec));
    if (target) { await cutterOut(); await inspectCut('before the retractor'); }
    if (cross || resting) {
      if (cross) await bedInView('before the first hold', true);
      for (const [k, way] of (cross ? [retractor, retractor === 'upright' ? 'leaned' : 'upright'] : Array(resting).fill(retractor)).entries()) {
        Object.assign(siteState, {way, cycle: k + 1});
        if (await run('c', () => stepC(spec, !k)) || unheld) await run('r', () => stepR());
      }
      if (recut) await run('k', async () => {
        const r = await phase('cut', 'k', async () => {
          await cutterOut();
          // A cut from the floor of the open cavity would time the tip's way through the air. Uncut tissue answers a press at once.
          const down = mm => mm * siteState.scale, {x, y} = siteState.chosen, place = {x, y: Math.round(y - down(CAVITY.rows * CAVITY.stepMm))};
          const uncut = await phase('surface', null, () => surfaceGrid(14, .55, {x, y: place.y - down((CAVITY.rows - 1) / 2 * CAVITY.stepMm)}), {excluded: true});
          const point = uncut.rows[29 * 14 + 14]?.[2];
          siteState.uncut = uncut;
          siteState.lanes = stripRows().slice(0, 4);   // the working view ends above them
          out.places.push({name: 'A, carried on', at: await now(), place: {...place, rows: siteState.lanes}});
          if (!point || siteState.lanes.length < 4) throw new Error('the picture shows too little uncut tissue above the trough');
          const arrival = await cutBring('k', place, point);
          if (!arrival.ok) throw new Error(arrival.stopped ?? 'the cutter did not reach the tissue above the trough');
          return cutAround(spec.holdCut, 'trough at A, carried on', openCavity);
        });
        record('k', true, null);
        return r;
      });
      await cutterOut(); await inspectCut('at the end'); await sleep(4000);
      return void (out.compared = true);
    }
    const formed = await run('c', () => stepC(spec));
    await run('d', () => stepD(spec, formed));
    await run('r', () => stepR());
    await run('t', () => stepT(spec));
    views.leave = await viewDigest('leaving-A').catch(() => null);
    await run('f', () => stepF(spec, siteState.A0));
    await run('g', () => stepG(spec, siteState.A0, views));
    await contactStill('on-return');
    if (target) {
      await readSpaces('at the end');
      await cutterOut(); await inspectCut('at the end'); await sleep(4000);
      return void (out.compared = true);
    }
    for (let k = 1; ; k++) await run('k', async () => {
      const r = await phase('cut', 'k', () => cutAround({...spec.revisit, azimuthDeg: (spec.revisit.azimuthDeg + 137 * k) % 360}, 'late cavity work ' + k));
      record('k', true, null);
      return r;
    });
  };
  // E1 DEVELOPMENT EVIDENCE ONLY. Point at the visible strip after the microscope turn. Only the drawn
  // tip, camera, surface under the pointer, hand card and elapsed time guide the ordinary inputs.
  const stepExtraction = async () => {
    const [x, y, side = 0, depth = 1.8, jaws = 7] = process.argv[process.argv.indexOf('--extract-pixel') + 1].split(',').map(Number);
    const report = out.extraction = {status: 'DEVELOPMENT EVIDENCE ONLY · unaudited', x, y, side, depth, jaws, marks: [], presses: []};
    const continuous = process.argv.includes('--extraction-take');
    const recover = process.argv.includes('--recover');
    const basal = process.argv.includes('--free-first');
    const supportCut = process.argv.includes('--under-load');
    // --lump HX,HY,LAPS,DZ,OPEN,GRAB[,OX,OY]: cut first. A square trench HX x HY mm either side of the pointed place in the picture's axes,
    // LAPS laps DZ mm apart, then forceps OPEN mm wide over the lump and G, whose own 4 mm stroke ends GRAB mm below the pointed surface.
    const lump = process.argv.includes('--lump') ? process.argv[process.argv.indexOf('--lump') + 1].split(',').map(Number) : null;
    // --cap LAYERS,HX,HY: first take the layers above the lump off in rows 1.6 mm apart; the trench and the grasp then start from that floor.
    const cap_ = process.argv.includes('--cap') ? process.argv[process.argv.indexOf('--cap') + 1].split(',').map(Number) : null;
    // --let-go RIGHT,UP[,PAN]: where the piece is let go, mm from the working place as the close view shows it, after the camera went PAN px across.
    // The place is pointed at on uncovered bone once it is in the picture; the piece is carried 9 mm above it and lowered to 3 mm.
    const letGo = process.argv.includes('--let-go') ? process.argv[process.argv.indexOf('--let-go') + 1].split(',').map(Number) : null;
    if (lump && (basal || supportCut || !recover)) throw Error('--lump goes with --extraction-take --recover');
    if (basal && supportCut) throw Error('The two cut orders need separate sessions');
    let framing = 0, retries = 0, depthBelow = 0, plumb = null;   // plumb: one way down for two hands that lean differently
    let working = 'right';
    // --two-hands: the forceps wait in the left hand while the right hand cuts; the right hand then withdraws its cutter.
    const twoHands = process.argv.includes('--two-hands');
    // --both-hands (take 10): the left forceps hold attached tumour under traction while the right hand works at its base; both hands' keys are down at once.
    const bothHands = process.argv.includes('--both-hands');
    if (twoHands || bothHands) report.hand = 'left';
    const words = (slot = working) => js(`[...document.querySelectorAll('[data-hand="${slot}"] small,[data-hand="${slot}"] [role="alert"]')].map(e=>e.innerText).join(' | ')`);
    const mark = async (name, still = true) => {
      await sleep(300);
      const row = {name, at: await now(), words: await words('right'), leftWords: await words('left'), drawn: await pose('right'), leftDrawn: await pose('left')};
      // Scoring only. No operator decision reads the marks or the native records.
      const e = await episode();
      Object.assign(row, {revision: e?.newest?.revision, simulatedS: e?.newest?.simulatedS, hand: e?.newest?.right});
      row.drawnBodies = await js(`JSON.parse(document.querySelector('[data-source-surfaces]')?.dataset.sourceSurfaces??'null')?.freeBodies??[]`);
      report.marks.push(row);
      note('extraction', name, row.words);
      if (bothHands) return;   // no extra still time: the take has four minutes
      if (continuous || recover) await sleep(650); // take the still from the movie without stalling capture for PNGs
      else if (still) await shot?.('ex-' + name);
    };
    const zoom = async n => {
      await press('Navigate');
      if (recover) {
        const p = await field();
        await mouse('mouseMoved', p.x, p.y);
        for (let i = 0; i < Math.abs(n) * 10; i++) {
          await send('dispatchMouseEvent', {type: 'mouseWheel', x: p.x, y: p.y, deltaX: 0, deltaY: Math.sign(n) * 11});
          await sleep(65);
        }
        framing += n;
      } else for (let i = 0; i < Math.abs(n); i++) await wheel(Math.sign(n) * 110);
      await press('Operate'); await sleep(350);
    };
    // Operate, secondary drag: one slow camera move across, no change of scale.
    let panned = 0;
    const pan = async px => {
      const p = await field(), n = 60;
      for (let i = 0; i <= n + 1; i++) {
        const f = Math.min(i, n) / n;
        await send('dispatchMouseEvent', {type: !i ? 'mousePressed' : i > n ? 'mouseReleased' : 'mouseMoved',
          x: p.x + px * (.5 - .5 * Math.cos(Math.PI * f)), y: p.y, button: !i || i > n ? 'right' : 'none', buttons: i > n ? 0 : 2, clickCount: !i || i > n ? 1 : 0});
        await sleep(45);
      }
      panned += px; await sleep(300);
    };
    // Operate, Shift + secondary drag. This is the view used to choose the pointer pixel.
    const p = await field();
    for (let i = 0; i <= 11; i++) {
      const f = Math.min(i, 10) / 10;
      await send('dispatchMouseEvent', {type: !i ? 'mousePressed' : i === 11 ? 'mouseReleased' : 'mouseMoved',
        x: p.x - 280 * f, y: p.y + 70 * f, button: !i || i === 11 ? 'right' : 'none', buttons: i === 11 ? 0 : 2, modifiers: 8, clickCount: !i || i === 11 ? 1 : 0});
      await sleep(45);
    }
    let powered = false;
    const refused = async () => /refused|stopped on|cannot advance|not admitted|blocked by/i.test(await words(working));
    const power = async on => {
      if (on && await refused()) throw Error('Card refused approach before power');
      await key('Space', on); powered = on;
    };
    // The card says the simulation is behind: nothing more is sent, the power goes off, and the hand goes on when the cards are clear.
    const behindNow = () => js(`!!document.querySelector('[aria-label$="simulation delay"]')`);
    const waitClear = async () => {
      const late = await behindNow(), unstarted = /Motion not started/i.test(await words());
      if (!bothHands || !late && !unstarted) return;
      const was = powered, row = {at: await now(), hand: working, words: await words(), powered: was};
      if (was) await power(false);
      if (unstarted) await sleep(1500);
      await wait(async () => !await behindNow(), 'the card no longer says that the simulation is behind', 30000);
      row.clearedAt = await now(); (report.behind ??= []).push(row);
      if (was) await power(true);
    };
    const tip = () => pose(working), move = async (code, mm) => {
      if (mm < .18) return;
      await waitClear();
      if (powered && await refused()) throw Error('Card refused powered advance before turn');
      const before = await tip(), at = await now();
      await holdKey(code, Math.min(mm, 12) * 200); // 5 mm/s nominal, always remeasure after a press
      await sleep(225);
      let after = await tip();
      // The first key after a still can go unanswered (seen in every session so far): press once more, and say so.
      const unanswered = Math.hypot(...sub3(after.position, before.position)) < .1 * Math.min(mm, 12) && !await refused();
      if (unanswered) { await holdKey(code, Math.min(mm, 12) * 200); await sleep(225); after = await tip(); }
      report.presses.push({at, code, mm, ...(unanswered ? {unanswered} : {}), hand: working, from: before.position, to: after.position, words: await words()});
    };
    await mark('start');
    await move('KeyS', 9);
    await move('ArrowRight', 5);   // the idle cutter's shaft lies over the entry pixel: aside before looking at the tissue
    // Anatomy rays exclude instruments and text. Check the composited screen first, including at
    // ordinary pointed Bring after the tray exchange. Never accept steel, dark occlusion or a tag.
    const visiblePixel = async (point, name, entry = false, reach = 4) => {
      const still = await shot('ex-pick-' + name);
      const image = require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, still.app));
      const {width, height} = image.getSize(), bits = image.toBitmap(), k = width / size[0];
      const rgb = (x, y) => {
        const o = 4 * (Math.round(y * k) * width + Math.round(x * k));
        return [bits[o + 2], bits[o + 1], bits[o]];
      };
      const tissue = ([r,g,b]) => g > 25 && g > .88*r && g < 1.35*r && b < .75*g ||
        (entry === 'bone' ? r > 60 && r >= g && g > 1.1*b : entry && r > 48 && r > 1.08*g && r > 1.10*b);
      const around = [[0,0],[-.5,0],[.5,0],[0,-.5],[0,.5]];
      const candidates = [];
      for (let j = -reach; j <= reach; j++) for (let i = -reach; i <= reach; i++) {
        const x = Math.round(point.x) + i, y = Math.round(point.y) + j;
        if (x < 2 || y < 2 || x >= size[0]-2 || y >= height/k-2) continue;
        const pixels = around.map(([u,v]) => rgb(x+u,y+v));
        if (pixels.every(tissue)) candidates.push({x,y,pixels,d:Math.hypot(i,j)});
      }
      const seen = candidates.sort((a,b) => a.d - b.d)[0];
      (report.picks ??= []).push({name, image: still.app, requested: point, seen: seen ?? null});
      if (!seen) throw Error('No uncovered tissue in the drawn frame for ' + name);
      return {x:seen.x, y:seen.y};
    };
    let cam = await camera(), point = await visiblePixel({x,y}, 'entry', true);
    let centre = await surfaceAt(point.x, point.y);
    if (!centre) throw Error('No visible surface at the pointer');
    const scale = (cam.rect[3] - cam.rect[1]) / 2 / Math.tan(cam.fov * Math.PI / 360) / dot3(sub3(centre, cam.position), cam.forward);
    // The first surface pick stays fixed in the drawing. Recompute the remaining distance after each
    // press, including the depth correction when the camera's arrow plane is oblique to the shaft.
    const aim = async (right, up, inward) => {
      const axis = shaft((await tip()).quaternion), deeper = plumb ?? axis;
      const target = centre.map((v, i) => v + right * cam.right[i] + up * cam.up[i] + inward * deeper[i]);
      const axes = [cam.right, cam.up, axis];
      for (const [i, plus, minus] of [[0, 'ArrowRight', 'ArrowLeft'], [1, 'ArrowUp', 'ArrowDown'], [2, 'KeyW', 'KeyS']]) {
        const d = solve3(axes, sub3(target, (await tip()).position))?.[i];
        if (!Number.isFinite(d) || Math.abs(d) > (retries ? 24 : 14)) throw Error('Drawn tip beyond the working strip');
        if (retries && Math.abs(d) > 12) await move(d > 0 ? plus : minus, Math.abs(d) - 12);
        await move(d > 0 ? plus : minus, Math.abs(d));
      }
    };
    const lip = centre, h = side / 2;
    // After a miss, look for the largest visible olive patch close to where the tip lost purchase.
    // A depth pick is made only on visible green pixels, never through the shaft or another layer.
    const visiblePiece = async (near, name) => {
      const still = await shot('ex-' + name);
      const image = require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, still.app));
      const {width} = image.getSize(), bits = image.toBitmap(), k = width / size[0];
      cam = await camera();
      const mid = pixelOf(cam, near), [l, t, r, b] = cam.rect;
      const px = (b - t) / (2 * Math.tan(cam.fov * Math.PI / 360) * dot3(sub3(near, cam.position), cam.forward));
      const radius = Math.min(125, 10 * px);
      const pixels = new Set();
      for (let j = Math.ceil(Math.max(t + 18, mid.y - radius)); j < Math.min(b - 25, mid.y + radius); j++) {
        for (let i = Math.ceil(Math.max(l + 8, mid.x - radius)); i < Math.min(r - 8, mid.x + radius); i++) {
          const o = (Math.round(j * k) * width + Math.round(i * k)) * 4;
          const blue = bits[o], green = bits[o + 1], red = bits[o + 2];
          if (green > 33 && green > .9 * red && green < 1.35 * red && blue < .74 * green) pixels.add(j * width + i);
        }
      }
      let best = [], score = 0;
      while (pixels.size) {
        const row = [pixels.values().next().value];
        pixels.delete(row[0]);
        for (const p of row) for (const n of [p - 1, p + 1, p - width, p + width]) if (pixels.delete(n)) row.push(n);
        if (row.length < 8) continue;
        const cx = row.reduce((s, p) => s + p % width, 0) / row.length;
        const cy = row.reduce((s, p) => s + Math.floor(p / width), 0) / row.length;
        const rank = row.length / (1 + Math.hypot(cx - mid.x, cy - mid.y) / px);
        if (rank > score) {
          score = rank;
          const dist = p => Math.hypot(p % width - cx, Math.floor(p / width) - cy);
          best = row.sort((a, b) => dist(a) - dist(b));
        }
      }
      if (!best.length) throw Error('No distinct olive face visible by the empty jaws');
      let pixel = best[0];
      if (name === 'support-side') {
        const side = best.slice().sort((a, b) => b % width - a % width);
        const edge = side[Math.floor(side.length / 6)] % width;
        pixel = best.find(v => v % width >= edge);
      }
      const p = await visiblePixel({x: pixel % width, y: Math.floor(pixel / width)}, name);
      const hit = await surfaceAt(p.x, p.y);
      if (!hit) throw Error('Visible fragment has no surface pick');
      (report.sightings ??= []).push({name, p, pixels: best.length, hit, image: still.app});
      return hit;
    };
    const regrasp = async () => {
      while (!(await tip())?.held && retries < 2) {
        const lost = (await tip()).position, n = ++retries;
        await mark('empty-' + n);
        await move('KeyS', 5);
        await ctx.number('Jaw opening · mm', jaws);
        await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
        // First roll across the piece, then try a different inclination with a shallower stroke.
        if (n === 1) await holdKey('KeyQ', 1050);
        else {
          await key('ShiftLeft', true);
          try { await holdKey('ArrowRight', 430); } finally { await key('ShiftLeft', false); }
        }
        await sleep(350);
        centre = await visiblePiece(lost, 'sighting-' + n);
        await aim(0, 0, n === 1 ? -2 : -2.8);
        await mark('reapproach-' + n);
        if ((await tip())?.held) return;
        await holdKey('KeyG', 100); await sleep(2800);
        await mark('regrasp-' + n);
      }
      if (!(await tip())?.held) throw Error('No grip after two different purchases');
    };
    // Observation only. Retain the displayed free-body set and pose revision of distinct submitted frames.
    await js(`(()=>{const log=window.__e1Bodies={frames:[],sets:[]};let serial,previous;
      function watch(){const d=window.__episodeHarness.lastDrawnFrame;
        if(d&&serial!==d.serial){
          const bodies=JSON.parse(document.querySelector('[data-source-surfaces]')?.dataset.sourceSurfaces??'null')?.freeBodies??[];
          const key=JSON.stringify(bodies);
          if(previous!==key){log.sets.push(bodies);previous=key}
          serial=d.serial;log.frames.push([performance.now(),serial,d.poseRevision,log.sets.length-1]);
        }
        log.id=requestAnimationFrame(watch)
      }watch()})()`);
    /** Tab to the other hand and leave the keys that this hand holds down: they stay with it. */
    const switchTo = async slot => {
      if ((await selectedHand()) !== slot + ' hand') {
        await key('Tab', true); await key('Tab', false);
        await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 4000);
      }
      working = slot;
    };
    const workTogether = async (floor, open, grab) => {
      plumb = shaft((await tip()).quaternion);
      const sideways = (right, up) => centre.map((v, i) => v + right * cam.right[i] + up * cam.up[i]);
      const leftAt = Number(process.argv[process.argv.indexOf('--both-hands') + 1]) || 0, deep = floor + grab - 4;
      report.together = {sweeps: [], corrections: [], holds: []};
      const beside = async (name, tries = [[4.2, -.5], [5, -2], [5, 1.5]]) => {
        // The right tool comes to an uncovered place beside the held tissue; a place that its card refuses is changed for the next.
        for (const [a, b] of tries) {
          const seen = await visiblePixel(pixelOf(cam, sideways(a, b)), name, true, 14);
          await waitClear();
          const came = await bringAt('right', seen);
          working = 'right'; await mark(name);
          if (came.ok && !await refused()) return;
          report.together.corrections.push({at: await now(), what: name, words: came.stopped ?? await words()});
          await waitClear(); await clearHand('right');
        }
        throw Error('The right tool found no way beside the held tissue');
      };
      const takeHold = async (name, pull) => {
        await takeHand('left'); working = 'left';
        for (let attempt = 0; attempt < 2; attempt++) {
          await ctx.number('Jaw opening · mm', open - .5); await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
          if (pull < 2) await aim(leftAt, 0, Math.max(-1, deep - 6));
          await aim(leftAt, 0, deep - .3); await sleep(950);
          await ctx.number('Jaw opening · mm', open); await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
          await move('KeyW', .3); await sleep(2200);
          // For the record only, no decision reads it: the tip position that the panel, and so G, works from.
          const panel = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'null')?.left?.position??null`), drawn = (await tip()).position;
          await waitClear(); await holdKey('KeyG', 100); await sleep(2900);
          const {held, jaw} = await tip(); report.together.holds.push({name, attempt, at: await now(), held, drawnJawMm: jaw, panel, drawn, words: await words()});
          await mark(name + (attempt ? '-second' : ''));
          if (held) { await move('KeyS', pull); return jaw === null || jaw >= 1.5; }   // jaws drawn nearly shut have next to nothing between them
        }
        return false;
      };
      // 1. The left hand takes attached tumour and pulls; the right hand is out of its way.
      await waitClear(); await clearHand('right');
      await waitClear(); await trayExchange('left', 'tumor_forceps'); working = 'left';
      await waitClear();
      const first = await bringAt('left', await visiblePixel(pixelOf(cam, sideways(leftAt, 0)), 'left-bring', true, 10));
      working = 'left'; await mark('left-bring');
      if (!first.ok) throw Error(first.stopped ?? 'The left forceps did not arrive');
      await move('KeyS', 3);
      if (!await takeHold('left-hold', 1)) throw Error('The left hand has no hold');
      // 2. The right hand cuts at the base. During each of its powered strokes the left hand pulls more, then less: the keys of both hands are down at once.
      await beside('right-bring');
      await ctx.number('CUSA amplitude fraction', .5); await ctx.number('CUSA vacuum fraction', .5); await press('right hand');
      const cutAt = 2.8, together = async (code, leftKeys) => {
        const from = await tip(), began = await now(), row = {code, leftKeys, at: began, right: [from.position], left: []};
        await key(code, true);
        const lifted = sleep(800).then(() => key(code, false));   // the stroke of 4 mm ends by the clock, whichever hand is chosen then
        try {
          await switchTo('left'); row.left.push((await tip()).position);
          for (const leftKey of leftKeys) {
            if (await behindNow()) { row.behind = await now(); break; }   // nothing more is sent; the next step waits for the card
            await holdKey(leftKey, 340); row.left.push((await tip()).position);
          }
        } finally { await lifted; }
        row.leftWords = await words(); await switchTo('right');
        await sleep(150); row.right.push((await tip()).position); row.words = await words(); row.ms = (await now()) - began; report.together.sweeps.push(row);
      };
      const correct = async error => {
        // Stopped by the left tool, the held tissue or anything else: power off, back off, a little aside.
        const said = await words(); await power(false); working = 'right';
        report.together.corrections.push({at: await now(), what: String(error?.message ?? 'stopped').split('\n')[0], words: said});
        await mark('right-stopped'); await move('KeyS', 2.5); await move('ArrowRight', .8);
        await wait(async () => !await refused(), 'the card no longer names a stop', 8000);
      };
      await aim(cutAt + .4, -2, floor - .5);
      for (let k = 0; k < 3; k++) {
        if (k === 2 && Date.now() - start.wall > (durationS - 85) * 1000) { report.together.lateBy = 'the third pass was left out: 85 s are needed for the rest'; break; }
        for (let attempt = 0; attempt < 3; attempt++) try {
          await waitClear();
          if (!powered) await power(true);
          for (const [b, code] of [[-2, 'ArrowUp'], [2, 'ArrowDown']]) {
            await aim(cutAt + .8 * attempt, b, floor + 2 + k); await waitClear();
            await together(code, ['KeyS', 'KeyW']);
            if (await refused()) throw Error('Card names a stop');
          }
          break;
        } catch (error) {
          if (!/^(Card|Drawn tip)/.test(error.message)) throw error;
          await correct(error);
          if (attempt === 2) report.together.corrections.push({at: await now(), what: 'pass ' + (k + 1) + ' given up'});
        }
        await mark('base-' + (k + 1));
      }
      await power(false);
      await waitClear();
      const out_ = await clearHand('right');
      if (!out_.ok) throw Error('The aspirator was not withdrawn: ' + (out_.reason ?? 'it holds something'));
      await takeHand('left'); working = 'left';
      if (!(await tip()).held) throw Error('The left hand lost its hold while the right hand cut');
      // 3. The left hand lets go on purpose; the jaw opening is set on its card and no key moves it for more than a second; then the tissue is seen free for two.
      await waitClear(); await holdKey('KeyG', 100);
      await wait(async () => !(await tip()).held, 'the left card no longer says that it holds', 4000);
      await sleep(1200); await mark('left-lets-go');
      await ctx.number('Jaw opening · mm', open - .5); await press(SESSION_TOOLS.tumor_forceps); await sleep(300);
      await move('KeyS', 3); await sleep(2000); await mark('released-seen');
      if (!await takeHold('left-again', 2)) throw Error('The left hand did not take the tissue again');
      // 4. Aspirator out, suction in, through the tray, while the left hand holds.
      await waitClear(); await trayExchange('right', 'frazier_suction'); working = 'right'; await mark('right-suction');
      await beside('suction-bring');
      await aim(cutAt + .4, -2, floor + 1.5);
      await power(true);
      try { await aim(cutAt + .4, 2, floor + 1.5); }
      catch (error) { if (!/^(Card|Drawn tip)/.test(error.message)) throw error; report.together.corrections.push({at: await now(), what: error.message, words: await words()}); }
      finally { await power(false); }
      await mark('suctioned');
      await waitClear(); await clearHand('right');
      // 5. The left hand parts it by pulling; the carry follows.
      await takeHand('left'); working = 'left';
      if (!(await tip()).held) throw Error('The left hand lost its hold during the exchange');
      depthBelow = floor;
    };
    /** Cut a lump round, then take it. Every step is decided from the drawn tip, the pointed surface and the card's words. */
    const cutFirst = async ([hx, hy, laps, dz, open, grab, ox = 0, oy = 0]) => {
      if (twoHands) { await trayExchange('left', 'tumor_forceps'); await takeHand('right'); await mark('two-hands'); }
      await ctx.number('CUSA amplitude fraction', .5); await ctx.number('CUSA vacuum fraction', .5);
      await press('right hand');
      const ring = [[-hx, hy], [hx, hy], [hx, -hy], [-hx, -hy], [-hx, hy]];
      report.laps = [];
      // One powered pass along `path` at one depth. Power goes off at its end or as soon as the card names a stop, and stays off until it no longer does.
      const pass = async (name, path, depth) => {
        const row = {name, depth, points: 0, stopped: null};
        let came = path[0];
        await power(true);
        try {
          await sleep(400);
          for (const [a, b] of path) {
            await aim(a, b, depth);
            if (await refused()) { row.stopped = await words(); break; }
            row.points++; came = [a, b];
          }
        } catch (error) {
          if (!/^Card refused/.test(error.message)) throw error;
          row.stopped = await words();
        } finally { await power(false); }
        report.laps.push(row);
        await mark(name);
        if (row.stopped) {
          await aim(...came, depth);   // power off, back along the cut it came through, then out
          await move('KeyS', 2);
          if (await refused()) throw Error('The card still names the stop after backing off');
        }
      };
      let [layers, cx, cy] = cap_ ?? [0, hx, hy], floor = layers * dz;
      const rows = Array.from({length: Math.floor(2 * cy / 1.6 + 1.001)}, (_, i) => cy - 1.6 * i)
        .flatMap((b, i) => i % 2 ? [[cx, b], [-cx, b]] : [[-cx, b], [cx, b]]);
      if (process.argv.includes('--feel')) {
        // Touch the place with the cutter switched off and keep what the card says of it.
        await aim(0, 0, -1.5);
        for (let i = 0; i < 9 && !/tissue [\d.]+ N/.test(await words()); i++) await move('KeyW', .5);
        await mark('touch'); await move('KeyS', 2.5);
      }
      await aim(...(layers ? rows : ring)[0], -1);
      await mark('approach');
      for (let k = 1; k <= layers; k++) await pass('debulk-' + k, k % 2 ? rows : rows.slice().reverse(), k * dz);
      // --to-tumour: look at the floor with the cutter aside. Another layer is taken, two at most, until the picture shows the olive tumour face
      // over the middle half of the lump's place. The near lip of the hole hides the rest of the floor in this view.
      if (process.argv.includes('--to-tumour')) for (let more = 0; ; more++) {
        const cardSaid = await words();
        await move('KeyS', floor + 4); await move('ArrowRight', 6);
        if (layers % 2) await move('ArrowUp', 2 * cy);   // an odd layer ends at the near side, where the shaft would hide the floor
        const axis = shaft((await tip()).quaternion), still = await shot('ex-floor-' + layers);
        const image = require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, still.app)), {width} = image.getSize(), bits = image.toBitmap(), k = width / size[0];
        const seen = [];
        for (let i = -4; i <= 4; i++) for (let j = -4; j <= 4; j++) {
          const at = pixelOf(cam, centre.map((v, n) => v + i / 8 * (hx - 1.2) * cam.right[n] + j / 8 * (hy - 1.2) * cam.up[n] + floor * axis[n]));
          const o = 4 * (Math.round(at.y * k) * width + Math.round(at.x * k)), [b, g, r] = [bits[o], bits[o + 1], bits[o + 2]];
          seen.push(g > 25 && g > .88 * r && g < 1.35 * r && b < .75 * g);
        }
        const olive = seen.filter(Boolean).length / seen.length;
        (report.floors ??= []).push({layers, olive, card: cardSaid, image: still.app});
        await mark('floor-' + layers);
        if (olive >= .7) break;
        if (more === 2) throw Error('No tumour face in the picture under the covering layers');
        await aim(...(layers % 2 ? rows.at(-1) : rows[0]), floor - .5);
        layers++; floor = layers * dz;
        await pass('debulk-' + layers, layers % 2 ? rows : rows.slice().reverse(), floor);
      }
      // --debulk N: that many further layers over the same field, now in the tumour face itself.
      for (let more = process.argv.includes('--debulk') ? Number(process.argv[process.argv.indexOf('--debulk') + 1]) : 0; more > 0; more--) {
        await aim(...(layers % 2 ? rows.at(-1) : rows[0]), floor - .5);
        layers++; floor = layers * dz;
        await pass('tumour-' + layers, layers % 2 ? rows : rows.slice().reverse(), floor);
      }
      depthBelow = floor;
      for (let lap = 1; lap <= laps; lap++) await pass('trench-' + lap, ring, floor + lap * dz);
      await move('KeyS', floor + laps * dz + 6);
      await mark(laps ? 'trenched' : 'uncovered');
      if (bothHands) { await workTogether(floor, open, grab); return; }
      if (twoHands) { await clearHand('right'); working = 'left'; await takeHand('left'); }
      else await trayExchange('right', 'tumor_forceps');
      point = await visiblePixel(pixelOf(cam, centre), 'bring', true);
      const brought = await bringAt(working, point);
      await mark('bring');
      if (!brought.ok) throw Error(brought.stopped ?? 'Bring failed');
      await move('KeyS', 3);
      const deep = floor + grab - 4;
      await ctx.number('Jaw opening · mm', deep > -1 ? open - .5 : open);
      await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
      await aim(ox, oy, Math.min(-1, deep));
      await mark('open-jaws');
      if (await refused()) throw Error('The card names a stop before the grasp');
      if (deep > -1) {
        // G reaches 4 mm on from the tip of the panel's last update, and a move alone does not update the panel (LiveManipulation.tsx, takeGoal; surgical-display-admission.ts).
        // So the last bit of the way is made with a new jaw opening: set it on the card at depth, one short W, a wait, then G.
        await aim(ox, oy, deep - .3); await mark('jaws');
        await ctx.number('Jaw opening · mm', open); await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
        await move('KeyW', .3); await sleep(1200); await mark('jaws-set');
      }
      await holdKey('KeyG', 100); await sleep(2900);
      await mark('grasp');
      if (!(await tip())?.held) throw Error('Card shows no grip');
      await move('KeyS', 2); await mark('loaded');
    };
    try {
      if (lump) await cutFirst(lump);
      else {
      if (!process.argv.includes('--grip-only')) {
        await ctx.number("CUSA amplitude fraction", .5); await ctx.number("CUSA vacuum fraction", .5);
        await press("right hand");
        await aim(-h, h, -1);
        await mark('approach');
        const laps = Math.ceil(depth / .6);
        for (let lap = 1; lap <= laps; lap++) {
          await power(true);
          try {
            await sleep(550);
            for (const [a, b] of h ? [[-h, h], [h, h], [h, -h], [-h, -h], [-h, h]] : [[0, 0], [0, 0]]) {
              await aim(a, b, lap * depth / laps);
              if (stopsAt(await card('Right', 'depth'), .1)) break;
            }
          } finally { await power(false); }
          await mark('cut-' + lap);
          if (!/tumou?r/i.test(await effectText("right") ?? "")) break;
        }
        await move('KeyS', depth + 5);
        await mark('debulk');
        if (process.argv.includes('--cut-only')) return;
        // Look for the displayed moss-green cut face within 1.5 mm of the pointer.
        const frame = async name => require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, (await shot(name)).app));
        let image = await frame('ex-target');
        const {width, height} = image.getSize(), k = width / size[0];
        if (process.argv.includes('--debulk-minute')) {
          // Read only the exposed green strip. Use straight rows where two ends are visible.
          const bits = image.toBitmap(), unit = k * scale;
          const rows = [];
          for (const v of [0, -.75, .75]) {
            const row = [0, 1.5].map(u => scenarioLib.nearestGreen(bits, width, height,
              [Math.round(x * k + u * unit), Math.round(y * k - v * unit)], Math.round(2.4 * unit)).best);
            if (row.every(Boolean) && row[1][0] - row[0][0] > .65 * unit) {
              rows.push(row.map(([i, j]) => [(i - x * k) / unit, (y * k - j) / unit]));
              if (rows.length === 2) break;
            }
          }
          if (!rows.length) throw Error('No visible green row for further debulking');
          report.sweepRows = rows;
          await aim(...rows[0][0], depth - .6);
          const began = await now();
          for (let layer = 1; layer <= 22 && await now() - began < 60000; layer++) {
            const path = rows.flatMap((row, i) => i % 2 ? row.slice().reverse() : row);
            if (layer % 2 === 0) path.reverse();
            await power(true);
            try {
              await sleep(350);
              for (const [u, v] of path) {
                await aim(u, v, depth + .6 * layer);
                if (stopsAt(await card('Right', 'depth'), .1)) break;
              }
            } finally { await power(false); }
            await mark('sweep-' + layer);
            const cue = await effectText('right') ?? '';
            if (!/tumou?r/i.test(cue) || /cortex|white matter|vein|dura/i.test(cue)) break;
          }
          report.sweepElapsedMs = await now() - began;
          for (let i = 0; i < 2; i++) {
            const pose = await tip(), remaining = dot3(sub3(pose.position, lip), shaft(pose.quaternion)) + 5;
            if (remaining <= .3) break;
            await move('KeyS', remaining);
          }
          await mark('swept'); image = await frame('ex-after-sweep');
        }
        const {best} = scenarioLib.nearestGreen(image.toBitmap(), width, height, [Math.round(x * k), Math.round(y * k)], Math.round(6 * scale * k));
        if (!best) throw Error('No olive rim visible near the probe');
        point = {x: Math.round(best[0] / k), y: Math.round(best[1] / k)};
        report.visibleEdge = point;
        if ((continuous && !supportCut) || basal) {
          // Bound the trench by the two ends of the strip seen in the withdrawal still.
          const edge = scenarioLib.nearestGreen(image.toBitmap(), width, height,
            [Math.round((x + 2.5 * scale) * k), Math.round(y * k)], Math.round(6 * scale * k)).best;
          if (!edge) throw Error('No second visible edge for a pre-cut');
          const span = Math.min(2.5, (edge[0] / k - x) / scale);
          if (span < 1) throw Error('Visible strip too short for the pre-cut');
          report.spanMm = span;
          const bits = image.toBitmap();
          const rim = [[0, 0], [0, .8], [span, .8], [span, -.8], [0, -.8], [0, 0], [span, 0]].map(([u, v]) => {
            const seen = scenarioLib.nearestGreen(bits, width, height,
              [Math.round((x + u * scale) * k), Math.round((y - v * scale) * k)], Math.round(6 * scale * k)).best;
            if (!seen) throw Error('No green margin for the next trench corner');
            return [(seen[0] / k - x) / scale, (y - seen[1] / k) / scale];
          });
          report.rim = rim;
          await aim(0, 0, -1);
          const last = basal ? (recover ? 6 : 4) : 3;
          for (let lap = 1; lap <= last; lap++) {
            await power(true);
            try {
              await sleep(520);
              // Round a ridge, then try to cross beneath it on the last pass.
              for (const [u, v] of rim.slice(0, basal && lap === last ? 7 : 6)) {
                await aim(u, v, lap * .6);
                if (stopsAt(await card('Right', 'depth'), .1)) break;
              }
              // From the far end of the green edge, sweep back under the ridge at an angle.
              if (basal && recover && lap === last && !await refused() && !stopsAt(await card('Right', 'depth'), .1)) {
                await key('ShiftLeft', true);
                try { await holdKey('ArrowRight', 475); } finally { await key('ShiftLeft', false); }
                await sleep(220); await move('ArrowLeft', span);
              }
            } finally { await power(false); }
            await mark('trench-' + lap);
            const cardWords = await effectText('right') ?? '';
            if (!/tumou?r/i.test(cardWords) || (!basal && /cortex|white matter|vein|dura/i.test(cardWords))) break;
          }
          await move('KeyS', 8); await mark('precut');
          const after = await shot('ex-ridge'), field = require('electron').nativeImage.createFromPath(require('node:path').join(ctx.traceDirectory, after.app));
          const ridge = scenarioLib.nearestGreen(field.toBitmap(), width, height,
            [Math.round((x + span * scale / 2) * k), Math.round(y * k)], Math.round(6 * scale * k)).best;
          if (!ridge) throw Error('No visible green face after attempted undercut');
          point = {x: Math.round(ridge[0] / k), y: Math.round(ridge[1] / k)};
          report.ridge = point;
        }
        point = await visiblePixel(point, 'ridge');
        centre = await surfaceAt(point.x, point.y);
        if (!centre) throw Error('No visible surface at the cut edge');
      }
      await trayExchange('right', 'tumor_forceps');
      point = await visiblePixel(point, 'bring', process.argv.includes('--grip-only'));
      const brought = await bringAt('right', point);
      await mark('bring');
      if (!brought.ok) throw Error(brought.stopped ?? 'Bring failed');
      await move('KeyS', 4);
      // Clicking the hand reselects it and restores its last parameters. The current tray tool just focuses the pad.
      await ctx.number('Jaw opening · mm', jaws);
      await press(SESSION_TOOLS.tumor_forceps); await sleep(250);
      // Approach the height of the original lip, not a new pit floor visible through the jaws.
      const inward = shaft((await tip()).quaternion);
      const drop = dot3(sub3(centre, lip), inward);
      centre = centre.map((v, i) => v - drop * inward[i]);
      await aim(0, 0, -1);
      await mark('spread');
      await aim(0, 0, 1.8);
      const saidDepth = /([\d.]+) mm past the drawn surface/.exec(await words());
      if (saidDepth && Number(saidDepth[1]) > 2.2) await move('KeyS', Number(saidDepth[1]) - 1.8);
      await mark('jaws');
      if (/surface .*ahead/i.test((await card('Right', 'depth')) ?? '')) throw Error('Card still shows a gap ahead of open jaws');
      // G may advance 4 mm at 2 mm/s with the jaws still open. Read the card after the stroke.
      await holdKey('KeyG', 100); await sleep(2700);
      await mark('grasp');
      if (recover && !(await tip())?.held) await regrasp();
      if (!(await tip())?.held) throw Error('Card shows no grip');
      await move('KeyS', 2); await mark('loaded');
      if (supportCut && (await tip())?.held) {
        // Keep the right grip. Bring the second instrument to the lip seen before the jaws covered it.
        working = 'left';
        try {
          await trayExchange('left', 'cusa', ms => Math.min(ms, 30000));
          await ctx.number('CUSA amplitude fraction', .5); await ctx.number('CUSA vacuum fraction', .5);
          await press(recover ? SESSION_TOOLS.cusa : 'left hand');
          if (recover) {
            // Pick the exposed base beside the lifted tissue, clear of the right jaw shafts.
            centre = await visiblePiece((await pose('right')).position, 'support-side');
            point = await visiblePixel(pixelOf(cam, centre), 'left-bring');
          }
          const reach = await bringAt('left', point, 30000);
          await mark('support-approach');
          if (!reach.ok) throw Error(reach.stopped ?? 'Left CUSA did not reach the edge');
          await move('KeyS', 2);
          await aim(0, 0, -1);
          for (let i = 1; i <= 6 && (await pose('right'))?.held; i++) {
            await power(true);
            try {
              await sleep(520); await aim(0, 0, .6 * i);
              if (recover && (await pose('right'))?.held) await aim(i % 2 ? .9 : -.9, 0, .6 * i);
            }
            finally { await power(false); }
            await mark('support-' + i);
            if (!/tumou?r/i.test(await effectText('left') ?? '')) break;
          }
        } catch (error) {
          report.supportStopped = String(error.message ?? error).split('\n')[0];
          await mark('support-blocked');
        } finally {
          await releaseAll(); await clearHand('left'); await takeHand('right'); working = 'right';
        }
      }
      }
      if ((await tip())?.held) { await move('KeyS', 4); await mark('pull'); }
      if (recover && !lump && !(await tip())?.held) await regrasp();
      if (!(await tip())?.held) throw Error('Grip lost under load');
      if (process.argv.includes('--grip-only') || (process.argv.includes('--test-pull') && !process.argv.includes('--under-load'))) {
        await holdKey('KeyG', 100); await mark('release-test'); return;
      }
      if (recover) {
        // Keep the microscope close until the tip has risen towards the rim. Measure each lift
        // in the view. A failed lift never counts as progress on the next purchase.
        for (;;) {
          const initial = await tip(), up = shaft(initial.quaternion).map(v => -v);
          const rise = s => dot3(sub3(s.position, initial.position), up);
          for (const mm of [4, 4, 5, 6, 7, 7, 6]) {
            if (!(await tip())?.held) break;
            await move('KeyS', mm);
            const current = await tip();
            if (!current?.held) break;
            if (!framing && rise(current) >= 7 + (letGo ? depthBelow : 0)) {
              await mark('near-rim-' + retries);
              if (letGo) { await pan(letGo[2]); await mark('framed'); break; }
              await zoom(7); await press(SESSION_TOOLS.tumor_forceps);
            }
            if (rise(current) > 29) break;
          }
          if ((await tip())?.held) {
            if (rise(await tip()) < (letGo ? 7 : 22)) throw Error('Gripping but unable to raise the tip clear');
            break;
          }
          if (lump) throw Error('Grip lost in withdrawal');
          await regrasp();
        }
      } else {
        await zoom(12); await press(SESSION_TOOLS.tumor_forceps);
        for (const mm of [9, 10, 10, 10]) {
          await move('KeyS', mm);
          if (!(await tip())?.held) throw Error('Grip lost in withdrawal');
        }
      }
      await mark('lift');
      const holds = async () => { if (!(await tip())?.held) throw Error('Grip lost on the way to the release place'); };
      if (letGo) {
        cam = await camera();
        const seen = await visiblePixel(pixelOf(cam, centre.map((v, i) => v + letGo[0] * cam.right[i] + letGo[1] * cam.up[i])), 'let-go', 'bone');
        const place = await surfaceAt(seen.x, seen.y);
        if (!place) throw Error('No drawn surface at the release place');
        // What is left to a point HEIGHT mm above the place, along the picture's right and up and the shaft.
        const left = async height => {
          const now_ = await tip(), axis = shaft(now_.quaternion);
          return solve3([cam.right, cam.up, axis], place.map((v, i) => v - height * axis[i] - now_.position[i]));
        };
        const way = await left(9), steps = Math.ceil(Math.hypot(way[0], way[1]) / 8.25);
        for (let k = 0; k < steps; k++) {
          const d = await left(9), f = 1 / (steps - k);
          for (const [mm, plus, minus] of [[f * d[0], 'ArrowRight', 'ArrowLeft'], [f * d[1], 'ArrowUp', 'ArrowDown']]) { await move(mm > 0 ? plus : minus, Math.abs(mm)); await holds(); }
          const axis = shaft((await tip()).quaternion), height = -dot3(sub3((await tip()).position, place), axis);
          await move(height > 9 ? 'KeyW' : 'KeyS', Math.abs(height - 9)); await holds();
        }
        await mark('across');
        for (const height of [3, 3]) {
          const d = await left(height);
          for (const [mm, plus, minus] of [[d[0], 'ArrowRight', 'ArrowLeft'], [d[1], 'ArrowUp', 'ArrowDown'], [d[2], 'KeyW', 'KeyS']]) { await move(mm > 0 ? plus : minus, Math.abs(mm)); await holds(); }
        }
        await mark('lowered');
        await waitClear(); await holdKey('KeyG', 100); await mark('release');
        if (bothHands) {
          // As after the first release: the card no longer says that it holds, a pause, the opening set on the card, and only then a key.
          await wait(async () => !(await tip()).held, 'the left card no longer says that it holds', 4000);
          await sleep(1200); await ctx.number('Jaw opening · mm', lump[4] - .5); await press(SESSION_TOOLS.tumor_forceps); await sleep(300);
          await move('KeyS', 8); await mark('lifted-clear'); await sleep(2000);
        } else await move('KeyS', 6);
      } else {
        for (let i = 0; i < 4; i++) { await move('ArrowRight', recover ? 8.25 : 10); await holds(); }
        await mark('across');
        await holdKey('KeyG', 100); await mark('release');
      }
      await sleep(process.argv.includes('--revisit') ? 5500 : 3500); await mark('rest');
      if (bothHands) {
        // Back to the cavity: the suction, already in the right hand, once across it at a place pointed at in the drawn view.
        await waitClear(); await clearHand('left'); await pan(-panned); await mark('return');
        cam = await camera(); await takeHand('right'); working = 'right';
        point = await visiblePixel(pixelOf(cam, centre), 'revisit', true, 16);
        centre = await surfaceAt(point.x, point.y);   // before any tool comes back
        if (!centre) throw Error('No visible surface in the cavity');
        await waitClear();
        const back = await bringAt('right', point, 30000);
        await mark('revisit-bring');
        report.revisit = {brought: back.ok, stopped: back.stopped ?? null};
        if (back.ok) try { await aim(-1.5, 0, -1); await power(true); await aim(1.5, 0, -1); }
        catch (error) { if (!/^(Card|Drawn tip)/.test(error.message)) throw error; report.revisit.stopped = error.message + ' | ' + await words(); }
        finally { await power(false); }
        await mark('revisit-suction');
        await waitClear(); await clearHand('right'); await sleep(3000); await mark('revisit-end');
        record('x', false, 'Development attempt only. Check separation, transport and rest by replay and film.');
        return;
      }
      await clearHand(working);
      if (panned) { await sleep(1000); await pan(-panned); } else await zoom(recover ? -framing : -12);
      await mark('return');
      if (process.argv.includes('--revisit')) {
        // The other hand's suction in the cavity that the piece left: pointed at in the drawn view, held a few seconds, withdrawn.
        cam = await camera(); working = twoHands ? 'right' : 'left';
        await takeHand(working);
        point = await visiblePixel(pixelOf(cam, centre), 'revisit', true, 16);
        centre = await surfaceAt(point.x, point.y);   // before any tool comes back
        if (!centre) throw Error('No visible surface in the cavity');
        const back = await bringAt(working, point, 30000);
        await mark('revisit-bring');
        report.revisit = {brought: back.ok, stopped: back.stopped ?? null};
        if (back.ok) try {
          // About ten seconds of suction round the cavity, a little off its floor. A stop on the card ends it with the power off.
          await aim(0, 0, -1);
          const round = [[1.2, 0], [1.2, 1], [-1.2, 1], [-1.2, -1], [1.2, -1], [0, 0]], begun = await now();
          await power(true);
          for (let k = 0; (await now()) - begun < 10000; k++) await aim(...round[k % round.length], -1);
        } catch (error) {
          if (!/^(Card refused|Drawn tip)/.test(error.message)) throw error;
          report.revisit.stopped = error.message + ' | ' + await words();
        } finally { await power(false); }
        await mark('revisit-suction');
        await clearHand(working); await sleep(3000); await mark('revisit-end');
      }
      record('x', false, 'Development attempt only. Check separation, transport and rest by replay and film.');
    } catch (error) {
      await releaseAll();
      await mark('blocked');
      if (!(await tip())?.held && (await tip())?.inserted) {
        await move('KeyS', 9);
        if (framing) await zoom(-framing);
        if (panned) await pan(-panned);
        await mark('revisit');
      }
      throw error;
    } finally {
      await releaseAll();
      // The harness needs a footprint sample after the first 30 s even for a blocked pilot.
      await sleep(Math.max(0, 37000 - (Date.now() - start.wall)));
      report.bodyFrames = await js('(()=>{const log=window.__e1Bodies;cancelAnimationFrame(log.id);delete window.__e1Bodies;return log})()');
    }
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
        // A target from the scene's tables is one no user can see: the step then only checks that an opened vessel bleeds.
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
        trial.privileged = !!trial.target.scene || !!trial.retainedCandidates;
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
  const stepI = async spec => {
    const result = {};
    await phase('pause', 'i', async () => {
      await releaseAll();
      const t0 = await now();
      // Every cycle pauses with the K key (trusted) and resumes with it too, except after the visit to Anatomy (the one-time leave), which resumes by its button.
      out.pauseKeys = (out.pauseKeys ?? 0) + 1;
      await mouse('mouseMoved', 5, size[1] - 5);
      await holdKey('KeyK', 60);
      out.pauseKey = true;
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
      } else await delay_(spec.pauseS * 1000);
      const p1 = await episode();
      result.frozen = !!p0?.newest && !!p1?.newest && p0.newest.simulatedS === p1.newest.simulatedS;
      const t1 = await now();
      if (!result.leftAndReturned) await holdKey('KeyK', 60); else await press('Resume');
      await wait(async () => (await ui())?.run === 'running' && (await episode())?.paused === false, 'engine resumed', 30000);
      result.resumedMs = (await now()) - t1;
    }, {excluded: true});
    if (result.leftAndReturned) out.leftAndReturned = true;
    record('i', result.frozen !== false && !!result.resumedMs, result.frozen === false ? 'the clock moved while paused' : null);
    out.pause = result;
    return result;
  };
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
      // The gate: the first GPU-fenced frame that draws the new episode whole, with the removal the first episode of the session began with.
      let drawn = null;
      await wait(async () => drawn = await js(`(()=>{const all=window.__sandboxSession.firstComplete,row=all[globalThis.__resectionlabEpisode?.id];
        return row?{...row,baseline:JSON.stringify(row.removal)===JSON.stringify(Object.values(all)[0].removal)}:null})()`), 'the first complete frame after the reset', 60000);
      Object.assign(result, {visibleMs: drawn.at - t0, visible: drawn});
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
    siteState.A0 = null;
    record('j', !!result.runningMs, null);
    return result;
  };

  // ---- warmed resets (--reset-cycles N, 10 for the memory gate): the same short scripted cut (step b) before each Reset, every process measured after each one ----
  // The warm-up is a number of cycles declared before the run (--reset-warm-ups, one if not said). One that lasted until the footprint stopped rising would hide the
  // growth the gate asks about. The gate reads the last resting total less the one of the last warm-up (live-render-metrics.cjs, `resetGrowth`).
  const median = v => { v.sort((a, b) => a - b); return (v[(v.length - 1) >> 1] + v[v.length >> 1]) / 2; };
  // Beside the gate, as a diagnostic: growth over ten Resets, from all the counted ones: least squares through each one's lowest at rest, and its standard error. Beside it the
  // largest rise over ten consecutive ones, the last less the last warm-up, and the median of the second half less that of the first. On a level
  // footprint a line through only ten Resets reads -55 to +134.
  const growthOf = (warm, rows) => Object.fromEntries(Object.keys(warm).map(key => {
    const v = rows.map(r => r.lowest[key]), n = v.length, mid = (n - 1) / 2, mean = v.reduce((a, y) => a + y, 0) / n;
    const spread = v.reduce((a, _, x) => a + (x - mid) ** 2, 0), slope = v.reduce((a, y, x) => a + (x - mid) * y, 0) / spread;
    const error = Math.sqrt(v.reduce((a, y, x) => a + (y - mean - slope * (x - mid)) ** 2, 0) / (n - 2) / spread);
    return [key, Object.fromEntries(Object.entries({perTen: 10 * slope, error: 10 * error,
      worstTen: n > 10 ? Math.max(...v.slice(10).map((y, i) => y - v[i])) : NaN, endLessStart: v.at(-1) - warm[key],
      halves: median(v.slice(n >> 1)) - median(v.slice(0, n >> 1))}).map(([name, value]) => [name, Math.round(value * 10) / 10]))];
  }));
  // Every process at the start, every 10 s and at the end, beside this process: a synchronous sample stopped the Electron relay (including install credits).
  const ledger = processLedger(), processFootprints = async (at = Date.now()) => ledger.note(at, await footprintRow(ctx.processes?.() ?? {}));
  Object.assign(out, {processesSeen: ledger.seen, warmUpMs: 1000 * (ctx.memoryWarmUpS ?? 60)});
  const footprints = footprintRounds(processFootprints), sampleFootprint = footprints.sample;
  out.footprints = footprints.rows;
  const resetCycles = async count => {
    const spec = programme[0];
    out.resetCycles = [];
    const warmUps = out.resetWarmUps = ctx.resetWarmUps ?? 1;
    await takeHand('right');
    siteState.A0 = await pose('right');
    const still = async name => (await shot?.(name).catch(() => null))?.field ?? null;
    out.resetStills = {baseline: await still('reset-baseline')};
    for (let i = 0; i < warmUps + count; i++) {
      guard();
      const row = {cycle: i, warmUp: i < warmUps, restSamples: []};
      try {
        await stepB(spec);
        row.holdN = (await stepC(spec))?.holdN ?? null;
        row.removedBefore = (await js('window.__episodeHarness.lastDrawnFrame?.removal??null'));
        const r = await stepJ('reset ' + (i + 1));
        siteState.A0 = await pose('right');
        Object.assign(row, {resetToRunningMs: r.runningMs, resetToVisibleMs: r.visibleMs, baselineDrawn: r.visible?.baseline ?? null});
        const view = out.persistenceViews.at(-1);
        row.afterReset = {removedCells: view?.removedCells ?? null, removedSubSamples: view?.removedSubSamples ?? null, holds: view?.holds ?? null,
          baselineDigest: view?.native?.baselineDigest ?? null, digest: view?.native?.digest ?? null};
      } catch (error) { if (error instanceof SessionOver) throw error; row.error = String(error.message ?? error).split('\n')[0]; await recoverState(); }
      await delay_(2500);
      await footprints.running;
      row.footprint = await processFootprints();
      // Each process at its lowest over 30 s at rest, so a heap that collects on its own is not read at the top of its climb.
      for (let k = 0; k < 6; k++) {
        await delay_(5000);
        const at = Date.now(), rest = await processFootprints(at);
        row.restSamples.push({at, processes: rest.processes});
        // A kind that was missed once has no lowest.
        row.lowest = Object.fromEntries(Object.entries(rest).filter(([key]) => !['sumMiB', 'processes'].includes(key)).map(([key, v]) => [key, Math.min(v ?? NaN, row.lowest?.[key] ?? Infinity)]));
      }
      row.lowest.all = Object.values(row.lowest).reduce((a, v) => a + v, 0);
      row.load = loadavg()[0];
      row.workingSet = appMetrics();
      row.retained = await retained();
      out.resetCycles.push(row);
      const ends = i === warmUps - 1 || i === warmUps + count - 1;          // of the warm-up, or of the count
      // Snapshotting forces collection. Only a separate diagnostic run may do this.
      if (ctx.heapSnapshot && ends) {
        out.heapDiagnostics = true;
        out.indicative = true;
        await ctx.heapSnapshot(i);
      }
      if (ends) out.resetStills[i] = await still('reset-' + i);
      note('reset-cycle', i, row.error ?? `visible ${Math.round(row.resetToVisibleMs)} ms, footprint ${row.footprint.sumMiB} MiB`);
      persist(out);
    }
    out.resetGrowthMiB = growthOf(out.resetCycles[warmUps - 1].lowest, out.resetCycles.slice(-count));
    // Also a diagnostic: whether the last five Resets rest higher than the five before them.
    const last = out.resetCycles.slice(warmUps).slice(-10).map(r => r.lowest.all);
    out.resetStillRising = last.length === 10 ? median(last.slice(5)) > median(last.slice(0, 5)) : null;
    const {perTen, error, worstTen, endLessStart, halves} = out.resetGrowthMiB.all;
    note(`reset memory, diagnostic: ${perTen} ± ${error} MiB over ten Resets, worst ten ${worstTen}, from ${count} after ${warmUps} declared to warm up${out.resetStillRising ? ' (STILL RISING)' : ''}; last less warm-up ${endLessStart}, medians of the halves ${halves}`);
    for (const [key, growth] of Object.entries(out.resetGrowthMiB)) note('reset memory', key, growth);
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
      // While a page still waits for the drive no other is asked for: the next one takes all there is.
      let paging = false;
      pageTimer = setInterval(() => { if (!paging) { paging = true; pages.write().catch(() => {}).finally(() => { paging = false; }); } }, 2000);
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
    // The film is of the session: it begins here, once the window's frames come steadily, and ends with it, before anything is taken down.
    await film?.begin();
    start.wall = Date.now(); start.t = await now();
    out.startedAt = start.t;
    out.startEpochMs = start.wall;   // the same moment on the wall clock, which the memory rows carry
    await sampleMemory();
    await handsNow('session start');
    sampleFootprint();
    let ticks = 0;
    const timer = setInterval(() => { sampleMemory().catch(() => {}); if (++ticks % 2 === 0) sampleFootprint(); }, 5000);
    try {
      if (ctx.resetCycles > 0) await resetCycles(ctx.resetCycles);
      else for (let c = 0; c < programme.length; c++) {
        const spec = programme[c];
        out.cycles.push({index: c, startedAt: await now()});
        if (replaying) { await replay(); break; }
        const views = {};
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
            grip.on = false; await key('KeyG', false).catch(() => {});
            // The prepared field is back and the cutter is at its standoff again: that pose is site A for what is left of the cycle.
            siteState.A0 = await pose('right');
            if (out.resets.length <= (out.resetsTaken ?? 0)) return;   // a Reset that failed is not retried in a loop
            out.resetsTaken = out.resets.length;
          }
        };
        // --steps p: a live operator, a separate agent, chooses every input from what the window shows (sandbox-operator.cjs).
        if (stepFilter?.includes('p')) {
          await run('p', () => phase('operate', 'p', async () => { out.operator = await require('./sandbox-operator.cjs').serve({js, send, mouse: ctx.mouse, capture: ctx.capture, size, over: () => Date.now() >= until_()}, ctx.operator); }));
          if (out.operator) record('p', out.operator.finished);   // ended by the operator, not by silence or the clock
          break;
        }
        if (ctx.handStream) {
          await run('m', () => phase('move','m',async () => {
            out.handStream = await require('./sandbox-hand-stream.cjs').runHands({js,bringAt,releaseAll,takeHand,holdKey,trayExchange,advanceToTouching,card},ctx.handStream);
          }));
          break;
        }
        await resets();
        await run('a', () => stepA(spec));
        if (extraction) { await run('x', () => phase('extraction', 'x', stepExtraction)); break; }
        // --steps m (development aid, never part of the programme): free moves of the right hand away from tissue, for the fixed path of a move.
        if (stepFilter?.includes('m')) await run('m', () => stepM());
        // --steps o (unit B1): the skull opening on the intact head with the ordinary controls (sandbox-opening.cjs), once.
        if (stepFilter?.includes('o') && c === 0) await run('o', () => require('./sandbox-opening.cjs').opening({js, q, key, holdKey, releaseAll, mouse, now, pose,
          freshPose, camera, pixelOf, surfaceAt, clearHand, trayExchange, takeHand, bringAt, card, note, phase, sleep, out, shaft, shot, aim: ctx.aim, reset: stepJ}, ctx.opening));
        if (stepFilter?.includes('o')) break;   // the opening is one programme: the session ends after it
        if (!siteState.A0) { siteState.A0 = await pose('right'); out.sites.push({cycle: c, A0: {position: siteState.A0?.position, quaternion: siteState.A0?.quaternion}}); }
        if (operation) {
          persistenceCycles.push(views);
          await operate(spec, run, views);
          if (target) break;
        }
        // Defer Reset through the return to A so the revisit measures what persisted.
        await run('b', () => stepB(spec));
        const formed = await run('c', () => stepC(spec));
        await run('d', () => stepD(spec, formed));
        await run('e', () => stepE(spec));
        const ref = siteState.A0;
        views.leave = await viewDigest('leaving-A').catch(() => null);
        await run('f', () => stepF(spec, ref));
        await run('g', () => stepG(spec, ref, views));
        await resets();
        if (wanted('x')) await run('x', () => stepX());
        if (ctx.mixed && native && c < 2 && !out.mixedBleeding?.some(t => t.after?.bledMm3 > t.before?.bledMm3))
          await stepBleeding();
        await run('h', () => stepH(spec));
        await run('i', () => stepI(spec));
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
    // The operator's end comes first: the episode is stopped, and its recording written, before anything optional is waited for. What belongs to this moment is
    // asked for now (the last picture of the film, memory) and collected after the stop. Only the page is read before it, which has to answer for the stop as well.
    const filmed = film?.end(), measured = Promise.all([sampleMemory().catch(() => {}), sampleFootprint()]);
    filmed?.catch(() => {});
    await Promise.race([contactStill('end').catch(error => { out.endStillError = String(error.message ?? error); }), delay_(5000)]);
    if (operation) out.strokes = await js('window.__episodeHarness.strokes');
    if (ctx.mixed) out.nativeBleeding = await js('window.__sandboxSession.blood');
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
    await filmed;   // bounded by the film itself (compositor-film.cjs); an unfinished one says so in `recording.unfinished`
    await Promise.race([measured, delay_(5000)]);
    out.footprintsSkipped = footprints.skipped;
    out.environmentEnd = environment();
    clearInterval(pageTimer);
    if (drain) await harvest('end');
    out.ends = await js('window.__episodeHarness.ends').catch(() => []);
    const trace = await js(`(()=>{const s=window.__sandboxSession;return {fences:s.fences,stale:s.stale,reduced:s.reduced,held:s.held,drawn:s.drawn,poseHolds:s.poseHolds,poses:s.poses,loops:s.loops,longTasks:window.__episodeHarness.longTasks,asks:window.__episodeHarness.asks,answers:window.__episodeHarness.answers,...(s.handPoses&&{handPoses:s.handPoses,handFrames:s.handFrames})}})()`);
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
    const data = {poses, fences: trace.fences, longTasks: trace.longTasks, stale: trace.stale, reduced: trace.reduced, rates, inputs: rows};
    const t0 = out.startedAt ?? 0, t1 = out.end.at, excluded = out.excluded;
    // A case is what lies between two Resets.
    out.caseSpans = metricsLib.subtractRanges([[t0, t1]], out.phases.filter(p => p.phase === 'reset').map(p => [p.start, p.end])).map(([start, end]) => ({start, end}));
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
    const cutting = out.phases.filter(p => p.start >= t0 && ['cut', 'hold-cut'].includes(p.phase)).map(p => [p.start, p.end]);
    out.total.drawnPose = {session: scenarioLib.drawnPoses(trace.drawn, trace.poses, [[t0, t1]]), cutting: scenarioLib.drawnPoses(trace.drawn, trace.poses, cutting)};
    out.backlog = metricsLib.backlogTrend(out.windows);
    out.memorySamples = memory;
    // Retained growth is the trend of the physical footprint's low points between collections. The working set also moves with what the
    // system compresses and touches again, so its slope is kept beside it and decides nothing.
    out.memory = metricsLib.memorySlopes(out.footprints, start.wall, {lowPointMs: 30000});
    out.workingSet = metricsLib.memorySlopes(memory, t0);
    out.accounting = sessionAccounting(rows);
    // A4: the accounting by first visible response (the owner's gate); `accounting` keeps A3's tip-in-view classification.
    if (rows.some(row => row.firstVisibleClassification !== undefined))
      out.firstVisibleAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.firstVisibleClassification ?? row.classification,
        evidence: row.firstVisibleEvidence ?? row.evidence, ms: row.firstVisibleMs ?? null,
        unexplainedCommands: row.firstVisibleUnexplainedCommands})));
    if (rows.some(row => row.fieldOrCardClassification !== undefined))
      out.fieldOrCardAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.fieldOrCardClassification ?? row.classification,
        evidence: row.fieldOrCardEvidence ?? row.evidence, ms: row.fieldOrCardMs ?? null,
        unexplainedCommands: row.fieldOrCardUnexplainedCommands})));
    if (rows.some(row => row.responseClassification !== undefined))
      out.responseAccounting = sessionAccounting(rows.map(row => ({...row, classification: row.responseClassification ?? row.classification,
        evidence: row.responseEvidence ?? row.evidence, ms: row.responseMs ?? null,
        unexplainedCommands: row.responseUnexplainedCommands})));
    out.inputKinds = out.accounting.kinds;
    out.engineReports = sessionEpisodes.map(e => ({episodeId: e.episodeId, label: e.label, sent: e.sent, poses: e.poses, behindPoses: e.behindPoses, meter: {inputs: e.meter.inputs, measured: e.meter.measured, staleGeometry: e.meter.staleGeometry, displayFps: e.meter.displayFps, tickRate: e.meter.tickRate, simulatedOverWall: e.meter.simulatedOverWall}, summarizeMs: e.summarizeMs}));
    out.trace = {poses: poses.length, fences: trace.fences.length, stale: trace.stale.length, longTasks: trace.longTasks.length, rates: rates.length, inputs: rows.length};
    out.rawTrace = {...trace, rates, inputs: rows};
    if (latency) {
      const {native, ...tasks} = await js(`(()=>{const h=window.__episodeHarness;
        return {native:window.__sandboxSession.native,work:window.__sandboxSession.work,clock:h.clock,bands:h.bandTasks,frameTiming:h.frameTiming,render:h.renderTasks,stages:h.fieldStages}})()`);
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
    out.steps = stepRemovals(stepRuns, sessionEpisodes, REMOVAL_STEPS);
    out.stepRuns = stepRuns;
    out.removal = {total: archivedRemoval(sessionEpisodes), left: archivedRemoval(sessionEpisodes, {slot: 'left'}), right: archivedRemoval(sessionEpisodes, {slot: 'right'})};
    if (out.operator?.inputs) {
      const {rows, summary} = operatorInputClocks(out.operator.inputs, sessionEpisodes);
      require('node:fs').writeFileSync(require('node:path').join(ctx.operator.record, 'input-clocks.json'), JSON.stringify(rows));
      out.operator = {...out.operator, inputs: undefined, clocks: summary};
    }
    for (const row of out.opening?.steps ?? []) row.evidence = archivedRemoval(sessionEpisodes, {from: row.start, to: row.end});
    out.programme = {steps: out.steps, holdKind: out.holdKind ?? null, resets: out.resets.length, resetsRequired: wanted('j') ? scenarioLib.resetPlan(durationS).length : 0,
      leftAndReturned: !!out.leftAndReturned, revisit: !!out.steps.g?.okCount, requestedSteps: stepFilter, ...(operation ? {sequence: target ? OPERATION_STEPS.filter(step => cross || resting ? (recut ? 'abcrk' : 'abcr').includes(step.id) : step.id !== 'k') : OPERATION_STEPS} : {})};
    out.completed = !out.error && (ctx.resetCycles > 0 ? out.resetCycles?.length === out.resetWarmUps + ctx.resetCycles : out.operator ? out.operator.finished : out.compared || out.end.wallS >= durationS - 2);
    out.gates = scenarioLib.evaluateSessionGates({requestedS: durationS, runKind: out.runKind, completed: out.completed, error: out.error, programme: out.programme, total: out.total, windows: out.windows,
      backlog: out.backlog, memory: out.memory, accounting: out.accounting, firstVisibleAccounting: out.firstVisibleAccounting, fieldOrCardAccounting: out.fieldOrCardAccounting, responseAccounting: out.responseAccounting, persistence: out.persistence});
    const totalNoProbe = metricsLib.sessionRangeMetrics(data, [[t0, t1]], excluded.concat(probeRanges));
    totalNoProbe.staleFrames = out.total.staleFrames; totalNoProbe.staleOf = out.total.staleOf;
    out.gatesWithoutProbe = scenarioLib.evaluateSessionGates({requestedS: durationS, runKind: out.runKind, completed: out.completed, error: out.error, programme: out.programme, total: totalNoProbe,
      windows: out.windows.filter(w => !w.probe), backlog: metricsLib.backlogTrend(out.windows.filter(w => !w.probe)), memory: out.memory,
      accounting: out.accounting, firstVisibleAccounting: out.firstVisibleAccounting, fieldOrCardAccounting: out.fieldOrCardAccounting, responseAccounting: out.responseAccounting, persistence: out.persistence});
    metricsLib.measureInputAdmission(out);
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
        {id: 'mixed-bleeding', gate: (out.mixedBleeding ?? []).some(t => t.privileged) ? 'Privileged check, not an operator\'s action: an opened vessel bleeds' : 'Bleeding after scissors closure', status: bleeding.status, target: 'new native vessel injury, open wound and positive bled volume',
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

module.exports = {sandboxSession};
