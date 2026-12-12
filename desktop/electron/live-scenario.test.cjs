'use strict';
// Scripted session plan, run-time targets and session metrics of the hidden harness (generated inputs only).
const assert = require('node:assert/strict');
const test = require('node:test');
const s = require('./live-scenario.cjs');

const down = [Math.SQRT1_2, 0, 0, Math.SQRT1_2]; // +90 deg about x: the shaft (+Z) points along -Y
const tools = {left: {instrument: 'frazier_suction', inserted: false, position: [0, 50, 0], quaternion: [0, 0, 0, 1]},
  right: {instrument: 'cusa', inserted: true, position: [10, 20, 30], quaternion: down}};
const targets = {hands: {left: {}, right: {}}, instruments: [{id: 'cusa', effect: 'aspirate'}, {id: 'frazier_suction', effect: 'suction'},
  {id: 'brain_retractor', effect: 'retract'}, {id: 'bipolar_forceps', effect: 'coagulate'}],
  pools: [{volumeMm3: 4, topRasMm: [11, 19, 30]}], bleeding: [{id: 'w', centroidRasMm: [9, 18, 31]}]};

test('targets come from the shown state and the seed; nothing case-specific is built in', () => {
  const t = s.deriveTargets({targets, tools}, {seed: 7});
  assert.equal(t.cutter, 'right'); assert.equal(t.helper, 'left');
  assert.deepEqual(t.siteA.position, [10, 20, 30]);
  assert(Math.abs(Math.hypot(...t.siteB.position.map((v, i) => v - t.siteA.position[i])) - 3) < 1e-9, 'site B is 3 mm from site A');
  assert(Math.abs(t.across.reduce((a, c, i) => a + c * t.axis[i], 0)) < 1e-12, 'site B lies across the shaft');
  assert.deepEqual(t.axis.map(v => +v.toFixed(12) || 0), [0, -1, 0]);
  assert.deepEqual(t.suction.position, [11, 19, 30]);
  assert.equal(t.hold.instrument, 'brain_retractor'); assert.equal(t.hold.operation, 'Hold tissue');
  assert.deepEqual(t.haemostasis, {instrument: 'bipolar_forceps', wound: {id: 'w', position: [9, 18, 31]}});
  assert.notDeepEqual(s.deriveTargets({targets, tools}, {seed: 8}).siteB, t.siteB, 'the seed chooses the direction');
  const bare = s.deriveTargets({targets: {hands: {}, instruments: [], pools: null, bleeding: null}, tools}, {seed: 7});
  assert.equal(bare.hold.instrument, null); assert.equal(bare.haemostasis.wound, null);
  assert.equal(bare.suction.source, 'site A (no pool shown)');
  const e = s.eulerXYZDegrees(down);
  assert.deepEqual(e.map(v => +v.toFixed(9) || 0), [90, 0, 0]);
});

test('the same session order at every length; live time scales with the duration', () => {
  const short = s.scenarioPlan(60), long = s.scenarioPlan(600);
  assert.deepEqual(short.map(r => r.name), long.map(r => r.name));
  for (const kind of ['approach', 'cut', 'sweep', 'withdraw', 'hold', 'release', 'suction', 'haemostasis'])
    assert(short.some(r => r.kind === kind), kind);
  assert.deepEqual(short.filter(r => r.kind === 'approach').map(r => r.site), ['siteA', 'siteB', 'siteA'], 'a second site and a revisit');
  const live = plan => plan.reduce((a, r) => a + (r.ms ?? 0), 0);
  assert(Math.abs(live(long) - 600000) < 1000 && Math.abs(live(short) - 60000) < 1000);
  const heldIndex = short.findIndex(r => r.name === 'cut-b-held');
  assert(short.findIndex(r => r.kind === 'hold') < heldIndex && heldIndex < short.findIndex(r => r.kind === 'release'),
    'the other hand cuts while the hold is retained');
});

test('a long gesture is split into bounded presses and every key that goes down comes up', () => {
  const steps = s.gestureSchedule(40000, {act: true, seed: 3});
  const acts = steps.filter(r => r.code === 'Space' && r.down && r.name.startsWith('act')).length;
  assert.equal(acts, Math.ceil(40 / s.MAX_GESTURE_S));
  const held = new Set();
  let partMs = 0, longest = 0;
  for (const r of steps) {
    partMs += r.waitMs;
    if (r.name.startsWith('rest')) { longest = Math.max(longest, partMs); partMs = 0; }
    if (!r.code) continue;
    if (r.down) held.add(r.code); else held.delete(r.code);
  }
  assert.equal(held.size, 0);
  assert(longest < s.MAX_GESTURE_S * 1000 + 2500, 'each press stays near the gesture bound');
  for (const kind of ['advance', 'reverse', 'lateral', 'release-']) assert(steps.some(r => r.name.startsWith(kind)), kind);
  assert.deepEqual(s.gestureSchedule(5000, {act: true, seed: 3}), s.gestureSchedule(5000, {act: true, seed: 3}));
  assert(!s.gestureSchedule(5000, {act: false, seed: 3}).some(r => r.code === 'Space'));
});

test('shown geometry age is the time a newer committed geometry was not yet drawn', () => {
  const trace = {fences: [{serial: 1, at: 100, completed: true}, {serial: 2, at: 300, completed: true}, {serial: 3, at: 500, completed: true}],
    states: [{stateId: 'a', committedEpochMs: 1050, changedFields: ['cusaV4'], status: 'accepted'},
      {stateId: 'b', committedEpochMs: 1200, changedFields: ['cusaV4'], status: 'accepted'},
      {stateId: 'c', committedEpochMs: 1250, changedFields: ['slots'], status: 'accepted'}],
    frames: [{serial: 1, engine: {settledStateId: 'a'}}, {serial: 2, engine: {settledStateId: 'a'}}, {serial: 3, engine: {settledStateId: 'b'}}]};
  assert.deepEqual(s.staleGeometry(trace, at => at - 1000).map(r => r.ageMs), [0, 100, 0], 'a pose-only state is not geometry');
});

test('gates: a stall or an unmatched input is never averaged away', () => {
  assert.equal(s.strictP95([10, 20, 30], 0), 30);
  assert.equal(s.strictP95(Array(19).fill(10), 1), 10, 'one unmatched in twenty is the 5% tail');
  assert.equal(s.strictP95(Array(18).fill(10), 2), 'unbounded');
  const window = (o = {}) => ({seconds: 10, loopSeconds: 10, worldTicksPerLoopSecond: 45, simulatedPerLoopSecond: 1.1, fps: 60, inputs: 5,
    strictP95Ms: 50, ...o});
  const metrics = windows => ({session: window({worldTicksPerLoopSecond: 44, simulatedPerLoopSecond: 1.1, fps: 61, strictP95Ms: 60}), windows,
    inputToVisible: {unmatched: [], rows: [1, 2]}});
  assert(s.evaluateGates(metrics([window(), window()])).every(r => r.met));
  const stalled = s.evaluateGates(metrics([window(), window({worldTicksPerLoopSecond: 12, fps: 20, strictP95Ms: 'unbounded'})]));
  assert.deepEqual(stalled.map(r => r.met), [false, true, false, false]);
  assert.equal(stalled[3].worstWindow, 'unbounded');
  assert.match(s.gateText(stalled)[0], /^UNMET world ticks/);
});

test('memory slope per process in MiB per minute', () => {
  const samples = [0, 1, 2, 3].map(m => ({at: m * 60000, renderer: 100 + 5 * m, sidecar: 500}));
  const slopes = s.memorySlopes(samples);
  assert.equal(slopes.renderer.slopeMiBPerMinute, 5); assert.equal(slopes.sidecar.slopeMiBPerMinute, 0);
  assert.equal(slopes.renderer.peakMiB, 115);
});

test('session rates use the increments of the cumulative quantum counters', () => {
  const loops = [{requestId: 'l1', started: 0, received: 10000, quanta: [
    {quantum: 1, startEpochMs: 1000, worldTicks: 4, simulatedS: .1}, {quantum: 0, startEpochMs: 0, worldTicks: 4, simulatedS: .1},
    {quantum: 2, startEpochMs: 2000, worldTicks: 8, simulatedS: .2}]}];
  const trace = {fences: [], states: [], frames: [], inputs: [], loopInputs: [], ends: []};
  const m = s.sessionMetrics({trace, loops, toRenderer: x => x, memory: [], commits: [], gestures: [], start: 0, end: 10000});
  assert.equal(m.session.worldTicks, 8);
  assert.equal(m.session.worldTicksPerLoopSecond, .8);
  assert.equal(m.session.simulatedPerLoopSecond, .02);
});

test('a cut works forward to its net advance budget, then dithers; a sweep does not advance', () => {
  const held = (steps, code) => {
    let total = 0;
    steps.forEach((r, i) => { if (r.code === code && r.down) { const up = steps.slice(i + 1).find(x => x.code === code && !x.down); total += up.waitMs; } });
    return total;
  };
  const steps = s.gestureSchedule(14000, {act: true, seed: 5});
  const net = (held(steps, 'KeyW') - held(steps, 'KeyS')) * 5 / 1000;
  assert(net > 3 && net < 5, `net commanded advance ${net} mm`);
  assert(held(steps, 'KeyW') > held(steps, 'KeyS'));
  const sweep = s.gestureSchedule(5000, {act: false, seed: 5});
  assert(Math.abs(held(sweep, 'KeyW') - held(sweep, 'KeyS')) < 1000);
});

test('second-hand entries diverge from the first shaft outward and never cross it outside the field', () => {
  const cutter = {position: [10, 20, 30], quaternion: down};
  const rows = s.helperCandidates(cutter, {worked: [10, 21, 30], seed: 3});
  assert.equal(rows.length, 24);
  const a = s.shaft(down);
  for (const row of rows) {
    const axis = s.shaft(row.quaternion);
    assert(axis.every((v, i) => Math.abs(v - row.axis[i]) < 1e-9), 'the quaternion carries the tilted shaft');
    assert(Math.abs(Math.acos(axis.reduce((x, v, i) => x + v * a[i], 0)) * 180 / Math.PI - row.tiltDeg) < 1e-6);
    // Distance between the shafts grows outward (away from the tips, against the inward axis).
    const sep = d => { const p = row.position.map((v, i) => v - axis[i] * d), q = [10, 21, 30].map((v, i) => v - a[i] * d);
      const r = p.map((v, i) => v - q[i]); const along = r.reduce((x, v, i) => x + v * a[i], 0); return Math.hypot(...r.map((v, i) => v - along * a[i])); };
    assert(sep(50) > sep(10) && sep(10) >= sep(0) - 1e-9, `${row.tiltDeg}/${row.azimuthDeg}`);
  }
  assert.deepEqual(rows.slice(0, 6).map(r => r.tiltDeg), Array(6).fill(20), 'small tilts are tried first');
  assert.deepEqual(s.helperCandidates(cutter, {site: [1, 2, 3]})[0].position, [1, 2, 3]);
});

test('every required segment is either exercised with evidence or reported with its reason', () => {
  const sc = {segments: [{name: 'withdraw-a', result: 'accepted'}, {name: 'approach-a-revisit', result: 'accepted'}, {name: 'approach-b', result: 'accepted'},
    {name: 'hold', skipped: 'every entry refused: TOOL_COLLISION:right'}, {name: 'bleed', bleeding: '1 open wound'},
    {name: 'suction', suctionedMm3: 2.5}, {name: 'haemostasis', skipped: 'no coagulating instrument'}],
  gestures: [{name: 'cut-a-revisit', loops: [1]}, {name: 'cut-b', loops: [1], irrigate: true}]};
  const rows = s.requiredSegments(sc);
  assert.deepEqual(rows.map(r => r.id), s.REQUIRED.map(([id]) => id));
  for (const r of rows) assert(r.exercised ? r.evidence : r.reason, r.id);
  const by = Object.fromEntries(rows.map(r => [r.id, r]));
  assert.equal(by['retained-hold-other-hand-active'].reason, 'every entry refused: TOOL_COLLISION:right');
  assert(by['frazier-suction-of-pooled-liquid'].exercised && by['withdrawal-and-revisit'].exercised && by.irrigation.exercised);
  assert.equal(by['haemostasis-after-bleed'].exercised, false);
});

test('clock coverage, loop gaps and the memory breakdown', () => {
  assert.equal(s.unionMs([[0, 10], [5, 20], [30, 40]]), 30);
  assert.equal(s.unionMs([[0, 10]], 5, 8), 3);
  const loops = [{requestId: 'a', started: 1000, received: 3000, quanta: [{quantum: 0, startEpochMs: 1100, worldTicks: 40, simulatedS: 1}]},
    {requestId: 'b', started: 3500, received: 5000, quanta: [{quantum: 0, startEpochMs: 3600, worldTicks: 20, simulatedS: .5}]}];
  const trace = {fences: [], states: [], frames: [], inputs: [], loopInputs: [], ends: []};
  const counters = [0, 1, 2, 3, 4].map(i => ({at: i * 2500, position: i * 10, historyLength: i * 10, loops: i, quanta: i * 5, shownStates: i * 4, commits: 0}));
  const memory = [0, 1, 2, 3, 4].map(i => ({at: i * 2500, sidecar: 400 + i * 8}));
  const m = s.sessionMetrics({trace, loops, toRenderer: x => x, memory, counters, commits: [{kind: 'move', startedRenderer: 6000, receivedRenderer: 7000}],
    gestures: [{name: 'g', start: 900, end: 5100}], start: 0, end: 10000, clock: {startS: 10, endS: 12, idleProbe: {advancedS: 0}}});
  assert.deepEqual(m.loopChaining.gapsMs.median, 500);
  assert.equal(m.clock.simulatedSeconds, 2);
  assert.equal(m.clock.liveLoopSimulatedSeconds, 1.5);
  assert.equal(m.clock.committedActionSimulatedSeconds, .5);
  assert.equal(m.clock.wallFractionWithLoopRunning, .35);
  assert.equal(m.clock.wallFractionClockCanAdvance, .45);
  assert.equal(m.memoryBreakdown.against.quanta.MiBPerUnit, 1.6);
  assert.equal(m.memoryBreakdown.against.quanta.r, 1);
  assert.equal(m.memoryBreakdown.windows[0].sidecarDeltaMiB, 32);
  assert.equal(m.memoryBreakdown.windows[0].quantaDelta, 20);
});

test('windows with a capture are reported but do not decide a gate', () => {
  const w = (o = {}) => ({seconds: 10, loopSeconds: 10, worldTicksPerLoopSecond: 45, simulatedPerLoopSecond: 1.1, fps: 60, inputs: 5, strictP95Ms: 50, ...o});
  const metrics = {session: w(), windows: [w(), w({fps: 5, capture: true})], inputToVisible: {unmatched: [], rows: []}};
  assert(s.evaluateGates(metrics).every(r => r.met));
});
