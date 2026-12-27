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
const perSecond = (count, seconds) => seconds > 0 ? round(count / seconds) : null;

/** Shaft direction (tool +Z) of a quaternion [x, y, z, w]. */
function shaft([x, y, z, w]) { return [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]; }
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Classify trusted input CHANGES from the raw trusted events: Space/G down = activation, Space/G up = release,
 * W/S down or a wheel notch from rest = press (+1 advance, -1 withdraw), the same in the opposite direction while
 * moving = reversal, W/S up = stop. Wheel notches within 600 ms in one direction form one press. */
function classifyInputs(inputs) {
  const out = [];
  let moving = 0, lastWheel = null;
  const keys = new Set();
  for (const input of inputs) {
    const code = input.code;
    if (input.type === 'keydown' && (code === 'Space' || code === 'KeyG')) out.push({...input, kind: 'activation'});
    else if (input.type === 'keyup' && (code === 'Space' || code === 'KeyG')) out.push({...input, kind: 'release'});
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
    try { sidecar += Number(execFileSync('ps', ['-o', 'rss=', '-p', String(pid)], {encoding: 'utf8'}).trim()) / 1024; } catch { /* exited */ }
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
  const out = [];
  for (const [a, b] of mergeRanges(ranges)) {
    let from = a;
    for (const [x, y] of mergeRanges(excluded)) {
      if (y <= from || x >= b) continue;
      if (x > from) out.push([from, x]);
      from = Math.max(from, y);
    }
    if (from < b) out.push([from, b]);
  }
  return out;
}
const rangesLength = ranges => ranges.reduce((total, [a, b]) => total + Math.max(0, b - a), 0);
const inRanges = (t, ranges) => ranges.some(([a, b]) => t >= a && t < b);

/**
 * Metrics of one set of ranges. `poses`: {at, episode, quantum, simulatedS, lagS}, `fences`: completion times of GPU-fenced frames,
 * `longTasks`: {at, ms}, `stale`: frame times drawing older geometry, `reduced`: frame times at a moving view's reduced resolution, `rates`: the engine's one-second rate rows {at, tickMs, behindTicks},
 * `inputs`: {inputAt, classification, ms}. Ticks and simulated seconds are counted between the first and last pose received in a range
 * (inside one episode), so a window's edge never costs a tick.
 */
function sessionRangeMetrics({poses = [], fences = [], longTasks = [], stale = [], reduced = null, rates = [], inputs = []}, ranges, excluded = []) {
  const active = subtractRanges(ranges, excluded), seconds = rangesLength(active) / 1000;
  let ticks = 0, wallMs = 0, simulatedS = 0, received = 0;
  const owed = [];
  for (const [a, b] of active) {
    const rows = poses.filter(p => p.at >= a && p.at < b);
    received += rows.length;
    let first = 0;
    for (let i = 1; i <= rows.length; i++) {
      if (i < rows.length && rows[i].episode === rows[first].episode) continue;
      if (i - first >= 2) {
        ticks += rows[i - 1].quantum - rows[first].quantum;
        wallMs += rows[i - 1].at - rows[first].at;
        simulatedS += rows[i - 1].simulatedS - rows[first].simulatedS;
      }
      first = i;
    }
    for (const p of rows) if (Number.isFinite(p.lagS)) owed.push(p.lagS * SESSION_RATE_HZ);
  }
  const fenced = fences.filter(t => inRanges(t, active)).length;
  const reducedFrames = reduced ? reduced.filter(t => inRanges(t, active)).length : null;   // null: the driver did not record it
  const rows = rates.filter(r => inRanges(r.at, active));
  const tasks = longTasks.filter(t => inRanges(t.at, active));
  const own = inputs.filter(row => inRanges(row.inputAt, ranges));
  const matched = own.filter(row => row.classification === 'applied' && Number.isFinite(row.ms)).map(row => row.ms);
  // A4: the first visible response (rows carry it beside A3's tip-in-view quantity; older rows have only the latter).
  const firstClass = row => row.firstVisibleClassification ?? row.classification;
  const firstMs = row => row.firstVisibleClassification === undefined ? row.ms : row.firstVisibleMs;
  const response = own.filter(row => row.responseClassification === 'applied' && Number.isFinite(row.responseMs)).map(row => row.responseMs);
  const card = own.filter(row => row.fieldOrCardClassification === 'applied' && Number.isFinite(row.fieldOrCardMs)).map(row => row.fieldOrCardMs);
  const first = own.filter(row => firstClass(row) === 'applied' && Number.isFinite(firstMs(row))).map(firstMs);
  return {seconds: round(seconds), fenced, fps: perSecond(fenced, seconds), reducedFrames, fullResolutionFps: reduced ? perSecond(fenced - reducedFrames, seconds) : null,
    posesReceived: received, ticks, ticksPerSecond: wallMs > 0 ? round(ticks / (wallMs / 1000)) : null,
    simulatedS: round(simulatedS), simulatedOverWall: wallMs > 0 ? round(simulatedS / (wallMs / 1000)) : null,
    owedTicks: {n: owed.length, mean: owed.length ? round(owed.reduce((a, v) => a + v, 0) / owed.length) : null,
      p95: round(quantile(owed, .95)), max: owed.length ? round(owed.reduce((m, v) => Math.max(m, v), -Infinity)) : null},
    behindTicksMax: rows.length ? Math.max(...rows.map(r => r.behindTicks ?? 0)) : null,
    tickMs: rows.length ? {rows: rows.length, p50: round(quantile(rows.map(r => r.tickMs?.p50), .5)),
      p95: round(quantile(rows.map(r => r.tickMs?.p95), .95)), max: round(Math.max(...rows.map(r => r.tickMs?.max ?? 0)))} : null,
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

/** Ten-second windows from `start` to `end`; `labelOf(range)` names the phase that covers most of a window. */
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
    growing: !!fit && fit.slope > slopeLimitTicksPerMin && rise > riseLimitTicks};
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
function memorySlopes(samples, start, {excludeMs = 30000, lowPointMs = 0, keys = ['renderer', 'gpu', 'main', 'sidecar']} = {}) {
  const rows = samples.filter(s => s.at >= start + excludeMs);
  const spanS = rows.length > 1 ? (rows.at(-1).at - rows[0].at) / 1000 : 0;
  return {spanS: round(spanS), samples: rows.length, ...Object.fromEntries(keys.map(key => {
    let points = rows.filter(s => Number.isFinite(s[key]));
    if (lowPointMs) {
      const lowest = new Map(), window = s => Math.floor((s.at - rows[0].at) / lowPointMs);
      for (const s of points) if (!(lowest.get(window(s))?.[key] <= s[key])) lowest.set(window(s), s);
      // A last window the run cut short can hold a single sample at the top of a climb: only complete windows count.
      const complete = Math.max(1, window(rows.at(-1)));
      points = [...lowest].filter(([i]) => i < complete).map(([, s]) => s);
    }
    const fit = leastSquares(points.map(s => [(s.at - start) / 60000, s[key]]));
    return [key, fit ? {slopeMiBPerMin: round(fit.slope), r: round(fit.r), startMiB: round(points[0][key]), endMiB: round(points.at(-1)[key]),
      peakMiB: round(Math.max(...points.map(s => s[key])))} : null];
  }))};
}

// Session-wide because an admission can precede both the pose and the first
// visible response. Do not turn a missing episode counter into zero.
function measureInputAdmission(session) {
  const episodes = (session.ends ?? []).map(({episodeId,summary}) => ({episodeId,
    revision: summary?.inputAdmissionRevision, ...summary?.inputAdmission}));
  const measured = episodes.filter(e => e.revision === 2 && Number.isSafeInteger(e.acceptedBehind) &&
    Number.isSafeInteger(e.refusedBehind));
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
}

module.exports = {measureInputAdmission, installLiveRenderTrace, resetLiveRenderTrace, takeLiveRenderTrace, summarizeLiveRender, classifyInputs,
  inputLatency, sampleMemory, summarizeMemory, trialSchedule, quantile, stats, shaft,
  SESSION_RATE_HZ, SESSION_WINDOW_MS, INPUT_CLASSES, mergeRanges, subtractRanges, rangesLength, sessionRangeMetrics, sessionWindows,
  sessionPhaseMetrics, sessionThirds, backlogTrend, leastSquares, memorySlopes};
