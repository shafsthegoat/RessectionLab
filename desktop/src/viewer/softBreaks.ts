/** Where drawn tissue has come apart inside a triangle, each corner's third of it goes with its own piece.
 *
 * A pose leaves out a triangle whose corners have parted (`softField.ts`), so that nothing stretches from lip to lip. A slit of the width of
 * a sample is bridged by such triangles here and there, and left out they are notches of up to half a millimetre in both lips. The surface is
 * there: it broke somewhere between the corners, and it is drawn broken half-way. No place is drawn that the pieces do not hold or adjoin. */
import * as THREE from 'three';
import {openTriangles, type SoftField} from './softField.ts';
import {REST_NORMAL, REST_POSITION} from './nativeWorld.ts';

/** The corner itself, half-way to the next, the middle, half-way to the one before. */
const PLACES = [[1, 0, 0], [.5, .5, 0], [1 / 3, 1 / 3, 1 / 3], [.5, 0, .5]], TRIANGLES = [0, 1, 2, 0, 2, 3];
interface Broken {mesh: THREE.Mesh; geometry: THREE.BufferGeometry; posed: number}

export class SoftBreaks {
  private readonly drawn = new Map<THREE.Mesh, Broken>();
  /** The parts drawn now, each a child of the surface it belongs to. */
  get meshes() { return [...this.drawn.values()].filter(b => b.mesh.visible).map(b => b.mesh); }
  /** After the pose of these surfaces; what belongs to any other goes. */
  update(surfaces: readonly THREE.Mesh[], field: SoftField | undefined) {
    const now = new Set(surfaces);
    for (const [surface, broken] of this.drawn) if (!field || !now.has(surface)) this.drop(surface, broken);
    if (field) for (const surface of surfaces) {
      const {geometry} = surface, parts = openTriangles(geometry);
      let held = this.drawn.get(surface);
      if (!parts?.open.size) { if (held) held.mesh.visible = false; continue; }
      if (!held) {
        this.drawn.set(surface, held = {mesh: new THREE.Mesh(new THREE.BufferGeometry(), surface.material), geometry, posed: -1});
        held.mesh.name = surface.name + '-break'; held.mesh.userData = surface.userData; held.mesh.frustumCulled = false;
        surface.add(held.mesh);
      }
      const {mesh} = held;
      mesh.visible = true; mesh.material = surface.material; mesh.customDepthMaterial = surface.customDepthMaterial;
      mesh.castShadow = surface.castShadow; mesh.receiveShadow = surface.receiveShadow;
      if (held.geometry === geometry && held.posed === parts.posed) continue;
      held.geometry = geometry; held.posed = parts.posed;
      this.build(mesh.geometry, geometry, parts, field);
    }
  }
  private build(to: THREE.BufferGeometry, from: THREE.BufferGeometry, {open, whole, slot}: NonNullable<ReturnType<typeof openTriangles>>, field: SoftField) {
    const names = Object.keys(from.attributes).filter(n => n !== REST_POSITION && n !== REST_NORMAL), count = 12 * open.size;
    if ((to.getAttribute('position')?.count ?? 0) < count || names.some(n => !to.getAttribute(n))) {
      to.dispose();
      for (const name of names) {
        const a = from.getAttribute(name), kind = a.array.constructor as new (n: number) => THREE.TypedArray;
        to.setAttribute(name, new THREE.BufferAttribute(new kind(Math.ceil(1.5 * count) * a.itemSize), a.itemSize, a.normalized));
      }
      const index = new Uint32Array(4.5 * count);
      for (let i = 0; i < index.length; i++) index[i] = 4 * Math.floor(i / 6) + TRIANGLES[i % 6];
      to.setIndex(new THREE.BufferAttribute(index, 1));
    }
    const rest = from.getAttribute(REST_POSITION).array, restN = from.getAttribute(REST_NORMAL).array, x = [0, 0, 0], n = [0, 0, 0], at = [0, 0, 0], turned = [0, 0, 0];
    const position = to.getAttribute('position').array, normal = to.getAttribute('normal').array;
    const others = names.filter(name => name !== 'position' && name !== 'normal').map(name => [from.getAttribute(name), to.getAttribute(name).array] as const);
    let v = 0;
    for (const t of open) for (let k = 0; k < 3; k++) {
      const corner = [whole[t + k], whole[t + (k + 1) % 3], whole[t + (k + 2) % 3]], piece = slot[corner[0]];
      for (const w of PLACES) {
        for (let r = 0; r < 3; r++) {
          x[r] = w[0] * rest[3 * corner[0] + r] + w[1] * rest[3 * corner[1] + r] + w[2] * rest[3 * corner[2] + r];
          n[r] = w[0] * restN[3 * corner[0] + r] + w[1] * restN[3 * corner[1] + r] + w[2] * restN[3 * corner[2] + r];
        }
        const moved = piece >= 0 && field.pose(piece, x, n, 0, at, turned);
        for (let r = 0; r < 3; r++) { position[3 * v + r] = moved ? at[r] : x[r]; normal[3 * v + r] = moved ? turned[r] : n[r]; }
        for (const [a, b] of others) for (let r = 0; r < a.itemSize; r++)
          b[a.itemSize * v + r] = w[0] * a.array[a.itemSize * corner[0] + r] + w[1] * a.array[a.itemSize * corner[1] + r] + w[2] * a.array[a.itemSize * corner[2] + r];
        v++;
      }
    }
    to.setDrawRange(0, 1.5 * count);
    to.boundingSphere = to.boundingBox = null;
    for (const a of Object.values(to.attributes) as THREE.BufferAttribute[]) { a.clearUpdateRanges(); a.addUpdateRange(0, count * a.itemSize); a.needsUpdate = true; }
  }
  private drop(surface: THREE.Mesh, {mesh}: Broken) {
    surface.remove(mesh); mesh.geometry.dispose(); this.drawn.delete(surface);
  }
  dispose() { for (const [surface, broken] of [...this.drawn]) this.drop(surface, broken); }
}
