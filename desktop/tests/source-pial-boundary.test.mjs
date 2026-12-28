import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {sharedPialPositions} from '../src/operative-source-surfaces.ts';
import {BrainShiftDisplay} from '../src/viewer/brainShiftField.ts';
import {firstDrawn} from '../src/viewer/drawnMaterialAudit.ts';
import {OperativeSourceScene} from '../src/viewer/operativeSourceScene.ts';
import {updateIndexedVertexNormals} from '../src/viewer/surfaceNormals.ts';

const hashes = {positions: 'positions', triangles: 'triangles', ownerCells: 'owners'};
const rest = new Float32Array([1, 2, 3, 4, 5, 6]);
const packet = {schema: 'resectionlab.source-pial-boundary.v1', positionsSha256: hashes.positions,
  trianglesSha256: hashes.triangles, ownersSha256: hashes.ownerCells, positionsByVertexLE: ''};

function updates(rows) {
  const buffer = Buffer.alloc(16 * rows.length);
  rows.forEach(([index, ...position], row) => {
    buffer.writeUInt32LE(index, row * 16);
    position.forEach((value, axis) => buffer.writeFloatLE(value, row * 16 + (axis + 1) * 4));
  });
  return {...packet, positionsByVertexLE: buffer.toString('base64')};
}

test('the bound pia uses the engine voxel position without mutating the rest mesh', () => {
  assert.equal(sharedPialPositions(packet, rest, hashes), rest);
  const current = sharedPialPositions(updates([[1, 4.125, 5.25, 6.5]]), rest, hashes);
  assert.deepEqual([...current], [1, 2, 3, 4.125, 5.25, 6.5]);
  assert.deepEqual([...rest], [1, 2, 3, 4, 5, 6]);
});

test('foreign meshes and malformed vertex updates cannot move the pia', () => {
  assert.equal(sharedPialPositions({...packet, ownersSha256: 'foreign'}, rest, hashes), null);
  assert.equal(sharedPialPositions(updates([[2, 0, 0, 0]]), rest, hashes), null);
  assert.equal(sharedPialPositions(updates([[1, NaN, 0, 0]]), rest, hashes), null);
  assert.equal(sharedPialPositions(updates([[0, 0, 0, 0], [0, 1, 1, 1]]), rest, hashes), null);
});

test('packed posed-pia normals match Three in source face order including degenerate faces', () => {
  const points = new Float32Array([1,2,3, 4,5,6.76, 7.125,8,9, -0,0.62,-1, 0,0,0]);
  const faces = new Uint32Array([0,1,2, 2,3,0, 0,2,3, 1,2,1, 1,1,1]);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(points, 3));
  geometry.setIndex(new THREE.BufferAttribute(faces, 1));
  const packed = new Float32Array(points.length).fill(9);
  for (const z of [3, -0, Math.fround(1e-30)]) {
    points[2] = z;
    geometry.computeVertexNormals();
    updateIndexedVertexNormals(points, faces, packed);
    assert.deepEqual(new Uint32Array(packed.buffer), new Uint32Array(geometry.getAttribute('normal').array.buffer));
  }
  geometry.dispose();
});

test('the drawn pia updates its vertices while cavity clipping retains rest coordinates', () => {
  const shape = [9, 9, 9], affine = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
  const positions = new Float32Array([2, 2, 4, 3, 2, 4, 2, 3, 4]);
  const pial = {name: 'pial', layers: ['cortex'], body: null, origin: 'estimated', positions,
    normals: new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1]), triangles: new Uint32Array([0, 1, 2]),
    cells: new Int32Array([1, 2, 3]), ownerCells: new Int32Array([1, 2, 3]), sourceDigests: hashes};
  const sourceScene = new OperativeSourceScene({assetName: 'shared pial fixture', pialContactBound: true,
    grid: {shape, affine}, surfaces: new Map([['pial', pial]]), outlines: {}, vessels: null, tracts: [], loadMs: 0},
    [{name: 'cortex', displayKind: 'grayMatter'}], [0, 0, 1], () => new THREE.MeshStandardMaterial());
  const view = {scene: {shape, affine, regions: []}, removed: [], moved: []};
  const mesh = sourceScene.pialSourceMesh;
  sourceScene.group.updateMatrixWorld(true);
  const down = x => ({origin: new THREE.Vector3(x, 2.2, 8), direction: new THREE.Vector3(0, 0, -1)});
  // The audit caches a BVH at the rest geometry before any pial motion.
  assert.equal(firstDrawn({meshes: [mesh]}, down(2.2)).distance, 4);
  sourceScene.update({...view, sourcePialBoundaryV1: updates([[0, 6, 2, 4.5], [1, 7, 2, 4.5], [2, 6, 3, 4.5]])});
  assert.equal(sourceScene.summary().sourcePialContact, 'shared');
  assert.equal(mesh.geometry.getAttribute('position').getZ(1), 4.5);
  assert.equal(mesh.geometry.getAttribute('sourcePialVoxel').getZ(1), 4.0);
  assert.equal(mesh.geometry.getAttribute('sourcePialVoxel').getX(1), 3.0);
  const ray = new THREE.Raycaster(down(6.2).origin, down(6.2).direction);
  const hit = ray.intersectObject(mesh, false)[0];
  assert.equal(hit?.distance, 3.5);
  assert.equal(sourceScene.resolve(hit, cell => [cell, 0, 0])?.cell, 1);
  assert.equal(firstDrawn({meshes: [mesh]}, down(2.2)), null);
  const shift = {data: new Uint8Array([128, 128, 255, 255]), size: [1, 1, 1], origin: [0, 0, 0], step: 1, scale: 1, maxMm: 1};
  // A renderer shift of 1 mm would move the pia a second time if the audit
  // overlooked the engine's current coordinates already on this mesh.
  assert.equal(firstDrawn({meshes: [mesh], shift, shifted: new Set([mesh])}, down(6.2)).distance, 3.5);
  const shiftDisplay = new BrainShiftDisplay();
  shiftDisplay.installMesh(mesh);
  const shader = {uniforms: {}, vertexShader: '#include <project_vertex>', fragmentShader: ''};
  mesh.material.onBeforeCompile(shader, {});
  assert.equal(shader.uniforms.uMeshAlreadyShifted.value, true);
  sourceScene.update({...view, sourcePialBoundaryV1: {...packet, ownersSha256: 'foreign'}});
  assert.equal(sourceScene.summary().sourcePialContact, 'unknown');
  assert.equal(mesh.geometry.getAttribute('position').getZ(1), 4.0);
  shiftDisplay.installMesh(mesh);
  assert.equal(shader.uniforms.uMeshAlreadyShifted.value, false);
  sourceScene.dispose();
  shiftDisplay.dispose();
});

test('sparse pia admission over a packet sequence equals the whole-mesh update, bit for bit', () => {
  const shape = [16, 16, 16], affine = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], n = 6;
  const positions = new Float32Array(3 * n * n), triangles = [];
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) positions.set([2 + x * 1.5, 2 + y * 1.25, 5 + 0.1 * ((x * 7 + y * 3) % 5)], 3 * (y * n + x));
  for (let y = 0; y + 1 < n; y++) for (let x = 0; x + 1 < n; x++) { const v = y * n + x; triangles.push(v, v + 1, v + n, v + 1, v + n + 1, v + n); }
  const faces = Uint32Array.from(triangles), restNormals = new Float32Array(positions.length);
  updateIndexedVertexNormals(positions, faces, restNormals);
  const cells = Int32Array.from({length: n * n}, (_, i) => i + 1);
  const pial = {name: 'pial', layers: ['cortex'], body: null, origin: 'estimated', positions: positions.slice(), normals: restNormals,
    triangles: faces, cells, ownerCells: cells, sourceDigests: hashes};
  const scene = new OperativeSourceScene({assetName: 'sparse pial fixture', pialContactBound: true, grid: {shape, affine},
    surfaces: new Map([['pial', pial]]), outlines: {}, vessels: null, tracts: [], loadMs: 0},
    [{name: 'cortex', displayKind: 'grayMatter'}], [0, 0, 1], () => new THREE.MeshStandardMaterial());
  const view = {scene: {shape, affine, regions: []}, removed: [], moved: []}, geometry = scene.pialSourceMesh.geometry;
  const lift = (v, dz) => [v, positions[3 * v], positions[3 * v + 1], positions[3 * v + 2] + dz];
  const sequence = [[lift(7, 0.5), lift(8, 0.25)], [lift(8, 0.75), lift(14, -0.5)], [lift(7, 0.125)], [], [lift(20, 1), lift(21, 1), lift(27, -1)],
    [lift(0, 0.5), lift(35, 0.5)], null, [lift(14, 0.3)]];
  let incremental = 0;
  for (const rows of sequence) {
    const packet = rows ? updates(rows) : {...packet0, ownersSha256: 'foreign'};
    scene.update({...view, sourcePialBoundaryV1: packet});
    const expected = sharedPialPositions(packet, positions, hashes) ?? positions, normals = new Float32Array(positions.length);
    if (expected === positions) normals.set(restNormals); else updateIndexedVertexNormals(expected, faces, normals);
    assert.deepEqual(new Uint32Array(Float32Array.from(geometry.getAttribute('position').array).buffer), new Uint32Array(Float32Array.from(expected).buffer));
    assert.deepEqual(new Uint32Array(Float32Array.from(geometry.getAttribute('normal').array).buffer), new Uint32Array(normals.buffer));
    incremental += scene.pialAdmission?.incremental ?? 0;
  }
  assert.equal(incremental, 3);
  scene.dispose();
});
const packet0 = packet;

test('the native base64 decoder, when present, admits the same rows as atob', () => {
  const rows = [[0, 1.5, 2.25, -0.125], [1, 4.125, 5.25, 6.5]], packet1 = updates(rows), expected = sharedPialPositions(packet1, rest, hashes);
  Uint8Array.fromBase64 = text => new Uint8Array(Buffer.from(text, 'base64'));
  try {
    assert.deepEqual([...sharedPialPositions(packet1, rest, hashes)], [...expected]);
    assert.equal(sharedPialPositions(updates([[2, 0, 0, 0]]), rest, hashes), null);
  } finally { delete Uint8Array.fromBase64; }
});
