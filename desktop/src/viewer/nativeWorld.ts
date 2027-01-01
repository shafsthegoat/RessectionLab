import {fluidRows,vectorRows,type FieldColumns} from './nativeFieldRows.ts';
import {useReference} from './referencePaths.ts';
/** Drawing what the native world does (unit D2): pure conversions from the native families' rows (FIELD ids 4, 5 and 8
 * to 13, docs/episode-stream-contract.md) into the records the renderer already draws, and the per-cell motions the
 * source surfaces follow. Nothing here is drawn for a Python episode: every input is a native row.
 *
 * LIQUID. The native fluid family holds integer quanta of each cell's open sub-samples (physics/fluid.hpp): the liquid,
 * cut and collision surfaces are one geometry. `nativeFluidBodies` turns its `fluid` (mm^3 per cell) and
 * `fluidSpeciesV1` (blood, irrigant, CSF mm^3) rows into the hydrostatic level-liquid record (`fluidBodiesV2`, revision 2
 * with the revision-4 container: each partial cell's open sub-samples from the wall rows' retained mask), so the
 * existing `LevelLiquid` draws it: each face-connected wet body is one level surface along the world's gravity, at the
 * height whose container volume below it equals the body's ledger volume (bisection on `containerDrawnVolumeMm3`, the
 * same volume law the renderer draws), clipped by the drawn cavity wall. The blood share is the body's blood over its
 * liquid. A body whose cells' own surfaces (the engine's law: floor + f (ceil - floor) of the open sub-samples along
 * gravity) spread by more than `NATIVE_LEVEL_SPREAD_MM` is not settled (the level reader then draws a thin one as a wall
 * film in the colour of its own blood share).
 *
 * WOUNDS. `nativeWounds` reads the `woundsV1` rows (current RAS position, flow, opening, pressures, sealed, seal share, burst
 * pressure, kind). The cell holding an open wound is a blood inflow cell of its liquid body, and the cavity wall draws the
 * wound as a site of its blood and clot films. The Python engine's wound emitters are never used for it.
 *
 * BODIES. A rigid body made from cells (physics/rigid.cpp `make_body_from_cells`) starts with the identity orientation
 * and its centre of mass at the density-weighted centroid of its retained sub-samples (plus the soft displacement it
 * was freed with); its row gives the current centre p and orientation q. A rest point x then sits at
 * p + R(q) (x - c0), c0 the rest centroid. The renderer computes c0 from the cells' retained sub-samples with equal
 * weights: exact when every label of the body has one density (a bone island, a scalp flap), else off by the density
 * contrast (stated, not hidden).
 *
 * SHEETS. `deformation` rows give the RAS displacement of each displaced cell centre (zero elsewhere). A vertex at rest
 * point x moves by the trilinear interpolation of the eight surrounding cell-centre displacements. */
import {containerDrawnVolumeMm3,type FluidBodiesV2,type FluidBodyV2} from './liquidLevel.ts';

export type Vec3=[number,number,number];
export interface NativeRows {keys:Int32Array;rows:Float64Array|Uint32Array;width:number}
/** The wall field's raw keyed rows (u32, `wallRowWords` per row; word 0 flags, words 1-2 the retained mask). */
export interface WallRows {keys:Int32Array;data:Uint32Array;width:number;rows:number}
export const WALL_FULL=1<<16;
/** Largest spread (mm) of the engine's per-cell liquid surfaces over a body that still counts as settled. */
export const NATIVE_LEVEL_SPREAD_MM=.5;
/** Bisection steps for a body's level (range a few cm: 2^-48 of it). */
const LEVEL_STEPS=48;

function search(keys:Int32Array,n:number,key:number){let lo=0,hi=n-1;while(lo<=hi){const m=(lo+hi)>>1,v=keys[m];if(v===key)return m;if(v<key)lo=m+1;else hi=m-1;}return -1;}
/** Rows by key (binary search over the ascending keys). */
export function rowOf(rows:NativeRows|undefined,key:number){
  if(!rows)return null;const i=search(rows.keys,rows.keys.length,key);
  return i<0?null:rows.rows.subarray(i*rows.width,(i+1)*rows.width);
}
/** The retained-sample mask words of `cell` (n^3 bits, bit (a n + b) n + c), or null when the cell has no wall row. */
export function retainedMask(wall:WallRows|undefined,cell:number,words:number):Uint32Array|null{
  if(!wall)return null;
  const i=search(wall.keys,wall.rows,cell);if(i<0)return null;
  const at=i*wall.width,out=new Uint32Array(words);
  if(wall.data[at]&WALL_FULL){for(let w=0;w<words;w++)out[w]=0xffffffff;return out;}
  for(let w=0;w<words;w++)out[w]=wall.data[at+1+w];
  return out;
}
const ijkOf=(c:number,ny:number,nz:number):Vec3=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
/** The six face neighbours, in the order the body walk visits them. */
const FACE_STEPS=[1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1];
/** Whether `retainedMask(wall, cell, words)` differs from `held` (null: no wall row), without copying the row. */
function retainedMaskChanged(wall:WallRows|undefined,cell:number,words:number,held:Uint32Array|null){
  const i=wall?search(wall.keys,wall.rows,cell):-1;
  if(i<0)return !!held;
  if(!held)return true;
  const at=i*wall!.width,full=!!(wall!.data[at]&WALL_FULL);
  for(let w=0;w<words;w++)if((full?0xffffffff:wall!.data[at+1+w])!==held[w])return true;
  return false;
}

export interface NativeFluidInput {shape:readonly number[];affine:readonly (readonly number[])[];gravityRasUnit:readonly number[]|null;
  fluid:Record<string,number>|undefined;columns?:FieldColumns;species?:NativeRows;wall?:WallRows;subSamplesPerAxis?:number;
  /** Cells holding an open wound (blood enters there). */
  inflowCells?:readonly number[]}

type FluidCell={kept:Uint32Array|null;free:number[]|null;heights:number[];floor:number;ceil:number};
/** Only the current wet support survives. A wall edit can change the
 * open slab heights even when the liquid row itself is unchanged. */
export class NativeFluidSlabs {
  private frame='';
  private cells=new Map<number,FluidCell>();
  begin(shape:readonly number[],affine:NativeFluidInput['affine'],up:Vec3,n:number){
    const frame=JSON.stringify([shape,affine,up,n]);
    const previous=frame===this.frame?this.cells:undefined;
    this.frame=frame;
    this.cells=new Map();
    return {previous,current:this.cells};
  }
}

/** The volume the slabs hold below `level`, in the same cell and height order and arithmetic as before. A module function
 * with index loops: the closure it replaces allocated about 3 MB per level search on a 226-cell pool (A12). */
function slabsHeldAt(slabs:readonly FluidCell[],capacity:number,samples:number,extent:number,n:number,level:number){
  let total=0;
  for(let s=0;s<slabs.length;s++){
    const slab=slabs[s],unit=slab.free?capacity/samples:capacity,t=slab.free?extent/n:extent,heights=slab.heights;
    for(let k=0;k<heights.length;k++)total+=unit*Math.max(0,Math.min(1,(level-heights[k])/t+.5));
  }
  return total;
}
/** The level-liquid record of the native liquid, or null (no gravity: the engine's liquid has no level then). */
export function nativeFluidBodies(input:NativeFluidInput,cache?:NativeFluidSlabs):FluidBodiesV2|null{
  const g=input.gravityRasUnit;
  if(!g||g.length!==3||!g.every(Number.isFinite))return null;
  const norm=Math.hypot(g[0],g[1],g[2]);if(!(norm>1e-9))return null;
  const up:Vec3=[-g[0]/norm,-g[1]/norm,-g[2]/norm];
  const {shape,affine}=input,[nx,ny,nz]=shape,n=input.subSamplesPerAxis??4,samples=n**3,words=Math.ceil(samples/32);
  const A=affine;
  const capacity=Math.abs(A[0][0]*(A[1][1]*A[2][2]-A[1][2]*A[2][1])-A[0][1]*(A[1][0]*A[2][2]-A[1][2]*A[2][0])+A[0][2]*(A[1][0]*A[2][1]-A[1][1]*A[2][0]));
  // The vertical extent of a cell along `up` (its parallelepiped projected): the height of a free voxel's slab.
  const extent=[0,1,2].reduce((s,c)=>s+Math.abs(up[0]*A[0][c]+up[1]*A[1][c]+up[2]*A[2][c]),0);
  const height=(i:number,j:number,k:number)=>{let s=0;for(let r=0;r<3;r++)s+=up[r]*(A[r][0]*i+A[r][1]*j+A[r][2]*k+A[r][3]);return s;};
  const wet=new Map<number,number>();
  const packed=input.columns??fluidRows(input.fluid);
  if(packed){
    for(let i=0;i<packed.keys.length;i++){
      const c=packed.keys[i],value=packed.values[i];
      if(value>0&&c>=0&&c<nx*ny*nz)wet.set(c,value);
    }
  }else for(const [key,value] of Object.entries(input.fluid??{})){const c=Number(key);if(value>0&&Number.isSafeInteger(c)&&c>=0&&c<nx*ny*nz)wet.set(c,value);}
  const blocks=cache?.begin(shape,affine,up,n);
  if(!wet.size)return {revision:2,frame:'physical-RAS-mm',upRasUnit:up,cellCapacityMm3:capacity,cellVerticalExtentMm:extent,bodies:[],containerRevision:4,subSamplesPerAxis:n};
  const inflow=new Set(input.inflowCells??[]);
  const seen=new Set<number>(),bodies:FluidBodyV2[]=[];
  const cells=[...wet.keys()].sort((a,b)=>a-b);
  for(const seed of cells){
    if(seen.has(seed))continue;
    const body:number[]=[],queue=[seed];seen.add(seed);
    while(queue.length){const c=queue.pop()!;body.push(c);const i=Math.floor(c/(ny*nz)),j=Math.floor(c/nz)%ny,k=c%nz;
      for(let e=0;e<18;e+=3){
        const p=i+FACE_STEPS[e],q=j+FACE_STEPS[e+1],r=k+FACE_STEPS[e+2];if(p<0||q<0||r<0||p>=nx||q>=ny||r>=nz)continue;
        const m=(p*ny+q)*nz+r;if(wet.has(m)&&!seen.has(m)){seen.add(m);queue.push(m);}}}
    body.sort((a,b)=>a-b);
    const slabs:FluidCell[]=[];
    let volume=0,blood=0,known=0;
    const partial:[number,number,number[]][]=[];
    let lo=Infinity,hi=-Infinity,surfLo=Infinity,surfHi=-Infinity;
    for(const c of body){
      const v=wet.get(c)!;volume+=v;
      const species=input.species,sr=species?search(species.keys,species.keys.length,c):-1;
      if(sr>=0){const R=species!.rows,o=sr*species!.width;blood+=R[o];known+=R[o]+R[o+1]+R[o+2];}
      // Compare the wall row with the held mask in place; copy it only for a slab that is rebuilt (A12).
      let slab=blocks?.previous?.get(c);
      const oldMask=slab?.kept;
      if(!slab||retainedMaskChanged(input.wall,c,words,oldMask??null)){
        const kept=retainedMask(input.wall,c,words);
        const [i,j,k]=ijkOf(c,ny,nz),h=height(i,j,k);
        const heights:number[]=[];
        let floor=h-extent/2,ceil=h+extent/2,free:number[]|null=null;
        if(kept){
          free=new Array<number>(words).fill(0);floor=Infinity;ceil=-Infinity;
          for(let a=0;a<n;a++)for(let b=0;b<n;b++)for(let d=0;d<n;d++){const bit=(a*n+b)*n+d;
            if((kept[bit>>5]>>>(bit&31))&1)continue;
            free[bit>>5]|=1<<(bit&31);
            const s=height(i+(a+.5)/n-.5,j+(b+.5)/n-.5,k+(d+.5)/n-.5);
            heights.push(s);floor=Math.min(floor,s-extent/(2*n));ceil=Math.max(ceil,s+extent/(2*n));
          }
          if(!heights.length)floor=ceil=h;
          free=free.map(w=>w>>>0);
        }else heights.push(h);
        slab={kept,free,heights,floor,ceil};
      }
      blocks?.current.set(c,slab);
      slabs.push(slab);
      const {floor,ceil,free}=slab,open=free?slab.heights.length:samples;
      if(free)partial.push([c,capacity*open/samples,free]);
      lo=Math.min(lo,floor);hi=Math.max(hi,ceil);
      // The engine's own surface of this cell (physics/fluid.hpp section 1), for the settled test.
      const cap=capacity*open/samples,f=cap>0?Math.min(1,v/cap):1;
      if(f<1){const s=floor+f*(ceil-floor);surfLo=Math.min(surfLo,s);surfHi=Math.max(surfHi,s);}
    }
    const share=known>0?blood/known:null;
    const draft:FluidBodyV2={id:bodies.length,cells:body,volumeMm3:volume,bloodShare:share,levelMm:hi,subLevelMm:null,
      settled:!(surfHi-surfLo>NATIVE_LEVEL_SPREAD_MM),bloodInflowCells:body.filter(c=>inflow.has(c)),seedCell:body[0],
      container:{subSamplesPerAxis:n,partial,volumeHeight:[],heldAtLevelMm3:null}};
    const record={revision:2 as const,frame:'physical-RAS-mm',upRasUnit:up,cellCapacityMm3:capacity,cellVerticalExtentMm:extent,bodies:[],containerRevision:4 as const,subSamplesPerAxis:n};
    // The level whose drawn container volume equals the ledger volume (monotone in the level).
    // Same cell and sub-sample order and rounding as containerDrawnVolumeMm3.
    // A fill change needs only a new plane, never 48 mask walks per cell.
    const heldAt=(level:number)=>blocks?slabsHeldAt(slabs,capacity,samples,extent,n,level):
      containerDrawnVolumeMm3(record,{...draft,levelMm:level},shape,affine)??0;
    let a=lo,b=hi;
    if(volume>=heldAt(hi))draft.levelMm=hi;
    else{for(let s=0;s<LEVEL_STEPS;s++){const m=(a+b)/2;if(heldAt(m)<volume)a=m;else b=m;}draft.levelMm=(a+b)/2;}
    draft.container!.heldAtLevelMm3=heldAt(draft.levelMm);
    bodies.push(draft);
  }
  return {revision:2,frame:'physical-RAS-mm',upRasUnit:up,cellCapacityMm3:capacity,cellVerticalExtentMm:extent,bodies,containerRevision:4,subSamplesPerAxis:n};
}

/** The wound row layout of physics/fluid.cpp (F64 x 12). */
export interface NativeWound {id:number;position:Vec3;flowMm3PerS:number;openingMm2:number;vesselMmHg:number;backMmHg:number;contactMmHg:number;
  sealed:boolean;sealShare:number;burstMmHg:number;kind:'arterial'|'venous'|'unknown'}
export function nativeWounds(rows:NativeRows|undefined):NativeWound[]{
  const out:NativeWound[]=[];if(!rows||rows.width!==12)return out;
  for(let i=0;i<rows.keys.length;i++){const r=rows.rows.subarray(12*i,12*i+12);
    out.push({id:rows.keys[i],position:[r[0],r[1],r[2]],flowMm3PerS:r[3],openingMm2:r[4],vesselMmHg:r[5],backMmHg:r[6],contactMmHg:r[7],
      sealed:r[8]>=.5,sealShare:r[9],burstMmHg:r[10],kind:r[11]===1?'arterial':r[11]===2?'venous':'unknown'});}
  return out;
}
/** The cell holding RAS point p, or -1 outside the grid. */
export function cellAt(p:readonly number[],shape:readonly number[],inverse:readonly (readonly number[])[]){
  const v=[0,1,2].map(r=>inverse[r][0]*p[0]+inverse[r][1]*p[1]+inverse[r][2]*p[2]+inverse[r][3]).map(Math.round);
  return v.every((x,a)=>x>=0&&x<shape[a])?(v[0]*shape[1]+v[1])*shape[2]+v[2]:-1;
}
export function invertAffine(A:readonly (readonly number[])[]):number[][]{
  const [a,b,c]=[A[0],A[1],A[2]];
  const m=[[b[1]*c[2]-b[2]*c[1],a[2]*c[1]-a[1]*c[2],a[1]*b[2]-a[2]*b[1]],[b[2]*c[0]-b[0]*c[2],a[0]*c[2]-a[2]*c[0],a[2]*b[0]-a[0]*b[2]],
    [b[0]*c[1]-b[1]*c[0],a[1]*c[0]-a[0]*c[1],a[0]*b[1]-a[1]*b[0]]];
  const det=a[0]*m[0][0]+a[1]*m[1][0]+a[2]*m[2][0];
  const L=m.map(row=>row.map(x=>x/det));
  return L.map(row=>[...row,-(row[0]*a[3]+row[1]*b[3]+row[2]*c[3])]);
}
/** Rigid poses: body id -> centre and unit quaternion (x, y, z, w), from `rigidBodies` (F64 x 13). */
export function nativeBodyPoses(rows:NativeRows|undefined){
  const out=new Map<number,{position:Vec3;quaternion:[number,number,number,number]}>();
  if(!rows||rows.width!==13)return out;
  for(let i=0;i<rows.keys.length;i++){const r=rows.rows.subarray(13*i,13*i+7);
    out.set(rows.keys[i],{position:[r[0],r[1],r[2]],quaternion:[r[3],r[4],r[5],r[6]]});}
  return out;
}
/** Cells that no longer hold material where they were at rest: the emptied ones and those a free body took along. The
 * same list is returned for the same fields (`view.removed` itself while no body is free), so callers may compare it. */
export function absentCells(view:{removed:number[];bodyCellsV1?:NativeRows}):number[]{
  const rows=view.bodyCellsV1;if(!rows?.keys.length)return view.removed;
  const held=absent.get(rows);if(held?.removed===view.removed)return held.cells;
  const cells=[...new Set([...view.removed,...rows.keys])].sort((a,b)=>a-b);
  absent.set(rows,{removed:view.removed,cells});return cells;
}
const absent=new WeakMap<NativeRows,{removed:number[];cells:number[]}>();
/** The source cells of a free body, ascending, and the sub-samples each still holds (low word, high word). */
export interface BodyCells {cells:Int32Array;masks:Uint32Array}
/** Body id -> its cells, from `bodyCellsV1` (U32 x 3: id, mask low, mask high). */
export function nativeBodyCells(rows:NativeRows|undefined){
  const order=new Map<number,number[]>(),out=new Map<number,BodyCells>();if(!rows||rows.width!==3)return out;
  for(let i=0;i<rows.keys.length;i++){const id=rows.rows[3*i];let list=order.get(id);if(!list)order.set(id,list=[]);list.push(i);}
  for(const [id,list] of order){
    list.sort((a,b)=>rows.keys[a]-rows.keys[b]);
    out.set(id,{cells:Int32Array.from(list,i=>rows.keys[i]),masks:Uint32Array.from(list.flatMap(i=>[rows.rows[3*i+1],rows.rows[3*i+2]]))});
  }
  return out;
}
/** Rest centre of mass of a body, voxel coordinates: the mean of its retained sub-sample centres, each weighted by the
 * density of its cell (all equal without one), as the engine places its body (`attach.cpp`, `make_body`). */
export function nativeRestCentre({cells,masks}:BodyCells,shape:readonly number[],density:(cell:number)=>number=()=>1):Vec3{
  const [,ny,nz]=shape,sum=[0,0,0];let mass=0;
  cells.forEach((c,at)=>{
    const p=ijkOf(c,ny,nz),m=density(c);
    for(let bit=0;bit<64;bit++)if(masks[2*at+(bit>>5)]>>>(bit&31)&1){
      [bit>>4,bit>>2&3,bit&3].forEach((s,a)=>{sum[a]+=m*(p[a]+(s+.5)/4-.5);});mass+=m;}
  });
  return sum.map(x=>x/(mass||1)) as Vec3;
}
/** The rigid map of a body: rest RAS point -> current RAS point, p + R(q)(x - c0), as a column-major 4x4 (three.js order). */
export function bodyMatrix(pose:{position:readonly number[];quaternion:readonly number[]},rest:readonly number[]):number[]{
  const [x,y,z,w]=pose.quaternion,s=1/Math.hypot(x,y,z,w)||1,[qx,qy,qz,qw]=[x*s,y*s,z*s,w*s];
  const R=[[1-2*(qy*qy+qz*qz),2*(qx*qy-qz*qw),2*(qx*qz+qy*qw)],[2*(qx*qy+qz*qw),1-2*(qx*qx+qz*qz),2*(qy*qz-qx*qw)],[2*(qx*qz-qy*qw),2*(qy*qz+qx*qw),1-2*(qx*qx+qy*qy)]];
  const t=[0,1,2].map(r=>pose.position[r]-(R[r][0]*rest[0]+R[r][1]*rest[1]+R[r][2]*rest[2]));
  return [R[0][0],R[1][0],R[2][0],0,R[0][1],R[1][1],R[2][1],0,R[0][2],R[1][2],R[2][2],0,t[0],t[1],t[2],1];
}
export function applyMatrix(m:readonly number[],p:readonly number[]):Vec3{
  return [m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12],m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13],m[2]*p[0]+m[6]*p[1]+m[10]*p[2]+m[14]];
}

// A native tick unit replaces its moved-cell array on edits. Index it once
// for both film and effect readers. Unregistered (possibly mutable) inputs
// retain the ordinary fresh Map semantics.
type Moves=ReadonlyArray<readonly [number,number]>;
const nativeMoves=new WeakMap<Moves,ReadonlyMap<number,number>>();
export function indexNativeMoves(rows:Moves){
  if(!nativeMoves.has(rows))nativeMoves.set(rows,new Map(rows));
}
export function movedDestinations(rows:Moves):ReadonlyMap<number,number>{
  return nativeMoves.get(rows)??new Map(rows);
}

// The view owns its rows, while the consumer buffers are reused on the next delivery. Share a
// snapshot of just their numeric keys across the native sheet and registered surface readers.
const rowKeys=new WeakMap<object,Int32Array>();
export function indexNativeDisplacements(rows:object,keys:Int32Array,count:number){
  if(!vectorRows(rows))rowKeys.set(rows,keys.slice(0,count));
}
export function displacementKeys(rows:object|undefined){
  return rows ? vectorRows(rows)?.keys??rowKeys.get(rows)??Object.keys(rows).map(Number) : [];
}

/** Persistent cell -> row pages for `NativeDeformation` (R1). A stale entry is harmless: each lookup checks the row's
 * own key against the cell and the row against this unit's count, so nothing is cleared between units. */
export class DeformationIndex {
  pages:(Int32Array|undefined)[]=[];
  keys=new Int32Array(0);
  values=new Float64Array(0);
  count=0;
  reserve(n:number){
    if(this.keys.length<n){const size=Math.max(n,2*this.keys.length,256);this.keys=new Int32Array(size);this.values=new Float64Array(3*size);}
    this.count=0;
  }
  add(cell:number,x:number,y:number,z:number){
    const row=this.count++,k=3*row;
    this.keys[row]=cell;this.values[k]=x;this.values[k+1]=y;this.values[k+2]=z;
    (this.pages[cell>>>8]??=new Int32Array(256).fill(-1))[cell&255]=row;
  }
  /** The row of `cell` in this unit, or -1. */
  row(cell:number){
    const page=this.pages[cell>>>8];if(!page)return -1;
    const row=page[cell&255];
    return row>=0&&row<this.count&&this.keys[row]===cell?row:-1;
  }
}

/** The deformation field: cell -> RAS displacement of its centre (cells without a row are at rest). */
export class NativeDeformation {
  readonly cells:Map<number,Vec3>;
  private readonly shape:readonly number[];
  readonly rowCount:number;
  /** With an index, `at` reads rows through typed pages instead of the map (same values and order). */
  private readonly index?:DeformationIndex;
  constructor(rows:Record<string,readonly number[]>|undefined,shape:readonly number[],include?:(cell:number)=>boolean,index?:DeformationIndex){
    this.shape=shape;
    this.cells=new Map();
    const keys=displacementKeys(rows),packed=vectorRows(rows);
    this.rowCount=keys.length;
    for(const cell of keys){
      if(include&&!include(cell))continue;
      if(packed)this.cells.set(cell,packed.read(cell,[0,0,0])!);
      else{
        const v=rows![cell];
        this.cells.set(cell,[v[0],v[1],v[2]]);
      }
    }
    if(index){
      index.reserve(this.cells.size);
      for(const [cell,d] of this.cells)index.add(cell,d[0],d[1],d[2]);
      this.index=index;
    }
  }
  get empty(){return this.cells.size===0;}
  private lastTissue?: (cell: number) => boolean;
  private readonly blocks = new Map<number, number>();
  private rowBlocks = new Int32Array(0);
  private blockStart = 0;
  /** One membership and row lookup per lattice corner of each distinct half-cell stencil.
   * Row ids refer to this publication only. -2 is missing tissue, -1 is tissue at rest. */
  gatherStencil(x:readonly number[], tissue?:(cell:number)=>boolean) {
    if(!this.index || originalStencil)return false;
    const base=this.nearBase,[nx,ny,nz]=this.shape;
    for(let c=0;c<3;c++){
      base[c]=Math.floor(x[c]-.5);
      if(Math.floor(x[c]+.5)+1-base[c]>2)return false;
    }
    if(this.lastTissue!==tissue){this.lastTissue=tissue;this.blocks.clear();}
    // inBox admits coordinates up to 1.5 voxels outside the grid. Include those
    // bases in the stride so opposite faces never alias, even on a one-cell axis.
    const key=((base[0]+2)*(ny+4)+base[1]+2)*(nz+4)+base[2]+2;
    let first=this.blocks.get(key);
    if(first===undefined){
      first=27*this.blocks.size;
      if(first+27>this.rowBlocks.length){
        const grown=new Int32Array(Math.max(27*128,this.rowBlocks.length*2));
        grown.set(this.rowBlocks);
        this.rowBlocks=grown;
      }
      for(let i=0;i<27;i++){
        const a=base[0]+Math.floor(i/9),b=base[1]+Math.floor(i/3)%3,c=base[2]+i%3;
        const cell=(a*ny+b)*nz+c;
        this.rowBlocks[first+i]=a<0||b<0||c<0||a>=nx||b>=ny||c>=nz||(tissue&&!tissue(cell))?-2:this.index.row(cell);
      }
      this.blocks.set(key,first);
    }
    this.blockStart=first;
    return true;
  }
  /** Read the centre or one of the six ±0.5 differences after gatherStencil. Same
   * corner order and per-component arithmetic as at(), including tissue at rest. */
  atStencil(p:readonly number[],out:Vec3,member:boolean){
    const rows=this.rowBlocks,v=this.index!.values,base=this.nearBase;
    const i0=Math.floor(p[0]),j0=Math.floor(p[1]),k0=Math.floor(p[2]);
    const x=p[0]-i0,y=p[1]-j0,z=p[2]-k0,start=this.blockStart+(i0-base[0])*9+(j0-base[1])*3+k0-base[2];
    let dx=0,dy=0,dz=0,total=0;
    // Four pairs of neighbours in the contiguous z direction. The other
    // two strides in the 3×3×3 block are 3 and 9.
    for(let i=0;i<4;i++){
      const at=start+cornerPairs[i],xy=(i&2?x:1-x)*(i&1?y:1-y);
      const a=rows[at],b=rows[at+1];
      if(a!==-2){
        const w=xy*(1-z);total+=w;
        if(a>=0){dx+=w*v[3*a];dy+=w*v[3*a+1];dz+=w*v[3*a+2];}
      }
      if(b!==-2){
        const w=xy*z;total+=w;
        if(b>=0){dx+=w*v[3*b];dy+=w*v[3*b+1];dz+=w*v[3*b+2];}
      }
    }
    if(member&&total>0&&total<1){dx/=total;dy/=total;dz/=total;}
    out[0]=dx;out[1]=dy;out[2]=dz;
    return out;
  }
  /** The displacement at continuous voxel index p (cell centres at integers): trilinear over the eight centres. With
   * `tissue`, only the centres of cells of the vertex's own tissue count (a cell of that tissue without a row is at
   * rest), renormalised by their weights: air, kerf and other layers beside a sheet carry no displacement of its tissue
   * and must not pull its surface back to rest. */
  at(p:readonly number[],out:Vec3=[0,0,0],tissue?:(cell:number)=>boolean):Vec3{
    out[0]=out[1]=out[2]=0;if(!this.cells.size)return out;
    // Locals instead of small arrays per call (A12): the same floors, fractions and weights.
    const shape=this.shape,nx=shape[0],ny=shape[1],nz=shape[2],f0=Math.floor(p[0]),f1=Math.floor(p[1]),f2=Math.floor(p[2]);
    const index=this.index;
    const t0=p[0]-f0,t1=p[1]-f1,t2=p[2]-f2;
    let total=0;
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      const i=f0+a,j=f1+b,k=f2+c;if(i<0||j<0||k<0||i>=nx||j>=ny||k>=nz)continue;
      const cell=(i*ny+j)*nz+k;
      if(tissue&&!tissue(cell))continue;
      const w=(a?t0:1-t0)*(b?t1:1-t1)*(c?t2:1-t2);total+=w;
      if(index){
        const row=index.row(cell);if(row<0)continue;
        const v=index.values,r=3*row;
        out[0]+=w*v[r];out[1]+=w*v[r+1];out[2]+=w*v[r+2];continue;
      }
      const d=this.cells.get(cell);if(!d)continue;
      out[0]+=w*d[0];out[1]+=w*d[1];out[2]+=w*d[2];}
    if(tissue&&total>0&&total<1){out[0]/=total;out[1]/=total;out[2]/=total;}
    return out;
  }
  // R1: the six gradient samples of one moved vertex (x ± h on each axis) read only the 3 × 3 × 3 cells from
  // floor(x - h). Gather their membership and rows once; each sample then runs `at`'s loop on the block, in the
  // same order with the same weights. A sample whose corners leave the block (rounding) uses `at` itself.
  private readonly nearFlag=new Uint8Array(27);
  private readonly nearValue=new Float64Array(81);
  private readonly nearBase=[0,0,0];
  /** Fill the block for gradient samples around x (rows through the index only). False when it cannot be used. */
  gatherNear(x:readonly number[],h:number,tissue?:(cell:number)=>boolean){
    const index=this.index;
    if(!index||!this.cells.size)return false;
    const shape=this.shape,nx=shape[0],ny=shape[1],nz=shape[2],base=this.nearBase,flag=this.nearFlag,value=this.nearValue;
    for(let c=0;c<3;c++){
      base[c]=Math.floor(x[c]-h);
      if(Math.floor(x[c]+h)+1-base[c]>2)return false;
    }
    let at=0;
    for(let a=0;a<3;a++)for(let b=0;b<3;b++)for(let c=0;c<3;c++,at++){
      const i=base[0]+a,j=base[1]+b,k=base[2]+c;
      if(i<0||j<0||k<0||i>=nx||j>=ny||k>=nz){flag[at]=0;continue;}
      const cell=(i*ny+j)*nz+k;
      if(tissue&&!tissue(cell)){flag[at]=0;continue;}
      const row=index.row(cell);
      if(row<0){flag[at]=1;continue;}
      const v=index.values,r=3*row;
      flag[at]=2;value[3*at]=v[r];value[3*at+1]=v[r+1];value[3*at+2]=v[r+2];
    }
    return true;
  }
  /** `at(p, out, tissue)` from the gathered block: the same floors, weights, skips, order and renormalisation. */
  atNear(p:readonly number[],out:Vec3,tissue:boolean):Vec3|null{
    out[0]=out[1]=out[2]=0;
    const base=this.nearBase,flag=this.nearFlag,value=this.nearValue;
    const f0=Math.floor(p[0]),f1=Math.floor(p[1]),f2=Math.floor(p[2]);
    const l0=f0-base[0],l1=f1-base[1],l2=f2-base[2];
    if(l0<0||l1<0||l2<0||l0>1||l1>1||l2>1)return null;
    const t0=p[0]-f0,t1=p[1]-f1,t2=p[2]-f2;
    let total=0;
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      const at=((l0+a)*3+l1+b)*3+l2+c,state=flag[at];
      if(!state)continue;
      const w=(a?t0:1-t0)*(b?t1:1-t1)*(c?t2:1-t2);total+=w;
      if(state===1)continue;
      const r=3*at;
      out[0]+=w*value[r];out[1]+=w*value[r+1];out[2]+=w*value[r+2];
    }
    if(tissue&&total>0&&total<1){out[0]/=total;out[1]/=total;out[2]/=total;}
    return out;
  }
  /** Whether any displaced cell lies within one cell of the voxel box [lo, hi] (a sheet there must be posed). */
  touches(lo:readonly number[],hi:readonly number[]){
    const [,ny,nz]=this.shape;
    for(const c of this.cells.keys()){const i=Math.floor(c/(ny*nz)),j=Math.floor(c/nz)%ny,k=c%nz;
      if(i>=lo[0]-1&&i<=hi[0]+1&&j>=lo[1]-1&&j<=hi[1]+1&&k>=lo[2]-1&&k<=hi[2]+1)return true;}
    return false;
  }
}

// --- posing the source sheets, their clipped edges and the cut walls (stages 2 and 3) ------------------------------
/** Rest positions and normals (voxel space) of a posed geometry. `posePialPatch` copies every attribute of the sheet
 * it clips, so a patch built from a posed sheet inherits its rest coordinates by the same face and barycentric weights. */
export const REST_POSITION='nativeRestVoxel',REST_NORMAL='nativeRestNormal';
type M3=number[];   // row-major 3x3
export function inv3(m:M3):M3{return inv3Into(m,new Array(9));}
function inv3Into(m:M3,out:M3):M3{
  const a=m[0],b=m[1],c=m[2],d=m[3],e=m[4],f=m[5],g=m[6],h=m[7],i=m[8],A=e*i-f*h,B=-(d*i-f*g),C=d*h-e*g,det=a*A+b*B+c*C;
  out[0]=A/det;out[1]=-(b*i-c*h)/det;out[2]=(b*f-c*e)/det;out[3]=B/det;out[4]=(a*i-c*g)/det;out[5]=-(a*f-c*d)/det;
  out[6]=C/det;out[7]=-(a*h-b*g)/det;out[8]=(a*e-b*d)/det;
  return out;
}
/** Everything a pass needs, in voxel space. */
export interface NativePose {shape:readonly number[];L:M3;Linv:M3;deformation:NativeDeformation;
  /** Voxel box (inclusive, grown by one cell) outside which nothing moves. */
  deformBox:[Vec3,Vec3]|null;
  /** Sheets of one tissue rule share this pose's support bins (R1). */
  shareBins?:boolean;
  /** What separates this pose from the one before it, so a sheet posed there revisits only these bins. */
  changes?:PoseChanges}
/** `from` and `serial` number two consecutive poses; `bins` holds every vertex the difference can reach. */
export interface PoseChanges {from:number;serial:number;bins:ReadonlySet<number>}
let poseSerial=0;
/** The displacements and missing cells of the last pose. A vertex reads only the rows and the tissue of the cells
 * within its stencil, so cells that kept both leave it exactly where it is. */
export class PoseHistory {
  private serial=0;
  private rules:readonly unknown[]=[];
  private rows:ReadonlyMap<number,Vec3>=new Map();
  private absent:readonly number[]=[];
  private gone:ReadonlySet<number>=new Set();
  /** Number this pose and report what changed since the last; undefined when `rules` (what else decides a cell's
   * tissue) differ, so that every sheet is posed whole. */
  advance(deformation:NativeDeformation,absent:readonly number[],rules:readonly unknown[],shape:readonly number[]):PoseChanges{
    const from=this.serial&&rules.length===this.rules.length&&rules.every((r,i)=>r===this.rules[i])?this.serial:0;
    const bins=new Set<number>(),[,ny,nz]=shape,rows=deformation.cells,prior=this.rows;
    const gone=absent===this.absent?this.gone:new Set(absent);
    if(from){
      for(const [cell,d] of rows){
        const was=prior.get(cell);
        if(!was||!Object.is(was[0],d[0])||!Object.is(was[1],d[1])||!Object.is(was[2],d[2]))addSupport(bins,cell,ny,nz);
      }
      for(const cell of prior.keys())if(!rows.has(cell))addSupport(bins,cell,ny,nz);
      if(gone!==this.gone){
        for(const cell of gone)if(!this.gone.has(cell))addSupport(bins,cell,ny,nz);
        for(const cell of this.gone)if(!gone.has(cell))addSupport(bins,cell,ny,nz);
      }
    }
    this.rules=rules;this.rows=rows;this.absent=absent;this.gone=gone;
    return {from,serial:this.serial=++poseSerial,bins};
  }
  /** A pose that was not numbered came between. */
  reset(){this.serial=0;}
}
export function nativePose(shape:readonly number[],affine:readonly (readonly number[])[],deformation:NativeDeformation):NativePose{
  const L=[affine[0][0],affine[0][1],affine[0][2],affine[1][0],affine[1][1],affine[1][2],affine[2][0],affine[2][1],affine[2][2]];
  const [,ny,nz]=shape;let lo:Vec3=[Infinity,Infinity,Infinity],hi:Vec3=[-Infinity,-Infinity,-Infinity],any=false;
  for(const c of deformation.cells.keys()){any=true;const p=ijkOf(c,ny,nz);for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]-1);hi[a]=Math.max(hi[a],p[a]+1);}}
  return {shape,L,Linv:inv3(L),deformation,deformBox:any?[lo,hi]:null};
}
const inBox=(b:[Vec3,Vec3]|null,x:number,y:number,z:number)=>!!b&&x>=b[0][0]-.5&&x<=b[1][0]+.5&&y>=b[0][1]-.5&&y<=b[1][1]+.5&&z>=b[0][2]-.5&&z<=b[1][2]+.5;
/** Math.hypot of three numbers by V8's own algorithm (largest magnitude, Kahan-summed squares of the ratios),
 * written out so the hot pose loop does not box three doubles into the builtin each call (R1). Identical results
 * to Math.hypot on Node 22's and Electron 44's V8 over 20 million random and edge triples (`hypot3` test).
 * `native-math-hypot` calls the builtin. */
const builtinHypot=useReference('native-math-hypot');
export function hypot3(a:number,b:number,c:number){
  if(builtinHypot)return Math.hypot(a,b,c);
  const x=Math.abs(a),y=Math.abs(b),z=Math.abs(c);
  if(x===Infinity||y===Infinity||z===Infinity)return Infinity;
  if(x!==x||y!==y||z!==z)return NaN;
  let max=x;if(y>max)max=y;if(z>max)max=z;
  if(max===0)return 0;
  let sum=0,comp=0,n=x/max,s=n*n-comp,p=sum+s;
  comp=(p-sum)-s;sum=p;
  n=y/max;s=n*n-comp;p=sum+s;comp=(p-sum)-s;sum=p;
  n=z/max;s=n*n-comp;p=sum+s;comp=(p-sum)-s;sum=p;
  return Math.sqrt(sum)*max;
}
const originalStencil=useReference('native-sheet-stencil');
const cornerPairs=new Int32Array([0,3,9,12]);
const scratch={d:[0,0,0] as Vec3,a:[0,0,0] as Vec3,b:[0,0,0] as Vec3,p:[0,0,0],J:[1,0,0,0,1,0,0,0,1] as M3,Ji:[0,0,0,0,0,0,0,0,0] as M3};
/** A tissue that never deforms (bone; a freed piece of it is a body of its own, `freeBodies.ts`). */
export const NO_TISSUE=(_cell:number)=>false;
/** One vertex: its posed voxel position and normal (out), and whether it moved. */
export function poseVertex(pose:NativePose,x:readonly number[],n:readonly number[],out:number[],outN:number[],tissue?:(cell:number)=>boolean){
  out[0]=x[0];out[1]=x[1];out[2]=x[2];outN[0]=n[0];outN[1]=n[1];outN[2]=n[2];
  if(!inBox(pose.deformBox,x[0],x[1],x[2])||tissue===NO_TISSUE)return false;
  // Scratch arrays instead of a dozen small arrays per vertex (A12); every value is computed as before.
  const field=pose.deformation,member=!!tissue,fast=pose.shareBins&&field.gatherStencil(x,tissue);
  const d=fast?field.atStencil(x,scratch.d,member):field.at(x,scratch.d,tissue),Li=pose.Linv;
  const dv0=Li[0]*d[0]+Li[1]*d[1]+Li[2]*d[2],dv1=Li[3]*d[0]+Li[4]*d[1]+Li[5]*d[2],dv2=Li[6]*d[0]+Li[7]*d[1]+Li[8]*d[2];
  if(!(Math.abs(dv0)+Math.abs(dv1)+Math.abs(dv2)>0))return false;
  out[0]+=dv0;out[1]+=dv1;out[2]+=dv2;
  // Normals follow the deformation: n' = J^-T n with J = I + grad u (central differences over half a cell).
  const h=.5,J=scratch.J,p=scratch.p;
  J[0]=1;J[1]=0;J[2]=0;J[3]=0;J[4]=1;J[5]=0;J[6]=0;J[7]=0;J[8]=1;p[0]=x[0];p[1]=x[1];p[2]=x[2];
  const near=!fast&&field.gatherNear(x,h,tissue);
  for(let c=0;c<3;c++){
    p[c]=x[c]+h;const a=fast?field.atStencil(p,scratch.a,member):(near&&field.atNear(p,scratch.a,member))||field.at(p,scratch.a,tissue);
    p[c]=x[c]-h;const b=fast?field.atStencil(p,scratch.b,member):(near&&field.atNear(p,scratch.b,member))||field.at(p,scratch.b,tissue);p[c]=x[c];
    for(let r=0;r<3;r++)J[3*r+c]+=(Li[3*r]*(a[0]-b[0])+Li[3*r+1]*(a[1]-b[1])+Li[3*r+2]*(a[2]-b[2]))/(2*h);
  }
  const Ji=inv3Into(J,scratch.Ji);
  for(let r=0;r<3;r++)outN[r]=Ji[r]*n[0]+Ji[3+r]*n[1]+Ji[6+r]*n[2];
  const l=hypot3(outN[0],outN[1],outN[2])||1;outN[0]/=l;outN[1]/=l;outN[2]/=l;
  return true;
}
// Bucket rest vertices once, including the seam vertices of newly clipped patches. Trilinear interpolation
// reaches one cell from a centre, and the normal stencil another half cell.
const sheetBin=(x:number)=>Math.floor(x/4);
const sheetKey=(x:number,y:number,z:number)=>x+4096*(y+4096*z);
interface SheetIndex {
  rest:Float32Array;
  normal?:Float32Array;
  bins:Map<number,number[]>;
  active:Set<number>;
  /** Moved vertices per bin and in all, the pose they belong to, and the arrays and versions it left. */
  counts:Map<number,number>;
  moved:number;
  serial:number;
  drawn:unknown[];
}
const wholeSheets=useReference('native-whole-sheets');
const drawnState=(...attributes:unknown[])=>attributes.flatMap(a=>[(a as {array?:unknown}|undefined)?.array,(a as {version?:number}|undefined)?.version]);
const sheetIndices=new WeakMap<import('three').BufferGeometry,SheetIndex>();
const sharedBins=new WeakMap<NativePose,Map<((cell:number)=>boolean)|undefined,Set<number>>>();
/** The bins of one pose and tissue rule are the same for every sheet of that rule: build them once per pose (R1).
 * The returned set is never mutated by its readers. */
function sheetBins(pose:NativePose|null,tissue?: (cell:number)=>boolean){
  if(!pose||!pose.shareBins)return sheetBinsOf(pose,tissue);
  let byRule=sharedBins.get(pose);
  if(!byRule)sharedBins.set(pose,byRule=new Map());
  let bins=byRule.get(tissue);
  if(!bins)byRule.set(tissue,bins=sheetBinsOf(pose,tissue));
  return bins;
}
function sheetBinsOf(pose:NativePose|null,tissue?: (cell:number)=>boolean){
  const bins=new Set<number>();
  if(!pose)return bins;
  const [,ny,nz]=pose.shape;
  if(tissue!==NO_TISSUE)for(const cell of pose.deformation.cells.keys())if(!tissue||tissue(cell))addSupport(bins,cell,ny,nz);
  return bins;
}
function addSupport(bins:Set<number>,cell:number,ny:number,nz:number){
  const [x,y,z]=ijkOf(cell,ny,nz);
  for(let i=sheetBin(x-1.5);i<=sheetBin(x+1.5);i++)
    for(let j=sheetBin(y-1.5);j<=sheetBin(y+1.5);j++)
      for(let k=sheetBin(z-1.5);k<=sheetBin(z+1.5);k++)bins.add(sheetKey(i,j,k));
}

/** Pose a geometry in place from its rest attributes (created from its current positions on first use).
 * Evaluate all current support and restore prior support that left it, in the same installation. */
export function poseNativeGeometry(geometry:import('three').BufferGeometry,pose:NativePose|null,make:(array:Float32Array)=>import('three').BufferAttribute,
  tissue?:(cell:number)=>boolean){
  const position=geometry.getAttribute('position'),normal=geometry.getAttribute('normal');
  if(!position)return 0;
  const next=sheetBins(pose,tissue);
  let rest=geometry.getAttribute(REST_POSITION),restN=geometry.getAttribute(REST_NORMAL);
  const inherited=!!rest;
  if(!rest){
    if(!next.size)return 0;
    rest=make(Float32Array.from(position.array as Float32Array));geometry.setAttribute(REST_POSITION,rest);
    if(normal){restN=make(Float32Array.from(normal.array as Float32Array));geometry.setAttribute(REST_NORMAL,restN);}
  }
  const P=position.array as Float32Array,N=normal?.array as Float32Array|undefined,R=rest.array as Float32Array,RN=restN?.array as Float32Array|undefined;
  let index=sheetIndices.get(geometry);
  if(!index||index.rest!==R||index.normal!==RN){
    const bins=new Map<number,number[]>();
    for(let i=0;i<R.length;i+=3){
      const key=sheetKey(sheetBin(R[i]),sheetBin(R[i+1]),sheetBin(R[i+2]));
      let list=bins.get(key);
      if(!list)bins.set(key,list=[]);
      list.push(i);
    }
    // A new patch can inherit posed coordinates as well as rest attributes. Restore all of it once.
    index={rest:R,normal:RN,bins,active:new Set(inherited?bins.keys():[]),counts:new Map(),moved:0,serial:0,drawn:[]};
    sheetIndices.set(geometry,index);
  }
  // Visit the union of the prior and current support. A shared current set is read only (R1); the
  // per-vertex result does not depend on the visiting order.
  const prior=index.active,shared=!!pose?.shareBins;
  index.active=next;
  const x=[0,0,0],n=[0,0,1],o=[0,0,0],on=[0,0,0];
  const counts=index.counts;
  let lo=P.length,hi=0;
  const visitKey=(key:number)=>{
    const list=index.bins.get(key);
    if(!list)return;
    let moved=0;
    for(const i of list){
      x[0]=R[i];x[1]=R[i+1];x[2]=R[i+2];
      if(RN){n[0]=RN[i];n[1]=RN[i+1];n[2]=RN[i+2];}
      const m=pose&&next.has(key)&&poseVertex(pose,x,n,o,on,tissue);
      if(m)moved++;
      for(let j=0;j<3;j++){
        const p=Math.fround(m?o[j]:x[j]),q=Math.fround(m?on[j]:n[j]);
        if(Object.is(P[i+j],p)&&(!N||!RN||Object.is(N[i+j],q)))continue;
        P[i+j]=p;
        if(N&&RN)N[i+j]=q;
        lo=Math.min(lo,i);hi=Math.max(hi,i+3);
      }
    }
    index.moved+=moved-(counts.get(key)??0);
    if(moved)counts.set(key,moved);else counts.delete(key);
  };
  const changes=wholeSheets?undefined:pose?.changes;
  if(changes&&changes.from&&index.serial===changes.from&&drawnState(position,normal).every((v,i)=>v===index.drawn[i])){
    for(const key of changes.bins)visitKey(key);
  }else if(shared){
    for(const key of next)visitKey(key);
    for(const key of prior)if(!next.has(key))visitKey(key);
  }else{
    for(const key of next)prior.add(key);
    for(const key of prior)visitKey(key);
  }
  if(hi>lo)markWritten(geometry,[position,normal],lo,hi);
  index.serial=changes?.serial??0;
  index.drawn=drawnState(position,normal);
  return index.moved;
}
/** Upload the written range of a posed geometry's attributes. */
export function markWritten(geometry:import('three').BufferGeometry,
  attributes:readonly (import('three').BufferAttribute|import('three').InterleavedBufferAttribute|undefined)[],lo:number,hi:number,sphere=true){
  // Include pending writes on an invisible sheet until Three uploads it.
  for(const attr of attributes){
    if(!attr)continue;
    if('addUpdateRange' in attr){
      for(const r of attr.updateRanges){lo=Math.min(lo,r.start);hi=Math.max(hi,r.start+r.count);}
      attr.clearUpdateRanges();
      attr.addUpdateRange(lo,hi-lo);
    }
    (attr as import('three').BufferAttribute).needsUpdate=true;
  }
  if(sphere)geometry.computeBoundingSphere();
}
/** Another law poses this geometry from now on (`softField.ts`). */
export function forgetNativePose(geometry:import('three').BufferGeometry){sheetIndices.delete(geometry);}

/** Display only. The native temperature row holds °C, accumulated degree-seconds above 37 °C and time at
 * or above 47 °C. Do not turn long, mild warming into char. Ω is independently published by the fluid family. */
export function thermalTone(celsius: number, degreeSeconds: number, seconds47: number, omega: number) {
  const ramp = (v: number) => Math.min(1, Math.max(0, v));
  return Math.max(.5 * ramp((celsius - 47) / 23),
    seconds47 > 0 ? ramp((degreeSeconds - 20) / 160) : 0,
    omega >= 1 ? .5 + .5 * ramp((omega - 1) / 2) : 0);
}

/** Tight RG8 box in rest voxels, zero border for linear filtering. Separate channels keep adjacent sheets
 * from picking up each other's bone / soft-tissue finishes. No volume for empty or below-threshold fields. */
export function nativeHeatBox(shape: readonly number[], bone: (cell: number) => boolean,
  temperature?: NativeRows, coagulation?: NativeRows) {
  const tones = new Map<number, number>();
  const add = (cell: number, tone: number) => {
    const value = Math.round(255 * tone);
    if (value > (tones.get(cell) ?? 0)) tones.set(cell, value);
  };
  temperature?.keys.forEach((cell, i) => {
    const t = temperature.rows, j = i * temperature.width;
    add(cell, thermalTone(t[j], t[j + 1], t[j + 2], 0));
  });
  coagulation?.keys.forEach((cell, i) => add(cell, thermalTone(0, 0, 0, coagulation.rows[i])));
  if (!tones.size) return null;
  const origin = [...shape], high = [0, 0, 0];
  for (const cell of tones.keys()) {
    const p = ijkOf(cell, shape[1], shape[2]);
    for (let i = 0; i < 3; i++) {
      origin[i] = Math.min(origin[i], p[i] - 1);
      high[i] = Math.max(high[i], p[i] + 1);
    }
  }
  const size = high.map((h, i) => h - origin[i] + 1);
  const data = new Uint8Array(2 * size[0] * size[1] * size[2]);
  for (const [cell, value] of tones) {
    const [x, y, z] = ijkOf(cell, shape[1], shape[2]);
    const index = x - origin[0] + size[0] * (y - origin[1] + size[1] * (z - origin[2]));
    data[2 * index + Number(bone(cell))] = value;
  }
  return {origin, size, data};
}
