'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {classifyInputs, summarizeLiveRender, trialSchedule, stats, summarizeMemory} = require('./live-render-metrics.cjs');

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
