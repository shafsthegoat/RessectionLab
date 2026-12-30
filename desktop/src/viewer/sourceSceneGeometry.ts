// Pure geometry of the source scene: cavity and bone-table edges, cut outlines, dural gaps, tiles and their display constants.
import * as THREE from 'three';
import type {SourceBodyName, SourceOutline, SourceSurface} from '../operative-source-surfaces';
import type {SurgicalView} from '../surgical-types';
import type {Affine, Shape3} from './coordinates';
import {sourceCenter} from './exposureAnatomy.ts';
import {fillSmallHoles, type MeshPart} from './sourceSurfaceGeometry.ts';
import {type CavityField} from './sourceCavityField.ts';
import {OPENING_CELLS} from './removalFieldWall.ts';

/** Kerf half-widths (mm) on each side of a body outline once the body has moved.
 * The scalp's is the wound edge's retraction: skin tension opens an incision. The bone's kerf is the
 * engine's removed bone (`columnCutField`), so its sheets split exactly at the outline and the cut clips them. */
export const KERF_HALF_MM: Record<SourceBodyName, number> = {scalp: 1.1, bone: 0, dura: 0.3};
/** The fixed scalp edge slopes: its skin retracts this much more than its galea (mm). */
export const SCALP_GAPE_BEVEL_MM = 0.8;
/** Assumed dural membrane thickness drawn on its cut edge (mm), when the asset gives none. */
export const DURA_THICKNESS_MM = 0.6;
/** Display-only inward offset (mm) of the surfaces that lie under the pia: where the source cortical
 * ribbon is thinner than the pia's registration band, white matter and the generated tumour would poke
 * through the pial surface as pale ovals. Their cut faces are the cavity wall, not these surfaces. */
export const UNDER_PIA_SURFACES = new Set(['source-surface:tumourRim', 'source-surface:tumourCore']);
/** Gate level (removed-tissue field) below which an outer white or tumour fragment is not drawn. */
export const UNDER_PIA_GATE = 0.02;
export const UNDER_PIA_INSET_MM: Partial<Record<string, number>> = {white: 0.6, tumourRim: 0.6, tumourCore: 0.6};
/** Display-only outward offset of the assumed dura sheet (mm): clears the cortical vessels lying on the pia. */
export const DURA_DISPLAY_LIFT_MM = 0.2;

export type Piece = {mesh: THREE.Mesh; layer: string; kind: string; cells: Int32Array; group: 'brain' | 'vessel' | 'head';
  /** Of a freed piece of brain: the layers of all it holds. It is shown while one of them is. */
  layers?: string[]};
/** Gate level of the removed-tissue field (σ 0.6 cell): about a cell beyond the removed boundary. */
export const VACANCY_GATE_LEVEL = 0.12;
/** Taubin rounds of the cavity wall: enough to round a cut's corners to the half-cell bound. */
export const CAVITY_RELAX_ROUNDS = 24;
/** Depth (cells) under themselves at which the pia and the arachnoid are tested against the cavity field
 * (0: at their own position; the field already includes the open space over the cut, so it crosses the
 * pia at the mouth and the pial edge and the wall's top are one curve). */
export const CAVITY_PIA_PROBE_CELLS = 0;
/** Arachnoid membrane left as an island by the cavity clip below this area (mm²) is not drawn (`openArachnoid`). */
export const ARACHNOID_ISLAND_MM2 = 6;
/** In-plane low-pass of the removed bone columns whose iso-line cuts the skull tables, and the arc-length
 * σ (mm) over which the cut edge is smoothed along the table (vertices slide along their own edges). */
export const BONE_TABLE_CUT_SIGMA_CELLS = 0.7, BONE_RIM_SMOOTH_MM = 1.5;
/** Cells a lifted bone flap's vertex may lie from the flap's own cells and still move with it (its edge
 * is the rim's contour, a kerf and a sloped vault away). */
export const BONE_FLAP_BIND_REACH = 10;
/** Cells of open space outside the brain over a removed brain cell that join the cavity field. */
export const CAVITY_OPENING_CELLS = OPENING_CELLS;
/** White matter and tumour surfaces are clipped at this fraction of the cavity level, so their cut edge
 * lies just behind the wall (they never peek past the pial edge at the mouth). */
export const CAVITY_INSIDE_LEVEL_SCALE = 0.7;
/** Smoothing (cells) of the displayed vacancy and of the removed-tissue gate. */
export const VACANCY_SIGMA_CELLS = 0.5;
/** Step (cells) from a bone table surface into its bone for the clip coordinate. */
export const BONE_BIND_STEP = 0.6;
export const VACANCY_GATE_SIGMA_CELLS = 0.6;

/** RGBA vertex colours (white) whose alpha rises from 0 on a mesh's open boundary to 1 at `rings` edges in. */
export function edgeFade(triangles: Uint32Array, count: number, rings: number) {
  const neighbours: number[][] = Array.from({length: count}, () => []), uses = new Map<string, number>();
  for (let t = 0; t < triangles.length; t += 3) for (let k = 0; k < 3; k++) {
    const a = triangles[t + k], b = triangles[t + (k + 1) % 3], key = a < b ? a + ',' + b : b + ',' + a;
    uses.set(key, (uses.get(key) ?? 0) + 1); neighbours[a].push(b);
  }
  const ring = new Int32Array(count).fill(-1), queue: number[] = [];
  for (const [key, n] of uses) if (n === 1) for (const v of key.split(',').map(Number)) if (ring[v] < 0) { ring[v] = 0; queue.push(v); }
  for (let head = 0; head < queue.length; head++) {
    const v = queue[head];
    if (ring[v] >= rings) continue;
    for (const u of neighbours[v]) if (ring[u] < 0) { ring[u] = ring[v] + 1; queue.push(u); }
  }
  const out = new Float32Array(4 * count).fill(1);
  for (let v = 0; v < count; v++) out[4 * v + 3] = ring[v] < 0 ? 1 : Math.min(1, ring[v] / rings);
  return out;
}

/** Average a per-vertex attribute over mesh neighbours `rounds` times (no band steps per cell). */
/** Whether a hit on a bone cut wall falls outside the vault (above the outer or below the inner table),
 * where the cut-face shader discards it. */
export function outsideVault(mesh: THREE.Mesh, hit: THREE.Intersection) {
  const depth = mesh.geometry.getAttribute('cutDepth') as THREE.BufferAttribute | undefined, total = mesh.geometry.getAttribute('cutTotal') as THREE.BufferAttribute | undefined;
  if (!depth || !total || !hit.face || !hit.barycoord || (mesh.material as THREE.Material).userData.cutFace !== 'bone') return false;
  const {a, b, c} = hit.face, w = hit.barycoord;
  const d = depth.getX(a) * w.x + depth.getX(b) * w.y + depth.getX(c) * w.z, t = total.getX(a) * w.x + total.getX(b) * w.y + total.getX(c) * w.z;
  return d < 0 || d > t;
}

/** Per cavity wall vertex: how far it may be drawn (≥ 0 drawn), from its signed depth under the pia
 * (cells, positive inside the brain, along the nearest pial vertex's normal). The cavity field continues
 * through the pia into the opening, so the wall is drawn up to the pia and the pial edge (the same field,
 * the same level) meets its top. Where it faces outward it is held `CAVITY_PIA_PROBE_CELLS` deeper (0 by
 * default). Without a pia within 2.5 cells (deep inside) it is drawn. */
export function cavityWallKeep(positions: Float32Array, normals: Float32Array, pialPositions: Float32Array, pialNormals: Float32Array,
  index = bucketPoints(pialPositions, 1.5)) {
  const count = positions.length / 3, keep = new Float32Array(count).fill(4);
  const p = new THREE.Vector3(), q = new THREE.Vector3(), n = new THREE.Vector3();
  for (let v = 0; v < count; v++) {
    p.fromArray(positions, 3 * v);
    const i = index.nearest(p, 2.5);
    if (i < 0) continue;
    q.fromArray(pialPositions, 3 * i); n.fromArray(pialNormals, 3 * i).normalize();
    const depth = q.sub(p).dot(n);
    const facing = normals[3 * v] * n.x + normals[3 * v + 1] * n.y + normals[3 * v + 2] * n.z;
    const t = Math.max(0, Math.min(1, (facing - .3) / .5));
    keep[v] = depth - CAVITY_PIA_PROBE_CELLS * t * t * (3 - 2 * t);
  }
  return keep;
}

/** A table sheet relaxed around a cut field's box (Laplacian, `TABLE_RELAX_ROUNDS` rounds), the step tapering from 1 well
 * inside the box to 0 four cells outside it; the sheet's adjacency is cached on `base`. */
const TABLE_RELAX_ROUNDS = 20, TABLE_RELAX_PASS = [.5];
export function relaxTableAround(base: {positions: Float32Array; indices: ArrayLike<number>; adjacency?: {offsets: Int32Array; list: Int32Array}}, field: CavityField) {
  const n = base.positions.length / 3;
  if (!base.adjacency) {
    const degree = new Int32Array(n + 1), I = base.indices;
    for (let t = 0; t < I.length; t++) degree[I[t] + 1] += 2;
    for (let v = 0; v < n; v++) degree[v + 1] += degree[v];
    const list = new Int32Array(degree[n]), fill = degree.slice(0, n);
    for (let t = 0; t + 2 < I.length; t += 3) for (let k = 0; k < 3; k++) {
      const a = I[t + k], b = I[t + (k + 1) % 3], c = I[t + (k + 2) % 3];
      list[fill[a]++] = b; list[fill[a]++] = c;
    }
    base.adjacency = {offsets: degree, list};
  }
  const {offsets, list} = base.adjacency, P = Float32Array.from(base.positions);
  const lo = field.origin, hi = field.size.map((m, a) => field.origin[a] + (m - 1) * field.step), margin = 4;
  const weight = new Float32Array(n), active: number[] = [];
  for (let v = 0; v < n; v++) {
    const d = Math.min(...[0, 1, 2].map(a => Math.min(P[3 * v + a] - (lo[a] - margin), (hi[a] + margin) - P[3 * v + a])));
    if (d <= 0) continue;
    weight[v] = Math.min(1, d / margin); active.push(v);
  }
  const step = new Float32Array(3 * n);
  for (let r = 0; r < TABLE_RELAX_ROUNDS; r++) for (const factor of TABLE_RELAX_PASS) {
    for (const v of active) {
      const from = offsets[v], to = offsets[v + 1];
      if (to <= from) continue;
      let x = 0, y = 0, z = 0;
      for (let k = from; k < to; k++) { const u = list[k]; x += P[3 * u]; y += P[3 * u + 1]; z += P[3 * u + 2]; }
      const m = to - from, f = factor * weight[v];
      step[3 * v] = f * (x / m - P[3 * v]); step[3 * v + 1] = f * (y / m - P[3 * v + 1]); step[3 * v + 2] = f * (z / m - P[3 * v + 2]);
    }
    for (const v of active) { P[3 * v] += step[3 * v]; P[3 * v + 1] += step[3 * v + 1]; P[3 * v + 2] += step[3 * v + 2]; }
  }
  return P;
}

/** In-plane signed distance (cells) inside the band within `reach` cells of a column of the set (columns
 * keyed x·ny + y): positive within the band, zero on its edge, sampled bilinearly from a node grid so the
 * band's edge is a smooth curve (union of discs), not cell steps. The kerf beside the flap is at most three
 * cells wide; the band stops short of the far side of a burr hole. */
export function columnBand(columns: ReadonlySet<number>, ny: number, reach = 3) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const c of columns) { const x = Math.floor(c / ny), y = c - x * ny; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const pad = reach + 2, ox = x0 - pad, oy = y0 - pad, w = x1 - x0 + 2 * pad + 1, h = y1 - y0 + 2 * pad + 1, far = reach + 1;
  const grid = new Float32Array(w * h).fill(-far);
  if (!columns.size) return () => -far;
  for (const c of columns) {
    const cx = Math.floor(c / ny) - ox, cy = c - Math.floor(c / ny) * ny - oy;
    for (let a = -far; a <= far; a++) for (let b = -far; b <= far; b++) {
      const i = cx + a, j = cy + b;
      if (i < 0 || j < 0 || i >= w || j >= h) continue;
      const d = reach - Math.hypot(a, b);
      if (d > grid[i * h + j]) grid[i * h + j] = d;
    }
  }
  return (x: number, y: number) => {
    const u = x - ox, v = y - oy, i = Math.floor(u), j = Math.floor(v);
    if (i < 0 || j < 0 || i + 1 >= w || j + 1 >= h) return -far;
    const fu = u - i, fv = v - j, g = (a: number, b: number) => grid[(i + a) * h + j + b];
    return (g(0, 0) * (1 - fu) + g(1, 0) * fu) * (1 - fv) + (g(0, 1) * (1 - fu) + g(1, 1) * fu) * fv;
  };
}

/** Nearest-point lookup in a bucket grid of voxel points (bucket edge `size` cells, numeric keys). */
export function bucketPoints(points: Float32Array, size = 2) {
  const key = (x: number, y: number, z: number) => ((x + 512) * 1024 + (y + 512)) * 1024 + (z + 512);
  const lists = new Map<number, number[]>();
  for (let i = 0; i < points.length / 3; i++) {
    const k = key(Math.floor(points[3 * i] / size), Math.floor(points[3 * i + 1] / size), Math.floor(points[3 * i + 2] / size));
    const list = lists.get(k);
    if (list) list.push(i); else lists.set(k, [i]);
  }
  const buckets = new Map<number, Int32Array>();
  for (const [k, list] of lists) buckets.set(k, Int32Array.from(list));
  return {
    /** Indices of all points within `reach` cells. */
    within(p: THREE.Vector3, reach: number) {
      const out: number[] = [], r2 = reach * reach;
      const lo = [Math.floor((p.x - reach) / size), Math.floor((p.y - reach) / size), Math.floor((p.z - reach) / size)];
      const hi = [Math.floor((p.x + reach) / size), Math.floor((p.y + reach) / size), Math.floor((p.z + reach) / size)];
      for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) for (let z = lo[2]; z <= hi[2]; z++) {
        const list = buckets.get(key(x, y, z));
        if (!list) continue;
        for (let k = 0; k < list.length; k++) {
          const i = 3 * list[k], dx = points[i] - p.x, dy = points[i + 1] - p.y, dz = points[i + 2] - p.z;
          if (dx * dx + dy * dy + dz * dz <= r2) out.push(list[k]);
        }
      }
      return out;
    },
    /** Index of the nearest point within `reach` cells, or -1. */
    nearest(p: THREE.Vector3, reach: number) {
      const lo = [Math.floor((p.x - reach) / size), Math.floor((p.y - reach) / size), Math.floor((p.z - reach) / size)];
      const hi = [Math.floor((p.x + reach) / size), Math.floor((p.y + reach) / size), Math.floor((p.z + reach) / size)];
      let best = reach * reach, found = -1;
      for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) for (let z = lo[2]; z <= hi[2]; z++) {
        const list = buckets.get(key(x, y, z));
        if (!list) continue;
        for (let n = 0; n < list.length; n++) {
          const i = 3 * list[n], dx = points[i] - p.x, dy = points[i + 1] - p.y, dz = points[i + 2] - p.z, d = dx * dx + dy * dy + dz * dz;
          if (d < best) { best = d; found = list[n]; }
        }
      }
      return found;
    },
  };
}

/** The cut-face kind of a tumour region on the cavity wall. The core reads as lesion tissue; the
 * infiltrating rim keeps a near-brain tone because an infiltrating margin is not visible to the eye
 * (`CAVITY_TUMOUR_PROVENANCE`). The tumour is generated, not imaged. */
/** The bone left under each cut column (grid third axis = the exterior normal), outside the flap's own
 * cells. `through`: columns with no engine bone left under the cut (the display opens them a little
 * below the last removed cell, so the smooth inner table does not show as flecks). `remnants`: a single
 * fixed cell left under the cut, which the display opens through once the flap is free. Columns of the
 * flap itself are left alone (the bone clip also travels with the flap). */
export function boneCutColumns(removed: ReadonlySet<number>, flapCells: readonly number[], owner: Uint16Array,
  boneRegions: ReadonlySet<number>, [, , nz]: Shape3, outwardZ: number) {
  const flap = new Set(flapCells), inward = outwardZ > 0 ? -1 : 1, deepest = new Map<number, number>();
  const flapColumns = new Set(flapCells.map(cell => Math.floor(cell / nz)));
  // The innermost removed cell of each cut column; the remnant is the bone run just inside it.
  for (const cell of removed) {
    const column = Math.floor(cell / nz), z = cell % nz, best = deepest.get(column);
    if (flapColumns.has(column)) continue;
    if (best === undefined || (z - best) * inward > 0) deepest.set(column, z);
  }
  const through = new Set<number>(), remnants: number[] = [];
  for (const [column, z0] of deepest) {
    const left: number[] = [];
    for (let z = z0 + inward; z >= 0 && z < nz && left.length < 2; z += inward) {
      const cell = column * nz + z;
      if (removed.has(cell) || flap.has(cell)) continue;
      if (!boneRegions.has(owner[cell])) break;
      left.push(cell);
    }
    if (!left.length) through.add(column);
    else if (left.length === 1) remnants.push(left[0]);
  }
  return {through, remnants};
}

/** Shown when a view carries active ooze sites but no ooze-only rate (`vesselBleedingV1.oozeRateMm3PerSecond`). */
export const OOZE_RATE_MISSING_NOTE = 'Bed ooze: this state predates the engine\'s ooze-only rate; active ooze sites are ' +
  'drawn without a film because the recorded field rate also holds vessel-wound flow.';

/** The bed-ooze rate shared among active ooze sites (mm³/s), or null with a note when the view lacks it.
 * `rateMm3PerSecond` sums wound and ooze flow and is never used for ooze sites. */
export function oozeFieldRate(bleeding: SurgicalView['vesselBleedingV1'] | undefined): {rate: number | null; note: string | null} {
  const rate = (bleeding as {oozeRateMm3PerSecond?: unknown} | undefined)?.oozeRateMm3PerSecond;
  return typeof rate === 'number' && Number.isFinite(rate) && rate >= 0 ? {rate, note: null} : {rate: null, note: OOZE_RATE_MISSING_NOTE};
}

export function cavityTumourKind(name: string) { return /core/i.test(name) ? 'tumorCore' : 'tumorRim'; }
export const CAVITY_TUMOUR_PROVENANCE = 'Cavity wall: colour of the tissue at the cut from the engine label just inside the wall (cortex grey matter, white matter, ' +
  'generated tumour rim and core, vessel), the labels smoothed (sigma 0.8 cell) and sharpened so a boundary is drawn where the label boundary lies, about 0.4 mm wide; ' +
  'the generated tumour is not imaged and its optical appearance is assumed.';

export function geometryOf(positions: Float32Array, normals: Float32Array, indices: Uint32Array, dynamic = false) {
  const g = new THREE.BufferGeometry();
  const p = new THREE.BufferAttribute(positions, 3), n = new THREE.BufferAttribute(normals, 3);
  if (dynamic) { p.setUsage(THREE.DynamicDrawUsage); n.setUsage(THREE.DynamicDrawUsage); }
  g.setAttribute('position', p);
  g.setAttribute('normal', n);
  g.setIndex(new THREE.BufferAttribute(indices, 1));
  g.computeBoundingSphere();
  g.computeBoundingBox();
  return g;
}

export function cellsOfPart(part: MeshPart, cells: Int32Array) {
  const out = new Int32Array(part.source.length);
  for (let i = 0; i < out.length; i++) out[i] = part.source[i] >= 0 ? cells[part.source[i]] : cells[part.between[3 * i + 2] < 0.5 ? part.between[3 * i] : part.between[3 * i + 1]];
  return out;
}

export function voxelCells(voxel: Float32Array, shape: Shape3) {
  const [nx, ny, nz] = shape, out = new Int32Array(voxel.length / 3);
  for (let i = 0; i < out.length; i++) {
    const x = Math.round(voxel[3 * i]), y = Math.round(voxel[3 * i + 1]), z = Math.round(voxel[3 * i + 2]);
    out[i] = x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
  }
  return out;
}

export function tube(points: number[][], radius: number, color: string, closed: boolean) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)), closed, 'centripetal');
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.max(8, points.length * 2), radius, 6, closed),
    new THREE.MeshStandardMaterial({color, roughness: 0.7, metalness: 0}));
  mesh.raycast = () => {};
  mesh.userData.displayOnly = true;
  return mesh;
}

/** Cells (RAS centres) of the body edges the engine reports cut, as outline point flags. */
export function cutOutlinePoints(outline: SourceOutline, seamEdges: ReadonlyArray<[number, number]>, shape: Shape3, affine: Affine, reachMm = 2.2) {
  const n = outline.hinge.length, flags = new Uint8Array(n);
  if (!seamEdges.length) return flags;
  const mids = seamEdges.map(([a, b]) => {
    const p = sourceCenter(a, shape, affine), q = sourceCenter(b, shape, affine);
    return [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (p[2] + q[2]) / 2];
  });
  const cell = reachMm, buckets = new Map<string, number[][]>();
  const key = (p: readonly number[]) => p.map((v) => Math.floor(v / cell)).join(',');
  for (const m of mids) (buckets.get(key(m)) ?? buckets.set(key(m), []).get(key(m))!).push(m);
  for (let i = 0; i < n; i++) {
    if (outline.hinge[i]) continue;
    const p = [outline.points[3 * i], outline.points[3 * i + 1], outline.points[3 * i + 2]], b = p.map((v) => Math.floor(v / cell));
    search: for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
      for (const m of buckets.get(`${b[0] + dx},${b[1] + dy},${b[2] + dz}`) ?? [])
        if (Math.hypot(m[0] - p[0], m[1] - p[1], m[2] - p[2]) <= reachMm) { flags[i] = 1; break search; }
  }
  return flags;
}

/** Runs of consecutive flagged points of a closed outline. */
export function runs(flags: Uint8Array) {
  const n = flags.length, out: number[][] = [];
  if (flags.every(Boolean)) return [[...Array(n).keys(), 0]];
  const start = flags.findIndex((f, i) => f > 0 && !flags[(i - 1 + n) % n]);
  if (start < 0) return out;
  for (let k = 0; k < n; k++) {
    const i = (start + k) % n;
    if (flags[i] && !flags[(i - 1 + n) % n]) out.push([]);
    if (flags[i]) out[out.length - 1].push(i);
  }
  return out.filter((r) => r.length > 1);
}

/** The assumed dura sheet is the inner table where the engine's dura lies within 3 mm,
 * so it has small gaps that read as holes once the bone is off: close loops under 40 mm.
 * A sheet held to the engine's dura cells keeps its holes (a sinus, the tumour): drawing them closed would show a membrane no tool meets. */
export function closeDuraGaps(surface: SourceSurface): SourceSurface {
  if (surface.heldByCells) return surface;
  const filled = fillSmallHoles(surface.positions, surface.normals, surface.triangles, 40);
  if (!filled.loops.length) return surface;
  const extend = <T extends Int32Array | Uint8Array | Float32Array>(values: T | undefined, pick: (loop: number[]) => number): T | undefined => {
    if (!values) return values;
    const out = new (values.constructor as {new (n: number): T})(values.length + filled.loops.length);
    out.set(values);
    filled.loops.forEach((loop, i) => (out[values.length + i] = pick(loop)));
    return out;
  };
  return {...surface, positions: filled.positions, normals: filled.normals, triangles: filled.triangles,
    cells: extend(surface.cells, (loop) => surface.cells[loop[0]])!, ownerCells: extend(surface.ownerCells, (loop) => surface.ownerCells[loop[0]])!,
    bodyCode: extend(surface.bodyCode, (loop) => surface.bodyCode![loop[0]]),
    bodyEdgeMm: extend(surface.bodyEdgeMm, (loop) => loop.reduce((sum, v) => sum + surface.bodyEdgeMm![v], 0) / loop.length)};
}

/** A surface's triangles with every vertex outside the working grid (`cells` −1), compacted, and the
 * surface without them (vertex arrays unchanged, so every per-vertex binding still indexes them). */
export function splitOutsideGrid(surface: SourceSurface) {
  const t = surface.triangles, kept: number[] = [], out: number[] = [];
  for (let i = 0; i < t.length; i += 3) {
    const outside = surface.cells[t[i]] < 0 && surface.cells[t[i + 1]] < 0 && surface.cells[t[i + 2]] < 0;
    (outside ? out : kept).push(t[i], t[i + 1], t[i + 2]);
  }
  if (!out.length) return {inside: surface, outside: null};
  const map = new Map<number, number>(), positions: number[] = [], normals: number[] = [];
  const triangles = Uint32Array.from(out, (v) => {
    let index = map.get(v);
    if (index === undefined) {
      map.set(v, (index = map.size));
      positions.push(surface.positions[3 * v], surface.positions[3 * v + 1], surface.positions[3 * v + 2]);
      normals.push(surface.normals[3 * v], surface.normals[3 * v + 1], surface.normals[3 * v + 2]);
    }
    return index;
  });
  return {inside: {...surface, triangles: Uint32Array.from(kept)},
    outside: {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles}};
}

/** Triangles grouped by the `size` mm cube their centroid falls in. */
export function tileTriangles(positions: Float32Array, triangles: Uint32Array, size: number) {
  const tiles = new Map<string, number[]>();
  for (let t = 0; t < triangles.length; t += 3) {
    const key = [0, 1, 2].map((a) => Math.floor((positions[3 * triangles[t] + a] + positions[3 * triangles[t + 1] + a] + positions[3 * triangles[t + 2] + a]) / (3 * size))).join(',');
    let list = tiles.get(key);
    if (!list) tiles.set(key, (list = []));
    list.push(triangles[t], triangles[t + 1], triangles[t + 2]);
  }
  return [...tiles.values()].map((list) => Uint32Array.from(list));
}
