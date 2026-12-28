/** Cavity wall drawn from the engine's sub-cell removal field (`cusaV4.removalFieldV1`, display only).
 *
 * The engine removes and collides with sub-samples: each partly taken cell keeps an n³ bit mask (bit
 * k = (a·n + b)·n + c, set = tissue remaining, sub-sample centre at ijk + (a + ½)/n − ½), emptied cells
 * join `removed`, untouched cells are whole. This module draws the wall from that same occupancy:
 *
 * - the cavity indicator on the sub-sample lattice (step 1/n cell): removed cells (and the open space over
 *   the cut that the caller adds) are cavity, a partly taken cell by its mask, everything else tissue;
 * - its signed distance (exact per-axis squared Euclidean transform by Felzenszwalb–Huttenlocher, ±½
 *   lattice step at the faces as in the engine's `wall_surface`), clamped to ±`SDF_CLAMP` steps and
 *   smoothed with a Gaussian of σ = 1.0 step;
 * - surface nets at zero, with normals from the field gradient.
 *
 * Work is LOCAL: the lattice is split into chunks of `chunkCells`³ cells. A chunk is re-extracted only when
 * a cell within its halo changed (by mask words, removal or opening), and its output is computed on a padded
 * window so that every vertex it shares with a neighbour chunk is bit-identical: the wall has no cracks and
 * no visible chunk seams, and an unchanged chunk keeps its buffers. Positions are in voxel coordinates;
 * normals point out of the cavity (into retained tissue), like `cavitySurface`. */
import type {Shape3} from './coordinates';

/** Clamp of the signed distance (lattice steps): it only has to be exact near the zero level. */
export const SDF_CLAMP = 3;
/** Gaussian σ (lattice steps) of the signed distance. The engine's `wall_surface` uses 0.6, which leaves the
 * sub-sample terraces (0.25 mm) of the collision staircase lit as rows of facets under the coaxial lamp; 1.0
 * removes them with the wall still within half a sub-sample of the collision surface (measured below). */
export const SDF_SIGMA = 1.0;
/** Padding (lattice steps) of a chunk's window: exact distance up to the clamp plus the blur radius
 * and the surface-net ring: points within blur + 1 of the chunk need features within that + clamp). */
const HALO = 8;
/** Radius of the seven-tap kernel in `blur3`. */
const BLUR_RADIUS = 3;

export interface FieldCells {
  /** Lattice sub-samples per cell axis (`declaration.subSamplesPerAxis`). */
  n: number;
  /** Raster cells fully in the cavity (removed brain/vessel cells and the drawn opening over the cut). */
  cavity: ReadonlySet<number>;
  /** Raster cell → mask words of a partly taken cell (bit set = tissue remaining). */
  partial: ReadonlyMap<number, ArrayLike<number>>;
  /** Cells of open space over the cut (outside the brain) that may join the cavity, and the exterior
   * direction (voxel units): a sub-sample there is cavity when the first brain sub-sample below it along
   * −outward (within `OPENING_REACH` cells) is cavity. The mouth is then the sub-sample cross-section of
   * the cut carried straight out through the pia, not whole cells. */
  opening?: ReadonlySet<number>;
  /** Cavity cells the field itself emptied (sub-sample carving). Every other cavity cell was removed whole
   * (the legacy V4 law before the field was declared, or another instrument): its collision boundary is the
   * 1 mm cell box, which is drawn with the whole-cell display field instead (`WHOLE_CELL_SIGMA`). */
  emptied?: ReadonlySet<number>;
  outward?: readonly number[];
  brain?: (cell: number) => boolean;
}
/** How far (cells) below an opening sub-sample the cut is looked for. */
export const OPENING_REACH = 3.5;
/** Open space over the cut: cells up to `OPENING_CELLS` over a removed or partly taken brain cell along the
 * exterior direction, through non-tissue cells (subarachnoid space, sulcal CSF) up to `OPENING_PIA_DEPTH`
 * cells under the registered pia (deeper is a ventricle, not the mouth). At 1.5 cells and 0.5 cell the opening
 * stopped short of pia registered 1 to 3 mm over a sulcal gap above removed tumour, and pial patches over
 * wholly removed cells were drawn as pale capsules at the mouth. */
export const OPENING_CELLS = 3, OPENING_PIA_DEPTH = 2.5;
/** Whole-cell regions: the removed cells (and the open space over them) as cell occupancy blurred with this
 * σ (cells), the legacy wall's smoothing, so 1 mm cell boxes do not show as terraces. Where it applies the
 * drawn wall departs from the engine's cell-box collision surface by up to about half a cell (measured). */
export const WHOLE_CELL_SIGMA = 0.7;

export interface ChunkMesh {
  key: number;
  positions: Float32Array;
  normals: Float32Array;
  indices: Uint32Array;
  /** Distance-field window values at the chunk's own lattice points, for the clip texture. */
  values: Float32Array;
  low: [number, number, number];
  size: [number, number, number];
}

export interface FieldWallUpdate {
  /** Chunks whose mesh changed (re-extracted), and those that no longer have one. */
  changed: ChunkMesh[];
  removed: number[];
  timings: {diffMs: number; extractMs: number; chunks: number; cellsChanged: number};
}

function cellKey(state: FieldCells, cell: number): string | null {
  if (state.cavity.has(cell)) return state.emptied?.has(cell) ? 'e' : 'c';
  if (state.opening?.has(cell) && !state.partial.has(cell)) return 'o';
  const words = state.partial.get(cell);
  return words ? Array.prototype.join.call(words, ',') : null;
}

/** Squared 1-D distance transform (Felzenszwalb & Huttenlocher) of f over a strided line, in place. */
function dt1(f: Float32Array, base: number, stride: number, n: number, line: Float32Array, out: Float32Array, v: Int32Array, z: Float32Array) {
  for (let i = 0; i < n; i++) line[i] = f[base + i * stride];
  let k = 0;
  v[0] = 0; z[0] = -Infinity; z[1] = Infinity;
  for (let q = 1; q < n; q++) {
    if (line[q] === Infinity) continue;
    if (line[v[0]] === Infinity) { v[0] = q; k = 0; z[0] = -Infinity; z[1] = Infinity; continue; }
    let s: number;
    for (;;) {
      const p = v[k];
      s = ((line[q] + q * q) - (line[p] + p * p)) / (2 * (q - p));
      if (s <= z[k] && k > 0) { k--; continue; }
      break;
    }
    if (s <= z[k]) { v[0] = q; k = 0; z[0] = -Infinity; z[1] = Infinity; continue; }
    k++; v[k] = q; z[k] = s; z[k + 1] = Infinity;
  }
  if (line[v[0]] === Infinity) { for (let q = 0; q < n; q++) out[q] = Infinity; }
  else {
    k = 0;
    for (let q = 0; q < n; q++) {
      while (z[k + 1] < q) k++;
      const d = q - v[k];
      out[q] = d * d + line[v[k]];
    }
  }
  for (let i = 0; i < n; i++) f[base + i * stride] = out[i];
}

/** Squared Euclidean distance (lattice steps²) from each point to the nearest point where `feature` is set. */
export function squaredDistance(feature: Uint8Array, size: [number, number, number]) {
  const [sx, sy, sz] = size, f = new Float32Array(feature.length);
  for (let i = 0; i < f.length; i++) f[i] = feature[i] ? 0 : Infinity;
  const m = Math.max(sx, sy, sz), line = new Float32Array(m), out = new Float32Array(m), v = new Int32Array(m), z = new Float32Array(m + 1);
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) dt1(f, (x * sy + y) * sz, 1, sz, line, out, v, z);
  for (let x = 0; x < sx; x++) for (let k = 0; k < sz; k++) dt1(f, x * sy * sz + k, sz, sy, line, out, v, z);
  for (let y = 0; y < sy; y++) for (let k = 0; k < sz; k++) dt1(f, y * sz + k, sy * sz, sx, line, out, v, z);
  return f;
}

const KERNEL = (() => {
  const k = new Float32Array(2 * BLUR_RADIUS + 1);
  let sum = 0;
  for (let i = -BLUR_RADIUS; i <= BLUR_RADIUS; i++) sum += k[i + BLUR_RADIUS] = Math.exp(-(i * i) / (2 * SDF_SIGMA * SDF_SIGMA));
  for (let i = 0; i < k.length; i++) k[i] /= sum;
  return k;
})();

function blur3(values: Float32Array, size: [number, number, number]) {
  const [sx, sy, sz] = size, strides = [sy * sz, sz, 1];
  const line = new Float32Array(Math.max(sx, sy, sz) + 2 * BLUR_RADIUS);
  const [k0, k1, k2, k3, k4, k5, k6] = KERNEL;
  for (let axis = 0; axis < 3; axis++) {
    const n = size[axis], stride = strides[axis], others = [0, 1, 2].filter(a => a !== axis);
    for (let u = 0; u < size[others[0]]; u++) for (let w = 0; w < size[others[1]]; w++) {
      const base = u * strides[others[0]] + w * strides[others[1]];
      // Extend each line at its endpoints once. Interior and edge points can then use the same seven taps.
      for (let i = 0; i < n; i++) line[i + BLUR_RADIUS] = values[base + i * stride];
      line.fill(line[BLUR_RADIUS], 0, BLUR_RADIUS);
      line.fill(line[BLUR_RADIUS + n - 1], BLUR_RADIUS + n, 2 * BLUR_RADIUS + n);
      for (let i = 0; i < n; i++) {
        values[base + i * stride] = 0 + k0 * line[i] + k1 * line[i + 1] + k2 * line[i + 2]
          + k3 * line[i + 3] + k4 * line[i + 4] + k5 * line[i + 5] + k6 * line[i + 6];
      }
    }
  }
}

/** Smoothed signed distance (lattice steps, positive in the cavity) on the lattice box [low, low + size). */
/** Whether the last `fieldWindow` call found any cavity sub-sample in its window. */
export let lastWindowAny = false;
/** `always`: return the field even with no cavity (no null); `blend`: apply the whole-cell blend (on the window
 * inset by HALO − 1). */
export function fieldWindow(state: FieldCells, shape: Shape3, low: readonly number[], size: [number, number, number], always = false, blend = true) {
  const n = state.n, [nx, ny, nz] = shape, [sx, sy, sz] = size;
  const cavity = new Uint8Array(sx * sy * sz);
  let any = 0;
  // Fill by cells overlapping the window.
  const c0 = low.map(l => Math.floor(l / n)), c1 = low.map((l, a) => Math.floor((l + size[a] - 1) / n));
  for (let cx = Math.max(0, c0[0]); cx <= Math.min(nx - 1, c1[0]); cx++)
    for (let cy = Math.max(0, c0[1]); cy <= Math.min(ny - 1, c1[1]); cy++)
      for (let cz = Math.max(0, c0[2]); cz <= Math.min(nz - 1, c1[2]); cz++) {
        const cell = (cx * ny + cy) * nz + cz;
        const whole = state.cavity.has(cell), words = whole ? undefined : state.partial.get(cell);
        if (!whole && !words) continue;
        for (let a = 0; a < n; a++) {
          const x = cx * n + a - low[0];
          if (x < 0 || x >= sx) continue;
          for (let b = 0; b < n; b++) {
            const y = cy * n + b - low[1];
            if (y < 0 || y >= sy) continue;
            for (let c = 0; c < n; c++) {
              const z = cz * n + c - low[2];
              if (z < 0 || z >= sz) continue;
              let open = whole;
              if (words) { const k = (a * n + b) * n + c; open = ((words[k >>> 5] >>> (k & 31)) & 1) === 0; }
              if (open) { cavity[(x * sy + y) * sz + z] = 1; any++; }
            }
          }
        }
      }
  if (state.opening?.size && state.outward && state.brain) {
    // Opening sub-samples: march down along −outward (half a sub-sample per step) to the first brain sub-sample.
    const o = state.outward, len = Math.hypot(o[0], o[1], o[2]) || 1, du = o.map(v => -v / len / 2);
    const steps = Math.ceil(OPENING_REACH * n * 2);
    const dx = new Float64Array(steps), dy = new Float64Array(steps), dz = new Float64Array(steps);
    for (let t = 0; t < steps; t++) {
      dx[t] = (t + 1) * du[0]; dy[t] = (t + 1) * du[1]; dz[t] = (t + 1) * du[2];
    }
    const isOpen = (lx: number, ly: number, lz: number) => {
      const x = Math.floor(lx / n), y = Math.floor(ly / n), z = Math.floor(lz / n);
      if (x < 0 || x >= nx || y < 0 || y >= ny || z < 0 || z >= nz) return null;
      const cell = (x * ny + y) * nz + z;
      if (state.cavity.has(cell)) return state.brain!(cell) ? true : null;
      const words = state.partial.get(cell);
      if (words) { const k = ((lx - x * n) * n + ly - y * n) * n + lz - z * n; return ((words[k >>> 5] >>> (k & 31)) & 1) === 0; }
      return state.brain!(cell) ? false : null;
    };
    for (const cell of state.opening) {
      const cx = Math.floor(cell / (ny * nz)), cy = Math.floor(cell / nz) % ny, cz = cell % nz;
      if (cx < c0[0] || cx > c1[0] || cy < c0[1] || cy > c1[1] || cz < c0[2] || cz > c1[2]) continue;
      if (state.cavity.has(cell) || state.partial.has(cell)) continue;
      const lx = cx * n, ly = cy * n, lz = cz * n;
      const x0 = Math.max(lx, low[0]), x1 = Math.min(lx + n, low[0] + sx);
      const y0 = Math.max(ly, low[1]), y1 = Math.min(ly + n, low[1] + sy);
      const z0 = Math.max(lz, low[2]), z1 = Math.min(lz + n, low[2] + sz);
      for (let x = x0; x < x1; x++) for (let y = y0; y < y1; y++) for (let z = z0; z < z1; z++) {
        for (let t = 0; t < steps; t++) {
          const hit = isOpen(Math.round(x + dx[t]), Math.round(y + dy[t]), Math.round(z + dz[t]));
          if (hit === null) continue;
          if (hit) { cavity[((x - low[0]) * sy + y - low[1]) * sz + z - low[2]] = 1; any++; }
          break;
        }
      }
    }
  }
  lastWindowAny = any > 0;
  if (!any) {
    // No sub-sample cavity here, but the whole-cell display field of a cavity just outside may still cross.
    const phi = new Float32Array(sx * sy * sz).fill(-SDF_CLAMP);
    if (!blend) return phi;
    wholeCellBlend(state, shape, low, size, phi, HALO - 1);
    if (always) return phi;
    for (let i = 0; i < phi.length; i++) if (phi[i] > 0) return phi;
    return null;
  }
  // Work only on the cavity's bounding box grown by 2·clamp: beyond it φ is the clamp exactly.
  const lo = [sx, sy, sz], hi = [-1, -1, -1];
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) if (cavity[(x * sy + y) * sz + z]) {
    if (x < lo[0]) lo[0] = x; if (x > hi[0]) hi[0] = x; if (y < lo[1]) lo[1] = y; if (y > hi[1]) hi[1] = y; if (z < lo[2]) lo[2] = z; if (z > hi[2]) hi[2] = z;
  }
  const grow = 2 * SDF_CLAMP;
  const b0 = lo.map(v => Math.max(0, v - grow)), b1 = hi.map((v, a) => Math.min(size[a], v + grow + 1));
  const box = [0, 1, 2].map(a => b1[a] - b0[a]) as [number, number, number];
  const [bx, by, bz] = box, inner = new Uint8Array(bx * by * bz), solid = new Uint8Array(inner.length);
  for (let x = 0; x < bx; x++) for (let y = 0; y < by; y++) {
    const src = ((x + b0[0]) * sy + y + b0[1]) * sz + b0[2], dst = (x * by + y) * bz;
    for (let z = 0; z < bz; z++) { const c = cavity[src + z]; inner[dst + z] = c; solid[dst + z] = c ? 0 : 1; }
  }
  const toSolid = squaredDistance(solid, box), toCavity = squaredDistance(inner, box);
  const local = new Float32Array(inner.length);
  for (let i = 0; i < local.length; i++) {
    const d = inner[i] ? Math.sqrt(toSolid[i]) - .5 : .5 - Math.sqrt(toCavity[i]);
    local[i] = Math.max(-SDF_CLAMP, Math.min(SDF_CLAMP, d));
  }
  blur3(local, box);
  const phi = new Float32Array(sx * sy * sz).fill(-SDF_CLAMP);
  for (let x = 0; x < bx; x++) for (let y = 0; y < by; y++) {
    const dst = ((x + b0[0]) * sy + y + b0[1]) * sz + b0[2], src = (x * by + y) * bz;
    for (let z = 0; z < bz; z++) phi[dst + z] = local[src + z];
  }
  if (blend) wholeCellBlend(state, shape, low, size, phi, HALO - 1);
  return phi;
}

/** Blend the whole-cell display field into φ near cavity cells removed whole (see `emptied`). */
function wholeCellBlend(state: FieldCells, shape: Shape3, windowLow: readonly number[], windowSize: [number, number, number], phi: Float32Array, inset = 0) {
  // Only the window's inner box (inset points from each face: the chunk and its surface-net ring) is used.
  const low = windowLow.map(v => v + inset), size = windowSize.map(v => v - 2 * inset) as [number, number, number];
  const n = state.n, [nx, ny, nz] = shape, r = Math.ceil(3 * WHOLE_CELL_SIGMA) + 1;
  const c0 = low.map((l, a) => Math.max(0, Math.floor(l / n) - r)), c1 = low.map((l, a) => Math.min(shape[a] - 1, Math.floor((l + size[a] - 1) / n) + r));
  const cs = [0, 1, 2].map(a => c1[a] - c0[a] + 1) as [number, number, number];
  const occ = new Float32Array(cs[0] * cs[1] * cs[2]), whole = new Float32Array(occ.length);
  let anyWhole = false;
  for (let x = 0; x < cs[0]; x++) for (let y = 0; y < cs[1]; y++) for (let z = 0; z < cs[2]; z++) {
    const cell = ((x + c0[0]) * ny + y + c0[1]) * nz + z + c0[2], i = (x * cs[1] + y) * cs[2] + z;
    if (state.cavity.has(cell)) { occ[i] = 1; if (!state.emptied?.has(cell)) { whole[i] = 1; anyWhole = true; } }
    else if (state.opening?.has(cell)) occ[i] = 1;
    else {
      const words = state.partial.get(cell);
      if (words) { let open = 0; for (let k = 0; k < n * n * n; k++) if (((words[k >>> 5] >>> (k & 31)) & 1) === 0) open++; occ[i] = open / (n * n * n); }
    }
  }
  if (!anyWhole) return;
  void nx;
  cellBlur(occ, cs, WHOLE_CELL_SIGMA); cellBlur(whole, cs, WHOLE_CELL_SIGMA);
  // Slope of a blurred unit step at its half level: 1 / (σ√(2π)) per cell; φ in lattice steps.
  const slope = 1 / (WHOLE_CELL_SIGMA * Math.sqrt(2 * Math.PI)) / n;
  const W = upsample(whole, cs, c0, low, size, n), O = upsample(occ, cs, c0, low, size, n);
  const [sx, sy, sz] = size, [, wy, wz] = windowSize;
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
    const i = (x * sy + y) * sz + z, w = Math.min(1, 2 * W[i]);
    if (w <= 0) continue;
    const coarse = Math.max(-SDF_CLAMP, Math.min(SDF_CLAMP, (O[i] - .5) / slope));
    const j = ((x + inset) * wy + y + inset) * wz + z + inset;
    phi[j] = (1 - w) * phi[j] + w * coarse;
  }
}

/** Trilinear values of a cell-centred field (box at cell `c0`, size `cs`) at the lattice points of a window,
 * one axis at a time (lattice point L sits at cell coordinate (L + ½)/n − ½). */
function upsample(f: Float32Array, cs: [number, number, number], c0: readonly number[], low: readonly number[], size: [number, number, number], n: number) {
  let src = f, dims = [...cs];
  for (let axis = 0; axis < 3; axis++) {
    const m = size[axis], out = [...dims]; out[axis] = m;
    const dst = new Float32Array(out[0] * out[1] * out[2]);
    const i0 = new Int32Array(m), t = new Float32Array(m);
    for (let L = 0; L < m; L++) {
      const u = Math.max(0, Math.min(dims[axis] - 1.0001, (low[axis] + L + .5) / n - .5 - c0[axis]));
      i0[L] = Math.floor(u); t[L] = u - i0[L];
    }
    const sIn = [dims[1] * dims[2], dims[2], 1], sOut = [out[1] * out[2], out[2], 1];
    const others = [0, 1, 2].filter(a => a !== axis);
    for (let u = 0; u < out[others[0]]; u++) for (let v = 0; v < out[others[1]]; v++) {
      const bi = u * sIn[others[0]] + v * sIn[others[1]], bo = u * sOut[others[0]] + v * sOut[others[1]];
      for (let L = 0; L < m; L++) {
        const a = src[bi + i0[L] * sIn[axis]], b = src[bi + (i0[L] + 1) * sIn[axis]];
        dst[bo + L * sOut[axis]] = a + t[L] * (b - a);
      }
    }
    src = dst; dims = out;
  }
  return src;
}

function cellBlur(values: Float32Array, size: [number, number, number], sigma: number) {
  const radius = Math.ceil(3 * sigma), kernel: number[] = [];
  let sum = 0;
  for (let i = -radius; i <= radius; i++) { const v = Math.exp(-(i * i) / (2 * sigma * sigma)); kernel.push(v); sum += v; }
  const [sx, sy, sz] = size, strides = [sy * sz, sz, 1], line = new Float32Array(Math.max(sx, sy, sz));
  for (let axis = 0; axis < 3; axis++) {
    const m = size[axis], stride = strides[axis], others = [0, 1, 2].filter(a => a !== axis);
    for (let u = 0; u < size[others[0]]; u++) for (let w = 0; w < size[others[1]]; w++) {
      const base = u * strides[others[0]] + w * strides[others[1]];
      for (let i = 0; i < m; i++) line[i] = values[base + i * stride];
      for (let i = 0; i < m; i++) {
        let acc = 0;
        for (let k = -radius; k <= radius; k++) { const j = i + k; if (j >= 0 && j < m) acc += kernel[k + radius] * line[j]; }
        values[base + i * stride] = acc / sum;
      }
    }
  }
}

/** Every `stride`-th lattice point of a window whose low corner is a multiple of `stride` (so chunks agree). */
export function strideWindow(phi: Float32Array, size: [number, number, number], stride: number) {
  const out = size.map(v => Math.ceil(v / stride)) as [number, number, number], values = new Float32Array(out[0] * out[1] * out[2]);
  for (let x = 0; x < out[0]; x++) for (let y = 0; y < out[1]; y++) for (let z = 0; z < out[2]; z++)
    values[(x * out[1] + y) * out[2] + z] = phi[((stride * x) * size[1] + stride * y) * size[2] + stride * z];
  return {values, size: out};
}

const CORNERS = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]];
const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];

/** Surface nets on the zero level of `phi` (window at lattice `low`), owning the lattice edges whose base
 * lies in [own0, own1). Vertices in voxel coordinates. */
export function fieldNets(phi: Float32Array, low: readonly number[], size: [number, number, number], own0: readonly number[], own1: readonly number[], n: number,
  stride = 1) {
  const [sx, sy, sz] = size, yz = sy * sz;
  const at = (x: number, y: number, z: number) => phi[x * yz + y * sz + z];
  // Cubes whose base is in [own0 − 1, own1) (window coordinates).
  const b0 = own0.map((v, a) => v - 1 - low[a]), b1 = own1.map((v, a) => v - low[a]);
  const cx = b1[0] - b0[0], cy = b1[1] - b0[1], cz = b1[2] - b0[2];
  const faceStride = cy * cz, vertexOf = new Int32Array(cx * faceStride).fill(-1);
  const positions: number[] = [], normals: number[] = [];
  const activeFaces: number[] = [];
  // Lattice point L (in units of `stride` sub-samples) sits at voxel (stride·L + ½)/n − ½.
  const scale = stride / n, offset = .5 / n - .5;
  const v = new Float64Array(8);
  const above = new Uint8Array(phi.length);
  for (let i = 0; i < phi.length; i++) above[i] = phi[i] > 0 ? 1 : 0;
  for (let x = b0[0]; x < b1[0]; x++) for (let y = b0[1]; y < b1[1]; y++) for (let z = b0[2]; z < b1[2]; z++) {
    const o = x * yz + y * sz + z;
    const sum = above[o] + above[o + 1] + above[o + sz] + above[o + sz + 1] + above[o + yz] + above[o + yz + 1] + above[o + yz + sz] + above[o + yz + sz + 1];
    if (sum === 0 || sum === 8) continue;
    for (let c = 0; c < 8; c++) v[c] = at(x + CORNERS[c][0], y + CORNERS[c][1], z + CORNERS[c][2]);
    let px = 0, py = 0, pz = 0, count = 0;
    for (const [a, b] of EDGES) {
      if ((v[a] > 0) === (v[b] > 0)) continue;
      const t = v[a] / (v[a] - v[b]);
      px += CORNERS[a][0] + t * (CORNERS[b][0] - CORNERS[a][0]);
      py += CORNERS[a][1] + t * (CORNERS[b][1] - CORNERS[a][1]);
      pz += CORNERS[a][2] + t * (CORNERS[b][2] - CORNERS[a][2]);
      count++;
    }
    // ∇φ points into the cavity; the normal points out of it (into tissue).
    const gx = (v[1] + v[3] + v[5] + v[7]) - (v[0] + v[2] + v[4] + v[6]);
    const gy = (v[2] + v[3] + v[6] + v[7]) - (v[0] + v[1] + v[4] + v[5]);
    const gz = (v[4] + v[5] + v[6] + v[7]) - (v[0] + v[1] + v[2] + v[3]);
    const len = Math.hypot(gx, gy, gz) || 1;
    const vertex = ((x - b0[0]) * cy + y - b0[1]) * cz + z - b0[2];
    vertexOf[vertex] = positions.length / 3;
    positions.push((low[0] + x + px / count) * scale + offset, (low[1] + y + py / count) * scale + offset, (low[2] + z + pz / count) * scale + offset);
    normals.push(-gx / len, -gy / len, -gz / len);
    // A sign-changing edge starts at a sign-changing cube. Record the owned edges in scan order,
    // then emit their faces after the surrounding cubes have all acquired vertices.
    if (x > b0[0] && y > b0[1] && z > b0[2]) {
      const here = above[o];
      const edges = (here ^ above[o + yz]) | ((here ^ above[o + sz]) << 1) | ((here ^ above[o + 1]) << 2);
      if (edges) activeFaces.push(vertex, edges | (here << 3));
    }
  }
  const indices: number[] = [];
  const quad = (a: number, b: number, c: number, d: number, flip: boolean) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    // Split along the shorter diagonal (fewer slivers on curved walls).
    const d02 = dist2(positions, a, c), d13 = dist2(positions, b, d);
    if (d02 <= d13) { if (flip) indices.push(a, c, b, a, d, c); else indices.push(a, b, c, a, c, d); }
    else if (flip) indices.push(a, d, b, b, d, c); else indices.push(a, b, d, b, c, d);
  };
  for (let i = 0; i < activeFaces.length; i += 2) {
    const v = activeFaces[i], edges = activeFaces[i + 1], flip = (edges & 8) !== 0;
    if (edges & 1) quad(vertexOf[v - cz - 1], vertexOf[v - 1], vertexOf[v], vertexOf[v - cz], flip);
    if (edges & 2) quad(vertexOf[v - faceStride - 1], vertexOf[v - faceStride], vertexOf[v], vertexOf[v - 1], flip);
    if (edges & 4) quad(vertexOf[v - faceStride - cz], vertexOf[v - cz], vertexOf[v], vertexOf[v - faceStride], flip);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), indices: Uint32Array.from(indices)};
}
function dist2(p: number[], a: number, b: number) {
  const dx = p[3 * a] - p[3 * b], dy = p[3 * a + 1] - p[3 * b + 1], dz = p[3 * a + 2] - p[3 * b + 2];
  return dx * dx + dy * dy + dz * dz;
}

/** Largest narrow-band window (lattice points) worth computing as one box; beyond it the dirty chunks are
 * re-extracted whole. */
const NARROW_MAX_POINTS = 96 ** 3;
/** Reach (lattice steps) of the whole-cell blend from a changed cell: the cell blur (3σ, 3 cells) and the
 * trilinear upsampling (1 cell). */
const WHOLE_REACH_CELLS = Math.ceil(3 * WHOLE_CELL_SIGMA) + 1;

/** Copy the box [a0, a1) between two lattice boxes (low/size each). */
function copyBox(src: Float32Array, sLow: readonly number[], sSize: readonly number[], dst: Float32Array, dLow: readonly number[], dSize: readonly number[]) {
  const a0 = [0, 1, 2].map(a => Math.max(sLow[a], dLow[a])), a1 = [0, 1, 2].map(a => Math.min(sLow[a] + sSize[a], dLow[a] + dSize[a]));
  if (a0.some((v, a) => v >= a1[a])) return false;
  for (let x = a0[0]; x < a1[0]; x++) for (let y = a0[1]; y < a1[1]; y++) {
    const s = ((x - sLow[0]) * sSize[1] + y - sLow[1]) * sSize[2] + a0[2] - sLow[2], d = ((x - dLow[0]) * dSize[1] + y - dLow[1]) * dSize[2] + a0[2] - dLow[2];
    dst.set(src.subarray(s, s + a1[2] - a0[2]), d);
  }
  return true;
}
const overlaps = (lo: readonly number[], hi: readonly number[], low: readonly number[], size: readonly number[]) =>
  [0, 1, 2].every(a => low[a] < hi[a] && low[a] + size[a] > lo[a]);

/** The chunked wall: keeps the last cell state and each chunk's mesh, re-extracting only what changed.
 *
 * NARROW BAND: each live chunk keeps, on its surface-net region (its own lattice points plus one ring), the
 * smoothed signed distance before the whole-cell blend (`pre`) and after it (`phi`). A step that changes a few
 * cells recomputes `pre` only on the box those cells influence (the clamped distance and its blur reach 7
 * lattice steps; the opening over the cut reaches `OPENING_REACH` cells further along the exterior direction),
 * on one window around that box, and writes it into the resident fields it overlaps. Chunks within the
 * whole-cell blend's reach (4 cells) are re-blended from their resident `pre` (cheap: cell level), and a chunk
 * is re-meshed only when its `phi` changed. Every value is the one a full window gives (the same exact distance
 * transform, blur and blend, at least the reach from any window face), so the mesh equals a full rebuild's. */
export class RemovalFieldWall {
  readonly shape: Shape3;
  readonly n: number;
  readonly chunkCells: number;
  private readonly grid: [number, number, number];
  private keys = new Map<number, string>();
  readonly chunks = new Map<number, ChunkMesh>();
  /** Chunk key → resident fields on the chunk's surface-net region [own0 − 1, own1 + 1). */
  private readonly resident = new Map<number, {pre: Float32Array; phi: Float32Array}>();
  /** Surface-net lattice in sub-samples (1: every sub-sample; 2: every other, a quarter of the triangles). */
  readonly stride: number;
  /** Narrow-band updates (false: every dirty chunk is re-extracted whole, the reference behaviour). */
  narrow = true;
  /** Last update's narrow-band measurements (band lattice points, chunks re-blended and re-meshed). */
  bandStats: {points: number; blended: number; meshed: number; bandMs: number} | null = null;
  constructor(shape: Shape3, n: number, chunkCells = 8, stride = 1) {
    this.shape = shape; this.n = n; this.chunkCells = chunkCells; this.stride = stride;
    if (HALO % stride || (chunkCells * n) % stride) throw Error('stride must divide the halo and the chunk lattice');
    this.grid = shape.map(s => Math.ceil(s / chunkCells)) as [number, number, number];
  }
  /** Chunks whose window can see `cell` (its halo reaches HALO lattice steps beyond the chunk). */
  private chunksOf(cell: number, out: Set<number>, state: FieldCells) {
    const [nx, ny, nz] = this.shape, c = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
    // The halo and the opening march read cells 3 beyond a chunk; the whole-cell blur (3σ) reaches 5, but it
    // only acts within a few cells of a cavity cell removed whole, so a change far from those reaches 3.
    let reach = Math.max(Math.ceil(HALO / this.n) + 1, OPENING_REACH + 1);
    const far = Math.ceil(3 * WHOLE_CELL_SIGMA) + 2;
    search: for (let dx = -far; dx <= far; dx++) for (let dy = -far; dy <= far; dy++) for (let dz = -far; dz <= far; dz++) {
      const x = c[0] + dx, y = c[1] + dy, z = c[2] + dz;
      if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) continue;
      const k = (x * ny + y) * nz + z;
      if (state.cavity.has(k) && !state.emptied?.has(k)) { reach = Math.max(reach, far); break search; }
    }
    const C = this.chunkCells, [, gy, gz] = this.grid;
    const lo = c.map(v => Math.max(0, Math.floor((v - reach) / C))), hi = c.map((v, a) => Math.min(this.grid[a] - 1, Math.floor((v + reach) / C)));
    for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) for (let z = lo[2]; z <= hi[2]; z++) out.add((x * gy + y) * gz + z);
  }
  private ownBox(key: number) {
    const [, gy, gz] = this.grid, C = this.chunkCells, n = this.n;
    const k = [Math.floor(key / (gy * gz)), Math.floor(key / gz) % gy, key % gz];
    const own0 = k.map(v => v * C * n), own1 = k.map((v, a) => Math.min(this.shape[a], (v + 1) * C) * n);
    const rlow = own0.map(v => v - 1), rsize = own1.map((v, a) => v + 1 - rlow[a]) as [number, number, number];
    return {own0, own1, rlow, rsize};
  }
  /** Extract a chunk from its resident field (surface nets on [own0 − 1, own1 + 1), its own values). */
  private meshResident(key: number, phi: Float32Array) {
    const {own0, own1, rlow, rsize} = this.ownBox(key), n = this.n;
    const mesh = fieldNets(phi, rlow, rsize, own0, own1, n, 1);
    const ownSize = own1.map((v, a) => v - own0[a]) as [number, number, number];
    const values = new Float32Array(ownSize[0] * ownSize[1] * ownSize[2]);
    for (let x = 0; x < ownSize[0]; x++) for (let y = 0; y < ownSize[1]; y++) for (let z = 0; z < ownSize[2]; z++)
      values[(x * ownSize[1] + y) * ownSize[2] + z] = phi[((x + 1) * rsize[1] + y + 1) * rsize[2] + z + 1];
    const chunk: ChunkMesh = {key, ...mesh, values, low: own0 as [number, number, number], size: ownSize};
    this.chunks.set(key, chunk);
    return chunk;
  }
  /** The whole-cell blend of a resident `pre` over the chunk's surface-net region (as a full window's inset). */
  private blended(state: FieldCells, key: number, pre: Float32Array) {
    const {rlow, rsize} = this.ownBox(key), phi = pre.slice();
    wholeCellBlend(state, this.shape, rlow, rsize, phi, 0);
    return phi;
  }
  /** Bring the wall to `state`; returns the chunks that changed. `force` re-extracts every live chunk. */
  update(state: FieldCells, force = false): FieldWallUpdate {
    if (state.n !== this.n) throw Error('removal field resolution changed');
    const t0 = performance.now();
    const next = new Map<number, string>();
    for (const cell of state.cavity) next.set(cell, state.emptied?.has(cell) ? 'e' : 'c');
    for (const cell of state.partial.keys()) if (!next.has(cell)) next.set(cell, cellKey(state, cell)!);
    if (state.opening) for (const cell of state.opening) if (!next.has(cell)) next.set(cell, 'o');
    const dirty = new Set<number>(), changedCells: number[] = [];
    const touch = (cell: number) => { this.chunksOf(cell, dirty, state); changedCells.push(cell); };
    for (const [cell, key] of next) if (force || this.keys.get(cell) !== key) touch(cell);
    for (const cell of this.keys.keys()) if (!next.has(cell)) touch(cell);
    if (force) for (const key of this.chunks.keys()) dirty.add(key);
    this.keys = next;
    const t1 = performance.now();
    const changed: ChunkMesh[] = [], removed: number[] = [];
    const n = this.n, [, ny, nz] = this.shape;
    // Narrow band: the box whose `pre` the changed cells influence, and the wider box of the whole-cell blend.
    let band: {low: number[]; size: number[]; pre: Float32Array; wlo: number[]; whi: number[]; phiW: Float32Array; wsize: number[]} | null = null;
    this.bandStats = null;
    if (this.narrow && !force && this.stride === 1 && changedCells.length) {
      const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], wlo = [Infinity, Infinity, Infinity], whi = [-Infinity, -Infinity, -Infinity];
      const o = state.outward, len = o ? Math.hypot(o[0], o[1], o[2]) || 1 : 1;
      for (const cell of changedCells) {
        const c = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
        for (let a = 0; a < 3; a++) {
          // Opening sub-samples up to OPENING_REACH cells over the cell (along the exterior direction) read it.
          const u = o ? o[a] / len : 0, up = Math.ceil(Math.abs(u) * (OPENING_REACH + .5) * n) + 1;
          lo[a] = Math.min(lo[a], c[a] * n - (HALO - 1) - (u < 0 ? up : 0));
          hi[a] = Math.max(hi[a], (c[a] + 1) * n + (HALO - 1) + (u > 0 ? up : 0));
          wlo[a] = Math.min(wlo[a], (c[a] - WHOLE_REACH_CELLS) * n - (u < 0 ? up : 0));
          whi[a] = Math.max(whi[a], (c[a] + 1 + WHOLE_REACH_CELLS) * n + (u > 0 ? up : 0));
        }
      }
      for (let a = 0; a < 3; a++) { wlo[a] = Math.min(wlo[a], lo[a]); whi[a] = Math.max(whi[a], hi[a]); }
      const size = [0, 1, 2].map(a => hi[a] - lo[a]) as [number, number, number];
      const window = size.map(v => v + 2 * HALO) as [number, number, number];
      if (window[0] * window[1] * window[2] <= NARROW_MAX_POINTS) {
        const full = fieldWindow(state, this.shape, lo.map(v => v - HALO), window, true, false)!;
        const pre = new Float32Array(size[0] * size[1] * size[2]);
        copyBox(full, lo.map(v => v - HALO), window, pre, lo, size);
        const wsize = [0, 1, 2].map(a => whi[a] - wlo[a]) as [number, number, number];
        if (wsize[0] * wsize[1] * wsize[2] <= 2 * NARROW_MAX_POINTS) {
          // The new `pre` into every live chunk the blend's box reaches (dirty by the cell rule or not), gathered
          // into that box, blended once there (pointwise; window-independent), to be scattered back per chunk.
          const phiW = new Float32Array(wsize[0] * wsize[1] * wsize[2]).fill(-SDF_CLAMP);
          for (const key of this.chunks.keys()) {
            const {rlow, rsize} = this.ownBox(key), r = this.resident.get(key);
            if (!r || !overlaps(wlo, whi, rlow, rsize)) continue;
            dirty.add(key);
            copyBox(pre, lo, size, r.pre, rlow, rsize);
            copyBox(r.pre, rlow, rsize, phiW, wlo, wsize);
          }
          wholeCellBlend(state, this.shape, wlo, wsize, phiW, 0);
          band = {low: lo, size, pre, wlo, whi, phiW, wsize};
          this.bandStats = {points: window[0] * window[1] * window[2], blended: wsize[0] * wsize[1] * wsize[2], meshed: 0, bandMs: performance.now() - t1};
        }
      }
    }
    for (const key of dirty) {
      const {own0, own1, rlow, rsize} = this.ownBox(key);
      const resident = this.resident.get(key);
      if (band && resident && this.chunks.has(key)) {
        if (!overlaps(band.wlo, band.whi, rlow, rsize)) continue;
        const phi = resident.phi.slice();
        copyBox(band.phiW, band.wlo, band.wsize, phi, rlow, rsize);
        let same = true;
        for (let i = 0; i < phi.length; i++) if (phi[i] !== resident.phi[i]) { same = false; break; }
        if (same) continue;
        resident.phi = phi;
        let positive = false;
        for (let i = 0; i < phi.length && !positive; i++) if (phi[i] > 0) positive = true;
        if (!positive) {
          fieldWindow(state, this.shape, own0.map(v => v - HALO), own1.map((v, a) => v + 2 * HALO - own0[a]) as [number, number, number], true, false);
          if (!lastWindowAny) { if (this.chunks.delete(key)) removed.push(key); this.resident.delete(key); continue; }
        }
        this.bandStats!.meshed++;
        changed.push(this.meshResident(key, phi));
        continue;
      }
      const low = own0.map(v => v - HALO) as [number, number, number];
      const size = own1.map((v, a) => v + HALO - low[a]) as [number, number, number];
      if (this.stride === 1) {
        const full = fieldWindow(state, this.shape, low, size, true, false)!, any = lastWindowAny;
        const pre = new Float32Array(rsize[0] * rsize[1] * rsize[2]);
        copyBox(full, low, size, pre, rlow, rsize);
        const phi = this.blended(state, key, pre);
        let positive = false;
        for (let i = 0; i < phi.length && !positive; i++) if (phi[i] > 0) positive = true;
        // No cavity in the window and no whole-cell surface: no chunk. A chunk with cavity in its window is kept
        // even with no wall in it (the interior of a large cavity), so the clip field covers it.
        if (!any && !positive) { if (this.chunks.delete(key)) removed.push(key); this.resident.delete(key); continue; }
        this.resident.set(key, {pre, phi});
        changed.push(this.meshResident(key, phi));
        continue;
      }
      const phi = fieldWindow(state, this.shape, low, size);
      if (!phi) { if (this.chunks.delete(key)) removed.push(key); continue; }
      const st = this.stride, coarse = strideWindow(phi, size, st);
      const mesh = fieldNets(coarse.values, low.map(v => v / st), coarse.size, own0.map(v => v / st), own1.map(v => Math.ceil(v / st)), n, st);
      // The chunk's own lattice values (for the clip texture).
      const ownSize = own1.map((v, a) => v - own0[a]) as [number, number, number];
      const values = new Float32Array(ownSize[0] * ownSize[1] * ownSize[2]);
      for (let x = 0; x < ownSize[0]; x++) for (let y = 0; y < ownSize[1]; y++) for (let z = 0; z < ownSize[2]; z++)
        values[(x * ownSize[1] + y) * ownSize[2] + z] = phi[((x + HALO) * size[1] + y + HALO) * size[2] + z + HALO];
      const chunk: ChunkMesh = {key, ...mesh, values, low: own0 as [number, number, number], size: ownSize};
      this.chunks.set(key, chunk);
      changed.push(chunk);
    }
    return {changed, removed, timings: {diffMs: t1 - t0, extractMs: performance.now() - t1, chunks: changed.length + removed.length, cellsChanged: changedCells.length}};
  }
}

/** Decode the view's field (source cells) into raster cells: a partly taken cell is drawn where the engine's
 * `moved` pairs put it (brain shift, holds, local deformation); `include` filters the owning cell. */
export function fieldCellsFromView(field: {cells: Record<string, number[]>; emptied?: number[]; declaration?: {subSamplesPerAxis?: number}},
  cavity: ReadonlySet<number>, include?: (cell: number) => boolean): FieldCells {
  // Rest frame: the renderer draws removed cells at their source cells and displays brain shift on top, so a
  // partly taken cell is drawn at its source cell too (not at its current raster cell).
  const n = field.declaration?.subSamplesPerAxis ?? 4;
  const partial = new Map<number, ArrayLike<number>>();
  for (const [name, words] of Object.entries(field.cells)) {
    const source = Number(name);
    if (!Number.isSafeInteger(source) || (include && !include(source)) || cavity.has(source)) continue;
    partial.set(source, words);
  }
  return {n, cavity, partial, emptied: new Set(field.emptied ?? [])};
}

/** The clip field of the drawn chunks as one lattice box (values 0.5 + φ / (4·clamp) in [0, 1]; the 0.5
 * level is the wall). Lattice point L sits at voxel (L + ½)/n − ½. Points of no chunk are tissue (0). */
export function fieldClipVolume(chunks: Iterable<ChunkMesh>, n: number) {
  const list = [...chunks];
  if (!list.length) return null;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const c of list) for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], c.low[a]); hi[a] = Math.max(hi[a], c.low[a] + c.size[a]); }
  const size = [0, 1, 2].map(a => hi[a] - lo[a]) as [number, number, number];
  const values = new Float32Array(size[0] * size[1] * size[2]);
  for (const c of list) {
    const [ox, oy, oz] = [0, 1, 2].map(a => c.low[a] - lo[a]);
    for (let x = 0; x < c.size[0]; x++) for (let y = 0; y < c.size[1]; y++) {
      const src = (x * c.size[1] + y) * c.size[2], dst = ((x + ox) * size[1] + y + oy) * size[2] + oz;
      for (let z = 0; z < c.size[2]; z++) values[dst + z] = .5 + c.values[src + z] / (4 * SDF_CLAMP);
    }
  }
  // Lattice gaps between non-adjacent chunks hold 0 (tissue), which is what an absent chunk means.
  const origin = lo.map(l => (l + .5) / n - .5) as [number, number, number];
  return {values, size, origin, step: 1 / n};
}
