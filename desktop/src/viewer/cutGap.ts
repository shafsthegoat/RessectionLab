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
  // Buckets as linked lists: `head` by cell, `next` by vertex.
  const head = new Map<number, number>(), next = new Int32Array(count).fill(-1);
  const bin = (value: number, axis: number) => Math.floor((value - low[axis]) * scale) + 1;
  const key = (a: number, b: number, c: number) => (a * ny + b) * nz + c;
  for (let v = 0; v < count; v++) {
    const at = key(bin(positions[3 * v], 0), bin(positions[3 * v + 1], 1), bin(positions[3 * v + 2], 2));
    next[v] = head.get(at) ?? -1;
    head.set(at, v);
  }
  for (let v = 0; v < count; v++) {
    const length = Math.hypot(normals[3 * v], normals[3 * v + 1], normals[3 * v + 2]);
    if (!(length > 0)) continue;
    const px = positions[3 * v], py = positions[3 * v + 1], pz = positions[3 * v + 2],
      nx = normals[3 * v] / length, ny_ = normals[3 * v + 1] / length, nz_ = normals[3 * v + 2] / length;
    let best = REACH_MM;
    // Outward along the normal, a cell at a time, until nothing nearer can follow.
    for (let step = 0; step * CELL_MM - CELL_MM < best; step++) {
      const s = step * CELL_MM / mm, a = bin(px + s * nx, 0), b = bin(py + s * ny_, 1), c = bin(pz + s * nz_, 2);
      for (let i = a - 1; i <= a + 1; i++) for (let j = b - 1; j <= b + 1; j++) for (let k = c - 1; k <= c + 1; k++) {
        if (i < 0 || j < 0 || k < 0 || j >= ny || k >= nz) continue;
        for (let w = head.get(key(i, j, k)) ?? -1; w >= 0; w = next[w]) {
          const x = (positions[3 * w] - px) * mm, y = (positions[3 * w + 1] - py) * mm, z = (positions[3 * w + 2] - pz) * mm, d = Math.hypot(x, y, z);
          if (!(d > 0 && d < best) || x * nx + y * ny_ + z * nz_ < .7 * d) continue;
          const facing = normals[3 * w] * nx + normals[3 * w + 1] * ny_ + normals[3 * w + 2] * nz_;
          if (facing > -.3 * Math.hypot(normals[3 * w], normals[3 * w + 1], normals[3 * w + 2])) continue;
          best = d;
          out[v] = w;
        }
      }
    }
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
