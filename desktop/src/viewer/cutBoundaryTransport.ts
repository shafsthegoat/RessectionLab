import {nativeTileAtlas,syncNativeTile} from './nativeDisplacement.ts';
import {useReference} from './referencePaths.ts';
/** Display transport of the documented retained cut support, in source IJK and RAS mm. */
import * as THREE from 'three';
import {sampleBrainShiftGrid,WallBackgroundShift,type BrainShiftGrid,type WallBackgroundShiftPacket} from './brainShiftField.ts';
import type {Affine,Point3,Shape3} from './coordinates';
import type {ChunkVertices} from './fieldWallGeometry.ts';

export interface CutBoundaryTransportPacket {
  schema:'resectionlab.cut-boundary-transport.v1';
  sceneId:string;
  originIndex:Point3;
  elementCounts:Shape3;
  cellsPerElement:number;
  motionBoundMm:number;
  owners:Array<[source:number,element:number]>;
  elements:Array<[element:number,cornerOffsetsRasMm:number[]]>;
  backgroundShift?:WallBackgroundShiftPacket;
  pieceIndexBase?:number;
  splitBlocks?:Array<[pieces:number[],labelsI16LE:string]>;
}

const SUPPORT_MM = .75;
const cartesian = (i:number,[,ny,nz]:Shape3):Point3 =>
  [Math.floor(i/(ny*nz)),Math.floor(i/nz)%ny,i%nz];
const flatten = (x:number,y:number,z:number,[,ny,nz]:Shape3) => (x*ny+y)*nz+z;
const finiteTriple = (value:unknown):value is Point3 =>
  Array.isArray(value)&&value.length===3&&value.every(Number.isSafeInteger);
const roundEven = (x:number) => {
  const lower=Math.floor(x);
  return x-lower===.5?lower+(lower%2!==0?1:0):Math.round(x);
};
export function latticeOwner(point:Point3,n:number,shape:readonly number[]) {
  const [x,y,z]=point.map((v,a)=>Math.floor(Math.max(0,Math.min(n*shape[a]-1,roundEven((v+.5)*n-.5)))/n));
  return (x*shape[1]+y)*shape[2]+z;
}

type SplitBlock = {side:number;labels:Int16Array;pieces:Element[]};
type Element = {block:number;low:Point3;corners:Float64Array;split?:SplitBlock;piece?:number};
type RetainedFace = {axis:number;low:Point3;high:Point3};
type Carrier = {voxel:Point3;n:number;mask?:number[]};
type SupportFace = {owner:number;point:Point3;face?:RetainedFace;carrier?:Carrier};
export type RestCutSupport = SupportFace & {coincident?:SupportFace[]};
// Identical to surgical_removal_field._TETRAHEDRA and _TETRA_REST_SIGNS.
const RETAINED_TETS = [[0,1,3,7],[0,1,5,7],[0,2,3,7],[0,2,6,7],[0,4,5,7],[0,4,6,7]];
const REST_TET_SIGNS = [-1,1,1,-1,-1,1];

/**
 * Each owner selects one element, so physically severed nodes are never
 * averaged across sheets. Offset vectors in the view are already composed.
 */
export class CutBoundaryTransport {
  readonly low:Point3;
  readonly high:Point3;
  readonly packet:CutBoundaryTransportPacket;
  readonly background?:WallBackgroundShift;
  private readonly shape:Shape3;
  private readonly owners:Map<number,Element>;
  private readonly validated=new WeakMap<Carrier,boolean>();
  private constructor(packet:CutBoundaryTransportPacket,owners:Map<number,Element>,shape:Shape3,background?:WallBackgroundShift){
    this.packet=packet;
    this.owners=owners;
    this.background=background;
    this.shape=shape;
    this.low=packet.originIndex.map(v=>v-.5) as Point3;
    this.high=this.low.map((v,a)=>v+packet.elementCounts[a]*packet.cellsPerElement) as Point3;
  }

  owns(owner:number) { return this.owners.has(owner); }

  static decode(value:CutBoundaryTransportPacket|undefined,sceneId:string,shape:Shape3,affine:Affine) {
    if(!value||value.schema!=='resectionlab.cut-boundary-transport.v1'||value.sceneId!==sceneId||
      !finiteTriple(value.originIndex)||!finiteTriple(value.elementCounts)||value.elementCounts.some(v=>v<=0)||
      ![1,2,4].includes(value.cellsPerElement)||!Number.isFinite(value.motionBoundMm)||value.motionBoundMm<0||
      !Array.isArray(value.elements)||!Array.isArray(value.owners))return undefined;
    const dims=value.elementCounts, n=value.cellsPerElement, size=dims[0]*dims[1]*dims[2];
    const splitting=value.backgroundShift!==undefined&&value.splitBlocks!==undefined;
    const base=splitting?value.pieceIndexBase??0:1, side=Math.round(Math.cbrt(base));
    if(!Number.isSafeInteger(size*base)||value.elements.length>size*base||value.owners.length>size*n**3||
      (splitting&&(!Array.isArray(value.splitBlocks)||value.splitBlocks.length>size||
        side!==n*(value.backgroundShift?.subSamplesPerAxis??0)||side**3!==base||side<2||side>32)))return undefined;
    const matrix=new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().fromArray(affine.flat()).transpose());
    if(!matrix.determinant())return undefined;
    const inverse=matrix.invert(), delta=new THREE.Vector3(), elements=new Map<number,Element>();
    const background=value.backgroundShift===undefined?undefined:
      WallBackgroundShift.decode(value.backgroundShift,value.originIndex,shape,n,inverse,value.motionBoundMm);
    if(value.backgroundShift!==undefined&&!background)return undefined;
    for(const row of value.elements){
      if(!Array.isArray(row)||row.length!==2)return undefined;
      const [id,mm]=row;
      const block=id<0?Math.floor((-id-1)/base):id;
      if(!Number.isSafeInteger(id)||id<0&&!splitting||block>=size||elements.has(id)||
        !Array.isArray(mm)||mm.length!==24||!mm.every(Number.isFinite))return undefined;
      const ijk=cartesian(block,dims), low=ijk.map((v,a)=>value.originIndex[a]+n*v-.5) as Point3;
      const corners=new Float64Array(24);
      for(let i=0;i<24;i+=3){
        delta.fromArray(mm,i);
        if(delta.length()>value.motionBoundMm+1e-6)return undefined;
        delta.applyMatrix3(inverse).toArray(corners,i);
      }
      elements.set(id,{block,low,corners});
    }
    if(splitting){
      const blocks=new Set<number>();
      for(const row of value.splitBlocks!){
        if(!Array.isArray(row)||row.length!==2)return undefined;
        const [ids,encoded]=row;
        if(!Array.isArray(ids)||ids.length<2||ids.length>base||new Set(ids).size!==ids.length||
          typeof encoded!=='string'||encoded.length!==4*Math.ceil(2*base/3))return undefined;
        const pieces:Element[]=[];
        for(const id of ids){
          const element=elements.get(id);
          if(!element||id>=0||(pieces.length>0&&element.block!==pieces[0].block))return undefined;
          pieces.push(element);
        }
        const block=pieces[0].block;
        if(blocks.has(block)||elements.has(block))return undefined;
        let bytes:string;
        try{bytes=atob(encoded);}catch{return undefined;}
        if(bytes.length!==2*base)return undefined;
        const labels=new Int16Array(base),seen=new Set<number>();
        for(let i=0;i<base;i++){
          const label=(bytes.charCodeAt(2*i)|bytes.charCodeAt(2*i+1)<<8)<<16>>16;
          if(label < -1 || label >= pieces.length)return undefined;
          labels[i]=label;
          if(label>=0)seen.add(label);
        }
        if(seen.size!==pieces.length)return undefined;
        const split={side,labels,pieces};
        pieces.forEach((piece,i)=>{piece.split=split;piece.piece=i;});
        blocks.add(block);
      }
      for(const [id,element] of elements)if(id<0&&!element.split)return undefined;
    }
    const owners=new Map<number,Element>(), cells=shape[0]*shape[1]*shape[2];
    for(const row of value.owners){
      if(!Array.isArray(row)||row.length!==2)return undefined;
      const [owner,id]=row, element=elements.get(id);
      if(!Number.isSafeInteger(owner)||owner<0||owner>=cells||owners.has(owner)||!element||
        !cartesian(owner,shape).every((v,a)=>v>element.low[a]&&v<element.low[a]+n))return undefined;
      owners.set(owner,element);
    }
    return new CutBoundaryTransport(value,owners,shape,background);
  }

  private samplePoint(owner:number,point:Point3,offset:THREE.Vector3,gradient?:THREE.Matrix3,extrapolate=false) {
    let element=this.owners.get(owner);
    if(!element)return false;
    const n=this.packet.cellsPerElement, origin=element.low, t=point.map((v,a)=>(v-origin[a])/n);
    const epsilon=this.background?0:1e-9;
    if(!extrapolate&&t.some(v=>v < -epsilon || v > 1+epsilon))return false;
    const split=element.split;
    if(split){
      const {side,labels,pieces}=split;
      const local=t.map(v=>v*side);
      const clamp=(v:number)=>Math.min(side-1,Math.max(0,Math.floor(v)));
      const low=local.map(v=>clamp(v-1e-9)), high=local.map(v=>clamp(v+1e-9));
      let chosen=-1;
      for(let i=0;i<8;i++){
        const x=(i&4?high:low)[0],y=(i&2?high:low)[1],z=(i&1?high:low)[2];
        const label=labels[(x*side+y)*side+z];
        if(label===element.piece){chosen=label;break;}
        if(chosen<0&&label>=0)chosen=label;
      }
      if(chosen<0)return false;
      element=pieces[chosen];
    }
    offset.set(0,0,0);
    gradient?.identity();
    const g=gradient?.elements;
    for(let i=0;i<8;i++){
      const x=i&4?t[0]:1-t[0], y=i&2?t[1]:1-t[1], z=i&1?t[2]:1-t[2], w=x*y*z;
      const a=element.corners[3*i],b=element.corners[3*i+1],c=element.corners[3*i+2];
      offset.x+=a*w;offset.y+=b*w;offset.z+=c*w;
      if(g){
        const dx=(i&4?1:-1)*y*z/n,dy=(i&2?1:-1)*x*z/n,dz=(i&1?1:-1)*x*y/n;
        g[0]+=dx*a;g[1]+=dx*b;g[2]+=dx*c;
        g[3]+=dy*a;g[4]+=dy*b;g[5]+=dy*c;
        g[6]+=dz*a;g[7]+=dz*b;g[8]+=dz*c;
      }
    }
    return true;
  }

  private validCarrier(owner:number,carrier:Carrier) {
    const cached=this.validated.get(carrier);
    if(cached!==undefined)return cached;
    const valid=this.checkCarrier(owner,carrier);
    this.validated.set(carrier,valid);
    return valid;
  }

  /** Check every retained tetrahedron, in IJK. Passing to RAS multiplies
   * both signed volumes by the same affine determinant (including reflections). */
  private checkCarrier(owner:number,{n,mask,voxel}:Carrier) {
    const side=n+1, index=(x:number,y:number,z:number)=>3*((x*side+y)*side+z);
    const lattice=new Float64Array(3*side**3), offset=new THREE.Vector3(), origin=new THREE.Vector3();
    for(let x=0;x<side;x++)for(let y=0;y<side;y++)for(let z=0;z<side;z++){
      const point:Point3=[voxel[0]+x/n-.5,voxel[1]+y/n-.5,voxel[2]+z/n-.5];
      if(!this.samplePoint(owner,point,offset))return false;
      offset.add(origin.set(...point)).toArray(lattice,index(x,y,z));
    }
    const cornerIds=new Int32Array(8), scale=n**3;
    const a=new THREE.Vector3(),b=new THREE.Vector3(),c=new THREE.Vector3();
    for(let x=0;x<n;x++)for(let y=0;y<n;y++)for(let z=0;z<n;z++){
      const bit=(x*n+y)*n+z;
      if(mask&&!(mask[bit>>>5]>>>(bit&31)&1))continue;
      for(let i=0;i<8;i++)cornerIds[i]=index(x+(i>>2&1),y+(i>>1&1),z+(i&1));
      for(let i=0;i<RETAINED_TETS.length;i++){
        const [v0,v1,v2,v3]=RETAINED_TETS[i];
        origin.fromArray(lattice,cornerIds[v0]);
        a.fromArray(lattice,cornerIds[v1]).sub(origin);
        b.fromArray(lattice,cornerIds[v2]).sub(origin);
        c.fromArray(lattice,cornerIds[v3]).sub(origin);
        const ratio=a.dot(b.cross(c))*scale*REST_TET_SIGNS[i];
        if(!(ratio>1e-9))return false;
      }
    }
    return true;
  }

  /** The tetrahedral support splits every square face on its low-to-high
   * diagonal. Use the same barycentric weights at the retained point. */
  private supportOffset({owner,point,face,carrier}:SupportFace,offset:THREE.Vector3,gradient?:THREE.Matrix3) {
    if(carrier&&!this.validCarrier(owner,carrier))return false;
    if(!face||gradient){
      if(!this.samplePoint(owner,point,offset,gradient))return false;
      if(!face)return true;
    }
    const a=(face.axis+1)%3,b=(face.axis+2)%3;
    const u=(point[a]-face.low[a])/(face.high[a]-face.low[a]);
    const v=(point[b]-face.low[b])/(face.high[b]-face.low[b]);
    const middle=[...face.low] as Point3;
    const along=u>=v?a:b;
    middle[along]=face.high[along];
    const sample=new THREE.Vector3();
    if(!this.samplePoint(owner,face.low,offset))return false;
    offset.multiplyScalar(1-Math.max(u,v));
    if(!this.samplePoint(owner,middle,sample))return false;
    offset.addScaledVector(sample,Math.abs(u-v));
    if(!this.samplePoint(owner,face.high,sample))return false;
    offset.addScaledVector(sample,Math.min(u,v));
    return true;
  }

  /** The offset (voxel units) of a rest point carried by the Hex8 element its owner selects, as the engine maps
   * the material and the pial vertices under removal field revision 2 (one transport); false when the owner is
   * not transported or the point lies outside its element. `gradient` receives I + d(offset)/d(point). */
  ownerOffset(owner:number,point:Point3,offset:THREE.Vector3,gradient?:THREE.Matrix3) {
    return this.samplePoint(owner,point,offset,gradient);
  }
  /** The material lattice's owner-selected map under background shift revision 1. */
  latticeOffset(point:Point3,offset:THREE.Vector3,gradient:THREE.Matrix3) {
    const background=this.background;
    if(!background)return false;
    if(this.ownerOffset(latticeOwner(point,background.subSamplesPerAxis,this.shape),point,offset,gradient))return true;
    background.sample(point,offset,gradient);
    return offset.lengthSq()>0;
  }
  /** As the engine binds a pial vertex (`surgical_pial_boundary._single_transport`): the element of the transported
   * owner cell containing the rest point, else of the nearest transported cell of its 26-neighbourhood (nearest cell
   * centre first, then cell id), its trilinear map extrapolated at the point. False when none is transported. */
  boundOffset(point:Point3,shape:readonly number[],offset:THREE.Vector3,gradient?:THREE.Matrix3) {
    if(this.background)return false;
    const [nx,ny,nz]=shape, c=point.map(Math.round);
    const own=(c[0]*ny+c[1])*nz+c[2];
    if(c.every((v,a)=>v>=0&&v<shape[a])&&this.owners.has(own))return this.samplePoint(own,point,offset,gradient,true);
    let best=-1,bestD=Infinity;
    for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)for(let dz=-1;dz<=1;dz++){
      const x=c[0]+dx,y=c[1]+dy,z=c[2]+dz;
      if(x<0||y<0||z<0||x>=nx||y>=ny||z>=nz)continue;
      const id=(x*ny+y)*nz+z;
      if(!this.owners.has(id))continue;
      const d=(x-point[0])**2+(y-point[1])**2+(z-point[2])**2;
      if(d<bestD-1e-12||(Math.abs(d-bestD)<=1e-12&&id<best)){best=id;bestD=d;}
    }
    return best>=0&&this.samplePoint(best,point,offset,gradient,true);
  }

  sample(support:RestCutSupport,offset:THREE.Vector3,gradient?:THREE.Matrix3) {
    if(!this.supportOffset(support,offset,gradient))return false;
    if(support.coincident?.length){
      const other=new THREE.Vector3();
      for(const tied of support.coincident)
        if(!this.supportOffset(tied,other)||offset.distanceToSquared(other)>1e-14)return false;
    }
    return true;
  }

  overlaps(low:Point3,high:Point3,inverseSpacing:Point3) {
    return !!this.background||this.low.every((v,a)=>high[a]>=v-SUPPORT_MM*inverseSpacing[a]&&
      low[a]<=this.high[a]+SUPPORT_MM*inverseSpacing[a]);
  }
}

/**
 * Find a support point on an exposed retained subcube of the immutable
 * removal ledger. Group faces by source voxel and build only the queried
 * buckets. Open space outside the registered tissue owns no cut face.
 */
export class RestCutSupportIndex {
  private readonly faces=new Map<number,RetainedFace[]>();
  private readonly carriers=new Map<number,Carrier>();
  private readonly spacing:Point3;
  private readonly shape:Shape3;
  private readonly n:number;
  private readonly owner:Uint16Array;
  private readonly tissue:ReadonlySet<number>;
  private readonly removed:ReadonlySet<number>;
  private readonly partial:Record<string,number[]>;
  private readonly edits:ReadonlySet<number>;
  private readonly nearEdit=new Map<number,boolean>();
  constructor(shape:Shape3,n:number,owner:Uint16Array,tissue:ReadonlySet<number>,removed:ReadonlySet<number>,
    partial:Record<string,number[]>,affine:Affine,emptied:ReadonlySet<number>=new Set()){
    this.shape=shape;
    this.n=n;
    this.owner=owner;
    this.tissue=tissue;
    this.removed=removed;
    this.partial=partial;
    this.edits=new Set([...emptied,...Object.keys(partial).map(Number)]);
    this.spacing=[0,1,2].map(a=>Math.hypot(affine[0][a],affine[1][a],affine[2][a])) as Point3;
  }

  private carrier(owner:number) {
    let data=this.carriers.get(owner);
    if(!data){
      data={voxel:cartesian(owner,this.shape),n:this.n,mask:this.partial[owner]};
      this.carriers.set(owner,data);
    }
    return data;
  }

  /** Match the physical cut-contact collar around edited source cells. */
  private inCutPatch(cell:number) {
    const cached=this.nearEdit.get(cell);
    if(cached!==undefined)return cached;
    const [x,y,z]=cartesian(cell,this.shape), [nx,ny,nz]=this.shape;
    for(let i=Math.max(0,x-1);i<=Math.min(nx-1,x+1);i++)
      for(let j=Math.max(0,y-1);j<=Math.min(ny-1,y+1);j++)
        for(let k=Math.max(0,z-1);k<=Math.min(nz-1,z+1);k++)
          if(this.edits.has(flatten(i,j,k,this.shape))){
            this.nearEdit.set(cell,true);
            return true;
          }
    this.nearEdit.set(cell,false);
    return false;
  }

  private cut(x:number,y:number,z:number) {
    const n=this.n, i=Math.floor(x/n),j=Math.floor(y/n),k=Math.floor(z/n);
    const shape=this.shape;
    if(i<0||j<0||k<0||i>=shape[0]||j>=shape[1]||k>=shape[2])return false;
    const cell=flatten(i,j,k,shape);
    if(!this.tissue.has(this.owner[cell]))return false;
    if(this.removed.has(cell))return true;
    const words=this.partial[cell];
    const bit=((x-i*n)*n+y-j*n)*n+z-k*n;
    return !!words&&!(words[bit>>>5]>>>(bit&31)&1);
  }

  private sourceFaces(cell:number,i:number,j:number,k:number) {
    const cached=this.faces.get(cell);
    if(cached)return cached;
    const faces:RetainedFace[]=[];
    this.faces.set(cell,faces);
    if(!this.tissue.has(this.owner[cell])||this.removed.has(cell))return faces;
    const n=this.n,words=this.partial[cell],cellVoxel=[i,j,k];
    const hasAdjacentCut=cellVoxel.some((v,a)=>[-1,1].some(direction=>{
      if(v+direction<0||v+direction>=this.shape[a])return false;
      const other=cellVoxel.map((u,b)=>a===b?u+direction:u);
      const adjacent=flatten(other[0],other[1],other[2],this.shape);
      return this.tissue.has(this.owner[adjacent])&&(this.removed.has(adjacent)||!!this.partial[adjacent]);
    }));
    if(!words&&!hasAdjacentCut)return faces;
    for(let a=0;a<n;a++)for(let b=0;b<n;b++)for(let c=0;c<n;c++){
      const bit=(a*n+b)*n+c;
      if(words&&!(words[bit>>>5]>>>(bit&31)&1))continue;
      const voxel=[n*i+a,n*j+b,n*k+c];
      for(let axis=0;axis<3;axis++)for(const direction of [-1,1]){
        const neighbor=voxel.map((v,t)=>t===axis?v+direction:v);
        if(!this.cut(neighbor[0],neighbor[1],neighbor[2]))continue;
        const low=voxel.map(v=>v/n-.5) as Point3,high=voxel.map(v=>(v+1)/n-.5) as Point3;
        if(direction<0)high[axis]=low[axis];else low[axis]=high[axis];
        faces.push({axis,low,high});
      }
    }
    return faces;
  }

  nearest(point:Point3):RestCutSupport|undefined {
    const low=point.map((v,a)=>Math.max(0,Math.ceil(v-SUPPORT_MM/this.spacing[a]-.5)));
    const high=point.map((v,a)=>Math.min(this.shape[a]-1,Math.floor(v+SUPPORT_MM/this.spacing[a]+.5)));
    let best=SUPPORT_MM**2,picked:RestCutSupport|undefined,ambiguous=false;
    for(let i=low[0];i<=high[0];i++)for(let j=low[1];j<=high[1];j++)for(let k=low[2];k<=high[2];k++){
      const cell=flatten(i,j,k,this.shape);
      for(const face of this.sourceFaces(cell,i,j,k)){
        const sample=point.map((v,a)=>Math.min(face.high[a],Math.max(face.low[a],v))) as Point3;
        const d=sample.reduce((sum,v,a)=>sum+((v-point[a])*this.spacing[a])**2,0);
        if(d<best-1e-12){
          best=d;picked={owner:cell,point:sample,face,carrier:this.carrier(cell)};ambiguous=false;
        }else if(picked&&Math.abs(d-best)<=1e-12){
          if(picked.point.some((v,a)=>Math.abs(v-sample[a])>1e-8))ambiguous=true;
          else if(picked.owner!==cell){
            picked.coincident??=[];
            if(picked.coincident.at(-1)?.owner!==cell)picked.coincident.push({owner:cell,point:sample,face,carrier:this.carrier(cell)});
          }
        }
      }
    }
    if(ambiguous||!picked||!this.inCutPatch(picked.owner)||
      picked.coincident?.some(({owner})=>!this.inCutPatch(owner)))return undefined;
    return picked;
  }
}

/** Attributes only on the opt-in field wall. xyz is the complete displacement;
 * w selects the transported normal wherever retained support is witnessed. */
export const CUT_WALL_MOTION = 'cutWallMotion';
export const CUT_WALL_NORMAL = 'cutWallNormal';
const restChunkBounds=new WeakMap<ChunkVertices,{low:Point3;high:Point3}>();

/** A superseded worker result can supply interim geometry with no matching
 * local pose. Keep its scenario placement while the admitted cut catches up. */
export function interimCutWallMotion(positions:Float32Array,grid?:BrainShiftGrid|null) {
  const offsets=new Float32Array(4*positions.length/3);
  if(grid){
    const p=new THREE.Vector3(),d=new THREE.Vector3();
    for(let i=0;i<positions.length/3;i++){
      p.fromArray(positions,3*i);
      sampleBrainShiftGrid(grid,p,d).toArray(offsets,4*i);
    }
  }
  return offsets;
}

export class CutWallDisplay {
  private readonly bindings=new WeakMap<ChunkVertices,Array<RestCutSupport|undefined>>();
  private readonly inverseSpacing:Point3;
  readonly support:RestCutSupportIndex;
  constructor(support:RestCutSupportIndex,affine:Affine) {
    this.support=support;
    this.inverseSpacing=[0,1,2].map(i=>1/Math.hypot(affine[0][i],affine[1][i],affine[2][i])) as Point3;
  }
  overlaps(chunk:ChunkVertices,transport:CutBoundaryTransport) {
    let bounds=restChunkBounds.get(chunk);
    if(!bounds){
      const low:Point3=[Infinity,Infinity,Infinity],high:Point3=[-Infinity,-Infinity,-Infinity];
      for(let i=0;i<chunk.positions.length;i++){
        const v=chunk.positions[i],a=i%3;
        low[a]=Math.min(v,low[a]);high[a]=Math.max(v,high[a]);
      }
      bounds={low,high};
      restChunkBounds.set(chunk,bounds);
    }
    return transport.overlaps(bounds.low,bounds.high,this.inverseSpacing);
  }
  bake(chunk:ChunkVertices,transport:CutBoundaryTransport|undefined,grid:BrainShiftGrid|null|undefined) {
    const {positions:p,normals}=chunk, count=p.length/3;
    let support=this.bindings.get(chunk);
    if(transport&&!transport.background&&!support&&this.overlaps(chunk,transport)){
      support=Array.from({length:count},(_,i)=>this.support.nearest([p[3*i],p[3*i+1],p[3*i+2]]));
      this.bindings.set(chunk,support);
    }
    const motion=new Float32Array(4*count), normal=new Float32Array(3*count);
    const offset=new THREE.Vector3(), vector=new THREE.Vector3(), gradient=new THREE.Matrix3();
    for(let i=0;i<count;i++){
      const origin=support?.[i];
      const bound=transport?.background?transport.latticeOffset([p[3*i],p[3*i+1],p[3*i+2]],offset,gradient):
        origin&&transport?.sample(origin,offset,gradient);
      if(bound){
        motion[4*i+3]=1;
        vector.fromArray(normals,3*i);
        if(gradient.determinant()>1e-8)vector.applyMatrix3(gradient.invert().transpose()).normalize();
        vector.toArray(normal,3*i);
      }else if(grid&&!transport?.background){
        vector.fromArray(p,3*i);
        sampleBrainShiftGrid(grid,vector,offset);
      }else offset.set(0,0,0);
      offset.toArray(motion,4*i);
    }
    return {motion,normal};
  }
}

function installCutWallMaterial(material:THREE.Material) {
  if(material.userData.cutWallPosition)return;
  material.userData.cutWallPosition=true;
  const previous=material.onBeforeCompile,key=material.customProgramCacheKey();
  material.onBeforeCompile=(shader,renderer)=>{
    previous.call(material,shader,renderer);
    shader.vertexShader=`attribute vec4 ${CUT_WALL_MOTION};attribute vec3 ${CUT_WALL_NORMAL};\n`+
      shader.vertexShader.replace('#include <beginnormal_vertex>',
        `#include <beginnormal_vertex>\nif(${CUT_WALL_MOTION}.w>.5)objectNormal=${CUT_WALL_NORMAL};`)
      .replace('#include <project_vertex>',`transformed+=${CUT_WALL_MOTION}.xyz;\n#include <project_vertex>`);
  };
  material.customProgramCacheKey=()=>key+'/cut-wall-transport-v1';
  material.needsUpdate=true;
}

const posed=new WeakMap<THREE.BufferGeometry,{
  geometry:THREE.BufferGeometry; offsetVersion:number; positionVersion:number; indexVersion:number; count:number;
  nativeStamp?:number;
}>();

/** Use the same Float32 offsets as the vertex shader for geometry queries.
 * The mesh's usual position buffer remains the immutable rest geometry. */
export function posedCutWallGeometry(source:THREE.BufferGeometry,fullNativePose=useReference('native-probe-full-wall-pose')) {
  // Ray geometry carries only positions and indices. The read stamp changes
  // when a tile's publication or registration changes, even if its full CPU
  // mirror has never been read.
  const nativeStamp=syncNativeTile(source,!fullNativePose);
  const offset=source.getAttribute(CUT_WALL_MOTION) as THREE.BufferAttribute|undefined;
  if(!offset)return undefined;
  const position=source.getAttribute('position') as THREE.BufferAttribute,index=source.getIndex()!;
  const cached=posed.get(source),count=source.drawRange.count;
  const revision=offset.version+(nativeStamp===undefined?(source.userData.nativePoseVersion??0):0);
  if(cached&&cached.offsetVersion===revision&&cached.positionVersion===position.version&&
    cached.indexVersion===index.version&&cached.count===count&&cached.nativeStamp===nativeStamp)return cached.geometry;
  const geometry=cached?.geometry??new THREE.BufferGeometry();
  if(!cached){
    geometry.setIndex(index);
    geometry.setAttribute('position',position.clone());
  }
  const vertices=geometry.getAttribute('position') as THREE.BufferAttribute;
  for(let i=0;i<vertices.count;i++)vertices.setXYZ(i,position.getX(i)+offset.getX(i),
    position.getY(i)+offset.getY(i),position.getZ(i)+offset.getZ(i));
  vertices.needsUpdate=true;
  geometry.setDrawRange(source.drawRange.start,count);
  geometry.computeBoundingSphere();
  posed.set(source,{geometry,offsetVersion:revision,positionVersion:position.version,indexVersion:index.version,count,nativeStamp});
  return geometry;
}

export function installCutWallMesh(mesh:THREE.Mesh,texturePose=false) {
  if(!texturePose)for(const material of Array.isArray(mesh.material)?mesh.material:[mesh.material])installCutWallMaterial(material);
  // The display geometry can extend beyond the source mesh's bounding sphere.
  mesh.frustumCulled=false;
  const original=mesh.geometry,raycast=mesh.raycast;
  const fullNativePose=useReference('native-probe-full-wall-pose');
  const local=new THREE.Ray(),inverse=new THREE.Matrix4(),box=new THREE.Box3();
  mesh.raycast=(caster,hits)=>{
    const atlas=nativeTileAtlas(original);
    if(atlas&&original.boundingBox&&Number.isFinite(atlas.margin)&&mesh.matrixWorld.determinant()!==0){
      local.copy(caster.ray).applyMatrix4(inverse.copy(mesh.matrixWorld).invert());
      if(!local.intersectsBox(box.copy(original.boundingBox).expandByScalar(atlas.margin)))return;
      if(!fullNativePose){atlas.castWall(mesh,raycast,caster,hits);return;}
    }
    const geometry=posedCutWallGeometry(original,fullNativePose);
    if(!geometry)return;
    mesh.geometry=geometry;
    try{raycast.call(mesh,caster,hits);}finally{mesh.geometry=original;}
  };
}
