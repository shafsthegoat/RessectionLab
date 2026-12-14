// The planned incision as a line a hand follows (src/sandbox-line.ts): projection onto the line, the flat along the tangent while shallow, the depth
// clamp, the capture and release rule, the engine-counted progress and the bring targets of the other opening tools. Pure geometry.
import assert from 'node:assert/strict';
import test from 'node:test';
import {Quaternion, Vector3} from 'three';
import {followLine, incisionProgress, lineCaptured, lineCardText, lineLimits, openingTarget, orientFlat, parseIncisionLine, projectOnLine, targetBringPlan} from '../src/sandbox-line.ts';
import {shaftAxis} from '../src/sandbox.ts';

// An arc on a skin that is the plane z = 100 (axis inward = -z), 21 vertices 2 mm apart in x with y = 0.02 x^2.
const axisRas = [0, 0, -1];
const points = Array.from({length: 21}, (_, i) => { const x = i * 2; return [x, 0.02 * x * x, 100]; });
const plan = {incisionLine: {pointsRasMm: points, thicknessMm: points.map(() => 5), tipDepthMm: points.map((_, i) => i < 10 ? 4.35 : 3.5), axisRas,
  corridorHalfWidthMm: .5, depthRangeMm: [0, 8]}};
const line = parseIncisionLine(plan.incisionLine);
const flatOf = q => new Vector3(1, 0, 0).applyQuaternion(new Quaternion(...q));
const angle = (a, b) => Math.acos(Math.max(-1, Math.min(1, a.dot(b)))) * 180 / Math.PI;
const parked = {position: [10, 2, 90], quaternion: orientFlat(axisRas, [0, 1, 0])};

test('a published line parses with its tangents, length and clamped tip depths; a malformed one is null', () => {
  assert.equal(line.points.length, 21);
  assert.ok(line.lengthMm > 40 && line.lengthMm < 60);
  assert.ok(line.tangents.every(t => Math.abs(Math.hypot(...t) - 1) < 1e-9 && Math.abs(t[2]) < 1e-9), 'unit, across the axis');
  assert.equal(parseIncisionLine(null), null);
  assert.equal(parseIncisionLine({pointsRasMm: [[0, 0, 0]], axisRas}), null);
  assert.equal(parseIncisionLine({pointsRasMm: points, axisRas: [0, 0, 0]}), null);
  assert.equal(parseIncisionLine({...plan.incisionLine, tipDepthMm: points.map(() => 20)}).tipDepthMm[0], 8, 'never beyond the declared depth range');
});

test('projection finds the nearest point across the axis, the depth along it and the distance along the line', () => {
  const on = projectOnLine(line, [10, 2, 96]);                   // exactly on vertex 5 (x = 10, y = 2) and 4 mm inward (the axis is -z)
  assert.ok(on.lateralMm < 1e-9 && Math.abs(on.depthMm - 4) < 1e-9);
  assert.ok(Math.hypot(...on.point.map((v, i) => v - [10, 2, 100][i])) < 1e-9);
  assert.ok(Math.abs(on.along - line.alongMm[5]) < 1e-9);
  const off = projectOnLine(line, [10, 5, 104]);                  // 4 mm out, a little off the line
  assert.ok(off.lateralMm > 1 && off.lateralMm < 3.2 && Math.abs(off.depthMm + 4) < 1e-9);
  const before = projectOnLine(line, [-5, 0, 100]);              // beyond the start: the end point, not an extrapolation
  assert.equal(before.index, 0); assert.equal(before.u, 0);
});

test('followLine projects the request onto the line: lateral drag moves the tip along it and the position stays on the line', () => {
  // The request wandered 3 mm across the line and 1.2 mm along it at 2 mm depth.
  const request = {position: [11.2, 2.0 + 3, 98], quaternion: parked.quaternion};
  const followed = followLine(line, request, parked);
  const fix = projectOnLine(line, followed.position);
  assert.ok(fix.lateralMm < 1e-9, 'inside the 0.5 mm corridor (on the line)');
  assert.ok(Math.abs(fix.depthMm - 2) < 1e-9, 'depth along the axis is kept');
  // Dragging straight across the line changes the along-line position by only the component along the tangent.
  const across = projectOnLine(line, [10, 2, 100]), tangent = new Vector3(...across.tangent), normal = new Vector3(-tangent.y, tangent.x, 0);
  const pushed = followLine(line, {position: new Vector3(10, 2, 98).addScaledVector(normal, 3).toArray(), quaternion: parked.quaternion}, parked);
  assert.ok(Math.abs(projectOnLine(line, pushed.position).along - across.along) < .35, 'a perpendicular drag does not slide the tip');
});

test('the blade flat follows the local tangent while shallow, not when deep', () => {
  const shallow = followLine(line, {position: [20, 8, 98], quaternion: parked.quaternion}, parked);      // at the vertex 10 at 2 mm
  const tangent = new Vector3(...projectOnLine(line, shallow.position).tangent);
  assert.ok(angle(flatOf(shallow.quaternion), tangent) < .1, 'the flat lies along the line');
  assert.ok(angle(new Vector3(...shaftAxis({quaternion: shallow.quaternion})), new Vector3(...axisRas)) < .1, 'the shaft is along the published axis');
  // Deeper than the tip depth less the turn margin the accepted orientation is kept.
  const deep = followLine(line, {position: [4, 0.32, 100 - 4.2], quaternion: orientFlat(axisRas, [0, 1, 0])}, {position: [4, 0.32, 96], quaternion: parked.quaternion});
  assert.deepEqual(deep.quaternion, parked.quaternion);
  assert.ok(lineLimits.turnMarginMm > 0);
  // The flat the engine test sets for the first bring (the first tangent) is the one the pose carries.
  const q = orientFlat(axisRas, line.tangents[0]);
  assert.ok(angle(flatOf(q), new Vector3(...line.tangents[0])) < 1e-6);
});

test('a drag across a tilted image plane does not change the depth: the hand\'s own depth is kept, whatever the free request\'s height', () => {
  const kept = followLine(line, {position: [11, 2.4, 90], quaternion: parked.quaternion}, parked, false, 2.5);   // the free request drifted 10 mm along the axis
  assert.ok(Math.abs(projectOnLine(line, kept.position).depthMm - 2.5) < 1e-9);
});

test('moving along the line the blade travels shallower than the tip depth and keeps turning with the line; standing still it may reach the tip depth', () => {
  const req = {position: [20, 8, 100 - 5.3], quaternion: parked.quaternion};                    // vertex 10: tip depth 4.35 or 3.5 -> the request is deeper than both
  const still = followLine(line, req, parked, false, 5.3), travelling = followLine(line, req, parked, false, 5.3, true);
  const at = projectOnLine(line, still.position);
  assert.ok(Math.abs(at.depthMm - at.tipDepthMm) < 1e-9, 'standing: the full tip depth');
  assert.ok(Math.abs(projectOnLine(line, travelling.position).depthMm - (at.tipDepthMm - lineLimits.turnMarginMm)) < 1e-9, 'moving: the travel depth');
  assert.ok(angle(flatOf(travelling.quaternion), new Vector3(...at.tangent)) < .1, 'and the flat follows the line');
  assert.deepEqual(still.quaternion, parked.quaternion, 'at the full depth the blade does not turn');
});

test('the depth is clamped to the published tip depth and never beyond the depth range; above the skin is free', () => {
  const at = depth => followLine(line, {position: [4, 0.32, 100 - depth], quaternion: parked.quaternion}, parked, false, depth);
  assert.ok(Math.abs(projectOnLine(line, at(7).position).depthMm - 4.35) < 1e-9, 'W cannot go deeper than the tip depth of the vertex');
  const late = followLine(line, {position: [30, 18, 93], quaternion: parked.quaternion}, parked, false, 7);        // second half: tip depth 3.5
  assert.ok(Math.abs(projectOnLine(line, late.position).depthMm - 3.5) < 1e-9);
  assert.ok(Math.abs(projectOnLine(line, at(-3).position).depthMm + 3) < 1e-9, 'a stand-off above the skin is kept');
  const deepLine = parseIncisionLine({...plan.incisionLine, tipDepthMm: points.map(() => 12)});
  assert.ok(projectOnLine(deepLine, followLine(deepLine, {position: [4, 0.32, 89], quaternion: parked.quaternion}, parked, false, 11).position).depthMm <= 8 + 1e-9);
});

test('capture within a few millimetres of the line, release by withdrawing beyond the stand-off or holding Alt', () => {
  assert.ok(lineCaptured(line, [10, 2, 104]), 'the 4 mm stand-off of F is captured');
  assert.ok(lineCaptured(line, [10, 2 + lineLimits.captureMm - .5, 98]));
  assert.equal(lineCaptured(line, [10, 2 + lineLimits.captureMm + 1, 98]), null, 'across the line beyond the capture distance: free');
  assert.equal(lineCaptured(line, [10, 2, 100 + lineLimits.releaseAboveMm + .5]), null, 'withdrawn far above the skin: free');
  assert.equal(lineCaptured(line, [10, 2, 98], true), null, 'Alt held: free');
  assert.equal(followLine(line, {position: [10, 40, 98], quaternion: parked.quaternion}, parked), null, 'away from the line the request is the user\'s own');
});

test('progress is the engine\'s cut-edge share of the line, and the card says where the tip is', () => {
  const p = incisionProgress(line, 643, 1286);
  assert.ok(Math.abs(p.cutMm - line.lengthMm / 2) < 1e-9 && p.totalMm === line.lengthMm);
  assert.equal(incisionProgress(line, undefined, 1286), null);
  assert.equal(incisionProgress(line, 5, 0), null);
  assert.equal(lineCardText(true, {cutMm: 37.2, totalMm: 145.4}), 'On the planned incision · 37 of 145 mm cut');
  assert.equal(lineCardText(false, {cutMm: 0, totalMm: 145}), 'Planned incision · 0 of 145 mm cut');
  assert.equal(lineCardText(false, null), null);
});

const full = {...plan, burrPorts: [{centerRasMm: [1, 2, 3], axisRas: [0, 0, -1], radiusMm: 2.5}],
  kerfCourse: {guardedPathRasMm: [[5, 5, 5], [6, 5, 5], [7, 5, 5]], axisRas: [0, 0, -1]}, duralSeam: {pointsRasMm: [[0, 0, 90], [3, 0, 90], [6, 0, 90]], axisRas: [0, 0, -1]},
  flapGrip: {pointRasMm: [9, 9, 100], outwardRas: [0, 0, 1], hingeAxisRas: [1, 0, 0]}, boneGrip: {pointRasMm: [8, 8, 100], outwardRas: [0, 0, 1]}};

test('F on the opening tools aims at the published targets: the scalpel at the nearest point of the line to the pointer, the line start without one', () => {
  const near = openingTarget(full, 'scalpel', [10, 2, 100]), start = openingTarget(full, 'scalpel', null);
  assert.equal(near.kind, 'planned-incision');
  assert.ok(Math.hypot(...near.point.map((v, i) => v - [10, 2, 100][i])) < 1e-9);
  assert.deepEqual(start.point, points[0]);
  const bring = targetBringPlan(near);
  assert.ok(Math.abs(new Vector3(...bring.standoff.position).distanceTo(new Vector3(...near.point)) - 4) < 1e-9, '4 mm stand-off');
  assert.ok(bring.standoff.position[2] > 100, 'outside the skin, along the published axis');
  assert.ok(angle(new Vector3(...shaftAxis(bring.standoff)), new Vector3(...axisRas)) < .1);
  assert.ok(angle(flatOf(bring.standoff.quaternion), new Vector3(...near.flat)) < .1, 'the flat along the line');
});

test('the drill, craniotome, dural scissors and grips have bring targets; other tools and bare plans have none', () => {
  const drill = openingTarget(full, 'cranial_drill'), cut = openingTarget(full, 'craniotome'), dural = openingTarget(full, 'dural_scissors');
  assert.equal(drill.kind, 'burr-port'); assert.ok(Math.abs(drill.point[2] - 3 - 1.3) < 1e-9, '1.3 mm outside the table on the port axis');
  assert.equal(cut.kind, 'kerf-course'); assert.deepEqual(cut.point, [5, 5, 5]); assert.equal(cut.standoffMm, 20);
  assert.ok(angle(new Vector3(...cut.flat).normalize(), new Vector3(-1, 0, 0)) < 1e-6, 'the foot trails the travel');
  assert.equal(dural.kind, 'dural-seam'); assert.deepEqual(dural.point, [0, 0, 90]);
  assert.equal(openingTarget(full, 'bone_flap_holder').kind, 'bone-grip');
  const grip = openingTarget(full, 'membrane_forceps');
  assert.equal(grip.kind, 'flap-grip'); assert.ok(Math.abs(grip.axis[2] + 1) < 1e-9);
  assert.equal(openingTarget(full, 'cusa'), null);
  assert.equal(openingTarget({pilotCenterRasMm: [1, 2, 3]}, 'scalpel'), null);
  assert.equal(openingTarget(null, 'scalpel'), null);
});
