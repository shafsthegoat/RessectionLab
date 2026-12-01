import assert from 'node:assert/strict';
import test from 'node:test';
import {FieldWallCore} from './fieldWallCore.ts';
import {PialDepthIndex} from './pialDepthIndex.ts';

const square = new Float32Array([0, 0, 0, 2, 0, 0, 0, 2, 0, 2, 2, 0]);
const outward = new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1]);
const strictNear = (actual, expected) => assert.ok(actual !== null && Math.abs(actual - expected) < 1e-8, `${actual}, expected ${expected}`);

test('triangle depth takes its side from stored outward normals and keeps the shared diagonal', () => {
  const winding = new Uint32Array([0, 2, 1, 1, 3, 2]);
  const pia = new PialDepthIndex(square, outward, winding);
  strictNear(pia.depth(.4, .6, -.25, 2.5), .25);
  strictNear(pia.depth(1, 1, .25, 2.5), -.25);
  assert.equal(pia.depth(.4, .6, .251, .25), null, 'the reach is unchanged');
  assert.deepEqual([...winding], [0, 2, 1, 1, 3, 2], 'the source index is never reordered');
});

test('open features and degenerate triangles cannot assign an unsupported side', () => {
  const positions = new Float32Array([...square, .6, .6, .2, .8, .8, .2, 1, 1, .2]);
  const normals = new Float32Array([...outward, 0, 0, 1, 0, 0, 1, 0, 0, 1]);
  const pia = new PialDepthIndex(positions, normals, new Uint32Array([0, 1, 2, 4, 5, 6]));
  strictNear(pia.depth(.8, .8, .21, 2.5), -.21);
  assert.equal(pia.depth(-.1, .5, .2, 2.5), null, 'open edge');
  assert.equal(pia.depth(-.1, -.1, .2, 2.5), null, 'open vertex');
  assert.equal(pia.depth(0, .5, 0, 2.5), 0, 'a point on the registered geometry has zero distance');
  const duplicate = new PialDepthIndex(square, outward, new Uint32Array([0, 1, 2, 2, 1, 0]));
  assert.equal(duplicate.depth(-.1, .5, .2, 2.5), null, 'a duplicate face does not close the open edge');
});

test('opposite signs from equidistant sheets defer to existing evidence independent of traversal order', () => {
  const points = new Float32Array([...square.slice(0, 9), 0, 0, 1, 2, 0, 1, 0, 2, 1]);
  const normals = new Float32Array(Array.from({length: 6}, () => [0, 0, 1]).flat());
  for (const triangles of [[0, 1, 2, 3, 4, 5], [3, 4, 5, 0, 1, 2]]) {
    const pia = new PialDepthIndex(points, normals, new Uint32Array(triangles));
    assert.equal(pia.depth(.5, .5, .5, 2.5), null);
  }
});

test('a complete source triangle fan provides a side at its shared vertex', () => {
  const points = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]);
  const normals = new Float32Array([-1, -1, -1, 1, -.1, -.1, -.1, 1, -.1, -.1, -.1, 1]);
  const ring = [0, 2, 1, 0, 1, 3, 0, 3, 2];
  const closed = new PialDepthIndex(points, normals, new Uint32Array([...ring, 1, 2, 3]));
  strictNear(closed.depth(-.2, -.2, -.2, 2.5), -.2 * Math.sqrt(3));
  const open = new PialDepthIndex(points, normals, new Uint32Array(ring.slice(0, 6)));
  assert.equal(open.depth(-.2, -.2, -.2, 2.5), null);
  const second = new PialDepthIndex(new Float32Array([...points, 1.1,.15,.15, .15,1.1,.15, .15,.15,1.1]),
    new Float32Array([...normals, ...normals.slice(3)]), new Uint32Array([...ring, 0,5,4, 0,4,6, 0,6,5]));
  assert.equal(second.depth(-.2, -.2, -.2, 2.5), null, 'disconnected closed fans do not establish a manifold side');
});

test('the resident cut-wall index sharpens keep only, with the same clip field and extracted positions', () => {
  const shape = [7, 7, 7], owner = new Uint16Array(343).fill(1);
  const positions = new Float32Array([1, 1, 3.4, 5, 1, 3.4, 1, 5, 3.4, 5, 5, 3.4]);
  const normals = new Float32Array(Array.from({length: 4}, () => [.25, 0, 1]).flat());
  const triangles = new Uint32Array([0, 1, 2, 1, 3, 2]);
  const init = {shape, owner, n: 4, brainIds: [1], vesselIds: [], regions: [{id: 1, name: 'Cortex', material: 'soft_tissue'}],
    pial: {positions, normals}, outward: [0, 0, 1], spacing: 1};
  const removedAdded = [];
  for (let x = 1; x <= 4; x++) for (let y = 1; y <= 4; y++) for (let z = 2; z <= 4; z++) removedAdded.push((x * 7 + y) * 7 + z);
  const change = {removedAdded, removedDropped: [], partial: [], emptiedAdded: [], emptiedDropped: []};
  const before = new FieldWallCore(init).update(change).changed;
  const after = new FieldWallCore({...init, pial: {...init.pial, triangles}}).update(change).changed;
  assert.ok(after.length > 0);
  let changed = 0;
  for (const [i, revised] of after.entries()) {
    const old = before[i];
    assert.equal(old.key, revised.key);
    for (const field of ['positions', 'indices', 'normals', 'values', 'half']) assert.deepEqual(revised[field], old[field]);
    for (let i = 0; i < old.keep.length; i++) if (old.keep[i] !== revised.keep[i]) changed++;
  }
  assert.ok(changed > 0, 'the actual worker uses the triangle distance in the admitted band');
});
