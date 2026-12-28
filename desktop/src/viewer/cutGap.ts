/** How far a cut stands open at each point of its wall: the distance to the facing point of the opposite lip.
 * The partners are found once on the wall at rest; the distance follows the wall as tissue is drawn apart. */
const CELL_MM = 1, REACH_MM = 3;

/** Per vertex the facing vertex of the opposite wall (-1: none within reach). Normals point out of the tissue; `mm` is the
 * length of one position unit. */
export function facingVertices(positions: ArrayLike<number>, normals: ArrayLike<number>, mm = 1): Int32Array {
  const count = positions.length / 3, out = new Int32Array(count).fill(-1);
  if (!count) return out;
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (let v = 0; v < 3 * count; v++) { low[v % 3] = Math.min(low[v % 3], positions[v]); high[v % 3] = Math.max(high[v % 3], positions[v]); }
  const scale = mm / CELL_MM, ny = Math.floor((high[1] - low[1]) * scale) + 3, nz = Math.floor((high[2] - low[2]) * scale) + 3;
  const nx = Math.floor((high[0] - low[0]) * scale) + 3, bin = (value: number, axis: number) => Math.floor((value - low[axis]) * scale) + 1;
  // Buckets of one cell, each a run of `order` from its last vertex to its first, with the box of its points (mm) beside it.
  const start = new Int32Array(nx * ny * nz + 1), cell = new Int32Array(count), order = new Int32Array(count);
  for (let v = 0; v < count; v++) {
    cell[v] = (bin(positions[3 * v], 0) * ny + bin(positions[3 * v + 1], 1)) * nz + bin(positions[3 * v + 2], 2);
    start[cell[v] + 1]++;
  }
  for (let c = 1; c < start.length; c++) start[c] += start[c - 1];
  const box = new Map<number, Float64Array>(), at = new Float64Array(3 * count), to = new Float64Array(3 * count);
  const filled = start.slice();
  for (let v = count - 1; v >= 0; v--) {
    const q = filled[cell[v]]++;
    order[q] = v;
    let b = box.get(cell[v]);
    if (!b) box.set(cell[v], b = Float64Array.of(Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity));
    for (let a = 0; a < 3; a++) {
      const p = positions[3 * v + a];
      at[3 * q + a] = p; to[3 * q + a] = normals[3 * v + a];
      b[a] = Math.min(b[a], p); b[a + 3] = Math.max(b[a + 3], p);
    }
  }
  const apart = (p: number, lo: number, hi: number) => p < lo ? lo - p : p > hi ? p - hi : 0;
  const run = new Int32Array(27);
  let last = -1;
  for (let v = 0; v < count; v++) {
    const length = Math.hypot(normals[3 * v], normals[3 * v + 1], normals[3 * v + 2]);
    if (!(length > 0)) continue;
    const px = positions[3 * v], py = positions[3 * v + 1], pz = positions[3 * v + 2],
      dx = normals[3 * v] / length, dy = normals[3 * v + 1] / length, dz = normals[3 * v + 2] / length;
    let best = REACH_MM, a0 = -9, b0 = -9, c0 = -9, bound = REACH_MM;
    // What the vertex before faces is mostly near what this one faces, and nothing farther than it needs looking at.
    if (last >= 0) {
      const x = (positions[3 * last] - px) * mm, y = (positions[3 * last + 1] - py) * mm, z = (positions[3 * last + 2] - pz) * mm;
      const d = Math.hypot(x, y, z), tx = normals[3 * last], ty = normals[3 * last + 1], tz = normals[3 * last + 2];
      if (d > 0 && d < bound && !(x * dx + y * dy + z * dz < .7 * d) && !(tx * dx + ty * dy + tz * dz > -.3 * Math.hypot(tx, ty, tz))) bound = d;
    }
    let limit = bound * bound * (1 + 1e-9);
    // Outward along the normal, a cell at a time, until nothing nearer can follow.
    for (let step = 0; step * CELL_MM - CELL_MM < best; step++) {
      const s = step * CELL_MM / mm, a = bin(px + s * dx, 0), b = bin(py + s * dy, 1), c = bin(pz + s * dz, 2);
      let runs = 0;
      for (let i = Math.max(0, a - 1); i <= a + 1 && i < nx; i++) for (let j = Math.max(0, b - 1); j <= b + 1 && j < ny; j++)
        for (let k = Math.max(0, c - 1); k <= c + 1 && k < nz; k++) {
          // What the step before went through holds nothing nearer any more.
          if (i <= a0 + 1 && i >= a0 - 1 && j <= b0 + 1 && j >= b0 - 1 && k <= c0 + 1 && k >= c0 - 1) continue;
          const key = (i * ny + j) * nz + k;
          if (start[key + 1] > start[key]) run[runs++] = key;
        }
      a0 = a; b0 = b; c0 = c;
      for (let r = 0; r < runs; r++) {
        const key = run[r], [x0, y0, z0, x1, y1, z1] = box.get(key)!;
        // A bucket wholly farther than the nearest so far, or wholly beside the way out, is passed over.
        const ex = apart(px, x0, x1) * mm, ey = apart(py, y0, y1) * mm, ez = apart(pz, z0, z1) * mm;
        if (ex * ex + ey * ey + ez * ez > limit) continue;
        const cx = ((x0 + x1) / 2 - px) * mm, cy = ((y0 + y1) / 2 - py) * mm, cz = ((z0 + z1) / 2 - pz) * mm;
        const radius = Math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2) * mm / 2;
        if (cx * dx + cy * dy + cz * dz - .7 * Math.sqrt(cx * cx + cy * cy + cz * cz) + 1.7 * radius < -1e-9) continue;
        for (let q = start[key], end = start[key + 1]; q < end; q++) {
          const x = (at[3 * q] - px) * mm, y = (at[3 * q + 1] - py) * mm, z = (at[3 * q + 2] - pz) * mm;
          const along = x * dx + y * dy + z * dz, d2 = x * x + y * y + z * z;
          if (!(along > 0) || d2 > limit || along * along < .49 * d2 * (1 - 1e-9)) continue;
          const d = Math.hypot(x, y, z);
          if (!(d > 0 && d < best) || along < .7 * d) continue;
          const tx = to[3 * q], ty = to[3 * q + 1], tz = to[3 * q + 2];
          if (tx * dx + ty * dy + tz * dz > -.3 * Math.hypot(tx, ty, tz)) continue;
          best = d;
          out[v] = order[q];
          limit = d * d * (1 + 1e-9);
        }
      }
    }
    if (out[v] >= 0) last = out[v];
  }
  return out;
}

/** Write the present distances (mm) into `gap`; a vertex facing nothing stands wide open. */
export function gapsOf(positions: ArrayLike<number>, facing: Int32Array, gap: Float32Array, mm = 1): Float32Array {
  for (let v = 0; v < facing.length; v++) {
    const w = facing[v];
    gap[v] = w < 0 ? 100 : mm * Math.hypot(positions[3 * w] - positions[3 * v], positions[3 * w + 1] - positions[3 * v + 1],
      positions[3 * w + 2] - positions[3 * v + 2]);
  }
  return gap;
}
