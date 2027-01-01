import * as THREE from 'three';
import {hiddenIn, type BoneCover} from './boneCover.ts';

type Path = {
  mesh: THREE.Mesh;
  vertex: number;
  z: number;
  box: number[];
};
type Pass = {
  start: number; count: number; projection?: THREE.Matrix4; world?: THREE.Matrix4; cover: number;
  order: Path[]; versions: number[]; offsets: number[]; starts: number[]; counts: number[];
};
function newPass(start: number): Pass {
  return {start, count: 0, cover: 0, order: [], versions: [], offsets: [], starts: [], counts: []};
}

/** One pair of vertex buffers per opaque wall material. The camera and
 * lamp keep separate ranges in one index buffer, so an unchanged frame
 * switches ranges without re-uploading either list. */
class VesselDraw {
  readonly mesh: THREE.Mesh;
  readonly paths: Path[] = [];
  private readonly visible: Path[] = [];
  private readonly colour = newPass(0);
  private readonly lamp: Pass;
  private readonly frustum = new THREE.Frustum();
  private readonly projection = new THREE.Matrix4();
  private readonly centre = new THREE.Vector4();

  constructor(source: THREE.Mesh[], material: THREE.Material) {
    let vertices = 0, indices = 0;
    for (const mesh of source) {
      const box = new THREE.Box3().setFromBufferAttribute(mesh.geometry.getAttribute('position') as THREE.BufferAttribute);
      this.paths.push({mesh, vertex: vertices, z: 0, box: [...box.min.toArray(), ...box.max.toArray()]});
      vertices += mesh.geometry.getAttribute('position').count;
      indices += mesh.geometry.index!.count;
    }
    const geometry = new THREE.BufferGeometry();
    for (const name of ['position', 'normal']) {
      const data = new Float32Array(3 * vertices);
      for (const {mesh, vertex} of this.paths) data.set(mesh.geometry.getAttribute(name).array, 3 * vertex);
      geometry.setAttribute(name, new THREE.BufferAttribute(data, 3));
    }
    this.lamp = newPass(indices);
    const index = new THREE.BufferAttribute(new Uint32Array(indices * 2), 1).setUsage(THREE.DynamicDrawUsage);
    geometry.setIndex(index);
    geometry.computeBoundingSphere();
    const first = source[0], mesh = this.mesh = new THREE.Mesh(geometry, material);
    mesh.name = 'operative-vessel-batch:' + first.userData.vesselKind;
    mesh.userData.compartment = first.userData.compartment;
    mesh.userData.sourceSurface = true;
    mesh.userData.vesselKind = first.userData.vesselKind;
    mesh.matrix.copy(first.matrix);
    mesh.matrixAutoUpdate = false;
    mesh.matrixWorldNeedsUpdate = true;
    mesh.castShadow = first.castShadow;
    mesh.receiveShadow = first.receiveShadow;
    mesh.renderOrder = first.renderOrder;
    mesh.layers.mask = first.layers.mask;
    mesh.onBeforeRender = (_r, scene, camera) => this.select(camera, this.colour, scene?.userData.boneCover);
    mesh.onBeforeShadow = (_r, _object, _camera, lamp) => this.select(lamp, this.lamp, this.cover);
  }

  private get cover(): BoneCover | undefined {
    let root: THREE.Object3D = this.mesh;
    while (root.parent) root = root.parent;
    return root.userData.boneCover;
  }

  invalidate() {
    this.colour.projection = this.lamp.projection = undefined;
    this.mesh.visible = this.paths.some(path => path.mesh.visible);
  }

  private select(camera: THREE.Camera, pass: Pass, cover?: BoneCover) {
    const {geometry, matrixWorld} = this.mesh;
    const projection = this.projection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    const revision = cover?.revision ?? 0;
    if (!pass.projection?.equals(projection) || !pass.world?.equals(matrixWorld) || pass.cover !== revision) {
      pass.cover = revision;
      const view = revision ? pass === this.colour ? cover!.eye : cover!.lamp : undefined, place = view && new THREE.Matrix4().multiplyMatrices(projection, matrixWorld);
      (pass.projection ??= new THREE.Matrix4()).copy(projection);
      (pass.world ??= new THREE.Matrix4()).copy(matrixWorld);
      this.frustum.setFromProjectionMatrix(projection, camera.coordinateSystem, camera.reversedDepth);
      const visible = this.visible;
      visible.length = 0;
      for (const path of this.paths) {
        const {mesh} = path;
        if (!mesh.visible || (mesh.frustumCulled && !mesh.intersectsFrustum(this.frustum))) continue;
        // A wall is never drawn off its rest here; a path that moves is given a new one.
        if (view && hiddenIn(view, place!, path.box, 0, 0)) continue;
        if (pass === this.colour) {
          // Match Three's opaque sort within the material, including the
          // homogeneous z coordinate and the stable object-id tie break.
          const {x,y,z} = mesh.geometry.boundingSphere!.center;
          path.z = this.centre.set(x,y,z,1).applyMatrix4(matrixWorld).applyMatrix4(projection).z;
        }
        visible.push(path);
      }
      if (pass === this.colour) visible.sort((a, b) => a.z - b.z || a.mesh.id - b.mesh.id);
      // Camera and light matrices can change even when all visible paths
      // remain in the same order. Skip their index spans up to the first
      // changed range, including a mask edit that preserves the face count.
      this.pack(pass, visible);
    }
    geometry.setDrawRange(pass.start, pass.count);
  }

  private pack(pass: Pass, visible: Path[]) {
    const {order, versions, offsets, starts, counts} = pass;
    let end = pass.start, first = Infinity, last = -1;
    const index = this.mesh.geometry.index!, out = index.array;
    for (let n = 0; n < visible.length; n++) {
      const path = visible[n], {index: source, drawRange} = path.mesh.geometry;
      const stop = Math.min(source!.count, drawRange.start + drawRange.count);
      const count = stop - drawRange.start;
      if (order[n] === path && starts[n] === end && counts[n] === count &&
          offsets[n] === drawRange.start && versions[n] === source!.version) {
        end += count;
        continue;
      }
      order[n] = path;
      starts[n] = end;
      offsets[n] = drawRange.start;
      counts[n] = count;
      versions[n] = source!.version;
      for (let i = drawRange.start; i < stop; i++, end++) {
        const value = source!.array[i] + path.vertex;
        if (out[end] === value) continue;
        out[end] = value;
        first = Math.min(first, end);
        last = end;
      }
    }
    order.length = visible.length;
    pass.count = end - pass.start;
    if (last >= first) {
      index.addUpdateRange(first, last - first + 1);
      index.needsUpdate = true;
    }
  }
}

/** Path meshes remain the exact picking pass, with their face numbers,
 * source cells and unsupported estimates intact. Keep them in the scene
 * graph for affine updates. Only the shared opaque render pass is merged. */
export class NativeVesselBatches {
  private readonly picks = new THREE.Object3D();
  private readonly draws = new Map<THREE.Material, VesselDraw>();
  private readonly root: THREE.Object3D;
  constructor(root: THREE.Object3D) {
    this.root = root;
    this.picks.name = 'native-vessel-picks';
    this.picks.visible = false;
    this.picks.matrixAutoUpdate = false;
    root.add(this.picks);
  }
  invalidate() {
    for (const draw of this.draws.values()) draw.invalidate();
  }
  sync(paths: Iterable<{piece: {mesh: THREE.Mesh}}>) {
    const groups = new Map<THREE.Material, THREE.Mesh[]>();
    for (const {piece: {mesh}} of paths) {
      const {geometry, material} = mesh;
      // Transparent paths must interleave with every other transparent
      // object. Keep the original draw and global sort for those paths.
      if (Array.isArray(material) || material.transparent || (material as THREE.MeshPhysicalMaterial).transmission ||
          !geometry.index || Object.keys(geometry.attributes).length !== 2 || !geometry.hasAttribute('normal')) continue;
      let group = groups.get(material);
      if (!group) groups.set(material, group = []);
      group.push(mesh);
    }
    for (const [material, draw] of this.draws) {
      const group = groups.get(material);
      if (group && draw.paths.length === group.length && draw.paths.every((path, i) => path.mesh === group[i])) {
        groups.delete(material);
        draw.invalidate();
        continue;
      }
      this.release(draw);
      this.draws.delete(material);
    }
    for (const [material, group] of groups) {
      const first = group[0];
      if (group.length < 2 || group.some(m => !m.matrix.equals(first.matrix) || m.castShadow !== first.castShadow ||
          m.receiveShadow !== first.receiveShadow || m.renderOrder !== first.renderOrder || m.layers.mask !== first.layers.mask)) continue;
      const draw = new VesselDraw(group, material);
      for (const mesh of group) this.picks.add(mesh);
      draw.invalidate();
      this.root.add(draw.mesh);
      this.draws.set(material, draw);
    }
  }
  private release(draw: VesselDraw) {
    draw.mesh.removeFromParent();
    draw.mesh.geometry.dispose();
    for (const {mesh} of draw.paths) if (mesh.parent === this.picks) this.root.add(mesh);
  }
  dispose() {
    for (const draw of this.draws.values()) this.release(draw);
    this.draws.clear();
    this.picks.removeFromParent();
  }
}
