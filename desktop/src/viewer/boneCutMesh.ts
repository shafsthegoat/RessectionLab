/** Bone cut drawn by geometry (display only).
 *
 * At each bone state change the skull table meshes are cut along the iso-line of the cut's scalar field
 * (`clipSheet`, marching triangles: contour vertices shared), and the cut wall is a ruled strip between
 * a table's contour and the contour of the table beneath it (or the floor where the engine still holds
 * bone), sharing their vertices. No fragment discard and no per-cell or per-triangle ownership decides
 * the rim. Positions are source-voxel coordinates. */
import type {MeshPart} from './sourceSurfaceGeometry.ts';

export type Chain = {vertices: number[]; closed: boolean};

/** Contour chains of a clipped part from its directed cut edges. */
export function contourChains(part: Pick<MeshPart, 'cutEdges'>): Chain[] {
  const next = new Map<number, number>(), prev = new Map<number, number>();
  for (let i = 0; i + 1 < part.cutEdges.length; i += 2) {
    const a = part.cutEdges[i], b = part.cutEdges[i + 1];
    if (a === b) continue;
    next.set(a, b); prev.set(b, a);
  }
  const seen = new Set<number>(), chains: Chain[] = [];
  // Open chains start where no edge arrives.
  for (const start of next.keys()) {
    if (prev.has(start) || seen.has(start)) continue;
    const vertices = [start]; seen.add(start);
    for (let v = next.get(start); v !== undefined && !seen.has(v); v = next.get(v)) { vertices.push(v); seen.add(v); }
    chains.push({vertices, closed: false});
  }
  for (const start of next.keys()) {
    if (seen.has(start)) continue;
    const vertices = [start]; seen.add(start);
    for (let v = next.get(start); v !== undefined && !seen.has(v); v = next.get(v)) { vertices.push(v); seen.add(v); }
    chains.push({vertices, closed: true});
  }
  return chains;
}

const dist = (p: ArrayLike<number>, i: number, q: ArrayLike<number>, j: number) =>
  Math.hypot(p[3 * i] - q[3 * j], p[3 * i + 1] - q[3 * j + 1], p[3 * i + 2] - q[3 * j + 2]);

/** Cumulative arc length of a chain (closed: to the start again), normalised to [0, 1]. */
export function arcFractions(points: ArrayLike<number>, chain: readonly number[], closed: boolean) {
  const n = chain.length, out = new Float64Array(n + (closed ? 1 : 0));
  for (let i = 1; i < out.length; i++) out[i] = out[i - 1] + dist(points, chain[i - 1], points, chain[i % n]);
  const total = out[out.length - 1] || 1;
  for (let i = 0; i < out.length; i++) out[i] /= total;
  return out;
}

/** Ruled strip between two chains (indices into `top` and `bottom` point arrays): triangles advance along
 * whichever side is behind in arc-length fraction, so every vertex of both chains is used (no T-junction).
 * Returns triangles as [side, index] pairs flattened: side 0 = top, 1 = bottom. */
export function zipper(top: ArrayLike<number>, topChain: readonly number[], bottom: ArrayLike<number>, bottomChain: readonly number[], closed: boolean,
  matched = false) {
  const ft = arcFractions(top, topChain, closed), fb = matched ? projectedFractions(top, topChain, ft, bottom, bottomChain, closed) : arcFractions(bottom, bottomChain, closed);
  const nt = topChain.length, nb = bottomChain.length, last = (n: number) => (closed ? n : n - 1);
  const tris: Array<[number, number, number, number, number, number]> = [];
  let i = 0, j = 0;
  while (i < last(nt) || j < last(nb)) {
    const advanceTop = j >= last(nb) || (i < last(nt) && ft[i + 1] <= fb[j + 1]);
    if (advanceTop) { tris.push([0, i % nt, 0, (i + 1) % nt, 1, j % nb]); i++; }
    else { tris.push([0, i % nt, 1, (j + 1) % nb, 1, j % nb]); j++; }
  }
  return tris;
}

/** Share of the top chain searched ahead of the last match when pairing points. */
const PROJECTION_WINDOW = .12;
/** Fractions of a bottom chain taken from the nearest points of the top chain (non-decreasing), so the
 * strip joins points that lie over one another rather than points at the same share of their lengths. */
export function projectedFractions(top: ArrayLike<number>, topChain: readonly number[], ft: Float64Array, bottom: ArrayLike<number>, bottomChain: readonly number[], closed: boolean) {
  const nb = bottomChain.length, nt = topChain.length, out = new Float64Array(nb + (closed ? 1 : 0));
  const segs = closed ? nt : nt - 1;
  let floor = 0;
  for (let j = 0; j < nb; j++) {
    const q = bottomChain[j];
    let best = Infinity, f = floor;
    // Search forward from the last match only (a narrow slot puts the far side of the loop just as close).
    for (let i = 0; i < segs; i++) {
      if (ft[i + 1] < floor - .01 || ft[i] > floor + PROJECTION_WINDOW) continue;
      const a = topChain[i], b = topChain[(i + 1) % nt];
      const d = [0, 1, 2].map(k => top[3 * b + k] - top[3 * a + k]), e = [0, 1, 2].map(k => bottom[3 * q + k] - top[3 * a + k]);
      // In plane (the cut columns run along the third axis).
      const l2 = d[0] * d[0] + d[1] * d[1], t = l2 > 0 ? Math.max(0, Math.min(1, (e[0] * d[0] + e[1] * d[1]) / l2)) : 0;
      const dist2 = (e[0] - t * d[0]) ** 2 + (e[1] - t * d[1]) ** 2;
      if (dist2 < best) { best = dist2; f = ft[i] + t * (ft[i + 1] - ft[i]); }
    }
    // The aligned start sits at fraction 0; a closed chain's last points may project back near 1 or 0.
    if (closed && j > nb / 2 && f < .25) f = 1;
    floor = Math.max(floor, f);
    out[j] = j === 0 ? 0 : floor;
  }
  if (closed) out[nb] = 1;
  return out;
}

/** Rotate and orient a closed chain `b` to follow `a` (same direction, starting nearest a's start). */
export function alignChain(a: ArrayLike<number>, chainA: readonly number[], b: ArrayLike<number>, chainB: readonly number[], closed: boolean) {
  let out = chainB.slice();
  const forward = (c: number[]) => {
    // Compare the direction at a quarter of the way along both chains.
    const k = Math.max(1, Math.floor(chainA.length / 4)), m = Math.max(1, Math.floor(c.length / 4));
    const da = [0, 1, 2].map(x => a[3 * chainA[k] + x] - a[3 * chainA[0] + x]);
    const db = [0, 1, 2].map(x => b[3 * c[m] + x] - b[3 * c[0] + x]);
    return da[0] * db[0] + da[1] * db[1] + da[2] * db[2];
  };
  if (closed) {
    let best = 0, d = Infinity;
    for (let i = 0; i < out.length; i++) { const e = dist(a, chainA[0], b, out[i]); if (e < d) { d = e; best = i; } }
    out = out.slice(best).concat(out.slice(0, best));
    if (forward(out) < 0) out = [out[0], ...out.slice(1).reverse()];
  } else {
    if (dist(a, chainA[0], b, out[0]) > dist(a, chainA[0], b, out[out.length - 1])) out.reverse();
  }
  return out;
}

/** RMS deviation (same units) of a polyline from its own moving average over `window` of arc length. The
 * polyline is first resampled uniformly by arc length (`step`), so uneven vertex spacing (marching
 * triangles leaves some vertices very close together) does not bias the average. */
export function edgeRoughness(points: ArrayLike<number>, chain: readonly number[], closed: boolean, window = 5, step = .1) {
  const n = chain.length;
  if (n < 3) return 0;
  const ids = closed ? [...chain, chain[0]] : chain.slice();
  const samples: number[][] = [];
  let carry = 0;
  for (let k = 0; k + 1 < ids.length; k++) {
    const a = ids[k], b = ids[k + 1], len = dist(points, a, points, b);
    let t = carry;
    while (t < len) {
      const f = len > 0 ? t / len : 0;
      samples.push([0, 1, 2].map(x => points[3 * a + x] * (1 - f) + points[3 * b + x] * f));
      t += step;
    }
    carry = t - len;
  }
  const m = samples.length, half = Math.round(window / 2 / step);
  if (m < 2 * half + 1) return 0;
  const prefix = [0, 1, 2].map(x => { const c = new Float64Array(m + 1); for (let i = 0; i < m; i++) c[i + 1] = c[i] + samples[i][x]; return c; });
  let sum = 0, count = 0;
  for (let i = 0; i < m; i++) {
    let lo = i - half, hi = i + half;
    if (!closed && (lo < 0 || hi >= m)) continue;
    const mean = [0, 1, 2].map(x => {
      if (lo >= 0 && hi < m) return (prefix[x][hi + 1] - prefix[x][lo]) / (hi - lo + 1);
      // Closed: wrap around.
      let total = 0;
      if (lo < 0) total += prefix[x][m] - prefix[x][m + lo] + prefix[x][hi + 1];
      else total += prefix[x][m] - prefix[x][lo] + prefix[x][hi + 1 - m];
      return total / (2 * half + 1);
    });
    const e = Math.hypot(samples[i][0] - mean[0], samples[i][1] - mean[1], samples[i][2] - mean[2]);
    sum += e * e; count++;
  }
  return count ? Math.sqrt(sum / count) : 0;
}

/** Ear-clipping triangulation of a simple polygon given in 2-D (x, y pairs). */
export function triangulatePolygon(xy: ArrayLike<number>) {
  const n = xy.length / 2, out: number[] = [];
  if (n < 3) return out;
  let area = 0;
  for (let i = 0, j = n - 1; i < n; j = i++) area += xy[2 * j] * xy[2 * i + 1] - xy[2 * i] * xy[2 * j + 1];
  const ring = Array.from({length: n}, (_, i) => i);
  if (area < 0) ring.reverse();
  const cross = (a: number, b: number, c: number) => (xy[2 * b] - xy[2 * a]) * (xy[2 * c + 1] - xy[2 * a + 1]) - (xy[2 * b + 1] - xy[2 * a + 1]) * (xy[2 * c] - xy[2 * a]);
  const inside = (p: number, a: number, b: number, c: number) => cross(a, b, p) >= 0 && cross(b, c, p) >= 0 && cross(c, a, p) >= 0;
  let guard = 0;
  while (ring.length > 3 && guard++ < 10 * n * n) {
    let clipped = false;
    for (let k = 0; k < ring.length; k++) {
      const a = ring[(k + ring.length - 1) % ring.length], b = ring[k], c = ring[(k + 1) % ring.length];
      if (cross(a, b, c) <= 1e-12) continue;
      if (ring.some(p => p !== a && p !== b && p !== c && inside(p, a, b, c))) continue;
      out.push(a, b, c); ring.splice(k, 1); clipped = true; break;
    }
    if (!clipped) break;
  }
  if (ring.length === 3) out.push(ring[0], ring[1], ring[2]);
  return out;
}

/** Smooth a clipped part's contour without leaving its sheet: each contour vertex (made on a source edge)
 * slides along that edge toward the arc-length Gaussian mean (σ = `sigma`) of its chain, so the cut edge
 * loses both the zigzag of the triangle crossings and the 1 to 5 mm waviness of the cells it was drilled
 * from, while every vertex stays shared with its triangles and on the original surface. `base` is the
 * unclipped sheet; the part's positions, normals and blends are updated in place. */
export function smoothContour(part: MeshPart, base: {positions: ArrayLike<number>; normals: ArrayLike<number>}, sigma = 1.2, rounds = 2) {
  const chains = contourChains(part), P = part.positions, N = part.normals, B = part.between;
  const place = (v: number, t: number) => {
    const a = B[3 * v], b = B[3 * v + 1];
    B[3 * v + 2] = t;
    let len = 0;
    for (let k = 0; k < 3; k++) {
      P[3 * v + k] = base.positions[3 * a + k] * (1 - t) + base.positions[3 * b + k] * t;
      N[3 * v + k] = base.normals[3 * a + k] * (1 - t) + base.normals[3 * b + k] * t; len += N[3 * v + k] ** 2;
    }
    len = Math.sqrt(len) || 1;
    for (let k = 0; k < 3; k++) N[3 * v + k] /= len;
  };
  for (const {vertices, closed} of chains) {
    const n = vertices.length;
    if (n < 4) continue;
    for (let r = 0; r < rounds; r++) {
      // Arc length at each vertex and the length each vertex stands for (half its two segments).
      const s = new Float64Array(n), w = new Float64Array(n);
      for (let i = 1; i < n; i++) s[i] = s[i - 1] + dist(P, vertices[i - 1], P, vertices[i]);
      const total = s[n - 1] + (closed ? dist(P, vertices[n - 1], P, vertices[0]) : 0);
      for (let i = 0; i < n; i++) {
        const back = i > 0 ? s[i] - s[i - 1] : closed ? total - s[n - 1] : 0, ahead = i < n - 1 ? s[i + 1] - s[i] : closed ? total - s[n - 1] : 0;
        w[i] = (back + ahead) / 2 + 1e-6;
      }
      // Gaussian mean along the arc, applied twice ("twicing": 2G - G·G), so a curved edge is not pulled
      // toward its centre (a single mean would shrink a 6 mm hole by about σ²/2R).
      const gauss = (values: (i: number) => number[]) => vertices.map((_, i) => {
        const mean = [0, 0, 0];
        let weight = 0;
        for (let j = 0; j < n; j++) {
          let d = Math.abs(s[j] - s[i]);
          if (closed) d = Math.min(d, total - d);
          if (d > 3 * sigma) continue;
          const g = w[j] * Math.exp(-(d * d) / (2 * sigma * sigma)), x = values(j);
          for (let k = 0; k < 3; k++) mean[k] += g * x[k];
          weight += g;
        }
        return mean.map(x => x / weight);
      });
      const once = gauss(j => [P[3 * vertices[j]], P[3 * vertices[j] + 1], P[3 * vertices[j] + 2]]), twice = gauss(j => once[j]);
      const targets = vertices.map((v, i) => part.source[v] >= 0 || (!closed && (s[i] < 2 * sigma || s[i] > total - 2 * sigma)) ? null
        : [0, 1, 2].map(k => 2 * once[i][k] - twice[i][k]));
      vertices.forEach((v, i) => {
        const target = targets[i];
        if (!target) return;
        const a = B[3 * v], b = B[3 * v + 1];
        const d = [0, 1, 2].map(k => base.positions[3 * b + k] - base.positions[3 * a + k]), l2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2;
        if (!(l2 > 0)) return;
        const t = ((target[0] - base.positions[3 * a]) * d[0] + (target[1] - base.positions[3 * a + 1]) * d[1] + (target[2] - base.positions[3 * a + 2]) * d[2]) / l2;
        place(v, Math.max(.02, Math.min(.98, t)));
      });
    }
  }
}

/** Make the winding of a triangle list consistent across shared edges (per connected component), then
 * flip each component whose triangles mostly disagree with `facing` (true: the triangle faces the way it
 * should). Returns the reoriented index array. */
export function orientTriangles(indices: Uint32Array, facing: (a: number, b: number, c: number) => number) {
  const out = Uint32Array.from(indices), count = out.length / 3, byEdge = new Map<string, number[]>();
  const key = (a: number, b: number) => (a < b ? `${a},${b}` : `${b},${a}`);
  for (let t = 0; t < count; t++) for (let k = 0; k < 3; k++) {
    const e = key(out[3 * t + k], out[3 * t + (k + 1) % 3]);
    (byEdge.get(e) ?? byEdge.set(e, []).get(e)!).push(t);
  }
  const has = (t: number, a: number, b: number) => [0, 1, 2].some(k => out[3 * t + k] === a && out[3 * t + (k + 1) % 3] === b);
  const flip = (t: number) => { const x = out[3 * t + 1]; out[3 * t + 1] = out[3 * t + 2]; out[3 * t + 2] = x; };
  const component = new Int32Array(count).fill(-1);
  let components = 0;
  for (let seed = 0; seed < count; seed++) {
    if (component[seed] >= 0) continue;
    const queue = [seed]; component[seed] = components;
    while (queue.length) {
      const t = queue.pop()!;
      for (let k = 0; k < 3; k++) {
        const a = out[3 * t + k], b = out[3 * t + (k + 1) % 3];
        for (const u of byEdge.get(key(a, b)) ?? []) {
          if (u === t || component[u] >= 0) continue;
          if (has(u, a, b)) flip(u);
          component[u] = components; queue.push(u);
        }
      }
    }
    components++;
  }
  const vote = new Float64Array(components);
  for (let t = 0; t < count; t++) vote[component[t]] += facing(out[3 * t], out[3 * t + 1], out[3 * t + 2]);
  for (let t = 0; t < count; t++) if (vote[component[t]] < 0) flip(t);
  return out;
}
