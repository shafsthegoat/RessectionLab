/** The free bodies of the native world: every piece of tissue, bone or membrane that came away, drawn where the
 * engine has it.
 *
 * A body is the source cells it took with it and the sub-samples each still holds (`bodyCellsV1`), and a rigid pose
 * (`rigidBodies`). Its surface is built from those cells once, at rest in voxel coordinates, and again only when its
 * rows change. A frame changes one matrix per body. The place it left is the engine's own: the same tick publishes
 * those cells as empty (`materialBoundaryV1`).
 *
 * The surface has two kinds of face, as the head's cuts and the cavity wall have. Where the body ends at a cut it
 * follows the retained sub-samples (0.25 mm). Where the tissue itself ends, or the piece parted from its bed along
 * whole cells, the 1 mm labels are smoothed as `cavityTissue.ts` smooths them. The drawn body has the engine's volume
 * (through the level, then an even offset of its surface) and the engine's centre (through a shift), so that no body,
 * however small, is lost to the smoothing or drawn beside the place where the engine has it.
 *
 * Its colour is that of the samples it holds. The tissue it was cut from has no part in it. */
import * as THREE from 'three';
import type {NativeRows} from '../surgical-episode';
import type {CutFaceKind} from './sourceCutFace.ts';
import {TISSUE_CLASSES, TISSUE_PROBE_CELLS, TISSUE_SIGMA_CELLS, writeTissue, type WallTissue} from './cavityTissue.ts';
import {gaussianBlur, surfaceNets} from './liquidBody.ts';
import {bodyMatrix, nativeBodyCells, nativeBodyPoses, nativeRestCentre, type BodyCells, type Vec3} from './nativeWorld.ts';

export type BodyKind = CutFaceKind | 'brain';
/** The tissue a body was cut from, at rest. */
export interface BodySource {
  shape: readonly number[];
  affine: readonly (readonly number[])[];
  /** Source label per cell. */
  owner: Uint16Array;
  /** Exterior direction at the craniotomy (voxel units). */
  outward: readonly number[];
  kindOf(label: number): BodyKind | undefined;
  /** Class of a brain, tumour or vessel label (`wallTissueOf`). */
  tissueOf(label: number): WallTissue | null;
  /** The engine's density of a label (`labelDensitiesV1`), any unit. */
  densityOf?(label: number): number;
  /** Whether a source cell outside the body still holds all its material: the bed of a piece that parted from it. */
  whole?(cell: number): boolean;
}
export interface BodySurface {
  /** Rest voxel coordinates, unit normals out of the body. */
  positions: Float32Array; normals: Float32Array;
  /** Triangles of the tissue's own surface (`sheet`) and of its cut faces (`wall`). Brain is all `wall`. */
  sheet: Uint32Array; wall: Uint32Array;
  /** Per vertex, mm below the tissue's outer surface and the tissue's thickness there (`cutFaceFinish`). */
  depth: Float32Array; total: Float32Array;
  /** Of brain, per vertex: the tissues of the body's own samples there (`wallTissueAttributes`). */
  tint?: Float32Array; tissue?: Float32Array;
  /** Sub-samples the engine holds, and the drawn volume in the same unit. */
  samples: number; volume: number;
  /** Centre of the drawn volume, rest voxel coordinates. */
  centroid: Vec3;
}

const N = 4, PAD = 2, BLUR = Math.ceil(3 * TISSUE_SIGMA_CELLS), REACH = 4;
/** How far (class fraction) a vertex must be inside its tissue to be on a cut face: about 0.3 mm. */
const CUT_INSIDE = .15;
/** Sub-samples a cell of the body holds, from its mask. */
const bitsOf = (masks: Uint32Array, at: number) => {
  let n = 0;
  for (let w = 0; w < 2; w++) for (let v = masks[2 * at + w]; v; v &= v - 1) n++;
  return n;
};

/** Linear interpolation from cell centres to the four sub-sample centres of each cell but the outer `BLUR`. */
function refine(field: Float32Array, size: number[]) {
  for (let axis = 2; axis >= 0; axis--) {
    const next = size.slice(), before = size.slice(0, axis).reduce((a, b) => a * b, 1), after = size.slice(axis + 1).reduce((a, b) => a * b, 1);
    next[axis] = N * (size[axis] - 2 * BLUR);
    const out = new Float32Array(before * next[axis] * after);
    for (let s = 0; s < next[axis]; s++) {
      const x = BLUR + (s + .5) / N - .5, i = Math.floor(x), t = x - i;
      for (let b = 0; b < before; b++) {
        const from = (b * size[axis] + i) * after, to = (b * next[axis] + s) * after;
        for (let a = 0; a < after; a++) out[to + a] = (1 - t) * field[from + a] + t * field[from + after + a];
      }
    }
    field = out; size = next;
  }
  return field;
}

/** The level that `count` samples of the field exceed, between the last of them and the next value below. */
function levelOf(field: Float32Array, count: number) {
  const bins = new Uint32Array(65537);
  for (const v of field) if (v > 0) bins[Math.min(65536, Math.ceil(v * 65536))]++;
  let held = 0, at = 65536;
  for (; at > 1; at--) { held += bins[at]; if (held >= count) break; }
  let below = at - 1;
  while (below > 0 && !bins[below]) below--;
  return (at - 1 + below) / 2 / 65536;
}

export function bodySurface(body: BodyCells, source: BodySource): BodySurface {
  const {shape, owner, outward} = source, [nx, ny, nz] = shape, {cells, masks} = body;
  const ijk = (c: number) => [Math.floor(c / (ny * nz)), Math.floor(c / nz) % ny, c % nz];
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], row = new Map<number, number>();
  const kinds = new Map<BodyKind | undefined, number>();
  cells.forEach((c, i) => {
    row.set(c, i);
    ijk(c).forEach((v, a) => { lo[a] = Math.min(lo[a], v); hi[a] = Math.max(hi[a], v); });
    const kind = source.kindOf(owner[c]);
    kinds.set(kind, (kinds.get(kind) ?? 0) + bitsOf(masks, i));
  });
  const kind = kindOfBody(kinds), low = lo.map(v => v - PAD), dims = hi.map((v, a) => v + PAD + 1 - low[a]);
  const cellAt = (x: number, y: number, z: number) => x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
  const member = (c: number) => c >= 0 && (row.has(c) || source.kindOf(owner[c]) === kind);

  // The tissue on the cell grid, with and without the bed the piece parted from.
  const wide = dims.map(d => d + 2 * BLUR), tissueSize = wide[0] * wide[1] * wide[2], tissue = new Float32Array(tissueSize);
  let own = tissue;
  for (let x = 0, w = 0; x < wide[0]; x++) for (let y = 0; y < wide[1]; y++) for (let z = 0; z < wide[2]; z++, w++) {
    const c = cellAt(low[0] - BLUR + x, low[1] - BLUR + y, low[2] - BLUR + z);
    if (!member(c)) continue;
    tissue[w] = 1;
    if (own !== tissue) own[w] = 1;
    if (!row.has(c) && source.whole?.(c)) { if (own === tissue) own = tissue.slice(); own[w] = 0; }
  }
  gaussianBlur(tissue, wide, TISSUE_SIGMA_CELLS);
  if (own !== tissue) gaussianBlur(own, wide, TISSUE_SIGMA_CELLS);

  // The body on the sub-samples: 1 held, 0 cut away. A sample outside the tissue takes its nearest one's value, so
  // that the tissue's own surface, not the labels' steps, ends the body there.
  const size = dims.map(d => N * d) as [number, number, number], step = [size[1] * size[2], size[2], 1];
  const held = new Float32Array(size[0] * size[1] * size[2]).fill(-1);
  const middle = [0, 0, 0];
  let samples = 0;
  for (let x = 0; x < dims[0]; x++) for (let y = 0; y < dims[1]; y++) for (let z = 0; z < dims[2]; z++) {
    const c = cellAt(low[0] + x, low[1] + y, low[2] + z), at = row.get(c);
    if (at === undefined && (!member(c) || source.whole?.(c))) continue;
    for (let a = 0; a < N; a++) for (let b = 0; b < N; b++) for (let d = 0; d < N; d++) {
      const bit = (a * N + b) * N + d, on = at === undefined ? 0 : masks[2 * at + (bit >> 5)] >>> (bit & 31) & 1;
      held[((N * x + a) * size[1] + N * y + b) * size[2] + N * z + d] = on;
      samples += on;
      if (on) { middle[0] += N * x + a; middle[1] += N * y + b; middle[2] += N * z + d; }
    }
  }
  let front: number[] = [];
  for (let i = 0; i < held.length; i++) if (held[i] >= 0) front.push(i);
  for (let round = 0; round < REACH && front.length; round++) {
    const next: number[] = [];
    for (const i of front) for (let axis = 0; axis < 3; axis++) for (const sign of [-1, 1]) {
      const j = i + sign * step[axis], p = Math.floor(i / step[axis]) % size[axis] + sign;
      if (held[j] >= 0 || p < 0 || p >= size[axis]) continue;
      held[j] = held[i];
      next.push(j);
    }
    front = next;
  }
  for (let i = 0; i < held.length; i++) if (held[i] < 0) held[i] = 0;
  gaussianBlur(held, size, 1);
  const edge = refine(own, wide);
  for (let i = 0; i < held.length; i++) held[i] = Math.min(held[i], edge[i]);
  const level = levelOf(held, samples), mesh = surfaceNets({field: held, size, origin: [0, 0, 0]}, level, true);

  // The level gives the volume within a few percent. The rest is an even offset of the surface, below a quarter of a
  // sub-sample a step. A body of a few sub-samples cannot be resolved so: what remains there scales it about its centre.
  const p = mesh.pos, normals = mesh.normals!, count = p.length / 3;
  let now = enclosed(p, mesh.tri);
  for (let round = 0; round < 6 && Math.abs(now.volume - samples) > 1e-6 * samples; round++) {
    const step = Math.max(-.25, Math.min(.25, (samples - now.volume) / now.area));
    for (let i = 0; i < p.length; i++) p[i] += step * normals[i];
    now = enclosed(p, mesh.tri);
  }
  const scale = now.volume > 0 ? Math.cbrt(samples / now.volume) : 1;
  // Smoothed, a cell on a corner of a thin sheet lies up to 0.7 mm from its own middle.
  const mean = middle.map((v, a) => low[a] - .5 + (v / samples + .5) / N), positions = new Float32Array(p.length);
  for (let i = 0; i < p.length; i++) positions[i] = mean[i % 3] + scale * (p[i] - now.centre[i % 3]) / N;
  const drawn = enclosed(positions, mesh.tri, mean), surface = {positions, normals, samples, volume: drawn.volume * N ** 3, centroid: drawn.centre};

  /** Linear interpolation on the padded cell grid. `beyond` gives the cells outside it. */
  function sampleAt(field: Float32Array, x: number, y: number, z: number, beyond = (_x: number, _y: number, _z: number) => 0) {
    const i = Math.floor(x), j = Math.floor(y), k = Math.floor(z), fx = x - i, fy = y - j, fz = z - k;
    let sum = 0;
    for (let c = 0; c < 8; c++) {
      const a = i + (c >> 2), b = j + (c >> 1 & 1), d = k + (c & 1);
      const p = a - low[0] + BLUR, q = b - low[1] + BLUR, r = d - low[2] + BLUR;
      const value = p >= 0 && q >= 0 && r >= 0 && p < wide[0] && q < wide[1] && r < wide[2] ? field[(p * wide[1] + q) * wide[2] + r] : beyond(a, b, d);
      sum += (c >> 2 ? fx : 1 - fx) * (c >> 1 & 1 ? fy : 1 - fy) * (c & 1 ? fz : 1 - fz) * value;
    }
    return sum;
  }
  const share = (x: number, y: number, z: number) => sampleAt(tissue, x, y, z, (a, b, d) => member(cellAt(a, b, d)) ? 1 : 0);

  // Which faces are cuts, and how deep in the tissue each vertex is.
  const depth = new Float32Array(count), total = new Float32Array(count);
  if (kind === 'brain') return {...surface, sheet: new Uint32Array(), wall: Uint32Array.from(mesh.tri), depth, total, ...ownTissue()};
  /** The classes of the retained samples about each vertex, smoothed and read just inside the surface as on the cut
   * wall, and normalised among themselves. */
  function ownTissue() {
    const fields = new Map<number, Float32Array>();
    cells.forEach((c, i) => {
      const tissue = source.tissueOf(owner[c]), [x, y, z] = ijk(c).map((v, a) => v - low[a] + BLUR);
      if (!tissue) return;
      const at = TISSUE_CLASSES.indexOf(tissue);
      if (!fields.has(at)) fields.set(at, new Float32Array(tissueSize));
      fields.get(at)![(x * wide[1] + y) * wide[2] + z] = bitsOf(masks, i) / 64;
    });
    const tint = new Float32Array(3 * count), tissue = new Float32Array(4 * count), weights = new Float32Array(TISSUE_CLASSES.length);
    if (!fields.size) fields.set(TISSUE_CLASSES.indexOf('grey'), new Float32Array(0));
    if (fields.size > 1) for (const field of fields.values()) gaussianBlur(field, wide, TISSUE_SIGMA_CELLS);
    for (let v = 0; v < count; v++) {
      if (fields.size > 1) {
        const at = [0, 1, 2].map(a => positions[3 * v + a] - TISSUE_PROBE_CELLS * normals[3 * v + a]);
        let sum = 0;
        for (const [c, field] of fields) sum += weights[c] = sampleAt(field, at[0], at[1], at[2]);
        for (const c of fields.keys()) weights[c] /= sum;
      } else for (const c of fields.keys()) weights[c] = 1;
      writeTissue(weights, v, tint, tissue);
    }
    return {tint, tissue};
  }
  const spacing = Math.hypot(...source.affine.slice(0, 3).map(r => r[0])) || 1, length = Math.hypot(...outward) || 1, away = outward.map(v => v / length);
  // Distance (cells) from a vertex to where the tissue ends along `away` or against it.
  const run = (v: number, sign: number) => {
    let last = share(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]);
    if (last <= level) return 0;
    for (let s = .5; s < 40; s += .5) {
      const value = share(positions[3 * v] + sign * s * away[0], positions[3 * v + 1] + sign * s * away[1], positions[3 * v + 2] + sign * s * away[2]);
      if (value <= level) return s - .5 * (level - value) / (last - value);
      last = value;
    }
    return 40;
  };
  const cut = new Uint8Array(count);
  for (let v = 0; v < count; v++) {
    const up = run(v, 1), down = run(v, -1), out = normals[3 * v] * away[0] + normals[3 * v + 1] * away[1] + normals[3 * v + 2] * away[2];
    total[v] = Math.max(.01, spacing * (up + down));
    depth[v] = Math.min(.999 * total[v], Math.max(.001 * total[v], spacing * up));
    // The skin has one outer face. Its deep side is drawn as the layer it is.
    cut[v] = +(share(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]) > level + CUT_INSIDE || kind === 'scalp' && out < 0);
  }
  const sheet: number[] = [], wall: number[] = [];
  for (let t = 0; t < mesh.tri.length; t += 3) {
    const [a, b, c] = mesh.tri.slice(t, t + 3);
    (cut[a] + cut[b] + cut[c] > 1 ? wall : sheet).push(a, b, c);
  }
  return {...surface, sheet: Uint32Array.from(sheet), wall: Uint32Array.from(wall), depth, total};
}

/** Volume, area and centre of what a closed surface encloses (`near`: a point beside it, for precision). */
function enclosed(p: ArrayLike<number>, triangles: readonly number[], near: readonly number[] = [p[0], p[1], p[2]]) {
  const sum = [0, 0, 0];
  let volume = 0, area = 0;
  for (let t = 0; t < triangles.length; t += 3) {
    const i = 3 * triangles[t], j = 3 * triangles[t + 1], k = 3 * triangles[t + 2];
    const ax = p[i] - near[0], ay = p[i + 1] - near[1], az = p[i + 2] - near[2], bx = p[j] - near[0], by = p[j + 1] - near[1], bz = p[j + 2] - near[2];
    const cx = p[k] - near[0], cy = p[k + 1] - near[1], cz = p[k + 2] - near[2];
    const six = ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx);
    const ux = bx - ax, uy = by - ay, uz = bz - az, vx = cx - ax, vy = cy - ay, vz = cz - az;
    volume += six / 6;
    area += Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) / 2;
    sum[0] += six * (ax + bx + cx); sum[1] += six * (ay + by + cy); sum[2] += six * (az + bz + cz);
  }
  return {volume, area, centre: near.map((o, r) => o + sum[r] / (24 * volume)) as Vec3};
}

/** The tissue most of a body's samples are of: the engine frees one bond group at a time. */
function kindOfBody(kinds: ReadonlyMap<BodyKind | undefined, number>): BodyKind {
  let best: BodyKind = 'brain', most = 0;
  for (const [kind, count] of kinds) if (kind && count > most) { best = kind; most = count; }
  return best;
}

export interface FreeBody extends BodyCells {
  id: number;
  kind: BodyKind;
  /** The labels of its samples, the one most of them carry first. */
  labels: number[];
  /** Rest centre of mass, RAS mm. */
  centre: Vec3;
  /** Where the drawn volume has that centre, voxel at rest: its own centre, moved by what the densities move it. */
  mass: Vec3;
  /** The point of its drawn surface farthest from `mass`: voxel at rest, and its RAS mm from there. */
  end: {at: Vec3; arm: Vec3};
  surface: BodySurface;
  meshes: THREE.Mesh[];
}
const same = (a: ArrayLike<number>, b: ArrayLike<number>) => {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
};

function farthest({positions}: BodySurface, centroid: Vec3, affine: readonly (readonly number[])[]) {
  const at: Vec3 = [...centroid], arm: Vec3 = [0, 0, 0];
  for (let i = 0, reach = 0; i < positions.length; i += 3) {
    const [x, y, z] = affine.slice(0, 3).map(r => r[0] * (positions[i] - centroid[0]) + r[1] * (positions[i + 1] - centroid[1]) + r[2] * (positions[i + 2] - centroid[2]));
    const d = x * x + y * y + z * z;
    if (d > reach) { reach = d; for (let a = 0; a < 3; a++) at[a] = positions[i + a]; arm[0] = x; arm[1] = y; arm[2] = z; }
  }
  return {at, arm};
}

/** One drawn body per free body of the installed state. Poses are the state's own: nothing is extrapolated. */
export class FreeBodies {
  readonly drawn = new Map<number, FreeBody>();
  private rows?: NativeRows;
  private poses?: NativeRows;
  /** Of the last change of the bodies' cells: bodies built, and the time it took. */
  stats = {built: 0, buildMs: 0};
  /** Where each body is drawn (RAS mm, through its mesh's own matrix), for checks against the engine's pose: `at` the
   * drawn volume's centre of mass, `end` its farthest drawn point, which lay `arm` from that centre at rest. */
  placed() {
    const round = (v: number[]) => v.map(x => Math.round(x * 1e4) / 1e4);
    return [...this.drawn.values()].map(({id, kind, cells, surface, mass, end, meshes}) => {
      const now = (v: Vec3) => round(new THREE.Vector3(...v).applyMatrix4(meshes[0].matrix).toArray());
      return {id, kind, cells: cells.length, samples: surface.samples, drawn: Math.round(surface.volume), at: now(mass), end: now(end.at), arm: round(end.arm)};
    });
  }
  /** `source` is asked for only when a body has to be built. `make` returns its meshes in rest voxel coordinates,
   * placed in the frame that `source.affine` gives. */
  update(view: {bodyCellsV1?: NativeRows; rigidBodies?: NativeRows}, affine: readonly (readonly number[])[], source: () => BodySource,
    make: (body: Omit<FreeBody, 'meshes'>) => THREE.Mesh[], drop: (body: FreeBody) => void) {
    const rows = view.bodyCellsV1?.keys.length ? view.bodyCellsV1 : undefined;
    if (rows === this.rows && (view.rigidBodies === this.poses || !rows)) return;
    const poses = nativeBodyPoses(view.rigidBodies);
    if (rows) for (let i = 0; i < rows.keys.length; i++) if (!poses.has(rows.rows[3 * i])) throw Error(`free body ${rows.rows[3 * i]} came without its pose`);
    if (rows !== this.rows) {
      const started = performance.now(), bodies = nativeBodyCells(rows);
      for (const [id, body] of this.drawn) if (!bodies.has(id)) { this.drawn.delete(id); drop(body); }
      let from: BodySource | undefined, built = 0;
      for (const [id, body] of bodies) {
        const old = this.drawn.get(id);
        if (old && same(old.cells, body.cells) && same(old.masks, body.masks)) continue;
        from ??= source();
        const held = new Map<number, number>(), kinds = new Map<BodyKind | undefined, number>(), {owner, shape} = from;
        body.cells.forEach((c, i) => held.set(owner[c], (held.get(owner[c]) ?? 0) + bitsOf(body.masks, i)));
        for (const [label, count] of held) kinds.set(from.kindOf(label), (kinds.get(from.kindOf(label)) ?? 0) + count);
        const surface = bodySurface(body, from), densityOf = from.densityOf;
        const mean = nativeRestCentre(body, shape), balance = densityOf ? nativeRestCentre(body, shape, c => densityOf(owner[c])) : mean;
        const mass = surface.centroid.map((v, a) => v + balance[a] - mean[a]) as Vec3;
        const next = {...body, id, kind: kindOfBody(kinds), labels: [...held].sort((a, b) => b[1] - a[1]).map(([label]) => label),
          centre: affine.slice(0, 3).map(r => r[0] * balance[0] + r[1] * balance[1] + r[2] * balance[2] + r[3]) as Vec3, mass, surface, end: farthest(surface, mass, affine)};
        if (old) drop(old);
        this.drawn.set(id, {...next, meshes: make(next)});
        built++;
      }
      this.stats = {built, buildMs: performance.now() - started};
    }
    this.rows = rows; this.poses = view.rigidBodies;
    const frame = new THREE.Matrix4().set(...affine.flat() as Parameters<THREE.Matrix4['set']>);
    for (const body of this.drawn.values()) {
      const pose = poses.get(body.id)!;
      for (const mesh of body.meshes) {
        mesh.matrix.fromArray(bodyMatrix(pose, body.centre)).multiply(frame);
        mesh.matrixWorldNeedsUpdate = true;
      }
    }
  }
}
