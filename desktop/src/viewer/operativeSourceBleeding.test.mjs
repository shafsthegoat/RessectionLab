import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {OOZE_RATE_MISSING_NOTE, OperativeSourceScene, oozeFieldRate} from './operativeSourceScene.ts';
import {OOZE_FULL_RATE_MM3_PER_S} from './cavityWallFinish.ts';

const SHAPE = [4, 4, 4];
const AFFINE = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const cell = (i, j, k) => (i * SHAPE[1] + j) * SHAPE[2] + k;

/** The scene's bleeding update on a minimal wall: one vertex at each ooze site (removed cell above its source). */
function drawBleeding(bleeding) {
  const positions = new Float32Array([1, 1, 1.5, 2, 2, 1.5]);
  const scene = Object.create(OperativeSourceScene.prototype);
  Object.assign(scene, {shape: SHAPE, affine: AFFINE, outwardVoxel: [0, 0, 1], cavityWalls: [{}], oozeRateNote: null,
    cavityFilms: {positions, blood: new THREE.BufferAttribute(new Float32Array(2), 1),
      clot: new THREE.BufferAttribute(new Float32Array(2), 1), key: ''}});
  scene.updateBleeding({stateId: 'sha256:x', vesselBleedingV1: bleeding});
  return {blood: Array.from(scene.cavityFilms.blood.array), note: scene.oozeRateNote};
}

// Two active ooze sites (open areas 1 and 3 mm²); [faceBits, area, source cell, stopped, dose, loss].
const oozeCells = {[cell(1, 1, 2)]: [0, 1, cell(1, 1, 1), 0, 0, 0], [cell(2, 2, 2)]: [0, 3, cell(2, 2, 1), 0, 0, 0]};
const ooze = OOZE_FULL_RATE_MM3_PER_S / 4;

test('ooze sites share the ooze-only rate; an open vessel wound does not brighten them', () => {
  const quiet = drawBleeding({oozeCells, rateMm3PerSecond: ooze, oozeRateMm3PerSecond: ooze, woundRateMm3PerSecond: 0});
  const wound = drawBleeding({oozeCells, rateMm3PerSecond: ooze + 400, oozeRateMm3PerSecond: ooze, woundRateMm3PerSecond: 400});
  assert.deepEqual(wound.blood, quiet.blood);
  assert.equal(wound.note, null);
  // Sharing by open area: the larger site (3/4 of the rate) draws the stronger film, neither saturated.
  assert.ok(quiet.blood[1] > quiet.blood[0] && quiet.blood[0] > 0 && quiet.blood[1] < 1);
});

test('a bundle without the ooze-only rate draws no film at active sites and says why', () => {
  const old = drawBleeding({oozeCells, rateMm3PerSecond: ooze + 400});
  assert.deepEqual(old.blood, [0, 0]);
  assert.equal(old.note, OOZE_RATE_MISSING_NOTE);
  assert.deepEqual(oozeFieldRate({rateMm3PerSecond: 5}), {rate: null, note: OOZE_RATE_MISSING_NOTE});
  assert.deepEqual(oozeFieldRate({rateMm3PerSecond: 5, oozeRateMm3PerSecond: 2}), {rate: 2, note: null});
  // Stopped sites keep their clot mark without any rate.
  const stopped = drawBleeding({oozeCells: {[cell(1, 1, 2)]: [0, 0, cell(1, 1, 1), 1, 0, 0]}, rateMm3PerSecond: 400});
  assert.equal(stopped.note, null);
});
