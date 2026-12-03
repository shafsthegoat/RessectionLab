import * as THREE from 'three';
import type {Affine, Point3} from './coordinates';

/** Maximum distance from a posed surface to the recorded liquid's cell. */
export const WET_CONTACT_REACH_MM = .125;

/** Height in a current affine cell, with 0 at its bottom and 1 at its top. */
export function hydrostaticContactFrame(affine: Affine, up: readonly number[]) {
  const cellToRas = new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().fromArray(affine.flat()).transpose());
  const height = new THREE.Vector3(up[0], up[1], up[2]).applyMatrix3(cellToRas.clone().transpose());
  const extentMm = Math.abs(height.x) + Math.abs(height.y) + Math.abs(height.z);
  if (!(extentMm > 0) || !Number.isFinite(extentMm)) return;
  height.divideScalar(extentMm);
  const inverse = cellToRas.clone().invert().transpose().elements;
  // At most two candidate cells per axis. For a very fine grid, restrict the collar accordingly.
  const reach = new THREE.Vector3().fromArray([0, 3, 6].map(i =>
    Math.min(.249, WET_CONTACT_REACH_MM * Math.hypot(inverse[i], inverse[i + 1], inverse[i + 2]))));
  const weights = height.toArray().map(Math.abs).filter(x => x > 1e-9).sort((a, b) => a - b);

  // A uniform point in the cell projects to a sum of independent uniform heights.
  // Integrate that sum and invert for the plane enclosing the recorded volume fraction.
  const rise = (x: number, power: number) => Math.max(0, x) ** power;
  const cumulative = (x: number) => {
    if (weights.length === 2) {
      const [a, b] = weights;
      return x >= a ? (x - a / 2) / b : x * x / (2 * a * b);
    }
    const [a, b, c] = weights;
    if (x >= a + b && x <= c) return (x - (a + b) / 2) / c;
    const signed = rise(x, 3) - rise(x - a, 3) - rise(x - b, 3) - rise(x - c, 3)
      + rise(x - a - b, 3) + rise(x - b - c, 3) + rise(x - a - c, 3);
    return signed / (6 * a * b * c);
  };
  const encoded = new Map<number, number>();
  const fillHeight = (fraction: number) => {
    if (fraction >= 1) return 1;
    if (fraction <= 0) return 0;
    if (weights.length === 1 || fraction === .5) return fraction;
    const reflected = fraction > .5;
    const target = reflected ? 1 - fraction : fraction;
    let lo = 0, hi = .5;
    for (let i = 0; i < 24; i++) {
      const mid = (lo + hi) / 2;
      if (cumulative(mid) < target) lo = mid;
      else hi = mid;
    }
    return reflected ? 1 - hi : lo;
  };
  const packedHeight = (fraction: number) => {
    let code = encoded.get(fraction);
    if (code === undefined) {
      code = Math.floor(fillHeight(fraction) * 65535);
      encoded.set(fraction, code);
    }
    return code;
  };
  return {height, extentMm, reach, cellToRas, fillHeight, packedHeight};
}

export type HydrostaticContactFrame = NonNullable<ReturnType<typeof hydrostaticContactFrame>>;

/** True only where the wall reaches the cell and that point falls inside its lower fill. */
export function hydrostaticContactDepth(frame: HydrostaticContactFrame, point: Point3, cell: Point3, fraction: number) {
  const local = new THREE.Vector3(...point).sub(new THREE.Vector3(...cell));
  const nearest = local.clone().clampScalar(-.5, .5);
  const delta = local.sub(nearest);
  if (Math.abs(delta.x) > frame.reach.x || Math.abs(delta.y) > frame.reach.y || Math.abs(delta.z) > frame.reach.z ||
      delta.applyMatrix3(frame.cellToRas).length() >= WET_CONTACT_REACH_MM) return 0;
  return Math.max(0, (frame.packedHeight(fraction) / 65535 - frame.height.dot(nearest) - .5) * frame.extentMm);
}
