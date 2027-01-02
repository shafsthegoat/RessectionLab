/** Static native cuts. The mask is a volume, including partial cuts and undercuts. The
 * source meshes supply only its two anatomical limits and the original faces at the rim.
 * Reuse the cortical band's tetrahedra, gradient normals, triangle subdivision and weld. */
import {bandSurface, blur, decodeBase64, labelBoundaryRow, Lattice, NativeCrossings, NORMAL_SIGMA, type BandBase, type BandSurface, type MaterialBoundaryRow} from './materialBoundarySurface.ts';
import {cutRegions,gapCell,unionFront} from './nativeCutRegions.ts';
import {cutFaceBands, type CutFaceKind} from './cutFaceBands.ts';
import {facingVertices, type Facing} from './cutGap.ts';
import type {SoftBind} from './softField.ts';
import {cutEndsAtFace, retainedBone} from './retainedBone.ts';
import {terminateThroughColumn} from './headCutTermination.ts';

export type HeadSheet = 'skin' | 'skullOuter' | 'skullInner' | 'dura';
export type Sheet = NonNullable<BandBase['pial']>;
export type HeadSource = {exactBoneFaces?:boolean; sheets: Partial<Record<HeadSheet, Sheet>>; duraThicknessMm: number; baseline: readonly number[]};
/** Packed in the same x,y,z order as the material grid. No backing label travels with it. */
export interface BoneSamples {
  values: Uint8Array; size: readonly [number,number,number]; origin: readonly number[];
  n: number; spacingMm: number; outward: readonly number[];
}
export interface HeadCut {
  boneSamples?: BoneSamples;
  kind: CutFaceKind;
  wall: Pick<BandSurface, 'positions' | 'normals' | 'wall' | 'owners'>;
  depth: Float32Array; total: Float32Array;
  /** Per wall vertex the one it faces across the cut (`cutGap.ts`); scalp only. */
  facing?: Facing;
  /** Where the tissue of each vertex of the wall and of the patch is looked for, for a cut without a width (`splitCut.ts`). */
  bind?: {wall: SoftBind; patch: SoftBind};
  marrow?: Float32Array;
  /** `edge`: how far (mm) a cut without a width is from each vertex of the patch. */
  patches: {sheet: HeadSheet; patch: BandSurface['patch'] & {edge?: Float32Array}; hidden: Uint32Array}[];
  rims: number; welded: number; rimVertices:number; rimFallbacks:number;
  /** Outer-surface footprint for trimming the existing planning ink. */
  opening: {axis:number; from:number[]; size:number[]; n:number; removed:Uint8Array};
}

export function headKind(region: {material: string; name: string}): CutFaceKind | undefined {
  if (region.material === 'bone') return 'bone';
  if (/dura/i.test(region.name)) return 'dura';
  if (/scalp|galea|subcutaneous|head tissue|skin|muscle|fat|fascia/i.test(region.name)) return 'scalp';
}

/** Cancellous bone by the engine's own rule (`cutting_properties`): what the drill meets is what the cut face shows. */
export const isMarrow = (region: {material: string; name: string}) => region.material === 'bone' && /diplo|cancellous/i.test(region.name);

export const outer = {scalp: 'skin', bone: 'skullOuter', dura: 'dura'} as const;
export const inner = {scalp: 'skullOuter', bone: 'skullInner', dura: undefined} as const;

/** Rasterize the actual sheet at fine sample columns. Keep its local indexed triangles as
 * well, with a reverse face map for hiding and replacing only the clipped source faces.
 * The prepared grid's outward axis is in voxel space (the RAS affine can be oblique). */
// Cache the immutable source face lists in eight-cell bins. Avoid
// scanning the full skin or both skull tables for every added row.
const sheetBins=new WeakMap<Sheet,Map<number,number[]>>();
function localFaces(sheet:Sheet,lattice:Lattice){
  const {positions:p,triangles:t}=sheet;
  const key=(x:number,y:number,z:number)=>(x*4096+y)*4096+z;
  let bins=sheetBins.get(sheet);
  if(!bins){
    bins=new Map();sheetBins.set(sheet,bins);
    const lo=[0,0,0],hi=[0,0,0];
    for(let f=0;f<t.length;f+=3){
      for(let a=0;a<3;a++){
        const x=p[3*t[f]+a],y=p[3*t[f+1]+a],z=p[3*t[f+2]+a];
        lo[a]=Math.floor(Math.min(x,y,z)/8);hi[a]=Math.floor(Math.max(x,y,z)/8);
      }
      for(let x=lo[0];x<=hi[0];x++)for(let y=lo[1];y<=hi[1];y++)for(let z=lo[2];z<=hi[2];z++){
        const k=key(x,y,z);
        let list=bins.get(k);
        if(!list)bins.set(k,list=[]);
        list.push(f);
      }
    }
  }
  const lo=lattice.size.map((_,a)=>Math.floor(lattice.coordinate(0,a)/8));
  const hi=lattice.size.map((v,a)=>Math.floor(lattice.coordinate(v,a)/8));
  const faces=new Set<number>();
  for(let x=lo[0];x<=hi[0];x++)for(let y=lo[1];y<=hi[1];y++)for(let z=lo[2];z<=hi[2];z++)
    for(const f of bins.get(key(x,y,z))??[])faces.add(f);
  return Array.from(faces).sort((a,b)=>a-b);
}
export function sheetSection(sheet: Sheet, lattice: Lattice, z: number, sign: number, centre: number) {
  const {positions: p, normals, triangles: t} = sheet, x = (z + 1) % 3, y = (z + 2) % 3;
  const nx = lattice.size[x], ny = lattice.size[y], n = lattice.n;
  const height = new Float32Array(nx * ny).fill(NaN);
  const points: number[] = [], directions: number[] = [], triangles: number[] = [], faces: number[] = [];
  const remap = new Map<number, number>();
  const at = (i: number, a: number) => (p[i + a] + .5) * n - .5 - lattice.g0[a];
  for (const f of localFaces(sheet,lattice)) {
    const a = 3 * t[f], b = 3 * t[f + 1], c = 3 * t[f + 2];
    const ax = at(a,x), bx = at(b,x), cx = at(c,x);
    if (Math.max(ax,bx,cx) < 0 || Math.min(ax,bx,cx) >= nx) continue;
    const ay = at(a,y), by = at(b,y), cy = at(c,y);
    if (Math.max(ay,by,cy) < 0 || Math.min(ay,by,cy) >= ny) continue;
    const az = sign * p[a+z], bz = sign * p[b+z], cz = sign * p[c+z];
    if (Math.min(at(a,z),at(b,z),at(c,z)) >= lattice.size[z] || Math.max(at(a,z),at(b,z),at(c,z)) < 0) continue;
    faces.push(f / 3);
    for (const i of [a,b,c]) {
      if (!remap.has(i)) {
        remap.set(i, points.length / 3);
        points.push(p[i], p[i+1], p[i+2]);
        directions.push(normals[i], normals[i+1], normals[i+2]);
      }
      triangles.push(remap.get(i)!);
    }
    const det = (bx-ax)*(cy-ay) - (by-ay)*(cx-ax);
    if (Math.abs(det) < 1e-10) continue;
    for (let i = Math.max(0, Math.ceil(Math.min(ax,bx,cx))); i <= Math.min(nx-1, Math.max(ax,bx,cx)); i++)
      for (let j = Math.max(0, Math.ceil(Math.min(ay,by,cy))); j <= Math.min(ny-1, Math.max(ay,by,cy)); j++) {
        const u = ((i-ax)*(cy-ay) - (j-ay)*(cx-ax))/det, v = ((j-ay)*(bx-ax) - (i-ax)*(by-ay))/det;
        if (u < -1e-8 || v < -1e-8 || u+v > 1+1e-8) continue;
        const h = az + u*(bz-az) + v*(cz-az), k = i*ny+j;
        if (!Number.isFinite(height[k]) || Math.abs(h-centre) < Math.abs(height[k]-centre)) height[k] = h;
      }
  }
  return {height, points, directions, triangles, faces};
}

/** Head columns have a value at every node. March only cubes with both signs
 * and at least one corner inside the sheet, in lattice order. Carry the four
 * corners of the shared face across adjacent cubes. */
export function headCubes([nx,ny,nz]:readonly number[],uncut:Float32Array,pia:Float32Array) {
  const plane=ny*nz, cubes:number[]=[];
  for(let x=0;x+1<nx;x++)for(let y=0;y+1<ny;y++){
    const row=(x*ny+y)*nz;
    let previous=0;
    for(let i=row;i<row+nz;i++){
      const j=i+plane;
      // Four positive bits and one inside bit. Zero is on the negative side.
      const face=(uncut[i]>0?1:0)|(uncut[i+nz]>0?2:0)|(uncut[j]>0?4:0)|(uncut[j+nz]>0?8:0)
        |(pia[i]>0||pia[i+nz]>0||pia[j]>0||pia[j+nz]>0?16:0);
      if(i!==row && ((face|previous)&16) && ((face|previous)&15)!==0 && ((face&previous)&15)!==15)cubes.push(i-1);
      previous=face;
    }
  }
  return Int32Array.from(cubes);
}

/** One worker-local, bounded cache. A retained edge is valid only on the
 * identical lattice. NativeCrossings checks both scalar fields and the
 * two-node gradient halo. Separate blurred mask samples cannot use it. */
class HeadCrossings {
  private grid?:Lattice;
  private edges?:NativeCrossings;
  begin(grid:Lattice,points:number,cubes:number) {
    if(points>524288||cubes>24576)return;
    const old=this.grid;
    if(!old||old.n!==grid.n||old.g0.some((x,i)=>x!==grid.g0[i]||old.size[i]!==grid.size[i])){
      this.grid=grid;
      this.edges=new NativeCrossings();
    }
    return this.edges;
  }
}

/** A later cut may deepen the negative distances in an already empty layer.
 * With explicit gap rows that cannot affect a different sample. Only keep
 * cells outside both the wall's two-node normal stencil and every source
 * triangle's interpolation box. The next real edit still sees the new rows. */
function indexInterior(interior:Set<number>, rows:MaterialBoundaryRow[], fronts:Map<number,Int8Array>,
  cubes:Int32Array, grid:Lattice, sheet:Sheet, shape:readonly number[]){
  // A crossing in one tissue must not invalidate a different layer.
  const empty=new Set<number>();
  for(const [cell,,mask] of rows)if(cell>=0){
    interior.delete(cell);
    if(Array.isArray(mask)&&mask.every(w=>!w)&&fronts.get(cell)?.every(d=>d<0))empty.add(cell);
  }
  if(!empty.size)return;
  const [,ny,nz]=shape,n=grid.n;
  const exclude=(x0:number,y0:number,z0:number,x1:number,y1:number,z1:number)=>{
    for(let x=Math.floor(x0/n);x<=Math.floor(x1/n);x++)
      for(let y=Math.floor(y0/n);y<=Math.floor(y1/n);y++)
        for(let z=Math.floor(z0/n);z<=Math.floor(z1/n);z++)empty.delete((x*ny+y)*nz+z);
  };
  const [,sy,sz]=grid.size,[i,j,k]=grid.g0;
  for(const c of cubes){
    const x=i+Math.floor(c/(sy*sz)),y=j+Math.floor(c/sz)%sy,z=k+c%sz;
    exclude(x-2,y-2,z-2,x+3,y+3,z+3);
  }
  const {positions:p,triangles:t}=sheet;
  for(let f=0;f<t.length;f+=3){
    const a=3*t[f],b=3*t[f+1],c=3*t[f+2];
    // The missing-sample fallback for rim shading can also read up to
    // three nodes ahead of the lower corner of the interpolation cube.
    const lo=(d:number)=>(Math.min(p[a+d],p[b+d],p[c+d])+.5)*n-2.5;
    const hi=(d:number)=>(Math.max(p[a+d],p[b+d],p[c+d])+.5)*n+2.5;
    exclude(lo(0),lo(1),lo(2),hi(0),hi(1),hi(2));
  }
  for(const cell of empty)interior.add(cell);
}

/** The scalp's own layers, where a start names them: skin, fat with galea, and what lies between the galea and the bone. */
export type Strata = readonly [Set<number>, Set<number>, Set<number>];
export function strataOf(regions: {id:number; material:string; name:string}[]): Strata | undefined {
  const of = (pattern: RegExp) => new Set(regions.filter(r => headKind(r)==='scalp' && pattern.test(r.name)).map(r => r.id));
  const strata = [of(/skin/i), of(/subcutaneous|galea and|and galea/i), of(/areolar|pericrani/i)] as const;
  for (const id of strata[2]) strata[1].delete(id);
  return strata.every(ids => ids.size) ? strata : undefined;
}

/** The cut face's finish knows a scalp by shares of its thickness (`cutFaceBands`). Where the start names the layers, the depth it is
 * given is moved within the wall so that each of its bands covers the layer of that name: `skin` and `fat` are the depths (mm) at
 * which those two end. */
export function strataDepth(d: number, total: number, skin: number, fat: number) {
  const {outer, inner} = cutFaceBands('scalp', total), galea = inner+.55*(total-inner);
  const from = [0, skin, skin+.75*(fat-skin), fat, total], to = [0, outer, inner, galea, total];
  for (let k=1;k<5;k++) if (d<=from[k] || k===4) {
    const span = from[k]-from[k-1];
    return span>1e-6 ? to[k-1]+Math.min(1,(d-from[k-1])/span)*(to[k]-to[k-1]) : to[k];
  }
  return d;
}

/** The present rows of one tissue by grid cell: lost samples, signed distances, and the distances of the gaps beside the label. */
export class HeadRows {
  readonly masks = new Map<number, number[]>();
  readonly fronts = new Map<number, Int8Array>();
  readonly gaps = new Set<number>();
  private readonly gapsOf = new Map<number, Map<number, Int8Array>>();
  private readonly base: BandBase;
  private readonly labels: ReadonlySet<number>;
  constructor(base: BandBase, labels: ReadonlySet<number>) { this.base = base; this.labels = labels; }
  /** Take a row (null: it ended) and answer with the grid cell it speaks of. */
  set(cell: number, row: MaterialBoundaryRow | null) {
    if (cell<0) {
      const target = gapCell(cell,this.base.shape);
      if (this.labels.has(this.base.labels[target])) return target;
      let values = this.gapsOf.get(target);
      if (row?.[4]) { if (!values) this.gapsOf.set(target,values=new Map()); values.set(cell,decodeBase64(row[4])); }
      else values?.delete(cell);
      if (values?.size) { this.gaps.add(target); this.fronts.set(target,unionFront(values.values())!); }
      else if (values) { this.gapsOf.delete(target); this.gaps.delete(target); this.fronts.delete(target); }
      return target;
    }
    if (row && !labelBoundaryRow(row) && row[4]) this.fronts.set(cell,decodeBase64(row[4])); else this.fronts.delete(cell);
    if (row && Array.isArray(row[2])) this.masks.set(cell,row[2]); else this.masks.delete(cell);
    return cell;
  }
}

/** The fields of one cut on the sample lattice of its box, a column of samples along the outward axis at a time. A column
 * depends on nothing beside it: the rows of its own cells, the labels and the two registered sheets. */
export class HeadField {
  readonly axes: readonly [number, number, number];   // across, across, outward
  readonly sign: number;
  readonly lattice: Lattice;
  readonly low: readonly number[];
  readonly top: ReturnType<typeof sheetSection>;
  readonly bottom?: ReturnType<typeof sheetSection>;
  readonly pial: Sheet;
  readonly both: boolean;
  readonly half: number;
  readonly uncut: Float32Array; readonly pia: Float32Array; readonly known: Uint8Array; readonly nodeOwner: Int32Array; readonly sampled: Uint8Array;
  readonly removed: Uint8Array;
  /** Where both tables are drawn, the physical samples, apart from the smoothed distance: 0 outside, 1 removed bone, 2 retained bone, 3 a
   * non-bone backing cell. */
  readonly bone?: Uint8Array;
  /** Per column where the tissue begins and ends (voxels along the outward axis). */
  readonly roof: Float32Array; readonly floor?: Float32Array;
  readonly height: Float32Array;
  readonly stride: readonly number[];
  carvedSamples = 0;
  private readonly column_: Int32Array;
  private readonly args: {base: BandBase; source: HeadSource; kind: CutFaceKind; labels: ReadonlySet<number>; quantumMm: number; gapRows: boolean};
  constructor(base: BandBase, source: HeadSource, kind: CutFaceKind, labels: ReadonlySet<number>, quantumMm: number, gapRows: boolean,
    low: readonly number[], cells: readonly number[], centre: number, signed: boolean) {
    this.args = {base, source, kind, labels, quantumMm, gapRows};
    const {n, spacingMm, outward} = base, z = headAxis(outward), x = (z+1)%3, y = (z+2)%3, lower = inner[kind];
    this.axes = [x,y,z]; this.sign = Math.sign(outward[z]) || 1; this.low = low;
    const lattice = this.lattice = new Lattice(low.map(c => c*n), cells.map(c => c*n) as [number,number,number], n);
    const top = this.top = sheetSection(source.sheets[outer[kind]]!, lattice, z, this.sign, centre), bottomSheet = lower && source.sheets[lower];
    const bottom = this.bottom = bottomSheet && sheetSection(bottomSheet, lattice, z, this.sign, centre);
    this.both = kind === 'bone' && !!bottom;
    const both = this.both ? bottom : undefined;
    this.pial = {positions: Float32Array.from(both ? top.points.concat(both.points) : top.points),
      normals: Float32Array.from(both ? top.directions.concat(both.directions) : top.directions),
      triangles: Uint32Array.from(both ? top.triangles.concat(both.triangles.map(v=>v+top.points.length/3)) : top.triangles)};
    const size = lattice.size, count = size[0]*size[1]*size[2], nz = size[z];
    this.half = signed ? 127*quantumMm : .5*spacingMm/n;
    this.uncut = new Float32Array(count).fill(this.half); this.pia = new Float32Array(count).fill(-1);
    this.known = new Uint8Array(count).fill(1); this.nodeOwner = new Int32Array(count).fill(-1); this.sampled = new Uint8Array(count);
    this.removed = new Uint8Array(size[x]*size[y]); this.column_ = new Int32Array(nz);
    if (this.both && gapRows) this.bone = new Uint8Array(count);
    this.stride = [size[1]*size[2], size[2], 1];
    this.roof = top.height.slice(); this.floor = bottom?.height.slice();
    this.height = new Float32Array(nz);
    for (let k=0;k<nz;k++) this.height[k] = this.sign*lattice.coordinate(k,z);
  }
  /** Work the column at samples (i, j) out from the rows. */
  column(i: number, j: number, {masks, fronts, gaps}: HeadRows) {
    const {base, source, kind, labels, quantumMm, gapRows} = this.args, {shape, n, spacingMm} = base, [, sy, sz] = shape;
    const {uncut, pia, nodeOwner, sampled, bone, height, half, stride, low, top, bottom, column_: column} = this, [x,y,z] = this.axes, sign = this.sign;
    const ny = this.lattice.size[y], nz = this.lattice.size[z], cellStride = [sy*sz,sz,1], bitStride = [n*n,n,1];
    const a = low[x]+Math.floor(i/n), b = low[y]+Math.floor(j/n), ij = i*ny+j;
    if (a<0 || b<0 || a>=shape[x] || b>=shape[y]) return;
    const start = i*stride[x]+j*stride[y], offset = a*cellStride[x]+b*cellStride[y];
    const bit = (i%n)*bitStride[x]+(j%n)*bitStride[y];
    for (let k=0;k<nz;k++) { const q = start+k*stride[z]; uncut[q] = half; pia[q] = -1; nodeOwner[q] = -1; sampled[q] = 0; if (bone) bone[q] = 0; }
    this.removed[ij] = 0; this.roof[ij] = top.height[ij];
    if (this.floor) this.floor[ij] = bottom!.height[ij];
    let first = -1, last = -1, maskLoss = false, retained = false;
    for (let k=0;k<nz;k+=n) {
      const c = low[z]+k/n, cell = offset+c*cellStride[z];
      if (c<0 || c>=shape[z]) continue;
      const physical=labels.has(base.labels[cell]);
      if (!physical && bone && base.labels[cell]) for (let l=0;l<n;l++) bone[start+(k+l)*stride[z]] = 3;
      if (!physical && !gaps.has(cell)) continue;
      const mask = masks.get(cell), front = fronts.get(cell);
      for (let l=0;l<n;l++) {
        const q = start+(k+l)*stride[z], s = bit+l*bitStride[z];
        if(front)sampled[q]=1;
        if(physical)nodeOwner[q] = cell;
        const lost = mask && !(mask[s>>>5] & (1 << (s&31)));
        if (bone && physical) bone[q] = lost ? 1 : 2;
        if (lost) this.carvedSamples++;
        else if (physical) retained = true;
        uncut[q] = front ? front[s]*quantumMm : lost ? -half : half;
      }
      if(!physical)continue;
      if (first<0) first = k;
      last = k+n-1;
    }
    // A vessel or air may replace the entire label column of the thin dura.
    // The registered sheet and its thickness still bound the companion cut.
    // Leave ownership unknown where there is no physical sample to borrow.
    if (first<0 && !(gapRows && kind==='dura' && Number.isFinite(top.height[ij]))) return;
    let roof = top.height[ij], floor = bottom?.height[ij] ?? NaN;
    if (!Number.isFinite(roof)) roof = Math.max(height[first],height[last])+.5/n;
    if (kind==='dura') floor = roof - source.duraThicknessMm/spacingMm;
    if (!(floor<roof)) floor = Math.min(height[first],height[last])-.5/n;
    this.roof[ij] = roof;
    if (this.floor) this.floor[ij] = floor;
    // A missing sample outside the anatomical label inherits the closest sample of this
    // tissue along the column, on either side. A retained sample always stops the walk.
    let prev = -1;
    for (let k=0;k<nz;k++) {
      const q = start+k*stride[z];
      if (nodeOwner[q]>=0) {
        prev = k;
        // A loose fragment entirely outside the registered layer is no
        // evidence of an opening through that sheet.
        if (!sampled[q] && uncut[q]<0 && height[k]+.5/n>floor && height[k]-.5/n<roof) maskLoss = true;
      }
      column[k] = prev;
    }
    let next = -1;
    for (let k=nz-1;k>=0;k--) {
      const q = start+k*stride[z];
      if (nodeOwner[q]>=0) next = k;
      else if (first>=0) {
        const near = column[k]<0 || (next>=0 && next-k<k-column[k]) ? next : column[k];
        const from = start+near*stride[z];
        let distance = uncut[from];
        // Extrapolate the signed distance across the label-to-sheet gap.
        // Copying the nearest value makes the lip follow jumps in the label
        // height. Use the one-sided derivative only where it is measured.
        const step = Math.sign(near-k), behind = from + step*stride[z];
        if (gapRows) {
          // A detached piece or a mask-only edit has no cutting solid to
          // sample in the label-to-sheet gap. Extend only its lost samples.
          // At a through-opening an older front can survive on the last
          // physical cell. The mask still says the entire column is gone.
          // A measured gap, even zero, always wins. An analytic cut alone
          // keeps its positive clamp outside the measured band.
          if (!sampled[q] && maskLoss && distance<0 && (!sampled[from] || !retained)) {
            let blocked = false;
            for (let t=k+step;t!==near;t+=step) {
              const q1 = start+t*stride[z];
              if (sampled[q1] && uncut[q1]>=0) { blocked = true; break; }
            }
            distance = blocked ? half : -half;
          } else distance = uncut[q];
        } else if (sampled[q]) distance = uncut[q];
        else if (fronts.has(nodeOwner[from]) && Math.abs(distance)<half*.99 &&
            near+step>=0 && near+step<nz && fronts.has(nodeOwner[behind]) && Math.abs(uncut[behind])<half*.99) {
          const slope = distance-uncut[behind];
          const projected = distance+Math.abs(near-k)*slope;
          distance = Math.max(distance>0 ? quantumMm : -half, Math.min(half, projected));
        }
        uncut[q] = distance; nodeOwner[q] = nodeOwner[from];
      }
      pia[q] = Math.min(roof-height[k], height[k]-floor)*spacingMm;
    }
    if (gapRows && bottom && first>=0) {
      const inner = sign>0 ? first : last, s = bit+(inner%n)*bitStride[z];
      const mask = masks.get(nodeOwner[start+inner*stride[z]]);
      if (mask && !(mask[s>>>5] & (1<<(s&31))))
        terminateThroughColumn(uncut, height, start, stride[z], inner, sign, floor, n, spacingMm, half);
    }
    const atRoof = Math.round((sign*roof+.5)*n-.5-this.lattice.g0[z]);
    if (atRoof>=0 && atRoof<nz && uncut[start+atRoof*stride[z]]<0) this.removed[ij] = 1;
  }
  /** The samples of the columns from cell `from` over `cells` (both across; none given: all). */
  boneSamples(from?: readonly [number, number], cells?: readonly [number, number]): BoneSamples | undefined {
    const {bone, lattice, axes: [x,y], low, args: {base: {n, spacingMm, outward}}} = this;
    if (!bone) return;
    const lo = [0,0,0], size = [...lattice.size] as [number,number,number];
    if (from && cells) [x,y].forEach((axis,k) => {
      lo[axis] = Math.max(0,(from[k]-low[axis])*n); size[axis] = Math.max(0,Math.min(lattice.size[axis],(from[k]+cells[k]-low[axis])*n)-lo[axis]);
    });
    const values = new Uint8Array(size[0]*size[1]*size[2]);
    for (let i=0,q=0;i<size[0];i++) for (let j=0;j<size[1];j++,q+=size[2]) {
      const at = (i+lo[0])*this.stride[0]+(j+lo[1])*this.stride[1]+lo[2];
      values.set(bone.subarray(at,at+size[2]),q);
    }
    return {values, size, origin: lattice.g0.map((g,k) => g+lo[k]), n, spacingMm, outward};
  }
  /** Where the tissue of the column at samples (i, j) begins and ends, whatever has been cut there (null: it has none). */
  private ends(i: number, j: number): [number, number] | null {
    const {base:{shape, labels:owner, n}, labels} = this.args, {low, lattice, height, top, bottom} = this, [x,y,z] = this.axes, [, sy, sz] = shape;
    if (i<0 || j<0 || i>=lattice.size[x] || j>=lattice.size[y]) return null;
    const a = low[x]+Math.floor(i/n), b = low[y]+Math.floor(j/n), ij = i*lattice.size[y]+j, nz = lattice.size[z];
    if (a<0 || b<0 || a>=shape[x] || b>=shape[y]) return null;
    const step = [sy*sz,sz,1];
    let first = -1, last = -1;
    for (let k=0;k<nz;k+=n) {
      const c = low[z]+k/n;
      if (c<0 || c>=shape[z] || !labels.has(owner[a*step[x]+b*step[y]+c*step[z]])) continue;
      if (first<0) first = k;
      last = k+n-1;
    }
    if (first<0) return null;
    let roof = top.height[ij], floor = bottom?.height[ij] ?? NaN;
    if (!Number.isFinite(roof)) roof = Math.max(height[first],height[last])+.5/n;
    if (!(floor<roof)) floor = Math.min(height[first],height[last])-.5/n;
    return [roof, floor];
  }
  /** Per wall vertex its depth under the roof and the thickness of the tissue there (mm). */
  depths(positions: ArrayLike<number>, strata?: Strata) {
    const {base, source, kind} = this.args, {shape, n, spacingMm} = base, [, sy, sz] = shape, cellStride = [sy*sz,sz,1];
    const [x,y,z] = this.axes, {lattice, low, roof: roofs, floor: floors, sign} = this, ny = lattice.size[y], count = positions.length/3;
    const depth = new Float32Array(count), total = new Float32Array(count);
    for (let v=0;v<count;v++) {
      const i = Math.round((positions[3*v+x]+.5)*n-.5-lattice.g0[x]), j = Math.round((positions[3*v+y]+.5)*n-.5-lattice.g0[y]);
      const ij = i*ny+j, roof = roofs[ij], floor = floors?.[ij];
      total[v] = floor!==undefined && floor<roof ? (roof-floor)*spacingMm : source.duraThicknessMm;
      depth[v] = Number.isFinite(roof) ? Math.max(0, Math.min(total[v], (roof-sign*positions[3*v+z])*spacingMm)) : 0;
    }
    if (kind!=='scalp' || !strata) return {depth, total};
    // Shares of the layers in a column of cells, from the rest labels between its roof and its floor, averaged over its
    // neighbours and between columns.
    const cells = new Map<number, [number, number, number]>(), shares = new Map<number, [number, number] | null>();
    const count3 = (i:number, j:number) => {
      const key = i*shape[y]+j;
      let c = cells.get(key);
      if (!c) {
        cells.set(key, c=[0,0,0]);
        const ends = this.ends((i-low[x])*n+(n>>1),(j-low[y])*n+(n>>1));
        if (ends) for (let a=sign*ends[0], b=sign*ends[1], k=Math.max(0,Math.floor(Math.min(a,b))-2);k<=Math.min(shape[z]-1,Math.ceil(Math.max(a,b))+2);k++) {
          const label = base.labels[i*cellStride[x]+j*cellStride[y]+k*cellStride[z]];
          for (let layer=0;layer<3;layer++) if (strata[layer].has(label)) c[layer]++;
        }
      }
      return c;
    };
    const share = (i:number, j:number) => {
      const key = i*shape[y]+j;
      let s = shares.get(key);
      if (s===undefined) {
        const sum = [0,0,0];
        for (let a=-1;a<2;a++) for (let b=-1;b<2;b++) count3(i+a,j+b).forEach((v,l) => { sum[l] += v; });
        const all = sum[0]+sum[1]+sum[2];
        shares.set(key, s = sum[2] ? [sum[0]/all, (sum[0]+sum[1])/all] : null);
      }
      return s;
    };
    for (let v=0;v<count;v++) {
      const px = positions[3*v+x], py = positions[3*v+y], i = Math.floor(px), j = Math.floor(py);
      let skin = 0, fat = 0, weight = 0;
      for (let a=0;a<2;a++) for (let b=0;b<2;b++) {
        const s = share(i+a,j+b), w = (a ? px-i : 1-px+i)*(b ? py-j : 1-py+j);
        if (s) { skin += w*s[0]; fat += w*s[1]; weight += w; }
      }
      if (weight>1e-6) depth[v] = strataDepth(depth[v], total[v], skin/weight*total[v], fat/weight*total[v]);
    }
    return {depth, total};
  }
}
export const headAxis = (outward: readonly number[]) => [0,1,2].reduce((a,b) => Math.abs(outward[a]) > Math.abs(outward[b]) ? a : b);

// Read the retained label half a sample behind the wall. When a face
// moves outside the labelled bone, use the cell that owns the vertex.
export function wallMarrow(base: BandBase, labels: ReadonlySet<number>, marrow: ReadonlySet<number>,
  {positions, normals, owners}: HeadCut['wall']) {
  const {shape, n} = base, [, sy, sz] = shape;
  return Float32Array.from(owners, (cell, v) => {
    const q = [0,1,2].map(a => Math.round(positions[3*v+a]-.5/n*normals[3*v+a]));
    const label = q.every((c,a) => c>=0 && c<shape[a]) ? base.labels[(q[0]*sy+q[1])*sz+q[2]] : 0;
    return +marrow.has(labels.has(label) ? label : base.labels[cell]);
  });
}

/** A scalp cut ends at bone without cutting it. Only the bone band clips both tables. */
export function cutLayer(base: BandBase, source: HeadSource, kind: CutFaceKind, rows: MaterialBoundaryRow[],
  labels: Set<number>, quantumMm: number, gapRows=false, cache?:HeadCrossings, interior?:Set<number>, strata?:Strata, marrow:ReadonlySet<number>=new Set()): HeadCut | undefined {
  if (!source.sheets[outer[kind]]) return;
  const {shape, n, spacingMm, outward} = base, [, sy, sz] = shape, z = headAxis(outward), x = (z+1)%3, y = (z+2)%3;
  const lo = [...shape], hi = [0,0,0], held = new HeadRows(base,labels);
  for (const row of rows) {
    const [cell,,mask] = row;
    held.set(cell,row);
    if (!Array.isArray(mask)) continue;
    const q = [Math.floor(cell/(sy*sz)), Math.floor(cell/sz)%sy, cell%sz];
    for (let a=0; a<3; a++) { lo[a] = Math.min(lo[a], q[a]); hi[a] = Math.max(hi[a], q[a]); }
  }
  const {fronts} = held;
  // Include empty space between the label and its registered sheet, particularly the assumed dura.
  const margin = [2,2,2]; margin[z] = Math.ceil(5 / spacingMm);
  if (strata) margin[x] = margin[y] = 4;   // the shares of the layers read three cells beside the wall
  const low = lo.map((v,a) => v-margin[a]), sign = Math.sign(outward[z]) || 1;
  const field = new HeadField(base, source, kind, labels, quantumMm, gapRows, low, hi.map((v,a) => v+margin[a]+1-low[a]), sign*(hi[z]+lo[z])/2, fronts.size>0);
  const {lattice, top, both: twin, pial, uncut, pia, known, nodeOwner, sampled, half, removed} = field, both = twin ? field.bottom : undefined;
  const nx = lattice.size[x], ny = lattice.size[y], count = uncut.length;
  for (let i=0;i<nx;i++) for (let j=0;j<ny;j++) field.column(i,j,held);
  const boneSamples = field.boneSamples(), bone = boneSamples ? {boneSamples} : {};
  if (both && gapRows && fronts.size && [...held.masks].some(([cell,mask])=>cutEndsAtFace(base,labels,cell,mask,z,-sign,fronts))) {
    const {crown,...part}=retainedBone(base,held.masks,labels,z,sign,low[z],hi[z]+margin[z]+1,top,both,source.exactBoneFaces,{i:low[x]*n,j:low[y]*n,ny});
    const {depth,total}=field.depths(part.wall.positions,strata);
    for(const v of crown)depth[v]=0;
    return {kind,opening:{axis:z,from:[low[x],low[y]],size:[nx,ny],n,removed},...part,depth,total,marrow:wallMarrow(base,labels,marrow,part.wall),...bone};
  }
  const shade = cache && fronts.size ? uncut : uncut.slice();
  // Legacy masks use the fraction estimate. Continuous cuts use their
  // signed distances for both the sheet clip and the wall, including full
  // cells just outside the bore. Never smooth away a narrow slot.
  if (!fronts.size) {
    blur(shade, lattice.size, NORMAL_SIGMA);
    for (let i=0;i<count;i++) uncut[i] = uncut[i]<0 ? Math.min(-.08*half,shade[i]) : Math.max(.08*half,shade[i]);
  }
  const cubes = cache ? headCubes(lattice.size,uncut,pia) : undefined;
  if(interior&&gapRows&&cubes)indexInterior(interior,rows,fronts,cubes,lattice,pial,shape);
  const nativeCrossings = fronts.size && cubes ? cache?.begin(lattice,count,cubes.length) : undefined;
  const now = performance.now();
  const result = bandSurface({...base, rows, quantumMm, law:fronts.size ? "pia-clipped-v2" : undefined, pial, sourceShell:true, nativeFront:!!fronts.size}, {lattice, cubes, nativeCrossings, uncut, known, sampled, pia, nodeOwner, shade, half,
    carvedSamples: field.carvedSamples, material: new Uint8Array(0), carved: new Float32Array(0), rowOf: new Map(), shellCells:0, depthQueries:0}, now, now);
  const {positions, normals, wall, owners, patch, hidden} = result;
  const {depth, total} = field.depths(positions, strata);
  // Each side uses its original material and its own source face numbers.
  const patches: HeadCut['patches'] = [];
  function add(sheet: HeadSheet, faces: number[], offset: number) {
    const on = (f:number) => f>=offset && f<offset+faces.length;
    const faceId = (f:number) => faces[f-offset];
    const hide = hidden.filter(on).map(faceId);
    if (!hide.length) return;
    const triangles: number[] = [], face: number[] = [], bary: number[] = [], sourceFaces: number[] = [];
    const vertices = new Map<number,number>();
    patch.sourceFaces.forEach((f,t)=>{
      if (!on(f)) return;
      sourceFaces.push(faceId(f));
      for (let k=0;k<3;k++) {
        const v = patch.triangles[3*t+k];
        if (!vertices.has(v)) {
          vertices.set(v,face.length); face.push(faceId(patch.face[v]));
          bary.push(patch.bary[3*v],patch.bary[3*v+1],patch.bary[3*v+2]);
        }
        triangles.push(vertices.get(v)!);
      }
    });
    patches.push({sheet, hidden: hide, patch:{triangles:Uint32Array.from(triangles), face:Int32Array.from(face),
      bary:Float32Array.from(bary), sourceFaces:Uint32Array.from(sourceFaces)}});
  }
  add(outer[kind],top.faces,0);
  if (both) add('skullInner',both.faces,top.faces.length);
  const opening = {axis:z, from:[low[x],low[y]], size:[nx,ny], n, removed};
  return {kind, opening, ...bone, wall:{positions,normals,wall,owners}, depth,total,marrow:kind==='bone'?wallMarrow(base,labels,marrow,{positions,normals,wall,owners}):undefined,
    facing:kind==='scalp'?{vertex:facingVertices(positions,normals,spacingMm)}:undefined, patches, rims:result.stats.pialLoops, welded:result.stats.weldedLoops,
    rimVertices:result.stats.rimVertices??0,rimFallbacks:result.stats.rimFallbacks??0};
}

export function buildHeadCuts(base: BandBase, source: HeadSource, regions: {id:number; material:string; name:string}[],
  rows: MaterialBoundaryRow[], quantumMm:number) {
  const baseline = new Set(source.baseline), marrow = new Set(regions.filter(isMarrow).map(r=>r.id)), cuts: HeadCut[] = [];
  for (const kind of ['scalp','bone','dura'] as const) {
    const labels = new Set(regions.filter(r=>headKind(r)===kind).map(r=>r.id));
    const edited = rows.filter(row => labels.has(row[1]) && !baseline.has(row[0]) && !labelBoundaryRow(row) &&
      (Array.isArray(row[2]) || row[4]));
    if (!edited.some(row => Array.isArray(row[2]))) continue;
    const cut = cutLayer(base,source,kind,edited,labels,quantumMm,false,undefined,undefined,strataOf(regions),marrow);
    if (cut) cuts.push(cut);
  }
  return cuts;
}

/** Keep the cortical builder's box local when a distant scalp cut shares its FIELD.
 * Only a lost, originally positive sample seeds a cortical band (zero mask bits above
 * the pia are present at rest). Keep neighbouring rows of every label for the opening walk. */
export function corticalRows(base: BandBase, rows: MaterialBoundaryRow[], bandMm: number) {
  // Match MaterialGrid's cell-box stencil. A unit column of the oblique affine can
  // measure 0.9999999999999999 in JS. An extra ring would move the clip texture.
  const [nx,ny,nz] = base.shape, radius = bandMm/base.spacingMm;
  const reach = Math.ceil(radius - 1e-9);
  const offsets: number[][] = [];
  const gap = (i: number) => Math.max(0, Math.abs(i) - 1);
  for (let i=-reach; i<=reach; i++) for (let j=-reach; j<=reach; j++) for (let k=-reach; k<=reach; k++)
    if (Math.hypot(gap(i),gap(j),gap(k)) <= radius + 1e-9) offsets.push([i,j,k]);
  const near = new Set<number>();
  for (const [cell,label,mask,pia] of rows) {
    if (!base.brainLabels?.has(label) || !Array.isArray(mask)) continue;
    if (pia) {
      const bytes = atob(pia);
      let lost = false;
      for (let i=0;i<bytes.length;i++) {
        const q = bytes.charCodeAt(i);
        if (q>0 && q<128 && !(mask[i>>>5] & (1<<(i&31)))) { lost = true; break; }
      }
      if (!lost) continue;
    }
    const x = Math.floor(cell/(ny*nz)), y = Math.floor(cell/nz)%ny, z = cell%nz;
    for (const [i,j,k] of offsets) {
      if (x+i<0 || x+i>=nx || y+j<0 || y+j>=ny || z+k<0 || z+k>=nz) continue;
      near.add(cell+(i*ny+j)*nz+k);
    }
  }
  return rows.filter(row=>near.has(row[0]));
}

/** One resident cut per overlapping set of sheet columns. A column owns the
 * whole through-cut, even with a gap between label and registered sheet.
 * Source faces and normals are immutable over the lifetime of the worker. */
export class NativeHeadCuts {
  private readonly layers = new Map<CutFaceKind,Set<number>>();
  private readonly marrow: Set<number>;
  private readonly rows = new Map<number,MaterialBoundaryRow>();
  private readonly baseline: Set<number>;
  private readonly changed = new Set<number>();
  private readonly interior=new Set<number>();
  private readonly dirty=new Set<CutFaceKind>();
  private readonly axis:number;
  private readonly base:BandBase;
  private readonly source:HeadSource;
  private readonly quantum:number;
  private readonly gapRows:boolean;
  private readonly cache?:HeadCrossings;
  private readonly held=new Map<string,number[]>();
  private readonly strata?:Strata;
  constructor(base:BandBase, source:HeadSource, regions:{id:number;material:string;name:string}[], quantum:number, gapRows=false, sparse=false) {
    if(sparse)this.cache=new HeadCrossings();
    this.gapRows=gapRows;
    this.base=base;this.source=source;this.quantum=quantum;
    this.strata=strataOf(regions);
    this.baseline=new Set(source.baseline);
    this.marrow=new Set(regions.filter(isMarrow).map(r=>r.id));
    this.axis=[0,1,2].reduce((a,b)=>Math.abs(base.outward[a])>Math.abs(base.outward[b])?a:b);
    for(const kind of ['scalp','bone','dura'] as const)
      this.layers.set(kind,new Set(regions.filter(r=>headKind(r)===kind).map(r=>r.id)));
  }
  stage({set,drop}:{set:readonly MaterialBoundaryRow[];drop:readonly number[]}){
    const mark=(cell:number,label:number)=>{
      this.changed.add(cell);
      this.interior.delete(cell);
      for(const [kind,labels] of this.layers)if(labels.has(label))this.dirty.add(kind);
    };
    const remove=(c:number)=>{
      const old=this.rows.get(c);
      if(old){mark(c,old[1]);this.rows.delete(c);}
    };
    for(const c of drop)remove(c);
    for(const row of set){
      const [c,label,mask]=row;
      if(this.baseline.has(c)||labelBoundaryRow(row))continue;
      if((Array.isArray(mask)||row[4])&&Array.from(this.layers.values()).some(labels=>labels.has(label))){
        const old=this.rows.get(c);
        this.rows.set(c,row);
        if(old?.[1]===label&&this.interior.has(c)&&Array.isArray(mask)&&mask.every(w=>!w)&&
           row[4]&&decodeBase64(row[4]).every(d=>d<0))continue;
        if(old&&old[1]!==label)mark(c,old[1]);
        mark(c,label);
      }else remove(c);
    }
  }
  build(){
    const delta=new Map<string,HeadCut|null>();
    if(!this.changed.size)return delta;
    const [,ny,nz]=this.base.shape,axis=this.axis;
    const column=(key:number)=>{
      const c=gapCell(key,this.base.shape);
      return [Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz].filter((_,a)=>a!==axis);
    };
    const retired=new Set<string>();
    for(const [kind,labels] of this.layers){
      if(this.cache&&!this.dirty.has(kind))continue;
      for(const key of this.held.keys())if(key.startsWith(kind+'/'))retired.add(key);
      const cells=[];
      for(const [c,row] of this.rows)if(labels.has(row[1]))cells.push(c);
      for(const {keys} of cutRegions(cells,column,[4,4])){
        const id=kind+'/'+keys[0],prior=this.held.get(id);
        retired.delete(id);
        if(prior&&prior.length===keys.length&&keys.every((c,i)=>prior[i]===c&&!this.changed.has(c)))continue;
        const rows=keys.map(c=>this.rows.get(c)!);
        const result=rows.some(row=>Array.isArray(row[2]))?cutLayer(this.base,this.source,kind,rows,labels,this.quantum,this.gapRows,this.cache,this.interior,this.strata,this.marrow):undefined;
        if(result||prior)delta.set(id,result??null);
        this.held.set(id,keys);
      }
    }
    for(const key of retired){this.held.delete(key);delta.set(key,null);}
    this.changed.clear();this.dirty.clear();
    return delta;
  }
}
