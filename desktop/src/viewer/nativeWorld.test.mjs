import {NativeHeatFinish} from './sourceCutFace.ts';
import assert from 'node:assert/strict';
import test from 'node:test';
import {containerDrawnVolumeMm3} from './liquidLevel.ts';
import {indexNativeMoves,movedDestinations,NativeDeformation,applyMatrix,bodyMatrix,nativeBleedingRecord,nativeBodyCells,nativeBodyPoses,nativeFluidBodies,
  nativeRestCentre,nativeWounds,nativeHeatBox,thermalTone,WALL_FULL} from './nativeWorld.ts';

// A spherical cavity (radius R, centre C, voxel index = RAS mm) carved from solid material in an N^3 grid, as the native
// grid's wall rows record it: every cell the sphere's surface crosses has a row with its retained mask (4^3 samples, bit
// (a*4+b)*4+c set = material), cells wholly inside have no row (removed, open).
const N = 16, n = 4, R = 5.2, C = [7.9, 8.1, 8.05];
const shape = [N, N, N], affine = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
function sphereWall() {
  const keys = [], data = [];
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) for (let k = 0; k < N; k++) {
    const mask = [0, 0];
    let open = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < n; d++) {
      const p = [i + (a + .5) / n - .5, j + (b + .5) / n - .5, k + (d + .5) / n - .5];
      const inside = Math.hypot(p[0] - C[0], p[1] - C[1], p[2] - C[2]) < R;
      const bit = (a * n + b) * n + d;
      if (inside) open++; else mask[bit >> 5] |= 1 << (bit & 31);
    }
    if (open === 0 || open === n ** 3) continue;
    keys.push((i * N + j) * N + k);
    data.push(11, mask[0] >>> 0, mask[1] >>> 0, ...new Array(32).fill(0));
  }
  return {keys: Int32Array.from(keys), data: Uint32Array.from(data), width: 35, rows: keys.length};
}
const wall = sphereWall();
// The cavity's open volume at sub-sample resolution below height L along up (the same samples the container holds).
function openBelow(up, level) {
  let v = 0;
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) for (let k = 0; k < N; k++)
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < n; d++) {
      const p = [i + (a + .5) / n - .5, j + (b + .5) / n - .5, k + (d + .5) / n - .5];
      if (Math.hypot(p[0] - C[0], p[1] - C[1], p[2] - C[2]) < R && up[0] * p[0] + up[1] * p[1] + up[2] * p[2] < level) v += 1 / n ** 3;
    }
  return v;
}
function openShare(i, j, k) {
  let open = 0;
  for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < n; d++) {
    const p = [i + (a + .5) / n - .5, j + (b + .5) / n - .5, k + (d + .5) / n - .5];
    if (Math.hypot(p[0] - C[0], p[1] - C[1], p[2] - C[2]) < R) open++;
  }
  return open / n ** 3;
}
function pour(up, volume) {
  // A body at rest: each cell holds its open sub-samples below the level at which the cavity holds the volume (the
  // engine's per-cell fill at rest); the renderer must find that level again from the cells' volumes alone.
  let lo = -50, hi = 50;
  for (let s = 0; s < 50; s++) { const m = (lo + hi) / 2; if (openBelow(up, m) < volume) lo = m; else hi = m; }
  const fluid = {};
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) for (let k = 0; k < N; k++) {
    let held = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < n; d++) {
      const p = [i + (a + .5) / n - .5, j + (b + .5) / n - .5, k + (d + .5) / n - .5];
      if (Math.hypot(p[0] - C[0], p[1] - C[1], p[2] - C[2]) < R && up[0] * p[0] + up[1] * p[1] + up[2] * p[2] < lo) held++;
    }
    if (held) fluid[String((i * N + j) * N + k)] = held / n ** 3;
  }
  return fluid;
}

test('native liquid: one level along a tilted gravity, holding the ledger volume in the open space of the cavity', () => {
  for (const g of [[0, 0, -1], [.3, .2, -.932], [-.55, .4, -.733]]) {
    const norm = Math.hypot(...g), up = g.map(x => -x / norm), target = 120;
    const fluid = pour(up, target), volume = Object.values(fluid).reduce((a, b) => a + b, 0);
    const record = nativeFluidBodies({shape, affine, gravityRasUnit: g, fluid, wall});
    assert.equal(record.bodies.length, 1);
    const [body] = record.bodies;
    assert.deepEqual(record.upRasUnit.map(x => +x.toFixed(12)), up.map(x => +x.toFixed(12)), 'level along the world gravity, not the grid');
    // The drawn container volume below the level equals the ledger volume (bisection to 2^-48 of the range).
    const drawn = containerDrawnVolumeMm3(record, body, shape, affine);
    assert.ok(Math.abs(drawn - volume) < 1e-6, `drawn ${drawn}`);
    // On the cavity's wall: the level is where the carved sphere's own open space holds the volume. The container
    // treats a partial cell's open sub-samples as slabs along up and a free cell as one slab, so it agrees with the
    // exact sub-sample count of the wall's open space within half a sub-sample's height (0.125 mm on 1 mm cells: the
    // volume is flat between sub-sample layers when gravity is along a grid axis; measured 0.125, 0.005, 0.002 mm).
    let lo = -50, hi = 50;
    for (let s = 0; s < 50; s++) { const m = (lo + hi) / 2; if (openBelow(up, m) < volume) lo = m; else hi = m; }
    assert.ok(Math.abs(body.levelMm - lo) <= .125 + 1e-9, `level ${body.levelMm} vs wall ${lo}`);
    // Every partial container cell's open samples are exactly the wall row's cleared samples.
    const partial = new Map(body.container.partial.map(([c, , words]) => [c, words]));
    for (const [c, words] of partial) {
      const at = Array.from(wall.keys).indexOf(c) * 35;
      assert.equal((words[0] | wall.data[at + 1]) >>> 0, 0xffffffff);
      assert.equal(words[0] & wall.data[at + 1], 0);
    }
  }
});

test('native liquid: tilt changes the plane, not the held volume, and the cap height follows the sphere', () => {
  const volume = 60, levels = [];
  for (const g of [[0, 0, -1], [0, .6, -.8]]) {
    const up = g.map(x => -x), record = nativeFluidBodies({shape, affine, gravityRasUnit: g, fluid: pour(up, volume), wall});
    const centre = up[0] * C[0] + up[1] * C[1] + up[2] * C[2];
    levels.push(record.bodies[0].levelMm - centre);   // the level's height above the sphere centre along up
  }
  // A sphere is the same along every direction: the same volume stands at the same height above its centre (0.25 mm).
  assert.ok(Math.abs(levels[0] - levels[1]) < .25, levels.join(' vs '));
});

test('native liquid: blood share from the species rows, separate bodies, wounds as inflow; no gravity, no level', () => {
  const fluid = {[String((8 * N + 8) * N + 4)]: 2, [String((8 * N + 8) * N + 5)]: 2, [String((2 * N + 2) * N + 2)]: 1};
  const keys = Int32Array.from(Object.keys(fluid).map(Number).sort((a, b) => a - b));
  const rows = new Float64Array(3 * keys.length);
  keys.forEach((c, i) => rows.set(c === (2 * N + 2) * N + 2 ? [0, 0, 1] : [1.5, .5, 0], 3 * i));
  const species = {keys, rows, width: 3};
  const record = nativeFluidBodies({shape, affine, gravityRasUnit: [0, 0, -1], fluid, species, wall, inflowCells: [(8 * N + 8) * N + 4]});
  assert.equal(record.bodies.length, 2);
  const bloody = record.bodies.find(b => b.cells.length === 2), csf = record.bodies.find(b => b.cells.length === 1);
  assert.equal(bloody.bloodShare, .75);
  assert.equal(csf.bloodShare, 0);
  assert.deepEqual(bloody.bloodInflowCells, [(8 * N + 8) * N + 4]);
  assert.equal(nativeFluidBodies({shape, affine, gravityRasUnit: null, fluid, wall}), null);
});

test('native wounds: current position, flow, a sealed wound does not bleed', () => {
  const rows = new Float64Array(24);
  rows.set([3.2, 4.1, 5.0, 12.5, .4, 80, 2, 0, 0, 0, 0, 1], 0);
  rows.set([6, 6, 6, 9, .2, 10, 0, 0, 1, .97, 120, 2], 12);
  const wounds = nativeWounds({keys: Int32Array.from([4, 9]), rows, width: 12});
  assert.deepEqual(wounds.map(w => [w.id, w.sealed, w.kind]), [[4, false, 'arterial'], [9, true, 'venous']]);
  const bleeding = nativeBleedingRecord(wounds, shape, affine, 0);
  assert.deepEqual(bleeding.wounds['4'].positionRas, [3.2, 4.1, 5]);
  assert.deepEqual(bleeding.wounds['4'].cells, [(3 * N + 4) * N + 5]);
  assert.equal(bleeding.wounds['4'].rateMm3PerSecond, 12.5);
  assert.equal(bleeding.wounds['9'].sealFraction, 1);
  assert.equal(bleeding.wounds['9'].rateMm3PerSecond, 0);
  assert.equal(bleeding.rateMm3PerSecond, 12.5);
});

test('native bodies: rest centre, and every rest point is moved exactly by the published pose', () => {
  const cells = [(3 * N + 3) * N + 3, (3 * N + 3) * N + 4, (4 * N + 3) * N + 3];
  const detached = {keys: Int32Array.from(cells), rows: Uint32Array.from([7, 7, 7]), width: 1};
  assert.deepEqual([...nativeBodyCells(detached)], [[7, cells]]);
  // One cell partly cut: its retained samples are the low half along k (bits with d < 2).
  const mask = [0, 0];
  for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < 2; d++) { const bit = (a * n + b) * n + d; mask[bit >> 5] |= 1 << (bit & 31); }
  const cut = {keys: Int32Array.from([cells[1]]), data: Uint32Array.from([3, mask[0] >>> 0, mask[1] >>> 0, ...new Array(32).fill(0)]), width: 35, rows: 1};
  const c0 = nativeRestCentre(cells, shape, affine, cut);
  // Full cells at (3,3,3) and (4,3,3) (64 samples each), the cut cell's 32 samples centred at (3,3,3.75).
  const expected = [(3 * 64 + 4 * 64 + 3 * 32) / 160, 3, (3 * 64 + 3 * 64 + 3.75 * 32) / 160];
  c0.forEach((x, i) => assert.ok(Math.abs(x - expected[i]) < 1e-12));
  const full = nativeRestCentre(cells, shape, affine, {keys: Int32Array.from([cells[0]]), data: Uint32Array.from([3 | WALL_FULL, 0, 0, ...new Array(32).fill(0)]), width: 35, rows: 1});
  assert.ok(Math.abs(full[2] - 3 - 1 / 3) < 1e-12);
  // A pose rotated 90 degrees about z and dropped 49.03325 mm: the rest centre lands on the published centre, and a
  // rest point d away from it lands at p + R d.
  const s = Math.SQRT1_2, rows = new Float64Array(13);
  rows.set([c0[0], c0[1], c0[2] - 49.03325, 0, 0, s, s, 0, 0, -980.665, 0, 0, 0]);
  const pose = nativeBodyPoses({keys: Int32Array.from([7]), rows, width: 13}).get(7);
  const m = bodyMatrix(pose, c0);
  applyMatrix(m, c0).forEach((x, i) => assert.ok(Math.abs(x - pose.position[i]) < 1e-12));
  const moved = applyMatrix(m, [c0[0] + 1, c0[1] + 2, c0[2] + 3]);
  [pose.position[0] - 2, pose.position[1] + 1, pose.position[2] + 3].forEach((x, i) => assert.ok(Math.abs(moved[i] - x) < 1e-12));
});

test('native deformation: a sheet vertex moves by the trilinear field of the eight cell centres around it', () => {
  const rows = {};
  const u = (i, j, k) => [.1 * i + .02 * j * k, -.3 * j + .05 * i, .2 * k - .01 * i * j];   // trilinear in each axis
  for (let i = 2; i < 6; i++) for (let j = 2; j < 6; j++) for (let k = 2; k < 6; k++) rows[String((i * N + j) * N + k)] = u(i, j, k);
  const field = new NativeDeformation(rows, shape);
  for (const p of [[3.25, 4.5, 2.75], [4, 4, 4], [3.9, 2.1, 4.6]]) {
    const got = field.at(p), want = u(...p);
    got.forEach((x, i) => assert.ok(Math.abs(x - want[i]) < 1e-12, `${p}: ${got} vs ${want}`));
  }
  // Outside the displaced cells the field returns to rest smoothly (zero beyond one cell).
  assert.deepEqual(field.at([10, 10, 10]), [0, 0, 0]);
  assert.ok(field.touches([6, 6, 6], [8, 8, 8]) && !field.touches([8, 8, 8], [9, 9, 9]));
});

import * as THREE from 'three';
import {nativePose, poseNativeGeometry, REST_POSITION} from './nativeWorld.ts';
const attribute = array => new THREE.BufferAttribute(array, 3);
function sheet(points, normal) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(points.flat()), 3));
  g.setAttribute('normal', new THREE.BufferAttribute(Float32Array.from(points.flatMap(() => normal)), 3));
  return g;
}

test('native posing: triangles of a detached body move exactly by its pose, the rest of the sheet stays', () => {
  // A tilted, offset affine (RAS = L voxel + t): the pose is applied in RAS and the geometry lives in voxel space.
  const A = [[.9, .1, 0, -20], [-.1, .9, 0, 15], [0, 0, 1.1, 4], [0, 0, 0, 1]];
  const island = [];
  for (let i = 3; i <= 5; i++) for (let j = 3; j <= 5; j++) island.push((i * N + j) * N + 4);
  const cells = new Map([[7, island]]);
  const c0 = nativeRestCentre(island, shape, A);
  const s = Math.sin(.4), c = Math.cos(.4), pose = {position: [c0[0] + 3, c0[1] - 1, c0[2] + 12], quaternion: [s, 0, 0, c]};
  const p = nativePose(shape, A, new NativeDeformation({}, shape), new Map([[7, pose]]), cells, new Map([[7, c0]]));
  const points = [[4.2, 3.9, 4.4], [3.1, 5.2, 4.3], [4.9, 4.4, 4.45], [9.2, 9.1, 4.4]];   // three on the island, one fixed
  const g = sheet(points, [0, 0, 1]);
  assert.equal(poseNativeGeometry(g, p, attribute), 3);
  const m = bodyMatrix(pose, c0), ras = v => A.slice(0, 3).map(r => r[0] * v[0] + r[1] * v[1] + r[2] * v[2] + r[3]);
  const P = g.getAttribute('position').array;
  for (let v = 0; v < 3; v++) {
    const want = applyMatrix(m, ras(points[v])), got = ras([P[3 * v], P[3 * v + 1], P[3 * v + 2]]);
    got.forEach((x, i) => assert.ok(Math.abs(x - want[i]) < 1e-4, `vertex ${v}: ${got} vs ${want}`));   // float32 positions
  }
  assert.deepEqual(Array.from(P.slice(9, 12)), Array.from(Float32Array.from(points[3])));
  // Back at rest when the body is gone: the rest copy restores every vertex exactly.
  poseNativeGeometry(g, null, attribute);
  assert.deepEqual(Array.from(g.getAttribute('position').array), Array.from(g.getAttribute(REST_POSITION).array));
});

test('native posing: a deformed sheet vertex equals the trilinear field at its rest position, and rim and wall stay welded', () => {
  const rows = {};
  // A non-uniform field (a lifted, twisting flap): every component varies across cells.
  for (let i = 0; i < 10; i++) for (let j = 0; j < 10; j++) for (let k = 0; k < 10; k++)
    rows[String((i * N + j) * N + k)] = [.3 * Math.sin(i + .5 * j), .2 * Math.cos(.7 * k - j), .15 * i * j / 10 + .4 * Math.sin(k)];
  const field = new NativeDeformation(rows, shape);
  const p = nativePose(shape, affine, field, new Map(), new Map(), new Map());
  // The sheet's clipped edge and the wall's top share rest points (the band copies the edge by face and barycentric
  // weights) but carry different normals; one map of the rest point poses both.
  const rim = [[3.3, 4.7, 5.2], [3.8, 4.1, 5.25], [4.6, 3.9, 5.1], [5.05, 4.4, 5.3]];
  const edge = sheet(rim, [0, 0, 1]), top = sheet(rim, [1, 0, 0]);
  poseNativeGeometry(edge, p, attribute); poseNativeGeometry(top, p, attribute);
  const E = edge.getAttribute('position').array, T = top.getAttribute('position').array;
  let gap = 0, err = 0;
  rim.forEach((x, v) => {
    const d = field.at(x);
    for (let a = 0; a < 3; a++) { gap = Math.max(gap, Math.abs(E[3 * v + a] - T[3 * v + a])); err = Math.max(err, Math.abs(E[3 * v + a] - (x[a] + d[a]))); }
  });
  assert.equal(gap, 0, 'rim and wall coincide exactly under the same field');
  assert.ok(err < 1e-6, `vertex vs trilinear field ${err} mm (float32)`);
  // Normals follow the deformation (unit length, turned by the field's gradient).
  const n = edge.getAttribute('normal').array;
  assert.ok(Math.abs(Math.hypot(n[0], n[1], n[2]) - 1) < 1e-6 && Math.abs(n[2] - 1) > 1e-4);
});

test('native deformation: a sheet on its tissue\'s surface takes the full displacement, not a blend with the air beside it', () => {
  // A lifted scalp flap: every scalp cell (k <= 5) is displaced by the same 4 mm lift, the air above (k >= 6) has no rows.
  const rows = {};
  for (let i = 0; i < 10; i++) for (let j = 0; j < 10; j++) for (let k = 0; k <= 5; k++) rows[String((i * N + j) * N + k)] = [0, 0, 4];
  const field = new NativeDeformation(rows, shape), scalp = c => c % N <= 5;
  const surface = [4.3, 4.6, 5.5];                                   // the skin, half way between scalp and air centres
  assert.deepEqual(field.at(surface), [0, 0, 2]);                    // unweighted: half the lift (the crumple seen in the app)
  assert.deepEqual(field.at(surface, [0, 0, 0], scalp), [0, 0, 4]);   // its own tissue's cells only: the whole lift
  // A scalp cell of the flap at rest (no row) still counts: it holds the surface back where the tissue is at rest.
  delete rows[String((4 * N + 4) * N + 5)];
  const partly = new NativeDeformation(rows, shape).at([4.5, 4.5, 5.5], [0, 0, 0], scalp);
  assert.ok(Math.abs(partly[2] - 3) < 1e-12);   // three of its four scalp neighbours lifted
});

import {poseVertex} from './nativeWorld.ts';

test('native sheet bins match the full pose at seams, with changed support, a clipped patch and a reset', () => {
  const points = [];
  for (let x = -.25; x < 16; x += .5) for (let y = .5; y < 16; y += .5) points.push([x,y,4.125]);
  const normal = [0,0,1];
  let g = sheet(points, normal);
  for (const x of [3,4,4,12,0,null]) {
    const rows = {}, eligible = id => Math.floor(id / N) % N !== 5;
    if (x !== null) for (let y = 3; y <= 6; y++) rows[(x*N+y)*N+4] = [.25,y/100,x/5];
    const field = new NativeDeformation(rows, shape, eligible);
    const pose = field.empty ? null : nativePose(shape, affine, field, new Map(), new Map(), new Map());
    const reference = nativePose(shape, affine, new NativeDeformation(rows, shape), new Map(), new Map(), new Map());
    const expected = [], normals = [];
    let moved = 0;
    for (const p of points) {
      const a = [], n = [];
      if (poseVertex(reference,p,normal,a,n,eligible)) moved++;
      expected.push(...a);
      normals.push(...n);
    }
    const version = g.attributes.position.version;
    assert.equal(poseNativeGeometry(g,pose,attribute,eligible),moved);
    assert.deepEqual(g.attributes.position.array,Float32Array.from(expected));
    assert.deepEqual(g.attributes.normal.array,Float32Array.from(normals));
    if (x === 4 && version === 2) assert.equal(g.attributes.position.version,version);
    if (x === 12) g = g.clone(); // inherits both posed and rest coordinates
  }
});

test('native level transmits the floor through clear solution, then a mixture, then dark red blood',async()=>{
  const {LevelLiquid}=await import('./liquidLevel.ts');
  const liquid=new LevelLiquid(),fluid={};
  for(let i=5;i<10;i++)for(let j=5;j<10;j++)fluid[(i*N+j)*N+6]=.8;
  const keys=Int32Array.from(Object.keys(fluid),Number);
  const samples=[];
  for(const f of [0,.5,1]){
    const species={keys,width:3,rows:Float64Array.from([...keys].flatMap(()=>[.8*f,.8*(1-f),0]))};
    const record=nativeFluidBodies({shape,affine,gravityRasUnit:[0,0,-1],fluid,species});
    liquid.update({scene:{shape,affine},nativeWorldV1:{}},record,null);
    const [absorption,surface]=liquid.group.children.map(m=>m.material);
    assert.equal(absorption.defines.NATIVE_POOL,1);
    assert.equal(surface.defines.NATIVE_POOL,1);
    const u=surface.uniforms;
    assert.equal(u.uShare.value,f);
    // Evaluate the two passes at a normal view through 2 mm, away from
    // the meniscus and the lamp hotspot, over the same dark tissue.
    const d=2, floor=u.uNativeFloor.value.toArray().map((v,i)=>v*Math.exp(-2*d*f*u.uExtinction.value.getComponent(i)));
    const depth=u.uDepthLoss.value;
    const rgb=u.uNativeMirror.value.toArray().map((v,i)=>.02*v+.08*floor[i]+
      u.uScatter.value.getComponent(i)*(1-Math.exp(-3*d*f))*Math.exp(-depth*d));
    samples.push({floor,rgb,depth});
    assert.match(absorption.fragmentShader,/floorLight\*=uNativeFloor/);
    assert.match(surface.fragmentShader,/exp\(-uDepthLoss\*path\)/);
    liquid.update({scene:{shape,affine}},record,null);
    assert.equal(liquid.group.children[0].material.defines.NATIVE_POOL,undefined);
  }
  const [clear,mixed,blood]=samples;
  assert.ok(clear.floor.every(v=>v>.8)&&blood.floor.every(v=>v<.001));
  assert.ok(clear.rgb[2]>clear.rgb[0] && blood.rgb[0]>10*blood.rgb[1]);
  const red=s=>s.rgb[0]/s.rgb[1];
  assert.ok(red(clear)<red(mixed)&&red(mixed)<red(blood));
  assert.ok(clear.rgb[1]>mixed.rgb[1]&&mixed.rgb[1]>blood.rgb[1]);
  assert.ok(blood.depth>mixed.depth&&mixed.depth>clear.depth&&clear.depth===0);
  liquid.dispose();
});

test('native heat requires the published thresholds, warm time alone never chars', () => {
  assert.equal(thermalTone(47, 20, 1, .99), 0);
  assert.equal(thermalTone(40, 200, 0, 0), 0);
  assert.equal(thermalTone(70, 0, 0, 0), .5);
  assert.equal(thermalTone(37, 100, 1, 0), .5);
  assert.equal(thermalTone(37, 180, 1, 0), 1);
  assert.equal(thermalTone(37, 0, 0, 1), .5);
  assert.equal(thermalTone(37, 0, 0, 3), 1);
});

test('native heat follows rest cells in separate channels, with no finish before heat or after Reset', () => {
  const bone = cell => cell === 0;
  const temperature = {keys: Int32Array.of(0, 1), rows: Float64Array.of(70, 0, 0, 47, 0, 0), width: 3};
  const damage = {keys: Int32Array.of(1), rows: Float64Array.of(3), width: 1};
  assert.equal(nativeHeatBox(shape, bone), null);
  assert.equal(nativeHeatBox(shape, bone, {...temperature, rows: new Float64Array(6)}), null);
  const box = nativeHeatBox(shape, bone, temperature, damage);
  assert.deepEqual(box.origin, [-1, -1, -1]);
  assert.deepEqual(box.size, [3, 3, 4]);
  assert.deepEqual([...box.data.entries()].filter(([, v]) => v), [[27, 128], [44, 255]]);
  const finish = new NativeHeatFinish(), material = new THREE.MeshStandardMaterial();
  const key = material.customProgramCacheKey();
  finish.install(material, true);
  assert.equal(material.customProgramCacheKey(), key);
  finish.set(box);
  finish.install(material, true, 'heatRest');
  const shader = {...THREE.ShaderLib.standard, uniforms: {}};
  material.onBeforeCompile(shader);
  assert.match(shader.vertexShader, /vHeatRest=heatRest/);
  assert.match(shader.fragmentShader, /texture\(uHeat,uvw\).g/);
  assert.equal(shader.uniforms.uHeatOn.value, true);
  assert.equal(shader.uniforms.uHeat.value.image.data, box.data);
  finish.set(null);
  assert.equal(shader.uniforms.uHeatOn.value, false);
  assert.equal(shader.uniforms.uHeat.value, null);
});

test('native units share a destination lookup only for the same registered immutable array',()=>{
  const a=[[1,2],[3,4],[1,5]],b=[[1,6]],mutable=[[1,2]];
  indexNativeMoves(a);
  const old=movedDestinations(a);
  indexNativeMoves(a);indexNativeMoves(b);
  assert.equal(movedDestinations(a),old);
  assert.deepEqual([...old],[[1,5],[3,4]]);
  assert.equal(movedDestinations(b).get(1),6);
  assert.equal(movedDestinations(mutable).get(1),2);
  mutable[0][1]=7;
  assert.equal(movedDestinations(mutable).get(1),7);
});

test('native pool edits update only the affected texels and survive two units before a draw',async()=>{
  const {LevelLiquid,levelDomain}=await import('./liquidLevel.ts');
  const liquid=new LevelLiquid(),view={scene:{shape,affine},nativeWorldV1:{}};
  const cells=[];
  for(let i=5;i<10;i++)for(let j=5;j<10;j++)cells.push((i*N+j)*N+6);
  const update=(list,inflow=[])=>liquid.update(view,{revision:2,containerRevision:4,upRasUnit:[0,0,1],
    cellCapacityMm3:1,bodies:[{cells:list,id:2,bloodInflowCells:inflow,levelMm:6,bloodShare:.25,
      subLevelMm:null,volumeMm3:15}]},null);
  update(cells);
  const [mesh,surface]=liquid.group.children,mask=mesh.material.uniforms.uMask.value;
  const check=(list,inflow)=>{
    update(list,inflow);
    assert.equal(liquid.group.children[0],mesh);
    assert.equal(surface.material.uniforms.uMask.value,mask);
    assert.deepEqual(mask.image.data,levelDomain(list,inflow,shape,()=>0,null,0,0).data);
  };
  check(cells.filter(c=>c!==cells[12]),[cells[13]]);
  check(cells,[cells[12]]);
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera();
  let copies=0;
  const renderer={copyTextureToTexture(src,dst,box,at){
    assert.equal(dst,mask);
    assert.equal(src.image.data,dst.image.data);
    assert.deepEqual(box.getSize(new THREE.Vector3()).toArray(),[2,4,2]);
    assert.deepEqual(at.toArray(),[6,10,10]);
    copies++;
  }};
  mesh.onBeforeRender(renderer,scene,camera);
  surface.onBeforeRender(renderer,scene,camera);
  assert.equal(copies,1);
  update([...cells,cells[0]-N]);
  assert.notEqual(liquid.group.children[0],mesh);
  liquid.dispose();
});

test('native liquid slab reuse matches full volume walks through fill, wall and posture changes',async()=>{
  const {NativeFluidSlabs}=await import('./nativeWorld.ts');
  const cache=new NativeFluidSlabs();
  const fluid=pour([0,0,1],120);
  const changed={...wall,data:wall.data.slice()};
  for(let i=0;i<changed.rows;i++)if(fluid[changed.keys[i]])changed.data[i*wall.width+1]^=0x55555555;
  for(const gravityRasUnit of [[0,0,-1],[.3,.2,-.932]]){
    for(const source of [wall,wall,changed,undefined,wall]){
      const input={shape,affine,gravityRasUnit,fluid,wall:source};
      assert.deepEqual(nativeFluidBodies(input,cache),nativeFluidBodies(input));
      fluid[Object.keys(fluid)[0]]*=.95;
    }
  }
});

test('worker liquid sees just the wet masks, including absent and full, after the wall is recycled',async()=>{
  const {fluidRecord}=await import('./nativeFieldRows.ts');
  const {prepareLiquid,liquidJob,resolveLiquid,installLiquid}=await import('./nativeLiquidJob.ts');
  const {NativeFluidSlabs}=await import('./nativeWorld.ts');
  const wall={keys:Int32Array.of(1,2,3,4),width:35,rows:4,data:new Uint32Array(140)};
  wall.data.set([7,0,0xf0000001],35);wall.data[70]=WALL_FULL;
  const fluid=fluidRecord(Int32Array.of(2,3,16),Float64Array.of(.125,.5,.723));
  const input={shape,affine,wall,fluid,gravityRasUnit:[.3,.2,-1],inflowCells:[2]};
  const reference=nativeFluidBodies(input,new NativeFluidSlabs());
  const pending=prepareLiquid(input,new NativeFluidSlabs()),sync=prepareLiquid(input,new NativeFluidSlabs());
  const job=structuredClone(liquidJob(pending));
  assert.equal(job.wall.rows,2);
  assert.equal(job.wall.width,3);
  wall.data.fill(0);
  installLiquid(pending,resolveLiquid(job,new NativeFluidSlabs()));
  assert.deepEqual(pending,reference);
  assert.deepEqual(sync,reference);
  installLiquid(sync,[]);
  assert.deepEqual(sync,reference);
  assert.equal(liquidJob(pending),undefined);
});

import {DeformationIndex} from './nativeWorld.ts';

test('R1: the row index and shared bins pose sheets bit for bit as the maps, through changing support and rows', () => {
  const points = [];
  for (let x = -.25; x < 16; x += .5) for (let y = .5; y < 16; y += .5) points.push([x, y, 4.125]);
  const normal = [0, 0, 1], index = new DeformationIndex();
  let maps = [sheet(points, normal), sheet(points, normal)], dense = [sheet(points, normal), sheet(points, normal)];
  const eligible = id => Math.floor(id / N) % N !== 5;
  let units = 0;
  for (const x of [3, 4, 4, 12, 0, null, 7, 7, 2]) {
    const rows = {};
    // Rows change every unit (a region that keeps moving), and some cells at rest drop their row.
    if (x !== null) for (let y = 2; y <= 7; y++) if ((y + units) % 4) rows[(x * N + y) * N + 4] = [.25 + units / 64, y / 100 - units / 97, x / 5];
    units++;
    const a = new NativeDeformation(rows, shape, eligible), b = new NativeDeformation(rows, shape, eligible, index);
    const pa = a.empty ? null : nativePose(shape, affine, a, new Map(), new Map(), new Map());
    const pb = b.empty ? null : nativePose(shape, affine, b, new Map(), new Map(), new Map());
    if (pb) pb.shareBins = true;
    for (let i = 0; i < 2; i++) {
      assert.equal(poseNativeGeometry(dense[i], pb, attribute, eligible), poseNativeGeometry(maps[i], pa, attribute, eligible));
      for (const name of ['position', 'normal']) {
        const p = maps[i].attributes[name].array, q = dense[i].attributes[name].array;
        for (let k = 0; k < p.length; k++) assert.ok(Object.is(p[k], q[k]), `${name} ${k} unit ${units}`);
      }
    }
    for (const p of [[4.3, 4.6, 4.1], [3.5, 3.5, 4.5], [12.2, 5.9, 3.8]]) {
      const u = a.at(p, [0, 0, 0], eligible), v = b.at(p, [0, 0, 0], eligible);
      for (let k = 0; k < 3; k++) assert.ok(Object.is(u[k], v[k]));
    }
    if (x === 12) { maps = maps.map(g => g.clone()); dense = dense.map(g => g.clone()); }
  }
});

import {hypot3} from './nativeWorld.ts';
test('R1: hypot3 returns exactly Math.hypot of three numbers, edge cases included', () => {
  let seed = 7;
  const rand = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const pick = () => { const k = rand(); return k < .3 ? (rand() - .5) * 2 : k < .6 ? (rand() - .5) * 1e-3 : k < .8 ? (rand() - .5) * 1e6 : k < .9 ? Math.fround(rand() - .5) : 0; };
  for (let i = 0; i < 200000; i++) { const a = pick(), b = pick(), c = pick(); assert.ok(Object.is(hypot3(a, b, c), Math.hypot(a, b, c)), `${a} ${b} ${c}`); }
  for (const t of [[0, 0, 0], [-0, 0, -0], [NaN, 1, 2], [Infinity, NaN, 1], [-Infinity, 0, 0], [1e-320, 1e-320, 0], [1e308, 1e308, 1e308], [-3, 4, 0], [5e-324, 0, 0]])
    assert.ok(Object.is(hypot3(...t), Math.hypot(...t)), String(t));
});
