import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {bodySurface, FreeBodies} from './freeBodies.ts';

// A curved vault in layers: scalp (1), skull (2), dura (3), brain (4), 1 mm cells.
const shape = [40, 40, 44], [nx, ny, nz] = shape, owner = new Uint16Array(nx * ny * nz);
const cellOf = (x, y, z) => (x * ny + y) * nz + z;
for (let x = 0; x < nx; x++) for (let y = 0; y < ny; y++) for (let z = 0; z < nz; z++) {
  const r = Math.hypot(x - 20, y - 20, z + 30);
  owner[cellOf(x, y, z)] = r < 59 ? 4 : r < 60 ? 3 : r < 65.3 ? 2 : r < 70 ? 1 : 0;
}
const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const source = {shape, affine: identity, owner, outward: [0, 0, 1], kindOf: l => ({1: 'scalp', 2: 'bone', 3: 'dura', 4: 'brain'})[l]};
/** The sub-samples of a label within `radius` of the axis (and above `floor`), as a round cut frees them. */
function core(radius, label, floor = -Infinity) {
  const cells = [], masks = [];
  for (let x = 0; x < nx; x++) for (let y = 0; y < ny; y++) for (let z = 0; z < nz; z++) {
    if (owner[cellOf(x, y, z)] !== label || z < floor) continue;
    const words = [0, 0];
    for (let b = 0; b < 64; b++) if (Math.hypot(x + ((b >> 4) + .5) / 4 - 20.5, y + ((b >> 2 & 3) + .5) / 4 - 20.5) < radius) words[b >> 5] |= 1 << (b & 31);
    if (words[0] || words[1]) { cells.push(cellOf(x, y, z)); masks.push(words[0] >>> 0, words[1] >>> 0); }
  }
  return {cells: Int32Array.from(cells), masks: Uint32Array.from(masks)};
}
/** Centre of the volume a drawn surface encloses, from tetrahedra about a point of it. */
function centre(s) {
  const all = [...s.sheet, ...s.wall], near = vertex(s, 0), sum = new THREE.Vector3();
  let volume = 0;
  for (let t = 0; t < all.length; t += 3) {
    const [a, b, c] = [0, 1, 2].map(k => new THREE.Vector3(...vertex(s, all[t + k]).map((p, i) => p - near[i]))), six = a.dot(b.clone().cross(c));
    volume += six; sum.addScaledVector(a.add(b).add(c), six / 4);
  }
  return sum.divideScalar(volume).toArray().map((v, i) => v + near[i]);
}
const vertex = (s, v) => [...s.positions.subarray(3 * v, 3 * v + 3)];
function closed(s) {
  const edges = new Map(), all = [...s.sheet, ...s.wall];
  for (let t = 0; t < all.length; t += 3) for (let k = 0; k < 3; k++) {
    const a = all[t + k], b = all[t + (k + 1) % 3], key = Math.min(a, b) + ':' + Math.max(a, b);
    edges.set(key, (edges.get(key) ?? 0) + (a < b ? 1 : -1));
  }
  return [...edges.values()].every(v => v === 0);
}

test('a bone core keeps the volume, the cut and the two tables it was freed with', () => {
  const s = bodySurface(core(5, 2), source);
  assert.ok(closed(s));
  assert.ok(Math.abs(s.volume / s.samples - 1) < .02, `${s.volume} of ${s.samples}`);
  // The sheet lies on the tables as closely as 1 mm labels can place them.
  const off = [...new Set(s.sheet)].map(v => { const [x, y, z] = vertex(s, v), r = Math.hypot(x - 20, y - 20, z + 30); return Math.min(Math.abs(r - 65.3), Math.abs(r - 60)); }).sort((a, b) => a - b);
  assert.ok(off[Math.floor(.95 * off.length)] < .6, `tables off by ${off[Math.floor(.95 * off.length)]}`);
  // Away from the tables the wall is the round cut, within a sub-sample.
  for (const v of new Set(s.wall)) {
    assert.ok(s.depth[v] > 0 && s.depth[v] < s.total[v]);
    if (s.depth[v] > 1 && s.depth[v] < s.total[v] - 1) assert.ok(Math.abs(Math.hypot(vertex(s, v)[0] - 20, vertex(s, v)[1] - 20) - 5) < .25);
  }
  assert.ok(Math.abs(Math.max(...s.total) - 5.3) < 1);
  // Normals point out of the bone.
  for (const v of new Set(s.sheet)) assert.ok((s.normals[3 * v + 2] > 0) === (Math.hypot(...vertex(s, v).map((p, a) => p - [20, 20, -30][a])) > 62.6));
});

test('no body is lost to the smoothing: a sub-sample, a cell of dura, a parted lump', () => {
  const at = cellOf(20, 20, 32);
  const speck = bodySurface({cells: Int32Array.of(at), masks: Uint32Array.of(1 << 21, 0)}, source);
  assert.ok(closed(speck) && Math.abs(speck.volume - 1) < .05, `${speck.volume}`);
  const leaf = bodySurface(core(3, 3), source);
  assert.ok(closed(leaf) && Math.abs(leaf.volume / leaf.samples - 1) < .1);
  // A cell anywhere on the 1 mm sheet, its neighbours cut or whole: drawn around its own middle, not beside it.
  for (let i = 0, n = 0; i < owner.length; i++) if (owner[i] === 3 && n++ % 37 === 0) for (const whole of [undefined, () => true]) {
    const s = bodySurface({cells: Int32Array.of(i), masks: Uint32Array.of(2 ** 32 - 1, 2 ** 32 - 1)}, {...source, whole});
    const cell = [Math.floor(i / (ny * nz)), Math.floor(i / nz) % ny, i % nz], middle = centre(s);
    assert.ok(closed(s) && Math.abs(s.volume / 64 - 1) < .06, `${s.volume}`);
    for (let a = 0; a < 3; a++) assert.ok(Math.abs(middle[a] - cell[a]) < 1e-3 && Math.abs(s.centroid[a] - cell[a]) < 1e-6, `${middle} for ${cell}`);
    for (let v = 0; v < s.positions.length / 3; v++) assert.ok(Math.hypot(...vertex(s, v).map((p, a) => Math.max(0, Math.abs(p - cell[a]) - .5))) < .75);
  }
  // Whole cells that parted from their bed: the 1 mm steps between them are smoothed like the labels'.
  const cells = [];
  for (let x = 0; x < nx; x++) for (let y = 0; y < ny; y++) for (let z = 0; z < 20; z++) if (Math.hypot(x - 20, y - 20, z - 12) < 5) cells.push(cellOf(x, y, z));
  const lump = {cells: Int32Array.from(cells), masks: new Uint32Array(2 * cells.length).fill(2 ** 32 - 1)};
  const s = bodySurface(lump, {...source, whole: () => true}), rough = bodySurface(lump, source);
  const spread = b => { const r = [...new Set(b.wall)].map(v => Math.hypot(...vertex(b, v).map((p, a) => p - [20, 20, 12][a]))), m = r.reduce((x, y) => x + y) / r.length; return Math.sqrt(r.reduce((x, y) => x + (y - m) ** 2, 0) / r.length); };
  assert.ok(closed(s) && Math.abs(s.volume / s.samples - 1) < .02);
  assert.ok(spread(s) < .12 && spread(s) < .6 * spread(rough), `${spread(s)} against ${spread(rough)}`);
});

test('bodies are built once, posed by one matrix, rebuilt when their cells change and gone with the state', () => {
  // A tilted, offset frame: the pose is applied in RAS and the geometry lives in voxel space.
  const affine = [[.9, .1, 0, -20], [-.1, .9, 0, 15], [0, 0, 1.1, 4], [0, 0, 0, 1]], id = 2 ** 20;
  const keys = Int32Array.of(cellOf(20, 20, 32), cellOf(20, 21, 32)), full = 2 ** 32 - 1;
  const bodyCellsV1 = {keys, rows: Uint32Array.of(id, full, full, id, full, full), width: 3};
  const pose = (z, angle) => ({keys: Int32Array.of(id), rows: Float64Array.of(1, 2, z, Math.sin(angle / 2), 0, 0, Math.cos(angle / 2), 0, 0, 0, 0, 0, 0), width: 13});
  const bodies = new FreeBodies(), made = [], dropped = [];
  let sources = 0;
  const update = view => bodies.update(view, affine, () => { sources++; return {...source, affine}; }, body => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(body.surface.positions, 3));
    const mesh = new THREE.Mesh(geometry);
    mesh.matrixAutoUpdate = false;
    made.push(mesh);
    return [mesh];
  }, body => dropped.push(...body.meshes));
  update({});
  assert.equal(bodies.drawn.size, 0);
  for (let i = 0; i < 4; i++) {
    update({bodyCellsV1, rigidBodies: pose(50 - i, .3 * i)});
    assert.equal(made.length, 1);
    const [{at, end, arm, cells, samples}] = bodies.placed();
    assert.deepEqual([cells, samples], [2, 128]);
    [1, 2, 50 - i].forEach((v, a) => assert.ok(Math.abs(at[a] - v) < .02, `${at}`));
    // Its farthest drawn point, turned with it about its centre.
    const reach = new THREE.Vector3(...arm).applyAxisAngle(new THREE.Vector3(1, 0, 0), .3 * i).add(new THREE.Vector3(...at));
    assert.ok(Math.hypot(...arm) > .9 && reach.distanceTo(new THREE.Vector3(...end)) < 5e-4, `${end}`);
    // A rest point: p + R (x - c0).
    const rest = v => new THREE.Vector3(...affine.slice(0, 3).map(r => r[0] * v[0] + r[1] * v[1] + r[2] * v[2] + r[3]));
    const want = rest([20, 22, 33]).sub(rest([20, 20.5, 32])).applyAxisAngle(new THREE.Vector3(1, 0, 0), .3 * i).add(new THREE.Vector3(1, 2, 50 - i));
    assert.ok(new THREE.Vector3(20, 22, 33).applyMatrix4(made[0].matrix).distanceTo(want) < 1e-9);
  }
  update({bodyCellsV1: {...bodyCellsV1, rows: Uint32Array.of(id, full, full, id, full, 0)}, rigidBodies: pose(47, 0)});
  assert.equal(made.length, 2);
  assert.deepEqual(dropped, [made[0]]);
  assert.equal(sources, 2);
  update({});
  assert.deepEqual(dropped, made);
  assert.equal(bodies.drawn.size, 0);
});
