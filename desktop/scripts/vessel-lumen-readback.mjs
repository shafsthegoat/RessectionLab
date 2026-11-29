// Read back drawn vessel lumens on a dumped state (scripts/dump_drawn_material_state.py): for each named
// path, the engine's continuity and unresolved spans, and per span whether the drawn bore is present.
// Usage (from desktop/): node --experimental-strip-types scripts/vessel-lumen-readback.mjs <state-dir> path-419 path-494
import fs from 'node:fs';
import path from 'node:path';
import * as THREE from 'three';
import {loadOperativeSourceSurfaces} from '../src/operative-source-surfaces.ts';
import {OperativeSourceScene} from '../src/viewer/operativeSourceScene.ts';

const [dir, ...ids] = process.argv.slice(2);
const meta = JSON.parse(fs.readFileSync(path.join(dir, 'meta.json'))), view = JSON.parse(fs.readFileSync(path.join(dir, 'view.json')));
const b = fs.readFileSync(path.join(dir, 'labels.u16')), labels = new Uint16Array(b.buffer, b.byteOffset, b.byteLength / 2);
const descriptor = JSON.parse(fs.readFileSync(meta.asset));
const api = {operativeSourceSurfaces: async () => ({status: 'available', caseHash: 'a', assetName: 'x', header: descriptor.header, arrays: descriptor.arrays}),
  readAsset: async id => new Uint8Array(fs.readFileSync(id))};
const loaded = await loadOperativeSourceSurfaces(api, 'a');
const {regions, affine} = view.scene;
const scene = new OperativeSourceScene(loaded.asset, regions.map(r => ({name: r.name, kind: r.material})), view.operativeExposureV1.exteriorNormalRas,
  () => new THREE.MeshStandardMaterial({side: THREE.DoubleSide}));
scene.setOwner(labels, regions);
// The ordinary microscope draws a source exterior through unresolved coverage spans.
scene.appearance(() => true, () => {}, false, [], true);
scene.update(view);
scene.group.updateMatrixWorld(true);
const out = {};
for (const id of ids) {
  const row = view.vesselLumenV1.segments.find(s => s.id === id);
  const meshes = scene.group.children.filter(m => m.name.endsWith(':' + id));
  const points = row.pointsRasMm.map(p => new THREE.Vector3(...p));
  // Bend: the station where the centreline turns most.
  let bend = 1, turn = 0;
  for (let i = 1; i + 1 < points.length; i++) {
    const a = points[i].clone().sub(points[i - 1]).normalize(), c = points[i + 1].clone().sub(points[i]).normalize();
    const angle = Math.acos(Math.min(1, a.dot(c)));
    if (angle > turn) { turn = angle; bend = i; }
  }
  // Per span: drawn wall vertices within the lumen radius + 0.6 mm of the span's segment (world RAS).
  const spans = [];
  const segment = new THREE.Line3(), q = new THREE.Vector3(), v = new THREE.Vector3();
  const vertices = meshes.flatMap(m => { const p = m.geometry.getAttribute('position'), list = [];
    for (let i = 0; i < p.count; i++) list.push(v.fromBufferAttribute(p, i).clone().applyMatrix4(m.matrixWorld)); return list; });
  for (let i = 0; i + 1 < points.length; i++) {
    segment.set(points[i], points[i + 1]);
    const reach = Math.max(row.lumenRadiiMm[i], row.lumenRadiiMm[i + 1]) + row.wallThicknessMm + .6;
    let near = 0;
    for (const p of vertices) if (segment.closestPointToPoint(p, true, q).distanceTo(p) <= reach) near++;
    spans.push(near);
  }
  out[id] = {continuity: row.continuity, cut: row.cut, unresolvedSourceSpans: row.unresolvedSourceSpans ?? [], meshes: meshes.map(m => m.name),
    spans: spans.length, spansDrawn: spans.filter(n => n > 0).length, emptySpans: spans.map((n, i) => n ? null : i).filter(i => i !== null),
    bend: {station: bend, turnDeg: Math.round(turn * 180 / Math.PI), rasMm: points[bend].toArray().map(x => Math.round(x * 100) / 100), radiusMm: row.lumenRadiiMm[bend]}};
}
console.log(JSON.stringify({state: meta.position, stateId: meta.stateId, paths: out}, null, 1));
