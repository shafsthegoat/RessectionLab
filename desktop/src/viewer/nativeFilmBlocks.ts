import {bleedingFilms,NEAR_MM,type OozeSite} from './cavityWallFinish.ts';

/** Dense thermal marks have finite support. Only marks at most NEAR_MM
 * from the rest box can affect the block. Keep the order of the serial
 * evaluation and its exact per-vertex cutoff. Active streaks stay in the
 * vertex shader, so a change in flow does not recalculate these blocks. */
export interface DenseFilm {points:Float64Array;spacing:number}
type Block={positions:Float32Array};
type Bounds={lo:number[];hi:number[];key?:string};
export const rimBlock=-1;
export class NativeFilmBlocks {
  private bounds=new WeakMap<Block,Bounds>();
  clear(){this.bounds=new WeakMap();}
  update(film:DenseFilm,rim:Block,tiles:ReadonlyMap<number,Block>){
    const {points,spacing}=film,margin=NEAR_MM/spacing+1e-6;
    const changed=new Map<number,Float32Array>();
    const visit=(block:Block,id:number)=>{
      let box=this.bounds.get(block);
      if(!box){
        const {positions:p}=block,lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
        for(let i=0;i<p.length;i+=3)for(let j=0;j<3;j++){
          lo[j]=Math.min(lo[j],p[i+j]);hi[j]=Math.max(hi[j],p[i+j]);
        }
        box={lo,hi};this.bounds.set(block,box);
      }
      const {lo,hi}=box;
      const relevant:number[]=[];
      for(let i=0;i<points.length;i+=3){
        if(points[i]<lo[0]-margin||points[i]>hi[0]+margin||
          points[i+1]<lo[1]-margin||points[i+1]>hi[1]+margin||
          points[i+2]<lo[2]-margin||points[i+2]>hi[2]+margin)continue;
        relevant.push(points[i],points[i+1],points[i+2]);
      }
      const key=spacing+'/'+relevant.join(',');
      if(box.key===key)return;
      box.key=key;
      const local:OozeSite[]=[];
      for(let i=0;i<relevant.length;i+=3)local.push({point:relevant.slice(i,i+3),active:false,rate:0,stop:1});
      changed.set(id,bleedingFilms(block.positions,local,[0,0,1],spacing).clot);
    };
    visit(rim,rimBlock);
    tiles.forEach(visit);
    return changed;
  }
}
