import assert from 'node:assert/strict';
import test from 'node:test';
import {placeHandsTool} from '../src/hands-placement.ts';

const destination = {position: [10, 12, 45], quaternion: [1, 0, 0, 0]};
function fixture(patch = {}) {
  const right = {position: [0, 0, 100], inserted: false, instrument: 'scalpel', active: false, held: false, grip: false, ...patch};
  const frame = {slots: {right, left: {inserted: true, held: true, instrument: 'retractor'}}, left: []};
  const goals = [];
  const port = {
    pose: () => frame, holding: () => false, hasJaws: false, stopped: () => false, progress() {},
    surface(origin, axis) {
      assert.deepEqual(origin, [10, 12, 295]);
      assert.equal(axis[2], -1);
      return {distance: 254};
    },
    async send(goal) {
      assert.equal(goal.slot, 'right');
      assert.equal(goal.apply, undefined);
      goals.push(goal);
      switch (goal.kind) {
        case 'deactivate': right.active = false; break;
        case 'withdraw':
          assert.equal(right.active, false);
          assert.equal(goal.distanceMm, 0);
          right.inserted = false;
          break;
        case 'exchange':
          assert.equal(right.inserted, false);
          right.instrument = goal.instrument;
          break;
        case 'place':
          assert.equal(right.inserted, false);
          assert.equal(right.active, false);
          assert.deepEqual(goal.pose, destination);
          Object.assign(right, goal.pose, {inserted: true});
          break;
        default: assert.fail('Unexpected command ' + goal.kind);
      }
      return {ok: true, status: 'done', reason: null};
    }
  };
  return {port, right, frame, goals, equip: (instrument = 'scalpel', at = destination) => placeHandsTool(port, 'right', instrument, at)};
}

test('the mounted scalpel goes to the tracked tip with no remembered site and no other motion', async () => {
  const {equip, goals} = fixture();
  assert.equal(await equip(), null);
  assert.deepEqual(goals, [{slot: 'right', kind: 'place', pose: destination}]);
});

test('re-placing also withdraws in place so native occupancy checks run, and power stays off', async () => {
  for (const instrument of ['scalpel', 'dissector']) {
    const {equip, goals, right} = fixture({inserted: true, active: true});
    assert.equal(await equip(instrument), null);
    assert.deepEqual(goals.map(g => g.kind), instrument === 'scalpel' ?
      ['deactivate', 'withdraw', 'place'] : ['deactivate', 'withdraw', 'exchange', 'place']);
    assert.equal(right.instrument, instrument);
    assert.equal(right.active, false);
  }
});

test('held tools, parked holds, invalid poses and tips below tissue are refused before withdrawal', async () => {
  for (const patch of [{held: true}, {grip: true}]) {
    const {equip, goals} = fixture({inserted: true, ...patch});
    assert.match(await equip('dissector'), /Release/);
    assert.equal(goals.length, 0);
  }
  const {equip, port, frame, goals} = fixture({inserted: true});
  port.holding = () => true;
  assert.match(await equip(), /Release/);
  port.holding = () => false;
  frame.left.push({position: [11, 12, 45]});
  assert.match(await equip(), /left in the field/);
  frame.left = [];
  assert.match(await equip('scalpel', {...destination, position: [NaN, 0, 0]}), /invalid/);
  assert.match(await equip('scalpel', {...destination, quaternion: [0, 0, 0, 0]}), /invalid/);
  port.surface = () => ({distance: 242});
  assert.match(await equip(), /cross the tissue/);
  assert.equal(goals.length, 0);
});

test('a pair of jaws is reset to the checked aperture without picking up a parked hold at its old position', async () => {
  const {equip, port, frame, goals, right} = fixture({instrument: 'forceps', inserted: true});
  port.hasJaws = true;
  frame.left.push({position: right.position});
  assert.match(await equip('forceps'), /left in the field/);
  assert.equal(goals.length, 0);
  frame.left = [];
  assert.equal(await equip('forceps'), null);
  assert.deepEqual(goals.map(g => g.kind), ['withdraw', 'exchange', 'place']);
});

test('a refused placement reports the engine obstruction and never retries elsewhere', async () => {
  const {port, equip, right} = fixture();
  let attempts = 0;
  port.send = async () => { attempts++; return {ok: false, status: 'refused', reason: 'PLACE_OCCUPIED: scalp'}; };
  assert.match(await equip(), /overlap scalp/);
  assert.equal(attempts, 1);
  assert.equal(right.inserted, false);
});

test('a refused withdrawal can preserve a mount, a later refusal or unanswered goal cannot', async () => {
  for (const stage of ['withdraw', 'exchange', 'place', 'timeout']) {
    const {port, equip, right} = fixture({inserted: true});
    const same = [], send = port.send;
    port.unchanged = reason => same.push(reason);
    port.send = async goal => {
      if (stage === 'timeout') return {ok: false, status: 'cancelled', reason: 'NO_ANSWER'};
      if (goal.kind === stage) return {ok: false, status: 'refused', reason: 'SIMULATION_BEHIND'};
      return send(goal);
    };
    const result = await equip(stage === 'withdraw' ? 'scalpel' : 'dissector');
    if (stage !== 'timeout') assert.match(result, /Simulation behind.*Lift clear.*retry/);
    assert.deepEqual(same, stage === 'withdraw' ? [result] : []);
    assert.equal(right.inserted, stage === 'withdraw' || stage === 'timeout');
  }
});

test('a missing pose and a held tool never authorize reconnect', async () => {
  const {port, equip, frame} = fixture({inserted: true});
  port.unchanged = () => assert.fail('No proof of a free, inserted tool');
  port.pose = () => null;
  assert.match(await equip(), /not available/);
  port.pose = () => frame;
  port.holding = () => true;
  assert.match(await equip(), /Release/);
});

test('loss, pause or a hold acquired during a change stops the sequence before the next goal', async () => {
  for (const hold of [false, true]) {
    const {port, goals, equip} = fixture({inserted: true});
    if (hold) port.holding = () => goals.length > 0;
    else port.stopped = () => goals.length > 0;
    assert.match(await equip('dissector'), /stopped|Release/);
    assert.deepEqual(goals.map(g => g.kind), ['withdraw']);
  }
});

test('a goal answer alone cannot confirm a change or authorize placement of the old tool', async () => {
  const {port, equip, goals, right} = fixture();
  const send = port.send;
  let updates = 0;
  port.send = async goal => {
    if (goal.kind === 'exchange') {
      setTimeout(() => { right.instrument = goal.instrument; updates++; }, 5);
      return {ok: true, status: 'done', reason: null};
    }
    assert.equal(updates, 1);
    const result = await send(goal);
    right.position = [0, 0, 0];
    setTimeout(() => { right.position = destination.position; updates++; }, 5);
    return result;
  };
  assert.equal(await equip('dissector'), null);
  assert.equal(updates, 2);
  assert.equal(goals.length, 1);
});
