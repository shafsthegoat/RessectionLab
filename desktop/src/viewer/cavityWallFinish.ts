/** Appearance of the resection cavity wall seen down the microscope (display only).
 *
 * - Tissue: per vertex from the engine label of the retained cell behind the wall (cortex grey-pink,
 *   white matter cream, the generated tumour a duller grey-purple), blended over about a cell
 *   (`wallTint`), so there are no cell-shaped colour panels and no seams between them.
 * - Mouth: the wall is drawn only under the pia (`cavityKeep` ≥ 0, per fragment).
 *
 * - Depth: the rim shadows the floor and the coaxial lamp falls off, so the wall darkens with depth
 *   below the cavity mouth (`cavityDepth`, mm along the exterior normal or local depth below pia for native fronts).
 * - Wet, slightly irregular parenchyma: a band-limited rest-space relief changes shading normals and
 *   reflectance according to the existing material weights.
 * - Bleeding from the engine's ooze cells: an active site is a small glistening red spot feeding a thin
 *   streak down the wall along gravity (`bloodFilm`); a stopped (coagulated) site is a small dull
 *   dark-brown patch (`clotFilm`). Nothing is drawn where the engine reports no site. */
import * as THREE from 'three';
import {previousWallVertex} from './fieldWallVertexLookup.ts';
import {SCAN_TISSUE_GLSL,UNSCANNED,VESSEL_CUT_GLSL} from './scanTissue.ts';
import {unassistedUniform} from '../field-display.ts';

/** An engine ooze site: where, whether still bleeding, its current rate (mm³/s), how it was stopped
 * (`vesselBleedingV1` stop code: 1 bipolar, 2 haemostatic lining, 3 tamponade; 0 or absent: not stopped) and,
 * when a recorded pool lies below it, how far (mm along gravity) its rivulet runs down the wall to that pool's
 * free surface (0 or less: the site is under the liquid; absent: no pool below). */
export type OozeSite = {point: readonly number[]; active: boolean; rate: number; stop?: number; runMm?: number};
/** Site rate (mm³/s) drawn at full strength; slower sites draw fainter films (from 45 %). */
export const OOZE_FULL_RATE_MM3_PER_S = .012;
/** Transmittance of a fresh film of whole blood about 0.02 mm thick (thin and translucent: the tissue shows through), down and back (Beer-Lambert with the field
 * optics' whole-blood absorption, 0.35, 26 and 30 per mm), and its own backscatter: fresh ooze on a pale wall
 * reads bright red, the tissue showing through. */
export const FRESH_FILM_TRANSMITTANCE = [.985, .36, .3] as const, FRESH_FILM_BACKSCATTER = [.03, .002, .002] as const;
/** Strength of the mark a stopped site leaves: coagulation (bipolar) blanches and chars the bed; a lining
 * covers it (drawn as its own sheet); tamponade leaves only a faint pressed paleness (no char). */
export const STOP_MARK: Record<number, number> = {1: 1, 2: .3, 3: .3};

/** Above this density of active ooze sites on the wall (per mm²) per-site streaks would merge: the wall
 * shows a diffuse wet red sheen whose strength follows the local density instead. */
export const OOZE_SHEEN_DENSITY = 0.25;
/** Radius (mm, Gaussian σ) over which site density is measured. */
export const OOZE_DENSITY_SIGMA_MM = 1.2;

/** Darkening at depth: fraction of the rim brightness kept at and beyond `CAVITY_DEPTH_FALLOFF_MM`. The
 * coaxial lamp reaches the floor of a corridor, dimmer: the deep wall stays readable, never black. */
export const CAVITY_FLOOR_BRIGHTNESS = .7;
/** Working distance (mm) of the microscope lamp (assumed research optical parameter). Depth below the cavity
 * mouth changes the lamp's irradiance only by inverse square, (D / (D + depth))², about 15 % at 25 mm: a floor
 * that faces the scope is among the brightest things in the field. What darkens a cavity is grazing incidence
 * (N·L) on its walls and the obscurance from the cavity field. */
export const LAMP_WORKING_DISTANCE_MM = 300;
/** GLSL: the lamp's inverse-square gain at `depth` mm below the mouth. */
export const LAMP_DEPTH_GAIN = (depth: string) => `(${LAMP_WORKING_DISTANCE_MM.toFixed(1)}*${LAMP_WORKING_DISTANCE_MM.toFixed(1)}/((${LAMP_WORKING_DISTANCE_MM.toFixed(1)}+max(${depth},0.))*(${LAMP_WORKING_DISTANCE_MM.toFixed(1)}+max(${depth},0.))))`;
export const CAVITY_DEPTH_FALLOFF_MM = 7;
/** Fraction of the lamp's specular reflection kept at and beyond the falloff depth, and the wall's
 * roughness floor (wet tissue: small soft highlights, never a mirror). */
export const CAVITY_FLOOR_SPECULAR = .15, CAVITY_WET_ROUGHNESS = .42;
/** Colour of the light left at the floor (linear, relative to the rim): slightly warm from interreflection
 * off tissue and blood, close to neutral. A strong red-brown tint here turned the ivory white matter khaki. */
export const CAVITY_FLOOR_TINT = [.98, .9, .9] as const;
/** The wall is lit by the microscope lamp alone: the scene's hemisphere and key lights are cyan (they shape
 * the anatomical workspace) and turned cream white matter olive in shadow. The wall takes their luminance in
 * the lamp's white (`CAVITY_LAMP_WHITE`, a xenon/LED microscope source, near neutral). */
export const CAVITY_LAMP_WHITE = [1, .97, .93] as const;
/** Per-tissue optics, in class order white, grey, rim, core (vessel the remainder): roughness of the broad
 * lobe; wrap of the diffuse falloff past the terminator (subsurface scattering; glioma is the most
 * translucent); the tint of the light scattered through the tissue; wetness (weight of the narrow wet lobe). */
export const WALL_ROUGHNESS = [.58, .55, .52, .49, .36] as const;
export const WALL_WRAP = [.32, .3, .42, .45, .2] as const;
export const WALL_SCATTER_TINT = [[1, .78, .66], [1, .55, .5], [1, .5, .56], [1, .72, .6], [1, .3, .3]] as const;
export const WALL_WETNESS = [.48, .56, .55, .53, .72] as const;
/** Illustrative rest-space height amplitudes (mm) and neutral reflectance variation of the same two scales. */
const WALL_RELIEF_MM = [[.045, .09, .14, .12, .045], [.057, .04, .06, .05, .018]] as const;
const WALL_RELIEF_ALBEDO = [[.12, .24, .33, .28, .14], [.15, .12, .16, .14, .07]] as const;
/** The tissue's moist sheen and the recorded blood film share a bounded narrow GGX lobe. */
const WALL_WET_ROUGHNESS = [.30, .27, .28, .29, .23] as const;
export const WET_LOBE_ROUGHNESS = .21, WET_LOBE_PEAK = .4;
/** Light from the cavity mouth (the ambient term): a face turned toward the opening sees more of it than a
 * steep wall (`CAVITY_STEEP_AMBIENT` of it edge-on to the opening), and the floor less (`CAVITY_FLOOR_AMBIENT`). */
export const CAVITY_STEEP_AMBIENT = .7, CAVITY_FLOOR_AMBIENT = .72;
/** Obscurance from the cavity field: radius (voxels) of the two sample shells; strength on ambient and
 * lamp light. A crease where wall meets wall, and the wall under the cortical overhang at the mouth, are darker. */
export const WALL_AO_RADII = [.7, 1.5] as const, WALL_AO_AMBIENT = .55, WALL_AO_DIRECT = .25;
/** Light the lamp leaves inside the cavity after scattering off its tissue walls (corridor fill, relative to
 * the lamp's diffuse light on a facing wall): steep walls the coaxial lamp grazes still read, never black. */
export const CORRIDOR_FILL = .45;
/** Native aperture transmission at depth and the wall/floor gains for direct light and fill. Under a coaxial lamp a concave floor and a ball
 * have the same Lambert shading, so the light a bore keeps with depth has to outweigh it: walls take more of the scattered light than the
 * floor, and nothing at the bottom is brighter than the wall above it. */
export const NATIVE_WALL_LIGHT = {deep:.28, decayPerMm:1.1, scatter:.30, scatterDecayPerMm:.14, grazing:1.4, wallFill:1.45, floorFill:.36} as const;
/** Fine relief of a native wall (fraction of `WALL_RELIEF_MM`) and its reflectance grain (multiple of `WALL_RELIEF_ALBEDO`). */
const NATIVE_WALL_RELIEF = .6, NATIVE_WALL_GRAIN = 1.5;
/** Streak geometry (mm): spot radius, streak half-width and the length over which a streak thins out. */
export const OOZE_SPOT_MM = .45, OOZE_STREAK_HALF_WIDTH_MM = .28, OOZE_STREAK_LENGTH_MM = 4.5, CLOT_PATCH_MM = .6;

/** Depth of each vertex below the highest drawn wall vertex along `outward` (voxel units, spacing `mm`);
 * `keep` (when given) marks the drawn vertices (≥ 0). */
export function cavityDepths(positions: Float32Array, outward: readonly number[], mm = 1, keep?: Float32Array) {
  const count = positions.length / 3, h = new Float32Array(count), top = cavityMouthTop(positions, outward, keep);
  for (let v = 0; v < count; v++) h[v] = (top - (positions[3 * v] * outward[0] + positions[3 * v + 1] * outward[1] + positions[3 * v + 2] * outward[2])) * mm;
  return h;
}
/** Height of the cavity mouth along `outward` (voxel units): the highest drawn wall vertex (`keep` ≥ 0). */
export function cavityMouthTop(positions: Float32Array, outward: readonly number[], keep?: Float32Array) {
  const count = positions.length / 3;
  let top = -Infinity, any = -Infinity;
  for (let v = 0; v < count; v++) {
    const h = positions[3 * v] * outward[0] + positions[3 * v + 1] * outward[1] + positions[3 * v + 2] * outward[2];
    any = Math.max(any, h);
    if (!keep || keep[v] >= 0) top = Math.max(top, h);
  }
  return Number.isFinite(top) ? top : any;
}

type StoppedSite = {point: readonly number[]; mark: number};
type StoppedBuckets = Map<number, StoppedSite[]>;
type FilmInputs = {
  sites: readonly OozeSite[]; down: readonly number[]; mm: number; near: number; lateral: number;
  gravity: THREE.Vector3; side: THREE.Vector3; across: THREE.Vector3;
  active: Map<number, number[]>; streaks: Map<number, number[]>; stopped: StoppedBuckets; strongest: number;
};
type ClotCache = {
  positions: Float32Array; mm: number; strongest: number; values: Float32Array;
  buckets: Map<number, StoppedSite[] | undefined>;
};
type FilmScope = {inputs?: FilmInputs; chunks: WeakMap<Float32Array, ClotCache>; latest: Map<number, ClotCache>};
let residentFilmScope: FilmScope | undefined;

/** The wall worker owns immutable chunk positions and film inputs. The ordinary synchronous renderer
 * can supply dynamic position buffers to bleedingFilms and does not use this cache. */
export function createResidentWallFilmScope() {
  const scope: FilmScope = {chunks: new WeakMap(), latest: new Map()};
  const run = <T>(operation: () => T): T => {
    const previous = residentFilmScope;
    residentFilmScope = scope;
    try { return operation(); } finally { residentFilmScope = previous; }
  };
  return Object.assign(run, {
    forget(keys: Iterable<number>) {
      for (const key of keys) scope.latest.delete(key);
    },
  });
}

/** Reach of the round film terms (mm): the wet-density Gaussian (σ 1.2 mm) is below 2·10⁻⁴ of its peak. */
export const NEAR_MM = 5;
/** A streak runs at most five decay lengths downhill and is found within three half-widths laterally. */
const STREAK_REACH_MM = OOZE_STREAK_LENGTH_MM * 5, LATERAL_MM = 3 * OOZE_STREAK_HALF_WIDTH_MM;
const FILM_BUCKET_STRIDE = 4096, FILM_BUCKET_OFFSET = 2048;
const filmKey3 = (x: number, y: number, z: number) =>
  ((x + FILM_BUCKET_OFFSET) * FILM_BUCKET_STRIDE + y + FILM_BUCKET_OFFSET) * FILM_BUCKET_STRIDE + z + FILM_BUCKET_OFFSET;
const filmKey2 = (x: number, y: number) => (x + FILM_BUCKET_OFFSET) * FILM_BUCKET_STRIDE + y + FILM_BUCKET_OFFSET;
const FILM_DENSITY_NORM = 1 / (2 * Math.PI * OOZE_DENSITY_SIGMA_MM ** 2);
const filmDensity = (dist2: number) => FILM_DENSITY_NORM * Math.exp(-dist2 / (2 * OOZE_DENSITY_SIGMA_MM ** 2));

function addFilmSite<T>(buckets: Map<number, T[]>, key: number, site: T) {
  const items = buckets.get(key);
  if (items) items.push(site);
  else buckets.set(key, [site]);
}

function prepareFilmInputs(sites: readonly OozeSite[], down: readonly number[], mm: number, previous?: FilmInputs): FilmInputs {
  if (previous?.sites === sites && previous.down === down && previous.mm === mm) return previous;
  const near = NEAR_MM / mm, lateral = LATERAL_MM / mm;
  const gravity = new THREE.Vector3(...down).normalize();
  const side = Math.abs(gravity.x) > .9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
  side.sub(gravity.clone().multiplyScalar(side.dot(gravity))).normalize();
  const across = new THREE.Vector3().crossVectors(gravity, side);
  const active = new Map<number, number[]>(), streaks = new Map<number, number[]>(), stopped: StoppedBuckets = new Map();
  let strongest = 0;
  sites.forEach(({point, active: wet, stop}, i) => {
    const [x, y, z] = point;
    const key = filmKey3(Math.floor(x / near), Math.floor(y / near), Math.floor(z / near));
    if (wet) {
      addFilmSite(active, key, i);
      const a = x * side.x + y * side.y + z * side.z, b = x * across.x + y * across.y + z * across.z;
      addFilmSite(streaks, filmKey2(Math.floor(a / lateral), Math.floor(b / lateral)), i);
    } else {
      const mark = STOP_MARK[stop ?? 1] ?? 1;
      strongest = Math.max(strongest, mark);
      addFilmSite(stopped, key, {point, mark});
    }
  });
  for (const [key, bucket] of stopped) {
    const old = previous?.stopped.get(key);
    if (old?.length === bucket.length && bucket.every(({point, mark}, i) =>
      mark === old[i].mark && point[0] === old[i].point[0] && point[1] === old[i].point[1] && point[2] === old[i].point[2])) {
      stopped.set(key, old);
    }
  }
  return {sites, down, mm, near, lateral, gravity, side, across, active, streaks, stopped, strongest};
}

const filmNeighbor = (center: number, dx: number, dy: number, dz: number) =>
  center + (dx * FILM_BUCKET_STRIDE + dy) * FILM_BUCKET_STRIDE + dz;

function clotFilm(positions: Float32Array, inputs: FilmInputs, scope?: FilmScope, chunkKey?: number) {
  const {stopped, strongest, mm, near} = inputs;
  const previous = chunkKey === undefined ? scope?.chunks.get(positions) : scope?.latest.get(chunkKey);
  const cached = previous?.mm === mm && previous.strongest === strongest ? previous : undefined;
  const sameBuckets = cached && [...cached.buckets].every(([key, bucket]) => stopped.get(key) === bucket);
  if (sameBuckets && cached.positions === positions) return cached.values.slice();
  const clot = new Float32Array(positions.length / 3);
  if (!stopped.size) {
    if (chunkKey !== undefined) scope?.latest.delete(chunkKey);
    return clot;
  }
  const centers = new Set<number>();
  const checked = new Map<number, boolean>();
  const reusable = (center: number) => {
    if (sameBuckets) return true;
    if (!cached) return false;
    const known = checked.get(center);
    if (known !== undefined) return known;
    let same = true;
    search: for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      const key = filmNeighbor(center, dx, dy, dz);
      if (cached.buckets.get(key) !== stopped.get(key)) { same = false; break search; }
    }
    checked.set(center, same);
    return same;
  };
  const previousVertex = !cached ? undefined : cached.positions === positions
    ? (v: number) => v : previousWallVertex(positions, cached.positions);
  for (let v = 0; v < clot.length; v++) {
    const x = positions[3 * v], y = positions[3 * v + 1], z = positions[3 * v + 2];
    const bx = Math.floor(x / near), by = Math.floor(y / near), bz = Math.floor(z / near);
    const center = filmKey3(bx, by, bz);
    if (scope) centers.add(center);
    const old = previousVertex?.(v) ?? -1;
    if (cached && old >= 0 && reusable(center)) {
      clot[v] = cached.values[old];
      continue;
    }
    let density = 0, dry = 0;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      const bucket = stopped.get(filmNeighbor(center, dx, dy, dz));
      if (!bucket) continue;
      for (const {point, mark} of bucket) {
        const a = (x - point[0]) * mm, b = (y - point[1]) * mm, c = (z - point[2]) * mm;
        const dist2 = a * a + b * b + c * c;
        if (!(dist2 <= NEAR_MM * NEAR_MM)) continue;
        density += filmDensity(dist2) * mark;
        dry = Math.max(dry, mark * Math.exp(-dist2 / (CLOT_PATCH_MM * CLOT_PATCH_MM)));
      }
    }
    clot[v] = Math.max(dry, strongest * smooth(OOZE_SHEEN_DENSITY * .2, OOZE_SHEEN_DENSITY, density));
  }
  if (scope) {
    const buckets = new Map<number, StoppedSite[] | undefined>();
    for (const center of centers) {
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
        const key = filmNeighbor(center, dx, dy, dz);
        buckets.set(key, stopped.get(key));
      }
    }
    // The worker transfers the returned array, so keep a separate copy for later updates.
    const entry = {positions, mm, strongest, values: clot.slice(), buckets};
    if (chunkKey === undefined) scope.chunks.set(positions, entry);
    else scope.latest.set(chunkKey, entry);
  }
  return clot;
}

/** Blood and clot films from recorded ooze sites. Active sites feed round spots, downhill streaks
 * and a diffuse sheen. Stopped sites feed the round clot term independently of gravity and flow. */
export function bleedingFilms(positions: Float32Array, sites: readonly OozeSite[], down: readonly number[], mm = 1, chunkKey?: number) {
  const blood = new Float32Array(positions.length / 3), scope = residentFilmScope;
  if (!sites.length || !blood.length) {
    if (chunkKey !== undefined) scope?.latest.delete(chunkKey);
    return {blood, clot: new Float32Array(blood.length)};
  }
  const inputs = prepareFilmInputs(sites, down, mm, scope?.inputs);
  if (scope) scope.inputs = inputs;
  const {active, streaks, near, lateral, gravity, side, across} = inputs;
  const clot = clotFilm(positions, inputs, scope, chunkKey);
  if (!active.size) return {blood, clot};
  const seen = new Uint32Array(sites.length), list: number[] = [];
  for (let v = 0; v < blood.length; v++) {
    const x = positions[3 * v], y = positions[3 * v + 1], z = positions[3 * v + 2], stamp = v + 1;
    const bx = Math.floor(x / near), by = Math.floor(y / near), bz = Math.floor(z / near);
    list.length = 0;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      const found = active.get(filmKey3(bx + dx, by + dy, bz + dz));
      if (found) for (const i of found) { seen[i] = stamp; list.push(i); }
    }
    const pa = Math.floor((x * side.x + y * side.y + z * side.z) / lateral);
    const pb = Math.floor((x * across.x + y * across.y + z * across.z) / lateral);
    for (let da = -1; da <= 1; da++) for (let db = -1; db <= 1; db++) {
      const found = streaks.get(filmKey2(pa + da, pb + db));
      if (found) for (const i of found) if (seen[i] !== stamp) { seen[i] = stamp; list.push(i); }
    }
    let film = 0, density = 0;
    for (const i of list) {
      const s = sites[i];
      const a = (x - s.point[0]) * mm, b = (y - s.point[1]) * mm, c = (z - s.point[2]) * mm;
      const dist2 = a * a + b * b + c * c;
      if (dist2 <= NEAR_MM * NEAR_MM) density += filmDensity(dist2);
      const alongMm = a * gravity.x + b * gravity.y + c * gravity.z;
      if (alongMm > STREAK_REACH_MM) continue;
      const crossMm = Math.sqrt(Math.max(0, dist2 - alongMm * alongMm));
      const strength = Math.min(1, .45 + .55 * Math.max(0, s.rate) / OOZE_FULL_RATE_MM3_PER_S);
      const spot = Math.exp(-dist2 / (OOZE_SPOT_MM * OOZE_SPOT_MM));
      // A recorded pool ends the rivulet at its free surface. Otherwise the streak thins downhill.
      const sideways = alongMm > 0 ? Math.exp(-(crossMm * crossMm) / (OOZE_STREAK_HALF_WIDTH_MM * OOZE_STREAK_HALF_WIDTH_MM)) : 0;
      const streak = !sideways ? 0 : s.runMm === undefined ? sideways * Math.exp(-alongMm / OOZE_STREAK_LENGTH_MM)
        : s.runMm > 0 ? sideways * (1 - .35 * Math.min(1, alongMm / s.runMm)) * smooth(s.runMm + .3, s.runMm, alongMm) : 0;
      film = Math.max(film, strength * Math.max(spot, .8 * streak));
    }
    const sheen = smooth(OOZE_SHEEN_DENSITY * .4, OOZE_SHEEN_DENSITY * 2, density);
    blood[v] = Math.max(.4 * sheen, film * (1 - sheen));
  }
  return {blood, clot};
}

const smooth = (a: number, b: number, x: number) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

/** The cavity field the obscurance is read from (`CavityClip.uniforms`: > level is cavity). */
export type CavityFieldUniforms = {uCavityOn: {value: boolean}; uCavity: {value: THREE.Data3DTexture | null}; uCavityOrigin: {value: THREE.Vector3};
  uCavityStep: {value: number}; uCavityLevel: {value: number}};

const f = (v: number) => v.toFixed(3);
const v3 = (a: readonly number[]) => `vec3(${a.map(f).join(',')})`;
const v4 = (a: readonly number[]) => `vec4(${a.slice(0, 4).map(f).join(',')})`;

/** Install the cavity wall finish in a material (idempotent). `field`: the cavity field for obscurance. */
/** The engine's recorded injury on the source grid (`TissueMarks`: R contused, G lacerated cells). */
export type WallMarkUniforms = {uMarksOn: {value: boolean}; uMarks: {value: THREE.Data3DTexture | null}; uMarksOrigin: {value: THREE.Vector3}; sourceRest?: boolean};
export const CUT_TISSUE_APPEARANCE_NOTE = 'Cut tissue colours and fine relief are illustrative. Tissue classes come from modeled source labels and injury marks come from the accepted injury record. Unclassified tissue has unknown identity.';
/** The same note where no label colours the tissue. */
export const UNASSISTED_TISSUE_NOTE = 'Cut tissue is coloured from the brightness of the registered scan at that place. The colours and fine relief are illustrative. No tissue label is shown. Injury marks come from the accepted injury record.';

/** Retained dressings on the wall (`wallLining.ts`: R haemostatic lining, G cottonoid patty, over their recorded footprint). */
export type WallLiningFinishUniforms = {uLiningOn: {value: boolean}; uLining: {value: THREE.Data3DTexture | null}; uLiningOrigin: {value: THREE.Vector3}};
/** Haemostatic lining (oxidised cellulose knit): off-white to tan; cottonoid felt: white. Linear albedo. */
export const LINING_PALE = [.78, .70, .55] as const, LINING_TAN = [.62, .50, .35] as const, PATTY_WHITE = [.84, .83, .79] as const;
/** What a lining or patty takes from the blood film it lies in: soaked fibres go dark red-brown (multiplier). */
export const LINING_SOAKED = [.5, .2, .16] as const;

export function cavityWallFinish(material: THREE.MeshStandardMaterial, field?: CavityFieldUniforms, marks?: WallMarkUniforms,
  lining?: WallLiningFinishUniforms, materialBoundary?: 'facet'|'field'|'front', mouthAxis?:readonly number[]) {
  if (material.userData.cavityWallFinish) return;
  material.userData.cavityWallFinish = true;
  const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
  const ao = !!field;
  const front = materialBoundary === 'front', light = NATIVE_WALL_LIGHT;
  const binaryBand = materialBoundary === 'field' && ao;
  const fall = `smoothstep(.3,${CAVITY_DEPTH_FALLOFF_MM.toFixed(1)},vCavityDepth)`;
  // Per-tissue parameter: weights (white, grey, rim, core) and the vessel remainder.
  const mixP = (p: readonly number[]) => `(dot(wallClass,${v4(p)})+vVessel*${f(p[4])})`;
  const mixV = (p: readonly (readonly number[])[]) => `(wallClass.x*${v3(p[0])}+wallClass.y*${v3(p[1])}+wallClass.z*${v3(p[2])}+wallClass.w*${v3(p[3])}+vVessel*${v3(p[4])})`;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    if (field) Object.assign(shader.uniforms, field);
    shader.uniforms.uUnassisted = unassistedUniform;
    if (front) shader.uniforms.uMouthAxis={value:new THREE.Vector3().fromArray(mouthAxis??[0,0,1])};
    // The generated-tissue finish multiplies the colour per channel (blue 1.55, red 0.70 times its grain): over
    // the cut wall that shifted whole regions toward grey-green. The wall has its own tissue variation.
    shader.fragmentShader = shader.fragmentShader.replace('if(uGeneratedFinish&&', 'if(false&&');
    if (marks) Object.assign(shader.uniforms, {uWallMarksOn: marks.uMarksOn, uWallMarks: marks.uMarks, uWallMarksOrigin: marks.uMarksOrigin});
    if (lining) Object.assign(shader.uniforms, lining);
    shader.vertexShader = 'attribute float cavityDepth;attribute float bloodFilm;attribute float clotFilm;attribute float cavityKeep;attribute vec3 wallTint;attribute vec4 wallTissue;attribute float cavityOpen;' +
      'varying float vCavityDepth;varying float vBlood;varying float vClot;varying float vCavityKeep;varying vec3 vWallTint;varying vec4 vWallTissue;varying vec3 vWallRest;varying vec3 vWallRestMm;varying vec3 vWallRestNormal;varying float vCavityOpen;varying mat3 vWallToView;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvWallToView=mat3(viewMatrix)*mat3(modelMatrix);vCavityDepth=cavityDepth;vBlood=bloodFilm;vClot=clotFilm;vCavityKeep=cavityKeep;vWallTint=wallTint;vWallTissue=wallTissue;vWallRest=position;vWallRestMm=mat3(modelMatrix)*position;vWallRestNormal=normal;vCavityOpen=cavityOpen;');
    shader.fragmentShader = SCAN_TISSUE_GLSL+(front?'uniform vec3 uMouthAxis;':'')+'varying mat3 vWallToView;varying float vCavityDepth;varying float vBlood;varying float vClot;varying float vCavityKeep;varying vec3 vWallTint;varying vec4 vWallTissue;varying vec3 vWallRest;varying vec3 vWallRestMm;varying vec3 vWallRestNormal;varying float vCavityOpen;\n' +
      (ao ? 'uniform bool uCavityOn;uniform highp sampler3D uCavity;uniform vec3 uCavityOrigin;uniform float uCavityStep;uniform float uCavityLevel;\n' +
        'float wallCarvedAt(vec3 p){vec3 uvw=((p-uCavityOrigin)/uCavityStep+.5).zyx/vec3(textureSize(uCavity,0));' +
        'if(any(lessThan(uvw,vec3(0.)))||any(greaterThan(uvw,vec3(1.))))return -1.;return texture(uCavity,uvw).r;}\n' +
        // Tissue fraction of the cavity field at a rest voxel point (0 in the cavity, 1 in tissue).
        'float wallTissueAt(vec3 p){float carve=wallCarvedAt(p);return carve<0.?1.:clamp(.5-(carve-uCavityLevel)*4.,0.,1.);}\n' : '') +
      (binaryBand ? 'float bandCarveAt(vec3 p){return max(0.,wallCarvedAt(p));}\n' : '') +
      (marks ? `uniform bool uWallMarksOn;uniform highp sampler3D uWallMarks;uniform vec3 uWallMarksOrigin;
      vec2 wallMarkAt(vec3 p){
        vec3 uvw=(p-uWallMarksOrigin+.5).zyx/vec3(textureSize(uWallMarks,0));
        if(any(lessThanEqual(uvw,vec3(0.)))||any(greaterThanEqual(uvw,vec3(1.))))return vec2(0.);
        return texture(uWallMarks,uvw).rg;
      }
` : '') +
      (lining ? 'uniform bool uLiningOn;uniform highp sampler3D uLining;uniform vec3 uLiningOrigin;\n' : '') +
      'float wallHash(vec3 q){q=fract(q*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}\n' +
      'float wallNoise(vec3 p){vec3 c=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(wallHash(c),wallHash(c+vec3(1,0,0)),f.x),mix(wallHash(c+vec3(0,1,0)),wallHash(c+vec3(1,1,0)),f.x),f.y),mix(mix(wallHash(c+vec3(0,0,1)),wallHash(c+vec3(1,0,1)),f.x),mix(wallHash(c+vec3(0,1,1)),wallHash(c+vec3(1,1,1)),f.x),f.y),f.z);}\n' +
      // Bump height follows the material in physical rest coordinates. Compute its tangent gradient on the
      // displayed surface so that normal perturbations follow the wall as the microscope turns.
      `float wallBand(vec3 p,float mm){
        vec3 q=p/mm;
        return (wallNoise(q)-.5)*(1.-smoothstep(.22,.64,length(fwidth(q))));
      }
      vec3 wallGradient(vec3 n,vec3 p,float height){
        vec3 dx=dFdx(p),dy=dFdy(p);
        vec3 sx=cross(dy,n),sy=cross(n,dx);
        float det=dot(dx,sx);
        vec3 g=sign(det)*(sx*dFdx(height)+sy*dFdy(height))/max(abs(det),.15*length(dx)*length(dy)+1e-10);
        return g/max(1.,length(g)/.45);
      }\n` +
      shader.fragmentShader
        // Above the pia (the cavity's open mouth) the wall is not drawn: the pial edge is the wall's top.
        .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\nif(vCavityKeep<0.)discard;\nfloat vVessel=clamp(1.-dot(vWallTissue,vec4(1.)),0.,1.);vec4 wallClass=vWallTissue;float liningCover=0.;')
        .replace('#include <color_fragment>', `#include <color_fragment>
        #ifdef OPERATIVE_WALL_SIGNAL
        vec3 lastSample=vec3(textureSize(uCorticalScan,0).zyx-1);
        vec3 margin=min(vWallRest,lastSample-vWallRest);
        bool acquired=uCorticalSignalEnabled&&all(greaterThanEqual(margin,vec3(0.)));
        float scanLevel=acquired?operativeSoftTissueSignal(vWallRest,lastSample):.45;
        #endif
        vec2 wallBands=vec2(wallBand(vWallRestMm,.90),wallBand(vWallRestMm+17.,.22));
        {
          // The tissue at the cut (engine label, smoothed and sharpened per vertex: cavityTissue.ts).
          diffuseColor.rgb=vWallTint;
          if(uUnassisted){
            // No parenchymal label: the scan's brightness at this place of the tissue alone (scanTissue.ts). A drawn vessel keeps its cut colour.
            float level=${UNSCANNED.toFixed(3)},contrast=1.;
            #ifdef OPERATIVE_WALL_SIGNAL
            level=scanLevel;contrast=uCorticalContrast;
            #elif defined(OPERATIVE_SCAN_SIGNAL)
            level=corticalScanLevel();contrast=uCorticalContrast;
            #endif
            diffuseColor.rgb=mix(scanTissue(level,contrast,wallClass),${VESSEL_CUT_GLSL},vVessel);
            wallClass*=1.-vVessel;
          }
          #ifdef OPERATIVE_WALL_SIGNAL
          // Neutral modulation only. Signal cannot change the tissue class.
          else diffuseColor.rgb*=exp2(1.65*(scanLevel-.45)*uCorticalContrast);
          #endif
          float fall=${fall};
          float shade=${LAMP_DEPTH_GAIN('vCavityDepth')};
          // Neutral variation preserves the class tint. Blood colour comes from the recorded films and marks.
          diffuseColor.rgb*=1.+${front ? `${f(NATIVE_WALL_GRAIN)}*` : ''}dot(wallBands,vec2(${mixP(WALL_RELIEF_ALBEDO[0])},${mixP(WALL_RELIEF_ALBEDO[1])}));
          diffuseColor.rgb*=shade;
          ${marks ? `// Contused cells stay in tissue. Source-rest walls also border the source cells taken out.
          if(uWallMarksOn){
            vec3 offset=normalize(vWallRestNormal)*.35;
            vec2 retainedMark=wallMarkAt(vWallRest-offset);
            ${marks.sourceRest ? 'float torn=smoothstep(.18,.65,wallMarkAt(vWallRest+offset).g);' :
              'float torn=smoothstep(.06,.5,retainedMark.g);'}
            float grain=wallNoise(vWallRest*2.5);
            float bruise=smoothstep(.08,.45,retainedMark.r)*(.55+.45*grain);
            diffuseColor.rgb=mix(diffuseColor.rgb,diffuseColor.rgb*vec3(.5,.2,.3)+vec3(.04,0.,.01),.85*bruise);
            diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.28,.035,.04)*shade,torn*(.7+.3*grain));
          }` : ''}
          ${lining ? `// A retained sheet over its recorded footprint (read just inside the wall, where the covered cells are):
          // a thin fibrous layer conforming to the wall, its cut edge slightly irregular, a lighter rim where the
          // sheet's thickness catches the lamp and a contact shadow on the tissue just outside it.
          if(uLiningOn){
            vec3 lp=vWallRest-normalize(vWallRestNormal)*.5;
            vec3 uvw=(lp-uLiningOrigin+.5).zyx/vec3(textureSize(uLining,0));
            vec2 sheetAt=all(greaterThan(uvw,vec3(0.)))&&all(lessThan(uvw,vec3(1.)))?texture(uLining,uvw).rg:vec2(0.);
            float m=max(sheetAt.r,sheetAt.g),edge=(wallNoise(vWallRest*2.3)-.5)*.16;
            liningCover=smoothstep(.46,.54,m+edge);
            // A fine knit (about 0.3 mm), faded where a pixel spans it, and a broad unevenness of the sheet's colour.
            float knit=1.-smoothstep(.25,.6,length(fwidth(vWallRest*3.5)));
            float fib=.5+knit*(.5*wallNoise(vWallRest*vec3(3.5,.9,3.5))+.5*wallNoise(vWallRest*vec3(.9,3.5,3.5)+5.)-.5);
            float broad=wallNoise(vWallRest*.45+13.);
            vec3 sheet=sheetAt.g>sheetAt.r?${v3(PATTY_WHITE)}*(.95+.08*fib):mix(${v3(LINING_PALE)},${v3(LINING_TAN)},clamp(.25+.5*broad+.3*(fib-.5),0.,1.));
            sheet=mix(sheet,sheet*${v3(LINING_SOAKED)},.85*clamp(vBlood,0.,1.));
            // Thin and wet: the tissue's colour shows through it (a translucent layer, more where it is wetter).
            sheet*=mix(vec3(1.),diffuseColor.rgb/max(dot(diffuseColor.rgb,vec3(.333)),.05),.28);
            float rim=smoothstep(.0,.1,m+edge-.5)*(1.-smoothstep(.1,.25,m+edge-.5));
            diffuseColor.rgb*=1.-.35*smoothstep(.3,.5,m+edge)*(1.-liningCover);
            diffuseColor.rgb=mix(diffuseColor.rgb,sheet*shade*(1.+.25*rim),liningCover);
          }` : ''}
          float blood=clamp(vBlood,0.,1.)*(1.-liningCover),clot=clamp(vClot,0.,1.)*(1.-liningCover);
          // Coagulated bed: blanched tan-brown with small dark-brown coagulum flecks (bipolar only).
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.5,.36,.24)*shade,clot*.6);
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.16,.08,.05)*shade,clot*step(.8,wallNoise(vWallRest*4.7))*step(.5,clot));
          // Fresh blood: a thin film of whole blood over the tissue (the tissue seen through it, bright red),
          // slightly uneven in thickness.
          vec3 fresh=diffuseColor.rgb*vec3(${FRESH_FILM_TRANSMITTANCE.map(v => v.toFixed(3)).join(',')})+shade*vec3(${FRESH_FILM_BACKSCATTER.map(v => v.toFixed(3)).join(',')});
          diffuseColor.rgb=mix(diffuseColor.rgb,fresh*(.9+.2*wallNoise(vWallRest*5.)),blood*.7);
        }`)
        // Per-tissue roughness of the broad lobe; a blood film is glossier, a coagulated bed matte.
        .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
        roughnessFactor=max(${mixP(WALL_ROUGHNESS)},.3);
        roughnessFactor=mix(roughnessFactor,.3,clamp(vBlood,0.,1.));
        roughnessFactor=mix(roughnessFactor,.85,clamp(vClot,0.,1.)*(1.-clamp(vBlood,0.,1.)));
        roughnessFactor=mix(roughnessFactor,.8,liningCover);`)
        // Fine relief: diffuse normal lightly, the wet lobe's normal more (glints break into specks).
        .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        ${materialBoundary==='facet' ? `// Shade the posed material boundary itself. The carved texture still controls obscurance.
        vec3 facet=cross(dFdx(-vViewPosition),dFdy(-vViewPosition));
        if(dot(facet,facet)>1e-16){facet=normalize(facet);normal=dot(facet,normal)<0.?-facet:facet;}
        ` : binaryBand ? `// Probe two sub-samples on either side to light the binary wall at the cut's scale.
        // The coarse gradient only steers the posed normal where it agrees with the local side of the wall.
        if(uCavityOn){
          float h=2.*uCavityStep;
          vec3 x=vec3(h,0,0),y=vec3(0,h,0),z=vec3(0,0,h);
          vec3 broad=vec3(bandCarveAt(vWallRest+x)-bandCarveAt(vWallRest-x),
            bandCarveAt(vWallRest+y)-bandCarveAt(vWallRest-y),bandCarveAt(vWallRest+z)-bandCarveAt(vWallRest-z));
          float strength=length(broad),restLength=length(vWallRestNormal);
          if(strength>1e-5&&restLength>1e-5){
            broad/=strength;
            vec3 restNormal=vWallRestNormal/restLength;
            float agreement=dot(broad,restNormal);
            vec3 tangent=vWallToView*(broad-agreement*restNormal)/max(length(vWallToView[0]),1e-5);
            tangent-=dot(tangent,normal)*normal;
            normal=normalize(normal+tangent*.5*clamp(agreement*2.,0.,1.)*clamp(strength*2.,0.,1.));
          }
        }
        ` : !materialBoundary && ao ? `// A smoother shading normal from the cavity field's gradient (stencil 0.6 voxel), blended with the
        // vertex normal: the 1 mm terraces of cells removed whole (blended at 0.7 cell) otherwise show as contour
        // lines under the coaxial lamp. Shading only.
        if(uCavityOn){
          float h=.6;vec3 g=vec3(wallTissueAt(vWallRest-vec3(h,0,0))-wallTissueAt(vWallRest+vec3(h,0,0)),
            wallTissueAt(vWallRest-vec3(0,h,0))-wallTissueAt(vWallRest+vec3(0,h,0)),wallTissueAt(vWallRest-vec3(0,0,h))-wallTissueAt(vWallRest+vec3(0,0,h)));
          if(dot(g,g)>1e-6){vec3 fn=normalize(vWallToView*g);if(dot(fn,normal)<0.)fn=-fn;normal=normalize(mix(normal,fn,.6));}
        }` : ''}
        float height=dot(wallBands,vec2(${mixP(WALL_RELIEF_MM[0])},${mixP(WALL_RELIEF_MM[1])}))${front ? `*${f(NATIVE_WALL_RELIEF)}` : binaryBand ? '*.5' : ''};
        vec3 reliefGradient=wallGradient(normal,-vViewPosition,height)*(1.-liningCover);
        #ifdef OPERATIVE_WALL_SIGNAL
        // A bounded optical normal change, with no extrapolation across
        // acquisition edges and no alteration of the depth or shadow mesh.
        vec3 scanSlope=wallGradient(normal,-vViewPosition,scanLevel);
        if(acquired&&all(greaterThan(margin,fwidth(vWallRest))))
          reliefGradient+=.58*scanSlope*(1.-liningCover);
        #endif
        vec3 wetNormal=normalize(normal-1.25*reliefGradient);
        normal=normalize(normal-.74*reliefGradient);`)
        .replace('#include <clearcoat_normal_fragment_maps>', `#include <clearcoat_normal_fragment_maps>
        #ifdef USE_CLEARCOAT
        clearcoatNormal=normalize(clearcoatNormal-.74*reliefGradient);
        #endif`)
        .replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
        {
          float fall=${fall};
          float specDepth=${LAMP_DEPTH_GAIN('vCavityDepth')};
          // The lamp alone, in its white: luminance of the irradiance (the scene's cyan fill lights add light,
          // not colour, here).
          vec3 alb=max(diffuseColor.rgb,vec3(1e-4));
          const vec3 LUM=vec3(.2126,.7152,.0722);
          vec3 lampWhite=${v3(CAVITY_LAMP_WHITE)};
          // (Luminance over luminance: a per-channel ratio is unstable where one channel of the albedo is
          // near zero, which drew cyan specks on dark red tissue.)
          float albLum=max(dot(alb,LUM),1e-3);
          reflectedLight.directDiffuse=dot(reflectedLight.directDiffuse,LUM)/albLum*lampWhite*alb;
          reflectedLight.indirectDiffuse=dot(reflectedLight.indirectDiffuse,LUM)/albLum*lampWhite*alb;
          reflectedLight.directSpecular=vec3(dot(reflectedLight.directSpecular,LUM))*lampWhite;
          reflectedLight.indirectSpecular=vec3(dot(reflectedLight.indirectSpecular,LUM))*lampWhite;
          // The broad lobe of the base material (and the environment's reflection) laid a milky grey sheen over the
          // whole facing wall, desaturating every tissue; the wet lobe below carries the gloss.
          reflectedLight.directSpecular*=.35*specDepth;reflectedLight.indirectSpecular*=.25*specDepth;
          // Subsurface-like falloff (the lamp is near the view axis, so n.v stands for n.l): wrapped Lambert,
          // the wrapped part carrying the tint of light scattered through that tissue.
          vec3 V=normalize(vViewPosition);
          float ndv=clamp(dot(normal,V),0.,1.),wrap=${mixP(WALL_WRAP)};
          float wrapGain=clamp(((ndv+wrap)/(1.+wrap))/max(ndv,1e-3),1.,2.2);
          vec3 scatter=${mixV(WALL_SCATTER_TINT)};
          reflectedLight.directDiffuse*=1.+(wrapGain-1.)*scatter;
          // Corridor fill: the lamp's light scattered off the cavity's own walls (independent of the facing).
          float lampLum=0.;
          #if NUM_DIR_LIGHTS>0
          for(int i=0;i<NUM_DIR_LIGHTS;i++)lampLum=max(lampLum,dot(directionalLights[i].color,LUM));
          #endif
          reflectedLight.indirectDiffuse+=${CORRIDOR_FILL.toFixed(2)}*lampWhite*alb*mix(1.,.75,fall)*RECIPROCAL_PI*lampLum;
          // Light from the mouth: less on steep walls and down the corridor.
          float open=clamp(vCavityOpen,0.,1.);
          ${front ? `// The coaxial lamp follows the viewer. Use the loaded normal
          // for its facing, retaining the mouth direction for indirect light.
          open=mix(open,ndv,.75);` : ''}
          reflectedLight.indirectDiffuse*=mix(${CAVITY_STEEP_AMBIENT.toFixed(2)},1.,open);
          ${ao ? `// Obscurance from the cavity field: the share of tissue in two shells of samples over the wall, on
          // the cavity side. A flat wall sees none; a crease, a pit or the wall under an overhang sees more.
          if(uCavityOn){
            // The wall's normal attribute points into the cavity.
            vec3 nc=normalize(vWallRestNormal);
            vec3 t1=normalize(abs(nc.x)<.8?cross(nc,vec3(1,0,0)):cross(nc,vec3(0,1,0))),t2=cross(nc,t1);
            float occ=0.;
            for(int s=0;s<2;s++){
              float R=s==0?${f(WALL_AO_RADII[0])}:${f(WALL_AO_RADII[1])};
              vec3 p=vWallRest+nc*.15;
              occ+=wallTissueAt(p+R*nc);
              occ+=wallTissueAt(p+R*normalize(nc*.45+t1));occ+=wallTissueAt(p+R*normalize(nc*.45-t1));
              occ+=wallTissueAt(p+R*normalize(nc*.45+t2));occ+=wallTissueAt(p+R*normalize(nc*.45-t2));
            }
            occ=clamp(occ/10.,0.,1.);
            float aoAmb=1.-${f(WALL_AO_AMBIENT)}*smoothstep(.0,.7,occ),aoDir=1.-${f(WALL_AO_DIRECT)}*smoothstep(.1,.8,occ);
            reflectedLight.indirectDiffuse*=aoAmb;reflectedLight.directDiffuse*=aoDir;reflectedLight.directSpecular*=aoDir;
          }` : ''}
          // Narrow wet lobe of the thin liquid film over cut tissue (water F0 0.02), from each directional light
          // in the lamp's white, soft-clipped to a bounded peak.
          float recordedFilm=clamp(vBlood,0.,1.)*(1.-liningCover);
          float wet=mix(${mixP(WALL_WETNESS)},1.,recordedFilm)*(1.-.85*clamp(vClot,0.,1.)*(1.-recordedFilm))*(1.-.7*liningCover);
          float wetRoughness=mix(${mixP(WALL_WET_ROUGHNESS)},${f(WET_LOBE_ROUGHNESS)},recordedFilm);
          // Fine relief breaks up the film reflection. Both bands fade to zero as the field widens.
          float filmTexture=.10*wallBands.x+mix(.16,.28,recordedFilm)*wallBands.y;
          wetRoughness=clamp(wetRoughness+filmTexture*(1.-liningCover),.15,.38);
          vec3 wetSpec=vec3(0.);
          #if NUM_DIR_LIGHTS>0
          for(int i=0;i<NUM_DIR_LIGHTS;i++){
            vec3 L=directionalLights[i].direction;
            float ndl=clamp(dot(wetNormal,L),0.,1.);
            if(ndl<=0.)continue;
            vec3 H=normalize(L+V);
            float a=wetRoughness*wetRoughness;
            float D=D_GGX(a,clamp(dot(wetNormal,H),0.,1.)),Vis=V_GGX_SmithCorrelated(a,ndl,clamp(dot(wetNormal,V),1e-3,1.));
            float F=F_Schlick(.02,1.,clamp(dot(V,H),0.,1.));
            wetSpec+=dot(directionalLights[i].color,LUM)*lampWhite*ndl*D*Vis*F;
          }
          #endif
          ${front ? `// A short drop at the mouth plus a slower loss of scattered
          // light down the corridor. Keep the posed floor darker than its flanks.
          float depth=max(vCavityDepth,0.);
          vec3 lampAxis=vec3(0.,0.,1.);
          #if NUM_DIR_LIGHTS>0
          // The shadow-casting microscope light comes first in Three.
          lampAxis=directionalLights[0].direction;
          #endif
          float incidence=dot(normalize(vWallToView*uMouthAxis),lampAxis);
          depth/=max(.45,incidence);
          float apertureLight=${f(light.deep)}+${f(1-light.deep-light.scatter)}*exp(-${f(light.decayPerMm)}*depth)
            +${f(light.scatter)}*exp(-${f(light.scatterDecayPerMm)}*depth);
          float facing=smoothstep(.18,.9,max(open,ndv));
          float diffuseGain=apertureLight*mix(${f(light.grazing)},1.,open);
          float glossGain=sqrt(apertureLight)*mix(1.2,.78,facing);
          // Base the wet response on the light that actually reaches
          // this point. The separate GGX loop has no shadow sampler.
          float incident=dot(reflectedLight.directDiffuse,LUM)*PI/max(1e-4,lampLum*albLum);
          float lit=clamp(incident/max(.32,ndv),0.,1.);
          float lip=(1.-smoothstep(.05,1.1,depth))*(1.-smoothstep(.35,.97,ndv));
          // Tilted, illuminated terraces catch the annular source, even
          // below the lip. Occlusion and the retained film gate this lobe.
          vec3 reflected=reflect(-V,wetNormal);
          float tilt=1.-clamp(dot(reflected,lampAxis),0.,1.);
          float annulus=exp2(-480.*(tilt-.105)*(tilt-.105));
          vec3 edgeReturn=lampWhite*lit*lip*wet*.38;
          edgeReturn+=lampWhite*lit*annulus*wet*sqrt(apertureLight)*.39;
          reflectedLight.directDiffuse*=diffuseGain;
          reflectedLight.indirectDiffuse*=apertureLight*mix(${f(light.wallFill)},${f(light.floorFill)},open);
          reflectedLight.directSpecular=reflectedLight.directSpecular*glossGain+edgeReturn;
          reflectedLight.indirectSpecular*=glossGain;
          wetSpec*=lit*mix(.9,1.,recordedFilm);
          specDepth*=glossGain;` : ''}
          wetSpec*=wet*specDepth;
          float wl=dot(wetSpec,LUM);
          reflectedLight.directSpecular+=wetSpec/(1.+wl/${f(WET_LOBE_PEAK)});
          #ifdef USE_CLEARCOAT
          clearcoatSpecularDirect*=.35*specDepth;clearcoatSpecularIndirect*=.35*specDepth;
          #endif
        }`);
    if(materialBoundary==='front'){
      // Bound the final lamp return after Three has added sheen and clear
      // coat. Facing floors retain a bounded reflection of the lamp.
      shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>', `
        float floorFacing=smoothstep(.88,.983,dot(normal,normalize(vViewPosition)));
        float wetFloor=clamp(vBlood,0.,1.)*(1.-liningCover);
        // Limit reflection relative to local diffuse value on a facing
        // floor. A broad on-axis glint must not bleach the label to white.
        const vec3 luma=vec3(.2126,.7152,.0722);
        vec3 gloss=max(outgoingLight-totalDiffuse,vec3(0.));
        float ceiling=max(.002,dot(totalDiffuse,luma)*mix(.20,.52,wetFloor));
        float retained=ceiling/(ceiling+dot(gloss,luma));
        outgoingLight=mix(outgoingLight,totalDiffuse+gloss*retained,floorFacing);
        #include <opaque_fragment>`);
    }
  };
  material.customProgramCacheKey = () => key + (front ? (mouthAxis?'/cavity-wall-finish-v20-registered':'/cavity-wall-finish-v20') : '/cavity-wall-finish-v13') + (ao ? '-ao' : '') + (marks ? (marks.sourceRest ? '-rest-marks' : '-marks') : '') + (lining ? '-lining' : '') + (materialBoundary ? '-'+materialBoundary : '');
  material.needsUpdate = true;
}

/** Native wounds have no scenario pool cutoff. Evaluate the two existing film
 * terms at the same REST point as bleedingFilms, before interpolation. Large
 * site lists use the spatially indexed CPU implementation without truncation. */
export const siteLimit=32;
export class NativeWallFilms {
  readonly uniforms={
    filmSites:{value:Array.from({length:siteLimit},()=>new THREE.Vector4())},
    filmDense:{value:false},filmCount:{value:0},filmDown:{value:new THREE.Vector3()},filmAcross:{value:new THREE.Vector3()},
    filmSide:{value:new THREE.Vector3()},filmSpacing:{value:1},
  };
  update(sites:OozeSite[],down:readonly number[],spacing:number,dense=false){
    const u=this.uniforms;
    u.filmDense.value=dense;
    if(sites.length>siteLimit||sites.some(s=>s.runMm!==undefined||(!s.active&&(STOP_MARK[s.stop??1]??1)!==1))){
      u.filmCount.value=-1;
      return false;
    }
    u.filmCount.value=sites.length;
    if(!sites.length)return true;
    const {gravity,side,across}=prepareFilmInputs(sites,down,spacing);
    u.filmDown.value.copy(gravity);
    u.filmSide.value.copy(side);
    u.filmAcross.value.copy(across);
    u.filmSpacing.value=spacing;
    sites.forEach(({point,active,rate},i)=>{
      const strength=active?Math.min(1,.45+.55*Math.max(0,rate)/OOZE_FULL_RATE_MM3_PER_S):-1;
      u.filmSites.value[i].set(point[0],point[1],point[2],strength);
    });
    return true;
  }
  readonly shader=`
uniform vec4 filmSites[${siteLimit}];
uniform int filmCount;
uniform bool filmDense;
uniform float filmSpacing;
uniform vec3 filmDown, filmSide, filmAcross;
vec2 filmCell(vec3 p){
  return floor(vec2(dot(p,filmSide),dot(p,filmAcross))*filmSpacing/${f(LATERAL_MM)});
}
vec2 nativeFilms(vec3 p,vec2 baked){
  if(filmCount<0)return baked;
  if(filmCount==0)return vec2(0.,filmDense?baked.y:0.);
  float coat=0.,dry=0.,blood=0.,clot=0.;
  for(int i=0;i<filmCount;i++){
    vec4 site=filmSites[i];
    vec3 d=(p-site.xyz)*filmSpacing;
    float r2=dot(d,d);
    if(r2<=${f(NEAR_MM**2)}){
      float density=${FILM_DENSITY_NORM}*exp(-r2/${f(2*OOZE_DENSITY_SIGMA_MM**2)});
      if(site.w<0.){
        dry=max(dry,exp(-r2/${f(CLOT_PATCH_MM**2)}));
        clot+=density;
      }else blood+=density;
    }
    if(site.w<0.)continue;
    float along=dot(d,filmDown);
    if(along>${f(STREAK_REACH_MM)})continue;
    // The CPU considers the union of neighbouring 3D spot and 2D streak buckets.
    vec3 nearDelta=abs(floor(p*filmSpacing/${f(NEAR_MM)})-floor(site.xyz*filmSpacing/${f(NEAR_MM)}));
    if(any(greaterThan(nearDelta,vec3(1.)))&&any(greaterThan(abs(filmCell(p)-filmCell(site.xyz)),vec2(1.))))continue;
    float side2=max(0.,r2-along*along);
    float streak=along>0.?exp(-side2/${OOZE_STREAK_HALF_WIDTH_MM**2}-along/${f(OOZE_STREAK_LENGTH_MM)}):0.;
    coat=max(coat,site.w*max(exp(-r2/${OOZE_SPOT_MM**2}),.8*streak));
  }
  float sheen=smoothstep(${f(.4*OOZE_SHEEN_DENSITY)},${f(2*OOZE_SHEEN_DENSITY)},blood);
  return vec2(max(.4*sheen,coat*(1.-sheen)),filmDense?baked.y:max(dry,smoothstep(${f(.2*OOZE_SHEEN_DENSITY)},${f(OOZE_SHEEN_DENSITY)},clot)));
}
`;
}
