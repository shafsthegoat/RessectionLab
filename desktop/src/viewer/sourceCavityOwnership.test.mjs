import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {sourceCenter} from './exposureAnatomy.ts';
import {CAVITY_TUMOUR_PROVENANCE, OperativeSourceScene, cavityTumourKind, decodeSourceVacancy} from './operativeSourceScene.ts';
import {distanceToRemovedBoundary} from './sourceCavityField.ts';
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
    assert.equal(kind, layer === 'Tumour rim' ? 'tumorRim' : layers.find(item => item.name === layer)?.displayKind);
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

test('cavity faces use the surviving gray, white and rim owners; core reads differently, rim stays near brain tone', () => {
  const {scene, update, pick} = fixture();
  update();
  const materials = new Map(scene.cavityMeshes.map(mesh => [mesh.userData.compartment, mesh.material.color.clone()]));
  assert.deepEqual([...materials.keys()], layers.map(layer => layer.name));
  const gap = (a, b) => Math.hypot(a.r - b.r, a.g - b.g, a.b - b.b);
  // The infiltrating rim is drawn close to the cortex (stated in the provenance note), never identical
  // to white matter; the tumour core has its own tone, apart from both.
  assert.ok(gap(materials.get('Cerebral cortex'), materials.get('Tumour rim')) < .05);
  assert.ok(gap(materials.get('Cerebral cortex'), materials.get('Cerebral white matter')) > .15);
  assert.match(CAVITY_TUMOUR_PROVENANCE, /rim is drawn close to brain tone because an infiltrating margin is not visible/);
  assert.equal(cavityTumourKind('Tumour core'), 'tumorCore');
  const core = new THREE.Color(operativeSurfaceStyle('tumorCore', ordinary).color);
  for (const kind of ['grayMatter', 'whiteMatter', 'tumorRim']) assert.ok(gap(core, new THREE.Color(operativeSurfaceStyle(kind, ordinary).color)) > .08, kind);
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

/** The bridge's encoding (`surgical_bridge.encode_runs`): alternating LEB128 run lengths, first run occupied. */
function encodeRuns(flags) {
  const runs = [];
  let current = 0, length = 0;
  for (const flag of flags) {
    if ((flag ? 1 : 0) === current) { length++; continue; }
    runs.push(length); current ^= 1; length = 1;
  }
  runs.push(length);
  const bytes = [];
  for (let value of runs) {
    do { let byte = value & 0x7f; value = Math.floor(value / 128); bytes.push(value ? byte | 0x80 : byte); } while (value);
  }
  return btoa(String.fromCharCode(...bytes));
}

test('source vacancy runs decode exactly and reject malformed or uncovering packets', () => {
  const box = [3, 4, 5], flags = Array.from({length: 60}, (_, i) => (i * 7) % 5 < 2);
  const packet = {schema: 'resectionlab.source-vacancy.v1', sceneId: 's', stateId: 'a', low: [1, 2, 3], shape: box, vacantRunsLE128: encodeRuns(flags)};
  const decoded = decodeSourceVacancy(packet, shape);
  assert.deepEqual(Array.from(decoded.vacant), flags.map(Number));
  // A box starting vacant has an empty first run; long runs need several LEB128 bytes.
  const long = Array.from({length: 13 * 13 * 13}, (_, i) => i < 2000);
  const big = decodeSourceVacancy({...packet, low: [0, 0, 0], shape: [13, 13, 13], vacantRunsLE128: encodeRuns(long)}, shape);
  assert.deepEqual(Array.from(big.vacant), long.map(Number));
  for (const bad of [{vacantRunsLE128: 'bad!'}, {vacantRunsLE128: encodeRuns(flags.slice(1))}, {low: [12, 2, 3]},
    {schema: 'resectionlab.pial-vacancy.v1'}, {shape: [3, 4]}])
    assert.equal(decodeSourceVacancy({...packet, ...bad}, shape), null);
});

test('a source surface is discarded only over current vacancy beside removed tissue, tested where displayed', () => {
  const centers = [2, 5, 8, 11];
  const support = centers.map(x => index(x, 2, 4));
  const positions = centers.flatMap(x => [[x - .2, 1.8, 4.2], [x + .2, 1.8, 4.2], [x, 2.2, 4.2]])
    .flatMap(p => transformPoint(affine, p));
  const triangles = Uint32Array.from({length: 12}, (_, i) => i);
  const ownerCells = Int32Array.from(support.flatMap(cell => [cell, cell, cell]));
  const surface = name => ({name, layers: [layers[name === 'white' ? 1 : 0].name], body: null, positions: Float32Array.from(positions),
    normals: Float32Array.from({length: 36}, (_, i) => i % 3 === 2 ? 1 : 0), triangles, ownerCells,
    cells: Int32Array.from(support.flatMap(cell => [cell, cell, cell]))});
  const asset = {assetName: 'source-vacancy-fixture', grid: {shape, affine}, surfaces: new Map([['pial', surface('pial')], ['white', surface('white')]]),
    outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
  scene.setOwner(new Uint16Array(shape[0] * shape[1] * shape[2]).fill(1), regions);
  // A 12 x 3 x 3 box around the row (x slowest): the x = 5 slab is still occupied.
  const vacant = Array.from({length: 12 * 9}, (_, n) => Math.floor(n / 9) !== 5);
  const packet = {schema: 'resectionlab.source-vacancy.v1', stateId: 'after', sceneId: 'pial',
    low: [0, 1, 3], shape: [12, 3, 3], vacantRunsLE128: encodeRuns(vacant)};
  // The fourth face lies over vacancy far from any removal (a natural boundary over CSF): it stays.
  const view = {stateId: 'after', scene: {sceneId: 'pial', shape, affine, regions}, removed: support.slice(0, 3), moved: [], sourceVacancyV1: packet};
  scene.update(view);
  const meshes = scene.group.children.filter(m => m.name === 'source-surface:pial' || m.name === 'source-surface:white');
  assert.equal(meshes.length, 2);
  // Every drawn tissue material tests the DISPLAYED position (after the shift inserted before <project_vertex>).
  for (const mesh of meshes) {
    const shader = {vertexShader: '#include <begin_vertex>\n#include <project_vertex>\n#include <clipping_planes_vertex>', fragmentShader: '#include <clipping_planes_fragment>', uniforms: {}};
    mesh.material.onBeforeCompile(shader, null);
    assert.ok(shader.vertexShader.indexOf('vVacancyShown=transformed') > shader.vertexShader.indexOf('#include <project_vertex>'));
    assert.ok(shader.vertexShader.indexOf('vVacancyRest=position') < shader.vertexShader.indexOf('#include <project_vertex>'));
    assert.match(shader.fragmentShader, /texture\(uVacancyGate,g\)\.r>/);
  }
  const seen = () => meshes.map(() => centers.map(x => scene.vacancy.removed([x, 2, 4.2], [x, 2, 4.2]) ? 0 : 1));
  assert.deepEqual(seen(), [[1, 1, 1, 1], [1, 1, 1, 1]]);
  scene.syncSourceVacancy(view);
  // The second face covers occupied tissue; the fourth is far from any removal. White follows cortex.
  // A face displayed elsewhere is tested where it is shown: moved over occupied x = 5 it stays.
  assert.equal(scene.vacancy.removed([2, 2, 4.2], [5, 2, 4.2]), false);
  assert.deepEqual(seen(), [[0, 1, 0, 1], [0, 1, 0, 1]]);
  // Picking agrees with drawing.
  scene.group.updateMatrixWorld(true);
  const pick = x => new THREE.Raycaster(new THREE.Vector3(...transformPoint(affine, [x, 2, 10])), new THREE.Vector3(0, 0, -1))
    .intersectObject(meshes[0], false).map(hit => scene.resolve(hit, centre)).find(Boolean) ?? null;
  assert.equal(pick(2), null);
  assert.equal(pick(5)?.cell, undefined);
  scene.syncSourceVacancy({...view, stateId: 'stale'});
  assert.deepEqual(seen(), [[1, 1, 1, 1], [1, 1, 1, 1]]);
  scene.syncSourceVacancy({...view, sourceVacancyV1: {...packet, vacantRunsLE128: 'bad!'}});
  assert.deepEqual(seen(), [[1, 1, 1, 1], [1, 1, 1, 1]]);
  scene.syncSourceVacancy(view);
  scene.vacancyEnabled = false;
  scene.syncSourceVacancy(view);
  assert.deepEqual(seen(), [[1, 1, 1, 1], [1, 1, 1, 1]]);
  scene.vacancyEnabled = true;
  scene.syncSourceVacancy(view);
  assert.deepEqual(seen(), [[0, 1, 0, 1], [0, 1, 0, 1]]);
  const intact = {...view, stateId: 'before', removed: [], sourceVacancyV1: undefined};
  scene.update(intact);
  scene.syncSourceVacancy(intact);
  assert.equal(scene.vacancy.field, null);
  scene.dispose();
});

test('a gyral cortical patch over a large resection withholds exactly the faces left over vacancy', () => {
  // A 36 mm gyral sheet at 0.5 mm over a 15 mm radius resection: the box exceeds the former 32,768-cell cutoff.
  const grid = [40, 40, 30], cell = (x, y, z) => (x * grid[1] + y) * grid[2] + z;
  const surfaceZ = (x, y) => 22 + 1.4 * Math.sin(x / 2.3) * Math.cos(y / 3.1);
  const centre = [20, 20, 16], radius = 15;
  const removed = [], vacantAt = new Uint8Array(grid[0] * grid[1] * grid[2]), tissue = new Uint8Array(vacantAt.length);
  for (let x = 0; x < grid[0]; x++) for (let y = 0; y < grid[1]; y++) for (let z = 0; z < grid[2]; z++) {
    const id = cell(x, y, z), solid = z < surfaceZ(x, y);
    tissue[id] = solid ? 1 : 0;
    const gone = solid && Math.hypot(x - centre[0], y - centre[1], z - centre[2]) <= radius;
    if (gone) removed.push(id);
    vacantAt[id] = solid && !gone ? 0 : 1;
  }
  const step = .5, n = 72, positions = [], ownerCells = [], triangles = [];
  for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) {
    const x = 2 + i * step, y = 2 + j * step, z = surfaceZ(x, y);
    positions.push(x, y, z);
    // Bound to the tissue cell just under the pia.
    ownerCells.push(cell(Math.round(x), Math.round(y), Math.round(z - .6)));
  }
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const a = i * (n + 1) + j, b = a + 1, c = a + n + 1, d = c + 1;
    triangles.push(a, c, b, b, c, d);
  }
  const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
  const pial = {name: 'pial', layers: [layers[0].name], body: null, positions: Float32Array.from(positions),
    normals: Float32Array.from({length: positions.length}, (_, i) => i % 3 === 2 ? 1 : 0), triangles: Uint32Array.from(triangles),
    ownerCells: Int32Array.from(ownerCells), cells: Int32Array.from(ownerCells)};
  const asset = {assetName: 'gyral-patch', grid: {shape: grid, affine: identity}, surfaces: new Map([['pial', pial]]), outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
  scene.setOwner(Uint16Array.from(tissue), regions);
  // The bridge's box: removed tissue padded by two cells.
  const low = [3, 3, 0], high = [38, 38, 28], box = high.map((h, a) => h - low[a]);
  assert.ok(box[0] * box[1] * box[2] > 32768);
  const boxFlags = [];
  for (let x = low[0]; x < high[0]; x++) for (let y = low[1]; y < high[1]; y++) for (let z = low[2]; z < high[2]; z++) boxFlags.push(vacantAt[cell(x, y, z)]);
  const view = {stateId: 'large', scene: {sceneId: 'patch', shape: grid, affine: identity, regions}, removed, moved: [],
    sourceVacancyV1: {schema: 'resectionlab.source-vacancy.v1', sceneId: 'patch', stateId: 'large', low, shape: box, vacantRunsLE128: encodeRuns(boxFlags)}};
  assert.ok(view.sourceVacancyV1.vacantRunsLE128.length < 8000);
  scene.update(view);
  scene.syncSourceVacancy(view);
  const removedSet = new Set(removed);
  let withheld = 0, kept = 0;
  for (let t = 0; t < triangles.length; t += 3) {
    const ids = triangles.slice(t, t + 3), c = [0, 1, 2].map(a => ids.reduce((s, v) => s + positions[3 * v + a], 0) / 3);
    // The shader probes half a cell under the surface (its normal is +z here).
    const probe = [c[0], c[1], c[2] - .5];
    if (scene.vacancy.removed(c, probe)) {
      withheld++;
      // Nothing withheld lies outside the resection, nor more than half a cell from vacant engine cells.
      assert.ok(Math.hypot(c[0] - centre[0], c[1] - centre[1], c[2] - centre[2]) <= radius + 1.5);
      let near = false;
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
        const q = [Math.round(c[0]) + dx, Math.round(c[1]) + dy, Math.round(c[2]) + dz];
        const gap = Math.hypot(...q.map((v, a) => Math.max(0, Math.abs(c[a] - v) - .5)));
        if (vacantAt[cell(...q)] && gap <= .5) near = true;
      }
      assert.ok(near, `face ${t / 3} withheld over retained tissue at ${c}`);
    } else {
      kept++;
      // A face of removed tissue a cell inside the vacated tissue (removed, not air or CSF) is never drawn.
      let interior = true;
      for (const [dx, dy, dz] of [[0, 0, 0], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
        const q = cell(Math.round(probe[0]) + dx, Math.round(probe[1]) + dy, Math.round(probe[2]) + dz);
        if (!vacantAt[q] || !tissue[q]) interior = false;
      }
      assert.ok(!(interior && ids.every(v => removedSet.has(ownerCells[v]))), `face ${t / 3} drawn over vacancy`);
    }
  }
  // The patch over the resection opening is withheld; the rest of the gyri stay.
  assert.ok(withheld > 1500, `withheld ${withheld}`);
  assert.ok(kept > 5000);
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

test('a 12 mm debulking cavity across cortex, white matter and tumour: distinct faces, half-cell outline, scalable', () => {
  const grid = [40, 40, 40], gid = (x, y, z) => (x * grid[1] + y) * grid[2] + z;
  const owner = new Uint16Array(grid[0] * grid[1] * grid[2]);
  // Cortex ribbon z 24..26 over white matter, a tumour core below; brain fills z <= 26.
  for (let x = 0; x < 40; x++) for (let y = 0; y < 40; y++) for (let z = 0; z <= 26; z++)
    owner[gid(x, y, z)] = z >= 24 ? 1 : Math.hypot(x - 20, y - 20, z - 16) < 5 ? 3 : 2;
  const removed = [];
  for (let x = 0; x < 40; x++) for (let y = 0; y < 40; y++) for (let z = 0; z <= 26; z++)
    if (((x - 20) / 6) ** 2 + ((y - 20) / 6) ** 2 + ((z - 22) / 6) ** 2 <= 1) removed.push(gid(x, y, z));
  const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
  const regs = [{id: 1, name: 'Cerebral cortex', material: 'soft_tissue'}, {id: 2, name: 'Cerebral white matter', material: 'soft_tissue'},
    {id: 3, name: 'Tumour core', material: 'tumor'}];
  const scene = new OperativeSourceScene({assetName: 'debulk', grid: {shape: grid, affine: identity}, surfaces: new Map(), outlines: {}, vessels: null, tracts: [], loadMs: 0},
    regs.map(r => ({name: r.name, displayKind: r.material === 'tumor' ? 'tumor' : r.id === 1 ? 'grayMatter' : 'whiteMatter'})), [0, 0, 1],
    (layer, kind) => new THREE.MeshStandardMaterial({color: operativeSurfaceStyle(kind, ordinary).color}));
  scene.setOwner(owner, regs);
  const started = performance.now();
  scene.update({stateId: 'd', scene: {sceneId: 'd', shape: grid, affine: identity, regions: regs}, removed, moved: []});
  const elapsed = performance.now() - started;
  const walls = scene.cavityMeshes;
  const kinds = new Map(walls.map(m => [m.userData.compartment, m.material.color.getHexString()]));
  assert.deepEqual([...kinds.keys()].sort(), regs.map(r => r.name).sort());
  // Grey cortex rim, paler white matter, tumour core apart from both.
  assert.equal(new Set(kinds.values()).size, 3);
  const removedSet = new Set(removed);
  let worst = 0, triangles = 0;
  for (const mesh of walls) {
    triangles += mesh.geometry.getIndex().count / 3;
    const position = mesh.geometry.getAttribute('position');
    for (let v = 0; v < position.count; v += 7) worst = Math.max(worst, distanceToRemovedBoundary([position.getX(v), position.getY(v), position.getZ(v)], removedSet, grid));
  }
  assert.ok(worst <= 0.5 + 1e-6, `outline ${worst}`);
  assert.ok(triangles > 1000 && triangles < 60000, String(triangles));
  assert.ok(elapsed < 4000, `${elapsed} ms`);
  scene.dispose();
});

test('the outer surface of the generated tumour is drawn only beside removal in the ordinary microscope', () => {
  const sheet = name => ({name, layers: [name === 'white' ? layers[1].name : name === 'pial' ? layers[0].name : layers[2].name], body: null,
    positions: Float32Array.of(0, 0, 0, 1, 0, 0, 0, 1, 0), normals: Float32Array.of(0, 0, 1, 0, 0, 1, 0, 0, 1), triangles: Uint32Array.of(0, 1, 2),
    cells: Int32Array.of(0, 0, 0), ownerCells: Int32Array.of(0, 0, 0)});
  const asset = {assetName: 'under-pia', grid: {shape, affine}, surfaces: new Map(['pial', 'white', 'tumourRim'].map(n => [n, sheet(n)])), outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
  const mesh = name => scene.group.getObjectByName('source-surface:' + name);
  scene.appearance(() => true, () => {}, false, [], true);
  assert.equal(mesh('tumourRim').material.defines.UNDER_PIA, 1);
  // White matter stays (a backstop seen through gaps at a cavity); it is kept under the pia by registration.
  assert.equal(mesh('white').material.defines?.UNDER_PIA, undefined);
  assert.equal(mesh('pial').material.defines?.UNDER_PIA, undefined);
  // No removal: the outer tumour surface is hidden; the pia is not.
  assert.equal(mesh('tumourRim').userData.vacancyClip.hiddenUnderPia([.3, .3, 0]), true);
  scene.appearance(() => true, () => {}, false, [], false);
  assert.equal(mesh('tumourRim').userData.vacancyClip.hiddenUnderPia([.3, .3, 0]), false);
  scene.dispose();
});
