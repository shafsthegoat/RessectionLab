import test from 'node:test';
import assert from 'node:assert/strict';
import {alignChain, contourChains, edgeRoughness, orientTriangles, smoothContour, triangulatePolygon, zipper} from './boneCutMesh.ts';
import {clipSheet} from './sourceSurfaceGeometry.ts';

/** A tilted sheet on a jittered grid (like a registered table), z = h + 0.2 x. */
function sheet(n, h, jitter = .15) {
  const positions = [], normals = [], triangles = [];
  let seed = 7;
  const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - .5) * 2 * jitter;
  for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) {
    const x = i * .8 + (i && i < n ? rand() : 0), y = j * .8 + (j && j < n ? rand() : 0);
    positions.push(x, y, h + .2 * x); normals.push(-.196, 0, .98);
  }
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const a = i * (n + 1) + j, b = a + 1, c = a + n + 1, d = c + 1;
    triangles.push(a, c, b, b, c, d);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)};
}
// A round hole of radius 14 around (20, 20): value >= 0 keeps bone.
const hole = p => Float32Array.from({length: p.length / 3}, (_, v) => Math.hypot(p[3 * v] - 20, p[3 * v + 1] - 20) - 14);

test('the cut edge is a closed contour whose vertices the wall strip shares (no T-junction), smooth after sliding', () => {
  const outer = sheet(50, 10), inner = sheet(50, 6);
  const o = clipSheet(outer.positions, outer.normals, outer.triangles, hole(outer.positions));
  const i = clipSheet(inner.positions, inner.normals, inner.triangles, hole(inner.positions));
  for (const [part, base] of [[o, outer], [i, inner]]) smoothContour(part, base, 1.5);
  const [co] = contourChains(o), [ci] = contourChains(i);
  assert.ok(co.closed && ci.closed && contourChains(o).length === 1);
  // Contour vertices lie on the circle, and are shared by the table's own triangles.
  for (const v of co.vertices) assert.ok(Math.abs(Math.hypot(o.positions[3 * v] - 20, o.positions[3 * v + 1] - 20) - 14) < .12);
  const used = new Set(o.indices);
  assert.ok(co.vertices.every(v => used.has(v)));
  // (A 5 mm moving average of a 14 mm circle itself sits about 0.07 mm inside it.)
  assert.ok(edgeRoughness(o.positions, co.vertices, true) < .15, String(edgeRoughness(o.positions, co.vertices, true)));
  // The strip uses every vertex of both contours: identical positions, so the rim is watertight.
  const lower = alignChain(o.positions, co.vertices, i.positions, ci.vertices, true);
  const tris = zipper(o.positions, co.vertices, i.positions, lower, true, true);
  const usedTop = new Set(), usedBottom = new Set();
  for (const [s0, i0, s1, i1, s2, i2] of tris) for (const [side, k] of [[s0, i0], [s1, i1], [s2, i2]]) (side ? usedBottom : usedTop).add(k);
  assert.equal(usedTop.size, co.vertices.length);
  assert.equal(usedBottom.size, lower.length);
  // No folded wall triangle: neighbours across an edge face the same way.
  const pos = [...co.vertices.flatMap(v => [0, 1, 2].map(a => o.positions[3 * v + a])), ...lower.flatMap(v => [0, 1, 2].map(a => i.positions[3 * v + a]))];
  const n = co.vertices.length, idx = Uint32Array.from(tris.flatMap(([s0, i0, s1, i1, s2, i2]) => [s0 ? n + i0 : i0, s1 ? n + i1 : i1, s2 ? n + i2 : i2]));
  const normal = (a, b, c) => { const u = [0, 1, 2].map(k => pos[3 * b + k] - pos[3 * a + k]), w = [0, 1, 2].map(k => pos[3 * c + k] - pos[3 * a + k]);
    return [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]; };
  const oriented = orientTriangles(idx, (a, b, c) => { const m = normal(a, b, c); return Math.sign(-(m[0] * (pos[3 * a] - 20) + m[1] * (pos[3 * a + 1] - 20))); });
  const byEdge = new Map();
  for (let t = 0; t < oriented.length; t += 3) for (let k = 0; k < 3; k++) {
    const a = oriented[t + k], b = oriented[t + (k + 1) % 3], key = a < b ? a + ',' + b : b + ',' + a;
    (byEdge.get(key) ?? byEdge.set(key, []).get(key)).push(t);
  }
  let flipped = 0;
  for (const ts of byEdge.values()) if (ts.length === 2) {
    const [p, q] = ts.map(t => normal(oriented[t], oriented[t + 1], oriented[t + 2]));
    if (p[0] * q[0] + p[1] * q[1] + p[2] * q[2] < 0) flipped++;
  }
  assert.equal(flipped, 0);
});

test('the roughness metric is unbiased by uneven spacing and sees a sawtooth', () => {
  const smooth = [], saw = [];
  let a = 0, k = 0;
  while (a < 2 * Math.PI) {
    smooth.push(30 * Math.cos(a), 30 * Math.sin(a), 0);
    const r = 30 + (k++ % 2 ? .3 : -.3);
    saw.push(r * Math.cos(a), r * Math.sin(a), 0);
    a += (.05 + (k % 3) * .4) / 30;
  }
  const chain = Array.from({length: smooth.length / 3}, (_, i) => i);
  // A 5 mm moving average of a 30 mm circle sits about 0.035 mm inside it: the metric's floor.
  assert.ok(edgeRoughness(Float32Array.from(smooth), chain, true) < .05);
  assert.ok(edgeRoughness(Float32Array.from(saw), chain, true) > .2);
});

test('a floor polygon triangulates to its own area', () => {
  const xy = [0, 0, 4, 0, 4, 1, 1, 1, 1, 3, 4, 3, 4, 4, 0, 4];
  const t = triangulatePolygon(xy);
  let area = 0;
  for (let i = 0; i < t.length; i += 3) {
    const [a, b, c] = [t[i], t[i + 1], t[i + 2]];
    area += Math.abs((xy[2 * b] - xy[2 * a]) * (xy[2 * c + 1] - xy[2 * a + 1]) - (xy[2 * c] - xy[2 * a]) * (xy[2 * b + 1] - xy[2 * a + 1])) / 2;
  }
  assert.ok(Math.abs(area - 10) < 1e-9);
});
