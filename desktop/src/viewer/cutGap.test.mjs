import test from 'node:test';
import assert from 'node:assert/strict';
import {facingVertices, gapsOf} from './cutGap.ts';

// Two lips .4 mm apart, facing each other, four vertices each.
const lip = (x) => [0, 1].flatMap(y => [0, 1].flatMap(z => [x, y, z]));
const positions = new Float32Array([...lip(0), ...lip(.4)]);
const normals = new Float32Array([...Array(4).fill([1, 0, 0]).flat(), ...Array(4).fill([-1, 0, 0]).flat()]);

test('each lip faces the other, and the gap follows them as they part', () => {
  const facing = facingVertices(positions, normals), gap = new Float32Array(8);
  assert.deepEqual([...facing], [4, 5, 6, 7, 0, 1, 2, 3]);
  gapsOf(positions, facing, gap).forEach(g => assert.ok(Math.abs(g - .4) < 1e-6));
  const parted = positions.map((v, i) => i >= 12 && i % 3 === 0 ? v + 4 : v);
  gapsOf(parted, facing, gap).forEach(g => assert.ok(Math.abs(g - 4.4) < 1e-5));
});

test('a wall that faces nothing is wide open, and lengths follow the grid spacing', () => {
  const lone = facingVertices(positions.slice(0, 12), normals.slice(0, 12)), gap = new Float32Array(4);
  assert.deepEqual([...lone], [-1, -1, -1, -1]);
  assert.ok(gapsOf(positions, lone, gap).every(g => g === 100));
  const facing = facingVertices(positions, normals, .5);
  assert.ok(Math.abs(gapsOf(positions, facing, new Float32Array(8), .5)[0] - .2) < 1e-6);
});

test('each point of a winding cut faces the nearest point across it that lies within the cone of its normal', t => {
  const p = [], n = [];
  for (const side of [-1, 1]) for (let i = 0; i < 60; i++) for (let k = 0; k < 8; k++) {
    // The cut opens from .1 mm to 5 mm, so its last part faces nothing within reach.
    const x = i / 5, y = Math.sin(x) + side * (.05 + .0004 * i * i * i / 35), slope = Math.cos(x), l = Math.hypot(slope, 1);
    p.push(x, y, k / 4 + .01 * ((i * 7 + k * 3) % 5)); n.push(side * slope / l, -side / l, 0);
  }
  const facing = facingVertices(Float32Array.from(p), Float32Array.from(n)), at = v => [0, 1, 2].map(a => Math.fround(p[3 * v + a]));
  const previous = process.env.RESECTIONLAB_REFERENCE_PATHS;
  t.after(() => {
    if (previous === undefined) delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    else process.env.RESECTIONLAB_REFERENCE_PATHS = previous;
  });
  process.env.RESECTIONLAB_REFERENCE_PATHS = 'head-wall-search';
  assert.deepEqual(facing, facingVertices(Float32Array.from(p), Float32Array.from(n)));
  let faced = 0, wide = 0;
  for (let v = 0; v < p.length / 3; v++) {
    let best = 3;
    for (let w = 0; w < p.length / 3; w++) {
      const d = at(w).map((x, a) => x - at(v)[a]), length = Math.hypot(...d);
      const along = d.reduce((s, x, a) => s + x * n[3 * v + a], 0), across = [0, 1, 2].reduce((s, a) => s + n[3 * w + a] * n[3 * v + a], 0);
      if (length > 0 && along >= .7 * length && across <= -.3) best = Math.min(best, length);
    }
    // The search goes out along the normal a cell at a time, so it covers the whole cone up to 1.4 mm.
    if (best < 1.4) { faced++; assert.ok(facing[v] >= 0 && Math.abs(Math.hypot(...at(facing[v]).map((x, a) => x - at(v)[a])) - best) < 1e-6, `${v}`); }
    else if (best === 3) { wide++; assert.equal(facing[v], -1); }
  }
  assert.ok(faced > 300 && wide > 50, `${faced} ${wide}`);
});
