import {BufferGeometry} from 'three';
import {WetFloorBuffer,posedFloorBounds} from './surgicalFieldOptics.ts';
import {rimBlock} from './nativeFilmBlocks.ts';
import type {FieldColumns} from './nativeFieldRows.ts';
import {nativeRayBlocks,runSize} from './nativeRayBlocks.ts';
import {NativeFilmBlocks,type DenseFilm} from './nativeFilmBlocks.ts';
import {resolveLiquid,type LiquidInput,type LiquidOutput} from './nativeLiquidJob.ts';
import {NativeFluidSlabs} from './nativeWorld.ts';
import {VectorRows} from './nativeFieldRows.ts';
import {NativeCorticalMotion} from './nativeCorticalMotion.ts';
import {vertexFaceAdjacency} from './incrementalVertexUpdate.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';

export type GuardWall=Pick<MaterialBandResult,'positions'|'wall'>&{normals?:Float32Array};
type Sheet={indices:Uint32Array;positions:Float32Array};
export type PoseInit={
  persistent?:boolean; columns?:boolean; fullReductions?:boolean; tent?:boolean;
  shape:readonly number[]; affine:readonly (readonly number[])[];
  labels:Uint16Array; regions:number[]; rest:Float32Array; triangles:Uint32Array;
};
export type PoseInput={
  wet?:FieldColumns;liquid?:LiquidInput;film?:DenseFilm|null;
  seq:number; keys:Int32Array; values:Float64Array; removed?:Int32Array; packet?:Sheet|null;
  rim?:GuardWall; hidden?:Uint32Array; reset?:boolean;
  tiles?:Map<number,GuardWall|null>;
};
export type PoseReply={floor?:Map<number,Int32Array>;sheetBoxes?:Float32Array;sheetMargins?:Float64Array;clots?:Map<number,Float32Array>;liquid?:LiquidOutput;seq:number;corrections:Float64Array;sheet?:Sheet;ms:number;vertices:number};

/** Private to one ordered native band. The sequential guard can read a
 * correction made on a different tile earlier in the same sweep. Retain
 * rest blocks and their edge stencils in the same order as the installer. */
export class NativeBandPose {
  private readonly tiles=new Map<number,GuardWall>();
  private rim?:GuardWall;
  private hidden?:Uint32Array;
  private removed=new Set<number>();
  private packed?:VectorRows;
  private readonly films=new NativeFilmBlocks();
  private activeFilm?:DenseFilm;
  private sentBounds=false;
  private readonly slabs=new NativeFluidSlabs();
  private readonly field:NativeCorticalMotion;
  private readonly init:PoseInit;
  private adjacency?:ReturnType<typeof vertexFaceAdjacency>;
  constructor(init:PoseInit){
    this.init=init;
    const regions=new Set(init.regions);
    this.field=new NativeCorticalMotion(init.shape,init.affine,{},
      id=>regions.has(init.labels[id])&&!this.removed.has(id),init.fullReductions,init.tent);
  }
  private readonly probes=new WetFloorBuffer();
  private readonly floorBlocks=new WeakMap<GuardWall,{g:BufferGeometry;inward:Float32Array;motion:Float32Array;box:ReturnType<typeof posedFloorBounds>}>();
  private sampleFloor(columns:FieldColumns,margin:number){
    const wet:Record<string,number>={};
    for(let i=0;i<columns.keys.length;i++)wet[columns.keys[i]]=columns.values[i];
    const shape=this.init.shape as [number,number,number];
    const floor=new Map<number,Int32Array>();
    const visit=(block:GuardWall,key:number)=>{
      if(!block.wall.length||!block.normals)return;
      let held=this.floorBlocks.get(block);
      if(!held){
        held={g:new BufferGeometry(),box:posedFloorBounds(block.positions),inward:block.normals.map(x=>-x),motion:new Float32Array(4*block.positions.length/3)};
        this.floorBlocks.set(block,held);
      }
      if(this.probes.outsideWetLedger(held.box,wet,shape,margin))return;
      this.field.offsets(block.positions,held.motion);
      const rows=this.probes.sampleBlock(held.g,block.wall,block.positions,held.motion,held.inward,wet,shape);
      if(rows)floor.set(key,rows);
    };
    visit(this.rim!,rimBlock);
    this.tiles.forEach(visit);
    return floor;
  }
  // A vertex usually has several incident faces in the same ray block.
  // Compile the distinct block ids only after the binding repeats. Use the
  // original adjacency directly when every packet has different vertices.
  private probeIndices?:Uint32Array;
  private probeRuns?:{starts:Uint32Array;runs:Uint32Array};
  private sheetMargins({indices,positions}:Sheet){
    const {rest,triangles}=this.init,{offsets,faces}=this.adjacency!;
    const margins=new Float64Array(Math.ceil(triangles.length/runSize));
    if(this.probeIndices!==indices){
      this.probeIndices=indices;
      this.probeRuns=undefined;
    }else if(this.init.persistent&&!this.probeRuns){
      const starts=new Uint32Array(indices.length+1),runs:number[]=[];
      for(let i=0;i<indices.length;i++){
        const v=indices[i];
        let previous=-1;
        for(let j=offsets[v];j<offsets[v+1];j++){
          const run=Math.floor(3*faces[j]/runSize);
          if(previous!==run){runs.push(run);previous=run;}
        }
        starts[i+1]=runs.length;
      }
      this.probeRuns={starts,runs:Uint32Array.from(runs)};
    }
    const lookup=this.probeRuns;
    for(let i=0;i<indices.length;i++){
      const v=indices[i];
      let moved=0;
      for(let a=0;a<3;a++)moved=Math.max(moved,Math.abs(positions[3*i+a]-rest[3*v+a]));
      if(!moved)continue;
      if(lookup){
        for(let j=lookup.starts[i];j<lookup.starts[i+1];j++){
          const run=lookup.runs[j];
          if(moved>margins[run])margins[run]=moved;
        }
      }else for(let j=offsets[v];j<offsets[v+1];j++){
        const run=Math.floor(3*faces[j]/runSize);
        if(moved>margins[run])margins[run]=moved;
      }
    }
    return margins;
  }
  prepare(input:PoseInput,packed?:VectorRows):PoseReply{
    const start=performance.now();
    const {seq,keys,values,tiles,removed,packet}=input;
    if(input.reset)this.tiles.clear();
    if(input.rim)this.rim=input.rim;
    if(input.hidden)this.hidden=input.hidden;
    if(tiles)for(const [id,wall] of tiles){
      this.tiles.delete(id);
      if(wall)this.tiles.set(id,wall);
    }
    if(!this.rim)throw Error('Native motion missing rim');
    this.packed=packed??new VectorRows(keys,values,this.packed);
    const field=this.field;
    if(removed){
      const before=this.removed,after=this.removed=new Set(removed),changed:number[]=[];
      for(const id of before)if(!after.has(id))changed.push(id);
      for(const id of after)if(!before.has(id))changed.push(id);
      const {labels,regions}=this.init;
      field.retain(id=>regions.includes(labels[id])&&!after.has(id),changed);
    }
    field.update(this.packed.record());
    const pieces=[this.rim,...this.tiles.values()];
    field.protect(pieces,true,this.init.persistent,this.init.columns);
    const fixes:number[]=[];
    let clamped=0;
    field.eachCorrection((x,y,z,d)=>{
      clamped=Math.max(clamped,Math.abs(d.x),Math.abs(d.y),Math.abs(d.z));
      const q=field.projection(d)!;
      fixes.push(x,y,z,d.x,d.y,d.z,q[0],q[1],q[2],q[3],q[4],q[5],q[6]);
    });
    let sheet:Sheet|undefined,sheetBoxes:Float32Array|undefined,sheetMargins:Float64Array|undefined;
    if(this.hidden?.length){
      const {rest,triangles}=this.init;
      this.adjacency??=vertexFaceAdjacency(triangles,rest.length/3);
      const posed=field.sheet(rest,triangles,this.adjacency,this.hidden,packet);
      sheet={indices:posed.indices.slice(),positions:posed.positions};
      if(!this.sentBounds||input.reset){
        sheetBoxes=nativeRayBlocks(rest,triangles);
        this.sentBounds=true;
      }
      // Each run of faces by its own largest motion: one retracted fold does not widen the ray test of the whole sheet.
      sheetMargins=this.sheetMargins(posed);
    }
    const prior=this.activeFilm;
    const changed=input.film&&(!prior||input.film.spacing!==prior.spacing||
      input.film.points.length!==prior.points.length||input.film.points.some((v,i)=>v!==prior.points[i]));
    if(input.film===null||input.reset)this.films.clear();
    if(input.film!==undefined)this.activeFilm=input.film??undefined;
    const clots=this.activeFilm?(changed||input.rim||input.tiles?
      this.films.update(this.activeFilm,this.rim,this.tiles):new Map<number,Float32Array>()):undefined;
    const liquid=input.liquid?resolveLiquid(input.liquid,this.slabs):undefined;
    const wet=input.wet??input.liquid?.columns;
    const floor=wet?.keys.length?this.sampleFloor(wet,field.motionBound(values,clamped)):undefined;
    return {seq,floor,sheetBoxes,sheetMargins,clots,liquid,corrections:Float64Array.from(fixes),sheet,ms:performance.now()-start,
      vertices:pieces.reduce((n,w)=>n+w.positions.length/3,0)};
  }
}
