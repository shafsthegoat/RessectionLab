/** Reconstruct a continuous display surface from the retained boundary.
 * The cells, face provenance, cut masks and the pose of each body remain
 * the engine's. Rendering and ray queries consume the same moved vertices. */
import {inverseAffine, transformPoint, type Affine, type Shape3} from './coordinates.ts';
import {transportVertices, voxelToRas, type CellMotion} from './sourceSurfaceGeometry.ts';
import {sincCoefficients, SURFACE_POLICY} from './surfacePolicy.ts';
import {smoothRetainedNormals} from './retainedNormals.ts';
import {indexedSurfaceNormals} from './surfaceNormals.ts';
import {displaySurfaceNormals} from './displaySurfaceNormals.ts';
import type {HeadGeometry} from './retainedHead.ts';

export type BodyMotion = CellMotion & {byId: ReadonlyMap<number, number>};

/** Perimeter neighbours of the exposed quads. Counting triangle diagonals
 * biases the curves towards the arbitrary diagonal used to draw each quad. */
function perimeter(t: Uint32Array, size: number) {
  const offsets = new Uint32Array(size + 1);
  for (let i = 0; i < t.length; i += 6) {
    offsets[t[i] + 1] += 2;
    offsets[t[i + 1] + 1] += 2;
    offsets[t[i + 2] + 1] += 2;
    offsets[t[i + 5] + 1] += 2;
  }
  for (let i = 1; i <= size; i++) offsets[i] += offsets[i - 1];
  const next = offsets.slice(),
    adjacent = new Uint32Array(offsets[size]);
  for (let i = 0; i < t.length; i += 6) {
    const a = t[i],
      b = t[i + 1],
      c = t[i + 2],
      d = t[i + 5];
    adjacent[next[a]++] = b;
    adjacent[next[b]++] = c;
    adjacent[next[c]++] = d;
    adjacent[next[d]++] = a;
    adjacent[next[a]++] = d;
    adjacent[next[b]++] = a;
    adjacent[next[c]++] = b;
    adjacent[next[d]++] = c;
  }
  // A single edge next to a partially cut cell can meet several
  // shorter ones. Keep the endpoints of these unmatched segments
  // fixed so both sides continue to trace the same straight line.
  const seam = new Uint8Array(size);
  for (let v = 0; v < size; v++) {
    const end = offsets[v + 1];
    for (let i = offsets[v]; i < end; i++) {
      let count = 0;
      for (let j = offsets[v]; j < end; j++) if (adjacent[i] === adjacent[j]) count++;
      if (count !== 2) {
        seam[v] = 1;
        break;
      }
    }
  }
  return {offsets, adjacent, seam};
}

/** Windowed sinc in the same patient frame and with the same pass band
 * as source anatomy. Limit travel in mm even on an oblique affine. */
function fair({positions: p, indices: t, cells, normals}: HeadGeometry, affine: Affine) {
  const {offsets, adjacent, seam} = perimeter(t, cells.length);
  const c = sincCoefficients('context');
  let prev = Float64Array.from(p),
    curr = new Float64Array(p.length),
    scratch = new Float64Array(p.length);
  const filtered = new Float64Array(p.length);
  for (let i = 0; i < p.length; i++) filtered[i] = c[0] * p[i];
  for (let j = 1; j < c.length; j++) {
    for (let v = 0; v < cells.length; v++) {
      const start = offsets[v],
        end = offsets[v + 1],
        inv = 1 / (end - start);
      if (seam[v] || start === end) {
        for (let k = 3 * v; k < 3 * v + 3; k++) scratch[k] = filtered[k] = p[k];
        continue;
      }
      let x = 0,
        y = 0,
        z = 0;
      for (let e = start; e < end; e++) {
        const i = 3 * adjacent[e];
        x += prev[i];
        y += prev[i + 1];
        z += prev[i + 2];
      }
      const i = 3 * v;
      scratch[i] = j === 1 ? x * inv : 2 * x * inv - curr[i];
      scratch[i + 1] = j === 1 ? y * inv : 2 * y * inv - curr[i + 1];
      scratch[i + 2] = j === 1 ? z * inv : 2 * z * inv - curr[i + 2];
      filtered[i] += c[j] * scratch[i];
      filtered[i + 1] += c[j] * scratch[i + 1];
      filtered[i + 2] += c[j] * scratch[i + 2];
    }
    [curr, prev, scratch] = [prev, scratch, curr];
  }
  const bound = travelLimit(affine);
  const next = Float32Array.from(filtered);
  limitTravel(p, next, affine, Math.min(0.62, bound), normals);
  return {next, offsets, adjacent, seam, bound};
}

function travelLimit(affine: Affine) {
  const h =
    1 /
    Math.max(
      ...inverseAffine(affine)
        .slice(0, 3)
        .map((row) => Math.hypot(...row.slice(0, 3)))
    );
  const policy = SURFACE_POLICY.native;
  return Math.min(policy.contextMaximumMm, h * policy.contextVoxelAltitudes);
}

// Limit the combined result too. Re-centering or a coherent cut contour
// may have moved a vertex beyond the first, filtered displacement.
function limitTravel(p: Float32Array, filtered: Float32Array, affine: Affine, bound: number, normals?: Float32Array) {
  const [a, b, d] = affine;
  for (let i = 0; i < p.length; i += 3) {
    const x = filtered[i] - p[i],
      y = filtered[i + 1] - p[i + 1],
      z = filtered[i + 2] - p[i + 2];
    const mm = Math.hypot(a[0] * x + a[1] * y + a[2] * z, b[0] * x + b[1] * y + b[2] * z, d[0] * x + d[1] * y + d[2] * z);
    const inward = normals && x * normals[i] + y * normals[i + 1] + z * normals[i + 2] < 0;
    const limit = inward ? 0.8 * bound : bound;
    const w = mm > limit ? limit / mm : 1;
    filtered[i] = p[i] + w * x;
    filtered[i + 1] = p[i + 1] + w * y;
    filtered[i + 2] = p[i + 2] + w * z;
  }
}

function faceVector(p: Float32Array, a: number, b: number, c: number, out: Float64Array) {
  const x = p[b] - p[a],
    y = p[b + 1] - p[a + 1],
    z = p[b + 2] - p[a + 2];
  const u = p[c] - p[a],
    v = p[c + 1] - p[a + 1],
    w = p[c + 2] - p[a + 2];
  out[0] = y * w - z * v;
  out[1] = z * u - x * w;
  out[2] = x * v - y * u;
}

/** Repair only triangles whose area in the plane of their source face
 * falls below the common display floor. Find the first safe interpolation
 * to within 1/1024 of the displacement. An unconditional half-step would
 * put alternating corners on different curves at a cut. */
export function protectRetainedFaces(part: Pick<HeadGeometry, 'positions' | 'indices'>, next: Float32Array) {
  const {positions: p, indices: t} = part;
  const n = new Float64Array(3),
    m = new Float64Array(3);
  const trial = new Float32Array(9);
  const dot = () => m[0] * n[0] + m[1] * n[1] + m[2] * n[2];
  const updates = new Map<number, number>();
  for (let pass = 0; ; pass++) {
    for (let f = 0; f < t.length; f += 3) {
      const a = 3 * t[f],
        b = 3 * t[f + 1],
        c = 3 * t[f + 2];
      faceVector(p, a, b, c, n);
      faceVector(next, a, b, c, m);
      const floor = SURFACE_POLICY.minimumFaceAreaRatio * (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
      if (dot() >= floor) continue;
      let lo = 0,
        hi = 1;
      if (pass < 4)
        for (let j = 0; j < 10; j++) {
          const w = 0.5 * (lo + hi);
          for (let k = 0; k < 3; k++) {
            trial[k] = p[a + k] + w * (next[a + k] - p[a + k]);
            trial[k + 3] = p[b + k] + w * (next[b + k] - p[b + k]);
            trial[k + 6] = p[c + k] + w * (next[c + k] - p[c + k]);
          }
          faceVector(trial, 0, 3, 6, m);
          if (dot() >= floor) lo = w;
          else hi = w;
        }
      for (const v of [a, b, c]) updates.set(v, Math.min(lo, updates.get(v) ?? 1));
    }
    if (!updates.size) return;
    for (const [v, w] of updates) for (let i = v; i < v + 3; i++) next[i] = p[i] + w * (next[i] - p[i]);
    updates.clear();
  }
}

/** Average the transforms of incident face owners only. A vertex on a
 * torn fragment cannot bind across a gap to a nearby but unrelated cell. */
function carry(part: HeadGeometry, next: Float32Array, motion: BodyMotion, affine: Affine) {
  const {cells, faceCells, indices} = part;
  const offsets = new Uint32Array(cells.length + 1);
  // One contribution per incident quad. Counting its triangles would
  // give twice the weight to the two ends of an arbitrary diagonal.
  const corners = [0, 1, 2, 5];
  for (let first = 0; first < indices.length; first += 6) {
    for (const k of corners) offsets[indices[first + k] + 1]++;
  }
  for (let i = 1; i < offsets.length; i++) offsets[i] += offsets[i - 1];
  const count = offsets[cells.length],
    cursor = offsets.slice();
  const anchors = new Uint32Array(count),
    weights = new Float32Array(count);
  for (let first = 0; first < indices.length; first += 6) {
    const id = motion.byId.get(faceCells[first / 3]);
    if (id === undefined) throw Error('Missing tissue in the accepted flap pose');
    for (const k of corners) {
      const v = indices[first + k],
        j = cursor[v]++;
      anchors[j] = id;
      weights[j] = 1 / (offsets[v + 1] - offsets[v]);
    }
  }
  transportVertices({offsets, anchors, weights, unbound: 0}, motion, voxelToRas(next, affine), null, affine, next, null);
}

const unit = (x: number) => Math.min(1, Math.max(0, x));

/** Where a cut passes through the vault, all layers share one contour.
 * Fit it to the column occupancy at half thickness. Only use this curve
 * on a coherent run of open columns. Opposing gradients cancel inside a
 * narrow slot, where the original wall and the depth of its floor matter.
 * The cut never changes which cells or triangles survive. */
export function openingRim(shape: Shape3, keys: readonly number[], missing: ReadonlySet<number>, bone: boolean) {
  const [nx, ny, nz] = shape;
  const total = new Uint16Array(nx * ny),
    live = new Uint16Array(nx * ny);
  const inner = new Uint16Array(nx * ny).fill(nz),
    outer = new Int32Array(nx * ny).fill(-1);
  const lo = inner.slice(),
    hi = outer.slice();
  // A column through an opening can also intersect the far side of the
  // skull. Only include the slab around the cut, with room for table
  // thickness and the support of the contour filter on either side.
  let low = nz,
    high = -1;
  for (const key of missing) {
    low = Math.min(low, (key % nz) - 14);
    high = Math.max(high, (key % nz) + 14);
  }
  for (const key of keys) {
    const id = Math.floor(key / nz),
      z = key % nz;
    if (z < low || z > high) continue;
    total[id]++;
    inner[id] = Math.min(inner[id], z);
    outer[id] = Math.max(outer[id], z);
    if (missing.has(key)) continue;
    live[id]++;
    lo[id] = Math.min(lo[id], z);
    hi[id] = Math.max(hi[id], z);
  }
  // In a Gaussian-smoothed half plane the gradient at the boundary
  // has magnitude 1/(sigma*sqrt(2*pi)). Its ratio to the measured
  // gradient supplies both a length scale and a test of coherence.
  const sigma = bone ? 1.6 : 2,
    scale = sigma * Math.sqrt(2 * Math.PI);
  return (p: Float32Array, out: Float32Array) => {
    for (let i = 0; i < p.length; i += 3) {
      const x = p[i],
        y = p[i + 1],
        z = p[i + 2],
        a = Math.floor(x),
        b = Math.floor(y);
      if (a < 0 || b < 0 || a + 1 >= nx || b + 1 >= ny) continue;
      if (z < low || z > high) continue;
      let cut = 0,
        columns = 0,
        through = false,
        local = false;
      for (let u = a; u <= a + 1; u++)
        for (let v = b; v <= b + 1; v++) {
          const k = u * ny + v;
          through ||= !live[k] && !!total[k];
          local ||= !!live[k] && z >= lo[k] - 0.5 && z <= hi[k] + 0.5;
          if (live[k]) columns++;
          if (live[k] < total[k] && (z < lo[k] - 0.5 || z > hi[k] + 0.5)) cut++;
        }
      if (!columns || !cut || cut === 4) continue;
      let throughMass = 0,
        dy = 0,
        dx = 0,
        uy = 0,
        ux = 0,
        mass = 0,
        weight = 0,
        top = 0,
        bottom = 0;
      for (let u = Math.max(0, a - 6); u <= Math.min(nx - 1, a + 7); u++) {
        for (let v = Math.max(0, b - 6); v <= Math.min(ny - 1, b + 7); v++) {
          const h = u - x,
            k = v - y,
            id = u * ny + v;
          if (!total[id]) continue;
          const w = Math.exp((-0.5 * (h * h + k * k)) / (sigma * sigma));
          weight += w;
          if (live[id] * 2 >= total[id]) {
            mass += w;
            dx -= h * w;
            dy -= k * w;
          }
          if (live[id]) {
            throughMass += w;
            ux -= h * w;
            uy -= k * w;
          }
          top += w * (outer[id] + 0.5);
          bottom += w * (inner[id] - 0.5);
        }
      }
      if (!weight) continue;
      const length = Math.hypot(dx, dy),
        ratio = scale / (sigma * sigma * weight);
      const gradient = Math.hypot(ux, uy) * ratio;
      const fit = bone
        ? unit((length * ratio - 0.9) / 0.08) * unit((gradient - 0.5) / 0.22)
        : unit((length * ratio - 0.84) / 0.13) * unit((gradient - 0.78) / 0.14);
      if (fit) {
        const distance = Math.max(-0.68, Math.min(0.68, (mass / weight - 0.5) * scale)) + (bone ? 0.115 : 0.08);
        out[i] += fit * (x + (dx * distance) / length - out[i]);
        out[i + 1] += fit * (y + (dy * distance) / length - out[i + 1]);
        // Blend at the ends of a wall only. Never snap the interior
        // of the wall to either of the two pre-cut tables.
        const topDelta = top / weight - z,
          baseDelta = bottom / weight - z;
        const shift = Math.abs(topDelta) < Math.abs(baseDelta) ? topDelta + 0.08 : baseDelta - 0.08;
        out[i + 2] += 0.6 * fit * unit(1.6 - Math.abs(shift)) * (Math.max(-0.54, Math.min(0.54, shift)) + z - out[i + 2]);
      }
      // On a bevel the hole through the inner table differs from
      // the outline at half thickness. Fit the surviving thin lip to
      // its own contour. Retain some of the local face fit on the
      // bevel and taper it into the thicker upper wall over one sample.
      if (bone && local && through && gradient > 0.38) {
        const w = unit((gradient - 0.38) / 0.38);
        const distance = Math.min(0.68, Math.max(-0.68, (throughMass / weight - 0.5) * scale + 0.08));
        const inset = bottom / weight - z;
        const r = 0.88 * w * unit(2.5 - Math.abs(inset));
        const length = Math.hypot(ux, uy);
        out[i] += r * (x + (ux * distance) / length - out[i]);
        out[i + 1] += r * (y + (uy * distance) / length - out[i + 1]);
        if (Math.abs(inset) < 1.4) out[i + 2] += r * 0.6 * (z + Math.max(-0.52, Math.min(0.52, inset)) - out[i + 2]);
      }
    }
  };
}

/** A mask can put a short edge across part of a longer edge. Insert
 * the short edge's existing vertex into the opposing triangle before
 * fitting the membrane. An edge cannot then open into a hairline crack.
 * The two triangles inherit the same material as their parent. */
function joinEdges(part: HeadGeometry, seam: Uint8Array, n: number) {
  const {positions: p, indices: t, faceCells: owners} = part;
  const points = new Map<string, number>();
  const id = (x: number, y: number, z: number) => Math.round(n * x) + ',' + Math.round(n * y) + ',' + Math.round(n * z);
  for (let v = 0; v < seam.length; v++)
    if (seam[v]) {
      const i = 3 * v;
      points.set(id(p[i], p[i + 1], p[i + 2]), v);
    }
  if (!points.size) return;
  const triangles: number[] = [],
    cells: number[] = [];
  function split(a: number, b: number, c: number, owner: number) {
    if (seam[a] + seam[b] + seam[c] >= 2) {
      for (let j = 0; j < 3; j++) {
        if (seam[a] && seam[b]) {
          const i = 3 * a,
            k = 3 * b;
          const x = p[k] - p[i],
            y = p[k + 1] - p[i + 1],
            z = p[k + 2] - p[i + 2];
          // Only a side of the quad, never a triangulation diagonal.
          if (+(x !== 0) + +(y !== 0) + +(z !== 0) === 1) {
            const steps = Math.round(n * (Math.abs(x) + Math.abs(y) + Math.abs(z)));
            for (let s = 1; s < steps; s++) {
              const w = s / steps;
              const v = points.get(id(p[i] + x * w, p[i + 1] + y * w, p[i + 2] + z * w));
              if (v === undefined || v === a || v === b) continue;
              split(a, v, c, owner);
              split(v, b, c, owner);
              return;
            }
          }
        }
        [a, b, c] = [b, c, a];
      }
    }
    triangles.push(a, b, c);
    cells.push(owner);
  }
  for (let i = 0; i < t.length; i += 3) split(t[i], t[i + 1], t[i + 2], owners[i / 3]);
  part.indices = Uint32Array.from(triangles);
  part.faceCells = Int32Array.from(cells);
}

interface SurfaceShape {
  detail?: number;
  motion?: BodyMotion;
  bone?: boolean;
  rim?: ReturnType<typeof openingRim>;
}

function relaxCutEdges(tri: Uint32Array, next: Float32Array, offsets: Uint32Array, adjacent: Uint32Array, seam: Uint8Array) {
  // Relax around the subcell boundary, allowing the new edges to
  // share a tangent with their longer neighbours.
  const degree = new Uint32Array(next.length / 3),
    weight = new Float32Array(degree.length);
  for (const v of tri) degree[v]++;
  for (let v = 0; v < degree.length; v++)
    if (seam[v]) {
      weight[v] = 1;
      for (let j = offsets[v]; j < offsets[v + 1]; j++) {
        const u = adjacent[j];
        weight[u] = Math.max(0.8, weight[u]);
        for (let k = offsets[u]; k < offsets[u + 1]; k++) weight[adjacent[k]] = Math.max(0.35, weight[adjacent[k]]);
      }
    }
  const active = [];
  for (let i = 0; i < tri.length; i += 3) if (weight[tri[i]] || weight[tri[i + 1]] || weight[tri[i + 2]]) active.push(i);
  const smooth = new Float32Array(next.length);
  const vertices = [];
  for (let i = 0; i < degree.length; i++) if (weight[i]) vertices.push(i);
  for (let j = 0; j < 12; j++) {
    for (const v of vertices) smooth[3 * v] = smooth[3 * v + 1] = smooth[3 * v + 2] = 0;
    for (const i of active) {
      const a = tri[i] * 3,
        b = tri[i + 1] * 3,
        c = tri[i + 2] * 3;
      for (let k = 0; k < 3; k++) {
        smooth[a + k] += next[b + k] + next[c + k];
        smooth[b + k] += next[a + k] + next[c + k];
        smooth[c + k] += next[a + k] + next[b + k];
      }
    }
    for (const v of vertices)
      for (let i = 3 * v; i < 3 * v + 3; i++)
        next[i] += (j % 2 ? -0.38 : 0.6) * weight[v] * ((0.5 * smooth[i]) / degree[v] - next[i]);
  }
}

export function formRetainedSurface(part: HeadGeometry, affine: Affine, options: SurfaceShape) {
  if (!part.indices.length) return;
  const {motion, bone, rim, detail} = options;
  const {next, offsets, adjacent, seam, bound} = fair(part, affine);
  const ref = {...part, normals: part.normals.slice()};
  smoothRetainedNormals(ref);
  const p = part.positions,
    n = ref.normals;
  for (let i = 0; i < next.length; i += 3) {
    const dot = (next[i] - p[i]) * n[i] + (next[i + 1] - p[i + 1]) * n[i + 1] + (next[i + 2] - p[i + 2]) * n[i + 2];
    // Compensate for volume lost on oblique surfaces. An axis-aligned
    // normal has unit L1 norm, so a plane has no obliquity correction.
    const angle = Math.max(0, Math.abs(n[i]) + Math.abs(n[i + 1]) + Math.abs(n[i + 2]) - 1);
    const mix = 0.55;
    const compensation = bone ? Math.min(0.14, 0.4 * angle) - 0.35 * dot * mix : Math.min(0.12, 0.36 * angle) - 0.15 * dot * mix;
    for (let k = i; k < i + 3; k++) next[k] = p[k] + (next[k] - p[k]) * mix + compensation * n[k];
  }
  if (bone) {
    protectRetainedFaces(part, next);
    for (let i = 0; i < p.length; i += 3) {
      const dot = (next[i] - p[i]) * n[i] + (next[i + 1] - p[i + 1]) * n[i + 1] + (next[i + 2] - p[i + 2]) * n[i + 2];
      for (let k = i; k < i + 3; k++) next[k] = p[k] + 0.7 * (next[k] - p[k]) + n[k] * (0.08 - 0.25 * 0.7 * dot);
    }
  }
  if (detail) {
    joinEdges(part, seam, detail);
    part.conforming = true;
  }
  if (rim) {
    rim(p, next);
    protectRetainedFaces(part, next);
  }
  // Stay on the measured plane where two rings of faces agree. Do not
  // thicken an axis-aligned sheet or displace a hanging cut boundary.
  const lo = [Infinity, Infinity, Infinity],
    hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < p.length; i++) {
    const d = i % 3;
    lo[d] = Math.min(lo[d], p[i]);
    hi[d] = Math.max(hi[d], p[i]);
  }
  for (let v = 0; v < part.cells.length; v++) {
    axes: for (let axis = 0; axis < 3; axis++) {
      const i = 3 * v + axis;
      if (seam[v] && !detail) {
        next[i] = p[i];
        continue;
      }
      if (hi[axis] - lo[axis] <= 1) next[i] = Math.min(hi[axis], Math.max(lo[axis], next[i]));
      for (let j = offsets[v]; j < offsets[v + 1]; j++) {
        const u = adjacent[j];
        if (p[3 * u + axis] !== p[i]) continue axes;
        for (let k = offsets[u]; k < offsets[u + 1]; k++) {
          if (p[3 * adjacent[k] + axis] !== p[i]) continue axes;
        }
      }
      next[i] = p[i];
    }
  }
  if (detail) {
    relaxCutEdges(part.indices, next, offsets, adjacent, seam);
  }
  limitTravel(p, next, affine, bound);
  protectRetainedFaces(part, next);
  if (motion) carry(part, next, motion, affine);
  part.positions = next;
  const normals = indexedSurfaceNormals(next, part.indices, affine);
  // Opposite faces can cancel at a corner of a one-cell junction.
  for (let i = 0; i < normals.length; i += 3) {
    if (!normals[i] && !normals[i + 1] && !normals[i + 2]) {
      for (let k = i; k < i + 3; k++) normals[k] = part.normals[k];
    }
  }
  part.normals = displaySurfaceNormals(normals, part.indices, affine);
}

/** Fit the original outer table to the host before the native cut clips
 * it. For each guide normal, find the highest point of the local solid
 * under a paraboloid. The support point can slide along a face or an edge.
 * A guide with no nearby bone stays put. Preserve the authored normals,
 * connectivity and the original seam shared with each inset cut patch. */
export function fitOuterTable(
  p: Float32Array,
  n: Float32Array,
  indices: Uint32Array,
  affine: Affine,
  shape: Shape3,
  owner: Uint16Array,
  bone: ReadonlySet<number>,
  edge?: ReadonlySet<number>
) {
  const out = p.slice();
  const half = (d: number) => Math.max(-0.5, Math.min(0.5, d));
  for (let i = 0; i < p.length; i += 3) {
    const a = p[i],
      b = p[i + 1],
      c = p[i + 2],
      x = n[i],
      y = n[i + 1],
      z = n[i + 2];
    let height = -Infinity;
    for (let u = Math.max(0, Math.round(a) - 2); u <= Math.min(shape[0] - 1, Math.round(a) + 2); u++) {
      for (let v = Math.max(0, Math.round(b) - 2); v <= Math.min(shape[1] - 1, Math.round(b) + 2); v++) {
        const base = (u * shape[1] + v) * shape[2];
        for (let w = Math.max(0, Math.round(c) - 2); w <= Math.min(shape[2] - 1, Math.round(c) + 2); w++) {
          if (!bone.has(owner[base + w])) continue;
          const dx = u - a,
            dy = v - b,
            dz = w - c,
            d = dx * x + dy * y + dz * z;
          if (d > 1 || dx * dx + dy * dy + dz * dz - d * d > 4) continue;
          // A partially supported shoulder has fewer neighbours
          // on the cut side. Use a slightly wider tangent kernel.
          const curvature = edge?.has(base + w) ? 1.25 : 1.6;
          // Maximise axial height minus curvature times squared tangent
          // distance. A projected gradient step is just the nearest
          // supported point to the next axial sample.
          let qx = dx,
            qy = dy,
            qz = dz;
          for (let j = 0; j < 6; j++) {
            const r = qx * x + qy * y + qz * z + 0.5 / curvature;
            qx = dx + half(r * x - dx);
            qy = dy + half(r * y - dy);
            qz = dz + half(r * z - dz);
          }
          const dist = qx * x + qy * y + qz * z;
          height = Math.max(height, dist - curvature * (qx * qx + qy * qy + qz * qz - dist * dist));
        }
      }
    }
    if (!Number.isFinite(height)) continue;
    const shift = Math.max(-0.6, Math.min(0.6, height));
    out[i] = a + x * shift;
    out[i + 1] = b + y * shift;
    out[i + 2] = c + z * shift;
  }
  limitTravel(p, out, affine, travelLimit(affine));
  protectRetainedFaces({positions: p, indices}, out);
  return out;
}

/** A continuous displacement field for the two sides and lip of an
 * authored flap. Each surface samples the same function, including
 * duplicated vertices at a change of material, to keep its seams shut. */
export function fitScalp(
  positions: Float32Array,
  body: {cells: number[]; centersMm: number[][]; removedCells?: number[]},
  affine: Affine
) {
  const matrix = inverseAffine(affine);
  const absent = new Set(body.removedCells);
  const key = (x: number, y: number, z: number) => x * 4194304 + y * 2048 + z;
  const clouds = new Map<number, number[]>();
  const ix = (v: number) => Math.floor(v / 3);
  for (let i = 0; i < body.cells.length; i++) {
    if (absent.has(body.cells[i])) continue;
    const [x, y, z] = transformPoint(matrix, body.centersMm[i] as [number, number, number]);
    const k = key(ix(x), ix(y), ix(z));
    let points = clouds.get(k);
    if (!points) clouds.set(k, (points = []));
    points.push(x, y, z);
  }
  const sigma = 1.1,
    inv = 1 / (sigma * sigma),
    normalize = (sigma * Math.sqrt(2 * Math.PI)) ** 3;
  for (let i = 0; i < positions.length; i += 3) {
    const a = positions[i],
      b = positions[i + 1],
      c = positions[i + 2];
    let gx = 0,
      gy = 0,
      gz = 0;
    for (let u = ix(a) - 1; u <= ix(a) + 1; u++)
      for (let v = ix(b) - 1; v <= ix(b) + 1; v++)
        for (let w = ix(c) - 1; w <= ix(c) + 1; w++) {
          const points = clouds.get(key(u, v, w));
          if (!points) continue;
          for (let j = 0; j < points.length; j += 3) {
            const x = points[j] - a,
              y = points[j + 1] - b,
              z = points[j + 2] - c,
              r = x * x + y * y + z * z;
            if (r > 9) continue;
            const t = Math.exp(-0.5 * inv * r) / normalize;
            gx -= x * t * inv;
            gy -= y * t * inv;
            gz -= z * t * inv;
          }
        }
    const length = Math.hypot(gx, gy, gz);
    if (length < 0.001) continue;
    gx /= length;
    gy /= length;
    gz /= length;
    // Estimate the supporting surface of the measured cells in this
    // direction. A one-sample paraboloid damps contributions from cells
    // far from the normal. The same fit serves both faces at the lip.
    // Average over a fraction of a cell instead of selecting a single
    // nearest centre, which would form creases between the samples.
    const width = 0.3;
    let support = 0;
    for (let u = ix(a) - 1; u <= ix(a) + 1; u++)
      for (let v = ix(b) - 1; v <= ix(b) + 1; v++) {
        for (let w = ix(c) - 1; w <= ix(c) + 1; w++) {
          const points = clouds.get(key(u, v, w));
          if (!points) continue;
          for (let j = 0; j < points.length; j += 3) {
            const x = points[j] - a,
              y = points[j + 1] - b,
              z = points[j + 2] - c,
              r = x * x + y * y + z * z;
            if (r > 9) continue;
            const h = gx * x + gy * y + gz * z;
            support += Math.exp((h - 0.5 * (r - h * h)) / width);
          }
        }
      }
    // Normalize by the integral on a tangent plane and the geometric
    // series of equally spaced planes behind it.
    const height = width * Math.log((support * (1 - Math.exp(-1 / width))) / (2 * Math.PI * width));
    const offset = height + 0.25 * (1 + Math.abs(gx) + Math.abs(gy) + Math.abs(gz)) + 0.06;
    const t = Math.max(-1, Math.min(1, offset)) * Math.min(1, length / 0.15);
    positions[i] += gx * t;
    positions[i + 1] += gy * t;
    positions[i + 2] += gz * t;
  }
}
