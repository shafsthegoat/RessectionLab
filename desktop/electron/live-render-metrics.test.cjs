'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {classifyInputs, measureInputAdmission, summarizeLiveRender, trialSchedule, stats, summarizeMemory} = require('./live-render-metrics.cjs');

test('admission counts span episodes, expose missing episodes and fail a timed latency gate even without a match', () => {
  const end = (episodeId, acceptedBehind, refusedBehind) => ({episodeId, summary: {inputAdmissionRevision: 2,
    inputAdmission: {warnTicks: 4, refuseTicks: 40, acceptedBehind, refusedBehind}}});
  const session = {runKind: 'timed', ends: [end('first', 3, 2), end('second', 5, 0)],
    gates: [{id:'input-latency',status:'PASS'}, {id:'frames',status:'PASS'}],
    gatesWithoutProbe: [{id:'input-latency',status:'NOT MEASURED'}]};
  measureInputAdmission(session);
  measureInputAdmission(session);
  assert.equal(session.inputAdmission.acceptedBehind, 8);
  assert.equal(session.inputAdmission.refusedBehind, 2);
  assert.deepEqual(session.gates.map(g=>g.status), ['FAIL', 'PASS']);
  assert.equal(session.gatesWithoutProbe[0].status, 'FAIL');
  const partial = {ends: [end('first', 0, 0), {episodeId:'legacy'}], gates:[{id:'input-latency',status:'PASS'}]};
  measureInputAdmission(partial);
  assert.equal(partial.inputAdmission.complete, false);
  assert.equal(partial.gates[0].status, 'NOT MEASURED');
  const film = {runKind:'film', ends: session.ends, gates:[{id:'input-latency',status:'NOT MEASURED'}]};
  measureInputAdmission(film);
  assert.equal(film.gates[0].status, 'NOT MEASURED');
});

const key = (type, code, at) => ({type, code, at});
const slot = (z, active = false) => ({position: [0, 0, z], quaternion: [0, 0, 0, 1], active, inserted: true});

test('input changes are classified as press, reversal, stop, activation and release', () => {
  const rows = classifyInputs([key('keydown', 'Space', 0), key('keydown', 'KeyW', 10), key('keydown', 'KeyS', 300),
    key('keyup', 'KeyW', 301), key('keyup', 'KeyS', 500), key('keyup', 'Space', 600),
    {type: 'wheel', deltaY: -120, at: 1000}, {type: 'wheel', deltaY: -120, at: 1010}, {type: 'wheel', deltaY: 120, at: 1300}]);
  assert.deepEqual(rows.map(r => [r.kind, r.direction ?? null]), [['activation', null], ['press', 1], ['reversal', -1],
    ['stop', -1], ['release', null], ['press', 1], ['reversal', -1]]);
});

test('the summary separates render rate, delivery, visible change and input latency', () => {
  // Frames every 16 ms; the engine pose moves forward from frame 3 and the activation shows at frame 2.
  const frames = [], fences = [], gpu = [];
  for (let i = 0; i < 20; i++) {
    const z = i < 3 ? 0 : Math.min(1, (i - 2) * .1);
    const changed = i >= 3 && i <= 12 ? ['pose'] : i === 2 ? ['pose'] : [];
    frames.push({serial: i, at: 100 + 16 * i, cpuMs: 2, preview: false, stateId: 's' + Math.min(i, 12),
      engine: {changed, poseStateId: 's' + Math.min(i, 12), settledStateId: 's' + Math.min(i, 12), slots: {right: slot(z, i >= 2)}, removal: null}});
    fences.push({serial: i, at: 100 + 16 * i + 10, completed: true});
    gpu.push({serial: i, ms: i === 5 ? 20 : 5, completed: true});
  }
  const states = Array.from({length: 13}, (_, i) => ({stateId: 's' + i, quantum: i, receivedAt: 100 + 16 * i - 5, loopId: 'L', inputSeq: i >= 3 ? 2 : i >= 2 ? 1 : 0, status: 'accepted', operation: 'apply',
    startEpochMs: 60 + 16 * i, committedEpochMs: 90 + 16 * i, skippedBefore: 0, lagS: .1, changedFields: i === 6 ? ['cusaV4'] : []}));
  const loopInputs = [101.5, 140.5, 400.5].map((at, i) => ({loopId: 'L', seq: i + 1, at}));
  const trace = {frames, fences, gpu, publications: [], states, loopInputs, acks: [], ends: [], deferred: [],
    inputs: [key('keydown', 'Space', 101), key('keydown', 'KeyW', 140), key('keyup', 'KeyW', 400)], stalls: [{at: 200, ms: 12}], loaf: []};
  const summary = summarizeLiveRender(trace, {start: 90, end: 420, toRenderer: e => e});
  assert.equal(summary.continuousRender.frames, 20);
  assert.equal(summary.continuousRender.gpuMs.over16_7, 1);
  assert.equal(summary.continuousRender.mainThreadStalls.over8, 1);
  assert.equal(summary.stateDelivery.received, 13);
  assert.equal(summary.stateDelivery.shown, 13);
  assert(summary.visibleChange.byKind.pose > 0 && summary.visibleChange.byKind.geometry === 0);
  assert.equal(summary.visibleChange.geometrySettle.states, 1);
  const {byKind} = summary.inputToVisible;
  assert.equal(byKind.activation.measured, 1);
  assert.equal(byKind.activation.poseMs.median, 100 + 32 + 10 - 101);
  assert.equal(byKind.press.measured, 1);
  assert(byKind.press.poseMs.median > 0);
});

test('trial schedules are reproducible, phase randomised and independent of feedback', () => {
  const cycle = [['a', 'Space', true, [100, 200]], ['b', 'KeyW', true, [10, 20]]];
  const one = trialSchedule(3, cycle, 7), two = trialSchedule(3, cycle, 7), three = trialSchedule(3, cycle, 8);
  assert.deepEqual(one, two);
  assert.notDeepEqual(one, three);
  assert.equal(one.length, 6);
  assert(one.every((s, i) => i % 2 ? s.waitMs >= 10 && s.waitMs <= 20 : s.waitMs >= 100 && s.waitMs <= 200));
});

test('statistics and memory summaries', () => {
  assert.deepEqual(stats([5, 1, 3, 2, 4]), {n: 5, median: 3, p95: 5, max: 5});
  assert.deepEqual(summarizeMemory([{at: 0, renderer: 10, sidecar: 5}, {at: 1, renderer: 12, sidecar: 4}]),
    {rendererMiB: {start: 10, peak: 12, end: 12}, sidecarMiB: {start: 5, peak: 5, end: 4}});
});

// ---- Free Sandbox session aggregation ----
const m = require('./live-render-metrics.cjs');
const poseRows = (episode, from, count, hz = 40, lag = 0, start = 0) => Array.from({length: count}, (_, i) => ({at: from + i * 1000 / hz, episode, quantum: start + i + 1, simulatedS: (start + i) / hz, lagS: lag}));

test('ranges subtract and merge', () => {
  assert.deepEqual(m.mergeRanges([[5, 9], [0, 3], [2, 4]]), [[0, 4], [5, 9]]);
  assert.deepEqual(m.subtractRanges([[0, 10]], [[2, 3], [5, 7]]), [[0, 2], [3, 5], [7, 10]]);
  assert.deepEqual(m.subtractRanges([[0, 10]], [[-5, 20]]), []);
  assert.equal(m.rangesLength([[0, 2], [5, 6]]), 3);
});

test('a window counts the ticks between its first and last pose, frames in it and inputs by their time', () => {
  const poses = poseRows('a', 0, 400);              // 10 s at 40 Hz
  const fences = Array.from({length: 300}, (_, i) => i * 1000 / 30);
  const inputs = [{inputAt: 100, classification: 'applied', ms: 40}, {inputAt: 200, classification: 'applied', ms: 80}, {inputAt: 300, classification: 'unexplained', ms: null},
    {inputAt: 20000, classification: 'applied', ms: 999}];
  const row = m.sessionRangeMetrics({poses, fences, inputs, stale: [50, 60]}, [[0, 10000]]);
  assert.equal(row.ticksPerSecond, 40);
  assert.equal(row.simulatedOverWall, 1);
  assert.equal(row.fps, 30);
  assert.equal(row.staleFrames, 2);
  assert.equal(row.inputs.n, 3);
  assert.equal(row.inputs.counts.unexplained, 1);
  assert.equal(row.inputs.matched, 2);
  assert.equal(row.inputs.responseMs.p95, 80);
});

test('an excluded interval is not simulation time and an episode boundary is not a tick', () => {
  const poses = [...poseRows('a', 0, 200), ...poseRows('b', 8000, 200)];   // a runs 0-5 s, b starts at 8 s
  const row = m.sessionRangeMetrics({poses}, [[0, 14000]], [[5000, 8000]]);
  assert.equal(row.seconds, 11);
  assert.equal(row.ticksPerSecond, 40);
  const slow = m.sessionRangeMetrics({poses: poseRows('a', 0, 100, 20, 0.25)}, [[0, 5000]]);
  assert.equal(slow.ticksPerSecond, 20);
  assert.equal(slow.owedTicks.mean, 10);
  assert.equal(slow.owedTicks.max, 10);
});

test('the rate rows of the engine give tick milliseconds and the behind ticks of a window', () => {
  const rates = [{at: 500, tickMs: {p50: 5, p95: 9, max: 12}, behindTicks: 0}, {at: 1500, tickMs: {p50: 6, p95: 20, max: 40}, behindTicks: 3}, {at: 12000, tickMs: {p50: 99, p95: 99, max: 99}, behindTicks: 9}];
  const row = m.sessionRangeMetrics({rates}, [[0, 2000]]);
  assert.equal(row.tickMs.p50, 5);
  assert.equal(row.tickMs.max, 40);
  assert.equal(row.behindTicksMax, 3);
});

test('windows, phases and thirds partition the same records', () => {
  const data = {poses: poseRows('a', 0, 1200), fences: Array.from({length: 900}, (_, i) => i * 1000 / 30)};
  const windows = m.sessionWindows(data, 0, 30000, [], ([a]) => a < 5000 ? 'cut' : 'idle');
  assert.equal(windows.length, 3);
  assert.deepEqual(windows.map(w => w.phase), ['cut', 'idle', 'idle']);
  assert(windows.every(w => w.ticksPerSecond === 40 && w.fps === 30 && !w.partial));
  const partial = m.sessionWindows(data, 0, 24000, []);
  assert.equal(partial.at(-1).partial, true);
  const phases = m.sessionPhaseMetrics(data, [{phase: 'cut', start: 0, end: 5000}, {phase: 'cut', start: 10000, end: 15000}, {phase: 'idle', start: 20000, end: 25000}]);
  assert.equal(phases.cut.intervals, 2);
  assert.equal(phases.cut.seconds, 10);
  assert.equal(phases.idle.ticksPerSecond, 40);
  const thirds = m.sessionThirds(data, 0, 30000);
  assert.deepEqual(thirds.map(t => t.name), ['early', 'middle', 'late']);
  assert(thirds.every(t => t.seconds === 10 && t.ticksPerSecond === 40));
});

test('backlog grows only when the least-squares slope and the rise from the first to the last third are both large', () => {
  const window = (i, mean) => ({start: i * 10000, end: (i + 1) * 10000, partial: false, owedTicks: {n: 400, mean}});
  const flat = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, .3 + (i % 2) * .1)));
  assert.equal(flat.growing, false);
  const rising = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, i * 2)));
  assert.equal(rising.growing, true);
  assert(rising.slopeTicksPerMin > 1);
  const bounded = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, i < 6 ? 0 : 1.5)));   // a small step is not growth
  assert.equal(bounded.growing, false);
  assert.equal(m.backlogTrend([window(0, 1), window(1, 2)]).growing, null);
});

test('memory slope is the least-squares MiB per minute after the first 30 s', () => {
  const samples = Array.from({length: 40}, (_, i) => ({at: 1000 + i * 5000, renderer: 800 - (i < 6 ? 200 : 0) + (i >= 6 ? i * 5000 / 60000 * 10 : 0), gpu: 300, main: 100, sidecar: i < 2 ? 50 : 1000}));
  const slopes = m.memorySlopes(samples, 1000);
  assert.equal(slopes.gpu.slopeMiBPerMin, 0);
  assert(Math.abs(slopes.renderer.slopeMiBPerMin - 10) < .1, JSON.stringify(slopes.renderer));
  assert.equal(slopes.sidecar.slopeMiBPerMin, 0);                       // the early rise is left out
  assert(slopes.spanS > 150);
  assert.equal(m.memorySlopes(samples.slice(0, 3), 1000).renderer, null);
  assert.equal(m.leastSquares([[0, 1], [1, 3]]), null);
});

test('the low points of a collected heap show what it retains, not the climb between collections', () => {
  const at = i => 1000 + i * 5000;
  const saw = retained => Array.from({length: 54}, (_, i) => ({at: at(i), renderer: 1700 + (i % 5) * 60 + (i > 45 ? (i % 5) * 60 : 0) + retained * i * 5 / 60}));
  const slope = (rows, options) => m.memorySlopes(rows, 1000, options).renderer.slopeMiBPerMin;
  assert(slope(saw(0)) > 5);
  assert.equal(slope(saw(0), {lowPointMs: 30000}), 0);
  assert(Math.abs(slope(saw(25), {lowPointMs: 30000}) - 25) < 3);         // real retention still shows
  const climbing = {at: at(54), renderer: 2500};                         // the run ended just after a new window began
  assert.equal(slope([...saw(0), climbing], {lowPointMs: 30000}), 0);
});

test('frames at the reduced resolution of a moving view are counted apart from the working picture', () => {
  const fences = Array.from({length: 100}, (_, i) => i * 20), reduced = fences.slice(50, 80);
  const all = m.sessionRangeMetrics({fences, reduced}, [[0, 2000]]);
  assert.deepEqual([all.fps, all.reducedFrames, all.fullResolutionFps], [50, 30, 35]);
  assert.equal(m.sessionRangeMetrics({fences, reduced}, [[0, 1000]]).reducedFrames, 0);
  const unrecorded = m.sessionRangeMetrics({fences}, [[0, 2000]]);
  assert.deepEqual([unrecorded.reducedFrames, unrecorded.fullResolutionFps], [null, null], 'not recorded is not zero');
});
