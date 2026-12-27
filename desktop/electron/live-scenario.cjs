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
const {stats, inputLatency, leastSquares: regress} = require('./live-render-metrics.cjs');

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

const qmul = ([ax, ay, az, aw], [bx, by, bz, bw]) => [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
  aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz];

/** Entry poses for the second hand that keep clear of the first instrument by construction: the second shaft is the
 * first shaft tilted by `tilt` away from the side the second tip sits on, so the two shafts diverge from the tips
 * outward and never cross outside the field. `site` is where the second tip should work (null: the first tool's
 * worked point moved `offsetMm` to the side). Ordered: seeded azimuth first, then the other azimuths, small tilts first.
 * Each candidate: {position (the tip site), quaternion, axis (inward), side, tiltDeg, azimuthDeg}. */
function helperCandidates(cutter, {worked, site = null, seed = 1, offsetMm = 3, tilts = [20, 30, 12, 40], azimuths = 6} = {}) {
  const a = unit(shaft(cutter.quaternion));
  const reference = Math.abs(a[2]) < .9 ? [0, 0, 1] : [1, 0, 0];
  const u = unit(cross(a, reference)), v = cross(a, u);
  const start = random(seed)() * 2 * Math.PI, rows = [];
  for (const tiltDeg of tilts) for (let k = 0; k < azimuths; k++) {
    const phi = start + k * 2 * Math.PI / azimuths, side = add(u.map(c => c * Math.cos(phi)), v, Math.sin(phi));
    const t = tiltDeg * Math.PI / 180, axis = add(a.map(c => c * Math.cos(t)), side, -Math.sin(t));
    const r = unit(cross(a, axis)), h = t / 2;
    const quaternion = qmul([...r.map(c => c * Math.sin(h)), Math.cos(h)], cutter.quaternion);
    rows.push({position: site ? [...site] : add(worked ?? cutter.position, side, offsetMm), quaternion, axis, side, tiltDeg,
      azimuthDeg: Math.round((phi * 180 / Math.PI) % 360)});
  }
  return rows;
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
  const share = [['cut-a', .2], ['cut-b', .17], ['cut-b-held', .2], ['cut-a-revisit', .15], ['suction', .2], ['sweep-a', .08]];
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
    {name: 'injury', kind: 'injury', hand: 'helper'},
    {name: 'idle-probe', kind: 'idle', hand: null, idleMs: 5000},
    {name: 'bleed', kind: 'observe', hand: 'helper'},
    {name: 'suction', kind: 'suction', hand: 'helper', ms: ms.suction},
    {name: 'haemostasis', kind: 'haemostasis', hand: 'helper'},
  ];
}

/** The segments the session must exercise, each exercised or not with the recorded reason. */
const REQUIRED = [['withdrawal-and-revisit', 'full withdrawal and return to an earlier site'],
  ['retained-hold-other-hand-active', 'a retained hold while the other hand cuts'],
  ['bleed', 'a bleed from the engine injury path'], ['frazier-suction-of-pooled-liquid', 'Frazier suction of pooled liquid'],
  ['haemostasis-after-bleed', 'the existing haemostasis action after the bleed'], ['second-site', 'a second site'],
  ['irrigation', 'CUSA irrigation during a cut']];
function requiredSegments(sc) {
  const seg = name => sc.segments.find(r => r.name === name) ?? {};
  const why = (...names) => names.map(n => seg(n).skipped).filter(Boolean).join('; ') || 'not reached';
  const gestureLoops = name => sc.gestures.find(g => g.name === name)?.loops?.length ?? 0;
  const rows = {
    'withdrawal-and-revisit': seg('withdraw-a').result === 'accepted' && ['accepted', 'at site'].includes(seg('approach-a-revisit').result) && gestureLoops('cut-a-revisit') > 0
      ? {exercised: true, evidence: 'withdrawn, re-approached and cut again at site A'} : {exercised: false, reason: why('withdraw-a', 'approach-a-revisit', 'cut-a-revisit')},
    'second-site': ['accepted', 'at site'].includes(seg('approach-b').result) && gestureLoops('cut-b') > 0
      ? {exercised: true, evidence: 'cut at site B'} : {exercised: false, reason: why('approach-b', 'cut-b')},
    'retained-hold-other-hand-active': seg('hold').heldCells > 0 && seg('cut-b-held').holdRetainedAfter && gestureLoops('cut-b-held') > 0
      ? {exercised: true, evidence: `${seg('hold').heldCells} held cells retained through ${gestureLoops('cut-b-held')} live loops of the other hand`}
      : {exercised: false, reason: seg('hold').skipped ?? (seg('hold').heldCells === 0 ? 'the engine accepted the hold but it holds no tissue' : why('hold', 'cut-b-held'))},
    bleed: seg('bleed').bleeding ? {exercised: true, evidence: seg('bleed').bleeding} : {exercised: false, reason: why('injury', 'bleed')},
    'frazier-suction-of-pooled-liquid': seg('suction').suctionedMm3 > 0
      ? {exercised: true, evidence: `${seg('suction').suctionedMm3.toFixed(2)} mm³ less liquid held after the Frazier gesture`}
      : {exercised: false, reason: seg('suction').skipped ?? `no liquid removed (${seg('suction').suctionedMm3 ?? 'UNKNOWN'} mm³)`},
    'haemostasis-after-bleed': seg('haemostasis').sealed?.length
      ? {exercised: true, evidence: seg('haemostasis').sealed.map(w => `${w.id} seal ${w.sealFraction}`).join(', ')}
      : {exercised: false, reason: seg('haemostasis').skipped ?? 'no wound sealed'},
    irrigation: sc.gestures.some(g => g.irrigate && g.loops?.length) ? {exercised: true, evidence: 'CUSA irrigation 2 mL/min in cut gestures'}
      : {exercised: false, reason: 'no irrigated cut ran'},
  };
  return REQUIRED.map(([id, label]) => ({id, label, ...rows[id]}));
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

/** The picture's own advance: intervals between completed frames that drew a newer tick, over `ranges`. For each above 100 ms, how long
 * the first newer pose had already been received when the picture showed it: `stalls` waited over 100 ms, in the others none had come. */
function drawnPoses(drawn, poses, ranges) {
  const steps = [], long = [], inside = (a, b) => ranges.some(([x, y]) => a >= x && b <= y);
  let last = null, next = 0;
  for (const [at, episode, tick, wall] of drawn) {
    if (last && last.episode === episode && tick <= last.tick) continue;
    if (last?.episode === episode && inside(last.at, at)) {
      steps.push(at - last.at);
      if (at - last.at > 100) {
        while (next < poses.length && !(poses[next][1] === episode && poses[next][2] > last.tick)) next++;
        long.push({at: round(at), ms: round(at - last.at), waitedMs: next < poses.length ? round(at - poses[next][0]) : null, ticks: [last.tick, tick], walls: [last.wall, wall]});
      }
    }
    last = {at, episode, tick, wall};
  }
  return {intervals: steps.length, ms: stats(steps), over50: steps.filter(x => x > 50).length, over100: long.length, stalls: long.filter(x => x.waitedMs > 100).length, long};
}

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
/** Union length (ms) of [start, end] intervals clipped to [lo, hi]. */
function unionMs(intervals, lo = -Infinity, hi = Infinity) {
  const rows = intervals.map(([a, b]) => [Math.max(a, lo), Math.min(b, hi)]).filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  let total = 0, cur = null;
  for (const [a, b] of rows) {
    if (!cur || a > cur[1]) { if (cur) total += cur[1] - cur[0]; cur = [a, b]; } else cur[1] = Math.max(cur[1], b);
  }
  return total + (cur ? cur[1] - cur[0] : 0);
}

/** Sidecar memory against what the session accumulated, per window and as a regression on each counter. `counters`
 * are main-epoch samples {at, position, historyLength, loops, quanta, shownStates, commits}. */
function memoryBreakdown(memory, counters, windows, toRenderer) {
  const at = t => counters.filter(c => toRenderer(c.at) <= t).at(-1) ?? null;
  const series = key => t => memory.filter(m => Number.isFinite(m[key]) && toRenderer(m.at) <= t).at(-1)?.[key] ?? null;
  const rss = series('sidecar'), footprint = series('sidecarFootprint');
  const keys = ['position', 'historyLength', 'loops', 'quanta', 'shownStates', 'commits'];
  const rows = windows.map(w => {
    const a = at(w.start) ?? counters[0], b = at(w.start + w.seconds * 1000);
    const r0 = rss(w.start) ?? memory.find(m => Number.isFinite(m.sidecar))?.sidecar ?? null, r1 = rss(w.start + w.seconds * 1000);
    const f0 = footprint(w.start) ?? memory.find(m => Number.isFinite(m.sidecarFootprint))?.sidecarFootprint ?? null, f1 = footprint(w.start + w.seconds * 1000);
    return {start: w.start, sidecarMiB: r1, sidecarDeltaMiB: r1 !== null && r0 !== null ? round(r1 - r0) : null,
      sidecarFootprintMiB: f1, sidecarFootprintDeltaMiB: f1 !== null && f0 !== null ? round(f1 - f0) : null,
      ...Object.fromEntries(keys.map(k => [k + 'Delta', a && b && Number.isFinite(b[k]) && Number.isFinite(a[k]) ? b[k] - a[k] : null]))};
  });
  const fitAgainst = key => {
    const own = memory.filter(m => Number.isFinite(m[key]));
    const joined = counters.map(c => [c, own.reduce((best, m) => Math.abs(m.at - c.at) < Math.abs((best?.at ?? Infinity) - c.at) ? m : best, null)])
      .filter(([, m]) => m);
    return Object.fromEntries(keys.map(k => {
      const fit = regress(joined.map(([c, m]) => [c[k], m[key]]));
      return [k, fit ? {MiBPerUnit: round(fit.slope), r: round(fit.r), n: fit.n} : null];
    }));
  };
  return {windows: rows, against: fitAgainst('sidecar'), footprintAgainst: memory.some(m => Number.isFinite(m.sidecarFootprint)) ? fitAgainst('sidecarFootprint') : null, note: 'r is the correlation of sidecar RSS with the cumulative counter; the counters grow together, so r ranks candidates and does not prove a cause'};
}

function sessionMetrics({trace, loops, toRenderer, memory, commits, gestures, start, end, solver = [], refusals = [], captures = [],
  counters = [], clock = null}) {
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
      staleGeometryMs: stats(ages), newtonIterations: stats(iterations),
      capture: captures.some(([a, b]) => a < w.end && b > w.start)};
  };
  const windows = [];
  for (let t = start; t < end; t += WINDOW_MS) windows.push(summarize({start: t, end: Math.min(end, t + WINDOW_MS)}));
  const session = summarize({start, end});
  // Loop chaining: gaps between consecutive loops of one gesture (wall time with the instrument taken and no loop).
  const gaps = [], coverage = [];
  for (const g of gestures) {
    const own = running.filter(r => r.start >= g.start - 1 && r.start <= g.end).sort((a, b) => a.start - b.start);
    own.slice(1).forEach((r, i) => gaps.push(r.start - own[i].end));
    coverage.push({gesture: g.name, wallSeconds: round((g.end - g.start) / 1000), loops: own.length,
      loopSeconds: round(unionMs(own.map(r => [r.start, r.end]), g.start, g.end) / 1000)});
  }
  // The simulation clock: what advanced it, against the session wall.
  const committedIntervals = commits.filter(c => Number.isFinite(c.startedRenderer) && Number.isFinite(c.receivedRenderer))
    .map(c => [c.startedRenderer, c.receivedRenderer]);
  const loopSimulated = quanta.filter(x => inWindow(x.at, {start, end})).reduce((a, x) => a + x.simulated, 0);
  const wallMs = end - start;
  const clockRow = clock ? {wallSeconds: round(wallMs / 1000), simulatedSeconds: round(clock.endS - clock.startS),
    simulatedPerWall: round((clock.endS - clock.startS) / (wallMs / 1000)), liveLoopSimulatedSeconds: round(loopSimulated),
    committedActionSimulatedSeconds: round(clock.endS - clock.startS - loopSimulated),
    wallFractionWithLoopRunning: round(unionMs(running.map(r => [r.start, r.end]), start, end) / wallMs),
    wallFractionWithCommittedAction: round(unionMs(committedIntervals, start, end) / wallMs),
    wallFractionClockCanAdvance: round(unionMs([...running.map(r => [r.start, r.end]), ...committedIntervals], start, end) / wallMs),
    idleProbe: clock.idleProbe ?? null} : null;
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
    loopChaining: {gapsMs: stats(gaps), gestures: coverage},
    clock: clockRow,
    memoryBreakdown: counters.length ? memoryBreakdown(memory, counters, windows, toRenderer) : null,
    refusals: Object.entries(refusals.reduce((a, r) => ({...a, [r]: (a[r] ?? 0) + 1}), {})).map(([reason, count]) => ({reason, count}))
      .sort((a, b) => b.count - a.count)};
}

/** Met / unmet against the gates. A gate is met only if the session value AND every window with live activity meet it. */
function evaluateGates(metrics) {
  const measured = metrics.windows.filter(w => !w.capture);
  const active = measured.filter(w => (w.loopSeconds ?? 0) >= 2);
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
  const all = measured.filter(w => w.seconds >= 1), wFps = worst('fps', all);
  line(`frames per second >= ${GATES.fps} (aim ${GATES.fpsAim})`, s.fps, wFps, s.fps >= GATES.fps && wFps >= GATES.fps, s.fps >= GATES.fpsAim ? 'aim met' : 'aim unmet');
  const p95 = s.strictP95Ms, wP95 = worstHigh('strictP95Ms', measured.filter(w => w.inputs > 0));
  line(`p95 input-to-visible physical response < ${GATES.inputToVisibleP95Ms} ms (unmatched inputs count as unbounded)`, p95, wP95,
    Number.isFinite(num(p95)) && num(p95) < GATES.inputToVisibleP95Ms && wP95 < GATES.inputToVisibleP95Ms,
    `${metrics.inputToVisible.unmatched.length} unmatched of ${metrics.inputToVisible.rows.length}`);
  return rows;
}

function gateText(rows) {
  return rows.map(r => `${r.met ? 'MET  ' : 'UNMET'} ${r.gate}: session ${r.session}, worst window ${r.worstWindow}${r.note ? ` (${r.note})` : ''}`);
}


// --- Free Sandbox session (verify-live-practice.cjs --sandbox --session) --------------------------------------------------
// The programme, its persistence checks and the owner's gates as one block. Pure: the driver (live-episode-session.cjs
// sandboxSession) supplies what it measured and nothing here moves a tool.

/** Programme steps, in the order of one cycle. `phase` names the per-phase table the step's time is booked under. */
const SESSION_STEPS = [
  {id: 'a', name: 'idle', phase: 'idle'},
  {id: 'b', name: 'CUSA strokes at site A', phase: 'cut'},
  {id: 'c', name: 'second hand takes a retained hold', phase: 'hold'},
  {id: 'd', name: 'CUSA cuts at A with the hold retained', phase: 'hold-cut'},
  {id: 'e', name: 'irrigation and Frazier aspiration at the cut', phase: 'fluid'},
  {id: 'f', name: 'cut at site B along the cortical band', phase: 'cut'},
  {id: 'g', name: 'return to A and cut further', phase: 'cut'},
  {id: 'h', name: 'bipolar from the tray, Space once', phase: 'bipolar'},
  {id: 'i', name: 'Pause and Resume', phase: 'pause'},
  {id: 'j', name: 'Reset through the button and its confirmation', phase: 'reset'},
  {id: 'x', name: 'tumor forceps grasp and extract (X)', phase: 'hold'}];
const SESSION_PHASES = ['idle', 'cut', 'hold-cut', 'fluid', 'exchange', 'bipolar', 'pause', 'reset'];
const SESSION_LIMITS = {ticksPerSecond: 39.6, simulatedOverWall: .99, fps: 30, p95Ms: 100, minMatched: 20, memorySlopeMiBPerMin: 10,
  memoryMinSpanS: 120, minWindowSeconds: 2, resetClockS: 6, resetShortS: 180};

/** What one full cycle may cost (G4a, December 13): a cycle a to j, with its tool changes, views and Reset, fits in `cycleWallS` seconds of wall
 * time at the product's present pace, so a 300 s session completes at least one full cycle and its Resets and a 600 s session three. The
 * fixed costs are measured on the product (m2f s2/s3: a tray change with its bring took 6.3 to 6.8 s; a requestView 3.3 s; a Reset 2.6 s to
 * running); the scripted waits of a seeded cycle are added to them by `cycleEstimateS` and checked against the budget in the tests. */
const SESSION_PACE = {cycleWallS: 150, trayChangeS: 7, trayChangesPerCycle: 7, viewS: 3.4, viewsPerCycle: 3, resetS: 6, bringS: 2.5, bringsPerCycle: 2,
  touchingS: 3.5, touchingsPerCycle: 2, pauseLeaveS: 4, wheelS: 1.3, clearHandS: 3.5, clearHandsPerCycle: 2,
  /** The expected seconds of the advance to touching of a deeper stroke (a held W, polled every 120 ms; `approachMs` is its cap). */
  deepApproachS: 3.5};
/** The scripted seconds of one stroke of the harness (live-episode-session.cjs `stroke`): the nudge drag, the advance with Space held from 0.6 s, the
 * lateral sweep, the dwell, the back-out of 85 % of the advance, and the rest. */
const strokeSeconds = k => (3 * 275 + 300 + 2000 + k.advanceMs + k.sweepMs + k.dwellMs * .7 + (2000 + k.advanceMs) * .85 + k.restMs * .7) / 1000;
/** The scripted seconds of one deeper stroke (`deepStroke`): the nudge drag, the advance to touching (a held W; `approachMs` is its cap and
 * `SESSION_PACE.deepApproachS` what it is expected to take), the further `deepenMs` with W and Space held, the sweep, the dwell and the back-out of 85 %. */
const deepStrokeSeconds = k => (3 * 275 + 300 + k.deepenMs + k.sweepMs + k.dwellMs * .7 + k.restMs * .7) / 1000 + SESSION_PACE.deepApproachS + (SESSION_PACE.deepApproachS + k.deepenMs / 1000) * .85;
/** The seconds a seeded cycle is expected to take: its scripted waits plus the product's fixed costs. */
function cycleEstimateS(spec, {first = false} = {}) {
  const P = SESSION_PACE;
  const scripted = spec.idleS + spec.siteA.reduce((a, k) => a + strokeSeconds(k), 0) + P.wheelS
    + spec.hold.holdMs / 1000 + deepStrokeSeconds(spec.holdCut) + (spec.fluid.approachMs * 2 + spec.fluid.irrigateMs + spec.fluid.aspirateMs) / 1000
    + spec.siteB.strokes.reduce((a, k) => a + strokeSeconds(k), 0) + deepStrokeSeconds(spec.revisit)
    + (spec.bipolar.approachMs + spec.bipolar.spaceMs) / 1000 + spec.pauseS + P.pauseLeaveS * (first ? 1 : 0);
  const fixed = P.trayChangeS * P.trayChangesPerCycle + P.viewS * P.viewsPerCycle + P.resetS + P.bringS * P.bringsPerCycle + P.touchingS * P.touchingsPerCycle + P.clearHandS * P.clearHandsPerCycle;
  return {scriptedS: Math.round(scripted * 10) / 10, fixedS: Math.round(fixed * 10) / 10, totalS: Math.round((scripted + fixed) * 10) / 10};
}

/** One seeded cycle of the programme. Directions, depths and dwell vary with the seed; the same seed gives the same programme. Coverage is every step
 * of the table above; the dwell and the stroke counts are short enough for `SESSION_PACE.cycleWallS`. */
function sandboxCycle(seed, index) {
  const r = random(((seed >>> 0) + 1) * 2654435761 + (index + 1) * 40503);
  for (let i = 0; i < 4; i++) r();
  const between = (a, b) => Math.round(a + r() * (b - a));
  const tenth = (a, b) => Math.round((a + r() * (b - a)) * 10) / 10;
  const strokes = (min, max, scale = 1) => Array.from({length: between(min, max)}, () => ({
    azimuthDeg: between(0, 359), nudgePx: between(10, 24), advanceMs: Math.round(between(500, 1000) * scale),
    dwellMs: Math.round(between(600, 1200) * scale), sweepMs: between(300, 600), backMs: between(600, 1400), restMs: between(300, 500)}));
  // A cut at the depth of an existing cavity removes almost nothing: the deeper stroke advances until the cue says touching (the cavity floor), then
  // cuts a further 1 to 2 mm, and is judged on the engine's own removal counters.
  const deep = () => ({azimuthDeg: between(0, 359), nudgePx: between(6, 12), approachMs: between(5000, 7000), deepenMm: tenth(1, 2), deepenMs: between(1800, 2400),
    sweepMs: between(300, 600), dwellMs: between(500, 900), restMs: between(300, 500)});
  return {index, seed,
    idleS: between(3, 4),
    siteA: strokes(1, 1, 1.25),
    hold: {tools: ['brain_retractor', 'frazier_suction'], reachMs: between(2000, 3500), holdMs: between(1200, 1800)},
    holdCut: deep(),
    fluid: {irrigateMs: between(1000, 1600), aspirateMs: between(1200, 1800), approachMs: between(800, 1200)},
    siteB: {azimuthDeg: between(0, 359), distanceMm: tenth(6, 10), strokes: strokes(1, 1, .9)},
    revisit: deep(),
    bipolar: {approachMs: between(800, 1200), spaceMs: between(600, 900)},
    pauseS: 2};
}
function sandboxProgramme(seed, cycles = 8) { return Array.from({length: cycles}, (_, index) => sandboxCycle(seed, index)); }

/** When the Resets of a session fall, as fractions of its duration (December 13 rule): two in a row at about 45 % and one more at
 * about 85 %; a session shorter than 180 s has one, at 60 %. */
function resetPlan(durationS) {
  return durationS < SESSION_LIMITS.resetShortS ? [0.6] : [0.45, 0.45, 0.85];
}
/** How many planned Resets are due now: those whose time (fraction of the duration) has passed, less those already done. The session
 * takes them at the first step boundary after their time, never inside the A to B to A block. */
function resetsDue(durationS, elapsedS, done) {
  const plan = resetPlan(durationS);
  return Math.max(0, plan.filter(f => elapsedS >= f * durationS).length - done);
}
const sortedSet = list => [...new Set(list)].sort((a, b) => a - b);
const isSubset = (small, large) => { const set = new Set(large); return small.every(v => set.has(v)); };
const sameSet = (a, b) => a.length === b.length && isSubset(a, b);

/**
 * The persistence rows. Each argument is a digest of one engine view (requestView): `{removed: [cell ids], removedSubSamples,
 * holds: {slot: [cell ids]}, fluidMm3, clockS, stateId}`. Nothing is interpreted beyond these counts.
 */
function evaluatePersistence({baseline = null, leave = null, back = null, after = null, resets = []} = {}) {
  const row = (id, gate, target, status, measured) => ({id, gate, target, status, measured});
  const rows = [];
  const removalHeld = leave && back ? (() => {
    if (!(leave.removedSubSamples > 0 || leave.removed.length > 0)) return {status: 'NOT MEASURED', text: 'nothing was removed at A before leaving it'};
    const ok = (back.removedSubSamples ?? 0) >= (leave.removedSubSamples ?? 0) && back.removed.length >= leave.removed.length && isSubset(leave.removed, back.removed);
    return {status: ok ? 'PASS' : 'FAIL', text: `leaving A ${leave.removedSubSamples ?? '-'} sub-samples / ${leave.removed.length} cells; back at A ${back.removedSubSamples ?? '-'} / ${back.removed.length}; the cells of A ${isSubset(leave.removed, back.removed) ? 'are all' : 'are NOT all'} still removed`};
  })() : {status: 'NOT MEASURED', text: 'the session did not go A → B → A'};
  rows.push(row('persistence-removal', 'Removal at A is still present on return from B', 'count not smaller, same cells', removalHeld.status, removalHeld.text));
  const leaveHolds = Object.entries(leave?.holds ?? {}).filter(([, cells]) => cells.length);
  const holdHeld = leave && back ? (!leaveHolds.length ? {status: 'NOT MEASURED', text: 'no hold was retained when A was left'} : (() => {
    const lost = leaveHolds.filter(([slot, cells]) => !sameSet(sortedSet(cells), sortedSet(back.holds?.[slot] ?? [])));
    return {status: lost.length ? 'FAIL' : 'PASS', text: leaveHolds.map(([slot, cells]) => `${slot} hand ${cells.length} cells leaving, ${(back.holds?.[slot] ?? []).length} on return`).join('; ')};
  })()) : {status: 'NOT MEASURED', text: 'the session did not go A → B → A'};
  rows.push(row('persistence-hold', 'The retained hold is still retained on return', 'same hold cells', holdHeld.status, holdHeld.text));
  // Zero at both ends proves nothing (it passed vacuously in the December 14 sessions): without liquid held when A was left the row is not measured.
  const ledger = leave && back && Number.isFinite(leave.fluidMm3) && Number.isFinite(back.fluidMm3) ? (() => {
    const text = `liquid ${leave.fluidMm3.toFixed(3)} mm³ leaving A, ${back.fluidMm3.toFixed(3)} mm³ back at A`;
    if (!(leave.fluidMm3 > 0)) return {status: 'NOT MEASURED', text: `no liquid was held when A was left (${text})`};
    return {status: back.fluidMm3 > 0 ? 'PASS' : 'FAIL', text};
  })() : {status: 'NOT MEASURED', text: 'no liquid ledger at both ends'};
  rows.push(row('persistence-liquid', 'The liquid ledger is continuous across the revisit', 'present at both ends, not reset', ledger.status, ledger.text));
  const grows = back && after ? (() => {
    const ok = (after.removedSubSamples ?? 0) > (back.removedSubSamples ?? 0) || after.removed.length > back.removed.length;
    return {status: ok ? 'PASS' : 'FAIL', text: `${back.removedSubSamples ?? '-'} sub-samples / ${back.removed.length} cells on return, ${after.removedSubSamples ?? '-'} / ${after.removed.length} after cutting further`};
  })() : {status: 'NOT MEASURED', text: 'no cut after the return to A'};
  rows.push(row('persistence-growth', 'Cutting further at A adds to the removal', 'count grows', grows.status, grows.text));
  const bad = resets.map(reset => {
    const failures = [];
    if (baseline) {
      if (!reset.replyStateId || reset.replyStateId !== reset.baselineStateId) failures.push(`state ${reset.replyStateId ?? '-'} is not the baseline ${reset.baselineStateId ?? '-'}`);
      if (reset.view.removed.length !== baseline.removed.length || (reset.view.removedSubSamples ?? 0) !== (baseline.removedSubSamples ?? 0)) failures.push('removal not zero');
      if (!sameSet(sortedSet(reset.view.removed), sortedSet(baseline.removed))) failures.push('removed cells differ from the baseline');
    }
    // The native world's own identity: the baseline snapshot of the new world is the one the session began with (its digest; the running
    // state is a tick or more past it), measured from the world through requestView, not inferred from the committed engine's id.
    if (baseline?.native?.baselineDigest && reset.view.native?.baselineDigest !== baseline.native.baselineDigest)
      failures.push(`native baseline digest ${reset.view.native?.baselineDigest ?? '-'} is not the session's ${baseline.native.baselineDigest}`);
    if (Object.values(reset.view.holds ?? {}).some(cells => cells.length)) failures.push('a hold remains');
    if (!(reset.clockS < SESSION_LIMITS.resetClockS)) failures.push(`clock at ${reset.clockS}`);
    return {name: reset.name, failures};
  });
  rows.push(row('persistence-reset', 'After each Reset the baseline state, no removal, no holds, the clock at the start',
    'state id equals the baseline, removal zero, no holds, clock under ' + SESSION_LIMITS.resetClockS + ' s',
    !resets.length || !baseline ? 'NOT MEASURED' : bad.some(b => b.failures.length) ? 'FAIL' : 'PASS',
    !baseline ? 'the baseline view could not be read' : !resets.length ? 'no Reset in the session' : `${resets.length} reset${resets.length === 1 ? '' : 's'}` + bad.filter(b => b.failures.length).map(b => `; ${b.name}: ${b.failures.join(', ')}`).join('')));
  return rows;
}

/** One persistence row per id from several cycles' rows: FAIL if any cycle failed, PASS if any passed, otherwise NOT MEASURED. */
function combinePersistence(rowsPerCycle, extra = []) {
  const byId = new Map();
  for (const rows of [...rowsPerCycle, extra]) for (const row of rows) { const list = byId.get(row.id) ?? []; list.push(row); byId.set(row.id, list); }
  return [...byId.values()].map(list => {
    const status = list.some(r => r.status === 'FAIL') ? 'FAIL' : list.some(r => r.status === 'PASS') ? 'PASS' : 'NOT MEASURED';
    const shown = list.filter(r => r.status === status || status === 'NOT MEASURED');
    return {...list[0], status, measured: list.length === 1 ? list[0].measured : shown.map((r, i) => `[${i + 1}] ${r.status}: ${r.measured}`).join(' | ')};
  });
}

/**
 * The gates of one session at one size. `session`: {requestedS, completed, error, programme: {steps: {id: {attempted, ok, reasons}},
 * holdKind, resets, resetsRequired, leftAndReturned, revisit, sequence?}, total, windows, backlog, memory, accounting, persistence}.
 * PASS needs the measurement inside its bound and a programme that ran in full; a measurement outside its bound is FAIL; a
 * measurement inside it from a session that skipped part of the programme is NOT MEASURED.
 */
function evaluateSessionGates(session, limits = SESSION_LIMITS) {
  const rows = [];
  const add = (id, gate, target, status, measured, note = '') => rows.push({id, gate, target, status, measured, note});
  const p = session.programme ?? {steps: {}};
  const attempted = id => !!p.steps?.[id]?.attempted;
  // A session with a programme of its own (--operation) names its steps; the cycles run SESSION_STEPS.
  const sequence = p.sequence ?? SESSION_STEPS;
  const failedSteps = sequence.filter(step => p.steps?.[step.id]?.attempted && p.steps[step.id].ok === false);
  const missingSteps = sequence.filter(step => !attempted(step.id));
  const problems = [];
  if (!session.completed) problems.push(session.error ? `session ended early: ${String(session.error).split('\n')[0].slice(0, 160)}` : 'session ended early');
  if ((p.resets ?? 0) < (p.resetsRequired ?? 0)) problems.push(`${p.resets ?? 0} of ${p.resetsRequired} Resets`);
  if (!p.sequence && !p.leftAndReturned) problems.push('no leave and return to Anatomy');
  if (!p.revisit) problems.push('no revisit of A after B');
  const programmeStatus = failedSteps.length || (!session.completed && session.error) ? 'FAIL'
    : missingSteps.length || problems.length ? 'NOT MEASURED' : 'PASS';
  const programmeOk = programmeStatus === 'PASS';
  const programmeText = sequence.map(step => `${step.id}${p.steps?.[step.id]?.attempted ? (p.steps[step.id].ok === false ? '✗' : '✓') : '·'}`).join(' ')
    + ` · resets ${p.resets ?? 0}/${p.resetsRequired ?? 0} · hold: ${p.holdKind ?? 'none formed'}`;
  const programmeNote = [failedSteps.length ? 'failed: ' + failedSteps.map(step => `${step.id} (${(p.steps[step.id].reasons ?? []).slice(0, 2).join('; ') || 'no reason recorded'})`).join(', ') : '',
    missingSteps.length ? 'not reached: ' + missingSteps.map(step => step.id).join(', ') : '', ...problems].filter(Boolean).join(' · ');
  add('programme', p.sequence ? `One continuous operation${session.runKind ? ` (${session.runKind} run)` : ''}: ` + sequence.map(step => step.name).join(', ')
    : 'Free session programme: idle, multi-tool cuts, retained hold, fluid, revisit, repeated Reset, Pause, leave and return',
    'every step run, resets as required, full duration', programmeStatus, programmeText, programmeNote);
  // A measurement inside its bound counts only when the programme ran in full.
  const decide = (inside, outside) => outside ? 'FAIL' : inside ? (programmeOk ? 'PASS' : 'NOT MEASURED') : 'NOT MEASURED';
  const note = programmeOk ? '' : 'programme ' + programmeStatus.toLowerCase();
  const total = session.total ?? {};
  const windows = (session.windows ?? []).filter(w => !w.partial && w.seconds >= limits.minWindowSeconds);
  const worst = (key, list = windows) => list.reduce((m, w) => Number.isFinite(w[key]) ? Math.min(m, w[key]) : m, Infinity);
  const fmt = v => v === Infinity || v === null || v === undefined ? 'n/a' : String(Math.round(v * 100) / 100);

  const tps = total.ticksPerSecond, sim = total.simulatedOverWall;
  const tpsWorst = worst('ticksPerSecond'), simWorst = worst('simulatedOverWall');
  const rateKnown = Number.isFinite(tps) && Number.isFinite(sim);
  const rateOutside = rateKnown && (tps < limits.ticksPerSecond || sim < limits.simulatedOverWall || tpsWorst < limits.ticksPerSecond || simWorst < limits.simulatedOverWall);
  add('simulation-rate', 'Simulation at least 1x at 40 Hz while running', `ticks/s ≥ ${limits.ticksPerSecond}, simulated/wall ≥ ${limits.simulatedOverWall} (1% timing tolerance); session and every 10 s window`,
    rateKnown ? decide(true, rateOutside) : 'NOT MEASURED', `session ${fmt(tps)} ticks/s, ${fmt(sim)}x; worst window ${fmt(tpsWorst)} ticks/s, ${fmt(simWorst)}x`, note);
  const trend = session.backlog ?? {};
  add('backlog', 'No growing backlog', 'owed ticks do not grow (growing = slope above 1 tick/min and last third more than 2 ticks above the first)',
    trend.growing === null || trend.growing === undefined ? 'NOT MEASURED' : decide(true, trend.growing),
    `owed ticks mean ${fmt(total.owedTicks?.mean)}, p95 ${fmt(total.owedTicks?.p95)}, max ${fmt(total.owedTicks?.max)}; slope ${fmt(trend.slopeTicksPerMin)} ticks/min, last third − first third ${fmt(trend.riseTicks)}`, note);
  const fps = total.fps, fpsWorst = worst('fps');
  add('frames', 'At least 30 completed (GPU-fenced) frames per second', `session ≥ ${limits.fps}, worst 10 s window ≥ ${limits.fps}`,
    Number.isFinite(fps) ? decide(true, fps < limits.fps || fpsWorst < limits.fps) : 'NOT MEASURED', `session ${fmt(fps)} fps; worst window ${fmt(fpsWorst)} fps`, note);
  // A8 is available only on new native sessions. Preserve each older
  // meter and its separate accounting, including misses.
  const response = total.inputs?.response;
  const first = total.inputs?.firstVisible;
  const latencyRow = (id, gate, inputs) => {
    const lat = inputs?.responseMs ?? {}, matched = inputs?.matched ?? 0;
    add(id, gate, `p95 < ${limits.p95Ms} ms over at least ${limits.minMatched} matched inputs`,
      matched >= limits.minMatched ? decide(true, !(lat.p95 < limits.p95Ms)) : 'NOT MEASURED',
      `${matched} matched inputs: p50 ${fmt(lat.p50)}, p95 ${fmt(lat.p95)}, max ${fmt(lat.max)} ms`, note);
  };
  latencyRow('input-latency', 'p95 input-to-first-visible physical response under 100 ms', response ?? first ?? total.inputs);
  if (response && first) latencyRow('input-latency-field', 'First field response (A4)', first);
  if (total.inputs?.fieldOrCard) latencyRow('input-latency-field-or-card', 'First visible response, field or card (A7)', total.inputs.fieldOrCard);
  if (first) latencyRow('input-latency-tip', 'p95 input-to-visible response with the tool tip in view (A3 meter)', total.inputs);
  // Counted by command: every command the engine was sent has to be accounted, also one inside a press another command of which was drawn. The line
  // keeps the presses by class beside it.
  const accountingRow = (id, gate, acc) => add(id, gate, 'unexplained commands = 0 and lost = 0',
    acc.n > 0 ? decide(true, acc.unexplainedCommands > 0 || acc.unexplained > 0 || acc.lost > 0 || acc.lostCommands > 0) : 'NOT MEASURED',
    `${acc.n} inputs: ` + Object.entries(acc.counts ?? {}).map(([k, v]) => `${k} ${v}`).join(', ') + `, lost ${acc.lost} (commands ${acc.lostCommands ?? 'not counted'}), unexplained commands ${acc.unexplainedCommands ?? 'not counted'}`, note);
  const acc = session.accounting ?? {counts: {}, lost: 0, unexplained: 0, n: 0};
  accountingRow('input-accounting', 'Every input accounted: no lost or unexplained input', session.responseAccounting ?? session.firstVisibleAccounting ?? acc);
  if (session.responseAccounting && session.firstVisibleAccounting)
    accountingRow('input-accounting-field', 'Every input accounted in the field (A4)', session.firstVisibleAccounting);
  if (session.fieldOrCardAccounting) accountingRow('input-accounting-field-or-card', 'Every input accounted, field or card (A7)', session.fieldOrCardAccounting);
  if (session.firstVisibleAccounting) accountingRow('input-accounting-tip', 'Every input accounted with the tool tip in view (A3 meter)', acc);
  add('stale-geometry', 'No stale geometry', 'zero fenced frames drawing older geometry than the engine had delivered',
    (total.staleOf ?? total.fenced) > 0 ? decide(true, total.staleFrames > 0) : 'NOT MEASURED', `${total.staleFrames ?? 0} of ${total.staleOf ?? total.fenced ?? 0} frames`, note);
  const memory = session.memory ?? {};
  const kinds = ['renderer', 'gpu', 'main', 'sidecar'].filter(k => memory[k]);
  const memoryOutside = kinds.some(k => memory[k].slopeMiBPerMin > limits.memorySlopeMiBPerMin);
  add('memory', 'No unbounded memory growth', `physical footprint of each process: slope of its lowest point in each 30 s ≤ ${limits.memorySlopeMiBPerMin} MiB/min, first 30 s left out, at least ${limits.memoryMinSpanS} s measured`,
    memory.spanS >= limits.memoryMinSpanS && kinds.length ? decide(true, memoryOutside) : memoryOutside ? 'FAIL' : 'NOT MEASURED',
    `${fmt(memory.spanS)} s: ` + (kinds.map(k => `${k} ${fmt(memory[k].slopeMiBPerMin)} MiB/min (${fmt(memory[k].startMiB)} → ${fmt(memory[k].endMiB)})`).join('; ') || 'no samples'), note);
  for (const persistence of session.persistence ?? []) add(persistence.id, persistence.gate, persistence.target, persistence.status, persistence.measured);
  // Only the timed run of --operation times the app: a verification run's ray picks and captures, and a film's recording, share the page or the machine with it.
  if (session.runKind && session.runKind !== 'timed') for (const row of rows) if (/^(simulation-rate|backlog|frames|input-latency.*|memory)$/.test(row.id))
    Object.assign(row, {status: 'NOT MEASURED', note: `a ${session.runKind} run, not a timed one`});
  return rows;
}

function sessionGateText(rows) {
  return rows.map(r => `${r.status.padEnd(12)} ${r.gate}: ${r.measured} [target ${r.target}]${r.note ? ` (${r.note})` : ''}`);
}

/** The window measure behind each gate that has one: `value(window)`, the direction of "worse", and its unit. Gates without a per-window measure
 * (the programme, memory, persistence) have none. */
const WINDOW_MEASURES = {
  'simulation-rate': {unit: 'ticks/s', worse: 'low', value: w => w.ticksPerSecond},
  backlog: {unit: 'owed ticks (mean)', worse: 'high', value: w => w.owedTicks?.mean},
  frames: {unit: 'fps', worse: 'low', value: w => w.fps},
  'input-latency': {unit: 'ms p95', worse: 'high', value: w => (w.inputs?.response ?? w.inputs?.firstVisible ?? w.inputs)?.matched > 0 ? (w.inputs.response ?? w.inputs.firstVisible ?? w.inputs).responseMs?.p95 : null},
  'input-latency-field': {unit: 'ms p95', worse: 'high', value: w => w.inputs?.firstVisible?.responseMs?.p95},
  'input-accounting-field': {unit: 'unexplained inputs', worse: 'high', value: w => w.inputs?.firstVisible?.counts?.unexplained},
  'input-latency-tip': {unit: 'ms p95', worse: 'high', value: w => w.inputs?.matched > 0 ? w.inputs.responseMs?.p95 : null},
  'input-accounting': {unit: 'unexplained inputs', worse: 'high', value: w => (w.inputs?.response ?? w.inputs?.firstVisible ?? w.inputs)?.counts?.unexplained},
  'input-accounting-tip': {unit: 'unexplained inputs', worse: 'high', value: w => w.inputs?.counts?.unexplained},
  'stale-geometry': {unit: 'stale frames', worse: 'high', value: w => w.staleFrames}};
/** The `n` worst full 10 s windows for a gate, each with its phase: [{at (s), phase, value, unit, probe}]. */
function worstWindows(id, windows, n = 3, limits = SESSION_LIMITS) {
  const m = WINDOW_MEASURES[id];
  if (!m) return [];
  return (windows ?? []).filter(w => !w.partial && w.seconds >= limits.minWindowSeconds && Number.isFinite(m.value(w)))
    .sort((a, b) => m.worse === 'low' ? m.value(a) - m.value(b) : m.value(b) - m.value(a)).slice(0, n)
    .map(w => ({at: Math.round(w.start / 1000), phase: w.phase ?? '-', value: Math.round(m.value(w) * 100) / 100, unit: m.unit, probe: !!w.probe}));
}
/** The verdict on one deeper stroke (G4b), from what the harness read: the cue at the end of the advance and the engine's own removal counters. A cut at
 * the depth of the existing cavity removes almost nothing, so a stroke counts only when it reached touching at the floor and the engine then reported
 * removal; the counters are the engine's inputEffects rows, never the drawn frame. */
function judgeDeepCut({reach, subSamples = 0, cells = 0}) {
  if (!reach || !(reach.state === 'touching' || reach.state === 'inside' || reach.state === 'contact-limit')) return {ok: false, reason: 'the advance did not reach touching at the cavity floor'};
  if (!(subSamples > 0 || cells > 0)) return {ok: false, reason: 'the engine reported no removal for the deeper cut'};
  return {ok: true, reason: null};
}
/** --target, steering by hand: the next line of the handle to try, of `lines` ({right, up, clear, side}: degrees of lean, mm free along the shaft in the picture, side of the retractor). Free is what has the first
 * of `clearMm` that any line has. First the line that last arrived with the retractor in, or out, as it is now (`kept`, `mate`); else the free one nearest to the present lean, 15 degrees or more from those asked for
 * and on another side of the retractor than those tried; else the line that arrived in the other case. No line when none is left. `free`: how many lines are free. */
function nextLine(lines, {from, mate, kept = {}, asked = [], tried = [], clearMm}) {
  const free = clearMm.map(mm => lines.filter(line => line.clear >= mm)).find(rows => rows.length) ?? [], apart = (a, b) => Math.hypot(a.right - b.right, a.up - b.up);
  const by = goal => (a, b) => apart(a, goal) - apart(b, goal), near = goal => goal && free.filter(line => apart(line, goal) <= 5 && !asked.includes(line)).sort(by(goal))[0];
  const other = line => asked.every(row => apart(line, row) >= 15) && tried.every(row => apart(line, row) >= 15 && (!mate || line.side !== row.side));
  return {line: !asked.length && near(kept[mate ? 'in' : 'out']) || (free.filter(other).sort(by(from))[0] ?? near(kept[mate ? 'out' : 'in']) ?? null), free: free.length};
}
/** --operation: the next place to point the cutter at, from a square grid of picks over the working view as `surfaceGrid` reads it (`rows`: [distance, class, point] or null; class 1 a cut face, 0 uncut soft tissue, -1 a
 * vessel, dura, bone or flap). A place counts where it and the eight picks round it show soft tissue, no -1 pick lies within 1.5 mm of the line the cutter's shaft (radius 1 mm, along `axis`) takes to it, and it is 1.5 mm
 * or more from every place `refused`; with `cutOnly` it must be a cut face. Of these the one nearest to `near` in the picture, or null. `inSight`: how many there are. */
function nextPlace({rows, stepMm, px}, {near, refused = [], axis, cutOnly = false}) {
  const wide = Math.sqrt(rows.length), mm = (a, b) => Math.hypot(a.x - b.x, a.y - b.y) * stepMm / (px(1).x - px(0).x), inner = n => n % wide % (wide - 1) && n >= wide && n < rows.length - wide;
  const onShaft = at => rows.some(row => row?.[1] === -1 && (d => { const along = d.reduce((s, v, i) => s + v * axis[i], 0); return along > 0 && norm(add(d, axis, -along)) < 1.5; })(sub(at, row[2])));
  const seen = rows.map((row, n) => ({n, ...px(n)})).filter(({n, x, y}) => inner(n) && (cutOnly ? rows[n]?.[1] === 1 : rows[n]?.[1] >= 0)
    && [-1, 0, 1].every(j => [-1, 0, 1].every(i => rows[n + j * wide + i]?.[1] >= 0)) && refused.every(at => mm(at, {x, y}) >= 1.5) && !onShaft(rows[n][2]));
  const best = seen.sort((a, b) => mm(a, near) - mm(b, near))[0];
  return {place: best ? {x: best.x, y: best.y} : null, fromFirstMm: best ? mm(best, near) : null, inSight: seen.length};
}
/** --target: the pixel of a BGRA bitmap in the moss green of a cut tumour face that is nearest to [cx, cy], at most a quarter of `reach` from it and with green on all four sides where there is such a one, or null;
 * `count`: the green pixels within `reach`. */
function nearestGreen(bits, width, height, [cx, cy], reach) {
  const seen = [], green = (x, y) => { const n = 4 * (y * width + x), [b, g, r] = [bits[n], bits[n + 1], bits[n + 2]]; return g > 25 && g > .88 * r && b < .75 * g; }, far = at => Math.hypot(at[0] - cx, at[1] - cy);
  for (let y = Math.max(3, cy - reach); y <= Math.min(height - 4, cy + reach); y++) for (let x = cx - reach; x <= cx + reach; x++) if (green(x, y)) seen.push([x, y, [[-3, 0], [3, 0], [0, -3], [0, 3]].every(([i, j]) => green(x + i, y + j))]);
  const close = seen.filter(at => far(at) <= reach / 4), inside = close.filter(at => at[2]), best = (inside.length ? inside : close).sort((a, b) => far(a) - far(b))[0];
  return {best: best?.slice(0, 2) ?? null, count: seen.length};
}
/** Short names and targets for the status page (the full words stay in `gates`). */
const GATE_SHORT = {
  programme: ['Programme', 'every step, Resets, leave/return, full duration'],
  'simulation-rate': ['Simulation rate', '≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s)'],
  backlog: ['Backlog', 'owed ticks not growing'],
  frames: ['Frames', '≥ 30 fenced fps (session and worst 10 s)'],
  'input-latency': ['Input to first visible', 'p95 < 100 ms, ≥ 20 matched'],
  'input-latency-tip': ['Input to tip in view (A3)', 'p95 < 100 ms, ≥ 20 matched'],
  'input-accounting': ['Input accounting', 'no lost, no unexplained'],
  'input-accounting-tip': ['Input accounting, tip in view (A3)', 'no lost, no unexplained'],
  'stale-geometry': ['Stale geometry', 'zero frames'],
  memory: ['Memory', 'physical footprint per process, lowest point of each 30 s: ≤ 10 MiB/min, ≥ 120 s'],
  'persistence-removal': ['Removal kept at A', 'count and cells not fewer'],
  'persistence-hold': ['Hold kept', 'same hold cells'],
  'persistence-liquid': ['Liquid ledger', 'present at both ends'],
  'persistence-growth': ['Cut adds removal', 'count grows'],
  'persistence-reset': ['Reset', 'baseline state, no removal, no holds, clock < 6 s']};
/** The compact gate table of one size, for the status page: gate, target, measured, PASS/FAIL/NOT MEASURED, and under it the three worst 10 s windows
 * (with their phase) of every FAIL. `withoutProbe` (the gates recomputed without the windows of the persistence views) adds one column. */
function sessionGateTable(gates, windows, {size = '', withoutProbe = null} = {}) {
  const cell = v => String(v ?? '').replace(/\|/g, '/').replace(/\s+/g, ' ').trim();
  const other = new Map((withoutProbe ?? []).map(r => [r.id, r]));
  const lines = [`${size ? `**${size}**\n\n` : ''}| Gate | Target | Measured | Result |${withoutProbe ? ' Without the view windows |' : ''}`, `|---|---|---|---|${withoutProbe ? '---|' : ''}`];
  const name = r => (GATE_SHORT[r.id] ?? [r.gate, r.target])[0], target = r => (GATE_SHORT[r.id] ?? [r.gate, r.target])[1];
  for (const r of gates) lines.push(`| ${cell(name(r))} | ${cell(target(r))} | ${cell(r.measured)} | ${r.status} |${withoutProbe ? ` ${other.get(r.id)?.status ?? '-'} |` : ''}`);
  for (const r of gates.filter(r => r.status === 'FAIL')) {
    const worst = worstWindows(r.id, windows);
    lines.push('', `FAIL ${cell(name(r))}: ` + (worst.length ? 'worst 10 s windows ' + worst.map(w => `@${w.at} s (${w.phase}${w.probe ? ', view' : ''}) ${w.value} ${w.unit}`).join('; ')
      : WINDOW_MEASURES[r.id] ? 'no full window measured it' : 'not a per-window measure'));
  }
  return lines.join('\n');
}

module.exports = {judgeDeepCut, nextLine, nextPlace, nearestGreen, worstWindows, sessionGateTable, SESSION_PACE, strokeSeconds, deepStrokeSeconds, cycleEstimateS, SESSION_STEPS, SESSION_PHASES, SESSION_LIMITS, sandboxCycle, sandboxProgramme, resetPlan, resetsDue, evaluatePersistence, combinePersistence,
  evaluateSessionGates, sessionGateText, GATES, MAX_GESTURE_S, WINDOW_MS, REQUIRED, random, shaft, eulerXYZDegrees, helperCandidates, requiredSegments, unionMs, regress,
  memoryBreakdown, deriveTargets, scenarioPlan, gestureSchedule,
  staleGeometry, drawnPoses, memorySlopes, lateralLatency, sessionInputs, sessionMetrics, evaluateGates, gateText, strictP95};
