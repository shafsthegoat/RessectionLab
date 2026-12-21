import assert from 'node:assert/strict';
import test from 'node:test';
import {announceHandInput,endsInspectionCommand,endsInspectionKey,HAND_INPUT_EVENT} from './inspectionExit.ts';
import {EpisodeGoalSender} from '../surgical-episode.ts';

test('R2: every hand key ends a cut inspection; camera, pause, mode, Inspect, hand switch and tray keys do not', () => {
  for (const code of ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'KeyW', 'KeyS', 'KeyQ', 'KeyE', 'Space', 'KeyG', 'KeyX', 'KeyF', 'KeyL'])
    assert.equal(endsInspectionKey({code}), true, code);
  for (const code of ['KeyI', 'KeyP', 'KeyK', 'KeyM', 'Tab', 'BracketLeft', 'BracketRight', 'Escape', 'KeyA', 'KeyD', 'ShiftLeft'])
    assert.equal(endsInspectionKey({code}), false, code);
  // A shortcut with a modifier, or typing into a field, is not hand input.
  assert.equal(endsInspectionKey({code: 'KeyW', metaKey: true}), false);
  assert.equal(endsInspectionKey({code: 'KeyW', ctrlKey: true}), false);
  assert.equal(endsInspectionKey({code: 'Space', target: {tagName: 'input'}}), false);
  assert.equal(endsInspectionKey({code: 'KeyG', target: {isContentEditable: true}}), false);
  // A held key's repeats still mean the hand is moving.
  assert.equal(endsInspectionKey({code: 'KeyW', repeat: true}), true);
});

test('R2: the goal sender announces each hand goal and release, and nothing else it posts', () => {
  assert.equal(endsInspectionCommand('setGoal'), true);
  assert.equal(endsInspectionCommand('cancelGoal'), true);
  for (const command of ['episodeAck', 'pauseEpisode', 'resumeEpisode', 'requestView', 'stopEpisode']) assert.equal(endsInspectionCommand(command), false, command);
  const seen = [];
  const listeners = new Map();
  const saved = globalThis.document;
  globalThis.document = {dispatchEvent: event => { seen.push([event.type, event.detail.slot]); for (const l of listeners.get(event.type) ?? []) l(event); return true; },
    addEventListener: (type, l) => listeners.set(type, [...(listeners.get(type) ?? []), l])};
  try {
    const sender = new EpisodeGoalSender(() => true, () => 1);
    sender.frame({right: {kind: 'move', slot: 'right', velocityMmPerS: [0, 0, 1]}});   // a steer
    sender.frame({right: null});                                                     // its release
    sender.once({kind: 'exchange', slot: 'left', instrument: 'irrigation'});           // a tray change
    sender.ack(4); sender.send({command: 'pauseEpisode'}); sender.send({command: 'requestView'});
    assert.deepEqual(seen, [[HAND_INPUT_EVENT, 'right'], [HAND_INPUT_EVENT, 'right'], [HAND_INPUT_EVENT, 'left']]);
    // A refused post (no episode) announces nothing.
    seen.length = 0;
    new EpisodeGoalSender(() => false, () => 1).once({kind: 'hold', slot: 'left'});
    assert.deepEqual(seen, []);
  } finally {
    if (saved === undefined) delete globalThis.document; else globalThis.document = saved;
  }
  // Outside a document the announcement is a no-op.
  announceHandInput('right');
});

test('R2: the automatic inspection starts after the user lifts the tool and pauses, never after the app draws it back out', async () => {
  const {appLift} = await import('./inspectionExit.ts');
  const {watchExit, exitReady, noExit, INSPECT_INSIDE_MS, INSPECT_IDLE_MS} = await import('../sandbox.ts');
  const step = (watch, state, now, appMoving) => appLift(appMoving, () => watchExit(watch, state, now), noExit);
  // The user's own stroke: inside for a second, out above the surface, then no input for the idle time: it starts.
  let watch = step(noExit, 'inside', 0, false);
  watch = step(watch, 'above', INSPECT_INSIDE_MS + 100, false);
  assert.equal(exitReady(watch, INSPECT_INSIDE_MS + 100 + INSPECT_IDLE_MS, INSPECT_INSIDE_MS + 100), true);
  // A Bring that went in and was drawn back out by the app: the same depths while the app moves the hand reset the watch.
  watch = step(noExit, 'inside', 0, true);
  watch = step(watch, 'above', INSPECT_INSIDE_MS + 100, true);
  assert.equal(exitReady(watch, 10 * INSPECT_IDLE_MS, 0), false);
  // A Bring that ended inside, then the user's own withdrawal: it starts again.
  watch = step(noExit, 'inside', 0, true);
  watch = step(watch, 'inside', 50, false);
  watch = step(watch, 'above', INSPECT_INSIDE_MS + 200, false);
  assert.equal(exitReady(watch, INSPECT_INSIDE_MS + 200 + INSPECT_IDLE_MS, INSPECT_INSIDE_MS + 200), true);
});
