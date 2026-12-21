import {creaseHeight, emptyBand, nativeSections, type BandLattice} from './materialBoundarySurface.ts';

// A 2³ cell tile owns 8³ cubes, with a cell of padding on each side.
// Only use this table for cubes strictly inside pia. A boundary cube
// goes through the registered clip, shared loop walk and weld as usual.
const offsets=[0,1,16,17,256,257,272,273];
const keys=new Uint8Array(274);
for(let i=1;i<8;i++)keys[offsets[i]]=i-1;
const corners=9**3, capacity=8*corners;

/** Direct native wall from the same signed samples as the clip texture.
 * Each corner can start seven Kuhn edges or be an exact zero. Scratch
 * belongs to one builder. Only the populated prefixes survive a tile. */
export class NativeSampleSurface {
  private edge=new Int32Array(8*16**3);
  private node=new Int32Array(16**3);
  private coords=new Float32Array(3*corners);
  private owners=new Int32Array(corners);
  private xyz=new Float64Array(3*capacity);
  private normals=new Float32Array(3*capacity);
  private cells=new Int32Array(capacity);
  private vn=new Int32Array(4*capacity).fill(-1);
  private vw=new Float32Array(4*capacity);
  private triangles=new Uint32Array(3*12*8**3);
  private ids=new Int32Array(4);
  private ga=[0,0,0];
  private gb=[0,0,0];

  build(L:BandLattice,cubes:number[],ny:number,nz:number){
    const start=performance.now();
    const {lattice,uncut,half,nodeOwner,tileGradient}=L;
    const {edge,node,coords,owners,xyz,normals,cells,vn,vw,triangles,ids,ga,gb}=this;
    edge.fill(-1);node.fill(-1);
    let count=0,nodes=0,end=0;
    const index=(i:number)=>{
      if(node[i]>=0)return node[i];
      const id=nodes++;
      coords[3*id]=lattice.coordinate(i>>8,0);
      coords[3*id+1]=lattice.coordinate((i>>4)&15,1);
      coords[3*id+2]=lattice.coordinate(i&15,2);
      owners[id]=nodeOwner[i];
      return node[i]=id;
    };
    const vertex=(a:number,b:number)=>{
      if(a>b){const tmp=a;a=b;b=tmp;}
      if(!uncut[a])b=a;
      else if(!uncut[b])a=b;
      const key=8*a+(a===b?7:keys[b-a]);
      if(edge[key]>=0)return edge[key];
      const v=edge[key]=count++;
      let t=0;
      if(a!==b){
        t=uncut[a]/(uncut[a]-uncut[b]);
        if(L.crease&&creaseHeight(uncut,a,b,t,half)>0){
          let lo=0,hi=1;
          for(let i=0;i<18;i++){
            const m=(lo+hi)*.5;
            if(((1-m)*uncut[a]+m*uncut[b]+creaseHeight(uncut,a,b,m,half)>0)===(uncut[a]>0))lo=m;else hi=m;
          }
          t=(lo+hi)*.5;
        }
      }
      const s=1-t,u=index(a),w=index(b);
      vn[4*v]=u;vn[4*v+1]=a===b?-1:w;
      vw[4*v]=s;vw[4*v+1]=t;
      tileGradient!(a,ga);tileGradient!(b,gb);
      const x=s*coords[3*u]+t*coords[3*w],y=s*coords[3*u+1]+t*coords[3*w+1],z=s*coords[3*u+2]+t*coords[3*w+2];
      xyz[3*v]=x;xyz[3*v+1]=y;xyz[3*v+2]=z;
      cells[v]=(Math.floor(x+.5)*ny+Math.floor(y+.5))*nz+Math.floor(z+.5);
      const gx=s*ga[0]+t*gb[0],gy=s*ga[1]+t*gb[1],gz=s*ga[2]+t*gb[2];
      const length=Math.hypot(gx,gy,gz)||1;
      normals[3*v]=-gx/length;normals[3*v+1]=-gy/length;normals[3*v+2]=-gz/length;
      return v;
    };
    for(const base of cubes){
      let signs=0;
      for(let k=0;k<8;k++)if(uncut[base+offsets[k]]>0)signs|=1<<k;
      for(const {edges,delta} of nativeSections[signs]){
        for(let k=0;k<edges.length;k+=2)ids[k/2]=vertex(base+offsets[edges[k]],base+offsets[edges[k+1]]);
        for(let j=0;j<(edges.length===8?2:1);j++){
          const p=ids[0],q=ids[j===0?1:3],r=ids[j===0&&edges.length===8?3:2];
          if(p===q||q===r||r===p)continue;
          const ux=xyz[3*q]-xyz[3*p],uy=xyz[3*q+1]-xyz[3*p+1],uz=xyz[3*q+2]-xyz[3*p+2];
          const wx=xyz[3*r]-xyz[3*p],wy=xyz[3*r+1]-xyz[3*p+1],wz=xyz[3*r+2]-xyz[3*p+2];
          const dot=(uy*wz-uz*wy)*delta[0]+(uz*wx-ux*wz)*delta[1]+(ux*wy-uy*wx)*delta[2];
          triangles[end++]=p;triangles[end++]=dot>=0?q:r;triangles[end++]=dot>=0?r:q;
        }
      }
    }
    const result=emptyBand(0);
    result.nativeFront=true;
    result.positions=new Float32Array(xyz.subarray(0,3*count));
    result.normals=normals.slice(0,3*count);
    result.owners=cells.slice(0,count);
    result.vertexNodes=vn.slice(0,4*count);
    result.vertexWeights=vw.slice(0,4*count);
    result.nodes={positions:coords.slice(0,3*nodes),owners:owners.slice(0,nodes)};
    result.pialFace=new Int32Array(count).fill(-1);
    result.pialBary=new Float32Array(3*count);
    result.wall=triangles.slice(0,end);
    result.stats.vertices=count;result.stats.wallTriangles=end/3;
    result.stats.ms.total=result.stats.ms.wall=performance.now()-start;
    return result;
  }
}
