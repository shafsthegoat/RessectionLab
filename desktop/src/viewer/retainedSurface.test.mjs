import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {MeshBVH, acceleratedRaycast} from 'three-mesh-bvh';
import {RetainedHead} from './retainedHead.ts';
import {fitOuterTable} from './retainedSurface.ts';
import {SheetPieces, stationaryDura} from './retainedLeaf.ts';

const shape = [24, 24, 24],
  id = (x, y, z) => (24 * x + y) * 24 + z;
const I = [
  [1, 0, 0, 0],
  [0, 1, 0, 0],
  [0, 0, 1, 0],
  [0, 0, 0, 1]
];
function model(select, options = {}) {
  const owner = new Uint16Array(24 ** 3);
  for (let x = 0; x < 24; x++)
    for (let y = 0; y < 24; y++) for (let z = 0; z < 24; z++) owner[id(x, y, z)] = select(x, y, z) ? 1 : 0;
  const retained = new RetainedHead();
  retained.update(owner, new Set([1]), options.missing ?? new Set(), options.body, options.band);
  return retained;
}
function pick(part, x, y) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(part.positions, 3));
  g.setIndex(new THREE.BufferAttribute(part.indices, 1));
  const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  const hits = new THREE.Raycaster(new THREE.Vector3(x, y, 50), new THREE.Vector3(0, 0, -1)).intersectObject(mesh);
  g.dispose();
  mesh.material.dispose();
  return hits[0];
}
function valid(g) {
  assert.ok(g.positions.every(Number.isFinite));
  assert.equal(g.faceCells.length, g.indices.length / 3);
  for (let i = 0; i < g.normals.length; i += 3) assert.ok(Math.abs(Math.hypot(...g.normals.subarray(i, i + 3)) - 1) < 1e-5);
}

test('working surface removes the stair steps of an oblique boundary in actual geometry', () => {
  const head = model((x, y, z) => z <= 6 + x * 0.47);
  const control = head.build(shape, I).fixed,
    display = head.surface(shape, I).fixed;
  valid(display);
  assert.deepEqual(display.faceCells, control.faceCells);
  assert.deepEqual(display.indices, control.indices);
  const profile = (g) => Array.from({length: 161}, (_, k) => pick(g, 4 + 0.1 * k, 9.2)?.point.z);
  const steps = (line) => Math.max(...line.slice(1).map((z, k) => Math.abs(z - line[k])));
  const given = profile(display);
  assert.ok(steps(profile(control)) > 0.95);
  assert.ok(steps(given) < 0.25);
  assert.ok(given.every(Number.isFinite));
  assert.ok(given.every((z, k) => Math.abs(z - 6 - (4 + 0.1 * k) * 0.47) < 0.55));
});

test('a bore through a sloping table has a continuous rim with no lost material hits', () => {
  const size = [60, 60, 28],
    at = (x, y, z) => (x * 60 + y) * 28 + z;
  const owner = new Uint16Array(60 * 60 * 28),
    removed = new Set(),
    rows = [];
  // A sloping plate with a thin remnant on part of the rim. Each missing
  // sample also occurs in the native band's zero rows on a prepared start.
  for (let x = 0; x < 60; x++)
    for (let y = 0; y < 60; y++) {
      const r = Math.hypot(x - 30, y - 30),
        h = Math.round(13 + 0.18 * (x - 30) + 0.12 * (y - 30));
      for (let z = Math.max(0, h - 3); z < Math.min(28, h + 4); z++) {
        const key = at(x, y, z);
        owner[key] = 1;
        if (r < 18.4 && (r < 17.9 || z >= h - 2)) {
          removed.add(key);
          rows.push([key, 0, [0, 0], null]);
        }
      }
    }
  const sheet = new RetainedHead();
  sheet.update(owner, new Set([1]), removed, undefined, {subSamplesPerAxis: 4, bandDigest: 'bore', rows});
  const raw = sheet.build(size, I).fixed,
    smooth = sheet.surface(size, I, {layer: 'bone', columnar: true}).fixed;
  valid(smooth);
  assert.deepEqual(new Set(smooth.faceCells), new Set(raw.faceCells));
  const shape = (part) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(part.positions, 3));
    geometry.setIndex(new THREE.BufferAttribute(part.indices, 1));
    const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
    mesh.raycast = acceleratedRaycast;
    geometry.boundsTree = new MeshBVH(geometry, {indirect: true});
    const ray = new THREE.Raycaster();
    ray.firstHitOnly = true;
    ray.ray.origin.set(30, 30, 13);
    const radii = Array.from({length: 1000}, (_, i) => {
      const theta = (2 * Math.PI * i) / 1000,
        u = Math.cos(theta),
        v = Math.sin(theta);
      ray.ray.direction.set(u, v, 0.18 * u + 0.12 * v).normalize();
      const hit = ray.intersectObject(mesh)[0];
      assert.ok(hit, 'crack in the wall');
      const key = part.faceCells[hit.faceIndex];
      assert.equal(owner[key], 1);
      assert.ok(!removed.has(key));
      return Math.hypot(hit.point.x - 30, hit.point.y - 30);
    });
    geometry.dispose();
    mesh.material.dispose();
    const step = Math.max(...radii.map((r, i) => Math.abs(r - radii[(i + 1) % radii.length])));
    const errors = radii.map((r) => Math.abs(r - 18.4)).sort((a, b) => a - b);
    return {step, p95: errors[949], max: errors[999]};
  };
  const before = shape(raw),
    after = shape(smooth);
  assert.ok(before.step > 0.5);
  assert.ok(after.step < before.step * 0.5, JSON.stringify(after));
  assert.ok(after.p95 < before.p95 * 0.75 && after.max < before.max, JSON.stringify(after));
});

test('a narrow cut stays open and an isolated partial cell still has a real face', () => {
  const key = id(14, 12, 8),
    half = id(17, 12, 8);
  const dura = model((x, y, z) => z === 8 && x !== 12, {
    band: {
      bandDigest: 'a',
      subSamplesPerAxis: 4,
      rows: [
        [key, 1, [0, 0], null],
        [half, 1, [0, 0xffffffff], null]
      ]
    }
  });
  const shown = dura.surface(shape, I).fixed;
  assert.equal(pick(shown, 12, 11.1), undefined);
  assert.equal(pick(shown, 14, 12), undefined);
  assert.ok(pick(shown, 16, 12));
  assert.ok(!shown.faceCells.includes(key));
  assert.equal(pick(shown, 16.75, 12), undefined);
  const kept = pick(shown, 17.25, 12);
  assert.ok(kept && shown.faceCells[kept.faceIndex] === half);
  valid(shown);
});

test('a reflected leaf has one continuous exterior and cannot tow a torn cell across a gap', () => {
  const cells = [],
    rest = [],
    current = [];
  for (let x = 5; x <= 15; x++)
    for (let y = 3; y < 18; y++) {
      cells.push(id(x, y, 4));
      rest.push(new THREE.Vector3(x, y, 4));
      current.push(new THREE.Vector3(x, y, x <= 12 ? 10 : 17));
    }
  const motion = {rest, current, rotation: cells.map(() => new THREE.Quaternion()), byId: new Map(cells.map((k, i) => [k, i]))};
  const leaf = model((x, y, z) => z === 4 && x >= 5 && x <= 15 && y >= 3 && y < 18, {
    body: {cells, centersMm: current.map((v) => v.toArray())}
  });
  const {fixed, posed} = leaf.surface(shape, I, {motion});
  valid(posed);
  assert.equal(fixed.indices.length, 0);
  assert.ok(posed.indices.length < leaf.build(shape, I).posed.indices.length * 0.55);
  assert.ok(Math.abs(pick(posed, 8, 9).point.z - 10.5) < 0.2);
  assert.ok(pick(posed, 14, 9).point.z > 17);
  for (let f = 0; f < posed.indices.length; f += 3) {
    const zs = Array.from(posed.indices.subarray(f, f + 3), (v) => posed.positions[v * 3 + 2]);
    assert.ok(Math.max(...zs) - Math.min(...zs) < 1.01);
  }
});

test('a rigidly rotated one-sample sheet keeps the same curved boundary and face owners', () => {
  const cells = [],
    rest = [],
    current = [],
    rotation = [];
  const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 3);
  for (let x = 5; x <= 15; x++)
    for (let y = 3; y < 18; y++) {
      if (x === 9 && y > 9) continue;
      const p = new THREE.Vector3(x, y, 4);
      cells.push(id(x, y, 4));
      rest.push(p);
      current.push(
        p
          .clone()
          .applyQuaternion(q)
          .add(new THREE.Vector3(1, 0, 18))
      );
      rotation.push(q);
    }
  const ids = new Set(cells);
  const select = (x, y, z) => ids.has(id(x, y, z));
  const before = model(select).surface(shape, I).fixed;
  const body = {cells, centersMm: current.map((p) => p.toArray())};
  const motion = {rest, current, rotation, byId: new Map(cells.map((k, i) => [k, i]))};
  const after = model(select, {body}).surface(shape, I, {motion}).posed;
  valid(after);
  const faces = (part) => {
    const result = new Map();
    for (let f = 0; f < part.faceCells.length; f++) {
      const id = part.faceCells[f];
      if (!result.has(id)) result.set(id, []);
      for (let i = 0; i < 3; i++) result.get(id).push(new THREE.Vector3().fromArray(part.positions, 3 * part.indices[3 * f + i]));
    }
    return result;
  };
  const posed = faces(after);
  assert.equal(after.indices.length, before.indices.length);
  for (const [key, row] of faces(before)) {
    assert.equal(posed.get(key).length, row.length);
    for (let i = 0; i < row.length; i++) {
      const expected = row[i].applyQuaternion(q).add(new THREE.Vector3(1, 0, 18));
      assert.ok(posed.get(key)[i].distanceTo(expected) < 2e-5);
    }
  }
});

test('posed membrane follows its measured centres and leaves a removed column open', () => {
  const cells = [],
    rest = [],
    current = [],
    rotation = [];
  const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 4);
  for (let x = 3; x <= 18; x++)
    for (let y = 3; y < 18; y++) {
      const p = new THREE.Vector3(x, y, 4);
      cells.push(id(x, y, 4));
      rest.push(p);
      current.push(
        p
          .clone()
          .applyQuaternion(q)
          .add(new THREE.Vector3(1, 0, 18))
      );
      rotation.push(q);
    }
  const owner = new Set(cells);
  const body = {cells, centersMm: current.map((p) => p.toArray()), removedCells: [id(10, 10, 4)]};
  const motion = {rest, current, rotation, byId: new Map(cells.map((k, i) => [k, i]))};
  const {fixed, posed} = model((x, y, z) => owner.has(id(x, y, z)), {body}).surface(shape, I, {motion, layer: 'dura'});
  valid(posed);
  assert.equal(fixed.indices.length, 0);
  assert.ok(posed.faceCells.every((k) => owner.has(k) && !body.removedCells.includes(k)));
  assert.ok(posed.cells.every((k) => owner.has(k) && !body.removedCells.includes(k)));
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(posed.positions, 3));
  g.setIndex(new THREE.BufferAttribute(posed.indices, 1));
  const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  const n = new THREE.Vector3(0, 0, 1).applyQuaternion(q);
  const ray = (x, y) => {
    const p = new THREE.Vector3(x, y, 4).applyQuaternion(q).add(new THREE.Vector3(1, 0, 18));
    return new THREE.Raycaster(p.addScaledVector(n, 6), n.clone().negate()).intersectObject(mesh)[0];
  };
  assert.ok(!ray(10, 10));
  assert.ok(ray(9, 10) && ray(11, 10));
  const line = Array.from({length: 101}, (_, i) => ray(5 + i * 0.1, 7));
  assert.ok(line.every((h) => h && Math.abs(6 - h.distance - Math.SQRT1_2) < 0.25));
  assert.ok(line.slice(1).every((h, i) => Math.abs(h.distance - line[i].distance) < 0.08));
  g.dispose();
  mesh.material.dispose();
});

test('an oblique plate stays within the physical travel and face area limits after the rim fit', () => {
  const m = [
    [0.42, 0.21, 0, 12],
    [0.12, 0.97, 0, -25],
    [0.04, 0.3, 2.4, 60],
    [0, 0, 0, 1]
  ];
  const missing = new Set();
  const sheet = model(
    (x, y, z) => {
      if ((x - 11) ** 2 + (y - 12) ** 2 < 41) missing.add(id(x, y, z));
      return Math.abs(z - 8 - 0.17 * x - 0.14 * y) < 2.9;
    },
    {missing}
  );
  const raw = sheet.build(shape, m).fixed,
    rounded = sheet.surface(shape, m, {layer: 'bone', columnar: true}).fixed;
  valid(rounded);
  assert.deepEqual(rounded.indices, raw.indices);
  const axes = new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().set(...m.flat()));
  const dual = axes.clone().invert().transpose();
  const height = 1 / Math.max(...[0, 1, 2].map((axis) => new THREE.Vector3().setComponent(axis, 1).applyMatrix3(dual).length()));
  const point = (g, i) => new THREE.Vector3().fromArray(g.positions, 3 * i);
  for (let i = 0; i < raw.cells.length; i++) {
    const delta = point(raw, i).sub(point(rounded, i)).applyMatrix3(axes);
    assert.ok(delta.length() <= 0.7 * height + 1e-5);
  }
  const tri = (g, i) => {
    const a = point(g, g.indices[i]),
      b = point(g, g.indices[i + 1]),
      c = point(g, g.indices[i + 2]);
    return b.sub(a).cross(c.sub(a));
  };
  for (let i = 0; i < raw.indices.length; i += 3) {
    const before = tri(raw, i),
      after = tri(rounded, i);
    assert.ok(before.dot(after) >= 0.1 * before.lengthSq() - 1e-5);
  }
});

test('the guide is fitted only to supported bone and the uncut guide stays unchanged', () => {
  const owner = new Uint16Array(24 ** 3);
  for (let x = 6; x <= 12; x++) for (let y = 6; y <= 12; y++) owner[id(x, y, 9)] = 4;
  const p = new Float32Array([8, 8, 9.1, 9, 8, 9.4, 9, 9, 9.6, 10, 9, 9.1, 16, 16, 9.4]);
  const n = Float32Array.from(p, (_, i) => +(i % 3 === 2));
  const t = new Uint32Array([0, 1, 2, 1, 3, 2]);
  const original = p.slice();
  const fitted = fitOuterTable(p, n, t, I, shape, owner, new Set([4]));
  assert.deepEqual(p, original);
  assert.equal(fitted[14], original[14]);
  for (let j = 0; j < 4; j++) {
    assert.equal(fitted[3 * j], p[3 * j]);
    assert.equal(fitted[3 * j + 1], p[3 * j + 1]);
    assert.ok(Math.abs(fitted[3 * j + 2] - 9.5) < 1e-5);
  }
  assert.deepEqual(fitOuterTable(p, n, t, I, shape, owner, new Set([5])), original);
});

test('a partial membrane cut joins both sides of each edge without a new face over the hole', () => {
  const removed = new Set(),
    rows = [];
  for (let y = 6; y <= 15; y++)
    for (let x = 6; x <= 15; x++) {
      const key = id(x, y, 8);
      if (x === 15 && y !== 11) rows.push([key, 1, [0, 0xffffffff], null]);
      else removed.add(key);
    }
  const band = {subSamplesPerAxis: 4, bandDigest: 'partial', rows};
  const layer = model((x, y, z) => z === 8, {missing: removed, band});
  const raw = layer.build(shape, I).fixed;
  const fitted = layer.surface(shape, I, {layer: 'dura', columnar: true}).fixed;
  valid(fitted);
  assert.deepEqual(new Set(fitted.faceCells), new Set(raw.faceCells));
  assert.equal(pick(fitted, 11, 11), undefined);
  assert.equal(pick(fitted, 14, 9), undefined);
  assert.ok(pick(fitted, 16.5, 9));
  const edges = new Map();
  for (let i = 0; i < fitted.indices.length; i++) {
    const a = fitted.indices[i],
      b = fitted.indices[i % 3 === 2 ? i - 2 : i + 1];
    const key = Math.min(a, b) * fitted.cells.length + Math.max(a, b);
    edges.set(key, (edges.get(key) ?? 0) + (a > b ? 1 : -1));
  }
  assert.equal([...edges.values()].filter((x) => x).length, 0, 'unmatched perimeter segments');
});

test('the far dural margin stays rounded across the exposed steps when the other side is lifted', () => {
  const cells = [],
    rest = [],
    current = [];
  for (let x = 4; x < 20; x++)
    for (let y = 4; y < 20; y++) {
      if (x + y <= 22) continue;
      cells.push(id(x, y, 8));
      rest.push(new THREE.Vector3(x, y, 8));
      current.push(new THREE.Vector3(x, y, 16));
    }
  const body = {cells, centersMm: current.map((v) => v.toArray())};
  const motion = {rest, current, rotation: cells.map(() => new THREE.Quaternion()), byId: new Map(cells.map((k, i) => [k, i]))};
  const membrane = model((x, y, z) => z === 8 && x >= 4 && x < 20 && y >= 4 && y < 20, {body});
  const {fixed} = membrane.surface(shape, I, {layer: 'dura', columnar: true, motion});
  valid(fixed);
  assert.ok(!fixed.faceCells.some((k) => motion.byId.has(k)));
  const profile = (g) =>
    measureLine(g, 201, (ray, i) => {
      const x = 6 + 0.05 * i;
      ray.ray.origin.set(x, 23, 8);
      ray.ray.direction.set(0, -1, 0);
      return (point) => point.y + x;
    });
  const raw = profile(membrane.build(shape, I).fixed),
    upper = profile(fixed);
  assert.ok(biggest(raw) > 0.9);
  assert.ok(biggest(upper) < 0.13, 'one complete cell step should become a curve');
  assert.ok(upper.every((v) => Math.abs(v - 22.5) < 0.7));
});

test('a thin inner lip follows the through cut even when the upper wall takes a different path', () => {
  const missing = new Set();
  const plate = model(
    (x, y, z) => {
      if (z < 7 || z > 13) return false;
      if (x < 11 || (x === 11 && (z > 7 || y % 3 === 0))) missing.add(id(x, y, z));
      return true;
    },
    {missing}
  );
  const raw = plate.build(shape, I).fixed;
  const shown = plate.surface(shape, I, {layer: 'bone', columnar: true}).fixed;
  const section = (g, z) =>
    measureLine(g, 161, (ray, i) => {
      ray.ray.origin.set(6, 4 + i / 10, z);
      ray.ray.direction.set(1, 0, 0);
      return (point) => point.x;
    });
  const lip = section(shown, 7);
  assert.ok(biggest(section(raw, 7)) > 0.95);
  assert.ok(biggest(lip) < 0.2);
  assert.ok(lip.every((x) => x > 10.5 && x < 11.5));
  assert.ok(section(shown, 10).every((x) => Math.abs(x - 11.5) < 0.01));
  assert.ok(shown.faceCells.every((k) => !missing.has(k)));
});

function biggest(line) {
  return Math.max(...line.slice(1).map((v, i) => Math.abs(v - line[i])));
}
function measureLine(g, count, setup) {
  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(g.positions, 3));
  geom.setIndex(new THREE.BufferAttribute(g.indices, 1));
  const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  mesh.raycast = acceleratedRaycast;
  geom.boundsTree = new MeshBVH(geom, {indirect: true});
  const ray = new THREE.Raycaster();
  ray.firstHitOnly = true;
  const line = Array.from({length: count}, (_, i) => {
    const sample = setup(ray, i);
    const result = ray.intersectObject(mesh)[0];
    assert.ok(result, 'the retained rim remains visible from the side');
    return sample(result.point);
  });
  geom.dispose();
  mesh.material.dispose();
  return line;
}

test('a bone flap lifted without rotation uses the continuous exterior and keeps the vacant bed', () => {
  const cells = [],
    rest = [],
    current = [];
  for (let x = 4; x < 20; x++)
    for (let y = 4; y < 20; y++) {
      const h = Math.round(5 + x * 0.4);
      for (let z = h; z < h + 4; z++) {
        cells.push(id(x, y, z));
        rest.push(new THREE.Vector3(x, y, z));
        current.push(new THREE.Vector3(x, y, z + 8));
      }
    }
  const ids = new Set(cells);
  const body = {cells, centersMm: current.map((p) => p.toArray())};
  const motion = {
    rest,
    current,
    rotation: cells.map(() => new THREE.Quaternion()),
    byId: new Map(cells.map((key, i) => [key, i]))
  };
  const head = model((x, y, z) => ids.has(id(x, y, z)), {body});
  const {fixed, posed} = head.surface(shape, I, {layer: 'bone', motion});
  valid(posed);
  assert.equal(fixed.indices.length, 0);
  assert.ok(posed.faceCells.every((k) => ids.has(k)));
  const section = (part) =>
    measureLine(part, 101, (ray, i) => {
      ray.ray.origin.set(6 + i / 10, 11.2, 30);
      ray.ray.direction.set(0, 0, -1);
      return (point) => point.z;
    });
  const z = section(posed);
  assert.ok(biggest(section(head.build(shape, I).posed)) > 0.95);
  assert.ok(biggest(z) < 0.2, 'the translated flap must not preserve steps in the source grid');
  assert.ok(z.every((h, i) => Math.abs(h - (16.5 + (6 + i / 10) * 0.4)) < 0.8));
});

test('losing membrane cells one at a time leaves the surface of a full fit, and fits only around them', () => {
  const size = [48, 48, 20],
    at = (x, y, z) => (48 * x + y) * 20 + z;
  const height = (x, y) => Math.round(6 + 0.004 * ((x - 24) ** 2 + (y - 24) ** 2));
  const sheet = [],
    apart = at(30, 24, 16);
  for (let x = 1; x < 47; x++) for (let y = 1; y < 47; y++) sheet.push(at(x, y, height(x, y)));
  // A loose crumb in the opening, two cells from any margin.
  sheet.push(apart);
  sheet.sort((a, b) => a - b);
  const live = new Uint8Array(48 * 48 * 20);
  for (const key of sheet) live[key] = 1;
  const lose = (x, y) => (live[at(x, y, height(x, y))] = 0);
  for (let x = 20; x < 28; x++) for (let y = 20; y < 28; y++) lose(x, y);
  let lit = 0;
  const held = new SheetPieces(),
    fit = (part) => (lit += part.cells.length);
  const first = stationaryDura(sheet, live, size, I, held, fit);
  assert.equal(lit, first.cells.length);
  assert.equal(stationaryDura(sheet, live, size, I, held, fit), first, 'nothing changed, nothing is fitted');
  const crumb = [...held.pieces.values()].find((p) => p.cells.length === 1);
  for (const [x, y] of [[28, 24], [28, 25], [29, 24], [19, 21]]) {
    lose(x, y);
    lit = 0;
    const next = stationaryDura(sheet, live, size, I, held, fit);
    assert.ok(lit && lit < first.cells.length / 2, 'fitted ' + lit + ' of ' + first.cells.length);
    assert.equal(held.pieces.get(crumb.cells[0]), crumb);
    valid(next);
  }
  const part = held.result,
    whole = stationaryDura(sheet, live, size, I);
  assert.equal(part.cells.length, whole.cells.length);
  assert.equal(part.faceCells.length, whole.faceCells.length);
  // The pieces come in the same order. Vertices of a local fit follow the ones it kept.
  const bins = new Map(),
    bin = (v) => Math.round(v * 2);
  const name = (x, y, z) => x + ',' + y + ',' + z;
  for (let i = 0; i < whole.positions.length; i += 3) {
    const key = name(...[0, 1, 2].map((a) => bin(whole.positions[i + a])));
    if (!bins.has(key)) bins.set(key, []);
    bins.get(key).push(i);
  }
  const match = new Int32Array(part.cells.length);
  for (let i = 0; i < part.positions.length; i += 3) {
    let best = Infinity;
    const [x, y, z] = [0, 1, 2].map((a) => bin(part.positions[i + a]));
    for (let u = x - 1; u <= x + 1; u++)
      for (let v = y - 1; v <= y + 1; v++)
        for (let w = z - 1; w <= z + 1; w++)
          for (const j of bins.get(name(u, v, w)) ?? []) {
            const away = Math.max(...[0, 1, 2].map((a) => Math.abs(whole.positions[j + a] - part.positions[i + a])));
            if (away < best) {
              best = away;
              match[i / 3] = j / 3;
            }
          }
    assert.ok(best < 0.001, 'a vertex lies ' + best + ' samples from the full fit');
    for (let a = 0; a < 3; a++) assert.ok(Math.abs(whole.normals[3 * match[i / 3] + a] - part.normals[i + a]) < 0.001);
  }
  const faces = (g, to) => {
    const set = new Set();
    for (let f = 0; f < g.indices.length; f += 3) {
      const t = [0, 1, 2].map((k) => (to ? to[g.indices[f + k]] : g.indices[f + k])),
        low = t.indexOf(Math.min(...t));
      set.add(name(t[low], t[(low + 1) % 3], t[(low + 2) % 3]));
    }
    return set;
  };
  assert.deepEqual(faces(part, match), faces(whole));
});
