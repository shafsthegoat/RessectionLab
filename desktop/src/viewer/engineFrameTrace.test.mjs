import test from 'node:test';
import assert from 'node:assert/strict';
import {EngineFrameTrace} from './engineFrameTrace.ts';

const slot = (z, active = false) => ({position: [0, 0, z], quaternion: [0, 0, 0, 1], active, inserted: true});

test('a frame record marks only engine changes that alter the drawn pose', () => {
  const trace = new EngineFrameTrace();
  trace.setPoses('a', {right: slot(0)});
  trace.setGeometryState('a', {subSamples: 0, cells: 1});
  assert.deepEqual(trace.take(true).changed, [], 'the first installed pose is a baseline, not a change');
  trace.setPoses('b', {right: slot(0)});
  assert.deepEqual(trace.take(true).changed, [], 'a new state with the same drawn pose is not a visible change');
  trace.setPoses('c', {right: slot(0, true)});
  trace.mark('geometry');
  trace.setGeometryState('c', {subSamples: 5, cells: 1});
  const record = trace.take(false);
  assert.deepEqual(record.changed, ['geometry', 'pose']);
  assert.equal(record.poseStateId, 'c');
  assert.equal(record.settledStateId, null, 'pending deferred layers leave the frame unsettled');
  assert.deepEqual(record.removal, {subSamples: 5, cells: 1});
  assert.deepEqual(trace.take(true), {changed: [], poseStateId: 'c', geometryStateId: 'c', settledStateId: 'c',
    slots: {right: slot(0, true)}, poseRevision: null, removal: {subSamples: 5, cells: 1}});
  trace.setPoses('c', {right: slot(1, true)}, 12);
  assert.equal(trace.take(true).poseRevision, 12, 'a streamed pose names its engine tick');
  trace.clear();
  assert.equal(trace.take(true).poseStateId, null);
});
