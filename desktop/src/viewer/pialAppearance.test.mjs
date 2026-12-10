import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {foldField, pialFold, PialAppearance} from './pialAppearance.ts';

// A corrugated sheet z = A sin(2πx/L): crowns at sin = 1, fundi at sin = -1, outward +z.
function sheet(n = 120, step = .5, A = 2.5, L = 16) {
  const positions = [], normals = [], triangles = [];
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const x = i * step, y = j * step, z = 30 + A * Math.sin(2 * Math.PI * x / L);
    const dz = A * 2 * Math.PI / L * Math.cos(2 * Math.PI * x / L), l = Math.hypot(dz, 1);
    positions.push(x + 10, y + 10, z); normals.push(-dz / l, 0, 1 / l);
  }
  for (let i = 0; i + 1 < n; i++) for (let j = 0; j + 1 < n; j++) {
    const a = i * n + j, b = a + n;
    triangles.push(a, b, a + 1, a + 1, b, b + 1);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles), n, step, A, L};
}

test('the fold is positive on gyral crowns and negative in sulcal fundi, from the mesh alone', () => {
  const s = sheet();
  const fold = pialFold(s.positions, s.normals, s.triangles);
  let crown = 0, fundus = 0, crowns = 0, fundi = 0;
  for (let i = 20; i < s.n - 20; i++) for (let j = 20; j < s.n - 20; j++) {
    const v = i * s.n + j, phase = Math.sin(2 * Math.PI * i * s.step / s.L);
    if (phase > .95) { crown += fold[v]; crowns++; }
    if (phase < -.95) { fundus += fold[v]; fundi++; }
  }
  assert.ok(crown / crowns > .2, `crown ${crown / crowns}`);
  assert.ok(fundus / fundi < -.2, `fundus ${fundus / fundi}`);
});

test('the fold field is one texture read at the rest point: the same tissue point gives the same value', () => {
  const s = sheet();
  const field = foldField(s.positions, s.normals, s.triangles);
  const appearance = new PialAppearance();
  appearance.set(field, [0, 0, 1]);
  assert.equal(appearance.uniforms.uFoldOn.value, true);
  const crown = [10 + 4, 30, 30 + 2.5], fundus = [10 + 12, 30, 30 - 2.5];
  assert.ok(appearance.foldAt(crown) > .2, `${appearance.foldAt(crown)}`);
  assert.ok(appearance.foldAt(fundus) < -.2, `${appearance.foldAt(fundus)}`);
  // Off the sheet (no pia) the field is neutral.
  assert.ok(Math.abs(appearance.foldAt([-50, -50, -50])) < .01);
  appearance.dispose();
});

test('installing the appearance changes only the program key and shader text, never geometry', () => {
  const appearance = new PialAppearance();
  const material = new THREE.MeshStandardMaterial();
  const key = material.customProgramCacheKey();
  appearance.install(material, 'sourcePialVoxel', {uCavityOn: {value: false}, uCavity: {value: null}, uCavityOrigin: {value: new THREE.Vector3()}, uCavityStep: {value: 1}});
  assert.notEqual(material.customProgramCacheKey(), key);
  const shader = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <color_fragment>\n#include <opaque_fragment>'};
  material.onBeforeCompile(shader, null);
  assert.match(shader.vertexShader, /attribute vec3 sourcePialVoxel;/);
  assert.match(shader.vertexShader, /vFoldRest=sourcePialVoxel;/);
  assert.ok(shader.uniforms.uFold && shader.uniforms.uFoldCavity);
  assert.match(shader.fragmentShader, /#include <opaque_fragment>/);
});
