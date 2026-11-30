// Drawn surface versus engine material on a dumped state (scripts/dump_drawn_material_state.py).
// Usage (from desktop/): node --experimental-strip-types scripts/drawn-material-audit.mjs <state-dir> [--out audit.json]
//   [--no-vacancy] [--rays rays.json]  (rays.json: [{origin:[R,A,S],direction:[..],label}] replaces the opening grid)
// Rays: a 1 mm grid over the bone flap footprint (eroded 2 mm), along the microscope axis
// (inward exterior normal) and along the oblique 20 degree working view at azimuth -135.
import fs from 'node:fs';
import path from 'node:path';
import * as THREE from 'three';
import {loadOperativeSourceSurfaces} from '../src/operative-source-surfaces.ts';
import {OperativeSourceScene} from '../src/viewer/operativeSourceScene.ts';
import {BrainShiftDisplay} from '../src/viewer/brainShiftField.ts';
import {auditRay, engineGroup, firstDrawn, rayGrid, summarizeAudit} from '../src/viewer/drawnMaterialAudit.ts';
import {cavityEnclosedVolume, distanceToRemovedBoundary, sampleCavity} from '../src/viewer/sourceCavityField.ts';
import {contourChains, edgeRoughness} from '../src/viewer/boneCutMesh.ts';
import {clipSheet} from '../src/viewer/sourceSurfaceGeometry.ts';
import {sourceVoxel} from '../src/viewer/exposureAnatomy.ts';
import {microscopeSweepCamera} from '../electron/walkthrough-camera.mjs';

const args = process.argv.slice(2);
const dir = path.resolve(args[0]);
const flag = name => args.includes(name);
const option = name => { const i = args.indexOf(name); return i < 0 ? undefined : args[i + 1]; };
const meta = JSON.parse(fs.readFileSync(path.join(dir, 'meta.json')));
const view = JSON.parse(fs.readFileSync(path.join(dir, 'view.json')));
const read = (file, Type) => { const b = fs.readFileSync(path.join(dir, file)); return new Type(b.buffer, b.byteOffset, b.byteLength / Type.BYTES_PER_ELEMENT); };
const labels = read('labels.u16', Uint16Array);
// --rest: compare against the rest labels with no brain shift (separates registration from shift).
const occupancy = flag('--rest') ? Int32Array.from(labels, (l, i) => l ? i + 1 : 0) : read('occupancy.i32', Int32Array);
if (flag('--rest')) delete view.brainShiftV1;
const descriptor = JSON.parse(fs.readFileSync(meta.asset));
const caseHash = 'audit';
const api = {operativeSourceSurfaces: async () => ({status: 'available', caseHash, assetName: descriptor.assetName, header: descriptor.header, arrays: descriptor.arrays}),
  readAsset: async id => new Uint8Array(fs.readFileSync(id))};
const started = performance.now();
const loaded = await loadOperativeSourceSurfaces(api, caseHash);
if (loaded.status !== 'available') throw Error('asset unavailable: ' + loaded.reason);
const {shape, affine, regions} = view.scene;
const exterior = view.operativeExposureV1.exteriorNormalRas;
const scene = new OperativeSourceScene(loaded.asset, regions.map(r => ({name: r.name, kind: r.material})), exterior,
  () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
scene.setOwner(labels, regions);
scene.update(view);
scene.appearance(() => true, () => {}, false, [], true);
const shift = new BrainShiftDisplay();
const active = shift.update(view.brainShiftV1 ?? null, affine);
const shiftingIds = new Set(view.brainShiftV1?.display?.regionIds ?? []);
const shiftingNames = new Set(regions.filter(r => shiftingIds.has(r.id)).map(r => r.name));
const references = scene.scenarioSurfaces();
const shifted = new Set(active ? [...shiftingNames].map(name => references.get(name)).filter(Boolean) : []);
const cortex = [...scene.replaced].find(name => /cortex/i.test(name));
if (active && shiftingNames.has(cortex)) { scene.syncCavityShift(shift); for (const mesh of scene.cavityMeshes) shifted.add(mesh); if (scene.arachnoidSourceMesh) shifted.add(scene.arachnoidSourceMesh); }
scene.vacancyEnabled = !flag('--no-vacancy');
scene.syncSourceVacancy(view);
// --no-cavity-clip: diagnostic, draw removed-tissue surfaces as if no cavity clip ran.
if (flag('--no-cavity-clip')) scene.cavity.set(null);
scene.group.updateMatrixWorld(true);
const groups = new Map(regions.map(r => [r.id, engineGroup(r)]).filter(([, g]) => g));
const inputs = {meshes: scene.picks, shape, affine, groups, labels, occupancy, shifted, shift: active ? shift.grid : null};

const matrix = new THREE.Matrix4().set(...affine.flat());
const centreOf = cell => new THREE.Vector3(Math.floor(cell / (shape[1] * shape[2])), Math.floor(cell / shape[2]) % shape[1], cell % shape[2]).applyMatrix4(matrix);
let sets;
if (option('--rays')) {
  const rows = JSON.parse(fs.readFileSync(option('--rays')));
  sets = {explicit: rows.map(r => ({origin: new THREE.Vector3(...r.origin), direction: new THREE.Vector3(...r.direction).normalize(), label: r.label}))};
} else {
  // The bone flap footprint in the plane normal to the exterior: 0.5 mm raster, eroded 2 mm.
  const n = new THREE.Vector3(...exterior).normalize();
  const bone = view.operativeExposureV1.bodies.bone.cells.map(centreOf);
  const centre = bone.reduce((s, p) => s.add(p), new THREE.Vector3()).multiplyScalar(1 / bone.length);
  const reference = Math.abs(n.z) > .9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 0, 1);
  const u = reference.clone().cross(n).normalize(), v = n.clone().cross(u);
  const plane = p => { const d = p.clone().sub(centre); return [d.dot(u), d.dot(v)]; };
  const pts = bone.map(plane), R = Math.ceil(Math.max(...pts.map(([a, b]) => Math.hypot(a, b)))) + 2, cell = .5, size = Math.ceil(2 * R / cell) + 1;
  const foot = new Uint8Array(size * size), at = (a, b) => [Math.round((a + R) / cell), Math.round((b + R) / cell)];
  for (const [a, b] of pts) for (let da = -.8; da <= .8; da += cell) for (let db = -.8; db <= .8; db += cell) {
    const [i, j] = at(a + da, b + db); if (i >= 0 && j >= 0 && i < size && j < size) foot[i * size + j] = 1;
  }
  const inside = (a, b, margin) => {
    for (let k = 0; k < 16; k++) { const t = k * Math.PI / 8, [i, j] = at(a + margin * Math.cos(t), b + margin * Math.sin(t));
      if (i < 0 || j < 0 || i >= size || j >= size || !foot[i * size + j]) return false; }
    const [i, j] = at(a, b); return !!foot[i * size + j];
  };
  const keep = p => { const [a, b] = plane(p); return inside(a, b, 2); };
  const oblique = microscopeSweepCamera(centre.toArray(), exterior, 20, -135);
  const obliqueDirection = new THREE.Vector3(...oblique.target).sub(new THREE.Vector3(...oblique.position)).normalize();
  sets = {microscopeAxis: rayGrid(centre, n, R, 1, 90, keep), oblique20: rayGrid(centre, n, R, 1, 90, keep, obliqueDirection)};
}
if (flag('--all-hits')) {
  const only = option('--only') ? new Set(JSON.parse(fs.readFileSync(option('--only')))) : null;
  for (const ray of Object.values(sets)[0]) {
    if (only && !only.has(ray.label)) continue;
    const caster = new THREE.Raycaster(ray.origin, ray.direction, 0, 300), hits = [];
    for (const mesh of inputs.meshes) { const side = mesh.material.side; mesh.material.side = THREE.DoubleSide; mesh.raycast(caster, hits); mesh.material.side = side; }
    hits.sort((a, b) => a.distance - b.distance);
    console.log(ray.label, hits.slice(0, 8).map(h => h.object.name.replace('source-', '') + '@' + h.distance.toFixed(2)).join(' '));
  }
}
// --bone-residual: distance (cells) from the drawn bone cut walls to the engine's removed bone cells.
let boneResidual = null;
if (flag('--bone-residual')) {
  const bone = new Set(regions.filter(r => r.material === 'bone').map(r => r.id));
  const removedBone = new Set(view.removed.filter(c => bone.has(labels[c])));
  const ds = [];
  for (const mesh of scene.group.children.filter(m => m.name.startsWith('source-drilled-wall'))) {
    const p = mesh.geometry.getAttribute('position'), index = mesh.geometry.getIndex();
    const depth = mesh.geometry.getAttribute('cutDepth'), total = mesh.geometry.getAttribute('cutTotal');
    const used = new Set(index ? Array.from(index.array) : []);
    // Only the drawn part (within the vault; the shader discards the rest).
    for (const v of used) if (!depth || (depth.getX(v) >= 0 && depth.getX(v) <= total.getX(v))) ds.push(distanceToRemovedBoundary([p.getX(v), p.getY(v), p.getZ(v)], removedBone, shape, 3));
  }
  ds.sort((a, b) => a - b);
  const far = ds.filter(d => !Number.isFinite(d) || d > 2).length;
  if (far) console.log('BONE_FAR', far, 'of', ds.length);
  if (far && flag('--bone-debug')) {
    const cols = new Set([...removedBone].map(c => Math.floor(c / shape[2])));
    const hist = {};
    for (const mesh of scene.group.children.filter(m => m.name.startsWith('source-drilled-wall'))) {
      const p = mesh.geometry.getAttribute('position'), depth = mesh.geometry.getAttribute('cutDepth'), total = mesh.geometry.getAttribute('cutTotal');
      for (const v of new Set(mesh.geometry.getIndex().array)) {
        if (!(depth.getX(v) >= 0 && depth.getX(v) <= total.getX(v))) continue;
        const d = distanceToRemovedBoundary([p.getX(v), p.getY(v), p.getZ(v)], removedBone, shape, 3);
        if (Number.isFinite(d) && d <= 2) continue;
        let best = 99; const x = p.getX(v), y = p.getY(v);
        for (const c of cols) { const cx = Math.floor(c / shape[1]), cy = c % shape[1]; best = Math.min(best, Math.hypot(cx - x, cy - y)); }
        const k = `${mesh.name} inplane ${Math.round(best)} depth ${Math.round(depth.getX(v))}/${Math.round(total.getX(v))}`; hist[k] = (hist[k] ?? 0) + 1;
      }
    }
    console.log(Object.entries(hist).sort((a, b) => b[1] - a[1]).slice(0, 15));
  }
  boneResidual = ds.length ? {vertices: ds.length, medianCells: ds[ds.length >> 1], p95Cells: ds[Math.floor(.95 * ds.length)], maxCells: ds.at(-1)} : null;
  console.log('BONE_RESIDUAL', JSON.stringify(boneResidual));
}
// Cavity: the level, its volume match and the distance (cells) from each drawn wall vertex to the
// engine's removed-cell faces (rest frame, the frame the field is built in).
let cavity = null;
const wall = scene.cavityMeshes[0];
if (wall && scene.cavity.field) {
  const brainIds = new Set(regions.filter(r => ['soft_tissue', 'tumor', 'vessel', 'functional_region'].includes(r.material)).map(r => r.id));
  const removedBrain = new Set(view.removed.filter(c => brainIds.has(labels[c])));
  const keep = wall.geometry.getAttribute('cavityKeep'), pos = wall.geometry.getAttribute('position');
  const used = new Set(wall.geometry.index.array), ds = [];
  let kept = 0;
  for (const v of used) {
    if (keep.getX(v) < 0) continue;
    kept++;
    ds.push(distanceToRemovedBoundary([pos.getX(v), pos.getY(v), pos.getZ(v)], removedBrain, shape, 3));
  }
  ds.sort((a, b) => a - b);
  // The level is matched on the removed cells' own field (the drawn field adds the open space over the cut).
  const enclosed = cavityEnclosedVolume(scene.cavityVolume?.removedField ?? scene.cavity.field, scene.cavity.level), target = scene.cavityVolume?.cells ?? 0;
  cavity = {level: scene.cavity.level, targetCells: target, enclosedCells: enclosed, volumeError: target ? enclosed / target - 1 : null,
    vertices: used.size, drawnVertices: kept, medianCells: ds[ds.length >> 1], p95Cells: ds[Math.floor(.95 * ds.length)], maxCells: ds.at(-1),
    rebuildMs: scene.timings?.cavityMs};
  console.log('CAVITY', JSON.stringify(cavity));
}
// --bone-rim: the cut tables' contours: roughness (RMS from a 5 mm moving average), in-plane distance of
// the outer contour to the engine's removed bone columns, watertightness with the wall, flipped wall
// faces, and the same roughness for the earlier clip semantics (field at the bound bone coordinates).
let boneRim = null;
if (flag('--bone-rim') && scene.boneRim) {
  const {outer, inner, field, displaced} = scene.boneRim;
  const bone = new Set(regions.filter(r => r.material === 'bone').map(r => r.id));
  const removedBone = new Set(view.removed.filter(c => bone.has(labels[c])));
  const columns = new Set([...removedBone].map(c => Math.floor(c / shape[2])));
  const inColumns = (x, y) => columns.has(Math.round(x) * shape[1] + Math.round(y));
  const columnDistance = (x, y) => {
    // In-plane distance to the nearest face between a removed and a kept column.
    let best = Infinity; const cx = Math.round(x), cy = Math.round(y);
    for (let i = cx - 3; i <= cx + 3; i++) for (let j = cy - 3; j <= cy + 3; j++) {
      const here = columns.has(i * shape[1] + j);
      for (const [di, dj] of [[1, 0], [0, 1]]) {
        if (here === columns.has((i + di) * shape[1] + j + dj)) continue;
        const fx = i + di / 2, fy = j + dj / 2;
        const d = di ? Math.hypot(Math.abs(x - fx), Math.max(0, Math.abs(y - fy) - .5)) : Math.hypot(Math.max(0, Math.abs(x - fx) - .5), Math.abs(y - fy));
        best = Math.min(best, d);
      }
    }
    return best;
  };
  const rough = part => {
    const chains = contourChains(part).filter(c => c.vertices.length > 8);
    let sum = 0, n = 0, worst = 0;
    for (const c of chains) {
      const r = edgeRoughness(part.positions, c.vertices, c.closed, 5);
      sum += r * r * c.vertices.length; n += c.vertices.length; worst = Math.max(worst, r);
    }
    const detail = flag('--rim-detail') ? chains.map(c => ({n: c.vertices.length, closed: c.closed, rms: +edgeRoughness(part.positions, c.vertices, c.closed, 5).toFixed(3)})) : undefined;
    // The same for the in-plane path alone (the table's height along the contour removed).
    const flat = Float32Array.from(part.positions, (v, i) => (i % 3 === 2 ? 0 : v));
    let fsum = 0;
    for (const c of chains) { const r = edgeRoughness(flat, c.vertices, c.closed, 5); fsum += r * r * c.vertices.length; }
    return {chains: chains.length, rms: n ? Math.sqrt(sum / n) : 0, inPlaneRms: n ? Math.sqrt(fsum / n) : 0, worstChain: worst, detail};
  };
  const ds = [];
  for (const c of contourChains(outer)) for (const v of c.vertices) ds.push(columnDistance(outer.positions[3 * v], outer.positions[3 * v + 1]));
  ds.sort((a, b) => a - b);
  // Earlier semantics: the field sampled at each table vertex's bound bone coordinate (a step of 0.6 cell
  // along its normal into a bone label, else its bound cell's centre), clipped per fragment.
  const before = name => {
    const mesh = scene.group.getObjectByName((displaced ? 'source-fixed:' : 'source-surface:') + name);
    const base = mesh?.userData.boneBase;
    if (!base) return null;
    const value = new Float32Array(base.positions.length / 3);
    const isBone = (x, y, z) => { const i = Math.round(x), j = Math.round(y), k = Math.round(z);
      return i >= 0 && j >= 0 && k >= 0 && i < shape[0] && j < shape[1] && k < shape[2] && bone.has(labels[(i * shape[1] + j) * shape[2] + k]); };
    for (let v = 0; v < value.length; v++) {
      const p = [0, 1, 2].map(a => base.positions[3 * v + a]), n = [0, 1, 2].map(a => base.normals[3 * v + a] * .6);
      let q = [p[0] - n[0], p[1] - n[1], p[2] - n[2]];
      if (!isBone(...q)) { const r = [p[0] + n[0], p[1] + n[1], p[2] + n[2]]; q = isBone(...r) ? r : base.cells[v] >= 0 ? sourceVoxel(base.cells[v], shape) : p; }
      value[v] = .5 - sampleCavity(field, q);
    }
    return rough(clipSheet(base.positions, base.normals, base.indices, value));
  };
  const wall = scene.group.getObjectByName('source-drilled-wall:fixed');
  let flipped = 0, gap = 0;
  if (wall) {
    const p = wall.geometry.getAttribute('position'), idx = wall.geometry.getIndex().array, normalOf = t => new THREE.Triangle(
      new THREE.Vector3().fromBufferAttribute(p, idx[t]), new THREE.Vector3().fromBufferAttribute(p, idx[t + 1]), new THREE.Vector3().fromBufferAttribute(p, idx[t + 2])).getNormal(new THREE.Vector3());
    const byEdge = new Map();
    const key3 = i => [p.getX(i), p.getY(i), p.getZ(i)].map(v => v.toFixed(4)).join();
    for (let t = 0; t < idx.length; t += 3) for (let k = 0; k < 3; k++) {
      const a = key3(idx[t + k]), b = key3(idx[t + (k + 1) % 3]), e = a < b ? a + '|' + b : b + '|' + a;
      (byEdge.get(e) ?? byEdge.set(e, []).get(e)).push(t);
    }
    const areaOf = t => new THREE.Triangle(new THREE.Vector3().fromBufferAttribute(p, idx[t]), new THREE.Vector3().fromBufferAttribute(p, idx[t + 1]), new THREE.Vector3().fromBufferAttribute(p, idx[t + 2])).getArea();
    for (const ts of byEdge.values()) if (ts.length === 2 && areaOf(ts[0]) > 1e-3 && areaOf(ts[1]) > 1e-3 && normalOf(ts[0]).dot(normalOf(ts[1])) < 0) flipped++;
    // Every outer and inner contour vertex has a wall vertex at the same position.
    const wallKeys = new Set(Array.from({length: p.count}, (_, i) => key3(i)));
    const contourGap = part => { let worst = 0; for (const c of contourChains(part)) for (const v of c.vertices) {
      const k = [0, 1, 2].map(a => part.positions[3 * v + a].toFixed(4)).join(); if (!wallKeys.has(k)) worst = Math.max(worst, 1); } return worst; };
    gap = Math.max(contourGap(outer));
  }
  // The lifted flap's edge (complementary side of the same cut): only its chains along the cut count (a
  // chain that runs along the kept piece's own reach limit is not a cut edge).
  const flapRough = part => part ? rough({...part, cutEdges: part.cutEdges}) : null;
  boneRim = {displaced, outer: rough(outer), inner: rough(inner), flapOuter: flapRough(scene.flapRim?.outer), flapInner: flapRough(scene.flapRim?.inner), beforeOuter: before('skullOuter'), beforeInner: before('skullInner'),
    outerToRemovedColumns: {median: ds[ds.length >> 1], p95: ds[Math.floor(.95 * ds.length)], max: ds.at(-1)}, wallFlippedEdges: flipped, outerContourMissingInWall: gap,
    rebuildMs: scene.timings.boneCutMs};
  console.log('BONE_RIM', JSON.stringify(boneRim));
}
// --sweep45 R,A,S: for each azimuth, how much of a 3 mm disk around that focus (the cavity mouth) the
// microscope at 45 degrees sees directly: the first drawn surface along rays from the lens is the
// cavity wall or the cortex within 4 mm of the focus.
let sweep45 = null;
if (option('--sweep45')) {
  const focus = new THREE.Vector3(...option('--sweep45').split(',').map(Number));
  sweep45 = [];
  for (let az = -180; az < 180; az += 15) {
    const camera = microscopeSweepCamera(focus.toArray(), exterior, 45, az), eye = new THREE.Vector3(...camera.position);
    const view = focus.clone().sub(eye).normalize(), u = new THREE.Vector3(...camera.up).normalize(), w = view.clone().cross(u).normalize();
    let seen = 0, total = 0;
    for (let i = -3; i <= 3; i += .75) for (let j = -3; j <= 3; j += .75) {
      if (i * i + j * j > 9) continue;
      const target = focus.clone().addScaledVector(u, i).addScaledVector(w, j);
      const direction = target.clone().sub(eye).normalize(), hit = firstDrawn(inputs, {origin: eye, direction, label: ''}, 400);
      total++;
      const name = hit?.mesh ?? '', point = hit ? eye.clone().addScaledVector(direction, hit.distance) : null;
      if (name === 'source-cavity-wall' || (name === 'source-surface:pial' && point.distanceTo(focus) < 4)) seen++;
    }
    sweep45.push([az, +(seen / total).toFixed(2)]);
  }
  console.log('SWEEP45', JSON.stringify(sweep45));
}
const result = {state: meta.position, boneResidual, boneRim, sweep45, cavity, stateId: meta.stateId, vacancy: scene.vacancyEnabled, brainShift: active, shiftedMeshes: [...shifted].map(m => m.name),
  sourceSummary: scene.summary(), sets: {}};
for (const [name, rays] of Object.entries(sets)) {
  const rows = rays.map(ray => ({...auditRay(inputs, ray), origin: ray.origin.toArray(), direction: ray.direction.toArray()}));
  result.sets[name] = {rays: rows.length, summary: summarizeAudit(rows), rows};
}
result.elapsedMs = Math.round(performance.now() - started);
const out = option('--out');
if (out) fs.writeFileSync(out, JSON.stringify(result, null, 1));
const brief = Object.fromEntries(Object.entries(result.sets).map(([k, s]) => [k, {rays: s.rays, summary: s.summary}]));
console.log(JSON.stringify({state: result.state, vacancy: result.vacancy, brainShift: active, elapsedMs: result.elapsedMs, sets: brief}, null, 1));
