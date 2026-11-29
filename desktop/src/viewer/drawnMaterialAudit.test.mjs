import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {distanceToRemovedBoundary} from './sourceCavityField.ts';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {AUDIT_LIMIT_MM, auditRay, drawnTissue, engineGroup, firstEngine, rayGrid, summarizeAudit} from './drawnMaterialAudit.ts';

// A 1 mm grid in an oblique frame; brain fills z <= 6 (top face at z = 6.5).
const angle = 0.4, c = Math.cos(angle), s = Math.sin(angle);
const affine = [[c, -s, 0, 3], [s, c, 0, -2], [0, 0, 1, 10], [0, 0, 0, 1]];
const shape = [12, 12, 12];
const id = (x, y, z) => (x * shape[1] + y) * shape[2] + z;
const regions = [{id: 1, name: 'Cerebral cortex', material: 'soft_tissue'}, {id: 2, name: 'Skull cortical bone', material: 'bone'}];
const toRas = p => new THREE.Vector3(...p).applyMatrix4(new THREE.Matrix4().set(...affine.flat()));

function fixture(pialZ, removed = []) {
  const n = 23, positions = [], triangles = [];
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) positions.push(...toRas([.5 + i * .5, .5 + j * .5, pialZ]).toArray());
  for (let i = 0; i + 1 < n; i++) for (let j = 0; j + 1 < n; j++) { const a = i * n + j, b = a + n; triangles.push(a, b, a + 1, a + 1, b, b + 1); }
  const count = positions.length / 3;
  const cells = Int32Array.from({length: count}, (_, v) => {
    const i = Math.floor(v / n), j = v % n;
    return id(Math.round(.5 + i * .5), Math.round(.5 + j * .5), 6);
  });
  const pial = {name: 'pial', layers: ['Cerebral cortex'], body: null, positions: Float32Array.from(positions),
    normals: Float32Array.from({length: positions.length}, (_, k) => k % 3 === 2 ? 1 : 0), triangles: Uint32Array.from(triangles), cells, ownerCells: cells};
  const asset = {assetName: 'audit-fixture', grid: {shape, affine}, surfaces: new Map([['pial', pial]]), outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, [{name: 'Cerebral cortex', displayKind: 'grayMatter'}], [0, 0, 1],
    () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
  const labels = new Uint16Array(shape.reduce((a, b) => a * b));
  for (let x = 0; x < 12; x++) for (let y = 0; y < 12; y++) for (let z = 0; z <= 6; z++) labels[id(x, y, z)] = 1;
  const gone = new Set(removed);
  const occupancy = Int32Array.from(labels, (l, i) => (l && !gone.has(i) ? i + 1 : 0));
  scene.setOwner(labels, regions);
  // The bridge's vacancy packet: the box of removed tissue padded by two cells, as run lengths.
  let vacancy;
  if (removed.length) {
    const xyz = removed.map(cell => [Math.floor(cell / 144), Math.floor(cell / 12) % 12, cell % 12]);
    const low = [0, 1, 2].map(a => Math.max(0, Math.min(...xyz.map(p => p[a])) - 2));
    const high = [0, 1, 2].map(a => Math.min(12, Math.max(...xyz.map(p => p[a])) + 3));
    const runs = [];
    let current = 0, length = 0;
    for (let x = low[0]; x < high[0]; x++) for (let y = low[1]; y < high[1]; y++) for (let z = low[2]; z < high[2]; z++) {
      const flag = occupancy[id(x, y, z)] ? 0 : 1;
      if (flag === current) length++; else { runs.push(length); current = flag; length = 1; }
    }
    runs.push(length);
    const bytes = runs.flatMap(v => { const out = []; do { const b = v & 127; v = Math.floor(v / 128); out.push(v ? b | 128 : b); } while (v); return out; });
    vacancy = {schema: 'resectionlab.source-vacancy.v1', sceneId: 'a', stateId: 's', low, shape: high.map((h, a) => h - low[a]), vacantRunsLE128: btoa(String.fromCharCode(...bytes))};
  }
  const view = {stateId: 's', scene: {sceneId: 'a', shape, affine, regions}, removed, moved: [], sourceVacancyV1: vacancy};
  scene.update(view);
  scene.syncSourceVacancy(view);
  scene.appearance(() => true, () => {}, false, [], true);
  scene.group.updateMatrixWorld(true);
  const groups = new Map(regions.map(r => [r.id, engineGroup(r)]));
  return {scene, inputs: {meshes: scene.picks, shape, affine, groups, labels, occupancy}};
}
const down = (x, y) => ({origin: toRas([x, y, 20]), direction: new THREE.Vector3(0, 0, -1)});

test('engine groups and drawn tissues classify the source scene', () => {
  assert.equal(engineGroup({name: 'Dura (assumed)', material: 'membrane'}), 'dura');
  assert.equal(engineGroup({name: 'Scalp skin', material: 'soft_tissue'}), 'scalp');
  assert.equal(engineGroup({name: 'Tumour core', material: 'tumor'}), 'brain');
  assert.equal(drawnTissue({name: 'source-surface:pial', userData: {}}), 'cortex');
  assert.equal(drawnTissue({name: 'source-cavity-wall', userData: {}}), 'cavity wall');
  assert.equal(drawnTissue({name: 'source-drilled-wall:flap', userData: {}}), 'bone');
});

test('the audit measures the drawn surface against the first engine cell along the ray', () => {
  const {inputs, scene} = fixture(6.2);
  const engine = firstEngine(inputs, down(5.3, 5.2));
  assert.ok(Math.abs(engine.byGroup.get('brain') - 13.5) < 0.06);
  const row = auditRay(inputs, down(5.3, 5.2));
  assert.equal(row.drawn, 'cortex');
  // The pia is drawn 0.3 mm inside the engine's top face: material behind it, none in front.
  assert.ok(Math.abs(row.offsetMm - 0.3) < 0.06, String(row.offsetMm));
  assert.ok(row.materialBehind && !row.engineInFront);
  scene.dispose();
  // A pia drawn 2 mm above the brain has no engine material within 1.5 mm behind it.
  const far = fixture(8.5), lifted = auditRay(far.inputs, down(5.3, 5.2));
  assert.ok(Math.abs(lifted.offsetMm + 2) < 0.06 && !lifted.materialBehind);
  far.scene.dispose();
});

test('removed tissue is not drawn: the clipped pia gives way to the cavity wall at the engine floor', () => {
  const removed = [];
  for (let x = 4; x <= 7; x++) for (let y = 4; y <= 7; y++) for (let z = 3; z <= 6; z++) removed.push(id(x, y, z));
  const {inputs, scene} = fixture(6.2, removed);
  const row = auditRay(inputs, down(5.5, 5.5));
  assert.equal(row.drawn, 'cavity wall');
  // The engine's floor is the top of z = 2 (2.5); the wall stays within half a cell of it.
  assert.ok(Math.abs(row.engineMm - 17.5) < 0.06);
  assert.ok(Math.abs(row.offsetMm) <= 0.5, String(row.offsetMm));
  // Rays more than 0.3 cell (laterally) from a removed-cell face: the drawn wall may stand up to its bound
  // (p95 1, max 1.5 cells) off a face, so a ray grazing the face can pass the rounded pial edge.
  const gone = new Set(removed), toVoxel = new THREE.Matrix4().set(...affine.flat()).invert();
  const clear = ray => distanceToRemovedBoundary(ray.origin.clone().applyMatrix4(toVoxel).setZ(4.5).toArray(), gone, shape, 2) > .3;
  const rows = rayGrid(toRas([5.25, 5.25, 6]), new THREE.Vector3(0, 0, 1), 3, .5, 14, () => true).filter(clear).map(ray => auditRay(inputs, ray));
  const summary = summarizeAudit(rows);
  for (const tissue of Object.keys(summary)) {
    assert.ok(summary[tissue].maxMm <= AUDIT_LIMIT_MM.p95, tissue + ' ' + JSON.stringify(summary[tissue]));
    assert.equal(summary[tissue].noMaterialBehind, 0, tissue + ' ' + JSON.stringify(summary[tissue]));
    assert.equal(summary[tissue].engineInFront, 0, tissue + ' ' + JSON.stringify(summary[tissue]));
  }
  assert.ok(summary['cavity wall'].rays > 0 && summary.cortex.rays > 0);
  scene.dispose();
});
