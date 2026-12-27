import {syncNativeTile} from './nativeDisplacement.ts';
import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {buildMaterialBand, MaterialBandBuilder, materialBoundaryOf, runSteps, TETRAHEDRA} from './materialBoundarySurface.ts';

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
const labelsOf = labels;

const input = (v2 = false) => ({shape, n, spacingMm: 1, quantumMm: q, rows: rows(v2), labels, pialRegions: new Set([7]), outward: normal,
  law: v2 ? 'pia-clipped-v2' : 'pia-clipped-v1', pialDepth: (x, y, z) => piaDepth(x, y, z), pial});

const patchPoint = (band, v, source = pial) => {
  const f = band.patch.face[v], out = [0, 0, 0];
  for (let k = 0; k < 3; k++) { const i = source.triangles[3 * f + k]; for (let a = 0; a < 3; a++) out[a] += band.patch.bary[3 * v + k] * source.positions[3 * i + a]; }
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

  const hidden = new Set(band.hidden);
  const exterior = new THREE.Vector3(...normal), ray = new THREE.Ray();
  const corners = Array.from({length: 3}, () => new THREE.Vector3()), hit = new THREE.Vector3();
  const firstHit = (indices, point, omit = () => false) => {
    let depth = Infinity;
    for (let i = 0; i < indices.length; i += 3) {
      if (omit(i / 3)) continue;
      for (let k = 0; k < 3; k++) corners[k].fromArray(point(indices[i + k]));
      if (ray.intersectTriangle(...corners, true, hit)) depth = Math.min(depth, hit.distanceTo(ray.origin));
    }
    return depth;
  };
  const pointIn = (positions, v) => positions.subarray(3 * v, 3 * v + 3);
  ray.direction.copy(exterior).negate();
  for (const x of [7.75, 8, 8.25]) for (const y of [7.75, 8, 8.25]) {
    ray.origin.set(x, y, carve[2]);
    ray.origin.addScaledVector(exterior, 3 + piaDepth(x, y, carve[2]));
    assert.ok(Math.abs(firstHit(pial.triangles, v => pointIn(pial.positions, v)) - 3) < 1e-4);
    assert.equal(firstHit(pial.triangles, v => pointIn(pial.positions, v), face => hidden.has(face)), Infinity);
    assert.equal(firstHit(band.patch.triangles, v => patchPoint(band, v)), Infinity);
    const floor = firstHit(band.wall, v => pointIn(band.positions, v)) - 3;
    assert.ok(floor > 1.2 && floor < 2.2, `floor ${floor} mm below the aperture`);
  }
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

function sparseRim(cutBridgeLayer, sourceZ) {
  const latticePiaZ = 5.02, words = [0, 0], pia = new Int8Array(n ** 3);
  for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
    const k = (a * n + b) * n + c;
    pia[k] = clamp(latticePiaZ - (5 + (c + .5) / n - .5));
    const cut = b === 1 && (a === 0 || a === n - 1 || c === cutBridgeLayer);
    if (pia[k] > 0 && !cut) words[k >>> 5] |= 1 << (k & 31);
  }
  const positions = [], normals = [], triangles = [], side = 9;
  for (let a = 0; a < side; a++) for (let b = 0; b < side; b++) {
    positions.push(3.8 + .3 * a, 3.8 + .3 * b, sourceZ);
    normals.push(0, 0, 1);
    if (a + 1 < side && b + 1 < side) {
      const i = a * side + b;
      triangles.push(i, i + side, i + side + 1, i, i + side + 1, i + 1);
    }
  }
  return {shape, n, spacingMm: 1, quantumMm: q, labels, pialRegions: new Set([7]),
    law: 'pia-clipped-v1', outward: [0, 0, 1], pialDepth: (_x, _y, z) => latticePiaZ - z,
    rows: [[id(5, 5, 5), 7, words.map(w => w >>> 0), Buffer.from(pia).toString('base64')]],
    pial: {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)}};
}

for (const [rim, bridgeLayer, pialLoops, wallLoops] of [['split', 1, 2, 1], ['merged', 0, 1, 2]]) {
  test(`a shifted pia with a ${rim} rim leaves the measured v1 wall and clipped openings exposed`, () => {
    // The two sample columns are joined at exactly one depth. Shifting the source pia inward can therefore
    // change how many apertures the source patch has while the lattice wall still has its original rim(s).
    const base = sparseRim(bridgeLayer, 4.7);
    const band = buildMaterialBand(base);
    const measured = buildMaterialBand({...base, pial: undefined});
    assert.equal(band.stats.pialLoops, pialLoops);
    assert.equal(band.stats.wallLoops, wallLoops);
    assert.ok(measured.wall.length > 0);
    assert.ok(band.hidden.length > 0 && band.patch.triangles.length > 0);
    assert.equal(band.stats.capTriangles, 0, 'no closure across an unmatched pial opening');
    assert.equal(band.stats.weldTriangles, 0, 'no bridge across split or merged rims');
    assert.deepEqual(band.wall, measured.wall);
    assert.deepEqual(band.positions, measured.positions);
    assert.deepEqual(band.vertexNodes, measured.vertexNodes);
    assert.deepEqual(band.vertexWeights, measured.vertexWeights);
    assert.deepEqual(band.carved, measured.carved);

    const hidden = new Set(band.hidden), {pial} = base;
    const contains = (x, y) => {
      const p = new THREE.Vector3(x, y, 4.7);
      const check = (indices, point, skip = () => false) => {
        for (let i = 0; i < indices.length; i += 3) {
          if (skip(i / 3)) continue;
          const triangle = new THREE.Triangle(point(indices[i]), point(indices[i + 1]), point(indices[i + 2]));
          if (triangle.containsPoint(p)) return true;
        }
        return false;
      };
      return check(pial.triangles, v => new THREE.Vector3().fromArray(pial.positions, 3 * v), f => hidden.has(f)) ||
        check(band.patch.triangles, v => new THREE.Vector3().fromArray(patchPoint(band, v, pial)));
    };
    assert.equal(contains(4.625, 4.875), false);
    assert.equal(contains(5.375, 4.875), false);
    assert.equal(contains(5, 4.875), rim === 'split');
    assert.equal(contains(5, 5.375), true);
    const builder = new MaterialBandBuilder(base);
    assertSameBand(band, builder.build(base.rows, base.quantumMm, base.law), 'shifted sparse rim');
  });
}

test('a slightly shifted pia still welds a corresponding sparse v1 rim', () => {
  const band = buildMaterialBand(sparseRim(1, 5.1));
  assert.equal(band.stats.pialLoops, 1);
  assert.equal(band.stats.wallLoops, 1);
  assert.equal(band.stats.weldedLoops, 1);
  assert.ok(band.stats.weldTriangles > 0);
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
  const pia = {...pial, name: 'pial', layers: [regions[0].name], body: null, ownerCells: surfaceCells, cells: surfaceCells,
    sourceDigests: {positions: 'p', triangles: 't', ownerCells: 'o'}};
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

test('episode fields match a fresh cavity, pia and transported wall through removal, relocation and endpoint flush', async () => {
  const {EpisodeFieldConsumer, episodeViewFields} = await import('../surgical-episode.ts');
  const {FIELD_PIAL_POSITIONS, RECORD_FULL, RECORD_RANGES} = await import('../surgical-state-stream.ts');
  const {prepareEpisodePia} = await import('./episodePialRows.ts');
  const {prepareEpisodeWallPose, wallPoseInput} = await import('./materialBoundaryDisplay.ts');
  const field = FIELD_PIAL_POSITIONS, consumer = new EpisodeFieldConsumer();
  const row = (vertex, lift) => [vertex, pial.positions[3 * vertex], pial.positions[3 * vertex + 1], pial.positions[3 * vertex + 2] + lift];
  const packed = rows => {
    const bytes = Buffer.alloc(rows.length * 16);
    rows.forEach(([id, ...xyz], i) => {
      bytes.writeUInt32LE(id, i * 16);
      xyz.forEach((value, axis) => bytes.writeFloatLE(value, i * 16 + (axis + 1) * 4));
    });
    return bytes;
  };
  const start = {schema: 'resectionlab.source-pial-boundary.v1', positionsSha256: 'p', trianglesSha256: 't', ownersSha256: 'o',
    positionsByVertexLE: packed([row(3, .125), row(8, .125)]).toString('base64')};
  const view = materialView('opening'), scene = materialScene();
  const cut = (x, y) => ({schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'coupon', originIndex: [6,6,6],
    elementCounts: [1,1,1], cellsPerElement: 4, motionBoundMm: 1,
    owners: [[id(8,8,8), 0]], elements: [[0, Array.from({length: 8}, () => [x, y, 0]).flat()]]});
  const steps = [
    {rows: [row(3, .2), row(100, .125)], band: view.materialBoundaryV1.rows, transport: cut(.1, 0)},
    {rows: [row(3, .25)], ranges: [0, 1], band: view.materialBoundaryV1.rows.slice(1), removed: [id(8, 8, 8)], transport: cut(.1, 0)},
    {rows: [row(9, .5)], ranges: [2, 1], count: 3, moved: [[id(8, 8, 7), id(7, 8, 7)]], transport: cut(.2, .3)},
    {rows: [row(3, .25), row(100, .125), row(9, .5)], count: 3,
      band: carveRows({centre:[9,8,7.6],radius:1.6,box:[[6,4,4],[13,12,11]],law:'pia-clipped-v2'}),
      transport: {...cut(.2, .3), originIndex:[7,6,6]}},
    {rows: [row(100, 0)], ranges: [1, 1], count: 3, transport: {...cut(.25, .3), originIndex:[7,6,6]}, final: true},
  ];
  const compareMesh = (actual, expected) => {
    assert.ok(actual && expected);
    assert.deepEqual(actual.geometry.index.array, expected.geometry.index.array);
    for (const [name, attribute] of Object.entries(expected.geometry.attributes)) {
      const values = actual.geometry.getAttribute(name).array;
      assert.equal(values.length, attribute.array.length, name);
      assert.equal(values.findIndex((value, i) => !Object.is(value, attribute.array[i])), -1, name);
    }
  };
  let current = view;
  try {
    for (const [i, step] of steps.entries()) {
      const data = Uint32Array.from(new Uint32Array(packed(step.rows).buffer));
      const revision = i + 1;
      const record = {field, op: step.ranges ? RECORD_RANGES : RECORD_FULL, width: 4, rows: step.count ?? 2,
        revision, base: i, ranges: step.ranges && Uint32Array.from(step.ranges), data};
      const taken = consumer.take({revision, base: i, records: [record], final: !!step.final});
      if (step.band) current = {...current, materialBoundaryV1: {...current.materialBoundaryV1, rows: step.band, bandDigest: `band-${i}`}};
      current = {...current, stateId: `episode:test:${revision}`, removed: step.removed ?? current.removed,
        moved: step.moved ?? current.moved, cutBoundaryTransportV1: step.transport,
        episodeDisplay: {episodeId: 'test', revision, fieldRevisions: {materialBoundaryV1: revision}}};
      const incremental = {...current, ...episodeViewFields(consumer.buffers, taken.changed, start, false, record)};
      scene.update(incremental);
      const fresh = materialScene();
      try {
        fresh.update({...current, ...episodeViewFields(consumer.buffers, taken.changed, start)});
        assertSameBand(fresh.materialBandParts.result, scene.materialBandParts.result, `episode FIELD ${revision}`);
        assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data, fresh.cavity.uniforms.uCavity.value.image.data);
        for (const name of ['wall', 'patch']) compareMesh(scene.materialBandParts[name], fresh.materialBandParts[name]);
        compareMesh(scene.pialSourceMesh, fresh.pialSourceMesh);
        const pia = fresh.pialSourceMesh.geometry;
        const prepared = prepareEpisodePia(incremental.sourcePialBoundaryV1,
          {...pial, digests: {positions: 'p', triangles: 't', ownerCells: 'o'}});
        assert.deepEqual(prepared.positions, pia.getAttribute('position').array);
        assert.deepEqual(prepared.normals, pia.getAttribute('normal').array);
        const {input,weld,transfer} = wallPoseInput(fresh.materialBandParts.result,{geometry:pia,triangles:pial.triangles});
        const request = structuredClone({type:'band-pose',seq:revision,input,weld,packet:step.transport,
          sceneId:'coupon',shape,affine,grid:null}, {transfer});
        const wallPose = prepareEpisodeWallPose(request), wall = fresh.materialBandParts.wall.geometry;
        assert.deepEqual(wallPose.motion, wall.getAttribute('cutWallMotion').array);
        assert.deepEqual(wallPose.posedNormal, wall.getAttribute('cutWallNormal').array);
        if (step.final) assert.equal(scene.pialAdmission.incremental, 1);
      } finally { fresh.dispose(); }
    }
  } finally { scene.dispose(); }
});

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

// The incremental builder against the reference build, byte for byte after every edit batch: a carve that moves and
// grows (rows change and appear), a band box that grows and shrinks, dropped rows, an empty batch, and each law.
function carveRows({centre, radius, box: [b0, b1], law}, labels = labelsOf) {
  const front = law !== 'pia-clipped-v1', out = [];
  const carvedAt = p => Math.hypot(p[0] - centre[0], p[1] - centre[1], p[2] - centre[2]) - radius;
  for (let x = b0[0]; x <= b1[0]; x++) for (let y = b0[1]; y <= b1[1]; y++) for (let z = b0[2]; z <= b1[2]; z++) {
    const label = labels[id(x, y, z)];
    if (!label) continue;
    const words = new Array(2).fill(0), pia = new Int8Array(64), uncut = new Int8Array(64);
    let crossed = false, all = true, front0 = true;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], k = (a * n + b) * n + c;
      pia[k] = clamp(piaDepth(...p));
      uncut[k] = clamp(carvedAt(p));
      if (uncut[k] !== 127) front0 = false;
      if (pia[k] !== 127) crossed = true;
      if (pia[k] > 0 && carvedAt(p) > 0) words[k >>> 5] |= 1 << (k & 31); else all = false;
    }
    for (let w = 0; w < 2; w++) words[w] >>>= 0;
    // Vessel-like cells (label 9 in a corner) and cells without pial distances exercise the computed pia.
    const row = [id(x, y, z), label, all ? null : words, crossed && (x + y) % 5 ? Buffer.from(pia.buffer).toString('base64') : null];
    if (front) row.push(front0 ? null : Buffer.from(uncut.buffer).toString('base64'));
    out.push(row);
  }
  return out;
}
const edits = (before, after) => {
  const held = new Map(before.map(r => [r[0], JSON.stringify(r)]));
  const next = new Set(after.map(r => r[0]));
  return {set: after.filter(r => held.get(r[0]) !== JSON.stringify(r)), drop: [...held.keys()].filter(c => !next.has(c))};
};
const BAND_ARRAYS = band => ({positions: band.positions, normals: band.normals, owners: band.owners, vertexNodes: band.vertexNodes,
  vertexWeights: band.vertexWeights, pialFace: band.pialFace, pialBary: band.pialBary, wall: band.wall, nodePositions: band.nodes.positions,
  nodeOwners: band.nodes.owners, patchFace: band.patch.face, patchBary: band.patch.bary, patchTriangles: band.patch.triangles,
  patchSourceFaces: band.patch.sourceFaces, hidden: band.hidden, carved: band.carved.values});
function assertSameBand(full, inc, label) {
  const a = BAND_ARRAYS(full), b = BAND_ARRAYS(inc);
  for (const k of Object.keys(a)) {
    assert.equal(a[k].constructor, b[k].constructor, `${label}: ${k} type`);
    assert.ok(Buffer.from(a[k].buffer, a[k].byteOffset, a[k].byteLength).equals(Buffer.from(b[k].buffer, b[k].byteOffset, b[k].byteLength)), `${label}: ${k} bytes differ`);
  }
  assert.deepEqual([inc.carved.size, inc.carved.origin, inc.carved.step], [full.carved.size, full.carved.origin, full.carved.step], `${label}: carved box`);
  for (const k of ['rows', 'shellCells', 'latticePoints', 'vertices', 'wallTriangles', 'patchTriangles', 'carvedSamples'])
    assert.equal(inc.stats[k], full.stats[k], `${label}: stats.${k}`);
}

// An unlabelled column through the cortex beside the carve (cells (10, 8, z), z 4..9).
function withVacancy(labels) {
  const out = labels.slice();
  for (let z = 4; z <= 9; z++) out[id(10, 8, z)] = 0;
  return out;
}

// The engine's `march_tetrahedra` (surgical_material_boundary.py): the zero set of f in each tetrahedron of the
// six-tetrahedron split, its polygon clipped by g > 0 (strict). Lattice coordinates of a (sx, sy, sz) box.
function engineMarch(f, g, size, known) {
  const [sx, sy, sz] = size, at = (x, y, z) => (x * sy + y) * sz + z, vertices = [], triangles = [];
  const corners = [0, 1, 2, 3, 4, 5, 6, 7].map(c => [c >> 2 & 1, c >> 1 & 1, c & 1]);
  for (let x = 0; x + 1 < sx; x++) for (let y = 0; y + 1 < sy; y++) for (let z = 0; z + 1 < sz; z++) {
    const idx = corners.map(([i, j, k]) => at(x + i, y + j, z + k));
    if (idx.some(i => !known[i])) continue;
    for (const tet of TETRAHEDRA) {
      const fv = tet.map(c => f[idx[c]]), gv = tet.map(c => g[idx[c]]), xs = tet.map(c => [x + corners[c][0], y + corners[c][1], z + corners[c][2]]);
      const inside = [0, 1, 2, 3].filter(k => fv[k] > 0), outside = [0, 1, 2, 3].filter(k => !(fv[k] > 0));
      if (!inside.length || !outside.length || !gv.some(v => v > 0)) continue;
      const edges = inside.length === 2 ? [[inside[0], outside[0]], [inside[0], outside[1]], [inside[1], outside[1]], [inside[1], outside[0]]]
        : inside.length === 1 ? outside.map(o => [inside[0], o]) : inside.map(o => [outside[0], o]);
      const polygon = edges.map(([a, b]) => { const t = fv[a] / (fv[a] - fv[b]); return [xs[a].map((c, i) => c + t * (xs[b][i] - c)), gv[a] + t * (gv[b] - gv[a])]; });
      const clipped = [];
      polygon.forEach(([p, v], i) => {
        const [next, nv] = polygon[(i + 1) % polygon.length];
        if (v > 0) clipped.push(p);
        if ((v > 0) !== (nv > 0)) { const t = v / (v - nv); clipped.push(p.map((c, a) => c + t * (next[a] - c))); }
      });
      if (clipped.length < 3) continue;
      vertices.push(...clipped);
      for (let i = 1; i + 1 < clipped.length; i++) triangles.push([clipped[0], clipped[i], clipped[i + 1]]);
    }
  }
  return {vertices, triangles};
}

// Distance from p to triangle abc (closest point by Voronoi region).
function pointTriangle(p, a, b, c) {
  const sub = (u, v) => [u[0] - v[0], u[1] - v[1], u[2] - v[2]], dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
  const at = q => Math.hypot(...sub(p, q));
  const ab = sub(b, a), ac = sub(c, a), ap = sub(p, a), d1 = dot(ab, ap), d2 = dot(ac, ap);
  if (d1 <= 0 && d2 <= 0) return at(a);
  const bp = sub(p, b), d3 = dot(ab, bp), d4 = dot(ac, bp);
  if (d3 >= 0 && d4 <= d3) return at(b);
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) { const v = d1 / (d1 - d3); return at(a.map((t, i) => t + v * ab[i])); }
  const cp = sub(p, c), d5 = dot(ab, cp), d6 = dot(ac, cp);
  if (d6 >= 0 && d5 <= d6) return at(c);
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) { const w = d2 / (d2 - d6); return at(a.map((t, i) => t + w * ac[i])); }
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) { const w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); return at(b.map((t, i) => t + w * (c[i] - t))); }
  const den = 1 / (va + vb + vc), v = vb * den, w = vc * den;
  return at(a.map((t, i) => t + ab[i] * v + ac[i] * w));
}

test('under pia-clipped-v3 an unlabelled cell carries -clamp for both fields and the wall is the engine\'s drawn zero set', async () => {
  const {bandLattice} = await import('./materialBoundarySurface.ts');
  const vacancy = withVacancy(labels), half = 127 * q;
  const step = {centre: [9.4, 8.2, 7.4], radius: 1.6, box: [[5, 5, 4], [12, 11, 10]]};
  const base = {shape, n, spacingMm: 1, labels: vacancy, pialRegions: new Set([7]), outward: normal, pialDepth: (x, y, z) => piaDepth(x, y, z), pial};
  const rows = carveRows({...step, law: 'pia-clipped-v3'}, vacancy);
  const input = {...base, rows, quantumMm: q, law: 'pia-clipped-v3'};
  const L = bandLattice(input), {lattice} = L, [sx, sy, sz] = lattice.size, rowOf = new Map(rows.map(r => [r[0], r]));
  const decode = (text, fill) => text ? new Int8Array(Buffer.from(text, 'base64')) : new Int8Array(64).fill(fill);
  let unlabelled = 0, labelled = 0, exterior = 0;
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
    const i = lattice.index(x, y, z);
    if (!L.known[i]) continue;
    const g = [x, y, z].map((t, a) => lattice.g0[a] + t), cell = id(...g.map(t => Math.floor(t / n))), k = ((g[0] % n) * n + g[1] % n) * n + g[2] % n;
    const u = Math.round(L.uncut[i] / q), p = Math.round(L.pia[i] / q);
    if (!vacancy[cell]) { unlabelled++; assert.deepEqual([u, p], [-127, -127], `unlabelled cell ${cell}`); continue; }
    const row = rowOf.get(cell);
    if (!row) continue;  // a labelled shell cell: no engine row (outside the band)
    labelled++;
    // Removed whole: nothing retained, no uncut row, some sub-sample inside the pia. A row wholly outside the pia
    // (exterior: its pia-clipped mask retains nothing either) is present and carries +127.
    const removed = row[2] !== null && row[2].every(w => w === 0) && !row[4] && decode(row[3], 127).some(v => v > 0);
    if (row[2] !== null && row[2].every(w => w === 0) && !decode(row[3], 127).some(v => v > 0)) exterior++;
    assert.deepEqual([u, p], [decode(row[4], removed ? -127 : 127)[k], decode(row[3], 127)[k]], `row cell ${cell} sample ${k}`);
  }
  assert.ok(unlabelled >= 6 * 64 && labelled > 100 * 64 && exterior > 0, `${unlabelled} unlabelled, ${labelled} row, ${exterior} exterior samples`);
  // The drawn wall (without the weld strip) against the engine's zero set of the same lattice, as surfaces.
  const band = buildMaterialBand(input), marched = engineMarch(L.uncut, L.pia, lattice.size, L.known);
  const voxel = p => p.map((t, a) => lattice.coordinate(t, a));
  const engine = marched.vertices.map(voxel), engineTris = marched.triangles.map(t => t.map(voxel));
  const drawn = [], drawnTris = [], point = v => [0, 1, 2].map(a => band.positions[3 * v + a]);
  for (let t = 0; t < band.wall.length; t += 3) {
    const tri = [band.wall[t], band.wall[t + 1], band.wall[t + 2]];
    if (tri.some(v => band.pialFace[v] >= 0)) continue;  // the weld strip
    drawnTris.push(tri.map(point));
  }
  for (const v of new Set(band.wall)) if (band.pialFace[v] < 0) drawn.push(point(v));
  const toSurface = (p, tris) => { let best = Infinity; for (const [a, b, c] of tris) best = Math.min(best, pointTriangle(p, a, b, c)); return best; };
  const sorted = d => d.sort((a, b) => a - b);
  const engineToDrawn = sorted(engine.map(p => toSurface(p, drawnTris))), drawnToEngine = sorted(drawn.map(p => toSurface(p, engineTris)));
  assert.ok(engine.length > 200 && drawn.length > 100, `${engine.length} engine, ${drawn.length} drawn vertices`);
  assert.ok(engineToDrawn.at(-1) < .05 && drawnToEngine.at(-1) < .05, `max ${engineToDrawn.at(-1)} / ${drawnToEngine.at(-1)} mm`);
  // Where both fields cross zero together (cortex against the vacancy, on the face between the cells) the engine keeps
  // neither surface (its clip is g > 0), and neither does the band: no drawn wall triangle has all three vertices on
  // phi_pia = 0.
  const piaAt = v => { let g = 0; for (let k = 0; k < 4; k++) { const node = band.vertexNodes[4 * v + k]; if (node < 0) continue;
    const l = [0, 1, 2].map(a => Math.round((band.nodes.positions[3 * node + a] + .5) * n - .5 - lattice.g0[a])); g += band.vertexWeights[4 * v + k] * L.pia[lattice.index(...l)]; } return g; };
  for (let t = 0; t < band.wall.length; t += 3) {
    const tri = [band.wall[t], band.wall[t + 1], band.wall[t + 2]];
    if (tri.some(v => band.pialFace[v] >= 0)) continue;
    assert.ok(tri.some(v => Math.abs(piaAt(v)) > 1e-6), `a wall triangle on phi_pia = 0 at ${point(tri[0])}`);
  }
  // Nothing is drawn inside the vacancy column: no wall vertex lies strictly inside an unlabelled cell.
  for (const p of drawn) {
    const inner = p.every(t => Math.abs(t - Math.round(t)) < .5 - 1e-6);
    if (inner) assert.notEqual(vacancy[id(...p.map(Math.round))], 0, `a wall vertex inside the vacancy at ${p}`);
  }
});

test('the incremental band build gives the reference build\'s bytes after every edit batch, under each law', () => {
  const labelsWithVessel = labels.slice();
  for (let x = 4; x <= 6; x++) for (let y = 4; y <= 6; y++) for (let z = 4; z <= 8; z++) if (labelsWithVessel[id(x, y, z)]) labelsWithVessel[id(x, y, z)] = 9;
  // A source vacancy (unlabelled column) beside the carve: the engine's values under v3 (-clamp for both fields).
  const labelsWithVacancy = withVacancy(labels);
  const steps = [
    {centre: [8, 8, 7.6], radius: 1.2, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.3, 8, 7.4], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]},   // the carve grows: changed rows, same box
    {centre: [8.3, 8, 7.4], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]},   // nothing changed
    {centre: [8.8, 8.2, 7.2], radius: 1.7, box: [[5, 5, 4], [12, 11, 10]]}, // the box grows along x
    {centre: [9.2, 8.6, 7.0], radius: 1.9, box: [[5, 5, 4], [12, 12, 11]]}, // grows again, carve moves
    {centre: [9.2, 8.6, 7.0], radius: 1.9, box: [[6, 5, 4], [12, 12, 11]]}, // rows dropped: the box shrinks
    {centre: [9.4, 8.6, 6.9], radius: 2.0, box: [[6, 5, 4], [12, 12, 11]]}, // a small change in the shrunken box
  ];
  for (const law of ['pia-clipped-v1', 'pia-clipped-v2', 'pia-clipped-v3']) {
    for (const regionLabels of [labels, labelsWithVessel, labelsWithVacancy]) {
      const base = {shape, n, spacingMm: 1, labels: regionLabels, pialRegions: new Set([7]), brainLabels: new Set([7, 9]), outward: normal,
        pialDepth: (x, y, z) => piaDepth(x, y, z), pial};
      const builder = new MaterialBandBuilder(base);
      let held = [];
      for (const [i, step] of steps.entries()) {
        const rows = carveRows({...step, law}, regionLabels);
        const label = `${law}${regionLabels === labels ? '' : regionLabels === labelsWithVessel ? ' with vessel cells' : ' with a vacancy'} step ${i}`;
        const inc = i === 0 ? builder.build(rows, q, law) : builder.apply({...edits(held, rows), quantumMm: q, law});
        const full = buildMaterialBand({...base, rows, quantumMm: q, law});
        assert.ok(full.wall.length > 100, `${label}: a wall (${full.wall.length})`);
        assertSameBand(full, inc, label);
        if (i === 2) assert.equal(builder.last.cells, 0, `${label}: an empty batch rewrites nothing`);
        if (i === 1 || i === 6) assert.equal(builder.last.mode, 'local', `${label}: the same box is updated locally`);
        if (i === 3 || i === 5) assert.equal(builder.last.mode, 'full', `${label}: a new box is refilled`);
        held = rows;
      }
    }
  }
});

test('native binary band keeps every reference byte over empty, distant, growing and shrinking carves', () => {
  const base = {shape, n, spacingMm: 1, labels, pialRegions: new Set([7]), outward: normal, pialDepth: piaDepth, pial};
  const builder = new MaterialBandBuilder(base), law = 'pia-clipped-v1';
  let held = [];
  for (const [centre, radius, upper] of [[[5, 5, 7], 0, 11], [[5, 5, 7], 1, 11], [[10, 9, 7], 1, 11],
      [[10, 9, 7], 2, 13], [[6, 6, 7], 1.2, 9], [[6, 6, 7], 0, 9]]) {
    const rows = carveRows({centre, radius, box: [[3, 3, 4], [upper, upper, 10]], law});
    const full = buildMaterialBand({...base, rows, quantumMm: q, law});
    const inc = builder.apply({...edits(held, rows), quantumMm: q, law, nativeCortex: true});
    assertSameBand(full, inc, 'native v1 ' + centre);
    held = rows;
  }
});

test('a changed quantum or law starts the incremental build over and still matches the reference', () => {
  const base = {shape, n, spacingMm: 1, labels, pialRegions: new Set([7]), outward: normal, pialDepth: (x, y, z) => piaDepth(x, y, z), pial};
  const builder = new MaterialBandBuilder(base);
  const step = {centre: [8, 8, 7.6], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]};
  const v1 = carveRows({...step, law: 'pia-clipped-v1'}), v3 = carveRows({...step, law: 'pia-clipped-v3'});
  assertSameBand(buildMaterialBand({...base, rows: v1, quantumMm: q, law: 'pia-clipped-v1'}), builder.build(v1, q, 'pia-clipped-v1'), 'v1');
  assertSameBand(buildMaterialBand({...base, rows: v3, quantumMm: q, law: 'pia-clipped-v3'}),
    builder.apply({...edits(v1, v3), quantumMm: q, law: 'pia-clipped-v3'}), 'v1 to v3');
  assert.equal(builder.last.mode, 'full');
  assertSameBand(buildMaterialBand({...base, rows: v3, quantumMm: q * 2, law: 'pia-clipped-v3'}),
    builder.apply({set: [], drop: [], quantumMm: q * 2, law: 'pia-clipped-v3'}), 'quantum doubled');
});

// Edits staged together, and a surface stopped at a phase boundary with newer edits staged on top (the band worker's
// merge, `MaterialBandScheduler`): the surface of the union is still the reference build of the newest rows.
test('staged edits and stopped surfaces build the reference band of the newest rows', async () => {
  const {MaterialBandScheduler} = await import('./materialBandScheduler.ts');
  const steps = [
    {centre: [8, 8, 7.6], radius: 1.2, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.3, 8, 7.4], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.8, 8.2, 7.2], radius: 1.7, box: [[5, 5, 4], [12, 11, 10]]},
    {centre: [9.2, 8.6, 7.0], radius: 1.9, box: [[5, 5, 4], [12, 12, 11]]},
    {centre: [9.4, 8.6, 6.9], radius: 2.0, box: [[5, 5, 4], [12, 12, 11]]},
    {centre: [9.6, 8.7, 6.8], radius: 2.1, box: [[5, 5, 4], [12, 12, 11]]},
  ];
  for (const law of ['pia-clipped-v1', 'pia-clipped-v3']) {
    const base = {shape, n, spacingMm: 1, labels, pialRegions: new Set([7]), brainLabels: new Set([7, 9]), outward: normal,
      pialDepth: (x, y, z) => piaDepth(x, y, z), pial};
    const rowsAt = steps.map(step => carveRows({...step, law}));
    const reference = i => buildMaterialBand({...base, rows: rowsAt[i], quantumMm: q, law});
    const edit = i => ({...edits(rowsAt[i - 1], rowsAt[i]), quantumMm: q, law});
    // Stopped after phase (b), then after phase (a), each time with the next edit staged on top.
    for (const stopAfter of [1, 2]) {
      const builder = new MaterialBandBuilder(base);
      builder.build(rowsAt[0], q, law);
      builder.stage(edit(1));
      const stopped = builder.surfaceSteps();
      for (let k = 0; k < stopAfter; k++) assert.equal(stopped.next().done, false);
      builder.stage(edit(2));
      assertSameBand(reference(2), runSteps(builder.surfaceSteps()), `${law} stopped after ${stopAfter} phase(s)`);
      // Two batches staged before one surface, then a local edit: the kept clip entries cover both batches.
      builder.stage(edit(3)); builder.stage(edit(4));
      assertSameBand(reference(4), runSteps(builder.surfaceSteps()), `${law} two staged batches`);
      assertSameBand(reference(5), builder.apply(edit(5)), `${law} after the merge`);
    }
    // The scheduler: edits arriving during a surface are built together next; every posted result is the reference
    // band of its newest edit's rows, and the newest edit is always posted.
    const builder = new MaterialBandBuilder(base);
    const core = {
      build: request => ({...builder.build(request.rows, request.quantumMm, request.law), digest: request.digest}),
      stage: e => builder.stage(e),
      *surfaceSteps(digest) { return {...(yield* builder.surfaceSteps()), digest}; },
      get lastBuild() { return builder.last; },
    };
    const posts = [];
    let tasks = 0;
    const scheduler = new MaterialBandScheduler({core, post: m => posts.push(m), fail: (seq, cause) => { throw cause; },
      // Each yield delivers the next edit (as if it arrived during that phase).
      yieldTask: async () => { tasks++; if (tasks <= 4) scheduler.apply(tasks + 1, {...edit(tasks + 1), digest: `d${tasks + 1}`}); }});
    scheduler.build(0, {rows: rowsAt[0], quantumMm: q, law, digest: 'd0'});
    scheduler.apply(1, {...edit(1), digest: 'd1'});
    for (let k = 0; k < 50 && posts.at(-1)?.seq !== 5; k++) await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(posts.map(p => p.seq), [0, 1, 4, 5], `${law}: merged posts`);
    assert.deepEqual(posts.map(p => p.edits), [1, 1, 3, 1]);
    for (const p of posts) assertSameBand(reference(p.seq), p.result, `${law} scheduler seq ${p.seq}`);
  }
});

// The carved field changes only inside the region the incremental build reports (the cavity texture uploads that box).
test('the carved samples outside the reported region equal those of the previous surface', () => {
  const steps = [
    {centre: [8, 8, 7.6], radius: 1.2, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.3, 8, 7.4], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.3, 8, 7.4], radius: 1.5, box: [[5, 5, 4], [11, 11, 10]]},
    {centre: [8.6, 8.1, 7.2], radius: 1.7, box: [[5, 5, 4], [11, 11, 10]]},
  ];
  for (const law of ['pia-clipped-v1', 'pia-clipped-v3']) {
    const base = {shape, n, spacingMm: 1, labels, pialRegions: new Set([7]), brainLabels: new Set([7, 9]), outward: normal,
      pialDepth: (x, y, z) => piaDepth(x, y, z), pial};
    const builder = new MaterialBandBuilder(base);
    const rowsAt = steps.map(step => carveRows({...step, law}));
    let previous = builder.build(rowsAt[0], q, law), changedSomewhere = false;
    assert.equal(previous.carvedRegion, undefined, `${law}: a refilled box reports no region`);
    for (let i = 1; i < steps.length; i++) {
      // Steps 1 and 2 staged together, then step 3 alone.
      if (i === 1) { builder.stage({...edits(rowsAt[0], rowsAt[1]), quantumMm: q, law}); continue; }
      if (i === 2) builder.stage({...edits(rowsAt[1], rowsAt[2]), quantumMm: q, law});
      else builder.stage({...edits(rowsAt[i - 1], rowsAt[i]), quantumMm: q, law});
      const next = runSteps(builder.surfaceSteps()), {lo, hi} = next.carvedRegion, [sx, sy, sz] = next.carved.size;
      for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
        const k = (x * sy + y) * sz + z, inside = x >= lo[0] && x < hi[0] && y >= lo[1] && y < hi[1] && z >= lo[2] && z < hi[2];
        if (!inside) assert.equal(next.carved.values[k], previous.carved.values[k], `${law} step ${i}: sample ${k} outside the region`);
        else if (next.carved.values[k] !== previous.carved.values[k]) changedSomewhere = true;
      }
      previous = next;
    }
    assert.ok(changedSomewhere, `${law}: the carve changed`);
  }
});

test('native cortex prefetch survives a restore of the published view and draws only with its own state', () => {
  const scene = materialScene(), fresh = materialScene(), base = materialView('a');
  const view = revision => ({...base, stateId: 'v' + revision,
    episodeDisplay: {episodeId: 'native', revision, fieldRevisions: {materialBoundaryV1: revision}},
    materialBoundaryV1: {...base.materialBoundaryV1, nativeBaselineRemoved: [], bandDigest: 'b' + revision,
      rows: base.materialBoundaryV1.rows.slice(revision)}});
  const a = view(1), b = view(2), c = view(3);
  try {
    scene.update(a);
    assert.equal(scene.prefetchMaterialBand(b), true);
    scene.update(a);
    assert.equal(scene.materialBandParts.result.digest, 'b1');
    assert.equal(scene.prefetchMaterialBand(c), true);
    assert.equal(scene.materialBandParts.result.digest, 'b1');
    scene.update(c);
    fresh.update(c);
    assert.equal(scene.materialBandParts.result.digest, 'b3');
    assertSameBand(fresh.materialBandParts.result, scene.materialBandParts.result, 'native prefetch');
  } finally { scene.dispose(); fresh.dispose(); }
});

// A live state's band is sent on receipt (`prefetchMaterialBand`); its result is drawn only once that state is
// installed, so no frame shows a band ahead of the state's other fields.
test('a band sent ahead of its state is held until the state is installed', () => {
  const scene = materialScene(), a = materialView('a');
  const band = (stateId, digest, keep) => ({...a, stateId, materialBoundaryV1: {...a.materialBoundaryV1, rows: a.materialBoundaryV1.rows.slice(keep), bandDigest: digest}});
  const b = band('b', 'band-b', 1), c = band('c', 'band-c', 2), d = band('d', 'band-d', 3);
  try {
    scene.update(a);
    assert.equal(scene.materialBandParts.result.digest, 'cut');
    assert.equal(scene.prefetchMaterialBand(b), true);
    assert.equal(scene.prefetchMaterialBand(b), false);                 // already sent
    assert.equal(scene.materialBandParts.result.digest, 'cut');         // held: state b is not installed
    scene.update(b);
    assert.equal(scene.materialBandParts.result.digest, 'band-b');
    // c and d received; c is never installed (coalesced); d's result is drawn with d, and equals a band sent at install.
    scene.prefetchMaterialBand(c); scene.prefetchMaterialBand(d);
    assert.equal(scene.materialBandParts.result.digest, 'band-b');
    scene.update(d);
    assert.equal(scene.materialBandParts.result.digest, 'band-d');
    const fresh = materialScene();
    try { fresh.update(d); assertSameBand(fresh.materialBandParts.result, scene.materialBandParts.result, 'prefetched band'); } finally { fresh.dispose(); }
    // Another law is not prefetched.
    assert.equal(scene.prefetchMaterialBand({...d, materialBoundaryV1: {...d.materialBoundaryV1, materialBoundary: 'pia-clipped-v1', bandDigest: 'x'}}), false);
  } finally { scene.dispose(); }
});

test('a pending episode band leaves the clip and cut mouth together, then catches up across skipped results', () => {
  const initial=materialView('opening'),scene=materialScene(),fresh=materialScene();
  const box=[[4,4,4],[12,12,11]];
  const band=(revision,centre,radius)=>({...initial,stateId:`episode:test:${revision}`,
    episodeDisplay:{episodeId:'test',revision,fieldRevisions:{materialBoundaryV1:revision}},
    materialBoundaryV1:{...initial.materialBoundaryV1,bandDigest:`sample-${revision}`,
      rows:carveRows({centre,radius,box,law:'pia-clipped-v2'})}});
  const a=band(1,[6,6,7],1.3),b=band(2,[7,7,7],1.6),c=band(3,[10,10,7],1.4);
  try{
    scene.update(a);
    const start=scene.materialBandParts;
    const texture=scene.cavity.uniforms.uCavity.value,contents=texture.image.data.slice();
    const index=scene.pialSourceMesh.geometry.index.array.slice();
    scene.pialWorker={requested:{}};
    scene.update(b);
    assert.ok(scene.fieldWallPending);
    assert.equal(scene.materialBandParts.wall,start.wall);
    assert.deepEqual(scene.pialSourceMesh.geometry.index.array,index);
    assert.deepEqual(texture.image.data,contents);

    scene.prefetchMaterialBand(c);
    assert.equal(scene.materialBandParts.result.digest,a.materialBoundaryV1.bandDigest);
    scene.pialWorker=undefined;
    scene.update(c);
    fresh.update(c);
    assert.equal(scene.cavity.uniforms.uCavity.value,texture);
    assert.deepEqual(texture.image.data,fresh.cavity.uniforms.uCavity.value.image.data);
    assert.deepEqual(scene.pialSourceMesh.geometry.index.array,fresh.pialSourceMesh.geometry.index.array);
    assertSameBand(fresh.materialBandParts.result,scene.materialBandParts.result,'after skipped result');
    assert.equal(scene.fieldWallPending,false);
  } finally {scene.dispose();fresh.dispose();}
});

test('preparing a cortical sample leaves the installed wall and clip intact until the sample is installed', () => {
  const opening = materialView('opening'), scene = materialScene(), fresh = materialScene();
  const sample = (revision, centre) => ({
    ...opening, stateId: `episode:test:${revision}`,
    episodeDisplay: {episodeId: 'test', revision, corticalRevision: revision, fieldRevisions: {materialBoundaryV1: revision}},
    materialBoundaryV1: {...opening.materialBoundaryV1, bandDigest: `sample-${revision}`,
      rows: carveRows({centre, radius: 1.6, box: [[4,4,4],[12,12,11]], law: 'pia-clipped-v2'})},
  });
  const meshes = scene => [scene.pialSourceMesh, scene.materialBandParts.patch, scene.materialBandParts.wall];
  const drawn = scene => meshes(scene).map(mesh => ({
    visible: mesh.visible, materialVisible: mesh.material.visible,
    positions: mesh.geometry.attributes.position.array.slice(),
    indices: mesh.geometry.index.array.slice(),
  }));
  const clip = scene => scene.cavity.uniforms.uCavity.value.image.data;
  const a = sample(1, [6,6,7]), b = sample(2, [7,7,7]), c = sample(3, [9,9,7]);
  try {
    scene.update(a);
    const previous = drawn(scene), previousClip = clip(scene).slice();
    for (const next of [b, c]) {
      assert.equal(scene.prepareCorticalBand(next), false);
      assert.equal(scene.prepareCorticalBand(next), true);
      assert.equal(scene.episodeWallStatus.wallRevision, 1);
      assert.deepEqual(drawn(scene), previous);
      assert.deepEqual(clip(scene), previousClip);
    }
    scene.update(c);
    fresh.update({...c, episodeDisplay: undefined});
    assert.equal(scene.episodeWallStatus.wallRevision, 3);
    assert.deepEqual(drawn(scene), drawn(fresh));
    assert.deepEqual(clip(scene), clip(fresh));
    assert.notDeepEqual(clip(scene), previousClip);
  } finally {
    scene.dispose();
    fresh.dispose();
  }
});

test('label-boundary rows keep two independently clipped planes and give carried faces their source cell and bit',()=>{
  const bytes=values=>Buffer.from(Int8Array.from(values)).toString('base64');
  const shape=[2,1,1],n=2,labels=Uint16Array.of(11,11);
  const f=bytes([-63,-63,-63,-63,63,63,63,63]);
  const g=bytes([-63,-63,63,63,-63,-63,63,63]);
  // First stencil entry is -1 along i. The vacancy can still have carried positive samples.
  const carried=bytes([0,0,0,0,-1,-1,-1,-1]);
  const keep=[0,11,false,f,g,null];
  const vacant=[1,11,true,null,g,carried];
  const rows=[keep,vacant];
  const view={materialBoundaryV1:{schema:'resectionlab.material-boundary-view.v3',materialBoundary:'pia-clipped-v3',
    labelBoundary:{law:'label-net-v1'},wordBits:32,rows}};
  assert.equal(materialBoundaryOf(view),view.materialBoundaryV1);
  const surface=buildMaterialBand({shape,n,labels,rows,spacingMm:1,quantumMm:1/127,law:'pia-clipped-v3',
    pialRegions:new Set([11]),outward:[0,1,0]});
  assert.ok(surface.wall.length>0&&surface.skin.length>0);
  for(const i of surface.wall)assert.ok(Math.abs(surface.positions[3*i])<1e-6,'f = 0 at x = 0');
  for(const i of surface.skin)assert.ok(Math.abs(surface.positions[3*i+1])<1e-6,'g = 0 at y = 0');
  assert.equal(surface.skinOwners.length,2*surface.skin.length/3);
  assert.ok(surface.skinOwners.some((cell,i)=>i%2===0&&cell===0));
  assert.ok(surface.carved.values.some(x=>x===1),'vacant material suppresses static rest occupancy');
});

test('native signed fronts reproduce a sphere within 0.05 mm and edits equal fresh builds', async t=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const base={shape,n,spacingMm:1,labels:new Uint16Array(16**3).fill(7),pialRegions:new Set([7]),outward:[0,0,1]};
  const law='pia-clipped-v2', builder=new MaterialBandBuilder(base);
  const init={...base,pial:null,pialRegions:[7],regions:[{id:7,name:'brain',material:'soft_tissue'}]};
  const core=new MaterialBandCore(init),tiles=new Map();
  const request=rows=>({rows,quantumMm:q,law,digest:'sphere',nativeFront:true});
  core.build(request([]));
  let before=[], worst=0, samples=0;
  for(const r of [1.1,1.4,1.7,2]){
    const after=[];
    for(let x=5;x<=11;x++) for(let y=5;y<=11;y++) for(let z=5;z<=11;z++){
      const words=[0,0], bytes=new Int8Array(64);
      for(let i=0;i<64;i++){
        const d=Math.hypot(x-8+(i>>4)/4-.375,y-8+(i>>2&3)/4-.375,z-8+(i&3)/4-.375)-r;
        if(d>0)words[i>>5]|=1<<(i&31);
        const v=Math.round(d*127/.5);
        bytes[i]=d>0?Math.min(127,Math.max(1,v)):Math.max(-127,Math.min(-1,v));
      }
      after.push([id(x,y,z),7,words.every(w=>w===-1)?null:words.map(w=>w>>>0),null,
        bytes.every(b=>b===127)?null:Buffer.from(bytes).toString('base64')]);
    }
    const inc=builder.apply({...edits(before,after),quantumMm:q,law,nativeCortex:true});
    assertSameBand(buildMaterialBand({...base,rows:after,quantumMm:q,law}),inc,'native '+r);
    const local=core.apply({...edits(before,after),quantumMm:q,law,digest:'change'});
    const fresh=new MaterialBandCore(init).build(request(after));
    for(const [k,tile] of local.nativeUpdate.tiles)if(tile)tiles.set(k,tile);else tiles.delete(k);
    const expected=new Set(Array.from(inc.wall,v=>inc.positions.slice(3*v,3*v+3).join()));
    const actual=new Set();
    let indexCount=0;
    for(const [k,tile] of tiles){
      const other=fresh.nativeUpdate.tiles.get(k);
      assert.deepEqual(BAND_ARRAYS(tile),BAND_ARRAYS(other));
      assert.deepEqual(tile.tissue,other.tissue);
      for(const v of tile.wall)actual.add(tile.positions.slice(3*v,3*v+3).join());
      indexCount+=tile.wall.length;
    }
    assert.equal(indexCount,inc.wall.length);
    assert.deepEqual(actual,expected);
    const p=inc.positions;
    for(const v of new Set(inc.wall)){
      worst=Math.max(worst,Math.abs(Math.hypot(p[3*v]-8,p[3*v+1]-8,p[3*v+2]-8)-r));
      samples++;
    }
    before=after;
  }
  t.diagnostic(samples+' sphere vertices, worst error '+worst+' mm');
  assert.ok(samples>1000 && worst<.05);
});

test('native tiles keep distant chunks resident, weld across a seam and match fresh builds',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const init={shape,n,spacingMm:1,labels,pialRegions:[7],regions:[{id:7,name:'brain',material:'soft_tissue'}],outward:normal,pial};
  const request=rows=>({rows,quantumMm:q,law:'pia-clipped-v2',nativeFront:true,digest:'d'});
  const core=new MaterialBandCore(init),first=rows(true);
  let result=core.build(request(first)),before=first;
  const held=new Map(result.nativeUpdate.tiles);
  assert.ok(result.patch.triangles.length>0&&result.stats.weldTriangles>0);
  const one=[id(2,2,2),7,[0,0],null,Buffer.from(new Int8Array(64).fill(-127)).toString('base64')];
  const next=[one,...first];
  for(const after of [next,first,first.slice(0,first.length/2),first,[]]){
    const update=core.apply({...edits(before,after),quantumMm:q,law:'pia-clipped-v2',digest:'new'});
    if(after===next){
      assert.ok(update.nativeUpdate.tiles.size<=8);
      assert.equal(update.nativeUpdate.rim,false);
      for(const k of ['pialLoops','wallLoops','weldedLoops','rimVertices','rimFallbacks'])
        assert.equal(update.stats[k],result.stats[k],k);
    }
    if(update.nativeUpdate.rim)result=update;
    for(const [k,t] of update.nativeUpdate.tiles)held.set(k,t);
    const full=new MaterialBandCore(init).build(request(after));
    assert.deepEqual(BAND_ARRAYS(result),BAND_ARRAYS(full));
    for(const k of new Set([...held.keys(),...full.nativeUpdate.tiles.keys()])){
      const a=held.get(k),b=full.nativeUpdate.tiles.get(k);
      assert.equal(!!a,!!b);
      if(a){assertSameBand(a,b,String(k));assert.deepEqual(a.tissue,b.tissue);}
    }
    before=after;
  }
});

test('native cavity picks recover every distance from the shader backing across growth and Reset', async t => {
  const {CavityClip}=await import('./cavityClip.ts');
  const {sampleCavity}=await import('./sourceCavityField.ts');
  const prior=process.env.RESECTIONLAB_REFERENCE_PATHS;
  t.after(()=>{if(prior==null)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=prior;});
  const packed=new CavityClip(),dense=new CavityClip(),shape=[80,16,16];
  const rows=Array.from({length:4},(_,k)=>[id(k+19,6,6),Int8Array.from({length:64},(_,i)=>Math.min(127,k*64+i-127))]);
  const update=(rows,reset=false)=>{
    process.env.RESECTIONLAB_REFERENCE_PATHS='native-cavity-dense';
    const expected=dense.patchNative(new Map(rows),shape,reset);
    process.env.RESECTIONLAB_REFERENCE_PATHS='';
    assert.deepEqual(packed.patchNative(new Map(rows),shape,reset),expected);
    assert.deepEqual(packed.uniforms.uCavity.value?.image.data,dense.uniforms.uCavity.value?.image.data);
  };
  update(rows);
  for(const change of [[],[[id(19,6,6),rows[2][1]]],[[id(66,6,6),rows[0][1]]],[[id(20,6,6),null]]]){
    update(change);
    const f=packed.field;
    for(let x=0;x<16;x++)for(let y=0;y<4;y++)for(let z=0;z<4;z++){
      const p=[19+x/4-.375,6+y/4-.375,6+z/4-.375];
      for(const q of [p,p.map(v=>v+.113)])assert.equal(sampleCavity(f,q),sampleCavity(dense.field,q));
    }
    assert.equal(f.mirror,undefined);
    assert.equal(f.data,packed.uniforms.uCavity.value.image.data);
  }
  // Imported -128 collides with -127 on a whole upload. The CPU values must stay distinct.
  update([[id(19,6,6),new Int8Array(64).fill(-128)]]);
  update([[id(1,6,6),rows[1][1]]]);
  assert.deepEqual(packed.field.values,dense.field.values);
  update([],true);
  assert.equal(packed.field,null);
  update(rows,true);
  assert.equal(packed.field.mirror,undefined);
  assert.deepEqual(packed.field.values,dense.field.values);
  packed.dispose();dense.dispose();
});

test('native clip growth preserves the exact field and half floats across edits on both sides',async()=>{
  const {CavityClip}=await import('./operativeSourceScene.ts');
  const clip=new CavityClip(),shape=[48,32,32],key=(x,y,z)=>(x*shape[1]+y)*shape[2]+z;
  const samples=Int8Array.from({length:64},(_,i)=>i*4-128);
  const live=new Map();
  for(const rows of [
    [[key(21,14,15),samples],[key(22,15,15),samples]],
    [[key(22,15,15),null],[key(21,14,15),samples.slice().reverse()]],
    [[key(6,15,15),samples]],
    [[key(39,15,15),samples],[key(6,15,15),null]],
  ]){
    const changes=new Map(rows);
    for(const [cell,d] of changes)if(d)live.set(cell,d);else live.delete(cell);
    const result=clip.patchNative(changes,shape,false);
    if(result.upload!=='new')continue;
    const {size:[,ny,nz],origin,values}=clip.field;
    const expected=new Float32Array(values.length),half=new Uint16Array(values.length);
    for(const [cell,d] of live){
      const [x,y,z]=[cell>>10,(cell>>5)&31,cell&31].map((v,a)=>4*(v-origin[a]-.375));
      d.forEach((v,i)=>{
        const at=((x+(i>>4))*ny+y+((i>>2)&3))*nz+z+(i&3);
        expected[at]=.5-v/254;
        half[at]=THREE.DataUtils.toHalfFloat(Math.max(0,Math.min(1,expected[at])));
      });
    }
    assert.deepEqual(values,expected);
    assert.deepEqual(clip.uniforms.uCavity.value.image.data,half);
  }
  clip.dispose();
});

test('native rest clip is shared by lamp, colour and picks, including growth and reset',async()=>{
  const {CavityClip,clipNativeSurface}=await import('./operativeSourceScene.ts');
  const clip=new CavityClip(),g=new THREE.BufferGeometry(),mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial({side:THREE.DoubleSide}));
  const rest=new THREE.Float32BufferAttribute([1,1,2,3,1,2,2,3,2],3);
  g.setAttribute('position',rest);g.setAttribute('nativeCutRest',rest);
  const release=clipNativeSurface(mesh,clip);
  assert.ok(mesh.customDepthMaterial);
  const ray=new THREE.Raycaster(new THREE.Vector3(2,2,5),new THREE.Vector3(0,0,-1));
  assert.equal(ray.intersectObject(mesh).length,1);
  clip.patchNative(new Map([[id(2,2,2),new Int8Array(64).fill(-1)]]),shape,true);
  assert.equal(ray.intersectObject(mesh).length,0);
  clip.patchNative(new Map([[id(15,15,15),new Int8Array(64).fill(1)]]),shape,false);
  assert.equal(ray.intersectObject(mesh).length,0);
  assert.equal(clip.removed([15,15,15]),false);
  clip.patchNative(new Map([[id(2,2,2),null]]),shape,false);
  assert.equal(ray.intersectObject(mesh).length,1);
  clip.patchNative(new Map(),shape,true);
  assert.equal(clip.field,null);
  release();assert.equal(mesh.customDepthMaterial,undefined);
});

// Texture addresses depend on which tiles were retained. Compare the shader
// result at each address, in addition to every source and CPU pose attribute.
function shadedVertices(scene,g){
  const data=scene.displacement.uniform.value.image.data;
  const ref=g.attributes.nativeLookup,p=g.attributes.nativeBase??g.attributes.position;
  const a=new Float32Array(3*p.count);
  const f=Math.fround;
  for(let i=0;i<p.count;i++){
    const at=ref.getX(i),override=ref.getY(i)*4;
    for(let axis=0;axis<3;axis++){
      let d=0;
      if(at<0)d=data[-4*at+axis];
      else if(data[override+3])d=data[override+axis];
      else for(let j=0;j<8;j++){
        let w=1;
        for(let k=0;k<3;k++){
          const x=p.array[i*3+k],t=x-Math.floor(x);
          w=f(w*(j&(4>>k)?t:1-t));
        }
        d=f(d+f(w*data[4*(at+j)+axis]));
      }
      a[3*i+axis]=p.array[3*i+axis]+d;
    }
  }
  return a;
}

test('late replies carry skipped native tiles and release the held band', () => {
  const scene = materialScene(), fresh = materialScene(), base = materialView('a');
  const view = revision => ({...base, stateId: 'v' + revision, nativeWorldV1:{},
    episodeDisplay:{episodeId:'native',revision,fieldRevisions:{materialBoundaryV1:revision}},
    materialBoundaryV1:{...base.materialBoundaryV1,nativeBaselineRemoved:[],nativeCutFront:1,bandDigest:'b'+revision,
      rows:carveRows({centre:[6+revision,6,7],radius:1.6,box:[[4,4,4],[12,12,11]],law:'pia-clipped-v2'})}});
  const a = view(1), b = view(2), c = view(3);
  try {
    scene.update(a);
    const clip = scene.cavity.uniforms.uCavity.value.image.data.slice();
    assert.equal(scene.prefetchMaterialBand(b),true);
    assert.equal(scene.materialBandParts.result.digest,'b1');
    assert.equal(scene.episodeWallStatus.wallRevision,1);
    assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data,clip);
    // At admission the newest complete successor wins, including every skipped tile.
    const backend=scene.materialBand.backend,build=backend.build.bind(backend);
    let answer;
    backend.build=job=>{answer=()=>build(job);};
    assert.equal(scene.prefetchMaterialBand(c),true);
    scene.update(c);
    assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data,clip);
    answer();
    fresh.update(c);
    const tiles = source => new Map([...source.materialBand.tiles].map(([key,{piece:{mesh}}]) => {
      syncNativeTile(mesh.geometry);
      return [
      key, {visible:mesh.visible, index:mesh.geometry.index.array,
        attributes:Object.fromEntries(Object.entries(mesh.geometry.attributes).map(([name,a])=>[name,
          name==='nativeLookup'?shadedVertices(source,mesh.geometry):a.array]))},
    ];}));
    assert.ok(fresh.materialBand.tiles.size);
    assert.deepEqual(tiles(scene),tiles(fresh));
    assert.equal(scene.materialBand.held,undefined);
    assert.equal(scene.asyncLog.filter(r=>r.outcome==='stale'&&r.stateId===b.stateId).length,1);
    assert.deepEqual(scene.pialSourceMesh.geometry.index.array,fresh.pialSourceMesh.geometry.index.array);
    assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data,fresh.cavity.uniforms.uCavity.value.image.data);
  } finally {scene.dispose();fresh.dispose();}
});

test('a delayed native band holds the old wall, sheet and pose together until the next complete FIELD', () => {
  const scene = materialScene(), base = materialView('a');
  const view = revision => ({...base, stateId: 'v' + revision, nativeWorldV1:{},
    episodeDisplay:{episodeId:'native',revision,fieldRevisions:{materialBoundaryV1:revision}},
    materialBoundaryV1:{...base.materialBoundaryV1,nativeBaselineRemoved:[],nativeCutFront:1,nativeGapRows:1,bandDigest:'b'+revision,
      rows:carveRows({centre:[6+revision,6,7],radius:1.6,box:[[4,4,4],[12,12,11]],law:'pia-clipped-v2'})}});
  const a = view(1), b = view(2), c = view(3);
  c.materialBoundaryV1.rows=rows(true);
  const moved=new Uint32Array(4);
  new Float32Array(moved.buffer).set([pial.positions[0],pial.positions[1],pial.positions[2]-.45],1);
  c.sourcePialBoundaryV1={schema:'resectionlab.source-pial-boundary.v1',positionsSha256:'p',trianglesSha256:'t',ownersSha256:'o',
    episodeRows:{data:moved,sparse:true}};
  const loaded=z=>Object.fromEntries(Array.from(labels.keys(),id=>[id,[0,0,z]]));
  c.deformation=loaded(-.45);
  const drawn=()=>[scene.pialSourceMesh.geometry,scene.materialBand.patch.geometry,scene.materialBand.wall.mesh.geometry,
    ...Array.from(scene.materialBand.tiles.values(),t=>t.piece.mesh.geometry)].map(g=>{
      syncNativeTile(g);return (g.attributes.cutWallMotion??g.attributes.position).array.slice();});
  try {
    scene.update(a);
    const clip = scene.cavity.uniforms.uCavity.value.image.data.slice();
    assert.equal(scene.prefetchMaterialBand(b),true);
    assert.equal(scene.materialBandParts.result.digest,'b1');
    assert.equal(scene.episodeWallStatus.wallRevision,1);
    assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data,clip);
    // At admission the newest complete successor wins, including every skipped tile.
    const backend=scene.materialBand.backend,build=backend.build.bind(backend);
    let answer;
    backend.build=job=>{answer=()=>build(job);};
    assert.equal(scene.prefetchMaterialBand(c),true);
    const prior=drawn();
    scene.update(c);
    assert.deepEqual(drawn(),prior,'a blocked band holds the entire installed pose');
    assert.equal(scene.admittedCutWall(c),false);
    assert.deepEqual(scene.cavity.uniforms.uCavity.value.image.data,clip);
    answer();

    assert.notDeepEqual(drawn()[0],prior[0]);
    assert.equal(scene.admittedCutWall(c),true);
    // A newer field may certify an unchanged wall and pial packet.
    const relaxed={...c,stateId:'relaxed',deformation:loaded(-.15),
      episodeDisplay:{...c.episodeDisplay,revision:4,fieldRevisions:{materialBoundaryV1:3,deformation:4}}};
    const old=drawn(),texture=scene.displacement.uniform.value;
    const binding=scene.materialBand.wall.mesh.geometry.attributes.nativeLookup;
    texture.onUpdate(texture); // simulate the initial WebGL upload
    texture.clearUpdateRanges();
    scene.update(relaxed);
    assert.equal(scene.displacement.uniform.value,texture);
    assert.equal(scene.materialBand.wall.mesh.geometry.attributes.nativeLookup,binding);
    assert.ok(texture.updateRanges.length);
    const wall=shadedVertices(scene,scene.materialBand.wall.mesh.geometry);
    const patch=shadedVertices(scene,scene.materialBand.patch.geometry);
    let matches=0;
    scene.materialBand.result.patch.wallVertex.forEach((w,i)=>{
      if(w<0)return;
      for(let a=0;a<3;a++)assert.equal(wall[3*w+a],patch[3*i+a]);
      matches++;
    });
    assert.ok(matches>0);
    const next=drawn();
    assert.equal(scene.materialBandStats.weldedLoops,1);
    for(let i=1;i<next.length;i++)if(next[i].length)assert.notDeepEqual(old[i],next[i]);
    assert.equal(scene.admittedCutWall(relaxed),true);
  } finally {scene.dispose();}
});

test('wet probes follow the current pose, ledger and replacement tile even with a shared index',async()=>{
  const {WetFloorBuffer}=await import('./surgicalFieldOptics.ts');
  const buffer=new WetFloorBuffer(),index=new THREE.BufferAttribute(Uint32Array.of(0,1,2),1);
  const tile=sign=>{
    const geometry=new THREE.BufferGeometry().setIndex(index);
    geometry.setAttribute('position',new THREE.Float32BufferAttribute([7,7,8.5,9,7,8.5,8,10,8.5],3));
    geometry.setAttribute('cutWallMotion',new THREE.BufferAttribute(new Float32Array(12),4));
    const mesh=new THREE.Mesh(geometry);
    mesh.userData.cavityOwnerNormals=new THREE.Float32BufferAttribute([0,0,sign,0,0,sign,0,0,sign],3);
    return mesh;
  };
  const first=tile(1),next=tile(-1);
  const scene=Object.assign(Object.create(OperativeSourceScene.prototype),{shape,cavityPickShifts:new Map(),
    materialBand:{tiles:new Map()},cavityWalls:[{mesh:first}],cavitySourceAt:i=>i,cavityInput:{moved:[]}});
  const read=(values,z,expected)=>{
    const fluid=Object.fromEntries(values.map((v,i)=>[id(8,8,7+i),v]));
    const floor=scene.fluidFloorGeometry(10,{nativeWorldV1:{},fluid},buffer);
    assert.equal(floor.triangles.length,1);
    assert.equal(floor.triangles[0][0][2],z);
    assert.equal(buffer.cells[0],id(8,8,expected));
    assert.deepEqual(floor.triangles,scene.fluidFloorGeometry(10,{nativeWorldV1:{},fluid}).triangles);
  };
  try{
    read([1,1,0,0],8.5,8); // equal fill keeps the nearer probe
    const probe=buffer.cell;
    buffer.cell=()=>assert.fail('unrelated fluid edit reprobed an unchanged block');
    read([1,1,0,.25],8.5,8);
    buffer.cell=probe;
    read([1,.5,0,0],8.5,7);
    for(let i=0;i<3;i++)first.geometry.attributes.cutWallMotion.setZ(i,1);
    read([1,.5,.75,0],9.5,9);
    scene.cavityWalls[0].mesh=next;
    read([1,.5,.75,1],8.5,10);
  }finally{for(const mesh of [first,next]){mesh.geometry.dispose();mesh.material.dispose();}}
});

test('native wet coat equals a full floor for successive ledgers without narrowing the supported film',async()=>{
  const {fluidCoat,SurgicalFieldResources}=await import('./surgicalFieldOptics.ts');
  const resources=new SurgicalFieldResources();
  const scene=materialScene(),base=materialView('wet');
  const view={...base,nativeWorldV1:{},episodeDisplay:{episodeId:'native',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    materialBoundaryV1:{...base.materialBoundaryV1,nativeBaselineRemoved:[],nativeCutFront:1}};
  try{
    scene.update(view);
    const floor=scene.fluidFloorLazy(100000);
    const cases=[[id(8,8,7)],[id(7,8,7),id(8,9,7)],[id(2,2,2)]].map(cells=>({
      ...view,fluid:Object.fromEntries(cells.map((cell,i)=>[cell,.25+i*.5]))}));
    const filtered=cases.map(v=>floor.get(v));
    let first;
    const pooled=cases.map((v,i)=>{
      const ledger={...v,displayFieldPoolsV1:{gravityRasUnit:[0,0,-1],pools:[]},stateId:String(i)};
      const mesh=resources.update(ledger,'wet',false,undefined,{lazy:true,get:(view,buffer)=>{
        const source=floor.get(view,buffer);
        assert.equal(source.triangles,buffer.triangles);
        if(i===0)first=source.triangles[0];
        if(i===1)assert.equal(source.triangles[0],first);
        return source;
      }}).group.getObjectByName('field:wet-coat');
      if(!mesh)return null;
      const g=mesh.geometry;
      return Object.fromEntries(['position','normal','color'].map(k=>[k,g.attributes[k].array.slice(0,g.drawRange.count*g.attributes[k].itemSize)]));
    });
    resources.dispose();
    assert.equal(pooled[2],null);
    const full=floor.get();
    assert.ok(full.triangles.length>0);
    assert.equal(filtered[2].triangles.length,0);
    for(const [i,v] of cases.entries()){
      const a=fluidCoat({...v,nativeWorldV1:undefined},full,1,.25),b=fluidCoat(v,filtered[i],1,.25);
      if(i===2){assert.equal(a,null);assert.equal(b,null);continue;}
      assert.ok(a&&b);
      assert.deepEqual(a.attached,b.attached);
      const reference=fluidCoat({...v,nativeWorldV1:undefined},full,1,null);
      for(const name of ['position','normal','color']){
        assert.deepEqual(a.mesh.geometry.attributes[name].array,b.mesh.geometry.attributes[name].array);
        assert.deepEqual(pooled[i][name],reference.mesh.geometry.attributes[name].array);
      }
      for(const {mesh} of [a,b,reference]){mesh.material.dispose();mesh.geometry.dispose();}
    }
    assert.equal(floor.get(),full);
  }finally{scene.dispose();}
});

test('pooled native seams match decimal keys across signed zero, ties and changing floor size',async()=>{
  const {fluidCoat,SurgicalFieldResources}=await import('./surgicalFieldOptics.ts');
  const resources=new SurgicalFieldResources();
  const vertex=(x,y)=>[Math.fround(x),y,9,0,0,0,0,0,1];
  const make=(x,i)=>[vertex(x,8),vertex(i,7),vertex(i,9)];
  const cells=[id(4,8,8),id(6,8,8)],fluid={[cells[0]]:.25,[cells[1]]:.75};
  try{
    for(const [x,y,n] of [[-.0001,0,1],[.0625,.0626,18],[-.0625,-.0626,2],[-0,0,1],[.0625,.0624,1]]){
      const view={...materialView('seams'),nativeWorldV1:{},fluid,
        displayFieldPoolsV1:{gravityRasUnit:[0,0,-1],pools:[]}};
      const triangles=Array.from({length:n},()=>[make(x,6),make(y,9)]).flat();
      const floor={lazy:true,get:(_,buffer)=>{
        buffer.reset();
        triangles.forEach((tri,i)=>buffer.add(...tri,cells[i%2]));
        return {triangles:buffer.triangles};
      }};
      const result=resources.update(view,'seams',false,undefined,floor).group.getObjectByName('field:wet-coat');
      const full=fluidCoat({...view,nativeWorldV1:undefined},{triangles},1,null).mesh;
      assert.equal(result.geometry.drawRange.count,triangles.length*3);
      for(const name of ['color','normal','position']){
        const expected=full.geometry.attributes[name].array;
        assert.deepEqual(result.geometry.attributes[name].array.slice(0,expected.length),expected);
      }
      full.geometry.dispose();full.material.dispose();
    }
  }finally{resources.dispose();}
});

test('native tile scratch preserves every Float32 normal across the carve and its restoration',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const init={shape,n,spacingMm:1,labels,pialRegions:[7],regions:[{id:7,name:'brain',material:'soft_tissue'}],outward:normal,pial};
  const fast=new MaterialBandCore(init),reference=new MaterialBandCore(init);
  const request={rows:[],quantumMm:q,law:'pia-clipped-v2',nativeFront:true,digest:'empty'};
  fast.build(request);reference.build(request);
  // Run the general central-difference implementation on identical native cubes.
  reference.native.normals.begin=()=>undefined;
  let before=[],compared=0;
  const all=rows(true);
  for(const after of [all,all.slice(0,all.length/2),all]){
    const edit={...edits(before,after),quantumMm:q,law:'pia-clipped-v2',digest:'carve'};
    const actual=fast.apply(edit),expected=reference.apply(edit);
    assert.deepEqual(actual.normals,expected.normals);
    for(const [key,tile] of actual.nativeUpdate.tiles){
      const other=expected.nativeUpdate.tiles.get(key);
      assert.deepEqual(tile?.normals,other?.normals);
      if(tile)compared+=tile.normals.length;
    }
    before=after;
  }
  assert.ok(compared>1000);
});

test('an idle native worker keeps its index across a verified Reset, never its native rows',async()=>{
  const {nativeResetBands}=await import('./materialBoundarySurface.ts');
  const scene=materialScene(),fresh=materialScene(),base=materialView('prepared');
  const native={...base,stateId:'native',nativeWorldV1:{},episodeDisplay:{episodeId:'episode',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    materialBoundaryV1:{...base.materialBoundaryV1,nativeCutFront:1,nativeBaselineRemoved:[],bandDigest:'edited',
      rows:carveRows({centre:[7,7,7],radius:1.6,box:[[4,4,4],[12,12,11]],law:'pia-clipped-v2'})}};
  try{
    scene.update(native);
    const {backend}=scene.materialBand;
    nativeResetBands.add(base.materialBoundaryV1);
    scene.update(base);fresh.update(base);
    assert.ok(scene.materialBand.backend===backend);
    assert.deepEqual(BAND_ARRAYS(scene.materialBandParts.result),BAND_ARRAYS(fresh.materialBandParts.result));
    scene.update(native);fresh.update(native);
    assert.deepEqual(BAND_ARRAYS(scene.materialBandParts.result),BAND_ARRAYS(fresh.materialBandParts.result));
    scene.update(materialView('ordinary'));
    assert.ok(scene.materialBand.backend!==backend);
  }finally{scene.dispose();fresh.dispose();}
});

test('a Reset draws the prepared wall it began from without building it again, twice in a row and with a job in flight',async()=>{
  const {nativeResetBands}=await import('./materialBoundarySurface.ts');
  const base=materialView('prepared'),carved=(episodeId,radius)=>({...base,stateId:episodeId+radius,nativeWorldV1:{},
    episodeDisplay:{episodeId,revision:1,fieldRevisions:{materialBoundaryV1:1}},materialBoundaryV1:{...base.materialBoundaryV1,nativeCutFront:1,
      nativeBaselineRemoved:[],bandDigest:episodeId+radius,rows:carveRows({centre:[7,7,7],radius,box:[[4,4,4],[12,12,11]],law:'pia-clipped-v2'})}});
  const reset=()=>{const material={...base.materialBoundaryV1};nativeResetBands.add(material);return {...base,materialBoundaryV1:material};};
  const run=reference=>{
    const old=process.env.RESECTIONLAB_REFERENCE_PATHS;
    if(reference)process.env.RESECTIONLAB_REFERENCE_PATHS='native-reset-rebuild';
    const scene=materialScene(),built=[],drawn=[];
    const step=view=>{
      scene.update(view);
      drawn.push(structuredClone(BAND_ARRAYS(scene.materialBandParts.result)));
      const {backend}=scene.materialBand;
      if(!backend.counted){const build=backend.build;backend.build=job=>{built.push(job.request.digest);build.call(backend,job);};backend.counted=true;}
    };
    try{
      for(const view of [base,carved('a',1.6),carved('a',1.9),reset(),carved('b',1.6),reset(),reset(),carved('c',1.9)])step(view);
      return {built,drawn};
    }finally{scene.dispose();if(reference){if(old===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=old;}}
  };
  const kept=run(false),rebuilt=run(true);
  assert.deepEqual(kept.drawn,rebuilt.drawn,'every state draws the same wall');
  assert.ok(!kept.built.includes('cut'),'the prepared wall is not built again: '+kept.built);
  assert.ok(rebuilt.built.includes('cut'));
  // The first unit of the next episode is sent at once although the old episode's last job never answered.
  const scene=materialScene();
  try{
    scene.update(base);scene.update(carved('a',1.6));
    const {backend}=scene.materialBand,build=backend.build,sent=[];
    backend.build=job=>{sent.push(job.request.digest);};
    scene.update(carved('a',1.9));
    scene.update(reset());
    assert.ok(scene.materialBand.backend===backend,'the worker keeps its pial index');
    assert.equal(scene.materialBandParts.result.digest,'cut');
    backend.build=job=>{sent.push(job.request.digest);build.call(backend,job);};
    scene.update(carved('b',1.6));
    assert.deepEqual(sent,['a1.9','b1.6']);
    assert.equal(scene.materialBandParts.result.digest,'b1.6');
  }finally{scene.dispose();}
});

test('same-sized native wall buffers survive replacement, including pending subranges and signed zero',async()=>{
  const {reuseNativeWallBuffers}=await import('./materialBoundaryDisplay.ts');
  const make=x=>{
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute([0,0,0,x,1,0,2,2,0],3));
    g.setIndex(new THREE.Uint32BufferAttribute([0,1,2],1));
    return g;
  };
  const a=make(0),b=make(-0),c=make(3),attr=a.getAttribute('position'),old=attr.array,index=a.index;
  attr.addUpdateRange(1,1);
  reuseNativeWallBuffers(a,b);
  assert.equal(a.hasAttribute('position'),false);
  assert.equal(a.index,null);
  assert.equal(b.index,index);
  assert.equal(index.version,0);
  assert.equal(b.getAttribute('position'),attr);
  assert.deepEqual(attr.updateRanges,[{start:1,count:1},{start:3,count:1}]);
  assert.ok(Object.is(attr.getX(1),-0));
  assert.ok(Object.is(old[3],0));
  c.setIndex(new THREE.Uint32BufferAttribute([0,1,2,0,2,1],1));
  reuseNativeWallBuffers(b,c);
  assert.equal(b.index,index);
  assert.equal(c.index.count,6);
  assert.equal(c.getAttribute('position').getX(1),3);
});

test('ordered native cut, re-pose and liquid admit the complete sample without a worker reply',()=>{
  const previousRefs=process.env.RESECTIONLAB_REFERENCE_PATHS;
  process.env.RESECTIONLAB_REFERENCE_PATHS='native-first-surface';
  const scene=materialScene(),base=materialView('native'),worker=globalThis.Worker;
  const requests=[];
  globalThis.Worker=class {
    constructor(url){requests.push(url.pathname);}
    postMessage(){}
    terminate(){}
  };
  const sample=(revision,radius,offset)=>({...base,stateId:'episode:direct:'+revision+':state',
    nativeWorldV1:{},episodeDisplay:{episodeId:'direct',revision,corticalRevision:revision,fieldRevisions:{materialBoundaryV1:revision}},
    materialBoundaryV1:{...base.materialBoundaryV1,nativeBaselineRemoved:[],nativeCutFront:1,bandDigest:'r'+radius,
      rows:carveRows({centre:[7,7,7],radius,box:[[4,4,4],[12,12,11]],law:'pia-clipped-v2'})},
    deformation:{[id(7,7,6)]:[offset,0,0]},fluid:{[id(7,7,7)]:.5}});
  try{
    let clip,old;
    for(const view of [sample(1,1.5,.1),sample(2,1.8,.15),sample(3,1.8,.2)]){
      assert.equal(scene.prepareCorticalBand(view),true);
      if(old)assert.equal(scene.materialBandParts.result,old);
      scene.update(view);
      const result=scene.materialBandParts.result;
      assert.equal(result.digest,view.materialBoundaryV1.bandDigest);
      assert.equal(scene.episodeWallStatus.wallRevision,view.episodeDisplay.revision);
      assert.ok(scene.materialBand.guard.reply);
      assert.equal(scene.materialBand.guard.deformation,view.deformation);
      assert.equal(scene.materialBand.guard.fluid,view.fluid);
      assert.ok(scene.materialBand.tiles.size>0);
      const pixels=scene.cavity.uniforms.uCavity.value.image.data.slice();
      if(view.episodeDisplay.revision===2)assert.notDeepEqual(pixels,clip);
      if(view.episodeDisplay.revision===3){assert.equal(result,old);assert.deepEqual(pixels,clip);}
      clip=pixels;old=result;
    }
    assert.ok(requests.every(url=>url.endsWith('nativeWallLight.worker.ts')));
  }finally{
    scene.dispose();
    if(previousRefs===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    else process.env.RESECTIONLAB_REFERENCE_PATHS=previousRefs;
    if(worker===undefined)delete globalThis.Worker;else globalThis.Worker=worker;
  }
});
