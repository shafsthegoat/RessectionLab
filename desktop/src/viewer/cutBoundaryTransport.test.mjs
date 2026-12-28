import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {CutBoundaryTransport, RestCutSupportIndex} from './cutBoundaryTransport.ts';

const shape = [2, 2, 2];
const affine = [[0, -2, 0, 125], [1, 0, 0, -30], [0, 0, 3, 12], [0, 0, 0, 1]];
const packet = {
  schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'source', originIndex: [0, 0, 0],
  elementCounts: [2, 1, 1], cellsPerElement: 1, motionBoundMm: 2,
  owners: [[0, 0], [4, 1]],
  // Same source face, but two independently moving supports. Interpolation
  // must use the detailed corner offsets of the requested owner.
  elements: [[0, Array.from({length: 8}, (_, i) => [i & 4 ? 1 : 0, 0, 0]).flat()],
    [1, Array.from({length: 8}, () => [2, 0, 0]).flat()]],
};

test('owner-bound V3 displacement uses distinct element sides and the affine linear part', () => {
  const transport = CutBoundaryTransport.decode(packet, 'source', shape, affine);
  assert.ok(transport);
  const delta = new THREE.Vector3(), gradient = new THREE.Matrix3();
  assert.equal(transport.sample({owner: 0, point: [0, 0, 0]}, delta, gradient), true);
  assert.deepEqual(delta.toArray(), [0, -.25, 0]);
  assert.equal(gradient.elements[1], -.5);
  assert.equal(transport.sample({owner: 0, point: [.5, 0, 0]}, delta), true);
  assert.deepEqual(delta.toArray(), [0, -.5, 0]);
  assert.equal(transport.sample({owner: 4, point: [.5, 0, 0]}, delta), true);
  assert.deepEqual(delta.toArray(), [0, -1, 0]);
  assert.equal(transport.sample({owner: 0, point: [.5, 0, 0], coincident: [{owner: 4,point: [.5, 0, 0]}]}, delta), false);
  assert.equal(transport.sample({owner: 0, point: [.51, 0, 0]}, delta), false);
  assert.equal(transport.sample({owner: 7, point: [1, 1, 1]}, delta), false);
  assert.equal(CutBoundaryTransport.decode(packet, 'different', shape, affine), undefined);
  assert.equal(CutBoundaryTransport.decode({...packet, motionBoundMm: 1}, 'source', shape, affine), undefined);
});

test('smoothed positions bind actual retained faces with a gap and unknown tissue fallback', () => {
  const owner = new Uint16Array(8);
  owner[0] = 1;
  // Keep the positive x half of source 0. The exterior is unlabeled,
  // so only the exposed internal plane provides a material witness.
  const index = new RestCutSupportIndex(shape, 2, owner, new Set([1]), new Set(), {0: [0b11110000]}, affine);
  assert.deepEqual(index.nearest([-.2, .1, 0])?.point, [0, .1, 0]);
  assert.deepEqual(index.nearest([.2, 0, 0])?.point, [0, 0, 0]);
  assert.equal(index.nearest([0, .93, 0]), undefined);
  const erased = new RestCutSupportIndex(shape, 2, owner, new Set([1]), new Set([0]), {}, affine);
  assert.equal(erased.nearest([0, 0, 0]), undefined);
});

test('supported face uses the same diagonal interpolation as its collision tetrahedra', () => {
  const cornerOffsets = Array.from({length: 8}, (_, i) => [(i & 3) === 3 ? 1 : 0, 0, 0]).flat();
  const field = CutBoundaryTransport.decode({...packet, elements: [[0, cornerOffsets]], owners: [[0, 0]]}, 'source', shape, affine);
  const delta = new THREE.Vector3();
  const point = [.5, -.25, -.25];
  assert.equal(field.sample({owner: 0, point}, delta), true);
  assert.equal(delta.y, -.03125, 'a bilinear face has .0625 mm displacement here');
  const face = {axis: 0, low: [.5, -.5, -.5], high: [.5, .5, .5]};
  assert.equal(field.sample({owner: 0, point, face}, delta), true);
  assert.equal(delta.y, -.125, 'the physical diagonal interpolates exactly .25 mm');
});

test('carrier orientation is signed relative to its rest affine and checks only retained bits', () => {
  const mirrored = [[-1,0,0,5], [0,1,0,0], [0,0,1,0], [0,0,0,1]];
  const map = (x) => CutBoundaryTransport.decode({
    ...packet, owners: [[0, 0]],
    elements: [[0, Array.from({length:8},(_,i)=>[x(i),0,0]).flat()]],
  }, 'source', shape, mirrored);
  const delta = new THREE.Vector3();
  const point = [0, -.25, 0], voxel = [0, 0, 0];
  const support = {owner: 0, point, carrier: {voxel, n: 2, mask: [255]}};
  // Positive RAS X is negative voxel X under this affine.
  assert.equal(map(() => .1).sample(support, delta), true);
  assert.ok(Math.abs(delta.x + .1) < 1e-12);
  assert.equal(map(i => i & 4 ? 1 : 0).sample(support, delta), false, 'collapsed');
  assert.equal(map(i => i & 4 ? 1.5 : 0).sample(support, delta), false, 'inverted');

  const mixed = map(i => (i & 6) === 6 ? 1.5 : 0);
  assert.equal(mixed.sample(support, delta), false, 'any inverted retained tetrahedron rejects the owner');
  const lowY = {...support, carrier: {voxel, n: 2, mask: [0b00110011]}};
  assert.equal(mixed.sample(lowY, delta), true, 'erased quarters cannot reject an otherwise valid carrier');
});
