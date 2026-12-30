/** The cuts of the native head in pieces of 8 x 8 cells across the outward axis, so that an edit costs the pieces it
 * changes and not the whole cut. The fields of a cut stay on one lattice and an edit works out its own columns again
 * (`HeadField`). The wall below the skin is marched tile by tile. The rim, where the wall is joined to the registered
 * sheet, runs round closed loops: it stays one build per cut, held by the crossing, face and walk caches, and is shared
 * out among the tiles afterwards. `NativeHeadCuts` builds the same surface whole (`native-head-whole`). */
import {bandSurface, labelBoundaryRow, NativeCrossings, type BandBase, type BandLattice, type BandSurface, type MaterialBoundaryRow, type RimWalkCache} from './materialBoundarySurface.ts';
import {cutEndsAtFace} from './retainedBone.ts';
import {cutLayer, headAxis, HeadField, headKind, HeadRows, isMarrow, outer, strataOf, wallMarrow, type HeadCut, type HeadSheet, type HeadSource, type Strata} from './nativeHeadBand.ts';
import {cutRegions, gapCell} from './nativeCutRegions.ts';
import {FacingWalls, type Facing} from './cutGap.ts';
import type {CutFaceKind} from './cutFaceBands.ts';

export const HEAD_TILE = 8;
/** Cells beside a tile whose bone samples go with it (`thinBone.ts`). */
const BESIDE = 4;
const RIM_REACH = 5; // samples: a cube at a sheet, the gradient of its corners and one to spare
const REACH = 4;   // cells between two cuts that are built apart, as in the whole build
type Patch = HeadCut['patches'][number];
interface Part {positions: Float32Array; normals: Float32Array; owners: Int32Array; wall: Uint32Array; depth: Float32Array; total: Float32Array; patches: Patch[]; hash: string}
interface Tile {deep?: Part; rim?: Part; rimCubes: Int32Array}
const columnKey = (a: number, b: number) => a*65536+b, columnOf = (key: number): [number, number] => [Math.floor(key/65536), key%65536];
const NONE = new Int32Array(0);

/** The sum over triangles of a mix of their corners in order, whatever the order of the triangles and their first corner. */
function meshHash(words: Int32Array[], width: number[], count: number, triangles: ArrayLike<number>, also: number[] = []) {
  const at = new Int32Array(count);
  for (let v=0;v<count;v++) {
    let h = 17;
    words.forEach((a,i) => { for (let k=0;k<width[i];k++) h = Math.imul(h^a[width[i]*v+k],0x9e3779b1)+(h>>>15)|0; });
    at[v] = h;
  }
  let a = 0, b = 0;
  const add = (p: number, q: number) => { const h = Math.imul(p^0x85ebca6b,0xc2b2ae35)^Math.imul(q+0x27d4eb2f,0x165667b1); a = a+h|0; b = b+Math.imul(h^(h>>>13),0x5bd1e995)|0; };
  for (let t=0;t<triangles.length;t+=3) for (let k=0;k<3;k++) add(at[triangles[t+k]],at[triangles[t+(k+1)%3]]);
  for (const x of also) add(x,~x);
  return `${count},${triangles.length},${also.length},${a},${b}`;
}
const bits = (a: Float32Array | Int32Array) => new Int32Array(a.buffer,a.byteOffset,a.length);

class TiledCut {
  columns = new Set<number>();
  readonly tiles = new Map<number, Tile>();
  field?: HeadField;
  private span = [0, 0];
  private readonly filled = new Set<number>();
  private crossings = new NativeCrossings();
  private readonly plain = new NativeCrossings();
  private faces: NonNullable<BandLattice['pialClip']>['faces'] = new Map();
  private walks: RimWalkCache = {previous: [], next: [], hits: 0};
  private begun = false;
  /** Changes since the rim was last built, and whether one of them came near a registered sheet. */
  private pending: Int32Array[] = [];
  private atSheet = true;
  rims = {rims: 0, welded: 0, rimVertices: 0, rimFallbacks: 0};
  private readonly owner: TiledHeadCuts;
  readonly kind: CutFaceKind;
  private readonly labels: ReadonlySet<number>;
  private readonly rows: HeadRows;
  constructor(owner: TiledHeadCuts, kind: CutFaceKind, labels: ReadonlySet<number>, rows: HeadRows) { this.owner = owner; this.kind = kind; this.labels = labels; this.rows = rows; }

  /** Take the region's present columns and the columns among them whose rows changed; answers with the tiles that are drawn differently. */
  update(columns: Set<number>, changed: Set<number>, lo: readonly number[], hi: readonly number[]): Set<number> {
    const {base, source, quantum, gapRows} = this.owner, {n, spacingMm} = base, z = headAxis(base.outward), axes = [(z+1)%3,(z+2)%3], sign = Math.sign(base.outward[z]) || 1;
    const work = new Set<number>();   // columns of cells to work out again, with the ring that the wall's cubes read
    for (const c of changed) if (columns.has(c) || this.columns.has(c)) work.add(c);
    for (const c of columns) if (!this.columns.has(c)) work.add(c);
    for (const c of this.columns) if (!columns.has(c)) work.add(c);
    this.columns = columns;
    const {spent} = this.owner, begun = performance.now();
    const margin = Math.ceil(5/spacingMm), span = [Math.floor((lo[z]-margin)/8)*8, Math.floor((hi[z]+margin)/8)*8+8];
    const need = axes.map(a => [lo[a]-REACH, hi[a]+REACH+1]), old = this.field;
    const within = old && need.every(([a,b],i) => a>=old.low[axes[i]] && b<=old.low[axes[i]]+old.lattice.size[axes[i]]/n);
    const dirty = new Set<number>(), edits: Int32Array[] = [];
    let moved = false;
    if (!old || !within || span[0]!==this.span[0] || span[1]!==this.span[1]) {
      const low = [0,0,0], cells = [0,0,0];
      low[z] = span[0]; cells[z] = span[1]-span[0];
      need.forEach(([a,b],i) => {
        const at = axes[i], from = old?.low[at], to = old && from!+old.lattice.size[at]/n;
        // A cut that grows goes on growing: leave room on that side, so that the lattice is laid out again only now and then.
        let p = Math.floor(a/8)*8, q = Math.ceil(b/8)*8;
        if (old) { p = a<from! ? p-16 : from!; q = b>to! ? q+16 : to!; }
        low[at] = p; cells[at] = q-p;
      });
      const same = old && this.span[0]===span[0] && this.span[1]===span[1];
      this.span = span;
      const field = this.field = new HeadField(base,source,this.kind,this.labels,quantum,gapRows,low,cells,sign*(span[0]+span[1]-1)/2,true);
      const refill = same ? work : new Set(this.columns);
      if (!same) { for (const c of work) refill.add(c); this.filled.clear(); }
      else for (const c of this.filled) this.copy(old!,field,c);
      this.fill(refill,same ? undefined : old,dirty,undefined);
      this.crossings = new NativeCrossings(); this.faces = new Map(); this.begun = false; this.pending = []; this.atSheet = true;
      moved = true; spent.relaid++;
    } else this.fill(work,old,dirty,edits);
    const filled = performance.now(), out = new Set<number>();
    this.pending.push(...edits);
    spent.fields += filled-begun;
    if (moved) for (const [key,tile] of this.tiles) if (!dirty.has(key)) tile.rimCubes = this.cubes(key)[1];
    if (!dirty.size) return out;
    let same = true;
    for (const key of dirty) {
      const [deep, rimCubes] = this.cubes(key), held = this.tiles.get(key), was = held?.rimCubes ?? NONE, part = deep.length ? this.deep(deep) : undefined;
      if (held?.deep?.hash!==part?.hash) out.add(key);
      same &&= was.length===rimCubes.length && was.every((c,i) => c===rimCubes[i]);
      this.tiles.set(key,{deep: held?.deep?.hash===part?.hash ? held?.deep : part, rim: held?.rim, rimCubes});
    }
    if (this.begun && same && !this.atSheet) {
      // A cut that deepens under the skin leaves the rim as it is.
      for (const [key,tile] of this.tiles) if (!tile.deep && !tile.rim && !tile.rimCubes.length) this.tiles.delete(key);
      spent.wall += performance.now()-filled;
      return out;
    }
    const cubes = Int32Array.from([...this.tiles.values()].flatMap(t => Array.from(t.rimCubes))).sort();
    const walled = performance.now(), parts = this.rim(cubes,this.pending);
    this.pending = []; this.atSheet = false;
    spent.wall += walled-filled; spent.rim += performance.now()-walled;
    for (const [key,tile] of this.tiles) {
      const part = parts.get(key);
      if (tile.rim?.hash!==part?.hash) { tile.rim = part; out.add(key); }
      if (!tile.deep && !tile.rim && !tile.rimCubes.length) this.tiles.delete(key);
      parts.delete(key);
    }
    for (const [key,rim] of parts) { this.tiles.set(key,{rim,rimCubes: NONE}); out.add(key); }
    return out;
  }
  private copy(from: HeadField, to: HeadField, column: number) {
    const {n} = this.owner.base, [x,y,z] = to.axes, [a,b] = columnOf(column), nz = to.lattice.size[z], fy = from.lattice.size[y], ty = to.lattice.size[y];
    const i0 = (a-from.low[x])*n, j0 = (b-from.low[y])*n, i1 = (a-to.low[x])*n, j1 = (b-to.low[y])*n;
    for (let i=0;i<n;i++) for (let j=0;j<n;j++) {
      const p = (i0+i)*from.stride[x]+(j0+j)*from.stride[y], q = (i1+i)*to.stride[x]+(j1+j)*to.stride[y];
      for (let k=0;k<nz;k++) {
        const s = p+k*from.stride[z], t = q+k*to.stride[z];
        to.uncut[t] = from.uncut[s]; to.pia[t] = from.pia[s]; to.nodeOwner[t] = from.nodeOwner[s]; to.sampled[t] = from.sampled[s];
      }
      const ij = (i0+i)*fy+j0+j, kl = (i1+i)*ty+j1+j;
      to.removed[kl] = from.removed[ij]; to.roof[kl] = from.roof[ij];
      if (to.floor) to.floor[kl] = from.floor![ij];
    }
  }
  /** Work columns of cells out again. The tiles whose cubes read a sample that changed (against `before`, or against the lattice as it was) become dirty. */
  private fill(columns: Set<number>, before: HeadField | undefined, dirty: Set<number>, edits: Int32Array[] | undefined) {
    const field = this.field!, {n, shape} = this.owner.base, [x,y,z] = field.axes, nz = field.lattice.size[z], ny = field.lattice.size[y];
    const todo = new Set(columns), {uncut, pia, sampled, stride, removed} = field;
    for (const c of columns) {
      const [a,b] = columnOf(c);
      for (let i=-1;i<2;i++) for (let j=-1;j<2;j++) {
        const d = columnKey(a+i,b+j);
        if (a+i>=0 && b+j>=0 && a+i<shape[x] && b+j<shape[y] && !this.filled.has(d)) todo.add(d);
      }
    }
    const oldUncut = new Float32Array(nz), oldPia = new Float32Array(nz), oldSampled = new Uint8Array(nz);
    for (const c of todo) {
      const [a,b] = columnOf(c), i0 = (a-field.low[x])*n, j0 = (b-field.low[y])*n;
      this.filled.add(c);
      const box = [Infinity,Infinity,Infinity,-1,-1,-1];
      for (let i=i0;i<i0+n;i++) for (let j=j0;j<j0+n;j++) {
        const at = i*stride[x]+j*stride[y];
        let gone = 0, from0 = 0, to0 = nz;
        if (before) {
          // The lattice may have been laid out anew: the column as it was, on its own one (untouched beyond it).
          const bi = i+(field.low[x]-before.low[x])*n, bj = j+(field.low[y]-before.low[y])*n, shift = (field.low[z]-before.low[z])*n, bz = before.lattice.size[z];
          const inside = bi>=0 && bj>=0 && bi<before.lattice.size[x] && bj<before.lattice.size[y], from = bi*before.stride[x]+bj*before.stride[y];
          for (let k=0;k<nz;k++) {
            const q = from+(k+shift)*before.stride[z], on = inside && k+shift>=0 && k+shift<bz;
            oldUncut[k] = on ? before.uncut[q] : field.half; oldPia[k] = on ? before.pia[q] : -1; oldSampled[k] = on ? before.sampled[q] : 0;
          }
          // A lattice that reaches deeper than the one before holds nothing new where nothing is taken.
          if (inside) { from0 = Math.max(0,-shift); to0 = Math.min(nz,bz-shift); }
          gone = inside ? before.removed[bi*before.lattice.size[y]+bj] : 0;
        } else oldUncut.fill(field.half), oldPia.fill(-1), oldSampled.fill(0);
        field.column(i,j,this.rows);
        let k0 = nz, k1 = -1;
        for (let k=0;k<nz;k++) {
          const q = at+k*stride[z];
          if (uncut[q]!==oldUncut[k] || k>=from0 && k<to0 && (pia[q]!==oldPia[k] || sampled[q]!==oldSampled[k])) { if (k<k0) k0 = k; k1 = k; }
        }
        if (k1<0 && removed[i*ny+j]===gone) continue;
        for (const u of [i-3,i+2]) for (const v of [j-3,j+2])
          dirty.add(columnKey(Math.floor((u/n+field.low[x])/HEAD_TILE)+1,Math.floor((v/n+field.low[y])/HEAD_TILE)+1));
        if (k1<0) continue;
        this.atSheet ||= this.near(i,j,k0,k1);
        const p = [0,0,0];
        p[x] = i; p[y] = j; p[z] = k0;
        for (let d=0;d<3;d++) { box[d] = Math.min(box[d],p[d]); }
        p[z] = k1;
        for (let d=0;d<3;d++) { box[d+3] = Math.max(box[d+3],p[d]); }
      }
      if (box[3]>=0) edits?.push(Int32Array.from(box));
    }
  }
  /** Whether samples k0 to k1 of a column are read by the wall at a registered sheet, or by the clip of the sheet itself. */
  private near(i: number, j: number, k0: number, k1: number) {
    const {roof, floor, both, height, lattice, axes: [x,y]} = this.field!, nx = lattice.size[x], ny = lattice.size[y], {n} = this.owner.base;
    if (this.kind==='dura') return true;
    const high = Math.max(height[k0],height[k1])+RIM_REACH/n, low = Math.min(height[k0],height[k1])-RIM_REACH/n;
    for (let a=Math.max(0,i-RIM_REACH);a<=Math.min(nx-1,i+RIM_REACH);a++) for (let b=Math.max(0,j-RIM_REACH);b<=Math.min(ny-1,j+RIM_REACH);b++)
      if (!(high<roof[a*ny+b]) || both && !(low>floor![a*ny+b])) return true;   // NaN: a column without this tissue
    return false;
  }
  /** The cubes of a tile that the wall crosses, below the sheets and at them. */
  private cubes(key: number): [Int32Array, Int32Array] {
    const field = this.field!, {n} = this.owner.base, [x,y,z] = field.axes, {uncut, pia, stride, roof, floor, height, lattice} = field;
    const [tx,ty] = columnOf(key), nx = lattice.size[x], ny = lattice.size[y], nz = lattice.size[z], side = HEAD_TILE*n, eps = .02;
    const i0 = ((tx-1)*HEAD_TILE-field.low[x])*n, j0 = ((ty-1)*HEAD_TILE-field.low[y])*n, deep: number[] = [], rim: number[] = [];
    for (let i=Math.max(0,i0);i<Math.min(nx-1,i0+side);i++) for (let j=Math.max(0,j0);j<Math.min(ny-1,j0+side);j++) {
      const a = i*stride[x]+j*stride[y], b = a+stride[x], c = a+stride[y], d = b+stride[y], ij = i*ny+j;
      const top = Math.min(roof[ij],roof[ij+1],roof[ij+ny],roof[ij+ny+1])-eps;   // NaN: a column without this tissue
      const under = floor ? Math.max(floor[ij],floor[ij+1],floor[ij+ny],floor[ij+ny+1])+eps : NaN;
      let previous = 0;
      for (let k=0,o=0;k<nz;k++,o+=stride[z]) {
        const face = (uncut[a+o]>0?1:0)|(uncut[b+o]>0?2:0)|(uncut[c+o]>0?4:0)|(uncut[d+o]>0?8:0)|(pia[a+o]>0||pia[b+o]>0||pia[c+o]>0||pia[d+o]>0?16:0);
        if (k && ((face|previous)&16) && ((face|previous)&15)!==0 && ((face&previous)&15)!==15) {
          const high = Math.max(height[k-1],height[k]), low = Math.min(height[k-1],height[k]);
          const atSheet = this.kind==='dura' || !(high<top) || field.both && !(low>under);
          (atSheet ? rim : deep).push(a+o-stride[z]);
        }
        previous = face;
      }
    }
    return [Int32Array.from(deep).sort(),Int32Array.from(rim).sort()];
  }
  private surface(cubes: Int32Array, crossings: NativeCrossings, edits: Int32Array[], more: Partial<BandLattice>, pial?: BandBase['pial'], walks?: RimWalkCache): BandSurface {
    const {base, quantum} = this.owner, {lattice, uncut, known, sampled, pia, nodeOwner, half} = this.field!, now = performance.now();
    return bandSurface({...base, rows: [], quantumMm: quantum, law: 'pia-clipped-v2', pial, sourceShell: true, nativeFront: true, walks},
      {lattice, cubes, nativeCrossings: crossings, nativeEdits: edits, directSamples: true, uncut, known, sampled, pia, nodeOwner, shade: uncut, half,
        carvedSamples: 0, material: new Uint8Array(0), carved: new Float32Array(0), rowOf: new Map(), shellCells: 0, depthQueries: 0, ...more}, now, now);
  }
  private finish({positions, normals, owners, wall}: Pick<BandSurface,'positions'|'normals'|'owners'|'wall'>, patches: Patch[]): Part {
    const {depth, total} = this.field!.depths(positions,this.owner.strata), count = owners.length;
    let hash = meshHash([bits(positions),bits(normals),owners,bits(depth),bits(total)],[3,3,1,1,1],count,wall);
    for (const {sheet, patch, hidden: gone} of patches)
      hash += `|${sheet},`+meshHash([patch.face,bits(patch.bary)],[1,3],patch.face.length,patch.triangles,Array.from(gone));
    return {positions, normals, owners, wall, depth, total, patches, hash};
  }
  private deep(cubes: Int32Array): Part | undefined {
    this.plain.forget();
    const s = this.surface(cubes,this.plain,[],{});
    return s.wall.length ? this.finish(s,[]) : undefined;
  }
  /** The wall at the registered sheets with its weld and the clipped source faces, shared out among the tiles. */
  private rim(cubes: Int32Array, edits: Int32Array[]): Map<number, Part> {
    const field = this.field!, [x,y] = field.axes, {top, bottom, pial} = field, out = new Map<number, Part>();
    if (!cubes.length) {
      this.rims = {rims: 0, welded: 0, rimVertices: 0, rimFallbacks: 0}; this.begun = false; this.faces.clear(); this.crossings.forget();
      return out;
    }
    let dirty: [number[], number[]] | null = null;
    if (this.begun) {
      dirty = [[Infinity,Infinity,Infinity],[-1,-1,-1]];
      for (const e of edits) for (let a=0;a<3;a++) { dirty[0][a] = Math.min(dirty[0][a],e[a]-2); dirty[1][a] = Math.max(dirty[1][a],e[a+3]+2); }
    }
    this.begun = true;
    const s = this.surface(cubes,this.crossings,edits,{pialClip: {faces: this.faces, dirty}},pial,this.walks);
    this.walks = {previous: this.walks.next, next: [], hits: 0};
    this.rims = {rims: s.stats.pialLoops, welded: s.stats.weldedLoops, rimVertices: s.stats.rimVertices??0, rimFallbacks: s.stats.rimFallbacks??0};
    const tile = (u: number, v: number) => columnKey(Math.floor((u+.5)/HEAD_TILE)+1,Math.floor((v+.5)/HEAD_TILE)+1);
    // Each triangle goes to the tile of its middle, each source face to the tile of its own.
    const walls = new Map<number, number[]>(), P = s.positions, W = s.wall;
    for (let t=0;t<W.length;t+=3) {
      const at = (a: number) => (P[3*W[t]+a]+P[3*W[t+1]+a]+P[3*W[t+2]+a])/3, key = tile(at(x),at(y));
      let list = walls.get(key);
      if (!list) walls.set(key,list = []);
      list.push(W[t],W[t+1],W[t+2]);
    }
    const Q = pial.positions, T = pial.triangles, tileOf = (f: number) => {
      const at = (a: number) => (Q[3*T[3*f]+a]+Q[3*T[3*f+1]+a]+Q[3*T[3*f+2]+a])/3;
      return tile(at(x),at(y));
    };
    const patches = new Map<number, Map<HeadSheet, {hidden: number[]; triangles: number[]; sourceFaces: number[]}>>();
    const second = top.faces.length, sheetOf = (f: number): HeadSheet => f<second ? outer[this.kind] : 'skullInner', named = (f: number) => f<second ? top.faces[f] : bottom!.faces[f-second];
    const patchOf = (f: number) => {
      const key = tileOf(f), sheet = sheetOf(f);
      let held = patches.get(key);
      if (!held) patches.set(key,held = new Map());
      let part = held.get(sheet);
      if (!part) held.set(sheet,part = {hidden: [], triangles: [], sourceFaces: []});
      return part;
    };
    for (const f of s.hidden) patchOf(f).hidden.push(named(f));
    s.patch.sourceFaces.forEach((f,t) => {
      const part = patchOf(f);
      part.sourceFaces.push(named(f));
      part.triangles.push(s.patch.triangles[3*t],s.patch.triangles[3*t+1],s.patch.triangles[3*t+2]);
    });
    const stamp = new Int32Array(P.length/3), local = new Int32Array(P.length/3);
    let turn = 0;
    for (const key of new Set([...walls.keys(),...patches.keys()])) {
      const list = walls.get(key) ?? [], vertices: number[] = [], wall = new Uint32Array(list.length);
      turn++;
      list.forEach((v,i) => {
        if (stamp[v]!==turn) { stamp[v] = turn; local[v] = vertices.length; vertices.push(v); }
        wall[i] = local[v];
      });
      const positions = new Float32Array(3*vertices.length), normals = new Float32Array(3*vertices.length), owners = new Int32Array(vertices.length);
      vertices.forEach((v,i) => { for (let a=0;a<3;a++) { positions[3*i+a] = P[3*v+a]; normals[3*i+a] = s.normals[3*v+a]; } owners[i] = s.owners[v]; });
      const own: Patch[] = [];
      for (const [sheet,{hidden, triangles, sourceFaces}] of patches.get(key) ?? []) {
        const face: number[] = [], bary: number[] = [], index = new Map<number, number>(), t = new Uint32Array(triangles.length);
        triangles.forEach((v,i) => {
          let q = index.get(v);
          if (q===undefined) { index.set(v,q = face.length); face.push(named(s.patch.face[v])); bary.push(s.patch.bary[3*v],s.patch.bary[3*v+1],s.patch.bary[3*v+2]); }
          t[i] = q;
        });
        own.push({sheet, hidden: Uint32Array.from(hidden), patch: {triangles: t, face: Int32Array.from(face), bary: Float32Array.from(bary), sourceFaces: Uint32Array.from(sourceFaces)}});
      }
      out.set(key,this.finish({positions, normals, owners, wall},own));
    }
    return out;
  }
}

/** The head's cuts by tile, with the interface of `NativeHeadCuts`. `facing` holds the pieces whose partners across the cut changed, also of pieces that are otherwise as before. */
export class TiledHeadCuts {
  readonly base: BandBase; readonly source: HeadSource; readonly quantum: number; readonly gapRows: boolean; readonly strata?: Strata;
  private readonly marrow: Set<number>;
  facing = new Map<string, Facing>();
  /** Where the last build spent its time (ms). */
  readonly spent = {fields: 0, wall: 0, rim: 0, facing: 0, relaid: 0};
  private readonly baseline: Set<number>;
  private readonly rows = new Map<number, MaterialBoundaryRow>();
  private readonly kinds: {kind: CutFaceKind; labels: Set<number>; rows: HeadRows; columns: Map<number, Map<number, MaterialBoundaryRow>>; changed: Set<number>; cuts: TiledCut[]; whole: Map<string, string>; faced: FacingWalls}[];
  constructor(base: BandBase, source: HeadSource, regions: {id: number; material: string; name: string}[], quantum: number, gapRows = false) {
    this.base = base; this.source = source; this.quantum = quantum; this.gapRows = gapRows;
    this.marrow = new Set(regions.filter(isMarrow).map(r=>r.id));
    this.strata = strataOf(regions); this.baseline = new Set(source.baseline);
    this.kinds = (['scalp','bone','dura'] as const).map(kind => {
      const labels = new Set(regions.filter(r => headKind(r)===kind).map(r => r.id));
      return {kind, labels, rows: new HeadRows(base,labels), columns: new Map(), changed: new Set(), cuts: [], whole: new Map(), faced: new FacingWalls(base.spacingMm)};
    });
  }
  private column(cell: number) {
    const {shape, outward} = this.base, [, ny, nz] = shape, z = headAxis(outward), c = gapCell(cell,shape), q = [Math.floor(c/(ny*nz)), Math.floor(c/nz)%ny, c%nz];
    return columnKey(q[(z+1)%3],q[(z+2)%3]);
  }
  private put(cell: number, label: number, row: MaterialBoundaryRow | null) {
    const held = this.kinds.find(k => k.labels.has(label));
    if (!held) return;
    const at = this.column(cell);
    let rows = held.columns.get(at);
    if (row) { if (!rows) held.columns.set(at,rows = new Map()); rows.set(cell,row); }
    else { rows?.delete(cell); if (!rows?.size) held.columns.delete(at); }
    held.rows.set(cell,row); held.changed.add(at);
  }
  stage({set, drop}: {set: readonly MaterialBoundaryRow[]; drop: readonly number[]}) {
    const remove = (cell: number) => { const old = this.rows.get(cell); if (old) { this.rows.delete(cell); this.put(cell,old[1],null); } };
    for (const cell of drop) remove(cell);
    for (const row of set) {
      const [cell,label,mask] = row;
      if (this.baseline.has(cell) || labelBoundaryRow(row)) continue;
      if (!(Array.isArray(mask) || row[4]) || !this.kinds.some(k => k.labels.has(label))) { remove(cell); continue; }
      const old = this.rows.get(cell);
      if (old && old[1]!==label) this.put(cell,old[1],null);
      this.rows.set(cell,row); this.put(cell,label,row);
    }
  }
  /** The last cell of this tissue under a cell: the wall's layers are named by the whole thickness, however shallow the cut. */
  private foot(cell: number, labels: ReadonlySet<number>) {
    const {shape: [, ny, nz], outward, labels: owner} = this.base, z = headAxis(outward), step = [ny*nz,nz,1][z]*(outward[z]<0 ? 1 : -1), size = this.base.shape[z];
    const at = (c: number) => z===2 ? c%nz : z===1 ? Math.floor(c/nz)%ny : Math.floor(c/(ny*nz));
    let k = at(cell);
    for (let c=cell+step, next=k+Math.sign(step);next>=0 && next<size && labels.has(owner[c]);c+=step,next+=Math.sign(step)) k = next;
    return k;
  }
  build(): Map<string, HeadCut | null> {
    const delta = new Map<string, HeadCut | null>();
    this.facing = new Map();
    Object.assign(this.spent,{fields: 0, wall: 0, rim: 0, facing: 0, relaid: 0});
    for (const held of this.kinds) {
      const {kind, labels, rows, columns, changed, faced} = held;
      if (!changed.size) continue;
      const {shape, outward, n} = this.base, z = headAxis(outward), [, sy, sz] = shape, touched = new Set<number>(), cuts: TiledCut[] = [], whole = new Map<string, string>();
      const free = new Set(held.cuts);
      for (const {keys} of cutRegions(columns.keys(),columnOf,[REACH,REACH])) {
        const own = new Set(keys);
        let lo = [...shape], hi = [-1,-1,-1], signed = false, edited = false, interrupted = false;
        for (const c of keys) {
          const [a,b] = columnOf(c), x = (z+1)%3, y = (z+2)%3;
          for (const [cell,row] of columns.get(c)!) {
            if (row[4]) signed = true;
            if (!Array.isArray(row[2])) continue;
            edited = true;
            if (kind==='bone' && this.gapRows && !interrupted)
              interrupted=cutEndsAtFace(this.base,labels,cell,row[2],z,-(Math.sign(outward[z])||1),rows.fronts);
            const k = z===2 ? cell%sz : z===1 ? Math.floor(cell/sz)%sy : Math.floor(cell/(sy*sz));
            lo[z] = Math.min(lo[z],k); hi[z] = Math.max(hi[z],k);
            lo[x] = Math.min(lo[x],a); hi[x] = Math.max(hi[x],a); lo[y] = Math.min(lo[y],b); hi[y] = Math.max(hi[y],b);
            if (labels.has(this.base.labels[cell])) { const f = this.foot(cell,labels); lo[z] = Math.min(lo[z],f); hi[z] = Math.max(hi[z],f); }
          }
        }
        if (!edited || !this.source.sheets[outer[kind]]) continue;
        if (!signed || interrupted) {
          // An interrupted lower table has one joined aperture. Rebuild
          // the component with the same boundary as the whole builder.
          // Lost samples without distances (an earlier recording) take the whole build with its smoothing.
          const list = keys.flatMap(c => [...columns.get(c)!.values()]).sort((a,b) => a[0]-b[0]), key = `${kind}/whole-${list[0][0]}`;
          if (held.whole.has(key) && !keys.some(c => changed.has(c))) { whole.set(key,''); continue; }
          const cut = cutLayer(this.base,this.source,kind,list,labels,this.quantum,this.gapRows,undefined,undefined,this.strata,this.marrow);
          if (cut) { whole.set(key,''); delta.set(key,cut); }
          continue;
        }
        // The cut that holds most of these columns goes on with them.
        let cut: TiledCut | undefined, most = 0;
        for (const c of free) { let shared = 0; for (const at of c.columns) if (own.has(at)) shared++; if (shared>most) { most = shared; cut = c; } }
        if (cut) free.delete(cut); else cut = new TiledCut(this,kind,labels,rows);
        if (!cut.field || own.size!==cut.columns.size || keys.some(c => changed.has(c) || !cut!.columns.has(c)))
          for (const t of cut.update(own,changed,lo,hi)) touched.add(t);
        cuts.push(cut);
      }
      for (const c of free) for (const t of c.tiles.keys()) touched.add(t);
      for (const key of held.whole.keys()) if (!whole.has(key)) delta.set(key,null);
      held.cuts = cuts; held.whole = whole; changed.clear();
      const pieces = new Map<string, {positions: Float32Array; normals: Float32Array} | null>();
      for (const t of touched) {
        const key = `${kind}/${columnOf(t).join('_')}`, cut = this.piece(kind,cuts,t,n);
        delta.set(key,cut);
        pieces.set(key,cut && {positions: cut.wall.positions.slice(), normals: cut.wall.normals.slice()});
      }
      const measured = performance.now();
      if (kind==='scalp') for (const [key,facing] of faced.set(pieces)) {
        const cut = delta.get(key);
        if (cut) cut.facing = facing; else this.facing.set(key,facing);
      }
      this.spent.facing += performance.now()-measured;
    }
    return delta;
  }
  private piece(kind: CutFaceKind, cuts: TiledCut[], tile: number, n: number): HeadCut | null {
    const parts: Part[] = [], rims = {rims: 0, welded: 0, rimVertices: 0, rimFallbacks: 0}, side = HEAD_TILE*n, removed = new Uint8Array(side*side);
    const [tx,ty] = columnOf(tile), from = [(tx-1)*HEAD_TILE,(ty-1)*HEAD_TILE];
    for (const cut of cuts) {
      const held = cut.tiles.get(tile), field = cut.field;
      if (!held || !field) continue;
      for (const part of [held.deep,held.rim]) if (part) parts.push(part);
      for (const key of ['rims','welded','rimVertices','rimFallbacks'] as const) rims[key] += cut.rims[key];
      const [x,y] = field.axes, nx = field.lattice.size[x], ny = field.lattice.size[y];
      for (let i=0;i<side;i++) for (let j=0;j<side;j++) {
        const u = i+(from[0]-field.low[x])*n, v = j+(from[1]-field.low[y])*n;
        if (u>=0 && v>=0 && u<nx && v<ny && field.removed[u*ny+v]) removed[i*side+j] = 1;
      }
    }
    if (!parts.length) return null;
    // A ray through the bone of a tile goes on into its neighbours'.
    const boneSamples = kind==='bone' ? cuts.find(c => c.tiles.has(tile) && c.field)!.field!.boneSamples([from[0]-BESIDE,from[1]-BESIDE],[HEAD_TILE+2*BESIDE,HEAD_TILE+2*BESIDE]) : undefined;
    const vertices = parts.reduce((sum,p) => sum+p.owners.length,0), join = <T extends Float32Array | Int32Array>(out: T, of: (p: Part) => T, width: number) => {
      let at = 0;
      for (const p of parts) { out.set(of(p),at); at += width*p.owners.length; }
      return out;
    };
    const wall = new Uint32Array(parts.reduce((sum,p) => sum+p.wall.length,0));
    let at = 0, base = 0;
    for (const p of parts) { for (let i=0;i<p.wall.length;i++) wall[at++] = p.wall[i]+base; base += p.owners.length; }
    // One patch per sheet, also where two cuts share the tile: the screen exchanges what a tile hides of a sheet as one.
    const all = parts.flatMap(p => p.patches), patches: Patch[] = [...new Set(all.map(p => p.sheet))].map(sheet => {
      const own = all.filter(p => p.sheet===sheet), triangles: number[] = [], face: number[] = [], bary: number[] = [], sourceFaces: number[] = [];
      for (const {patch} of own) {
        const from = face.length;
        for (const v of patch.triangles) triangles.push(v+from);
        for (const f of patch.face) face.push(f);
        for (const b of patch.bary) bary.push(b);
        for (const f of patch.sourceFaces) sourceFaces.push(f);
      }
      return {sheet, hidden: Uint32Array.from(new Set(own.flatMap(p => Array.from(p.hidden)))),
        patch: {triangles: Uint32Array.from(triangles), face: Int32Array.from(face), bary: Float32Array.from(bary), sourceFaces: Uint32Array.from(sourceFaces)}};
    });
    const surface = {positions: join(new Float32Array(3*vertices),p => p.positions,3),
      normals: join(new Float32Array(3*vertices),p => p.normals,3), wall,
      owners: join(new Int32Array(vertices),p => p.owners,1)};
    const marrow = kind==='bone' ? wallMarrow(this.base, this.kinds.find(k=>k.kind===kind)!.labels, this.marrow, surface) : undefined;
    return {kind, ...rims, ...(boneSamples ? {boneSamples} : {}), opening: {axis: headAxis(this.base.outward), from, size: [side,side], n, removed}, patches,
      wall: surface, marrow,
      depth: join(new Float32Array(vertices),p => p.depth,1), total: join(new Float32Array(vertices),p => p.total,1)};
  }
}
