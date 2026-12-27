import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {Stays} from './stays.ts';

test('a stay is drawn between the ends the engine reports, follows them, and goes when the engine drops it', () => {
  const parent = new THREE.Group(), stays = new Stays(), disposed = [];
  const view = (rows, keys = [7]) => ({nativeWorldV1: {assembliesV1: [{instrument: 'cusa'}, {instrument: 'scalp_hook'}]},
    staysV1: {width: 9, keys: new Int32Array(keys), rows: new Float64Array(rows)}});
  const dispose = object => disposed.push(object);
  stays.update(parent, view([0, 0, 0, 0, 0, 10, 8, 1, 1]), dispose);
  const group = parent.children[0], [line, first, second] = group.children;
  assert.deepEqual([line.position.z, line.scale.y, first.position.z, second.visible], [5, 10, 0, false]);
  stays.update(parent, view([4, 0, 0, 4, 6, 0, 8, 0, 1]), dispose);
  assert.equal(parent.children[0], group);
  assert.deepEqual(line.position.toArray(), [4, 3, 0]);
  assert.ok(new THREE.Vector3(0, 1, 0).applyQuaternion(line.quaternion).distanceTo(new THREE.Vector3(0, 1, 0)) < 1e-12);
  assert.ok(second.visible);
  stays.update(parent, view([], []), dispose);
  assert.deepEqual([parent.children.length, disposed], [0, [group]]);
});
