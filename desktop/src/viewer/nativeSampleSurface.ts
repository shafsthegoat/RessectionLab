import {creaseHeight, emptyBand, nativeCubes, type BandLattice} from './materialBoundarySurface.ts';

// A 2³ cell tile owns 8³ cubes, with a cell of padding on each side.
// Only use this table for cubes strictly inside pia. A boundary cube
// goes through the registered clip, shared loop walk and weld as usual.
const offsets=[0,1,16,17,256,257,272,273];
const keys=new Uint8Array(274);
for(let i=1;i<8;i++)keys[offsets[i]]=i-1;
const corners=9**3, capacity=8*corners;
// Marching touches only corners 4 through 12 on each padded axis.
// Even 8 × 9³ edge IDs and the -1 sentinel fit in a signed 16-bit word.
const local=new Uint16Array(16**3);
for(let x=0;x<9;x++)for(let y=0;y<9;y++)for(let z=0;z<9;z++)
  local[256*(x+4)+16*(y+4)+z+4]=(x*9+y)*9+z;

const sections=nativeCubes.map(({endpoints,faces})=>({endpoints:endpoints.map(i=>offsets[i]),faces}));

/** Direct native wall from the same signed samples as the clip texture.
 * Each corner can start seven Kuhn edges or be an exact zero. Scratch
 * belongs to one builder. Only the populated prefixes survive a tile. */
export class NativeSampleSurface {
  private edge=new Int16Array(capacity);
  private node=new Int16Array(16**3);
  private coords=new Float32Array(3*corners);
  private owners=new Int32Array(corners);
  private xyz=new Float64Array(3*capacity);
  private normals=new Float32Array(3*capacity);
  private cells=new Int32Array(capacity);
  private vn=new Int32Array(4*capacity).fill(-1);
  private vw=new Float32Array(4*capacity);
  private triangles=new Uint32Array(3*12*8**3);
  private ids=new Int32Array(28); // at most one edge per pair of cube corners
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
      if(!uncut[a])b=a;
      else if(!uncut[b])a=b;
      const key=8*local[a]+(a===b?7:keys[b-a]);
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
      const {endpoints,faces}=sections[signs];
      for(let j=0;j<endpoints.length;j+=2)ids[j/2]=vertex(base+endpoints[j],base+endpoints[j+1]);
      for(const face of faces){
        const p=ids[face.p],q=ids[face.q],r=ids[face.r],delta=face.delta;
        if(p===q||q===r||r===p)continue;
        const ux=xyz[3*q]-xyz[3*p],uy=xyz[3*q+1]-xyz[3*p+1],uz=xyz[3*q+2]-xyz[3*p+2];
        const wx=xyz[3*r]-xyz[3*p],wy=xyz[3*r+1]-xyz[3*p+1],wz=xyz[3*r+2]-xyz[3*p+2];
        const dot=(uy*wz-uz*wy)*delta[0]+(uz*wx-ux*wz)*delta[1]+(ux*wy-uy*wx)*delta[2];
        triangles[end++]=p;triangles[end++]=dot>=0?q:r;triangles[end++]=dot>=0?r:q;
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

/** A 2³ tile owns 8³ cubes. Nine consecutive samples fit in a word.
 * One bit marks a nonpositive sample, including an exact zero. The
 * adjacent rows and planes can then reject eight cubes in one pass,
 * before filling the padded grid. */
export class TileCrossings {
  private readonly rows=new Uint16Array(9*9);
  private readonly mixed:number[]=[];
  find(lo:readonly number[],shape:readonly number[],fronts:ReadonlyMap<number,Int8Array>){
    const {rows,mixed}=this,[x,y,z]=lo,[nx,ny,nz]=shape;
    rows.fill(0);mixed.length=0;
    for(let u=0;u<3&&x+u<nx;u++)for(let v=0;v<3&&y+v<ny;v++){
      const start=((x+u)*ny+y+v)*nz+z;
      for(let w=0;w<3&&z+w<nz;w++){
        const block=fronts.get(start+w);
        if(!block)continue;
        for(let a=0;a<(u===2?1:4);a++)for(let b=0;b<(v===2?1:4);b++){
          const i=16*a+4*b;
          const mask=+(block[i]<=0)|(+(block[i+1]<=0)<<1)|(+(block[i+2]<=0)<<2)|(+(block[i+3]<=0)<<3);
          rows[(4*u+a)*9+4*v+b]|=mask<<(4*w);
        }
      }
    }
    for(let a=0;a<8;a++)for(let b=0;b<8;b++){
      const j=a*9+b,A=rows[j],B=rows[j+1],C=rows[j+9],D=rows[j+10];
      const cut=A|B|C|D,kept=~(A&B&C&D);
      // Both signs must occur among the eight endpoints. Enumerate in
      // the original x,y,z order to preserve face and vertex numbering.
      for(let bits=(cut|(cut>>1))&(kept|(kept>>1))&255;bits;bits&=bits-1){
        const c=31-Math.clz32(bits&-bits);
        mixed.push((a+4)*256+(b+4)*16+c+4);
      }
    }
    return mixed;
  }
}
