import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';

/** Drawn width and colour: the 4-0 thread is 0.2 mm across, the elastic of a scalp hook about 2 mm (ASSUMED). */
const LOOK: Record<string, {radius: number; color: string}> = {
  stay_suture: {radius: 0.12, color: '#2b2f45'},
  scalp_hook: {radius: 0.9, color: '#b9a173'},
};
const UP = new THREE.Vector3(0, 1, 0);

/** The engine's elastic stays (physics/stay.hpp), straight between their two ends where the engine has them. */
export class Stays {
  readonly drawn = new Map<number, THREE.Group>();
  update(parent: THREE.Group, view: SurgicalView, dispose: (object: THREE.Object3D) => void) {
    const rows = view.staysV1, keep = new Set<number>();
    if (rows?.width === 9) for (let i = 0; i < rows.keys.length; i++) {
      const id = rows.keys[i], r = rows.rows.subarray(9 * i, 9 * i + 9);
      const instrument = view.nativeWorldV1?.assembliesV1?.[r[8]]?.instrument ?? '';
      const {radius, color} = LOOK[instrument] ?? LOOK.stay_suture;
      let group = this.drawn.get(id);
      if (!group) {
        group = new THREE.Group();
        const material = new THREE.MeshStandardMaterial({color, roughness: 0.6});
        group.add(new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 1, 8), material),
          new THREE.Mesh(new THREE.SphereGeometry(1.8 * radius, 10, 8), material),
          new THREE.Mesh(new THREE.SphereGeometry(1.8 * radius, 10, 8), material));
        group.userData.stay = id;
        parent.add(group);
        this.drawn.set(id, group);
      }
      const a = new THREE.Vector3(r[0], r[1], r[2]), b = new THREE.Vector3(r[3], r[4], r[5]), along = b.clone().sub(a);
      const [line, first, second] = group.children, length = along.length();
      line.position.copy(a).lerp(b, 0.5);
      line.scale.set(1, Math.max(length, 1e-3), 1);
      if (length > 0) line.quaternion.setFromUnitVectors(UP, along.divideScalar(length));
      first.position.copy(a);
      second.position.copy(b);
      second.visible = r[7] === 0;
      group.userData.tensionN = r[6];
      keep.add(id);
    }
    for (const [id, group] of this.drawn) if (!keep.has(id)) {
      parent.remove(group);
      dispose(group);
      this.drawn.delete(id);
    }
  }
}
