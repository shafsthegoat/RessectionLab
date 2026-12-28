import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {ScalpBed} from './scalpBed.ts';
import {SOFT_REGION, SoftField} from './softField.ts';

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
