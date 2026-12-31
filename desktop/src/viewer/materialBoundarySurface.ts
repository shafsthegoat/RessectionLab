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
 *       by a local zipper strip that shares the patch's crossing vertices (posed by the pia) and the wall's boundary
 *       vertices (posed by the lattice). Unmatched boundaries are left as measured.
 * Positions are never smoothed. Shading normals are the field gradient at the nodes, interpolated (under v2 and v3 the
 * Sobel gradient of the engine's phi_uncut, which its clamped cells make a step; for the binary
 * v1 field, of the field blurred by NORMAL_SIGMA sub-samples, so 0.25 mm facets are not lit as facets).
 *
 * Laws: 'pia-clipped-v1' has a binary phi_uncut (+h/2 retained, -h/2 carved): the wall is the 0.25 mm sub-sample
 * staircase of the collision field, drawn as it is. 'pia-clipped-v2' carries an int8 uncut distance per sub-sample
 * (`rowUncutDistance`), drawn exactly. Pure: no three.js objects (runs in a worker). */
import type {Shape3} from './coordinates';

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
type LegacyMaterialBoundaryRow = [source: number, label: number, maskWords: number[] | null, pialDistanceB64: string | null, uncutDistanceB64?: string | null];
export type LabelBoundaryRow = [source:number,label:number,vacant:boolean,f:string|null,g:string|null,carrier:string|null];
export type MaterialBoundaryRow = LegacyMaterialBoundaryRow|LabelBoundaryRow;
const LABEL_VIEW_SCHEMA='resectionlab.material-boundary-view.v3';
export const labelBoundaryRow=(row:MaterialBoundaryRow|undefined):row is LabelBoundaryRow=>typeof row?.[2]==='boolean';
export interface MaterialBoundaryView {
  /** Native episode only. Already absent at the authored start, so the exposure still owns these openings. */
  nativeBaselineRemoved?: readonly number[];
  /** Grid cuts already applied by the native runner at the first frame. */
  nativeStartEdits?: boolean;
  /** Immutable little endian rows of flat cell, low and high coverage bits. */
  nativeRestSamplesV1?: string;
  nativeCutFront?: 1;
  nativeGapRows?: 1;
  uncutDistanceQuantumMm?: number;
  schema: string; materialBoundary: string; sceneId: string; shape: Shape3; affine: number[][];
  subSamplesPerAxis: number; wordBits: number; pialDistanceQuantumMm: number; bandMm: number; bandDigest: string;
  rows: MaterialBoundaryRow[];
  labelBoundary?:{law:string};
}
/** The row's int8 uncut distance (base64) under v2, else null (v1: binary from the mask). The one place that names
 * the v2 row field, so the contract's final name is swapped here. */
export function rowUncutDistance(law: string, row: MaterialBoundaryRow): string | null {
  return isFrontLaw(law) ? (labelBoundaryRow(row)?row[3]:row[4]??null) : null;
}

/** The law whose drawn set the engine collides with (`contactPrimitive`): the renderer takes its fields as they are. */
export const POLYTOPE_LAW = 'pia-clipped-v3';
/** Which cells take the engine's values instead of the display rules (`surgical_material_boundary._cell_values`):
 * 'unlabelled': a label-0 cell (phi_pia = phi_uncut = -clamp under v3; with `unlabelledClamp` under v1 and v2,
 * phi_pia = -clamp and phi_uncut = +clamp); 'polytope': under v3 a labelled drawn row's own pia row (+clamp where
 * none is stored) and uncut row (+clamp where none), not clipped to +clamp above the pia and not extended; null:
 * the display rules (source pial depth for shell and outside cells, binary uncut from the mask). */
export function cellRule(law: string, label: number, outside: boolean, row: boolean, unlabelledClamp?: boolean): 'unlabelled' | 'polytope' | null {
  if (!label && (unlabelledClamp ?? law === POLYTOPE_LAW)) return 'unlabelled';
  return law === POLYTOPE_LAW && row && !outside ? 'polytope' : null;
}

/** Under v3, a row with no retained sub-sample, no stored uncut row and some sub-sample inside the pia: a cell the
 * engine removed whole, which carries phi_uncut = -clamp (`_cell_values`). The engine's mask is clipped by the pia, so
 * a cell wholly outside it (exterior) also retains nothing; it is present and carries +clamp. A cell the carve
 * emptied keeps its stored row. */
function removedWhole(rule: string | null, words: readonly number[] | null, pia: Float32Array) {
  return rule === 'polytope' && words !== null && words.every(w => w === 0) && pia.some(p => p > 0);
}

/** Gaussian σ (sub-samples) of the binary v1 field whose gradient gives the SHADING normal only. */
export const NORMAL_SIGMA = 1.0;
/** How far (mm) a never-material sample above the cut looks down the exterior direction for carved material: the
 * uncut field is extended above the pia so its zero set crosses the pia instead of running along it. */
export const OPENING_REACH_MM = 1.0;
/** Opening rule (v1, v2): a never-material sample above the cut opens the registered pia when, walking down the exterior
 * direction, it meets a carved sample before any drawn material. Samples inside the pia that the engine does not count
 * as material (labels outside the drawn set: the assumed dura, unlabelled cells) are walked through and opened with it,
 * at most `OPENING_UNDRAWN_MM` of them: a retained drawn sample (an overhang, a fold) stops the walk, so the pia stays
 * over it. Without the walk the undrawn layer left a roof of positive uncut field under the pia over a cut. */
export const OPENING_UNDRAWN_MM = 3.0;
/** Half-sample steps of the opening walk: the exterior reach (samples outside the pia) and the whole walk. */
export function openingSteps(spacingMm: number, n: number) {
  return {exterior: Math.ceil(OPENING_REACH_MM / spacingMm * n * 2), total: Math.ceil((OPENING_REACH_MM + OPENING_UNDRAWN_MM) / spacingMm * n * 2)};
}
/** The opening walk of one start node `i` (known, never material, outside the pia): `nodeAt(t)` is the lattice index
 * `t` half-sample steps down the exterior direction (-1 outside the box). On reaching a carved sample the start and the
 * undrawn samples passed take its negative uncut value and the opened mark .999. */
export function openFrom(L: {known: Uint8Array; material: Uint8Array; carved: Float32Array; pia: Float32Array; uncut: Float32Array},
  i: number, nodeAt: (t: number) => number, steps: {exterior: number; total: number}) {
  let outside = 0, passed: number[] | null = null;
  for (let t = 0; t < steps.total; t++) {
    const j = nodeAt(t);
    if (j < 0 || !L.known[j]) return;
    if (L.carved[j] === 1) {
      const u = Math.min(L.uncut[j], -1e-6);
      L.carved[i] = .999; L.uncut[i] = u;
      if (passed) for (const k of passed) { L.carved[k] = .999; L.uncut[k] = Math.min(L.uncut[k], u); }
      return;
    }
    if (L.material[j]) return;
    if (L.pia[j] > 0) { if (L.carved[j] !== .999 && L.material[j] === 0) (passed ??= []).push(j); }
    else if (++outside > steps.exterior) return;
  }
}
/** Subdivision levels of a clipped pial triangle (edges 0.4–0.9 mm become 0.1–0.23 mm, under one sub-sample). */
export const PIAL_CLIP_LEVELS = 2;
/** |phi_pia| (mm) under which a wall vertex is snapped onto the restriction (no sliver triangles at the rim). */
const SNAP_MM = 1e-4;

/** Corner c = 4i + 2j + k of a lattice cube, and the engine's six tetrahedra (`_TETRAHEDRA`, a Kuhn split). */
export const TETRAHEDRA = [[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7], [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]];

// The four signs select the same edges in the same order for every
// native crossing. Keep the original diagonal and orient by the actual
// interpolated points below, including exact-zero endpoints.
export const nativeSections=Array.from({length:256},(_,signs)=>TETRAHEDRA.flatMap(tet=>{
  const inside=tet.filter(c=>signs&(1<<c)),outside=tet.filter(c=>!(signs&(1<<c)));
  if(!inside.length||!outside.length)return [];
  const [a,b,c]=inside,[x,y,z]=outside;
  const edges=outside.length===1?[x,a,x,b,x,c]:inside.length===1?[a,x,a,y,a,z]:[a,x,a,y,b,x,b,y];
  const delta=[4,2,1].map(mask=>outside.filter(i=>i&mask).length/outside.length-inside.filter(i=>i&mask).length/inside.length);
  return [{edges,delta}];
}));


const NO_VERTEX: readonly number[] = [];
/** Minimum total squared bridge length along two oriented, closed loops.
 * Each move consumes one edge. The terminal pair must close both loops,
 * and no edge can cross the distance limit. Bound the retry allocation
 * on malformed or very long loops. The usual nearest walk is linear. */
export function boundedRimWalk(m:number,k:number,distance2:(i:number,j:number)=>number,limit2:number) {
  const width=k+1;
  if((m+1)*width>4_000_000)return null;
  const previous=new Uint8Array((m+1)*width);
  const cost=new Float64Array(width).fill(Infinity);
  // Only what the row before reached, and what follows on from it, can be reached: a long rim costs its length times a narrow band.
  let first=0,last=0;
  for(let i=0;i<=m;i++){
    let reachable=false;
    for(let j=first,until=last;j<=k;j++){
      const above=cost[j],left=j?cost[j-1]:Infinity;
      if(j>until&&left===Infinity)break;
      const best=i||j?Math.min(above,left):0;
      cost[j]=Infinity;
      if(!Number.isFinite(best))continue;
      const d=distance2(i%m,j%k);
      if(!(d<=limit2))continue;
      cost[j]=best+d;
      previous[i*width+j]=above<left?1:0;
      if(!reachable)first=j;
      last=j;
      reachable=true;
    }
    if(!reachable)return null;
  }
  if(!Number.isFinite(cost[k]))return null;
  const path=new Uint8Array(m+k);
  for(let i=m,j=k;i||j;){
    const up=previous[i*width+j];
    path[i+j-1]=up;
    if(up)i--;else j--;
  }
  return path;
}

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
  /** Unlabelled cells (label 0) take the engine's values: phi_pia = -clamp and, under pia-clipped-v3, phi_uncut =
   * -clamp (+clamp under v1 and v2). Default: under v3 only (the polytope rule, see `cellRule`). */
  unlabelledClamp?: boolean;
  /** Labels drawn by this surface (brain parenchyma, tumour, vessels). Other labelled cells (scalp, bone, dura:
   * drawn by their own layers) are outside it. Default: every non-zero label. */
  brainLabels?: ReadonlySet<number>;
  /** Static native sheets may be wound independently of the material (both skull tables face out). */
  sourceShell?: boolean;
  /** Native signed cut. The sheet owns rim motion, the cut owns its lighting normal. */
  nativeFront?: boolean;
  walks?:RimWalkCache;
  /** The registered rest pial mesh (voxel coordinates) to clip and weld; absent: the wall alone. */
  pial?: {positions: Float32Array; normals: Float32Array; triangles: Uint32Array};
}

// Worker-local. Walks are valid only for the exact ordered pair of loops.
// Store ring-relative indices, since another loop can renumber this one.
export type RimWalk={rim:number[][];wall:number[][];strip:number[];greedy:number};
export type RimWalkCache={previous:readonly RimWalk[];next:RimWalk[];hits:number;steps?:number};

// Index only free greedy steps. A forced tail or a globally solved walk
// depends on both loop lengths and must never supply a local decision.
function bridgeKey(p:number[],w:number[],at:number){
  return p[0]+3*p[1]+7*p[2]+13*w[at]+17*w[at+1]+23*w[at+2];
}
function spanIndex(previous:readonly RimWalk[]){
  const index=new Map<number,{walk:RimWalk;at:number}>();
  for(const walk of previous)for(let at=0;at<walk.greedy;at+=3){
    const key=bridgeKey(walk.rim[-1-walk.strip[at]],walk.wall[walk.strip[at+1]],0);
    index.set(key,{walk,at});
  }
  return index;
}
function samePoint(p:number[],q:number[],at=0){
  return p[0]===q[at]&&p[1]===q[at+1]&&p[2]===q[at+2];
}

export interface BandSurface {
  nativeFront?: boolean;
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
  /** Schema-v3 label boundary. Source ownership of each pure wall triangle: (carrier cell, carrier sample bit). */
  wallOwners?:Int32Array;
  /** Material skin is retained separately when a registered pia supplies the drawn surface. */
  skin?:Uint32Array;
  skinOwners?:Int32Array;
  labelSamplesPerAxis?:number;
  labelRestPositions?:Float64Array;
  /** Lattice nodes used by the wall: rest voxel position and owner cell (the node is that cell's sub-sample). */
  nodes: {positions: Float32Array; owners: Int32Array};
  /** The clipped pial patch: per vertex a source pial triangle and barycentric weights; its triangles. */
  patch: {/** Native cortical patch vertex -> wall copy, or -1. */ wallVertex?: Int32Array; face: Int32Array; bary: Float32Array; triangles: Uint32Array; sourceFaces: Uint32Array};
  /** Source pial triangles replaced by the patch (hidden in the drawn pial mesh). */
  hidden: Uint32Array;
  /** Per pial loop: its size, the candidate wall loop's size and mean voting distance (voxels). */
  weldReport?: Array<{pial: number; radius: number; wall: number; centreDistance: number; centre: number[]; flipped?: boolean}>;
  /** Carved indicator on the sub-sample lattice (1 carved, .999 opened above a cut, 0 otherwise): the fragment clip
   * of the surfaces under and over the pia (white matter, tumour, arachnoid). */
  carved: {values: Float32Array; size: [number, number, number]; origin: [number, number, number]; step: number};
  /** Incremental builds: the lattice box [lo, hi) outside which `carved.values` equal those of the previous surface
   * this builder returned (lo >= hi on some axis: none differ). Absent: compare the whole field. */
  carvedRegion?: {lo: number[]; hi: number[]};
  stats: {rows: number; shellCells: number; latticePoints: number; vertices: number; wallTriangles: number; patchTriangles: number;
    hiddenTriangles: number; weldTriangles: number; pialLoops: number; wallLoops: number; weldedLoops: number; cappedLoops: number; capTriangles: number; flippedLoops: number;
    depthQueries: number; carvedSamples: number; rimVertices?: number; rimFallbacks?: number; rimEstimatedNormals?: number;
    nativeCache?: {cells:number; gaps:number; fronts:number; rims:number; tissueTiles:number; tissueBytes:number;
      interior:number; crossings:number; depthNodes:number; exteriorNodes:number};
    /** Drawn pia (source mesh vertices in the band) against the engine's lattice pia (piecewise-linear phi_pia), mm. */
    piaVsField: {n: number; p50: number | null; p95: number | null; max: number | null};
    ms: {lattice: number; wall: number; pia: number; weld: number; head?: number; total: number; march?: number; compact?: number; tissue?: number};
    /** Entries the incremental builder reused or recomputed (absent for the reference build). */
    reuse?: {cubes: [number, number]; edges: [number, number]; faces: [number, number]; tissue?: [number, number]}};
}

export function decodeBase64(text: string) {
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
export class Lattice {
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

/** The minimum of two smooth cut distances has a downward jump in slope
 * at their intersection. A chord across that crease cuts into the retained
 * ridge. Continue the two one-sided tangents up to their intersection.
 * Only interpolate on supported edges, never across a saturated endpoint. */
export function creaseHeight(values:Float32Array,a:number,b:number,t:number,half:number){
  const i=a-(b-a),j=b+(b-a);
  const A=values[a],B=values[b],left=values[i],right=values[j];
  if(!(Math.max(Math.abs(A),Math.abs(B),Math.abs(left),Math.abs(right))<half))return 0;
  const up=2*A-left-B,down=2*B-right-A;
  if(up<=half*.04||down<=half*.04)return 0;
  return Math.min(up*t,down*(1-t),half*.25);
}

/** Piecewise-linear value on the Kuhn split at a local lattice point (null: outside or an unknown node). */
function linearAt(lattice: Lattice, values: Float32Array, known: Uint8Array, l: readonly number[], outside: number,
  read: (i: number) => number = i => values[i],crease=false) {
  const [sx, sy, sz] = lattice.size;
  const x = Math.floor(l[0]), y = Math.floor(l[1]), z = Math.floor(l[2]);
  if (x < 0 || y < 0 || z < 0 || x + 1 >= sx || y + 1 >= sy || z + 1 >= sz) return outside;
  const f = [l[0] - x, l[1] - y, l[2] - z];
  // Walk from corner 0 to 7 adding the axes in decreasing fraction: the tetrahedron containing the point.
  const order = [0, 1, 2].sort((a, b) => f[b] - f[a] || a - b);
  const step = [sy * sz, sz, 1];
  let i = lattice.index(x, y, z);
  if (!known[i]) return outside;
  let value = read(i);
  // The quadratic edge weights reproduce the corrected wall on each
  // tetrahedral edge and give adjacent tetrahedra the same face values.
  if(crease&&x>0&&y>0&&z>0&&x+2<sx&&y+2<sy&&z+2<sz){
    const ids=[i,i+step[order[0]],i+step[order[0]]+step[order[1]],i+step[0]+step[1]+1];
    const [a,b,c]=order.map(j=>f[j]),w=[1-a,a-b,b-c,c];
    for(let m=0;m<3;m++)for(let n=m+1;n<4;n++){
      const sum=w[m]+w[n];
      if(sum>0)value+=sum*sum*creaseHeight(values,ids[m],ids[n],w[n]/sum,outside);
    }
  }
  for (const axis of order) {
    const j = i + step[axis];
    if (!known[j]) return outside;
    value += f[axis] * (read(j) - read(i));
    i = j;
  }
  return value;
}

/** Native fronts have known=1 throughout the padded lattice. Same stable
 * Kuhn walk as linearAt, including ties and the six crease terms, without
 * sorting or constructing arrays at every bisection of an opened edge. */
function nativeUncutAt(L:BandLattice,X:number,Y:number,Z:number){
  const {lattice:{size,g0,n},uncut:v,half}=L;
  const u=(X+.5)*n-.5-g0[0],w=(Y+.5)*n-.5-g0[1],d=(Z+.5)*n-.5-g0[2];
  const x=Math.floor(u),y=Math.floor(w),z=Math.floor(d),sx=size[0],sy=size[1],sz=size[2];
  if(x<0||y<0||z<0||x+1>=sx||y+1>=sy||z+1>=sz)return half;
  let a=u-x,b=w-y,c=d-z,da=sy*sz,db=sz,dc=1;
  if(a<b){const f=a,s=da;a=b;da=db;b=f;db=s;}
  if(b<c){const f=b,s=db;b=c;db=dc;c=f;dc=s;}
  if(a<b){const f=a,s=da;a=b;da=db;b=f;db=s;}
  const i=(x*sy+y)*sz+z,j=i+da,k=j+db,l=k+dc;
  let value=v[i];
  if(L.crease&&x>0&&y>0&&z>0&&x+2<sx&&y+2<sy&&z+2<sz){
    const p=1-a,q=a-b,r=b-c;
    value+=edgeContribution(v,i,j,p,q,half);
    value+=edgeContribution(v,i,k,p,r,half);
    value+=edgeContribution(v,i,l,p,c,half);
    value+=edgeContribution(v,j,k,q,r,half);
    value+=edgeContribution(v,j,l,q,c,half);
    value+=edgeContribution(v,k,l,r,c,half);
  }
  return value+a*(v[j]-v[i])+b*(v[k]-v[j])+c*(v[l]-v[k]);
}
function edgeContribution(v:Float32Array,i:number,j:number,a:number,b:number,half:number){
  const sum=a+b;
  return sum>0?sum*sum*creaseHeight(v,i,j,b/sum,half):0;
}

/** The lattice fields of the band box that the surface stages read. */
export interface BandLattice {
  /** Native tiles have known samples throughout the halo and reusable scratch. */
  directSamples?:boolean;
  tileGradient?: (index:number,out:number[])=>number[];
  /** In-place rim edits supply the changed nodes and their gradient halo. */
  refreshRim?: (invalid:Uint8Array)=>void;
  lattice: Lattice; rowOf: ReadonlyMap<number, MaterialBoundaryRow>; half: number;
  pia: Float32Array; uncut: Float32Array; known: Uint8Array; carved: Float32Array; material: Uint8Array; nodeOwner: Int32Array; shade: Float32Array;
  shellCells: number; carvedSamples: number; depthQueries: number;
  /** Native only. A set byte indicates an explicit distance at the lattice node. */
  /** One-sided reconstruction on the native companion-distance stencil. */
  crease?: boolean;
  sampled?: Uint8Array;
  /** Ascending base indices of the cubes whose eight nodes are known and whose uncut values change sign (absent:
   * phase (b) visits every cube of the box). */
  cubes?: Int32Array;
  /** Ascending source pial vertices inside the box and triangles with a vertex inside it (absent: phase (a) tests
   * every vertex and triangle). */
  pialInBox?: {vertices: Uint32Array; faces: Uint32Array};
  /** Phase (a) entries the incremental builder keeps between builds: a face's entry is reused unless its box (grown by
   * one node) meets `dirty`, the lattice nodes the edit rewrote (null: every face is recomputed). */
  pialClip?: {faces: Map<number, PialFaceEntry>; dirty: [number[], number[]] | null; consumed?: boolean};
  /** The carved samples rewritten since the last surface returned ([lo, hi); null: the box was refilled). */
  carvedDirty?: {box: [number[], number[]] | null; consumed: boolean};
  /** Phase (b) entries the incremental builder keeps between builds (see `WallCache`). */
  wallCache?: WallCache;
  nativeCrossings?: NativeCrossings;
  /** The boxes of nodes (first and last, each axis) rewritten in place since the last build with `nativeCrossings`; absent: found by comparing the fields. */
  nativeEdits?: readonly Int32Array[];
  carriers?:Int32Array;
  carrierBits?:Uint8Array;
}
const labelStencil=(()=>{
  const offsets=[[0,0,0]];
  for(let i=1;i<8;i++){
    const v=[i>>2&1,i>>1&1,i&1];
    offsets.push(v,v.map(x=>-x));
  }
  const unique=new Map<string,number[]>();
  for(const a of offsets)for(const b of offsets){
    const v=a.map((x,i)=>x+b[i]);
    if(v.some(Boolean))unique.set(v.join(','),v);
  }
  const length=(v:number[])=>v.reduce((sum,x)=>sum+x*x,0);
  return [...unique.values()].sort((a,b)=>length(a)-length(b)||a[0]-b[0]||a[1]-b[1]||a[2]-b[2]);
})();
/** Phase (b) per crossing cube: the lattice edges in the order the cube first refers to them and its oriented triangles
 * over them; per lattice edge: its vertex record. An entry holds while its build is not older than the stamp of the
 * nodes it read (`cubeAt` at the cube's base: its eight nodes' values; `edgeAt` at an end: the values and the shading
 * gradient stencil). Vertex ids are still given in cube order, so the build is the reference build. */
interface WallCache {
  build: number; cubeAt: Int32Array; edgeAt: Int32Array;
  cubes: Map<number, {build: number; calls: Float64Array; tris: Uint8Array}>;
  /** Per lattice edge (lower node * 8 + direction) its record's slot in `records`: x y z, phi_pia (snapped), normal
   * x y z, the two weights, build. */
  edges: IntTable; records: Float64Array; recordCount: number;
  /** The build's edge-to-vertex table (cleared per build). */
  vertexOf: IntTable;
}
/** Native blocks retain only the current crossings. A node depends on
 * the distance gradient two samples away and on the local pia value.
 * Records stay in double precision through restriction and welding. */
export class NativeCrossings {
  private old?:Float32Array;
  private restriction?:Float32Array;
  private invalid=new Uint8Array(0);
  touches(box:Int32Array,ny:number,nz:number){
    for(let x=box[0];x<=box[3];x++)for(let y=box[1];y<=box[4];y++){
      const base=(x*ny+y)*nz;
      for(let z=box[2];z<=box[5];z++)if(this.invalid[base+z])return true;
    }
    return false;
  }
  private prior=new IntTable(6);
  private next=new IntTable(6);
  private values=new Float64Array(0);
  private writing=new Float64Array(0);
  private count=0;
  private marked:readonly Int32Array[]=[];
  private mark(boxes:readonly Int32Array[],[nx,ny,nz]:readonly number[],value:number){
    for(const [x0,y0,z0,x1,y1,z1] of boxes)for(let x=Math.max(0,x0-2);x<=Math.min(nx-1,x1+2);x++)for(let y=Math.max(0,y0-2);y<=Math.min(ny-1,y1+2);y++){
      const row=(x*ny+y)*nz;
      this.invalid.fill(value,row+Math.max(0,z0-2),row+Math.min(nz,z1+3));
    }
  }
  /** The smoothed gradient by node, for as long as no edit comes within its two samples. */
  readonly gradients=new Map<number,Float32Array>();
  /** Nothing of the last build is of use to the next. */
  forget(){this.prior.clear();this.gradients.clear();}
  begin(L:BandLattice){
    if(L.refreshRim){
      // The previous samples already share the updated arrays.
      if(this.invalid.length!==L.uncut.length){
        this.invalid=new Uint8Array(L.uncut.length);
        this.prior.clear();
      }
      L.refreshRim(this.invalid);
      this.next.clear();this.count=0;
      return;
    }
    const {uncut,pia,lattice:{size:[nx,ny,nz]}}=L;
    if(L.nativeEdits){
      if(this.invalid.length!==uncut.length){this.invalid=new Uint8Array(uncut.length);this.prior.clear();this.gradients.clear();}
      else this.mark(this.marked,L.lattice.size,0);
      this.mark(L.nativeEdits,L.lattice.size,1);
      this.marked=L.nativeEdits;
      for(const node of this.gradients.keys())if(this.invalid[node])this.gradients.delete(node);
      this.next.clear();this.count=0;
      return;
    }
    const old=this.old;
    if(!old)this.invalid=new Uint8Array(uncut.length);
    else{
      this.invalid.fill(0);
      // Union adjacent changed runs before expanding their gradient halo.
      for(let x=0,i=0;x<nx;x++)for(let y=0;y<ny;y++){
        const end=i+nz;
        while(i<end){
          if(uncut[i]===old[i]){
            if(pia[i]!==this.restriction![i])this.invalid[i]=1;
            i++;continue;
          }
          const first=i++;
          while(i<end&&uncut[i]!==old[i])i++;
          const lo=Math.max(0,first-end+nz-2),hi=Math.min(nz,i-end+nz+2);
          for(let a=Math.max(0,x-2);a<=Math.min(nx-1,x+2);a++)
            for(let b=Math.max(0,y-2);b<=Math.min(ny-1,y+2);b++){
              const row=(a*ny+b)*nz;
              this.invalid.fill(1,row+lo,row+hi);
            }
        }
      }
    }
    this.old=uncut;this.restriction=pia;
    this.next.clear();this.count=0;
  }
  find(key:number,a:number,b:number){
    return this.invalid[a]||this.invalid[b]?-1:this.prior.get(key);
  }
  get records(){return this.values;}
  write(key:number,v:number,p:number[],s:number[],n:number[],w:number[]){
    const i=this.count;
    this.next.set(key,i);
    if(i+9>this.writing.length){
      const data=new Float64Array(Math.max(288,2*this.writing.length));
      data.set(this.writing);this.writing=data;
    }
    for(let k=0;k<3;k++){this.writing[i+k]=p[3*v+k];this.writing[i+4+k]=n[3*v+k];}
    this.writing[i+3]=s[v];this.writing[i+7]=w[4*v];this.writing[i+8]=w[4*v+1];
    this.count+=9;
  }
  finish(){
    [this.prior,this.next]=[this.next,this.prior];
    [this.values,this.writing]=[this.writing,this.values];
  }
}

/** One source face of the pial patch: its lattice box (x0 y0 z0 x1 y1 z1, grown by one node) and, when the cut reaches
 * it, its vertices in first-reference order: kind 0 a sub-vertex (k1 its key), kind 1 a crossing (k1 < k2 the keys
 * of its segment), with barycentrics on the face; and its triangles over them. */
interface PialFaceEntry {box: Int32Array; near: boolean; ops: {kind: Uint8Array; k1: Float64Array; k2: Float64Array; bary: Float64Array; tris: Uint8Array} | null}

/** Open-addressing table of non-negative integer keys to integer values (linear probing; -1 absent). */
class IntTable {
  keys: Int32Array; values: Int32Array; size = 0; private bits: number;
  constructor(bits = 12) { this.bits = bits; this.keys = new Int32Array(1 << bits).fill(-1); this.values = new Int32Array(1 << bits); }
  private slot(key: number) {
    const mask = this.keys.length - 1;
    let h = Math.imul(key, 0x9e3779b1) >>> (32 - this.bits);
    while (this.keys[h] !== -1 && this.keys[h] !== key) h = (h + 1) & mask;
    return h;
  }
  get(key: number) { const h = this.slot(key); return this.keys[h] === key ? this.values[h] : -1; }
  set(key: number, value: number) {
    let h = this.slot(key);
    if (this.keys[h] !== key) {
      if (2 * (this.size + 1) > this.keys.length) { this.grow(); h = this.slot(key); }
      this.keys[h] = key; this.size++;
    }
    this.values[h] = value;
  }
  clear() { if (this.size) { this.keys.fill(-1); this.size = 0; } }
  private grow() {
    const keys = this.keys, values = this.values;
    this.bits++; this.keys = new Int32Array(1 << this.bits).fill(-1); this.values = new Int32Array(1 << this.bits); this.size = 0;
    for (let h = 0; h < keys.length; h++) if (keys[h] !== -1) this.set(keys[h], values[h]);
  }
}

/** Per source pial vertex, the triangles holding it (CSR, ascending), once per mesh. */
const pialRings = new WeakMap<ArrayLike<number>, {start: Int32Array; faces: Int32Array}>();
function pialRing(pial: NonNullable<BandInput['pial']>) {
  const {positions: P, triangles: T} = pial;
  let held = pialRings.get(T);
  if (held) return held;
  const NV = P.length / 3, start = new Int32Array(NV + 1);
  for (let k = 0; k < T.length; k++) start[T[k] + 1]++;
  for (let v = 0; v < NV; v++) start[v + 1] += start[v];
  const fill = start.slice(0, NV), faces = new Int32Array(T.length);
  for (let k = 0; k < T.length; k++) faces[fill[T[k]]++] = Math.floor(k / 3);
  held = {start, faces}; pialRings.set(T, held);
  return held;
}

/** The source pial vertices inside a lattice box (the test of phase (a)) and the triangles with one of them. */
function pialInBox(lattice: Lattice, pial: NonNullable<BandInput['pial']>) {
  const {positions: P, triangles: T} = pial, [sx, sy, sz] = lattice.size, local = [0, 0, 0], inside = new Uint8Array(P.length / 3);
  const vertices: number[] = [], faces: number[] = [];
  for (let v = 0; v < inside.length; v++) {
    lattice.local([P[3 * v], P[3 * v + 1], P[3 * v + 2]], local);
    if (local[0] >= 0 && local[1] >= 0 && local[2] >= 0 && local[0] < sx - 1 && local[1] < sy - 1 && local[2] < sz - 1) { inside[v] = 1; vertices.push(v); }
  }
  for (let f = 0; f < T.length / 3; f++) if (inside[T[3 * f]] || inside[T[3 * f + 1]] || inside[T[3 * f + 2]]) faces.push(f);
  return {vertices: Uint32Array.from(vertices), faces: Uint32Array.from(faces)};
}

export function buildMaterialBand(input: BandInput): BandSurface {
  const t0 = performance.now();
  const L = bandLattice(input);
  return L ? bandSurface(input, L, t0, performance.now()) : emptyBand(input.rows.length);
}

/** Phase (0) of the build, the reference: the lattice fields over the band box (null: no rows). */
export function bandLattice(input: BandInput): BandLattice | null {
  const {shape, n, spacingMm, quantumMm, rows, labels, pialRegions} = input;
  const law = input.law ?? MATERIAL_BOUNDARY_LAW;
  // The two zero sets intersect independently. For nativeCutFront, work
  // in pia units throughout (multiply *all* uncut bytes, including the
  // +/-127 defaults, by the same positive constant). Edge fractions and
  // normalised gradients are invariant under this rescaling.
  // `half`: the int8 clamp of the law (127 quanta): h/2 under v1, 2h under v2.
  const [nx, ny, nz] = shape, half = 127 * quantumMm, count = n * n * n;
  const pialForNonPial = input.pialForNonPial !== false;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  const polytope = law === POLYTOPE_LAW;
  const labelNet = labelBoundaryRow(rows[0]);
  const rowOf = new Map<number, MaterialBoundaryRow>();
  for (const row of rows) {
    const c = row[0];
    rowOf.set(c, row);
    const x = Math.floor(c / (ny * nz)), y = Math.floor(c / nz) % ny, z = c % nz;
    lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y); lo[2] = Math.min(lo[2], z);
    hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y); hi[2] = Math.max(hi[2], z);
  }
  if (!rows.length) return null;
  // Band box grown by one shell cell (its pial term from the rest pia, so the restriction is known around the band).
  const c0 = lo.map(v => Math.max(0, v - 1)), c1 = hi.map((v, a) => Math.min(shape[a] - 1, v + 1));
  const cs = [0, 1, 2].map(a => c1[a] - c0[a] + 1);
  const lattice = new Lattice(c0.map(c => c * n), cs.map(v => v * n) as [number, number, number], n);
  const [sx, sy, sz] = lattice.size, points = sx * sy * sz;
  const pia = new Float32Array(points), uncut = new Float32Array(points);
  const known = new Uint8Array(points), carved = new Float32Array(points), material = new Uint8Array(points);
  const nodeOwner = new Int32Array(points).fill(-1);
  const carriers=labelNet?new Int32Array(points).fill(-1):undefined;
  const carrierBits=labelNet?new Uint8Array(points):undefined;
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
    if(labelNet){
      if(row&&!labelBoundaryRow(row))throw Error('MATERIAL_BOUNDARY_ROW: mixed layouts');
      // Omitted labelled material is supplied by the existing static layers. No seam is invented for unknown rows.
      if(!row&&label)continue;
      const f=row?.[3]?decodeBase64(row[3]):null,g=row?.[4]?decodeBase64(row[4]):null,carried=row?.[5]?decodeBase64(row[5]):null;
      if([f,g,carried].some(values=>values&&values.length!==count))throw Error('MATERIAL_BOUNDARY_ROW: invalid label row width');
      for(let a=0;a<n;a++)for(let b=0;b<n;b++)for(let c=0;c<n;c++){
        const k=(a*n+b)*n+c,i=lattice.index(x*n+a,y*n+b,z*n+c);
        const u=row?(f?.[k]??127)*quantumMm:-half,p=row?(g?.[k]??127)*quantumMm:-half;
        known[i]=1;uncut[i]=u;pia[i]=p;nodeOwner[i]=cell;carriers![i]=cell;carrierBits![i]=k;
        const code=carried?.[k]??-1;
        if(code>=0){
          const step=labelStencil[code];
          if(!step)throw Error('MATERIAL_BOUNDARY_ROW: invalid carrier');
          const q=[cx*n+a+step[0],cy*n+b+step[1],cz*n+c+step[2]];
          if(q.some((v,j)=>v<0||v>=shape[j]*n))throw Error('MATERIAL_BOUNDARY_ROW: carrier outside lattice');
          carriers![i]=(Math.floor(q[0]/n)*ny+Math.floor(q[1]/n))*nz+Math.floor(q[2]/n);
          carrierBits![i]=((q[0]%n)*n+q[1]%n)*n+q[2]%n;
        }else if(code < -2)throw Error('MATERIAL_BOUNDARY_ROW: invalid carrier');
        if(p>0&&u>0)material[i]=1;
        if(p>0&&u<=0){carved[i]=1;carvedSamples++;}
        if(row?.[2]&&!material[i])carved[i]=1;
      }
      continue;
    }
    const pialLabel = pialRegions.has(label), outside = !label || (input.brainLabels ? !input.brainLabels.has(label) : false);
    const rule = cellRule(law, label, outside, !!row, input.unlabelledClamp);
    if (!row) {
      let near = false;
      for (let dx = -1; dx <= 1 && !near; dx++) for (let dy = -1; dy <= 1 && !near; dy++) for (let dz = -1; dz <= 1 && !near; dz++) {
        const qx = cx + dx, qy = cy + dy, qz = cz + dz;
        if (qx < 0 || qy < 0 || qz < 0 || qx >= nx || qy >= ny || qz >= nz) continue;
        if (rowOf.has((qx * ny + qy) * nz + qz)) near = true;
      }
      if (!near) continue;
      shellCells++;
      if (rule === 'unlabelled') cellPia.fill(-half);
      else if (outside || pialLabel || pialForNonPial) computedPia(cx, cy, cz, cellPia, outside ? -half : half);
      else cellPia.fill(half);
    } else {
      const encoded = row[3];
      if (rule === 'unlabelled') cellPia.fill(-half);
      else if (rule === 'polytope') { if (encoded) { const q = decodeBase64(encoded); for (let k = 0; k < count; k++) cellPia[k] = q[k] * quantumMm; } else cellPia.fill(half); }
      else if (encoded && !outside) { const q = decodeBase64(encoded); for (let k = 0; k < count; k++) cellPia[k] = q[k] * quantumMm; }
      else if (outside || (!pialLabel && pialForNonPial)) computedPia(cx, cy, cz, cellPia, outside ? -half : half);
      else cellPia.fill(half);
    }
    const uncutText = row && !outside ? rowUncutDistance(law, row) : null;
    if (uncutText) { const q = decodeBase64(uncutText); for (let k = 0; k < count; k++) cellUncut[k] = q[k] * quantumMm; }
    // v1 (and a v2 row without a front): the binary uncut term from the mask.
    const words = !labelBoundaryRow(row)?row?.[2]??null:null, emptied = removedWhole(rule, words, cellPia);
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const k = (a * n + b) * n + c, i = lattice.index(x * n + a, y * n + b, z * n + c), p = cellPia[k];
      known[i] = 1; pia[i] = p; nodeOwner[i] = cell;
      if (rule) {
        // The engine's values (`cellRule`): the uncut field as stored, carved where it is <= 0 inside the pia.
        const u = rule === 'unlabelled' ? (polytope ? -half : half) : uncutText ? cellUncut[k] : emptied ? -half : half;
        uncut[i] = u;
        if (p > 0 && u <= 0) { carved[i] = 1; carvedSamples++; }
        if (p > 0 && u > 0) material[i] = 1;
        continue;
      }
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
  const steps = openingSteps(spacingMm, n), openL = {known, material, carved, pia, uncut};
  // v3 draws the engine's own fields: its stored uncut distance already crosses the pia, and is not extended.
  if (!polytope) for (let x = 0; x < sx; x++) for (let y = 0; y < sy; y++) for (let z = 0; z < sz; z++) {
    const i = lattice.index(x, y, z);
    if (!known[i] || material[i] || carved[i] || pia[i] > 0) continue;
    openFrom(openL, i, t => {
      const qx = Math.round(x - (t + 1) * du[0]), qy = Math.round(y - (t + 1) * du[1]), qz = Math.round(z - (t + 1) * du[2]);
      return qx < 0 || qy < 0 || qz < 0 || qx >= sx || qy >= sy || qz >= sz ? -1 : lattice.index(qx, qy, qz);
    }, steps);
  }
  // Shading field: the binary v1 field blurred; a v2 distance field as it is.
  const shade = new Float32Array(points);
  for (let i = 0; i < points; i++) shade[i] = known[i] ? uncut[i] : half;
  if (!input.law || law === 'pia-clipped-v1') blur(shade, lattice.size, NORMAL_SIGMA);
  return {lattice, rowOf, half, pia, uncut, known, carved, material, nodeOwner, shade, shellCells, carvedSamples, depthQueries,carriers,carrierBits};
}

/** One cell's lattice samples (phase (0) for that cell alone): what the band box holds at its n³ nodes before the
 * opening extension. */
interface CellSamples {pia: Float32Array; uncut: Float32Array; carved: Uint8Array; material: Uint8Array; carvedCount: number}
/** The base inputs of a band builder (everything but the rows, the quantum and the law). */
export type BandBase = Omit<BandInput, 'rows' | 'quantumMm' | 'law'>;
/** One batch of row edits: rows set (new or changed, keyed by their cell) and cells dropped. */
export interface BandEdit {nativeCortex?: boolean; set: readonly MaterialBoundaryRow[]; drop: readonly number[]; quantumMm: number; law?: string}

/** The incremental band build. It holds the rows, caches each cell's lattice samples by the cell's exact inputs (a
 * row cell by its row; a shell cell, whose samples come from the rest pia alone, by its cell), and keeps the band
 * box's fields between builds. After an edit it rewrites only the changed cells and the cells whose shell status
 * changed, then recomputes the opening extension and the shading blur over the region they can reach. When the box
 * itself changes the fields are refilled from the cache (native binary edits bound the work to the carve). Phases (b),
 * (a) and (c) and the compaction run whole on the result, as in `buildMaterialBand`, whose output this reproduces
 * byte for byte (it stays the reference). */
export class MaterialBandBuilder {
  private readonly base: BandBase;
  private readonly rows = new Map<number, MaterialBoundaryRow>();
  /** Per row cell: the row's key and its samples. */
  private readonly rowSamples = new Map<number, {key: string; samples: CellSamples}>();
  /** Per shell cell ever seen: its samples (rest pia only). */
  private readonly shellSamples = new Map<number, CellSamples>();
  /** Per cell: how many of its 26 neighbours are row cells (> 0 and not a row: a shell cell). */
  private readonly near = new Map<number, number>();
  private quantumMm = NaN;
  private law: string | undefined = undefined;
  private box: {c0: number[]; cs: number[]; L: BandLattice; raw: Float32Array; bx: Float32Array; bxy: Float32Array; crossing: Uint8Array} | null = null;
  depthQueries = 0;
  /** What the last build did: 'full' (box refilled) or 'local' with the recomputed region, and the cells rewritten. */
  last: {mode: 'full' | 'local' | 'empty'; cells: number; regionPoints: number} = {mode: 'empty', cells: 0, regionPoints: 0};
  constructor(base: BandBase) { this.base = base; }

  /** Replace every row (a full request) and build. */
  build(rows: readonly MaterialBoundaryRow[], quantumMm: number, law?: string): BandSurface {
    const next = new Set(rows.map(r => r[0]));
    return this.apply({set: rows, drop: [...this.rows.keys()].filter(c => !next.has(c)), quantumMm, law});
  }

  /** Apply one edit batch and build. */
  apply(edit: BandEdit): BandSurface {
    this.stage(edit);
    return runSteps(this.surfaceSteps());
  }
  /** Edits staged since the last surface: the lattice they left, when the first began and the lattice time spent. */
  private staged: {L: BandLattice | null; t0: number; latticeMs: number; full: boolean; cells: number} | null = null;
  /** Apply one edit batch to the held rows and lattice, without building the surface. Several batches staged before
   * a surface give the surface of their union (each later batch is applied on top of the earlier ones). */
  stage(edit: BandEdit) {
    const t0 = performance.now();
    if (!this.staged) this.depthQueries = 0;
    if (edit.quantumMm !== this.quantumMm || edit.law !== this.law) {
      // The samples depend on the quantum (the clamp) and the law (the uncut term): start over.
      this.rowSamples.clear(); this.shellSamples.clear(); this.box = null;
      this.quantumMm = edit.quantumMm; this.law = edit.law;
    }
    const {shape} = this.base, [nx, ny, nz] = shape;
    const changed = new Set<number>();
    const touchNeighbours = (cell: number, delta: number) => {
      const x = Math.floor(cell / (ny * nz)), y = Math.floor(cell / nz) % ny, z = cell % nz;
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
        if (!dx && !dy && !dz) continue;
        const qx = x + dx, qy = y + dy, qz = z + dz;
        if (qx < 0 || qy < 0 || qz < 0 || qx >= nx || qy >= ny || qz >= nz) continue;
        const q = (qx * ny + qy) * nz + qz, count = (this.near.get(q) ?? 0) + delta;
        if (count) this.near.set(q, count); else this.near.delete(q);
        changed.add(q);
      }
    };
    for (const cell of edit.drop) {
      if (!this.rows.delete(cell)) continue;
      this.rowSamples.delete(cell);
      changed.add(cell); touchNeighbours(cell, -1);
    }
    for (const row of edit.set) {
      const cell = row[0], had = this.rows.has(cell);
      this.rows.set(cell, row);
      const key = JSON.stringify(row);
      if (this.rowSamples.get(cell)?.key === key) continue;
      this.rowSamples.delete(cell);
      changed.add(cell);
      if (!had) touchNeighbours(cell, 1);
    }
    const rowCount = this.rows.size;
    const held = this.staged;
    const done = (L: BandLattice | null) => {
      const latticeMs = (held?.latticeMs ?? 0) + performance.now() - t0, full = (held?.full ?? false) || this.last.mode === 'full';
      const cells = (held?.cells ?? 0) + this.last.cells;
      if (held) this.last = {...this.last, mode: full ? 'full' : this.last.mode, cells};
      this.staged = {L, t0: held?.t0 ?? t0, latticeMs, full, cells};
    };
    if (!rowCount) { this.box = null; this.last = {mode: 'empty', cells: changed.size, regionPoints: 0}; done(null); return; }
    // The band box: the rows' bounding box grown by one shell cell, as in `bandLattice`.
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (const c of this.rows.keys()) {
      const x = Math.floor(c / (ny * nz)), y = Math.floor(c / nz) % ny, z = c % nz;
      if (x < lo[0]) lo[0] = x; if (y < lo[1]) lo[1] = y; if (z < lo[2]) lo[2] = z;
      if (x > hi[0]) hi[0] = x; if (y > hi[1]) hi[1] = y; if (z > hi[2]) hi[2] = z;
    }
    const c0 = lo.map(v => Math.max(0, v - 1)), c1 = hi.map((v, a) => Math.min(shape[a] - 1, v + 1));
    const cs = [0, 1, 2].map(a => c1[a] - c0[a] + 1);
    const box = this.box;
    const sameBox = !!box && box.c0.every((v, a) => v === c0[a]) && box.cs.every((v, a) => v === cs[a]);
    let L: BandLattice;
    if (!sameBox) { L = this.fill(c0, cs, edit.nativeCortex === true); this.last = {mode: 'full', cells: changed.size, regionPoints: L.known.length}; }
    else { L = this.update(changed); }
    done(L);
  }
  /** True while staged edits wait for their surface. */
  get hasStaged() { return !!this.staged; }
  /** The surface of the staged edits, phase by phase: the generator yields between phases (b), (a) and (c), so a
   * caller may stop it there and stage newer edits (the kept entries stay valid: each is checked against what the
   * edits rewrote). Returns the band. */
  *surfaceSteps(): Generator<void, BandSurface> {
    const staged = this.staged;
    if (!staged) throw new Error('MATERIAL_BAND_NOTHING_STAGED');
    if (!staged.L) { this.staged = null; return emptyBand(0); }
    const L = staged.L, rows = [...this.rows.values()], now = performance.now();
    const surface = yield* bandSurfaceSteps({...this.base, rows, quantumMm: this.quantumMm, law: this.law}, {...L, carved: L.carved.slice()},
      now - staged.latticeMs, now);
    if (this.staged === staged) this.staged = null;
    surface.stats.depthQueries = this.depthQueries;
    const dirty = L.carvedDirty;
    if (dirty) {
      if (dirty.box) surface.carvedRegion = {lo: dirty.box[0].slice(), hi: dirty.box[1].slice()};
      dirty.consumed = true;
    }
    return surface;
  }

  private get blurred() { return !this.law || this.law === 'pia-clipped-v1'; }
  private get half() { return 127 * this.quantumMm; }

  /** A cell's samples: a row cell's from its row, a shell cell's from the rest pia (cached), else null. */
  private samplesOf(cell: number): CellSamples | null {
    const row = this.rows.get(cell);
    if (row) {
      let held = this.rowSamples.get(cell);
      if (!held) { held = {key: JSON.stringify(row), samples: this.computeSamples(cell, row)}; this.rowSamples.set(cell, held); }
      return held.samples;
    }
    if (!this.near.has(cell)) return null;
    let samples = this.shellSamples.get(cell);
    if (!samples) { samples = this.computeSamples(cell, undefined); this.shellSamples.set(cell, samples); }
    return samples;
  }

  /** Phase (0) of one cell, the same arithmetic as `bandLattice`. */
  private computeSamples(cell: number, row: MaterialBoundaryRow | undefined): CellSamples {
    if(labelBoundaryRow(row))throw Error('MATERIAL_BOUNDARY_ROW: label rows require a whole band');
    const {shape, n, spacingMm, labels, pialRegions} = this.base, [, ny, nz] = shape;
    const quantumMm = this.quantumMm, half = this.half, count = n * n * n, law = this.law ?? MATERIAL_BOUNDARY_LAW;
    const pialForNonPial = this.base.pialForNonPial !== false;
    const cx = Math.floor(cell / (ny * nz)), cy = Math.floor(cell / nz) % ny, cz = cell % nz, label = labels[cell];
    const pialLabel = pialRegions.has(label), outside = !label || (this.base.brainLabels ? !this.base.brainLabels.has(label) : false);
    const quantise = (mm: number) => Math.round(Math.max(-half, Math.min(half, mm)) / quantumMm) * quantumMm;
    const depthAt = (x: number, y: number, z: number, reach: number) => { this.depthQueries++; return this.base.pialDepth?.(x, y, z, reach) ?? null; };
    const computedPia = (out: Float32Array, far: number) => {
      const centre = depthAt(cx, cy, cz, 3);
      const diagonal = .5 * Math.sqrt(3) + 1 / n;
      if (centre === null || Math.abs(centre) > diagonal) { out.fill(centre === null ? far : centre < 0 ? -half : half); return; }
      for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
        const d = depthAt(cx + (a + .5) / n - .5, cy + (b + .5) / n - .5, cz + (c + .5) / n - .5, 2);
        out[(a * n + b) * n + c] = quantise((d ?? centre) * spacingMm);
      }
    };
    const cellPia = new Float32Array(count), cellUncut = new Float32Array(count);
    const rule = cellRule(law, label, outside, !!row, this.base.unlabelledClamp), polytope = law === POLYTOPE_LAW;
    if (!row) {
      if (rule === 'unlabelled') cellPia.fill(-half);
      else if (outside || pialLabel || pialForNonPial) computedPia(cellPia, outside ? -half : half);
      else cellPia.fill(half);
    } else {
      const encoded = row[3];
      if (rule === 'unlabelled') cellPia.fill(-half);
      else if (rule === 'polytope') { if (encoded) { const q = decodeBase64(encoded); for (let k = 0; k < count; k++) cellPia[k] = q[k] * quantumMm; } else cellPia.fill(half); }
      else if (encoded && !outside) { const q = decodeBase64(encoded); for (let k = 0; k < count; k++) cellPia[k] = q[k] * quantumMm; }
      else if (outside || (!pialLabel && pialForNonPial)) computedPia(cellPia, outside ? -half : half);
      else cellPia.fill(half);
    }
    const uncutText = row && !outside ? rowUncutDistance(law, row) : null;
    if (uncutText) { const q = decodeBase64(uncutText); for (let k = 0; k < count; k++) cellUncut[k] = q[k] * quantumMm; }
    const words = row?.[2] ?? null, emptied = removedWhole(rule, words, cellPia);
    const samples: CellSamples = {pia: cellPia, uncut: new Float32Array(count), carved: new Uint8Array(count), material: new Uint8Array(count), carvedCount: 0};
    for (let k = 0; k < count; k++) {
      const p = cellPia[k];
      if (rule) {
        const u = rule === 'unlabelled' ? (polytope ? -half : half) : uncutText ? cellUncut[k] : emptied ? -half : half;
        samples.uncut[k] = u;
        if (p > 0 && u <= 0) { samples.carved[k] = 1; samples.carvedCount++; }
        if (p > 0 && u > 0) samples.material[k] = 1;
        continue;
      }
      let isCarved = false, isMaterial: boolean;
      if (outside || !row) isMaterial = !outside && p > 0;
      else {
        const set = words === null || bit(words, k);
        isMaterial = set && (pialLabel || !pialForNonPial || p > 0);
        isCarved = !set && p > 0;
      }
      if (uncutText) {
        const u = cellUncut[k];
        isCarved = p > 0 && u <= 0;
        samples.uncut[k] = p > 0 ? u : half;
      } else samples.uncut[k] = isCarved ? -half : half;
      if (isCarved) { samples.carved[k] = 1; samples.carvedCount++; }
      if (isMaterial) samples.material[k] = 1;
    }
    return samples;
  }

  /** Write (or clear) one cell's samples into the box fields. */
  private write(L: BandLattice, c0: readonly number[], cell: number, samples: CellSamples | null) {
    const {shape, n} = this.base, [, ny, nz] = shape, lattice = L.lattice;
    const x = Math.floor(cell / (ny * nz)) - c0[0], y = Math.floor(cell / nz) % ny - c0[1], z = cell % nz - c0[2];
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const k = (a * n + b) * n + c, i = lattice.index(x * n + a, y * n + b, z * n + c);
      if (!samples) { L.known[i] = 0; L.pia[i] = 0; L.nodeOwner[i] = -1; L.uncut[i] = 0; L.carved[i] = 0; L.material[i] = 0; continue; }
      L.known[i] = 1; L.pia[i] = samples.pia[k]; L.nodeOwner[i] = cell; L.uncut[i] = samples.uncut[k];
      L.carved[i] = samples.carved[k]; L.material[i] = samples.material[k];
    }
  }

  /** The exterior step of the opening extension and the reach of a ray along each axis (lattice nodes). */
  private extension() {
    const o = this.base.outward, ol = Math.hypot(o[0], o[1], o[2]) || 1, du = [o[0] / ol / 2, o[1] / ol / 2, o[2] / ol / 2];
    const steps = openingSteps(this.base.spacingMm, this.base.n);
    return {du, steps, reach: du.map(d => Math.ceil(steps.total * Math.abs(d)) + 1)};
  }

  /** The opening extension over the region [r0, r1) of the box (the same loop as `bandLattice`). */
  private extend(L: BandLattice, r0: readonly number[], r1: readonly number[]) {
    if (this.law === POLYTOPE_LAW) return;
    const {du, steps} = this.extension(), [, sy, sz] = L.lattice.size, lattice = L.lattice;
    const {known, material, carved, pia} = L, total = steps.total;
    // Reuse the same rounded ray on each scan line. Round the actual coordinate (including its
    // integer origin) to preserve the reference's tie behaviour at half-sample boundaries.
    const ray = L.lattice.size.map((size, axis) => {
      const offsets = new Int32Array((r1[axis] - r0[axis]) * total);
      const stride = [sy * sz, sz, 1][axis];
      for (let v = r0[axis]; v < r1[axis]; v++) for (let t = 0; t < total; t++) {
        const sample = Math.round(v - (t + 1) * du[axis]);
        offsets[(v - r0[axis]) * total + t] = sample < 0 || sample >= size ? -1 : sample * stride;
      }
      return offsets;
    });
    const [rayX, rayY, rayZ] = ray;
    for (let x = r0[0]; x < r1[0]; x++) for (let y = r0[1]; y < r1[1]; y++) for (let z = r0[2]; z < r1[2]; z++) {
      const i = lattice.index(x, y, z);
      if (!known[i] || material[i] || carved[i] || pia[i] > 0) continue;
      const a = (x - r0[0]) * total, b = (y - r0[1]) * total, c = (z - r0[2]) * total;
      openFrom(L, i, t => { const qx = rayX[a + t], qy = rayY[b + t], qz = rayZ[c + t]; return qx < 0 || qy < 0 || qz < 0 ? -1 : qx + qy + qz; }, steps);
    }
  }

  /** In the binary law every uncarved sample starts at +half. Only a ray that
   * reaches a carved sample can change that. Keep the exact lattice (including
   * distant shell rows), but limit the extension and the input to the blur
   * to those cells plus ray reach. Each blur pass grows its own output halo. */
  private carveBounds(c0: number[], size: readonly number[]) {
    const {n, shape: [, ny, nz]} = this.base, {reach} = this.extension();
    const lo = [...size], hi = [0, 0, 0];
    for (const cell of this.rows.keys()) {
      if (!this.samplesOf(cell)!.carvedCount) continue;
      const xyz = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
      for (let a = 0; a < 3; a++) {
        const start = (xyz[a] - c0[a]) * n;
        lo[a] = Math.min(lo[a], Math.max(0, start - reach[a]));
        hi[a] = Math.max(hi[a], Math.min(size[a], start + n + reach[a]));
      }
    }
    return [lo, hi];
  }

  /** Refill a new box from the cached samples. */
  private fill(c0: number[], cs: number[], nativeCortex: boolean): BandLattice {
    const {n} = this.base, half = this.half;
    const lattice = new Lattice(c0.map(c => c * n), cs.map(v => v * n) as [number, number, number], n);
    const [sx, sy, sz] = lattice.size, points = sx * sy * sz;
    const L: BandLattice = {lattice, rowOf: this.rows, half, pia: new Float32Array(points), uncut: new Float32Array(points), known: new Uint8Array(points),
      carved: new Float32Array(points), material: new Uint8Array(points), nodeOwner: new Int32Array(points).fill(-1), shade: new Float32Array(points),
      shellCells: 0, carvedSamples: 0, depthQueries: 0};
    for (const cell of this.rows.keys()) { const s = this.samplesOf(cell)!; this.write(L, c0, cell, s); L.carvedSamples += s.carvedCount; }
    this.heldShell.clear();
    for (const cell of this.near.keys()) if (!this.rows.has(cell)) {
      const s = this.samplesOf(cell)!; this.write(L, c0, cell, s); L.carvedSamples += s.carvedCount; L.shellCells++; this.heldShell.add(cell);
    }
    const sparse = nativeCortex && this.law === 'pia-clipped-v1';
    const [lo, hi] = sparse ? this.carveBounds(c0, lattice.size) : [[0, 0, 0], [sx, sy, sz]];
    const raw = new Float32Array(points), bx = new Float32Array(points), bxy = new Float32Array(points);
    if (sparse) {
      // A normalized blur of a constant Float32 field rounds back to the same value.
      // Local edits read the intermediate passes too, even far from this carve.
      raw.fill(half); bx.fill(half); bxy.fill(half); L.shade.fill(half);
    }
    if (hi[0] > lo[0]) {
      this.extend(L, lo, hi);
      for (let x = lo[0]; x < hi[0]; x++) for (let y = lo[1]; y < hi[1]; y++) {
        const start = lattice.index(x, y, lo[2]), end = start + hi[2] - lo[2];
        for (let i = start; i < end; i++) raw[i] = L.known[i] ? L.uncut[i] : half;
      }
    }
    if (this.base.pial) L.pialInBox = pialInBox(lattice, this.base.pial);
    L.pialClip = {faces: new Map(), dirty: null};
    L.carvedDirty = {box: null, consumed: false};
    L.wallCache = {build: 1, cubeAt: new Int32Array(points), edgeAt: new Int32Array(points), cubes: new Map(),
      edges: new IntTable(16), records: new Float64Array(10 * 65536), recordCount: 0, vertexOf: new IntTable(16)};
    this.box = {c0, cs, L, raw, bx, bxy, crossing: new Uint8Array(points)};
    if (hi[0] > lo[0]) {
      this.shade(lo, hi);
      this.crossings(lo, hi);
    } else L.cubes = new Int32Array(0);
    return L;
  }

  /** Rewrite the changed cells of the held box, then extension and blur over the region they reach. */
  private update(changed: ReadonlySet<number>): BandLattice {
    const box = this.box!, {L, c0} = box, {shape, n} = this.base, [, ny, nz] = shape, half = this.half;
    const lattice = L.lattice;
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    let cells = 0;
    for (const cell of changed) {
      const x = Math.floor(cell / (ny * nz)) - c0[0], y = Math.floor(cell / nz) % ny - c0[1], z = cell % nz - c0[2];
      if (x < 0 || y < 0 || z < 0 || x >= box.cs[0] || y >= box.cs[1] || z >= box.cs[2]) continue;
      // The held cell's contribution to the counts, then the new one.
      const before = this.carvedAt(L, c0, cell), wasShell = this.heldShell.has(cell);
      const samples = this.samplesOf(cell);
      this.write(L, c0, cell, samples);
      const shell = !!samples && !this.rows.has(cell);
      if (shell) this.heldShell.add(cell); else this.heldShell.delete(cell);
      L.carvedSamples += (samples?.carvedCount ?? 0) - before;
      L.shellCells += (shell ? 1 : 0) - (wasShell ? 1 : 0);
      cells++;
      lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y); lo[2] = Math.min(lo[2], z);
      hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y); hi[2] = Math.max(hi[2], z);
    }
    if (!cells) {
      if (L.pialClip?.consumed) { L.pialClip.dirty = [[1, 1, 1], [0, 0, 0]]; L.pialClip.consumed = false; }
      if (L.carvedDirty?.consumed) L.carvedDirty = {box: [[0, 0, 0], [0, 0, 0]], consumed: false};
      this.last = {mode: 'local', cells: 0, regionPoints: 0}; return L; }
    // Samples whose ray can meet a changed sample: the changed nodes grown by the ray's reach.
    const {reach} = this.extension();
    const r0 = [0, 1, 2].map(a => Math.max(0, lo[a] * n - reach[a])), r1 = [0, 1, 2].map(a => Math.min(L.lattice.size[a], (hi[a] + 1) * n + reach[a]));
    for (let x = r0[0]; x < r1[0]; x++) for (let y = r0[1]; y < r1[1]; y++) for (let z = r0[2]; z < r1[2]; z++) {
      const i = lattice.index(x, y, z);
      // Undo the extension (an opened sample held half and no carve before it).
      if (L.carved[i] !== 0 && L.carved[i] !== 1) { L.carved[i] = 0; L.uncut[i] = half; }
    }
    this.extend(L, r0, r1);
    for (let x = r0[0]; x < r1[0]; x++) for (let y = r0[1]; y < r1[1]; y++) for (let z = r0[2]; z < r1[2]; z++) {
      const i = lattice.index(x, y, z);
      box.raw[i] = L.known[i] ? L.uncut[i] : half;
    }
    const shaded = this.shade(r0, r1);
    this.crossings(r0, r1);
    if (L.wallCache) {
      // Stamp what changed: a cube's eight nodes (bases [r0 - 1, r1)), and an edge end's values or the shading
      // field within two nodes of it (the Sobel stencil; the central difference reads one).
      const wc = L.wallCache, size = lattice.size;
      wc.build++;
      const stamp = (into: Int32Array, p0: readonly number[], p1: readonly number[]) => {
        for (let x = Math.max(0, p0[0]); x < Math.min(size[0], p1[0]); x++) for (let y = Math.max(0, p0[1]); y < Math.min(size[1], p1[1]); y++) {
          const row = lattice.index(x, y, 0);
          into.fill(wc.build, row + Math.max(0, p0[2]), row + Math.min(size[2], p1[2]));
        }
      };
      stamp(wc.cubeAt, r0.map(v => v - 1), r1);
      stamp(wc.edgeAt, r0.map(v => v - 2), r1.map(v => v + 2));
      stamp(wc.edgeAt, shaded[0].map(v => v - 2), shaded[1].map(v => v + 2));
    }
    if (L.carvedDirty) {
      // The carved samples (written cells, the extension undone and redone) lie in [r0, r1).
      const held = L.carvedDirty;
      L.carvedDirty = {box: held.consumed ? [r0, r1] : held.box && [held.box[0].map((v, a) => Math.min(v, r0[a])), held.box[1].map((v, a) => Math.max(v, r1[a]))],
        consumed: false};
    }
    if (L.pialClip) {
      // The nodes rewritten since phase (a) last ran: this edit's, with those of edits staged before it.
      const clip = L.pialClip, next: [number[], number[]] = [r0, r1.map(v => v - 1)];
      clip.dirty = clip.consumed ? next : clip.dirty && [clip.dirty[0].map((v, a) => Math.min(v, next[0][a])), clip.dirty[1].map((v, a) => Math.max(v, next[1][a]))];
      clip.consumed = false;
    }
    this.last = {mode: 'local', cells, regionPoints: (r1[0] - r0[0]) * (r1[1] - r0[1]) * (r1[2] - r0[2])};
    return L;
  }

  /** Re-mark the cubes with a node in [r0, r1) (bases [r0 - 1, r1)) and keep the ascending list of crossing cubes:
   * eight known nodes whose uncut values change sign, the cubes phase (b) emits triangles for (under v3 also a node
   * inside the pia, as phase (b) requires there). */
  private crossings(r0: readonly number[], r1: readonly number[]) {
    const box = this.box!, {L, crossing} = box, [sx, sy, sz] = L.lattice.size, {known, uncut, pia} = L;
    const strict = (this.law ?? MATERIAL_BOUNDARY_LAW) === POLYTOPE_LAW;
    const step = [sy * sz, sz, 1];
    const offsets = [0, 1, 2, 3, 4, 5, 6, 7].map(c => (c >> 2 & 1) * step[0] + (c >> 1 & 1) * step[1] + (c & 1) * step[2]);
    const added: number[] = [];
    let removed = false;
    const b0 = r0.map(v => Math.max(0, v - 1)), b1 = [Math.min(sx - 1, r1[0]), Math.min(sy - 1, r1[1]), Math.min(sz - 1, r1[2])];
    for (let x = b0[0]; x < b1[0]; x++) for (let y = b0[1]; y < b1[1]; y++) for (let z = b0[2]; z < b1[2]; z++) {
      const base = (x * sy + y) * sz + z;
      let negative = 0, all = true, inside = !strict;
      for (let c = 0; c < 8; c++) {
        const i = base + offsets[c];
        if (!known[i]) { all = false; break; }
        if (uncut[i] <= 0) negative++;
        if (pia[i] > 0) inside = true;
      }
      const now = all && inside && negative > 0 && negative < 8 ? 1 : 0;
      if (now === crossing[base]) continue;
      crossing[base] = now;
      if (now) added.push(base); else removed = true;
    }
    if (!added.length && !removed && L.cubes) return;
    const held = L.cubes ? Array.from(L.cubes).filter(b => crossing[b]) : [];
    L.cubes = Int32Array.from([...held, ...added]).sort();
  }
  /** The held cell's carved samples (before the extension, which marks opened samples .999), read from the box. */
  private carvedAt(L: BandLattice, c0: readonly number[], cell: number) {
    const {shape, n} = this.base, [, ny, nz] = shape, lattice = L.lattice;
    const x = Math.floor(cell / (ny * nz)) - c0[0], y = Math.floor(cell / nz) % ny - c0[1], z = cell % nz - c0[2];
    let carved = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) if (L.carved[lattice.index(x * n + a, y * n + b, z * n + c)] === 1) carved++;
    return carved;
  }
  /** Shell cells written in the held box. */
  private readonly heldShell = new Set<number>();

  /** The shading field over the region [r0, r1) whose raw input changed: the three blur passes (v1) recomputed
   * where each pass's output can change, from the held output of the previous pass; v2 and later: raw as it is.
   * Returns the region of the shading field rewritten. */
  private shade(r0: readonly number[], r1: readonly number[]) {
    const box = this.box!, {L, raw, bx, bxy} = box, size = L.lattice.size, shade = L.shade;
    const index = (x: number, y: number, z: number) => (x * size[1] + y) * size[2] + z;
    if (!this.blurred) {
      for (let x = r0[0]; x < r1[0]; x++) for (let y = r0[1]; y < r1[1]; y++) for (let z = r0[2]; z < r1[2]; z++) { const i = index(x, y, z); shade[i] = raw[i]; }
      return [r0, r1] as const;
    }
    const {kernel, radius} = blurKernel(NORMAL_SIGMA);
    const grow = (r: readonly number[], axis: number, upper: boolean) => r.map((v, a) => a !== axis ? v : upper ? Math.min(size[a], v + radius) : Math.max(0, v - radius));
    const pass = (from: Float32Array, to: Float32Array, axis: number, p0: readonly number[], p1: readonly number[]) => {
      const m = size[axis], stride = axis === 0 ? size[1] * size[2] : axis === 1 ? size[2] : 1;
      for (let x = p0[0]; x < p1[0]; x++) for (let y = p0[1]; y < p1[1]; y++) for (let z = p0[2]; z < p1[2]; z++) {
        const i = index(x, y, z), at = axis === 0 ? x : axis === 1 ? y : z, base = i - at * stride;
        let acc = 0;
        for (let k = -radius; k <= radius; k++) acc += kernel[k + radius] * from[base + Math.max(0, Math.min(m - 1, at + k)) * stride];
        to[i] = acc;
      }
    };
    const x0 = grow(r0, 0, false), x1 = grow(r1, 0, true);
    pass(raw, bx, 0, x0, x1);
    const y0 = grow(x0, 1, false), y1 = grow(x1, 1, true);
    pass(bx, bxy, 1, y0, y1);
    const z0 = grow(y0, 2, false), z1 = grow(y1, 2, true);
    pass(bxy, shade, 2, z0, z1);
    return [z0, z1] as const;
  }
}

/** Metadata of an interior tile or an empty wall. Every result owns its
 * empty columns too, since the worker may transfer them. */
export function emptyBandDetails(rowCount:number):Pick<BandSurface,'patch'|'hidden'|'carved'|'stats'>{
  return {patch: {face: new Int32Array(0), bary: new Float32Array(0), triangles: new Uint32Array(0), sourceFaces: new Uint32Array(0)},
    hidden: new Uint32Array(0), carved: {values: new Float32Array(0), size: [0, 0, 0], origin: [0, 0, 0], step: 1},
    stats: {rows: rowCount, shellCells: 0, latticePoints: 0, vertices: 0, wallTriangles: 0, patchTriangles: 0, hiddenTriangles: 0,
      weldTriangles: 0, pialLoops: 0, wallLoops: 0, weldedLoops: 0, cappedLoops: 0, capTriangles: 0, flippedLoops: 0, depthQueries: 0, carvedSamples: 0,
      piaVsField: {n: 0, p50: null, p95: null, max: null}, ms: {lattice: 0, wall: 0, pia: 0, weld: 0, total: 0}}};
}

/** The band of no rows. */
export function emptyBand(rowCount: number): BandSurface {
  return {positions: new Float32Array(0), normals: new Float32Array(0), owners: new Int32Array(0), vertexNodes: new Int32Array(0),
    vertexWeights: new Float32Array(0), pialFace: new Int32Array(0), pialBary: new Float32Array(0), wall: new Uint32Array(0),
    nodes: {positions: new Float32Array(0), owners: new Int32Array(0)}, ...emptyBandDetails(rowCount)};
}

/** Phases (b), (a) and (c) and the compaction, from the lattice fields (read only; `carved` is returned as it is). */
export function bandSurface(input: BandInput, L: BandLattice, t0: number, t1: number): BandSurface {
  return runSteps(bandSurfaceSteps(input, L, t0, t1));
}
/** Run a phase generator to its end. */
export function runSteps<T>(steps: Generator<void, T>): T {
  for (;;) { const next = steps.next(); if (next.done) return next.value; }
}

/** Clip the whole planar section before triangulating. The two-field intersections are on tetrahedron faces. */
function labelSection(nodes:number[],field:Float32Array,clip:Float32Array,position:(node:number,point:number[])=>number[]){
  const positive=nodes.filter(node=>field[node]>0),outside=nodes.filter(node=>field[node]<=0);
  if(!positive.length||!outside.length)return null;
  const points=nodes.map(node=>position(node,[0,0,0]));
  const blend=(a:number[],b:number[],t:number)=>a.map((v,i)=>v+(b[i]-v)*t);
  const units=nodes.map((_,i)=>nodes.map((__,j)=>+(i===j)));
  const section:number[][]=[];
  for(const [i,node] of nodes.entries()){
    const x=field[node];
    if(x===0)section.push(units[i]);
    for(let j=i+1;j<4;j++){
      const y=field[nodes[j]];
      if(x*y<0)section.push(blend(units[i],units[j],x/(x-y)));
    }
  }
  if(section.length<3)return null;
  const point=(w:number[])=>[0,1,2].map(a=>w.reduce((sum,v,i)=>sum+v*points[i][a],0));
  const attributes=section.map(w=>({w,p:point(w),angle:0}));
  const centre=[0,1,2].map(a=>attributes.reduce((sum,v)=>sum+v.p[a],0)/attributes.length);
  const u=attributes[0].p.map((x,i)=>x-centre[i]);
  const cross=(a:number[],b:number[])=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const dot=(a:number[],b:number[])=>a.reduce((sum,v,i)=>sum+v*b[i],0);
  let outward=[0,0,0];
  for(const row of attributes.slice(1)){
    outward=cross(u,row.p.map((x,i)=>x-centre[i]));
    if(Math.hypot(...outward)>1e-14)break;
  }
  const length=Math.hypot(...outward);
  if(length<=1e-14)return null;
  const direction=[0,1,2].map(a=>outside.reduce((sum,node)=>sum+points[nodes.indexOf(node)][a],0)/outside.length-
    positive.reduce((sum,node)=>sum+points[nodes.indexOf(node)][a],0)/positive.length);
  const sign=dot(outward,direction)<0?-1:1;
  outward=outward.map(x=>x*sign/length);
  const v=cross(outward,u);
  for(const row of attributes){const d=row.p.map((x,i)=>x-centre[i]);row.angle=Math.atan2(dot(v,d),dot(u,d));}
  const ordered=attributes.sort((a,b)=>a.angle-b.angle).map(row=>row.w);
  const value=(w:number[])=>w.reduce((sum,x,i)=>sum+x*clip[nodes[i]],0);
  const values=ordered.map(value);
  if(!values.some(x=>x>0))return null;
  const clipped:number[][]=[];
  for(const [i,w] of ordered.entries()){
    const j=(i+1)%ordered.length,x=values[i],y=values[j];
    if(x>=0)clipped.push(w);
    if(x*y<0)clipped.push(blend(w,ordered[j],x/(x-y)));
  }
  return clipped.length>=3?{weights:clipped,point,outward}:null;
}

// Each sign pattern has a fixed sequence of crossings. Several tetrahedra
// of one cube use the same edge. Visit it once at its first occurrence so
// the vertex and node ids keep the original order, even at exact zeros.
export const nativeCubes=nativeSections.map(parts=>{
  const seen=new Map<number,number>(),endpoints:number[]=[];
  const faces:{p:number;q:number;r:number;delta:number[]}[]=[];
  for(const {edges,delta} of parts){
    const ids:number[]=[];
    for(let j=0;j<edges.length;j+=2){
      const a=Math.min(edges[j],edges[j+1]),b=Math.max(edges[j],edges[j+1]),key=8*a+b;
      let id=seen.get(key);
      if(id===undefined){
        id=seen.size;
        seen.set(key,id);
        endpoints.push(a,b);
      }
      ids.push(id);
    }
    const [p,q,r,s]=ids;
    if(ids.length===3)faces.push({p,q,r,delta});
    else faces.push({p,q,r:s,delta},{p,q:s,r,delta});
  }
  return {endpoints,faces};
});

// A completely cut face is hidden and emits no replacement triangles.
const cutAway={kind:new Uint8Array(),k1:new Float64Array(),k2:new Float64Array(),bary:new Float64Array(),tris:new Uint8Array()};

// A source face is always bisected in the same order. Compile the
// barycentric weights and first parent pair of each midpoint once.
// Keep the parent order for the canonical crossing direction below.
const subfaces=(()=>{
  type Triple=[number,number,number];
  const d=1<<PIAL_CLIP_LEVELS;
  const weights:Triple[]=[[d,0,0],[0,d,0],[0,0,d]],parents:[number,number][]=[];
  const ids=new Map<number,number>();
  const mid=(i:number,j:number)=>{
    const p=weights[i],q=weights[j];
    const w:Triple=[(p[0]+q[0])/2,(p[1]+q[1])/2,(p[2]+q[2])/2];
    const key=w[0]*(d+1)+w[1];
    let id=ids.get(key);
    if(id===undefined){
      id=weights.length;ids.set(key,id);
      parents.push([i,j]);weights.push(w);
    }
    return id;
  };
  let level:Triple[]=[[0,1,2]];
  for(let i=0;i<PIAL_CLIP_LEVELS;i++){
    const next:Triple[]=[];
    for(const [p,q,r] of level){
      const pq=mid(p,q),qr=mid(q,r),rp=mid(r,p);
      next.push([p,pq,rp],[pq,q,qr],[rp,qr,r],[pq,qr,rp]);
    }
    level=next;
  }
  return {weights,parents,level};
})();

/** `bandSurface` by phases: yields after phases (b), (a) and (c); phase times exclude the time spent suspended. */
function* bandSurfaceSteps(input: BandInput, L: BandLattice, t0: number, t1: number): Generator<void, BandSurface> {
  let paused = 0;
  const clock = () => performance.now() - paused;
  const pause = function* () { const at = performance.now(); yield; paused += performance.now() - at; };
  const {shape, n, spacingMm, rows} = input;
  const [, ny, nz] = shape;
  const {lattice, rowOf, half, pia, uncut, known, carved, nodeOwner, shade, shellCells, carvedSamples, depthQueries} = L;
  const [sx, sy, sz] = lattice.size, points = sx * sy * sz;

  // (b) Marching tetrahedra on phi_uncut, restricted to phi_pia > 0.
  const nodeList: number[] = [];
  const wc = L.wallCache, block=L.nativeCrossings;
  block?.begin(L);
  const reuse = {cubes: [0, 0] as [number, number], edges: [0, 0] as [number, number], faces: [0, 0] as [number, number]};
  // Native tiles can contain just one crossing. Size the scratch tables
  // for the supplied cube list. They grow on demand without changing order.
  const bits=L.cubes?Math.max(6,Math.min(16,Math.ceil(Math.log2(1+L.cubes.length*10)))):16;
  const nodeTable = new IntTable(bits);
  const nodeId = (i: number) => { let id = nodeTable.get(i); if (id < 0) { id = nodeList.length; nodeList.push(i); nodeTable.set(i, id); } return id; };
  // Vertex records: up to 4 (lattice index, weight) pairs; rest position; phi_pia; shading normal.
  const VN: number[] = [], VW: number[] = [], VP: number[] = [], VS: number[] = [], VNor: number[] = [];
  // Lattice edges are keyed by their lower node and one of the seven monotone directions of the Kuhn split.
  const edgeVertex = wc ? wc.vertexOf : new IntTable(bits);
  edgeVertex.clear();
  const edgeKey = (a: number, b: number) => {
    const d = b - a, s0 = sy * sz;
    return 8 * a + (d === 1 ? 0 : d === sz ? 1 : d === sz + 1 ? 2 : d === s0 ? 3 : d === s0 + 1 ? 4 : d === s0 + sz ? 5 : 6);
  };
  const step = [sy * sz, sz, 1];
  const nodePosition = (i: number, out: number[]) => {
    const x = Math.floor(i / (sy * sz)), y = Math.floor(i / sz) % sy, z = i % sz;
    out[0] = lattice.coordinate(x, 0); out[1] = lattice.coordinate(y, 1); out[2] = lattice.coordinate(z, 2);
    return out;
    return out;
  };
  const central = (i: number, out: number[]) => {
    for (let a = 0; a < 3; a++) {
      const coordinate = a === 0 ? Math.floor(i / (sy * sz)) : a === 1 ? Math.floor(i / sz) % sy : i % sz;
      const up = coordinate + 1 < lattice.size[a] && known[i + step[a]] ? i + step[a] : i;
      const down = coordinate > 0 && known[i - step[a]] ? i - step[a] : i;
      out[a] = up === down ? 0 : (shade[up] - shade[down]) / ((up === i || down === i) ? 1 : 2);
    }
    return out;
  };
  // Under the distance-row laws the shading field is the engine's own phi_uncut, unblurred. Its clamped cells (no
  // row, removed whole, unlabelled) make it a step there, whose central difference is locked to a lattice axis: the
  // node gradient is the central difference averaged over the node's 3x3x3 neighbours with 1-2-1 weights per axis
  // (Sobel), the gradient of the same field at the scale of one lattice cube. Normals only: no position moves.
  const smoothed = !input.law || input.law === 'pia-clipped-v1' ? null : block && L.nativeEdits ? block.gradients : new Map<number, Float32Array>();
  const centrals = new Map<number, Float32Array>(), gc = [0, 0, 0];
  const heldCentral = (j: number) => {
    let c = centrals.get(j);
    if (!c) { central(j, gc); c = Float32Array.of(gc[0], gc[1], gc[2]); centrals.set(j, c); }
    return c;
  };
  const gradient = L.tileGradient ?? ((i: number, out: number[]) => {
    if (!smoothed) return central(i, out);
    let held = smoothed.get(i);
    if (!held) {
      held = new Float32Array(3);
      const x = Math.floor(i / (sy * sz)), y = Math.floor(i / sz) % sy, z = i % sz;
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
        const X = x + dx, Y = y + dy, Z = z + dz;
        if (X < 0 || Y < 0 || Z < 0 || X >= sx || Y >= sy || Z >= sz) continue;
        const j = X * step[0] + Y * step[1] + Z;
        if (!known[j]) continue;
        const w = (2 - Math.abs(dx)) * (2 - Math.abs(dy)) * (2 - Math.abs(dz));
        const c = heldCentral(j); held[0] += w * c[0]; held[1] += w * c[1]; held[2] += w * c[2];
      }
      smoothed.set(i, held);
    }
    out[0] = held[0]; out[1] = held[1]; out[2] = held[2];
    return out;
  });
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
    const l = Math.sqrt(gx * gx + gy * gy + gz * gz) || 1;
    VNor.push(-gx / l, -gy / l, -gz / l);
    return v;
  };
  const latticeVertex = (a: number, b: number) => {
    if (a > b) [a, b] = [b, a];
    // A native gap distance can round to exactly zero. All edges meeting there share
    // the same vertex. Distinct coincident endpoints give zero-area triangles with
    // arbitrary winding and break directedLoops at the restriction. Slot 7 is free.
    const zero = input.nativeFront ? uncut[a] === 0 ? a : uncut[b] === 0 ? b : -1 : -1;
    const key = zero >= 0 ? 8 * zero + 7 : edgeKey(a, b);
    let v = edgeVertex.get(key);
    if (zero >= 0) {
      if (v < 0) { v = addVertex([zero], [1]); edgeVertex.set(key, v); }
      return v;
    }
    if (v < 0) {
      const prior=block?.find(key,a,b)??-1;
      if(prior>=0){
        const r=block!.records;
        v=VS.length;
        VN.push(a,b,-1,-1);VW.push(r[prior+7],r[prior+8],0,0);
        VP.push(r[prior],r[prior+1],r[prior+2]);VS.push(r[prior+3]);
        VNor.push(r[prior+4],r[prior+5],r[prior+6]);
        block!.write(key,v,VP,VS,VNor,VW);
        edgeVertex.set(key,v);reuse.edges[0]++;
        return v;
      }
      const slot = wc ? wc.edges.get(key) : -1, R = wc?.records;
      if (slot >= 0 && R![10 * slot + 9] >= wc!.edgeAt[a] && R![10 * slot + 9] >= wc!.edgeAt[b]) {
        reuse.edges[0]++;
        const o = 10 * slot;
        v = VS.length;
        VN.push(a, b, -1, -1); VW.push(R![o + 7], R![o + 8], 0, 0);
        VP.push(R![o], R![o + 1], R![o + 2]); VS.push(R![o + 3]); VNor.push(R![o + 4], R![o + 5], R![o + 6]);
      } else {
        let t = uncut[a] / (uncut[a] - uncut[b]);
        if(L.crease&&creaseHeight(uncut,a,b,t,half)>0){
          let lo=0,hi=1;
          for(let i=0;i<18;i++){
            const m=(lo+hi)*.5;
            if(((1-m)*uncut[a]+m*uncut[b]+creaseHeight(uncut,a,b,m,half)>0)===(uncut[a]>0))lo=m;else hi=m;
          }
          t=(lo+hi)*.5;
        }
        v = addVertex([a, b], [1 - t, t]);
        if(block){block.write(key,v,VP,VS,VNor,VW);reuse.edges[1]++;}
        if (wc) {
          reuse.edges[1]++;
          let at = slot;
          if (at < 0) {
            at = wc.recordCount++;
            if (10 * wc.recordCount > wc.records.length) { const grown = new Float64Array(2 * wc.records.length); grown.set(wc.records); wc.records = grown; }
            wc.edges.set(key, at);
          }
          wc.records.set([VP[3 * v], VP[3 * v + 1], VP[3 * v + 2], VS[v], VNor[3 * v], VNor[3 * v + 1], VNor[3 * v + 2], VW[4 * v], VW[4 * v + 1], wc.build], 10 * at);
        }
      }
      edgeVertex.set(key, v);
    }
    return v;
  };
  const raw: number[] = [];
  const labelWall:number[]=[],labelSkin:number[]=[],wallOwners:number[]=[],skinOwners:number[]=[];
  const offsets = [0, 1, 2, 3, 4, 5, 6, 7].map(c => (c >> 2 & 1) * step[0] + (c >> 1 & 1) * step[1] + (c & 1) * step[2]);
  const value = new Float64Array(8), index8 = new Int32Array(8);
  // v3 keeps the engine's clip, phi_pia > 0 (see the restriction below): like `march_tetrahedra` it skips a cube with
  // no corner inside the pia, whose triangles the restriction would drop whole.
  const strict = (input.law ?? MATERIAL_BOUNDARY_LAW) === POLYTOPE_LAW;
  // An entry's calls (lattice edge ends, in call order) and triangles (indices into the calls), recorded as marched.
  const calls: number[] = [], callTris: number[] = [], ids = new Int32Array(64);
  const call = (a: number, b: number) => { if (wc) calls.push(a, b); return latticeVertex(a, b); };
  const march = (base: number) => {
    if(block){
      let signs=0;
      for(let k=0;k<8;k++)if(uncut[base+offsets[k]]>0)signs|=1<<k;
      const {endpoints,faces}=nativeCubes[signs];
      for(let j=0;j<endpoints.length;j+=2)ids[j/2]=latticeVertex(base+offsets[endpoints[j]],base+offsets[endpoints[j+1]]);
      for(const face of faces){
        const p=ids[face.p],q=ids[face.q],r=ids[face.r],delta=face.delta;
        if(p===q||q===r||r===p)continue;
        const ux=VP[3*q]-VP[3*p],uy=VP[3*q+1]-VP[3*p+1],uz=VP[3*q+2]-VP[3*p+2];
        const wx=VP[3*r]-VP[3*p],wy=VP[3*r+1]-VP[3*p+1],wz=VP[3*r+2]-VP[3*p+2];
        const dot=(uy*wz-uz*wy)*delta[0]+(uz*wx-ux*wz)*delta[1]+(ux*wy-uy*wx)*delta[2];
        if(dot>=0)raw.push(p,q,r);else raw.push(p,r,q);
      }
      return;
    }
    if (wc) {
      const held = wc.cubes.get(base);
      if (held && held.build >= wc.cubeAt[base]) {
        reuse.cubes[0]++;
        const n = held.calls.length / 2;
        for (let k = 0; k < n; k++) ids[k] = latticeVertex(held.calls[2 * k], held.calls[2 * k + 1]);
        for (let k = 0; k < held.tris.length; k++) raw.push(ids[held.tris[k]]);
        return;
      }
      calls.length = 0; callTris.length = 0; reuse.cubes[1]++;
      marchCube(base);
      wc.cubes.set(base, {build: wc.build, calls: Float64Array.from(calls), tris: Uint8Array.from(callTris)});
      return;
    }
    marchCube(base);
  };
  const marchCube = (base: number) => {
    let negative = 0, all = true, inside = !strict && !input.sourceShell;
    for (let c = 0; c < 8; c++) {
      const i = base + offsets[c];
      if (!known[i]) { all = false; break; }
      index8[c] = i; value[c] = uncut[i];
      if (value[c] <= 0) negative++;
      if (pia[i] > 0) inside = true;
    }
    if (!all || !inside || negative === 0 || negative === 8) return;
    for (const tet of TETRAHEDRA) {
      const inside: number[] = [], out: number[] = [];
      for (const c of tet) (value[c] > 0 ? inside : out).push(index8[c]);
      if (!inside.length || !out.length) continue;
      let tri: number[][];
      const first = calls.length / 2;
      if (out.length === 1) tri = [[call(out[0], inside[0]), call(out[0], inside[1]), call(out[0], inside[2])]];
      else if (out.length === 3) tri = [[call(inside[0], out[0]), call(inside[0], out[1]), call(inside[0], out[2])]];
      else {
        const [a, b] = inside, [c, d] = out;
        const ac = call(a, c), ad = call(a, d), bc = call(b, c), bd = call(b, d);
        tri = [[ac, ad, bd], [ac, bd, bc]];
      }
      // The call index of each vertex of this tetrahedron (its calls are distinct edges).
      const local = wc ? new Map<number, number>() : null;
      if (local) for (let k = first; k < calls.length / 2; k++) local.set(edgeVertex.get(edgeKey(Math.min(calls[2 * k], calls[2 * k + 1]), Math.max(calls[2 * k], calls[2 * k + 1]))), k);
      // Orient out of the material: along (carved centroid - material centroid).
      let dx = 0, dy = 0, dz = 0;
      for (const i of out) { nodePosition(i, pa); dx += pa[0] / out.length; dy += pa[1] / out.length; dz += pa[2] / out.length; }
      for (const i of inside) { nodePosition(i, pa); dx -= pa[0] / inside.length; dy -= pa[1] / inside.length; dz -= pa[2] / inside.length; }
      for (const [p, q, r] of tri) {
        if (p === q || q === r || r === p) continue;
        const ux = VP[3 * q] - VP[3 * p], uy = VP[3 * q + 1] - VP[3 * p + 1], uz = VP[3 * q + 2] - VP[3 * p + 2];
        const wx = VP[3 * r] - VP[3 * p], wy = VP[3 * r + 1] - VP[3 * p + 1], wz = VP[3 * r + 2] - VP[3 * p + 2];
        const dot = (uy * wz - uz * wy) * dx + (uz * wx - ux * wz) * dy + (ux * wy - uy * wx) * dz;
        if (dot >= 0) { raw.push(p, q, r); if (local) callTris.push(local.get(p)!, local.get(q)!, local.get(r)!); }
        else { raw.push(p, r, q); if (local) callTris.push(local.get(p)!, local.get(r)!, local.get(q)!); }
      }
    }
  };
  // The crossing cubes in lattice order: those the incremental builder holds, else every cube of the box.
  if(L.carriers){
    const wallVertices=new Map<string,number>(),skinVertices=new Map<string,number>();
    const emit=(nodes:number[],field:Float32Array,clip:Float32Array,table:Map<string,number>,indices:number[],owners:number[],skin:boolean)=>{
      const face=labelSection(nodes,field,clip,nodePosition);
      if(!face)return;
      let owner=-1,score=-Infinity;
      for(const i of nodes){
        if(pia[i]<=0)continue;
        const value=Math.min(uncut[i],pia[i]);
        if(value>score){owner=i;score=value;}
      }
      if(owner<0)return;
      const polygon=face.weights.map(w=>{
        const key=face.point(w).map(x=>Math.round(x*1e9)).join(',');
        let vertex=table.get(key);
        if(vertex===undefined){
          vertex=addVertex(nodes,w);
          if(skin)for(let a=0;a<3;a++)VNor[3*vertex+a]=face.outward[a];
          table.set(key,vertex);
        }
        return vertex;
      });
      for(let i=1;i+1<polygon.length;i++){
        const a=polygon[0],b=polygon[i],c=polygon[i+1];
        if(a===b||b===c||a===c)continue;
        indices.push(a,b,c);
        owners.push(L.carriers![owner],L.carrierBits![owner]);
      }
    };
    for(let x=0;x+1<sx;x++)for(let y=0;y+1<sy;y++)for(let z=0;z+1<sz;z++){
      const base=lattice.index(x,y,z);
      const cube=offsets.map(offset=>base+offset);
      if(!cube.every(i=>known[i])||!cube.some(i=>pia[i]>0)||!cube.some(i=>uncut[i]>0))continue;
      if(cube.every(i=>pia[i]>0&&uncut[i]>0))continue;
      for(const tet of TETRAHEDRA){
        const nodes=tet.map(i=>cube[i]);
        emit(nodes,uncut,pia,wallVertices,labelWall,wallOwners,false);
        emit(nodes,pia,uncut,skinVertices,labelSkin,skinOwners,true);
      }
    }
    for(const [indices,owners] of [[labelWall,wallOwners],[labelSkin,skinOwners]]){
      const shared=new Map<string,number>();
      const internal=new Set<number>();
      for(let i=0;i<indices.length;i+=3){
        const key=indices.slice(i,i+3).sort((a,b)=>a-b).join(',');
        const other=shared.get(key);
        if(other===undefined){shared.set(key,i);continue;}
        internal.add(other);internal.add(i);shared.delete(key);
      }
      let out=0;
      for(let i=0;i<indices.length;i+=3){
        if(internal.has(i))continue;
        for(let j=0;j<3;j++)indices[out+j]=indices[i+j];
        owners[2*out/3]=owners[2*i/3];owners[2*out/3+1]=owners[2*i/3+1];
        out+=3;
      }
      indices.length=out;owners.length=2*out/3;
    }
  }else if (L.cubes) for (let k = 0; k < L.cubes.length; k++) march(L.cubes[k]);
  else for (let x = 0; x + 1 < sx; x++) for (let y = 0; y + 1 < sy; y++) for (let z = 0; z + 1 < sz; z++) march(lattice.index(x, y, z));
  block?.finish();
  const tMarch = clock();
  // Restriction to phi_pia > 0 (marching triangles; phi_pia is linear on each tetrahedron, so a crossing is the
  // combination of its edge's two vertices' nodes).
  const crossingOf = new Map<number, number>();
  // The two wall edges belong to one tetrahedron, so the restriction
  // can use at most four distinct nodes. Sum in first-encounter order.
  const restrictionNodes:number[]=[],restrictionWeights:number[]=[];
  const addWeight=(id:number,w:number)=>{
    const index=restrictionNodes.indexOf(id);
    if(index>=0)restrictionWeights[index]+=w;
    else{restrictionNodes.push(id);restrictionWeights.push(0+w);}
  };
  const restrictionCrossing = (a: number, b: number) => {
    if (VS[a] === 0) return a;
    if (VS[b] === 0) return b;
    const key = a < b ? a * 4294967296 + b : b * 4294967296 + a;
    let v = crossingOf.get(key);
    if (v !== undefined) return v;
    const t = VS[a] / (VS[a] - VS[b]);
    restrictionNodes.length=restrictionWeights.length=0;
    for (let k = 0; k < 4; k++) {
      const ia = VN[4 * a + k], ib = VN[4 * b + k];
      if (ia >= 0) addWeight(ia, (1 - t) * VW[4 * a + k]);
      if (ib >= 0) addWeight(ib, t * VW[4 * b + k]);
    }
    v = addVertex(restrictionNodes, restrictionWeights);
    VS[v] = 0;
    crossingOf.set(key, v);
    return v;
  };
  const wallTris: number[] = labelWall;
  // v3 keeps the engine's clip, phi_pia > 0: a triangle lying on {phi_uncut = phi_pia = 0} (material against an
  // unlabelled cell, on the face between the cells) is neither the engine's wall nor its pia, and the registered pia
  // is drawn there instead. v1 and v2 keep the rim triangles on phi_pia = 0.
  const tri = [0, 0, 0], keep = [false, false, false];
  for (let t = 0; t < raw.length; t += 3) {
    tri[0] = raw[t]; tri[1] = raw[t + 1]; tri[2] = raw[t + 2];
    let kept = 0;
    for (let k = 0; k < 3; k++) { keep[k] = strict ? VS[tri[k]] > 0 : VS[tri[k]] >= 0; if (keep[k]) kept++; }
    if (kept === 3) { wallTris.push(tri[0], tri[1], tri[2]); continue; }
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
  const t2 = clock();
  yield* pause();

  // (a) The pial patch.
  const piaLoops: number[][] = [], hidden: number[] = [];
  const patchFace: number[] = [], patchBary: number[] = [], patchTris: number[] = [], patchCrossing: boolean[] = [];
  const patchSourceFaces: number[] = [];
  const piaGap: number[] = [];
  if (input.pial) {
    const {positions: P, triangles: T} = input.pial;
    const local = [0, 0, 0];
    // The pial patch shows where the cut opened the pia. Under v3 an unlabelled cell carries phi_uncut = -clamp (it
    // holds no material), but nothing was cut there: for this clip it reads as uncut, so the registered pia stays
    // drawn across source vacancy (as under v1 and v2) instead of being hidden and capped flat at the cell faces.
    const labels = input.labels;
    const cutUncut = strict ? (i: number) => {
      const row=rowOf.get(nodeOwner[i]);
      if(labelBoundaryRow(row)&&row[2])return pia[i]>0?uncut[i]:-half;
      return (L.carriers?labels[L.carriers[i]]:labels[nodeOwner[i]])===0?half:uncut[i];
    } : (i: number) => uncut[i];
    const uncutAt = L.directSamples&&!strict ? (x:number,y:number,z:number)=>nativeUncutAt(L,x,y,z) :
      (x: number, y: number, z: number) => linearAt(lattice, uncut, known, lattice.local([x, y, z], local), half, cutUncut,L.crease);
    // Source pial vertices in the band against the lattice pia (the engine's collision term), unclamped samples only.
    const vertexInBox = (v: number) => {
      lattice.local([P[3 * v], P[3 * v + 1], P[3 * v + 2]], local);
      return local[0] >= 0 && local[1] >= 0 && local[2] >= 0 && local[0] < sx - 1 && local[1] < sy - 1 && local[2] < sz - 1;
    };
    // An indexed box already supplies its faces. A native front carries
    // no archived pia rows for the additional distance diagnostic.
    const inBox = L.pialInBox ? null : new Uint8Array(P.length / 3);
    const inspectVertex = (v: number) => {
      if (!vertexInBox(v)) return;
      if (inBox) inBox[v] = 1;
      const x = Math.floor(local[0]), y = Math.floor(local[1]), z = Math.floor(local[2]);
      const cell = nodeOwner[lattice.index(x, y, z)];
      const row=rowOf.get(cell);
      if (cell < 0 || !(labelBoundaryRow(row)?row[4]:row?.[3])) return;
      const d = linearAt(lattice, pia, known, local, NaN);
      if (Number.isFinite(d) && Math.abs(d) < half * .99) piaGap.push(Math.abs(d));
    };
    // The source vertices and triangles in the box: those the incremental builder holds (a superset test), else all.
    if (inBox) for (let v = 0; v < inBox.length; v++) inspectVertex(v);
    else if (rowOf.size) for (const v of L.pialInBox!.vertices) inspectVertex(v);
    // Candidate triangles: any lattice node within one node of the triangle's box carved or opened. Each source face is
    // clipped on its own, as a pure function of the face and the lattice nodes of its box grown by one node (`clipEntry`):
    // sub-vertices have canonical integer keys and positions (a source vertex; a point on a source edge at an integer
    // weight 1/2^levels; a point inside the face), so the result does not depend on which face reached a point first.
    // Faces are then joined in ascending order, the first face to emit a vertex owning it. The incremental builder keeps
    // the entries of faces whose box the edit did not touch (`L.pialClip`).
    const D = 1 << PIAL_CLIP_LEVELS, NV = P.length / 3;
    const edgeBase = NV, faceBase = NV + NV * NV * (D - 1);
    const lo3 = [0, 0, 0], hi3 = [0, 0, 0];
    const cache = L.pialClip, dirty = cache?.dirty;
    const touched = (box: Int32Array) => !dirty || (box[0] <= dirty[1][0] && box[3] >= dirty[0][0] && box[1] <= dirty[1][1] &&
      box[4] >= dirty[0][1] && box[2] <= dirty[1][2] && box[5] >= dirty[0][2] && (!block||block.touches(box,sy,sz)));
    const pattern=block&&L.directSamples&&!strict?subfaces:undefined;
    // Only a face's output crosses this call. The probes stay local to
    // the march so a yielded build can never trample another's scratch.
    const samples=new Float64Array(subfaces.weights.length);
    const points=Array.from({length:subfaces.weights.length},()=>[0,0,0] as [number,number,number]);
    const probeNames:string[]=[],probeKeys:number[]=[];
    const clipEntry = (f: number): PialFaceEntry => {
      const a = T[3 * f], b = T[3 * f + 1], c = T[3 * f + 2];
      for (let k = 0; k < 3; k++) {
        lo3[k] = Math.min(P[3 * a + k], P[3 * b + k], P[3 * c + k]); hi3[k] = Math.max(P[3 * a + k], P[3 * b + k], P[3 * c + k]);
      }
      lattice.local(lo3, lo3); lattice.local(hi3, hi3);
      const box = Int32Array.of(Math.max(0, Math.floor(lo3[0]) - 1), Math.max(0, Math.floor(lo3[1]) - 1), Math.max(0, Math.floor(lo3[2]) - 1),
        Math.min(sx - 1, Math.ceil(hi3[0]) + 1), Math.min(sy - 1, Math.ceil(hi3[1]) + 1), Math.min(sz - 1, Math.ceil(hi3[2]) + 1));
      let near = false;
      for (let x = box[0]; x <= box[3] && !near; x++)
        for (let y = box[1]; y <= box[4] && !near; y++)
          for (let z = box[2]; z <= box[5]; z++) {
            const i = lattice.index(x, y, z);
            if (known[i] && cutUncut(i) <= 0) { near = true; break; }
          }
      if (!near) return {box, near: false, ops: null};
      // Sub-vertices of the face at integer barycentrics (i, j, k), i + j + k = D, on the face's own vertex order.
      // Distinct source vertices give every barycentric point a distinct
      // key. Repeated indices still take the key-based walk.
      const fixed=pattern&&a!==b&&a!==c&&b!==c?pattern:undefined;
      const corner = [a, b, c];
      const keyOf = (w: readonly number[]) => {
        if(w[0]===D)return a;
        if(w[1]===D)return b;
        if(w[2]===D)return c;
        if(!w[0]||!w[1]||!w[2]){
          const i=w[0]?0:1,j=w[2]?2:1;
          const p=corner[i]<corner[j]?i:j,q=p===i?j:i;
          return edgeBase+(corner[p]*NV+corner[q])*(D-1)+(w[q]-1);
        }
        return faceBase + f * D * D + w[0] * D + w[1];
      };
      // Rest position: the barycentric sum over the face's corners in order. An edge point has two non-zero exact terms
      // and a vertex one, so the point is the same from every face holding it.
      const restOf = (w: readonly number[]): [number, number, number] =>
        [0, 1, 2].map(k => (w[0] / D) * P[3 * a + k] + (w[1] / D) * P[3 * b + k] + (w[2] / D) * P[3 * c + k]) as [number, number, number];
      // Canonical names (a vertex 'v' + id; a midpoint '(' + lower + ',' + higher + ')' by string order): they fix the
      // direction of a crossing's bisection, as in the string-keyed clip this replaced.
      const W: number[][] = fixed?.weights??[], keys=fixed?probeKeys:[], names=fixed?probeNames:[];
      const rests: Array<[number, number, number]> = fixed?points:[];
      const us:Float64Array|number[]=fixed?samples:[];
      let level:Array<[number,number,number]>;
      if(fixed){
        let retained=0;
        for(let i=0;i<W.length;i++){
          const x=W[i][0]/D,y=W[i][1]/D,z=W[i][2]/D;
          const p=rests[i];
          p[0]=x*P[3*a]+y*P[3*b]+z*P[3*c];
          p[1]=x*P[3*a+1]+y*P[3*b+1]+z*P[3*c+1];
          p[2]=x*P[3*a+2]+y*P[3*b+2]+z*P[3*c+2];
          const u=uncutAt(p[0],p[1],p[2]);
          us[i]=u;
          if(u>0)retained++;
        }
        if(retained===W.length)return {box,near:true,ops:null};
        if(!retained)return {box,near:true,ops:cutAway};
        // Only a split face needs keys and names.
        names.length=0;
        names.push('v'+a,'v'+b,'v'+c);
        for(const [i,j] of fixed.parents)names.push(names[i]<names[j]?'('+names[i]+','+names[j]+')':'('+names[j]+','+names[i]+')');
        for(let i=0;i<W.length;i++)keys[i]=keyOf(W[i]);
        level=fixed.level;
      }else{
        const index=new Map<number,number>();
        const sub = (w: number[], name: string) => {
          const key = keyOf(w);
          let id = index.get(key);
          if (id === undefined) {
            const rest = restOf(w);
            id = W.length; W.push(w); keys.push(key); names.push(name); rests.push(rest); us[id]=uncutAt(rest[0], rest[1], rest[2]); index.set(key, id);
          }
          return id;
        };
        level = [[sub([D, 0, 0], 'v' + a), sub([0, D, 0], 'v' + b), sub([0, 0, D], 'v' + c)]];
        for (let l = 0, span = D; l < PIAL_CLIP_LEVELS; l++, span /= 2) {
          const next: typeof level = [];
          const mid = (p: number, q: number) => sub([0, 1, 2].map(k => (W[p][k] + W[q][k]) / 2),
            names[p] < names[q] ? '(' + names[p] + ',' + names[q] + ')' : '(' + names[q] + ',' + names[p] + ')');
          for (const [p, q, r] of level) {
            const pq = mid(p, q), qr = mid(q, r), rp = mid(r, p);
            next.push([p, pq, rp], [pq, q, qr], [rp, qr, r], [pq, qr, rp]);
          }
          level = next;
        }
        if (level.every(tri => tri.every(t => us[t] > 0))) return {box, near: true, ops: null};
      }
      // The face's vertices in the order the patch first refers to them (kind 0 a sub-vertex with its key, kind 1 a
      // crossing with its two keys) and its triangles over them.
      const kind: number[] = [], k1: number[] = [], k2: number[] = [], bary: number[] = [], tris: number[] = [];
      const localOf = new Map<number, number>();
      const subRef = (t: number) => {
        let v = localOf.get(t);
        if (v === undefined) { v = kind.length; localOf.set(t, v); kind.push(0); k1.push(keys[t]); k2.push(0); bary.push(W[t][0] / D, W[t][1] / D, W[t][2] / D); }
        return v;
      };
      const crossingRef = (kept: number, gone: number) => {
        const pair = 1024 * (1 + Math.min(kept, gone)) + Math.max(kept, gone);
        let v = localOf.get(-pair);
        if (v !== undefined) return v;
        // Bisection of the piecewise-linear uncut along the straight rest segment (canonical direction).
        const [first, second] = names[kept] < names[gone] ? [kept, gone] : [gone, kept];
        const A = rests[first], B = rests[second], firstKept = us[first] > 0;
        let lo = 0, hi = 1;
        for (let it = 0; it < 24; it++) {
          const t = (lo + hi) / 2;
          const u = uncutAt(A[0] + t * (B[0] - A[0]), A[1] + t * (B[1] - A[1]), A[2] + t * (B[2] - A[2]));
          if ((u > 0) === firstKept) lo = t; else hi = t;
        }
        const t = (lo + hi) / 2;
        v = kind.length; localOf.set(-pair, v);
        kind.push(1); k1.push(Math.min(keys[first], keys[second])); k2.push(Math.max(keys[first], keys[second]));
        for (let k = 0; k < 3; k++) bary.push(W[first][k] / D + t * (W[second][k] / D - W[first][k] / D));
        return v;
      };
      for (const tri of level) {
        const a=us[tri[0]]>0,b=us[tri[1]]>0,c=us[tri[2]]>0;
        const kept=Number(a)+Number(b)+Number(c);
        if (kept === 3) { tris.push(subRef(tri[0]), subRef(tri[1]), subRef(tri[2])); continue; }
        if (!kept) continue;
        // Rotate to the one unlike corner, retaining winding.
        const r=a===b?2:b===c?0:1;
        const p=tri[r],q=tri[(r+1)%3],t=tri[(r+2)%3];
        if (kept===1) { const vp = subRef(p), pq = crossingRef(p, q), pt = crossingRef(p, t); tris.push(vp, pq, pt); }
        else { const pq = crossingRef(q, p), pt = crossingRef(t, p), vq = subRef(q), vt = subRef(t); tris.push(pq, vq, vt, pq, vt, pt); }
      }
      return {box, near: true, ops: {kind: Uint8Array.from(kind), k1: Float64Array.from(k1), k2: Float64Array.from(k2), bary: Float64Array.from(bary), tris: Uint8Array.from(tris)}};
    };
    // Join the faces in ascending order. A crossing belongs to the first face that emits it; a sub-vertex to the first
    // face whose cut reached it (the lowest near face holding its point: the face itself, an edge's faces or a vertex's
    // ring), with barycentrics on that face.
    const subVertexOf = new Map<number, number>(), crossingOf = new Map<number, Map<number, number>>();
    const nearFaces = new Set<number>(), ring = pialRing(input.pial), creatorBary = [0, 0, 0];
    const creator = (key: number, f: number) => {
      creatorBary[0] = creatorBary[1] = creatorBary[2] = 0;
      if (key >= faceBase) return -1;
      let p: number, q = -1, wq = 0;
      if (key < NV) p = key;
      else { const e = key - edgeBase, pq = Math.floor(e / (D - 1)); wq = e - pq * (D - 1) + 1; p = Math.floor(pq / NV); q = pq - p * NV; }
      let best = f;
      for (let r = ring.start[p]; r < ring.start[p + 1]; r++) {
        const g = ring.faces[r];
        if (g >= best || !nearFaces.has(g)) continue;
        if (q >= 0 && T[3 * g] !== q && T[3 * g + 1] !== q && T[3 * g + 2] !== q) continue;
        best = g;
      }
      if (best === f) return -1;
      for (let k = 0; k < 3; k++) creatorBary[k] = T[3 * best + k] === p ? (D - wq) / D : T[3 * best + k] === q ? wq / D : 0;
      return best;
    };
    let global=new Int32Array(0);
    const clipFace = (f: number) => {
      let entry = cache?.faces.get(f);
      if (!entry || touched(entry.box)) { entry = clipEntry(f); cache?.faces.set(f, entry); if (cache) reuse.faces[1]++; } else reuse.faces[0]++;
      if (entry.near) nearFaces.add(f);
      const ops = entry.ops;
      if (!ops) return;
      hidden.push(f);
      if(!ops.kind.length)return;
      if(global.length<ops.kind.length)global=new Int32Array(ops.kind.length);
      for (let o = 0; o < ops.kind.length; o++) {
        let v: number | undefined;
        if (ops.kind[o] === 0) {
          v = subVertexOf.get(ops.k1[o]);
          if (v === undefined) {
            v = patchFace.length;
            const g = creator(ops.k1[o], f);
            if (g < 0) { patchFace.push(f); patchBary.push(ops.bary[3 * o], ops.bary[3 * o + 1], ops.bary[3 * o + 2]); }
            else { patchFace.push(g); patchBary.push(creatorBary[0], creatorBary[1], creatorBary[2]); }
            patchCrossing.push(false); subVertexOf.set(ops.k1[o], v);
          }
        } else {
          let row = crossingOf.get(ops.k1[o]);
          if (!row) { row = new Map(); crossingOf.set(ops.k1[o], row); }
          v = row.get(ops.k2[o]);
          if (v === undefined) { v = patchFace.length; patchFace.push(f); patchBary.push(ops.bary[3 * o], ops.bary[3 * o + 1], ops.bary[3 * o + 2]); patchCrossing.push(true); row.set(ops.k2[o], v); }
        }
        global[o] = v;
      }
      for (let k = 0; k < ops.tris.length; k++) patchTris.push(global[ops.tris[k]]);
      while (patchSourceFaces.length < patchTris.length / 3) patchSourceFaces.push(f);
    };
    const triangles = T.length / 3;
    if (L.pialInBox) for (let k = 0; k < L.pialInBox.faces.length; k++) clipFace(L.pialInBox.faces[k]);
    else if (inBox) for (let f = 0; f < triangles; f++) { const a = T[3 * f], b = T[3 * f + 1], c = T[3 * f + 2]; if (inBox[a] || inBox[b] || inBox[c]) clipFace(f); }
    // Loops of the clipped edge: patch boundary edges between two crossings, directed as in the patch.
    piaLoops.push(...directedLoops(patchTris, v => patchCrossing[v]));
    if (cache) cache.consumed = true;
  }
  const t3 = clock();
  yield* pause();

  // (c) The weld: zipper corresponding pial and wall boundary loops (restriction crossings).
  const wallLoops = directedLoops(wallTris, v => VS[v] === 0);
  const extraFace: number[] = [], extraBary: number[] = [];
  let rimVertices = 0, rimFallbacks = 0, rimEstimatedNormals = 0;
  const weldReport: Array<{pial: number; radius: number; wall: number; centreDistance: number; centre: number[]; flipped?: boolean}> = [];
  const firstExtra = VS.length;
  const wallVertex = input.nativeFront && !input.sourceShell && input.pial ? new Int32Array(patchFace.length).fill(-1) : undefined;
  let weldTriangles = 0, welded = 0;
  const maxBridge = .5 / spacingMm, maxBridge2 = maxBridge ** 2;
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
    // Half-voxel buckets keyed by their integer coordinates (offset to non-negative, 2^12 per axis).
    const bucket = new Map<number, number[]>(), loopOf = new Map<number, number>();
    const bucketKey = (bx: number, by: number, bz: number) => ((bx + 2048) * 4096 + (by + 2048)) * 4096 + (bz + 2048);
    const cellKey = (x: number, y: number, z: number) => bucketKey(Math.floor(x * 2), Math.floor(y * 2), Math.floor(z * 2));
    wallLoops.forEach((loop, i) => { for (const v of loop) {
      loopOf.set(v, i);
      const k = cellKey(VP[3 * v], VP[3 * v + 1], VP[3 * v + 2]);
      (bucket.get(k) ?? bucket.set(k, []).get(k)!).push(v);
    } });
    const nearestWall = (p: number[]) => {
      let best = -1, distance = Infinity;
      const bx = Math.floor(p[0] * 2), by = Math.floor(p[1] * 2), bz = Math.floor(p[2] * 2);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
        for (const v of bucket.get(bucketKey(bx + dx, by + dy, bz + dz)) ?? NO_VERTEX) {
          const d = (VP[3 * v] - p[0]) ** 2 + (VP[3 * v + 1] - p[1]) ** 2 + (VP[3 * v + 2] - p[2]) ** 2;
          if (d < distance) { distance = d; best = v; }
        }
      return {vertex: best, distance: Math.sqrt(distance)};
    };
    // Measure the entire clipped edge before matching. Even an unmatched loop
    // has a sheet rim. Its missing distances must not disappear from the count.
    const rimGradient = (p: number[]) => {
      const local = lattice.local(p, [0,0,0]), [x,y,z] = local.map(Math.floor);
      const fraction = [local[0]-x,local[1]-y,local[2]-z], nn = [0,0,0];
      let node = lattice.index(x,y,z);
      let missing = 0;
      for (const a of [0,1,2].sort((a,b)=>fraction[b]-fraction[a])) {
        nn[a] = uncut[node]-uncut[node+step[a]];
        if (!L.sampled?.[node] || !L.sampled[node+step[a]]) missing |= 1 << a;
        node += step[a];
      }
      rimVertices++;
      if (missing) {
        // Keep the original coverage count. An absent corner can be a
        // saturated block or a mask-only opening. Differencing against
        // its default +127 gives a false steep facet. For shading only,
        // use the closest parallel signed differences across this cube
        // and its one-sample halo. Do not fill the distance or change
        // the clipped edge, and require real support on every axis.
        rimFallbacks++;
        const estimate = nn.slice(), nearest = nn.map((_,a) => missing & (1 << a) ? Infinity : 0);
        if (L.sampled) for (let i = Math.max(0,x-1); i <= Math.min(x+2,lattice.size[0]-1); i++)
          for (let j = Math.max(0,y-1); j <= Math.min(y+2,sy-1); j++)
            for (let k = Math.max(0,z-1); k <= Math.min(z+2,sz-1); k++) {
              const v = lattice.index(i,j,k);
              if (!L.sampled[v]) continue;
              const q = [i,j,k], d = [i-local[0],j-local[1],k-local[2]];
              for (let a = 0; a < 3; a++) {
                if (q[a]+1 >= lattice.size[a] || !L.sampled[v+step[a]]) continue;
                const r2 = d[0]**2+d[1]**2+d[2]**2+d[a]+.25;
                if (r2 < nearest[a]) {
                  nearest[a] = r2;
                  estimate[a] = uncut[v]-uncut[v+step[a]];
                }
              }
            }
        if (nearest.every(r => r <= 4) && Math.hypot(...estimate) > 0) {
          rimEstimatedNormals++;
          return estimate;
        }
      }
      return nn;
    };
    // Copies move with the sheet. Native fronts keep the gradient of the cut.
    const copyLoop = (loop: number[], rim: number[][], gradients?: number[][]) => {
      for (let i = 0; i < loop.length; i++) {
        const v = loop[i], f = patchFace[v], w = [patchBary[3 * v], patchBary[3 * v + 1], patchBary[3 * v + 2]];
        const nn = gradients?.[i] ?? [0, 0, 0];
        if (!gradients) for (let k = 0; k < 3; k++) { const i = T[3 * f + k]; for (let a = 0; a < 3; a++) nn[a] += w[k] * PN[3 * i + a]; }
        const l = Math.hypot(nn[0], nn[1], nn[2]) || 1;
        VN.push(-1, -1, -1, -1); VW.push(0, 0, 0, 0); VP.push(...rim[i]); VS.push(0); VNor.push(nn[0] / l, nn[1] / l, nn[2] / l);
        if (wallVertex) wallVertex[v] = VS.length - 1;
        extraFace.push(f); extraBary.push(...w);
      }
    };
    const used = new Set<number>();
    let spans:ReturnType<typeof spanIndex>|undefined;
    const ordered = [...piaLoops].sort((a, b) => b.length - a.length);
    for (const loop of ordered) {
      if (loop.length < 3) continue;
      const c = centroid(loop, patchPoint);
      const gradients: number[][] | undefined = input.nativeFront ? [] : undefined;
      const votes = new Map<number, {count: number; distance: number}>();
      const p = [0, 0, 0];
      let radius = 0;
      for (const v of loop) {
        patchPoint(v, p);
        gradients?.push(rimGradient(p));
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
      if (best < 0 || bestVote.count < loop.length / 2 || meanDistance > maxBridge) continue;
      // The strip walks the pial loop forward and the wall loop backward (both are boundaries of one oriented surface).
      const ring = [...wallLoops[best]].reverse();
      const ap = area(loop, patchPoint), aw = area(ring, wallPoint);
      if (ap[0] * aw[0] + ap[1] * aw[1] + ap[2] * aw[2] < 0) {
        if (!input.sourceShell && !input.nativeFront) continue;
        // A reflected source affine or the inner table can reverse the
        // sheet winding. Traverse its copy in the direction of the cut.
        loop.reverse();
        gradients?.reverse();
        if (input.nativeFront) weldReport[weldReport.length - 1].flipped = true;
      }
      const rim = loop.map(v => patchPoint(v, [0, 0, 0]));
      const d2 = (p: number[], v: number) => (p[0] - VP[3 * v]) ** 2 + (p[1] - VP[3 * v + 1]) ** 2 + (p[2] - VP[3 * v + 2]) ** 2;
      const walks=input.walks;
      const cached=walks?.previous.find(w=>w.rim.length===rim.length && w.wall.length===ring.length &&
        rim.every((p,i)=>p.every((x,a)=>x===w.rim[i][a])) &&
        ring.every((v,i)=>w.wall[i].every((x,a)=>x===VP[3*v+a])));
      if(cached&&walks){
        // Refresh lighting and barycentrics even when the strip is unchanged.
        const offset=VS.length;
        copyLoop(loop,rim,gradients);
        for(const v of cached.strip)wallTris.push(v<0?offset-1-v:ring[v]);
        weldTriangles+=cached.strip.length/3;
        walks.next.push(cached);walks.hits++;
        used.add(best);welded++;
        continue;
      }
      let start = 0, near = Infinity;
      ring.forEach((v, i) => { const d = d2(rim[0], v); if (d < near) { near = d; start = i; } });
      const m = loop.length, k = ring.length, firstCopy = VS.length, strip: number[] = [];
      let i = 0, j = 0, greedy = 0, reused = 0;
      while (i < m || j < k) {
        const pi = i % m, pn = (i + 1) % m, wj = ring[(start + j) % k], wn = ring[(start + j + 1) % k];
        if(i<m&&j<k&&walks?.previous.length){
          // Each span is pinned to its entry and exit bridges. Match both
          // candidates too: after a local edit the nearer one may switch.
          spans??=spanIndex(walks.previous);
          const hit=spans.get(bridgeKey(rim[pi],VP,3*wj));
          if(hit){
            const {walk,at}=hit;
            let t=at;
            while(t<walk.greedy&&i<m&&j<k){
              const a=-1-walk.strip[t],b=walk.strip[t+1];
              const w=ring[(start+j)%k],next=ring[(start+j+1)%k];
              if(!samePoint(walk.rim[a],rim[i])||!samePoint(walk.wall[b],VP,3*w)||
                 !samePoint(walk.rim[(a+1)%walk.rim.length],rim[(i+1)%m])||
                 !samePoint(walk.wall[(b+1)%walk.wall.length],VP,3*next))break;
              if(walk.strip[t+2]<0){strip.push(firstCopy+i,w,firstCopy+(i+1)%m);i++;}
              else{strip.push(firstCopy+i,w,next);j++;}
              t+=3;
            }
            if(t>at){reused+=(t-at)/3;greedy=strip.length;continue;}
          }
        }
        if(i<m&&j<k)greedy=strip.length+3;
        // A split or merged rim can win the vote along only part of its edge; test every bridge before emitting
        // any triangles. An incomplete strip or a fan over the pial opening would add unsupported wall.
        if (d2(rim[pi], wj) > maxBridge2) break;
        const advanceP = j >= k || (i < m && d2(rim[pn], wj) <= d2(rim[pi], wn));
        if (advanceP) { strip.push(firstCopy + pi, wj, firstCopy + pn); i++; }
        else { strip.push(firstCopy + pi, wj, wn); j++; }
      }
      if (i < m || j < k) {
        if (!input.nativeFront) continue;
        // Greedy nearest steps can jump to the far side of an indentation
        // and then hit the bridge limit. Retry both walks as a pair.
        const path = boundedRimWalk(m, k, (a,b) => d2(rim[a],ring[(start+b)%k]), maxBridge2);
        if (!path) continue;
        strip.length = 0;
        greedy = reused = 0;
        i = j = 0;
        for (const advanceP of path) {
          const p = firstCopy + i % m, w = ring[(start + j) % k];
          if (advanceP) strip.push(p, w, firstCopy + (++i) % m);
          else strip.push(p, w, ring[(start + ++j) % k]);
        }
      }
      if(walks){
        const ids=new Map(ring.map((v,i)=>[v,i]));
        walks.steps=(walks.steps??0)+reused;
        walks.next.push({rim,greedy,wall:ring.map(v=>[VP[3*v],VP[3*v+1],VP[3*v+2]]),
          strip:strip.map(v=>v>=firstCopy?firstCopy-1-v:ids.get(v)!)});
      }
      copyLoop(loop, rim, gradients);
      for (const v of strip) wallTris.push(v);
      weldTriangles += strip.length / 3;
      used.add(best);
      welded++;
    }
  }
  const t4 = clock();
  yield* pause();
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
  for (let v = 0; v < vertexCount; v++) {
    if (input.sourceShell) {
      // Pick the retained side, including when the registered sheet lies outside
      // the label. The strip's copies have no lattice nodes of their own.
      owners[v] = -1;
      for (let k = 0; k < 4; k++) {
        const i = VN[4 * v + k];
        if (i >= 0 && uncut[i] > 0 && nodeOwner[i] >= 0) { owners[v] = nodeOwner[i]; break; }
      }
    } else owners[v] = (Math.floor(VP[3 * v] + .5) * ny + Math.floor(VP[3 * v + 1] + .5)) * nz + Math.floor(VP[3 * v + 2] + .5);
  }
  const latticeOrigin = [0, 1, 2].map(a => lattice.coordinate(0, a)) as [number, number, number];
  const t5 = clock();
  return {...(input.nativeFront ? {nativeFront:true} : {}), positions: Float32Array.from(VP), normals: Float32Array.from(VNor), owners, vertexNodes, vertexWeights, pialFace, pialBary,
    wall: Uint32Array.from(wallTris), nodes: {positions: nodePositions, owners: nodeOwners},
    ...(L.carriers?{labelSamplesPerAxis:n,labelRestPositions:Float64Array.from(VP),skin:Uint32Array.from(labelSkin),skinOwners:Int32Array.from(skinOwners),
      wallOwners:Int32Array.from(wallOwners)}:{}),
    patch: {...(wallVertex ? {wallVertex} : {}), face: Int32Array.from(patchFace), bary: Float32Array.from(patchBary), triangles: Uint32Array.from(patchTris), sourceFaces: Uint32Array.from(patchSourceFaces)},
    hidden: Uint32Array.from(hidden), weldReport, carved: {values: carved, size: [sx, sy, sz], origin: latticeOrigin, step: 1 / n},
    stats: {rows: rows.length, shellCells, latticePoints: points, vertices: vertexCount, wallTriangles: wallTris.length / 3,
      patchTriangles: patchTris.length / 3, hiddenTriangles: hidden.length, weldTriangles, pialLoops: piaLoops.length, wallLoops: wallLoops.length,
      ...(input.nativeFront ? {rimVertices, rimFallbacks, rimEstimatedNormals} : {}),
      weldedLoops: welded, cappedLoops: 0, capTriangles: 0, flippedLoops: weldReport.filter(w=>w.flipped).length, depthQueries, carvedSamples,
      piaVsField: {n: piaGap.length, p50: percentile(piaGap, .5), p95: percentile(piaGap, .95), max: piaGap.length ? Math.max(...piaGap) : null},
      ms: {lattice: t1 - t0, wall: t2 - t1, pia: t3 - t2, weld: t4 - t3, total: t5 - t0, march: tMarch - t1, compact: t5 - t4},
      ...(wc||block ? {reuse} : {})}};
}

/** Closed loops of the boundary edges whose both endpoints pass `on`, directed as in their triangles. */
export function directedLoops(triangles: ArrayLike<number>, on: (v: number) => boolean) {
  // A boundary edge occurs exactly once. Keep its first directed
  // offset, or -1 after a repeat. Map iteration preserves face order.
  const edges = new Map<number, number>();
  const add = (a:number,b:number,offset:number) => {
    const key = a < b ? a * 4294967296 + b : b * 4294967296 + a;
    edges.set(key, edges.has(key) ? -1 : offset);
  };
  for (let t = 0; t < triangles.length; t += 3) {
    const a=triangles[t],b=triangles[t+1],c=triangles[t+2];
    const p=on(a),q=on(b),r=on(c);
    if(p&&q)add(a,b,t);
    if(q&&r)add(b,c,t+1);
    if(r&&p)add(c,a,t+2);
  }
  const next = new Map<number, number>();
  for(const i of edges.values())if(i>=0){
    const a=triangles[i];
    if(!next.has(a))next.set(a,triangles[i%3===2?i-2:i+1]);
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

/** The normalised Gaussian taps of `blur` (the same arithmetic, so a partial pass gives the same bytes). */
function blurKernel(sigma: number) {
  const radius = Math.ceil(3 * sigma), kernel: number[] = [];
  let sum = 0;
  for (let i = -radius; i <= radius; i++) { const w = Math.exp(-(i * i) / (2 * sigma * sigma)); kernel.push(w); sum += w; }
  for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
  return {kernel, radius};
}
export function blur(values: Float32Array, size: readonly number[], sigma: number) {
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

// A local marker on a verified Reset baseline. Never serialized or used
// to select geometry. It permits reuse of the worker's immutable index.
export const nativeResetBands=new WeakSet<MaterialBoundaryView>();
/** Only the checked native stream decoder supplies these deltas. Keep the
 * complete immutable row view available to replay, recovery and audits. */
export const nativeBandEdits=new WeakMap<MaterialBoundaryView,{base:string;rows:number;set:MaterialBoundaryRow[];drop:number[]}>();
export const hasBandRows=(field?:MaterialBoundaryView|null)=>!!field&&(nativeBandEdits.get(field)?.rows??field.rows.length)>0;

// Native episode packets own immutable rows. Validate the unedited
// start once per packet, even when the pose arrives 40 times a second.
const validatedNativeRows=new WeakMap<MaterialBoundaryView,MaterialBoundaryRow[]>();
/** Decode and check a view field; null when it is absent or not a known law. */
export function materialBoundaryOf(view: unknown): MaterialBoundaryView | null {
  const field = (view as {materialBoundaryV1?: MaterialBoundaryView} | null)?.materialBoundaryV1;
  if (!field || !isMaterialBoundaryLaw(field.materialBoundary) || field.wordBits !== 32 || (!nativeBandEdits.has(field)&&!Array.isArray(field.rows))) return null;
  const labelNet=field.schema===LABEL_VIEW_SCHEMA;
  if(labelNet){
    if(field.materialBoundary!==POLYTOPE_LAW||field.labelBoundary?.law!=='label-net-v1'||
      !field.rows.every(row=>Array.isArray(row)&&row.length===6&&labelBoundaryRow(row)))return null;
  }else if(field.labelBoundary||field.schema!==MATERIAL_BOUNDARY_VIEW_SCHEMAS[field.materialBoundary]||
    (!nativeBandEdits.has(field)&&validatedNativeRows.get(field)!==field.rows&&field.rows.some(labelBoundaryRow)))return null;
  if(!labelNet&&field.nativeCutFront&&!nativeBandEdits.has(field)&&(view as {nativeWorldV1?:unknown}).nativeWorldV1)
    validatedNativeRows.set(field,field.rows);
  return field;
}
