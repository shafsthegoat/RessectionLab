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

test('after a refusal no key goes down under power: not the turn after a refused feed, not the pedal over one already standing', async () => {
  // The card refuses as the feed goes in (AU-D1c).
  const fed = field(), key = fed.p.key;
  let feeding = false;
  fed.p.card = async (_, what) => what === 'tool change stopped' ? feeding ? 'Cannot cut here: blocked' : null : what === 'depth' ? 'Touching' : null;
  fed.p.key = async (code, down) => { if (code === 'KeyW' && down) feeding = true; await key(code, down); };
  const result = await sweepCut(fed.p, {ms: 420, widthMm: 4, stepMm: 1, rows: 1, again: async () => false});
  assert.match(result.rows[0].ended, /^refused: Cannot cut/);
  assert.deepEqual(fed.log.slice(fed.log.findIndex(row => row.code === 'KeyW' && row.down) + 1).filter(row => row.down).map(row => row.code), ['KeyS'], 'only the draw back');
  assert.equal(fed.held.size, 0);
  // A refusal already on the card: neither a side key nor the pedal goes down.
  const standing = field({refuse: true});
  const none = await sweepCut(standing.p, {ms: 420, again: async () => false});
  assert.deepEqual(standing.log.filter(row => row.down).map(row => row.code), ['KeyS']);
  assert.equal(none.rows[0].seconds, 0);
  // The same reading says stopped and refused: the refusal is the one acted on.
  const both = field(), press = both.p.key;
  let on = false;
  both.p.card = async (_, what) => what === 'tool change stopped' ? on ? 'Cannot cut here: blocked' : null : what === 'depth' && on ? 'Touching · stopped on something stiff · 0.50 N' : 'Touching';
  both.p.key = async (code, down) => { await press(code, down); if (code === 'Space' && down) on = true; };
  const stopped = await sweepCut(both.p, {ms: 3000, again: async () => false});
  assert.match(stopped.rows[0].ended, /^refused: Cannot cut/);
  assert.deepEqual(both.log.filter(row => row.down).map(row => row.code), ['ArrowRight', 'Space', 'KeyS']);
});

test('a stopped step across lifts the key that went down, and a refusal during a step ends the pass with the pedal up', async () => {
  // The tip cannot go up: the step across stops.
  const blocked = field(), key = blocked.p.key, after = [];
  let ups = 0;
  blocked.p.card = async (_, what) => {
    if (what === 'tool change stopped') return null;
    if (what === 'depth') return blocked.held.has('ArrowUp') ? 'Touching · stopped on something stiff · 0.50 N' : 'Touching';
    return 'Removed about 9 mm³: tumour.';
  };
  blocked.p.key = async (code, down) => { await key(code, down); if (code === 'ArrowUp' && down) ups++; after.push([...blocked.held]); };
  await sweepCut(blocked.p, {ms: 4000});
  assert.ok(ups > 0);
  assert.ok(after.every(held => !(held.includes('ArrowUp') && held.includes('ArrowDown'))), 'no key is left down beside its opposite');
  assert.equal(blocked.held.size, 0);
  // The card refuses as soon as a step across begins: nothing more is pressed under power.
  const refused = field(), press = refused.p.key;
  let stepping = false;
  refused.p.card = async (_, what) => what === 'tool change stopped' ? stepping ? 'Cannot cut here: a vessel blocks the cutter.' : null : what === 'depth' ? 'Touching' : null;
  refused.p.key = async (code, down) => { if (code === 'ArrowUp' && down) stepping = true; await press(code, down); };
  const result = await sweepCut(refused.p, {ms: 6000, again: async () => false});
  assert.match(result.rows[0].ended, /^refused: Cannot cut/);
  const downs = refused.log.filter(row => row.down).map(row => row.code);
  assert.deepEqual(downs.slice(downs.indexOf('ArrowUp') + 1), ['KeyS'], 'only the draw back follows');
  assert.equal(refused.held.size, 0);
});

test('the pedal is not pressed where the picture shows no clear way, and its time is that of the key alone', async () => {
  const shut = field();
  shut.p.clear = async () => false;
  const none = await sweepCut(shut.p, {ms: 2000});
  assert.equal(shut.log.some(row => row.code === 'Space' && row.down), false);
  assert.deepEqual([none.rows[0].ended, none.rows[0].seconds], ['no clear way to either side', 0]);
  // A slow view read before the press is not pedal time.
  const slow = field(), view = slow.p.view;
  let down = null, up = null;
  const key = slow.p.key;
  slow.p.view = async () => { await slow.p.delay_(5000); return view(); };
  slow.p.key = async (code, isDown) => { if (code === 'Space') { const t = await slow.p.now(); if (isDown) down = t; else up ??= t; } await key(code, isDown); };
  const result = await sweepCut(slow.p, {ms: 3000});
  assert.ok(Math.abs(result.rows[0].seconds * 1000 - (up - down)) < 20, `${result.rows[0].seconds} ${up - down}`);
});

test('the way ahead is looked at again as the tip goes: what comes into view stops the pass short', async () => {
  const f = field();
  let seenHard = false;
  f.p.clear = async point => !(seenHard && point[0] > 2);
  const delay = f.p.delay_, reached = [];
  f.p.delay_ = async ms => { await delay(ms); reached.push(f.position()[0]); if (f.position()[0] >= 1) seenHard = true; };
  await sweepCut(f.p, {ms: 3000});
  assert.ok(Math.max(...reached) <= 2, `${Math.max(...reached)}`);
});
