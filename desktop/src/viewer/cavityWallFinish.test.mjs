import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {bleedingFilms, cavityDepths, cavityWallFinish, OOZE_FULL_RATE_MM3_PER_S, OOZE_STREAK_LENGTH_MM} from './cavityWallFinish.ts';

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

test('a rivulet runs from an active site down to the recorded pool level and stops there; a submerged site has none', () => {
  const {blood} = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S, runMm: 6}], [0, 0, -1]);
  // Still wet 5 mm down (past the free-standing streak's fade), dry under the pool's level.
  assert.ok(blood[at(0, -5)] > .4, String(blood[at(0, -5)]));
  assert.ok(blood[at(0, -7)] < .01);
  const under = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S, runMm: -2}], [0, 0, -1]).blood;
  assert.ok(under[at(0, 0)] > .5 && under[at(0, -2)] < .01, 'only the spot at the site under the liquid');
  // A slower site draws a fainter film.
  const slow = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S / 10, runMm: 6}], [0, 0, -1]).blood;
  assert.ok(slow[at(0, -3)] < .7 * blood[at(0, -3)]);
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
  assert.match(shader.fragmentShader, /normal=normalize\(normal\+\.09\*jitter\)/);
  // Highlights: a roughness floor, and the specular falling off with depth (to 0.15 by 7 mm).
  assert.match(shader.fragmentShader, /roughnessFactor=max\(/);
  assert.match(shader.fragmentShader, /reflectedLight\.directSpecular\*=specDepth/);
  assert.match(shader.fragmentShader, /mix\(1\.,0\.15,smoothstep\(\.3,7\.0,vCavityDepth\)\)/);
  // The clearcoat lobe is jittered too (it otherwise uses the flat geometry normal: a square glint).
  assert.match(shader.fragmentShader, /clearcoatNormal=normalize\(clearcoatNormal\+\.09\*/);
  // Wet parenchyma: wrapped (subsurface-like) falloff and less light from the mouth on steep walls.
  assert.match(shader.fragmentShader, /wrapGain/);
  assert.match(shader.fragmentShader, /reflectedLight\.indirectDiffuse\*=mix\(/);
});

test('a wall where every site is bleeding reads wet red; the same wall after tamponade is dry with no char; bipolar chars', () => {
  // A 10 x 10 mm wall patch with a site every 0.5 mm (denser than the sheen threshold).
  const pts = [], sites = [];
  for (let x = 0; x <= 10; x += .5) for (let y = 0; y <= 10; y += .5) { pts.push(x, y, 0); sites.push([x, y, 0]); }
  const positions = Float32Array.from(pts), at = (stop) => sites.map(point => ({point, active: stop === 0, rate: 1, stop}));
  const wet = bleedingFilms(positions, at(0), [0, -1, 0]), pressed = bleedingFilms(positions, at(3), [0, -1, 0]), burnt = bleedingFilms(positions, at(1), [0, -1, 0]);
  const mean = a => a.reduce((s, v) => s + v, 0) / a.length;
  assert.ok(mean(wet.blood) > .6 && mean(wet.clot) === 0);
  assert.ok(mean(pressed.blood) === 0 && Math.max(...pressed.clot) <= .3 + 1e-6, 'tamponade leaves a faint mark below the char threshold');
  assert.ok(mean(burnt.clot) > .9, 'bipolar coagulation marks the bed');
});
