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

// ---- Free Sandbox session: programme, persistence rows and gates ----

test('the session programme is deterministic per seed and stays inside its ranges', () => {
  const a = JSON.stringify(s.sandboxProgramme(7, 6)), b = JSON.stringify(s.sandboxProgramme(7, 6));
  assert.equal(a, b);
  assert.notEqual(a, JSON.stringify(s.sandboxProgramme(8, 6)));
  assert.notEqual(JSON.stringify(s.sandboxCycle(7, 0)), JSON.stringify(s.sandboxCycle(7, 1)));
  for (const cycle of s.sandboxProgramme(11, 12)) {
    assert(cycle.idleS >= 8 && cycle.idleS <= 12);
    assert(cycle.siteA.length >= 3 && cycle.siteA.length <= 5);
    assert(cycle.siteB.distanceMm >= 6 && cycle.siteB.distanceMm <= 10);
    assert.deepEqual(cycle.hold.tools, ['brain_retractor', 'frazier_suction']);
    for (const stroke of [...cycle.siteA, ...cycle.holdCut, ...cycle.siteB.strokes, ...cycle.revisit]) {
      assert(stroke.azimuthDeg >= 0 && stroke.azimuthDeg <= 359);
      assert(stroke.advanceMs > 0 && stroke.dwellMs > 0 && stroke.backMs > 0);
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

test('a planned Reset that is 15 % of the duration late is taken at the next step boundary', () => {
  assert.equal(s.resetOverdue(300, 179, 0), false);
  assert.equal(s.resetOverdue(300, 180, 0), true);
  assert.equal(s.resetOverdue(300, 200, 3), false, 'none left to take');
  assert.equal(s.resetOverdue(120, 90, 0), true);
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
  fails('stale-geometry', {total: goodMetrics({staleFrames: 1})});
  fails('memory', {memory: {spanS: 260, renderer: {slopeMiBPerMin: 40, startMiB: 500, endMiB: 650}}});
});

test('a window too short to count does not decide the worst-window gates', () => {
  const rows = s.evaluateSessionGates(goodSession({windows: [goodMetrics(), goodMetrics({seconds: 1, fps: 2, ticksPerSecond: 3, partial: false}), goodMetrics({fps: 2, partial: true})]}));
  assert.equal(byId(rows, 'frames').status, 'PASS');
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
