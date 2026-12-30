/** The surface of one free body (`freeBodies.ts`): what of the scan it needs (`bodyJob`, on the page), and the surface
 * itself (`buildBody`, in a worker while a session runs). Nothing here knows the scene or a pose.
 *
 * The surface has two kinds of face, as the head's cuts and the cavity wall have. Where the body ends at a cut it
 * follows the retained sub-samples (0.25 mm). Where the tissue itself ends, or the piece parted from its bed along
 * whole cells, the 1 mm labels are smoothed as `cavityTissue.ts` smooths them. The drawn body has the engine's volume
 * (through the level, then an even offset of its surface) and the engine's centre (through a shift), so that no body,
 * however small, is lost to the smoothing or drawn beside the place where the engine has it.
 *
 * Its colour is that of the samples it holds. The tissue it was cut from has no part in it. */
import type {CutFaceKind} from './sourceCutFace.ts';
import {TISSUE_CLASSES, TISSUE_PROBE_CELLS, TISSUE_SIGMA_CELLS, writeTissue, type WallTissue} from './cavityTissue.ts';
import {gaussianBlur, surfaceNets} from './liquidBody.ts';
import type {BodyCells, Vec3} from './nativeWorld.ts';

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
  /** Whether a bone label is cancellous (`isMarrow`). */
  marrowOf?(label: number): boolean;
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
  /** Of bone, per vertex: 1 where the body's own nearest cell is cancellous in the model. */
  marrow?: Float32Array;
  /** Of brain, per vertex: the tissues of the body's own samples there (`wallTissueAttributes`). */
  tint?: Float32Array; tissue?: Float32Array;
  /** Sub-samples the engine holds, and the drawn volume in the same unit. */
  samples: number; volume: number;
  /** Centre of the drawn volume, rest voxel coordinates. */
  centroid: Vec3;
}

/** What `buildBody` needs, in the body's own box. Plain arrays, so that it can be sent. */
export interface BodyJob {
  kind: BodyKind;
  /** First cell of the box and its size, and how much farther `tissue` reaches on every side. */
  low: number[]; dims: number[]; span: number[];
  /** The scan around the body: `BED` its tissue, whole and left behind; `CUT` its tissue, cut or cut into; `OWN` its cells. */
  tissue: Uint8Array;
  /** Per cell of the body: its place in the box, the sub-samples it holds, and its class (`TISSUE_CLASSES`, 255 none; of a bone cell `MARROW` or none). */
  at: Int32Array; masks: Uint32Array; classes: Uint8Array;
  /** Unit exterior direction in voxels, and mm per voxel. */
  away: number[]; spacing: number;
}

const N = 4, PAD = 2, BLUR = Math.ceil(3 * TISSUE_SIGMA_CELLS), REACH = 4, BED = 1, CUT = 2, OWN = 3, MARROW = 254;
/** How far (class fraction) a vertex must be inside its tissue to be on a cut face: about 0.3 mm. */
const CUT_INSIDE = .15;
/** The deepest tissue measured from a face (cells). */
const DEEP = 20;
/** Sub-samples a cell of the body holds, from its mask. */
export const bitsOf = (masks: Uint32Array, at: number) => {
  let n = 0;
  for (let w = 0; w < 2; w++) for (let v = masks[2 * at + w]; v; v &= v - 1) n++;
  return n;
};
const product = (v: readonly number[]) => v[0] * v[1] * v[2];

export function bodyJob(body: BodyCells, source: BodySource): BodyJob {
  const {shape, owner, outward} = source, [nx, ny, nz] = shape, {cells, masks} = body, count = cells.length;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], ijk = new Int32Array(3 * count);
  const kinds = new Map<BodyKind | undefined, number>(), classes = new Uint8Array(count);
  for (let i = 0; i < count; i++) {
    const c = cells[i], label = owner[c], kind = source.kindOf(label), tissue = source.tissueOf(label);
    ijk[3 * i] = Math.floor(c / (ny * nz)); ijk[3 * i + 1] = Math.floor(c / nz) % ny; ijk[3 * i + 2] = c % nz;
    for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], ijk[3 * i + a]); hi[a] = Math.max(hi[a], ijk[3 * i + a]); }
    kinds.set(kind, (kinds.get(kind) ?? 0) + bitsOf(masks, i));
    classes[i] = tissue ? TISSUE_CLASSES.indexOf(tissue) : source.marrowOf?.(label) ? MARROW : 255;
  }
  const kind = kindOfBody(kinds), length = Math.hypot(...outward) || 1, away = outward.map(v => v / length);
  const low = lo.map(v => v - PAD), dims = hi.map((v, a) => v + PAD + 1 - low[a]);
  // Depths are read along `away`, through tissue that may go on past the body.
  const span = away.map(v => BLUR + (kind === 'brain' ? 0 : Math.ceil(Math.abs(v) * DEEP)));
  const wide = dims.map((d, a) => d + 2 * span[a]), tissue = new Uint8Array(product(wide)), same = new Uint8Array(65536);
  for (let x = 0; x < wide[0]; x++) for (let y = 0; y < wide[1]; y++) {
    const i = x + low[0] - span[0], j = y + low[1] - span[1], k = low[2] - span[2];
    if (i < 0 || j < 0 || i >= nx || j >= ny) continue;
    for (let z = Math.max(0, -k), end = Math.min(wide[2], nz - k); z < end; z++) {
      const c = (i * ny + j) * nz + k + z, label = owner[c], known = same[label] || (same[label] = source.kindOf(label) === kind ? 2 : 1);
      if (known === 2) tissue[(x * wide[1] + y) * wide[2] + z] = source.whole?.(c) ? BED : CUT;
    }
  }
  const at = new Int32Array(count);
  for (let i = 0; i < count; i++) {
    const [x, y, z] = [0, 1, 2].map(a => ijk[3 * i + a] - low[a]);
    at[i] = (x * dims[1] + y) * dims[2] + z;
    tissue[((x + span[0]) * wide[1] + y + span[1]) * wide[2] + z + span[2]] = OWN;
  }
  return {kind, low, dims, span, tissue, at, masks: masks.slice(), classes, away, spacing: Math.hypot(...source.affine.slice(0, 3).map(r => r[0])) || 1};
}

export const bodySurface = (body: BodyCells, source: BodySource) => buildBody(bodyJob(body, source));

/** The body on the sub-samples: 1 held, 0 cut away. A sample outside the tissue takes its nearest one's value, so that
 * the tissue's own surface, not the labels' steps, ends the body there. */
function occupancy({dims, span, tissue, at, masks}: BodyJob, size: readonly number[]) {
  const [sx, sy, sz] = size, plane = sy * sz, held = new Int8Array(sx * plane).fill(-1), middle = [0, 0, 0], wide = dims.map((d, a) => d + 2 * span[a]);
  for (let x = 0; x < dims[0]; x++) for (let y = 0; y < dims[1]; y++) for (let z = 0; z < dims[2]; z++)
    if (tissue[((x + span[0]) * wide[1] + y + span[1]) * wide[2] + z + span[2]] === CUT)
      for (let a = 0; a < N; a++) for (let b = 0; b < N; b++) { const from = (N * x + a) * plane + (N * y + b) * sz + N * z; held.fill(0, from, from + N); }
  let samples = 0;
  for (let i = 0; i < at.length; i++) {
    const c = at[i], x = Math.floor(c / (dims[1] * dims[2])), y = Math.floor(c / dims[2]) % dims[1], z = c % dims[2];
    for (let bit = 0; bit < 64; bit++) {
      const a = N * x + (bit >> 4), b = N * y + (bit >> 2 & 3), d = N * z + (bit & 3), on = masks[2 * i + (bit >> 5)] >>> (bit & 31) & 1;
      held[a * plane + b * sz + d] = on;
      if (on) { samples++; middle[0] += a; middle[1] += b; middle[2] += d; }
    }
  }
  // Outward from the samples beside an open one, a sample a round.
  let front: number[] = [];
  const open = (i: number, visit: (j: number) => void) => {
    const z = i % sz, y = Math.floor(i / sz) % sy;
    if (i >= plane && held[i - plane] < 0) visit(i - plane);
    if (i < held.length - plane && held[i + plane] < 0) visit(i + plane);
    if (y > 0 && held[i - sz] < 0) visit(i - sz);
    if (y < sy - 1 && held[i + sz] < 0) visit(i + sz);
    if (z > 0 && held[i - 1] < 0) visit(i - 1);
    if (z < sz - 1 && held[i + 1] < 0) visit(i + 1);
  };
  for (let i = 0; i < held.length; i++) if (held[i] >= 0 &&
    (held[i - 1] < 0 || held[i + 1] < 0 || held[i - sz] < 0 || held[i + sz] < 0 || held[i - plane] < 0 || held[i + plane] < 0)) front.push(i);
  for (let round = 0; round < REACH && front.length; round++) {
    const next: number[] = [];
    for (const i of front) open(i, j => { held[j] = held[i]; next.push(j); });
    front = next;
  }
  const field = new Float32Array(held.length);
  for (let i = 0; i < held.length; i++) if (held[i] > 0) field[i] = 1;
  return {field, samples, middle};
}

/** Linear interpolation from cell centres to the four sub-sample centres of each cell, `span` cells in from every side. */
function refine(field: Float32Array, size: number[], span: readonly number[]) {
  for (let axis = 2; axis >= 0; axis--) {
    const next = size.slice(), before = size.slice(0, axis).reduce((a, b) => a * b, 1), after = size.slice(axis + 1).reduce((a, b) => a * b, 1);
    next[axis] = N * (size[axis] - 2 * span[axis]);
    const out = new Float32Array(before * next[axis] * after);
    for (let s = 0; s < next[axis]; s++) {
      const x = span[axis] + (s + .5) / N - .5, i = Math.floor(x), t = x - i;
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
  for (let i = 0; i < field.length; i++) if (field[i] > 0) bins[Math.min(65536, Math.ceil(field[i] * 65536))]++;
  let held = 0, at = 65536;
  for (; at > 1; at--) { held += bins[at]; if (held >= count) break; }
  let below = at - 1;
  while (below > 0 && !bins[below]) below--;
  return (at - 1 + below) / 2 / 65536;
}

export function buildBody(job: BodyJob): BodySurface {
  const {kind, low, dims, span, away, spacing} = job, wide = dims.map((d, a) => d + 2 * span[a]);
  // The tissue on the cell grid, with and without the bed the piece parted from.
  const tissue = new Float32Array(job.tissue.length);
  let own = tissue;
  for (let i = 0; i < tissue.length; i++) {
    if (!job.tissue[i]) continue;
    if (job.tissue[i] === BED && own === tissue) own = tissue.slice();
    tissue[i] = 1;
    if (own !== tissue && job.tissue[i] !== BED) own[i] = 1;
  }
  gaussianBlur(tissue, wide, TISSUE_SIGMA_CELLS);
  if (own !== tissue) gaussianBlur(own, wide, TISSUE_SIGMA_CELLS);

  const size = dims.map(d => N * d) as [number, number, number], {field, samples, middle} = occupancy(job, size);
  gaussianBlur(field, size, 1);
  const edge = refine(own, wide, span);
  for (let i = 0; i < field.length; i++) if (edge[i] < field[i]) field[i] = edge[i];
  const level = levelOf(field, samples), mesh = surfaceNets({field, size, origin: [0, 0, 0]}, level, true);

  // The level gives the volume within a few percent. The rest is an even offset of the surface, below a quarter of a
  // sub-sample a step. A body of a few sub-samples cannot be resolved so: what remains there scales it about its centre.
  const p = mesh.pos, normals = mesh.normals!, count = p.length / 3;
  let now = enclosed(p, mesh.tri);
  for (let round = 0; round < 6 && Math.abs(now.volume - samples) > 1e-4 * samples; round++) {
    const step = Math.max(-.25, Math.min(.25, (samples - now.volume) / now.area));
    for (let i = 0; i < p.length; i++) p[i] += step * normals[i];
    now = enclosed(p, mesh.tri);
  }
  const scale = now.volume > 0 ? Math.cbrt(samples / now.volume) : 1;
  // Smoothed, a cell on a corner of a thin sheet lies up to 0.7 mm from its own middle.
  const mean = middle.map((v, a) => low[a] - .5 + (v / samples + .5) / N), positions = new Float32Array(p.length);
  for (let i = 0; i < p.length; i++) positions[i] = mean[i % 3] + scale * (p[i] - now.centre[i % 3]) / N;
  const drawn = enclosed(positions, mesh.tri, mean), surface = {positions, normals, samples, volume: drawn.volume * N ** 3, centroid: drawn.centre};

  /** Linear interpolation on the cell grid, nothing beyond it. */
  const [, wy, wz] = wide, ox = span[0] - low[0], oy = span[1] - low[1], oz = span[2] - low[2];
  const sampleAt = (values: Float32Array, px: number, py: number, pz: number) => {
    const x = px + ox, y = py + oy, z = pz + oz, i = Math.floor(x), j = Math.floor(y), k = Math.floor(z), fx = x - i, fy = y - j, fz = z - k;
    if (i < 0 || j < 0 || k < 0 || i >= wide[0] - 1 || j >= wy - 1 || k >= wz - 1) return 0;
    const q = (i * wy + j) * wz + k, r = q + wz, t = q + wy * wz, u = t + wz;
    return (1 - fx) * ((1 - fy) * ((1 - fz) * values[q] + fz * values[q + 1]) + fy * ((1 - fz) * values[r] + fz * values[r + 1])) +
      fx * ((1 - fy) * ((1 - fz) * values[t] + fz * values[t + 1]) + fy * ((1 - fz) * values[u] + fz * values[u + 1]));
  };
  const depth = new Float32Array(count), total = new Float32Array(count);
  if (kind === 'brain') return {...surface, sheet: new Uint32Array(), wall: Uint32Array.from(mesh.tri), depth, total, ...ownTissue(job, wide, positions, normals, sampleAt)};

  // Which faces are cuts, and how deep in the tissue each vertex is: the distance (cells) from it to where the tissue ends
  // along `away` and against it.
  const cut = new Uint8Array(count);
  for (let v = 0; v < count; v++) {
    const x = positions[3 * v], y = positions[3 * v + 1], z = positions[3 * v + 2], here = sampleAt(tissue, x, y, z);
    const run = (sign: number) => {
      if (here <= level) return 0;
      for (let s = .5, last = here; s < DEEP; s += .5) {
        const value = sampleAt(tissue, x + sign * s * away[0], y + sign * s * away[1], z + sign * s * away[2]);
        if (value <= level) return s - .5 * (level - value) / (last - value);
        last = value;
      }
      return DEEP;
    };
    const up = run(1), down = run(-1), out = normals[3 * v] * away[0] + normals[3 * v + 1] * away[1] + normals[3 * v + 2] * away[2];
    total[v] = Math.max(.01, spacing * (up + down));
    depth[v] = Math.min(.999 * total[v], Math.max(.001 * total[v], spacing * up));
    // The skin has one outer face. Its deep side is drawn as the layer it is.
    cut[v] = +(here > level + CUT_INSIDE || kind === 'scalp' && out < 0);
  }
  const sheet: number[] = [], wall: number[] = [], {tri} = mesh;
  for (let t = 0; t < tri.length; t += 3) (cut[tri[t]] + cut[tri[t + 1]] + cut[tri[t + 2]] > 1 ? wall : sheet).push(tri[t], tri[t + 1], tri[t + 2]);
  return {...surface, sheet: Uint32Array.from(sheet), wall: Uint32Array.from(wall), depth, total, ...(kind === 'bone' ? {marrow: ownMarrow(job, positions, normals)} : {})};
}

/** The body's own cell nearest a point just inside each vertex: cancellous or not. */
function ownMarrow({low, dims, at, masks, classes}: BodyJob, positions: Float32Array, normals: Float32Array) {
  const out = new Float32Array(positions.length / 3), cells = new Uint8Array(product(dims));
  if (!classes.includes(MARROW)) return out;
  for (let i = 0; i < at.length; i++) if (bitsOf(masks, i)) cells[at[i]] = classes[i] === MARROW ? 2 : 1;
  for (let v = 0; v < out.length; v++) {
    const q = [0, 1, 2].map(a => positions[3 * v + a] - .5 / N * normals[3 * v + a] - low[a]), c = q.map(Math.round);
    let best = Infinity;
    for (let x = c[0] - 1; x <= c[0] + 1; x++) for (let y = c[1] - 1; y <= c[1] + 1; y++) for (let z = c[2] - 1; z <= c[2] + 1; z++) {
      if (x < 0 || y < 0 || z < 0 || x >= dims[0] || y >= dims[1] || z >= dims[2]) continue;
      const held = cells[(x * dims[1] + y) * dims[2] + z], away = Math.hypot(q[0] - x, q[1] - y, q[2] - z);
      if (held && away < best) { best = away; out[v] = held - 1; }
    }
  }
  return out;
}

/** The classes of the retained samples about each vertex, smoothed and read just inside the surface as on the cut wall,
 * and normalised among themselves. */
function ownTissue({dims, span, at, masks, classes}: BodyJob, wide: number[], positions: Float32Array, normals: Float32Array,
  sampleAt: (values: Float32Array, x: number, y: number, z: number) => number) {
  const fields = new Map<number, Float32Array>(), held = new Map<number, number>(), count = positions.length / 3;
  for (let i = 0; i < at.length; i++) if (classes[i] < MARROW) {
    const c = at[i], x = Math.floor(c / (dims[1] * dims[2])), y = Math.floor(c / dims[2]) % dims[1], z = c % dims[2], bits = bitsOf(masks, i);
    held.set(classes[i], (held.get(classes[i]) ?? 0) + bits);
    if (!fields.has(classes[i])) fields.set(classes[i], new Float32Array(product(wide)));
    fields.get(classes[i])![((x + span[0]) * wide[1] + y + span[1]) * wide[2] + z + span[2]] = bits / 64;
  }
  const most = [...held].sort((a, b) => b[1] - a[1])[0]?.[0] ?? TISSUE_CLASSES.indexOf('grey'), several = fields.size > 1;
  const tint = new Float32Array(3 * count), tissue = new Float32Array(4 * count), weights = new Float32Array(TISSUE_CLASSES.length);
  if (several) for (const field of fields.values()) gaussianBlur(field, wide, TISSUE_SIGMA_CELLS);
  for (let v = 0; v < count; v++) {
    let sum = 0;
    if (several) for (const [c, field] of fields) sum += weights[c] = sampleAt(field, ...[0, 1, 2].map(a => positions[3 * v + a] - TISSUE_PROBE_CELLS * normals[3 * v + a]) as Vec3);
    if (sum > 0) for (const c of fields.keys()) weights[c] /= sum;
    else { weights.fill(0); weights[most] = 1; }
    writeTissue(weights, v, tint, tissue);
  }
  return {tint, tissue};
}

/** Volume, area and centre of what a closed surface encloses (`near`: a point beside it, for precision). */
function enclosed(p: ArrayLike<number>, triangles: ArrayLike<number>, near: readonly number[] = [p[0], p[1], p[2]]) {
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
export function kindOfBody(kinds: ReadonlyMap<BodyKind | undefined, number>): BodyKind {
  let best: BodyKind = 'brain', most = 0;
  for (const [kind, count] of kinds) if (kind && count > most) { best = kind; most = count; }
  return best;
}
