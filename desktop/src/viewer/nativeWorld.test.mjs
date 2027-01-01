import {NativeHeatFinish} from './sourceCutFace.ts';
import assert from 'node:assert/strict';
import test from 'node:test';
import {containerDrawnVolumeMm3} from './liquidLevel.ts';
import {absentCells,indexNativeMoves,movedDestinations,NativeDeformation,applyMatrix,bodyMatrix,nativeBodyCells,nativeBodyPoses,nativeFluidBodies,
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
  assert.deepEqual(wounds.map(w => [w.position, w.flowMm3PerS]), [[[3.2, 4.1, 5], 12.5], [[6, 6, 6], 9]]);
});

test('native bodies: rest centre, and every rest point is moved exactly by the published pose', () => {
  const cells = [(3 * N + 3) * N + 3, (3 * N + 3) * N + 4, (4 * N + 3) * N + 3], F = 2 ** 32 - 1;
  // One cell partly cut: its retained samples are the low half along k (bits with d < 2).
  const mask = [0, 0];
  for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let d = 0; d < 2; d++) { const bit = (a * n + b) * n + d; mask[bit >> 5] |= 1 << (bit & 31); }
  const rows = Uint32Array.from([7, F, F, 9, F, F, 7, mask[0], mask[1], 7, F, F]), keys = Int32Array.from([cells[2], 5, cells[1], cells[0]]);
  const bodies = nativeBodyCells({keys, rows, width: 3}), body = bodies.get(7);
  assert.deepEqual([...bodies.keys()].sort(), [7, 9]);
  assert.deepEqual([...body.cells], cells);
  assert.deepEqual([...body.masks], [F, F, mask[0] >>> 0, mask[1] >>> 0, F, F]);
  const rest = nativeRestCentre(body, shape), c0 = affine.slice(0, 3).map(r => r[0] * rest[0] + r[1] * rest[1] + r[2] * rest[2] + r[3]);
  // Full cells at (3,3,3) and (4,3,3) (64 samples each), the cut cell's 32 samples centred at (3,3,3.75).
  const expected = [(3 * 64 + 4 * 64 + 3 * 32) / 160, 3, (3 * 64 + 3 * 64 + 3.75 * 32) / 160];
  c0.forEach((x, i) => assert.ok(Math.abs(x - expected[i]) < 1e-12));
  // Twice the density in the cell at (4,3,3): its samples count twice.
  const heavy = nativeRestCentre(body, shape, cell => cell === cells[2] ? 2000 : 1000);
  [(3 * 64 + 2 * 4 * 64 + 3 * 32) / 224, 3, (3 * 64 + 2 * 3 * 64 + 3.75 * 32) / 224].forEach((x, i) => assert.ok(Math.abs(heavy[i] - x) < 1e-12));
  // A pose rotated 90 degrees about z and dropped 49.03325 mm: the rest centre lands on the published centre, and a
  // rest point d away from it lands at p + R d.
  const s = Math.SQRT1_2, row = new Float64Array(13);
  row.set([c0[0], c0[1], c0[2] - 49.03325, 0, 0, s, s, 0, 0, -980.665, 0, 0, 0]);
  const pose = nativeBodyPoses({keys: Int32Array.from([7]), rows: row, width: 13}).get(7);
  const m = bodyMatrix(pose, c0);
  applyMatrix(m, c0).forEach((x, i) => assert.ok(Math.abs(x - pose.position[i]) < 1e-12));
  const moved = applyMatrix(m, [c0[0] + 1, c0[1] + 2, c0[2] + 3]);
  [pose.position[0] - 2, pose.position[1] + 1, pose.position[2] + 3].forEach((x, i) => assert.ok(Math.abs(moved[i] - x) < 1e-12));
  // What a body took along is absent at rest, like a resected cell; without one the removed list itself is returned.
  const view = {removed: [2, 5], bodyCellsV1: {keys, rows, width: 3}};
  assert.deepEqual(absentCells(view), [2, 5, ...cells]);
  assert.equal(absentCells({...view}), absentCells(view));
  assert.equal(absentCells({removed: view.removed}), view.removed);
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

test('native posing: a deformed sheet vertex equals the trilinear field at its rest position, and rim and wall stay welded', () => {
  const rows = {};
  // A non-uniform field (a lifted, twisting flap): every component varies across cells.
  for (let i = 0; i < 10; i++) for (let j = 0; j < 10; j++) for (let k = 0; k < 10; k++)
    rows[String((i * N + j) * N + k)] = [.3 * Math.sin(i + .5 * j), .2 * Math.cos(.7 * k - j), .15 * i * j / 10 + .4 * Math.sin(k)];
  const field = new NativeDeformation(rows, shape);
  const p = nativePose(shape, affine, field);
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
    const pose = field.empty ? null : nativePose(shape, affine, field);
    const reference = nativePose(shape, affine, new NativeDeformation(rows, shape));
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
  const grown=mesh.material.uniforms.uMask.value;
  assert.notEqual(grown,mask);
  assert.deepEqual(grown.image.data,levelDomain([...cells,cells[0]-N],[],shape,()=>0,null,0,0).data);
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
    const pa = a.empty ? null : nativePose(shape, affine, a);
    const pb = b.empty ? null : nativePose(shape, affine, b);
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

import {PoseHistory} from './nativeWorld.ts';

test('a sheet revisits only the vertices near changed cells and ends bit for bit where a whole pose puts it', () => {
  let seed = 11;
  const rand = n => (seed = seed * 48271 % 2147483647) % n;
  const points = [];
  for (let x = -.25; x < 16; x += .5) for (let y = -.5; y < 16; y += .5) points.push([x, y, 4.125 + (x + y) % 2 / 3]);
  const oblique = [[.85, .13, -.22, 0], [-.4, 1.25, .12, 1], [.22, -.47, .8, -1], [0, 0, 0, 1]];
  const history = new PoseHistory(), index = new DeformationIndex(), regions = [{}, {}];
  const whole = [0, 1, 2].map(() => sheet(points, [.6, -.8, 0])), local = whole.map(g => g.clone());
  const rows = {}, gone = new Set();
  let absent = [];
  for (let step = 0; step < 160; step++) {
    // A few cells near one place move, come to rest, are cut away or come back; most keep their exact values.
    const cx = 3 + Math.floor(step / 20);
    if (step === 0) for (let x = 1; x < 14; x++) for (let y = 2; y < 14; y++) rows[(x * N + y) * N + 4] = [x / 40, y / 90, -.2];
    for (let k = 0; k < step % 5; k++) {
      const cell = ((cx + rand(2)) * N + 4 + rand(4)) * N + 3 + rand(3), act = rand(8);
      if (act < 5) rows[cell] = [rand(99) / 300, -rand(99) / 500, rand(9) ? rand(50) / 200 : -0];
      else if (act === 5) delete rows[cell];
      else { if (!gone.delete(cell)) gone.add(cell); absent = [...gone]; }
    }
    const empty = step === 90, now = empty ? {} : {...rows}, held = new Set(absent);
    const tissue = cell => cell % 29 !== 7 && !held.has(cell), include = cell => !held.has(cell);
    const a = new NativeDeformation(now, shape, include), b = new NativeDeformation(now, shape, include, index);
    const pa = a.empty ? null : nativePose(shape, oblique, a), pb = b.empty ? null : nativePose(shape, oblique, b);
    if (pb) { pb.shareBins = true; pb.changes = history.advance(b, absent, [regions[step < 120 ? 0 : 1]], shape); } else history.reset();
    for (let i = 0; i < 3; i++) {
      if (i === 1 && step % 7 === 3) continue;        // out of the scene for one pose
      if (i === 2 && step % 11 === 5) {               // written by someone else
        const p = local[i].attributes.position;
        if (local[i].hasAttribute(REST_POSITION)) { p.array[3 * (33 * 14 + 12)] += 1; p.needsUpdate = true; }
      }
      assert.equal(poseNativeGeometry(local[i], pb, attribute, tissue), poseNativeGeometry(whole[i], pa, attribute, tissue), `moved ${i} step ${step}`);
      for (const name of ['position', 'normal']) {
        const p = whole[i].attributes[name].array, q = local[i].attributes[name].array;
        for (let k = 0; k < p.length; k++) assert.ok(Object.is(p[k], q[k]), `${name} ${k} sheet ${i} step ${step}`);
      }
    }
  }
  const again = () => history.advance(new NativeDeformation({...rows}, shape, cell => !gone.has(cell)), [...absent], [regions[1]], shape);
  again();
  assert.equal(again().bins.size, 0, 'equal cells leave nothing to revisit');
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

test('native sheet stencils share row lookups only within one publication and tissue rule', () => {
  const oblique = [[.85,.13,-.22,0],[-.4,1.25,.12,1],[.22,-.47,.8,-1],[0,0,0,1]];
  const index = new DeformationIndex(), normal = [.6,-.8,0];
  const points = [[-.51,0,0],[0,0,0],[0,.49999999999999994,0],[15.5,15,15],[15,15,15]];
  for (let i=0;i<800;i++) points.push([i%16, Math.floor(i/16)%16, Math.floor(i/256)].map((v,j)=>v+.5*Math.sin(i+2*j)));
  const eligible = c=>c%7!==5;
  for (const pass of [0,1,2]) {
    const rows = {};
    for (let i=0;i<N**3;i++) if ((i+pass)%3!==2) rows[i]=[Math.sin(i),Math.cos(i+pass),pass/3];
    const field = new NativeDeformation(rows,shape,undefined,index);
    const pose = nativePose(shape,oblique,field);
    pose.shareBins = true;
    const reference = nativePose(shape,oblique,new NativeDeformation(rows,shape));
    let reads=0;
    const counted = c=>{reads++;return eligible(c);};
    const check = (x,rule) => {
      const a=[],b=[],na=[],nb=[];
      assert.equal(poseVertex(pose,x,normal,a,na,rule),poseVertex(reference,x,normal,b,nb,rule===counted?eligible:rule));
      assert.deepEqual(a,b);
      assert.deepEqual(na,nb);
    };
    const centre=[4.4,4.4,4.4];
    check(centre,counted);
    const first=reads;
    check([4.25,4.15,4.01],counted);
    if (!process.env.RESECTIONLAB_REFERENCE_PATHS?.split(',').map(s=>s.trim()).includes('native-sheet-stencil'))
      assert.equal(reads,first,'same stencil has already resolved every membership');
    for (const rule of [counted, c=>!eligible(c), undefined, counted])
      for (const p of points) check(p,rule);
  }
});

test('cortical offsets track fresh values, changed support and missing or reordered columns',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {VectorRows}=await import('./nativeFieldRows.ts');
  const frame=[[0,-.75,0],[2,0,.1],[0,0,1]],centre=(8*N+8)*N+8;
  const ids=[centre-2,centre-1,centre,centre+1,centre+2,centre+N,centre+N*N];
  const probes=Float32Array.of(8,8,8, 8.1,8.35,7.9, 7.6,8.1,8.2, 8,8,9);
  for(const tent of [false,true]){
    const gone=new Set(),retained=i=>!gone.has(i);
    let rows=new VectorRows(Int32Array.from(ids),new Float64Array(3*ids.length));
    const field=new NativeCorticalMotion(shape,frame,rows.record(),retained,false,tent);
    const offsets=new Float32Array(probes.length/3*4);
    field.offsets(probes,offsets); // Stencils made before the first update.
    const layouts=[ids,ids,ids,ids,ids,ids.slice().reverse(),[],ids.slice(1),ids,ids,ids];
    for(const [step,keys] of layouts.entries()){
      const values=Float64Array.from({length:3*keys.length},(_,i)=>Math.sin(3*i+step));
      const next=new VectorRows(Int32Array.from(keys),values,rows);
      if(step===2||step===9){
        if(!gone.delete(centre))gone.add(centre);
        field.retain(retained,[centre]);
      }
      const record=next.record();
      field.update(record).offsets(probes,offsets);
      const fresh=new NativeCorticalMotion(shape,frame,record,retained,true,tent);
      const expected=new Float32Array(offsets.length);
      fresh.offsets(probes,expected);
      assert.deepEqual(offsets,expected);
      // Compare the unrounded centre vectors too, including a newly used cube.
      for(const z of (step<3?[7,8,9]:[6,7,8,9]))assert.deepEqual(field.cube(8,8,z),fresh.cube(8,8,z));
      rows=next;
    }
  }
});

test('native sheet picks keep exact ray block margins after transfer, rebinding and Reset',async()=>{
  const {NativeBandPose}=await import('./nativeBandPose.ts');
  const {runSize}=await import('./nativeRayBlocks.ts');
  const rest=Float32Array.of(7,7,7, 8,7,7, 7,8,7, 8,8,7, 10,10,10, 11,10,10, 10,11,10);
  // Adjacent triangles in the first two blocks share vertices. The third
  // block is disconnected, so a change in the packet alone can move it.
  const triangles=Uint32Array.from({length:3*runSize},(_,i)=>[[0,1,2],[1,2,3],[4,5,6]][Math.floor(i/runSize)][i%3]);
  const init={shape,affine,labels:new Uint16Array(N**3).fill(7),regions:[7],rest,triangles};
  const fast=new NativeBandPose({...init,persistent:true,fullReductions:false});
  const serial=new NativeBandPose({...init,persistent:false,fullReductions:true});
  const rim={positions:new Float32Array(),wall:new Uint32Array()};
  const packet={indices:Uint32Array.of(4),positions:Float32Array.of(10,10,11)};
  const hidden=Uint32Array.of(0);
  for(let seq=1;seq<=7;seq++){
    if(seq===3)packet.indices[0]=5;
    packet.positions[2]=10+seq;
    hidden[0]=seq===4?2*runSize/3:0;
    const input={seq,rim,reset:seq===1||seq===5,packet,hidden:seq===2?hidden.slice():hidden,
      keys:Int32Array.of((7*N+7)*N+7),values:Float64Array.of(.25*seq,0,0)};
    const a=fast.prepare(input),b=serial.prepare(input);
    assert.deepEqual({...a,ms:0},{...b,ms:0});
    if(seq!==4)assert.equal(a.sheetMargins[2],seq);
    else assert.deepEqual(a.sheet.indices,Uint32Array.of(4,5,6));
    const buffers=[a.sheet.indices,a.sheet.positions,a.sheetMargins,a.sheetBoxes].filter(Boolean).map(c=>c.buffer);
    structuredClone(a,{transfer:buffers});
  }
});

test('native interior tiles match the full tetrahedron walk for all corner signs and exact zeros',async()=>{
  const {bandSurface,Lattice,NativeCrossings}=await import('./materialBoundarySurface.ts');
  const {NativeSampleSurface}=await import('./nativeSampleSurface.ts');
  const lattice=new Lattice([4,8,12],[16,16,16],4),base=lattice.index(6,6,6),count=16**3;
  const direct=new NativeSampleSurface(),uncut=new Float32Array(count),cubes=Int32Array.of(base);
  const input={shape,n:4,rows:[],spacingMm:1,nativeFront:true,law:'pia-clipped-v2'};
  const L={lattice,uncut,cubes,pia:new Float32Array(count).fill(1),half:.5,shade:uncut,
    nodeOwner:Int32Array.from({length:count},(_,i)=>i),known:new Uint8Array(count).fill(1),
    rowOf:new Map(),carved:new Float32Array(),tileGradient:(_,out)=>{out[0]=1;out[1]=out[2]=0;return out;}};
  for(const exact of [false,true])for(let signs=0;signs<256;signs++){
    for(let i=0;i<8;i++){
      const at=base+(i>>2)*256+((i>>1)&1)*16+(i&1);
      uncut[at]=signs&(1<<i)?(i+1)/32:exact?0:-(8-i)/32;
    }
    const actual=direct.build(L,cubes,N,N);
    const expected=bandSurface(input,{...L,nativeCrossings:new NativeCrossings()},0,0);
    for(const key of ['positions','normals','owners','wall','vertexWeights','vertexNodes','nodes'])
      assert.deepEqual(actual[key],expected[key],key+' at '+signs+' exact='+exact);
  }
});

test('sheet rows merge the weld with unsorted and repeated packet rows, keeping the last value',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {vertexFaceAdjacency}=await import('./incrementalVertexUpdate.ts');
  const motion=new NativeCorticalMotion(shape,affine,{},()=>true);
  const rest=Float32Array.from({length:21},(_,i)=>i%6+3),triangles=Uint32Array.of(0,1,2, 2,1,3, 4,5,6);
  const adjacency=vertexFaceAdjacency(triangles,7),hidden=Uint32Array.of(0);
  const packet={indices:Uint32Array.of(6,1,4,6,5),positions:Float32Array.from({length:15},(_,i)=>50+i)};
  const pose=()=>motion.sheet(rest,triangles,adjacency,hidden,packet);
  const first=pose();
  assert.deepEqual(first.indices,Uint32Array.of(0,1,2,3,4,5,6));
  // Row 1 is inside the weld and uses the current field. The other
  // component has no hidden face and takes its packet rows verbatim.
  assert.deepEqual(first.positions,Float32Array.of(...rest.subarray(0,12),56,57,58,62,63,64,59,60,61));
  packet.indices.set([0,0,4,4,6]);
  const second=pose();
  assert.deepEqual(second.indices,Uint32Array.of(0,1,2,3,4,6));
  assert.deepEqual(second.positions,Float32Array.of(...rest.subarray(0,12),59,60,61,62,63,64));
});

test('surface bindings notice newly moving cells, reordered rows, later surfaces and reset',async()=>{
  const THREE=await import('three');
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const {VectorRows}=await import('./nativeFieldRows.ts');
  const plane=x=>new THREE.Mesh(new THREE.PlaneGeometry(.5,.5).translate(x,x,x),new THREE.MeshStandardMaterial());
  const pia=plane(8),near=plane(2),far=plane(13),later=plane(13);
  pia.geometry.setAttribute('sourcePialVoxel',pia.geometry.getAttribute('position').clone());
  const atlas=new NativeDisplacement(pia,shape,true),field=new NativeCorticalMotion(shape,affine,{},()=>true);
  const lo=(2*N+2)*N+2,hi=(13*N+13)*N+13;
  const bound=mesh=>mesh.geometry.getAttribute('nativeLookup').getX(0)>0;
  let rows;
  const step=(ids,x,y)=>{
    rows=new VectorRows(Int32Array.from(ids),Float64Array.of(x,0,0,0,y,0),rows);
    atlas.publish(field.update(rows.record()));
  };
  try{
    atlas.follow(near);atlas.follow(far);
    step([lo,hi],.2,.01);
    assert.ok(bound(near)&&!bound(far));
    step([hi,lo],.3,0);
    assert.ok(bound(far));
    atlas.follow(later);
    assert.ok(bound(later));
    atlas.publish(undefined);
    assert.ok(!bound(near)&&!bound(far)&&!bound(later));
    step([hi,lo],.3,0);
    assert.ok(bound(far)&&bound(later)&&!bound(near));
    step([hi,lo],.3,.011);
    assert.ok(bound(near));
    const moved=[];
    field.eachMoved(id=>moved.push(id));
    assert.deepEqual(moved,[hi,lo]);
  }finally{
    atlas.dispose();
    for(const mesh of [pia,near,far,later]){mesh.material.dispose();mesh.geometry.dispose();}
  }
});

test('the native tile mask visits exactly the mixed cubes in xyz order, including zeros and the outer halo',async()=>{
  const {TileCrossings}=await import('./nativeSampleSurface.ts');
  const finder=new TileCrossings(),size=[5,4,3],fronts=new Map();
  const cut=(x,y,z)=>{
    const a=x>>2,b=y>>2,c=z>>2;
    if(a>=size[0]||b>=size[1]||c>=size[2])return false;
    const row=fronts.get((a*size[1]+b)*size[2]+c);
    return !!row&&row[16*(x&3)+4*(y&3)+(z&3)]<=0;
  };
  for(const seed of [0,1,2,11,0]){
    fronts.clear();
    if(seed)for(let c=0;c<60;c++)if((c+seed)%4){
      fronts.set(c,Int8Array.from({length:64},(_,k)=>seed===1?0:((c*7+k*seed)%13)-4));
    }
    for(const lo of [[0,0,0],[2,2,0],[4,0,2],[4,2,2]]){
      const expected=[];
      for(let x=0;x<8;x++)for(let y=0;y<8;y++)for(let z=0;z<8;z++){
        let count=0;
        for(let k=0;k<8;k++)count+=Number(cut(4*lo[0]+x+(k>>2),4*lo[1]+y+((k>>1)&1),4*lo[2]+z+(k&1)));
        if(count&&count<8)expected.push((x+4)*256+(y+4)*16+z+4);
      }
      assert.deepEqual(finder.find(lo,size,fronts),expected);
    }
  }
});

test('a resident rim follows staged edits, tile-only cuts, gap rows, separate openings and Reset',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const {RimReader}=await import('./nativeRimSlots.ts');
  const size=[30,9,10],labels=Uint16Array.from({length:2700},(_,i)=>i%10<=5?7:0);
  const p=[],normals=[],triangles=[];
  for(let x=0;x<=30;x++)for(let y=0;y<=9;y++){
    const i=x*10+y;
    p.push(x,y,5);normals.push(0,0,1);
    if(x&&y)triangles.push(i-11,i-1,i,i-11,i,i-10);
  }
  const init={shape:size,n:4,spacingMm:1,labels,pialRegions:[7],regions:[{id:7,name:'brain',material:'soft_tissue'}],outward:[0,0,1],
    pial:{positions:Float32Array.from(p),normals:Float32Array.from(normals),triangles:Uint32Array.from(triangles)}};
  const id=(x,z)=>(x*9+4)*10+z,bytes=fn=>Buffer.from(Int8Array.from({length:64},(_,k)=>fn(k))).toString('base64');
  const side=bytes(k=>[127,64,-64,-127][k&3]);
  const row=(x,z,r)=>[z>5?-1-id(x,z):id(x,z),7,null,z===5?side:null,
    bytes(k=>Math.min(127,Math.max(-127,24*((2*(k>>4)-3)**2+(2*((k>>2)&3)-3)**2-r))))];
  const a=row(4,5,5),b=row(24,5,6),deep=row(4,2,5),gap=row(4,6,5);
  const request={digest:'wall',nativeFront:true,nativeGapRows:true,law:'pia-clipped-v2',quantumMm:.125/127};
  const builders=[false,true].map(persistent=>({core:new MaterialBandCore(init,true,false,false,persistent),reader:new RimReader()}));
  const columns=['positions','normals','owners','wall','nodes','vertexNodes','vertexWeights','pialFace','pialBary','patch','hidden','tint','tissue','depthMm'];
  let saved,original;
  const step=(set,drop=[],reset=false,stage=[])=>{
    const [slow,fast]=builders.map(({core,reader})=>{
      if(stage.length)core.stage({...request,set:stage,drop:[]});
      const result=reset?core.build({...request,rows:set}):core.apply({...request,set,drop});
      // Transfer every geometry column just as the worker does. Clip rows stay resident.
      const buffers=new Set();
      const collect=value=>{
        if(!value||typeof value!=='object')return;
        if(ArrayBuffer.isView(value)){buffers.add(value.buffer);return;}
        for(const [k,v] of value instanceof Map?value:Object.entries(value))if(k!=='clip')collect(v);
      };
      collect(result);
      const moved=structuredClone(result,{transfer:[...buffers]});
      const order=moved.nativeUpdate.rimOrder;
      reader.install(moved);
      return {moved,order};
    });
    assert.deepEqual(fast.order,slow.order);
    const compare=(a,b)=>{for(const k of columns)assert.deepEqual(a?.[k],b?.[k],k);};
    compare(fast.moved,slow.moved);
    const x=fast.moved.nativeUpdate,y=slow.moved.nativeUpdate;
    for(const key of ['reset','rim','rebuiltRims','clip'])assert.deepEqual(x[key],y[key]);
    assert.deepEqual([...x.tiles.keys()],[...y.tiles.keys()]);
    for(const [k,v] of x.tiles)compare(v,y.tiles.get(k));
    if(!saved){saved=fast.moved;original=structuredClone(saved);}
    return fast.moved;
  };
  assert.ok(step([a],[],true).wall.length);
  step([row(4,5,7)]);
  step([deep]);
  step([gap],[],false,[row(4,5,3)]);
  step([b]);
  step([row(24,5,2)]);
  step([row(4,5,6)],[gap[0]]);
  const native=builders[1].core.native;
  assert.ok(native.rimScratch);
  const small=native.grid.field.uncut.length;
  step([row(5,5,7)]);
  const wide=native.grid.field.uncut.length;
  assert.notEqual(small,wide);
  assert.equal(native.spare,undefined);
  step([],[b[0],id(5,5)]);
  step([],[a[0],deep[0]]);
  assert.equal(native.grid,undefined);
  assert.equal(native.spare,undefined);
  assert.equal(native.rimScratch,undefined);
  assert.equal(step([]).nativeUpdate.tiles.size,0);
  step([b],[],true);
  assert.deepEqual(saved,original);
});

test('compact wall slots preserve duplicate owners and signed zero through reordering, shrink and reuse',async()=>{
  const {RimWriter,RimReader,rimSlot}=await import('./nativeRimSlots.ts');
  const writer=new RimWriter(),reader=new RimReader();
  let saved,original;
  const send=(ids,negative=false)=>{
    const part={wall:Uint32Array.from(ids,(v,i)=>i)};
    for(const [name,width] of Object.entries({positions:3,normals:3,owners:1,pialBary:3,pialFace:1,vertexWeights:4,tint:3,tissue:4,depthMm:1})){
      const Column=['owners','pialFace'].includes(name)?Int32Array:Float32Array;
      part[name]=Column.from(ids.flatMap(id=>Array.from({length:width},(_,i)=>id*8+i)));
    }
    if(negative)part.positions[0]=-0;
    const order=writer.order([part]);
    const result={nativeUpdate:{rimOrder:order,reset:order.sequence===1}};
    // Section 33 columns can start partway through a larger packet.
    for(const [key,input] of Object.entries(part)){
      const face=key==='wall',indices=face?order.faces:order.vertices,width=face?3:input.length/ids.length||1;
      const values=[];
      for(let i=0;i<indices.length;i++)if(indices[i]<0)for(let k=0;k<width;k++){
        const value=input[width*i+k];
        values.push(face?rimSlot(order.vertices[value]):value);
      }
      result[key]=input.constructor.from([99,...values,88]).subarray(1,-1);
    }
    reader.install(result);
    for(const key of Object.keys(part))assert.deepEqual(result[key],part[key],key);
    if(!saved){saved=result;original=structuredClone(saved);}
    return order;
  };
  assert.equal(send([0,0,1]).vertexWrites,3);
  assert.equal(send([0,0,1]).vertexWrites,0);
  assert.ok(send([0,0,1],true).vertexWrites>0);
  send([0,1,0]);
  send(Array.from({length:96},(_,i)=>i%13));
  assert.equal(send([]).vertexLimit,0);
  assert.equal(send([1,0,1]).vertexWrites,3);
  assert.deepEqual(saved,original);
});

test('a tile keeps its own section 33 columns after the input record and a neighbouring tile are released',async()=>{
  const {readNativeWall}=await import('./nativeWallRecord.ts');
  const words=new Int32Array(26+36);
  words[0]=1;words[25]=36;
  // Two single-vertex tiles, no triangles, and one retirement.
  const table=[4,1,1,0,5,0,0,0,6,1,1,0];
  words.set([3,6,6,2,8,8,6,2,0,6,8,2],26);
  const payload=Int32Array.from([...words,...table,...Array.from({length:54},(_,i)=>i+1)]);
  const {tiles}=readNativeWall(payload.buffer,'packet').nativeUpdate;
  assert.equal(tiles.get(5),null);
  const a=tiles.get(4),b=tiles.get(6),prior=structuredClone(b);
  assert.equal(a.owners[0],13);
  assert.equal(b.owners[0],14);
  assert.equal(b.pialFace[0],-1);
  assert.deepEqual(new Int32Array(b.depthMm.buffer,b.depthMm.byteOffset,1),Int32Array.of(54));
  const bad=payload.slice();
  bad[words.length+1]=2147483647;
  assert.throws(()=>readNativeWall(bad.buffer,'bad'),/tile columns/);
  structuredClone(payload,{transfer:[payload.buffer,a.positions.buffer]});
  assert.deepEqual(b,prior);
});

test('boundary loops keep the first eligible directed edge after shared and repeated edges cancel',async()=>{
  const {directedLoops}=await import('./materialBoundarySurface.ts');
  const edges=(triangles,on)=>{
    const candidates=[];
    for(let t=0;t<triangles.length;t+=3)for(let i=0;i<3;i++){
      const a=triangles[t+i],b=triangles[t+(i+1)%3];
      if(on(a)&&on(b))candidates.push([a,b]);
    }
    const next=new Map(),seen=new Set(),loops=[];
    for(const [a,b] of candidates){
      const shared=candidates.filter(([p,q])=>a===p&&b===q||a===q&&b===p);
      if(shared.length===1&&!next.has(a))next.set(a,b);
    }
    for(const start of next.keys()){
      if(seen.has(start))continue;
      const loop=[];
      let id=start;
      while(id!==undefined&&!seen.has(id)){loop.push(id);seen.add(id);id=next.get(id);}
      if(id===start&&loop.length>=3)loops.push(loop);
    }
    return loops;
  };
  const faces=[0,1,2, 2,1,3, 4,5,6, 4,7,8, 9,10,11, 10,11,9, 12,12,13];
  for(let shift=0;shift<faces.length;shift+=3){
    const rotated=Uint32Array.from([...faces.slice(shift),...faces.slice(0,shift)]);
    for(const on of [()=>true,v=>v!==4,v=>v<6,v=>!(v%2)])
      assert.deepEqual(directedLoops(rotated,on),edges(rotated,on));
  }
});
