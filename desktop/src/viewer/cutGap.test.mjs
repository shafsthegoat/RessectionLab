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
