import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {HeadDisplacement, HEAD_TISSUE} from './headDisplacement.ts';
import {DeformationIndex, NativeDeformation, nativePose, poseNativeGeometry, poseVertex} from './nativeWorld.ts';
import {nativeProbeHits} from './sourcePickingBvh.ts';

const shape = [37, 41, 29], [nx, ny, nz] = shape, AFFINE = [[-.9, .1, 0, 20], [.05, 1.1, .1, -30], [0, -.1, .95, 4]];
const at = (x, y, z) => (x * ny + y) * nz + z;
/** Scalp above dura above bone, each with an uneven border, and a deterministic random number. */
const label = cell => { const z = cell % nz, x = Math.floor(cell / (ny * nz)), y = Math.floor(cell / nz) % ny, h = z + 1.5 * Math.sin(x / 5) + Math.cos(y / 4); return h > 16 ? 1 : h > 13 ? 3 : h > 11 ? 2 : 0; };
let seed = 7;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
function unit(index, n, centre, size) {
  const rows = {};
  for (let i = 0; i < n; i++) {
    const c = centre.map((v, a) => Math.min(shape[a] - 1, Math.max(0, Math.round(v + 12 * (random() - .5)))));
    rows[at(...c)] = [0, 0, 0].map(() => size * (random() - .5));
  }
  return rows;
}
const world = (rows, gone, index = new DeformationIndex()) => {
  const field = new NativeDeformation(rows, shape, cell => (label(cell) === 1 || label(cell) === 2) && !gone.has(cell), index);
  if (field.empty) return null;
  const pose = nativePose(shape, AFFINE, field);
  pose.shareBins = true;
  return pose;
};
const code = gone => cell => gone.has(cell) ? 0 : label(cell) === 3 ? 0 : label(cell);
const rules = gone => { const made = [1, 2].map(k => cell => label(cell) === k && !gone.has(cell)); return tissue => made[tissue - 1]; };

/** The vertex stage of `headDisplacement.ts`, line by line, in the numbers of a shader. */
function drawn(field, tissue, p, n) {
  const f = Math.fround, cells = field.cells.data, bricks = field.bricks.data, grid = field.grid;
  const brick = ([x, y, z]) => bricks[((x >> 2) * grid[1] + (y >> 2)) * grid[2] + (z >> 2)];
  const held = p.map((v, a) => Math.min(shape[a] - 1, Math.max(0, Math.floor(f(v + .5)))));
  if (!brick(held)) return {p, n};
  const low = p.map(v => Math.floor(f(v - .5))), r = p.map((v, a) => f(v - low[a])), hat = d => f(Math.max(0, 1 - Math.abs(d)));
  const steps = [[0, 0, 0], [.5, 0, 0], [-.5, 0, 0], [0, .5, 0], [0, -.5, 0], [0, 0, .5], [0, 0, -.5]], sums = steps.map(() => [0, 0, 0, 0]);
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) for (let k = 0; k < 3; k++) {
    const c = [low[0] + i, low[1] + j, low[2] + k];
    if (c.some((v, a) => v < 0 || v >= shape[a])) continue;
    const base = brick(c);
    if (!base) return {p, n};
    const t = 4 * (base + ((c[0] & 3) * 4 + (c[1] & 3)) * 4 + (c[2] & 3));
    if (cells[t + 3] !== tissue) continue;
    steps.forEach((s, q) => { const w = f(f(hat(r[0] - i + s[0]) * hat(r[1] - j + s[1])) * hat(r[2] - k + s[2]));
      for (let a = 0; a < 3; a++) sums[q][a] = f(sums[q][a] + f(cells[t + a] * w)); sums[q][3] = f(sums[q][3] + w); });
  }
  const mean = sums.map(s => s[3] > 0 ? s.slice(0, 3).map(v => f(v / s[3])) : [0, 0, 0]);
  if (sums[0].slice(0, 3).every(v => v === 0)) return {p, n};
  const J = new THREE.Matrix3(), e = J.elements;
  for (let c = 0; c < 3; c++) for (let a = 0; a < 3; a++) e[3 * c + a] = (a === c ? 1 : 0) + mean[1 + 2 * c][a] - mean[2 + 2 * c][a];
  return {p: p.map((v, a) => f(v + mean[0][a])), n: new THREE.Vector3(...n).applyMatrix3(J.clone().invert().transpose()).normalize().toArray()};
}

test('the vertex stage puts a point and its normal where the page puts them, through motion, rest, loss and return', () => {
  const field = new HeadDisplacement(shape), still = {};
  const units = [
    [unit(0, 400, [18, 20, 17], 2), new Set()],
    [unit(1, 300, [20, 22, 17], 2), new Set([at(18, 20, 18), at(19, 20, 17), at(18, 21, 17)])],
    [unit(2, 300, [6, 5, 15], 3), new Set([at(18, 20, 18)])],
    [still, new Set()],
    [unit(3, 500, [34, 38, 20], 1.5), new Set([at(33, 38, 20)])]
  ];
  let moved = 0;
  for (const [rows, gone] of units) {
    const pose = world(rows, gone), own = rules(gone);
    field.publish(pose, gone, [], code(gone), own);
    const cells = Object.keys(rows).map(Number);
    for (let i = 0; i < 4000; i++) {
      // Most points lie beside a moved cell, the others anywhere, also just outside the grid.
      const near = cells.length && i % 4 ? cells[Math.floor(random() * cells.length)] : undefined, c = near === undefined ? undefined : [Math.floor(near / (ny * nz)), Math.floor(near / nz) % ny, near % nz];
      const p = shape.map((n, a) => Math.fround(c ? c[a] + 3 * (random() - .5) : random() * (n + 1.5) - 1.2)), n = new THREE.Vector3(random() - .5, random() - .5, random() + .2).normalize().toArray().map(Math.fround);
      const tissue = 1 + i % 2, o = [0, 0, 0], on = [0, 0, 1], did = pose && poseVertex(pose, p, n, o, on, own(tissue)), seen = drawn(field, tissue, p, n);
      const want = did ? [o, on] : [p, n];
      if (did) moved++;
      for (let a = 0; a < 3; a++) {
        assert.ok(Math.abs(seen.p[a] - want[0][a]) < 1e-5, `point ${p} went to ${seen.p}, not ${want[0]}`);
        // A fold can turn the sheet nearly edge on, where its normal is as uncertain as the inverse is large.
        assert.ok(Math.abs(seen.n[a] - want[1][a]) < 2e-3, `normal at ${p} became ${seen.n}, not ${want[1]}`);
      }
      for (let a = 0; a < 3; a++) assert.ok(Math.abs(seen.p[a] - p[a]) <= field.margin);
    }
  }
  assert.ok(moved > 2000, `only ${moved} points moved`);
  field.dispose();
});

test('a unit sends only what it changed', () => {
  const field = new HeadDisplacement(shape), gone = new Set(), rows = unit(0, 200, [18, 20, 17], 2), rule = rules(gone);
  field.publish(world(rows, gone), gone, [], code(gone), rule);
  for (const t of [field.cells, field.bricks]) t.uniform.value.onUpdate();   // the first draw sends it whole
  assert.equal(field.publish(world(rows, gone), gone, [], code(gone), rule), 0);
  const cell = Number(Object.keys(rows).find(c => label(c) === 1));
  assert.equal(field.publish(world({...rows, [cell]: [1, 2, 3]}, gone), gone, [], code(gone), rule), 16);
});

test('a ray meets a followed sheet at the very triangles and distances of one posed on the page', () => {
  const side = 120, points = [], faces = [], id = (i, j) => i * side + j;
  for (let i = 0; i < side; i++) for (let j = 0; j < side; j++) points.push((nx - 1) * i / (side - 1), (ny - 1) * j / (side - 1), 18 + 1.5 * Math.sin(i / 9) * Math.cos(j / 11));
  for (let i = 0; i + 1 < side; i++) for (let j = 0; j + 1 < side; j++) faces.push(id(i, j), id(i + 1, j), id(i, j + 1), id(i, j + 1), id(i + 1, j), id(i + 1, j + 1));
  const whole = Uint32Array.from(faces), make = () => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(points), 3));
    g.setIndex(new THREE.BufferAttribute(whole.slice(), 1));
    g.computeVertexNormals();
    return new THREE.Mesh(g, new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
  };
  const page = make(), stage = make(), rest = stage.geometry.getAttribute('position').array.slice();
  for (const mesh of [page, stage]) { mesh.matrixAutoUpdate = false; mesh.matrixWorld.set(...AFFINE.flat(), 0, 0, 0, 1); mesh.geometry.computeBoundingSphere(); }
  const field = new HeadDisplacement(shape), caster = new THREE.Raycaster();
  let met = 0;
  for (const [n, [rows, gone]] of [[unit(0, 900, [18, 20, 19], 3), new Set()], [unit(1, 900, [22, 20, 19], 4), new Set([at(18, 20, 19)])], [{}, new Set()], [unit(2, 500, [9, 30, 19], 2), new Set()]].entries()) {
    const pose = world(rows, gone), own = rules(gone);
    // A cut hides triangles in place, and a later one shows some of them again.
    for (const mesh of [page, stage]) { const ids = mesh.geometry.index; ids.array.set(whole); for (let t = 300 * n; t < 300 * n + 600; t += 3) ids.array[t + 1] = ids.array[t + 2] = ids.array[t]; ids.needsUpdate = true; }
    poseNativeGeometry(page.geometry, pose, a => new THREE.BufferAttribute(a, 3), own(1));
    field.publish(pose, gone, [], code(gone), own);
    field.follow(stage, HEAD_TISSUE.scalp, whole);
    assert.deepEqual(stage.geometry.getAttribute('position').array, rest, 'the sheet itself stays at rest');
    for (let i = 0; i < 300; i++) {
      const to = new THREE.Vector3(...shape.map((s, a) => a === 2 ? 18 : random() * s)).applyMatrix4(page.matrixWorld), from = to.clone().add(new THREE.Vector3(40 * (random() - .5), 40 * (random() - .5), 80));
      caster.set(from, to.sub(from).normalize());
      const [a, b] = [page, stage].map(mesh => nativeProbeHits(caster, [mesh]).map(h => [h.distance, h.faceIndex, h.face.a, h.face.b, h.face.c, ...h.point.toArray(), ...h.normal.toArray()]));
      assert.deepEqual(b, a);
      met += a.length;
    }
    const all = field.drawn(stage).position;
    assert.deepEqual(all, page.geometry.getAttribute('position').array);
  }
  assert.ok(met > 500, `only ${met} hits`);
});

test('a patch that goes leaves the sheet whose material it shares in motion', () => {
  const field = new HeadDisplacement(shape), g = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  const sheet = new THREE.Mesh(g, new THREE.MeshStandardMaterial()), patch = new THREE.Mesh(g.clone(), sheet.material), ray = patch.raycast;
  for (const mesh of [sheet, patch]) field.follow(mesh, 1);
  assert.ok(field.follows(patch) && patch.raycast !== ray);
  field.keep(new Set([sheet]));
  assert.ok(field.follows(sheet) && !field.follows(patch) && patch.raycast === ray);
  const program = {uniforms: {}, vertexShader: 'void main() {\n}'};
  sheet.material.onBeforeCompile(program);
  assert.equal(program.uniforms.headTissue.value, 1);
  field.unfollow(sheet);
  assert.equal(program.uniforms.headTissue.value, -1);
});

test('a wall that casts its shadow only once its cut opens casts it from where it is drawn', () => {
  const field = new HeadDisplacement(shape), g = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  const wall = new THREE.Mesh(g, new THREE.MeshStandardMaterial()), program = {uniforms: {}, vertexShader: 'void main() {\n}'};
  field.follow(wall, HEAD_TISSUE.scalp);
  assert.equal(wall.castShadow, false);
  wall.customDepthMaterial.onBeforeCompile(program);
  assert.equal(program.uniforms.headTissue.value, HEAD_TISSUE.scalp);
  assert.match(program.vertexShader, /#define position headPoint/);
});
