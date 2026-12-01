import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {SurgicalFieldResources, poolSurface} from './surgicalFieldOptics.ts';
import {liquidBodies} from './liquidBody.ts';
import {LevelLiquid, fluidBodiesV2} from './liquidLevel.ts';

// Tiered admission of the liquid (deferred tier): the legacy liquid bodies are computed off the main thread and
// swapped in when ready; after the queue drains the drawn pool is exactly a synchronous build of the newest state.
const shape = [14, 14, 10], identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], id = (x, y, z) => String((x * 14 + y) * 10 + z);
function poolView(k) {
  const fluid = {};
  for (let x = 3; x < 9; x++) for (let y = 3; y < 9; y++) for (let z = 1; z < 4 + (k % 2); z++) fluid[id(x, y, z)] = 1;
  fluid[id(3, 3, 5)] = .3 + .2 * k;
  const total = Object.values(fluid).reduce((s, v) => s + v, 0);
  return {stateId: 's' + k, scene: {sceneId: 'liq', shape, affine: identity, regions: []}, fluid, removed: [],
    displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: [{cells: Object.keys(fluid).length, volumeMm3: total, topCellRasMm: [3, 3, 5], freeSurfaceHeightMm: 5}]}};
}
const floor = {triangles: [], destination: () => null};
function deferredBackend() {
  const requests = [];
  const factory = onResult => ({request: (seq, fluid, s, capacity) => requests.push({seq, run: () => onResult(seq, liquidBodies(fluid, s, capacity))}), dispose() {}});
  return {factory, requests};
}
const positions = group => Array.from(group.getObjectByName('field:pool-surface').geometry.getAttribute('position').array);

test('deferred liquid bodies keep the drawn pool until replaced, drop intermediate states and drain to a full build', () => {
  const {factory, requests} = deferredBackend();
  let notified = 0;
  const resources = new SurgicalFieldResources({liquid: factory, onAsync: () => notified++});
  const field = resources.update(poolView(0), 'c', false, undefined, floor);
  assert.equal(resources.pending, true, 'the first pool is pending');
  requests.shift().run();
  assert.equal(resources.pending, false);
  assert.equal(notified, 1);
  const first = field.group.getObjectByName('field:pool');
  assert.ok(first, 'the pool is installed in the retained field group');
  // Three states arrive faster than the worker: the first is computed, the second is replaced by the third.
  resources.update(poolView(1), 'c', false, undefined, floor);
  resources.update(poolView(2), 'c', false, undefined, floor);
  resources.update(poolView(3), 'c', false, undefined, floor);
  assert.equal(resources.pending, true);
  assert.equal(requests.length, 1, 'one request in flight, never a backlog');
  assert.equal(resources.retained.group.getObjectByName('field:pool'), first, 'the drawn pool stays until replaced');
  assert.equal(resources.retained.group.getObjectByName('field:fluid'), undefined, 'no wet cell is drawn as free liquid meanwhile');
  requests.shift().run();
  assert.equal(resources.retained.group.getObjectByName('field:pool'), first, 'the result for state 1 is dropped');
  assert.equal(requests.length, 1, 'the newest state is requested');
  requests.shift().run();
  assert.equal(resources.pending, false);
  assert.ok(resources.work.poolDropped >= 2);
  const drained = resources.retained.group.getObjectByName('field:pool');
  assert.notEqual(drained, first);
  assert.deepEqual(positions(drained), positions(poolSurface(poolView(3), null)), 'drained pool equals a synchronous build of the newest state');
  resources.dispose();
});

test('the wet coat and its floor are built only where no liquid body is drawn', () => {
  let floorBuilds = 0;
  const triangle = [[4, 4, .5, 4, 4, .5, 0, 0, -1], [5, 4, .5, 5, 4, .5, 0, 0, -1], [4, 5, .5, 4, 5, .5, 0, 0, -1]];
  const lazy = {lazy: true, get: () => { floorBuilds++; return {triangles: [triangle], destination: () => null}; }};
  const resources = new SurgicalFieldResources();
  const field = resources.update(poolView(0), 'c', false, undefined, lazy);
  assert.ok(field.group.getObjectByName('field:pool'));
  assert.equal(field.group.getObjectByName('field:wet-coat'), undefined);
  assert.equal(floorBuilds, 0, 'the floor is not read when the liquid bodies draw every wet cell');
  // A ledger without recorded pools: the coat lines the floor.
  const dry = {...poolView(1), stateId: 'no-pools', displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: []}};
  resources.update(dry, 'c', false, undefined, lazy);
  assert.equal(floorBuilds, 1);
  assert.ok(resources.retained.group.getObjectByName('field:wet-coat'));
  resources.dispose();
});

/** Two level bodies under the hydrostatic law on a tilted affine. */
function lawTwo(levelA, cellsA) {
  const affine = [[0, -1, 0, 10], [1, 0, 0, -5], [0, 0, 1, 2], [0, 0, 0, 1]], up = [0, .6, .8];
  const bodies = [{id: 1, cells: cellsA, volumeMm3: cellsA.length, bloodShare: .14, levelMm: levelA, subLevelMm: null, bloodInflowCells: [cellsA[0]]},
    {id: 4, cells: [Number(id(10, 10, 2))], volumeMm3: .4, bloodShare: .02, levelMm: 3.1, subLevelMm: null, bloodInflowCells: []}];
  return {stateId: 'l' + levelA, scene: {sceneId: 'liq', shape, affine, regions: []}, fluid: {},
    fluidBodiesV2: {revision: 2, frame: 'physical-RAS-mm', upRasUnit: up, cellCapacityMm3: 1, cellVerticalExtentMm: 1, bodies}};
}
test('under fluid law 2 a body is its level surface: a level change is a uniform, a new cell set a mask', () => {
  const cells = []; for (let x = 3; x < 7; x++) for (let y = 3; y < 7; y++) for (let z = 1; z < 3; z++) cells.push(Number(id(x, y, z)));
  const view = lawTwo(4.2, cells), record = fluidBodiesV2(view);
  assert.ok(record);
  assert.equal(fluidBodiesV2({...view, fluidBodiesV2: {...view.fluidBodiesV2, upRasUnit: [0, 0, 2]}}), null, 'up must be a unit vector');
  const level = new LevelLiquid();
  level.update(view, record, null);
  assert.equal(level.remeshed, true);
  assert.equal(level.covered.size, cells.length + 1);
  const surfaces = level.group.children.filter(o => o.name === 'field:level-surface');
  assert.equal(surfaces.length, 2);
  // Every corner of body 1's quad, moved by its uniform, lies on {p : up . p = level} in physical RAS.
  const height = (mesh, uniforms) => {
    const p = mesh.geometry.getAttribute('position'), out = [];
    mesh.updateWorldMatrix(true, false);
    const n = mesh.material.uniforms.uUpIndex.value;
    for (let v = 0; v < p.count; v++) {
      const q = new THREE.Vector3().fromBufferAttribute(p, v).addScaledVector(n, uniforms.uShift.value).applyMatrix4(mesh.matrixWorld);
      out.push(q.dot(new THREE.Vector3(0, .6, .8)));
    }
    return out;
  };
  const mesh = surfaces[0], geometry = mesh.geometry;
  for (const h of height(mesh, mesh.material.uniforms)) assert.ok(Math.abs(h - 4.2) < 1e-4, String(h));
  // A new level: same geometry and mask, new uniform.
  const mask = mesh.material.uniforms.uMask.value;
  level.update(lawTwo(5.7, cells), fluidBodiesV2(lawTwo(5.7, cells)), null);
  assert.equal(level.remeshed, false);
  assert.equal(mesh.geometry, geometry);
  assert.equal(mesh.material.uniforms.uMask.value, mask);
  for (const h of height(mesh, mesh.material.uniforms)) assert.ok(Math.abs(h - 5.7) < 1e-4, String(h));
  assert.equal(mesh.material.uniforms.uShare.value, .14);
  // A new cell set: the mask and that body's quad are rebuilt.
  level.update(lawTwo(5.7, cells.slice(4)), fluidBodiesV2(lawTwo(5.7, cells.slice(4))), null);
  assert.equal(level.remeshed, true);
  assert.equal(level.covered.size, cells.length - 4 + 1);
  level.dispose();
  assert.equal(level.group.children.length, 0);
});

test('the field resources draw law-2 liquid as level surfaces and no other liquid layer', () => {
  const cells = []; for (let x = 3; x < 7; x++) for (let y = 3; y < 7; y++) for (let z = 1; z < 3; z++) cells.push(Number(id(x, y, z)));
  const view = lawTwo(4.2, cells), fluid = {};
  for (const c of [...cells, Number(id(10, 10, 2))]) fluid[c] = 1;
  const v = {...view, fluid, displayFieldPoolsV1: {gravityRasUnit: [0, -.6, -.8], pools: [{cells: cells.length, volumeMm3: cells.length, topCellRasMm: [3, 3, 2], freeSurfaceHeightMm: 4}]}};
  let requests = 0;
  const resources = new SurgicalFieldResources({liquid: () => ({request: () => requests++, dispose() {}})});
  const field = resources.update(v, 'c', false, undefined, floor);
  assert.equal(requests, 0, 'no liquid-body remesh under law 2');
  assert.equal(resources.pending, false);
  assert.ok(field.group.getObjectByName('field:level-liquid'));
  for (const name of ['field:pool', 'field:fluid', 'field:wet-coat']) assert.equal(field.group.getObjectByName(name), undefined, name);
  assert.equal(field.group.userData.fieldSummary.levelBodies.length, 2);
  // A body adopted at the declaration (level not yet solved) is drawn from its cells by the legacy path.
  const unsolved = {...v, stateId: 'adopted', fluidBodiesV2: {...v.fluidBodiesV2, bodies: v.fluidBodiesV2.bodies.map(b => ({...b, levelMm: null, settled: false, bloodInflowCells: []}))}};
  resources.update(unsolved, 'c', false, undefined, floor);
  assert.equal(requests, 1);
  assert.equal(resources.retained.group.getObjectByName('field:level-liquid'), undefined);
  resources.update(v, 'c', false, undefined, floor);
  assert.ok(resources.retained.group.getObjectByName('field:level-liquid'));
  // Without the record the same ledger takes the legacy path.
  const legacy = {...v, fluidBodiesV2: undefined, stateId: 'legacy'};
  resources.update(legacy, 'c', false, undefined, floor);
  assert.equal(requests, 1, 'queued behind the request in flight');
  assert.equal(resources.pending, true);
  assert.equal(resources.retained.group.getObjectByName('field:level-liquid'), undefined);
  resources.dispose();
});
