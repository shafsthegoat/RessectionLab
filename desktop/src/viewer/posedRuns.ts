/** Picking a surface whose geometry stays at rest while the vertex stage moves it. Only the runs of triangles that a ray
 * can meet are placed on the page, each once a publication, and the ordinary raycast is run on those. */
import * as THREE from 'three';
import {nativeRayBlocks, runSize} from './nativeRayBlocks.ts';
import {bindProbeBounds, localReach, rayMeetsBox, rayTriangles} from './sourcePickingBvh.ts';
import {useReference} from './referencePaths.ts';

/** What moves the surface. */
export interface PosedField {
  /** Counts the publications. */
  readonly revision: number;
  /** No drawn point lies farther from its place along an axis. */
  readonly margin: number;
  readonly shape: readonly number[];
  /** The box at boxes[b] through everywhere its points may have been moved to. */
  sweep(boxes: Float32Array, b: number): Float32Array;
}
/** What a ray needs of one surface. `place` gives a vertex as it is drawn, and its normal when the surface asks for it. */
export interface PosedCast {
  mesh: THREE.Mesh;
  rest: THREE.BufferAttribute;
  place: (i: number, out: THREE.Vector3, normal?: THREE.Vector3) => void;
  normals?: boolean;
  /** The triangles before any was hidden: an index edited in place may show them again. */
  whole?: ArrayLike<number>;
  stamp: number;
  revision: number;
  boxes?: Float32Array;
  boxesOf?: ArrayLike<number> | null;
  drawn?: Float32Array;
  posed?: THREE.BufferGeometry;
  seen?: Uint32Array;
  placed?: Uint32Array;
}

/** A run of faces whose resting box, swept through the offsets around it, meets the ray is posed once per publication and
 * then judged by the box it is drawn in. */
export function castPosedRuns(f: PosedCast, field: PosedField, raycast: THREE.Mesh['raycast'], caster: THREE.Raycaster,
  hits: THREE.Intersection[], attributes: string[] = []) {
  const {mesh} = f, source = mesh.geometry;
  if (source.getAttribute('position') !== f.rest || mesh.matrixWorld.determinant() === 0) { raycast.call(mesh, caster, hits); return; }
  const index = source.index, ids = index?.array as Uint32Array | undefined, whole = f.whole ?? ids ?? null;
  if (!f.posed || f.boxesOf !== whole) {
    f.posed?.dispose();
    f.boxesOf = whole;
    f.boxes = nativeRayBlocks(f.rest.array as Float32Array, whole as Uint32Array | null);
    f.drawn = new Float32Array(f.boxes.length);
    f.seen = new Uint32Array(f.boxes.length / 6);
    f.placed = new Uint32Array(f.rest.count);
    f.stamp = 0;
    f.revision = -1;
    f.posed = new THREE.BufferGeometry();
    for (const name of attributes) if (name !== 'position') f.posed.setAttribute(name, source.getAttribute(name));
    f.posed.setAttribute('position', f.rest.clone());
    if (f.normals) f.posed.setAttribute('normal', (source.getAttribute('normal') as THREE.BufferAttribute).clone());
    f.posed.boundingSphere = new THREE.Sphere(new THREE.Vector3(), Infinity);
  }
  const {posed, boxes, drawn, seen, placed} = f as Required<PosedCast>, to = posed.getAttribute('position') as THREE.BufferAttribute;
  const turned = f.normals ? posed.getAttribute('normal') as THREE.BufferAttribute : undefined;
  if (posed.index !== index) posed.setIndex(index);
  if (f.revision !== field.revision) { f.revision = field.revision; f.stamp++; bindProbeBounds(posed, boxes, field.margin); }
  const ray = new THREE.Ray().copy(caster.ray).applyMatrix4(new THREE.Matrix4().copy(mesh.matrixWorld).invert());
  const {start, count} = source.drawRange, total = ids?.length ?? f.rest.count, end = Math.min(start + count, total);
  const slack = 32 * 2 ** -23 * (Math.max(...field.shape) + 1) + 1e-5, point = new THREE.Vector3(), normal = new THREE.Vector3(), box = new THREE.Box3();
  const every = useReference('native-ray-runs'), most = every ? Infinity : localReach(caster, mesh, ray);
  const meets = (b: number, i: number) => {
    if (!rayMeetsBox(ray, boxes, b, field.margin + 1e-5, most)) return false;
    const run = b / 6;
    if (seen[run] !== f.stamp) {
      if (field.margin < Infinity && !rayMeetsBox(ray, field.sweep(boxes, b), 0, field.margin * 32 * 2 ** -23 + slack)) return false;
      seen[run] = f.stamp;
      box.makeEmpty();
      for (let k = i, last = Math.min(i + runSize, total); k < last; k++) {
        const v = whole ? whole[k] : k;
        // About six faces share a vertex.
        if (placed[v] !== f.stamp) {
          placed[v] = f.stamp;
          f.place(v, point, turned && normal);
          to.setXYZ(v, point.x, point.y, point.z);
          turned?.setXYZ(v, normal.x, normal.y, normal.z);
        }
        box.expandByPoint(point.fromBufferAttribute(to, v));
      }
      box.min.toArray(drawn, b); box.max.toArray(drawn, b + 3);
    }
    return rayMeetsBox(ray, drawn, b);
  };
  mesh.geometry = posed;
  try {
    let first = -1;
    for (let b = 0, i = 0; b <= boxes.length; b += 6, i += runSize) {
      if (b < boxes.length && meets(b, i)) { if (first < 0) first = i; continue; }
      if (first < 0) continue;
      const lo = Math.max(first, start), hi = Math.min(i, end);
      first = -1;
      if (lo >= hi) continue;
      const cast = (from: number, size: number) => { posed.setDrawRange(from, size); raycast.call(mesh, caster, hits); };
      if (every || lo % 3) cast(lo, hi - lo);
      else rayTriangles(ray, to.array, ids, lo, hi, cast);
    }
  } finally { mesh.geometry = source; }
}
