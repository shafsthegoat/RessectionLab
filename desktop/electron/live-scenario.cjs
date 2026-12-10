'use strict';
// Scripted free-manipulation session of the hidden harness (verify-live-practice.cjs --scenario): the plan, the
// targets derived at run time from the case's own state, and the session metrics with their gates.
//
// Nothing here names a patient, a checkpoint or a coordinate. Targets come from the state shown when the session
// starts: the working instrument's accepted tip and shaft (site A), a second site offset across the shaft (site B),
// the largest pooled liquid surface, open bleeding wounds and the instrument catalogue, with a seeded choice of
// direction. Every input goes through the production controls; the engine decides every consequence.
//
// Bounds of an unattended session (unchanged by this mode): each live gesture is at most MAX_GESTURE_S of wall time
// here, and the sidecar ends any loop at 60 simulated seconds (surgical_live_loop.MAX_SECONDS, desktop
// liveManipulationMaxSeconds), after 5 s without input (STEER_IDLE_LIMIT_S), on a refusal, an engine stop or a
// display acknowledgement timeout; the engine refuses past MAX_STEPS actions; the harness has a wall deadline.
const {stats, inputLatency} = require('./live-render-metrics.cjs');

const GATES = {worldTicksPerWallSecond: 40, simulatedPerWall: 1, fps: 30, fpsAim: 60, inputToVisibleP95Ms: 100};
const MAX_GESTURE_S = 15;
const WINDOW_MS = 10000;
const GEOMETRY_FIELDS = new Set(['removed', 'cusaV4', 'operativeExposureV1', 'cuts', 'materialBoundaryV1']);

function random(seed) {
  let x = seed >>> 0 || 1;
  return () => { x ^= x << 13; x >>>= 0; x ^= x >>> 17; x ^= x << 5; x >>>= 0; return x / 2 ** 32; };
}
const sub = (a, b) => a.map((v, i) => v - b[i]);
const add = (a, b, s = 1) => a.map((v, i) => v + s * b[i]);
const norm = a => Math.hypot(...a);
const unit = a => { const n = norm(a); return n > 0 ? a.map(v => v / n) : a; };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
/** Instrument +Z (the advancing shaft direction) of a quaternion [x, y, z, w]. */
const shaft = ([x, y, z, w]) => [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)];
/** three.js Euler 'XYZ' (radians) of a unit quaternion, as the production pitch/yaw/roll fields expect (degrees). */
function eulerXYZDegrees([x, y, z, w]) {
  const m11 = 1 - 2 * (y * y + z * z), m12 = 2 * (x * y - w * z), m13 = 2 * (x * z + w * y);
  const m22 = 1 - 2 * (x * x + z * z), m23 = 2 * (y * z - w * x), m32 = 2 * (y * z + w * x), m33 = 1 - 2 * (x * x + y * y);
  const ey = Math.asin(Math.max(-1, Math.min(1, m13)));
  const [ex, ez] = Math.abs(m13) < .9999999 ? [Math.atan2(-m23, m33), Math.atan2(-m12, m11)] : [Math.atan2(m32, m22), 0];
  return [ex, ey, ez].map(v => v * 180 / Math.PI);
}

/** Session targets from the shown state. `start` is the field-target record (practice-input.ts practiceFieldTargets)
 * and the accepted tools at session start, before any setup withdrawal. */
function deriveTargets({targets, tools}, {seed = 1, siteOffsetMm = 3, holdOffsetMm = 2.5} = {}) {
  const hands = Object.keys(tools ?? targets.hands ?? {});
  const instruments = targets.instruments ?? [];
  const has = id => instruments.some(t => t.id === id);
  const byEffect = effect => instruments.find(t => t.effect === effect)?.id ?? null;
  // The working hand: the one holding the CUSA, else an inserted one, else the first hand.
  const cutter = hands.find(h => tools[h]?.instrument === 'cusa') ?? hands.find(h => tools[h]?.inserted) ?? hands[0];
  const helper = hands.find(h => h !== cutter) ?? null;
  const pose = tools[cutter];
  const axis = unit(shaft(pose.quaternion));
  // A direction across the shaft, seeded: rotate a fixed perpendicular about the shaft.
  const reference = Math.abs(axis[2]) < .9 ? [0, 0, 1] : [1, 0, 0];
  const u = unit(cross(axis, reference)), v = cross(axis, u);
  const angle = random(seed)() * 2 * Math.PI;
  const across = add(u.map(c => c * Math.cos(angle)), v, Math.sin(angle));
  const siteA = {position: [...pose.position], quaternion: [...pose.quaternion]};
  const siteB = {position: add(pose.position, across, siteOffsetMm), quaternion: [...pose.quaternion]};
  const pool = targets.pools?.[0] ?? null;
  const wound = targets.bleeding?.find(w => w.centroidRasMm) ?? null;
  return {cutter, helper, cutterInstrument: has('cusa') ? 'cusa' : pose.instrument, inserted: !!pose.inserted,
    axis, across, siteA, siteB, euler: eulerXYZDegrees(pose.quaternion),
    hold: {position: add(pose.position, across, -holdOffsetMm), instrument: byEffect('retract') ?? byEffect('grasp'),
      operation: byEffect('retract') ? 'Hold tissue' : byEffect('grasp') ? 'Grasp tissue' : null},
    suction: {position: pool ? [...pool.topRasMm] : [...pose.position], source: pool ? 'largest pool free surface' : 'site A (no pool shown)',
      instrument: has('frazier_suction') ? 'frazier_suction' : byEffect('suction')},
    haemostasis: {instrument: byEffect('coagulate'), wound: wound ? {id: wound.id, position: wound.centroidRasMm} : null},
    seed, siteOffsetMm, holdOffsetMm};
}

/** The segments of a session of `seconds` seconds of live manipulation (committed approach and withdrawal actions
 * come on top). The same order at every length; durations scale. */
function scenarioPlan(seconds) {
  const share = [['cut-a', .22], ['cut-b', .18], ['cut-b-held', .18], ['cut-a-revisit', .17], ['suction', .15], ['sweep-a', .10]];
  const ms = Object.fromEntries(share.map(([name, f]) => [name, Math.max(3000, Math.round(seconds * 1000 * f))]));
  return [
    {name: 'approach-a', kind: 'approach', hand: 'cutter', site: 'siteA'},
    {name: 'cut-a', kind: 'cut', hand: 'cutter', ms: ms['cut-a'], irrigate: true},
    {name: 'sweep-a', kind: 'sweep', hand: 'cutter', ms: ms['sweep-a']},
    {name: 'withdraw-a', kind: 'withdraw', hand: 'cutter'},
    {name: 'approach-b', kind: 'approach', hand: 'cutter', site: 'siteB'},
    {name: 'cut-b', kind: 'cut', hand: 'cutter', ms: ms['cut-b'], irrigate: true},
    {name: 'hold', kind: 'hold', hand: 'helper'},
    {name: 'cut-b-held', kind: 'cut', hand: 'cutter', ms: ms['cut-b-held'], irrigate: false},
    {name: 'release-hold', kind: 'release', hand: 'helper'},
    {name: 'withdraw-b', kind: 'withdraw', hand: 'cutter'},
    {name: 'approach-a-revisit', kind: 'approach', hand: 'cutter', site: 'siteA'},
    {name: 'cut-a-revisit', kind: 'cut', hand: 'cutter', ms: ms['cut-a-revisit'], irrigate: true},
    {name: 'withdraw-a-revisit', kind: 'withdraw', hand: 'cutter'},
    {name: 'suction', kind: 'suction', hand: 'helper', ms: ms.suction},
    {name: 'haemostasis', kind: 'haemostasis', hand: 'helper'},
  ];
}

/** Key schedule of one live gesture of `ms`: act held (cut) or not (sweep), advances, reversals, releases and lateral
 * sweeps; each step waits a seeded interval, never for anything the app shows. Gestures longer than MAX_GESTURE_S
 * are split, each part a separate press of the act key. */
function gestureSchedule(ms, {act = true, seed = 1, axialMmPerS = 5, netAdvanceMm = 4} = {}) {
  const r = random(seed), between = (a, b) => Math.round(a + r() * (b - a));
  const parts = Math.max(1, Math.ceil(ms / (MAX_GESTURE_S * 1000)));
  const steps = [];
  for (let p = 0; p < parts; p++) {
    const budget = ms / parts;
    let used = 0, net = 0;
    if (act) steps.push({name: 'act', code: 'Space', down: true, waitMs: between(150, 300)});
    const cycle = [['advance', 'KeyW', true, [250, 500]], ['cease-advance', 'KeyW', false, [80, 200]],
      ['reverse', 'KeyS', true, [150, 300]], ['cease-reverse', 'KeyS', false, [80, 200]],
      [r() < .5 ? 'lateral-right' : 'lateral-left', null, true, [250, 450]], ['cease-lateral', null, false, [80, 200]]];
    let n = 0;
    while (used < budget) {
      // A cut works forward: each advance outlasts its reversal until the commanded net advance of this press reaches
      // netAdvanceMm (at the live axial speed); after that the reversal matches the advance. Contact, removal and any
      // stop are the engine's.
      // Each step waits, then sends its key: a key is held for the wait of the step that releases it.
      let advanceMs = 0;
      for (const [name, code, down, [a, b]] of cycle) {
        let waitMs = between(a, b);
        if (act && name === 'cease-advance') { waitMs = between(500, 900); advanceMs = waitMs; }
        if (act && name === 'cease-reverse') {
          waitMs = net >= netAdvanceMm ? advanceMs : Math.round(advanceMs * (.25 + .15 * r()));
          net += (advanceMs - waitMs) * axialMmPerS / 1000;
        }
        used += waitMs;
        steps.push({name: `${name}-${p + 1}.${n + 1}`, code: code ?? (name.endsWith('left') ? 'ArrowLeft' : name.endsWith('right') ? 'ArrowRight' : 'lateral'), down, waitMs});
      }
      // A mid-gesture release and re-press of the act key (activation changes while the tool keeps moving).
      if (act && n % 3 === 1) {
        steps.push({name: `release-${p + 1}.${n + 1}`, code: 'Space', down: false, waitMs: between(100, 200)},
          {name: `re-act-${p + 1}.${n + 1}`, code: 'Space', down: true, waitMs: between(200, 350)});
        used += 500;
      }
      n++;
    }
    if (act) steps.push({name: `cease-act-${p + 1}`, code: 'Space', down: false, waitMs: between(100, 250)});
    steps.push({name: `rest-${p + 1}`, code: null, down: null, waitMs: 400});
  }
  // A 'cease-lateral' releases the arrow pressed just before it.
  let lateral = null;
  for (const step of steps) {
    if (step.code === 'ArrowLeft' || step.code === 'ArrowRight') lateral = step.code;
    if (step.code === 'lateral') step.code = lateral;
  }
  return steps;
}

const round = n => n === null || n === undefined || !Number.isFinite(n) ? null : Math.round(n * 100) / 100;

/** Shown geometry age: for each fenced frame, how long the engine had already committed a newer geometry-changing
 * live state than the one whose geometry the frame shows (0 when the frame shows the newest). */
function staleGeometry(trace, toRenderer) {
  const fences = new Map(trace.fences.filter(f => f.completed).map(f => [f.serial, f]));
  const order = new Map(trace.states.map((s, i) => [s.stateId, i]));
  const geometry = trace.states.map((s, i) => ({i, s})).filter(({s}) => s.status !== 'rejected' &&
    Number.isFinite(s.committedEpochMs) && s.changedFields?.some(n => GEOMETRY_FIELDS.has(n)));
  const rows = [];
  for (const f of trace.frames) {
    const fence = fences.get(f.serial);
    if (f.preview || !fence || !f.engine?.settledStateId || !order.has(f.engine.settledStateId)) continue;
    const shownIndex = order.get(f.engine.settledStateId);
    const newer = geometry.filter(({i, s}) => i > shownIndex && toRenderer(s.committedEpochMs) <= fence.at);
    rows.push({at: fence.at, ageMs: newer.length ? fence.at - Math.min(...newer.map(({s}) => toRenderer(s.committedEpochMs))) : 0});
  }
  return rows;
}

/** Least-squares slope in MiB per minute of each memory series (main-process epoch ms). */
function memorySlopes(samples) {
  const keys = [...new Set(samples.flatMap(s => Object.keys(s)))].filter(k => k !== 'at');
  return Object.fromEntries(keys.map(k => {
    const rows = samples.filter(s => Number.isFinite(s[k]) && Number.isFinite(s.at)).map(s => [s.at / 60000, s[k]]);
    if (rows.length < 2) return [k, null];
    const mx = rows.reduce((a, [x]) => a + x, 0) / rows.length, my = rows.reduce((a, [, y]) => a + y, 0) / rows.length;
    const sxx = rows.reduce((a, [x]) => a + (x - mx) ** 2, 0), sxy = rows.reduce((a, [x, y]) => a + (x - mx) * (y - my), 0);
    return [k, {startMiB: rows[0][1], endMiB: rows.at(-1)[1], peakMiB: Math.max(...rows.map(([, y]) => y)),
      slopeMiBPerMinute: sxx > 0 ? round(sxy / sxx) : null}];
  }));
}

/** Why an input has no visible physical response. */
function unmatchedReason(row, trace) {
  if (!row.revision) return 'no live intent followed the input (the control dispatched nothing)';
  const states = trace.states.filter(s => s.loopId === row.revision.loopId && s.inputSeq >= row.revision.seq);
  if (states.some(s => s.status === 'rejected')) return 'the engine refused the quantum';
  const end = trace.ends.find(e => e.loopId === row.revision.loopId);
  if (!states.length) return end ? `the loop ended (${end.reason ?? 'no reason'}) before consuming the input` : 'no state consumed the input';
  return 'no drawn change of the instrument in the requested sense before the next input';
}

/** Lateral (arrow) inputs: first fenced frame of a state that consumed the input's revision whose drawn tip moved at
 * least 0.01 mm across the shaft from where it was drawn at the input. */
function lateralLatency(trace, {slot, fenceBySerial, start, end}) {
  const inputs = trace.inputs.filter(i => i.type === 'keydown' && /^Arrow/.test(i.code ?? '') && i.at >= start && i.at <= end);
  const frames = trace.frames.filter(f => !f.preview && f.engine?.slots?.[slot] && fenceBySerial.has(f.serial));
  const stateOf = new Map(trace.states.map(s => [s.stateId, s]));
  return inputs.map(input => {
    const revision = trace.loopInputs.find(r => r.at >= input.at - .5);
    const before = frames.findLast(f => f.at < input.at);
    let hit = null;
    if (revision && before) {
      const p0 = before.engine.slots[slot].position, axis = shaft(before.engine.slots[slot].quaternion);
      hit = frames.find(f => {
        const st = stateOf.get(f.engine.poseStateId);
        if (f.at < input.at || !st || st.loopId !== revision.loopId || st.inputSeq < revision.seq || st.status === 'rejected') return false;
        const d = sub(f.engine.slots[slot].position, p0), along = d.reduce((a, c, i) => a + c * axis[i], 0);
        return norm(add(d, axis, -along)) > .01;
      });
    }
    return {kind: 'lateral', code: input.code, at: round(input.at), revision: revision ? {loopId: revision.loopId, seq: revision.seq} : null,
      poseToFenceMs: hit ? round(fenceBySerial.get(hit.serial).at - input.at) : null};
  });
}

/** Per-gesture input-to-visible rows (pose stream consequences of trusted input changes, by kind), with the reason
 * for every unmatched input. `gestures` are {slot, start, end} on the renderer clock. */
function sessionInputs(trace, gestures, toRenderer = x => x) {
  const fenceBySerial = new Map(trace.fences.filter(f => f.completed).map(f => [f.serial, f]));
  const rows = [];
  for (const g of gestures) {
    const windowed = {...trace, inputs: trace.inputs.filter(i => i.at >= g.start && i.at <= g.end)};
    const latency = inputLatency(windowed, {slot: g.slot, toRenderer, fenceBySerial, end: g.end});
    for (const row of [...latency.rows, ...lateralLatency(trace, {slot: g.slot, fenceBySerial, start: g.start, end: g.end})])
      rows.push({...row, gesture: g.name, slot: g.slot, ...(row.poseToFenceMs === null ? {unmatched: unmatchedReason(row, trace)} : {})});
  }
  return rows;
}

const inWindow = (at, w) => at >= w.start && at < w.end;
/** p95 with every unmatched input counted as an unbounded response (a stall is never averaged away). */
function strictP95(matched, unmatched) {
  const v = matched.filter(Number.isFinite).sort((a, b) => a - b), total = v.length + unmatched;
  if (!total) return null;
  const i = Math.min(total - 1, Math.max(0, Math.ceil(.95 * total) - 1));
  return i < v.length ? v[i] : 'unbounded';
}

/** Whole-session and 10 s window metrics. Times on the renderer clock except memory (main epoch). */
function sessionMetrics({trace, loops, toRenderer, memory, commits, gestures, start, end, solver = [], refusals = []}) {
  const fences = new Map(trace.fences.filter(f => f.completed).map(f => [f.serial, f]));
  const frames = trace.frames.filter(f => !f.preview && f.at >= start && f.at <= end);
  // A quantum row carries the loop's cumulative world ticks and simulated seconds: take the increments.
  const quanta = loops.flatMap(l => [...(l.quanta ?? [])].sort((a, b) => a.quantum - b.quantum).map((q, i, rows) => ({...q,
    at: toRenderer(q.startEpochMs), loopId: l.requestId, ticks: (q.worldTicks ?? 0) - (i ? rows[i - 1].worldTicks ?? 0 : 0),
    simulated: (q.simulatedS ?? 0) - (i ? rows[i - 1].simulatedS ?? 0 : 0)})));
  const running = loops.map(l => ({start: toRenderer(l.started), end: toRenderer(l.received)}));
  const live = sessionInputs(trace, gestures, toRenderer);
  const committed = commits.map(c => ({kind: 'commit:' + c.kind, at: c.inputAt, poseToFenceMs: c.physical && c.status !== 'rejected' ? c.inputToVisibleMs ?? null : null,
    ...(c.physical && (c.status === 'rejected' || c.inputToVisibleMs == null) ? {unmatched: c.status === 'rejected' ? `refused: ${c.reason}` : 'no fenced frame drew the accepted state'} : {}),
    physical: c.physical}));
  const inputs = [...live, ...committed.filter(c => c.physical)];
  const stale = staleGeometry(trace, toRenderer);
  const overlap = w => running.reduce((a, r) => a + Math.max(0, Math.min(r.end, w.end) - Math.max(r.start, w.start)), 0) / 1000;
  const summarize = w => {
    const seconds = (w.end - w.start) / 1000, q = quanta.filter(x => inWindow(x.at, w)), ticks = q.reduce((a, x) => a + x.ticks, 0);
    const simulated = q.reduce((a, x) => a + x.simulated, 0), loopSeconds = overlap(w);
    const f = frames.filter(x => inWindow(x.at, w)), rows = inputs.filter(x => inWindow(x.at, w));
    const matched = rows.filter(x => x.poseToFenceMs !== null).map(x => x.poseToFenceMs), unmatched = rows.length - matched.length;
    const ages = stale.filter(x => inWindow(x.at, w)).map(x => x.ageMs);
    const iterations = solver.filter(x => inWindow(x.at, w) && Number.isFinite(x.iterations)).map(x => x.iterations);
    return {start: round(w.start), seconds: round(seconds), loopSeconds: round(loopSeconds), quanta: q.length, worldTicks: ticks,
      worldTicksPerWallSecond: round(ticks / seconds), worldTicksPerLoopSecond: loopSeconds > 0 ? round(ticks / loopSeconds) : null,
      simulatedPerWall: round(simulated / seconds), simulatedPerLoopSecond: loopSeconds > 0 ? round(simulated / loopSeconds) : null,
      fps: round(f.length / seconds), fencedFrames: f.filter(x => fences.has(x.serial)).length,
      inputs: rows.length, unmatched, inputToVisibleMs: stats(matched), strictP95Ms: strictP95(matched, unmatched),
      staleGeometryMs: stats(ages), newtonIterations: stats(iterations)};
  };
  const windows = [];
  for (let t = start; t < end; t += WINDOW_MS) windows.push(summarize({start: t, end: Math.min(end, t + WINDOW_MS)}));
  const session = summarize({start, end});
  const byKind = {};
  for (const row of inputs) (byKind[row.kind] ??= []).push(row);
  return {session, windows,
    inputToVisible: {byKind: Object.fromEntries(Object.entries(byKind).map(([k, r]) => {
      const matched = r.filter(x => x.poseToFenceMs !== null).map(x => x.poseToFenceMs);
      return [k, {inputs: r.length, measured: matched.length, ms: stats(matched), strictP95Ms: strictP95(matched, r.length - matched.length)}];
    })), unmatched: inputs.filter(x => x.unmatched).map(x => ({kind: x.kind, gesture: x.gesture ?? null, at: x.at, reason: x.unmatched})),
    rows: inputs},
    staleGeometry: {frames: stale.length, ms: stats(stale.map(x => x.ageMs)), framesOver100Ms: stale.filter(x => x.ageMs > 100).length},
    memory: memorySlopes(memory),
    solver: {sampledStates: solver.length, iterations: stats(solver.map(x => x.iterations)), relativeResidual: stats(solver.map(x => x.relativeResidual)),
      maxIterations: solver.reduce((a, x) => Math.max(a, x.iterations ?? -Infinity), -Infinity)},
    refusals: Object.entries(refusals.reduce((a, r) => ({...a, [r]: (a[r] ?? 0) + 1}), {})).map(([reason, count]) => ({reason, count}))
      .sort((a, b) => b.count - a.count)};
}

/** Met / unmet against the gates. A gate is met only if the session value AND every window with live activity meet it. */
function evaluateGates(metrics) {
  const active = metrics.windows.filter(w => (w.loopSeconds ?? 0) >= 2);
  const worst = (key, list = active) => list.reduce((m, w) => Number.isFinite(w[key]) ? Math.min(m, w[key]) : m, Infinity);
  const num = x => x === 'unbounded' ? Infinity : x;
  const worstHigh = (key, list) => list.reduce((m, w) => Math.max(m, num(w[key]) ?? -Infinity), -Infinity);
  const rows = [];
  const shown = x => x === Infinity || x === 'unbounded' ? 'unbounded' : x === -Infinity ? 'n/a' : round(x) ?? x ?? 'n/a';
  const line = (gate, value, worstValue, met, note = '') => rows.push({gate, session: shown(value),
    worstWindow: active.length || Number.isFinite(worstValue) ? shown(worstValue) : 'n/a', met: !!met, note});
  const s = metrics.session;
  const ticks = s.worldTicksPerLoopSecond, wTicks = worst('worldTicksPerLoopSecond');
  line(`world ticks per wall second while a loop runs >= ${GATES.worldTicksPerWallSecond}`, ticks, wTicks,
    ticks !== null && ticks >= GATES.worldTicksPerWallSecond && (!active.length || wTicks >= GATES.worldTicksPerWallSecond));
  const sim = s.simulatedPerLoopSecond, wSim = worst('simulatedPerLoopSecond');
  line(`simulated / wall while a loop runs >= ${GATES.simulatedPerWall}`, sim, wSim, sim !== null && sim >= GATES.simulatedPerWall && (!active.length || wSim >= GATES.simulatedPerWall));
  const all = metrics.windows.filter(w => w.seconds >= 1), wFps = worst('fps', all);
  line(`frames per second >= ${GATES.fps} (aim ${GATES.fpsAim})`, s.fps, wFps, s.fps >= GATES.fps && wFps >= GATES.fps, s.fps >= GATES.fpsAim ? 'aim met' : 'aim unmet');
  const p95 = s.strictP95Ms, wP95 = worstHigh('strictP95Ms', metrics.windows.filter(w => w.inputs > 0));
  line(`p95 input-to-visible physical response < ${GATES.inputToVisibleP95Ms} ms (unmatched inputs count as unbounded)`, p95, wP95,
    Number.isFinite(num(p95)) && num(p95) < GATES.inputToVisibleP95Ms && wP95 < GATES.inputToVisibleP95Ms,
    `${metrics.inputToVisible.unmatched.length} unmatched of ${metrics.inputToVisible.rows.length}`);
  return rows;
}

function gateText(rows) {
  return rows.map(r => `${r.met ? 'MET  ' : 'UNMET'} ${r.gate}: session ${r.session}, worst window ${r.worstWindow}${r.note ? ` (${r.note})` : ''}`);
}

module.exports = {GATES, MAX_GESTURE_S, WINDOW_MS, random, shaft, eulerXYZDegrees, deriveTargets, scenarioPlan, gestureSchedule,
  staleGeometry, memorySlopes, lateralLatency, sessionInputs, sessionMetrics, evaluateGates, gateText, strictP95};
