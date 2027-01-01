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
  margin = 1.6,
  sheetStep = 0.35;

function extent(t: number, step: number) {
  return Math.max(0, Math.min(1, (half + step / 2 - t) / step));
}

/** The lattice a surface is sampled on. */
interface Frame {
  origin: Point3;
  size: Point3;
}

/** A fitted surface with the lattice cube of each vertex. */
interface Leaf extends HeadGeometry {
  frame: Frame;
  cubes: Int32Array;
}

/** Given the `frame` of a larger surface, fit only `keys`, on the samples of that lattice. */
export function posedLeaf(
  keys: number[],
  centres: ReadonlyMap<number, Point3>,
  affine: Affine,
  layer: 'bone' | 'dura',
  fixed = false,
  frame?: Frame
): Leaf | undefined {
  const bone = layer === 'bone';
  const smoothing = bone ? 0.86 : 0.56,
    level = bone ? 0.22 : 0.24,
    inset = bone ? 0.01 : -0.06,
    outset = bone ? 0.25 : 0.12,
    step = bone ? 0.4 : fixed ? sheetStep : 0.25;
  if (!keys.length) return;
  let origin: Point3 = [Infinity, Infinity, Infinity];
  const hi = [-Infinity, -Infinity, -Infinity];
  for (const key of keys) {
    const centre = centres.get(key)!;
    for (let a = 0; a < 3; a++) {
      origin[a] = Math.min(origin[a], centre[a] - margin);
      hi[a] = Math.max(hi[a], centre[a] + margin);
    }
  }
  let size = hi.map((x, a) => 2 + Math.ceil((x - origin[a]) / step)) as Point3;
  let low: Point3 = [0, 0, 0];
  if (frame) {
    const from = origin;
    origin = frame.origin;
    low = from.map((x, a) => Math.max(0, Math.floor((x - origin[a]) / step))) as Point3;
    size = hi.map((x, a) => Math.min(frame.size[a], 2 + Math.ceil((x - origin[a]) / step)) - low[a]) as Point3;
  }
  const [nx, ny, nz] = size,
    [ox, oy, oz] = low,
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
          const index = ((i - ox) * ny + j - oy) * nz + k - oz;
          const a = Math.abs(step * i - x),
            b = Math.abs(step * j - y),
            c = Math.abs(step * k - z);
          field[index] = Math.max(field[index], extent(a, step) * extent(b, step) * extent(c, step));
          // Two cells can be equally near. Name the lower key whatever
          // order the piece was walked in.
          const inside = Math.fround(half - Math.max(a, b, c));
          if (inside > support[index] || (inside === support[index] && key < sample[index])) {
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
      for (let i = Math.max(ox, Math.ceil((x - 1) / step)); i <= Math.min(ox + nx - 1, (x + 1) / step); i++)
        for (let j = Math.max(oy, Math.ceil((y - 1) / step)); j <= Math.min(oy + ny - 1, (y + 1) / step); j++)
          for (let k = Math.max(oz, Math.ceil((z - 1) / step)); k <= Math.min(oz + nz - 1, (z + 1) / step); k++) {
            const index = ((i - ox) * ny + j - oy) * nz + k - oz;
            const gap = Math.max(Math.abs(i * step - x), Math.abs(j * step - y), Math.abs(k * step - z)) - 0.6;
            field[index] = Math.min(field[index], level + 0.5 * Math.max(support[index], gap));
          }
    }
  const faces: number[] = [],
    cubes: number[] = [];
  const {pos, tri, normals} = surfaceNets(
    {field, size, origin, low},
    level,
    true,
    (index) => {
      faces.push(sample[index], sample[index]);
    },
    cubes
  );
  if (!tri.length || !normals) return;
  const indices = Uint32Array.from(tri),
    cells = new Int32Array(pos.length / 3).fill(-1);
  for (let i = 0; i < tri.length; i++) cells[tri[i]] = faces[Math.floor(i / 3)];
  const original = Float32Array.from(pos, (v, i) => origin[i % 3] + step * v);
  const {offsets, neighbours, edges} = connections(indices, cells.length);
  let p = Float64Array.from(original),
    scratch = new Float64Array(p.length);
  for (let pass = 0; pass < (bone ? 12 : 42); pass++) {
    const alpha = pass % 2 ? (bone ? -0.22 : -0.51) : 0.6;
    for (let v = 0, i = 0; v < cells.length; v++, i += 3) {
      const start = offsets[v],
        end = offsets[v + 1],
        px = p[i],
        py = p[i + 1],
        pz = p[i + 2];
      let x = 0,
        y = 0,
        z = 0;
      for (let e = start; e < end; e++) {
        const j = neighbours[e];
        x += p[j];
        y += p[j + 1];
        z += p[j + 2];
      }
      const w = end > start ? alpha / (end - start) : 0,
        keep = end > start ? 1 - alpha : 1;
      scratch[i] = keep * px + w * x;
      scratch[i + 1] = keep * py + w * y;
      scratch[i + 2] = keep * pz + w * z;
    }
    [p, scratch] = [scratch, p];
  }
  const lit = displaySurfaceNormals(normals, indices, affine, 10, edges);
  if (!bone) for (let i = 0; i < p.length; i++) p[i] += 0.05 * lit[i];
  let lighting = lit;
  if (sheet) {
    const diffusion = Math.sqrt(1.1 * 1.1 - smoothing * smoothing) / step;
    gaussianBlur(sheet, size, diffusion);
    const light = fieldNormals({field: sheet, size, origin, low}, pos);
    for (let i = 0; i < light.length; i += 3) {
      const dot = light[i] * lit[i] + light[i + 1] * lit[i + 1] + light[i + 2] * lit[i + 2];
      if (dot <= 0) for (let k = i; k < i + 3; k++) light[k] = lit[k];
    }
    lighting = displaySurfaceNormals(light, indices, affine, 4, edges);
    fitSheet(p, lighting, edges, offsets, scratch);
  }
  const positions = Float32Array.from(p);
  protectRetainedFaces({positions: original, indices}, positions);
  return {
    positions,
    normals: lighting,
    indices,
    cells,
    faceCells: Int32Array.from(faces),
    frame: frame ?? {origin, size},
    cubes: Int32Array.from(cubes)
  };
}

/** The neighbours of each vertex of a closed, oriented surface, and each
 * edge once. Every edge runs in both directions, once per side, so the
 * half-edges that leave a vertex name each neighbour exactly once.
 * Entries are offsets into arrays of three numbers per vertex. */
function connections(t: Uint32Array, size: number) {
  const offsets = new Uint32Array(size + 1);
  for (const v of t) offsets[v + 1]++;
  for (let v = 0; v < size; v++) offsets[v + 1] += offsets[v];
  const next = offsets.slice(),
    neighbours = new Uint32Array(t.length),
    edges = new Uint32Array(t.length);
  let n = 0;
  for (let i = 0; i < t.length; i++) {
    const a = t[i],
      b = t[i % 3 === 2 ? i - 2 : i + 1];
    neighbours[next[a]++] = 3 * b;
    if (a < b) {
      edges[n++] = 3 * a;
      edges[n++] = 3 * b;
    }
  }
  return {offsets, neighbours, edges: edges.subarray(0, n)};
}

/** Fit a sheet to its continuous normal field. Each edge should lie in
 * the tangent plane at its midpoint. Distribute that error to the two
 * ends, keeping the edge's in-plane length. This rounds the outline
 * without the systematic loss of area of neighbour averaging. */
function fitSheet(p: Float64Array, n: Float32Array, edges: Uint32Array, offsets: Uint32Array, delta: Float64Array) {
  const initial = p.slice();
  // The normals stay put. Keep what each edge needs of them. Both of
  // its sides give the same correction, hence the factor of two.
  const sum = new Float64Array(2 * edges.length);
  for (let i = 0, j = 0; i < edges.length; i += 2, j += 4) {
    const a = edges[i],
      b = edges[i + 1];
    const x = (sum[j] = n[a] + n[b]),
      y = (sum[j + 1] = n[a + 1] + n[b + 1]),
      z = (sum[j + 2] = n[a + 2] + n[b + 2]);
    sum[j + 3] = 2 / Math.max(2, x * x + y * y + z * z);
  }
  for (let pass = 0; pass < 36; pass++) {
    delta.fill(0);
    for (let i = 0, j = 0; i < edges.length; i += 2, j += 4) {
      const a = edges[i],
        b = edges[i + 1];
      let x = sum[j],
        y = sum[j + 1],
        z = sum[j + 2];
      const q = (x * (p[b] - p[a]) + y * (p[b + 1] - p[a + 1]) + z * (p[b + 2] - p[a + 2])) * sum[j + 3];
      x *= q;
      y *= q;
      z *= q;
      delta[a] += x;
      delta[a + 1] += y;
      delta[a + 2] += z;
      delta[b] -= x;
      delta[b + 1] -= y;
      delta[b + 2] -= z;
    }
    for (let v = 0, i = 0; i < p.length; v++, i += 3) {
      const count = offsets[v + 1] - offsets[v];
      if (!count) continue;
      const w = 0.37 / count;
      p[i] += w * delta[i];
      p[i + 1] += w * delta[i + 1];
      p[i + 2] += w * delta[i + 2];
    }
  }
  for (let i = 0; i < p.length; i += 3) {
    let height = 0;
    for (let k = i; k < i + 3; k++) height += n[k] * (p[k] - initial[k]);
    const offset = Math.max(-0.18, Math.min(0.33, height + 0.05)) - height;
    for (let k = i; k < i + 3; k++) p[k] += offset * n[k];
  }
}

interface SheetPiece {
  cells: number[];
  gaps: number[];
  part: Leaf;
}

/** The fitted pieces of the last stationary membrane. Removing a cell
 * changes only the piece that held it. Every other piece keeps its
 * fitted surface instead of an identical second fit. */
export class SheetPieces {
  pieces = new Map<number, SheetPiece>();
  fit?: (part: HeadGeometry) => void;
  result?: HeadGeometry;
  /** Scratch marks, zero between calls. */
  marks = new Uint8Array(0);
}

// Distances in samples from the nearest changed cell. Beyond `core`, one
// lost cell moves no vertex of a full fit by a ten-thousandth of a
// sample. `halo` keeps the false edge of the window clear of the core.
const core = 8,
  halo = 8;

/** Fit a piece again only around the cells that changed, on the lattice
 * of its last full fit, and keep the rest of its surface. */
function refit(
  last: SheetPiece,
  cells: readonly number[],
  gaps: readonly number[],
  shape: Shape3,
  affine: Affine,
  fit?: (part: HeadGeometry) => void
): Leaf | undefined {
  const {part} = last,
    {frame} = part,
    changed: Point3[] = [];
  for (const [a, b] of [
    [last.cells, cells],
    [last.gaps, gaps]
  ] as const) {
    const before = new Set(a);
    for (const key of b) if (!before.delete(key)) changed.push(sourceVoxel(key, shape));
    for (const key of before) changed.push(sourceVoxel(key, shape));
  }
  const near = (x: number, y: number, z: number, r: number) => {
    for (const c of changed) {
      const a = x - c[0],
        b = y - c[1],
        d = z - c[2];
      if (a * a + b * b + d * d <= r * r) return true;
    }
    return false;
  };
  const lo = [Infinity, Infinity, Infinity],
    hi = [-Infinity, -Infinity, -Infinity],
    some: number[] = [],
    centres = new Map<number, Point3>();
  for (const key of cells) {
    const p = sourceVoxel(key, shape);
    for (let a = 0; a < 3; a++) {
      lo[a] = Math.min(lo[a], p[a]);
      hi[a] = Math.max(hi[a], p[a]);
    }
    if (near(p[0], p[1], p[2], core + halo)) {
      some.push(key);
      centres.set(key, p);
    }
  }
  const step = sheetStep;
  // A full fit starts its lattice at the outermost cells. When those go,
  // fit it all, so the lattice never depends on the order of the cuts.
  for (let a = 0; a < 3; a++)
    if (frame.origin[a] !== lo[a] - margin || frame.size[a] !== 2 + Math.ceil((hi[a] + margin - frame.origin[a]) / step)) return;
  if (!some.length || 2 * some.length > cells.length) return;
  for (const key of gaps) {
    const p = sourceVoxel(key, shape);
    if (near(p[0], p[1], p[2], core + halo + 2)) centres.set(key, p);
  }
  const patch = posedLeaf(some, centres, affine, 'dura', true, frame);
  if (!patch) return;
  fit?.(patch);
  const [fx, fy, fz] = frame.origin;
  const inCore = ({cubes}: Leaf) => {
    const on = new Uint8Array(cubes.length / 3);
    for (let v = 0; v < on.length; v++) {
      const x = fx + step * (cubes[3 * v] + 0.5),
        y = fy + step * (cubes[3 * v + 1] + 0.5),
        z = fz + step * (cubes[3 * v + 2] + 0.5);
      if (near(x, y, z, core)) on[v] = 1;
      // The corners of a face that starts inside can lie one cube out.
      else if (near(x, y, z, core + 2)) on[v] = 2;
    }
    return on;
  };
  const old = inCore(part),
    next = inCore(patch);
  const [, sy, sz] = frame.size,
    cube = (c: Int32Array, v: number) => (c[3 * v] * sy + c[3 * v + 1]) * sz + c[3 * v + 2];
  // Vertices inside the core come from the new fit, the rest from the last.
  const to = new Int32Array(old.length).fill(-1),
    from = new Int32Array(next.length).fill(-1),
    rim = new Map<number, number>(),
    fresh = new Map<number, number>();
  let points = 0;
  for (let v = 0; v < old.length; v++)
    if (old[v] !== 1) {
      to[v] = points;
      if (old[v]) rim.set(cube(part.cubes, v), points);
      points++;
    }
  const kept = points;
  for (let v = 0; v < next.length; v++) {
    if (next[v] === 1) {
      from[v] = points++;
      fresh.set(cube(patch.cubes, v), from[v]);
    } else if (next[v]) from[v] = rim.get(cube(patch.cubes, v)) ?? -1;
  }
  for (let v = 0; v < old.length; v++) if (old[v] === 1) to[v] = fresh.get(cube(part.cubes, v)) ?? -1;
  // A face belongs to the cube of its first corner.
  let count = 0;
  for (let f = 0; f < part.indices.length; f += 6) if (old[part.indices[f]] !== 1) count++;
  for (let f = 0; f < patch.indices.length; f += 6) if (next[patch.indices[f]] === 1) count++;
  const out: Leaf = {
    frame,
    positions: new Float32Array(3 * points),
    normals: new Float32Array(3 * points),
    cubes: new Int32Array(3 * points),
    cells: new Int32Array(points),
    indices: new Uint32Array(6 * count),
    faceCells: new Int32Array(2 * count)
  };
  let f = 0;
  const copy = ({positions, normals, cubes, cells, indices, faceCells}: Leaf, map: Int32Array, on: Uint8Array, inside: boolean) => {
    for (let v = 0; v < map.length; v++) {
      if ((on[v] === 1) !== inside) continue;
      const i = 3 * map[v],
        j = 3 * v;
      for (let a = 0; a < 3; a++) {
        out.positions[i + a] = positions[j + a];
        out.normals[i + a] = normals[j + a];
        out.cubes[i + a] = cubes[j + a];
      }
      out.cells[map[v]] = cells[v];
    }
    for (let at = 0; at < indices.length; at += 6) {
      if ((on[indices[at]] === 1) !== inside) continue;
      for (let k = 0; k < 6; k++) {
        const i = map[indices[at + k]];
        // The two fits disagree on the faces at the rim. Fit it all.
        if (i < 0) return false;
        out.indices[6 * f + k] = i;
      }
      out.faceCells[2 * f] = faceCells[at / 3];
      out.faceCells[2 * f + 1] = faceCells[at / 3 + 1];
      f++;
    }
    return true;
  };
  return points > kept && copy(part, to, old, false) && copy(patch, from, next, true) ? out : undefined;
}

const same = (a: readonly number[], b: readonly number[]) => a.length === b.length && a.every((v, i) => v === b[i]);

/** A thin membrane can turn through a full sample between two adjacent
 * columns. Use the same continuous exterior as the fold on the other
 * side of the opening. Work in connected pieces so cavities and the
 * distant opposite side of the head need no dense volume between them.
 * A gap the width of a whole sample separates two components.
 * `fit` finishes the lighting of each new piece. */
export function stationaryDura(
  keys: readonly number[],
  live: Uint8Array,
  shape: Shape3,
  affine: Affine,
  held = new SheetPieces(),
  fit?: (part: HeadGeometry) => void
): HeadGeometry | undefined {
  // The joined subcell boundary carries more detail than the
  // density field wherever a partial sample survives.
  for (const key of keys) if (live[key] === 2) return;
  const [nx, ny, nz] = shape;
  if (held.marks.length !== live.length) held.marks = new Uint8Array(live.length);
  if (held.fit !== fit) {
    held.fit = fit;
    held.pieces.clear();
    held.result = undefined;
  }
  // 1 waits for a piece, 2 is an opening. 3 is an opening already
  // recorded for the current piece.
  const {marks} = held,
    pieces = new Map<number, SheetPiece>();
  for (const key of keys) marks[key] = live[key] ? 1 : 2;
  let changed = !held.result,
    complete = true;
  for (const seed of keys) {
    if (marks[seed] !== 1) continue;
    marks[seed] = 0;
    const cells = [seed],
      gaps: number[] = [];
    for (const cell of cells) {
      const x = Math.floor(cell / (ny * nz)),
        y = Math.floor(cell / nz) % ny,
        z = cell % nz;
      for (let i = Math.max(0, x - 1); i <= Math.min(nx - 1, x + 1); i++)
        for (let j = Math.max(0, y - 1); j <= Math.min(ny - 1, y + 1); j++)
          for (let k = Math.max(0, z - 1); k <= Math.min(nz - 1, z + 1); k++) {
            const next = (i * ny + j) * nz + k;
            if (marks[next] === 1) {
              marks[next] = 0;
              cells.push(next);
            } else if (marks[next] === 2) {
              // Only adjacent holes can intersect this component's
              // support. A distant cut must not be copied to every piece.
              marks[next] = 3;
              gaps.push(next);
            }
          }
    }
    for (const key of gaps) marks[key] = 2;
    let piece = held.pieces.get(seed);
    if (!piece || !same(piece.cells, cells) || !same(piece.gaps, gaps)) {
      const last = piece ?? [...held.pieces.values()].find((p) => p.cells.includes(seed));
      let part = last && refit(last, cells, gaps, shape, affine, fit);
      if (!part) {
        const centres = new Map<number, Point3>();
        for (const list of [cells, gaps]) for (const key of list) centres.set(key, sourceVoxel(key, shape));
        part = posedLeaf(cells, centres, affine, 'dura', true);
        if (part) fit?.(part);
      }
      if (!part) {
        complete = false;
        break;
      }
      piece = {cells, gaps, part};
      changed = true;
    }
    pieces.set(seed, piece);
  }
  for (const key of keys) marks[key] = 0;
  if (!complete || !pieces.size) {
    held.pieces.clear();
    held.result = undefined;
    return;
  }
  changed ||= pieces.size !== held.pieces.size;
  held.pieces = pieces;
  if (!changed) return held.result;
  let points = 0,
    count = 0;
  for (const {part} of pieces.values()) {
    points += part.cells.length;
    count += part.faceCells.length;
  }
  const positions = new Float32Array(3 * points),
    normals = new Float32Array(3 * points),
    cells = new Int32Array(points);
  const indices = new Uint32Array(3 * count),
    faceCells = new Int32Array(count);
  let vertex = 0,
    face = 0;
  for (const {part} of pieces.values()) {
    positions.set(part.positions, 3 * vertex);
    normals.set(part.normals, 3 * vertex);
    cells.set(part.cells, vertex);
    faceCells.set(part.faceCells, face);
    for (let k = 0; k < part.indices.length; k++) indices[3 * face + k] = part.indices[k] + vertex;
    vertex += part.cells.length;
    face += part.faceCells.length;
  }
  return (held.result = {positions, normals, cells, indices, faceCells, conforming: true, finished: !!fit});
}
