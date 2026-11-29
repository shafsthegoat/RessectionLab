import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {sourceCenter} from './exposureAnatomy.ts';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import {operativeSurfaceStyle} from './operativeMaterial.ts';
import {BrainShiftDisplay, sampleBrainShiftGrid} from './brainShiftField.ts';
import {transformPoint} from './coordinates.ts';

const shape = [14, 14, 14];
const affine = [[0, -1, 0, 30], [1, 0, 0, -20], [0, 0, 1, 10], [0, 0, 0, 1]];
const index = (x, y, z) => (x * shape[1] + y) * shape[2] + z;
const centre = cell => sourceCenter(cell, shape, affine);
const layers = [
  {name: 'Cerebral cortex', displayKind: 'grayMatter'},
  {name: 'Cerebral white matter', displayKind: 'whiteMatter'},
  {name: 'Tumour rim', displayKind: 'tumor'},
];
const regions = layers.map((layer, i) => ({id: i + 1, name: layer.name, material: i === 2 ? 'tumor' : 'soft_tissue'}));
const ordinary = {operativeView: 'surgeon', microscope: {tissueStyle: 'illustrative'}};
const plane = (z) => {
  const cells = [];
  for (let x = 1; x <= 12; x++) for (let y = 2; y <= 11; y++) cells.push(index(x, y, z));
  return cells;
};
const cut = Array.from({length: 7}, (_, i) => plane(i + 5)).flat();

function fixture() {
  const owner = new Uint16Array(shape[0] * shape[1] * shape[2]);
  for (let x = 0; x < shape[0]; x++) for (let y = 0; y < shape[1]; y++) for (let z = 0; z <= 11; z++)
    owner[index(x, y, z)] = z === 3 ? 2 : x < 5 ? 1 : x < 9 ? 2 : 3;
  const asset = {assetName: 'open-cavity-fixture', grid: {shape, affine}, surfaces: new Map(), outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], (layer, kind, role) => {
    assert.equal(role, 'cavity');
    assert.equal(kind, layers.find(item => item.name === layer)?.displayKind);
    return new THREE.MeshStandardMaterial({color: operativeSurfaceStyle(kind, ordinary).color, side: THREE.DoubleSide});
  });
  const update = (change = {}, boundOwner = owner) => {
    scene.setOwner(boundOwner ?? undefined, regions);
    scene.update({scene: {shape, affine, regions}, moved: [], removed: cut, ...change});
    scene.group.updateMatrixWorld(true);
  };
  const hits = (x, y, z = 13) => {
    const ray = new THREE.Raycaster(new THREE.Vector3(...transformPoint(affine, [x, y, z])), new THREE.Vector3(0, 0, -1));
    return ray.intersectObjects(scene.picks, false);
  };
  const pick = (...point) => hits(...point).map(hit => scene.resolve(hit, centre)).find(Boolean) ?? null;
  return {scene, update, pick, hits};
}

test('cavity faces use the surviving gray, white and rim owners, with ordinary rim colour neutralized', () => {
  const {scene, update, pick} = fixture();
  update();
  const materials = new Map(scene.cavityMeshes.map(mesh => [mesh.userData.compartment, mesh.material.color.getHex()]));
  assert.deepEqual([...materials.keys()], layers.map(layer => layer.name));
  assert.equal(materials.get('Cerebral cortex'), materials.get('Tumour rim'));
  assert.notEqual(materials.get('Cerebral cortex'), materials.get('Cerebral white matter'));
  assert.ok(scene.summary().cavityTriangles > 0);
  assert.equal(scene.scenarioSurfaces().size, 0);
  for (const [x, layer] of [[3, layers[0].name], [5, layers[1].name], [10, layers[2].name]]) {
    const cell = index(x, 7, 4);
    assert.deepEqual(pick(x, 7), {cell, point: centre(cell), layer});
  }
  scene.appearance(layer => layer !== 'Tumour rim', () => {}, false, []);
  assert.equal(pick(10, 7), null);
  assert.equal(pick(5, 7)?.layer, layers[1].name);
  scene.dispose();
});

test('cavity lighting follows the wound face while both sides resolve the same retained cell', () => {
  const {scene, update} = fixture();
  const removed = [];
  for (let x = 5; x <= 8; x++) for (let y = 5; y <= 8; y++) for (let z = 5; z <= 8; z++)
    removed.push(index(x, y, z));
  update({removed});
  const meshes = scene.cavityMeshes;

  let triangles = 0;
  for (const mesh of meshes) {
    const geometry = mesh.geometry, position = geometry.getAttribute('position');
    const normal = geometry.getAttribute('normal'), indices = geometry.getIndex();
    const ownerNormals = mesh.userData.cavityOwnerNormals;
    const vector = (attribute, i) => new THREE.Vector3().fromBufferAttribute(attribute, i);
    for (let i = 0; i < indices.count; i += 3) {
      const [a, b, c] = [indices.getX(i), indices.getX(i + 1), indices.getX(i + 2)];
      const winding = THREE.Triangle.getNormal(vector(position, a), vector(position, b), vector(position, c), new THREE.Vector3());
      const lit = vector(normal, a).add(vector(normal, b)).add(vector(normal, c));
      assert.ok(winding.dot(lit) > 0, 'lighting normals face into the cavity');
      const retained = vector(ownerNormals, a).add(vector(ownerNormals, b)).add(vector(ownerNormals, c));
      assert.ok(winding.dot(retained) < 0);
      triangles++;
    }
  }
  assert.equal(triangles, 588);

  const ray = (z, direction) => new THREE.Raycaster(
    new THREE.Vector3(...transformPoint(affine, [6.2, 6.3, z])), new THREE.Vector3(0, 0, direction), 0, 1.5,
  ).intersectObjects(meshes, false)[0];
  const doCheck = (hit, expectedNormal) => {
    const cell = index(6, 6, 4);
    assert.ok(hit?.face?.normal.z > 0.99);
    assert.ok(hit.normal.z * expectedNormal > 0.99);
    assert.deepEqual(scene.resolve(hit, centre), {cell, point: centre(cell), layer: layers[1].name});
  };
  for (const mesh of meshes) mesh.material.side = THREE.FrontSide;
  doCheck(ray(5.25, -1), 1);
  assert.equal(ray(3.75, 1), undefined);
  for (const mesh of meshes) mesh.material.side = THREE.BackSide;
  assert.equal(ray(5.25, -1), undefined);
  doCheck(ray(3.75, 1), -1);
  scene.dispose();
});

test('a pial face is removed only with direct removed owners and complete accepted vacancy', () => {
  const centers = [2, 5, 8, 11];
  const support = centers.map(x => index(x, 2, 4));
  const positions = centers.flatMap((x, i) => [[x - .2, 1.8, 4.2], [x + (i === 3 ? .6 : .2), 1.8, 4.2], [x, 2.2, 4.2]])
    .flatMap(p => transformPoint(affine, p));
  const triangles = Uint32Array.from({length: 12}, (_, i) => i);
  const ownerCells = Int32Array.from(support.flatMap((cell, i) => [cell, cell, i === 2 ? -1 : cell]));
  const pial = {name: 'pial', layers: [layers[0].name], body: null, positions: Float32Array.from(positions),
    normals: Float32Array.from({length: 36}, (_, i) => i % 3 === 2 ? 1 : 0), triangles, ownerCells,
    cells: Int32Array.from(support.flatMap(cell => [cell, cell, cell]))};
  const asset = {assetName: 'pial-vacancy-fixture', grid: {shape, affine}, surfaces: new Map([['pial', pial]]),
    outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1],
    () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
  const owner = new Uint16Array(shape[0] * shape[1] * shape[2]).fill(1);
  scene.setOwner(owner, regions);
  const packet = {schema: 'resectionlab.pial-vacancy.v1', stateId: 'after', sceneId: 'pial',
    low: [0, 2, 4], shape: [12, 1, 1], vacantBitsLE: btoa(String.fromCharCode(0xdf, 0x0f))};
  const view = {stateId: 'after', scene: {sceneId: 'pial', shape, affine, regions},
    removed: support, moved: [], pialVacancyV1: packet};
  scene.update(view);
  scene.group.updateMatrixWorld(true);
  const mesh = scene.pialSourceMesh, geometry = mesh.geometry, indexBuffer = geometry.getIndex();
  const hit = x => new THREE.Raycaster(new THREE.Vector3(...transformPoint(affine, [x, 2, 10])), new THREE.Vector3(0, 0, -1))
    .intersectObject(mesh, false).length;
  assert.deepEqual(centers.map(hit), [1, 1, 1, 1]);
  scene.syncPialVacancy(view);
  // The second face covers occupied current tissue, the third has one fallback
  // binding, and part of the fourth's footprint lies outside the attested box.
  assert.deepEqual(centers.map(hit), [0, 1, 1, 1]);
  assert.deepEqual(Array.from(indexBuffer.array.slice(0, geometry.drawRange.count)), [3, 4, 5, 6, 7, 8, 9, 10, 11]);
  assert.ok(mesh.castShadow && mesh.receiveShadow);
  scene.syncPialVacancy({...view, stateId: 'stale'});
  assert.deepEqual(centers.map(hit), [1, 1, 1, 1]);
  scene.syncPialVacancy(view);
  scene.syncPialVacancy({...view,pialVacancyV1:{...packet,vacantBitsLE:'bad!'}});
  assert.deepEqual(centers.map(hit), [1, 1, 1, 1]);
  scene.syncPialVacancy(view);
  const intact = {...view, stateId: 'before', removed: [], pialVacancyV1: undefined};
  scene.update(intact);
  scene.syncPialVacancy(intact);
  assert.equal(geometry.getIndex(), indexBuffer);
  assert.deepEqual(indexBuffer.array, triangles);
  assert.equal(geometry.drawRange.count, Infinity);
  assert.deepEqual(centers.map(hit), [1, 1, 1, 1]);
  scene.dispose();
});

test('accepted transport changes cavity picking at the same removal boundary and rejects ambiguous owners', () => {
  const {scene, update, pick} = fixture();
  update();
  const old = scene.cavityMeshes[0];
  let geometryDisposed = false, materialDisposed = false;
  old.geometry.addEventListener('dispose', () => { geometryDisposed = true; });
  old.material.addEventListener('dispose', () => { materialDisposed = true; });
  const floor = plane(4), lifted = plane(12);
  const vacated = floor.map((cell, i) => [cell, lifted[i]]);
  update({moved: vacated});
  assert.ok(geometryDisposed && materialDisposed);
  assert.equal(pick(3, 7, 10), null);

  const arriving = plane(3).map((cell, i) => [cell, floor[i]]);
  update({moved: [...vacated, ...arriving]});
  const source = index(3, 7, 3), destination = index(3, 7, 4);
  assert.deepEqual(pick(3, 7, 10), {cell: source, point: centre(destination), layer: layers[1].name});
  update({moved: [...vacated, ...arriving, [index(3, 7, 2), destination]]});
  assert.equal(pick(3, 7, 10), null);
  scene.dispose();
});

test('an open boundary has no guessed wall and a pending CUSA fraction remains display-only', () => {
  const {scene, update, pick} = fixture();
  update({}, null);
  assert.ok(scene.cavity.removed([3, 7, 7]));
  assert.equal(scene.cavityMeshes.length, 0);
  assert.equal(pick(3, 7), null);

  const cells = plane(11);
  update({removed: [], cusaProgressV1: {cells, fraction: cells.map(() => 0.8)}});
  assert.ok(scene.summary().cavityTriangles > 0);
  assert.equal(pick(3, 7)?.layer, layers[0].name);
  assert.ok(pick(3, 7).cell >= 0);
  update({removed: [], cusaProgressV1: {cells, fraction: cells.map(() => 0.1)}});
  assert.equal(scene.summary().cavityTriangles, 0);
  assert.equal(pick(3, 7), null);
  scene.dispose();
});

test('cavity picking samples the encoded display field with the shader texture axis order', () => {
  const data = new Uint8Array(32);
  for (let x = 0; x < 2; x++) for (let y = 0; y < 2; y++) for (let z = 0; z < 2; z++)
    data.set([255 * x, 255 * y, 255 * z, 255], 4 * (4 * x + 2 * y + z));
  const grid = {data, size: [2, 2, 2], origin: [2, -3, 4], step: 2, scale: 5, maxMm: 5};
  const displacement = new THREE.Vector3();
  assert.deepEqual(sampleBrainShiftGrid(grid, new THREE.Vector3(2.5, -2, 5.5), displacement).toArray(), [-2.5, 0, 2.5]);
  assert.deepEqual(sampleBrainShiftGrid(grid, new THREE.Vector3(0, -1, 20), displacement).toArray(), [-5, 5, 5]);
});

test('rays follow the shifted cavity wall and resolve ownership on the original face', () => {
  const {scene, update, pick, hits} = fixture();
  update();
  const graySource = index(3, 7, 4);
  assert.equal(pick(3, 7)?.cell, graySource);
  assert.equal(pick(-0.6, 7), null);
  assert.equal(pick(10, 7)?.layer, layers[2].name);
  const mesh = scene.cavityMeshes[0], original = mesh.geometry;
  const display = new BrainShiftDisplay();
  const peak = 5;
  const shift = {
    started: true, currentPeakMm: peak, declaration: {lateralDecayMm: 8},
    state: {gravityRasUnit: [0, -1, 0]},
    resolved: {openingCenterRasMm: centre(index(6, 7, 5)), openingInwardRas: [0, 0, 1], openingRadiusMm: 45, depthHalfLengthMm: 10},
    display: {surfaceDepthMm: 20, cellMm: 1}, latticeSamples: [],
  };
  for (const x of [0, 4, 8, 12]) for (const y of [3, 7, 11]) for (const z of [1, 5, 9])
    shift.latticeSamples.push({positionRasMm: centre(index(x, y, z)), displacementMm: [0, -peak * (0.65 + 0.025 * x), 0]});
  assert.ok(display.update(shift, affine));
  scene.syncCavityShift(display);
  const [visible] = hits(-0.6, 7);
  assert.ok(visible?.face && visible.barycoord && visible.point.y < -20);
  assert.deepEqual(scene.resolve(visible, centre), {cell: graySource, point: centre(graySource), layer: layers[0].name});
  const shiftedOwner = pick(3, 7);
  assert.equal(shiftedOwner?.layer, layers[1].name);
  assert.equal(pick(10, 7), null);
  assert.equal(mesh.geometry, original);
  scene.appearance(layer => layer !== 'Cerebral cortex', () => {}, false, []);
  assert.equal(pick(-0.6, 7), null);

  scene.appearance(() => true, () => {}, false, []);
  const halfShift = {...shift, currentPeakMm: peak / 2, latticeSamples: shift.latticeSamples.map(sample => ({
    ...sample, displacementMm: sample.displacementMm.map(value => value / 2),
  }))};
  assert.ok(display.update(halfShift, affine));
  scene.syncCavityShift(display);
  assert.ok(pick(3, 7)?.point[1] < shiftedOwner.point[1]);

  assert.equal(display.update({...shift, currentPeakMm: 0}, affine), false);
  scene.syncCavityShift();
  assert.equal(pick(-0.6, 7), null);
  assert.equal(pick(3, 7)?.cell, graySource);
  assert.equal(mesh.geometry, original);
  scene.dispose();
  display.dispose();
});
