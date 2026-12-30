import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {NativeDeformation, nativePose, poseNativeGeometry} from './nativeWorld.ts';
import {nativeProbeHits, probeState, markProbeTriangles} from './sourcePickingBvh.ts';
import {SOFT_REGION, SoftField, poseSoftGeometry} from './softField.ts';
import {SoftBreaks} from './softBreaks.ts';

const REGION = SOFT_REGION.scalp, KEY = REGION << 24, IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1];
const make = array => new THREE.BufferAttribute(array, 3);
/** One element at the lattice's origin (cells 0 and 1 of each axis): `has(i, j, k)` keeps a quarter-millimetre sample. */
const piece = (slot, nodes, has, place = 0) => {
  const row = new Uint32Array(25);
  row[0] = place;
  nodes.forEach((n, c) => { row[1 + c] = KEY | n; });
  for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) for (let k = 0; k < 8; k++) if (has(i, j, k)) {
    const at = (i * 8 + j) * 8 + k;
    row[9 + (at >> 5)] |= 1 << (at & 31);
  }
  return [KEY | slot, row];
};
const pieces = list => ({keys: Int32Array.from(list, p => p[0]), rows: Uint32Array.from(list.flatMap(p => [...p[1]])), width: 25});
const nodes = moves => { const all = Object.entries(moves).sort((a, b) => a[0] - b[0]);
  return {keys: Int32Array.from(all, m => KEY | m[0]), rows: new Uint32Array(Float32Array.from(all.flatMap(m => m[1])).buffer), width: 3}; };
const LEFT = [0, 1, 2, 3, 4, 5, 6, 7], RIGHT = LEFT.map(n => n + 8);
const every = (list, move) => Object.fromEntries(list.map(n => [n, move]));
const sheet = points => {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(points.flat()), 3));
  g.setAttribute('normal', new THREE.BufferAttribute(Float32Array.from(points.flatMap(() => [0, 0, 1])), 3));
  return g;
};
const near = (a, b, tolerance = 1e-5) => a.forEach((v, i) => assert.ok(Math.abs(v - b[i]) < tolerance, `${a} is not ${b}`));
const vertex = (g, i, name = 'position') => [...g.getAttribute(name).array.slice(3 * i, 3 * i + 3)];

// A slit one sample wide through the middle of an element; the surface stands a little above the tissue.
const slit = [piece(0, LEFT, i => i < 4), piece(1, RIGHT, i => i > 4)];
const lips = [[.4, .5, 1.6], [.8, .5, 1.6]];     // 0.1 mm to the left of the slit and 0.05 mm to its right

test('each lip of a cut follows its own piece, where one displacement a cell joins them', () => {
  const field = new SoftField(), g = sheet(lips);
  field.update(pieces(slit), nodes(every(LEFT, [-1, 0, .5])), IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 1);
  near(vertex(g, 0), [-.6, .5, 2.1]);
  near(vertex(g, 1), lips[1]);
  // the same motion a cell at a time: the cell at 0 went with the left piece and the cell at 1 stayed
  const cells = Object.fromEntries([0, 1].flatMap(j => [0, 1].map(k => [9 * 0 + 3 * j + k, [-1, 0, .5]]))), old = sheet(lips);
  poseNativeGeometry(old, nativePose([3, 3, 3], [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]], new NativeDeformation(cells, [3, 3, 3])), make, cell => cell % 3 < 2);
  assert.ok(vertex(old, 1)[0] < lips[1][0] - .1 && vertex(old, 0)[0] > -.4, 'the lips were drawn into the slit');
});

test('the bounds of a small piece hold it wherever its tissue goes, and after it is back', () => {
  const field = new SoftField(), g = sheet(lips), all = pieces(slit), {position} = g.attributes, at = new THREE.Vector3();
  for (const x of [40, -7, 0]) {
    field.update(all, x ? nodes({...every(LEFT, [x, 0, 0]), ...every(RIGHT, [0, 0, 2 * x])}) : undefined, IDENTITY);
    poseSoftGeometry(g, field, REGION, make);
    for (let v = 0; v < position.count; v++) assert.ok(g.boundingSphere.containsPoint(at.fromBufferAttribute(position, v)), `vertex ${v} at ${x} mm`);
  }
  assert.ok(g.boundingSphere.radius < 1);
});

test('a point goes back to its place with its tissue, and to another piece when the tissue under it is parted', () => {
  const field = new SoftField(), g = sheet(lips), whole = [piece(0, LEFT, () => true)];
  field.update(pieces(whole), nodes(every(LEFT, [0, 0, 1])), IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 2);
  near(vertex(g, 1), [.8, .5, 2.6]);
  field.update(pieces(slit), nodes(every(LEFT, [0, 0, 1])), IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 1);
  near(vertex(g, 0), [.4, .5, 2.6]);
  near(vertex(g, 1), lips[1]);
  field.update(pieces(slit), nodes({}), IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 0);
  near(vertex(g, 0), lips[0]);
  // tissue that is gone leaves the point where it was drawn at first
  field.update(pieces([]), undefined, IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 0);
});

test('the depth ray on a large sheet meets what it meets when the whole sheet is gone through, after every kind of change', () => {
  const side = 200, points = [], faces = [], id = (i, j) => i * side + j;
  for (let i = 0; i < side; i++) for (let j = 0; j < side; j++) points.push([-.4 + 1.8 * i / (side - 1), -.4 + 1.8 * j / (side - 1), 1.6]);
  for (let i = 0; i + 1 < side; i++) for (let j = 0; j + 1 < side; j++) faces.push(id(i, j), id(i + 1, j), id(i, j + 1), id(i + 1, j), id(i + 1, j + 1), id(i, j + 1));
  const whole = Uint32Array.from(faces), g = sheet(points), field = new SoftField(), mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  g.setIndex(new THREE.BufferAttribute(whole.slice(), 1));
  const cut = {whole, hidden: new Set(), cut: 1};
  let met = 0;
  const check = () => {
    for (let x = -3.35; x < 1.5; x += .31) for (const y of [-.2, .53, 1.1]) {
      const ray = new THREE.Raycaster(new THREE.Vector3(x, y, 9), new THREE.Vector3(0, 0, -1)), rows = hits => hits.map(h => [h.faceIndex, h.distance]);
      const fresh = new THREE.Mesh(new THREE.BufferGeometry(), mesh.material);
      fresh.geometry.setAttribute('position', new THREE.BufferAttribute(g.getAttribute('position').array.slice(), 3));
      fresh.geometry.setIndex(new THREE.BufferAttribute(g.index.array.slice(), 1));
      const expected = rows(ray.intersectObject(fresh));
      met += expected.length;
      assert.deepEqual(rows(nativeProbeHits(ray, [mesh])), expected);
    }
    const {center, radius} = g.boundingSphere, P = g.getAttribute('position').array;
    for (let i = 0; i < P.length; i += 3) assert.ok(Math.hypot(P[i] - center.x, P[i + 1] - center.y, P[i + 2] - center.z) <= radius);
  };
  const pose = (list, move) => { field.update(pieces(list), nodes(every(LEFT, move)), IDENTITY); poseSoftGeometry(g, field, REGION, make, {parts: true, sheet: cut}); };
  pose(slit, [0, 0, 0]); check();
  pose(slit, [-.5, 0, .5]); check();
  pose(slit, [-2, 0, 1]); check();
  // two poses between two rays, the second one back towards the head
  pose(slit, [-2.5, 0, 2]); pose(slit, [-1, 0, 0]); check();
  // the cut's owner hides triangles and tells the ray so, then others without a word
  const index = g.index, hide = list => { for (const t of list) { cut.hidden.add(t); index.array.fill(whole[3 * t], 3 * t, 3 * t + 3); } index.needsUpdate = true; cut.cut++; };
  const was = probeState(g), first = Array.from({length: 4000}, (_, k) => 9000 + k);
  hide(first); markProbeTriangles(g, was, mark => { for (const t of first) mark(3 * t); }); check();
  hide(Array.from({length: 4000}, (_, k) => 60000 + k)); check();
  pose(slit, [-1.5, 0, 0]); check();
  cut.hidden = new Set(); cut.cut++; pose([piece(0, LEFT, () => true)], [-1.5, 0, 0]); check();
  pose(slit, [0, 0, 0]); check();
  assert.ok(met > 100, `${met} hits`);
});

test('a cut wall goes with the tissue behind it, though the other lip is nearer', () => {
  // the drawn wall of the right lip, smoothed 0.15 mm into the slit: the left lip's samples are the nearer ones
  const field = new SoftField(), wall = sheet([[.52, .5, .5], [.52, .5, .5]]);
  wall.getAttribute('normal').array.set([-1, 0, 0, 1, 0, 0]);
  field.update(pieces(slit), nodes(every(LEFT, [-1, 0, .5])), IDENTITY);
  assert.equal(poseSoftGeometry(wall, field, REGION, make), 1);
  near(vertex(wall, 0), [.52, .5, .5]);
  near(vertex(wall, 1), [-.48, .5, 1]);
});

test('skin whose sides have parted is left out until they meet again, and what a cut hides stays hidden', () => {
  // two triangles across the slit and one on its left; the second is hidden by a cut
  const points = [...lips, [.4, 1.2, 1.6], [.8, 1.2, 1.6], [0, .5, 1.6]], index = Uint32Array.from([0, 1, 2, 1, 3, 2, 4, 0, 2]);
  const field = new SoftField(), g = sheet(points), bound = new THREE.BufferAttribute(index, 1);
  g.setIndex(bound);
  const seen = () => [0, 3, 6].map(t => new Set(g.index.array.slice(t, t + 3)).size === 3);
  // the cut's owner collapses its triangles in an index of its own, as the scene does
  const own = index.slice(); own.fill(own[3], 3, 6);
  g.setIndex(new THREE.BufferAttribute(own, 1));
  const cut = {whole: index, hidden: new Set([1]), cut: 1}, pose = sheet => poseSoftGeometry(g, field, REGION, make, {parts: true, sheet});
  field.update(pieces(slit), nodes(every(LEFT, [-3, 0, .5])), IDENTITY);
  pose(cut);
  assert.deepEqual(seen(), [false, false, true]);
  field.update(pieces(slit), nodes(every(LEFT, [0, 0, 0])), IDENTITY);
  pose(cut);
  assert.deepEqual(seen(), [true, false, true]);
  field.update(pieces(slit), nodes(every(LEFT, [-3, 0, .5])), IDENTITY);
  pose(cut);
  // the cut ends while nothing moves: its owner gives the sheet its first index back, and what has parted is still left out
  g.setIndex(bound);
  pose({whole: index, hidden: new Set(), cut: 2});
  assert.deepEqual(seen(), [false, false, true]);
  field.update(pieces([piece(0, LEFT, () => true)]), nodes(every(LEFT, [-3, 0, .5])), IDENTITY);
  pose({whole: index, hidden: new Set(), cut: 2});
  assert.deepEqual(seen(), [true, true, true]);
  assert.deepEqual([...index], [0, 1, 2, 1, 3, 2, 4, 0, 2]);
});

test('the light on a turned flap turns with it, evenly over the elements', () => {
  // two elements in a row along x; the nodes of both turn by 60 degrees about y
  const angle = Math.PI / 3, second = [4, 5, 6, 7, 8, 9, 10, 11];
  const at = n => [2 * (n >> 2) - .5, 2 * ((n >> 1) & 1) - .5, 2 * (n & 1) - .5];
  const turn = ([x, , z]) => [x * Math.cos(angle) + z * Math.sin(angle) - x, 0, -x * Math.sin(angle) + z * Math.cos(angle) - z];
  const field = new SoftField(), g = sheet([[.2, .5, 1.5], [1.49, .5, 1.5], [1.51, .5, 1.5], [3, .5, 1.5]]);
  field.update(pieces([piece(0, LEFT, () => true), piece(1, second, () => true, 1)]),
    nodes(Object.fromEntries([...Array(12).keys()].map(n => [n, turn(at(n))]))), IDENTITY);
  assert.equal(poseSoftGeometry(g, field, REGION, make), 4);
  for (let i = 0; i < 4; i++) near(vertex(g, i, 'normal'), [Math.sin(angle), 0, Math.cos(angle)]);
});

test('a point that stands off the tissue takes the nearest retained sample, and none beyond two millimetres', () => {
  const field = new SoftField();
  field.update(pieces([piece(3, LEFT, (i, j, k) => k < 2)]), undefined, IDENTITY);
  const at = field.bind(REGION, .5, .5, 1);
  assert.ok(at >= 0);
  assert.equal(field.bind(REGION, .5, .5, 2.4), -1);
  assert.equal(field.bind(SOFT_REGION.dura, .5, .5, 0), -1);
  // The world numbers it anew when it takes in tissue beside it: it is the same piece.
  field.update(pieces([piece(8, LEFT, () => true, 4), piece(9, LEFT, (i, j, k) => k < 2)]), undefined, IDENTITY);
  assert.equal(field.bind(REGION, .5, .5, 1), at);
  assert.deepEqual([...field.changedSince(1)].length, 1);
  field.update(pieces([piece(9, LEFT, (i, j, k) => k < 3)]), undefined, IDENTITY);
  assert.notEqual(field.bind(REGION, .5, .5, 1), at);
});

test('the search by element finds the piece that asking for every sample finds', () => {
  const was = process.env.RESECTIONLAB_REFERENCE_PATHS;
  process.env.RESECTIONLAB_REFERENCE_PATHS = 'native-soft-bind';
  const slow = new SoftField();
  if (was === undefined) delete process.env.RESECTIONLAB_REFERENCE_PATHS; else process.env.RESECTIONLAB_REFERENCE_PATHS = was;
  const fast = new SoftField();
  let seed = 7, found = 0;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  for (let world = 0; world < 6; world++) {
    const rows = [];
    for (let e = 0; e < 5; e++) {
      const cut = random() * 8, thin = random() < .5;
      rows.push(piece(rows.length, LEFT, (i, j, k) => i < cut && (!thin || k === 3 || random() < .02), e));
      rows.push(piece(rows.length, LEFT, (i, j, k) => i > cut + 1 && (!thin || k === 3), e));
    }
    for (const field of [slow, fast]) field.update(pieces(rows), undefined, IDENTITY);
    for (let n = 0; n < 1500; n++) {
      const x = random() * 13 - 1.5, y = random() * 6 - 2, z = random() * 6 - 2, a = slow.bind(REGION, x, y, z);
      assert.equal(fast.bind(REGION, x, y, z), a, `${x} ${y} ${z}`);
      if (a >= 0) found++;
    }
  }
  assert.ok(found > 3000 && found < 8900, String(found));
});

test('the skin goes with the tissue under it, though it stands off that and nearer the other lip', () => {
  // the right lip's top is a millimetre lower than the left one's; the drawn skin passes over both
  const uneven = [piece(0, LEFT, i => i < 4), piece(1, RIGHT, (i, j, k) => i > 4 && k < 4)], at = [[.9, .5, 1.7]];
  const pose = options => { const field = new SoftField(), g = sheet(at); field.update(pieces(uneven), nodes(every(LEFT, [-1, 0, .5])), IDENTITY); poseSoftGeometry(g, field, REGION, make, options); return vertex(g, 0); };
  near(pose({}), [-.1, .5, 2.2]);
  near(pose({skin: true}), at[0]);
});

test('a triangle over a slit is drawn broken, each corner\'s part with its own lip, for as long as they are apart', () => {
  const points = [[.4, .5, 1.6], [.8, .5, 1.6], [.4, 1.2, 1.6]], g = sheet(points), field = new SoftField(), breaks = new SoftBreaks(), surface = new THREE.Mesh(g, new THREE.MeshBasicMaterial());
  g.setIndex(new THREE.BufferAttribute(Uint32Array.from([0, 1, 2]), 1)); g.setAttribute('cutDepth', new THREE.BufferAttribute(Float32Array.from([0, 1, 2]), 1));
  surface.name = 'skin';
  const pose = move => { field.update(pieces(slit), nodes(every(LEFT, move)), IDENTITY); poseSoftGeometry(g, field, REGION, make, {parts: true}); breaks.update([surface], field); };
  const area = mesh => { const p = mesh.geometry.getAttribute('position').array, x = mesh.geometry.index.array; let sum = 0; const at = i => new THREE.Vector3().fromArray(p, 3 * i);
    for (let t = 0; t < mesh.geometry.drawRange.count; t += 3) sum += at(x[t + 1]).sub(at(x[t])).cross(at(x[t + 2]).sub(at(x[t]))).length() / 2; return sum; };
  pose([0, 0, 0]);
  assert.equal(breaks.meshes.length, 0, 'whole while it lies closed');
  pose([-3, 0, .5]);
  const [mesh] = breaks.meshes, p = mesh.geometry.getAttribute('position'), whole = .5 * .4 * .7;
  assert.ok(mesh.parent === surface && Math.abs(area(mesh) - whole) < 1e-6, `as much skin as before: ${area(mesh)}`);
  for (let i = 0; i < 12; i++) assert.ok(p.getX(i) < -2.3 || p.getX(i) > .4 - 1e-6, 'nothing of it stretches over the slit');
  assert.ok(Math.abs(mesh.geometry.getAttribute('cutDepth').getX(1) - .5) < 1e-6);
  pose([0, 0, 0]);
  assert.equal(breaks.meshes.length, 0);
  breaks.update([], field);
  assert.equal(surface.children.length, 0);
});
