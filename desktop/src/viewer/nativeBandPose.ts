import {NativeCorticalMotion} from './nativeCorticalMotion.ts';
import {vertexFaceAdjacency} from './incrementalVertexUpdate.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';

export type GuardWall=Pick<MaterialBandResult,'positions'|'wall'>;
type Sheet={indices:Uint32Array;positions:Float32Array};
export type PoseInit={
  shape:readonly number[]; affine:readonly (readonly number[])[];
  labels:Uint16Array; regions:number[]; rest:Float32Array; triangles:Uint32Array;
};
export type PoseInput={
  seq:number; keys:Int32Array; values:Float64Array; removed?:Int32Array; packet?:Sheet|null;
  rim?:GuardWall; hidden?:Uint32Array; reset?:boolean;
  tiles?:Map<number,GuardWall|null>;
};
export type PoseReply={seq:number;corrections:Float64Array;sheet?:Sheet;ms:number;vertices:number};

/** Private to one ordered native band. The sequential guard can read a
 * correction made on a different tile earlier in the same sweep. Retain
 * rest blocks and their edge stencils in the same order as the installer. */
export class NativeBandPose {
  private readonly tiles=new Map<number,GuardWall>();
  private rim?:GuardWall;
  private hidden?:Uint32Array;
  private removed=new Set<number>();
  private readonly rows:Record<number,number[]>={};
  private readonly field:NativeCorticalMotion;
  private readonly init:PoseInit;
  private adjacency?:ReturnType<typeof vertexFaceAdjacency>;
  constructor(init:PoseInit){
    this.init=init;
    const regions=new Set(init.regions);
    this.field=new NativeCorticalMotion(init.shape,init.affine,this.rows,
      id=>regions.has(init.labels[id])&&!this.removed.has(id));
  }
  private keys:Int32Array=new Int32Array();
  prepare(input:PoseInput):PoseReply{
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
    // Retain scratch rows only for the active cells. A row absent from
    // this publication has zero displacement even if it moved last tick.
    const rows=this.rows;
    for(let i=0,j=0;i<this.keys.length;i++){
      const id=this.keys[i];
      while(j<keys.length&&keys[j]<id)j++;
      if(keys[j]!==id)delete rows[id];
    }
    this.keys=keys;
    for(let i=0;i<keys.length;i++){
      const row=rows[keys[i]]??=[0,0,0];
      row[0]=values[3*i];row[1]=values[3*i+1];row[2]=values[3*i+2];
    }
    const field=this.field;
    if(removed){
      const before=this.removed,after=this.removed=new Set(removed),changed:number[]=[];
      for(const id of before)if(!after.has(id))changed.push(id);
      for(const id of after)if(!before.has(id))changed.push(id);
      const {labels,regions}=this.init;
      field.retain(id=>regions.includes(labels[id])&&!after.has(id),changed);
    }
    field.update(rows);
    const pieces=[this.rim,...this.tiles.values()];
    field.protect(pieces,true);
    const fixes:number[]=[];
    field.eachCorrection((x,y,z,d)=>{
      const q=field.projection(d)!;
      fixes.push(x,y,z,d.x,d.y,d.z,q[0],q[1],q[2],q[3],q[4],q[5],q[6]);
    });
    let sheet:Sheet|undefined;
    if(this.hidden?.length){
      const {rest,triangles}=this.init;
      this.adjacency??=vertexFaceAdjacency(triangles,rest.length/3);
      const posed=field.sheet(rest,triangles,this.adjacency,this.hidden,packet);
      sheet={indices:posed.indices.slice(),positions:posed.positions};
    }
    return {seq,corrections:Float64Array.from(fixes),sheet,ms:performance.now()-start,
      vertices:pieces.reduce((n,w)=>n+w.positions.length/3,0)};
  }
}
