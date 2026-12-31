// The viewer's read-only surface probes for the Sandbox (viewer/ViewerWorkspace.tsx answers the `operative-surface-probe` event
// from the displayed operative surfaces). Nothing here touches React.
export type Vec3 = [number, number, number];
export type SurfaceSite = {point: Vec3; normal: Vec3; object: string};
/** Pick from displayed, unclipped triangles. The normal faces the operator. */
export function surfaceSite(x:number,y:number):SurfaceSite|null {
  if(typeof document==='undefined')return null;
  let out:SurfaceSite|null=null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'site',x,y,
    reply:(hit:SurfaceSite|null)=>{out=hit;}}}));
  return out;
}
export interface SurfaceHit {
  distance: number; material: string | null; object: string;
  ownerCell?: number;
  restShiftMm?: number;
}
/** How far behind the tip the ray starts (mm): inside the opening's free air, short enough to stay clear of the bone rim. */
export const depthRayBackMm = 10;
/** Confirm the exact submitted native frame before using the live surface.
 * Only frames that can reuse the same settled microscope image share an identity. */
export function submittedSurface(serial:number, episodeId:string):string|null {
  let scene:string|null=null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'submitted',serial,episodeId,
    reply:(identity:string|null)=>{scene=identity;}}}));
  return scene;
}
/** The displayed operative surface under a screen point (RAS mm); null when none. */
export function surfaceUnder(x: number, y: number): Vec3 | null {
  let out: Vec3 | null = null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'under', x, y, reply: (p: Vec3 | null) => { out = p; }}}));
  return out;
}
/** Distance to the nearest drawn hand triangle at a projected stop. This
 * separate probe never inserts the tool into an anatomy or Bring ray. */
export function instrumentDepthAt(x:number,y:number):number|null {
  if(typeof document==='undefined')return null;
  let distance:number|null=null;
  document.dispatchEvent(new CustomEvent('operative-instrument-probe',{detail:{x,y,
    reply:(hit:{distance:number}|null)=>{distance=hit?.distance??null;}}}));
  return distance;
}
/** The first displayed operative surface along a ray (origin RAS mm, unit direction). */
export function surfaceAlong(origin: readonly number[], direction: readonly number[]): SurfaceHit | null {
  if (typeof document === 'undefined') return null;
  let out: SurfaceHit | null = null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'along', origin, direction, reply: (hit: SurfaceHit | null) => { out = hit; }}}));
  return out;
}
/** How far along a ray the skull's outer surface lies as it was before anything was cut (mm), or null where the ray misses it. */
export function uncutBoneAlong(origin: readonly number[], direction: readonly number[]): number | null {
  if (typeof document === 'undefined') return null;
  let out: number | null = null;
  document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'uncutBone', origin, direction, reply: (mm: number | null) => { out = mm; }}}));
  return out;
}
/** The surface point ahead of a tip along its shaft (the working point under it), or null when the viewer measures none. */
export function surfaceAhead(tip: readonly number[], axis: readonly number[]): Vec3 | null {
  const hit = surfaceAlong(tip.map((v, i) => v - axis[i] * depthRayBackMm), axis);
  if (!hit || !(hit.distance > 0) || hit.distance > depthRayBackMm + 120) return null;
  return tip.map((v, i) => v + axis[i] * (hit.distance - depthRayBackMm)) as Vec3;
}
/** The operative field's camera and pane as the viewer drew them (the `data-steer-projection` of the accepted-tools element), for the
 * approach rule (sandbox.ts `rankApproaches`). Null when no operative field is on screen. */
export function fieldView(): {camera: {position: number[]; target: number[]; up: number[]; verticalFovDeg: number}; pane: {width: number; height: number}} | null {
  if (typeof document === 'undefined') return null;
  const field = document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
  if (!field?.dataset.steerProjection) return null;
  try {
    const camera = JSON.parse(field.dataset.steerProjection), rect = field.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && camera?.position && camera.target && camera.up ? {camera, pane: {width: rect.width, height: rect.height}} : null;
  } catch { return null; }
}
