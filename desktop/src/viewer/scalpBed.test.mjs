import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {CutSamples, ScalpBed} from './scalpBed.ts';
import {nativeBandEdits} from './materialBoundarySurface.ts';
import {SOFT_REGION, SoftField} from './softField.ts';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {nativeProbeHits} from './sourcePickingBvh.ts';

// Bone below the cells at 8, a membrane one cell thick at 8, scalp at 9 to 11; the drawn skull is flat at 7.5.
const N = 24, REGION = SOFT_REGION.scalp, KEY = REGION << 24, IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1];
const skull = () => {
  const positions = [], normals = [], index = [];
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { positions.push(i, j, 7.5); normals.push(0, 0, 1); }
  for (let i = 0; i + 1 < N; i++) for (let j = 0; j + 1 < N; j++) { const a = i * N + j; index.push(a, a + N, a + 1, a + 1, a + N, a + N + 1); }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(positions), 3));
  g.setAttribute('normal', new THREE.BufferAttribute(Float32Array.from(normals), 3));
  g.setIndex(index);
  return g;
};
/** The scalp in elements two cells wide; those left of the plane x = 11.5 are one body, those right of it another. */
const world = lift => {
  const pieces = [], nodes = new Map(), slotOf = new Map();
  for (let x = 0; x < 12; x++) for (let y = 0; y < 12; y++) for (const z of [4, 5]) {
    const row = new Uint32Array(25), side = x < 6 ? 0 : 1;
    row[0] = x | y << 10 | z << 20;
    for (let c = 0; c < 8; c++) {
      const name = [side, x + (c >> 2), y + (c >> 1 & 1), z + (c & 1)].join();
      if (!slotOf.has(name)) slotOf.set(name, slotOf.size);
      row[1 + c] = KEY | slotOf.get(name);
      if (!side && lift) nodes.set(KEY | slotOf.get(name), lift);
    }
    for (let s = 0; s < 512; s++) if (z > 4 || (s & 7) >= 4) row[9 + (s >> 5)] |= 1 << (s & 31);    // the membrane is not the scalp's
    pieces.push([KEY | pieces.length, row]);
  }
  const moved = [...nodes].sort((a, b) => a[0] - b[0]);
  return [{keys: Int32Array.from(pieces, p => p[0]), rows: Uint32Array.from(pieces.flatMap(p => [...p[1]])), width: 25},
    {keys: Int32Array.from(moved, m => m[0]), rows: new Uint32Array(Float32Array.from(moved.flatMap(m => m[1])).buffer), width: 3}];
};
const layer = cell => cell % N;
const source = (gone, sheet) => ({skull: sheet, shape: [N, N, N], mm: 1, key: gone.size, scalp: c => layer(c) > 8 && layer(c) < 12, bed: c => layer(c) === 8, absent: c => gone.has(c)});
const heights = (mesh, column) => { const p = mesh.geometry.getAttribute('position'); const all = [];
  for (let i = 0; i < p.count; i++) if (column(p.getX(i), p.getY(i))) all.push(p.getZ(i)); return all; };
const faces = mesh => { const t = mesh.geometry.index.array; let n = 0; for (let i = 0; i < t.length; i += 3) n += t[i] !== t[i + 1] ? 1 : 0; return n; };

test('the underside goes with the scalp and leaves the membrane on the bone, with no curtain across the cut', () => {
  const sheets = new ScalpBed(), field = new SoftField(), sheet = skull(), whole = 2 * (N - 1) ** 2;
  field.update(...world(null), IDENTITY);
  sheets.update(source(new Set(), sheet), field, REGION);
  assert.ok(heights(sheets.bed, () => true).every(z => Math.abs(z - 8.5) < .13), 'on the membrane, a cell above the bone');
  assert.ok(heights(sheets.under, () => true).every(z => Math.abs(z - 8.56) < .13));
  assert.deepEqual([faces(sheets.under), faces(sheets.bed)], [whole, whole]);
  field.update(...world([0, 0, 6]), IDENTITY);
  sheets.update(source(new Set(), sheet), field, REGION);
  assert.ok(heights(sheets.under, x => x < 11).every(z => z > 14.4), 'the raised half');
  assert.ok(heights(sheets.under, x => x > 12).every(z => z < 8.7), 'the other half');
  assert.ok(heights(sheets.bed, () => true).every(z => z < 8.7));
  assert.equal(faces(sheets.under), whole - 2 * (N - 1), 'the strip over the cut is left out');
  field.update(...world(null), IDENTITY);
  sheets.update(source(new Set(), sheet), field, REGION);
  assert.equal(faces(sheets.under), whole, 'and is there again when the flap lies in its place');
});

test('the membrane is not drawn where it has been taken off the bone, and nothing is where no scalp was solved', () => {
  const sheets = new ScalpBed(), field = new SoftField(), sheet = skull();
  field.update(...world(null), IDENTITY);
  const gone = new Set();
  for (let i = 0; i < 10; i++) for (let j = 0; j < N; j++) gone.add((i * N + j) * N + 8);
  sheets.update(source(gone, sheet), field, REGION);
  const t = sheets.bed.geometry.index.array, p = sheets.bed.geometry.getAttribute('position');
  assert.ok(t.length > 0 && [...t].every(v => p.getX(v) > 8.5));
  sheets.clear();
  assert.ok(!sheets.bed.visible && !sheets.bed.geometry.index.count);
  field.update({keys: new Int32Array(), rows: new Uint32Array(), width: 25}, undefined, IDENTITY);
  sheets.update(source(new Set(), sheet), field, REGION);
  assert.equal(sheets.under.geometry.index?.count ?? 0, 0);
});

// A blade's slit half a cell wide (the two middle sub-samples), along y, down to `floor` sub-samples above the bottom of the membrane.
const slit = (from, to, floor = 0, bottom = 8, columns = [1, 2]) => {
  const rows = [];
  for (let j = from; j < to; j++) for (let z = bottom; z < 12; z++) {
    const mask = [~0, ~0];
    for (const x of columns) for (let y = 0; y < 4; y++) for (let k = z === bottom ? floor : 0; k < 4; k++) { const s = 16 * x + 4 * y + k; mask[s >> 5] &= ~(1 << (s & 31)); }
    rows.push([(11 * N + j) * N + z, 1, mask, null, null]);
  }
  return rows;
};
/** The area of the bed that is drawn, and whether any of it lies in the box. */
const drawn = (sheets, box) => {
  let area = 0, inside = 0;
  const add = (p, index) => { const a = index.map(i => [p[3 * i], p[3 * i + 1]]), s = Math.abs((a[1][0] - a[0][0]) * (a[2][1] - a[0][1]) - (a[2][0] - a[0][0]) * (a[1][1] - a[0][1])) / 2;
    const c = [0, 1].map(r => (a[0][r] + a[1][r] + a[2][r]) / 3); area += s; if (c[0] > box[0] && c[0] < box[1] && c[1] > box[2] && c[1] < box[3]) inside += s; };
  const t = sheets.bed.geometry.index.array, p = sheets.bed.geometry.getAttribute('position').array, e = sheets.edge.mesh.geometry;
  for (let i = 0; i < t.length; i += 3) add(p, [t[i], t[i + 1], t[i + 2]]);
  for (let i = 0; i < (e.getAttribute('position') ? e.drawRange.count : 0); i += 3) add(e.getAttribute('position').array, [i, i + 1, i + 2]);
  return {area, inside};
};

test('where a blade narrower than a cell went through the membrane the bone lies open, as wide and as long as the cut', () => {
  const sheet = skull(), field = new SoftField(), whole = (N - 1) ** 2, mine = () => true;
  field.update(...world(null), IDENTITY);
  const sheets = new ScalpBed(), samples = new CutSamples(), band = (digest, rows) => ({bandDigest: digest, rows});
  const update = changed => sheets.update({...source(new Set(), sheet), cut: {samples, changed}}, field, REGION);
  update(samples.update(band('a', []), mine));
  assert.ok(Math.abs(drawn(sheets, [0, 0, 0, 0]).area - whole) < 1e-3, 'whole while nothing is cut');
  update(samples.update(band('b', slit(5, 15)), mine));
  const cut = drawn(sheets, [10.8, 11.2, 5, 14]);
  assert.equal(cut.inside, 0, 'nothing is drawn in the slit');
  assert.ok(Math.abs(whole - cut.area - 5) < .6, `the slit is half a cell wide and ten long: ${whole - cut.area}`);
  // The next edit follows from the rows it changes, and gives what a fresh look at all rows does.
  const next = band('c', []), set = slit(15, 18);
  nativeBandEdits.set(next, {base: 'b', rows: 52, set, drop: []});
  const changed = samples.update(next, mine);
  assert.deepEqual(changed, set.map(r => r[0]));
  update(changed);
  const fresh = new ScalpBed(), all = new CutSamples();
  fresh.update({...source(new Set(), sheet), cut: {samples: all, changed: all.update(band('c', slit(5, 18)), mine)}}, field, REGION);
  assert.ok(Math.abs(drawn(sheets, [0, 0, 0, 0]).area - drawn(fresh, [0, 0, 0, 0]).area) < 1e-3);
  assert.ok(Math.abs(whole - drawn(fresh, [0, 0, 0, 0]).area - 6.5) < .7);
  sheets.clear();
  assert.ok(!sheets.edge.mesh.visible && !sheets.bed.visible);
});

test('surface probes meet the drawn flap and bed before bone, including around a sub-cell cut', () => {
  const sheet = skull(), field = new SoftField(), samples = new CutSamples(), sheets = new ScalpBed();
  const bone = new THREE.Mesh(sheet, new THREE.MeshStandardMaterial());
  const scene = Object.assign(Object.create(OperativeSourceScene.prototype), {
    pieces: [{mesh: bone}], headPatches: [], scalpBed: sheets,
  });
  field.update(...world([0, 0, 6]), IDENTITY);
  const changed = samples.update({bandDigest: 'a', rows: slit(5, 15)}, () => true);
  sheets.update({...source(new Set(), sheet), cut: {samples, changed}}, field, REGION);
  for (const mesh of sheets.meshes) mesh.visible = true;
  const first = (x, z) => {
    const ray = new THREE.Raycaster(new THREE.Vector3(x, 9.3, z), new THREE.Vector3(0, 0, -1));
    const [hit] = nativeProbeHits(ray, scene.picks, () => true);
    const [reference] = ray.intersectObjects([...sheets.meshes.filter(m => m.visible), bone], false);
    assert.equal(hit?.object.name, reference?.object.name, `first drawn sheet at ${x}, ${z}`);
    assert.equal(hit?.distance, reference?.distance);
    return hit;
  };
  assert.equal(first(6.3, 17).object, sheets.under);
  assert.equal(first(6.3, 11).object, sheets.bed);
  assert.equal(first(10.6, 11).object, sheets.edge.mesh);
  assert.equal(first(11, 11).object, bone);
  // Change the lift after the first cast cached a bounding sphere. Both faces of
  // the moving edge travel. The bed and the gap in it stay where they were.
  assert.equal(first(10.6, 17).object, sheets.underEdge.mesh);
  field.update(...world([0, 0, 12]), IDENTITY);
  sheets.update({...source(new Set(), sheet), cut: {samples, changed: []}}, field, REGION);
  assert.ok(first(10.6, 24).point.z > 20);
  assert.equal(first(10.6, 11).object, sheets.edge.mesh);
  sheets.under.visible = false;
  assert.equal(first(6.3, 24).object, sheets.bed);
  sheets.clear();
  assert.equal(first(6.3, 17).object, bone);
  sheets.dispose();
});

test('a cut that ends above the membrane leaves its surface whole', () => {
  const sheet = skull(), field = new SoftField(), samples = new CutSamples(), sheets = new ScalpBed();
  field.update(...world(null), IDENTITY);
  const changed = samples.update({bandDigest: 'a', rows: slit(5, 15, 4)}, () => true);
  sheets.update({...source(new Set(), sheet), cut: {samples, changed}}, field, REGION);
  assert.ok(Math.abs(drawn(sheets, [0, 0, 0, 0]).area - (N - 1) ** 2) < 1e-3);
});

test('a cut in a thick membrane is followed as it is made, far above the bone it is drawn out from', () => {
  const sheet = skull(), field = new SoftField(), mine = () => true, thick = {scalp: c => layer(c) === 11, bed: c => layer(c) > 7 && layer(c) < 11};
  field.update(...world(null), IDENTITY);
  const sheets = new ScalpBed(), samples = new CutSamples();
  const first = {bandDigest: 'a', rows: []};
  sheets.update({...source(new Set(), sheet), ...thick, cut: {samples, changed: samples.update(first, mine)}}, field, REGION);
  const whole = drawn(sheets, [0, 0, 0, 0]).area, set = slit(5, 15, 0, 10), next = {bandDigest: 'b', rows: []};   // only the upper third of the membrane
  nativeBandEdits.set(next, {base: 'a', rows: set.length, set, drop: []});
  sheets.update({...source(new Set(), sheet), ...thick, cut: {samples, changed: samples.update(next, mine)}}, field, REGION);
  assert.ok(whole - drawn(sheets, [0, 0, 0, 0]).area > 4);
});

test('along a cut each lip keeps its own side of the underside and nothing of it hangs over', () => {
  const sheet = skull(), field = new SoftField(), samples = new CutSamples(), sheets = new ScalpBed();
  field.update(...world(null), IDENTITY);
  const changed = samples.update({bandDigest: 'a', rows: slit(0, N, 0, 9, [2, 3])}, () => true);    // through the scalp and not the membrane
  sheets.update({...source(new Set(), sheet), cut: {samples, changed}}, field, REGION);
  assert.ok(Math.abs(drawn(sheets, [0, 0, 0, 0]).area - (N - 1) ** 2) < 1e-3, 'the membrane is whole');
  const edge = sheets.underEdge.mesh.geometry, count = edge.drawRange.count, p = edge.getAttribute('position');
  assert.ok(count > 0 && faces(sheets.under) === 2 * (N - 1) * (N - 3), `${faces(sheets.under)}`);
  field.update(...world([0, 0, 6]), IDENTITY);
  sheets.update({...source(new Set(), sheet), cut: {samples, changed: []}}, field, REGION);
  for (let i = 0; i < count; i++) assert.ok(p.getX(i) < 11.2 ? p.getZ(i) > 14.4 : p.getX(i) > 11.3 && p.getZ(i) < 8.7, `${p.getX(i)}, ${p.getZ(i)}`);
});
