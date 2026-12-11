/** The drawn cut of the pia-clipped material field (removal field revision 2, view field `materialBoundaryV1`;
 * contract in docs/cusa-contact-model.md and the MATERIAL-BOUNDARY contract).
 *
 * The REGISTERED SOURCE PIAL MESH stays the pial surface everywhere, with its own vertices and normals. This
 * module only
 *   (a) clips it where the uncut field says tissue was carved: the pial triangles there are hidden in the drawn
 *       mesh and replaced by a PATCH of the same triangles, subdivided and split along the phi_uncut = 0 curve
 *       (patch vertices are barycentric points of the source triangles, so they lie on the drawn pia in every pose);
 *   (b) draws the CUT WALL as the zero set of the piecewise-linear phi_uncut on the engine's fixed 6-tetrahedron
 *       split of each sub-sample lattice cube (`surgical_removal_field._TETRAHEDRA`, corner c = 4i + 2j + k),
 *       restricted to the piecewise-linear phi_pia > 0, by marching tetrahedra. Every wall vertex is a fixed
 *       combination of at most four lattice nodes (a lattice-edge point, or a pia-restriction crossing on a
 *       tetrahedron face): its current position is the same combination of the nodes' CURRENT positions;
 *   (c) WELDS the wall's open boundary (phi_pia = 0) to the patch's clipped edge (phi_uncut = 0 on the source mesh)
 *       by a zipper strip that shares the patch's crossing vertices (posed by the pia) and the wall's boundary
 *       vertices (posed by the lattice): watertight, no lip.
 * Positions are never smoothed. Shading normals are the field gradient at the nodes, interpolated (for the binary
 * v1 field, of the field blurred by NORMAL_SIGMA sub-samples, so 0.25 mm facets are not lit as facets).
 *
 * Laws: 'pia-clipped-v1' has a binary phi_uncut (+h/2 retained, -h/2 carved): the wall is the 0.25 mm sub-sample
 * staircase of the collision field, drawn as it is. 'pia-clipped-v2' carries an int8 uncut distance per sub-sample
 * (`rowUncutDistance`), drawn exactly. Pure: no three.js objects (runs in a worker). */
import type {Shape3} from './coordinates';

export const MATERIAL_BOUNDARY_VIEW_SCHEMA = 'resectionlab.material-boundary-view.v1';
/** The view schema of each law. */
export const MATERIAL_BOUNDARY_VIEW_SCHEMAS: Readonly<Record<string, string>> = {
  'pia-clipped-v1': 'resectionlab.material-boundary-view.v1', 'pia-clipped-v2': 'resectionlab.material-boundary-view.v2',
  // v3 keeps v2's fields (int8 uncut distance per sub-sample); the engine collides with the polytopes this draws.
  'pia-clipped-v3': 'resectionlab.material-boundary-view.v2'};
export const MATERIAL_BOUNDARY_LAW = 'pia-clipped-v1';
export const MATERIAL_BOUNDARY_LAWS: readonly string[] = ['pia-clipped-v1', 'pia-clipped-v2', 'pia-clipped-v3'];
/** Laws that carry the recorded carve front (an int8 signed distance per sub-sample). */
export const isFrontLaw = (law: string) => law === 'pia-clipped-v2' || law === 'pia-clipped-v3';
export const isMaterialBoundaryLaw = (law: unknown) => typeof law === 'string' && MATERIAL_BOUNDARY_LAWS.includes(law);

/** `[source, label, maskWords | null, pialDistanceB64 | null, uncutDistanceB64?]` (the fifth entry: v2 only, null =
 * +127 everywhere: no carve front within the clamp). */
export type MaterialBoundaryRow = [source: number, label: number, maskWords: number[] | null, pialDistanceB64: string | null, uncutDistanceB64?: string | null];
export interface MaterialBoundaryView {
  schema: string; materialBoundary: string; sceneId: string; shape: Shape3; affine: number[][];
  subSamplesPerAxis: number; wordBits: number; pialDistanceQuantumMm: number; bandMm: number; bandDigest: string;
  rows: MaterialBoundaryRow[];
}
/** The row's int8 uncut distance (base64) under v2, else null (v1: binary from the mask). The one place that names
 * the v2 row field, so the contract's final name is swapped here. */
export function rowUncutDistance(law: string, row: MaterialBoundaryRow): string | null {
  return isFrontLaw(law) ? row[4] ?? null : null;
}

/** Gaussian σ (sub-samples) of the binary v1 field whose gradient gives the SHADING normal only. */
export const NORMAL_SIGMA = 1.0;
/** How far (mm) a never-material sample above the cut looks down the exterior direction for carved material: the
 * uncut field is extended above the pia so its zero set crosses the pia instead of running along it. */
export const OPENING_REACH_MM = 1.0;
/** Subdivision levels of a clipped pial triangle (edges 0.4–0.9 mm become 0.1–0.23 mm, under one sub-sample). */
export const PIAL_CLIP_LEVELS = 2;
/** |phi_pia| (mm) under which a wall vertex is snapped onto the restriction (no sliver triangles at the rim). */
const SNAP_MM = 1e-4;

/** Corner c = 4i + 2j + k of a lattice cube, and the engine's six tetrahedra (`_TETRAHEDRA`, a Kuhn split). */
export const TETRAHEDRA = [[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7], [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]];

export interface BandInput {
  shape: Shape3;
  n: number;
  /** Grid spacing (mm, isotropic working grid). */
  spacingMm: number;
  quantumMm: number;
  law?: string;
  rows: readonly MaterialBoundaryRow[];
  /** Rest owner labels of the working grid. */
  labels: Uint16Array;
  /** Labels the engine clips by the pia (brain parenchyma and tumour). */
  pialRegions: ReadonlySet<number>;
  /** Exterior direction (voxel units) at the craniotomy. */
  outward: readonly number[];
  /** Signed distance to the REST registered pia in voxel units (positive inside), or null where no side is known:
   * the pial term of cells without engine distances (shell cells, vessel cells). */
  pialDepth?: (x: number, y: number, z: number, reach: number) => number | null;
  /** Clip labelled cells the engine does not clip (vessels) by the pia too (their walls are drawn by their own
   * layers). Default true. */
  pialForNonPial?: boolean;
  /** Labels drawn by this surface (brain parenchyma, tumour, vessels). Other labelled cells (scalp, bone, dura:
   * drawn by their own layers) are outside it. Default: every non-zero label. */
  brainLabels?: ReadonlySet<number>;
  /** The registered rest pial mesh (voxel coordinates) to clip and weld; absent: the wall alone. */
  pial?: {positions: Float32Array; normals: Float32Array; triangles: Uint32Array};
}

export interface BandSurface {
  /** The wall (with its weld strip). Rest voxel positions and rest shading normals (out of the material). */
  positions: Float32Array;
  normals: Float32Array;
  /** Cell containing each vertex (picking). */
  owners: Int32Array;
  /** Per vertex, four lattice node ids (into `nodes`, -1 unused) and weights: current = Σ w · node current. */
  vertexNodes: Int32Array;
  vertexWeights: Float32Array;
  /** Per vertex, the source pial triangle (-1: none) and barycentric weights: weld vertices posed by the pia. */
  pialFace: Int32Array;
  pialBary: Float32Array;
  wall: Uint32Array;
  /** Lattice nodes used by the wall: rest voxel position and owner cell (the node is that cell's sub-sample). */
  nodes: {positions: Float32Array; owners: Int32Array};
  /** The clipped pial patch: per vertex a source pial triangle and barycentric weights; its triangles. */
  patch: {face: Int32Array; bary: Float32Array; triangles: Uint32Array; sourceFaces: Uint32Array};
  /** Source pial triangles replaced by the patch (hidden in the drawn pial mesh). */
  hidden: Uint32Array;
  /** Per pial loop: its size, the nearest wall loop's size and centre distance (voxels), whether it was reversed. */
  weldReport?: Array<{pial: number; radius: number; wall: number; centreDistance: number; centre: number[]; flipped?: boolean}>;
  /** Carved indicator on the sub-sample lattice (1 carved, .999 opened above a cut, 0 otherwise): the fragment clip
   * of the surfaces under and over the pia (white matter, tumour, arachnoid). */
  carved: {values: Float32Array; size: [number, number, number]; origin: [number, number, number]; step: number};
  stats: {rows: number; shellCells: number; latticePoints: number; vertices: number; wallTriangles: number; patchTriangles: number;
    hiddenTriangles: number; weldTriangles: number; pialLoops: number; wallLoops: number; weldedLoops: number; cappedLoops: number; capTriangles: number; flippedLoops: number;
    depthQueries: number; carvedSamples: number;
    /** Drawn pia (source mesh vertices in the band) against the engine's lattice pia (piecewise-linear phi_pia), mm. */
    piaVsField: {n: number; p50: number | null; p95: number | null; max: number | null};
    ms: {lattice: number; wall: number; pia: number; weld: number; total: number}};
}

function decodeBase64(text: string) {
  const binary = atob(text), out = new Int8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = (binary.charCodeAt(i) << 24) >> 24;
  return out;
}

/** Bit k of the mask words (set = material). */
const bit = (words: ArrayLike<number>, k: number) => ((words[k >>> 5] >>> (k & 31)) & 1) === 1;

const percentile = (values: number[], q: number) => {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
};

/** The sub-sample lattice of the band box: nodes at sub-sample centres, (g + .5)/n - .5 for global index g. */
class Lattice {
  readonly g0: readonly number[];
  readonly size: readonly [number, number, number];
  readonly n: number;
  constructor(g0: readonly number[], size: readonly [number, number, number], n: number) { this.g0 = g0; this.size = size; this.n = n; }
  index(x: number, y: number, z: number) { return (x * this.size[1] + y) * this.size[2] + z; }
  /** Rest voxel coordinate of local node coordinate l along axis a. */
  coordinate(l: number, a: number) { return (this.g0[a] + l + .5) / this.n - .5; }
  /** Local (fractional) node coordinates of a rest voxel point. */
  local(p: readonly number[], out: number[]) { for (let a = 0; a < 3; a++) out[a] = (p[a] + .5) * this.n - .5 - this.g0[a]; return out; }
}

/** Piecewise-linear value on the Kuhn split at a local lattice point (null: outside or an unknown node). */
function linearAt(lattice: Lattice, values: Float32Array, known: Uint8Array, l: readonly number[], outside: number) {
  const [sx, sy, sz] = lattice.size;
  const x = Math.floor(l[0]), y = Math.floor(l[1]), z = Math.floor(l[2]);
  if (x < 0 || y < 0 || z < 0 || x + 1 >= sx || y + 1 >= sy || z + 1 >= sz) return outside;
  const f = [l[0] - x, l[1] - y, l[2] - z];
  // Walk from corner 0 to 7 adding the axes in decreasing fraction: the tetrahedron containing the point.
  const order = [0, 1, 2].sort((a, b) => f[b] - f[a] || a - b);
  const step = [sy * sz, sz, 1];
  let i = lattice.index(x, y, z);
  if (!known[i]) return outside;
  let value = values[i];
  for (const axis of order) {
    const j = i + step[axis];
    if (!known[j]) return outside;
    value += f[axis] * (values[j] - values[i]);
    i = j;
  }
  return value;
}

export function buildMaterialBand(input: BandInput): BandSurface {
  const t0 = performance.now();
  const {shape, n, spacingMm, quantumMm, rows, labels, pialRegions} = input;
  const law = input.law ?? MATERIAL_BOUNDARY_LAW;
  // `half`: the int8 clamp of the law (127 quanta): h/2 under v1, 2h under v2.
  const [nx, ny, nz] = shape, half = 127 * quantumMm, count = n * n * n;
  const pialForNonPial = input.pialForNonPial !== false;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  const rowOf = new Map<number, MaterialBoundaryRow>();
  for (const row of rows) {
    const c = row[0];
    rowOf.set(c, row);
    const x = Math.floor(c / (ny * nz)), y = Math.floor(c / nz) % ny, z = c % nz;
    lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y); lo[2] = Math.min(lo[2], z);
    hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y); hi[2] = Math.max(hi[2], z);
  }
  const emptyStats = () => ({rows: rows.length, shellCells: 0, latticePoints: 0, vertices: 0, wallTriangles: 0, patchTriangles: 0, hiddenTriangles: 0,
    weldTriangles: 0, pialLoops: 0, wallLoops: 0, weldedLoops: 0, cappedLoops: 0, capTriangles: 0, flippedLoops: 0, depthQueries: 0, carvedSamples: 0,
    piaVsField: {n: 0, p50: null, p95: null, max: null}, ms: {lattice: 0, wall: 0, pia: 0, weld: 0, total: 0}});
  if (!rows.length) return {positions: new Float32Array(0), normals: new Float32Array(0), owners: new Int32Array(0), vertexNodes: new Int32Array(0),
    vertexWeights: new Float32Array(0), pialFace: new Int32Array(0), pialBary: new Float32Array(0), wall: new Uint32Array(0),
    nodes: {positions: new Float32Array(0), owners: new Int32Array(0)}, patch: {face: new Int32Array(0), bary: new Float32Array(0), triangles: new Uint32Array(0), sourceFaces: new Uint32Array(0)},
    hidden: new Uint32Array(0), carved: {values: new Float32Array(0), size: [0, 0, 0], origin: [0, 0, 0], step: 1}, stats: emptyStats()};
  // Band box grown by one shell cell (its pial term from the rest pia, so the restriction is known around the band).
  const c0 = lo.map(v => Math.max(0, v - 1)), c1 = hi.map((v, a) => Math.min(shape[a] - 1, v + 1));
  const cs = [0, 1, 2].map(a => c1[a] - c0[a] + 1);
  const lattice = new Lattice(c0.map(c => c * n), cs.map(v => v * n) as [number, number, number], n);
  const [sx, sy, sz] = lattice.size, points = sx * sy * sz;
  const pia = new Float32Array(points), uncut = new Float32Array(points);
  const known = new Uint8Array(points), carved = new Float32Array(points), material = new Uint8Array(points);
  const nodeOwner = new Int32Array(points).fill(-1);
  const quantise = (mm: number) => Math.round(Math.max(-half, Math.min(half, mm)) / quantumMm) * quantumMm;
  let depthQueries = 0;
  const depthAt = (x: number, y: number, z: number, reach: number) => { depthQueries++; return input.pialDepth?.(x, y, z, reach) ?? null; };
  /** Pial term of a cell without engine distances: the rest pia's signed distance, clamped and quantised as the engine. */
  const computedPia = (cx: number, cy: number, cz: number, out: Float32Array, far: number) => {
    const centre = depthAt(cx, cy, cz, 3);
    const diagonal = .5 * Math.sqrt(3) + 1 / n;
    if (centre === null || Math.abs(centre) > diagonal) { out.fill(centre === null ? far : centre < 0 ? -half : half); return; }
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const d = depthAt(cx + (a + .5) / n - .5, cy + (b + .5) / n - .5, cz + (c + .5) / n - .5, 2);
      out[(a * n + b) * n + c] = quantise((d ?? centre) * spacingMm);
    }
  };
  const cellPia = new Float32Array(count), cellUncut = new Float32Array(count);
  let shellCells = 0, carvedSamples = 0;
  for (let x = 0; x < cs[0]; x++) for (let y = 0; y < cs[1]; y++) for (let z = 0; z < cs[2]; z++) {
    const cx = x + c0[0], cy = y + c0[1], cz = z + c0[2], cell = (cx * ny + cy) * nz + cz, label = labels[cell];
    const row = rowOf.get(cell);
    const pialLabel = pialRegions.has(label), outside = !label || (input.brainLabels ? !input.brainLabels.has(label) : false);
    if (!row) {
      let near = false;
      for (let dx = -1; dx <= 1 && !near; dx++) for (let dy = -1; dy <= 1 && !near; dy++) for (let dz = -1; dz <= 1 && !near; dz++) {
        const qx = cx + dx, qy = cy + dy, qz = cz + dz;
        if (qx < 0 || qy < 0 || qz < 0 || qx >= nx || qy >= ny || qz >= nz) continue;
        if (rowOf.has((qx * ny + qy) * nz + qz)) near = true;
      }
      if (!near) continue;
      shellCells++;
      if (outside || pialLabel || pialForNonPial) computedPia(cx, cy, cz, cellPia, outside ? -half : half);
      else cellPia.fill(half);
    } else {
      const encoded = row[3];
      if (encoded && !outside) { const q = decodeBase64(encoded); for (let k = 0; k < count; k++) cellPia[k] = q[k] * quantumMm; }
      else if (outside || (!pialLabel && pialForNonPial)) computedPia(cx, cy, cz, cellPia, outside ? -half : half);
      else cellPia.fill(half);
    }
    const uncutText = row && !outside ? rowUncutDistance(law, row) : null;
    if (uncutText) { const q = decodeBase64(uncutText); for (let k = 0; k < count; k++) cellUncut[k] = q[k] * quantumMm; }
    // v1 (and a v2 row without a front): the binary uncut term from the mask.
    const words = row?.[2] ?? null;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const k = (a * n + b) * n + c, i = lattice.index(x * n + a, y * n + b, z * n + c), p = cellPia[k];
      known[i] = 1; pia[i] = p; nodeOwner[i] = cell;
      // Carved: a sub-sample of the drawn material (inside the pia) that the engine no longer holds. Cells of other
      // labels (scalp, bone, dura) are never carved here: the craniotomy removed them and they have their own layers.
      let isCarved = false, isMaterial: boolean;
      if (outside || !row) isMaterial = !outside && p > 0;
      else {
        const set = words === null || bit(words, k);
        isMaterial = set && (pialLabel || !pialForNonPial || p > 0);
        isCarved = !set && p > 0;
      }
      if (uncutText) {
        // v2: the engine's own uncut distance where the sample was material; the binary rule elsewhere.
        const u = cellUncut[k];
        isCarved = p > 0 && u <= 0;
        uncut[i] = p > 0 ? u : half;
      } else uncut[i] = isCarved ? -half : half;
      if (isCarved) { carved[i] = 1; carvedSamples++; }
      if (isMaterial) material[i] = 1;
    }
  }
  // Above the pia over a cut the uncut field takes the value of the first carved sample down the exterior direction
  // (constant extension), so its zero set crosses the pia transversally at the rim.
  const o = input.outward, ol = Math.hypot(o[0], o[1], o[2]) || 1, du = [o[0] / ol / 2, o[1] / ol / 2, o[2] / ol / 2];
  const steps = Math.ceil(OPENING_REACH_MM / spacingMm * n * 2);
  for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
    const i = lattice.index(x, y, z);
    if (!known[i] || material[i] || carved[i] || pia[i] > 0) continue;
    for (let t = 1; t <= steps; t++) {
      const qx = Math.round(x - t * du[0]), qy = Math.round(y - t * du[1]), qz = Math.round(z - t * du[2]);
      if (qx < 0 || qy < 0 || qz < 0 || qx >= sx || qy >= sy || qz >= sz) break;
      const j = lattice.index(qx, qy, qz);
      if (!known[j]) break;
      if (carved[j] === 1) { carved[i] = .999; uncut[i] = Math.min(uncut[j], -1e-6); break; }
      if (material[j]) break;
    }
  }
  // Shading field: the binary v1 field blurred; a v2 distance field as it is.
  const shade = new Float32Array(points);
  for (let i = 0; i < points; i++) shade[i] = known[i] ? uncut[i] : half;
  if (!input.law || law === 'pia-clipped-v1') blur(shade, lattice.size, NORMAL_SIGMA);
  const t1 = performance.now();

  // (b) Marching tetrahedra on phi_uncut, restricted to phi_pia > 0.
  const nodeMap = new Map<number, number>(), nodeList: number[] = [];
  const nodeId = (i: number) => { let id = nodeMap.get(i); if (id === undefined) { id = nodeList.length; nodeList.push(i); nodeMap.set(i, id); } return id; };
  // Vertex records: up to 4 (lattice index, weight) pairs; rest position; phi_pia; shading normal.
  const VN: number[] = [], VW: number[] = [], VP: number[] = [], VS: number[] = [], VNor: number[] = [];
  const edgeVertex = new Map<number, number>();
  const step = [sy * sz, sz, 1];
  const nodePosition = (i: number, out: number[]) => {
    const x = Math.floor(i / (sy * sz)), y = Math.floor(i / sz) % sy, z = i % sz;
    out[0] = lattice.coordinate(x, 0); out[1] = lattice.coordinate(y, 1); out[2] = lattice.coordinate(z, 2);
    return out;
  };
  const gradient = (i: number, out: number[]) => {
    for (let a = 0; a < 3; a++) {
      const coordinate = a === 0 ? Math.floor(i / (sy * sz)) : a === 1 ? Math.floor(i / sz) % sy : i % sz;
      const up = coordinate + 1 < lattice.size[a] && known[i + step[a]] ? i + step[a] : i;
      const down = coordinate > 0 && known[i - step[a]] ? i - step[a] : i;
      out[a] = up === down ? 0 : (shade[up] - shade[down]) / ((up === i || down === i) ? 1 : 2);
    }
    return out;
  };
  const pa = [0, 0, 0], ga = [0, 0, 0];
  const addVertex = (nodes: number[], weights: number[]) => {
    const v = VS.length;
    let px = 0, py = 0, pz = 0, s = 0, gx = 0, gy = 0, gz = 0;
    for (let k = 0; k < 4; k++) {
      const i = nodes[k] ?? -1, w = weights[k] ?? 0;
      VN.push(i); VW.push(i >= 0 ? w : 0);
      if (i < 0 || !w) continue;
      nodePosition(i, pa); gradient(i, ga);
      px += w * pa[0]; py += w * pa[1]; pz += w * pa[2]; s += w * pia[i];
      gx += w * ga[0]; gy += w * ga[1]; gz += w * ga[2];
    }
    VP.push(px, py, pz); VS.push(Math.abs(s) < SNAP_MM ? 0 : s);
    const l = Math.hypot(gx, gy, gz) || 1;
    VNor.push(-gx / l, -gy / l, -gz / l);
    return v;
  };
  const latticeVertex = (a: number, b: number) => {
    if (a > b) [a, b] = [b, a];
    const key = a * points + b;
    let v = edgeVertex.get(key);
    if (v === undefined) {
      const t = uncut[a] / (uncut[a] - uncut[b]);
      v = addVertex([a, b], [1 - t, t]);
      edgeVertex.set(key, v);
    }
    return v;
  };
  const raw: number[] = [];
  const offsets = [0, 1, 2, 3, 4, 5, 6, 7].map(c => (c >> 2 & 1) * step[0] + (c >> 1 & 1) * step[1] + (c & 1) * step[2]);
  const value = new Float64Array(8), index8 = new Int32Array(8);
  for (let x = 0; x + 1 < sx; x++) for (let y = 0; y + 1 < sy; y++) for (let z = 0; z + 1 < sz; z++) {
    const base = lattice.index(x, y, z);
    let negative = 0, all = true;
    for (let c = 0; c < 8; c++) {
      const i = base + offsets[c];
      if (!known[i]) { all = false; break; }
      index8[c] = i; value[c] = uncut[i];
      if (value[c] <= 0) negative++;
    }
    if (!all || negative === 0 || negative === 8) continue;
    for (const tet of TETRAHEDRA) {
      const inside: number[] = [], out: number[] = [];
      for (const c of tet) (value[c] > 0 ? inside : out).push(index8[c]);
      if (!inside.length || !out.length) continue;
      let tri: number[][];
      if (out.length === 1) tri = [[latticeVertex(out[0], inside[0]), latticeVertex(out[0], inside[1]), latticeVertex(out[0], inside[2])]];
      else if (out.length === 3) tri = [[latticeVertex(inside[0], out[0]), latticeVertex(inside[0], out[1]), latticeVertex(inside[0], out[2])]];
      else {
        const [a, b] = inside, [c, d] = out;
        const ac = latticeVertex(a, c), ad = latticeVertex(a, d), bc = latticeVertex(b, c), bd = latticeVertex(b, d);
        tri = [[ac, ad, bd], [ac, bd, bc]];
      }
      // Orient out of the material: along (carved centroid - material centroid).
      let dx = 0, dy = 0, dz = 0;
      for (const i of out) { nodePosition(i, pa); dx += pa[0] / out.length; dy += pa[1] / out.length; dz += pa[2] / out.length; }
      for (const i of inside) { nodePosition(i, pa); dx -= pa[0] / inside.length; dy -= pa[1] / inside.length; dz -= pa[2] / inside.length; }
      for (const [p, q, r] of tri) {
        if (p === q || q === r || r === p) continue;
        const ux = VP[3 * q] - VP[3 * p], uy = VP[3 * q + 1] - VP[3 * p + 1], uz = VP[3 * q + 2] - VP[3 * p + 2];
        const wx = VP[3 * r] - VP[3 * p], wy = VP[3 * r + 1] - VP[3 * p + 1], wz = VP[3 * r + 2] - VP[3 * p + 2];
        const dot = (uy * wz - uz * wy) * dx + (uz * wx - ux * wz) * dy + (ux * wy - uy * wx) * dz;
        if (dot >= 0) raw.push(p, q, r); else raw.push(p, r, q);
      }
    }
  }
  // Restriction to phi_pia > 0 (marching triangles; phi_pia is linear on each tetrahedron, so a crossing is the
  // combination of its edge's two vertices' nodes).
  const crossingOf = new Map<number, number>();
  const restrictionCrossing = (a: number, b: number) => {
    if (VS[a] === 0) return a;
    if (VS[b] === 0) return b;
    const key = a < b ? a * 4294967296 + b : b * 4294967296 + a;
    let v = crossingOf.get(key);
    if (v !== undefined) return v;
    const t = VS[a] / (VS[a] - VS[b]);
    const weights = new Map<number, number>();
    for (let k = 0; k < 4; k++) {
      const ia = VN[4 * a + k], ib = VN[4 * b + k];
      if (ia >= 0) weights.set(ia, (weights.get(ia) ?? 0) + (1 - t) * VW[4 * a + k]);
      if (ib >= 0) weights.set(ib, (weights.get(ib) ?? 0) + t * VW[4 * b + k]);
    }
    v = addVertex([...weights.keys()], [...weights.values()]);
    VS[v] = 0;
    crossingOf.set(key, v);
    return v;
  };
  const wallTris: number[] = [];
  for (let t = 0; t < raw.length; t += 3) {
    const tri = [raw[t], raw[t + 1], raw[t + 2]];
    const keep = tri.map(v => VS[v] >= 0);
    const kept = keep.filter(Boolean).length;
    if (kept === 3) { wallTris.push(...tri); continue; }
    if (!kept) continue;
    // Rotate (winding preserved) so the lone vertex comes first.
    let r = 0;
    for (let k = 0; k < 3; k++) if (keep[k] !== keep[(k + 1) % 3] && keep[k] !== keep[(k + 2) % 3]) r = k;
    const [p, q, s] = [tri[r], tri[(r + 1) % 3], tri[(r + 2) % 3]];
    const pq = restrictionCrossing(p, q), ps = restrictionCrossing(p, s);
    const push = (a: number, b: number, c: number) => { if (a !== b && b !== c && c !== a) wallTris.push(a, b, c); };
    if (keep[r]) push(p, pq, ps);
    else { push(pq, q, s); push(pq, s, ps); }
  }
  const t2 = performance.now();

  // (a) The pial patch.
  const piaLoops: number[][] = [], hidden: number[] = [];
  const patchFace: number[] = [], patchBary: number[] = [], patchTris: number[] = [], patchCrossing: boolean[] = [];
  const patchSourceFaces: number[] = [];
  const piaGap: number[] = [];
  if (input.pial) {
    const {positions: P, triangles: T} = input.pial;
    const local = [0, 0, 0];
    const uncutAt = (x: number, y: number, z: number) => linearAt(lattice, uncut, known, lattice.local([x, y, z], local), half);
    // Source pial vertices in the band against the lattice pia (the engine's collision term), unclamped samples only.
    const vertexInBox = (v: number) => {
      lattice.local([P[3 * v], P[3 * v + 1], P[3 * v + 2]], local);
      return local[0] >= 0 && local[1] >= 0 && local[2] >= 0 && local[0] < sx - 1 && local[1] < sy - 1 && local[2] < sz - 1;
    };
    const inBox = new Uint8Array(P.length / 3);
    for (let v = 0; v < inBox.length; v++) if (vertexInBox(v)) {
      inBox[v] = 1;
      const x = Math.floor(local[0]), y = Math.floor(local[1]), z = Math.floor(local[2]);
      const cell = nodeOwner[lattice.index(x, y, z)];
      if (cell < 0 || !rowOf.get(cell)?.[3]) continue;
      const d = linearAt(lattice, pia, known, local, NaN);
      if (Number.isFinite(d) && Math.abs(d) < half * .99) piaGap.push(Math.abs(d));
    }
    // Candidate triangles: any lattice node within one node of the triangle's box carved or opened.
    const lo3 = [0, 0, 0], hi3 = [0, 0, 0];
    const keyOf = new Map<string, number>();
    type Sub = {key: string; face: number; bary: [number, number, number]; rest: [number, number, number]; u: number};
    const subs: Sub[] = [];
    const subVertex = (key: string, face: number, bary: [number, number, number]) => {
      let id = keyOf.get(key);
      if (id !== undefined) return id;
      const a = T[3 * face], b = T[3 * face + 1], c = T[3 * face + 2];
      const rest = [0, 1, 2].map(k => bary[0] * P[3 * a + k] + bary[1] * P[3 * b + k] + bary[2] * P[3 * c + k]) as [number, number, number];
      id = subs.length;
      subs.push({key, face, bary, rest, u: uncutAt(rest[0], rest[1], rest[2])});
      keyOf.set(key, id);
      return id;
    };
    const patchVertexOf = new Map<number, number>(), crossingVertex = new Map<string, number>();
    const patchVertex = (sub: number) => {
      let v = patchVertexOf.get(sub);
      if (v === undefined) {
        const s = subs[sub];
        v = patchFace.length; patchFace.push(s.face); patchBary.push(...s.bary); patchCrossing.push(false);
        patchVertexOf.set(sub, v);
      }
      return v;
    };
    const crossing = (kept: number, gone: number, face: number) => {
      const A = subs[kept], B = subs[gone];
      const key = A.key < B.key ? A.key + '|' + B.key : B.key + '|' + A.key;
      let v = crossingVertex.get(key);
      if (v !== undefined) return v;
      // Bisection of the piecewise-linear uncut along the straight rest segment (canonical direction).
      const [first, second] = A.key < B.key ? [A, B] : [B, A];
      let lo = 0, hi = 1;
      const firstKept = first.u > 0;
      for (let it = 0; it < 24; it++) {
        const t = (lo + hi) / 2;
        const u = uncutAt(first.rest[0] + t * (second.rest[0] - first.rest[0]), first.rest[1] + t * (second.rest[1] - first.rest[1]),
          first.rest[2] + t * (second.rest[2] - first.rest[2]));
        if ((u > 0) === firstKept) lo = t; else hi = t;
      }
      const t = (lo + hi) / 2;
      // Both endpoints lie on the source triangle being clipped; express the crossing there.
      const baryOn = (s: Sub) => s.face === face ? s.bary : reBary(s, face);
      const ba = baryOn(first), bb = baryOn(second);
      v = patchFace.length; patchFace.push(face);
      patchBary.push(ba[0] + t * (bb[0] - ba[0]), ba[1] + t * (bb[1] - ba[1]), ba[2] + t * (bb[2] - ba[2]));
      patchCrossing.push(true);
      crossingVertex.set(key, v);
      return v;
    };
    // Barycentrics of a sub-vertex on another face sharing its edge (by rest position).
    const reBary = (s: Sub, face: number): [number, number, number] => {
      const a = T[3 * face], b = T[3 * face + 1], c = T[3 * face + 2];
      return barycentric(s.rest, P, a, b, c);
    };
    const triangles = T.length / 3;
    for (let f = 0; f < triangles; f++) {
      const a = T[3 * f], b = T[3 * f + 1], c = T[3 * f + 2];
      if (!inBox[a] && !inBox[b] && !inBox[c]) continue;
      for (let k = 0; k < 3; k++) {
        lo3[k] = Math.min(P[3 * a + k], P[3 * b + k], P[3 * c + k]); hi3[k] = Math.max(P[3 * a + k], P[3 * b + k], P[3 * c + k]);
      }
      lattice.local(lo3, lo3); lattice.local(hi3, hi3);
      let near = false;
      for (let x = Math.max(0, Math.floor(lo3[0]) - 1); x <= Math.min(sx - 1, Math.ceil(hi3[0]) + 1) && !near; x++)
        for (let y = Math.max(0, Math.floor(lo3[1]) - 1); y <= Math.min(sy - 1, Math.ceil(hi3[1]) + 1) && !near; y++)
          for (let z = Math.max(0, Math.floor(lo3[2]) - 1); z <= Math.min(sz - 1, Math.ceil(hi3[2]) + 1); z++) {
            const i = lattice.index(x, y, z);
            if (known[i] && uncut[i] <= 0) { near = true; break; }
          }
      if (!near) continue;
      // Subdivide (canonical keys: an edge midpoint is keyed by its two endpoint keys, so neighbours share it).
      let level: Array<[number, number, number]> = [[subVertex('v' + a, f, [1, 0, 0]), subVertex('v' + b, f, [0, 1, 0]), subVertex('v' + c, f, [0, 0, 1])]];
      const midpoint = (p: number, q: number) => {
        const A = subs[p], B = subs[q];
        const key = A.key < B.key ? '(' + A.key + ',' + B.key + ')' : '(' + B.key + ',' + A.key + ')';
        const ba = A.face === f ? A.bary : reBary(A, f), bb = B.face === f ? B.bary : reBary(B, f);
        return subVertex(key, f, [(ba[0] + bb[0]) / 2, (ba[1] + bb[1]) / 2, (ba[2] + bb[2]) / 2]);
      };
      for (let l = 0; l < PIAL_CLIP_LEVELS; l++) {
        const next: typeof level = [];
        for (const [p, q, r] of level) {
          const pq = midpoint(p, q), qr = midpoint(q, r), rp = midpoint(r, p);
          next.push([p, pq, rp], [pq, q, qr], [rp, qr, r], [pq, qr, rp]);
        }
        level = next;
      }
      if (level.every(tri => tri.every(s => subs[s].u > 0))) continue;
      hidden.push(f);
      for (const tri of level) {
        const keep = tri.map(s => subs[s].u > 0), kept = keep.filter(Boolean).length;
        if (kept === 3) { patchTris.push(patchVertex(tri[0]), patchVertex(tri[1]), patchVertex(tri[2])); continue; }
        if (!kept) continue;
        let r = 0;
        for (let k = 0; k < 3; k++) if (keep[k] !== keep[(k + 1) % 3] && keep[k] !== keep[(k + 2) % 3]) r = k;
        const [p, q, s] = [tri[r], tri[(r + 1) % 3], tri[(r + 2) % 3]];
        if (keep[r]) patchTris.push(patchVertex(p), crossing(p, q, f), crossing(p, s, f));
        else {
          const pq = crossing(q, p, f), ps = crossing(s, p, f);
          patchTris.push(pq, patchVertex(q), patchVertex(s), pq, patchVertex(s), ps);
        }
      }
      while (patchSourceFaces.length < patchTris.length / 3) patchSourceFaces.push(f);
    }
    // Loops of the clipped edge: patch boundary edges between two crossings, directed as in the patch.
    piaLoops.push(...directedLoops(patchTris, v => patchCrossing[v]));
  }
  const t3 = performance.now();

  // (c) The weld: zipper each pial loop to the nearest wall boundary loop (restriction crossings).
  const wallLoops = directedLoops(wallTris, v => VS[v] === 0);
  const extraFace: number[] = [], extraBary: number[] = [];
  const weldReport: Array<{pial: number; radius: number; wall: number; centreDistance: number; centre: number[]; flipped?: boolean}> = [];
  const firstExtra = VS.length;
  let weldTriangles = 0, welded = 0, flipped = 0, capTriangles = 0;
  // Pial holes with no wall edge of their own (the source mesh and the lattice pia disagree there by up to the
  // measured pia gap): closed by a fan of wall-material triangles on the pial points, at the pial surface.
  const capped: number[][] = [];
  if (input.pial && piaLoops.length) {
    const {positions: P, normals: PN, triangles: T} = input.pial;
    const patchPoint = (v: number, out: number[]) => {
      const f = patchFace[v], w = [patchBary[3 * v], patchBary[3 * v + 1], patchBary[3 * v + 2]];
      out[0] = out[1] = out[2] = 0;
      for (let k = 0; k < 3; k++) { const i = T[3 * f + k]; for (let a = 0; a < 3; a++) out[a] += w[k] * P[3 * i + a]; }
      return out;
    };
    const centroid = (loop: number[], at: (v: number, out: number[]) => number[]) => {
      const c = [0, 0, 0], p = [0, 0, 0];
      for (const v of loop) { at(v, p); c[0] += p[0] / loop.length; c[1] += p[1] / loop.length; c[2] += p[2] / loop.length; }
      return c;
    };
    const wallPoint = (v: number, out: number[]) => { out[0] = VP[3 * v]; out[1] = VP[3 * v + 1]; out[2] = VP[3 * v + 2]; return out; };
    const area = (loop: number[], at: (v: number, out: number[]) => number[]) => {
      const s = [0, 0, 0], p = [0, 0, 0], q = [0, 0, 0];
      for (let i = 0; i < loop.length; i++) {
        at(loop[i], p); at(loop[(i + 1) % loop.length], q);
        s[0] += p[1] * q[2] - p[2] * q[1]; s[1] += p[2] * q[0] - p[0] * q[2]; s[2] += p[0] * q[1] - p[1] * q[0];
      }
      return s;
    };
    // Match by vote: each pial crossing votes for the wall loop of its nearest wall boundary vertex (spatial hash).
    const bucket = new Map<string, number[]>(), loopOf = new Map<number, number>();
    const cellKey = (x: number, y: number, z: number) => Math.floor(x * 2) + ',' + Math.floor(y * 2) + ',' + Math.floor(z * 2);
    wallLoops.forEach((loop, i) => { for (const v of loop) {
      loopOf.set(v, i);
      const k = cellKey(VP[3 * v], VP[3 * v + 1], VP[3 * v + 2]);
      (bucket.get(k) ?? bucket.set(k, []).get(k)!).push(v);
    } });
    const nearestWall = (p: number[]) => {
      let best = -1, distance = Infinity;
      const bx = Math.floor(p[0] * 2), by = Math.floor(p[1] * 2), bz = Math.floor(p[2] * 2);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
        for (const v of bucket.get((bx + dx) + ',' + (by + dy) + ',' + (bz + dz)) ?? []) {
          const d = Math.hypot(VP[3 * v] - p[0], VP[3 * v + 1] - p[1], VP[3 * v + 2] - p[2]);
          if (d < distance) { distance = d; best = v; }
        }
      return {vertex: best, distance};
    };
    // Copies of the pial crossings in the wall: posed by the pia, with the pia's normals.
    const copyLoop = (loop: number[]) => loop.map(v => {
      const id = VS.length;
      const at = patchPoint(v, [0, 0, 0]);
      const f = patchFace[v], w = [patchBary[3 * v], patchBary[3 * v + 1], patchBary[3 * v + 2]];
      const nn = [0, 0, 0];
      for (let k = 0; k < 3; k++) { const i = T[3 * f + k]; for (let a = 0; a < 3; a++) nn[a] += w[k] * PN[3 * i + a]; }
      const l = Math.hypot(nn[0], nn[1], nn[2]) || 1;
      VN.push(-1, -1, -1, -1); VW.push(0, 0, 0, 0); VP.push(...at); VS.push(0); VNor.push(nn[0] / l, nn[1] / l, nn[2] / l);
      extraFace.push(f); extraBary.push(...w);
      return id;
    });
    const used = new Set<number>();
    const ordered = [...piaLoops].sort((a, b) => b.length - a.length);
    for (const loop of ordered) {
      if (loop.length < 3) continue;
      const c = centroid(loop, patchPoint);
      const votes = new Map<number, {count: number; distance: number}>();
      const p = [0, 0, 0];
      let radius = 0;
      for (const v of loop) {
        patchPoint(v, p);
        radius = Math.max(radius, Math.hypot(p[0] - c[0], p[1] - c[1], p[2] - c[2]));
        const near = nearestWall(p);
        if (near.vertex < 0) continue;
        const i = loopOf.get(near.vertex)!;
        if (used.has(i)) continue;
        const vote = votes.get(i) ?? {count: 0, distance: 0};
        vote.count++; vote.distance += near.distance; votes.set(i, vote);
      }
      let best = -1, bestVote = {count: 0, distance: Infinity};
      for (const [i, vote] of votes) if (vote.count > bestVote.count) { best = i; bestVote = vote; }
      const meanDistance = best >= 0 ? bestVote.distance / bestVote.count : Infinity;
      weldReport.push({pial: loop.length, radius, wall: best >= 0 ? wallLoops[best].length : 0, centreDistance: meanDistance, centre: c});
      // A wall loop belongs to this hole when at least half the hole's edge is within half a millimetre of it.
      if (best < 0 || bestVote.count < loop.length / 2 || meanDistance > .5 / spacingMm) { capped.push(loop); continue; }
      used.add(best);
      welded++;
      const copies = copyLoop(loop);
      // The strip walks the pial loop forward and the wall loop backward (both are boundaries of one oriented surface).
      let ring = [...wallLoops[best]].reverse();
      const ap = area(loop, patchPoint), aw = area(ring, wallPoint);
      if (ap[0] * aw[0] + ap[1] * aw[1] + ap[2] * aw[2] < 0) { ring = ring.reverse(); flipped++; weldReport[weldReport.length - 1].flipped = true; }
      const p0 = patchPoint(loop[0], [0, 0, 0]);
      let start = 0, near = Infinity;
      ring.forEach((v, i) => { const d = (VP[3 * v] - p0[0]) ** 2 + (VP[3 * v + 1] - p0[1]) ** 2 + (VP[3 * v + 2] - p0[2]) ** 2; if (d < near) { near = d; start = i; } });
      ring = [...ring.slice(start), ...ring.slice(0, start)];
      const m = copies.length, k = ring.length;
      const d2 = (a: number, b: number) => (VP[3 * a] - VP[3 * b]) ** 2 + (VP[3 * a + 1] - VP[3 * b + 1]) ** 2 + (VP[3 * a + 2] - VP[3 * b + 2]) ** 2;
      let i = 0, j = 0;
      while (i < m || j < k) {
        const pi = copies[i % m], pn = copies[(i + 1) % m], wj = ring[j % k], wn = ring[(j + 1) % k];
        const advanceP = j >= k || (i < m && d2(pn, wj) <= d2(pi, wn));
        if (advanceP) { wallTris.push(pi, wj, pn); i++; } else { wallTris.push(pi, wj, wn); j++; }
        weldTriangles++;
      }
    }
    for (const loop of capped) {
      const copies = copyLoop(loop);
      for (let i = 1; i + 1 < copies.length; i++) { wallTris.push(copies[0], copies[i + 1], copies[i]); capTriangles++; }
    }
  }
  const t4 = performance.now();
  // Compact the node table.
  const vertexCount = VS.length;
  const vertexNodes = new Int32Array(4 * vertexCount).fill(-1), vertexWeights = new Float32Array(4 * vertexCount);
  for (let v = 0; v < vertexCount; v++) for (let k = 0; k < 4; k++) {
    const i = VN[4 * v + k];
    if (i < 0) continue;
    vertexNodes[4 * v + k] = nodeId(i); vertexWeights[4 * v + k] = VW[4 * v + k];
  }
  const nodePositions = new Float32Array(3 * nodeList.length), nodeOwners = new Int32Array(nodeList.length);
  nodeList.forEach((i, id) => { nodePosition(i, pa); nodePositions.set(pa, 3 * id); nodeOwners[id] = nodeOwner[i]; });
  const pialFace = new Int32Array(vertexCount).fill(-1), pialBary = new Float32Array(3 * vertexCount);
  for (let e = 0; e < extraFace.length; e++) { pialFace[firstExtra + e] = extraFace[e]; pialBary.set(extraBary.slice(3 * e, 3 * e + 3), 3 * (firstExtra + e)); }
  const owners = new Int32Array(vertexCount);
  for (let v = 0; v < vertexCount; v++)
    owners[v] = (Math.floor(VP[3 * v] + .5) * ny + Math.floor(VP[3 * v + 1] + .5)) * nz + Math.floor(VP[3 * v + 2] + .5);
  const latticeOrigin = [0, 1, 2].map(a => lattice.coordinate(0, a)) as [number, number, number];
  const t5 = performance.now();
  return {positions: Float32Array.from(VP), normals: Float32Array.from(VNor), owners, vertexNodes, vertexWeights, pialFace, pialBary,
    wall: Uint32Array.from(wallTris), nodes: {positions: nodePositions, owners: nodeOwners},
    patch: {face: Int32Array.from(patchFace), bary: Float32Array.from(patchBary), triangles: Uint32Array.from(patchTris), sourceFaces: Uint32Array.from(patchSourceFaces)},
    hidden: Uint32Array.from(hidden), weldReport, carved: {values: carved, size: [sx, sy, sz], origin: latticeOrigin, step: 1 / n},
    stats: {rows: rows.length, shellCells, latticePoints: points, vertices: vertexCount, wallTriangles: wallTris.length / 3,
      patchTriangles: patchTris.length / 3, hiddenTriangles: hidden.length, weldTriangles, pialLoops: piaLoops.length, wallLoops: wallLoops.length,
      weldedLoops: welded, cappedLoops: capped.length, capTriangles, flippedLoops: flipped, depthQueries, carvedSamples,
      piaVsField: {n: piaGap.length, p50: percentile(piaGap, .5), p95: percentile(piaGap, .95), max: piaGap.length ? Math.max(...piaGap) : null},
      ms: {lattice: t1 - t0, wall: t2 - t1, pia: t3 - t2, weld: t4 - t3, total: t5 - t0}}};
}

/** Barycentric weights of point p in triangle (a, b, c) of positions P (clamped onto the triangle). */
function barycentric(p: readonly number[], P: ArrayLike<number>, a: number, b: number, c: number): [number, number, number] {
  const v0 = [0, 1, 2].map(k => P[3 * b + k] - P[3 * a + k]), v1 = [0, 1, 2].map(k => P[3 * c + k] - P[3 * a + k]);
  const v2 = [0, 1, 2].map(k => p[k] - P[3 * a + k]);
  const dot = (u: number[], w: number[]) => u[0] * w[0] + u[1] * w[1] + u[2] * w[2];
  const d00 = dot(v0, v0), d01 = dot(v0, v1), d11 = dot(v1, v1), d20 = dot(v2, v0), d21 = dot(v2, v1);
  const den = d00 * d11 - d01 * d01 || 1;
  const v = (d11 * d20 - d01 * d21) / den, w = (d00 * d21 - d01 * d20) / den;
  return [1 - v - w, v, w];
}

/** Closed loops of the boundary edges whose both endpoints pass `on`, directed as in their triangles. */
export function directedLoops(triangles: ArrayLike<number>, on: (v: number) => boolean) {
  const count = new Map<number, number>();
  const key = (a: number, b: number) => a < b ? a * 4294967296 + b : b * 4294967296 + a;
  for (let t = 0; t < triangles.length; t += 3) for (let e = 0; e < 3; e++) {
    const k = key(triangles[t + e], triangles[t + (e + 1) % 3]);
    count.set(k, (count.get(k) ?? 0) + 1);
  }
  const next = new Map<number, number>();
  for (let t = 0; t < triangles.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = triangles[t + e], b = triangles[t + (e + 1) % 3];
    if (count.get(key(a, b)) === 1 && on(a) && on(b) && !next.has(a)) next.set(a, b);
  }
  const loops: number[][] = [], seen = new Set<number>();
  for (const start of next.keys()) {
    if (seen.has(start)) continue;
    const loop: number[] = [];
    let v: number | undefined = start;
    while (v !== undefined && !seen.has(v)) { seen.add(v); loop.push(v); v = next.get(v); }
    if (v === start && loop.length >= 3) loops.push(loop);
  }
  return loops;
}

function blur(values: Float32Array, size: readonly number[], sigma: number) {
  const radius = Math.ceil(3 * sigma), kernel: number[] = [];
  let sum = 0;
  for (let i = -radius; i <= radius; i++) { const w = Math.exp(-(i * i) / (2 * sigma * sigma)); kernel.push(w); sum += w; }
  for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
  const [sx, sy, sz] = size, strides = [sy * sz, sz, 1], line = new Float32Array(Math.max(sx, sy, sz));
  for (let axis = 0; axis < 3; axis++) {
    const m = size[axis], stride = strides[axis], others = [0, 1, 2].filter(a => a !== axis);
    for (let u = 0; u < size[others[0]]; u++) for (let w = 0; w < size[others[1]]; w++) {
      const base = u * strides[others[0]] + w * strides[others[1]];
      for (let i = 0; i < m; i++) line[i] = values[base + i * stride];
      for (let i = 0; i < m; i++) {
        let acc = 0;
        for (let k = -radius; k <= radius; k++) acc += kernel[k + radius] * line[Math.max(0, Math.min(m - 1, i + k))];
        values[base + i * stride] = acc;
      }
    }
  }
}

/** Decode and check a view field; null when it is absent or not a known law. */
export function materialBoundaryOf(view: unknown): MaterialBoundaryView | null {
  const field = (view as {materialBoundaryV1?: MaterialBoundaryView} | null)?.materialBoundaryV1;
  if (!field || !isMaterialBoundaryLaw(field.materialBoundary) || field.schema !== MATERIAL_BOUNDARY_VIEW_SCHEMAS[field.materialBoundary] ||
    field.wordBits !== 32) return null;
  return field;
}
