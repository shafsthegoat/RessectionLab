import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {bleedingFilms, cavityDepths, cavityWallFinish, OOZE_STREAK_LENGTH_MM} from './cavityWallFinish.ts';

// A vertical wall (x = 0) sampled every 0.25 mm in y and z; gravity is -z.
const wall = [];
for (let y = -3; y <= 3; y += .25) for (let z = -8; z <= 2; z += .25) wall.push(0, y, z);
const positions = Float32Array.from(wall), at = (y, z) => wall.findIndex((_, i) => i % 3 === 0 && Math.abs(wall[i + 1] - y) < 1e-6 && Math.abs(wall[i + 2] - z) < 1e-6) / 3;

test('an active ooze site is a glistening spot feeding a thin streak down the wall along gravity', () => {
  const {blood, clot} = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: 1}], [0, 0, -1]);
  assert.ok(blood[at(0, 0)] > .5);
  // Down the wall: still wet 2 mm below, thinning with length; never above the site or far to the side.
  assert.ok(blood[at(0, -2)] > .25 && blood[at(0, -2)] < blood[at(0, 0)]);
  assert.ok(blood[at(0, -2 * OOZE_STREAK_LENGTH_MM / 1.5)] < blood[at(0, -2)]);
  assert.ok(blood[at(0, 1.5)] < .01 && blood[at(1.5, -2)] < .01);
  assert.ok(clot.every(v => v === 0));
});

test('a stopped site is a small dull patch, not a streak; no site draws nothing', () => {
  const {blood, clot} = bleedingFilms(positions, [{point: [0, 0, 0], active: false, rate: 0}], [0, 0, -1]);
  assert.ok(clot[at(0, 0)] > .9 && clot[at(0, -2)] < .01 && blood.every(v => v === 0));
  const none = bleedingFilms(positions, [], [0, 0, -1]);
  assert.ok(none.blood.every(v => v === 0) && none.clot.every(v => v === 0));
});

test('the wall darkens with depth below the cavity mouth and its finish is installed once', () => {
  const depth = cavityDepths(positions, [0, 0, 1]);
  assert.equal(depth[at(0, 2)], 0);
  assert.ok(Math.abs(depth[at(0, -8)] - 10) < 1e-6);
  const material = new THREE.MeshStandardMaterial();
  cavityWallFinish(material); cavityWallFinish(material);
  const shader = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <color_fragment>\n#include <roughnessmap_fragment>\n#include <normal_fragment_maps>\n#include <clearcoat_normal_fragment_maps>\n#include <lights_fragment_end>'};
  material.onBeforeCompile(shader, null);
  assert.equal(shader.vertexShader.match(/attribute float bloodFilm/g).length, 1);
  assert.match(shader.fragmentShader, /smoothstep\(\.3,7\.0,vCavityDepth\)/);
  assert.match(shader.fragmentShader, /normal=normalize\(normal\+\.2\*jitter\)/);
  // Highlights: a roughness floor, and the specular falling off with depth (to 0.15 by 7 mm).
  assert.match(shader.fragmentShader, /roughnessFactor=max\(/);
  assert.match(shader.fragmentShader, /reflectedLight\.directSpecular\*=specDepth/);
  assert.match(shader.fragmentShader, /mix\(1\.,0\.15,smoothstep\(\.3,7\.0,vCavityDepth\)\)/);
  // The clearcoat lobe is jittered too (it otherwise uses the flat geometry normal: a square glint).
  assert.match(shader.fragmentShader, /clearcoatNormal=normalize\(clearcoatNormal\+\.2\*/);
});
