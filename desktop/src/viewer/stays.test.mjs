import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {Stays} from './stays.ts';

test('only the matching drawn tip gets the force borne by its line before parking', () => {
  const stays = new Stays(), parent = new THREE.Group();
  const show = rows => stays.update(parent, {
    nativeWorldV1: {assembliesV1: [{instrument: 'scalp_hook'}, {instrument: 'stay_suture'}]},
    staysV1: {width: 9, keys: Int32Array.from(rows, (_, i) => i), rows: new Float64Array(rows.flat())},
  }, () => {});
  const tip = {inserted: true, instrument: 'scalp_hook', position: [2, 3, 4]};
  const hook = [1, 1, 1, ...tip.position, 5.61, 1, 0], other = [3, 4, 5, 2, 3, 4.5, 1.82, 1, 1];
  show([hook, other]);
  assert.equal(stays.loadAt(tip), 5.61);
  assert.equal(stays.loadAt({...tip, position: [2, 3, 4.5], instrument: 'stay_suture'}), 1.82);
  assert.equal(stays.loadAt({...tip, instrument: 'stay_suture'}), undefined);
  assert.equal(stays.loadAt({...tip, position: [2, 3, 4.05]}), undefined);
  assert.equal(stays.loadAt({...tip, inserted: false}), undefined);
  show([[1, 1, 1, ...tip.position, 0, 1, 0]]);
  assert.equal(stays.loadAt(tip), 0);
  show([[1, 1, 1, ...tip.position, 12, 0, 0]]);
  assert.equal(stays.loadAt(tip), undefined);
  show([]);
  assert.equal(stays.loadAt(tip), undefined);
});

test('a stay is drawn between the ends the engine reports, follows them, and goes when the engine drops it', () => {
  const parent = new THREE.Group(), stays = new Stays(), disposed = [];
  const view = (rows, keys = [7]) => ({nativeWorldV1: {assembliesV1: [{instrument: 'cusa'}, {instrument: 'stay_suture'}]},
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

test('a scalp hook is a curved wire that bears on the tissue at its bend, with its shank along the pull and its line from the shank', () => {
  const parent = new THREE.Group(), stays = new Stays();
  const view = (...end) => ({nativeWorldV1: {assembliesV1: [{instrument: 'scalp_hook'}]},
    staysV1: {width: 9, keys: new Int32Array([1]), rows: new Float64Array([1, 2, 3, ...end, 12, 1, 0])}});
  const points = mesh => { mesh.updateMatrixWorld(true); const p = mesh.geometry.getAttribute('position');
    return Array.from({length: p.count}, (_, i) => new THREE.Vector3().fromBufferAttribute(p, i).applyMatrix4(mesh.matrixWorld)); };
  for (const end of [[1, 2, 63], [41, 2, 33], [1, -58, 3]]) {
    stays.update(parent, view(...end), () => {});
    const [line, hook] = parent.children[0].children, bite = new THREE.Vector3(1, 2, 3), tip = new THREE.Vector3(...end);
    const pull = tip.clone().sub(bite).normalize(), at = points(hook).map(p => p.sub(bite));
    assert.ok(at.every(p => p.dot(pull) > -.5 && p.dot(pull) < 10.5), 'the bend is at the bite and the shank lies along the pull');
    assert.ok(Math.max(...at.map(p => p.clone().addScaledVector(pull, -p.dot(pull)).length())) < 2.3, 'slender');
    const ends = points(line).map(p => p.clone().sub(tip).length());
    assert.ok(Math.min(...ends) < .7 && Math.max(...points(line).map(p => p.sub(bite).length() < 9.5 ? 1 : 0)) === 0, 'the line runs from the shank to the bar');
  }
});
