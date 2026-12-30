import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';

/** Drawn width (mm) and colour: the 4-0 thread is 0.2 mm across, the elastic of a scalp hook about 1.2 mm (ASSUMED). */
const LOOK: Record<string, {radius: number; color: string; hook?: boolean}> = {
  stay_suture: {radius: 0.12, color: '#2b2f45'},
  scalp_hook: {radius: 0.6, color: '#b9a173', hook: true},
};
const UP = new THREE.Vector3(0, 1, 0);
/** The steel hook at the end of a scalp line (ASSUMED sizes, mm): wire, bend, shank and the length of its point. */
const HOOK = {wire: 0.45, bend: 1.7, shank: 10, point: 2.6};

/** The hook in its own frame: what bears on the tissue, the bottom of the bend, at the origin and the pull along +y. */
function hookGeometry() {
  const path = new THREE.CurvePath<THREE.Vector3>(), {bend, shank, point} = HOOK;
  const arc = Array.from({length: 13}, (_, i) => {
    const angle = Math.PI * (1 + i / 12);
    return new THREE.Vector3(bend * Math.cos(angle), bend + bend * Math.sin(angle), 0);
  });
  path.add(new THREE.LineCurve3(new THREE.Vector3(-bend, shank, 0), arc[0]));
  path.add(new THREE.CatmullRomCurve3(arc));
  path.add(new THREE.LineCurve3(arc[12], new THREE.Vector3(bend * 0.8, bend + point, 0)));
  const geometry = new THREE.TubeGeometry(path, 48, HOOK.wire, 8), at = geometry.getAttribute('position');
  // The point: the last part of the wire is ground down to nothing.
  for (let i = 0; i < at.count; i++) if (at.getX(i) > 0 && at.getY(i) > bend) {
    const t = Math.min(1, (at.getY(i) - bend) / point), x = bend * (1 - 0.2 * t), keep = Math.sqrt(1 - t);
    at.setX(i, x + keep * (at.getX(i) - x));
    at.setZ(i, keep * at.getZ(i));
  }
  geometry.computeVertexNormals();
  return geometry;
}

/** The engine's elastic stays (physics/stay.hpp), straight between their two ends where the engine has them. */
export class Stays {
  readonly drawn = new Map<number, THREE.Group>();
  /** FIELD 21 has no slot. Join a hand to its displayed line only at the same instrument and tip.
   * A stale line, an ambiguous match and a line on an arm provide no in-hand reading. */
  loadAt(tool: {inserted: boolean; instrument?: string; position: number[]}): number | undefined {
    if (!tool.inserted || !tool.instrument) return;
    let found: number | undefined;
    for (const group of this.drawn.values()) {
      const {instrument, inHand, tensionN} = group.userData;
      if (!group.visible || !inHand || tool.instrument !== instrument || !Number.isFinite(tensionN)) continue;
      const end = group.children[2].position;
      if (!(Math.hypot(end.x - tool.position[0], end.y - tool.position[1], end.z - tool.position[2]) < 1e-4)) continue;
      if (found !== undefined) return;
      found = tensionN;
    }
    return found;
  }

  update(parent: THREE.Group, view: SurgicalView, dispose: (object: THREE.Object3D) => void) {
    const rows = view.staysV1, keep = new Set<number>();
    if (rows?.width === 9) for (let i = 0; i < rows.keys.length; i++) {
      const id = rows.keys[i], r = rows.rows.subarray(9 * i, 9 * i + 9);
      const instrument = view.nativeWorldV1?.assembliesV1?.[r[8]]?.instrument ?? '';
      const {radius, color, hook} = LOOK[instrument] ?? LOOK.stay_suture;
      let group = this.drawn.get(id);
      if (!group) {
        group = new THREE.Group();
        const material = new THREE.MeshStandardMaterial({color, roughness: 0.6});
        group.add(new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 1, 8), material),
          hook ? new THREE.Mesh(hookGeometry(), new THREE.MeshStandardMaterial({color: '#c9ced4', metalness: 0.85, roughness: 0.3}))
            : new THREE.Mesh(new THREE.SphereGeometry(1.8 * radius, 10, 8), material),
          new THREE.Mesh(new THREE.SphereGeometry(1.8 * radius, 10, 8), material));
        group.userData.stay = id;
        parent.add(group);
        this.drawn.set(id, group);
      }
      const a = new THREE.Vector3(r[0], r[1], r[2]), b = new THREE.Vector3(r[3], r[4], r[5]), along = b.clone().sub(a);
      const [line, first, second] = group.children;
      first.position.copy(a);
      second.position.copy(b);
      if (hook && along.lengthSq() > 0) {
        // The shank lies along the pull and turns as little as it can; the line begins at its eye.
        const y = along.clone().normalize(), x = new THREE.Vector3(1, 0, 0).applyQuaternion(first.quaternion);
        x.addScaledVector(y, -x.dot(y));
        if (x.lengthSq() < 1e-6) x.set(0, 0, 1).addScaledVector(y, -y.z);
        x.normalize();
        first.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, x.clone().cross(y)));
        a.addScaledVector(y, Math.min(HOOK.shank, along.length())).addScaledVector(x, -HOOK.bend);
        along.copy(b).sub(a);
      }
      const length = along.length();
      line.position.copy(a).lerp(b, 0.5);
      line.scale.set(1, Math.max(length, 1e-3), 1);
      if (length > 0) line.quaternion.setFromUnitVectors(UP, along.divideScalar(length));
      second.visible = r[7] === 0;
      group.userData.instrument = instrument;
      group.userData.inHand = r[7] === 1;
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
