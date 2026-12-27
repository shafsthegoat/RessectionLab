/** Smooth display field of the engine's removed tissue and its cavity wall.
 *
 * The engine removes whole working-grid cells (and CUSA keeps exact pending
 * work on partly worked cells, `cusaProgressV1`). The display samples that
 * occupancy on a lattice of half a cell around the changed region, softens it
 * with a narrow Gaussian (σ = 0.25 cell) and takes its 0.5 level as the cavity boundary:
 * source surfaces are clipped where the field exceeds 0.5 and the cavity wall
 * is that level set. An isolated removed cell still rises above
 * 0.5 at its centre and a straight boundary stays on the cell face, so the
 * wall stays within half a cell of the engine's removed boundary. Counts,
 * cells and picking stay with the engine. */
import type {Shape3} from './coordinates';

export const CAVITY_STEP = 0.5;
export const CAVITY_SIGMA_CELLS = 0.25;
export const CAVITY_LEVEL = 0.5;

export interface CavityField {
  /** Lattice values in [0, 1], C order (x slowest); voxel position = origin + index·step. */
  values: Float32Array;
  /** Point reads can use the native texture backing without materialising the lattice. */
  at?(index: number): number;
  size: [number, number, number];
  origin: [number, number, number];
  step: number;
}

/** Removal occupancy per cell: 1 for removed cells, the worked fraction for pending CUSA cells. */
export function removalOccupancy(removed: Iterable<number>, progress?: {cells: number[]; fraction: number[]} | null,
  include?: (cell: number) => boolean) {
  const occupancy = new Map<number, number>();
  for (const cell of removed) if (!include || include(cell)) occupancy.set(cell, 1);
  if (progress) progress.cells.forEach((cell, i) => {
    const f = Math.max(0, Math.min(1, progress.fraction[i] ?? 0));
    if (f > 0 && !occupancy.has(cell) && (!include || include(cell))) occupancy.set(cell, f);
  });
  return occupancy;
}

/** Sample the occupancy (each cell a unit cube) on the half-cell lattice and blur it. */
export function cavityField(occupancy: ReadonlyMap<number, number>, shape: Shape3, step = CAVITY_STEP, sigma = CAVITY_SIGMA_CELLS, margin = 2): CavityField | null {
  if (!occupancy.size) return null;
  const [, ny, nz] = shape;
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (const cell of occupancy.keys()) {
    const p = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
    for (let a = 0; a < 3; a++) { low[a] = Math.min(low[a], p[a]); high[a] = Math.max(high[a], p[a]); }
  }
  const origin = low.map((v) => v - margin) as [number, number, number];
  const size = high.map((v, a) => Math.round((v + margin - origin[a]) / step) + 1) as [number, number, number];
  const [sx, sy, sz] = size, values = new Float32Array(sx * sy * sz);
  // Each lattice point takes the occupancy of the cell containing it (cell faces at ±0.5).
  // A point exactly on a face takes half of each side, so the blurred level stays on the face.
  const per = Math.round(1 / step);
  for (const [cell, value] of occupancy) {
    const p = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
    const first = p.map((v, a) => Math.round((v - 0.5 - origin[a]) / step));
    for (let i = 0; i <= per; i++) for (let j = 0; j <= per; j++) for (let k = 0; k <= per; k++) {
      const face = (i === 0 || i === per ? 0.5 : 1) * (j === 0 || j === per ? 0.5 : 1) * (k === 0 || k === per ? 0.5 : 1);
      const x = first[0] + i, y = first[1] + j, z = first[2] + k;
      if (x < 0 || y < 0 || z < 0 || x >= sx || y >= sy || z >= sz) continue;
      const index = (x * sy + y) * sz + z;
      // Faces and corners shared with a neighbour accumulate both halves.
      values[index] = Math.min(1, values[index] + value * face);
    }
  }
  blur(values, size, sigma / step);
  return {values, size, origin, step};
}

/** The resection cavity as one scalar field (display only): the engine's removed brain cells sampled on
 * the half-cell lattice and low-passed with σ = `CAVITY_WALL_SIGMA_CELLS`, so corners round and no cell
 * face or terrace survives. The cavity wall is one isosurface of this field and every drawn brain tissue
 * is discarded where the same field exceeds the same level, so the pial edge and the top of the wall are
 * one curve. The level is chosen so the enclosed volume matches the engine's removed volume. */
export const CAVITY_WALL_SIGMA_CELLS = 0.7;
export const CAVITY_WALL_MARGIN_CELLS = 4;
/** Levels the volume match may choose between (a thin slot or septum must keep its sign). */
export const CAVITY_LEVEL_RANGE: readonly [number, number] = [0.38, 0.62];

export function cavityWallField(occupancy: ReadonlyMap<number, number>, shape: Shape3, opening?: ReadonlyMap<number, number>) {
  const removedField = cavityField(occupancy, shape, CAVITY_STEP, CAVITY_WALL_SIGMA_CELLS, CAVITY_WALL_MARGIN_CELLS);
  if (!removedField) return null;
  let target = 0;
  for (const value of occupancy.values()) target += value;
  // The level matches the removed volume on the removed cells alone; the drawn field (with the open
  // space over the cut, `opening`, which only adds outside the brain) uses the same level.
  const level = cavityIsoLevel(removedField, target);
  const field = opening && opening.size > occupancy.size ? cavityField(opening, shape, CAVITY_STEP, CAVITY_WALL_SIGMA_CELLS, CAVITY_WALL_MARGIN_CELLS)! : removedField;
  return {field, level, volumeCells: target, removedField};
}

/** Lattice volume (cells³) enclosed by `level`: points above it, each weighted by a linear ramp across the
 * level (one lattice step wide in value) so the estimate is continuous in `level`. */
export function cavityEnclosedVolume(field: CavityField, level: number) {
  const cell = field.step ** 3, values = field.values, width = 0.08;
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    const t = (values[i] - level) / width + 0.5;
    if (t >= 1) sum += 1; else if (t > 0) sum += t;
  }
  return sum * cell;
}

/** The level whose enclosed volume matches `targetCells` (bisection within `CAVITY_LEVEL_RANGE`). */
export function cavityIsoLevel(field: CavityField, targetCells: number) {
  let [lo, hi] = CAVITY_LEVEL_RANGE;
  if (!(targetCells > 0)) return CAVITY_LEVEL;
  // Volume falls as the level rises.
  if (cavityEnclosedVolume(field, lo) <= targetCells) return lo;
  if (cavityEnclosedVolume(field, hi) >= targetCells) return hi;
  for (let k = 0; k < 24; k++) {
    const mid = (lo + hi) / 2;
    if (cavityEnclosedVolume(field, mid) > targetCells) lo = mid; else hi = mid;
  }
  return (lo + hi) / 2;
}

function blur(values: Float32Array, size: [number, number, number], sigma: number) {
  const radius = Math.max(1, Math.ceil(3 * sigma)), kernel = new Float32Array(2 * radius + 1);
  let sum = 0;
  for (let i = -radius; i <= radius; i++) sum += kernel[i + radius] = Math.exp(-(i * i) / (2 * sigma * sigma));
  for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
  const [sx, sy, sz] = size, strides = [sy * sz, sz, 1];
  const line = new Float32Array(Math.max(sx, sy, sz));
  const finiteKernel = Number.isFinite(kernel[radius]);
  for (let axis = 0; axis < 3; axis++) {
    const n = size[axis], stride = strides[axis];
    const uAxis = axis === 0 ? 1 : 0, vAxis = axis === 2 ? 1 : 2;
    for (let u = 0; u < size[uAxis]; u++) for (let v = 0; v < size[vAxis]; v++) {
      const base = u * strides[uAxis] + v * strides[vAxis];
      let first = n, last = -1;
      for (let i = 0; i < n; i++) {
        const value = line[i] = values[base + i * stride];
        if (Object.is(value, 0)) continue;
        if (first === n) first = i;
        last = i;
      }
      // A finite kernel leaves the rest of the line at positive zero. Keep signed zero in
      // the span so skipped writes preserve the old accumulation and Float32 rounding exactly.
      if (finiteKernel && last < 0) continue;
      const start = finiteKernel ? Math.max(0, first - radius) : 0;
      const end = finiteKernel ? Math.min(n - 1, last + radius) : n - 1;
      for (let i = start; i <= end; i++) {
        let acc = 0;
        for (let k = Math.max(-radius, -i), lastTap = Math.min(radius, n - 1 - i); k <= lastTap; k++)
          acc += kernel[k + radius] * line[i + k];
        values[base + i * stride] = acc;
      }
    }
  }
}

/** Trilinear sample in voxel space. When supplied, sample the same R8 texels as the GPU. */
export function sampleCavity(field: CavityField, p: readonly number[], texels?: Uint8Array) {
  const [sx, sy, sz] = field.size;
  const x = (p[0] - field.origin[0]) / field.step, y = (p[1] - field.origin[1]) / field.step, z = (p[2] - field.origin[2]) / field.step;
  if (x < 0 || x > sx - 1 || y < 0 || y > sy - 1 || z < 0 || z > sz - 1) return 0;
  const bx = Math.min(Math.floor(x), sx - 2), by = Math.min(Math.floor(y), sy - 2), bz = Math.min(Math.floor(z), sz - 2);
  const fx = x - bx, fy = y - by, fz = z - bz;
  let out = 0;
  for (let dx = 0; dx <= 1; dx++) for (let dy = 0; dy <= 1; dy++) for (let dz = 0; dz <= 1; dz++) {
    const w = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) * (dz ? fz : 1 - fz);
    const i = ((bx + dx) * sy + by + dy) * sz + bz + dz;
    out += w * (texels ? texels[i] / 255 : field.at ? field.at(i) : field.values[i]);
  }
  return out;
}

/** Naive surface nets on the field's level set: one vertex per sign-changing
 * lattice cube (the mean of its edge crossings), quads across crossing edges.
 * Output positions are voxel coordinates; normals point out of the removed region. */
export function cavitySurface(field: CavityField, level = CAVITY_LEVEL, keepVertex?: (p: Point, normal: Point) => boolean) {
  const [sx, sy, sz] = field.size, values = field.values;
  const at = (x: number, y: number, z: number) => values[(x * sy + y) * sz + z];
  const vertexOf = new Int32Array((sx - 1) * (sy - 1) * (sz - 1)).fill(-1);
  const positions: number[] = [], normals: number[] = [];
  const corners = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]];
  const edges = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];
  const keep: boolean[] = [];
  const above = new Uint8Array(values.length);
  for (let i = 0; i < values.length; i++) above[i] = values[i] > level ? 1 : 0;
  const yz = sy * sz;
  for (let x = 0; x < sx - 1; x++) for (let y = 0; y < sy - 1; y++) for (let z = 0; z < sz - 1; z++) {
    // Uniform cubes (almost all of them) are skipped without allocation.
    const o = x * yz + y * sz + z;
    const sum = above[o] + above[o + 1] + above[o + sz] + above[o + sz + 1] + above[o + yz] + above[o + yz + 1] + above[o + yz + sz] + above[o + yz + sz + 1];
    if (sum === 0 || sum === 8) continue;
    const v = corners.map(([i, j, k]) => at(x + i, y + j, z + k) - level);
    let inside = 0;
    for (const value of v) if (value > 0) inside++;
    if (inside === 0 || inside === 8) continue;
    let px = 0, py = 0, pz = 0, count = 0;
    for (const [a, b] of edges) {
      if ((v[a] > 0) === (v[b] > 0)) continue;
      const t = v[a] / (v[a] - v[b]);
      px += corners[a][0] + t * (corners[b][0] - corners[a][0]);
      py += corners[a][1] + t * (corners[b][1] - corners[a][1]);
      pz += corners[a][2] + t * (corners[b][2] - corners[a][2]);
      count++;
    }
    // Gradient of the occupancy points into the cavity; the wall normal points out of it.
    const gx = (v[1] + v[3] + v[5] + v[7]) - (v[0] + v[2] + v[4] + v[6]);
    const gy = (v[2] + v[3] + v[6] + v[7]) - (v[0] + v[1] + v[4] + v[5]);
    const gz = (v[4] + v[5] + v[6] + v[7]) - (v[0] + v[1] + v[2] + v[3]);
    const len = Math.hypot(gx, gy, gz) || 1;
    const p: Point = [field.origin[0] + (x + px / count) * field.step, field.origin[1] + (y + py / count) * field.step, field.origin[2] + (z + pz / count) * field.step];
    const n: Point = [-gx / len, -gy / len, -gz / len];
    vertexOf[(x * (sy - 1) + y) * (sz - 1) + z] = positions.length / 3;
    positions.push(...p);
    normals.push(...n);
    keep.push(!keepVertex || keepVertex(p, n));
  }
  const indices: number[] = [];
  const cube = (x: number, y: number, z: number) =>
    x < 0 || y < 0 || z < 0 || x >= sx - 1 || y >= sy - 1 || z >= sz - 1 ? -1 : vertexOf[(x * (sy - 1) + y) * (sz - 1) + z];
  const quad = (a: number, b: number, c: number, d: number, flip: boolean) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    if (!keep[a] || !keep[b] || !keep[c] || !keep[d]) return;
    if (flip) indices.push(a, c, b, a, d, c);
    else indices.push(a, b, c, a, c, d);
  };
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
    const o = x * yz + y * sz + z, here = above[o], inside = here === 1;
    if (x + 1 < sx && here !== above[o + yz]) quad(cube(x, y - 1, z - 1), cube(x, y, z - 1), cube(x, y, z), cube(x, y - 1, z), inside);
    if (y + 1 < sy && here !== above[o + sz]) quad(cube(x - 1, y, z - 1), cube(x - 1, y, z), cube(x, y, z), cube(x, y, z - 1), inside);
    if (z + 1 < sz && here !== above[o + 1]) quad(cube(x - 1, y - 1, z), cube(x, y - 1, z), cube(x, y, z), cube(x - 1, y, z), inside);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), indices: Uint32Array.from(indices)};
}
type Point = [number, number, number];

/** Distance (cells) from a voxel point to the boundary of the removed cell set: the nearest face between a removed and a kept cell. */
export function distanceToRemovedBoundary(p: readonly number[], removed: ReadonlySet<number>, shape: Shape3, reach = 2) {
  const [nx, ny, nz] = shape;
  const id = (x: number, y: number, z: number) => (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z);
  const c = p.map(Math.round);
  let best = Infinity;
  for (let dx = -reach; dx <= reach; dx++) for (let dy = -reach; dy <= reach; dy++) for (let dz = -reach; dz <= reach; dz++) {
    const x = c[0] + dx, y = c[1] + dy, z = c[2] + dz, here = removed.has(id(x, y, z));
    for (const [ax, ay, az] of [[1, 0, 0], [0, 1, 0], [0, 0, 1]]) {
      if (here === removed.has(id(x + ax, y + ay, z + az))) continue;
      // Unit face between the two cells, centred at their midpoint.
      const f = [x + ax / 2, y + ay / 2, z + az / 2], axis = ax ? 0 : ay ? 1 : 2;
      const d = [0, 1, 2].map((a) => (a === axis ? Math.abs(p[a] - f[a]) : Math.max(0, Math.abs(p[a] - f[a]) - 0.5)));
      best = Math.min(best, Math.hypot(d[0], d[1], d[2]));
    }
  }
  return best;
}

/** Relax a cavity wall (Taubin λ|μ rounds on its own triangles) to remove the lattice terraces while
 * keeping every vertex within `limit` cells of its level-set position and the open rim fixed (the
 * rim meets the clipped source surface). Returns new positions and unit vertex normals oriented like
 * `reference` (the field normals). */
export function relaxCavityWall(positions: Float32Array, indices: Uint32Array, reference: Float32Array, rounds = 10, limit = 0.45,
  bound?: (p: readonly number[]) => number) {
  const count = positions.length / 3, out = Float32Array.from(positions);
  const neighbours: number[][] = Array.from({length: count}, () => []);
  const edgeUses = new Map<number, number>();
  for (let t = 0; t < indices.length; t += 3) for (let k = 0; k < 3; k++) {
    const a = indices[t + k], b = indices[t + (k + 1) % 3];
    neighbours[a].push(b); neighbours[b].push(a);
    const key = Math.min(a, b) * count + Math.max(a, b);
    edgeUses.set(key, (edgeUses.get(key) ?? 0) + 1);
  }
  const pinned = new Uint8Array(count), used = new Uint8Array(count);
  for (let t = 0; t < indices.length; t++) used[indices[t]] = 1;
  for (const [key, uses] of edgeUses) if (uses === 1) { pinned[Math.floor(key / count)] = 1; pinned[key % count] = 1; }
  const step = new Float32Array(out.length);
  for (let r = 0; r < rounds; r++) for (const factor of [0.5, -0.53]) {
    for (let v = 0; v < count; v++) {
      const list = neighbours[v];
      if (pinned[v] || !list.length) { step[3 * v] = step[3 * v + 1] = step[3 * v + 2] = 0; continue; }
      let x = 0, y = 0, z = 0;
      for (const u of list) { x += out[3 * u]; y += out[3 * u + 1]; z += out[3 * u + 2]; }
      const n = list.length;
      step[3 * v] = factor * (x / n - out[3 * v]); step[3 * v + 1] = factor * (y / n - out[3 * v + 1]); step[3 * v + 2] = factor * (z / n - out[3 * v + 2]);
    }
    for (let v = 0; v < count; v++) {
      if (!used[v]) continue;
      let dx = out[3 * v] + step[3 * v] - positions[3 * v], dy = out[3 * v + 1] + step[3 * v + 1] - positions[3 * v + 1], dz = out[3 * v + 2] + step[3 * v + 2] - positions[3 * v + 2];
      const d = Math.hypot(dx, dy, dz);
      if (d > limit) { dx *= limit / d; dy *= limit / d; dz *= limit / d; }
      out[3 * v] = positions[3 * v] + dx; out[3 * v + 1] = positions[3 * v + 1] + dy; out[3 * v + 2] = positions[3 * v + 2] + dz;
    }
  }
  // Never leave the half-cell contract: a vertex whose bound (its distance to the removed-cell
  // boundary) grew past max(0.5, its level-set value) is drawn back toward its level-set position.
  if (bound) for (let v = 0; v < count; v++) {
    if (!used[v]) continue;
    const i = 3 * v, origin = [positions[i], positions[i + 1], positions[i + 2]];
    const allowed = Math.max(0.5, bound(origin));
    let t = 1;
    const at = () => [0, 1, 2].map(a => origin[a] + t * (out[i + a] - origin[a]));
    for (let k = 0; k < 4 && bound(at()) > allowed + 1e-6; k++) t *= 0.5;
    if (bound(at()) > allowed + 1e-6) t = 0;
    const p = at();
    out[i] = p[0]; out[i + 1] = p[1]; out[i + 2] = p[2];
  }
  // Area-weighted vertex normals of the relaxed wall, oriented like the field normals.
  const normals = new Float32Array(out.length);
  for (let t = 0; t < indices.length; t += 3) {
    const a = 3 * indices[t], b = 3 * indices[t + 1], c = 3 * indices[t + 2];
    const ux = out[b] - out[a], uy = out[b + 1] - out[a + 1], uz = out[b + 2] - out[a + 2];
    const vx = out[c] - out[a], vy = out[c + 1] - out[a + 1], vz = out[c + 2] - out[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    for (const i of [a, b, c]) { normals[i] += nx; normals[i + 1] += ny; normals[i + 2] += nz; }
  }
  for (let v = 0; v < count; v++) {
    const i = 3 * v;
    let len = Math.hypot(normals[i], normals[i + 1], normals[i + 2]);
    if (len < 1e-12) { normals[i] = reference[i]; normals[i + 1] = reference[i + 1]; normals[i + 2] = reference[i + 2]; continue; }
    if (normals[i] * reference[i] + normals[i + 1] * reference[i + 1] + normals[i + 2] * reference[i + 2] < 0) len = -len;
    normals[i] /= len; normals[i + 1] /= len; normals[i + 2] /= len;
  }
  return {positions: out, normals};
}

/** Display field of a bone cut (craniotome kerf, perforator hole) from the engine's removed bone cells,
 * for a working grid whose third axis is the exterior normal. A cut is drawn as columns through the
 * vault: the in-plane outline is the 0.5 level of the removed columns blurred by `sigma` cells (a smooth
 * curve, not cell faces; an isolated removed column still shows), and each column is open between the
 * smoothed top and bottom of its removed cells. Inner and outer walls of a kerf are the two sides of the
 * same curve; the floor is where the removal stops above the inner table. */
/** Cells a column cut through the whole vault is opened below its last removed cell: the smooth source
 * inner table can sit up to about a cell outside its working-grid labels, and with no engine bone left
 * there it must not show as flecks on the dura. */
export const THROUGH_CUT_EXTRA_CELLS = 1.5;
export function columnCutField(cells: Iterable<number>, shape: Shape3, sigma = BONE_CUT_SIGMA_CELLS, step = CAVITY_STEP,
  through?: ReadonlySet<number>): CavityField | null {
  const [, ny, nz] = shape;
  const columns = new Map<number, [number, number]>();
  for (const cell of cells) {
    const x = Math.floor(cell / (ny * nz)), y = Math.floor(cell / nz) % ny, z = cell % nz, key = x * ny + y;
    const span = columns.get(key);
    if (!span) columns.set(key, [z, z]); else { span[0] = Math.min(span[0], z); span[1] = Math.max(span[1], z); }
  }
  if (!columns.size) return null;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
  for (const [key, [lo, hi]] of columns) {
    const x = Math.floor(key / ny), y = key % ny;
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); z0 = Math.min(z0, lo); z1 = Math.max(z1, hi);
  }
  const margin = 3, origin: [number, number, number] = [x0 - margin, y0 - margin, z0 - margin];
  const size: [number, number, number] = [Math.round((x1 - x0 + 2 * margin) / step) + 1, Math.round((y1 - y0 + 2 * margin) / step) + 1,
    Math.round((z1 - z0 + 2 * margin) / step) + 1];
  const [sx, sy, sz] = size, plane = sx * sy;
  // In-plane occupancy on the half lattice (a point on a column face takes half), then blurred.
  const mask = new Float32Array(plane), top = new Float32Array(plane), bottom = new Float32Array(plane), weight = new Float32Array(plane);
  for (let i = 0; i < sx; i++) for (let j = 0; j < sy; j++) {
    const x = origin[0] + i * step, y = origin[1] + j * step;
    let sum = 0, count = 0, t = 0, b = 0, w = 0;
    for (const cx of Math.abs(x % 1) === 0.5 ? [x - .5, x + .5] : [Math.round(x)]) for (const cy of Math.abs(y % 1) === 0.5 ? [y - .5, y + .5] : [Math.round(y)]) {
      count++;
      const span = columns.get(cx * ny + cy);
      if (span) { sum++; t += span[1] + .5; b += span[0] - .5 - (through?.has(cx * ny + cy) ? THROUGH_CUT_EXTRA_CELLS : 0); w++; }
    }
    const n = i * sy + j;
    mask[n] = sum / count;
    if (w) { top[n] = t / w; bottom[n] = b / w; weight[n] = 1; }
  }
  blur2(mask, sx, sy, sigma / step);
  // Smooth the open depth range across neighbouring columns (normalised by the columns present), so a
  // partly cut floor is a gentle surface, not cell steps. Points outside every column take the nearest.
  const tw = Float32Array.from(top, (v, n) => v * weight[n]), bw = Float32Array.from(bottom, (v, n) => v * weight[n]), ww = Float32Array.from(weight);
  for (const field of [tw, bw, ww]) blur2(field, sx, sy, Math.max(sigma, 0.6) / step);
  // A cut is made from outside: each column is open from the removed bottom up through the outer
  // surface, so the outer table is clipped along the same in-plane curve at every column.
  for (let n = 0; n < plane; n++) { top[n] = z1 + margin + 5; bottom[n] = ww[n] > 1e-3 ? bw[n] / ww[n] : z0 - .5; }
  const values = new Float32Array(sx * sy * sz), sz2 = 0.25 * Math.SQRT2;
  for (let n = 0; n < plane; n++) {
    const m = mask[n];
    if (m < 1e-3) continue;
    for (let k = 0; k < sz; k++) {
      const z = origin[2] + k * step;
      const band = 0.5 * (erf((top[n] - z) / sz2) - erf((bottom[n] - z) / sz2));
      values[n * sz + k] = m * band;
    }
  }
  return {values, size, origin, step};
}
/** In-plane smoothing (cells) of a bone cut: a single removed column (1 mm) still reaches the 0.5 level. */
export const BONE_CUT_SIGMA_CELLS = 0.45;

function blur2(values: Float32Array, sx: number, sy: number, sigma: number) {
  const radius = Math.max(1, Math.ceil(3 * sigma)), kernel = new Float32Array(2 * radius + 1);
  let sum = 0;
  for (let i = -radius; i <= radius; i++) sum += kernel[i + radius] = Math.exp(-(i * i) / (2 * sigma * sigma));
  for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
  const line = new Float32Array(Math.max(sx, sy));
  for (let i = 0; i < sx; i++) {
    for (let j = 0; j < sy; j++) line[j] = values[i * sy + j];
    for (let j = 0; j < sy; j++) { let acc = 0; for (let k = -radius; k <= radius; k++) { const q = j + k; if (q >= 0 && q < sy) acc += kernel[k + radius] * line[q]; } values[i * sy + j] = acc; }
  }
  for (let j = 0; j < sy; j++) {
    for (let i = 0; i < sx; i++) line[i] = values[i * sy + j];
    for (let i = 0; i < sx; i++) { let acc = 0; for (let k = -radius; k <= radius; k++) { const q = i + k; if (q >= 0 && q < sx) acc += kernel[k + radius] * line[q]; } values[i * sy + j] = acc; }
  }
}

function erf(x: number) {
  // Abramowitz and Stegun 7.1.26 (|error| < 1.5e-7).
  const s = Math.sign(x), a = Math.abs(x), t = 1 / (1 + 0.3275911 * a);
  return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a));
}

/** A craniotomy kerf along a bone flap: the engine's flap footprint (`footprint`, cell ids of the body)
 * gives a smooth outline (in-plane signed distance blurred 1.5 cells, as the asset's `bodyEdgeMm`); the
 * kerf is the band of constant width `width` cells just outside it, wherever the engine removed bone
 * there, so its inner wall IS the flap edge and its walls are parallel. Removed bone beyond the band
 * (a perforator hole) is added as a rounded blob. Depth as in `columnCutField`. */
export function flapKerfField(cells: Iterable<number>, footprint: Iterable<number>, shape: Shape3, step = CAVITY_STEP,
  through?: ReadonlySet<number>): CavityField | null {
  const [nx, ny, nz] = shape;
  const removed = [...cells];
  if (!removed.length) return null;
  const foot = new Set<number>();
  for (const cell of footprint) foot.add(Math.floor(cell / (ny * nz)) * ny + Math.floor(cell / nz) % ny);
  if (!foot.size) return columnCutField(removed, shape, BONE_CUT_SIGMA_CELLS, step, through);
  // In-plane signed distance (cells, positive inside the footprint) on the cell grid of a padded box.
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  const columnKeys = new Set(removed.map(c => Math.floor(c / (ny * nz)) * ny + Math.floor(c / nz) % ny));
  for (const key of [...foot, ...columnKeys]) { const x = Math.floor(key / ny), y = key % ny; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const pad = 6; x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad); x1 = Math.min(nx - 1, x1 + pad); y1 = Math.min(ny - 1, y1 + pad);
  const bx = x1 - x0 + 1, by = y1 - y0 + 1, inside = (x: number, y: number) => foot.has(x * ny + y);
  const boundary: number[][] = [];
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
    if (!inside(x, y)) continue;
    if (!inside(x + 1, y) || !inside(x - 1, y) || !inside(x, y + 1) || !inside(x, y - 1)) boundary.push([x, y]);
  }
  const signed = new Float32Array(bx * by);
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
    let best = Infinity;
    for (const [u, v] of boundary) { const d = (u - x) ** 2 + (v - y) ** 2; if (d < best) best = d; }
    const d = Math.sqrt(best);
    signed[(x - x0) * by + y - y0] = inside(x, y) ? d + .5 : .5 - Math.max(d, 1);
  }
  blur2(signed, bx, by, 1.5);
  const s = (x: number, y: number) => {
    const u = Math.max(0, Math.min(bx - 1.001, x - x0)), v = Math.max(0, Math.min(by - 1.001, y - y0));
    const i = Math.floor(u), j = Math.floor(v), fu = u - i, fv = v - j, at = (a: number, b: number) => signed[a * by + b];
    return at(i, j) * (1 - fu) * (1 - fv) + at(i + 1, j) * fu * (1 - fv) + at(i, j + 1) * (1 - fu) * fv + at(i + 1, j + 1) * fu * fv;
  };
  // Kerf width from the removed columns beside the outline (their outermost reach, in cells).
  const reach = [...columnKeys].map(key => -s(Math.floor(key / ny), key % ny)).filter(d => d > 0 && d < 4).sort((a, b) => a - b);
  const width = Math.max(1.5, Math.min(3, (reach[Math.floor(.9 * (reach.length - 1))] ?? 1.5) + .5));
  // Base field: the removed columns as in `columnCutField`, which supplies the lattice and depths.
  const base = columnCutField(removed, shape, BONE_CUT_SIGMA_CELLS, step, through)!;
  const [sx, sy, sz] = base.size, origin = base.origin;
  // Where the engine removed bone along the outline (a soft gate over the band), and beyond the band.
  const gate = new Float32Array(sx * sy), far = new Float32Array(sx * sy), within = new Float32Array(sx * sy);
  for (let i = 0; i < sx; i++) for (let j = 0; j < sy; j++) {
    const x = origin[0] + i * step, y = origin[1] + j * step, key = Math.round(x) * ny + Math.round(y);
    if (!columnKeys.has(key)) continue;
    gate[i * sy + j] = 1;
    const at = s(Math.round(x), Math.round(y));
    if (at < -(width + .25)) far[i * sy + j] = 1;
    // Bone drilled inside the flap itself (a pilot on the flap) opens as plain columns.
    if (at > .25) within[i * sy + j] = 1;
  }
  blur2(gate, sx, sy, 1.2 / step);
  blur2(far, sx, sy, 0.8 / step);
  blur2(within, sx, sy, BONE_CUT_SIGMA_CELLS / step);
  const values = new Float32Array(base.values.length);
  for (let i = 0; i < sx; i++) for (let j = 0; j < sy; j++) {
    const n = i * sy + j, x = origin[0] + i * step, y = origin[1] + j * step, d = s(x, y);
    const band = Math.max(0, Math.min(1, .5 + Math.min(d + width, -d) / .3));
    const m = Math.max(band * Math.min(1, gate[n] / .35), Math.min(1, far[n] / .5), Math.max(0, Math.min(1, (within[n] - .5) * 4 + .5)));
    if (m <= 0) continue;
    // Depth profile of the base field at this point (its in-plane value divides out where present).
    let peak = 0;
    for (let k = 0; k < sz; k++) peak = Math.max(peak, base.values[n * sz + k]);
    const depthOf = (k: number) => peak > 1e-3 ? base.values[n * sz + k] / peak : 0;
    for (let k = 0; k < sz; k++) values[n * sz + k] = m * depthOf(k);
  }
  return {values, size: base.size, origin, step, kerfWidthCells: width} as CavityField & {kerfWidthCells: number};
}
