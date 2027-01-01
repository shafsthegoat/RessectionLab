import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import * as THREE from 'three';
import {ExposureBodyTransport} from './exposureBodySurface.ts';
import {sourceCenter} from './exposureAnatomy.ts';
import {bindToBody, compactPart, kerfWall, normalsToVoxel, PlanarLoop, rasToVoxel, splitSheet, transportVertices, voxelToRas} from './sourceSurfaceGeometry.ts';
import {CAVITY_LEVEL, cavityField, cavitySurface, cavityWallField, columnCutField, flapKerfField, sampleCavity as sampleCut, THROUGH_CUT_EXTRA_CELLS, distanceToRemovedBoundary, relaxCavityWall, removalOccupancy, sampleCavity} from './sourceCavityField.ts';
import {boneCutColumns, columnBand, cutOutlinePoints, OperativeSourceScene} from './operativeSourceScene.ts';
import {checkedDescriptor, validateSourceAsset} from '../operative-source-surfaces.ts';
import {cutFaceBands} from './sourceCutFace.ts';
import {contourChains} from './boneCutMesh.ts';
import {detachedVesselEstimates,vacatedVesselEstimate} from './sourceVesselEstimates.ts';

// An oblique working grid like the host rehearsal's: rotated, 1 mm cells.
const angle = 0.6, c = Math.cos(angle), s = Math.sin(angle);
const affine = [[c, -s, 0, 12], [s, c, 0, -7], [0, 0, 1, 30], [0, 0, 0, 1]];
const shape = [24, 22, 20];
const id = (x, y, z) => (x * shape[1] + y) * shape[2] + z;

function sheet(n = 21, z = 10.4) {
  const positions = [], normals = [], triangles = [];
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) { positions.push(1 + i, 1 + j, z); normals.push(0, 0, 1); }
  for (let i = 0; i + 1 < n; i++) for (let j = 0; j + 1 < n; j++) {
    const a = i * n + j, b = a + n;
    triangles.push(a, b, a + 1, a + 1, b, b + 1);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)};
}

test('RAS and voxel conversions round trip on an oblique grid and keep normals', () => {
  const voxel = Float32Array.from([3.2, 4.5, 6.1, 0, 0, 0]);
  const ras = voxelToRas(voxel, affine);
  assert.ok(rasToVoxel(ras, affine).every((v, i) => Math.abs(v - voxel[i]) < 1e-5));
  // A RAS normal maps to the voxel normal that the source-frame object matrix maps back.
  const n = normalsToVoxel(Float32Array.from([s, c, 0]), affine);
  const back = new THREE.Vector3(...n).applyMatrix3(new THREE.Matrix3().getNormalMatrix(new THREE.Matrix4().fromArray(affine.flat()).transpose())).normalize();
  assert.ok(Math.abs(back.x - s) < 1e-6 && Math.abs(back.y - c) < 1e-6);
});

test('a sheet split along its outline leaves a kerf of twice the gap and keeps a hinge joined', () => {
  const {positions, normals, triangles} = sheet();
  const value = Float32Array.from({length: positions.length / 3}, (_, v) => positions[3 * v] - 10.3);
  const {flap, fixed} = splitSheet(positions, normals, triangles, value, 0.5);
  for (let v = 0; v < flap.positions.length / 3; v++) assert.ok(flap.positions[3 * v] >= 10.8 - 1e-5);
  for (let v = 0; v < fixed.positions.length / 3; v++) assert.ok(fixed.positions[3 * v] <= 9.8 + 1e-5);
  assert.ok(flap.cutEdges.length > 0 && fixed.cutEdges.length > 0);
  for (const e of flap.cutEdges) assert.ok(Math.abs(flap.positions[3 * e] - 10.8) < 1e-4);
  // With every vertex near the outline marked as hinge, nothing is cut.
  const hinge = new Uint8Array(value.length).fill(1);
  const joined = splitSheet(positions, normals, triangles, value, 0.5, hinge);
  assert.equal(joined.flap.cutEdges.length + joined.fixed.cutEdges.length, 0);
  assert.equal((joined.flap.indices.length + joined.fixed.indices.length), triangles.length);
});

test('a kerf wall runs from the cut edge straight down to the inner outline', () => {
  const {positions, normals, triangles} = sheet();
  // A square outline 4 mm below the sheet; the sheet is cut at its inside offset.
  const loop = Float32Array.from([5, 5, 6.4, 17, 5, 6.4, 17, 17, 6.4, 5, 17, 6.4]);
  const inner = new PlanarLoop(loop, [0, 0, 1]);
  const value = Float32Array.from({length: positions.length / 3}, (_, v) => inner.query(positions.subarray(3 * v, 3 * v + 3)).distance);
  const {flap} = splitSheet(positions, normals, triangles, value, 1);
  const wall = kerfWall(flap, inner, [0, 0, 1]);
  // A fitted lip must share both rims, its orientation and the depth
  // of each layer with the same incision before it is reflected.
  const lip = kerfWall(flap, inner, [0, 0, 1], 0, 0, 8);
  assert.deepEqual(lip.boundary, wall.boundary);
  assert.equal(lip.indices.length, 8 * wall.indices.length);
  assert.ok(lip.indices.every(i => i < lip.positions.length / 3));
  for (let i = 0; i < wall.boundary.length; i++) {
    for (let j = 0; j <= 8; j++) {
      const k = 9*i+j;
      assert.equal(lip.cutTotal[k], wall.cutTotal[2*i]);
      assert.ok(Math.abs(lip.cutDepth[k]-j/8*lip.cutTotal[k]) < 1e-5);
      for (let axis = 0; axis < 3; axis++) {
        const a = wall.positions[6*i+axis], b = wall.positions[6*i+3+axis];
        assert.ok(Math.abs(lip.positions[3*k+axis]-(a+(b-a)*j/8)) < 1e-5);
      }
    }
  }
  assert.ok(wall.indices.length > 0);
  assert.ok(Math.max(...wall.indices) < wall.positions.length / 3);
  for (let v = 0; v < wall.positions.length / 6; v++) {
    const top = wall.positions.subarray(6 * v, 6 * v + 3), bottom = wall.positions.subarray(6 * v + 3, 6 * v + 6);
    assert.ok(Math.abs(top[0] - bottom[0]) < 1e-6 && Math.abs(top[1] - bottom[1]) < 1e-6);
    assert.ok(Math.abs(bottom[2] - 6.4) < 1e-4);
  }
});

test('source vertices follow the engine body cells exactly as the voxel flap does', () => {
  // A 6 x 6 x 2 slab body, rotated rigidly by 1.2 rad about a hinge along y at x = 4.
  const cells = [];
  for (let x = 4; x < 10; x++) for (let y = 5; y < 11; y++) for (let z = 9; z < 11; z++) cells.push(id(x, y, z));
  const rest = cells.map((cell) => sourceCenter(cell, shape, affine));
  const hinge = new THREE.Vector3(...voxelToRas(Float32Array.from([3.5, 0, 9.5]), affine));
  const axis = new THREE.Vector3(...voxelToRas(Float32Array.from([0, 1, 0]), affine)).sub(new THREE.Vector3(...voxelToRas(Float32Array.from([0, 0, 0]), affine))).normalize();
  const q = new THREE.Quaternion().setFromAxisAngle(axis, 1.2);
  const centersMm = rest.map((p) => new THREE.Vector3(...p).sub(hinge).applyQuaternion(q).add(hinge).toArray());
  const body = {cells, centersMm};
  const transport = new ExposureBodyTransport(body, {shape, affine});
  assert.equal(transport.update(centersMm), true);
  // Sample vertices at cell centres: they land on the engine's accepted centres.
  const pick = [0, 7, 30, 71];
  const voxel = Float32Array.from(pick.flatMap((i) => [...rasToVoxel(Float32Array.from(rest[i]), affine)]));
  const byId = new Map(cells.map((cell, i) => [cell, i]));
  const binding = bindToBody(voxel, () => true, byId, shape);
  const out = new Float32Array(voxel.length), restRas = voxelToRas(voxel, affine);
  transportVertices(binding, transport, restRas, null, affine, out, null);
  const moved = voxelToRas(out, affine);
  pick.forEach((cellIndex, k) => {
    for (let a = 0; a < 3; a++) assert.ok(Math.abs(moved[3 * k + a] - centersMm[cellIndex][a]) < 1e-4, `cell ${cellIndex} axis ${a}`);
  });
  // A vertex between cells (on the skin above the slab) moves rigidly with them.
  const between = Float32Array.from([6.3, 7.7, 10.4]);
  const b2 = bindToBody(between, () => true, byId, shape);
  const o2 = new Float32Array(3);
  transportVertices(b2, transport, voxelToRas(between, affine), null, affine, o2, null);
  const expected = new THREE.Vector3(...voxelToRas(between, affine)).sub(hinge).applyQuaternion(q).add(hinge);
  const got = voxelToRas(o2, affine);
  assert.ok(expected.distanceTo(new THREE.Vector3(...got)) < 1e-4);
  // Without a body cell within reach the vertex stays where it is.
  const far = bindToBody(Float32Array.from([20, 20, 2]), () => true, byId, shape, 2);
  assert.equal(far.unbound, 1);
});

function blob() {
  const removed = new Set();
  for (let x = 6; x < 14; x++) for (let y = 6; y < 13; y++) for (let z = 5; z < 12; z++)
    if ((x - 9.5) ** 2 + (y - 9) ** 2 + ((z - 8) * 1.3) ** 2 < 12) removed.add(id(x, y, z));
  removed.add(id(17, 17, 15)); // an isolated removed cell
  return removed;
}

test('the cavity field marks removed cell centres and keeps kept cells outside', () => {
  const removed = blob(), field = cavityField(removalOccupancy(removed), shape);
  for (let x = 4; x < 20; x++) for (let y = 4; y < 20; y++) for (let z = 3; z < 18; z++) {
    const inside = removed.has(id(x, y, z)), value = sampleCavity(field, [x, y, z]);
    if (inside) assert.ok(value > CAVITY_LEVEL, `removed ${x},${y},${z} ${value}`);
    else assert.ok(value < CAVITY_LEVEL, `kept ${x},${y},${z} ${value}`);
  }
});

test('bounded Gaussian passes retain the exact removal field and its derived wall', () => {
  const digest = (...arrays) => {
    const hash = createHash('sha256');
    for (const array of arrays) hash.update(Buffer.from(array.buffer, array.byteOffset, array.byteLength));
    return hash.digest('hex');
  };
  // Reference digests from the full-line convolution, including clipped taps and widely separated support.
  const sparse = new Map([[id(0, 1, 1), 1], [id(1, 2, 1), .9], [id(1, 1, 2), .5], [id(2, 1, 2), .43],
    [id(2, 2, 3), 1], [id(22, 20, 17), 1], [id(23, 21, 19), .73]]);
  const clipped = cavityField(sparse, shape, .5, .25, 0);
  assert.deepEqual(clipped.size, [47, 41, 37]);
  assert.deepEqual(clipped.origin, [0, 1, 1]);
  assert.equal(digest(clipped.values), 'b96fd54cc0b0bafeada8e3601676f2ee904fb01fd83557232c7db9bfa72e4f92');

  const occupancy = removalOccupancy(blob(), {cells: [id(8, 7, 6)], fraction: [.37]});
  const opening = new Map([...occupancy, [id(8, 7, 5), 1], [id(8, 7, 4), 1], [id(8, 7, 3), 1]]);
  const {removedField, field, level} = cavityWallField(occupancy, shape, opening);
  const {positions, normals, indices} = cavitySurface(field, level);
  assert.equal(level, 0.4093651175498963);
  assert.equal(digest(removedField.values, field.values, positions, normals, indices),
    '2a6bb9554c8d35e33cdb6b1e21942972b25d48e028b3af655d5eee40fb39f35c');
  assert.equal(sampleCavity(field, [8, 7, 6]), 0.46684107184410095);
  assert.equal(sampleCavity(field, [19, 10, 10]), 0);
});

test('the cavity filter retains signed zero and non-finite kernel accumulation', () => {
  const underflow = new Map([[id(8, 7, 6), -1e-47]]);
  assert.ok(cavityField(underflow, shape).values.every(value => Object.is(value, 0)));
  assert.ok(cavityField(underflow, shape, .5, 0).values.every(Number.isNaN));
});

test('the cavity wall stays within half a cell of the engine removed boundary', () => {
  const removed = blob(), field = cavityField(removalOccupancy(removed), shape);
  const wall = cavitySurface(field);
  assert.ok(wall.indices.length > 100);
  let worst = 0;
  for (let v = 0; v < wall.positions.length / 3; v++) worst = Math.max(worst, distanceToRemovedBoundary(wall.positions.subarray(3 * v, 3 * v + 3), removed, shape));
  assert.ok(worst <= 0.5, `worst ${worst}`);
  // Normals point out of the cavity into the remaining tissue.
  const v = 0, p = wall.positions.subarray(0, 3), n = wall.normals.subarray(0, 3);
  assert.ok(sampleCavity(field, [p[0] + n[0], p[1] + n[1], p[2] + n[2]]) < sampleCavity(field, [p[0] - n[0], p[1] - n[1], p[2] - n[2]]), String(v));
});

test('the relaxed cavity wall loses the lattice terraces and keeps the slice outline within half a cell', () => {
  // An oblique staircase cut, as a CUSA pass leaves it on the 1 mm grid.
  const removed = new Set();
  for (let x = 4; x < 18; x++) for (let y = 4; y < 18; y++) for (let z = 4; z < 16; z++) if (x + 0.6 * y + 0.3 * z < 22) removed.add(id(x, y, z));
  const field = cavityField(removalOccupancy(removed), shape);
  const wall = cavitySurface(field);
  const bound = p => distanceToRemovedBoundary(p, removed, shape, 1);
  const relaxed = relaxCavityWall(wall.positions, wall.indices, wall.normals, 10, 0.45, bound);
  // The outline the linked slices draw (whole removed cells) and the microscope wall agree within half a cell.
  let worst = 0;
  for (let v = 0; v < relaxed.positions.length / 3; v++) worst = Math.max(worst, distanceToRemovedBoundary(relaxed.positions.subarray(3 * v, 3 * v + 3), removed, shape));
  assert.ok(worst <= 0.5 + 1e-6, `worst ${worst}`);
  // Terraces: inside the cut, the shading normals of the level set scatter about the cut plane by the
  // 1 mm steps; the relaxed wall's normals follow the plane.
  const plane = new THREE.Vector3(1, .6, .3).normalize();
  const scatter = (positions, normals) => { let sum = 0, n = 0;
    for (let v = 0; v < positions.length / 3; v++) {
      const [x, y, z] = positions.subarray(3 * v, 3 * v + 3);
      if (x < 6 || x > 16 || y < 6 || y > 16 || z < 6 || z > 14) continue;
      sum += Math.acos(Math.min(1, Math.abs(new THREE.Vector3().fromArray(normals, 3 * v).dot(plane)))); n++;
    }
    return sum / n; };
  const before = scatter(wall.positions, wall.normals), after = scatter(relaxed.positions, relaxed.normals);
  assert.ok(after < 0.5 * before, `${after} vs ${before}`);
});

test('a craniotome kerf is one smooth slot within 0.75 mm of the removed cells, open where they are', () => {
  // A 2 cell wide circular kerf (radius 7) and a 4 cell perforator hole through a 5 cell vault (z 9..13);
  // one arc is cut only through the outer half.
  const grid = [24, 24, 20], cid = (x, y, z) => (x * grid[1] + y) * grid[2] + z;
  const removed = new Set();
  for (let x = 0; x < 24; x++) for (let y = 0; y < 24; y++) {
    const r = Math.hypot(x - 11.5, y - 11.5), hole = Math.hypot(x - 4, y - 11.5) <= 2.2;
    if (!(Math.abs(r - 7) <= 1 || hole)) continue;
    const shallow = !hole && x > 15;
    for (let z = shallow ? 11 : 9; z <= 13; z++) removed.add(cid(x, y, z));
  }
  const field = columnCutField(removed, grid);
  const wall = cavitySurface(field);
  // Within the vault (above it the column is open to the outside; no bone beyond, so no wall is drawn).
  let worst = 0, sum = 0;
  for (let v = 0; v < wall.positions.length / 3; v++) {
    if (wall.positions[3 * v + 2] > 13.5) continue;
    const d = distanceToRemovedBoundary(wall.positions.subarray(3 * v, 3 * v + 3), removed, grid, 2);
    worst = Math.max(worst, d); sum += d;
  }
  assert.ok(worst <= 0.75, `residual ${worst}`);
  // Every removed cell is open; cells a cell away from the kerf are not.
  let open = 0;
  for (const cell of removed) {
    const p = [Math.floor(cell / (grid[1] * grid[2])), Math.floor(cell / grid[2]) % grid[1], cell % grid[2]];
    if (sampleCavity(field, p) > CAVITY_LEVEL) open++;
  }
  assert.ok(open >= 0.97 * removed.size, `${open} of ${removed.size}`);
  assert.ok(sampleCavity(field, [11.5, 11.5, 11]) < 0.01 && sampleCavity(field, [11.5 + 7, 11.5, 9]) < CAVITY_LEVEL);
  // The walls are vertical through the vault and the slot's outline is a curve, not cell faces:
  // vertex normals of the side walls have no step structure (few lie on a grid axis).
  let axis = 0, side = 0;
  for (let v = 0; v < wall.normals.length / 3; v++) {
    const n = wall.normals.subarray(3 * v, 3 * v + 3);
    if (Math.abs(n[2]) > .3) continue;
    side++;
    if (Math.max(Math.abs(n[0]), Math.abs(n[1])) > .999) axis++;
  }
  assert.ok(axis < 0.25 * side, `${axis} of ${side}`);
});

test('a kerf along a bone flap has parallel walls, its inner wall on the flap outline, with the burr hole joined', () => {
  const grid = [32, 32, 20], cid = (x, y, z) => (x * grid[1] + y) * grid[2] + z;
  const body = [], removed = new Set();
  for (let x = 0; x < 32; x++) for (let y = 0; y < 32; y++) {
    const r = Math.hypot(x - 15.5, y - 15.5);
    for (let z = 9; z <= 13; z++) {
      if (r <= 9) body.push(cid(x, y, z));
      // A ragged 1-2 cell kerf (as the engine leaves it) on one half, and a perforator hole.
      else if ((r <= 9 + (x % 3 ? 2 : 1) && y > 15) || Math.hypot(x - 15.5, y - 27) <= 2.5) removed.add(cid(x, y, z));
    }
  }
  const field = flapKerfField(removed, body, grid);
  assert.ok(field.kerfWidthCells >= 1.5 && field.kerfWidthCells <= 3);
  const wall = cavitySurface(field);
  // Side-wall vertices lie on two concentric circles: the flap outline (r ~ 9.5) and r ~ 9.5 + width.
  const radii = [];
  for (let v = 0; v < wall.positions.length / 3; v++) {
    const [x, y, z] = wall.positions.subarray(3 * v, 3 * v + 3), n = wall.normals.subarray(3 * v, 3 * v + 3);
    if (Math.abs(n[2]) > .3 || z < 10 || z > 12 || y < 18 || Math.hypot(x - 15.5, y - 27) < 4.5) continue;
    radii.push(Math.hypot(x - 15.5, y - 15.5));
  }
  const inner = radii.filter(r => r < 9.5 + field.kerfWidthCells / 2), outer = radii.filter(r => r >= 9.5 + field.kerfWidthCells / 2);
  const spread = list => { const m = list.reduce((a, b) => a + b, 0) / list.length; return Math.sqrt(list.reduce((a, b) => a + (b - m) ** 2, 0) / list.length); };
  assert.ok(inner.length > 20 && outer.length > 20);
  assert.ok(spread(inner) < 0.35 && spread(outer) < 0.35, `${spread(inner)} ${spread(outer)}`);
  // The burr hole is open.
  assert.ok(sampleCavity(field, [15.5, 27, 11]) > CAVITY_LEVEL);
  // The flap itself and the far side (no removal) stay closed.
  assert.ok(sampleCavity(field, [15.5, 15.5, 11]) < .01 && sampleCavity(field, [15.5, 4.5, 11]) < CAVITY_LEVEL);
});

test('CUSA pending work recedes the wall into a partly worked cell', () => {
  const removed = new Set([id(10, 10, 10), id(11, 10, 10)]);
  const progress = {cells: [id(12, 10, 10)], fraction: [0.6]};
  const whole = cavityField(removalOccupancy(removed), shape), worked = cavityField(removalOccupancy(removed, progress), shape);
  const edge = (field) => { let x = 11; while (sampleCavity(field, [x, 10, 10]) > CAVITY_LEVEL) x += 0.05; return x; };
  const a = edge(whole), b = edge(worked);
  assert.ok(Math.abs(a - 11.5) < 0.1, String(a));
  assert.ok(b > a + 0.1 && b < 12.5, String(b));
  // A kept-out cell (filter) does not enter the field.
  assert.equal(removalOccupancy(removed, progress, (cell) => cell !== id(12, 10, 10)).size, 2);
});

test('outline points are marked cut only near the engine seam edges', () => {
  const points = [], hinge = [];
  for (let i = 0; i < 40; i++) { const t = (i / 40) * 2 * Math.PI; points.push(...voxelToRas(Float32Array.from([12 + 6 * Math.cos(t), 11 + 6 * Math.sin(t), 10]), affine)); hinge.push(i >= 30 ? 1 : 0); }
  const outline = {points: Float32Array.from(points), hinge: Uint8Array.from(hinge)};
  const seam = [[id(18, 11, 10), id(19, 11, 10)]];
  const flags = cutOutlinePoints(outline, seam, shape, affine);
  assert.ok(flags[0] === 1 && flags[20] === 0);
  assert.equal(flags.reduce((a, b) => a + b, 0) < 6, true);
});

test('attached scalp opens only over surface-connected severance and restores the original surface on seek', () => {
  const skin=sheet(19,12.4), edge=Float32Array.from({length:skin.positions.length/3},(_,i)=>skin.positions[3*i]-8.5);
  const cells=Int32Array.from(edge,(_,i)=>id(skin.positions[3*i],skin.positions[3*i+1],12));
  const outline=[];
  for(let y=2;y<=18;y++) outline.push(8.5,y,12.4);
  outline.push(16,18,12.4,16,2,12.4);
  const hinge=new Uint8Array(outline.length/3); hinge[8]=1;
  const points=Float32Array.from(outline), base=points.map((n,i)=>i%3===2?n-4:n);
  const volume={assetName:'scalp-control',grid:{shape,affine},vessels:null,tracts:[],outlines:{scalp:{
    outer:{points:voxelToRas(points,affine),hinge},inner:{points:voxelToRas(base,affine),hinge}}},
    surfaces:new Map([['skin',{name:'skin',layers:['Skin'],body:'scalp',positions:voxelToRas(skin.positions,affine),
      normals:skin.normals,triangles:skin.triangles,ownerCells:cells,cells,bodyEdgeMm:edge}]])};
  const scene=new OperativeSourceScene(volume,[{name:'Skin',displayKind:'scalp'}],[0,0,1],
    ()=>new THREE.MeshStandardMaterial({side:THREE.DoubleSide}));
  const mobile=[];
  for(let x=9;x<=15;x++) for(let y=2;y<=18;y++) for(let z=9;z<=12;z++) mobile.push(id(x,y,z));
  const owner=new Uint16Array(shape[0]*shape[1]*shape[2]);
  for(const cell of mobile) owner[cell]=1;
  for(let y=2;y<=18;y++) for(let z=9;z<=(y===13?10:12);z++) owner[id(8,y,z)]=1;
  scene.setOwner(owner,[{id:1,name:'Skin',material:'soft_tissue'}]);
  const sourceMesh=scene.group.getObjectByName('source-surface:skin'), original=sourceMesh.geometry.index;
  const baseBody={cells:mobile,centersMm:mobile.map(c=>sourceCenter(c,shape,affine)),cutCells:[],closedAnchors:[],edgeCount:200,status:'attached'};
  const update=(seamEdges,other={})=>scene.update({scene:{affine,shape,regions:[]},removed:[],
    operativeExposureV1:{bodies:{scalp:{...baseBody,seamEdges,cutCount:seamEdges.length,...other}}}});
  const levels=(y,...zs)=>zs.map(z=>[id(9,y,z),id(8,y,z)]);
  const pick=(x,y)=>{
    scene.group.updateMatrixWorld(true);
    const origin=new THREE.Vector3(...voxelToRas(Float32Array.from([x,y,18]),affine));
    const ray=new THREE.Raycaster(origin,new THREE.Vector3(0,0,-1));
    const hit=ray.intersectObjects(scene.picks)[0];
    return {depth:18-hit.distance,cell:scene.resolve(hit,c=>sourceCenter(c,shape,affine)).cell};
  };
  const uncut={scene:{affine,shape,regions:[]},removed:[],operativeExposureV1:{bodies:{scalp:{...baseBody,seamEdges:[],cutCount:0}}}};
  scene.update(uncut);
  assert.ok(scene.group.getObjectByName('source-planned:scalp'));
  scene.update({...uncut,nativeWorldV1:{}});
  assert.equal(scene.group.getObjectByName('source-planned:scalp'),undefined);
  assert.ok(Math.abs(pick(8.499,5).depth-12.4)<1e-4);
  scene.update(uncut);
  assert.ok(scene.group.getObjectByName('source-planned:scalp'));
  const bank=scene.group.getObjectByName('source-incision:scalp:fixed');
  const bankDepth=bank.geometry.getAttribute('cutDepth');
  assert.equal(bank.visible,false);
  assert.equal(bank.material,sourceMesh.material,'the first intact draw uses the wound shader');
  assert.equal(scene.group.getObjectByName('source-incision:scalp:mobile').material,sourceMesh.material);
  assert.equal(sourceMesh.geometry.getAttribute('cutDepth').array.some(v=>v!==0),false);
  const intactDepth=sourceMesh.geometry.getAttribute('cutDepth');
  const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
  sourceMesh.material.onBeforeCompile(shader,null);
  assert.match(shader.fragmentShader,/if \(vCutDepth > 0\.0\)/);
  const deep=levels(5,9,10);
  update(deep);
  assert.equal(bankDepth.version,0,'buried cuts do not upload either bank');
  assert.equal(sourceMesh.geometry.index,original);
  assert.ok(Math.abs(pick(8.499,5).depth-12.4)<1e-4);
  const cut=[...deep,...levels(5,11,12),...levels(10,11,12)];
  update(cut);
  assert.ok(bank.visible && bankDepth.version>0 && bankDepth.array.some(v=>v>0));
  const bankVersion=bankDepth.version;
  update([...cut,...levels(12,9)]);
  assert.equal(bankDepth.version,bankVersion,'additional buried cuts preserve the displayed geometry');
  assert.equal(intactDepth.version,0,'the uncut skin has a static depth buffer');
  assert.notEqual(sourceMesh.geometry.index,original);
  const wound=pick(8.499,5);
  assert.ok(wound.depth<8.42 && wound.depth>=8.39);
  assert.equal(wound.cell,id(8,5,9));
  assert.ok(Math.abs(pick(8.5,10).depth-12.4)<1e-4,'hinge stays at source skin');
  assert.ok(Math.abs(pick(8.5,15).depth-12.4)<1e-4,'uncut segment stays intact');
  const changed=[...levels(7,9,10,11,12),...levels(10,11,12)];
  update(changed);
  assert.ok(Math.abs(pick(8.499,5).depth-12.4)<1e-4);
  assert.ok(pick(8.499,7).depth<8.42);
  const slope=[...levels(13,9,10),...levels(7,9,10,11,12)];
  update(slope);
  assert.ok(Math.abs(pick(8.499,13).depth-10.4)<.02,'sloped fixed skin ends at level 10 and has air above');
  update(slope,{anchorsMm:[sourceCenter(id(9,13,10),shape,affine)],closedAnchors:[0]});
  assert.ok(Math.abs(pick(8.499,13).depth-12.4)<1e-4,'approximated anchor restores local skin');
  assert.ok(pick(8.499,7).depth<8.42,'another open site persists after the first stitch');
  update([]);
  assert.equal(sourceMesh.geometry.index,original);
  assert.ok(Math.abs(pick(8.499,7).depth-12.4)<1e-4);
  update(cut,{status:'closed',closedAnchors:[0,1]});
  assert.equal(sourceMesh.geometry.index,original);
  scene.dispose();
});

test('transfer descriptors and cross-array checks refuse inconsistent assets', () => {
  const ok = {assetId: 'a', dtype: 'float32', shape: [4, 3], byteOrder: 'little', order: 'C', byteLength: 48, sha256: 'a'.repeat(64)};
  assert.equal(checkedDescriptor(ok, 'x', 'float32', 3).byteLength, 48);
  assert.throws(() => checkedDescriptor({...ok, dtype: 'float64'}, 'x', 'float32', 3));
  assert.throws(() => checkedDescriptor({...ok, byteLength: 40}, 'x', 'float32', 3));
  const {positions, normals, triangles} = sheet(3);
  const surface = {name: 'pial', layers: ['Cortex'], body: null, origin: 'estimated', positions, normals, triangles,
    cells: new Int32Array(9), ownerCells: new Int32Array(9).fill(-1)};
  const asset = {grid: {shape, affine}, surfaces: new Map([['pial', surface]]), vessels: null, tracts: []};
  validateSourceAsset(asset);
  assert.throws(() => validateSourceAsset({...asset, surfaces: new Map([['pial', {...surface, cells: Int32Array.from([0, 0, 0, 0, 0, 0, 0, 0, 1e9])}]])}));
  assert.throws(() => validateSourceAsset({...asset, surfaces: new Map([['pial', {...surface, triangles: Uint32Array.from([0, 1, 99])}]])}));
});

test('ordinary stock exterior preserves native gaps and requires checked host departure to omit a detached estimate',()=>{
  const grid={shape,affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]};
  const digest='a'.repeat(64),sourcePoints=[2,4,6,8,10].map(x=>[x,6,6]);
  const sourceCells=sourcePoints.map(([x,y,z])=>id(x,y,z)),host=id(9,6,7),wallOwner=id(3,6,7);
  const vertices=[2,3.5,4.5,5.5,8,10].flatMap(x=>[[x,5.5,7],[x,6.5,7]]);
  const indices=Uint32Array.from([0,2,1,1,2,3,2,4,3,3,4,5,4,6,5,5,6,7,8,10,9,9,10,11]);
  const vessels={centrelinePoints:Float32Array.from(sourcePoints.flat()),centrelineSha256:digest,
    centrelineOffsets:Uint32Array.from([0,5]),centrelineRadii:new Float32Array(5).fill(1),
    segmentKind:new Uint8Array(1),segmentInsideBox:Uint8Array.from([1]),
    wallPositions:Float32Array.from(vertices.flat()),wallNormals:Float32Array.from(Array(12).fill([0,0,1]).flat()),
    wallTriangles:indices,wallSegment:new Uint32Array(12),wallCells:new Int32Array(12).fill(wallOwner).fill(host,8)};
  const layer='Angiographic estimate',regions=[{id:4,name:layer,material:'vessel'},{id:5,name:'Assumed dura',material:'dura'}];
  const scene=new OperativeSourceScene({assetName:'coverage-gap.npz',grid,vessels,tracts:[],surfaces:new Map(),outlines:{},loadMs:0},
    [{name:layer,displayKind:'vessel'}],[0,0,1],()=>new THREE.MeshStandardMaterial({side:THREE.DoubleSide}));
  const owner=new Uint16Array(shape[0]*shape[1]*shape[2]);
  for(const cell of sourceCells)owner[cell]=4;
  owner[host]=5;
  owner[wallOwner]=4;
  scene.setOwner(owner,regions);
  const last={owner,vesselRegions:new Set([4])};
  const same=(before,after)=>scene.sameVesselRemoval(last,new Set(before),new Set(after));
  assert.equal(same([],[host]),true,'a non-vessel removal cannot erase a registered vessel wall');
  assert.equal(same([wallOwner],[host,wallOwner]),true);
  assert.equal(same([host],[wallOwner]),false,'the stock exterior has a separate owner');
  assert.equal(same([sourceCells[0]],[]),false,'restoring support on a seek changes a station');
  assert.equal(scene.sameVesselRemoval({...last,owner:owner.slice()},new Set(),new Set()),false);
  assert.equal(scene.sameVesselRemoval({...last,vesselRegions:new Set([5])},new Set(),new Set()),false);
  const row={id:'transition',sourcePathIndex:0,pointsRasMm:sourcePoints.map(([x,y,z])=>[x,y+.25,z+.75]),
    lumenRadiiMm:[.6,.6,.6,.6,.6],wallThicknessMm:.15,sourceCells:[sourceCells[0],sourceCells[1],null,null,null],
    cut:null,unresolvedSourceSpans:[1,2,3]};
  const update=(segment,removed=[])=>scene.update({removed,scene:{...grid,regions},vesselLumenV1:{
    sourceCentrelineSha256:digest,coverage:{sourcePaths:1,boundPaths:1,excludedPaths:0},segments:[segment]}});
  const showOrdinary=(ordinary)=>scene.appearance(()=>true,()=>{},false,[],ordinary);
  const mesh=(kind)=>scene.group.getObjectByName(`operative-vessel-${kind}:transition`);
  update(row,[wallOwner]);showOrdinary(true);
  const outerRay=new THREE.Raycaster(new THREE.Vector3(3,6.25,12),new THREE.Vector3(0,0,-1));
  const removedHit=outerRay.intersectObject(mesh('source-exterior'))[0];
  assert(removedHit);
  assert.equal(scene.resolve(removedHit,()=>[3,6,7]),null);
  update(row); // Seek to a state where the native wall owner exists; the centreline is identical.
  const exterior=mesh('source-exterior');
  assert(exterior);
  assert.equal(mesh('lumen'),undefined);
  assert.equal(exterior.geometry.userData.sourceExteriorTriangles,indices.length/3,'no new source faces are added at the apparent seam or gap');
  assert(exterior.geometry.userData.acceptedLiningTriangles>0,'the ordinary stock exterior keeps its analytic inner lining');
  assert(![...scene.scenarioSurfaces().values()].includes(exterior),'its accepted transport cannot be applied twice');
  scene.group.updateMatrixWorld(true);
  const ray=x=>new THREE.Raycaster(new THREE.Vector3(x,6.25,12),new THREE.Vector3(0,0,-1)).intersectObject(exterior)[0];
  const known=ray(3),transition=ray(4.15),unresolved=ray(5.2),island=ray(9);
  for(const hit of [known,transition,unresolved,island])assert.equal(hit?.point.z,7.75);
  assert.equal(ray(7),undefined,'the detached source-only island remains separated');
  assert.equal(scene.resolve(known,()=>[3,6,7])?.cell,wallOwner);
  assert.equal(scene.resolve(transition,()=>[2,6,6]),null);
  assert.equal(scene.resolve(unresolved,()=>[2,6,6]),null);
  assert.equal(scene.resolve(island,()=>[2,6,6]),null);
  assert.deepEqual(Array.from(exterior.geometry.getAttribute('normal').array.slice(0,3)),[0,0,1]);
  const fromBore=(direction,far)=>new THREE.Raycaster(new THREE.Vector3(3,6.25,6.75),new THREE.Vector3(...direction),0,far).intersectObject(exterior);
  assert.equal(fromBore([1,0,0],1.3).length,0,'the support boundary adds no optical cap in the bore');
  const [inner]=fromBore([0,0,1],.7);
  assert(Math.abs(inner.point.z-7.35)<1e-6);
  assert.equal(scene.resolve(inner,()=>[2,6,6]).cell,sourceCells[0]);
  const sourceVacancyV1={schema:'resectionlab.source-vacancy.v1',sceneId:'coverage',stateId:'transported',
    low:[9,6,7],shape:[1,1,1],vacantRunsLE128:'AAE='};
  const evidence={stateId:'transported',scene:{sceneId:'coverage'},removed:[],moved:[],sourceVacancyV1};
  scene.syncSourceVacancy(evidence);
  assert(ray(9),'vacancy without checked host departure is insufficient');
  const moved={...evidence,moved:[[host,id(14,6,7)]]};
  scene.syncSourceVacancy({...moved,stateId:'wrong-state'});
  assert(ray(9),'a packet tied to a different state cannot omit the estimate');
  scene.syncSourceVacancy(moved,false);
  assert(ray(9),'preview transport preserves the exact source estimate');
  scene.syncSourceVacancy(moved);
  assert.equal(ray(9),undefined);
  assert.equal(scene.resolve(ray(3),()=>[3,6,7]).cell,wallOwner);
  assert.equal(scene.summary().vesselLumenCoverage.vacatedSourceEstimateComponents,1);
  assert.equal(exterior.geometry.userData.acceptedLiningTriangles>0,true);
  const stock=scene.group.getObjectByName('source-vessels:unknown');
  showOrdinary(false);
  assert.equal(mesh('source-exterior'),undefined);
  assert(mesh('lumen'),'explicit section restores the accepted analytic wall');
  assert.deepEqual([...stock.geometry.index.array.slice(-6)],[8,10,9,9,10,11],'inspection retains the source estimate faces');
  showOrdinary(true);
  assert.equal(scene.summary().vesselLumenCoverage.vacatedSourceEstimateComponents,1);
  scene.syncSourceVacancy({...moved,sourceVacancyV1:undefined});
  assert.equal(scene.summary().vesselLumenCoverage.vacatedSourceEstimateComponents,undefined);
  assert.deepEqual([...vessels.wallTriangles],[...indices],'the raw asset retains all original source faces');
  const cut={before:{segmentIndex:0,fraction:.35},after:{segmentIndex:0,fraction:.55}};
  update({...row,cut});
  assert.equal(mesh('source-exterior'),undefined);
  assert(mesh('lumen'));
  assert.equal(scene.summary(true).vesselLumenCoverage.openCuts,1);
  const lateralBreach={id:'accepted-side-entry',station:{segmentIndex:0,fraction:.5},innerRasMm:[3,6.85,6.75],outerRasMm:[3,7,6.75],
    openingRadiusMm:.08,sourceCell:sourceCells[0],flowStatus:'unknown',sealFraction:null};
  update({...row,lateralBreach});
  assert.equal(mesh('source-exterior'),undefined);
  assert(mesh('lumen'));
  update({...row,sourceCells:[null,null,null,null,null],continuity:'source-wall-support-incomplete',unsupportedSpans:[0]},[sourceCells[0]]);
  assert.equal(mesh('source-exterior'),undefined);
  assert.equal(mesh('lumen')?.geometry.index?.count??0,0);
  scene.dispose();
});

test('vessel estimates with source attachment, ambiguous tags or occupied current coordinates stay eligible for display',()=>{
  const sourceFaces=[0,1,2], owner=Uint16Array.of(0,5,4), regions=new Set([4]);
  const positions=[0,0,0, 1,0,0, 0,1,0, 0,0,1, 1,1,0, 1,0,1];
  const make=(faces,cells,points=positions)=>({wallTriangles:Uint32Array.from(faces),
    wallCells:Int32Array.from(cells),wallPositions:Float32Array.from(points)});
  const candidates=(asset,estimates=[0])=>detachedVesselEstimates(asset,sourceFaces,new Set(estimates),owner,regions);
  assert.deepEqual(candidates(make([0,1,2, 2,4,5],[1,0,1,1,1,1])),[],'a mixed path/source triangle preserves the full component');
  const split=[...positions];
  split[11]=0;
  assert.deepEqual(candidates(make([0,1,2, 3,4,5],[1,0,1,1,1,1],split)),[],'an exact split seam is a possible attachment');
  assert.deepEqual(candidates(make(sourceFaces,[1,0,2])),[],'a source vessel owner survives sparse fitted support');
  assert.deepEqual(candidates(make(sourceFaces,[1,-1,1])),[],'a missing wall tag leaves attachment unresolved');
  assert.deepEqual(candidates(make(sourceFaces,[0,0,0])),[],'unlabeled source samples alone never establish a departed host');
  assert.deepEqual(candidates(make(sourceFaces,[1,0,1]),[]),[],'a triangle whose span support is mixed is ineligible');
  const [candidate]=candidates(make(sourceFaces,[1,0,1]));
  const vacancy={stateId:'moved',low:[0,0,0],shape:[1,1,3],vacant:Uint8Array.of(1,1,0)};
  assert(vacatedVesselEstimate(candidate,owner,new Set([1]),vacancy,[1,1,3]));
  assert(!vacatedVesselEstimate(candidate,owner,new Set([1]),{...vacancy,vacant:Uint8Array.of(0,1,0)},[1,1,3]));
  assert(!vacatedVesselEstimate(candidate,owner,new Set([1]),{...vacancy,low:[0,0,1],shape:[1,1,2]},[1,1,3]));
});

test('operative source walls bind to the verified fitted paths, show intact bores, and restore the source when unbound',()=>{
  const grid={shape,affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]};
  const digest='a'.repeat(64);
  const points=[[2,6,6],[6,6,6],[10,6,6],[2,11,6],[6,11,6],[10,11,6]];
  const sourceCells=[id(2,6,6),id(6,6,6),id(10,6,6)];
  const vessels={
    centrelinePoints:Float32Array.from(points.flat()),centrelineSha256:digest,
    centrelineOffsets:Uint32Array.from([0,3,6]),centrelineRadii:new Float32Array(6).fill(1.3),
    segmentKind:new Uint8Array(2),segmentInsideBox:new Uint8Array(2).fill(1),
    wallPositions:Float32Array.from([5,6,7, 7,6,7, 6.8,7,7, 5,11,7, 7,11,7, 6,12,7]),
    wallNormals:Float32Array.from(Array(6).fill([0,0,1]).flat()),
    wallTriangles:Uint32Array.from([0,1,2,3,4,5,2,3,4]),wallSegment:Uint32Array.from([0,0,0,1,1,1]),
    wallCells:Int32Array.from([...sourceCells,id(2,11,6),id(6,11,6),id(10,11,6)]),
  };
  const layer='Angiographic estimate';
  const regions=[{id:4,name:layer,material:'vessel'}];
  const asset={assetName:'vessel-test.npz',grid,vessels,tracts:[],surfaces:new Map(),outlines:{},loadMs:0};
  const scene=new OperativeSourceScene(asset,[{name:layer,displayKind:'vessel'}],[0,0,1],()=>new THREE.MeshStandardMaterial());
  const owner=new Uint16Array(shape[0]*shape[1]*shape[2]);
  for(const cell of vessels.wallCells)owner[cell]=4;
  scene.setOwner(owner,regions);
  const legacyMesh=scene.group.getObjectByName('source-vessels:unknown');
  const view={removed:[],scene:{...grid,regions}};
  const row={id:'verified',sourcePathIndex:0,pointsRasMm:points.slice(0,3),lumenRadiiMm:[1,1,1],wallThicknessMm:.3,sourceCells,cut:null};
  const update=(segments,digestOverride=digest,removed=[])=>scene.update({...view,removed,
    vesselLumenV1:{sourceCentrelineSha256:digestOverride,coverage:{sourcePaths:2,boundPaths:segments.length,excludedPaths:2-segments.length},segments}});
  update([row],'b'.repeat(64));
  assert.equal(legacyMesh.geometry.index.count,9);
  assert.equal(scene.group.getObjectByName('operative-vessel-lumen:verified'),undefined);
  assert.deepEqual(scene.summary().vesselLumenCoverage,{renderedPaths:0,sourcePaths:2});
  update([row]);
  assert.deepEqual(Array.from(legacyMesh.geometry.index.array),[3,4,5,2,3,4]);
  assert.deepEqual(scene.summary().vesselLumenCoverage,{renderedPaths:1,sourcePaths:2});
  const second={...row,id:'also-verified',sourcePathIndex:1,pointsRasMm:points.slice(3),sourceCells:Array.from(vessels.wallCells.slice(3))};
  update([row,second]);
  assert.equal(legacyMesh.geometry.index.count,0);
  const staticWall=scene.group.getObjectByName('operative-vessel-lumen:also-verified');
  const originalWall=scene.group.getObjectByName('operative-vessel-lumen:verified');
  assert.notEqual(originalWall.material,staticWall.material);
  Object.assign(view,{nativeWorldV1:{},episodeDisplay:{episodeId:'e',revision:1,fieldRevisions:{}}});
  update([row,second]);
  assert.equal(originalWall.material,staticWall.material);
  let releases=0;
  staticWall.material.addEventListener('dispose',()=>releases++);
  update([{...row,pointsRasMm:row.pointsRasMm.map(([x,y,z])=>[x,y,z+.2])},second]);
  assert.equal(legacyMesh.geometry.index.count,0,'the displaced fit does not restore an obsolete duplicate exterior');
  assert.equal(scene.group.getObjectByName(staticWall.name),staticWall);
  assert.notEqual(scene.group.getObjectByName(originalWall.name),originalWall);
  assert(!originalWall.parent);
  assert.equal(releases,0,'replacement of one lumen leaves its sibling material alive');
  delete view.nativeWorldV1;
  delete view.episodeDisplay;
  update([row,second]);
  assert.equal(releases,1);
  assert.notEqual(scene.group.getObjectByName(originalWall.name).material,staticWall.material);
  const lateralBreach={id:'accepted-side-entry',station:{segmentIndex:1,fraction:0},innerRasMm:[6,7,6],outerRasMm:[6,7.3,6],
    openingRadiusMm:.11,sourceCell:sourceCells[2],flowStatus:'assumed-research',sealFraction:0};
  update([{...row,lateralBreach},second]);
  const lateral=scene.group.getObjectByName('operative-vessel-lumen:verified');
  scene.group.updateMatrixWorld(true);
  const localRay=(origin,direction,far)=>new THREE.Raycaster(new THREE.Vector3(...origin),new THREE.Vector3(...direction),0,far).intersectObject(lateral);
  assert.equal(localRay([6,8,6],[0,-1,0],1.5).length,0);
  assert(localRay([6.2,8,6],[0,-1,0],1.5).length>0);
  const [channelWall]=localRay([6,7.15,6],[0,0,1],.2);
  assert.equal(scene.resolve(channelWall,(cell)=>sourceCenter(cell,shape,grid.affine)).cell,sourceCells[2]);
  update([{...row,lateralBreach:{...lateralBreach,sealFraction:1}},second]);
  assert.equal(scene.group.getObjectByName(lateral.name),lateral,'teaching flow or seal changes do not rebuild the accepted wall');
  const cut={before:{segmentIndex:0,fraction:.875},after:{segmentIndex:1,fraction:.125}};
  update([{...row,cut}]);
  const mesh=scene.group.getObjectByName('operative-vessel-lumen:verified');
  scene.group.updateMatrixWorld(true);
  const ray=(y)=>new THREE.Raycaster(new THREE.Vector3(6,y,6),new THREE.Vector3(1,0,0),0,1).intersectObject(mesh);
  assert.equal(ray(6).length,0);
  const [rim]=ray(7.15);
  assert(Math.abs(rim.point.x-6.5)<1e-6);
  assert.equal(scene.resolve(rim,(cell)=>sourceCenter(cell,shape,grid.affine)).cell,sourceCells[1]);
  assert.equal(scene.summary().vesselLumenCoverage.openCuts,undefined);
  assert.equal(scene.summary(true).vesselLumenCoverage.openCuts,1);
  assert(![...scene.scenarioSurfaces().values()].includes(mesh),'the accepted RAS opening cannot shift a second time');
  const plane=new THREE.Plane(new THREE.Vector3(0,0,1),-6);
  scene.appearance(()=>true,()=>{},false,[plane]);
  assert.deepEqual(mesh.material.clippingPlanes,[plane]);
  scene.appearance(()=>false,()=>{},false,[plane]);
  assert(!scene.picks.includes(mesh));
  scene.appearance(()=>true,()=>{},false,[plane]);
  update([{...row,unresolvedSourceSpans:[1]}]);
  scene.group.updateMatrixWorld(true);
  const [estimatedFace]=new THREE.Raycaster(new THREE.Vector3(6.5,8.7,4),new THREE.Vector3(0,0,1)).intersectObject(legacyMesh);
  assert(estimatedFace,'the unsupported source-only continuation stays visible');
  assert.equal(scene.resolve(estimatedFace,(cell)=>sourceCenter(cell,shape,grid.affine)),null,'source-only continuation has no direct pick authority');
  const authoritative=scene.group.getObjectByName(mesh.name);
  assert.equal(new THREE.Raycaster(new THREE.Vector3(8,8,6),new THREE.Vector3(0,-1,0),0,3).intersectObject(authoritative).length,0);
  update([{...row,cut,sourceCells:[sourceCells[0],null,sourceCells[2]],
    continuity:'source-wall-support-incomplete',unsupportedSpans:[1]}],digest,[sourceCells[1]]);
  assert.deepEqual(Array.from(legacyMesh.geometry.index.array),[3,4,5],'a mixed original face cannot fill an erased span');
  assert.equal(scene.summary(true).vesselLumenCoverage.openCuts,1,'the genuinely retained half still has its accepted transection rim');
  const retained=scene.group.getObjectByName(mesh.name);
  assert(retained);
  assert.notEqual(retained,mesh);
  update([{...row,cut,sourceCells:[null,null,null],continuity:'source-wall-support-removed',unsupportedSpans:[0,1]}],digest,sourceCells);
  assert.equal(scene.group.getObjectByName(mesh.name),undefined,'the accepted erasure removes the live analytic wall');
  assert(!scene.picks.includes(retained));
  assert.deepEqual(Array.from(legacyMesh.geometry.index.array),[3,4,5],'neither the prior complete tube nor its mixed sliver can return');
  assert.deepEqual(scene.summary(true).vesselLumenCoverage,{renderedPaths:0,sourcePaths:2,openCuts:0});
  update([row]);
  assert(scene.group.getObjectByName(mesh.name),'seeking to the earlier accepted state restores that state’s wall');
  scene.update(view);
  assert.equal(legacyMesh.geometry.index.count,9);
  assert.equal(scene.group.getObjectByName(mesh.name),undefined);
  assert.equal(scene.summary().vesselLumenCoverage,undefined);
  scene.dispose();
});

test('the source scene replaces the voxel layers, moves a flap and resolves picks to engine cells', () => {
  // Skin over a hinged scalp body; a removed brain cell clips the cortex.
  const skin = sheet(21, 12.4), cortex = sheet(21, 6.4);
  const ras = (p) => voxelToRas(p, affine);
  const rasNormals = (n) => { const out = new Float32Array(n.length); for (let i = 0; i < n.length; i += 3) for (let a = 0; a < 3; a++) out[i + a] = affine[a][0] * n[i] + affine[a][1] * n[i + 1] + affine[a][2] * n[i + 2]; return out; };
  const cellOf = (p) => Int32Array.from({length: p.length / 3}, (_, v) => id(...[0, 1, 2].map((a) => Math.round(p[3 * v + a]))));
  const edge = Float32Array.from({length: skin.positions.length / 3}, (_, v) => skin.positions[3 * v] - 10.3);
  const surfaces = new Map([
    ['skin', {name: 'skin', layers: ['Scalp skin'], body: 'scalp', origin: 'acquired', positions: ras(skin.positions), normals: rasNormals(skin.normals), triangles: skin.triangles,
      cells: cellOf(skin.positions), ownerCells: cellOf(skin.positions), bodyCode: Uint8Array.from(edge, (e) => (e > 0 ? 1 : 0)), bodyEdgeMm: edge}],
    ['pial', {name: 'pial', layers: ['Cerebral cortex'], body: null, origin: 'estimated', positions: ras(cortex.positions), normals: rasNormals(cortex.normals), triangles: cortex.triangles,
      cells: cellOf(cortex.positions), ownerCells: cellOf(cortex.positions)}],
  ]);
  const asset = {caseHash: 'h', assetName: 'a.npz', grid: {shape, affine}, surfaces, outlines: {}, vessels: null, tracts: [], loadMs: 0};
  const layers = [{name: 'Scalp skin', displayKind: 'scalp'}, {name: 'Subcutaneous tissue and galea', displayKind: 'galea'}, {name: 'Cerebral cortex', displayKind: 'grayMatter'}, {name: 'Deep gray matter'}];
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
  assert.deepEqual([...scene.replaced].sort(), ['Cerebral cortex', 'Scalp skin']);
  const cells = [];
  for (let x = 11; x < 21; x++) for (let y = 1; y < 22; y++) for (let z = 11; z < 13; z++) cells.push(id(x, y, z));
  const rest = cells.map((cell) => sourceCenter(cell, shape, affine));
  const lift = rest.map((p) => [p[0], p[1], p[2] + 5]);
  const body = (centersMm) => ({cells, centersMm, cutCells: [], seamEdges: [], cutCount: 1, edgeCount: 1});
  const owner = new Uint16Array(shape[0] * shape[1] * shape[2]);
  for (let x = 0; x < shape[0]; x++) for (let y = 0; y < shape[1]; y++) for (let z = 0; z < 8; z++) owner[id(x, y, z)] = 7;
  const view = (centersMm, removed = []) => ({scene: {shape, affine, regions: [{id: 7, name: 'Cerebral cortex', material: 'soft_tissue'}]}, removed,
    operativeExposureV1: {bodies: {scalp: body(centersMm), bone: body(rest), dura: body(rest)}}});
  scene.setOwner(owner, [{id: 7, name: 'Cerebral cortex', material: 'soft_tissue'}]);
  scene.update(view(rest));
  scene.appearance(() => true, () => {}, false, []);
  const names = scene.picks.map((m) => m.name);
  assert.ok(names.includes('source-surface:skin') && !names.some((n) => n.startsWith('source-flap')));
  const block = [];
  for (let x = 7; x < 10; x++) for (let y = 7; y < 10; y++) for (let z = 5; z < 8; z++) block.push(id(x, y, z));
  scene.update(view(lift, block));
  const flap = scene.group.getObjectByName('source-flap:skin');
  assert.ok(flap?.visible && !scene.group.getObjectByName('source-surface:skin').visible);
  const z = flap.geometry.getAttribute('position').array;
  // Flap vertices moved 5 mm outward (the slab is lifted rigidly).
  for (let v = 0; v < z.length / 3; v++) assert.ok(Math.abs(z[3 * v + 2] - 17.4) < 1e-3 || z[3 * v] < 11.5, `vertex ${v}`);
  // Exposure summaries compact the remaining centers after a cut. A stale array offset
  // can either follow another cell or fall off the end of the new transport.
  const gone = cells.filter((_, i) => i < 60 || i >= cells.length - 60);
  const compact = view(lift, [...block, ...gone]);
  const scalp = compact.operativeExposureV1.bodies.scalp;
  scalp.removedCells = gone;
  scalp.cells = cells.filter(cell => !gone.includes(cell)).reverse();
  scalp.centersMm = scalp.cells.map(cell => {
    const [x,y,z] = sourceCenter(cell, shape, affine);
    return [x, y, z + 5 + .05 * x];
  });
  const originalIndex = flap.geometry.index.array.slice();
  scene.update(compact);
  const reopened = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
  reopened.setOwner(owner, compact.scene.regions);
  reopened.update(compact);
  const restored = reopened.group.getObjectByName('source-flap:skin').geometry;
  assert.ok(flap.geometry.index.count < originalIndex.length, 'fully removed source triangles are absent');
  assert.deepEqual(flap.geometry.index.array, restored.index.array);
  for (const attribute of ['position','normal','finishRestOffset'])
    assert.deepEqual(flap.geometry.getAttribute(attribute).array, restored.getAttribute(attribute).array, attribute);
  reopened.dispose();
  scene.update(view(lift, block));
  assert.deepEqual(flap.geometry.index.array, originalIndex);
  assert.ok(scene.cavity.removed([8, 8, 6.4]) && !scene.cavity.removed([12, 8, 6.4]));
  // A hit on the cortex resolves to the engine cell of the nearest vertex and its owner layer.
  const mesh = scene.group.getObjectByName('source-surface:pial');
  mesh.updateMatrixWorld(true);
  const point = new THREE.Vector3(12.2, 9.1, 6.4).applyMatrix4(mesh.matrixWorld);
  const index = mesh.geometry.index.array;
  const hit = {object: mesh, point, face: {a: index[0], b: index[1], c: index[2]}};
  const near = (11 * 21 + 8) * 3;
  hit.face = {a: index[near * 2], b: index[near * 2 + 1], c: index[near * 2 + 2]};
  const resolved = scene.resolve(hit, (cell) => sourceCenter(cell, shape, affine));
  assert.ok(resolved && resolved.layer === 'Cerebral cortex');
  assert.equal(owner[resolved.cell], 7);
  // A conditioned surface triangle may survive with only some of its bound
  // cells. Such a hit can select the other retained owner, never the removed one.
  scene.update(view(lift, [...block, resolved.cell]));
  const retained = scene.resolve(hit, (cell) => sourceCenter(cell, shape, affine));
  assert.ok(retained && retained.cell !== resolved.cell);
  // Brain-shift and injury displays act on the source cortex under the layer's name; head layers are not offered.
  const shifted = scene.scenarioSurfaces();
  assert.equal(shifted.get('Cerebral cortex').name, 'source-surface:pial');
  assert.equal(shifted.has('Scalp skin'), false);
  scene.dispose();
});

test('accepted drilling opens both source tables and their picks, with fixed and transported cut walls', () => {
  const surfaces = new Map();
  for (const [name, layer, body, height, boundZ] of [
    ['skullOuter','Cortical bone','bone',11.7,11], ['skullInner','Cortical bone','bone',8.3,9],
    ['skin','Scalp skin','scalp',12.1,12], ['dura','Dura','dura',8,8],
  ]) {
    const {positions, normals, triangles} = sheet(19,height);
    const cells = Int32Array.from({length:positions.length/3}, (_,v)=>id(positions[3*v],positions[3*v+1],boundZ));
    const edges = Float32Array.from(cells,(_,i)=>positions[3*i]-10.5);
    surfaces.set(name,{name, layers:body === 'bone' ? [layer, 'Diploe'] : [layer],body,positions:voxelToRas(positions,affine), normals,triangles,cells,ownerCells:cells,
      bodyEdgeMm:edges,bodyCode:Uint8Array.from(edges,e=>Number(e>0))});
  }
  const layers = [{name:'Cortical bone',displayKind:'skull'},{name:'Diploe',displayKind:'diploe'},
    {name:'Scalp skin',displayKind:'scalp'},{name:'Dura',displayKind:'dura'}];
  const asset = {surfaces,grid:{shape,affine},outlines:{},tracts:[],vessels:null};
  const scene = new OperativeSourceScene(asset,layers,[0,0,1],()=>new THREE.MeshStandardMaterial({side:THREE.DoubleSide}));
  const owner = new Uint16Array(shape.reduce((a,b)=>a*b));
  const flapCells = [];
  for (let x=1;x<=19;x++) for (let y=1;y<=19;y++) for (let z=9;z<=11;z++) {
    owner[id(x,y,z)] = z===10?5:4;
    if (x>=11) flapCells.push(id(x,y,z));
  }
  for(let x=1;x<=19;++x) for(let y=1;y<=19;++y) owner[id(x,y,8)]=6;
  const regions = [{id:4,name:'Cortical bone',material:'bone'},{id:5,name:'Diploe',material:'bone'},{id:6,name:'Dura',material:'membrane'}];
  scene.setOwner(owner,regions);
  const centre = cell=>sourceCenter(cell,shape,affine);
  const update = (removed,dz=0) => {
    const bone = {cells:flapCells,centersMm:flapCells.map(cell=>{
      const p=centre(cell);return [p[0],p[1],p[2]+dz];
    }),cutCells:[],seamEdges:[],cutCount:0,edgeCount:1};
    scene.update({scene:{regions,shape,affine},removed,operativeExposureV1:{bodies:{bone}}});
    scene.group.updateMatrixWorld(true);
  };
  const pick = (name,x,y) => {
    const mesh = scene.group.getObjectByName(name);
    assert.ok(mesh.visible);
    const from = new THREE.Vector3(...voxelToRas(Float32Array.of(x,y,19),affine));
    const [hit] = new THREE.Raycaster(from,new THREE.Vector3(0,0,-1)).intersectObject(mesh);
    return hit?scene.resolve(hit,centre):null;
  };
  const outer = 'source-surface:skullOuter', inner = 'source-surface:skullInner';
  // A 2 x 2 column pilot (the cut is drawn as smooth columns through the vault) and a second one on the flap.
  const column = (x,y)=>[11,10,9].map(z=>id(x,y,z));
  const pilot = [7,8].flatMap(x=>[7,8].flatMap(y=>column(x,y)));
  const larger = [...pilot,...[14,15].flatMap(x=>[7,8].flatMap(y=>column(x,y)))];
  update([]);
  assert.equal(pick(outer,8.1,8.1).cell,id(8,8,11));
  update(pilot.filter(cell=>cell%shape[2]===11));
  // The tables are cut by geometry: the outer table has a hole, the inner table under a partial cut does not.
  assert.equal(pick(outer,7.6,7.6),null);
  assert.equal(pick(inner,7.6,7.6).cell,id(8,8,9));
  update(pilot);
  assert.equal(pick(inner,7.6,7.6),null);
  assert.ok(pick(outer,14.1,8.1));
  assert.ok(pick('source-surface:skin',7.6,7.6));
  assert.equal(scene.group.getObjectByName('source-surface:dura').visible,false);
  assert.equal(pick('source-retained:dura',7.6,7.6).cell,id(8,8,8));
  // No fragment clip decides the rim.
  const outerMesh = scene.group.getObjectByName(outer);
  assert.equal(outerMesh.userData.removalClip.uniforms.uCavityOn.value, false);
  // The cut wall: a ruled strip between the outer and inner contours, sharing their vertices.
  const fixedWall = scene.group.getObjectByName('source-drilled-wall:fixed');
  assert.ok(fixedWall && fixedWall.userData.faceCells.every(cell=>cell<0||(owner[cell]===4||owner[cell]===5)&&!pilot.includes(cell)));
  const rim = scene.boneRim, key = (p,i)=>[0,1,2].map(a=>p[3*i+a].toFixed(4)).join();
  const wallKeys = new Set(Array.from({length:fixedWall.geometry.getAttribute('position').count},(_,i)=>key(fixedWall.geometry.getAttribute('position').array,i)));
  for (const part of [rim.outer, rim.inner]) for (const chain of contourChains(part)) for (const v of chain.vertices) assert.ok(wallKeys.has(key(part.positions,v)), 'contour vertex in the wall');
  assert.equal(fixedWall.material.userData.cutFace, 'bone');
  const sideRayOrigin = new THREE.Vector3(...centre(id(8, 8, 10)));
  const sideRayDirection = new THREE.Vector3(...centre(id(9, 8, 10))).sub(sideRayOrigin).normalize();
  // The low-passed 2 x 2 pilot is drawn as a round hole: the pick is the retained bone cell just behind
  // the hit point, at the hit's depth (z = 10, diploe), beside the pilot.
  const [wallHit] = new THREE.Raycaster(sideRayOrigin, sideRayDirection).intersectObject(fixedWall);
  const wallPick = scene.resolve(wallHit, centre);
  const [px, py, pz] = [Math.floor(wallPick.cell / (shape[1] * shape[2])), Math.floor(wallPick.cell / shape[2]) % shape[1], wallPick.cell % shape[2]];
  assert.ok(!pilot.includes(wallPick.cell) && pz === 10 && px >= 8 && px <= 9 && py >= 7 && py <= 9, String([px, py, pz]));
  assert.equal(wallPick.layer, 'Diploe');
  // The hit lies in the middle of the 3 mm column: inside the diploe band of the cut face.
  const at = (name, hit) => THREE.Triangle.getInterpolatedAttribute(fixedWall.geometry.getAttribute(name), hit.face.a, hit.face.b, hit.face.c, hit.barycoord, new THREE.Vector3()).x;
  const depth = at('cutDepth', wallHit), total = at('cutTotal', wallHit), bands = cutFaceBands('bone', total);
  // The bands follow the drawn tables (outer 11.7, inner 8.3: the asset thickness 3.4 at this site).
  assert.ok(Math.abs(total - 3.4) < .3 && depth > bands.outer && depth < bands.inner, `${depth} of ${total}`);
  update(larger);
  assert.equal(pick(outer,14.6,7.6),null);
  // The flap is lifted: the fixed table is cut by geometry, the flap keeps a hole drilled on it, and the
  // flap's own edge strip travels with it.
  update(larger,3);
  const flapWall = scene.group.getObjectByName('source-drilled-wall:flap');
  assert.ok(flapWall && flapWall.material.userData.cutFace === 'bone');
  const flapRest = flapWall.matrixWorld.clone(), fixedRest = scene.group.getObjectByName('source-drilled-wall:fixed').matrixWorld.clone();
  assert.equal(pick('source-fixed:skullOuter',7.6,7.6),null);
  assert.equal(pick('source-flap:skullOuter',14.6,7.6),null);
  assert.ok(pick('source-flap:skullOuter',16.1,8.1));
  assert.ok(pick('source-fixed:skullOuter',4.1,8.1));
  assert.ok(fixedRest.equals(scene.group.getObjectByName('source-drilled-wall:fixed').matrixWorld));
  update([]);
  assert.ok(pick(outer,7.6,7.6));
  assert.equal(scene.summary().boneCutWallTriangles,0);
  assert.ok(flapRest);
  scene.dispose();
});

test('tip proximity on source surfaces measures to the tube wall and names an unknown vessel kind', async () => {
  const {sourceTipProximity} = await import('./tipProximity.ts');
  const vessels = {centrelinePoints: Float32Array.from([0, 0, 0, 0, 10, 0, 30, 0, 0, 30, 5, 0]), centrelineRadii: Float32Array.from([1, 1, 2, 2]),
    centrelineOffsets: Uint32Array.from([0, 2, 4]), segmentKind: Uint8Array.from([0, 1])};
  const tracts = [{bundle: 'CSTs', points: Float32Array.from([5, 0, 0, 9, 0, 0])}];
  const slots = {right: {instrument: 'cusa', position: [3, 0, 0], inserted: true}};
  const near = sourceTipProximity(slots, 'right', {vessels, tracts});
  assert.equal(near.vessel.name, 'Vessel (kind unknown)');
  assert.ok(Math.abs(near.vessel.distanceMm - 2) < 1e-6);
  assert.ok(Math.abs(near.tract.distanceMm - 2) < 1e-6);
  const artery = sourceTipProximity({right: {...slots.right, position: [26, 0, 0]}}, 'right', {vessels, tracts: []});
  assert.equal(artery.vessel.name, 'Artery');
  assert.equal(artery.tract, null);
});

test('a dura held to the engine cells is drawn over every column that holds one and over none that does not', () => {
  const whole = sheet(19, 8.4), hole = (x, y) => x >= 8 && x <= 11 && y >= 6 && y <= 10;
  // The surface builder keeps a face only where dura cells are: the sheet has a 4 x 5 column hole (a sinus, a tumour against bone).
  const open = [], at = (v, a) => Math.round(whole.positions[3 * v + a]);
  for (let t = 0; t < whole.triangles.length; t += 3) if (![0, 1, 2].some(k => hole(at(whole.triangles[t + k], 0), at(whole.triangles[t + k], 1)))) open.push(...whole.triangles.subarray(t, t + 3));
  const cells = Int32Array.from({length: whole.positions.length / 3}, (_, v) => id(at(v, 0), at(v, 1), 8));
  const layers = [{name: 'Dura (assumed)', displayKind: 'dura'}], regions = [{id: 6, name: 'Dura (assumed)', material: 'dura'}];
  const owner = new Uint16Array(shape.reduce((a, b) => a * b));
  for (let x = 1; x <= 19; x++) for (let y = 1; y <= 19; y++) if (!hole(x, y)) owner[id(x, y, 8)] = 6;
  const drawn = (heldByCells, declared = regions) => {
    const surface = {name: 'dura', layers: ['Dura (assumed)'], body: 'dura', origin: 'assumed', heldByCells, positions: voxelToRas(whole.positions, affine), normals: whole.normals, triangles: heldByCells ? Uint32Array.from(open) : whole.triangles,
      cells, ownerCells: cells, bodyCode: new Uint8Array(cells.length), bodyEdgeMm: new Float32Array(cells.length).fill(-50)};
    const scene = new OperativeSourceScene({surfaces: new Map([['dura', surface]]), grid: {shape, affine}, outlines: {}, tracts: [], vessels: null}, layers, [0, 0, 1],
      () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
    scene.setOwner(owner, declared);
    scene.update({scene: {regions: declared, shape, affine}, removed: []});
    scene.group.updateMatrixWorld(true);
    const meshes = [];
    scene.group.traverse(o => { if (o.isMesh && o.visible) meshes.push(o); });
    const over = (x, y) => new THREE.Raycaster(new THREE.Vector3(...voxelToRas(Float32Array.of(x, y, 19), affine)), new THREE.Vector3(0, 0, -1)).intersectObjects(meshes).length > 0;
    const rows = [];
    for (let x = 2; x <= 18; x++) for (let y = 2; y <= 18; y++) rows.push({engine: owner[id(x, y, 8)] === 6, drawn: over(x + .1, y + .2)});
    scene.dispose();
    return rows;
  };
  const held = drawn(true);
  assert.ok(held.some(row => !row.engine));
  assert.equal(held.filter(row => !row.engine && row.drawn).length, 0, 'no membrane where no tool meets one');
  assert.ok(held.every(row => row.engine === row.drawn));
  // Even an older cached sheet has no right to bridge a gap in the material.
  assert.ok(drawn(undefined).every(row => row.engine === row.drawn));
  assert.ok(drawn(undefined, []).every(row => !row.drawn), 'an unnamed grid does not establish assumed dura');
});

test('the asset says whether its dura is held to the engine cells', async () => {
  const {loadOperativeSourceSurfaces} = await import('../operative-source-surfaces.ts');
  const plane = sheet(3), n = plane.positions.length / 3;
  const values = {positions: plane.positions, normals: plane.normals, triangles: plane.triangles, cells: new Int32Array(n), ownerCells: new Int32Array(n), body: new Uint8Array(n), bodyEdgeMm: new Float32Array(n)};
  const arrays = Object.fromEntries(Object.entries(values).map(([key, v]) => [key, {data: new Uint8Array(v.buffer), dtype: v.constructor.name.replace('Array', '').toLowerCase(),
    shape: v.length === n ? [n] : [v.length / 3, 3], byteOrder: 'little', order: 'C', byteLength: v.byteLength, sha256: 'a'.repeat(64)}]));
  const load = async (sheet) => (await loadOperativeSourceSurfaces({readAsset: async () => { throw Error('inline'); }, operativeSourceSurfaces: async () => ({caseHash: 'h', status: 'available', arrays,
    header: {workingGrid: {shape, affine}, surfaces: [{name: 'dura', layers: ['Dura'], body: 'dura', arrays: Object.fromEntries(Object.keys(values).map(key => [key, key])), provenance: {origin: 'assumed', sheet}}]}})}, 'h'))
    .asset.surfaces.get('dura').heldByCells;
  assert.equal(await load({heldByCellsMm: 1.5, holes: 'open'}), true);
  assert.equal(await load({holesClosed: 3}), undefined);
});

test('kerf walls carry their depth for layered cut faces and the scalp wound edge gapes', () => {
  const {positions, normals, triangles} = sheet();
  const loop = Float32Array.from([5, 5, 6.4, 17, 5, 6.4, 17, 17, 6.4, 5, 17, 6.4]);
  const inner = new PlanarLoop(loop, [0, 0, 1]);
  const value = Float32Array.from({length: positions.length / 3}, (_, v) => inner.query(positions.subarray(3 * v, 3 * v + 3)).distance);
  const {fixed} = splitSheet(positions, normals, triangles, value, 1.1);
  const straight = kerfWall(fixed, inner, [0, 0, 1]);
  for (let v = 0; v < straight.positions.length / 6; v++) {
    assert.equal(straight.cutDepth[2 * v], 0);
    assert.ok(Math.abs(straight.cutDepth[2 * v + 1] - 4) < 1e-4 && Math.abs(straight.cutTotal[2 * v] - 4) < 1e-4);
  }
  // With a bevel, each bottom vertex steps toward the inner outline (the skin retracts more than the galea).
  const gaping = kerfWall(fixed, inner, [0, 0, 1], 0, 0.8);
  let moved = 0;
  for (let v = 0; v < gaping.positions.length / 6; v++) {
    const top = gaping.positions.subarray(6 * v, 6 * v + 3), bottom = gaping.positions.subarray(6 * v + 3, 6 * v + 6);
    const step = Math.hypot(bottom[0] - top[0], bottom[1] - top[1]);
    assert.ok(step <= 0.8 + 1e-5 && Math.abs(bottom[2] - 6.4) < 1e-4);
    const before = -inner.query(top).distance, after = -inner.query(bottom).distance;
    if (step > 0.5) { moved++; assert.ok(after < before - 0.4, `vertex ${v} ${before} ${after}`); }
  }
  assert.ok(moved > 0);
});

test('a thin sheet edge wall drops the membrane thickness down its normal', async () => {
  const {sheetEdgeWall} = await import('./sourceSurfaceGeometry.ts');
  const {positions, normals, triangles} = sheet();
  const value = Float32Array.from({length: positions.length / 3}, (_, v) => positions[3 * v] - 10.3);
  const {flap} = splitSheet(positions, normals, triangles, value, 0.3);
  const wall = sheetEdgeWall(flap, 0.6);
  assert.ok(wall.indices.length > 0);
  for (let v = 0; v < wall.positions.length / 6; v++) {
    assert.ok(Math.abs(wall.positions[6 * v + 2] - wall.positions[6 * v + 5] - 0.6) < 1e-5);
    assert.equal(wall.cutDepth[2 * v], 0);
    assert.ok(Math.abs(wall.cutTotal[2 * v + 1] - 0.6) < 1e-6);
  }
});

test('cut-face layers keep adult proportions and the finishes key their own programs', async () => {
  const {cutFaceBands, cutFaceFinish, duraSheetFinish, boneSurfaceFinish} = await import('./sourceCutFace.ts');
  const bone = cutFaceBands('bone', 6);
  // Outer table about 2 mm, inner table about 1.2 mm, diploe between.
  assert.ok(bone.outer > 1.5 && bone.outer < 2.3 && 6 - bone.inner > 0.9 && 6 - bone.inner < 1.6 && bone.inner > bone.outer);
  const thin = cutFaceBands('bone', 2);
  assert.ok(thin.outer < thin.inner && thin.inner < 2);
  const scalp = cutFaceBands('scalp', 6);
  assert.ok(scalp.outer >= 1.5 && scalp.outer <= 2.2 && scalp.inner > 4 && scalp.inner < 6);
  for (const [install, pattern] of [[(m) => cutFaceFinish(m, 'bone'), /cut-face-v2-bone/], [duraSheetFinish, /dura-sheet/], [boneSurfaceFinish, /bone-surface/]]) {
    const material = new THREE.MeshStandardMaterial();
    install(material);
    install(material);
    assert.match(material.customProgramCacheKey(), pattern);
    assert.equal(material.customProgramCacheKey().match(pattern).length, 1);
    // The shader compiles its replacements into the standard program.
    const shader = {uniforms: {}, vertexShader: THREE.ShaderLib.standard.vertexShader, fragmentShader: THREE.ShaderLib.standard.fragmentShader};
    material.onBeforeCompile(shader, null);
    assert.ok(!shader.fragmentShader.includes('undefined'));
    assert.equal((shader.vertexShader.match(/attribute vec3 finishRestOffset/g) ?? []).length <= 1, true);
  }
});

test('vessels of unknown kind are drawn red-violet, distinct from arteries and veins and not neutral', async () => {
  const {SOURCE_VESSEL_COLORS} = await import('./operativeSourceScene.ts');
  const hsl = (hex) => new THREE.Color(hex).getHSL({});
  const unknown = hsl(SOURCE_VESSEL_COLORS.unknown), artery = hsl(SOURCE_VESSEL_COLORS.artery), vein = hsl(SOURCE_VESSEL_COLORS.vein);
  assert.ok(unknown.s > 0.25, 'saturated enough to read as a vessel');
  // Red-violet: hue between magenta and red, away from the artery red and the vein blue.
  assert.ok(unknown.h > 0.85 && unknown.h < 0.98, `hue ${unknown.h}`);
  assert.ok(Math.abs(unknown.h - artery.h) > 0.05 && Math.abs(unknown.h - vein.h) > 0.2);
});

test('the source scene draws the dural cut edge and moves it with the reflected leaf', () => {
  const dura = sheet(21, 9.4), bone = sheet(21, 11.4);
  const ras = (p) => voxelToRas(p, affine);
  const rasNormals = (n) => { const out = new Float32Array(n.length); for (let i = 0; i < n.length; i += 3) for (let a = 0; a < 3; a++) out[i + a] = affine[a][0] * n[i] + affine[a][1] * n[i + 1] + affine[a][2] * n[i + 2]; return out; };
  const cellOf = (p) => Int32Array.from({length: p.length / 3}, (_, v) => id(...[0, 1, 2].map((a) => Math.round(p[3 * v + a]))));
  const edge = Float32Array.from({length: dura.positions.length / 3}, (_, v) => dura.positions[3 * v] - 10.3);
  const surfaces = new Map([
    ['dura', {name: 'dura', layers: ['Dura (assumed)'], body: 'dura', origin: 'assumed', positions: ras(dura.positions), normals: rasNormals(dura.normals), triangles: dura.triangles,
      cells: cellOf(dura.positions), ownerCells: cellOf(dura.positions), bodyCode: Uint8Array.from(edge, (e) => (e > 0 ? 3 : 0)), bodyEdgeMm: edge}],
    ['skullOuter', {name: 'skullOuter', layers: ['Skull cortical bone'], body: 'bone', origin: 'estimated', positions: ras(bone.positions), normals: rasNormals(bone.normals), triangles: bone.triangles,
      cells: cellOf(bone.positions), ownerCells: cellOf(bone.positions), bodyCode: new Uint8Array(bone.positions.length / 3), bodyEdgeMm: new Float32Array(bone.positions.length / 3).fill(-50)}],
  ]);
  const asset = {caseHash: 'h', assetName: 'a.npz', grid: {shape, affine}, surfaces, outlines: {}, vessels: null, tracts: [], duraThicknessMm: 0.7, loadMs: 0};
  const layers = [{name: 'Dura (assumed)', displayKind: 'dura'}, {name: 'Skull cortical bone', displayKind: 'skull'}];
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
  assert.ok(scene.group.getObjectByName('source-surface:skullOuter').material.userData.boneSurface);
  assert.ok(scene.group.getObjectByName('source-surface:dura').material.userData.duraSheet);
  const cells = [];
  for (let x = 11; x < 21; x++) for (let y = 1; y < 22; y++) cells.push(id(x, y, 9));
  const rest = cells.map((cell) => sourceCenter(cell, shape, affine));
  const body = (centersMm) => ({cells, centersMm, cutCells: [], seamEdges: [], cutCount: 1, edgeCount: 1});
  const lift = rest.map((p) => [p[0], p[1], p[2] + 4]);
  const view = (centersMm) => ({scene: {shape, affine, regions: []}, removed: [],
    operativeExposureV1: {bodies: {scalp: body(rest), bone: body(rest), dura: body(centersMm)}}});
  scene.update(view(lift));
  scene.appearance(() => true, () => {}, false, []);
  const flapEdge = scene.group.getObjectByName('source-kerf-wall:dura:flap'), fixedEdge = scene.group.getObjectByName('source-kerf-wall:dura:fixed');
  assert.ok(flapEdge?.visible && fixedEdge?.visible);
  assert.equal(flapEdge.material.userData.cutFace, 'dura');
  const total = fixedEdge.geometry.getAttribute('cutTotal').array;
  assert.ok(Math.abs(total[0] - 0.7) < 1e-5, 'the asset thickness is drawn');
  // Before an owner is supplied this is source geometry at its recorded height.
  const z = flapEdge.geometry.getAttribute('position').array;
  for (let v = 0; v < z.length / 3; v += 2) assert.ok(Math.abs(z[3 * v + 2] - 13.4) < 1e-3, `edge vertex ${v} at ${z[3 * v + 2]}`);
  const owner = new Uint16Array(shape.reduce((a,b)=>a*b));
  for (let x=1;x<21;x++) for (let y=1;y<22;y++) owner[id(x,y,9)]=6;
  const regions = [{id:6,name:'Dura (assumed)',material:'membrane'}];
  scene.setOwner(owner,regions);
  const at = view(lift);
  at.scene.regions = regions;
  scene.update(at);
  scene.group.updateMatrixWorld(true);
  assert.ok(!flapEdge.visible && !fixedEdge.visible);
  const ray = new THREE.Raycaster(new THREE.Vector3(...sourceCenter(id(14,10,18),shape,affine)),new THREE.Vector3(0,0,-1));
  const [hit] = ray.intersectObject(scene.group.getObjectByName('source-retained-flap:dura'));
  assert.equal(hit.distance,4.5);
  assert.equal(scene.resolve(hit,()=>{throw Error('rest centre');}).cell,id(14,10,9));
  assert.equal(ray.intersectObject(scene.group.getObjectByName('source-retained:dura')).length,0);
  scene.dispose();
});

test('the whole-head skin outside the working grid is split off as static context', async () => {
  const {splitOutsideGrid} = await import('./operativeSourceScene.ts');
  const {positions, normals, triangles} = sheet(5);
  // The first two rows of vertices lie outside the grid.
  const cells = Int32Array.from({length: positions.length / 3}, (_, v) => (Math.floor(v / 5) < 2 ? -1 : v));
  const surface = {name: 'skin', layers: [], body: 'scalp', origin: 'acquired', positions, normals, triangles, cells, ownerCells: cells};
  const {inside, outside} = splitOutsideGrid(surface);
  assert.equal(inside.positions, positions, 'per-vertex bindings still index the same vertices');
  assert.equal(inside.triangles.length + outside.triangles.length, triangles.length);
  for (let i = 0; i < inside.triangles.length; i += 3) assert.ok([0, 1, 2].some((k) => cells[inside.triangles[i + k]] >= 0));
  assert.equal(outside.positions.length / 3, 10);
  assert.ok(Math.max(...outside.triangles) < 10);
  assert.equal(splitOutsideGrid({...surface, cells: Int32Array.from(cells, (c, v) => v)}).outside, null);
});

test('a dural leaf folds by the engine bend profile, joined at its hinge and turned fully beyond the bend', async () => {
  const {hingeFoldProfile, foldVertices, foldAngle} = await import('./sourceSurfaceGeometry.ts');
  // Engine cells of a one-cell sheet at z = 0, hinge along y at x = 0, turned up toward +z:
  // 0 at the hinge, ramping to 1.4 rad over 4 mm, then rigid.
  const turn = (d) => 1.4 * Math.min(1, d / 4);
  const rest = [], current = [];
  for (let x = 0.5; x < 20; x += 1) for (let y = -5; y <= 5; y += 1) {
    const a = turn(x);
    rest.push({x, y, z: 0});
    current.push({x: x * Math.cos(a), y, z: x * Math.sin(a)});
  }
  const fold = hingeFoldProfile(rest, current, [0, 0, 0], [0, 1, 0], [0, 0, 1]);
  assert.ok(fold && fold.perp[0] > 0.99);
  assert.equal(foldAngle(fold, -2), 0);
  assert.ok(Math.abs(Math.abs(foldAngle(fold, 15)) - 1.4) < 1e-6);
  assert.ok(Math.abs(Math.abs(foldAngle(fold, 2)) - 0.7) < 0.12);
  const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
  const vertices = Float32Array.from([-1, 0, 0, 0, 2, 0, 12, 0, 0]), normals = Float32Array.from([0, 0, 1, 0, 0, 1, 0, 0, 1]);
  const out = new Float32Array(9), outNormals = new Float32Array(9);
  foldVertices(fold, vertices, normals, identity, out, outNormals);
  // Behind the hinge nothing moves; far out the leaf is turned 1.4 rad up, like the engine cells.
  assert.deepEqual([...out.subarray(0, 6)], [-1, 0, 0, 0, 2, 0]);
  assert.ok(Math.abs(out[6] - 12 * Math.cos(1.4)) < 1e-4 && Math.abs(out[8] - 12 * Math.sin(1.4)) < 1e-4);
  // Its inner (formerly brain-facing) side now faces back over the hinge.
  assert.ok(outNormals[6] < -0.9);
});

test('a column cut through the vault opens below its last removed cell; a one-cell remnant is reported, flap columns are left alone', () => {
  const shape = [3, 3, 8], [, ny, nz] = shape, at = (x, y, z) => (x * ny + y) * nz + z;
  const owner = new Uint16Array(3 * 3 * 8);
  for (let x = 0; x < 3; x++) for (let y = 0; y < 3; y++) for (let z = 2; z <= 5; z++) owner[at(x, y, z)] = 7;
  const removed = new Set([at(1, 1, 2), at(1, 1, 3), at(1, 1, 4), at(1, 1, 5), at(1, 2, 3), at(1, 2, 4), at(1, 2, 5), at(0, 0, 5)]);
  const {through, remnants} = boneCutColumns(removed, [at(0, 0, 2), at(0, 0, 3), at(0, 0, 4)], owner, new Set([7]), shape, 1);
  assert.deepEqual([...through], [1 * ny + 1]);
  assert.deepEqual(remnants, [at(1, 2, 2)]);
  // The through column's field is open THROUGH_CUT_EXTRA_CELLS further in than a plain cut.
  const plain = columnCutField([...removed].filter(c => c !== at(0, 0, 5)), shape, .01);
  const open = columnCutField([...removed].filter(c => c !== at(0, 0, 5)), shape, .01, undefined, through);
  assert.ok(THROUGH_CUT_EXTRA_CELLS > 1);
  assert.ok(sampleCut(open, [1, 1, 1.2]) > sampleCut(plain, [1, 1, 1.2]));
});

test('a far vertex binds to the nearest body cell whatever the reach; a compacted part keeps only drawn vertices', () => {
  const shape = [40, 40, 40], byId = new Map([[(5 * 40 + 5) * 40 + 5, 0], [(12 * 40 + 5) * 40 + 5, 1], [(5 * 40 + 14) * 40 + 5, 2]]);
  const points = new Float32Array([9.2, 5.4, 5.1, 5.3, 11.6, 5, 30, 30, 30]);
  const near = bindToBody(points, () => true, byId, shape, 10);
  // Brute force over every body cell: the nearest one, never a farther cell found first.
  const nearest = p => [...byId].map(([c, id]) => [Math.hypot(Math.floor(c / 1600) - p[0], Math.floor(c / 40) % 40 - p[1], c % 40 - p[2]), id]).sort((a, b) => a[0] - b[0])[0][1];
  assert.deepEqual([...near.anchors], [nearest([9.2, 5.4, 5.1]), nearest([5.3, 11.6, 5])]);
  assert.equal(near.unbound, 1);
  const part = {positions: Float32Array.from({length: 15}, (_, i) => i), normals: new Float32Array(15), indices: new Uint32Array([0, 1, 2, 2, 3, 4]),
    source: new Int32Array([0, 1, 2, 3, 4]), between: Float32Array.from({length: 15}, (_, i) => Math.floor(i / 3)), cutEdges: new Uint32Array([1, 2, 3, 4])};
  const kept = compactPart(part, [2, 3, 4]);
  assert.deepEqual([...kept.indices], [0, 1, 2]);
  assert.deepEqual([...kept.source], [2, 3, 4]);
  assert.deepEqual([...kept.positions.slice(0, 3)], [6, 7, 8]);
  assert.deepEqual([...kept.cutEdges], [1, 2]);
});

test('the flap band is a smooth union of discs around its columns, zero on its edge', () => {
  const ny = 50, columns = new Set([10 * ny + 10, 11 * ny + 10, 12 * ny + 10]), band = columnBand(columns, ny, 3);
  assert.ok(Math.abs(band(11, 10) - 3) < 1e-6);
  assert.ok(Math.abs(band(11, 13)) < .05, 'three cells beside the middle column is the edge');
  assert.ok(Math.abs(band(15, 10)) < 1e-6 && band(16, 10) < 0 && band(14.5, 10) > 0);
  // Along the edge the band varies smoothly: no cell steps.
  const edge = [];
  for (let x = 10; x <= 12; x += .25) { let lo = 10, hi = 16; for (let k = 0; k < 30; k++) { const m = (lo + hi) / 2; band(x, m) > 0 ? lo = m : hi = m; } edge.push(lo); }
  assert.ok(Math.max(...edge) - Math.min(...edge) < .1);
});

test('source vessel tubes stand in for a vessel region only where they draw nearly all of it, whatever the region is called', () => {
  const empty = new Float32Array(0), index = new Uint32Array(0), cells = shape[0] * shape[1] * shape[2];
  const at = (i, j, k) => (i * shape[1] + j) * shape[2] + k;
  const mask = (...inside) => { const m = new Uint8Array(cells); for (const cell of inside) m[cell] = 1; return m; };
  const vessels = {origin: 'estimated', mmByKind: {}, centrelinePoints: empty, centrelineRadii: empty, centrelineOffsets: new Uint32Array(1),
    segmentKind: new Uint8Array(0), segmentInsideBox: new Uint8Array(0), wallPositions: empty, wallNormals: empty, wallTriangles: index,
    wallCells: Int32Array.of(at(2, 2, 2), at(2, 2, 3), -1), wallSegment: new Uint32Array(0)};
  const asset = {caseHash: 'h', assetName: 'a.npz', grid: {shape, affine}, surfaces: new Map(), outlines: {}, vessels, tracts: [], loadMs: 0};
  const layers = [
    {name: 'Vessel (angiography)', kind: 'vessel', displayKind: 'artery', mask: mask(at(2, 2, 2), at(2, 2, 4), at(3, 3, 1))},   // on and beside the walls
    {name: 'Vein', kind: 'vessel', displayKind: 'vein', mask: mask(at(2, 2, 2), at(0, 0, 0))},                                 // half of it far from any wall
    {name: 'Sinus', kind: 'vessel', displayKind: 'sinus', mask: mask(at(0, 0, 1))},
    {name: 'Packed', kind: 'vessel', displayKind: 'artery'}];                                                                  // no mask to judge by
  const scene = new OperativeSourceScene(asset, layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
  assert.deepEqual([...scene.replaced], ['Vessel (angiography)']);
});

test('a drilled wall keeps its depth-dependent light and the local dose cannot paint adjacent cold bone', async()=>{
  const {cutFaceFinish, NativeHeatFinish}=await import('./sourceCutFace.ts');
  const material=new THREE.MeshStandardMaterial(), heat=new NativeHeatFinish();
  cutFaceFinish(material,'bone');
  heat.set({origin:[0,0,0], size:[1,1,1], data:Uint8Array.of(0,255)});
  heat.install(material,true,'heatRest');
  const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
  material.onBeforeCompile(shader,null);
  const s=shader.fragmentShader;
  assert.equal((s.match(/texture\(uHeat,/g)??[]).length,1,'only the interpolated dose at this surface');
  assert.match(s,/vCutDepth\/max\(vCutTotal/);
  assert.ok(s.indexOf('wallLight')>s.indexOf('#include <lights_fragment_end>'));
  assert.ok(s.indexOf('wallLight')<s.indexOf('if (uHeatOn)'));
  heat.set(null);material.dispose();
});

test('only the bony wall attenuates oblique light down the depth of a cut', async()=>{
  const {cutFaceFinish}=await import('./sourceCutFace.ts');
  for (const kind of ['bone','dura','scalp']) {
    const material=new THREE.MeshStandardMaterial();
    cutFaceFinish(material,kind);
    const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    material.onBeforeCompile(shader,null);
    const s=shader.fragmentShader;
    assert.equal(s.includes('exp(-opticalDepth)'),kind==='bone');
    if(kind==='bone')assert.match(s,/opticalDepth = .*depthRatio.*wallLight/);
    material.dispose();
  }
});
