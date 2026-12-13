// The viewer's read-only surface probes for the Sandbox (viewer/ViewerWorkspace.tsx answers the `operative-surface-probe` event
// from the displayed operative surfaces). Nothing here touches React.
export type Vec3 = [number, number, number];
export interface SurfaceHit {distance: number; material: string | null; object: string}
/** How far behind the tip the ray starts (mm): inside the opening's free air, short enough to stay clear of the bone rim. */
export const depthRayBackMm = 10;
/** The displayed operative surface under a screen point (RAS mm); null when none. */
export function surfaceUnder(x: number, y: number): Vec3 | null {
  let out: Vec3 | null = null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'under', x, y, reply: (p: Vec3 | null) => { out = p; }}}));
  return out;
}
/** The first displayed operative surface along a ray (origin RAS mm, unit direction). */
export function surfaceAlong(origin: readonly number[], direction: readonly number[]): SurfaceHit | null {
  if (typeof document === 'undefined') return null;
  let out: SurfaceHit | null = null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'along', origin, direction, reply: (hit: SurfaceHit | null) => { out = hit; }}}));
  return out;
}
/** The surface point ahead of a tip along its shaft (the working point under it), or null when the viewer measures none. */
export function surfaceAhead(tip: readonly number[], axis: readonly number[]): Vec3 | null {
  const hit = surfaceAlong(tip.map((v, i) => v - axis[i] * depthRayBackMm), axis);
  if (!hit || !(hit.distance > 0) || hit.distance > depthRayBackMm + 120) return null;
  return tip.map((v, i) => v + axis[i] * (hit.distance - depthRayBackMm)) as Vec3;
}
