/** The operative lamp's shadow camera fitted to what it must cover: the receivers that are both visible and inside the
 * exposed field (the craniotomy window), down to the cavity's depth. Lighting is unchanged (the lamp keeps its place
 * and direction); only the shadow map's footprint and depth range follow the view, so a map texel on the anatomy
 * stays near one screen pixel when the microscope zooms in. */
export type Vec3 = readonly [number, number, number];

export interface ShadowFitInput {
  /** Viewing camera (world mm) and its vertical field of view (degrees) and aspect. */
  camera: {position: Vec3; target: Vec3; fovDeg: number; aspect: number};
  /** Lamp position (world mm); it looks at the camera target. */
  light: Vec3;
  /** Craniotomy window (bone opening centre and radius, mm), when the view has an exposure. */
  opening?: {centerMm: Vec3; radiusMm: number} | null;
  /** Corners (world mm) of the cavity field box, when a cavity is drawn: how far behind the target receivers reach. */
  cavityCorners?: readonly Vec3[] | null;
  mapSize: number;
}

export interface ShadowFit {
  /** Half-width of the orthographic shadow box (mm), centred on the light's view axis through the target. */
  extent: number;
  near: number;
  far: number;
  /** Shadow-map texel on a surface facing the lamp (mm). */
  texelMm: number;
  /** The covered radius before the margin, and what bounded it. */
  cover: number;
  boundedBy: 'view' | 'window';
}

const sub = (a: Vec3, b: Vec3) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]] as const;
const dot = (a: readonly number[], b: readonly number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: readonly number[]) => Math.hypot(a[0], a[1], a[2]);

export function fitOperativeShadow({camera, light, opening, cavityCorners, mapSize}: ShadowFitInput): ShadowFit {
  const lightAxis = sub(camera.target, light), lightDistance = norm(lightAxis) || 1;
  const dir = lightAxis.map(v => v / lightDistance);
  // How far behind the target receivers lie: the cavity box, else the window's radius, else nothing.
  let behind = 0;
  if (cavityCorners?.length) for (const c of cavityCorners) behind = Math.max(behind, dot(sub(c, camera.target), dir));
  else if (opening) behind = opening.radiusMm;
  // Visible footprint at the deepest receiver (the frustum widens behind the target).
  const viewDistance = norm(sub(camera.target, camera.position));
  const halfHeight = (viewDistance + behind) * Math.tan(camera.fovDeg * Math.PI / 360);
  const view = Math.hypot(halfHeight, halfHeight * camera.aspect);
  // The window as seen along the lamp's axis: the target's offset from its centre plus its radius.
  let window = Infinity;
  if (opening) {
    const d = sub(opening.centerMm, camera.target), along = dot(d, dir);
    window = norm([d[0] - along * dir[0], d[1] - along * dir[1], d[2] - along * dir[2]]) + opening.radiusMm;
  }
  const cover = Math.min(view, window);
  // Casters just outside the covered disc still shadow inside it when the lamp is tilted from the viewing axis:
  // a margin of the receiver depth times the tilt, and a few texels for the filter footprint.
  const viewAxis = sub(camera.target, camera.position), va = norm(viewAxis) || 1;
  const cos = Math.max(-1, Math.min(1, dot(viewAxis, dir) / va)), tilt = Math.tan(Math.acos(cos));
  const filterTexels = 4;
  const extent = (cover + behind * tilt) / (1 - 2 * filterTexels / mapSize);
  return {extent, near: .1, far: lightDistance + behind + Math.max(1, .1 * behind), texelMm: 2 * extent / mapSize, cover,
    boundedBy: view <= window ? 'view' : 'window'};
}
