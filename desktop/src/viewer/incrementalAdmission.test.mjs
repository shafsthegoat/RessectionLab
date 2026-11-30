import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {sampleCavity} from './sourceCavityField.ts';

// Incremental admission must never drift: after a sequence of engine states the scene drawn by local
// updates equals a scene built once from the final state.
const grid = [36, 36, 36], gid = (x, y, z) => (x * grid[1] + y) * grid[2] + z, n = 4;
const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const regs = [{id: 1, name: 'Cerebral cortex', material: 'soft_tissue'}, {id: 2, name: 'Cerebral white matter', material: 'soft_tissue'},
  {id: 3, name: 'Tumour core', material: 'tumor'}];
const owner = new Uint16Array(grid[0] * grid[1] * grid[2]);
for (let x = 0; x < 36; x++) for (let y = 0; y < 36; y++) for (let z = 0; z <= 24; z++)
  owner[gid(x, y, z)] = z >= 22 ? 1 : Math.hypot(x - 18, y - 18, z - 14) < 5 ? 3 : 2;
const legacy = [];
for (let x = 0; x < 36; x++) for (let y = 0; y < 36; y++) for (let z = 0; z <= 24; z++)
  if (((x - 18) / 5) ** 2 + ((y - 18) / 5) ** 2 + ((z - 21) / 5) ** 2 <= 1) legacy.push(gid(x, y, z));

/** A view after `k` field strokes (spheres) on top of the whole-cell cavity removed before the field. */
function view(k) {
  const strokes = [[[23.2, 18, 18], 2.1], [[24.1, 19.3, 16.4], 1.7], [[13.4, 16.1, 17.2], 2.3], [[18, 24.2, 15.1], 1.9]].slice(0, k);
  const removed = new Set(legacy), emptied = [], cells = {};
  for (let x = 6; x < 30; x++) for (let y = 6; y < 30; y++) for (let z = 6; z <= 24; z++) {
    const cell = gid(x, y, z);
    if (removed.has(cell)) continue;
    const words = [0, 0]; let taken = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], bit = (a * n + b) * n + c;
      if (strokes.some(([q, r]) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) <= r)) taken++; else words[bit >>> 5] = (words[bit >>> 5] | (1 << (bit & 31))) >>> 0;
    }
    if (taken === 64) { removed.add(cell); emptied.push(cell); } else if (taken) cells[cell] = words;
  }
  return {stateId: 's' + k, scene: {sceneId: 'inc', shape: grid, affine: identity, regions: regs}, removed: [...removed], moved: [],
    cusaV4: {removalFieldV1: {cells, emptied: emptied.sort((a, b) => a - b), declaration: {subSamplesPerAxis: n}}}};
}
function scene() {
  const s = new OperativeSourceScene({assetName: 'inc', grid: {shape: grid, affine: identity}, surfaces: new Map(), outlines: {}, vessels: null, tracts: [], loadMs: 0},
    regs.map(r => ({name: r.name, displayKind: r.material === 'tumor' ? 'tumor' : r.id === 1 ? 'grayMatter' : 'whiteMatter'})), [0, 0, 1],
    () => new THREE.MeshStandardMaterial());
  s.setOwner(owner, regs);
  return s;
}
/** Drawn wall triangles with their per-vertex display attributes, as a sorted list (slot layout free). */
function drawn(s) {
  const [wall] = s.cavityMeshes, g = wall.geometry, index = g.index.array, out = [];
  const attrs = ['position', 'normal', 'wallTint', 'cavityKeep', 'cavityDepth', 'cavityOpen'].map(name => g.getAttribute(name));
  const end = Math.min(index.length, g.drawRange.count);
  for (let t = 0; t < end; t += 3) {
    const tri = [index[t], index[t + 1], index[t + 2]];
    if (tri[0] === tri[1] || tri[1] === tri[2] || tri[0] === tri[2]) continue;
    out.push(tri.map(v => attrs.map(a => Array.from({length: a.itemSize}, (_, i) => a.array[v * a.itemSize + i].toFixed(5)).join(',')).join('/')).join(';'));
  }
  return out.sort();
}

test('a field state admitted step by step draws exactly the wall and clip field of a fresh full build', () => {
  const live = scene();
  for (let k = 0; k <= 4; k++) live.update(view(k));
  assert.ok(live.fieldWallStats && live.fieldWallStats.chunks > 0);
  assert.ok(live.fieldWallStats.chunks < live.fieldWallStats.liveChunks, 'the last stroke re-extracts only some chunks');
  const fresh = scene();
  fresh.update(view(4));
  const a = drawn(live), b = drawn(fresh);
  assert.equal(a.length, b.length);
  assert.deepEqual(a, b);
  // The source-surface clip field is the same wherever it is sampled.
  for (let x = 8; x < 28; x += .37) for (const y of [12.3, 18, 21.6]) for (const z of [14.2, 19, 22.4, 24.1])
    assert.equal(sampleCavity(live.cavity.field, [x, y, z]), sampleCavity(fresh.cavity.field, [x, y, z]), `${x} ${y} ${z}`);
  // A repeated state (a held tool step with no removal) sends nothing and changes nothing.
  const before = live.fieldWallStats.updates;
  live.update({...view(4), stateId: 'held'});
  assert.equal(live.fieldWallStats.updates, before);
  live.dispose(); fresh.dispose();
});

test('the whole-cell cavity removed before the field stays drawn with the whole-cell smoothing', () => {
  const s = scene();
  s.update(view(0));
  const [wall] = s.cavityMeshes, p = wall.geometry.getAttribute('position'), keep = wall.geometry.getAttribute('cavityKeep');
  // Rounded, not cell boxes: no drawn vertex sits on a cell face corner line pattern; vertices spread off the
  // half-integer planes (a cell-box wall would put most vertices within 0.05 of x.5 on some axis).
  let onFace = 0, count = 0;
  for (let v = 0; v < p.count; v++) {
    if (keep.getX(v) < 0 || !(Math.abs(p.getX(v)) + Math.abs(p.getY(v)) + Math.abs(p.getZ(v)) > 0)) continue;
    count++;
    if ([p.getX(v), p.getY(v), p.getZ(v)].some(c => Math.abs(c - Math.round(c - .5) - .5) < .03)) onFace++;
  }
  assert.ok(count > 100 && onFace / count < .35, `${onFace} of ${count} on cell faces`);
  s.dispose();
});

test('identity alone never skips work: only a view that lists its changed fields does', async () => {
  const {unchangedFields} = await import('./incrementalAdmission.ts');
  assert.equal(unchangedFields({removed: []}, ['removed']), false);
  assert.equal(unchangedFields({changedFields: ['slots'], removed: []}, ['removed', 'moved']), true);
  assert.equal(unchangedFields({changedFields: ['slots', 'moved']}, ['removed', 'moved']), false);
});
