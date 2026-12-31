/** Visible rest surface of a prepared native brain. Outer faces of all
 * parenchymal labels form ONE boundary. In particular the lesion does not
 * grow a second, closed cap through the cortex. The existing cut wall and
 * displacement field are applied by the source scene. */
import type {Affine, Shape3} from './coordinates.ts';
import * as THREE from 'three';
import type {CavityClip} from './cavityClip.ts';
import {RetainedHead, type HeadGeometry} from './retainedHead.ts';
import {smoothRetainedNormals} from './retainedNormals.ts';

/** A depth ray hits the displaced triangle. Read its cut mask back at
 * the same interpolated rest point as the fragment shader. This test
 * must precede nearest-hit pruning so the cavity floor can win instead. */
export function retainedHitVisible(hit: THREE.Intersection) {
  const mesh = hit.object as THREE.Mesh;
  if (!mesh.userData.retainedCortex) return true;
  const clip = mesh.userData.removalClip as CavityClip | undefined;
  if (!clip?.field || !clip.gated(mesh.material as THREE.Material)) return true;
  const face = hit.face, weights = hit.barycoord;
  const source = mesh.geometry.getAttribute('sourcePialVoxel');
  if (!face || !weights || !source) return false;
  const xyz = THREE.Triangle.getInterpolatedAttribute(source, face.a, face.b, face.c, weights, new THREE.Vector3());
  return !clip.removed(xyz.toArray());
}

/** Independent of depth and material scoring. A pick near a grazing
 * edge can change with even a small displacement of the pial surface. */
export function retainedHitEvidence(hit: THREE.Intersection) {
  const mesh = hit.object as THREE.Mesh;
  const ownerCell = mesh.userData?.retainedFaces?.[hit.faceIndex ?? -1] as number | undefined;
  if (ownerCell === undefined) return {};
  const f = hit.face, w = hit.barycoord, a = mesh.geometry.getAttribute('sourcePialVoxel');
  if (!a || !f || !w) return {ownerCell};
  const rest = THREE.Triangle.getInterpolatedAttribute(a, f.a, f.b, f.c, w, new THREE.Vector3());
  return {ownerCell, restShiftMm: rest.applyMatrix4(mesh.matrixWorld).distanceTo(hit.point)};
}

export function retainedBrain(owner: Uint16Array, labels: Set<number>, lesions: Set<number>,
                              masks: string, shape: Shape3, affine: Affine) {
  const {fixed} = RetainedHead.rest(owner, labels, masks).build(shape, affine);
  smoothRetainedNormals(fixed, .95);
  return splitLesions(fixed, owner, lesions);
}

/** Split after smoothing. The same position and normal run through the
 * junction, but a hit reports the label of the face, never the first
 * vertex's (possibly different) label. Zero denotes the pial layer. */
function splitLesions(part: HeadGeometry, owner: Uint16Array, lesions: Set<number>) {
  const {indices, faceCells, positions, normals, cells} = part;
  const ids = new Uint16Array(faceCells.length);
  const counts = new Map<number, number>();
  for (let f = 0; f < faceCells.length; f++) {
    const label = owner[faceCells[f]];
    const id = ids[f] = lesions.has(label) ? label : 0;
    counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  const result = new Map<number,HeadGeometry>();
  if (counts.size === 1) return result.set(ids[0], part);
  const remap = new Int32Array(cells.length);
  for (const [id, count] of counts) {
    // Keep the larger pial buffers and only copy the affected vertices of
    // each exposed lesion. No subdivision, extrapolation or offset.
    const original = id === 0;
    const triangles = new Uint32Array(3*count), keys = new Int32Array(count);
    if (!original) remap.fill(-1);
    let out = 0, size = 0;
    for (let f = 0; f < faceCells.length; f++) if (ids[f] === id) {
      keys[out] = faceCells[f];
      for (let j = 0; j < 3; j++) {
        const v = indices[3*f+j];
        if (!original && remap[v] < 0) remap[v] = size++;
        triangles[3*out+j] = original ? v : remap[v];
      }
      out++;
    }
    if (original) result.set(id, {...part, indices:triangles, faceCells:keys});
    else {
      const p = new Float32Array(size*3), n = new Float32Array(size*3), source = new Int32Array(size);
      for (let v = 0; v < remap.length; v++) if (remap[v] >= 0) {
        const k = remap[v];
        source[k] = cells[v];
        for (let j = 0; j < 3; j++) { p[3*k+j] = positions[3*v+j]; n[3*k+j] = normals[3*v+j]; }
      }
      result.set(id, {positions:p, normals:n, indices:triangles, cells:source, faceCells:keys});
    }
  }
  return result;
}
