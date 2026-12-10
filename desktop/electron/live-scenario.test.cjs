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
