import type {Affine, Shape3} from './coordinates';
import {inverseAffine} from './coordinates.ts';
import {indexedSurfaceNormals} from './surfaceNormals.ts';
import {smoothHostNormals,surfaceNeighbours} from './hostSurfaceFairing.ts';

/** The estimated tumour of an operative head, drawn on the smooth outline of its label.
 *
 * Host fairing holds every vertex the tumour shares with another brain tissue on its cell edge, so that two voxel
 * meshes meet without a gap. An operative head draws the cortex and white matter from source surfaces instead, so
 * nothing shares those vertices, and where the tumour reaches the cortex its outline was a 1 mm staircase.
 *
 * Every vertex moves to one level of the label blurred by `TUMOUR_SIGMA_MM`, alternating with a relaxation along
 * the mesh, and never farther than `TUMOUR_LIMIT_MM` from its own cell edge. The mesh keeps its triangles, so a part
 * thinner than the blur stays drawn. The engine's cells are not changed. */
export const TUMOUR_SURFACE_POLICY='engine-tumour-level-v1';
export const TUMOUR_SIGMA_MM=1;
/** A tool stops at the outer faces of the cells. At the half level the surface lay a median 0.34 mm behind those stops on
 * the prepared head; at this level 0.16 mm (67 rays), nearer than the stepped mesh (0.43 mm). */
export const TUMOUR_LEVEL=.45;
export const TUMOUR_LIMIT_MM=1.2;
const ROUNDS=8,STEP_MM=.35,FLAT=4e-3;

interface LevelField {at(x:number,y:number,z:number):number;gradient(x:number,y:number,z:number,out:Float64Array):void}

/** The label blurred over the box that holds it. Outside the grid the nearest cell counts, as the crop is not an edge. */
function levelField(mask:Uint8Array,shape:Shape3,affine:Affine):LevelField|undefined {
  const [nx,ny,nz]=shape,lo=[nx,ny,nz],hi=[-1,-1,-1];
  for(let x=0,i=0;x<nx;x++)for(let y=0;y<ny;y++)for(let z=0;z<nz;z++,i++)if(mask[i]){
    if(x<lo[0])lo[0]=x;if(y<lo[1])lo[1]=y;if(z<lo[2])lo[2]=z;
    if(x>hi[0])hi[0]=x;if(y>hi[1])hi[1]=y;if(z>hi[2])hi[2]=z;
  }
  if(hi[0]<0)return;
  const sigma=[0,1,2].map(a=>TUMOUR_SIGMA_MM/Math.hypot(affine[0][a],affine[1][a],affine[2][a]));
  const radius=sigma.map(s=>Math.ceil(4*s)),base=lo.map((v,a)=>v-radius[a]-3),size=hi.map((v,a)=>v+radius[a]+4-base[a]);
  const stride=[size[1]*size[2],size[2],1],limit=[nx-1,ny-1,nz-1];
  let field=new Float32Array(size[0]*size[1]*size[2]),next=new Float32Array(field.length);
  const held=(v:number,a:number)=>Math.min(limit[a],Math.max(0,v+base[a]));
  for(let x=0,i=0;x<size[0];x++)for(let y=0;y<size[1];y++)for(let z=0;z<size[2];z++,i++)
    field[i]=mask[(held(x,0)*ny+held(y,1))*nz+held(z,2)]?1:0;
  for(let a=0;a<3;a++){
    const r=radius[a],kernel=Array.from({length:2*r+1},(_,k)=>Math.exp(-.5*((k-r)/sigma[a])**2)),sum=kernel.reduce((p,q)=>p+q,0);
    for(let i=0;i<field.length;i++){
      const c=Math.floor(i/stride[a])%size[a];let value=0;
      for(let k=-r;k<=r;k++)value+=kernel[k+r]*field[i+(Math.min(size[a]-1,Math.max(0,c+k))-c)*stride[a]];
      next[i]=value/sum;
    }
    [field,next]=[next,field];
  }
  const at=(x:number,y:number,z:number)=>{
    const p=Math.min(size[0]-1.001,Math.max(0,x-base[0])),q=Math.min(size[1]-1.001,Math.max(0,y-base[1])),r=Math.min(size[2]-1.001,Math.max(0,z-base[2]));
    const i=Math.floor(p),j=Math.floor(q),k=Math.floor(r),u=p-i,v=q-j,w=r-k,n=i*stride[0]+j*stride[1]+k;
    const line=(m:number)=>field[m]*(1-w)+field[m+1]*w;
    return (line(n)*(1-v)+line(n+stride[1])*v)*(1-u)+(line(n+stride[0])*(1-v)+line(n+stride[0]+stride[1])*v)*u;
  };
  return {at,gradient(x,y,z,out){
    out[0]=.5*(at(x+1,y,z)-at(x-1,y,z));out[1]=.5*(at(x,y+1,z)-at(x,y-1,z));out[2]=.5*(at(x,y,z+1)-at(x,y,z-1));
  }};
}

export function levelTumourSurface(source:Float32Array,shown:Float32Array,indices:Uint32Array,mask:Uint8Array,shape:Shape3,affine:Affine):
  {positions:Float32Array;normals:Float32Array;maximumMm:number}|undefined {
  const field=indices.length?levelField(mask,shape,affine):undefined;
  if(!field)return;
  const count=shown.length/3,inverse=inverseAffine(affine),{start,list}=surfaceNeighbours(indices,count);
  const anchor=shown.slice();anchor.set(source);
  // Crop faces and their first cell stay as they are: they are the section of the working grid.
  const mobile=new Uint8Array(count);
  for(let v=0;v<count;v++)mobile[v]=Number([0,1,2].every(a=>anchor[3*v+a]>=1&&anchor[3*v+a]<=shape[a]-2));
  const mm=(x:number,y:number,z:number)=>Math.hypot(affine[0][0]*x+affine[0][1]*y+affine[0][2]*z,affine[1][0]*x+affine[1][1]*y+affine[1][2]*z,affine[2][0]*x+affine[2][1]*y+affine[2][2]*z);
  let current=shown.slice(),next=shown.slice();
  const place=(out:Float32Array,i:number,x:number,y:number,z:number)=>{
    const dx=x-anchor[i],dy=y-anchor[i+1],dz=z-anchor[i+2],length=mm(dx,dy,dz),scale=length>TUMOUR_LIMIT_MM?TUMOUR_LIMIT_MM/length:1;
    out[i]=anchor[i]+dx*scale;out[i+1]=anchor[i+1]+dy*scale;out[i+2]=anchor[i+2]+dz*scale;
  };
  const g=new Float64Array(3),physical=new Float64Array(3);
  for(let round=0;round<ROUNDS;round++){
    for(let pass=0;pass<2;pass++)for(let v=0;v<count;v++)if(mobile[v]){
      const i=3*v,x=current[i],y=current[i+1],z=current[i+2];
      field.gradient(x,y,z,g);
      for(let a=0;a<3;a++)physical[a]=inverse[0][a]*g[0]+inverse[1][a]*g[1]+inverse[2][a]*g[2];
      const squared=physical[0]**2+physical[1]**2+physical[2]**2,length=Math.sqrt(squared);
      if(!length)continue;
      const wanted=-(field.at(x,y,z)-TUMOUR_LEVEL)/Math.max(squared,FLAT),step=Math.sign(wanted)*Math.min(Math.abs(wanted),STEP_MM/length);
      const along=(a:number)=>step*(inverse[a][0]*physical[0]+inverse[a][1]*physical[1]+inverse[a][2]*physical[2]);
      place(current,i,x+along(0),y+along(1),z+along(2));
    }
    for(let v=0;v<count;v++)if(mobile[v]&&start[v+1]>start[v]){
      const i=3*v;let x=0,y=0,z=0;
      for(let n=start[v];n<start[v+1];n++){const j=3*list[n];x+=current[j];y+=current[j+1];z+=current[j+2];}
      const share=1/(start[v+1]-start[v]);
      place(next,i,.5*(current[i]+x*share),.5*(current[i+1]+y*share),.5*(current[i+2]+z*share));
    }
    [current,next]=[next,current];
  }
  let maximumMm=0;
  for(let i=0;i<current.length;i+=3)maximumMm=Math.max(maximumMm,mm(current[i]-anchor[i],current[i+1]-anchor[i+1],current[i+2]-anchor[i+2]));
  return {positions:current,normals:smoothHostNormals(indexedSurfaceNormals(current,indices,affine),start,list,mobile),maximumMm};
}
