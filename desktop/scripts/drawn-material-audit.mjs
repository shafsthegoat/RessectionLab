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
import {auditRay, engineGroup, rayGrid, summarizeAudit} from '../src/viewer/drawnMaterialAudit.ts';
import {distanceToRemovedBoundary} from '../src/viewer/sourceCavityField.ts';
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
    const used = new Set(index ? Array.from(index.array) : []);
    for (const v of used) ds.push(distanceToRemovedBoundary([p.getX(v), p.getY(v), p.getZ(v)], removedBone, shape, 3));
  }
  ds.sort((a, b) => a - b);
  boneResidual = ds.length ? {vertices: ds.length, medianCells: ds[ds.length >> 1], p95Cells: ds[Math.floor(.95 * ds.length)], maxCells: ds.at(-1)} : null;
  console.log('BONE_RESIDUAL', JSON.stringify(boneResidual));
}
const result = {state: meta.position, boneResidual, stateId: meta.stateId, vacancy: scene.vacancyEnabled, brainShift: active, shiftedMeshes: [...shifted].map(m => m.name),
  sourceSummary: scene.summary(), sets: {}};
for (const [name, rays] of Object.entries(sets)) {
  const rows = rays.map(ray => auditRay(inputs, ray));
  result.sets[name] = {rays: rows.length, summary: summarizeAudit(rows), rows};
}
result.elapsedMs = Math.round(performance.now() - started);
const out = option('--out');
if (out) fs.writeFileSync(out, JSON.stringify(result, null, 1));
const brief = Object.fromEntries(Object.entries(result.sets).map(([k, s]) => [k, {rays: s.rays, summary: s.summary}]));
console.log(JSON.stringify({state: result.state, vacancy: result.vacancy, brainShift: active, elapsedMs: result.elapsedMs, sets: brief}, null, 1));
