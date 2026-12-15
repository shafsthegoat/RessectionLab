import {Matrix3,Vector3} from 'three';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import type {MaterialWallPose} from './materialBoundaryDisplay.ts';

/** A single continuous extension of the native cell-centre field into the
 * opening. A missing row in retained tissue is zero. Removed cells and other
 * layers cannot anchor a cut to rest. Cache the extension at integer centres
 * so all tiles and the weld interpolate exactly the same eight vectors. */
export class NativeCorticalMotion {
  private readonly cache=new Map<number,Vector3>();
  private readonly inverse:Matrix3;
  private readonly shape:readonly number[];
  private readonly retained:(cell:number)=>boolean;
  private readonly rows:Record<string,readonly number[]>;
  constructor(shape:readonly number[],affine:readonly (readonly number[])[],rows:Record<string,readonly number[]>,
    retained:(cell:number)=>boolean){
    this.shape=shape;this.rows=rows;this.retained=retained;
    const [a,b,c]=affine;
    this.inverse=new Matrix3().set(a[0],a[1],a[2],b[0],b[1],b[2],c[0],c[1],c[2]).invert();
  }
  private centre(x:number,y:number,z:number){
    const [nx,ny,nz]=this.shape,key=((x+1)*(ny+2)+y+1)*(nz+2)+z+1;
    const held=this.cache.get(key);
    if(held)return held;
    const value=new Vector3();
    // Normalized tent filter. Use the same support on both sides of
    // the last retained centre, including the quarter-cell gap samples.
    let total=0;
    for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++){
      if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)continue;
      const cell=(i*ny+j)*nz+k;
      if(!this.retained(cell))continue;
      const w=(i===x?2:1)*(j===y?2:1)*(k===z?2:1);
      total+=w;
      const d=this.rows[cell];
      if(d){value.x+=w*d[0];value.y+=w*d[1];value.z+=w*d[2];}
    }
    if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
    this.cache.set(key,value);
    return value;
  }
  sample(x:number,y:number,z:number,offset:Vector3,J:Matrix3){
    const i=Math.floor(x),j=Math.floor(y),k=Math.floor(z);
    const u=x-i,v=y-j,w=z-k;
    offset.set(0,0,0);
    const m=J.identity().elements;
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      const d=this.centre(i+a,j+b,k+c),p=a?u:1-u,q=b?v:1-v,r=c?w:1-w;
      offset.addScaledVector(d,p*q*r);
      const dx=(a?1:-1)*q*r,dy=p*(b?1:-1)*r,dz=p*q*(c?1:-1);
      m[0]+=dx*d.x;m[1]+=dx*d.y;m[2]+=dx*d.z;
      m[3]+=dy*d.x;m[4]+=dy*d.y;m[5]+=dy*d.z;
      m[6]+=dz*d.x;m[7]+=dz*d.y;m[8]+=dz*d.z;
    }
  }
  pose({positions:p,normals}:Pick<MaterialBandResult,'positions'|'normals'>):MaterialWallPose{
    const current=new Float32Array(p.length),posedNormal=normals.slice(),motion=new Float32Array(p.length/3*4);
    const d=new Vector3(),J=new Matrix3(),n=new Vector3();
    for(let i=0,j=0;i<p.length;i+=3,j+=4){
      this.sample(p[i],p[i+1],p[i+2],d,J);
      d.toArray(motion,j);
      motion[j+3]=1;
      // Same rounding as the position + offset in the vertex shader.
      for(let a=0;a<3;a++)current[i+a]=p[i+a]+motion[j+a];
      if(J.determinant()>1e-8)n.fromArray(normals,i).applyMatrix3(J.invert().transpose()).normalize().toArray(posedNormal,i);
    }
    return {motion,posedNormal,current,bound:p.length/3,boundNodes:0};
  }
}
