import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {SurgicalFieldResources, SurgicalWetting, fluidCaption, poolSurface} from './surgicalFieldOptics.ts';
import {liquidBodies} from './liquidBody.ts';
import {LevelLiquid, fluidBodiesV2, levelDomain, LEVEL_DOMAIN_MM} from './liquidLevel.ts';
import {liningGrid} from './wallLining.ts';
import {BrainShiftDisplay} from './brainShiftField.ts';
import {hydrostaticContactDepth, hydrostaticContactFrame} from './hydrostaticWetContact.ts';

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

test('deferred liquid bodies keep the drawn pool until replaced, drop intermediate states and drain to a full build', t => {
  const errors = t.mock.method(console, 'error', () => {});
  const {factory, requests} = deferredBackend();
  let notified = 0;
  const resources = new SurgicalFieldResources({liquid: factory, onAsync: () => notified++});
  const field = resources.update(poolView(0), 'c', false, undefined, floor);
  assert.equal(resources.pending, true, 'the first pool is pending');
  assert.equal(field.group.children.length, 0, 'the group is empty until the first pool is ready');
  assert.equal(field.group.userData.fieldSummary.liquidPending, true);
  assert.deepEqual(errors.mock.calls.map(call => call.arguments), [], 'an empty pending field must assemble without Three.js errors');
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

test('gravity-plane fill in a tilted affine preserves the recorded cell fraction', () => {
  const tilted = hydrostaticContactFrame(identity, [1 / Math.sqrt(3), 1 / Math.sqrt(3), 1 / Math.sqrt(3)]);
  // Below height 1/3 the liquid is a corner tetrahedron. Its complement is the same at the top.
  assert.ok(Math.abs(tilted.fillHeight(.0703125) - .25) < 1e-6);
  assert.ok(Math.abs(tilted.fillHeight(.9296875) - .75) < 1e-6);
  assert.equal(tilted.fillHeight(.5), .5);
  const axis = hydrostaticContactFrame(identity, [0, 0, 1]);
  const almostAxis = hydrostaticContactFrame(identity, [1e-12, 1e-12, 1]);
  assert.equal(axis.fillHeight(.7), almostAxis.fillHeight(.7));
  assert.equal(axis.packedHeight(1), 65535);
  assert.equal(axis.packedHeight(0), 0);
});

test('wetness needs a posed wall point reaching the lower part of an actual wet cell', () => {
  const frame = hydrostaticContactFrame(identity, [0, 0, 1]);
  const wetCell = [3, 4, 5];
  assert.ok(hydrostaticContactDepth(frame, [3.55, 4, 4.75], wetCell, .5) > .24);
  assert.equal(hydrostaticContactDepth(frame, [3.55, 4, 5.25], wetCell, .5), 0, 'above the in-cell level');
  assert.equal(hydrostaticContactDepth(frame, [4.272, 4, 4.75], wetCell, .7), 0, 'a 0.772 mm detached deposit');
  const stretch = [[2, 0, 0, 0], [0, 1, 0, 0], [0, 0, .5, 0], [0, 0, 0, 1]];
  const physical = hydrostaticContactFrame(stretch, [0, 0, 1]);
  assert.ok(hydrostaticContactDepth(physical, [3.55, 4, 4.75], wetCell, .5) > .12);
  assert.equal(hydrostaticContactDepth(physical, [3.57, 4, 4.75], wetCell, .5), 0, 'the collar is measured in RAS mm');
});

test('revision 3 labels the overall blood share without implying every deposit has the same composition', () => {
  const view = {...poolView(0), fluidLawModelV1: {revision: 3}};
  assert.equal(fluidCaption(view), 'Overall blood share unknown');
  view.fieldBloodFractionV1 = {stateId: view.stateId, fraction: .25};
  assert.equal(fluidCaption(view), '25.0% blood overall · fluid ledger');
  assert.equal(fluidCaption({...view, fluid: {}}), null);
});

test('opt-in wetting uses per-body colour and packed fill, and is restricted to a bound cut wall', () => {
  const resources = new SurgicalFieldResources();
  const cell = Number(id(3, 3, 4)), view = lawTwo(4.5, [cell]), backup = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const material = new THREE.MeshStandardMaterial();
  const unposedMaterial = new THREE.MeshStandardMaterial();
  unposedMaterial.userData.cavityWallFinish = true;
  const wetting = new SurgicalWetting();
  const cavityFloor = {triangles:[[[2.75,2.75,3.5,2.75,2.75,3.5,0,0,-1],
    [3.25,2.75,3.5,3.25,2.75,3.5,0,0,-1],[3,3.25,3.5,3,3.25,3.5,0,0,-1]]], destination:() => null};
  wetting.install(material);
  wetting.install(unposedMaterial);
  material.userData.cavityWallFinish = true;
  material.userData.cutWallPosition = true;
  const shader = {vertexShader: '#include <worldpos_vertex>', fragmentShader: '#include <roughnessmap_fragment>', uniforms: {}};
  const unposedShader = {...shader, uniforms: {}};
  material.onBeforeCompile(shader, null);
  unposedMaterial.onBeforeCompile(unposedShader, null);
  view.fluid[String(cell)] = .73;
  view.cutBoundaryTransportV1 = {schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'liq'};
  let preference = null;
  Object.defineProperty(globalThis, 'localStorage', {configurable: true, value: {getItem: key => key === 'rl.hydrostaticWetContact' ? preference : null}});
  try {
    const original = resources.update(view, 'c', false, undefined, cavityFloor);
    assert.equal(original.contact, undefined);
    assert.equal(original.texture.minFilter, THREE.LinearFilter);
    assert.ok(original.group.getObjectByName('field:wet-coat'));
    preference = 'on';
    const contact = resources.update(view, 'c', false, undefined, cavityFloor);
    assert.ok(contact.contact);
    assert.equal(contact.contactStateId,view.stateId);
    assert.equal(contact.group.getObjectByName('field:wet-coat'), undefined);
    assert.equal(contact.texture.minFilter, THREE.NearestFilter);
    const {data, width, height} = contact.texture.image;
    const [i,j,k] = [3,3,4].map((v,a) => v-contact.origin.getComponent(a));
    const t = ((i*height+j)*width+k)*4;
    const code = contact.contact.packedHeight(.73);
    assert.deepEqual([...data.slice(t,t+4)], [code>>>8, code&255, Math.round(.14*255), 255]);
    assert.ok(data.slice(t-4,t).every(value => value === 0), 'the neighbouring dry cell holds no pigment');
    wetting.update(contact, true);
    assert.equal(shader.uniforms.uWetContactMode.value, true);
    assert.match(shader.fragmentShader, /texelFetch\(uWetDensity/);
    assert.doesNotMatch(unposedShader.fragmentShader, /wetWallContact/);
    wetting.update(contact, true, false);
    assert.equal(shader.uniforms.uWetVisible.value, false, 'pending cut geometry cannot receive current wetness');
    const changed = structuredClone(view);
    changed.fluidBodiesV2.bodies[0].bloodShare = .61;
    const reMixed = resources.update(changed, 'c', false, undefined, floor);
    assert.deepEqual([...reMixed.texture.image.data.slice(t,t+4)], [code>>>8, code&255, Math.round(.61*255), 255]);
    const moved = {...changed, stateId:'updated-field-volume',fluid:{[cell]: .729}};
    const updated = resources.update(moved, 'c', false, undefined, floor);
    const updatedCode = updated.contact.packedHeight(.729);
    assert.equal(updated.contactStateId,moved.stateId);
    assert.deepEqual([...updated.texture.image.data.slice(t,t+4)], [updatedCode>>>8, updatedCode&255, Math.round(.61*255), 255]);
    const unbound = resources.update({...view, cutBoundaryTransportV1: {...view.cutBoundaryTransportV1, sceneId: 'other'}}, 'c', false, undefined, floor);
    assert.equal(unbound.contact, undefined);
    assert.equal(unbound.texture.minFilter, THREE.LinearFilter);
    wetting.update(unbound, true);
    assert.equal(shader.uniforms.uWetContactMode.value, false);
    preference = null;
    const transient = resources.update({...view,fluidLawModelV1:{revision:3}}, 'c', false, undefined, cavityFloor);
    assert.ok(transient.contact, 'the opt-in transient law selects wet contact for its bound cut by default');
    assert.equal(transient.group.getObjectByName('field:wet-coat'), undefined);
  } finally {
    resources.dispose();
    material.dispose();
    unposedMaterial.dispose();
    if (backup) Object.defineProperty(globalThis, 'localStorage', backup);
    else delete globalThis.localStorage;
  }
});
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
  // Body 4 holds 0.4 mm3: a few drops wet the wall (a film), they show no level.
  assert.equal(surfaces.length, 1);
  assert.deepEqual(level.filmCells, [Number(id(10, 10, 2))]);
  assert.deepEqual(level.inflowCells, [cells[0]]);
  assert.equal(level.stats.find(b => b.id === 4).drawn, 'film');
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
  // A new cell set: the mask and that body's quad are rebuilt, under the same material (its shader program stays linked).
  let disposed = 0;
  const kept = mesh.material;
  kept.addEventListener('dispose', () => disposed++);
  level.update(lawTwo(5.7, cells.slice(4)), fluidBodiesV2(lawTwo(5.7, cells.slice(4))), null);
  assert.equal(level.remeshed, true);
  assert.equal(level.covered.size, cells.length - 4 + 1);
  const rebuilt = level.group.children.find(o => o.name === 'field:level-surface');
  assert.equal(rebuilt.material, kept);
  assert.notEqual(kept.uniforms.uMask.value, mask);
  // A pool that dries and comes back takes it too, with the position and mask a first build gives.
  level.update(lawTwo(5.7, []), fluidBodiesV2(lawTwo(5.7, [])), null);
  assert.equal(level.drawn, false);
  level.update(lawTwo(4.2, cells), fluidBodiesV2(lawTwo(4.2, cells)), null);
  const again = level.group.children.find(o => o.name === 'field:level-surface'), first = new LevelLiquid();
  first.update(view, record, null);
  const fresh = first.group.children.find(o => o.name === 'field:level-surface');
  assert.equal(again.material, kept);
  assert.equal(disposed, 0);
  assert.deepEqual(again.geometry.getAttribute('position').array, fresh.geometry.getAttribute('position').array);
  for (const name of ['uShift', 'uSubShift', 'uShare', 'uMaskOrigin', 'uMaskSize']) assert.deepEqual(kept.uniforms[name].value, fresh.material.uniforms[name].value, name);
  assert.deepEqual(kept.uniforms.uMask.value.image.data, fresh.material.uniforms.uMask.value.image.data);
  first.dispose();
  level.dispose();
  assert.equal(disposed, 1);
  assert.equal(level.group.children.length, 0);
});

test('liquid above the level of a full but unsettled body is a wall film, so blood running down to a pool shows', () => {
  const pool = [], stream = [];
  for (let x = 3; x < 7; x++) for (let y = 3; y < 7; y++) for (let z = 1; z < 3; z++) pool.push(Number(id(x, y, z)));
  for (let z = 3; z < 9; z++) stream.push(Number(id(3, 3, z)));
  const cells = [...pool, ...stream], view = lawTwo(5.9, cells), [body] = view.fluidBodiesV2.bodies, level = new LevelLiquid();
  // Physical height up . (A p + t) of each cell centre, against the level.
  const [, ny, nz] = shape, above = cells.filter(c => .6 * (Math.floor(c / (ny * nz)) - 5) + .8 * (c % nz + 2) > 5.9);
  assert.ok(above.length && above.length < cells.length && above.includes(stream.at(-1)));
  level.update(view, fluidBodiesV2(view), null);
  assert.deepEqual(level.filmCells, [Number(id(10, 10, 2))], 'a settled body has no film');
  body.settled = false;
  level.update(view, fluidBodiesV2(view), null);
  assert.equal(level.stats.find(b => b.id === 1).drawn, 'level', 'the pool keeps its surface');
  assert.deepEqual(level.filmCells, [...above, Number(id(10, 10, 2))]);
  level.dispose();
});

test('liquid samples the displayed wall shift without moving the engine level', () => {
  const cells = [];
  for (let x = 3; x < 7; x++) for (let y = 3; y < 7; y++) cells.push(Number(id(x, y, 2)));
  const view = lawTwo(4.2, cells), level = new LevelLiquid();
  level.update(view, fluidBodiesV2(view), null);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(), wall = new THREE.Mesh();
  const shifted = new BrainShiftDisplay(), clip = new THREE.Data3DTexture();
  shifted.uniforms.uShiftOn.value = true;
  shifted.installMesh(wall);
  wall.name = 'source-cavity-wall';
  wall.userData.cavityClip = {uCavityOn: {value: true}, uCavity: {value: clip},
    uCavityOrigin: {value: new THREE.Vector3()}, uCavityStep: {value: .25}, uCavityLevel: {value: .5}};
  scene.add(wall, level.group);
  scene.updateMatrixWorld(true);
  for (const mesh of level.group.children) {
    const {uniforms} = mesh.material, height = uniforms.uShift.value;
    mesh.onBeforeRender(null, scene, camera);
    assert.equal(uniforms.uShiftOn, shifted.uniforms.uShiftOn);
    assert.equal(uniforms.uCavity.value, clip);
    assert.equal(uniforms.uShift.value, height);
  }
  wall.removeFromParent();
  for (const mesh of level.group.children) {
    mesh.onBeforeRender(null, scene, camera);
    assert.equal(mesh.material.uniforms.uShiftOn.value, false);
    assert.equal(mesh.material.uniforms.uCavityOn.value, false);
  }
  shifted.dispose();
  clip.dispose();
  wall.geometry.dispose();
  wall.material.dispose();
  wall.customDepthMaterial.dispose();
  level.dispose();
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

test('a wall film is tinted by its own body\'s blood when the world records no whole-case share', () => {
  const cells = []; for (let x = 3; x < 7; x++) for (let y = 3; y < 7; y++) for (let z = 1; z < 3; z++) cells.push(Number(id(x, y, z)));
  const blood = Number(id(10, 10, 2)), saline = Number(id(10, 4, 2)), view = lawTwo(4.2, cells);
  const drop = (at, cell, bloodShare) => ({id: at, cells: [cell], volumeMm3: .4, bloodShare, levelMm: 3.1, subLevelMm: null, bloodInflowCells: []});
  const v = {...view, fluid: Object.fromEntries([...cells, blood, saline].map(c => [c, .4])),
    fluidBodiesV2: {...view.fluidBodiesV2, bodies: [view.fluidBodiesV2.bodies[0], drop(4, blood, 1), drop(5, saline, 0)]}};
  const resources = new SurgicalFieldResources({liquid: () => ({request: () => {}, dispose() {}})});
  const films = state => {
    const field = resources.update(state, 'c', false, undefined, floor), {data, width, height} = field.texture.image;
    return {look: field.films, at: cell => {
      const [x, y, z] = [Math.floor(cell / 140), Math.floor(cell / 10) % 14, cell % 10].map((n, a) => n - field.origin.getComponent(a));
      return Array.from(data.slice(((x * height + y) * width + z) * 4 + 2, ((x * height + y) * width + z) * 4 + 4));
    }};
  };
  const native = films(v);
  assert.ok(native.look.backscatter.x > .1 && native.look.transmittance.y < .01, 'the film colour is whole blood');
  assert.deepEqual(native.at(blood), [102, 102], 'the blood drop takes all of it');
  assert.deepEqual(native.at(saline), [102, 0], 'the saline drop stays clear');
  // With a recorded whole-case share every film is that one mixture, as before.
  const mixed = films({...v, stateId: 'mixed', fluid: {...v.fluid, [blood]: .5}, fieldBloodFractionV1: {stateId: 'mixed', fraction: 0}});
  assert.deepEqual(mixed.at(saline), [102, 102]);
  assert.equal(mixed.look.backscatter.x, 0);
  resources.dispose();
});

test('a level body\'s domain reaches past its cells to the drawn wall with rounded edges, and finds the lower basin', () => {
  const sh = [20, 20, 20], cell = (i, j, k) => (i * 20 + j) * 20 + k, cells = [];
  // A lake (k 8-9) and, not face-connected to it, a lower basin (k 2-3) that it spills into.
  for (let i = 5; i < 12; i++) for (let j = 5; j < 12; j++) for (const k of [8, 9]) cells.push(cell(i, j, k));
  for (let i = 5; i < 8; i++) for (let j = 5; j < 8; j++) for (const k of [2, 3]) cells.push(cell(i, j, k));
  const d = levelDomain(cells, [], sh, (i, j, k) => k, 3.2);
  assert.equal(d.lower, 18, 'the 18 basin cells, not reached from the lake above the lower level');
  const at = (p, ch = 0) => { const s = p.map((v, a) => Math.round((v - d.origin[a]) / .5)); return d.data[4 * ((s[0] * d.size[1] + s[1]) * d.size[2] + s[2]) + ch] / 255; };
  assert.ok(at([8.25, 8.25, 8.25]) > .99, 'inside the lake');
  assert.ok(at([5.25, 8.25, 8.25]) > .5, 'at the cells\' face');
  assert.ok(at([4.5 - LEVEL_DOMAIN_MM + .25, 8.25, 8.25]) > .4, 'reaches the dilated face');
  assert.ok(at([4.5 - LEVEL_DOMAIN_MM - 1.25, 8.25, 8.25]) < .05, 'and not beyond the filter');
  // A corner of the dilated set is rounded: on the diagonal it is below the face value.
  assert.ok(at([4.5 - LEVEL_DOMAIN_MM + .25, 4.5 - LEVEL_DOMAIN_MM + .25, 8.25]) < at([4.5 - LEVEL_DOMAIN_MM + .25, 8.25, 8.25]));
  assert.ok(at([6.25, 6.25, 2.25], 2) > .9 && at([10.25, 10.25, 8.25], 2) < .1, 'B marks the lower basin only');
});

test('a retained dressing is a sheet over its recorded footprint; retrieved ones cover nothing', () => {
  const sh = [10, 10, 10], cell = (i, j, k) => (i * 10 + j) * 10 + k;
  const footprint = [cell(4, 4, 4), cell(4, 5, 4), cell(5, 4, 4), cell(5, 5, 4)];
  const view = objects => ({scene: {sceneId: 's', shape: sh}, operativeExposureV1: {objects}});
  assert.equal(liningGrid(view([{kind: 'hemostat', body: 'field', status: 'retrieved', coveredCells: footprint}])), null);
  const grid = liningGrid(view([{kind: 'hemostat', body: 'field', status: 'intended-retained', coveredCells: footprint},
    {kind: 'cottonoid', body: 'field', status: 'placed', coveredCells: [cell(7, 7, 7)]}]));
  const at = (p, ch) => grid.data[4 * (((p[0] - grid.origin[0]) * grid.size[1] + p[1] - grid.origin[1]) * grid.size[2] + p[2] - grid.origin[2]) + ch] / 255;
  assert.ok(at([4, 4, 4], 0) > .5 && at([5, 5, 4], 0) > .5, 'the lining covers its cells');
  assert.ok(at([4, 4, 7], 0) < .2, 'and not three cells away');
  assert.ok(at([7, 7, 7], 1) > .5 && at([7, 7, 7], 0) === 0, 'the patty is its own channel');
});

test('native wet coats keep the shader and geometry across floor changes and release on clear', () => {
  const resources = new SurgicalFieldResources();
  const view = {...poolView(1),nativeWorldV1:{},displayFieldPoolsV1:{gravityRasUnit:[0,0,-1],pools:[]}};
  const draw = x => {
    const floor = {triangles:[[[x,4,.5,4,4,.5,0,0,-1],[5,4,.5,5,4,.5,0,0,-1],[4,5,.5,4,5,.5,0,0,-1]]],destination:()=>null};
    return resources.update({...view,stateId:String(x)},'c',false,undefined,floor).group.getObjectByName('field:wet-coat');
  };
  const first = draw(4);
  let releases=0,disposed=0;
  first.material.addEventListener('dispose',()=>releases++);
  first.geometry.addEventListener('dispose',()=>disposed++);
  const before=first.geometry.attributes.position.array.slice();
  const next = draw(4.2);
  assert.equal(next.material,first.material);
  assert.equal(next.geometry,first.geometry);
  assert.notDeepEqual(next.geometry.attributes.position.array,before);
  assert.equal(disposed,0);
  assert.equal(releases,0);
  resources.clear();
  resources.dispose();
  assert.equal(disposed,1);
  assert.equal(releases,1);
});

test('a receding wet coat shrinks the draw buffer and releases it when the ledger dries',()=>{
  const resources=new SurgicalFieldResources();
  const view={...poolView(1),nativeWorldV1:{},displayFieldPoolsV1:{gravityRasUnit:[0,0,-1],pools:[]}};
  const tri=[[4,4,.5,4,4,.5,0,0,-1],[5,4,.5,5,4,.5,0,0,-1],[4,5,.5,4,5,.5,0,0,-1]];
  const draw=(n,v=view)=>resources.update({...v,stateId:String(n)},'c',false,undefined,
    {triangles:Array(n).fill(tri),destination:()=>null})?.group.getObjectByName('field:wet-coat');
  const large=draw(24);
  let disposed=0;
  large.geometry.addEventListener('dispose',()=>disposed++);
  const small=draw(1);
  assert.equal(disposed,1);
  assert.equal(small.material,large.material);
  assert.equal(small.geometry.attributes.position.count,3);
  small.geometry.addEventListener('dispose',()=>disposed++);
  assert.equal(draw(0,{...view,fluid:{}}),undefined);
  assert.equal(disposed,2);
  resources.dispose();
});

test('native level admission follows the body record independently of pose and resets',()=>{
  const resources=new SurgicalFieldResources();
  const view={...lawTwo(4,[Number(id(3,4,5))]),nativeWorldV1:{},episodeDisplay:{episodeId:'e'}};
  resources.update(view);
  const posed=resources.update({...view,stateId:'pose',deformation:{128:[0,0,.2]}});
  assert.equal(resources.work.levelUpdates,1);
  assert.equal(posed.group.userData.fieldSummary.stateId,'pose');
  resources.update({...view,fluidBodiesV2:{...view.fluidBodiesV2}});
  assert.equal(resources.work.levelUpdates,2);
  resources.clear();
  resources.update(view);
  assert.equal(resources.work.levelUpdates,3);
  resources.dispose();
});

const wetCell=Number(id(4,4,1));
function nativeWetView(amount){
  const view=lawTwo(4,[wetCell]);
  view.nativeWorldV1={};
  view.episodeDisplay={episodeId:'wet'};
  view.fluid={[wetCell]:amount};
  view.fluidBodiesV2.bodies=[{...view.fluidBodiesV2.bodies[0],volumeMm3:.5}];
  return view;
}
function posedWetFloor(x){
  return {triangles:[[[x,4,.5,4,4,.5,0,0,-1],[5,4,.5,5,4,.5,0,0,-1],[4,5,.5,4,5,.5,0,0,-1]]],destination:()=>null};
}
function wetResources(reference=false){
  const name='RESECTIONLAB_REFERENCE_PATHS',prior=process.env[name];
  if(reference)process.env[name]='native-wet-texture';
  else delete process.env[name];
  try{return new SurgicalFieldResources();}
  finally{if(prior===undefined)delete process.env[name];else process.env[name]=prior;}
}
function wetImage(field){
  const {data,width,height,depth}=field.texture.image;
  return {data,width,height,depth,origin:field.origin.toArray(),format:field.texture.format,filter:field.texture.minFilter};
}

test('a native posed floor updates the coat while retaining the exact wet texture',()=>{
  const view=nativeWetView(.5),resources=wetResources(),reference=wetResources(true);
  try{
    const first=posedWetFloor(4);
    const start=resources.update(view,'c',false,undefined,first);
    const refStart=reference.update(view,'c',false,undefined,first);
    const before=start.group.getObjectByName('field:wet-coat').geometry.attributes.position.array.slice();
    const posed={...view,stateId:'pose',fluid:{...view.fluid}},next=posedWetFloor(4.2);
    const actual=resources.update(posed,'c',false,undefined,next),expected=reference.update(posed,'c',false,undefined,next);
    assert.equal(actual.texture,start.texture);
    assert.notEqual(expected.texture,refStart.texture);
    assert.deepEqual(wetImage(actual),wetImage(expected));
    assert.notDeepEqual(actual.group.getObjectByName('field:wet-coat').geometry.attributes.position.array,before);
    assert.equal(resources.work.coatBuilds,2);
    assert.equal(resources.work.wetTextureBuilds,1);
    assert.equal(resources.work.wetTextureReuses,1);
    assert.equal(reference.work.wetTextureBuilds,2);
  }finally{resources.dispose();reference.dispose();}
});

test('unchanged texture ownership follows the source field through intervening subthreshold updates',()=>{
  const view=nativeWetView(.4998),resources=wetResources(),reference=wetResources(true);
  let ground=posedWetFloor(4);
  const draw=(v,source='c')=>{
    const actual=resources.update(v,source,false,undefined,ground),expected=reference.update(v,source,false,undefined,ground);
    assert.deepEqual(wetImage(actual),wetImage(expected));
    return actual.texture;
  };
  try{
    const initial=draw(view);
    const tiny={...view,fluid:{[wetCell]:.5002}};
    assert.equal(draw(tiny),initial,'a subthreshold update with the same floor keeps the old texture');
    ground=posedWetFloor(4.1);
    const refreshed=draw(tiny);
    assert.notEqual(refreshed,initial);
    const centre=4*13; // Middle texel of the one-cell box with one dry cell on either side.
    assert.equal(initial.image.data[centre],127);
    assert.equal(refreshed.image.data[centre],128);
    assert.equal(refreshed.image.data[centre+1],255);

    const noInflow={...tiny,fluidBodiesV2:{...tiny.fluidBodiesV2,
      bodies:tiny.fluidBodiesV2.bodies.map(body=>({...body,bloodInflowCells:[]}))}};
    assert.equal(draw(noInflow),refreshed,'the level was updated, but its prior texture was left in place');
    ground=posedWetFloor(4.2);
    const freshRecord=draw(noInflow);
    assert.notEqual(freshRecord,refreshed);
    assert.equal(freshRecord.image.data[centre+1],0);

    const newEpisode={...noInflow,episodeDisplay:{episodeId:'wet-reset'}};
    ground=posedWetFloor(4.3);
    const fromReset=draw(newEpisode);
    assert.notEqual(fromReset,freshRecord);
    ground=posedWetFloor(4.4);
    assert.notEqual(draw(newEpisode,'another-source'),fromReset);
  }finally{resources.dispose();reference.dispose();}
});

test('native wet texture respects contact mode and releases its binding on clear and disposal',()=>{
  const view={...nativeWetView(.73),fluidLawModelV1:{revision:3},
    cutBoundaryTransportV1:{schema:'resectionlab.cut-boundary-transport.v1',sceneId:'liq'}};
  const resources=wetResources(),reference=wetResources(true);
  const draw=(v,x)=>{
    const ground=posedWetFloor(x);
    const actual=resources.update(v,'c',false,undefined,ground),expected=reference.update(v,'c',false,undefined,ground);
    assert.deepEqual(wetImage(actual),wetImage(expected));
    return actual;
  };
  try{
    const first=draw(view,4);
    assert.equal(first.texture.minFilter,THREE.NearestFilter);
    let released=0;
    first.texture.addEventListener('dispose',()=>released++);
    const posed=draw({...view,stateId:'contact-pose'},4.1);
    assert.equal(posed.texture,first.texture);
    assert.equal(posed.contactStateId,'contact-pose');
    assert.equal(released,0);

    const unbound={...view,cutBoundaryTransportV1:undefined};
    const ordinary=draw(unbound,4.2);
    assert.equal(ordinary.texture.minFilter,THREE.LinearFilter);
    assert.notEqual(ordinary.texture,first.texture);
    assert.equal(released,1);
    ordinary.texture.addEventListener('dispose',()=>released++);
    resources.clear();
    assert.equal(released,2);
    const restored=draw(unbound,4.3);
    assert.notEqual(restored.texture,ordinary.texture);
    restored.texture.addEventListener('dispose',()=>released++);
    resources.dispose();
    assert.equal(released,3);
  }finally{resources.dispose();reference.dispose();}
});
