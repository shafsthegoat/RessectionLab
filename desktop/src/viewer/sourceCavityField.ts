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

function blur(values: Float32Array, size: [number, number, number], sigma: number) {
  const radius = Math.max(1, Math.ceil(3 * sigma)), kernel = new Float32Array(2 * radius + 1);
  let sum = 0;
  for (let i = -radius; i <= radius; i++) sum += kernel[i + radius] = Math.exp(-(i * i) / (2 * sigma * sigma));
  for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
  const [sx, sy, sz] = size, strides = [sy * sz, sz, 1], line = new Float32Array(Math.max(sx, sy, sz));
  for (let axis = 0; axis < 3; axis++) {
    const n = size[axis], stride = strides[axis];
    const others = [0, 1, 2].filter((a) => a !== axis);
    for (let u = 0; u < size[others[0]]; u++) for (let v = 0; v < size[others[1]]; v++) {
      const base = u * strides[others[0]] + v * strides[others[1]];
      for (let i = 0; i < n; i++) line[i] = values[base + i * stride];
      for (let i = 0; i < n; i++) {
        let acc = 0;
        for (let k = -radius; k <= radius; k++) {
          const j = i + k;
          if (j >= 0 && j < n) acc += kernel[k + radius] * line[j];
        }
        values[base + i * stride] = acc;
      }
    }
  }
}

/** Trilinear sample in voxel space. When supplied, sample the same R8 texels as the GPU. */
export function sampleCavity(field: CavityField, p: readonly number[], texels?: Uint8Array) {
  const [sx, sy, sz] = field.size;
  const g = [0, 1, 2].map((a) => (p[a] - field.origin[a]) / field.step);
  if (g.some((v, a) => v < 0 || v > field.size[a] - 1)) return 0;
  const b = g.map((v, a) => Math.min(Math.floor(v), field.size[a] - 2)), f = g.map((v, a) => v - b[a]);
  let out = 0;
  for (let dx = 0; dx <= 1; dx++) for (let dy = 0; dy <= 1; dy++) for (let dz = 0; dz <= 1; dz++) {
    const w = (dx ? f[0] : 1 - f[0]) * (dy ? f[1] : 1 - f[1]) * (dz ? f[2] : 1 - f[2]);
    const i = ((b[0] + dx) * sy + b[1] + dy) * sz + b[2] + dz;
    out += w * (texels ? texels[i] / 255 : field.values[i]);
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
