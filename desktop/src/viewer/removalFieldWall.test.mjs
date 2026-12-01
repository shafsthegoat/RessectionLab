import assert from 'node:assert/strict';
import test from 'node:test';
import {RemovalFieldWall, fieldCellsFromView, fieldClipVolume, fieldWindow} from './removalFieldWall.ts';

const shape = [40, 40, 40], n = 4;
const id = (x, y, z) => (x * shape[1] + y) * shape[2] + z;

/** Carve a capsule (voxel units) out of a block of tissue the way the field stores it: cells whose 64
 * sub-sample centres are all inside become `cavity`, partly covered cells keep a mask (bit set = tissue). */
function carve(capsules) {
  const cavity = new Set(), partial = new Map();
  for (let x = 2; x < 38; x++) for (let y = 2; y < 38; y++) for (let z = 2; z < 38; z++) {
    const words = new Uint32Array(2);
    let taken = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5];
      const inside = capsules.some(([A, B, r]) => segDist(p, A, B) <= r);
      const k = (a * n + b) * n + c;
      if (inside) taken++; else words[k >>> 5] |= 1 << (k & 31);
    }
    if (taken === 64) cavity.add(id(x, y, z));
    else if (taken) partial.set(id(x, y, z), Array.from(words, w => w >>> 0));
  }
  // Every emptied cell was emptied by the field (sub-sample carving).
  return {n, cavity, partial, emptied: new Set(cavity)};
}
function segDist(p, a, b) {
  const ab = b.map((v, i) => v - a[i]), ap = p.map((v, i) => v - a[i]);
  const den = ab.reduce((s, v) => s + v * v, 0);
  const t = den ? Math.max(0, Math.min(1, ap.reduce((s, v, i) => s + v * ab[i], 0) / den)) : 0;
  return Math.hypot(...p.map((v, i) => v - (a[i] + t * ab[i])));
}
/** Is the lattice point (sub-sample) at lattice index L cavity? */
function open(state, L) {
  const c = L.map(v => Math.floor(v / n)), cell = id(...c);
  if (state.cavity.has(cell)) return true;
  const words = state.partial.get(cell);
  if (!words) return false;
  const [a, b, cc] = L.map((v, i) => v - c[i] * n), k = (a * n + b) * n + cc;
  return ((words[k >>> 5] >>> (k & 31)) & 1) === 0;
}
/** Distance (voxel units) from a point to the collision surface (boundary of the union of cavity sub-cubes). */
function collisionDistance(state, p) {
  const L = p.map(v => (v + .5) * n - .5), base = L.map(Math.round), mine = open(state, base);
  let best = Infinity;
  for (let dx = -3; dx <= 3; dx++) for (let dy = -3; dy <= 3; dy++) for (let dz = -3; dz <= 3; dz++) {
    const q = [base[0] + dx, base[1] + dy, base[2] + dz];
    if (open(state, q) === mine) continue;
    const d = q.map((v, i) => Math.max(0, Math.abs(L[i] - v) - .5));
    best = Math.min(best, Math.hypot(...d) / n);
  }
  return best;
}
const concat = chunks => {
  const pos = [], tri = [];
  for (const c of chunks) { const base = pos.length / 3; pos.push(...c.positions); for (const i of c.indices) tri.push(base + i); }
  return {pos, tri};
};

const strokes = [[[12, 20, 20], [28, 20, 22], 4.2], [[20, 12, 18], [20, 26, 24], 2.6]];

test('the wall follows the collision surface (sub-cube union) within the engine wall budget', () => {
  const state = carve(strokes);
  const wall = new RemovalFieldWall(shape, n);
  wall.update(state);
  const {pos} = concat(wall.chunks.values());
  const d = [];
  for (let v = 0; v < pos.length / 3; v++) d.push(collisionDistance(state, [pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]]));
  d.sort((a, b) => a - b);
  const p95 = d[Math.floor(.95 * (d.length - 1))], max = d.at(-1);
  // Engine wall_surface (sigma 0.6): p95 0.069 mm, max 0.125 mm on the real case; sigma 1.0 here: p95 0.104, max 0.172.
  console.log('wall-to-collision', {p95, max, vertices: d.length});
  assert.ok(p95 <= .11, 'p95 ' + p95);
  assert.ok(max <= .18, 'max ' + max);
});

test('chunked extraction is crack-free: every edge used once is on no chunk seam, and seam vertices match', () => {
  const state = carve(strokes);
  const wall = new RemovalFieldWall(shape, n);
  wall.update(state);
  const {pos, tri} = concat(wall.chunks.values());
  // Weld by exact position, then every edge must be shared by exactly two triangles (closed, manifold).
  const ids = new Map(), weld = [];
  for (let v = 0; v < pos.length / 3; v++) {
    const k = pos[3 * v] + ',' + pos[3 * v + 1] + ',' + pos[3 * v + 2];
    if (!ids.has(k)) ids.set(k, ids.size);
    weld.push(ids.get(k));
  }
  const uses = new Map();
  for (let t = 0; t < tri.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = weld[tri[t + e]], b = weld[tri[t + (e + 1) % 3]], k = Math.min(a, b) + ':' + Math.max(a, b);
    uses.set(k, (uses.get(k) ?? 0) + 1);
  }
  const bad = [...uses.values()].filter(u => u !== 2).length;
  assert.equal(bad, 0);
  assert.ok(wall.chunks.size > 4);
});

test('a later stroke re-extracts only the chunks near it, and the result equals a full rebuild', () => {
  const wall = new RemovalFieldWall(shape, n);
  wall.update(carve(strokes));
  const after = carve([...strokes, [[30, 30, 30], [32, 31, 30], 1.5]]);
  const step = wall.update(after);
  assert.ok(step.timings.chunks > 0 && step.timings.chunks <= 8, 'chunks ' + step.timings.chunks);
  const fresh = new RemovalFieldWall(shape, n);
  fresh.update(after);
  const a = concat([...wall.chunks.entries()].sort((x, y) => x[0] - y[0]).map(e => e[1]));
  const b = concat([...fresh.chunks.entries()].sort((x, y) => x[0] - y[0]).map(e => e[1]));
  assert.deepEqual(a.pos, b.pos);
  assert.deepEqual(a.tri, b.tri);
});

test('the clip field is above 0.5 exactly in the cavity, so clipped tissue meets the wall', () => {
  const state = carve(strokes);
  const wall = new RemovalFieldWall(shape, n);
  wall.update(state);
  const clip = fieldClipVolume(wall.chunks.values(), n);
  assert.ok(clip);
  const sample = p => {
    const g = p.map((v, a) => Math.round((v - clip.origin[a]) / clip.step));
    return clip.values[(g[0] * clip.size[1] + g[1]) * clip.size[2] + g[2]];
  };
  assert.ok(sample([20, 20, 21]) > .5);
  assert.ok(sample([20, 20, 30.125]) < .5);
});

test('partly taken cells are drawn at their source cells (rest frame, as removed cells)', () => {
  const cells = fieldCellsFromView({cells: {[id(5, 5, 5)]: [0, 0]}, declaration: {subSamplesPerAxis: 4}}, new Set());
  assert.deepEqual([...cells.partial.keys()], [id(5, 5, 5)]);
  assert.ok(fieldWindow(cells, shape, [20, 16, 16], [12, 12, 12]));
});

test('the opening carries the partly carved cross-section into a clipped window', () => {
  const source = id(5, 5, 5), above = id(5, 5, 6);
  const words = [0, 0xffffffff]; // The two low-X sub-sample planes are open.
  const state = {n, cavity: new Set(), partial: new Map([[source, words]])};
  const low = [19, 19, 21], size = [6, 6, 6];
  const projected = fieldWindow({...state, opening: new Set([above, id(34, 34, 34)]),
    outward: [0, 0, 1], brain: cell => cell % shape[2] <= 5}, shape, low, size, true, false);
  const expected = fieldWindow({...state, partial: new Map([[source, words], [above, words]])},
    shape, low, size, true, false);
  assert.deepEqual(projected, expected);
  assert.notDeepEqual(projected, fieldWindow(state, shape, low, size, true, false));
});

test('narrow-band steps equal whole-chunk re-extraction, beside cells removed whole and under an opening', () => {
  const first = carve(strokes);
  // Half the first cavity was removed whole (before the field was declared): the whole-cell blend applies.
  let k = 0;
  const whole = new Set([...first.cavity].filter(() => k++ % 2 === 0));
  const withWhole = s => ({...s, emptied: new Set([...s.emptied].filter(c => !whole.has(c))), outward: [0, 0, 1]});
  const narrow = new RemovalFieldWall(shape, n), reference = new RemovalFieldWall(shape, n);
  reference.narrow = false;
  const steps = [strokes, [...strokes, [[24, 20, 26], [27, 22, 27], 1.2]], [...strokes, [[24, 20, 26], [27, 22, 27], 1.6], [[13, 18, 15], [14, 19, 15], .9]]];
  for (const s of steps) {
    const state = withWhole(carve(s));
    narrow.update(state); reference.update(state);
    const a = concat([...narrow.chunks.entries()].sort((x, y) => x[0] - y[0]).map(e => e[1]));
    const b = concat([...reference.chunks.entries()].sort((x, y) => x[0] - y[0]).map(e => e[1]));
    assert.deepEqual(a.pos, b.pos);
    assert.deepEqual(a.tri, b.tri);
    for (const [key, chunk] of narrow.chunks) {
      assert.deepEqual(chunk.values, reference.chunks.get(key).values);
      assert.deepEqual(chunk.normals, reference.chunks.get(key).normals);
    }
  }
  assert.ok(narrow.bandStats && narrow.bandStats.points > 0, 'the last step used the narrow band');
});
