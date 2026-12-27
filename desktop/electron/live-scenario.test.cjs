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

test('the picture advances with the ticks it draws, and only a pose that had come makes a long interval a stall', () => {
  const poses = [[0, 0, 1], [25, 0, 2], [50, 0, 3], [400, 0, 4], [900, 1, 1]];
  const row = s.drawnPoses([[10, 0, 1, 1], [40, 0, 1, 1], [200, 0, 3, 2], [420, 0, 4, 2], [910, 1, 1, 1]], poses, [[0, 1000]]);
  assert.deepEqual([row.intervals, row.over100, row.stalls], [2, 2, 1], 'a repeat is not an advance, nor is a new episode');
  assert.deepEqual(row.long.map(x => [x.ms, x.waitedMs]), [[190, 175], [220, 20]]);
  assert.equal(s.drawnPoses([[10, 0, 1, 1], [40, 0, 2, 1]], poses, [[20, 50]]).intervals, 0, 'an interval counts only inside its range');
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

// ---- Free Sandbox session: programme, persistence rows and gates ----

test('the session programme is deterministic per seed and stays inside its ranges', () => {
  const a = JSON.stringify(s.sandboxProgramme(7, 6)), b = JSON.stringify(s.sandboxProgramme(7, 6));
  assert.equal(a, b);
  assert.notEqual(a, JSON.stringify(s.sandboxProgramme(8, 6)));
  assert.notEqual(JSON.stringify(s.sandboxCycle(7, 0)), JSON.stringify(s.sandboxCycle(7, 1)));
  for (const cycle of s.sandboxProgramme(11, 12)) {
    assert(cycle.idleS >= 3 && cycle.idleS <= 5);
    assert.equal(cycle.siteA.length, 1);
    assert.equal(cycle.siteB.strokes.length, 1);
    assert(cycle.siteB.distanceMm >= 6 && cycle.siteB.distanceMm <= 10);
    assert.deepEqual(cycle.hold.tools, ['brain_retractor', 'frazier_suction']);
    for (const stroke of [...cycle.siteA, ...cycle.siteB.strokes]) {
      assert(stroke.azimuthDeg >= 0 && stroke.azimuthDeg <= 359);
      assert(stroke.advanceMs > 0 && stroke.dwellMs > 0 && stroke.backMs > 0);
    }
    // The cuts at a cavity that already exists go deeper: to touching at its floor, then a further 1 to 2 mm.
    for (const deep of [cycle.holdCut, cycle.revisit]) {
      assert(deep.deepenMm >= 1 && deep.deepenMm <= 2 && deep.deepenMs >= 1800 && deep.approachMs >= 5000 && deep.nudgePx <= 12);
    }
  }
  // Seeds vary the strokes: not every cycle of one seed has the same first stroke.
  assert(new Set(s.sandboxProgramme(3, 8).map(c => c.siteA[0].azimuthDeg)).size > 3);
});

test('the Reset plan: two in a row at about 45 % and one more at about 85 %; a session under 180 s has one at 60 %', () => {
  assert.deepEqual(s.resetPlan(300), [0.45, 0.45, 0.85]);
  assert.deepEqual(s.resetPlan(180), [0.45, 0.45, 0.85]);
  assert.deepEqual(s.resetPlan(179), [0.6]);
  assert.deepEqual(s.resetPlan(120), [0.6]);
});

test('Resets come due as the session passes their time, and the two at 45 % are due together', () => {
  assert.equal(s.resetsDue(300, 134, 0), 0);
  assert.equal(s.resetsDue(300, 135, 0), 2, 'both of the pair');
  assert.equal(s.resetsDue(300, 135, 1), 1);
  assert.equal(s.resetsDue(300, 254, 2), 0);
  assert.equal(s.resetsDue(300, 255, 2), 1);
  assert.equal(s.resetsDue(300, 400, 3), 0, 'never more than planned');
  assert.equal(s.resetsDue(120, 71, 0), 0);
  assert.equal(s.resetsDue(120, 72, 0), 1);
  assert.equal(s.resetsDue(120, 119, 1), 0);
});

const view = (o = {}) => ({removed: [1, 2, 3], removedSubSamples: 30, holds: {left: [7, 8]}, fluidMm3: 1.5, clockS: 0, stateId: 'x', ...o});

test('persistence: the removal, the hold and the liquid at A survive a visit to B, and cutting again adds to them', () => {
  const rows = s.evaluatePersistence({leave: view(), back: view({removed: [1, 2, 3, 4], removedSubSamples: 31}), after: view({removed: [1, 2, 3, 4, 5], removedSubSamples: 50})});
  const status = id => rows.find(r => r.id === id).status;
  assert.equal(status('persistence-removal'), 'PASS');
  assert.equal(status('persistence-hold'), 'PASS');
  assert.equal(status('persistence-liquid'), 'PASS');
  assert.equal(status('persistence-growth'), 'PASS');
  assert.equal(status('persistence-reset'), 'NOT MEASURED');
});

test('persistence: a smaller count, a different cell set, a lost hold or no growth fail; nothing to compare is not measured', () => {
  const lostCell = s.evaluatePersistence({leave: view(), back: view({removed: [1, 2, 9]})});
  assert.equal(lostCell.find(r => r.id === 'persistence-removal').status, 'FAIL');
  const fewer = s.evaluatePersistence({leave: view(), back: view({removedSubSamples: 29, removed: [1, 2, 3]})});
  assert.equal(fewer.find(r => r.id === 'persistence-removal').status, 'FAIL');
  const holdLost = s.evaluatePersistence({leave: view(), back: view({holds: {left: []}})});
  assert.equal(holdLost.find(r => r.id === 'persistence-hold').status, 'FAIL');
  const noHold = s.evaluatePersistence({leave: view({holds: {}}), back: view({holds: {}})});
  assert.equal(noHold.find(r => r.id === 'persistence-hold').status, 'NOT MEASURED');
  const nothingRemoved = s.evaluatePersistence({leave: view({removed: [], removedSubSamples: 0}), back: view()});
  assert.equal(nothingRemoved.find(r => r.id === 'persistence-removal').status, 'NOT MEASURED');
  const dry = s.evaluatePersistence({leave: view({fluidMm3: 0}), back: view({fluidMm3: 0})});
  assert.equal(dry.find(r => r.id === 'persistence-liquid').status, 'NOT MEASURED');
  assert.match(dry.find(r => r.id === 'persistence-liquid').measured, /no liquid was held when A was left/);
  assert.equal(s.evaluatePersistence({leave: view(), back: view({fluidMm3: 0})}).find(r => r.id === 'persistence-liquid').status, 'FAIL');
  const flat = s.evaluatePersistence({back: view(), after: view()});
  assert.equal(flat.find(r => r.id === 'persistence-growth').status, 'FAIL');
  assert.equal(s.evaluatePersistence({}).every(r => r.status === 'NOT MEASURED'), true);
});

test('persistence: every Reset must restore the baseline state, zero removal, no holds and a clock at the start', () => {
  const baseline = view({removed: [], removedSubSamples: 0, holds: {}, fluidMm3: 0});
  const good = {name: 'reset 1', replyStateId: 'S', baselineStateId: 'S', clockS: .8, view: baseline};
  assert.equal(s.evaluatePersistence({baseline, resets: [good]}).find(r => r.id === 'persistence-reset').status, 'PASS');
  const row = reset => s.evaluatePersistence({baseline, resets: [good, reset]}).find(r => r.id === 'persistence-reset');
  assert.equal(row({...good, name: 'reset 2', replyStateId: 'T'}).status, 'FAIL');
  assert.equal(row({...good, name: 'reset 2', view: view({removed: [], removedSubSamples: 4, holds: {}})}).status, 'FAIL');
  assert.equal(row({...good, name: 'reset 2', view: view({removed: [9], removedSubSamples: 0, holds: {}})}).status, 'FAIL');
  assert.match(row({...good, name: 'reset 2', view: {...baseline, holds: {left: [1]}}}).measured, /a hold remains/);
  assert.equal(row({...good, name: 'reset 2', clockS: 30}).status, 'FAIL');
  assert.equal(s.evaluatePersistence({resets: [good]}).find(r => r.id === 'persistence-reset').status, 'NOT MEASURED');
});

test('persistence on the native world: a Reset must come back to the session\'s baseline snapshot digest, measured from the world', () => {
  const native = {digest: 'D1', baselineDigest: 'B'};
  const baseline = {...view({removed: [], removedSubSamples: 0, holds: {}, fluidMm3: 0}), native};
  const good = {name: 'reset 1', replyStateId: 'S', baselineStateId: 'S', clockS: .8, view: {...baseline, native: {digest: 'D9', baselineDigest: 'B'}}};
  const row = reset => s.evaluatePersistence({baseline, resets: [reset]}).find(r => r.id === 'persistence-reset');
  assert.equal(row(good).status, 'PASS');
  const wrong = row({...good, view: {...good.view, native: {digest: 'D9', baselineDigest: 'C'}}});
  assert.equal(wrong.status, 'FAIL');
  assert.match(wrong.measured, /native baseline digest C is not the session's B/);
  assert.equal(row({...good, view: {...good.view, native: null}}).status, 'FAIL', 'a native session whose Reset view carries no digest cannot pass');
});

test('persistence rows of several cycles combine: a failure anywhere fails, one pass with no failure passes', () => {
  const row = (status, measured = status) => ({id: 'p', gate: 'g', target: 't', status, measured});
  assert.equal(s.combinePersistence([[row('PASS')], [row('FAIL')]]).find(r => r.id === 'p').status, 'FAIL');
  assert.equal(s.combinePersistence([[row('PASS')], [row('NOT MEASURED')]]).find(r => r.id === 'p').status, 'PASS');
  assert.equal(s.combinePersistence([[row('NOT MEASURED')]]).find(r => r.id === 'p').status, 'NOT MEASURED');
});

const fullSteps = () => Object.fromEntries(s.SESSION_STEPS.map(step => [step.id, {attempted: true, ok: true, okCount: 1, count: 1, reasons: []}]));
const goodMetrics = (o = {}) => ({seconds: 10, ticksPerSecond: 40, simulatedOverWall: 1, fps: 45, fenced: 450, staleFrames: 0, owedTicks: {mean: .2, p95: .5, max: 1},
  inputs: {n: 30, matched: 30, responseMs: {p50: 40, p95: 80, max: 95}}, ...o});
const goodSession = (o = {}) => ({requestedS: 300, completed: true, error: null,
  programme: {steps: fullSteps(), holdKind: 'brain_retractor', resets: 2, resetsRequired: 2, leftAndReturned: true, revisit: true},
  total: goodMetrics({seconds: 300, fenced: 13500}), windows: [goodMetrics(), goodMetrics(), goodMetrics()], backlog: {growing: false, slopeTicksPerMin: 0, riseTicks: 0},
  memory: {spanS: 260, renderer: {slopeMiBPerMin: 1, startMiB: 500, endMiB: 505}, gpu: {slopeMiBPerMin: 0, startMiB: 300, endMiB: 300},
    main: {slopeMiBPerMin: 0, startMiB: 100, endMiB: 100}, sidecar: {slopeMiBPerMin: 2, startMiB: 1200, endMiB: 1210}},
  accounting: {n: 30, counts: {applied: 28, superseded: 1, cancelled: 0, refused: 0, 'no-effect-by-law': 1, unexplained: 0}, lost: 0, unexplained: 0},
  persistence: [{id: 'persistence-removal', gate: 'removal', target: 't', status: 'PASS', measured: 'ok'}], ...o});
const byId = (rows, id) => rows.find(r => r.id === id);

test('a complete, healthy session passes every measured gate', () => {
  const rows = s.evaluateSessionGates(goodSession());
  assert.deepEqual(rows.filter(r => r.status !== 'PASS').map(r => r.id), []);
  assert(rows.every(r => r.target && r.measured !== undefined));
  assert.equal(s.sessionGateText(rows).length, rows.length);
});

test('a measurement outside its bound fails the gate', () => {
  const fails = (id, o) => assert.equal(byId(s.evaluateSessionGates(goodSession(o)), id).status, 'FAIL', id);
  fails('simulation-rate', {total: goodMetrics({simulatedOverWall: .8})});
  fails('simulation-rate', {windows: [goodMetrics(), goodMetrics({ticksPerSecond: 30})]});
  fails('backlog', {backlog: {growing: true}});
  fails('frames', {total: goodMetrics({fps: 25})});
  fails('frames', {windows: [goodMetrics(), goodMetrics({fps: 12})]});
  fails('input-latency', {total: goodMetrics({inputs: {n: 30, matched: 30, responseMs: {p50: 40, p95: 140, max: 400}}})});
  fails('input-accounting', {accounting: {n: 30, counts: {unexplained: 1}, lost: 0, unexplained: 1}});
  fails('input-accounting', {accounting: {n: 30, counts: {refused: 1}, lost: 1, unexplained: 0}});
  fails('input-accounting', {accounting: {n: 30, counts: {applied: 30}, lost: 0, unexplained: 0, unexplainedCommands: 1}});
  fails('stale-geometry', {total: goodMetrics({staleFrames: 1})});
  fails('memory', {memory: {spanS: 260, renderer: {slopeMiBPerMin: 40, startMiB: 500, endMiB: 650}}});
});

test('a window too short to count does not decide the worst-window gates', () => {
  const rows = s.evaluateSessionGates(goodSession({windows: [goodMetrics(), goodMetrics({seconds: 1, fps: 2, ticksPerSecond: 3, partial: false}), goodMetrics({fps: 2, partial: true})]}));
  assert.equal(byId(rows, 'frames').status, 'PASS');
});

test('only the timed run of an operation decides a timing gate, not its verification or film run', () => {
  const timing = ['simulation-rate', 'backlog', 'frames', 'input-latency', 'memory'];
  const timed = s.evaluateSessionGates(goodSession({runKind: 'timed'}));
  for (const id of timing) assert.equal(byId(timed, id).status, 'PASS', id);
  for (const runKind of ['verification', 'film']) {
    const rows = s.evaluateSessionGates(goodSession({runKind}));
    for (const id of timing) assert.equal(byId(rows, id).status, 'NOT MEASURED', runKind + ' ' + id);
    assert.equal(byId(rows, 'programme').status, 'PASS');
    // A stale frame is a wrong picture in any run, not a timing.
    const stale = byId(s.evaluateSessionGates(goodSession({runKind, total: goodMetrics({staleFrames: 3})})), 'stale-geometry');
    assert.equal(stale.status, 'FAIL', runKind);
    assert.match(stale.measured, /^3 of /);
  }
});

test('a session that ends early, skips a step or lacks a Reset never passes by omission', () => {
  const early = s.evaluateSessionGates(goodSession({completed: false, error: 'The harness failed.'}));
  assert.equal(byId(early, 'programme').status, 'FAIL');
  for (const id of ['simulation-rate', 'backlog', 'frames', 'input-latency', 'input-accounting', 'stale-geometry', 'memory']) assert.notEqual(byId(early, id).status, 'PASS', id);
  const cut = goodSession();
  delete cut.programme.steps.g;
  const skipped = s.evaluateSessionGates(cut);
  assert.equal(byId(skipped, 'programme').status, 'NOT MEASURED');
  assert.match(byId(skipped, 'programme').note, /not reached: g/);
  assert.equal(byId(skipped, 'frames').status, 'NOT MEASURED');
  const noReset = s.evaluateSessionGates(goodSession({programme: {...goodSession().programme, resets: 1}}));
  assert.equal(byId(noReset, 'programme').status, 'NOT MEASURED');
  assert.equal(byId(noReset, 'memory').status, 'NOT MEASURED');
  const noLeave = s.evaluateSessionGates(goodSession({programme: {...goodSession().programme, leftAndReturned: false}}));
  assert.equal(byId(noLeave, 'programme').status, 'NOT MEASURED');
  const noRevisit = s.evaluateSessionGates(goodSession({programme: {...goodSession().programme, revisit: false}}));
  assert.equal(byId(noRevisit, 'programme').status, 'NOT MEASURED');
  // A failed step fails the programme row and the gates that rely on it are at most not measured.
  const noHold = goodSession();
  noHold.programme.steps.c = {attempted: true, ok: false, okCount: 0, count: 1, reasons: ['no hold formed']};
  const failedHold = s.evaluateSessionGates(noHold);
  assert.equal(byId(failedHold, 'programme').status, 'FAIL');
  assert.match(byId(failedHold, 'programme').note, /no hold formed/);
  assert.equal(byId(failedHold, 'simulation-rate').status, 'NOT MEASURED');
  // Nothing measured is not measured, never a pass.
  const empty = s.evaluateSessionGates(goodSession({total: {}, windows: [], backlog: {}, memory: {}, accounting: {n: 0, counts: {}, lost: 0, unexplained: 0}}));
  for (const id of ['simulation-rate', 'backlog', 'frames', 'input-latency', 'input-accounting', 'stale-geometry', 'memory']) assert.equal(byId(empty, id).status, 'NOT MEASURED', id);
  // A memory span under two minutes cannot show unbounded growth.
  assert.equal(byId(s.evaluateSessionGates(goodSession({memory: {spanS: 60, renderer: {slopeMiBPerMin: 1}}})), 'memory').status, 'NOT MEASURED');
  // Too few matched inputs cannot give a p95.
  assert.equal(byId(s.evaluateSessionGates(goodSession({total: goodMetrics({inputs: {n: 5, matched: 5, responseMs: {p95: 10}}})})), 'input-latency').status, 'NOT MEASURED');
});

test('pace: every seeded cycle a to j (with its tray changes, views, Reset and the first cycle\'s leave and return) is expected to fit in 150 s, so 300 s holds one full cycle and 600 s three', () => {
  assert.equal(s.SESSION_PACE.cycleWallS, 150);
  for (let seed = 1; seed <= 60; seed++) for (const cycle of s.sandboxProgramme(seed, 4)) {
    const e = s.cycleEstimateS(cycle, {first: cycle.index === 0});
    assert(e.totalS <= s.SESSION_PACE.cycleWallS, `seed ${seed} cycle ${cycle.index}: ${e.totalS} s (${e.scriptedS} scripted + ${e.fixedS} fixed)`);
    assert(e.scriptedS >= 25, 'coverage kept: the scripted work is not emptied');
  }
  // 300 s hold a full cycle and the cycles fit as many times as 600 s need
  const per = s.cycleEstimateS(s.sandboxCycle(20261203, 0), {first: true}).totalS;
  assert(300 / per >= 1 && 600 / per >= 3, `a cycle of ${per} s gives ${Math.floor(300 / per)} in 300 s and ${Math.floor(600 / per)} in 600 s`);
});

test('the programme names every step the Free session needs, with x (grasp and extract) as one of them', () => {
  assert.deepEqual(s.SESSION_STEPS.map(x => x.id), ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'x']);
});

test('the gate table prints one row per gate and, for each FAIL, its three worst 10 s windows with their phase', () => {
  const windows = [[0, 'idle', 40.1, 62, 0], [10, 'cut', 31.2, 48, 0], [20, 'exchange', 35.5, 25, 1], [30, 'cut', 39.9, 60, 0], [40, 'hold-cut', 22.0, 31, 0]].map(([start, phase, tps, fps, probe]) =>
    ({start: start * 1000, end: (start + 10) * 1000, seconds: 10, partial: false, phase, ticksPerSecond: tps, fps, probe, inputs: {matched: 3, responseMs: {p95: 50 + start}, counts: {unexplained: 0}}, staleFrames: 0, owedTicks: {mean: 1}}));
  windows.push({start: 50000, end: 52000, seconds: 2, partial: true, phase: 'cut', ticksPerSecond: 1, fps: 1});
  const gates = [{id: 'simulation-rate', gate: 'Simulation at least 1x', target: 'ticks/s ≥ 39.6', measured: 'session 36.1 ticks/s', status: 'FAIL'},
    {id: 'frames', gate: 'At least 30 frames per second', target: 'fps ≥ 30', measured: 'session 50 fps', status: 'PASS'},
    {id: 'memory', gate: 'No unbounded memory growth', target: '≤ 10 MiB/min', measured: 'no samples', status: 'NOT MEASURED'},
    {id: 'programme', gate: 'Programme', target: 'every step', measured: 'a✓ b✓', status: 'FAIL'}];
  const worst = s.worstWindows('simulation-rate', windows);
  assert.deepEqual(worst.map(w => [w.at, w.phase, w.value]), [[40, 'hold-cut', 22], [10, 'cut', 31.2], [20, 'exchange', 35.5]], 'the three lowest full windows, the partial one left out');
  assert.equal(worst[2].probe, true);
  const table = s.sessionGateTable(gates, windows, {size: '1440 × 900'});
  const rows = table.split('\n').filter(l => l.startsWith('| ') && !l.startsWith('| Gate'));
  assert.equal(rows.length, 4);
  assert.match(rows[0], /Programme|Simulation rate \| ≥ 39.6 ticks\/s/);
  assert.match(rows[0], /^\| Simulation rate \| ≥ 39.6 ticks\/s, ≥ 0.99× \(session and every 10 s\) \| session 36.1 ticks\/s \| FAIL \|/);
  assert.match(rows[2], /NOT MEASURED \|$/);
  assert.match(table, /FAIL Simulation rate: worst 10 s windows @40 s \(hold-cut\) 22 ticks\/s; @10 s \(cut\) 31.2 ticks\/s; @20 s \(exchange, view\) 35.5 ticks\/s/);
  assert.match(table, /FAIL Programme: not a per-window measure/);
  assert.doesNotMatch(table, /FAIL Frames/, 'a PASS has no window list');
  const wide = s.sessionGateTable(gates, windows, {withoutProbe: gates.map(g => ({...g, status: g.id === 'simulation-rate' ? 'PASS' : g.status}))});
  assert.match(wide, /Without the view windows/);assert.match(wide.split('\n')[2], /FAIL \| PASS \|$/);
});

test('a deeper cut is judged on touching at the floor and the engine\'s own removal counters', () => {
  assert.deepEqual(s.judgeDeepCut({reach: {state: 'touching'}, subSamples: 120, cells: 0}), {ok: true, reason: null});
  assert.deepEqual(s.judgeDeepCut({reach: {state: 'inside'}, subSamples: 0, cells: 3}), {ok: true, reason: null});
  assert.match(s.judgeDeepCut({reach: {state: 'above'}, subSamples: 50}).reason, /did not reach touching/);
  assert.match(s.judgeDeepCut({reach: {state: 'touching'}, subSamples: 0, cells: 0}).reason, /no removal/);
  assert.equal(s.judgeDeepCut({reach: null}).ok, false);
});

test('first engine response keeps the field, card and tip verdicts independent',()=>{
  const old={matched:25,responseMs:{p50:50,p95:610,max:900}};
  const inputs={...old,firstVisible:old,fieldOrCard:old,response:{matched:25,responseMs:{p50:35,p95:72,max:150}}};
  const gates=s.evaluateSessionGates(goodSession({total:goodMetrics({inputs})}));
  assert.equal(byId(gates,'input-latency').status,'PASS');
  for(const key of ['input-latency-field','input-latency-field-or-card','input-latency-tip'])
    assert.equal(byId(gates,key).status,'FAIL');
});

test('steering by hand: the next line is the one that arrived before, then another side; 0.75 mm free will do where nothing has 1.5', () => {
  const clearMm = [1.5, .75], from = {right: 28, up: 2};   // the lean the app's own way in gives the cutter
  // cross-lu-1, under the upright hold: the remembered line stopped 17 mm short, the one below the retractor arrived. The third row is made up: nearest to the present lean, but not free.
  const [above, below, tight] = [{right: 15, up: 2.5, clear: 1.9, side: 'above it'}, {right: 17.5, up: -15, clear: 1.6, side: 'below it'}, {right: 27.5, up: 2.5, clear: .8, side: 'right of it'}];
  const hold = {from, mate: true, kept: {in: {right: 14.9, up: 2.2}}, clearMm};
  assert.deepEqual(s.nextLine([above, below, tight], hold), {line: above, free: 2});
  assert.equal(s.nextLine([above, below, tight], {...hold, asked: [above], tried: [{right: 16.3, up: 2.2, side: 'above it'}]}).line, below);
  // cross-ul-2, under the leaned hold: no line had 1.5 mm, only the clearest was asked for, the handle did not reach it and nothing else was tried. The run kept only that line; `flown` is the line the other sessions
  // arrived on, with a clearance made up below it.
  const clearest = {right: -2.5, up: 25, clear: 1.05, side: 'above it'}, flown = {right: 15, up: 2.5, clear: .9, side: 'right of it'}, held = {from, mate: true, clearMm};
  assert.deepEqual(s.nextLine([clearest, flown], held), {line: flown, free: 2});
  assert.equal(s.nextLine([clearest, flown], {...held, asked: [clearest]}).line, flown, 'a line not reached leaves the others');
  assert.deepEqual(s.nextLine([{...clearest, clear: .7}], held), {line: null, free: 0});
});

test('the next place is the nearest workable tissue in the picture, away from every place refused', () => {
  // 11 x 11 picks a millimetre and 20 pixels apart round pixel [600, 500], on a flat face; the shaft comes straight down on it. `picture`: class by [right, up] in mm from the middle; made up, no case's.
  const grid = picture => ({stepMm: 1, px: n => ({x: 600 + 20 * (n % 11 - 5), y: 500 + 20 * (Math.floor(n / 11) - 5)}), rows: Array.from({length: 121}, (_, n) => {
    const right = n % 11 - 5, up = 5 - Math.floor(n / 11), [kind, z = 0] = [picture(right, up)].flat(); return kind === null ? null : [50 - z, kind, [right, up, z]]; })});
  const near = {x: 600, y: 500}, axis = [0, 0, -1], look = (picture, refused = [near], more = {}) => s.nextPlace(grid(picture), {near, refused, axis, ...more});
  const open = look(() => 0);
  assert.equal(open.fromFirstMm, 2, 'a neighbour nearer than 1.5 mm is the same place');
  assert.deepEqual(look(right => right <= 0 ? -1 : 0).place, {x: 640, y: 500}, 'a vessel to the left: 2 mm right, off its edge by more than the shaft is wide');
  assert.deepEqual(look((right, up) => up >= -1 ? -1 : 1).place, {x: 600, y: 560}, 'whichever side is open; a cut face counts too');
  const second = look(right => right <= 0 ? -1 : 0, [near, {x: 640, y: 500}]);
  assert.ok(Math.hypot(second.place.x - 640, second.place.y - 500) >= 30 && second.place.x >= 640, JSON.stringify(second));
  // A flap that hangs 3 mm nearer the eye than the tissue beside it stands in the shaft's way; the same edge 3 mm deeper does not, but its own picks are no tissue.
  assert.equal(look((right, up) => right === 4 ? [-1, 3] : right >= 2 ? 0 : null).place, null);
  assert.deepEqual(look(right => right === 5 ? [-1, -3] : right >= 1 ? 0 : null).place, {x: 640, y: 500});
  assert.deepEqual(look(() => -1), {place: null, fromFirstMm: null, inSight: 0});
  assert.equal(look(() => 0, [near], {cutOnly: true}).place, null, 'under the hold only a cut face');
  assert.equal(look(() => null).place, null, 'behind metal nothing is known');
});

test('the target is the green nearest to the first pixel, never another hole', () => {
  const picture = (...patches) => { const bits = Buffer.alloc(1050 * 720 * 4, 90); for (const [cx, cy, r] of patches) for (let y = cy - r; y <= cy + r; y++) for (let x = cx - r; x <= cx + r; x++) bits.set([30, 70, 70, 255], 4 * (y * 1050 + x)); return bits; };
  const look = (...patches) => s.nearestGreen(picture(...patches), 1050, 720, [600, 395], 60);   // about 20 pixels a mm; the places are the runs', the sizes of the patches made up
  assert.deepEqual(look([594, 395, 4]), {best: [595, 395], count: 81}, 'cross-lu-1, under the leaned hold: 0.3 mm to the left; the nearest pixel with green all round');
  // cmp-trial-leaned2: green 1.4 mm above the place was taken for it, and the next looks started from there.
  assert.deepEqual(look([597, 367, 2]), {best: null, count: 25});
  assert.deepEqual(look([597, 367, 2], [606, 395, 0]).best, [606, 395]);
});
