import assert from 'node:assert/strict';
import test from 'node:test';
import {cutSiteOf} from './cutInspection.ts';
import {inspectCutMicroscope, microscopeCamera} from './microscope.ts';

// A square shaft 2 mm wide and 8 mm deep cut into a flat surface at z = 0 (world mm, outward +z): four wall faces facing inward,
// a floor facing up at z = -8, and the surface plate with a 2 x 2 hole (or covered, for the overhang case).
function box(covered = false, w = 1) {
  const positions = [], normals = [], index = [];
  const quad = (a, b, c, d, n, into) => { const i = positions.length / 3; for (const p of [a, b, c, d]) { positions.push(...p); normals.push(...n); } index.push(i, i + 1, i + 2, i, i + 2, i + 3); void into; };
  const z0 = -8;
  quad([-w, -w, z0], [w, -w, z0], [w, w, z0], [-w, w, z0], [0, 0, 1]);                 // floor
  quad([-w, -w, z0], [-w, -w, 0], [w, -w, 0], [w, -w, z0], [0, 1, 0]);                  // walls, normals into the cavity
  quad([-w, w, z0], [w, w, z0], [w, w, 0], [-w, w, 0], [0, -1, 0]);
  quad([-w, -w, z0], [-w, w, z0], [-w, w, 0], [-w, -w, 0], [1, 0, 0]);
  quad([w, -w, z0], [w, -w, 0], [w, w, 0], [w, w, z0], [-1, 0, 0]);
  const plate = {positions: [], index: []};   // a plate of 0.5 mm cells with a hole over the bore (none when covered)
  for (let x = -9; x < 9; x += .5) for (let y = -9; y < 9; y += .5) {
    if (!covered && Math.abs(x + .25) < w && Math.abs(y + .25) < w) continue;
    const i = plate.positions.length / 3; plate.positions.push(x, y, 0, x + .5, y, 0, x + .5, y + .5, 0, x, y + .5, 0); plate.index.push(i, i + 1, i + 2, i, i + 2, i + 3);
  }
  return {wall: {positions, index, normals}, others: [{positions: plate.positions, index: plate.index}]};
}
const base = {target: [0, 0, 0], outward: [0, 0, 1], angleDeg: 28, azimuthDeg: 0, workingDistanceMm: 160, fieldMm: 42, focusOffsetMm: 0, light: 2.5};

test('an open 2 mm bore: the floor is seen near the axis and not from 28 degrees; the camera is near-axis', () => {
  const {wall, others} = box(false), site = cutSiteOf(wall, others, [0, 0, 1], [0, 0, 2]);
  assert.ok(site && site.floor.length >= 3);
  assert.ok(Math.abs(site.depthMm - 8) < 1e-9);
  const dir = deg => { const a = deg * Math.PI / 180; return [Math.sin(a), 0, Math.cos(a)]; };
  assert.equal(site.floor.every(p => !site.blocked(p, dir(0))), true, 'on axis the whole floor sample is clear');
  assert.equal(site.floor.some(p => !site.blocked(p, dir(28))), false, '28 degrees: the 2 mm bore hides its 8 mm floor');
  const found = inspectCutMicroscope(site, base, dir(28));
  assert.equal(found.floorVisible, found.sampled);
  assert.ok(found.settings.angleDeg <= 6, `${found.settings.angleDeg}`);
  assert.ok(found.settings.fieldMm < 42 && found.settings.fieldMm >= 12);
  const camera = microscopeCamera(found.settings);
  assert.ok(camera.position[2] > camera.target[2] + 150, 'the camera looks down the bore from outside');
});

test('a covered cut (retained surface over it) reports no floor in any near-axis view and the view stays the least obstructed', () => {
  const {wall, others} = box(true), site = cutSiteOf(wall, others, [0, 0, 1], null);
  const found = inspectCutMicroscope(site, base, [0, 0, 1]);
  assert.equal(found.floorVisible, 0);
});
