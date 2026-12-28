'use strict';
// Live render, delivery and input-to-visible metrics of a held manipulation (docs/rehearsal-performance.md,
// "Live render metrics: definitions"). The renderer side (`installLiveRenderTrace`) records compact rows on the
// renderer clock; `summarizeLiveRender` turns them into six separately named groups:
//   continuousRender   frames submitted per second over the held window, frame intervals, CPU submit and GPU
//                      timer frame time (median/p95/max, frames over 16.7 and 33.3 ms)
//   stateDelivery      accepted states received, shown (first drawn by a GPU-fenced frame) and skipped per second
//   visibleChange      fenced frames per second that differ from their predecessor because of an engine change,
//                      by kind (pose, geometry, tissue, liquid); accepted/received -> settled geometry delay
//   inputToVisible     trusted input CHANGES (press, reversal, activation, release, stop) to the GPU fence of the
//                      first frame showing an engine-accepted consequence: the pose stream (drawn instrument) and
//                      geometry (settled removal), with the latency split by stage
//   simulation         world ticks and simulated seconds per wall second and lag, as the loop reports them
//   memory             renderer, GPU and main process working sets and sidecar RSS (sampled by the main process)
// Main-thread stalls (a 4 ms timer's lateness) are reported with the continuous render group.
const {execFileSync} = require('node:child_process');

function installLiveRenderTrace() {
  if (window.liveRenderTrace) return;
  const t = window.liveRenderTrace = {active: false, frames: [], fences: [], gpu: [], publications: [], states: [],
    loopInputs: [], acks: [], ends: [], deferred: [], inputs: [], stalls: [], loaf: [], work: [], appearance: [], timerMs: 4};
  let appearanceKey = null;
  const on = (type, rows, convert, target = document) => target.addEventListener(type, event => {
    if (t.active) { const row = convert(event.detail, event); if (row) rows.push(row); }
  }, type.startsWith('key') || type.startsWith('pointer') || type === 'wheel' ? true : undefined);
  on('anatomy-frame', t.frames, d => ({serial: d.serial, at: d.at, submittedAt: d.submittedAt, cpuMs: d.cpuMs,
    stateId: d.surgicalStateId, preview: !!d.preview, installMs: d.renderStages?.installMs ?? null, engine: d.engineFrame ?? null}));
  // Per-state main-thread admission work (attribution of stalls): the accepted-state install of setSurgical, once per
  // install, and the renderer's own work events (modeled-state admission/install, source scene, field worker results).
  on('anatomy-frame', t.appearance, d => {
    const a = d.surgicalAppearance;
    if (!a || a.startedAt === appearanceKey) return null;
    appearanceKey = a.startedAt;
    return {stateId: a.stateId, startedAt: a.startedAt, ms: a.ms, motionMs: a.motionMs, effectMs: a.effectMs, sourceMs: a.sourceMs ?? null};
  });
  on('anatomy-work', t.work, d => ({kind: d.kind, startedAt: d.startedAt ?? null, ms: d.ms ?? null, at: performance.now()}));
  on('anatomy-gpu', t.fences, d => ({serial: d.serial, at: performance.now(), completed: !!d.completed, stateId: d.surgicalStateId}));
  on('anatomy-gpu-time', t.gpu, d => ({serial: d.serial, ms: d.milliseconds ?? null, completed: d.completed !== false}));
  on('anatomy-surgical-display', t.publications, d => ({serial: d.frameSerial, stateId: d.surgicalStateId, at: performance.now(), preview: !!d.preview}));
  on('anatomy-deferred', t.deferred, d => ({drainedAt: d.drainedAt, states: d.states}));
  on('surgical-view-delta', t.states, d => d.command === 'liveLoop' ? {loopId: d.loopId, stateId: d.stateId, quantum: d.quantum,
    inputSeq: d.inputSeq, startEpochMs: d.startEpochMs, committedEpochMs: d.committedEpochMs, receivedAt: d.receivedAt,
    handedAt: d.handedAt, mergeMs: d.mergeMs, buildMs: d.buildMs, skippedBefore: d.skippedBefore, lagS: d.lagS,
    status: d.status, operation: d.operation, changedFields: d.changedFields} : null);
  on('surgical-live-input', t.loopInputs, d => ({loopId: d.loopId, seq: d.seq, kind: d.kind, apply: d.apply,
    holdPosition: d.holdPosition, release: d.kind === 'release', at: d.at}));
  on('surgical-live-ack', t.acks, d => ({loopId: d.loopId, stateId: d.stateId, quantum: d.quantum, at: d.at}));
  on('surgical-live-end', t.ends, d => ({loopId: d.loopId, at: d.at, reason: d.reason, stateId: d.stateId}));
  for (const type of ['keydown', 'keyup', 'wheel', 'pointerdown', 'pointerup'])
    on(type, t.inputs, (_, e) => !e.isTrusted || (type === 'keydown' && e.repeat) ? null :
      {type, code: e.code ?? null, deltaY: e.deltaY ?? null, at: e.timeStamp, noticed: performance.now()}, window);
  // Main-thread stalls: lateness of a 4 ms timer chain (only lateness over 8 ms is kept).
  let expected = performance.now() + t.timerMs;
  const tick = () => {
    const now = performance.now(), late = now - expected;
    if (t.active && late > 8) t.stalls.push({at: expected, ms: late});
    expected = now + t.timerMs;
    setTimeout(tick, t.timerMs);
  };
  setTimeout(tick, t.timerMs);
  try {
    new PerformanceObserver(list => {
      if (!t.active) return;
      for (const e of list.getEntries()) t.loaf.push({at: e.startTime, ms: e.duration, blockingMs: e.blockingDuration,
        scripts: (e.scripts ?? []).sort((a, b) => b.duration - a.duration).slice(0, 3)
          .map(s => ({ms: s.duration, invoker: s.invoker, fn: s.sourceFunctionName, url: (s.sourceURL ?? '').split('/').pop()}))});
    }).observe({type: 'long-animation-frame', buffered: false});
  } catch { /* Long animation frame timing is optional. */ }
}

function resetLiveRenderTrace() {
  const t = window.liveRenderTrace;
  for (const key of ['frames', 'fences', 'gpu', 'publications', 'states', 'loopInputs', 'acks', 'ends', 'deferred', 'inputs', 'stalls', 'loaf'])
    t[key].length = 0;
  t.active = true;
  return performance.now();
}

function takeLiveRenderTrace() {
  const t = window.liveRenderTrace;
  t.active = false;
  const {active, timerMs, ...rows} = t;
  return {timerMs, ...rows};
}

const sorted = values => values.filter(Number.isFinite).sort((a, b) => a - b);
function quantile(values, q) {
  const v = sorted(values);
  if (!v.length) return null;
  const i = Math.min(v.length - 1, Math.max(0, Math.ceil(q * v.length) - 1));
  return v[i];
}
const round = n => n === null || n === undefined || !Number.isFinite(n) ? null : Math.round(n * 100) / 100;
function stats(values) {
  const v = sorted(values);
  return {n: v.length, median: round(quantile(v, .5)), p95: round(quantile(v, .95)), max: round(v.at(-1) ?? null)};
}
const tail = values => ({...stats(values), over16_7: values.filter(n => n > 1000 / 60).length, over33_3: values.filter(n => n > 1000 / 30).length});
const perSecond = (count, seconds) => seconds > 0 ? count / seconds : null;

/** Shaft direction (tool +Z) of a quaternion [x, y, z, w]. */
function shaft([x, y, z, w]) { return [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]; }
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Classify trusted input CHANGES from the raw trusted events: Space/Enter/G down = activation, Space/Enter/G up = release,
 * W/S down or a wheel notch from rest = press (+1 advance, -1 withdraw), the same in the opposite direction while
 * moving = reversal, W/S up = stop. Wheel notches within 600 ms in one direction form one press. */
function classifyInputs(inputs) {
  const out = [];
  let moving = 0, lastWheel = null;
  const keys = new Set();
  for (const input of inputs) {
    const code = input.code;
    if (input.type === 'keydown' && (code === 'Space' || code === 'Enter' || code === 'KeyG')) out.push({...input, kind: 'activation'});
    else if (input.type === 'keyup' && (code === 'Space' || code === 'Enter' || code === 'KeyG')) out.push({...input, kind: 'release'});
    else if (input.type === 'keydown' && (code === 'KeyW' || code === 'KeyS')) {
      const direction = code === 'KeyW' ? 1 : -1;
      keys.add(code);
      out.push({...input, kind: moving === -direction ? 'reversal' : 'press', direction});
      moving = direction;
    } else if (input.type === 'keyup' && (code === 'KeyW' || code === 'KeyS')) {
      keys.delete(code);
      if (!keys.size) { out.push({...input, kind: 'stop', direction: moving}); moving = 0; }
      else moving = keys.has('KeyW') ? 1 : -1;
    } else if (input.type === 'wheel' && input.deltaY) {
      const direction = input.deltaY < 0 ? 1 : -1;
      const prior = lastWheel, recent = !!prior && input.at - prior.at < 600;
      lastWheel = {direction, at: input.at};
      if (recent && prior.direction === direction) continue;
      out.push({...input, kind: (recent && prior.direction === -direction) || moving === -direction ? 'reversal' : 'press', direction});
    }
  }
  return out;
}

function summarizeLiveRender(trace, {start, end, slot = 'right', toRenderer = epoch => epoch, loops = [], memory = null, label = null}) {
  const seconds = (end - start) / 1000;
  const inWindow = at => at >= start && at <= end;
  const frames = trace.frames.filter(f => !f.preview && inWindow(f.at));
  const fenceBySerial = new Map(trace.fences.filter(f => f.completed).map(f => [f.serial, f]));
  const gpuBySerial = new Map(trace.gpu.filter(g => g.completed && Number.isFinite(g.ms)).map(g => [g.serial, g.ms]));
  const intervals = frames.slice(1).map((f, i) => f.at - frames[i].at);
  const stalls = trace.stalls.filter(s => inWindow(s.at)).map(s => s.ms);
  const continuousRender = {windowSeconds: round(seconds), frames: frames.length, framesPerSecond: perSecond(frames.length, seconds),
    fencedFrames: frames.filter(f => fenceBySerial.has(f.serial)).length,
    frameIntervalMs: tail(intervals), cpuSubmitMs: tail(frames.map(f => f.cpuMs)),
    gpuMs: tail(frames.map(f => gpuBySerial.get(f.serial)).filter(Number.isFinite)),
    longestFrameGapMs: round(Math.max(0, ...intervals)),
    mainThreadStalls: {...tail(stalls), over8: stalls.length, over50: stalls.filter(n => n > 50).length,
      stalledMsPerSecond: perSecond(stalls.reduce((a, b) => a + b, 0), seconds)}};
  // Accepted states: every live state the renderer received; shown = a fenced frame first drew its pose or geometry.
  const states = trace.states.filter(s => inWindow(s.receivedAt));
  const order = new Map(trace.states.map((s, i) => [s.stateId, i]));
  const fenced = trace.frames.filter(f => !f.preview && fenceBySerial.has(f.serial));
  const firstShown = new Map();
  for (const f of fenced) for (const id of [f.engine?.poseStateId, f.engine?.settledStateId, f.engine ? null : f.stateId])
    if (id && !firstShown.has(id)) firstShown.set(id, {frame: f, fence: fenceBySerial.get(f.serial)});
  for (const p of trace.publications) if (!p.preview && !firstShown.has(p.stateId) && fenceBySerial.has(p.serial))
    firstShown.set(p.stateId, {frame: trace.frames.find(f => f.serial === p.serial), fence: fenceBySerial.get(p.serial)});
  const shown = states.filter(s => firstShown.has(s.stateId));
  const engineSkipped = states.reduce((sum, s) => sum + (s.skippedBefore ?? 0), 0);
  const stateDelivery = {received: states.length, shown: shown.length, receivedNotShown: states.length - shown.length,
    engineCoalesced: engineSkipped, receivedPerSecond: perSecond(states.length, seconds), shownPerSecond: perSecond(shown.length, seconds),
    skippedPerSecond: perSecond(states.length - shown.length + engineSkipped, seconds),
    receiptToFirstShownMs: stats(shown.map(s => firstShown.get(s.stateId).fence.at - s.receivedAt))};
  // Visible engine change: a fenced frame whose engine record marks a change.
  const changedFrames = frames.filter(f => fenceBySerial.has(f.serial) && f.engine?.changed?.length);
  const kinds = ['pose', 'geometry', 'tissue', 'liquid'];
  const byKind = Object.fromEntries(kinds.map(k => [k, perSecond(changedFrames.filter(f => f.engine.changed.includes(k)).length, seconds)]));
  // Settled geometry: first fenced frame whose settled state is this state or a later one of the same stream.
  const geometryFields = new Set(['removed', 'cusaV4', 'operativeExposureV1', 'cuts', 'materialBoundaryV1']);
  const settled = fenced.filter(f => f.engine?.settledStateId && order.has(f.engine.settledStateId));
  const settle = states.filter(s => s.changedFields?.some(n => geometryFields.has(n))).map(s => {
    const i = order.get(s.stateId);
    const f = settled.find(row => order.get(row.engine.settledStateId) >= i && row.at >= s.receivedAt - 1);
    const fenceAt = f ? fenceBySerial.get(f.serial).at : null;
    const special = s.changedFields.includes('removed') ? 'whole-cell removal' : s.changedFields.includes('brainShiftV1') ? 'brain shift' : null;
    return {stateId: s.stateId, quantum: s.quantum, special, acceptedToSettledMs: fenceAt === null || !Number.isFinite(s.committedEpochMs) ? null : fenceAt - toRenderer(s.committedEpochMs),
      receiptToSettledMs: fenceAt === null ? null : fenceAt - s.receivedAt, sameState: f?.engine.settledStateId === s.stateId};
  });
  const ordinary = settle.filter(r => !r.special);
  const visibleChange = {framesPerSecond: perSecond(changedFrames.length, seconds), byKind,
    geometrySettle: {states: settle.length, ordinaryAcceptedToSettledMs: stats(ordinary.map(r => r.acceptedToSettledMs)),
      ordinaryReceiptToSettledMs: stats(ordinary.map(r => r.receiptToSettledMs)),
      special: settle.filter(r => r.special).map(r => ({special: r.special, quantum: r.quantum,
        acceptedToSettledMs: round(r.acceptedToSettledMs), receiptToSettledMs: round(r.receiptToSettledMs)}))}};
  const inputToVisible = inputLatency(trace, {slot, toRenderer, fenceBySerial, end});
  const ticks = loops.reduce((a, l) => a + (l.worldTicks ?? 0), 0), wall = loops.reduce((a, l) => a + (l.wallSeconds ?? 0), 0),
    simulated = loops.reduce((a, l) => a + (l.simulatedSeconds ?? 0), 0);
  const simulation = {loops: loops.length, worldTicks: ticks, wallSeconds: round(wall), simulatedSeconds: round(simulated),
    worldTicksPerWallSecond: wall > 0 ? round(ticks / wall) : null, simulatedPerWallSecond: wall > 0 ? round(simulated / wall) : null,
    lagSeconds: stats(states.map(s => s.lagS))};
  return {label, definitions: 'docs/rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#live-render-metrics-definitions', continuousRender, stateDelivery,
    visibleChange, inputToVisible, simulation, memory};
}

/** Input change to the first fenced frame showing its engine-accepted consequence. An input is bound to the live
 * intent revision it produced (the first `surgical-live-input` at or after it: loop and sequence); a consequence is
 * only accepted from a state of that loop that consumed that revision or a later one (`inputSeq`), so a later
 * input's effect is never credited to an earlier one. */
function inputLatency(trace, {slot, toRenderer, fenceBySerial, end}) {
  const inputs = classifyInputs(trace.inputs);
  const frames = trace.frames.filter(f => !f.preview && f.engine?.slots?.[slot] && fenceBySerial.has(f.serial));
  const removal = new Map();
  for (const f of trace.frames) if (f.engine?.settledStateId && f.engine.removal) removal.set(f.engine.settledStateId, f.engine.removal);
  const states = trace.states;
  const stateOf = new Map(states.map(s => [s.stateId, s]));
  const rows = [];
  for (const [index, input] of inputs.entries()) {
    const next = inputs[index + 1]?.at ?? end + 5000;
    const revision = trace.loopInputs.find(r => r.at >= input.at - .5);
    const before = frames.findLast(f => f.at < input.at) ?? frames.find(f => f.at >= input.at);
    if (!before) continue;
    const tool = f => f.engine.slots[slot];
    const axis = shaft(tool(before).quaternion);
    const consumed = f => {
      const st = stateOf.get(f.engine.poseStateId);
      return !!revision && !!st && st.loopId === revision.loopId && st.inputSeq >= revision.seq && st.status !== 'rejected' ? st : null;
    };
    const terminal = revision && trace.ends.find(e => e.loopId === revision.loopId);
    const after = frames.filter(f => f.at >= input.at && (!terminal || !stateOf.get(f.engine.poseStateId) ||
      stateOf.get(f.engine.poseStateId).loopId === revision.loopId));
    let hit = null;
    if (!revision) hit = null;
    else if (input.kind === 'activation') {
      hit = after.find(f => consumed(f) && (tool(f).active || consumed(f).operation === 'apply' || consumed(f).operation === 'activate'));
    } else if (input.kind === 'press' || input.kind === 'reversal') {
      // Press: the tip moves 0.01 mm along the requested direction from where it was drawn at the input.
      // Reversal: from the farthest point drawn in the old direction after the input.
      const p0 = dot(tool(before).position, axis) * input.direction;
      let extreme = input.kind === 'press' ? p0 : -Infinity;
      for (const f of after) {
        const along = dot(tool(f).position, axis) * input.direction;
        if (input.kind === 'reversal') extreme = Math.max(extreme, -along) ;
        const moved = input.kind === 'press' ? along - p0 : extreme + along;
        if (consumed(f) && moved > .01) { hit = f; break; }
      }
    } else {
      // Release and stop: a state of the loop sampled after the input (a release no longer applies), or the loop's
      // terminal state when the release ended it.
      hit = after.find(f => { const st = consumed(f); return st && (input.kind === 'stop' || st.operation !== 'apply' && !tool(f).active); }) ??
        (terminal?.stateId ? after.find(f => states.findIndex(s => s.stateId === f.engine.poseStateId) >=
          states.findIndex(s => s.stateId === terminal.stateId) && states.some(s => s.stateId === terminal.stateId)) : null);
    }
    const fence = hit ? fenceBySerial.get(hit.serial) : null;
    const state = hit ? stateOf.get(hit.engine.poseStateId) : null;
    const row = {kind: input.kind, code: input.code, direction: input.direction ?? null, at: round(input.at),
      revision: revision ? {loopId: revision.loopId, seq: revision.seq, atMs: round(revision.at - input.at)} : null,
      poseToFenceMs: fence ? round(fence.at - input.at) : null, beforeNextInput: fence ? fence.at < next : null,
      stages: state && fence ? {toEngineSampleMs: round(toRenderer(state.startEpochMs) - input.at),
        sampleToCommitMs: Number.isFinite(state.committedEpochMs) ? round(state.committedEpochMs - state.startEpochMs) : null,
        commitToReceiptMs: Number.isFinite(state.committedEpochMs) ? round(state.receivedAt - toRenderer(state.committedEpochMs)) : null,
        receiptToFenceMs: round(fence.at - state.receivedAt)} : null};
    // Geometry: removal drawn settled after an activation or a press while active.
    if (input.kind === 'activation' || (input.kind === 'press' && tool(before).active)) {
      const base = before.engine.settledStateId ? removal.get(before.engine.settledStateId)?.subSamples ?? null : null;
      const g = base === null ? null : trace.frames.find(f => !f.preview && f.at >= input.at && f.at < next + 2000 &&
        f.engine?.settledStateId && (removal.get(f.engine.settledStateId)?.subSamples ?? base) > base && fenceBySerial.has(f.serial));
      row.geometryToFenceMs = g ? round(fenceBySerial.get(g.serial).at - input.at) : null;
    }
    rows.push(row);
  }
  const kinds = ['press', 'reversal', 'activation', 'release', 'stop'];
  const summary = Object.fromEntries(kinds.map(k => {
    const r = rows.filter(row => row.kind === k);
    return [k, {inputs: r.length, measured: r.filter(row => row.poseToFenceMs !== null).length, poseMs: stats(r.map(row => row.poseToFenceMs)),
      receiptToFenceMs: stats(r.map(row => row.stages?.receiptToFenceMs)), toEngineSampleMs: stats(r.map(row => row.stages?.toEngineSampleMs))}];
  }));
  const geometry = rows.filter(r => 'geometryToFenceMs' in r);
  return {byKind: summary, geometry: {inputs: geometry.length, measured: geometry.filter(r => r.geometryToFenceMs !== null).length,
    ms: stats(geometry.map(r => r.geometryToFenceMs))}, allPoseMs: stats(rows.map(r => r.poseToFenceMs)), rows};
}

/** Main process: working sets of the app's processes (KB from Electron) and the sidecars' RSS (ps), in MiB. */
function sampleMemory(app, sidecarPids) {
  const byType = {};
  for (const m of app.getAppMetrics()) {
    const type = m.type === 'Tab' ? 'renderer' : m.type === 'GPU' ? 'gpu' : m.type === 'Browser' ? 'main' : m.type.toLowerCase();
    byType[type] = (byType[type] ?? 0) + (m.memory?.workingSetSize ?? 0) / 1024;
  }
  let sidecar = 0;
  for (const pid of sidecarPids) {
    try { sidecar += Number(execFileSync('ps', ['-o', 'rss=', '-p', String(pid)], {encoding: 'utf8', timeout: 2000}).trim()) / 1024; } catch { /* exited */ }
  }
  return {at: performance.timeOrigin + performance.now(), ...Object.fromEntries(Object.entries(byType).map(([k, v]) => [k, round(v)])), sidecar: round(sidecar)};
}
function summarizeMemory(samples) {
  const keys = [...new Set(samples.flatMap(s => Object.keys(s)))].filter(k => k !== 'at');
  return Object.fromEntries(keys.map(k => [k + 'MiB', {start: samples[0]?.[k] ?? null, peak: round(Math.max(...samples.map(s => s[k] ?? 0))), end: samples.at(-1)?.[k] ?? null}]));
}

/** A phase-randomised, NOT feedback-paced trial schedule: every step waits a random interval drawn from its range,
 * independent of what the app shows. `cycle` lists [name, code, down, [minMs, maxMs]]; the same random draw can be
 * reused by a step ('same') so a withdraw matches its advance. */
function trialSchedule(cycles, cycle, seed) {
  let x = seed >>> 0 || 1;
  const random = () => { x ^= x << 13; x >>>= 0; x ^= x >>> 17; x ^= x << 5; x >>>= 0; return x / 2 ** 32; };
  const steps = [];
  for (let c = 0; c < cycles; c++) {
    let last = 0;
    for (const [name, code, down, range] of cycle) {
      const wait = range === 'same' ? last : range[0] + random() * (range[1] - range[0]);
      last = wait;
      steps.push({name: `${name}-${c + 1}`, code, down, waitMs: Math.round(wait)});
    }
  }
  return steps;
}

if (require.main === module) {
  // Recompute a summary from a saved trace: node live-render-metrics.cjs TRACE.json LIVE.json [slot]
  const fs = require('node:fs');
  const saved = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), live = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
  const {trace, clockOffset, traceStart, memory} = saved;
  const at = trace.inputs.map(row => row.at), start = at.length ? Math.min(...at) : traceStart, end = at.length ? Math.max(...at) : start;
  const run = live.manipulation.find(r => process.argv[2].includes(`trace-${r.kind}-`)) ?? live.manipulation[0];
  const loops = live.loops.filter(l => run.loopIds ? run.loopIds.includes(l.requestId) : true);
  process.stdout.write(JSON.stringify(summarizeLiveRender(trace, {start, end, slot: process.argv[4] ?? run.slot ?? 'right',
    toRenderer: epoch => epoch - clockOffset, loops, memory: summarizeMemory(memory), label: process.argv[2]}), null, 1) + '\n');
}


// --- Free Sandbox session (verify-live-practice.cjs --sandbox --session): pure aggregation over the records of one session.
// Every time is a renderer millisecond (performance.now). A range is [start, end); `excluded` ranges (Pause, leaving the tab,
// a Reset until the field runs again, the harness's own reads) are not simulation time and are left out of every rate.
const SESSION_RATE_HZ = 40;
const SESSION_WINDOW_MS = 10000;
const INPUT_CLASSES = ['applied', 'superseded', 'cancelled', 'refused', 'no-effect-by-law', 'outside-view', 'unexplained'];

function mergeRanges(ranges) {
  const rows = ranges.map(([a, b]) => [a, b]).filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b) && b > a).sort((x, y) => x[0] - y[0]);
  const out = [];
  for (const [a, b] of rows) {
    if (out.length && a <= out.at(-1)[1]) out.at(-1)[1] = Math.max(out.at(-1)[1], b); else out.push([a, b]);
  }
  return out;
}
function subtractRanges(ranges, excluded) {
  const out = [], omit = mergeRanges(excluded);
  let first = 0;
  for (const [a, b] of mergeRanges(ranges)) {
    let from = a;
    while (first < omit.length && omit[first][1] <= a) first++;
    for (let i = first; i < omit.length && omit[i][0] < b; i++) {
      const [x, y] = omit[i];
      if (x > from) out.push([from, x]);
      from = Math.max(from, y);
    }
    if (from < b) out.push([from, b]);
  }
  return out;
}
const rangesLength = ranges => ranges.reduce((total, [a, b]) => total + Math.max(0, b - a), 0);
// Callers supply sorted disjoint intervals from mergeRanges/subtractRanges.
function inRanges(t, ranges) {
  let low=0, high=ranges.length;
  while (low<high) {
    const i=(low+high)>>>1;
    if (ranges[i][1]<=t) low=i+1; else high=i;
  }
  return low<ranges.length && t>=ranges[low][0];
}

/**
 * Metrics of one set of ranges. `poses`: {at, episode, quantum, simulatedS, lagS}, `fences`: completion times of GPU-fenced frames,
 * `longTasks`: {at, ms}, `stale`: frame times drawing older geometry, `reduced`: frame times at a moving view's reduced resolution, `rates`: the engine's one-second rate rows {at, tickMs, behindTicks},
 * Diagnostic POSE rates use the whole active span. Only activeWindows uses the complete native tick stream.
 */
function sessionRangeMetrics({poses = [], fences = [], longTasks = [], stale = [], reduced = null, rates = [], inputs = [], rawTicks}, ranges, excluded = []) {
  const active = subtractRanges(ranges, excluded), seconds = rangesLength(active) / 1000;
  let ticks = 0, simulatedS = 0, received = 0;
  const owed = [];
  for (const [a, b] of active) {
    const rows = poses.filter(p => p.at >= a && p.at < b);
    received += rows.length;
    for (let i = 0; i < rows.length; i++) {
      const prev = rows[i-1], p = rows[i];
      const first = !prev || prev.episode !== p.episode;
      ticks += first ? 1 : p.quantum - prev.quantum;
      simulatedS += first ? 1 / SESSION_RATE_HZ : p.simulatedS - prev.simulatedS;
    }
    for (const p of rows) if (Number.isFinite(p.lagS)) owed.push(p.lagS * SESSION_RATE_HZ);
  }
  const fenced = fences.filter(t => inRanges(t, active)).length;
  const reducedFrames = reduced ? reduced.filter(t => inRanges(t, active)).length : null;   // null: the driver did not record it
  const rows = rates.filter(r => inRanges(r.at, active));
  const tasks = longTasks.filter(t => inRanges(t.at, active));
  const own = inputs.filter(row => inRanges(row.inputAt, active));
  const tickMs = rawTicks?.filter(t => inRanges(t.at, active)).map(t => t.tickMs);
  const matched = own.filter(row => row.classification === 'applied' && Number.isFinite(row.ms)).map(row => row.ms);
  // A4: the first visible response (rows carry it beside A3's tip-in-view quantity; older rows have only the latter).
  const firstClass = row => row.firstVisibleClassification ?? row.classification;
  const firstMs = row => row.firstVisibleClassification === undefined ? row.ms : row.firstVisibleMs;
  const response = own.filter(row => row.responseClassification === 'applied' && Number.isFinite(row.responseMs)).map(row => row.responseMs);
  const card = own.filter(row => row.fieldOrCardClassification === 'applied' && Number.isFinite(row.fieldOrCardMs)).map(row => row.fieldOrCardMs);
  const first = own.filter(row => firstClass(row) === 'applied' && Number.isFinite(firstMs(row))).map(firstMs);
  return {seconds: round(seconds), fenced, fps: perSecond(fenced, seconds), reducedFrames, fullResolutionFps: reduced ? perSecond(fenced - reducedFrames, seconds) : null,
    posesReceived: received, ticks, ticksPerSecond: perSecond(ticks, seconds),
    simulatedS: round(simulatedS), simulatedOverWall: perSecond(ticks / SESSION_RATE_HZ, seconds),
    owedTicks: {n: owed.length, mean: owed.length ? round(owed.reduce((a, v) => a + v, 0) / owed.length) : null,
      p95: round(quantile(owed, .95)), max: owed.length ? round(owed.reduce((m, v) => Math.max(m, v), -Infinity)) : null},
    behindTicksMax: rows.length ? Math.max(...rows.map(r => r.behindTicks ?? 0)) : null,
    tickMs: tickMs?.length ? distribution(tickMs) : null,
    longTasks: {n: tasks.length, totalMs: round(tasks.reduce((a, t) => a + t.ms, 0)), maxMs: round(tasks.reduce((m, t) => Math.max(m, t.ms), 0))},
    staleFrames: stale.filter(t => inRanges(t, active)).length,
    inputs: {n: own.length, counts: Object.fromEntries(INPUT_CLASSES.map(k => [k, own.filter(row => row.classification === k).length])),
      matched: matched.length, responseMs: {p50: round(quantile(matched, .5)), p95: round(quantile(matched, .95)), max: round(matched.length ? Math.max(...matched) : null)},
      ...(own.some(row => row.fieldOrCardClassification !== undefined) ? {fieldOrCard: {
        counts: Object.fromEntries(INPUT_CLASSES.map(k => [k, own.filter(row => row.fieldOrCardClassification === k).length])),
        matched: card.length, responseMs: {p50: round(quantile(card, .5)), p95: round(quantile(card, .95)), max: round(card.length ? Math.max(...card) : null)}}} : {}),
      ...(own.some(row => row.responseClassification !== undefined) ? {response: {
        counts: Object.fromEntries(INPUT_CLASSES.map(k => [k, own.filter(row => row.responseClassification === k).length])),
        matched: response.length, responseMs: {p50: round(quantile(response, .5)), p95: round(quantile(response, .95)), max: round(response.length ? Math.max(...response) : null)}}} : {}),
      firstVisible: {counts: Object.fromEntries(INPUT_CLASSES.map(k => [k, own.filter(row => firstClass(row) === k).length])),
        matched: first.length, responseMs: {p50: round(quantile(first, .5)), p95: round(quantile(first, .95)), max: round(first.length ? Math.max(...first) : null)}}}};
}

// [a,a+10000) changes just AFTER a completion leaves or enters. Use the
// midpoint of that constant interval for a reproducible worst window. Do not
// stitch across a pause or a reset. Empty windows inside a measured span count.
function slidingRates(times, spans, visit) {
  if (!Array.isArray(times) || !times.every(Number.isFinite)) return null;
  const sorted = times.slice().sort((a, b) => a - b);
  let left = 0, right = 0, min = null, max = null;
  for (const [start, end] of spans) {
    const last = end - SESSION_WINDOW_MS;
    if (start > last) continue;
    while (sorted[left] < start) left++;
    while (sorted[right] - SESSION_WINDOW_MS < start) right++;
    let at = start;
    for (;;) {
      const count = right - left;
      if (visit) visit(at,left,right);
      if (!min || count < min.count) min = {at, count};
      if (!max || count > max.count) max = {at, count};
      const crossing = () => Math.min(sorted[left] ?? Infinity, (sorted[right] ?? Infinity) - SESSION_WINDOW_MS);
      const next = crossing();
      if (next >= last) break;
      while (sorted[left] === next) left++;
      while (sorted[right] - SESSION_WINDOW_MS === next) right++;
      at = (next + Math.min(last, crossing())) / 2;
    }
  }
  return min && {min: min.count / 10, max: max.count / 10, minAt: min.at, maxAt: max.at};
}

// Apply the same half-open window sweep to latency distributions. Preserve
// the witness count: a single input may constitute a whole activity window.
function worstP95(events, spans) {
  const ordered=events.slice().sort((a,b)=>a[0]-b[0]), values=[];
  const index=ms=>{
    let a=0,b=values.length;
    while(a<b){const m=(a+b)>>>1;if(values[m]<ms)a=m+1;else b=m;}
    return a;
  };
  let first=0,end=0,worst=null;
  slidingRates(ordered.map(e=>e[0]),spans,(at,left,right)=>{
    if(left>=end){values.length=0;first=end=left;}
    while(first<left)values.splice(index(ordered[first++][1]),1);
    while(end<right){const ms=ordered[end++][1];values.splice(index(ms),0,ms);}
    const n=values.length, p95=values[Math.ceil(.95*n)-1];
    if(n && (!worst || worst.p95<p95))worst={at,n,p95};
  });
  return worst;
}

function distribution(ms) {
  const v = sorted(ms);
  const rank = p => v[Math.ceil(p * v.length) - 1] ?? null;
  return {n: v.length, p50: rank(.5), p95: rank(.95), p99: rank(.99), max: v.at(-1) ?? null};
}

// Electron's time origin and the native runner's epoch come from different
// samples of the adjustable system clock. Both durations are monotonic. A tick
// must start after its command was sent and finish before its field arrived.
// Intersect those bounds once per episode instead of correcting individual
// negative hops, or assuming Python time.time() does not drift over 30 min.
function tickClock(e, renderer, batches) {
  if (!renderer?.valid || !Number.isFinite(renderer.offset)) return {valid: false};
  let low = -Infinity, high = Infinity;
  for (const c of e.commands ?? []) {
    const start = e.inputs?.[c.seq]?.tickStartEpochMs;
    if (Number.isFinite(start) && Number.isFinite(c.sentAt))
      high = Math.min(high, start - (c.dispatchAt ?? c.sentAt));
  }
  const receipts = new Map(e.receipts ?? []);
  for (const batch of batches) for (const t of batch?.ticks ?? []) {
    const arrived = receipts.get(t.revision)?.rendererAt;
    if (Number.isFinite(arrived)) low = Math.max(low, batch.epochMs + 1000*t.endWall - arrived);
  }
  if (!Number.isFinite(high) || !Number.isFinite(low))
    return {valid: true, offset: renderer.offset, maxErrorMs: renderer.maxErrorMs, source: 'renderer only'};
  // Chromium can quantize performance.now() to 0.1 ms.
  low -= .2;
  high += .2;
  return {valid: low <= high, offset: (high+low)/2, maxErrorMs: (high-low)/2, low, high, source: 'native bracket'};
}

// One record per event and hand per clock. A command can both move a tool and
// cut. A change of text, including the depth card, never supplies a tool frame.
function responseLinks(episode, clock, ticks) {
  const commands = new Map((episode.commands ?? []).map(c => [c.seq, c]));
  const frames = new Map(), wanted = new Set();
  for (const m of [...(episode.drawnTool ?? []), ...(episode.firstVisible ?? [])]) wanted.add(m.frameSerial);
  for (const frame of episode.completed ?? []) if (wanted.has(frame.serial)) frames.set(frame.serial, frame);
  const links = [];
  for (const [kind, matches] of [['tool', episode.drawnTool], ['physical', episode.firstVisible]]) {
    const winners = new Map();
    for (const m of matches ?? []) {
      const c = commands.get(m.seq), first = c?.first;
      // Releasing feed with a powered CUSA held requests removal, no travel.
      if (kind === 'tool' && c?.kind === 'apply' && first?.acceptedHand?.instrument === 'cusa') continue;
      const contact = !!first?.contactStop || /contact/.test(first?.outcomeClass ?? '');
      if (kind === 'physical' && !['removal', 'heat', 'liquid'].includes(m.effect) &&
          !(contact || ['grasp', 'release', 'hold', 'extract'].includes(c?.kind))) continue;
      const k = m.slot + '/' + m.inputAt;
      if (!winners.has(k) || m.ms < winners.get(k).ms) winners.set(k, m);
    }
    for (const m of winners.values()) {
      const command = commands.get(m.seq), timing = m.timing, stamp = timing?.stamps;
      const frame = frames.get(m.frameSerial), tick = ticks.get(timing?.consumedRevision);
      const fenceAt = frame?.fenceAt, ms = fenceAt - m.inputAt;
      const tickStartAt = clock?.valid ? stamp?.input?.tickStartEpochMs - clock.offset : null;
      const field = frame?.contentRevision ?? frame?.fieldRevision;
      const installed = !['removal','liquid','heat'].includes(m.effect) || field >= m.revision &&
        (m.effect !== 'removal' || frame?.wallRevision >= m.revision);
      const linked = command?.eventTimed === true && command.slot === m.slot && command.inputAt === m.inputAt &&
        !!tick && ticks.has(m.revision) && stamp?.fenceAt === fenceAt && Number.isFinite(ms) && ms >= 0 &&
        stamp?.inputAt === m.inputAt && m.inputAt <= stamp.intentAt && stamp.intentAt <= stamp.dispatchAt &&
        Number.isFinite(tickStartAt) && tickStartAt + clock.maxErrorMs >= stamp.dispatchAt && tickStartAt <= tick.at &&
        timing.consumedRevision <= m.revision && ticks.get(m.revision).at <= frame.at + clock.maxErrorMs &&
        installed && frame.poseRevision >= m.revision && frame.frameStartedAt <= frame.at && frame.at <= fenceAt &&
        Math.abs(ms - m.ms) < .001;
      links.push({kind, episode: episode.episodeId, slot: m.slot, seq: m.seq, inputAt: m.inputAt,
        intentAt: stamp?.intentAt, dispatchAt: stamp?.dispatchAt, tick: timing?.consumedRevision,
        tickStartAt, tickEndAt: tick?.at,
        effect: m.effect, effectTick: m.revision, effectAt: ticks.get(m.revision)?.at,
        frameSerial: m.frameSerial, frameStartedAt: frame?.frameStartedAt, submittedAt: frame?.at,
        pose: frame?.poseRevision, field, wall: frame?.wallRevision,
        fenceAt, ms, linked});
    }
  }
  return links;
}

function sessionFootprint(session, spans) {
  const samples = session.footprints ?? [], warm = session.warmUpMs;
  const peak = samples.reduce((m, s) => {
    const values = Object.values(s.processes ?? {}).filter(Number.isFinite);
    const total = values.length ? values.reduce((a,b) => a+b,0) : s.sumMiB;
    return Number.isFinite(total) ? Math.max(m ?? 0, total) : m;
  }, null);
  const offset = session.startEpochMs - session.startedAt;
  // Every process of the run. One may begin or end during it if the session recorded that (`processesSeen`); a row has to hold every process alive then.
  const seen = session.processesSeen ?? {}, resets = session.resetCycles ?? [];
  const processes = [...new Set(samples.flatMap(s => Object.keys(s.processes ?? {})).concat(Object.keys(seen)))];
  const ended = p => Number.isFinite(seen[p]?.goneAt);
  const holds = ({at, processes: row = {}}) => ['renderer', 'sidecar', 'main', 'gpu'].every(k => processes.some(p => p.startsWith(k + '/') && Number.isFinite(row[p]))) &&
    processes.every(p => Number.isFinite(row[p]) || (p in row ? ended(p) && at === seen[p].lastAt : at < seen[p]?.firstAt || ended(p) && at > seen[p].lastAt));
  const total = ({processes: row}) => Object.values(row).filter(Number.isFinite).reduce((a, v) => a + v, 0);
  const complete = samples.length > 0 && samples.every(holds);
  // The kernel answers for no process that has ended, and a peak read before its end is no bound: with one the bound is not known, and `ended` says which.
  const peaks = processes.map(p => ended(p) ? undefined : session.highWater?.[p.split('/')[1]]?.peakBytes);
  const peakBoundMiB = complete && peaks.every(v=>Number.isFinite(v) && v>0)
    ? peaks.reduce((a,b)=>a+b,0)/2**20 : null;
  const cases = spans.map(([a, b]) => {
    const start = offset + a;
    const rows = samples.filter(s => s.at >= start && s.at <= offset + b).map(s => ({at: s.at, ...s.processes}));
    return memorySlopes(rows, start, {keys: processes, excludeMs: warm, lowPointMs: 30000});
  });
  // A process that ended within a case, or was not there in it, left nothing behind: it is judged only where it lived long enough for a fit.
  const judged = cases.map((c, i) => processes.filter(p => c[p]?.fitSpanS >= 120 || !(ended(p) && seen[p].goneAt <= offset + spans[i][1]) && !(seen[p]?.firstAt > offset + spans[i][1])));
  const ready = complete && Number.isFinite(warm) && warm >= 0 && cases.length > 0 &&
    cases.every((c, i) => c.spanS >= 120 && judged[i].every(p => c[p]?.fitSpanS >= 120 &&
      // A collection cycle longer than the fit may reverse the sign. Never
      // certify a low-point fit contradicted by the raw fit or the endpoints.
      (c[p].slopeMiBPerMin > 10 || Math.max(c[p].rawSlopeMiBPerMin, c[p].endpointMiBPerMin) <= 10)));
  // The declared warm-ups, then exactly ten counted Resets: the last resting total less the one of the last warm-up.
  const warmUps = session.resetWarmUps ?? 1, counted = resets.slice(warmUps), warmed = resets[warmUps - 1];
  const baseline = resets[0]?.afterReset?.baselineDigest;
  const rest = resets.map(r => r.restSamples?.length === 6 && complete && r.restSamples.every(holds) ? Math.min(...r.restSamples.map(total)) : null);
  const growth = counted.length === 10 && rest.every(Number.isFinite) ? rest.at(-1) - rest[warmUps - 1] : null;
  const resetReady = counted.length === 10 && baseline && resets.slice(0, warmUps).every(r => r.warmUp) && !warmed.error &&
    warmed.baselineDrawn && Number.isFinite(growth) &&
    counted.every(r => !r.warmUp && Number.isFinite(r.resetToVisibleMs) && r.resetToVisibleMs >= 0);
  return {peakMiB: peak, peakBoundMiB, complete, warmUpMs: warm, processes, cases, ready,
    ended: processes.filter(ended).map(p => ({kind: p.split('/')[0], pid: Number(p.split('/')[1]), firstAt: seen[p].firstAt, goneAt: seen[p].goneAt, lastPeakBytes: seen[p].peakBytes,
      lastPeakAgeMs: Number.isFinite(seen[p].peakAt) ? seen[p].goneAt - seen[p].peakAt : null})),
    notJudged: judged.map(list => processes.filter(p => !list.includes(p))),
    within: ready && cases.every((c, i) => judged[i].every(p => c[p].slopeMiBPerMin <= 10)),
    resets: {warmUps, growthMiB: Number.isFinite(growth) ? growth : null, visibleMs: counted.map(r => r.resetToVisibleMs),
      ready: !!resetReady, within: !!resetReady && growth <= 100 && counted.every(r => !r.error &&
        r.resetToVisibleMs <= 2000 && r.baselineDrawn && r.afterReset?.baselineDigest === baseline)}};
}

// Use verified step results and the linked physical events from this case.
// A prepared exposure exercises deep work but cannot demonstrate an opening.
function caseProgramme(session, links, start, end) {
  const inside = row => start <= row.start && row.start < row.end && row.end <= end;
  const phases = (session.phases ?? []).filter(inside);
  const steps = (session.stepRuns ?? []).filter(inside);
  const removed = step => steps.some(s => s.id === step && s.ok && s.removed > 0);
  const opened = name => phases.some(p => p.phase?.startsWith('opening-' + name) &&
    links.some(l => l.linked && l.kind === 'physical' && l.inputAt >= p.start && l.inputAt < p.end));
  return {
    opening: opened('incision') && opened('burr') && opened('dura'),
    loadedCuts: removed('d') && steps.some(s => s.id === 'c' && s.ok),
    exchanges: !!session.exchanges?.some(e => e.at >= start && e.at < end && e.instrument && !e.stopped),
    revisit: removed('g'),
  };
}

function activeWindows(session, trace, links = []) {
  const start = session.startedAt, end = session.end?.at;
  if (!trace || !Number.isFinite(start) || !Number.isFinite(end) || end <= start ||
      !Array.isArray(session.excluded) || session.excluded.some(p => !Array.isArray(p) || p.length !== 2 ||
        !p.every(Number.isFinite) || p[1] < p[0])) return null;
  // A case can consist of many active spans. Keep full running-case rates
  // beside the active rates so short bursts cannot hide late slowdowns.
  const declared = session.caseSpans?.map(p => Array.isArray(p) ? p : [p.start,p.end]);
  if (declared && !declared.every(([a,b],i) => Number.isFinite(a) && Number.isFinite(b) &&
      a >= (declared[i-1]?.[1] ?? start) && a < b && b <= end)) return null;
  const decisions = new Set((session.decision ?? []).map(pair=>pair.join()));
  const breaks = session.excluded.filter(pair=>!decisions.has(pair.join()));
  const caseSpans = declared ?? subtractRanges([[start,end]],session.excluded);
  const cases = caseSpans.map(([a,b]) => ({start:a,end:b,samples:{},
    active:subtractRanges([[a,b]],session.excluded),running:subtractRanges([[a,b]],breaks)}));
  const spans = cases.flatMap(c => c.active), running = cases.flatMap(c=>c.running);
  const casesMatch = !declared || !session.active || !subtractRanges(spans,session.active).length;
  const {clock, episodes = []} = trace.latency ?? {};
  const aligned = clock?.valid === true && Number.isFinite(clock.offset);
  const groups = new Map(), times = [], coverage = [], series = {};
  // Phases are appended when they finish. Prefer the most specific phase
  // for nested activities such as an exchange in a loaded hold.
  const phases = (session.phases ?? []).slice().sort((a,b) => a.end - a.start - (b.end - b.start));
  const collect = (at, key, ms) => {
    const response = key === 'toolMs' || key === 'physicalMs';
    if (!inRanges(at, response ? running : spans) || !Number.isFinite(ms)) return;
    if (key !== 'gpuGapMs') (series[key] ??= []).push([at,ms]);
    const region = cases.find(c => c.start <= at && at < c.end);
    if (cases.length > 1) (region.samples[key] ??= []).push(ms);
    const phase = phases.find(p => p.start <= at && p.end > at)?.phase ?? 'other';
    for (const name of new Set(['all', phase])) {
      if (!groups.has(name)) groups.set(name, {});
      (groups.get(name)[key] ??= []).push(ms);
    }
  };
  let staleFrames = 0, unknownFieldAge = 0, activeFrames = 0, fallbacks = 0, staleWall = 0, wallsCompared = 0;
  let deliveredCompared = 0, olderDeliveredWall = 0;
  const lostCommandRows = [];
  let unexplainedCommands = 0, commands = 0;
  const eventKey = (id,row)=>id + '/' + row.slot + '/' + row.inputAt;
  const sent = new Set(), untimed = new Set(), ready = new Map();
  for (const s of trace.latency?.stages ?? []) if (s.stage === 'native-content-ready') {
    if (!ready.has(s.episodeId)) ready.set(s.episodeId, []);
    ready.get(s.episodeId).push(s);
  }
  for (const e of episodes) {
    const batches = [...(e.native ?? []), e.tail];
    const nativeClock = tickClock(e, clock, batches), ticks = new Map();
    let invalid = 0;
    for (const batch of batches) for (const t of batch?.ticks ?? []) {
      const at = batch.epochMs - nativeClock.offset + 1000 * t.endWall, old = ticks.get(t.revision);
      if (!(Number.isInteger(t.revision) && t.revision > 0 && Number.isFinite(at) && Number.isFinite(t.tickMs) &&
          t.tickMs >= 0 && t.endWall >= 0) || old && (old.at !== at || old.ms !== t.tickMs)) invalid++;
      ticks.set(t.revision, {at, ms: t.tickMs});
    }
    const summary = session.ends?.find(row => row.episodeId === e.episodeId)?.summary;
    const expected = summary?.ticks;
    let previous = -Infinity;
    for (let i = 1; i <= ticks.size; i++) {
      const t = ticks.get(i);
      if (!t || !(t.at > previous)) { invalid++; continue; }
      previous = t.at;
      if (!aligned || !inRanges(t.at, running)) continue;
      times.push(t.at);
      collect(t.at, 'tickMs', t.ms);
    }
    const complete = nativeClock.valid && !invalid && expected > 0 && ticks.size === expected && summary?.engine === 'native' && summary.rateHz === 40;
    coverage.push({episodeId: e.episodeId, clock: nativeClock, ticks: ticks.size, expected: expected ?? null, invalid, complete});
    const walls = new Map();
    for (const batch of batches) for (const f of batch?.frames ?? [])
      if (!f.control && Number.isInteger(f.wallRevision)) walls.set(f.revision, f.wallRevision);
    const admissions = (ready.get(e.episodeId) ?? []).sort((a,b) => a.at-b.at);
    const receipts = (e.receipts ?? []).filter(([,r]) => Number.isFinite(r.rendererAt)).sort((a,b) => a[1].rendererAt-b[1].rendererAt);
    let next = 0, admitted = -1, seen = 0, delivered = -1;
    for (const [i, cmd] of (e.commands ?? []).entries()) {
      commands++;
      if (inRanges(cmd.inputAt,running)) {
        sent.add(eventKey(e.episodeId, cmd));
        if (!cmd.eventTimed) untimed.add(eventKey(e.episodeId, cmd));
      }
      // Use the send outcome even for a failed sibling of a delivered
      // command. Older traces have only a sequence and a disposition.
      const evidence = cmd.classificationEvidence ?? cmd.responseEvidence;
      const local = evidence?.reason === 'RENDERER_SAFETY_QUEUE' && ['cancelled','superseded'].includes(evidence.classification);
      const refused = [cmd.responseEvidence, cmd.classificationEvidence].some(
        c => c?.classification === 'refused' && /MAILBOX_REFUSED|no mailbox sequence/.test(c.reason));
      const lost = cmd.transport ? ['mailbox-refused','send-failed','unacknowledged'].includes(cmd.transport)
        : refused || (cmd.seq === null && !local);
      if (lost) lostCommandRows.push({
        episodeId:e.episodeId, ordinal:i+1, seq:cmd.seq, slot:cmd.slot, kind:cmd.kind, inputAt:cmd.inputAt,
        transport:cmd.transport, reason:evidence?.reason ?? 'no mailbox sequence',
      });
      if (cmd.transport === 'queued' || cmd.responseEvidence?.classification === 'unexplained') unexplainedCommands++;
    }
    for (const f of e.completed ?? []) {
      if (!inRanges(f.fenceAt ?? f.frameStartedAt, spans)) continue;
      while (next < admissions.length && admissions[next].at < f.frameStartedAt)
        admitted = Math.max(admitted, admissions[next++].revision);
      while (seen < receipts.length && receipts[seen][1].rendererAt < f.frameStartedAt)
        delivered = Math.max(delivered, receipts[seen++][0]);
      const requested = walls.get(delivered);
      if (Number.isInteger(requested) && Number.isInteger(f.wallRevision)) {
        deliveredCompared++;
        if (f.wallRevision < requested) olderDeliveredWall++;
      }
      const needed = Math.max(walls.get(admitted) ?? -1, walls.get(f.poseRevision) ?? -1);
      if (needed >= 0 && Number.isInteger(f.wallRevision)) {
        wallsCompared++;
        if (f.wallRevision < needed) staleWall++;
      }
      activeFrames++;
      if (f.geometryStale) staleFrames++;
      const age = f.fenceAt - ticks.get(f.contentRevision ?? f.fieldRevision)?.at;
      if (aligned && age >= 0) collect(f.fenceAt, 'fieldAgeMs', age);
      else unknownFieldAge++;
    }
    for (const link of responseLinks(e, nativeClock, ticks)) {
      if (!inRanges(link.inputAt, running)) continue;
      links.push(link);
      if (link.linked) collect(link.inputAt, link.kind + 'Ms', link.ms);
    }
  }
  const wallBuilds = Object.create(null);
  const engineIds = new Set(session.ends?.filter(row => row.summary?.engineWall).map(row => row.episodeId));
  let localWalls = 0;
  for (const band of trace.latency?.bands ?? []) {
    if (!inRanges(band.doneAt, running)) continue;
    if (band.outcome === 'engine-refused') fallbacks++;
    if (band.kind !== 'band' || band.outcome !== 'applied' || !band.stateId?.startsWith('episode:')) continue;
    const path = band.build?.split(':')[0] ?? 'unknown';
    wallBuilds[path] = (wallBuilds[path] ?? 0) + 1;
    if (path !== 'engine' && engineIds.has(band.stateId.split(':')[1])) localWalls++;
  }
  const validFences = Array.isArray(trace.fences) && trace.fences.every(t => Number.isFinite(t) && t >= 0);
  const fences = validFences ? trace.fences.slice().sort((a,b) => a-b) : [];
  let frame=0;
  for (const [a, b] of spans) {
    let previous = a;
    while (fences[frame]<a) frame++;
    while (fences[frame]<b) {
      const t=fences[frame++];
      collect(t, 'gpuGapMs', t - previous);
      previous = t;
    }
    // The right-censored gap also exposes a hang at the very end.
    if (validFences) collect(previous, 'gpuGapMs', b - previous);
  }
  const ticks = aligned && coverage.length ? slidingRates(times, spans) : null;
  const gpu = validFences ? slidingRates(fences, spans) : null;
  const range = r => r && ({min: r.min, max: r.max});
  const worst = Object.fromEntries(Object.entries(series).map(([key,samples])=>[key,worstP95(samples,spans)]));
  const byActivity = Object.fromEntries([...groups].map(([name, data]) => [name, Object.fromEntries(
    Object.entries(data).map(([key, values]) => [key, distribution(values)]))]));
  const all = groups.get('all') ?? {}, tick = byActivity.all?.tickMs;
  const perCase = cases.map(({start, end, samples, active, running}) => ({
    start, end, activeS:rangesLength(active)/1000, programme: caseProgramme(session,links,start,end),
    // Keep comparable early, middle and late diagnostics without replacing
    // full-case windows that straddle those boundaries.
    thirds: end-start < 30000 ? [] : [0,1,2].map(i => {
      const a = start+(end-start)*i/3, b = start+(end-start)*(i+1)/3;
      const part = active.map(([x,y])=>[Math.max(x,a),Math.min(y,b)]).filter(([x,y])=>x<y);
      return {start:a, end:b, ticksPerSecond:slidingRates(times,part), completedFps:validFences ? slidingRates(fences,part) : null,
        ...Object.fromEntries(Object.entries(series).map(([name,rows])=>[name,
          distribution(rows.filter(([at])=>a<=at && at<b).map(([,ms])=>ms))]))};
    }),
    ticksPerSecond: slidingRates(times,active), completedFps: validFences ? slidingRates(fences,active) : null,
    ...(declared ? {runningHz:slidingRates(times,running),runningFps:validFences ? slidingRates(fences,running) : null} : {}),
    ...(cases.length === 1 ? byActivity.all : Object.fromEntries(Object.entries(samples).map(([k,v]) => [k,distribution(v)]))),
  }));
  const complete = aligned && clock.maxErrorMs >= 0 && Number.isFinite(clock.maxErrorMs) && coverage.length > 0 &&
    coverage.length === session.ends?.length && new Set(coverage.map(e => e.episodeId)).size === coverage.length &&
    coverage.every(e => e.complete);
  const fencesComplete = validFences && session.trace?.fences === fences.length;
  const events = (trace.inputs ?? []).filter(e=>inRanges(e.inputAt,running));
  const observed = new Set(events.map(e=>eventKey(e.episode ?? episodes[0]?.episodeId,e)));
  const accounted = events.length === observed.size && observed.size === sent.size &&
    [...observed].every(key=>sent.has(key));
  const inputComplete = complete && accounted && !untimed.size && session.trace?.inputs > 0 && trace.inputs?.length === session.trace.inputs &&
    episodes.every(e => Array.isArray(e.drawnTool) && Array.isArray(e.firstVisible) && Array.isArray(e.commands)) &&
    links.every(l => l.linked);
  const gates = {}, breaches = [];
  const environment = [session.environmentStart, session.environmentEnd];
  const machine = environment.every(env =>
    Number.isFinite(env?.loadAverage?.[0]) && Number.isFinite(env?.swap?.usedMiB));
  const loaded = environment.some(env => env?.loadAverage?.[0] > 4 || env?.swap?.usedMiB > 2048);
  const timing = !loaded && !session.windowShown && !session.record && !session.recording && !session.nativeRecording && !session.heapDiagnostics &&
    !session.referencePaths && !session.indicative && (!session.runKind || session.runKind === 'timed');
  const gate = (name, ready, within) => {
    if (ready && !within) breaches.push(name);
    gates[name] = !ready || !timing ? 'NOT MEASURED' : !within ? 'FAIL' :
      session.completed && session.gates?.some(g => g.id === 'programme' && g.status === 'PASS') ? 'PASS' : 'NOT MEASURED';
  };
  gate('tickRate', complete && ticks, ticks?.min >= 39.6 && ticks?.max <= 40.4);
  gate('tickP95', complete && tick && worst.tickMs,
    worst.tickMs?.p95 <= 25 && tick?.p95 <= 25 && perCase.every(c => !c.tickMs || c.tickMs.p95 <= 25));
  gate('completedFps', fencesComplete && gpu, gpu?.min >= 30);
  const inputAdmission = measureInputAdmission(session) ?? null;
  const overload = inputAdmission && (inputAdmission.acceptedBehind || inputAdmission.refusedBehind);
  gate('inputAdmission', overload || inputAdmission?.complete, !overload);
  const inputWindows = {};
  for (const key of ['toolMs', 'physicalMs']) {
    const stat = byActivity.all?.[key];
    const count = slidingRates((series[key] ?? []).map(([at]) => at), spans);
    inputWindows[key] = count ? {minSamples: Math.round(count.min * 10), at: count.minAt} : null;
    gate(key, inputComplete && stat?.n && worst[key],
      worst[key]?.p95 < 100 && stat?.p95 < 100 && perCase.every(c => !c[key] || c[key].p95 < 100));
  }
  // An interval without any linked response has no p95. Preserve every
  // witnessed violation, and make missing coverage visible independently.
  gate('inputWindowCoverage', inputComplete && inputWindows.toolMs?.minSamples &&
    inputWindows.physicalMs?.minSamples, true);
  const accounts = [session.responseAccounting, session.firstVisibleAccounting];
  const lostCommands = lostCommandRows.length;
  const inputLoss = accounts.some(a => a?.lost || a?.unexplained || a?.lostCommands || a?.unexplainedCommands);
  gate('wallRevision', staleWall || wallsCompared && wallsCompared === activeFrames, staleWall === 0);
  gate('inputs', inputLoss || lostCommands || unexplainedCommands || accounts.every(a => a?.n > 0 && a.n === trace.inputs?.length && Number.isInteger(a.unexplainedCommands)),
    accounted && !lostCommands && !unexplainedCommands && accounts.every(a => a?.lost === 0 && !a.lostCommands && a.unexplained === 0 && a.unexplainedCommands === 0));
  gate('backlog', typeof session.backlog?.growing === 'boolean', !session.backlog?.growing);
  gate('resolution', Array.isArray(trace.reduced), !trace.reduced?.some(t => inRanges(t, spans)));
  const footprint = sessionFootprint(session, caseSpans);
  const peakKnown = footprint.peakBoundMiB !== null && footprint.peakBoundMiB <= 8192;
  gate('peakFootprint', peakKnown || footprint.peakMiB > 8192, footprint.peakMiB <= 8192);
  gate('retainedGrowth', footprint.ready, footprint.within);
  const softFallbacks = session.ends?.map(e => e.summary?.softFallbackTicks ?? e.summary?.softFallbacks) ?? [];
  const engineWalls = session.ends?.map(e => e.summary?.engineWall) ?? [];
  const refused = session.ends?.reduce((n,e) => n + (e.summary?.wallRefusals ?? 0), 0);
  gate('fallback', fallbacks || localWalls || refused || softFallbacks.some(n => n>0) || engineWalls.includes(false) ||
    complete && softFallbacks.every(Number.isInteger) && engineWalls.every(v => v === true) && typeof trace.latency?.bands?.[Symbol.iterator] === 'function' && session.ends.every(e => Number.isInteger(e.summary?.wallRefusals)),
    !fallbacks && !localWalls && !refused && !engineWalls.includes(false) && softFallbacks.every(n => !n));
  // The programme may be a short diagnostic. Never infer an endurance pass
  // from average duration across resets or from four different processes.
  const durationS = perCase.map(c => c.activeS);
  const resets = session.resets ?? [];
  const warmUps = session.resetCycles?.length ? footprint.resets.warmUps : 0, timedResets = resets.slice(warmUps);
  const restored = r => r.visible?.baseline && r.replyStateId && r.replyStateId === r.baselineStateId;
  const goodResets = resets.every(restored) && timedResets.every(r =>
    Number.isFinite(r.visibleMs) && r.visibleMs >= 0 && r.visibleMs <= 2000);
  if (timedResets.length) gate('resetVisible', timedResets.every(r => Number.isFinite(r.visibleMs)), goodResets);
  if (session.resetCycles?.length) gate('resetGrowth', footprint.resets.ready, footprint.resets.within);
  const status = (cases, n) => {
    if (durationS.length !== n || episodes.length !== n || resets.length !== n-1 || !casesMatch || !cases) return 'NOT MEASURED';
    if (!timing) return 'NOT MEASURED';
    if (!goodResets || Object.values(gates).includes('FAIL')) return 'FAIL';
    const origins = episodes.every((e,i) => perCase[i].toolMs?.n && perCase[i].physicalMs?.n && perCase[i].ticksPerSecond && perCase[i].completedFps &&
      coverage[i].clock.source === 'native bracket' && (e.commands ?? []).every(c => c.eventTimed));
    const covered = perCase.every(c => Object.values(c.programme).every(Boolean));
    return session.size?.[0] === 1050 && session.size?.[1] === 720 && machine && origins && covered &&
      session.windowShown === false && session.record === false && session.indicative === false &&
      Object.values(gates).every(v => v === 'PASS') ? 'PASS' : 'NOT MEASURED';
  };
  const fourCases = status(durationS.every(t => t >= 1800), 4);
  const endurance = {durationS, single: fourCases === 'PASS' ? 'PASS' : status(durationS[0] >= 1800, 1),
    fourCases,
    tenResets: !footprint.resets.ready || !machine || !timing || !session.completed || session.record !== false ||
      session.indicative !== false || session.windowShown !== false || session.size?.join('x') !== '1050x720'
      ? 'NOT MEASURED' : resets.length === warmUps + 10 && goodResets && footprint.resets.within ? 'PASS' : 'FAIL'};
  return {gates, breaches, endurance, machineMeasured:machine, indicative:!!session.indicative || loaded, footprint, softFallbacks, engineWalls, wallBuilds, localWalls, spans, activeSeconds: rangesLength(spans) / 1000, ticksPerSecond: range(ticks), completedFps: range(gpu),
    worstP95: worst, inputWindows, inputAdmission,
    worst: {minTickAt: ticks?.minAt, maxTickAt: ticks?.maxAt, minFpsAt: gpu?.minAt},
    tickMs: tick ? {n: tick.n, median: tick.p50, p95: tick.p95, max: tick.max} : null,
    coverage, complete, fencesComplete, inputComplete, activeInputs:events.length, groupedCommands:sent.size, untimedInputs:untimed.size,
    byActivity, perCase, casesMatch, staleFrames, activeFrames, staleWall, wallsCompared, olderDeliveredWall, deliveredCompared, commands, lostCommands, lostCommandRows, unexplainedCommands, unknownFieldAge, fallbacks, unlinkedResponses: links.filter(l => !l.linked).length,
    tickOver25Ms: all.tickMs?.filter(v => v > 25).length ?? null,
    gpuGapsOverOneFrame: all.gpuGapMs?.filter(v => v > 1000 / 30).length ?? null,
    toolAtLeast100Ms: all.toolMs?.filter(v => v >= 100).length ?? null,
    physicalAtLeast100Ms: all.physicalMs?.filter(v => v >= 100).length ?? null,
    reducedFrames: trace.reduced?.filter(t => inRanges(t, spans)).length ?? null,
    presentation: 'NOT MEASURED', worstDisplayGapMs: 'NOT MEASURED'};
}

/** Diagnostic buckets for backlog trends. Ten-second windows from `start` to `end`; `labelOf(range)` names the phase that covers most of a window. */
function sessionWindows(data, start, end, excluded = [], labelOf = () => null, windowMs = SESSION_WINDOW_MS) {
  const out = [];
  for (let a = start, index = 0; a < end; a += windowMs, index++) {
    const b = Math.min(end, a + windowMs);
    out.push({index, start: round(a - start), end: round(b - start), partial: b - a < windowMs * .8, phase: labelOf([a, b]),
      ...sessionRangeMetrics(data, [[a, b]], excluded)});
  }
  return out;
}

/** The same metrics over every interval of each named phase. `phases`: [{phase, start, end}]. */
function sessionPhaseMetrics(data, phases, excluded = []) {
  const names = [...new Set(phases.map(p => p.phase))];
  return Object.fromEntries(names.map(name => {
    const mine = phases.filter(p => p.phase === name);
    return [name, {intervals: mine.length, ...sessionRangeMetrics(data, mine.map(p => [p.start, p.end]), excluded)}];
  }));
}

/** Early, middle and late thirds of the session. */
function sessionThirds(data, start, end, excluded = []) {
  const third = (end - start) / 3;
  return ['early', 'middle', 'late'].map((name, i) => ({name, ...sessionRangeMetrics(data, [[start + i * third, start + (i + 1) * third]], excluded)}));
}

/** Whether the simulation's owed ticks grow: the least-squares slope over the running windows and the late-third against the early-third mean. */
function backlogTrend(windows, {slopeLimitTicksPerMin = 1, riseLimitTicks = 2} = {}) {
  const rows = windows.filter(w => !w.partial && w.owedTicks?.n > 0 && Number.isFinite(w.owedTicks.mean));
  if (rows.length < 3) return {windows: rows.length, slopeTicksPerMin: null, growing: null};
  const fit = leastSquares(rows.map(w => [(w.start + w.end) / 2 / 60000, w.owedTicks.mean]));
  const third = Math.max(1, Math.floor(rows.length / 3));
  const mean = list => list.reduce((a, w) => a + w.owedTicks.mean, 0) / list.length;
  const rise = mean(rows.slice(-third)) - mean(rows.slice(0, third));
  return {windows: rows.length, slopeTicksPerMin: round(fit?.slope ?? null), riseTicks: round(rise),
    // An abrupt, bounded step alone is not a sustained trend. Also check
    // the two halves so a steady short climb cannot hide behind a small rise.
    growing: !fit ? null : rise > riseLimitTicks || fit.slope > slopeLimitTicksPerMin &&
      [rows.slice(0, Math.ceil(rows.length / 2)), rows.slice(Math.floor(rows.length / 2))].every(part =>
        part.at(-1).owedTicks.mean > part[0].owedTicks.mean)};
}

/** Least-squares slope and Pearson r of y on x. */
function leastSquares(rows) {
  const v = rows.filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  if (v.length < 3) return null;
  const mx = v.reduce((a, [x]) => a + x, 0) / v.length, my = v.reduce((a, [, y]) => a + y, 0) / v.length;
  const sxx = v.reduce((a, [x]) => a + (x - mx) ** 2, 0), syy = v.reduce((a, [, y]) => a + (y - my) ** 2, 0);
  const sxy = v.reduce((a, [x, y]) => a + (x - mx) * (y - my), 0);
  return sxx > 0 ? {slope: sxy / sxx, r: syy > 0 ? sxy / Math.sqrt(sxx * syy) : null, n: v.length} : null;
}

/** MiB per minute of each process kind over the session, leaving out the first `excludeMs` after `start`. `samples`: {at, renderer, gpu, main, sidecar}.
 * `lowPointMs` fits only the lowest sample of each such window: a process with a garbage collector climbs until it collects, so what it
 * retains is the trend of the low points between collections, not of the climb a sample happens to fall on. */
function memorySlopes(samples, start, {excludeMs = 30000, lowPointMs = 0, keys = ['renderer', 'gpu', 'main', 'sidecar', 'utility']} = {}) {
  const rows = samples.filter(s => s.at >= start + excludeMs).sort((a,b) => a.at-b.at);
  const spanS = rows.length > 1 ? (rows.at(-1).at - rows[0].at) / 1000 : 0;
  return {spanS, samples: rows.length, ...Object.fromEntries(keys.map(key => {
    let points = rows.filter(s => Number.isFinite(s[key]));
    const peakMiB = points.reduce((peak, s) => Math.max(peak, s[key]), -Infinity);
    const raw = leastSquares(points.map(s => [(s.at - start) / 60000, s[key]]));
    const endpoint = points.length < 2 ? null : 60000 * (points.at(-1)[key] - points[0][key]) / (points.at(-1).at - points[0].at);
    if (lowPointMs && rows.length) {
      const lowest = new Map(), window = s => Math.floor((s.at - rows[0].at) / lowPointMs);
      for (const s of points) if (!(lowest.get(window(s))?.[key] <= s[key])) lowest.set(window(s), s);
      // A last window the run cut short can hold a single sample at the top of a climb: only complete windows count.
      const complete = Math.max(1, window(rows.at(-1)));
      points = [...lowest].filter(([i]) => i < complete).map(([, s]) => s);
    }
    const fit = leastSquares(points.map(s => [(s.at - start) / 60000, s[key]]));
    return [key, fit ? {slopeMiBPerMin: fit.slope, r: round(fit.r), startMiB: round(points[0][key]), endMiB: round(points.at(-1)[key]),
      peakMiB, rawSlopeMiBPerMin: raw.slope, endpointMiBPerMin: endpoint, oppositeSigns: fit.slope * raw.slope < 0,
      fitSpanS: (points.at(-1).at - points[0].at) / 1000} : null];
  }))};
}

// Session-wide because an admission can precede both the pose and the first
// visible response. Do not turn a missing episode counter into zero.
function measureInputAdmission(session) {
  const episodes = (session.ends ?? []).map(({episodeId,summary}) => ({episodeId,
    revision: summary?.inputAdmissionRevision, ...summary?.inputAdmission}));
  const measured = episodes.filter(e => (e.revision === 2 || e.revision === 3) && Number.isSafeInteger(e.acceptedBehind) && e.acceptedBehind >= 0 &&
    Number.isSafeInteger(e.refusedBehind) && e.refusedBehind >= 0);
  if (!measured.length) return;
  const total = key => measured.reduce((sum,e) => sum + e[key], 0);
  const acceptedBehind = total('acceptedBehind'), refusedBehind = total('refusedBehind');
  const admission = session.inputAdmission = {episodes, acceptedBehind, refusedBehind, complete: measured.length === episodes.length};
  for (const rows of [session.gates, session.gatesWithoutProbe]) {
    for (const gate of rows ?? []) {
      if (gate.id !== 'input-latency') continue;
      if ((acceptedBehind || refusedBehind) && (!session.runKind || session.runKind === 'timed')) gate.status = 'FAIL';
      else if (!admission.complete && gate.status === 'PASS') gate.status = 'NOT MEASURED';
    }
  }
  return admission;
}

module.exports = {measureInputAdmission, installLiveRenderTrace, resetLiveRenderTrace, takeLiveRenderTrace, summarizeLiveRender, classifyInputs,
  inputLatency, sampleMemory, summarizeMemory, trialSchedule, quantile, stats, shaft,
  SESSION_RATE_HZ, SESSION_WINDOW_MS, INPUT_CLASSES, mergeRanges, subtractRanges, rangesLength, sessionRangeMetrics, sessionWindows,
  sessionPhaseMetrics, sessionThirds, backlogTrend, leastSquares, memorySlopes, activeWindows, slidingRates, worstP95, sessionFootprint};
