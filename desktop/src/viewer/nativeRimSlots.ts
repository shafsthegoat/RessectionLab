/** The weld can renumber every vertex when a single edge changes.
 * Keep payload slots stable across that renumbering. Each order entry
 * names a resident slot, or its complement for a new payload row. Node
 * ids and the patch still use the unmodified canonical numbering. */
import type {BandSurface} from './materialBoundarySurface.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';

export interface RimOrder {
  sequence:number;
  vertices:Int32Array;faces:Int32Array;
  vertexWrites:number;faceWrites:number;
  vertexLimit:number;faceLimit:number;
}

export const rimSlot=(v:number)=>v<0?~v:v;

/** Rebuild the lookup in alternating buffers. Locations point into
 * slots in insertion order. That order determines which retired rows
 * are available first at the next frame. */
class RimIndex {
  private keys=new Int32Array(0);
  entries=new Int32Array(0);
  slots=new Int32Array(0);
  count=0;
  begin(n:number){
    const size=2**Math.ceil(Math.log2(Math.max(16,2*n)));
    if(this.entries.length<size||this.entries.length>4*size){
      this.keys=new Int32Array(size);
      this.entries=new Int32Array(size);
      this.slots=new Int32Array(size/2);
    }
    this.entries.fill(-1);
    this.count=0;
  }
  find(key:number){
    const mask=this.entries.length-1;
    let i=Math.imul(key^(key>>>16),0x45d9f3b)&mask;
    while(this.entries[i]>=0&&this.keys[i]!==key)i=(i+1)&mask;
    return i;
  }
  put(i:number,key:number,slot:number){
    this.keys[i]=key;this.entries[i]=this.count;this.slots[this.count++]=slot;
  }
}

/** A hash only selects a candidate. Check every word, including the
 * sign of zero. Do not recycle lost slots until after matching faces. */
class Slots {
  private old=new RimIndex();
  private next=new RimIndex();
  private free:number[]=[];
  private words=new Int32Array(0);
  limit=0;
  readonly row:Int32Array;
  constructor(width:number){this.row=new Int32Array(width);}
  begin(reset:boolean,count:number){
    this.next.begin(count);
    if(!reset)return;
    this.old=new RimIndex();
    this.free=[];
    this.limit=0;
    this.words=new Int32Array(0);
  }
  bind(){
    const row=this.row,n=row.length;
    let key=0;
    for(let j=0;j<n;j++)key=Math.imul(key^row[j],0x9e3779b1);
    // Coincident copies have distinct owners in canonical order.
    let at=this.next.find(key);
    while(this.next.entries[at]>=0){
      key=(key+1)|0;
      at=this.next.find(key);
    }
    const index=this.old.count?this.old.entries[this.old.find(key)]:-1;
    if(index>=0){
      const prior=this.old.slots[index];
      let j=0;
      while(j<n&&row[j]===this.words[prior*n+j])j++;
      if(j===n){
        // next already owns this key, so it cannot be looked up again.
        this.old.slots[index]=-1;
        this.next.put(at,key,prior);
        return prior;
      }
    }
    const slot=this.free.pop()??this.limit++;
    if((slot+1)*n>this.words.length){
      const grown=new Int32Array(Math.max(n*16,this.words.length*2));
      grown.set(this.words);
      this.words=grown;
    }
    this.words.set(row,slot*n);
    this.next.put(at,key,slot);
    return ~slot;
  }
  end(){
    for(let i=0;i<this.old.count;i++){
      const slot=this.old.slots[i];
      if(slot>=0)this.free.push(slot);
    }
    const previous=this.old;
    this.old=this.next;
    this.next=previous;
  }
}

export class RimWriter {
  private vertices=new Slots(15);
  private faces=new Slots(3);
  private sequence=0;
  order(parts:BandSurface[]):RimOrder{
    const vertexCount=parts.reduce((n,p)=>n+p.owners.length,0);
    const faceCount=parts.reduce((n,p)=>n+p.wall.length/3,0);
    const vertices=new Int32Array(vertexCount),faces=new Int32Array(faceCount);
    const reset=this.vertices.limit>4*vertexCount||this.faces.limit>4*faceCount;
    this.vertices.begin(reset,vertexCount);
    this.faces.begin(reset,faceCount);
    const row=this.vertices.row,values=new Float32Array(row.buffer);
    let v=0,f=0,vertexWrites=0,faceWrites=0;
    for(const p of parts){
      const base=v;
      for(let i=0;i<p.owners.length;i++){
        for(let a=0;a<3;a++){
          values[a]=p.positions[3*i+a];values[3+a]=p.normals[3*i+a];
          values[6+a]=p.pialBary[3*i+a];
        }
        for(let a=0;a<4;a++)values[9+a]=p.vertexWeights[4*i+a];
        row[13]=p.owners[i];row[14]=p.pialFace[i];
        const slot=this.vertices.bind();
        vertices[v++]=slot;
        if(slot<0)vertexWrites++;
      }
      for(let i=0;i<p.wall.length;i+=3){
        for(let a=0;a<3;a++)this.faces.row[a]=rimSlot(vertices[base+p.wall[i+a]]);
        const slot=this.faces.bind();
        faces[f++]=slot;
        if(slot<0)faceWrites++;
      }
    }
    this.vertices.end();this.faces.end();
    return {sequence:++this.sequence,vertices,faces,vertexWrites,faceWrites,
      vertexLimit:this.vertices.limit,faceLimit:this.faces.limit};
  }
}

function storage<T extends Int32Array|Uint32Array>(a:T,n:number):T{
  if(n<=a.length&&4*n>=a.length)return a;
  const C=a.constructor as {new(length:number):T};
  const next=new C(n>a.length?Math.max(n,2*a.length):n);
  next.set(a.subarray(0,next.length));
  return next;
}

/** Owned by one ordered worker lane. A published view can be held
 * while the next is prepared, so only private slot storage is mutable.
 * Expand in canonical order for picking, clipping and the GPU. */
export class RimReader {
  private sequence=0;
  private columns=new Map<string,Int32Array>();
  private faces=new Uint32Array(0);
  install(result:MaterialBandResult){
    const u=result.nativeUpdate,order=u?.rimOrder;
    if(!order)return;
    const {vertices,faces,vertexWrites,faceWrites,vertexLimit,faceLimit}=order;
    if(order.sequence!==(u!.reset?1:this.sequence+1)||result.wall.length!==3*faceWrites)
      throw Error('Out of order native rim');
    this.sequence=order.sequence;
    const inverse=new Int32Array(vertexLimit);
    for(let i=0;i<vertices.length;i++)inverse[rimSlot(vertices[i])]=i;
    const restore=<T extends Float32Array|Int32Array>(name:string,updates:T,width:1|3|4):T=>{
      if(updates.length!==vertexWrites*width)throw Error('Incomplete native rim column '+name);
      const C=updates.constructor as {new(length:number):T};
      // All columns carry 32-bit words. Copy them as such so every
      // pass uses a single representation, including signed zero.
      const cache=storage(this.columns.get(name)??new Int32Array(0),vertexLimit*width);
      this.columns.set(name,cache);
      const input=new Int32Array(updates.buffer,updates.byteOffset,updates.length);
      const out=new C(width*vertices.length),words=new Int32Array(out.buffer);
      for(let i=0,j=0,k=0;i<vertices.length;i++){
        const slot=vertices[i],at=width*rimSlot(slot);
        if(slot<0){
          cache[at]=input[j++];
          if(width>1){
            cache[at+1]=input[j++];cache[at+2]=input[j++];
            if(width===4)cache[at+3]=input[j++];
          }
        }
        words[k++]=cache[at];
        if(width>1){
          words[k++]=cache[at+1];words[k++]=cache[at+2];
          if(width===4)words[k++]=cache[at+3];
        }
      }
      return out;
    };
    result.positions=restore('positions',result.positions,3);
    result.normals=restore('normals',result.normals,3);
    result.owners=restore('owners',result.owners,1);
    result.vertexWeights=restore('vertexWeights',result.vertexWeights,4);
    result.pialFace=restore('pialFace',result.pialFace,1);
    result.pialBary=restore('pialBary',result.pialBary,3);
    result.tint=restore('tint',result.tint,3);
    result.tissue=restore('tissue',result.tissue,4);
    if(result.depthMm)result.depthMm=restore('depth',result.depthMm,1);
    this.faces=storage(this.faces,3*faceLimit);
    const wall=new Uint32Array(3*faces.length);
    for(let i=0,j=0;i<faces.length;i++){
      const slot=faces[i],at=3*rimSlot(slot);
      if(slot<0){
        this.faces[at]=result.wall[j++];this.faces[at+1]=result.wall[j++];this.faces[at+2]=result.wall[j++];
      }
      wall[3*i]=inverse[this.faces[at]];
      wall[3*i+1]=inverse[this.faces[at+1]];
      wall[3*i+2]=inverse[this.faces[at+2]];
    }
    result.wall=wall;
    delete u!.rimOrder;
  }
}
