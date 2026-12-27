'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {sweepCut} = require('./live-sandbox-sweep.cjs');

/** A tip that moves 1 mm every 60 ms along the held keys (x to the right, y up, z in), a card that stops it at `wall` to the right and counts what is new. */
function field({wall = Infinity, hardAt = -Infinity, refuse = false, narrowMm = 0} = {}) {
  const held = new Set(), log = [], seen = new Set();
  let at = [0, 0, 0], t = 0, stopped = false, opened = 0;
  const axis = {ArrowRight: [1, 0, 0], ArrowLeft: [-1, 0, 0], ArrowUp: [0, 1, 0], ArrowDown: [0, -1, 0], KeyW: [0, 0, 1], KeyS: [0, 0, -1]};
  const step = () => {
    stopped = false;
    for (const code of held) if (axis[code]) {
      const next = at.map((v, i) => v + axis[code][i]);
      if (next[0] > wall) stopped = true; else at = next;
    }
    if (held.has('Space')) { seen.add(at.join()); opened = Math.max(opened, Math.abs(at[0])); }
  };
  const p = {
    key: async (code, down) => {
      if (down) held.add(code); else held.delete(code);
      log.push({code, down, held: [...held], opened});
    },
    delay_: async ms => { t += ms; step(); }, guard() {}, now: async () => (t += 1),
    pose: async () => ({position: [...at], quaternion: [0, 0, 0, 1]}),
    card: async (_, what) => what === 'depth' ? stopped ? 'Touching · stopped on something stiff · 0.50 N'
        : opened < narrowMm ? 'Touching at the side · surface 3.0 mm ahead' : 'Touching'
      : what === 'tool change stopped' ? refuse ? 'Cannot cut here: a vessel blocks the cutter.' : null
      : refuse ? null : `Removed about ${seen.size} mm³: tumour.`,
    advanceToTouching: async () => ({ok: true}), view: async () => ({right: [1, 0, 0], up: [0, 1, 0]}), axis: () => [0, 0, 1],
    clear: async point => point[0] > hardAt,
    holdKey: async (code, ms) => { await p.key(code, true); for (let k = 0; k < ms / 200; k++) step(); await p.key(code, false); },
  };
  return {p, log, held, position: () => at};
}

test('a sweep keeps a steering key down while the pedal is down, goes from side to side, across and in, and counts what the card says', async () => {
  const f = field();
  const result = await sweepCut(f.p, {ms: 12000});
  const steering = codes => codes.some(code => code.startsWith('Arrow') || code === 'KeyW');
  // The pedal goes down after a side key and up before the last one: a bare Space or a W press beside Space alone would ask for a stroke instead.
  for (const row of f.log) if (row.held.includes('Space')) assert.ok(steering(row.held), JSON.stringify(row));
  for (const row of f.log) if (row.code === 'KeyW' && row.down) assert.ok(row.held.some(code => code.startsWith('Arrow')));
  const downs = f.log.filter(row => row.down).map(row => row.code);
  assert.deepEqual(downs.slice(0, 2), ['ArrowRight', 'Space']);
  assert.ok(['ArrowLeft', 'ArrowUp', 'ArrowDown', 'KeyW'].every(code => downs.includes(code)), downs.join(' '));
  assert.equal(downs.filter(code => code === 'Space').length, 1, 'one press: nothing stopped it');
  assert.equal(downs.includes('KeyS'), false, 'no withdrawal');
  assert.equal(result.rows.length, 1);
  assert.ok(result.gain > 20 && result.rows[0].passes > 8);
  assert.equal(result.rows[0].widened, undefined);
  assert.equal(f.held.size, 0);
});

test('while the card says the side touches, the next layer is wider and no deeper; it goes in once the side is clear', async () => {
  const f = field({narrowMm: 6});
  // Three layers: two still find the side touching, the third goes in.
  const result = await sweepCut(f.p, {ms: 30000});
  const fed = f.log.filter(row => row.code === 'KeyW' && row.down);
  assert.ok(fed.length > 0 && fed.every(row => row.opened >= 6), JSON.stringify(fed.map(row => row.opened)));
  assert.ok(result.rows[0].widened >= 1);
  assert.equal(f.log.filter(row => row.code === 'Space' && row.down).length, 1, 'the pedal stays down while it widens');
});

test('a stop turns the pass, the picture keeps the tip short of hard tissue, and a refusal lets the pedal go and draws back', async () => {
  const bounded = field({wall: 2, hardAt: -3});
  const side = [];
  const key = bounded.p.key;
  bounded.p.key = async (code, down) => { side.push(bounded.position()[0]); await key(code, down); };
  const result = await sweepCut(bounded.p, {ms: 6000});
  assert.ok(Math.max(...side) <= 2 && Math.min(...side) >= -2, `${Math.min(...side)} ${Math.max(...side)}`);
  assert.ok(result.rows[0].passes > 4);
  const refused = field({refuse: true});
  let looked = 0;
  const none = await sweepCut(refused.p, {ms: 60000, again: async () => ++looked < 3});
  assert.equal(looked, 3);
  assert.deepEqual(none.rows.map(row => row.ended.startsWith('refused: Cannot cut')), [true, true, true]);
  assert.equal(none.gain, 0);
  assert.equal(refused.log.filter(row => row.code === 'KeyS' && row.down).length, 3);
  assert.equal(refused.held.size, 0);
});
