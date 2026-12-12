/** Parallel cooks for one accepted view. The caller owns installation, rendering and fencing. */
import type {BrainShiftGrid,BrainShiftViewV1} from './brainShiftField';
import type {Affine} from './coordinates';
import type {VesselMotionBuffers,VesselMotionPlan,VesselMotionSource} from './sourceMotionGeometry';

export type SourceMotionRequest = {type:'init';source:VesselMotionSource}
  | {type:'vessels';seq:number;plan:VesselMotionPlan}
  | {type:'shift';seq:number;view:BrainShiftViewV1;affine:Affine};
export type SourceMotionReply = {type:'error';seq:number;message:string}
  | {type:'vessels';seq:number;walls:VesselMotionBuffers[];cookMs:number}
  | {type:'shift';seq:number;grid:BrainShiftGrid|null;cookMs:number};
export type PreparedSourceMotion = {walls:VesselMotionBuffers[];grid?:BrainShiftGrid|null;cookMs:number[];transferBytes:number};

type Job=Exclude<SourceMotionRequest,{type:'init'}>;

/** Try the measured two-vessel-worker partition, with a separate shift cook when needed. */
export class SourceMotionPreparation {
  private workers:Worker[]=[];
  private shiftWorker?:Worker;
  private readonly cancellations=new Set<()=>void>();
  private readonly lostWorkers=new WeakSet<Worker>();
  private seq=0;

  private create(source?:VesselMotionSource){
    const worker=new Worker(new URL('./sourceMotion.worker.ts',import.meta.url),{type:'module'});
    this.workers.push(worker);
    worker.onerror=()=>{this.lostWorkers.add(worker);};
    if(source)worker.postMessage({type:'init',source} satisfies SourceMotionRequest);
    return worker;
  }

  private run(worker:Worker,request:Job):Promise<SourceMotionReply>{
    return new Promise((resolve,reject)=>{
      const finish=()=>{
        worker.onmessage=worker.onmessageerror=null;
        worker.onerror=()=>{this.lostWorkers.add(worker);};
        this.cancellations.delete(cancel);
      };
      const cancel=()=>{finish();reject(Error('Source motion worker discontinued'));};
      const fail=(message:string)=>{finish();reject(Error(message));};
      this.cancellations.add(cancel);
      worker.onmessage=({data}:MessageEvent<SourceMotionReply>)=>{
        if(data.seq!==request.seq)return;
        if(data.type==='error'){fail(data.message);return;}
        if(data.type!==request.type){fail('Source motion worker returned another kind of result');return;}
        finish();resolve(data);
      };
      worker.onerror=()=>{this.lostWorkers.add(worker);fail('Source motion worker failed to load or run');};
      worker.onmessageerror=()=>fail('Source motion worker result could not be read');
      try{worker.postMessage(request);}catch(cause){fail(cause instanceof Error?cause.message:String(cause));}
    });
  }

  async prepare(source:VesselMotionSource,plan:VesselMotionPlan,faceCounts:ReadonlyMap<number,number>,shift?:BrainShiftViewV1):Promise<PreparedSourceMotion>{
    const seq=++this.seq;
    if(this.workers.some(worker=>this.lostWorkers.has(worker)))this.dispose();
    if(!this.workers.length){this.create(source);this.create(source);}
    const batches=[{walls:[] as VesselMotionPlan['walls'],weight:0},{walls:[] as VesselMotionPlan['walls'],weight:0}];
    const cost=(wall:VesselMotionPlan['walls'][number])=>(plan.paths.get(wall.index)?.pointsRasMm.length??0)*(1+2*wall.adjacent.length)+
      (wall.exterior?(faceCounts.get(wall.index)??0)*.06:0);
    for(const wall of [...plan.walls].sort((a,b)=>cost(b)-cost(a))){
      const batch=batches[0].weight<=batches[1].weight?batches[0]:batches[1];batch.walls.push(wall);batch.weight+=cost(wall);
    }
    // The scene plan also owns the immutable scan and bookkeeping for installation.
    // Workers already hold the scan. Only clone the inputs used by this batch.
    const work=batches.map(({walls},i)=>{
      const paths:VesselMotionPlan['paths']=new Map();
      for(const wall of walls){
        for(const index of [wall.index,...wall.adjacent])paths.set(index,plan.paths.get(index)!);
      }
      return this.run(this.workers[i],{type:'vessels',seq,plan:{walls,paths,removed:plan.removed}});
    });
    if(shift){this.shiftWorker??=this.create();work.push(this.run(this.shiftWorker,{type:'shift',seq,view:shift,affine:source.affine}));}
    const ready=await Promise.all(work),walls=ready.flatMap(row=>row.type==='vessels'?row.walls:[]);
    const shiftResult=ready.find(row=>row.type==='shift');
    let transferBytes=0;
    const byIndex=new Map(walls.map(wall=>[wall.index,wall]));
    if(byIndex.size!==plan.walls.length||walls.length!==plan.walls.length)throw Error('Incomplete source vessel update');
    const ordered=plan.walls.map(({index,exterior})=>{
      const wall=byIndex.get(index);
      if(!wall||!(wall.positions instanceof Float32Array)||!(wall.normals instanceof Float32Array)||!(wall.cells instanceof Int32Array)||
        !(wall.indices instanceof Uint16Array||wall.indices instanceof Uint32Array)||wall.indices.length%3||
        wall.positions.length!==wall.normals.length||wall.positions.length!==3*wall.cells.length||!!wall.exterior!==exterior)
        throw Error('Invalid source vessel buffers');
      for(const vertex of wall.indices)if(vertex>=wall.cells.length)throw Error('Source vessel index exceeds its accepted vertices');
      transferBytes+=wall.positions.byteLength+wall.normals.byteLength+wall.indices.byteLength+wall.cells.byteLength;
      return wall;
    });
    const grid=shiftResult?.grid;
    if(grid){
      if(!(grid.data instanceof Uint8Array)||grid.data.length!==4*grid.size[0]*grid.size[1]*grid.size[2]||
        (grid.dense&&(!(grid.dense.data instanceof Uint8Array)||grid.dense.data.length!==grid.dense.size[0]*grid.dense.size[1]*grid.dense.size[2])))
        throw Error('Invalid source shift buffers');
      transferBytes+=grid.data.byteLength+(grid.dense?.data.byteLength??0);
    }
    return {walls:ordered,...(shiftResult?{grid}:{}),transferBytes,cookMs:ready.map(row=>row.type==='error'?0:row.cookMs)};
  }

  dispose(){
    for(const cancel of this.cancellations)cancel();
    for(const worker of this.workers)worker.terminate();
    this.workers=[];this.shiftWorker=undefined;
  }
}
