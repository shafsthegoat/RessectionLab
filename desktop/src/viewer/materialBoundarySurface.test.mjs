import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {buildMaterialBand, materialBoundaryOf, TETRAHEDRA} from './materialBoundarySurface.ts';

// A synthetic pia-clipped field: cortex (label 7) under a tilted planar pia, a spherical carve under it, and the
// registered pia as a triangulated plane (0.6 mm edges, wound outward).
const shape = [16, 16, 16], n = 4, h = 1 / n, q = (h / 2) / 127;
const id = (x, y, z) => (x * shape[1] + y) * shape[2] + z;
const normal = (() => { const v = [.15, -.1, 1], l = Math.hypot(...v); return v.map(c => c / l); })();
const piaDepth = (x, y, z) => 8.3 - (x * normal[0] + y * normal[1] + z * normal[2]); // positive under the pia (inside)
const carve = [8, 8, 7.6], radius = 1.7;
const sphere = p => Math.hypot(p[0] - carve[0], p[1] - carve[1], p[2] - carve[2]) - radius; // negative inside the carve
const labels = new Uint16Array(shape[0] * shape[1] * shape[2]);
for (let x = 0; x < 16; x++) for (let y = 0; y < 16; y++) for (let z = 0; z < 16; z++) if (piaDepth(x, y, z) > -1.2) labels[id(x, y, z)] = 7;
const clamp = d => Math.round(Math.max(-h / 2, Math.min(h / 2, d)) / q);

function rows(v2 = false) {
  const out = [];
  for (let x = 4; x <= 12; x++) for (let y = 4; y <= 12; y++) for (let z = 4; z <= 11; z++) {
    const label = labels[id(x, y, z)];
    if (!label) continue;
    const words = new Array(2).fill(0), pia = new Int8Array(64), uncut = new Int8Array(64);
    let crossed = false, all = true;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], k = (a * n + b) * n + c;
      pia[k] = clamp(piaDepth(...p));
      uncut[k] = clamp(sphere(p));
      if (pia[k] !== 127) crossed = true;
      const carved = sphere(p) <= 0;
      if (pia[k] > 0 && !carved) words[k >>> 5] |= 1 << (k & 31); else all = false;
    }
    for (let w = 0; w < 2; w++) words[w] >>>= 0;
    const row = [id(x, y, z), label, all ? null : words, crossed ? Buffer.from(pia.buffer).toString('base64') : null];
    if (v2) row.push(Buffer.from(uncut.buffer).toString('base64'));
    out.push(row);
  }
  return out;
}

function planarPia() {
  const e1 = (() => { const v = [1, 0, -normal[0] / normal[2]], l = Math.hypot(...v); return v.map(c => c / l); })();
  const e2 = [normal[1] * e1[2] - normal[2] * e1[1], normal[2] * e1[0] - normal[0] * e1[2], normal[0] * e1[1] - normal[1] * e1[0]];
  const centre = [8, 8, 0], k = (8.3 - (centre[0] * normal[0] + centre[1] * normal[1])) / normal[2];
  const base = [centre[0], centre[1], k];
  const m = 30, s = .6, positions = [], normals = [], triangles = [];
  for (let i = 0; i <= m; i++) for (let j = 0; j <= m; j++) {
    const u = (i - m / 2) * s + (j % 2) * .17, w = (j - m / 2) * s;
    positions.push(...[0, 1, 2].map(a => base[a] + u * e1[a] + w * e2[a]));
    normals.push(...normal);
  }
  const at = (i, j) => i * (m + 1) + j;
  for (let i = 0; i < m; i++) for (let j = 0; j < m; j++) {
    for (const t of [[at(i, j), at(i + 1, j), at(i + 1, j + 1)], [at(i, j), at(i + 1, j + 1), at(i, j + 1)]]) {
      const P = t.map(v => positions.slice(3 * v, 3 * v + 3));
      const u = P[1].map((c, a) => c - P[0][a]), w = P[2].map((c, a) => c - P[0][a]);
      const cross = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
      triangles.push(...(cross[0] * normal[0] + cross[1] * normal[1] + cross[2] * normal[2] > 0 ? t : [t[0], t[2], t[1]]));
    }
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)};
}
const pial = planarPia();

const input = (v2 = false) => ({shape, n, spacingMm: 1, quantumMm: q, rows: rows(v2), labels, pialRegions: new Set([7]), outward: normal,
  law: v2 ? 'pia-clipped-v2' : 'pia-clipped-v1', pialDepth: (x, y, z) => piaDepth(x, y, z), pial});

const patchPoint = (band, v) => {
  const f = band.patch.face[v], out = [0, 0, 0];
  for (let k = 0; k < 3; k++) { const i = pial.triangles[3 * f + k]; for (let a = 0; a < 3; a++) out[a] += band.patch.bary[3 * v + k] * pial.positions[3 * i + a]; }
  return out;
};

test('the wall is the piecewise-linear zero set of phi_uncut inside the pia (v1 staircase, v2 exact)', () => {
  for (const v2 of [false, true]) {
    const band = buildMaterialBand(input(v2));
    assert.ok(band.wall.length > 300, `${band.wall.length}`);
    const P = band.positions;
    let off = 0, above = 0;
    for (const v of new Set(band.wall)) {
      if (band.pialFace[v] >= 0) continue;
      const p = [P[3 * v], P[3 * v + 1], P[3 * v + 2]];
      if (piaDepth(...p) > .3) off = Math.max(off, Math.abs(sphere(p)));
      above = Math.min(above, piaDepth(...p));
    }
    // v1: the zero set of a binary field lies within one sub-sample of the carve. v2: the engine's int8 distance is
    // clamped to ±h/2, so along a cube's long diagonal its piecewise-linear zero set may sit up to ~0.1 mm off the
    // analytic sphere: that is the collision surface itself, which the wall reproduces exactly.
    assert.ok(off < (v2 ? .1 : .25), `${v2 ? 'v2' : 'v1'} wall off the carve by ${off}`);
    // Restricted to the lattice pia (which is within a quantum of the plane): nothing above the pia.
    // (the engine's lattice pia is clamped to ±h/2 and quantised: its zero set is up to ~0.03 mm off the true plane).
    assert.ok(above > -.04, `wall ${above} mm above the pia`);
  }
});

test('the pia is the source mesh: carved triangles are hidden and replaced by a clipped patch on the same plane', () => {
  const band = buildMaterialBand(input());
  assert.ok(band.hidden.length > 10 && band.patch.triangles.length > 30);
  let off = 0, inside = 0;
  for (let v = 0; v < band.patch.face.length; v++) {
    const p = patchPoint(band, v);
    off = Math.max(off, Math.abs(piaDepth(...p)));
    if (sphere(p) < -.25) inside++;
  }
  assert.ok(off < 1e-4, `patch off the source plane by ${off}`);
  assert.equal(inside, 0, 'no patch vertex deep inside the carve');
  // The planar pia against the engine's quantised lattice pia.
  assert.ok(band.stats.piaVsField.n > 50 && band.stats.piaVsField.max < .03, JSON.stringify(band.stats.piaVsField));
});

test('the weld: the wall with its strip is open only along the patch edge, which it shares vertex for vertex', () => {
  const band = buildMaterialBand(input(true));
  assert.equal(band.stats.weldedLoops, band.stats.pialLoops);
  assert.ok(band.stats.weldedLoops >= 1);
  const count = new Map(), dir = new Map();
  const key = (a, b) => a < b ? a + ',' + b : b + ',' + a;
  for (let t = 0; t < band.wall.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = band.wall[t + e], b = band.wall[t + (e + 1) % 3], k = key(a, b);
    count.set(k, (count.get(k) ?? 0) + 1); dir.set(k, (dir.get(k) ?? 0) + (a < b ? 1 : -1));
  }
  let inconsistent = 0, nonManifold = 0;
  const open = new Set();
  for (const [k, c] of count) {
    if (c > 2) nonManifold++;
    if (c === 2 && dir.get(k) !== 0) inconsistent++;
    if (c === 1) { const [a, b] = k.split(',').map(Number); assert.ok(band.pialFace[a] >= 0 && band.pialFace[b] >= 0, 'wall open off the weld'); open.add(k); }
  }
  assert.equal(inconsistent, 0);
  assert.ok(nonManifold <= 2, `${nonManifold}`);
  // The open edges are exactly the patch's clipped edges (by position, to float precision).
  const P = band.positions, T = band.patch.triangles, patchCount = new Map();
  for (let t = 0; t < T.length; t += 3) for (let e = 0; e < 3; e++) { const k = key(T[t + e], T[t + (e + 1) % 3]); patchCount.set(k, (patchCount.get(k) ?? 0) + 1); }
  const patchEdges = [...patchCount].filter(([, c]) => c === 1).map(([k]) => k.split(',').map(Number).map(v => patchPoint(band, v)));
  const close = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) < 1e-4;
  for (const k of open) {
    const [a, b] = k.split(',').map(Number).map(v => [P[3 * v], P[3 * v + 1], P[3 * v + 2]]);
    assert.ok(patchEdges.some(([p, q]) => (close(a, p) && close(b, q)) || (close(a, q) && close(b, p))), 'a weld edge is not a patch edge');
  }
});

test('the tetrahedra are the engine Kuhn split (corner c = 4i + 2j + k, all six around the 0-7 diagonal)', () => {
  assert.deepEqual(TETRAHEDRA, [[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7], [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]]);
});

test('the carved indicator marks carved samples and the opening above them', () => {
  const band = buildMaterialBand(input());
  const {values, size, origin, step} = band.carved;
  const at = p => values[(Math.round((p[0] - origin[0]) / step) * size[1] + Math.round((p[1] - origin[1]) / step)) * size[2] + Math.round((p[2] - origin[2]) / step)];
  assert.equal(at([8.125, 8.125, 7.625]), 1);
  assert.equal(at([5.125, 5.125, 5.125]), 0);
  assert.ok(at([8.125, 8.125, 8.625]) > .9); // 0.6 mm above the pia over the carve
});

test('materialBoundaryOf reads only the declared laws', () => {
  assert.equal(materialBoundaryOf({}), null);
  assert.equal(materialBoundaryOf({materialBoundaryV1: {schema: 'resectionlab.material-boundary-view.v1', materialBoundary: 'other', wordBits: 32}}), null);
  assert.ok(materialBoundaryOf({materialBoundaryV1: {schema: 'resectionlab.material-boundary-view.v1', materialBoundary: 'pia-clipped-v1', wordBits: 32, rows: []}}));
  assert.ok(materialBoundaryOf({materialBoundaryV1: {schema: 'resectionlab.material-boundary-view.v2', materialBoundary: 'pia-clipped-v2', wordBits: 32, rows: []}}));
  assert.equal(materialBoundaryOf({materialBoundaryV1: {schema: 'resectionlab.material-boundary-view.v1', materialBoundary: 'pia-clipped-v2', wordBits: 32, rows: []}}), null);
});

test('labels outside the brain (scalp, bone, dura) in the band are never carved or drawn', () => {
  const base = input();
  const bone = new Uint16Array(labels);
  const boneCells = [];
  for (let x = 6; x <= 9; x++) for (let y = 6; y <= 9; y++) for (const z of [14, 15]) if (piaDepth(x, y, z) < -3.5) { bone[id(x, y, z)] = 4; boneCells.push(id(x, y, z)); }
  assert.ok(boneCells.length > 4);
  const words = [0, 0];
  const rowsWithBone = [...base.rows, ...boneCells.map(c => [c, 4, words, null])].sort((a, b) => a[0] - b[0]);
  const pialDepth = (x, y, z, reach) => { const d = piaDepth(x, y, z); return Math.abs(d) <= reach ? d : null; };
  const drawn = buildMaterialBand({...base, pialDepth, labels: bone, rows: rowsWithBone, brainLabels: new Set([7])});
  const P = drawn.positions;
  for (let v = 0; v < P.length / 3; v++) assert.ok(!boneCells.includes(id(Math.round(P[3 * v]), Math.round(P[3 * v + 1]), Math.round(P[3 * v + 2]))));
});

const affine = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const regions = [{id: 7, name: 'Cerebral cortex', material: 'soft_tissue'}];
const surfaceCells = Int32Array.from({length: pial.positions.length / 3}, (_, i) => {
  const [x,y,z] = Array.from(pial.positions.subarray(3 * i, 3 * i + 3), Math.round);
  return x >= 0 && y >= 0 && z >= 0 && x < 16 && y < 16 && z < 16 ? id(x,y,z) : -1;
});
function materialScene() {
  const pia = {...pial, name: 'pial', layers: [regions[0].name], body: null, ownerCells: surfaceCells, cells: surfaceCells};
  const asset = {surfaces: new Map([['pial', pia]]), grid: {shape, affine}, outlines: {}, vessels: null, tracts: [],
    pialContactBound: true};
  const scene = new OperativeSourceScene(asset, [{name: regions[0].name, displayKind: 'grayMatter'}], normal,
    () => new THREE.MeshStandardMaterial());
  scene.setOwner(labels, regions);
  return scene;
}
function materialView(stateId) {
  const law = 'pia-clipped-v2';
  return {stateId, scene: {sceneId: 'coupon', shape, affine, regions}, removed: [], moved: [],
    cusaV4: {removalFieldV1: {declaration: {subSamplesPerAxis: n, materialBoundary: law}, cells: {}, emptied: []}},
    materialBoundaryV1: {schema: 'resectionlab.material-boundary-view.v2', sceneId: 'coupon', shape, affine,
      wordBits: 32, subSamplesPerAxis: n, pialDistanceQuantumMm: q, materialBoundary: law, rows: rows(true), bandDigest: 'cut'}};
}

test('wetting admission follows the displayed material topology, transport and shift', () => {
  const scene = materialScene(), original = materialView('initial'), material = original.materialBoundaryV1;
  const packet = {schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'coupon', originIndex: [6,6,6],
    elementCounts: [1,1,1], cellsPerElement: 4, motionBoundMm: .25,
    owners: [[id(8,8,8), 0]], elements: [[0, Array.from({length: 8}, () => [.25, 0, 0]).flat()]]};
  const held = {...original, stateId: 'held', cutBoundaryTransportV1: packet};
  try {
    scene.update(original);
    assert.ok(scene.materialBandParts.wall);
    assert.equal(scene.admittedCutWall(original), true);
    assert.equal(scene.admittedCutWall(held), false);
    scene.update(held);
    const shift = {grid: {data: new Uint8Array(32).fill(255), size: [2,2,2], origin: [0,0,0], step: 16, scale: .5}};
    scene.syncCavityShift(shift);
    assert.equal(scene.admittedCutWall(held), true);
    assert.equal(scene.admittedCutWall(original), false);
    assert.equal(scene.admittedCutWall({...held, cutBoundaryTransportV1: {...packet}}), false);
    assert.equal(scene.admittedCutWall({...held, materialBoundaryV1: {...material, bandDigest: 'another'}}), false);
    const invalid = {...held, cutBoundaryTransportV1: {...packet, sceneId: 'another'}};
    scene.update(invalid);
    assert.equal(scene.admittedCutWall(invalid), false);
  } finally { scene.dispose(); }
});

test('a visible clipped rim picks the retained owner of its original pial triangle', () => {
  const scene = materialScene(), view = materialView('cut');
  try {
    scene.update(view);
    scene.group.updateMatrixWorld(true);
    const {patch, result} = scene.materialBandParts;
    assert.ok(patch.userData.sourceSurface && scene.picks.includes(patch));
    const index = patch.geometry.index, positions = patch.geometry.getAttribute('position');
    const nrm = new THREE.Vector3(...normal);
    // Find a shared corner whose stored face differs from the source face of its clipped triangle.
    for (let f = 0; f < result.patch.sourceFaces.length; f++) {
      const source = result.patch.sourceFaces[f];
      const indices = [0, 1, 2].map(k => index.getX(3 * f + k));
      if (!indices.some(i => result.patch.face[i] !== source)) continue;
      const points = indices.map(i => new THREE.Vector3().fromBufferAttribute(positions, i));
      if (new THREE.Triangle(...points).getArea() < 1e-6) continue;
      const local = new THREE.Triangle(...points).getMidpoint(new THREE.Vector3());
      const centre = patch.localToWorld(local.clone());
      const ray = new THREE.Raycaster(centre.clone().addScaledVector(nrm, .06), nrm.clone().negate(), 0, .065);
      const hit = ray.intersectObjects(scene.picks, false)[0];
      if (hit?.object !== patch || hit.faceIndex !== f) continue;
      const sourceIndices = [...pial.triangles.subarray(3 * source, 3 * source + 3)];
      const byDistance = sourceIndices.filter(i => surfaceCells[i] >= 0).sort((a,b) =>
        local.distanceToSquared(new THREE.Vector3().fromArray(pial.positions, 3 * a)) -
        local.distanceToSquared(new THREE.Vector3().fromArray(pial.positions, 3 * b)));
      assert.ok(byDistance.length);
      assert.equal(scene.resolve(hit, cell => [cell, 0, 0]).cell, surfaceCells[byDistance[0]]);
      scene.pialSourceMesh.visible = false;
      assert.equal(scene.picks.includes(patch), false);
      return;
    }
    assert.fail('no retained shared-edge patch triangle was hit');
  } finally { scene.dispose(); }
});

test('a failed material worker drains the newest requested cut and ignores late replies', () => {
  const scene = materialScene(), initial = materialView('a');
  const next = {...initial, stateId: 'b', materialBoundaryV1: {...initial.materialBoundaryV1, bandDigest: 'new'}};
  const jobs = [];
  let worker;
  const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  const originalWorker = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  try {
    globalThis.window = new EventTarget();
    globalThis.Worker = class {
      constructor() { worker = this; }
      postMessage(job) { jobs.push(job); }
      terminate() { this.terminated = true; }
    };
    scene.update(initial);
    scene.update(next);
    assert.equal(scene.fieldWallPending, true);
    assert.equal(scene.admittedCutWall(next), false);
    assert.equal(jobs.filter(j => j.type === 'build').length, 1);
    worker.onmessage({data: {seq: 1, error: 'fixture worker failure'}});
    assert.equal(worker.terminated, true);
    assert.equal(scene.fieldWallPending, false);
    assert.equal(scene.admittedCutWall(next), true);
    assert.equal(scene.admittedCutWall(initial), false);
    assert.equal(scene.materialBandParts.result.digest, 'new');
    const result = scene.materialBandParts.result;
    worker.onmessage({data: {seq: 1, result}});
    assert.equal(scene.materialBandParts.result, result);
  } finally {
    scene.dispose();
    if (originalWindow) Object.defineProperty(globalThis, 'window', originalWindow); else delete globalThis.window;
    if (originalWorker) Object.defineProperty(globalThis, 'Worker', originalWorker); else delete globalThis.Worker;
  }
});

test('a material build failure reports the fallback and a later valid band recovers', () => {
  const scene = materialScene(), good = materialView('valid'), material = good.materialBoundaryV1;
  const damagedRows = material.rows.map(row => [row[0], row[1], row[2], '!', row[4]]);
  const bad = {...good, stateId: 'invalid', materialBoundaryV1: {...material, rows: damagedRows, bandDigest: 'broken'}};
  const errors = [];
  scene.onMaterialBandError = message => errors.push(message);
  try {
    scene.update(good);
    scene.update(bad);
    assert.equal(errors.length, 1);
    assert.equal(scene.materialBandParts, undefined);
    assert.equal(scene.fieldWallPending, false);
    assert.ok(scene.fieldWallStats);
    scene.update(bad);
    assert.equal(errors.length, 1);
    scene.update(good);
    assert.equal(scene.admittedCutWall(good), true);
  } finally { scene.dispose(); }
});
