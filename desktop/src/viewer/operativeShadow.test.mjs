import assert from 'node:assert/strict';
import test from 'node:test';
import {fitOperativeShadow} from './operativeShadow.ts';

// A generated field: camera 48 mm above the target looking down -z, lamp beside the camera, a 15 mm window.
const camera = {position: [0, 0, 48], target: [0, 0, 0], fovDeg: 8.58, aspect: 1};
const light = [2, 0, 48];

test('the shadow box covers the visible receivers, not more, so a texel shrinks with the microscope zoom', () => {
  const opening = {centerMm: [0, 0, 0], radiusMm: 15};
  const near = fitOperativeShadow({camera, light, mapSize: 1024});
  assert.equal(near.boundedBy, 'view');
  const half = 48 * Math.tan(8.58 * Math.PI / 360);
  assert(near.cover >= Math.SQRT2 * half - 1e-9 && near.cover < Math.SQRT2 * half + 1e-6, 'the frustum corner at the target');
  assert(near.extent > near.cover && near.extent < near.cover * 1.05, 'a small margin for the tilt and the filter');
  assert.equal(near.texelMm, 2 * near.extent / 1024);
  // With a window and no cavity yet, receivers may lie up to the window radius behind the target (the curved cortex).
  const windowed = fitOperativeShadow({camera, light, opening, mapSize: 1024});
  assert(Math.abs(windowed.cover - Math.SQRT2 * (48 + 15) * Math.tan(8.58 * Math.PI / 360)) < 1e-9);
  const wide = fitOperativeShadow({camera: {...camera, fovDeg: 40}, light, opening, mapSize: 1024});
  assert.equal(wide.boundedBy, 'window', 'a wide view is bounded by the craniotomy window');
  assert(Math.abs(wide.cover - 15) < 1e-9);
  assert(wide.texelMm > near.texelMm * 3);
});

test('the cavity depth widens the box (the frustum grows behind the target) and the far plane reaches past it', () => {
  const corners = [];
  for (let k = 0; k < 8; k++) corners.push([(k & 1) ? 3 : -3, (k & 2) ? 3 : -3, (k & 4) ? 0 : -10]);
  const flat = fitOperativeShadow({camera, light, mapSize: 1024});
  const deep = fitOperativeShadow({camera, light, cavityCorners: corners, mapSize: 1024});
  assert(deep.extent > flat.extent);
  const lightDistance = Math.hypot(2, 0, 48);
  assert(deep.far > lightDistance + 9.9, 'the deepest cavity corner is inside the shadow camera');
  assert(flat.far >= lightDistance + 1);
});

test('a window off the view axis bounds the box by its far edge as seen from the lamp', () => {
  const opening = {centerMm: [5, 0, 0], radiusMm: 2};
  const fit = fitOperativeShadow({camera: {...camera, fovDeg: 40}, light, opening, mapSize: 2048});
  assert.equal(fit.boundedBy, 'window');
  assert(Math.abs(fit.cover - 7) < 0.01);
});
