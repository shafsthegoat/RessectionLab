import type {BandLattice} from './materialBoundarySurface.ts';

/** A rim revisits the same box for many cuts. Keep only the most recent
 * padded grid. The published wall, patches and nodes own separate buffers.
 * The cell set lives across tile-only edits until this rim is rebuilt. */
export class NativeRimGrid {
  readonly pending=new Set<number>();
  private readonly first:number[];
  private readonly end:number[];
  readonly gradients=new Map<number,Float32Array>();
  private readonly boxes:Int32Array[]=[];
  private low=[Infinity,Infinity,Infinity];
  private high=[-Infinity,-Infinity,-Infinity];
  readonly id:string;
  private readonly field:BandLattice;
  private readonly shape:readonly number[];
  private readonly q:number;
  constructor(id:string,field:BandLattice,shape:readonly number[],q:number){
    this.id=id;this.field=field;this.shape=shape;this.q=q;
    const {g0,size}=field.lattice;
    this.first=g0.map(v=>v/4);
    this.end=this.first.map((v,a)=>v+size[a]/4);
  }
  retire(){
    // The clip can outlive the shared scratch in a different region.
    this.gradients.clear();
    this.field.refreshRim=undefined;
  }
  matches(id:string,lo:readonly number[],hi:readonly number[]){
    return id===this.id&&this.first.every((v,a)=>v===lo[a]-1&&this.end[a]===hi[a]+1);
  }
  touch(cell:number,neighbours=false){
    const [nx,ny,nz]=this.shape,[i,j,k]=this.first,[u,v,w]=this.end;
    const x=Math.floor(cell/(ny*nz)),y=Math.floor(cell/nz)%ny,z=cell%nz;
    if(!neighbours){
      if(cell>=0&&x<nx&&x>=i&&x<u&&y>=j&&y<v&&z>=k&&z<w)this.pending.add(cell);
      return;
    }
    for(let a=Math.max(i,x-1,0);a<=Math.min(u-1,x+1,nx-1);a++)
      for(let b=Math.max(j,y-1,0);b<=Math.min(v-1,y+1,ny-1);b++)
        for(let c=Math.max(k,z-1,0);c<=Math.min(w-1,z+1,nz-1);c++)this.pending.add((a*ny+b)*nz+c);
  }
  /** Write one cell's 4³ samples. Read the old values before overwriting
   * them, so the crossings, gradients and face clips can be invalidated
   * without scanning two complete distance fields. */
  write(x:number,y:number,z:number,owner:number,d:Int8Array|undefined,p:Int8Array|null|undefined,measured:boolean){
    const {field,first,q}=this,{nodeOwner,sampled,uncut,pia,half,lattice}=field;
    const X=(x-first[0])*4,Y=(y-first[1])*4,Z=(z-first[2])*4;
    let x0=4,y0=4,z0=4,x1=-1,y1=-1,z1=-1,delta=0;
    for(let a=0,k=0;a<4;a++)for(let b=0;b<4;b++){
      let i=lattice.index(X+a,Y+b,Z);
      for(let c=0;c<4;c++,k++,i++){
        const cut=Math.fround(d?d[k]*q:half),side=Math.fround(p?p[k]*q:owner<0?-half:half);
        nodeOwner[i]=owner;sampled![i]=+measured;
        if(uncut[i]===cut&&pia[i]===side)continue;
        delta+=Number(cut<=0&&side>0)-Number(uncut[i]<=0&&pia[i]>0);
        uncut[i]=cut;pia[i]=side;
        x0=Math.min(x0,a);x1=Math.max(x1,a);
        y0=Math.min(y0,b);y1=Math.max(y1,b);
        z0=Math.min(z0,c);z1=Math.max(z1,c);
      }
    }
    if(x1<0)return;
    field.carvedSamples+=delta;
    const box=Int32Array.of(X+x0,Y+y0,Z+z0,X+x1,Y+y1,Z+z1);
    this.boxes.push(box);
    for(let a=0;a<3;a++){
      this.low[a]=Math.min(this.low[a],box[a]-2);
      this.high[a]=Math.max(this.high[a],box[a+3]+2);
    }
  }
  // The Sobel stencil can read up to two nodes away. Crossing records
  // and the gradient cache must see the same expanded footprint.
  private readonly refresh=(invalid:Uint8Array)=>{
    const [nx,ny,nz]=this.field.lattice.size;
    invalid.fill(0);
    for(const box of this.boxes){
      const lo=Math.max(0,box[2]-2),hi=Math.min(nz,box[5]+3);
      for(let x=Math.max(0,box[0]-2);x<Math.min(nx,box[3]+3);x++)
        for(let y=Math.max(0,box[1]-2);y<Math.min(ny,box[4]+3);y++){
          const row=(x*ny+y)*nz;
          invalid.fill(1,row+lo,row+hi);
        }
    }
    this.boxes.length=0;
    for(const i of this.gradients.keys())if(invalid[i])this.gradients.delete(i);
  };
  finish(){
    const {field}=this;
    field.pialClip={faces:field.pialClip!.faces,dirty:[this.low,this.high]};
    field.refreshRim=this.refresh;
    this.low=[Infinity,Infinity,Infinity];this.high=[-Infinity,-Infinity,-Infinity];
    this.pending.clear();
    return field;
  }
}
