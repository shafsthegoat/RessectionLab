/** Persistent native cut. A cube belongs to the tile containing its low sample.
 * Only cubes meeting the pia participate in the pial clip and weld. Keeping
 * these together lets a rim cross a tile seam without splitting its loops. */
import {NativeRimGrid} from './nativeRimGrid.ts';
import {NativeSampleSurface,TileCrossings} from './nativeSampleSurface.ts';
import {NativeCrossings, bandSurface, decodeBase64, emptyBand, openingSteps, Lattice, type BandBase, type BandLattice, type BandSurface, type RimWalkCache, type RimWalk,
  type MaterialBoundaryRow} from './materialBoundarySurface.ts';
import type {MaterialBandEdit, MaterialBandResult} from './materialBoundaryCore.ts';
import {cutRegions,gapCell,unionFront} from './nativeCutRegions.ts';
import {RimWriter,rimSlot,type RimOrder} from './nativeRimSlots.ts';
import type {HeadCut} from './nativeHeadBand.ts';
import type {Facing} from './cutGap.ts';
import type {PialDepthIndex} from './pialDepthIndex.ts';

type Point = [number,number,number];
type Cell = {pia:Int8Array|null; front:Int8Array|null; sampled:boolean; limited:boolean};
export type NativeUpdate = {
  reset:boolean;
  tiles: Map<number,MaterialBandResult|null>;
  clip: Map<number,Int8Array|null>;
  rim:boolean;
  rebuiltRims?:number;
  reusedWalks?:number;
  reusedSteps?:number;
  rimOrder?:RimOrder;
  head?:Map<string,HeadCut|null>;
  /** What the wall of a piece faces, for pieces that did not change themselves. */
  headFacing?:Map<string,Facing>;
  /** `head` holds every opening there is, not the changes since the last result. */
  headWhole?:boolean;
};
const SHIFT=1, SIDE=1<<SHIFT, N=4;
const TILE_SIDE=(SIDE+2)*N, TILE_POINTS=TILE_SIDE**3;
const zeros=()=>[0,0,0] as Point;
const point=(c:number,[,ny,nz]:readonly number[]):Point=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];

/** A limited stroke can leave a volume of retained samples at the smallest
 * positive byte. These are sign constraints, not 0.004 mm measurements of
 * the wall. Interpolating them against deep negative samples pins a crossing
 * to the retained corner. Reconstruct magnitudes only beside such plateaux.
 * The 8³ stencil is one 4³ row with a two-sample halo on each side. */
class FrontStencil {
  private limited=new Uint8Array(8*8);
  private near=new Uint8Array(8*8);
  private signs=new Int8Array(8**3);
  private alongZ=new Int8Array(8*8*4);
  private alongY=new Int16Array(8*4*4);

  restore(front:Int8Array,neighbours:readonly (Int8Array|null|undefined)[]){
    const {limited,near,signs,alongZ,alongY}=this;
    // Two halo samples, four central samples, two halo samples.
    for(let x=0;x<8;x++)for(let y=0;y<8;y++){
      const j=((x+2)>>2)*9+((y+2)>>2)*3,k=16*((x+2)&3)+4*((y+2)&3);
      const lo=neighbours[j],mid=neighbours[j+1],hi=neighbours[j+2];
      const i=8*x+y,o=i*8;
      signs[o]=lo?.[k+2]??127;signs[o+1]=lo?.[k+3]??127;
      signs[o+2]=mid?.[k]??127;signs[o+3]=mid?.[k+1]??127;
      signs[o+4]=mid?.[k+2]??127;signs[o+5]=mid?.[k+3]??127;
      signs[o+6]=hi?.[k]??127;signs[o+7]=hi?.[k+1]??127;
      let mask=0;
      for(let z=0;z<8;z++)if(signs[o+z]===1)mask|=1<<z;
      limited[i]=mask;
    }
    // A plateau needs another +1 along every axis. Mark all samples
    // within one of it. One byte holds a whole row along z.
    near.fill(0);
    let any=false;
    for(let x=1;x<=6;x++)for(let y=1;y<=6;y++){
      const i=8*x+y,m=limited[i];
      const centres=m&((m>>1)|(m<<1))&(limited[i-1]|limited[i+1])&(limited[i-8]|limited[i+8])&0x7e;
      if(!centres)continue;
      any=true;
      const mask=centres|(centres>>1)|(centres<<1);
      for(let a=i-8;a<=i+8;a+=8){near[a-1]|=mask;near[a]|=mask;near[a+1]|=mask;}
    }
    if(!any)return front;
    // The 5³ binomial kernel separates into three exact integer passes.
    // Maximum magnitudes are 16, 256 and 4096. Round only the final result.
    for(let i=0;i<signs.length;i++)signs[i]=Math.sign(signs[i]);
    for(let i=0;i<64;i++)for(let z=0;z<4;z++){
      const j=i*8+z;
      alongZ[i*4+z]=signs[j]+4*signs[j+1]+6*signs[j+2]+4*signs[j+3]+signs[j+4];
    }
    for(let x=0;x<8;x++)for(let k=0;k<16;k++){
      const j=x*32+k;
      alongY[x*16+k]=alongZ[j]+4*alongZ[j+4]+6*alongZ[j+8]+4*alongZ[j+12]+alongZ[j+16];
    }
    const out=front.slice();
    for(let i=0;i<64;i++){
      if(!(near[(2+(i>>4))*8+2+((i>>2)&3)]&(4<<(i&3)))||!front[i])continue;
      const sum=alongY[i]+4*alongY[i+16]+6*alongY[i+32]+4*alongY[i+48]+alongY[i+64];
      // At a plane the slope of the smoothed sign is sqrt(2/pi) per sample.
      const d=Math.round(sum*(127/2*Math.sqrt(Math.PI/2)/4096));
      out[i]=front[i]>0?Math.max(1,d):Math.min(-1,d);
    }
    return out;
  }
}

export class NativeFrontTiles {
  // Every tile is marched synchronously with a full cell of padding.
  // Keep the scratch local to this builder and bound it to one tile.
  private normals=new TileNormals();
  private direct?:NativeSampleSurface;
  private signs?:TileCrossings;
  // Fixed-size interior tiles are consumed synchronously. Only the two
  // distance fields are retained by crossings and the gradient stencil.
  private readonly tile:Pick<Required<BandLattice>,'uncut'|'pia'|'nodeOwner'|'known'|'sampled'>={
    uncut:new Float32Array(TILE_POINTS),pia:new Float32Array(TILE_POINTS),
    nodeOwner:new Int32Array(TILE_POINTS),known:new Uint8Array(TILE_POINTS).fill(1),sampled:new Uint8Array(TILE_POINTS),
  };
  private cells=new Map<number,Cell>();
  private gaps=new Map<number,Map<number,Int8Array>>();
  private gapRows:boolean;
  private dirty=new Set<number>();
  private projected=new Map<number,Int8Array>();
  private exteriorPia=new Map<number,Int8Array>();
  private rays:Point[]=[];
  private affected=new Set<number>();
  private clip=new Map<number,Int8Array|null>();
  private boundary=new Map<number,number[]>();
  private rims=new Map<string,BandSurface>();
  private clips=new WeakMap<BandSurface,Pick<BandLattice,'lattice'|'uncut'|'pialClip'|'nativeCrossings'>&{pia?:Float32Array}>();
  private walks=new WeakMap<BandSurface,RimWalk[]>();
  private crossings=new Map<number,NativeCrossings>();
  private live=new Map<number,TileStencil>();
  private reset=true;
  private base:BandBase;
  private index?:PialDepthIndex;
  private q:number;
  private readonly reference:boolean;
  private readonly persistent:boolean;
  // Rim extraction is synchronous. A clip retains the signed fields.
  // Only the most recently sampled opening can own the other columns.
  private rimScratch?:ArrayBuffer;
  private grid?:NativeRimGrid;
  private spare?:{uncut:Float32Array;pia:Float32Array};
  constructor(base:BandBase,q:number,index?:PialDepthIndex,gapRows=false,reference=false,direct=false,persistent=false){
    this.persistent=persistent&&!reference;
    if(direct&&!reference&&base.pial)this.direct=new NativeSampleSurface();
    if(this.persistent&&this.direct&&Math.fround(q)>0)this.signs=new TileCrossings();
    this.gapRows=gapRows;
    this.reference=reference;
    this.base=base;this.index=index;this.q=q;
    if(!base.pial||gapRows)return;
    const {total}=openingSteps(base.spacingMm,N),length=Math.hypot(...base.outward)||1;
    const seen=new Set<string>();
    for(let t=1;t<=total;t++){
      const d=base.outward.map(v=>Math.round(-v*t/(2*length))) as Point;
      if(!d.some(Boolean)||seen.has(d.join()))continue;
      seen.add(d.join());this.rays.push(d);
    }
  }
  // One depth field in rest space for every piece, including tiles retained through a
  // change of rim. Interpolate signed distances before clamping at the surface.
  private depthCache=new Map<number,number>();
  retained(){
    return {cells:this.cells.size,gaps:this.gaps.size,fronts:this.projected.size,rims:this.rims.size,
      interior:this.live.size,crossings:this.crossings.size,depthNodes:this.depthCache.size,exteriorNodes:this.exteriorPia.size};
  }
  depths(positions:Float32Array){
    const depth=new Float32Array(positions.length/3),[,ny,nz]=this.base.shape;
    const spacing=this.base.spacingMm,reach=8/spacing;
    const corners=new Float64Array(8);
    let lastX=NaN,lastY=NaN,lastZ=NaN;
    for(let v=0;v<depth.length;v++){
      const x=positions[3*v],y=positions[3*v+1],z=positions[3*v+2];
      const i=Math.floor(x),j=Math.floor(y),k=Math.floor(z);
      // Consecutive vertices often share a cell. Interpolate its eight
      // distances in the same order, looking them up only upon entry.
      if(i!==lastX||j!==lastY||k!==lastZ){
        let t=0;
        for(let a=i;a<=i+1;a++)for(let b=j;b<=j+1;b++)for(let c=k;c<=k+1;c++){
          const key=(a*(ny+2)+b)*(nz+2)+c;
          let h=this.depthCache.get(key);
          if(h===undefined){
            h=this.index?.depth(a,b,c,reach)??reach;
            this.depthCache.set(key,h);
          }
          corners[t++]=h;
        }
        lastX=i;lastY=j;lastZ=k;
      }
      const x0=1-Math.abs(x-i),y0=1-Math.abs(y-j),z0=1-Math.abs(z-k);
      const x1=1-Math.abs(x-(i+1)),y1=1-Math.abs(y-(j+1)),z1=1-Math.abs(z-(k+1));
      let d=0;
      d+=corners[0]*x0*y0*z0;d+=corners[1]*x0*y0*z1;
      d+=corners[2]*x0*y1*z0;d+=corners[3]*x0*y1*z1;
      d+=corners[4]*x1*y0*z0;d+=corners[5]*x1*y0*z1;
      d+=corners[6]*x1*y1*z0;d+=corners[7]*x1*y1*z1;
      depth[v]=Math.max(0,d*spacing);
    }
    return depth;
  }
  private update(cell:number,row?:MaterialBoundaryRow){
    if(cell<0){
      const target=gapCell(cell,this.base.shape);
      // An actual brain sample always wins, even when a neighbouring
      // cortical label contributed a distance in the same cell.
      if(this.base.brainLabels?.has(this.base.labels[target]))return;
      this.grid?.touch(target);
      let sources=this.gaps.get(target);
      // A vessel may cross dura without opening pia. Its own physical row
      // still cuts the vessel, but it cannot donate a pial extension.
      if(row?.[4]&&this.base.pialRegions.has(row[1])&&this.base.brainLabels?.has(row[1])){
        if(!sources)this.gaps.set(target,sources=new Map());
        sources.set(cell,decodeBase64(row[4]));
      }else if(!sources?.delete(cell))return;
      if(!sources.size)this.gaps.delete(target);
      this.affected.add(target);
      return;
    }
    this.grid?.touch(cell);
    const old=this.cells.get(cell);
    let front:Int8Array|null=null,pia:Int8Array|null=null;
    if(row&&this.base.brainLabels?.has(row[1])){
      if(row[3])pia=decodeBase64(row[3]);
      if(row[4])front=decodeBase64(row[4]);
      else if(Array.isArray(row[2])){
        // A pre-existing whole-cell removal can predate the distance archive.
        for(let k=0;k<64;k++)if((!pia||pia[k]>0)&&!(row[2][k>>>5]&(1<<(k&31)))){
          (front??=new Int8Array(64).fill(127))[k]=-127;
        }
      }
      this.cells.set(cell,{pia,front,sampled:!!row[4],limited:!!front?.includes(1)});
    }else this.cells.delete(cell);
    // A row with no stored front can still own a projected one. When
    // its pia restriction goes away retire that projection and its tiles.
    if(!front&&!old?.front&&!this.projected.has(cell))return;
    this.affected.add(cell);
  }
  private readonly neighbours:(Int8Array|null|undefined)[]=new Array(27);
  private readonly stencil=new FrontStencil();
  private interiorFront(cell:number,front:Int8Array){
    const [x,y,z]=point(cell,this.base.shape),[nx,ny,nz]=this.base.shape;
    const neighbours=this.neighbours;
    let at=0;
    let limited=false;
    for(let a=x-1;a<=x+1;a++)for(let b=y-1;b<=y+1;b++)for(let c=z-1;c<=z+1;c++){
      const row=a>=0&&a<nx&&b>=0&&b<ny&&c>=0&&c<nz?this.cells.get((a*ny+b)*nz+c):undefined;
      if(row?.limited)limited=true;
      neighbours[at++]=row?.front;
    }
    return limited?this.stencil.restore(front,neighbours):front;
  }
  private mark(cell:number,front:Int8Array|null){
    const [,ny,nz]=this.base.shape;
    const old=this.projected.get(cell);
    if(front)this.projected.set(cell,front);else this.projected.delete(cell);
    const [x,y,z]=point(cell,this.base.shape);
    // A row can be republished for a mask change without any distance change.
    // Ignore unchanged clamped samples when locating the gradient halo.
    let xmin=4,ymin=4,zmin=4,xmax=-1,ymax=-1,zmax=-1;
    for(let i=0;i<64;i++)if((front?.[i]??127)!==(old?.[i]??127)){
      const a=i>>4,b=(i>>2)&3,c=i&3;
      xmin=Math.min(xmin,a);xmax=Math.max(xmax,a);
      ymin=Math.min(ymin,b);ymax=Math.max(ymax,b);
      zmin=Math.min(zmin,c);zmax=Math.max(zmax,c);
    }
    // A new or retired front can also change which adjacent, unlabelled
    // cells supply the registered pia, even when every byte is +127.
    if(this.grid){
      if(Boolean(old)!==Boolean(front))this.grid.touch(cell,this.gapRows&&!!this.index);
      else if(xmax>=0)this.grid.touch(cell);
    }
    if(xmax<0)return;
    this.clip.set(cell,front);
    // A crossing reads the far endpoint and the two-node Sobel stencil.
    // At four nodes per cell this is a one-cell halo on either side.
    for(let a=Math.max(0,4*x+xmin-3)>>(2+SHIFT);a<=(4*x+xmax+2)>>(2+SHIFT);a++)for(let b=Math.max(0,4*y+ymin-3)>>(2+SHIFT);b<=(4*y+ymax+2)>>(2+SHIFT);b++)
      for(let c=Math.max(0,4*z+zmin-3)>>(2+SHIFT);c<=(4*z+zmax+2)>>(2+SHIFT);c++)this.dirty.add((a*ny+b)*nz+c);
  }
  stage(edit:Pick<MaterialBandEdit,'set'|'drop'>){
    for(const c of edit.drop)this.update(c);
    for(const row of edit.set)this.update(row[0],row);
  }
  private drawn(cell:number){return this.cells.has(cell)||this.base.brainLabels?.has(this.base.labels[cell]);}
  private restPia(cell:number){
    const row=this.cells.get(cell);
    // A vessel may be cut in the scalp or dura. Its own front describes
    // that vessel, but absence of a pia channel there cannot mean brain.
    if(this.drawn(cell)&&(!this.gapRows||!this.index||row?.pia||
      this.base.pialRegions.has(this.base.labels[cell])))return row?.pia;
    let p=this.exteriorPia.get(cell);
    if(p)return p;
    const [x,y,z]=point(cell,this.base.shape);
    const centre=this.index?.depth(x,y,z,this.drawn(cell)?Infinity:3);
    p=new Int8Array(64);
    if(centre==null||Math.abs(centre)>1.12)p.fill(centre!=null&&centre>0?127:-127);
    else for(let k=0;k<64;k++){
      const d=this.index?.depth(x+(k>>4)/4-.375,y+((k>>2)&3)/4-.375,z+(k&3)/4-.375,2)??centre;
      p[k]=Math.round(Math.min(127,Math.max(-127,d*this.base.spacingMm/this.q)));
    }
    this.exteriorPia.set(cell,p);return p;
  }
  /** The gap under the registered pia holds no engine tissue. What a cut left of
   * it is drawn only while it reaches, face to face, tissue the engine holds or
   * gap no tool has touched. Returns the fronts with the other samples cut. */
  private leftovers(){
    const [,ny,nz]=this.base.shape,X=16*ny*nz,steps=[1,-1,4*nz,-4*nz,X,-X];
    const fronts=new Map<number,Int8Array>(),out=new Map<number,Int8Array>();
    const near=new Set<number>(),seen=new Set<number>(),held=new Set<number>();
    const cellOf=(i:number)=>((Math.floor(i/X)>>2)*ny+(Math.floor(i/(4*nz))%(4*ny)>>2))*nz+(i%(4*nz)>>2);
    const bitOf=(i:number)=>((Math.floor(i/X)&3)*4+(Math.floor(i/(4*nz))&3))*4+(i%(4*nz)&3);
    const beyond=(cell:number,k:number)=>(this.restPia(cell)?.[k]??127)<=0;
    const frontOf=(cell:number)=>{
      const gap=this.gaps.get(cell);
      if(gap&&!fronts.has(cell))fronts.set(cell,unionFront(gap.values())!);
      return gap?fronts.get(cell)!:this.cells.get(cell)?.front;
    };
    for(const cell of this.affected)for(const d of [0,1,-1,nz,-nz,ny*nz,-ny*nz])if(this.gaps.has(cell+d))near.add(cell+d);
    for(const cell of near)for(let k=0,[x,y,z]=point(cell,this.base.shape);k<64;k++){
      const start=(4*x+(k>>4))*X+(4*y+(k>>2&3))*4*nz+4*z+(k&3),piece=[start];
      if(frontOf(cell)![k]<=0||seen.has(start)||beyond(cell,k))continue;
      let hangs=false;
      seen.add(start);
      for(let n=0;n<piece.length&&!hangs;n++)for(const step of steps){
        const i=piece[n]+step,c=cellOf(i),b=bitOf(i);
        if(!held.has(i)&&(seen.has(i)||(frontOf(c)?.[b]??127)<=0||beyond(c,b)))continue;
        if(hangs=held.has(i)||!this.gaps.has(c))break;
        seen.add(i);piece.push(i);
      }
      // The sheet passes between a sample and the one beyond the pia: both go.
      for(const i of piece)if(hangs)held.add(i);else for(const step of [0,...steps]){
        const c=cellOf(i+step),b=bitOf(i+step);
        if(!this.gaps.has(c)||step&&!beyond(c,b))continue;
        if(!out.has(c))out.set(c,(!this.affected.has(c)&&this.projected.get(c)||frontOf(c)!).slice());
        out.get(c)![b]=-Math.abs(out.get(c)![b]);
      }
    }
    return out;
  }
  /** Extend a mouth across the undrawn gap between labelled tissue and
   * registered pia. The first physical sample decides, on BOTH sides of
   * the zero crossing. A retained overhang stops the ray. */
  private project(){
    const [nx,ny,nz]=this.base.shape;
    const {exterior}=openingSteps(this.base.spacingMm,N);
    const candidates=new Set(this.affected);
    // A changed sign can affect a neighbouring row's reconstructed magnitudes.
    if(this.gapRows&&this.base.pial)for(const cell of this.affected){
      if(!this.base.brainLabels?.has(this.base.labels[cell]))continue;
      const [x,y,z]=point(cell,this.base.shape);
      for(let a=Math.max(0,x-1);a<=Math.min(nx-1,x+1);a++)
        for(let b=Math.max(0,y-1);b<=Math.min(ny-1,y+1);b++)
          for(let c=Math.max(0,z-1);c<=Math.min(nz-1,z+1);c++){
            const id=(a*ny+b)*nz+c;
            if(this.cells.get(id)?.front)candidates.add(id);
          }
    }
    if(!this.gapRows)for(const cell of this.affected){
      const [x,y,z]=point(cell,this.base.shape);
      for(const [i,j,k] of this.rays){
        for(let a=x-(i+3>>2);a<=x-(i>>2);a++)for(let b=y-(j+3>>2);b<=y-(j>>2);b++)
          for(let c=z-(k+3>>2);c<=z-(k>>2);c++){
            if(a<0||b<0||c<0||a>=nx||b>=ny||c>=nz)continue;
            const id=(a*ny+b)*nz+c;
            if(!this.drawn(id)||this.cells.get(id)?.pia)candidates.add(id);
          }
      }
    }
    const cut=this.gapRows&&this.base.pial?this.leftovers():undefined;
    for(const cell of cut?.keys()??[])candidates.add(cell);
    this.affected.clear();
    for(const cell of candidates){
      const row=this.cells.get(cell);
      const gap=this.gaps.get(cell);
      if(gap){this.mark(cell,cut?.get(cell)??unionFront(gap.values())!);continue;}
      if(this.gapRows&&this.base.pial&&row?.sampled&&row.front&&!row.pia){
        this.mark(cell,this.interiorFront(cell,row.front));continue;
      }
      if(row?.sampled||!this.rays.length||this.drawn(cell)&&!row?.pia){this.mark(cell,row?.front??null);continue;}
      const p=this.restPia(cell),[x,y,z]=point(cell,this.base.shape);
      let front=row?.front?.slice()??null;
      for(let s=0;s<64;s++){
        // The grid samples the solid even outside its rest mask. Replacing
        // these samples by a rounded inward probe stepped an oblique lip.
        if(row&&p&&p[s]>0)continue;
        const X=x*4+(s>>4),Y=y*4+((s>>2)&3),Z=z*4+(s&3);
        let outside=0;
        for(const [i,j,k] of this.rays){
          const a=X+i,b=Y+j,c=Z+k;
          if(a<0||a>=nx*4||b<0||b>=ny*4||c<0||c>=nz*4)break;
          const id=((a>>2)*ny+(b>>2))*nz+(c>>2),at=((a&3)*4+(b&3))*4+(c&3);
          if((this.restPia(id)?.[at]??127)<=0){if(++outside>exterior)break;continue;}
          if(!this.drawn(id))continue;
          const d=this.cells.get(id)?.front?.[at]??127;
          if(d<127||front)(front??=new Int8Array(64).fill(127))[s]=d;
          break;
        }
      }
      this.mark(cell,front);
    }
  }
  /** A positive clamp omits its distance block. It says nothing about
   * the side of the pia. A crossing cube still needs that side on both
   * ends, even across a membrane with no companion of its own. */
  private besideFront(x:number,y:number,z:number){
    const [nx,ny,nz]=this.base.shape;
    for(let i=Math.max(x-1,0);i<=x+1&&i<nx;i++)
      for(let j=Math.max(y-1,0);j<=y+1&&j<ny;j++)
        for(let k=Math.max(z-1,0);k<=z+1&&k<nz;k++)
          if(this.projected.has((i*ny+j)*nz+k))return true;
    return false;
  }
  private lattice(lo:Point,hi:Point,tile?:typeof this.tile):BandLattice{
    const {shape}=this.base,[nx,ny,nz]=shape;
    const g0=lo.map(v=>(v-1)*N),size=hi.map((v,a)=>(v-lo[a]+2)*N) as Point;
    const lattice=new Lattice(g0,size,N),count=size[0]*size[1]*size[2];
    const half=this.q*127;
    if(!tile&&this.persistent&&count<=2**20){
      // At most 6 MiB of scratch plus one retired pair (8 MiB). Very
      // large openings take the original unbounded path without caching.
      const bytes=6*count;
      if(!this.rimScratch||this.rimScratch.byteLength<bytes||this.rimScratch.byteLength>4*bytes)
        this.rimScratch=new ArrayBuffer(bytes);
      const b=this.rimScratch;
      const pair=this.spare?.uncut.length===count?this.spare:undefined;
      this.spare=undefined;
      tile={uncut:pair?.uncut??new Float32Array(count),pia:pair?.pia??new Float32Array(count),
        nodeOwner:new Int32Array(b,0,count),known:new Uint8Array(b,4*count,count).fill(1),sampled:new Uint8Array(b,5*count,count)};
    }
    const uncut=(tile?.uncut??new Float32Array(count)).fill(half),pia=(tile?.pia??new Float32Array(count)).fill(-half);
    const nodeOwner=(tile?.nodeOwner??new Int32Array(count)).fill(-1);
    const known=tile?.known??new Uint8Array(count).fill(1),sampled=tile?tile.sampled.fill(0):new Uint8Array(count);
    let carvedSamples=0;
    for(let x=Math.max(0,lo[0]-1);x<Math.min(nx,hi[0]+1);x++)
      for(let y=Math.max(0,lo[1]-1);y<Math.min(ny,hi[1]+1);y++)
        for(let z=Math.max(0,lo[2]-1);z<Math.min(nz,hi[2]+1);z++){
          const cell=(x*ny+y)*nz+z,row=this.cells.get(cell);
          const inside=row||this.base.brainLabels?.has(this.base.labels[cell]),d=this.projected.get(cell);
          if(!inside&&!d&&!(this.gapRows&&this.index&&this.besideFront(x,y,z)))continue;
          const measured=row?.sampled||this.gaps.has(cell);
          const p=this.restPia(cell);
          // A row of one cell occupies exactly four contiguous samples.
          // The arrays already hold the clamped uncut value and no measurement.
          const start=lattice.index(N*x-g0[0],N*y-g0[1],N*z-g0[2]);
          const plane=size[1]*size[2],q=this.q;
          for(let a=0,k=0;a<N;a++)for(let b=0;b<N;b++,k+=N){
            const i=start+a*plane+b*size[2];
            nodeOwner[i]=nodeOwner[i+1]=nodeOwner[i+2]=nodeOwner[i+3]=cell;
            if(measured)sampled[i]=sampled[i+1]=sampled[i+2]=sampled[i+3]=1;
            if(p){
              pia[i]=p[k]*q;pia[i+1]=p[k+1]*q;pia[i+2]=p[k+2]*q;pia[i+3]=p[k+3]*q;
            }else pia[i]=pia[i+1]=pia[i+2]=pia[i+3]=half;
            if(d){
              uncut[i]=d[k]*q;uncut[i+1]=d[k+1]*q;uncut[i+2]=d[k+2]*q;uncut[i+3]=d[k+3]*q;
              if(d[k]<=0&&pia[i]>0)carvedSamples++;
              if(d[k+1]<=0&&pia[i+1]>0)carvedSamples++;
              if(d[k+2]<=0&&pia[i+2]>0)carvedSamples++;
              if(d[k+3]<=0&&pia[i+3]>0)carvedSamples++;
            }
          }
        }
    return {lattice,half,pia,uncut,known,sampled,crease:this.gapRows,shade:uncut,nodeOwner,rowOf:new Map(),material:new Uint8Array(0),
      carved:new Float32Array(0),depthQueries:0,carvedSamples,shellCells:0};
  }
  private rimLattice(id:string,lo:Point,hi:Point){
    const grid=this.grid;
    if(grid?.matches(id,lo,hi)){
      for(const cell of grid.pending){
        const [x,y,z]=point(cell,this.base.shape);
        const d=this.projected.get(cell);
        const present=!!(d||this.drawn(cell)||this.gapRows&&this.index&&this.besideFront(x,y,z));
        grid.write(x,y,z,present?cell:-1,d,present?this.restPia(cell):undefined,
          present&&(!!this.cells.get(cell)?.sampled||this.gaps.has(cell)));
      }
      return grid.finish();
    }
    // The full build also takes ownership of the shared scratch. A move,
    // split, merge or different opening must not patch the previous box.
    grid?.retire();
    const L=this.lattice(lo,hi);
    this.grid=this.persistent&&Math.fround(this.q)>0&&L.uncut.length<=2**20?new NativeRimGrid(id,L,this.base.shape,this.q):undefined;
    return L;
  }
  private surface(L:BandLattice,cubes:number[],rim:boolean,walks?:RimWalkCache){
    if(this.direct&&!rim){
      L.tileGradient=this.normals.begin(L.shade);
      return this.direct.build(L,cubes,this.base.shape[1],this.base.shape[2]);
    }
    L.directSamples=!!this.direct;
    L.cubes=Int32Array.from(cubes);
    if(this.reference)L.nativeCrossings=undefined;
    if(!rim)L.tileGradient=this.normals.begin(L.shade);
    else if(this.grid&&L.nativeCrossings)L.tileGradient=rimGradient(L,this.grid);
    const {lattice}=L;
    if(rim&&this.index)L.pialInBox??=this.index.inBox(lattice.g0.map(v=>v/N-.5),lattice.g0.map((v,a)=>(v+lattice.size[a])/N-.5));
    const now=performance.now();
    return bandSurface({...this.base,walks,nativeFront:true,pial:rim?this.base.pial:undefined,law:'pia-clipped-v2',quantumMm:this.q,rows:[]},L,now,now);
  }
  // Native pia-clipped-v2 reads the uncut samples with known=1. Reuse
  // face clips only in the same lattice coordinates. Enlarge the dirty
  // box for the two outer samples of a crease edge.
  private prepareClip(L:BandLattice,held?:BandSurface){
    if(L.refreshRim)return; // The grid recorded changes before overwriting the rows.
    const prev=held&&this.clips.get(held),{size,g0}=L.lattice;
    if(!prev?.pialClip||size.some((n,i)=>n!==prev.lattice.size[i]||g0[i]!==prev.lattice.g0[i])){
      L.nativeCrossings=new NativeCrossings();
      L.pialClip={faces:new Map(),dirty:null};
      return;
    }
    L.nativeCrossings=prev.nativeCrossings;
    const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
    const [,sy,sz]=size,halo=L.crease?2:0;
    for(let i=0;i<L.uncut.length;i++)if(L.uncut[i]!==prev.uncut[i]){
      const x=Math.floor(i/(sy*sz)),y=Math.floor(i/sz)%sy,z=i%sz;
      low[0]=Math.min(low[0],x-halo);low[1]=Math.min(low[1],y-halo);low[2]=Math.min(low[2],z-halo);
      high[0]=Math.max(high[0],x+halo);high[1]=Math.max(high[1],y+halo);high[2]=Math.max(high[2],z+halo);
    }
    L.pialClip={faces:prev.pialClip.faces,dirty:[low,high]};
  }
  private writer?:RimWriter;
  build(finish:(s:BandSurface,key:number)=>MaterialBandResult,compact=false){
    const start=performance.now(),{shape}=this.base;
    this.project();
    const tiles:NativeUpdate['tiles']=new Map(),clip=this.clip;
    let rim=this.reset,points=0;
    for(const key of this.dirty){
      const lo=point(key,shape).map(v=>v*SIDE) as Point,hi=lo.map(v=>v+SIDE) as Point;
      const mixed=this.signs?.find(lo,shape,this.projected);
      if(mixed&&!mixed.length){
        points+=TILE_POINTS;
        if(this.boundary.delete(key))rim=true;
        if(this.live.delete(key))tiles.set(key,null);
        continue;
      }
      const L=this.lattice(lo,hi,this.reference?undefined:this.tile),{lattice,pia,uncut}=L;
      points+=uncut.length;
      const cubes:number[]=[],boundary:number[]=[];
      const [,sy,sz]=lattice.size,dx=sy*sz,offsets=[1,sz,sz+1,dx,dx+1,dx+sz,dx+sz+1];
      const limit=(SIDE+1)*N;
      if(mixed){
        for(const i of mixed){
          let inside=pia[i]>0,outside=!inside;
          for(let k=0;k<7&&!(inside&&outside);k++)if(pia[i+offsets[k]]>0)inside=true;else outside=true;
          if(!inside)continue;
          if(!outside)cubes.push(i);
          else boundary.push(lattice.g0[0]+(i>>8),lattice.g0[1]+((i>>4)&15),lattice.g0[2]+(i&15));
        }
      }else for(let x=N;x<limit;x++)for(let y=N;y<limit;y++)for(let z=N;z<limit;z++){
        const i=lattice.index(x,y,z),sign=uncut[i]>0;
        let j=0;
        while(j<7&&(uncut[i+offsets[j]]>0)===sign)j++;
        if(j===7)continue;
        let inside=pia[i]>0,outside=!inside;
        for(let k=0;k<7;k++)if(pia[i+offsets[k]]>0)inside=true;else outside=true;
        if(!inside)continue;
        if(!outside||!this.base.pial)cubes.push(i);
        else boundary.push(lattice.g0[0]+x,lattice.g0[1]+y,lattice.g0[2]+z);
      }
      if(boundary.length||this.boundary.has(key)){
        rim=true;
        if(boundary.length)this.boundary.set(key,boundary);else this.boundary.delete(key);
      }
      // The gradient halo often touches empty neighbours. Send a tombstone
      // exactly once, when a previously occupied tile becomes empty.
      if(cubes.length){
        const prior=this.live.get(key);
        if(prior?.matches(L,cubes))continue;
        this.live.set(key,new TileStencil(L,cubes));
        if(!this.direct){
          let block=this.crossings.get(key);
          if(!block)this.crossings.set(key,block=new NativeCrossings());
          L.nativeCrossings=block;
        }
        tiles.set(key,finish(this.surface(L,cubes,false),key));
        // Marching has replaced this tile's old crossing fields. The
        // emitted mesh owns separate buffers, so recycle the old pair.
        if(!this.reference){
          this.tile.uncut=prior?.uncut??new Float32Array(TILE_POINTS);
          this.tile.pia=prior?.pia??new Float32Array(TILE_POINTS);
        }
      }else if(this.live.delete(key)){this.crossings.delete(key);tiles.set(key,null);}
    }
    let rebuiltRims=0,reusedWalks=0,reusedSteps=0;
    const phases={wall:0,pia:0,weld:0};
    if(rim){
      const next=new Map<string,BandSurface>();
      let previous:RimWalk[]|undefined;
      for(const region of cutRegions(this.boundary.keys(),k=>point(k,shape),[3,3,3])){
        const id=region.keys.join(','),held=this.rims.get(id);
        if(held&&!region.keys.some(k=>this.dirty.has(k))){next.set(id,held);continue;}
        const lo=zeros().fill(Infinity),hi=zeros().fill(-Infinity);
        for(const key of region.keys){
          const list=this.boundary.get(key)!;
          for(let i=0;i<list.length;i++){
            const a=i%3,c=Math.floor(list[i]/N);
            lo[a]=Math.min(lo[a],c-1);hi[a]=Math.max(hi[a],c+3);
          }
        }
        const L=this.rimLattice(id,lo,hi),{lattice}=L,[x,y,z]=lattice.g0;
        const cubes:number[]=[];
        for(const key of region.keys){
          const list=this.boundary.get(key)!;
          for(let i=0;i<list.length;i+=3)cubes.push(lattice.index(list[i]-x,list[i+1]-y,list[i+2]-z));
        }
        cubes.sort((a,b)=>a-b);
        points+=L.uncut.length;
        // A split or merge can change the region id without moving a
        // distant bridge. Match by the coordinates of both boundaries.
        if(!held)previous??=[...this.rims.values()].flatMap(p=>this.walks.get(p)??[]);
        const walks:RimWalkCache={previous:held?this.walks.get(held)??[]:previous!,next:[],hits:0};
        this.prepareClip(L,held);
        const part=this.surface(L,cubes,true,walks);
        // The next march supplies its own cubes and gradient function.
        L.cubes=undefined;L.tileGradient=undefined;
        const prior=held&&this.clips.get(held);
        // Equal-sized grids can alternate these columns after eviction.
        // A resize would leave an unusable distance pair in the worker.
        if(this.persistent&&prior?.pia&&prior.uncut!==L.uncut&&prior.uncut.length===L.uncut.length&&L.uncut.length<=2**20)
          this.spare={uncut:prior.uncut,pia:prior.pia};
        const clip={lattice,uncut:L.uncut,pia:this.persistent?L.pia:undefined,pialClip:L.pialClip,nativeCrossings:L.nativeCrossings};
        this.walks.set(part,walks.next);
        reusedWalks+=walks.hits;
        reusedSteps+=walks.steps??0;
        if(held&&sameRim(held,part)){this.clips.set(held,clip);next.set(id,held);continue;}
        this.clips.set(part,clip);
        for(const key of ['wall','pia','weld'] as const)phases[key]+=part.stats.ms[key];
        next.set(id,part);rebuiltRims++;
      }
      // A changed interior sample can invalidate the halo of an opening
      // without changing any drawable row of that opening.
      rim=this.reset||rebuiltRims>0||next.size!==this.rims.size;
      this.rims=next;
      if(!next.size){
        this.spare=undefined;
        this.rimScratch=undefined;
      }
      if(this.grid&&!next.has(this.grid.id)){
        this.grid.retire();
        this.grid=undefined;
      }
    }
    const parts=rim?[...this.rims.values()]:[];
    const rimOrder=compact&&rim?(this.writer??=new RimWriter()).order(parts):undefined;
    const result=finish(rim?joinRims(parts,rimOrder):emptyBand(0),-1);
    // Depth interpolation and exterior samples are memoized queries of
    // the fixed registration. A long swept cut must not keep their entire
    // history alive. Budget a tile plus the two halo cells and high corner.
    // The first tiles of a cut stand in the reach of far more exterior cells than they hold, so while a
    // cut is open the budget has a floor (about 1 MB). Without it every build of a small cut emptied the memo and repeated its depth queries.
    const held=this.live.size+this.boundary.size,blocks=held&&!this.reference?Math.max(held,128):held;
    if(this.depthCache.size>blocks*(SIDE+3)**3)this.depthCache.clear();
    if(this.exteriorPia.size>blocks*(SIDE+2)**3)this.exteriorPia.clear();
    Object.assign(result.stats.ms,phases);
    result.nativeUpdate={reset:this.reset,tiles,clip,rim,rebuiltRims,reusedWalks,reusedSteps,rimOrder};
    this.reset=false;this.dirty.clear();this.clip=new Map();
    const stats=result.stats;
    // A tile-only edit leaves the displayed rims in place.
    if(!rim)for(const part of this.rims.values()){
      for(const key of ['pialLoops','wallLoops','weldedLoops','flippedLoops'] as const)
        stats[key]+=part.stats[key];
      stats.rimVertices=(stats.rimVertices??0)+(part.stats.rimVertices??0);
      stats.rimFallbacks=(stats.rimFallbacks??0)+(part.stats.rimFallbacks??0);
      stats.rimEstimatedNormals=(stats.rimEstimatedNormals??0)+(part.stats.rimEstimatedNormals??0);
    }
    stats.rows=clip.size;stats.latticePoints=points;
    for(const tile of tiles.values())if(tile){
      stats.vertices+=tile.stats.vertices;stats.wallTriangles+=tile.stats.wallTriangles;
      stats.ms.wall+=tile.stats.ms.wall;stats.ms.tissue=(stats.ms.tissue??0)+(tile.stats.ms.tissue??0);
    }
    stats.ms.total=performance.now()-start;
    return result;
  }
}

// Both grids have a full 4-sample halo. At every marched corner all
// 27 neighbours and their central differences are inside and known.
// Preserve the z-fastest walk and both float32 roundings in bandSurface.
function sobel(shade:Float32Array,i:number,row:number,plane:number,values:Float32Array,at:number){
  let x=0,y=0,z=0;
  for(let a=-plane;a<=plane;a+=plane)for(let b=-row;b<=row;b+=row){
    const mid=i+a+b,w=(a?1:2)*(b?1:2);
    for(let j=mid-1;j<=mid+1;j++){
      const weight=j===mid?2*w:w;
      x=Math.fround(x+weight*Math.fround((shade[j+plane]-shade[j-plane])/2));
      y=Math.fround(y+weight*Math.fround((shade[j+row]-shade[j-row])/2));
      z=Math.fround(z+weight*Math.fround((shade[j+1]-shade[j-1])/2));
    }
  }
  values[at]=x;values[at+1]=y;values[at+2]=z;
}

// The opening can span a large box but needs gradients only on
// crossing edges. The grid invalidates their two-sample halo.
function rimGradient({shade,lattice}:BandLattice,{gradients}:NativeRimGrid){
  const [,ny,row]=lattice.size,plane=ny*row;
  // A sweep across a large opening must not retain a vector for every node.
  const temporary=new Float32Array(3);
  return (i:number,out:number[])=>{
    let g=gradients.get(i);
    if(!g){
      g=gradients.size<16384?new Float32Array(3):temporary;
      sobel(shade,i,row,plane,g,0);
      if(g!==temporary)gradients.set(i,g);
    }
    out[0]=g[0];out[1]=g[1];out[2]=g[2];
    return out;
  };
}

class TileNormals {
  private values=new Float32Array(3*TILE_POINTS);
  private valid=new Uint8Array(TILE_POINTS);
  begin(shade:Float32Array){
    const {valid,values}=this;
    valid.fill(0);
    return (i:number,out:number[])=>{
      const k=3*i;
      if(!valid[i]){
        sobel(shade,i,TILE_SIDE,TILE_SIDE*TILE_SIDE,values,k);
        valid[i]=1;
      }
      out[0]=values[k];out[1]=values[k+1];out[2]=values[k+2];
      return out;
    };
  }
}

/** A halo invalidates candidate tiles, not every triangle in them. Remember
 * the crossing list and its complete two-sample gradient stencil. Compare
 * exact scalar values and owners before marching or allocating a new mesh.
 * Each row of a 16³ padded tile fits in one mask. For a fixed tile
 * and local sample the owner is either its grid cell or absent. */
class TileStencil {
  private cubes:number[];
  readonly uncut:Float32Array;
  readonly pia:Float32Array;
  private needed=new Uint16Array(TILE_SIDE*TILE_SIDE);
  private owned=new Uint16Array(TILE_SIDE*TILE_SIDE);
  constructor(L:BandLattice,cubes:number[]){
    this.cubes=cubes;
    this.uncut=L.uncut;
    this.pia=L.pia;
    for(const i of cubes){
      // Each crossing needs both endpoints and two samples on either side.
      const start=Math.floor(i/TILE_SIDE),mask=0b111111<<((i%TILE_SIDE)-2);
      for(let x=start-2*TILE_SIDE;x<=start+3*TILE_SIDE;x+=TILE_SIDE)
        for(let row=x-2;row<=x+3;row++)this.needed[row]|=mask;
    }
    for(let row=0;row<this.needed.length;row++){
      let owned=0;
      for(let bits=this.needed[row];bits;bits&=bits-1){
        const bit=bits&-bits;
        if(L.nodeOwner[row*TILE_SIDE+31-Math.clz32(bit)]!==-1)owned|=bit;
      }
      this.owned[row]=owned;
    }
  }
  matches(L:BandLattice,cubes:number[]){
    if(cubes.length!==this.cubes.length||cubes.some((v,i)=>v!==this.cubes[i]))return false;
    for(let row=0;row<this.needed.length;row++){
      for(let bits=this.needed[row];bits;bits&=bits-1){
        const bit=bits&-bits,i=row*TILE_SIDE+31-Math.clz32(bit);
        if(this.uncut[i]!==L.uncut[i]||this.pia[i]!==L.pia[i]||
          !!(this.owned[row]&bit)!==(L.nodeOwner[i]!==-1))return false;
      }
    }
    return true;
  }
}

function sameRim(a:BandSurface,b:BandSurface){
  const same=(x:ArrayLike<number>,y:ArrayLike<number>)=>{
    if(x.length!==y.length)return false;
    for(let i=0;i<x.length;i++)if(!Object.is(x[i],y[i]))return false;
    return true;
  };
  return same(a.positions,b.positions)&&same(a.normals,b.normals)&&same(a.wall,b.wall)&&same(a.hidden,b.hidden)&&
    same(a.owners,b.owners)&&same(a.pialFace,b.pialFace)&&same(a.pialBary,b.pialBary)&&
    same(a.vertexNodes,b.vertexNodes)&&same(a.vertexWeights,b.vertexWeights)&&
    same(a.nodes.positions,b.nodes.positions)&&same(a.nodes.owners,b.nodes.owners)&&
    same(a.patch.face,b.patch.face)&&same(a.patch.bary,b.patch.bary)&&same(a.patch.triangles,b.patch.triangles)&&
    same(a.patch.sourceFaces,b.patch.sourceFaces)&&same(a.patch.wallVertex??[],b.patch.wallVertex??[]);
}

/** Assemble disjoint rim pieces in canonical order. Only these output
 * buffers cross the worker boundary. Never transfer a cached face or loop. */
function joinRims(parts:BandSurface[],order?:RimOrder){
  const result=emptyBand(0);
  if(!parts.length)return result;
  result.nativeFront=true;
  let vertices=0,nodes=0,faces=0,hidden=0;
  for(const part of parts){
    result.stats.rimVertices=(result.stats.rimVertices??0)+(part.stats.rimVertices??0);
    result.stats.rimFallbacks=(result.stats.rimFallbacks??0)+(part.stats.rimFallbacks??0);
    result.stats.rimEstimatedNormals=(result.stats.rimEstimatedNormals??0)+(part.stats.rimEstimatedNormals??0);
    vertices+=part.owners.length;nodes+=part.nodes.owners.length;
    faces+=part.patch.face.length;hidden+=part.hidden.length;
    for(const key of ['vertices','wallTriangles','patchTriangles','hiddenTriangles','weldTriangles','pialLoops','wallLoops','weldedLoops','flippedLoops'] as const)
      result.stats[key]+=part.stats[key];
  }
  const count=order?.vertexWrites??vertices;
  result.positions=new Float32Array(3*count);
  result.normals=new Float32Array(3*count);
  result.owners=new Int32Array(count);
  // Node numbering, patches and clipping always refer to the canonical surface.
  result.vertexNodes=new Int32Array(4*vertices);
  result.vertexWeights=new Float32Array(4*count);
  result.pialFace=new Int32Array(count);
  result.pialBary=new Float32Array(3*count);
  result.wall=new Uint32Array(3*(order?.faceWrites??result.stats.wallTriangles));
  result.nodes={positions:new Float32Array(3*nodes),owners:new Int32Array(nodes)};
  result.hidden=new Uint32Array(hidden);
  const wallVertex=new Int32Array(faces).fill(-1);
  result.patch={wallVertex,face:new Int32Array(faces),bary:new Float32Array(3*faces),
    triangles:new Uint32Array(3*result.stats.patchTriangles),sourceFaces:new Uint32Array(result.stats.patchTriangles)};
  result.weldReport=[];
  let v=0,n=0,f=0,h=0,w=0,t=0,write=0,face=0;
  for(const p of parts){
    if(order){
      for(let i=0;i<p.owners.length;i++)if(order.vertices[v+i]<0){
        for(let a=0;a<3;a++){
          result.positions[3*write+a]=p.positions[3*i+a];
          result.normals[3*write+a]=p.normals[3*i+a];
          result.pialBary[3*write+a]=p.pialBary[3*i+a];
        }
        for(let a=0;a<4;a++)result.vertexWeights[4*write+a]=p.vertexWeights[4*i+a];
        result.owners[write]=p.owners[i];result.pialFace[write]=p.pialFace[i];
        write++;
      }
      for(let i=0;i<p.wall.length;i+=3)if(order.faces[face++]<0){
        for(let a=0;a<3;a++)result.wall[w++]=rimSlot(order.vertices[v+p.wall[i+a]]);
      }
    }else{
      result.positions.set(p.positions,3*v);result.normals.set(p.normals,3*v);
      result.owners.set(p.owners,v);result.vertexWeights.set(p.vertexWeights,4*v);
      result.pialFace.set(p.pialFace,v);result.pialBary.set(p.pialBary,3*v);
      for(let i=0;i<p.wall.length;i++)result.wall[w++]=p.wall[i]+v;
    }
    result.nodes.positions.set(p.nodes.positions,3*n);result.nodes.owners.set(p.nodes.owners,n);
    for(let i=0;i<p.vertexNodes.length;i++){
      const j=p.vertexNodes[i];result.vertexNodes[4*v+i]=j<0?j:j+n;
    }
    result.hidden.set(p.hidden,h);
    if(p.patch.wallVertex)p.patch.wallVertex.forEach((i,j)=>{if(i>=0)wallVertex[f+j]=i+v;});
    result.patch.face.set(p.patch.face,f);result.patch.bary.set(p.patch.bary,3*f);
    result.patch.sourceFaces.set(p.patch.sourceFaces,t/3);
    for(let i=0;i<p.patch.triangles.length;i++)result.patch.triangles[t++]=p.patch.triangles[i]+f;
    result.weldReport.push(...p.weldReport??[]);
    v+=p.owners.length;n+=p.nodes.owners.length;f+=p.patch.face.length;h+=p.hidden.length;
  }
  return result;
}
