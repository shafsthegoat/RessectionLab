import {fluidRows,type FieldColumns} from './nativeFieldRows.ts';
import {nativeFluidBodies,type NativeFluidInput,NativeFluidSlabs,type WallRows} from './nativeWorld.ts';
import type {FluidBodiesV2} from './liquidLevel.ts';

/** A wet cell reads the retained mask, never the distances or the pia
 * companion. Take just those words before the decoder can reuse the wall.
 * Both key lists are ascending. Distinguish a missing row from all free. */
function wetMasks(wall:WallRows|undefined,wet:Int32Array,n:number){
  if(!wall)return;
  const width=1+Math.ceil(n**3/32);
  const data=new Uint32Array(width*wet.length),keys=new Int32Array(wet.length);
  let rows=0;
  for(let i=0,j=0;i<wet.length;i++){
    while(j<wall.rows&&wall.keys[j]<wet[i])j++;
    if(j===wall.rows)break;
    if(wall.keys[j]!==wet[i])continue;
    keys[rows]=wet[i];
    for(let k=0;k<width;k++)data[rows*width+k]=wall.data[j*wall.width+k];
    rows++;
  }
  return {width,rows,keys,data};
}
export type LiquidInput=Omit<NativeFluidInput,'fluid'>&{columns:FieldColumns};
export type LiquidOutput=FluidBodiesV2['bodies'];
const pending=new WeakMap<object,LiquidInput>();
export function liquidJob(record?:object){return record&&pending.get(record);}
export function installLiquid(record:object,bodies:LiquidOutput){
  if(!pending.delete(record))return;
  Object.defineProperty(record,'bodies',{value:bodies,enumerable:true});
}
export function resolveLiquid(input:LiquidInput,cache:NativeFluidSlabs){
  return nativeFluidBodies({...input,fluid:undefined},cache)!.bodies;
}

/** One ordered view, one result. The first synchronous reader also
 * works without a worker, with the identical slab solver and snapshot.
 * A delayed worker reply cannot replace an already observed result. */
export function prepareLiquid(input:NativeFluidInput,cache:NativeFluidSlabs){
  const columns=fluidRows(input.fluid);
  if(!columns?.keys.length)return nativeFluidBodies(input,cache);
  const {fluid,wall,...frame}=input;
  const record=nativeFluidBodies({...frame,fluid:undefined});
  if(!record)return null;
  const job={...frame,columns,wall:wetMasks(wall,columns.keys,input.subSamplesPerAxis??4)};
  pending.set(record,job);
  Object.defineProperty(record,'bodies',{configurable:true,enumerable:true,get(){
    const bodies=resolveLiquid(job,cache);
    installLiquid(record,bodies);
    return bodies;
  }});
  return record;
}
