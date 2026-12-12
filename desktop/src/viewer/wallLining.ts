import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';

/** Dressings the engine records as retained on the cavity wall (`operativeExposureV1.objects`, field objects with
 * `coveredCells`): a haemostatic lining (`hemostat`) and a cottonoid patty (`cottonoid`). The record is a footprint,
 * the wall cells the sheet covers, with no shape of its own: the sheet is drawn on the cavity wall over that
 * footprint (`cavityWallFinish`, R lining, G patty), conforming to the drawn wall and nowhere else. A retrieved or
 * carried object covers nothing. */
export type WallLiningUniforms={uLiningOn:{value:boolean};uLining:{value:THREE.Data3DTexture|null};uLiningOrigin:{value:THREE.Vector3}};
type Covering={kind:string;status:string;body:string;coveredCells?:number[]};
export const LINING_KINDS={hemostat:0,cottonoid:1} as const;

/** The footprint grid (cell resolution, two empty texels of border; dilated by a cell and box-filtered over three
 * cells so the sheet's edge runs between cells, not along their faces), or null when nothing is retained. Exported for tests. */
export function liningGrid(view:SurgicalView){
  const objects=((view as {operativeExposureV1?:{objects?:Covering[]}}).operativeExposureV1?.objects??[])
    .filter(o=>o.body==='field'&&o.kind in LINING_KINDS&&Array.isArray(o.coveredCells)&&o.coveredCells.length&&(o.status==='placed'||o.status==='intended-retained'));
  if(!objects.length)return null;
  const [nx,ny,nz]=view.scene.shape,lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  const ijk=(c:number)=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
  for(const o of objects)for(const c of o.coveredCells!)if(Number.isSafeInteger(c)&&c>=0&&c<nx*ny*nz){const p=ijk(c);for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]);hi[a]=Math.max(hi[a],p[a]);}}
  if(!Number.isFinite(lo[0]))return null;
  const origin=lo.map(v=>v-2) as [number,number,number],size=[0,1,2].map(a=>hi[a]-lo[a]+5) as [number,number,number],n=size[0]*size[1]*size[2];
  const at=(i:number,j:number,k:number)=>(i*size[1]+j)*size[2]+k;
  const channels=[new Float32Array(n),new Float32Array(n)];
  for(const o of objects){const ch=channels[LINING_KINDS[o.kind as keyof typeof LINING_KINDS]];
    for(const c of o.coveredCells!)if(Number.isSafeInteger(c)&&c>=0&&c<nx*ny*nz){const p=ijk(c);ch[at(p[0]-origin[0],p[1]-origin[1],p[2]-origin[2])]=1;}}
  const blur=(v:Float32Array)=>{let cur=v;for(let axis=0;axis<3;axis++){const out=new Float32Array(n),st=[size[1]*size[2],size[2],1][axis],len=size[axis];
    for(let i=0;i<n;i++){const t=Math.floor(i/st)%len;out[i]=(cur[i]+(t>0?cur[i-st]:0)+(t<len-1?cur[i+st]:0))/3;}cur=out;}return cur;};
  // The footprint is a shell one cell thick: dilate it by a cell first, so the filter rounds its edge without
  // thinning the sheet (the 0.5 level then runs about half a cell beyond the covered cells' faces).
  const dilate=(v:Float32Array)=>{let cur=v;for(let axis=0;axis<3;axis++){const out=new Float32Array(n),st=[size[1]*size[2],size[2],1][axis],len=size[axis];
    for(let i=0;i<n;i++){const t=Math.floor(i/st)%len;out[i]=Math.max(cur[i],t>0?cur[i-st]:0,t<len-1?cur[i+st]:0);}cur=out;}return cur;};
  const r=blur(dilate(channels[0])),g=blur(dilate(channels[1])),data=new Uint8Array(4*n);
  for(let i=0;i<n;i++){data[4*i]=Math.round(255*r[i]);data[4*i+1]=Math.round(255*g[i]);data[4*i+3]=255;}
  return {data,size,origin,cells:objects.reduce((s,o)=>s+o.coveredCells!.length,0)};
}

export class WallLining {
  readonly uniforms:WallLiningUniforms={uLiningOn:{value:false},uLining:{value:null},uLiningOrigin:{value:new THREE.Vector3()}};
  private key='';
  cells=0;
  update(view:SurgicalView){
    const objects=(view as {operativeExposureV1?:{objects?:Array<Covering&{id?:string}>}}).operativeExposureV1?.objects??[];
    const key=JSON.stringify([view.scene.sceneId,objects.filter(o=>o.coveredCells?.length).map(o=>[o.id,o.kind,o.status,o.coveredCells!.length,o.coveredCells![0],o.coveredCells!.at(-1)])]);
    if(key===this.key)return;
    this.key=key;this.uniforms.uLining.value?.dispose();this.uniforms.uLining.value=null;this.cells=0;
    const grid=liningGrid(view);
    if(grid){
      const texture=new THREE.Data3DTexture(grid.data,grid.size[2],grid.size[1],grid.size[0]);
      texture.format=THREE.RGBAFormat;texture.unpackAlignment=1;texture.minFilter=texture.magFilter=THREE.LinearFilter;texture.needsUpdate=true;
      this.uniforms.uLining.value=texture;this.uniforms.uLiningOrigin.value.set(...grid.origin);this.cells=grid.cells;
    }
    this.uniforms.uLiningOn.value=!!grid;
  }
  dispose(){this.uniforms.uLining.value?.dispose();this.uniforms.uLining.value=null;this.uniforms.uLiningOn.value=false;this.key='';}
}
