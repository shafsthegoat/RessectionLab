/** A one-sample membrane bends over itself. Rest-frame tangents can be
 * discontinuous at the hinge. Fit the exterior directly to the current
 * centres instead. Keep each connected component and its owners separate. */
import type {Point3, Shape3, Affine} from './coordinates.ts';
import {sourceVoxel} from './exposureAnatomy.ts';
import {displaySurfaceNormals} from './displaySurfaceNormals.ts';
import {fieldNormals, gaussianBlur, surfaceNets} from './liquidBody.ts';
import {protectRetainedFaces} from './retainedSurface.ts';
import type {HeadGeometry} from './retainedHead.ts';

// Distances are in sample coordinates, the frame of the retained boxes.
// Keep the shell between an inset and an outset of the true sample union.
// Away from those bounds use a continuous, filtered fraction of occupancy.
const half = 0.5,
  margin = 1.6;

function extent(t: number, step: number) {
  return Math.max(0, Math.min(1, (half + step / 2 - t) / step));
}

export function posedLeaf(
  keys: number[],
  centres: ReadonlyMap<number, Point3>,
  affine: Affine,
  layer: 'bone' | 'dura',
  fixed = false
): HeadGeometry | undefined {
  const bone = layer === 'bone';
  const smoothing = bone ? 0.86 : 0.56,
    level = bone ? 0.22 : 0.24,
    inset = bone ? 0.01 : -0.06,
    outset = bone ? 0.25 : 0.12,
    step = bone ? 0.4 : fixed ? 0.35 : 0.25;
  if (!keys.length) return;
  const origin: Point3 = [Infinity, Infinity, Infinity];
  const hi = [-Infinity, -Infinity, -Infinity];
  for (const key of keys) {
    const centre = centres.get(key)!;
    for (let a = 0; a < 3; a++) {
      origin[a] = Math.min(origin[a], centre[a] - margin);
      hi[a] = Math.max(hi[a], centre[a] + margin);
    }
  }
  const size = hi.map((x, a) => 2 + Math.ceil((x - origin[a]) / step)) as Point3;
  const [nx, ny, nz] = size,
    length = nx * ny * nz;
  // If a large, sparse fold wouldn't fit, use its connected source
  // boundary with the same local transport as the other tissue.
  if (length > 5_000_000) return;
  const field = new Float32Array(length);
  const support = new Float32Array(length).fill(-2),
    sample = new Int32Array(length).fill(-1);
  const reach = half + step + outset;
  for (const key of keys) {
    const [x, y, z] = centres.get(key)!.map((v, a) => v - origin[a]);
    for (let i = Math.ceil((x - reach) / step); i <= (x + reach) / step; i++)
      for (let j = Math.ceil((y - reach) / step); j <= (y + reach) / step; j++)
        for (let k = Math.ceil((z - reach) / step); k <= (z + reach) / step; k++) {
          const index = (i * ny + j) * nz + k;
          const a = Math.abs(step * i - x),
            b = Math.abs(step * j - y),
            c = Math.abs(step * k - z);
          field[index] = Math.max(field[index], extent(a, step) * extent(b, step) * extent(c, step));
          const inside = half - Math.max(a, b, c);
          if (inside > support[index]) {
            support[index] = inside;
            sample[index] = key;
          }
        }
  }
  gaussianBlur(field, size, smoothing / step);
  // The clamp below keeps the reconstructed surface close to the contact
  // body. It must not emboss the box corners into the lighting normal.
  const sheet = bone ? undefined : field.slice();
  for (let i = 0; i < length; i++) {
    field[i] = Math.max(0, Math.min(Math.max(field[i], level + 0.5 * (support[i] - inset)), level + 0.5 * (support[i] + outset)));
  }
  // A tissue sample removed from the centre of a bent sheet can
  // leave a hole narrower than the filter. Keep the true zero crossing
  // near every such centre. Overlapping *retained* cells still win.
  const material = new Set(keys);
  for (const [key, centre] of centres)
    if (!material.has(key)) {
      const [x, y, z] = centre.map((v, a) => v - origin[a]);
      for (let i = Math.max(0, Math.ceil((x - 1) / step)); i <= Math.min(nx - 1, (x + 1) / step); i++)
        for (let j = Math.max(0, Math.ceil((y - 1) / step)); j <= Math.min(ny - 1, (y + 1) / step); j++)
          for (let k = Math.max(0, Math.ceil((z - 1) / step)); k <= Math.min(nz - 1, (z + 1) / step); k++) {
            const index = (i * ny + j) * nz + k;
            const gap = Math.max(Math.abs(i * step - x), Math.abs(j * step - y), Math.abs(k * step - z)) - 0.6;
            field[index] = Math.min(field[index], level + 0.5 * Math.max(support[index], gap));
          }
    }
  const faces: number[] = [];
  const {pos, tri, normals} = surfaceNets({field, size, origin}, level, true, (index) => {
    faces.push(sample[index], sample[index]);
  });
  if (!tri.length || !normals) return;
  const indices = Uint32Array.from(tri),
    cells = new Int32Array(pos.length / 3).fill(-1);
  for (let i = 0; i < tri.length; i++) cells[tri[i]] = faces[Math.floor(i / 3)];
  let p = Float32Array.from(pos, (v, i) => origin[i % 3] + step * v),
    scratch = p.slice();
  const original = p.slice();
  const adjacent = new Int32Array(cells.length);
  for (const v of indices) adjacent[v]++;
  for (let pass = 0; pass < (bone ? 12 : 42); pass++) {
    const alpha = pass % 2 ? (bone ? -0.22 : -0.51) : 0.6;
    scratch.fill(0);
    for (let i = 0; i < indices.length; i += 3) {
      const a = 3 * indices[i],
        b = 3 * indices[i + 1],
        c = 3 * indices[i + 2];
      for (let k = 0; k < 3; k++) {
        scratch[a + k] += p[b + k] + p[c + k];
        scratch[b + k] += p[c + k] + p[a + k];
        scratch[c + k] += p[a + k] + p[b + k];
      }
    }
    for (let i = 0; i < p.length; i++) {
      const w = adjacent[Math.floor(i / 3)];
      scratch[i] = w ? (1 - alpha) * p[i] + (0.5 * alpha * scratch[i]) / w : p[i];
    }
    [p, scratch] = [scratch, p];
  }
  const lit = displaySurfaceNormals(normals, indices, affine, 10);
  if (!bone) for (let i = 0; i < p.length; i++) p[i] += 0.05 * lit[i];
  let lighting = lit;
  if (sheet) {
    const diffusion = Math.sqrt(1.1 * 1.1 - smoothing * smoothing) / step;
    gaussianBlur(sheet, size, diffusion);
    const light = fieldNormals({field: sheet, size, origin}, pos);
    for (let i = 0; i < light.length; i += 3) {
      const dot = light[i] * lit[i] + light[i + 1] * lit[i + 1] + light[i + 2] * lit[i + 2];
      if (dot <= 0) for (let k = i; k < i + 3; k++) light[k] = lit[k];
    }
    lighting = displaySurfaceNormals(light, indices, affine, 4);
    fitSheet(p, lighting, indices, adjacent, scratch);
  }
  protectRetainedFaces({positions: original, indices}, p);
  return {positions: p, normals: lighting, indices, cells, faceCells: Int32Array.from(faces)};
}

/** Fit a sheet to its continuous normal field. Each edge should lie in
 * the tangent plane at its midpoint. Distribute that error to the two
 * ends, keeping the edge's in-plane length. This rounds the outline
 * without the systematic loss of area of neighbour averaging. */
function fitSheet(p: Float32Array, n: Float32Array, t: Uint32Array, count: Int32Array, delta: Float32Array) {
  const initial = p.slice();
  for (let pass = 0; pass < 36; pass++) {
    delta.fill(0);
    for (let i = 0; i < t.length; i++) {
      const a = 3 * t[i],
        b = 3 * t[i % 3 === 2 ? i - 2 : i + 1];
      const x = n[a] + n[b],
        y = n[a + 1] + n[b + 1],
        z = n[a + 2] + n[b + 2];
      const length2 = x * x + y * y + z * z;
      const q = (x * (p[b] - p[a]) + y * (p[b + 1] - p[a + 1]) + z * (p[b + 2] - p[a + 2])) / Math.max(2, length2);
      delta[a] += x * q;
      delta[b] -= x * q;
      delta[a + 1] += y * q;
      delta[b + 1] -= y * q;
      delta[a + 2] += z * q;
      delta[b + 2] -= z * q;
    }
    for (let v = 0; v < count.length; v++)
      if (count[v]) {
        const w = 0.37 / count[v];
        for (let i = 3 * v; i < 3 * v + 3; i++) p[i] += w * delta[i];
      }
  }
  for (let i = 0; i < p.length; i += 3) {
    let height = 0;
    for (let k = i; k < i + 3; k++) height += n[k] * (p[k] - initial[k]);
    const offset = Math.max(-0.18, Math.min(0.33, height + 0.05)) - height;
    for (let k = i; k < i + 3; k++) p[k] += offset * n[k];
  }
}

/** A thin membrane can turn through a full sample between two adjacent
 * columns. Use the same continuous exterior as the fold on the other
 * side of the opening. Work in connected pieces so cavities and the
 * distant opposite side of the head need no dense volume between them.
 * A gap the width of a whole sample separates two components. */
export function stationaryDura(
  keys: readonly number[],
  live: Uint8Array,
  shape: Shape3,
  affine: Affine
): HeadGeometry | undefined {
  const waiting = new Set<number>(),
    lost = new Map<number, Point3>();
  for (const key of keys) {
    // The joined subcell boundary carries more detail than the
    // density field wherever a partial sample survives.
    if (live[key] === 2) return;
    if (live[key]) waiting.add(key);
    else lost.set(key, sourceVoxel(key, shape));
  }
  const parts: HeadGeometry[] = [];
  let points = 0,
    count = 0;
  for (const seed of waiting) {
    waiting.delete(seed);
    const cells = [seed],
      centres = new Map<number, Point3>();
    for (const cell of cells) {
      const p = sourceVoxel(cell, shape);
      centres.set(cell, p);
      for (let i = Math.max(0, p[0] - 1); i <= Math.min(shape[0] - 1, p[0] + 1); i++)
        for (let j = Math.max(0, p[1] - 1); j <= Math.min(shape[1] - 1, p[1] + 1); j++)
          for (let k = Math.max(0, p[2] - 1); k <= Math.min(shape[2] - 1, p[2] + 1); k++) {
            const next = (i * shape[1] + j) * shape[2] + k;
            if (waiting.delete(next)) cells.push(next);
            // Only adjacent holes can intersect this component's
            // support. A distant cut must not be copied to every piece.
            const gap = lost.get(next);
            if (gap) centres.set(next, gap);
          }
    }
    const part = posedLeaf(cells, centres, affine, 'dura', true);
    if (!part) return;
    points += part.cells.length;
    count += part.faceCells.length;
    parts.push(part);
  }
  if (!parts.length) return;
  const positions = new Float32Array(3 * points),
    normals = new Float32Array(3 * points),
    cells = new Int32Array(points);
  const indices = new Uint32Array(3 * count),
    faceCells = new Int32Array(count);
  let vertex = 0,
    face = 0;
  for (const part of parts) {
    positions.set(part.positions, 3 * vertex);
    normals.set(part.normals, 3 * vertex);
    cells.set(part.cells, vertex);
    faceCells.set(part.faceCells, face);
    for (let k = 0; k < part.indices.length; k++) indices[3 * face + k] = part.indices[k] + vertex;
    vertex += part.cells.length;
    face += part.faceCells.length;
  }
  return {positions, normals, cells, indices, faceCells, conforming: true};
}
