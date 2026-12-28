/** How far a cut stands open at each point of its wall: the distance to the facing point of the opposite lip.
 * The partners are found once on the wall at rest; the distance follows the wall as tissue is drawn apart. */
const CELL_MM = 1, REACH_MM = 3;

/** Per vertex the facing vertex of the opposite wall (-1: none within reach). Normals point out of the tissue; `mm` is the
 * length of one position unit. */
export function facingVertices(positions: ArrayLike<number>, normals: ArrayLike<number>, mm = 1): Int32Array {
  const count = positions.length / 3, out = new Int32Array(count).fill(-1), bins = new Map<string, number[]>();
  const bin = (v: number, axis: number) => Math.floor(positions[3 * v + axis] * mm / CELL_MM);
  for (let v = 0; v < count; v++) {
    const key = `${bin(v, 0)},${bin(v, 1)},${bin(v, 2)}`, list = bins.get(key);
    if (list) list.push(v); else bins.set(key, [v]);
  }
  const reach = Math.ceil(REACH_MM / CELL_MM);
  for (let v = 0; v < count; v++) {
    const nx = normals[3 * v], ny = normals[3 * v + 1], nz = normals[3 * v + 2], length = Math.hypot(nx, ny, nz);
    if (!(length > 0)) continue;
    const a = bin(v, 0), b = bin(v, 1), c = bin(v, 2);
    let best = REACH_MM;
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) for (let k = -reach; k <= reach; k++) {
      const list = bins.get(`${a + i},${b + j},${c + k}`);
      if (list) for (const w of list) {
        const x = (positions[3 * w] - positions[3 * v]) * mm, y = (positions[3 * w + 1] - positions[3 * v + 1]) * mm,
          z = (positions[3 * w + 2] - positions[3 * v + 2]) * mm, d = Math.hypot(x, y, z);
        if (!(d > 0 && d < best) || (x * nx + y * ny + z * nz) < .7 * d * length) continue;
        const facing = normals[3 * w] * nx + normals[3 * w + 1] * ny + normals[3 * w + 2] * nz;
        if (facing > -.3 * length * Math.hypot(normals[3 * w], normals[3 * w + 1], normals[3 * w + 2])) continue;
        best = d;
        out[v] = w;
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
