// Check what the app printed for the drill in a closed hidden Sandbox take, wherever the operator touched bone.
// It judges the reading, not the operator's order of work: it asks for no tilt, no first touch and no second one.
// No native traces, model labels, scene coordinates or synthetic DOM readings.
import assert from 'node:assert/strict';
import {existsSync,readFileSync,statSync} from 'node:fs';
import {join} from 'node:path';
import test from 'node:test';

const dir = process.env.RESECTIONLAB_BURR_TOUCH_SPOOL;
const TILT_DEG_PER_S = 60;   // the most a held Shift + arrow can turn a hand (live-manipulation.ts)
const ROUNDING_DEG = 2;      // two printed whole degrees, and the contact patch moving a little under the same hand
const held = (events, names) => {  // ms that any of these keys was down while Shift was
  let shift = false, from = null, ms = 0;
  const down = new Set();
  const settle = at => {
    const on = shift && down.size > 0;
    if (on && from === null) from = at;
    if (!on && from !== null) { ms += at - from; from = null; }
  };
  for (const e of events) {
    const name = e.down ?? e.up;
    if (name === 'shift') shift = e.down !== undefined;
    else if (names.includes(name)) e.down !== undefined ? down.add(name) : down.delete(name);
    settle(e.ms);
  }
  return ms;
};

/** Every look at an unpowered drill of a take: what is missing, what cannot be right, and the pairs a tilt lies between. */
export function readDrill(rows) {
  const contacts = [], missing = [], wrong = [], pairs = [];
  const last = new Map();
  for (const {events = [], observationText: o} of rows) {
    if (!o || o.screen?.display !== 'unassisted') continue;
    const slot = o.screen.selected, hand = o.screen.hands?.[slot];
    if (hand?.tool !== 'Cranial drill' || !hand.state.startsWith('Inserted')) { last.delete(slot); continue; }
    const pressed = events.filter(e => e.down !== undefined).map(e => e.down);
    // Another place or a drilled surface: the reading before it says nothing about the one after it.
    if (pressed.some(k => ['enter', 'space', 'f', 'q', 'e'].includes(k))) last.delete(slot);
    if (!hand.state.includes('inactive')) continue;
    const depth = hand.lines.find(line => line.kind === 'depth')?.text ?? '';
    const printed = /about (\S+)° from local perpendicular/.exec(depth);
    const onBone = /(?:touching|stopped on) (?:estimated )?bone at the tip/.test(depth);
    const before = last.get(slot);
    if (before) before.tiltMs += held(events, ['up', 'down', 'left', 'right']);
    if (!onBone) {
      if (printed) wrong.push([o.id, 'an angle with no bone at the tip', depth]);
      continue;
    }
    contacts.push(o.id);
    if (!printed) { missing.push([o.id, depth]); continue; }
    const degrees = Number(printed[1]);
    if (!(degrees >= 0 && degrees <= 90)) { wrong.push([o.id, 'not an angle', depth]); continue; }
    if (before) {
      const most = before.tiltMs / 1000 * TILT_DEG_PER_S + ROUNDING_DEG;
      if (before.tiltMs) pairs.push([before.id, before.degrees, o.id, degrees]);
      if (Math.abs(degrees - before.degrees) > most) wrong.push([o.id, `${before.degrees}° to ${degrees}° with ${before.tiltMs} ms of tilt`, depth]);
    }
    last.set(slot, {id: o.id, degrees, tiltMs: 0});
  }
  if (pairs.length > 2 && pairs.every(([, a, , b]) => a === b)) wrong.push([pairs[0][2], 'no tilt of the take ever changed the angle', '']);
  return {contacts, missing, wrong, pairs};
}

test('every unpowered touch of the drill on bone prints an angle that its tilts allow', {
  skip: dir ? false : 'set RESECTIONLAB_BURR_TOUCH_SPOOL to a closed hidden operator spool'
}, () => {
  assert.ok(JSON.parse(readFileSync(join(dir, 'ended.json'), 'utf8')).ended, 'finish the take before scoring');
  const rows = readFileSync(join(dir, 'operator-log.jsonl'), 'utf8').trim().split('\n').map(line => JSON.parse(line));
  const {contacts, missing, wrong, pairs} = readDrill(rows);
  console.log(`${contacts.length} looks at an unpowered drill on bone · ${missing.length} without an angle · ${wrong.length} wrong · readings across a tilt ${JSON.stringify(pairs)}`);
  assert.ok(contacts.length, 'the drill never touched bone without power in this take: nothing to check');
  for (const id of contacts) assert.ok(existsSync(join(dir, 'obs', id + '-app.png')) && statSync(join(dir, 'obs', id + '-app.png')).size > 0, `no picture of ${id}`);
  assert.deepEqual({missing, wrong}, {missing: [], wrong: []});
});

const look = (id, text, down = [], state = 'Inserted · inactive', tool = 'Cranial drill') => ({
  events: down.flatMap(([key, ms, at = 0]) => [{ms: at, down: key}, {ms: at + ms, up: key}]).sort((a, b) => a.ms - b.ms),
  observationText: {id, screen: {display: 'unassisted', selected: 'right', hands: {right: {tool, state, lines: [{kind: 'depth', text}]}}}}});
const bone = n => 'stopped on estimated bone at the tip · 0.4 N' + (n === null ? '' : ` · about ${n}° from local perpendicular`);
const tilt = ms => [['shift', ms + 20], ['up', ms, 10]];

test('the reader of a take: order does not matter, a missing or impossible angle does', () => {
  // A tilt between two touches after an earlier powered hole counts like any other.
  const good = readDrill([look('a', bone(8)), look('b', bone(9), [['space', 200]]), look('c', bone(16), [['f', 60]]), look('d', bone(4), tilt(500))]);
  assert.deepEqual([good.contacts.length, good.missing, good.wrong, good.pairs], [4, [], [], [['c', 16, 'd', 4]]]);
  // No tilt at all is an operator's choice, not a fault.
  assert.deepEqual(readDrill([look('a', bone(8)), look('b', bone(8))]).wrong, []);
  assert.deepEqual(readDrill([look('a', bone(null))]).missing.map(m => m[0]), ['a']);
  assert.equal(readDrill([look('a', bone(8)), look('b', bone(20))]).wrong.length, 1, 'the angle moved and the hand did not');
  assert.equal(readDrill([look('a', bone(8)), look('b', bone(60), tilt(200))]).wrong.length, 1, 'farther than the tilt can go');
  assert.equal(readDrill([look('a', bone(120))]).wrong.length, 1);
  assert.equal(readDrill([look('a', 'Surface 3 mm ahead along the shaft · about 5° from local perpendicular')]).wrong.length, 1);
  assert.equal(readDrill(['a', 'b', 'c', 'd'].map((id, i) => look(id, bone(8), i ? tilt(300) : []))).wrong.length, 1, 'a reading that is stuck');
  // Power on, another tool, a withdrawn hand: not an unpowered touch.
  assert.equal(readDrill([look('a', bone(null), [], 'Inserted · active'), look('b', bone(null), [], 'Withdrawn'), look('c', bone(null), [], 'Inserted · inactive', 'Craniotome')]).contacts.length, 0);
});
