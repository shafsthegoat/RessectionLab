import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {containerDrawnVolumeMm3, fluidBodiesV2, levelDomain, LEVEL_DOMAIN_MM} from './liquidLevel.ts';

// Golden fixture written by tests/test_surgical_fluid_container.py from a generated scene (fluid law revision 4:
// a well with half-carved floor cells and a carved notch in its side wall, one settled body).
const golden = JSON.parse(readFileSync(new URL('./liquidLevel.golden.json', import.meta.url), 'utf8'));

test('revision 4: the drawn volume equals the ledger volume on the golden fixture', () => {
  const record = fluidBodiesV2({scene: golden.scene, fluidBodiesV2: golden.fluidBodiesV2});
  assert.ok(record, 'the revision 4 record is admitted by the level-liquid reader');
  assert.equal(record.containerRevision, 4);
  const [body] = record.bodies;
  assert.ok(body.container.partial.length > 0, 'the fixture has partial (sub-cell) container cells');
  const drawn = containerDrawnVolumeMm3(record, body, golden.scene.shape, golden.scene.affine);
  // Tolerance: whole-quantum rounding, one quantum (2^-20 mm^3) per cell, plus binary64 sums.
  const tolerance = body.cells.length * 2 ** -20 + 1e-9;
  assert.ok(Math.abs(drawn - golden.ledgerVolumeMm3) <= tolerance, `drawn ${drawn} vs ledger ${golden.ledgerVolumeMm3}`);
  // The same body drawn as whole voxels (the revision 2 container) would differ by the carved and uncarved parts.
  const whole = containerDrawnVolumeMm3(record, {...body, container: {...body.container, partial: []}}, golden.scene.shape, golden.scene.affine);
  assert.ok(Math.abs(whole - golden.ledgerVolumeMm3) > 0.1);
});

test('revision 4: the domain is the body cells only (no reach past them, no box filter)', () => {
  const shape = golden.scene.shape, [, ny, nz] = shape;
  const [body] = golden.fluidBodiesV2.bodies;
  const height = (i, j, k) => j;
  const exact = levelDomain(body.cells, [], shape, height, null, 0, 0);
  const reached = levelDomain(body.cells, [], shape, height, null);
  const inside = (d) => { let n = 0; for (let t = 0; t < d.data.length; t += 4) if (d.data[t] >= 128) n++; return n; };
  // Every cell covers 2^3 texels of the half-millimetre lattice exactly: the domain is the cells' own volume.
  assert.equal(inside(exact), body.cells.length * 8);
  assert.ok(inside(reached) > inside(exact) && LEVEL_DOMAIN_MM > 0);
  void ny; void nz;
});

test('revision 4: a spilling body or a revision 2 record has no container volume', () => {
  const record = golden.fluidBodiesV2, [body] = record.bodies;
  assert.equal(containerDrawnVolumeMm3({...record, containerRevision: undefined}, body, golden.scene.shape, golden.scene.affine), null);
  assert.equal(containerDrawnVolumeMm3(record, {...body, subLevelMm: 3}, golden.scene.shape, golden.scene.affine), null);
});
