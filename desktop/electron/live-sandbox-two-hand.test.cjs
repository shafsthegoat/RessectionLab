'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {placeBlade, twoHandRecord} = require('./live-sandbox-two-hand.cjs');

const hand = (x, more = {}) => ({tool: 'cusa', position: [x, 0, 0], quaternion: [0, 0, 0, 1], inserted: true, active: false, held: false, grip: false, ...more});
const command = (seq, slot, kind, inputAt, more = {}) => ({loop: 'e1', seq, at: inputAt, inputAt, command: kind ? 'setGoal' : 'cancelGoal', slot, kind, ...more});

test('the two-hand record joins each tick to both hands\' commands in effect, counts what each did and the stretches of input', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'two-hand-'));
  try {
    const record = twoHandRecord(directory);
    const tick = (rev, seq, left, right) => ({loop: 'e1', rev, seq, at: rev * 25, sim: rev / 40, left, right});
    record.add({commands: [command(1, 'right', 'apply', 10, {apply: true}), command(2, 'left', 'steer', 40)], inputs: [
      {at: 10, type: 'keydown', code: 'Space', picked: 'right'}, {at: 40, type: 'keydown', code: 'ArrowLeft', picked: 'left'}],
    ticks: [tick(1, 1, hand(0), hand(5)), tick(2, 2, hand(.3, {softN: .02}), hand(5.2)), tick(3, 2, hand(.6), hand(5.4))]});
    // A later read: the left hand is let go, two ticks are not received, the right one jumps.
    record.add({commands: [command(3, 'left', null, 90)], inputs: [{at: 90, type: 'keyup', code: 'ArrowLeft', picked: 'left'}, {at: 2000, type: 'keyup', code: 'Space', picked: 'left'},
      {at: 5000, type: 'busy-start'}, {at: 6000, type: 'busy-end'}], ticks: [tick(6, 3, hand(.6), hand(5.4)), tick(7, 3, hand(.6), hand(9))]});
    const result = record.result();
    assert.deepEqual([result.ticks, result.missingTicks, result.bothLastCommandsAct, result.bothMoved, result.powerAskedWhileOtherMoved], [5, 2, 2, 2, 2]);
    assert.equal(result.retractorMovedLoadedWhilePowerAsked, 0);   // the loaded hand holds no retractor
    assert.deepEqual(result.jumps.map(j => [j.rev, j.slot]), [[7, 'right']]);
    assert.deepEqual(result.commands, {left: 2, right: 1});
    assert.deepEqual(result.active, [[10, 2000], [5000, 6000]]);
    assert.equal(result.activeMs, 2990);
    assert.equal(result.postedToPoseMs.left.n, 2);
    const rows = fs.readFileSync(path.join(directory, result.files.ticks), 'utf8').trim().split('\n').map(JSON.parse);
    assert.deepEqual(rows.map(row => [row.rev, row.left.command?.kind ?? null, row.right.command?.kind ?? null]),
      [[1, null, 'apply'], [2, 'steer', 'apply'], [3, 'steer', 'apply'], [6, null, 'apply'], [7, null, 'apply']]);
    // Each key event answers once: a later command with the same event time is not a second answer, and one no event made (a sequence) is none.
    record.add({commands: [command(4, 'left', 'steer', 40), command(5, 'left', 'move', 7000)], inputs: [], ticks: [tick(8, 5, hand(.7), hand(9))]});
    assert.deepEqual([record.result().postedToPoseMs.left.n, record.result().inputToPoseMs.left.n, record.result().inputToPoseMs.right.n], [4, 2, 1]);
  } finally { fs.rmSync(directory, {recursive: true, force: true}); }
});

test('the blade is tried where the picture shows tissue until the card reads a load, and is never left parked unrecorded', async () => {
  const run = async (shown, states) => {
    let inserted = false;
    const brought = [];
    const load = await placeBlade({camera: async () => ({}), target: () => null, pixelOf: () => ({x: 0, y: 0}), pxPerMm: () => 10,
      tissueAt: async at => ({shows: shown(at), saw: ['drape']}), clearHand: async () => { inserted = false; },
      bringAt: async (slot, at) => { brought.push([at.x, at.y]); inserted = true; return {ok: true}; },
      pressToLoad: async () => ({state: states.shift()}), pose: async () => ({inserted})});
    return {load, brought};
  };
  const second = await run(at => at.x === -80 && (at.y === 0 || at.y === -20), ['no load', 'loaded']);
  assert.equal(second.load.state, 'loaded');
  assert.deepEqual(second.brought, [[-80, 0], [-80, -20]]);   // nearest the cutter first, then the upper of two alike
  assert.deepEqual(second.load.places.filter(place => place.shows).map(place => [place.right, place.down, place.press.state]), [[-8, 0, 'no load'], [-8, -2, 'loaded']]);
  const none = await run(() => false, []);
  assert.equal(none.load.state, 'no tissue place pressed');
  assert.ok(none.load.places.length > 100 && none.load.places.every(place => !place.shows && place.saw[0] === 'drape' && Math.hypot(place.right - 2, place.down) >= 3));
  assert.deepEqual(none.brought, [[-80, 0]]);
});

test('the two-hand counts need consecutive ticks, the same inserted tools and, for a loaded retractor, the load on both sides of the step', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'two-hand-'));
  try {
    const record = twoHandRecord(directory);
    const blade = (x, softN, more = {}) => hand(x, {tool: 'brain_retractor', softN, ...more});
    const tick = (rev, left, right) => ({loop: 'e1', rev, seq: 2, at: rev * 25, sim: rev / 40, left, right});
    record.add({commands: [command(1, 'right', 'apply', 10, {apply: true}), command(2, 'left', 'steer', 20)], inputs: [], ticks: [
      tick(1, blade(0, .02), hand(0)), tick(2, blade(.3, .02), hand(.1)),   // loaded before and after: counts
      tick(3, blade(.6, 0), hand(.2)), tick(4, blade(.9, .02), hand(.3)),   // unloaded on one side: does not
      tick(9, blade(1.2, .02), hand(.4)),   // a gap
      tick(10, blade(1.5, .02, {tool: 'frazier_suction'}), hand(.5)),   // another instrument than the tick before
      tick(11, blade(1.8, .02, {inserted: false}), hand(.6))]});
    const result = record.result();
    assert.deepEqual([result.bothMoved, result.powerAskedWhileOtherMoved, result.retractorMovedLoadedWhilePowerAsked], [3, 3, 1]);
  } finally { fs.rmSync(directory, {recursive: true, force: true}); }
});
