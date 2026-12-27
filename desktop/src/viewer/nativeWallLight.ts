import {finishProbes,TissueClassField,type DeepProbes} from './cavityTissue.ts';
import type {MaterialBandInit} from './materialBoundaryCore.ts';
import type {BufferGeometry,BufferAttribute} from 'three';

export type LightJob={key:number;seq:number;samples:Float64Array;count:number;pooled?:boolean};
type LightReply=Pick<LightJob,'key'|'seq'>&ReturnType<typeof finishProbes>&{ms:number};

/** One current topology generation per block, shared by all later poses
 * using its rest mesh. Dispose and Reset forget all previous generations. */
export class NativeWallLight {
  private worker?:Worker;
  private pending=new Map<number,{seq:number;geometry:BufferGeometry;probes:DeepProbes}>();
  private fallback?:TissueClassField;
  private init:Pick<MaterialBandInit,'shape'|'labels'|'regions'>;
  private redraw:()=>void;
  private readonly pooled:boolean;
  private buffers=new Map<number,ArrayBuffer>();
  constructor(init:Pick<MaterialBandInit,'labels'|'regions'|'shape'>,redraw:()=>void,pooled=false){
    this.pooled=pooled;
    const {labels,regions,shape}=init;
    this.init={labels,regions,shape};
    this.redraw=redraw;
    if(typeof Worker==='undefined')return;
    try{
      const worker=this.worker=new Worker(new URL('./nativeWallLight.worker.ts',import.meta.url),{type:'module'});
      worker.onmessage=({data}:MessageEvent<LightReply>)=>{
        if(this.worker!==worker)return;
        if(this.apply(data))this.redraw();
        // Recycle even superseded jobs, only after any live range was
        // copied to the geometry. One buffer per power of two, <4 MiB.
        const buffer=data.tint.buffer;
        if(this.pooled&&buffer instanceof ArrayBuffer&&buffer.byteLength<=2**21)
          this.buffers.set(buffer.byteLength,buffer);
      };
      worker.onerror=worker.onmessageerror=()=>this.recover();
      worker.postMessage(this.init);
    }catch{this.recover();}
  }
  private recover(){
    this.worker?.terminate();this.worker=undefined;
    if(!this.pending.size)return;
    const {labels,regions,shape}=this.init;
    const field=this.fallback??=new TissueClassField(labels,shape,regions);
    for(const [key,{seq,probes}] of this.pending)
      this.apply({key,seq,ms:0,...finishProbes(field,probes.samples,probes.count)});
    this.redraw();
  }
  replace(key:number,seq:number,geometry?:BufferGeometry,probes?:DeepProbes){
    this.pending.delete(key);
    if(!probes||!geometry)return;
    this.pending.set(key,{seq,geometry,probes});
    if(!this.worker){this.recover();return;}
    try{
      const {samples,count}=probes;
      if(!this.pooled){
        this.worker.postMessage({key,seq,count,samples:samples.slice(0,8*count)} satisfies LightJob);
        return;
      }
      // Eight doubles in, seven floats out per vertex. Retain the sparse
      // input for local recovery if a worker terminates during transfer.
      const bytes=2**Math.ceil(Math.log2(92*count));
      const buffer=this.buffers.get(bytes)??new ArrayBuffer(bytes);
      this.buffers.delete(bytes);
      const input=new Float64Array(buffer,0,8*count);
      input.set(samples.subarray(0,input.length));
      this.worker.postMessage({key,seq,count,samples:input,pooled:true} satisfies LightJob,[buffer]);
    }catch{this.recover();}
  }
  private apply({key,seq,tissue,tint}:LightReply){
    const block=this.pending.get(key);
    if(!block||seq!==block.seq)return false;
    this.pending.delete(key);
    const {geometry,probes:{indices,count}}=block;
    const update=(name:string,source:Float32Array)=>{
      const attr=geometry.getAttribute(name) as BufferAttribute,n=attr.itemSize,dst=attr.array;
      let lo=dst.length,hi=0;
      for(let i=0;i<count;i++)for(let c=0;c<n;c++){
        const at=indices[i]*n+c,v=source[i*n+c];
        if(dst[at]===v)continue;
        dst[at]=v;lo=Math.min(lo,at);hi=Math.max(hi,at+1);
      }
      if(hi<=lo)return false;
      attr.addUpdateRange(lo,hi-lo);attr.needsUpdate=true;return true;
    };
    const changed=update('wallTint',tint);
    return update('wallTissue',tissue)||changed;
  }
  dispose(){this.pending.clear();this.buffers.clear();this.worker?.terminate();this.worker=undefined;}
}
