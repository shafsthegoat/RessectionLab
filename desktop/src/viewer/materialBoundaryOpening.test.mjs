import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import * as THREE from 'three';
import {bandLattice, bandSurface, buildMaterialBand, MaterialBandBuilder, OPENING_UNDRAWN_MM} from './materialBoundarySurface.ts';
import {PialDepthIndex} from './pialDepthIndex.ts';

// The opening rule (v1, v2): a carved column opens the registered pia above it when nothing drawn is retained between the
// carve and the pia. Samples inside the pia that the engine does not count as material (the assumed dura) do not stop it.
const shape = [16, 16, 16], n = 4, h = 1 / n, q = (h / 2) / 127;
const id = (x, y, z) => (x * shape[1] + y) * shape[2] + z;
const clamp = d => Math.round(Math.max(-h / 2, Math.min(h / 2, d)) / q);
const PIA_Z = 10, piaDepth = (x, y, z) => PIA_Z - z;       // flat pia, positive inside (below)
const labelAt = (x, y, z) => z >= 10 ? 6 : z >= 9 ? 6 : 7;   // cells z = 9, 10: the undrawn layer under the pia
const labels = new Uint16Array(16 ** 3);
for (let x = 0; x < 16; x++) for (let y = 0; y < 16; y++) for (let z = 2; z <= 10; z++) labels[id(x, y, z)] = labelAt(x, y, z);
const normal = [0, 0, 1];

function planarPia() {
  const m = 30, s = .6, positions = [], normals = [], triangles = [], at = (i, j) => i * (m + 1) + j;
  for (let i = 0; i <= m; i++) for (let j = 0; j <= m; j++) { positions.push(8 + (i - m / 2) * s + (j % 2) * .17, 8 + (j - m / 2) * s, PIA_Z); normals.push(0, 0, 1); }
  for (let i = 0; i < m; i++) for (let j = 0; j < m; j++) triangles.push(at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j), at(i + 1, j + 1), at(i, j + 1));
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)};
}
const pial = planarPia();

function rows(centre, radius) {
  const out = [];
  for (let x = 4; x <= 12; x++) for (let y = 4; y <= 12; y++) for (let z = 2; z <= 11; z++) {
    const label = labels[id(x, y, z)]; if (!label) continue;
    const words = new Array(2).fill(0), pia = new Int8Array(64); let all = true, crossed = false;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], k = (a * n + b) * n + c;
      pia[k] = clamp(piaDepth(...p)); if (pia[k] !== 127) crossed = true;
      const carved = label === 7 && Math.hypot(p[0] - centre[0], p[1] - centre[1], p[2] - centre[2]) <= radius; // only drawn labels are cut
      if (pia[k] > 0 && !carved) words[k >>> 5] |= 1 << (k & 31); else all = false;
    }
    for (let w = 0; w < 2; w++) words[w] >>>= 0;
    out.push([id(x, y, z), label, all ? null : words, crossed ? Buffer.from(pia.buffer).toString('base64') : null]);
  }
  return out;
}
const input = (centre, radius, law = 'pia-clipped-v1') => ({shape, n, spacingMm: 1, quantumMm: q, rows: rows(centre, radius), labels, pialRegions: new Set([7]), brainLabels: new Set([7]),
  outward: normal, law, pialDepth: (x, y, z) => piaDepth(x, y, z), pial});

const ray = (band, x, y) => {
  const r = new THREE.Ray(new THREE.Vector3(x, y, 14), new THREE.Vector3(0, 0, -1)), hit = new THREE.Vector3(), c = [0, 1, 2].map(() => new THREE.Vector3());
  const first = (indices, point, omit = () => false) => { let d = Infinity;
    for (let i = 0; i < indices.length; i += 3) { if (omit(i / 3)) continue; for (let k = 0; k < 3; k++) c[k].fromArray(point(indices[i + k])); if (r.intersectTriangle(...c, false, hit)) d = Math.min(d, 14 - hit.z); } return d; };
  const hidden = new Set(band.hidden), P = pial.positions, patchPoint = v => { const f = band.patch.face[v], o = [0, 0, 0];
    for (let k = 0; k < 3; k++) { const i = pial.triangles[3 * f + k]; for (let a = 0; a < 3; a++) o[a] += band.patch.bary[3 * v + k] * P[3 * i + a]; } return o; };
  return {pia: first(pial.triangles, v => P.subarray(3 * v, 3 * v + 3), f => hidden.has(f)), patch: first(band.patch.triangles, patchPoint), wall: first(band.wall, v => band.positions.subarray(3 * v, 3 * v + 3))};
};

for (const law of ['pia-clipped-v1']) test(`${law}: a column whose only roof is undrawn (assumed dura) opens the pia and the wall reaches the rim`, () => {
  const band = buildMaterialBand(input([8, 8, 7.6], 1.3, law));
  assert.ok(band.stats.carvedSamples > 20);
  for (const [x, y] of [[8, 8], [7.75, 8.25], [8.25, 7.75]]) {
    const r = ray(band, x, y);
    assert.equal(r.pia, Infinity, `no source pia over (${x}, ${y})`);
    assert.equal(r.patch, Infinity, `no patch over (${x}, ${y})`);
    assert.ok(r.wall > 7.4 && r.wall < 8, `the floor is seen down the opening: ${r.wall}`);
  }
  assert.equal(band.stats.pialLoops, 1); assert.equal(band.stats.weldedLoops, 1, 'the one rim welds to the wall');
  assert.ok(OPENING_UNDRAWN_MM >= 2);
});

test('retained drawn material above the carve keeps the pia over it (an overhang is not opened)', () => {
  const band = buildMaterialBand(input([8, 8, 5.6], 1.3));   // carve top 6.9, cortex retained from there to the undrawn layer
  assert.ok(band.stats.carvedSamples > 20);
  assert.equal(band.hidden.length, 0, 'no pial triangle is replaced');
  const r = ray(band, 8, 8);
  assert.ok(Math.abs(r.pia - 4) < 1e-3, `the pia is still the first hit: ${r.pia}`);
  assert.ok(!band.carved.values.some(v => v > .99 && v < 1), 'no sample is opened above the carve');
});

// The recorded cut: the prepared PTNT_9458 exposure after 5 s of CUSA (pia-clipped-v1, 605 rows near the cut).
const fx = JSON.parse(fs.readFileSync(new URL('./fixtures/cusa-cut-v1.json', import.meta.url), 'utf8'));
function recorded() {
  const dec = (s, T) => { const b = Buffer.from(s, 'base64'); return new T(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); };
  const labels = new Uint16Array(fx.shape[0] * fx.shape[1] * fx.shape[2]); for (const r of fx.rows) labels[r[0]] = r[1];
  const pial = {positions: dec(fx.pial.positions, Float32Array), normals: dec(fx.pial.normals, Float32Array), triangles: dec(fx.pial.triangles, Uint32Array)};
  const index = new PialDepthIndex(pial.positions, pial.normals, pial.triangles);
  const brain = new Set(fx.regions.filter(r => ['soft_tissue', 'functional_region', 'tumor', 'vessel'].includes(r.material) && !/scalp|galea|subcutaneous|head tissue|skin|muscle|fat|fascia/i.test(r.name)).map(r => r.id));
  return {shape: fx.shape, n: fx.n, spacingMm: fx.spacingMm, quantumMm: fx.quantumMm, law: fx.law, rows: fx.rows, labels, pialRegions: new Set(fx.pialRegions), brainLabels: brain, outward: fx.outward,
    pialDepth: (x, y, z, r) => index.depth(x, y, z, r), pial};
}
/** Carved columns (fine columns holding a carved sample) whose top carved sample lies under a displayed pial triangle (source faces not hidden, or the patch). */
function columnsUnderPia(input, L, band) {
  const {lattice, carved} = L, [sx, sy, sz] = lattice.size, P = input.pial.positions, T = input.pial.triangles, hidden = new Set(band.hidden), list = [];
  const corner = (f, k) => [P[3 * T[3 * f + k]], P[3 * T[3 * f + k] + 1], P[3 * T[3 * f + k] + 2]];
  const cols = new Map();
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) if (carved[lattice.index(x, y, z)] === 1) { const k = x * sy + y, c = cols.get(k) ?? {x, y, top: -1}; c.top = Math.max(c.top, z); cols.set(k, c); }
  const xs = [...cols.values()].map(c => lattice.coordinate(c.x, 0)), ys = [...cols.values()].map(c => lattice.coordinate(c.y, 1)), lo = [Math.min(...xs) - 1, Math.min(...ys) - 1], hi = [Math.max(...xs) + 1, Math.max(...ys) + 1];
  const near = t => Math.max(...t.map(p => p[0])) >= lo[0] && Math.min(...t.map(p => p[0])) <= hi[0] && Math.max(...t.map(p => p[1])) >= lo[1] && Math.min(...t.map(p => p[1])) <= hi[1];
  for (let f = 0; f < T.length / 3; f++) if (!hidden.has(f)) { const t = [0, 1, 2].map(k => corner(f, k)); if (near(t)) list.push(t); }
  for (let t = 0; t < band.patch.triangles.length; t += 3) list.push([0, 1, 2].map(k => { const v = band.patch.triangles[t + k], f = band.patch.face[v]; return [0, 1, 2].map(a => [0, 1, 2].reduce((s, j) => s + band.patch.bary[3 * v + j] * P[3 * T[3 * f + j] + a], 0)); }));
  const roof = (x, y) => { let best = -Infinity; for (const [A, B, C] of list) { const d = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0]); if (Math.abs(d) < 1e-12) continue;
    const u = ((x - A[0]) * (C[1] - A[1]) - (y - A[1]) * (C[0] - A[0])) / d, v = ((B[0] - A[0]) * (y - A[1]) - (B[1] - A[1]) * (x - A[0])) / d;
    if (u >= -1e-6 && v >= -1e-6 && u + v <= 1 + 1e-6) best = Math.max(best, A[2] + u * (B[2] - A[2]) + v * (C[2] - A[2])); } return best; };
  let covered = 0; for (const c of cols.values()) if (roof(lattice.coordinate(c.x, 0), lattice.coordinate(c.y, 1)) > lattice.coordinate(c.top, 2) - .125) covered++;
  return {columns: cols.size, covered};
}

test('recorded 5 s CUSA cut: no carved column stays under un-opened pia, and the one rim welds (was 23 of 60 and 2 of 4 loops)', () => {
  const inp = recorded(), L = bandLattice(inp), band = bandSurface(inp, L, 0, 0), r = columnsUnderPia(inp, L, band);
  assert.equal(r.columns, 60);
  assert.equal(r.covered, 0, JSON.stringify(r));
  assert.equal(band.stats.pialLoops, band.stats.weldedLoops, `${band.stats.pialLoops} rim loops, ${band.stats.weldedLoops} welded`);
  assert.equal(band.stats.cappedLoops, 0);
  assert.ok(band.stats.pialLoops >= 1);
});

test('recorded cut: the incremental builder opens the same columns as the reference', () => {
  const inp = recorded(), carvedCells = new Set(inp.rows.filter(r => r[2] && r[2].some(w => w !== 0xffffffff >>> 0 && w !== -1)).map(r => r[0]));
  const earlier = inp.rows.map(r => carvedCells.has(r[0]) && r[1] >= 7 ? [r[0], r[1], null, r[3]] : r);
  const base = {shape: inp.shape, n: inp.n, spacingMm: inp.spacingMm, labels: inp.labels, pialRegions: inp.pialRegions, brainLabels: inp.brainLabels, outward: inp.outward, pialDepth: inp.pialDepth, pial: inp.pial};
  const builder = new MaterialBandBuilder(base);
  builder.build(earlier, inp.quantumMm, inp.law);
  const held = new Map(earlier.map(r => [r[0], JSON.stringify(r)]));
  const inc = builder.apply({set: inp.rows.filter(r => held.get(r[0]) !== JSON.stringify(r)), drop: [], quantumMm: inp.quantumMm, law: inp.law});
  const full = buildMaterialBand(inp);
  for (const k of ['wall', 'hidden']) assert.deepEqual(Array.from(inc[k]), Array.from(full[k]), k);
  assert.deepEqual(Array.from(inc.carved.values), Array.from(full.carved.values));
  assert.deepEqual(Array.from(inc.patch.triangles), Array.from(full.patch.triangles));
});
