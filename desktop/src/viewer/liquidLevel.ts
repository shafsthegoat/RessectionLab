import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';
import {placeInSourceFrame} from './sceneGeometry.ts';
import {LAMP_DEPTH_GAIN} from './cavityWallFinish.ts';
import {BRAIN_SHIFT_GLSL,brainShiftUniforms} from './brainShiftField.ts';
import {CLEAR_FLUID,CLEAR_POOL,POOL_LAMP_RADIUS_MM,WHOLE_BLOOD_ABSORPTION_PER_MM,
  WHOLE_BLOOD_REFLECTANCE,WHOLE_BLOOD_SCATTERING_PER_MM,poolLampDirection} from './liquidOptics.ts';

/** Liquid under the hydrostatic fluid law (`fluidBodiesV2`, docs/surgical-physics-v2.md "Fluid law revision 2"):
 * every connected body is level, so each is drawn as its free surface, the plane {p : up . p = levelMm}, and the
 * liquid under it. A body spilling over a saddle (`subLevelMm`) is two surfaces: the lake at the saddle and the
 * lower basin at its own level (the basin is the part of the body's cells not face-connected to the lake above
 * the lower level).
 *
 * Where the liquid is: the body's region is a smooth domain around its recorded cells (`LEVEL_DOMAIN_MM` beyond
 * the cell faces, built on a half-millimetre lattice by dilation and a box filter, so its edge has no cell face or
 * corner), cut by the level and by the drawn wall itself. Where a ray below the surface crosses the cavity wall (the
 * resident cavity field the wall is extracted from, `CavityClip` uniforms, at sub-sample precision) the liquid ends
 * there. The wall shader transports its rest-space surface by the brain-shift field, so the liquid samples the
 * cavity at the inverse-mapped point. The level and body mask stay in the engine's current grid. Where the body lies
 * in space the removal field does not describe, the drawn surfaces bound it by the depth test. The engine's liquid occupies whole 1 mm cells while the drawn wall is
 * sub-cell: the domain therefore reaches past the cells to the drawn wall, never stopping on a cell face in open
 * space. A level change moves the quads by a uniform; a new cell set rebuilds that body's small mask.
 *
 * Bodies that are wall films (not settled and under half full: fresh deposits on a wall that the law has not yet
 * moved into a basin) are not drawn as a level: their cells are reported in `filmCells` for the wall's liquid film
 * (`SurgicalWetting`), with the recorded inflow cells (`inflowCells`), where fresh blood runs down the wall. So are the
 * cells of any other unsettled body that stand above its level: liquid still running down to the pool.
 *
 * Optics, from the recorded state only: below the surface the shader marches the view ray through the liquid and
 * applies Beer-Lambert extinction of the body's own blood share, down and back up, plus the light the red cells
 * scatter back; at recorded inflow cells the local mixture is whole blood over about one cell. The surface reflects
 * the near-coaxial lamp (a bounded Gaussian image, Fresnel-weighted) and the corridor; within `LEVEL_MENISCUS_MM` of
 * the cavity wall the surface rises to the wall (a display choice: the engine records where the contact line is,
 * not its shape), so its normal turns away from the wall there and the lamp's image shows as a thin bright crescent
 * along the part of the contact line that faces the lamp; the mirrored dark wall darkens the sheen next to it. The
 * legacy law keeps `liquidBody.ts`.
 *
 * Fluid law revision 4 (`containerRevision: 4`, docs draft fluid-law-4): the engine's container is the open space of
 * the material field at sub-sample precision (`body.container`: the partial cells' open sub-samples; every other body
 * cell is a free voxel). The domain is then exactly the body's cells (no `LEVEL_DOMAIN_MM` reach, no box filter) and
 * the cavity clip removes the material part of partial cells, so the drawn liquid is the engine's container below
 * the level; `containerDrawnVolumeMm3` is that drawn volume, equal to the ledger volume of a settled body. */
/** Revision 4 container of one body: [cell, capacity mm^3, open-sub-sample words] of its partial cells (bit order of
 * the removal field: sub-sample (a*n+b)*n+c, offsets a, b, c along i, j, k; a set bit is open space), the body's
 * volume-height breakpoints [height mm, held mm^3] and the held volume at its level. */
export type FluidContainerV4={subSamplesPerAxis:number;partial:[number,number,number[]][];volumeHeight:[number,number][];heldAtLevelMm3:number|null};
export type FluidBodyV2={id:number;cells:number[];volumeMm3:number;bloodShare:number|null;levelMm:number;subLevelMm:number|null;
  surfaceSpreadMm?:number;settled?:boolean;contactLineCells?:number[];bloodInflowCells?:number[];bloodInflowMm3PerSecond?:number;seedCell?:number;
  container?:FluidContainerV4};
export type FluidBodiesV2={revision:2;frame:string;upRasUnit:[number,number,number];cellCapacityMm3:number;cellVerticalExtentMm:number;bodies:FluidBodyV2[];
  containerRevision?:4;subSamplesPerAxis?:number};

/** The state's hydrostatic liquid record when it is usable (revision 2, physical RAS frame, unit up), else null. */
export function fluidBodiesV2(view:SurgicalView):FluidBodiesV2|null{
  const v=(view as {fluidBodiesV2?:Partial<FluidBodiesV2>}).fluidBodiesV2;
  if(!v||v.revision!==2||!Array.isArray(v.bodies)||!Array.isArray(v.upRasUnit)||v.upRasUnit.length!==3)return null;
  if(v.frame!==undefined&&v.frame!=='physical-RAS-mm')return null;
  const up=v.upRasUnit;if(!up.every(Number.isFinite)||Math.abs(Math.hypot(...up)-1)>1e-3)return null;
  return v as FluidBodiesV2;
}
/** Hidden verification A/B switch: `localStorage['rl.levelLiquid'] = 'off'` draws a law-2 state with the legacy
 * liquid bodies (`liquidBody.ts`), for comparisons on the same recorded state. */
export function levelLiquidEnabled(){
  try{return globalThis.localStorage?.getItem('rl.levelLiquid')!=='off';}catch{return true;}
}
/** A body is a wall film, not a level: not settled and holding under this share of its cells' capacity, or holding
 * no more than `LEVEL_FILM_MAX_MM3` (a few drops in a sulcus or on a ledge wet the tissue; they show no level). */
export const LEVEL_FILM_FILL=.5,LEVEL_FILM_MAX_MM3=8;
/** Width (mm) of the meniscus at the contact curve: where the surface turns up to the wall and darkens. */
export const LEVEL_MENISCUS_MM=.35;
/** Darkening at the contact curve (multiplier on what is seen through the liquid there). */
export const LEVEL_MENISCUS_SHADE=.3;
/** Largest tilt (radians) of the surface normal in the meniscus, at the wall (a wetting liquid meets tissue
 * steeply; display choice within the meniscus width). */
export const LEVEL_MENISCUS_TILT_RAD=.7;
/** Decay length (mm) of the meniscus slope away from the wall (capillary rise of a water-like liquid, about 2 mm
 * capillary length, foreshortened in a narrow cavity; display choice). */
export const LEVEL_MENISCUS_RISE_MM=.25;
/** Reach of a body's domain beyond the faces of its recorded cells (mm): the gap between the engine's whole cells
 * and the drawn sub-cell wall. */
export const LEVEL_DOMAIN_MM=1;
/** Domain lattice step (mm) and its box-filter radius (lattice steps): edges rounded over about 1 mm. */
export const LEVEL_DOMAIN_STEP=.5,LEVEL_DOMAIN_FILTER=2;
/** The domain values over which the liquid thins to nothing at an edge in open space (the 0.5 level is the dilated
 * cell faces; the box filter spreads it over about a millimetre). */
export const LEVEL_EDGE_FADE=[.2,.75] as const;
/** Steps of the march below the surface (index units) and their count: 14 mm; the march ends early once less than
 * `LEVEL_MARCH_FLOOR` of the light still comes back. */
export const LEVEL_MARCH_STEP=.25,LEVEL_MARCH_STEPS=56,LEVEL_MARCH_FLOOR=.004;
/** Slope spread (radians) of a free liquid surface in an open field: capillary ripples from irrigation, suction
 * and pulsation (assumed research parameter). */
export const LEVEL_SLOPE_SPREAD_RAD=.012;
/** Bounded peak of the lamp's glint on a level surface (linear, at lamp irradiance 2.1). */
export const LEVEL_GLINT_PEAK=.75;
/** Radiance of the corridor and microscope housing a level surface mirrors (Fresnel-weighted; assumed), and of the
 * dark wall it mirrors next to the contact line (reach `LEVEL_WALL_MIRROR_MM`). */
export const LEVEL_SURROUND_RADIANCE=.3,LEVEL_WALL_MIRROR=[.07,.03,.025] as const,LEVEL_WALL_MIRROR_MM=1.2;
/** Share of whole blood over an inflow site's cell (the fresh blood entering there; display choice). */
export const LEVEL_INFLOW_SHARE=.85;

/** Native display parameters. Clear solution reflects the illuminated surround
 * through the same cool tint as the field liquid. The underlying wall stays in
 * the framebuffer. Whole blood uses the existing red-cell extinction and
 * backscatter, attenuated further with optical path through a deep pool. */
export function nativeLevelFinish(share:number) {
  const clear=1-share;
  const mirror=new THREE.Color(CLEAR_POOL).multiplyScalar(14*clear*clear);
  const floor=new THREE.Color(CLEAR_FLUID).lerp(new THREE.Color(1,1,1),share);
  return {mirror,floor,depthLoss:.24*share};
}

type Surface={mesh:THREE.Mesh;surface:THREE.Mesh};
type BodyMesh={nativeMask?:NativePoolMask;id:number;native:boolean;quads:Surface[];mask:THREE.Data3DTexture;
  uniforms:{uNativeMirror:{value:THREE.Color};uNativeFloor:{value:THREE.Color};uDepthLoss:{value:number};uShift:{value:number};uSubShift:{value:number};uShare:{value:number};uMask:{value:THREE.Data3DTexture};uMaskOrigin:{value:THREE.Vector3};uMaskSize:{value:THREE.Vector3}};
  key:string;hasSub:boolean;lower:number};
export type LevelDomain={data:Uint8Array;size:[number,number,number];origin:[number,number,number];lower:number};

/** A body's domain on the half-millimetre lattice (index space, texel (0,0,0) centred at `origin`): R the domain
 * (0.5 at its edge), G the recorded inflow cells, B the lower basin (cells not face-connected to the lake above the
 * lower level). Exported for tests. */
export function levelDomain(cells:readonly number[],inflow:readonly number[],shape:readonly number[],heightOf:(i:number,j:number,k:number)=>number,subShift:number|null,
  reachMm=LEVEL_DOMAIN_MM,filter=LEVEL_DOMAIN_FILTER):LevelDomain{
  const [,ny,nz]=shape,s=LEVEL_DOMAIN_STEP,per=Math.round(1/s);
  const set=new Set(cells),lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  const ijk=(c:number)=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
  for(const c of cells){const p=ijk(c);for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]);hi[a]=Math.max(hi[a],p[a]);}}
  const pad=Math.ceil(LEVEL_DOMAIN_MM)+2;
  // Texel t of axis a is centred at lo-pad-0.5+s/2+t*s: every cell covers per^3 texels exactly.
  const origin=[0,1,2].map(a=>lo[a]-pad-.5+s/2) as [number,number,number];
  const size=[0,1,2].map(a=>(hi[a]-lo[a]+1+2*pad)*per) as [number,number,number];
  const n=size[0]*size[1]*size[2],at=(x:number,y:number,z:number)=>(x*size[1]+y)*size[2]+z;
  // Lower basin: cells not reached from the lake (cells above the lower level) through the body's own cells.
  let lower=new Set<number>();
  if(subShift!==null&&Number.isFinite(subShift)){
    const reached=new Set<number>(),queue:number[]=[];
    for(const c of cells){const p=ijk(c);if(heightOf(p[0],p[1],p[2])>subShift+.5){reached.add(c);queue.push(c);}}
    while(queue.length){const c=queue.pop()!,p=ijk(c);
      for(const [a,b,d] of [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]){const q=((p[0]+a)*ny+p[1]+b)*nz+p[2]+d;if(set.has(q)&&!reached.has(q)){reached.add(q);queue.push(q);}}}
    if(reached.size)for(const c of cells)if(!reached.has(c))lower.add(c);
    if(lower.size===cells.length)lower=new Set();
  }
  const fill=(list:Iterable<number>,dilate:number)=>{
    let v:Float32Array=new Float32Array(n);
    for(const c of list){const p=ijk(c);if(p.some((x,a)=>x<lo[a]||x>hi[a]))continue;
      const b=p.map((x,a)=>(x-lo[a]+pad)*per);
      for(let x=0;x<per;x++)for(let y=0;y<per;y++)for(let z=0;z<per;z++)v[at(b[0]+x,b[1]+y,b[2]+z)]=1;}
    // Dilate (separable max), then a separable box filter: the 0.5 level is the dilated edge, corners rounded.
    // Separable passes along each axis over every line: max (dilation) or mean (box filter, a running sum; outside
    // the lattice counts as empty).
    const pass=(src:Float32Array,r:number,op:'max'|'mean'):Float32Array=>{let cur:Float32Array=src;
      for(let axis=0;axis<3;axis++){const out=new Float32Array(n),stride=[size[1]*size[2],size[2],1][axis],len=size[axis];
        const others=[0,1,2].filter(a=>a!==axis),os=others.map(a=>[size[1]*size[2],size[2],1][a]);
        for(let u=0;u<size[others[0]];u++)for(let w=0;w<size[others[1]];w++){const base=u*os[0]+w*os[1];
          if(op==='mean'){let acc=0;for(let k=0;k<=r&&k<len;k++)acc+=cur[base+k*stride];
            for(let i=0;i<len;i++){out[base+i*stride]=acc/(2*r+1);const add=i+r+1,sub=i-r;if(add<len)acc+=cur[base+add*stride];if(sub>=0)acc-=cur[base+sub*stride];}}
          else for(let i=0;i<len;i++){let m=0;for(let k=Math.max(0,i-r);k<=Math.min(len-1,i+r);k++)if(cur[base+k*stride]>m)m=cur[base+k*stride];out[base+i*stride]=m;}}
        cur=out;}
      return cur;};
    if(dilate>0)v=pass(v,dilate,'max');
    return filter>0?pass(v,filter,'mean'):v;
  };
  const domain=fill(cells,Math.round(reachMm/s)),inflowField=inflow.length?fill(inflow.filter(c=>set.has(c)),0):null,lowerField=lower.size?fill(lower,Math.round(reachMm/s)):null;
  const data=new Uint8Array(4*n);
  for(let i=0;i<n;i++){data[4*i]=Math.round(255*domain[i]);data[4*i+1]=inflowField?Math.round(255*inflowField[i]):0;data[4*i+2]=lowerField?Math.round(255*lowerField[i]):0;data[4*i+3]=255;}
  return {data,size,origin,lower:lower.size};
}

/** Native revision 4 has no dilation or filtering. Each material cell
 * owns exactly 2³ RGBA texels. Keep a CPU mirror for context restore,
 * and a CPU-only source for Three's sub-volume copy on the next draw. */
class NativePoolMask {
  private cells:Map<number,number>;
  private box=new THREE.Box3();
  private source:THREE.Data3DTexture;
  private domain:LevelDomain;
  constructor(domain:LevelDomain,cells:number[],inflow:number[]){
    this.domain=domain;
    this.cells=this.tags(cells,inflow);
    const [x,y,z]=domain.size;
    this.source=new THREE.Data3DTexture(domain.data,z,y,x);
  }
  private tags(cells:number[],inflow:number[]){
    const tags=new Map<number,number>();
    for(const cell of cells)tags.set(cell,1);
    for(const cell of inflow)if(tags.has(cell))tags.set(cell,2);
    return tags;
  }
  patch(cells:number[],inflow:number[],shape:readonly number[]){
    const [,ny,nz]=shape,{data,origin,size}=this.domain;
    const next=this.tags(cells,inflow);
    const pad=Math.ceil(LEVEL_DOMAIN_MM)+2;
    const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    for(const c of cells){
      const ijk=[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
      for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],ijk[a]);hi[a]=Math.max(hi[a],ijk[a]);}
    }
    if(lo.some((v,a)=>v-pad-.25!==origin[a]||(hi[a]-v+1+2*pad)*2!==size[a]))return false;
    const set=(c:number,tag:number)=>{
      const x=2*(Math.floor(c/(ny*nz))-lo[0]+pad),y=2*(Math.floor(c/nz)%ny-lo[1]+pad),z=2*(c%nz-lo[2]+pad);
      for(let i=x;i<x+2;i++)for(let j=y;j<y+2;j++)for(let k=z;k<z+2;k++){
        const p=4*((i*size[1]+j)*size[2]+k);
        data[p]=tag?255:0;data[p+1]=tag===2?255:0;
      }
      this.box.expandByPoint(new THREE.Vector3(z,y,x));
      this.box.expandByPoint(new THREE.Vector3(z+2,y+2,x+2));
    };
    for(const c of this.cells.keys())if(!next.has(c))set(c,0);
    for(const [c,tag] of next)if(this.cells.get(c)!==tag)set(c,tag);
    this.cells=next;
    return true;
  }
  upload(renderer:THREE.WebGLRenderer,target:THREE.Data3DTexture){
    if(this.box.isEmpty())return;
    renderer.copyTextureToTexture(this.source,target,this.box,this.box.min);
    this.box.makeEmpty();
  }
}

export class LevelLiquid {
  readonly group=new THREE.Group();
  /** Every wet cell drawn by a body or a wall film (so none is drawn again as free liquid). */
  covered=new Set<number>();
  /** Cells of film bodies, cells above an unsettled body's level and recorded inflow cells: drawn on the wall by the
   * liquid film (`SurgicalWetting`). */
  filmCells:number[]=[];inflowCells:number[]=[];
  /** True when the last update rebuilt a mask or a quad (a new cell set); false for a level/share update. */
  remeshed=false;
  stats:Array<{id:number;cells:number;levelMm:number;bloodShare:number|null;inflowCells:number;settled:boolean|null;drawn:'level'|'film';lowerBasinCells?:number}>=[];
  private bodies=new Map<number,BodyMesh>();
  // The last body dropped, off the scene. The next one takes its materials: a pool that spreads is rebuilt every few
  // units, and disposing the only user of a WebGL program makes the next frame link it again (about 5 ms each).
  private spare?:BodyMesh;
  private readonly unshifted=brainShiftUniforms();
  private readonly shared={uCamIndex:{value:new THREE.Vector3()},uViewIndex:{value:new THREE.Vector3(0,0,-1)},uOrtho:{value:0},uSpacing:{value:1},uUpIndex:{value:new THREE.Vector3(0,0,1)},
    uCavityOn:{value:false},uCavity:{value:null as THREE.Data3DTexture|null},uCavityOrigin:{value:new THREE.Vector3()},uCavityStep:{value:.5},uCavityLevel:{value:.5}};
  private affineKey='';
  constructor(){this.group.name='field:level-liquid';}
  get drawn(){return this.bodies.size>0;}

  update(view:SurgicalView,record:FluidBodiesV2,fraction:number|null){
    const [nx,ny,nz]=view.scene.shape,A=view.scene.affine;
    const lin=new THREE.Matrix3().set(A[0][0],A[0][1],A[0][2],A[1][0],A[1][1],A[1][2],A[2][0],A[2][1],A[2][2]);
    const up=new THREE.Vector3(...record.upRasUnit),t=new THREE.Vector3(A[0][3],A[1][3],A[2][3]);
    // Height in index space: up . (L p + t) = (L^T up) . p + up . t.
    const nIndex=up.clone().applyMatrix3(lin.clone().transpose()),nLength=nIndex.length();
    if(!(nLength>1e-9))return;
    const nUnit=nIndex.clone().divideScalar(nLength),offset=up.dot(t);
    this.shared.uUpIndex.value.copy(nUnit);
    this.shared.uSpacing.value=Math.cbrt(Math.abs(lin.determinant()))||1;
    const affineKey=JSON.stringify(A);
    if(affineKey!==this.affineKey){this.affineKey=affineKey;for(const b of [...this.bodies.keys()])this.dropBody(b);}
    const valid=(c:number)=>Number.isSafeInteger(c)&&c>=0&&c<nx*ny*nz;
    const capacity=record.cellCapacityMm3>0?record.cellCapacityMm3:1;
    const listed=record.bodies.filter(b=>Array.isArray(b.cells)&&b.cells.length&&Number.isFinite(b.levelMm));
    const film=(b:FluidBodyV2)=>b.volumeMm3<=LEVEL_FILM_MAX_MM3||(b.settled===false&&b.volumeMm3<LEVEL_FILM_FILL*capacity*b.cells.length);
    const heightOf=(i:number,j:number,k:number)=>i*nUnit.x+j*nUnit.y+k*nUnit.z;
    this.remeshed=false;this.covered=new Set();this.stats=[];
    const filmCells:number[]=[],inflowCells:number[]=[];
    const seen=new Set<number>(),f0=fraction===null?0:Math.max(0,Math.min(1,fraction));
    // Revision 4: the engine's container is sub-cell; the domain is the body's own cells, not a reach past them.
    const v4=record.containerRevision===4,reach=v4?0:LEVEL_DOMAIN_MM,filter=v4?0:LEVEL_DOMAIN_FILTER;
    for(const b of listed){
      const cells=b.cells.filter(valid),inflow=(b.bloodInflowCells??[]).filter(valid);
      if(!cells.length)continue;
      for(const c of cells)this.covered.add(c);
      inflowCells.push(...inflow);
      const share=b.bloodShare===null||!Number.isFinite(b.bloodShare)?f0:Math.max(0,Math.min(1,b.bloodShare));
      if(film(b)){filmCells.push(...cells);this.stats.push({id:b.id,cells:cells.length,levelMm:b.levelMm,bloodShare:b.bloodShare,inflowCells:inflow.length,settled:b.settled??null,drawn:'film'});continue;}
      seen.add(b.id);
      const shift=(b.levelMm-offset)/nLength,sub=b.subLevelMm!==null&&Number.isFinite(b.subLevelMm)?(b.subLevelMm-offset)/nLength:null;
      if(b.settled===false)for(const c of cells)if(heightOf(Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz)>shift)filmCells.push(c);
      // The domain changes with the cell set, the inflow set and (for a spilling body) which cells are the basin.
      const native=!!view.nativeWorldV1 && Number.isFinite(b.bloodShare);
      const bodyKey=`${native?'native:':''}${v4?'c4':'c2'}:${cells.length}:${cells[0]}:${cells[cells.length-1]}:${checksum(cells)}:${inflow.length}:${checksum(inflow)}:${sub===null?'-':Math.round(sub)}`;
      let entry=this.bodies.get(b.id);
      if(!entry||entry.key!==bodyKey){
        if(native&&v4&&sub===null&&entry?.nativeMask?.patch(cells,inflow,view.scene.shape)){
          this.updateQuad(entry.quads[0].mesh.geometry,cells,nUnit,view.scene.shape);
          entry.key=bodyKey;
        }else{
          if(entry)this.dropBody(b.id);
          const domain=levelDomain(cells,inflow,view.scene.shape,heightOf,sub,reach,filter);
          entry=this.buildBody(b.id,cells,domain,bodyKey,nUnit,[nx,ny,nz],view.scene.affine,native);
          if(native&&v4&&sub===null)entry.nativeMask=new NativePoolMask(domain,cells,inflow);
        }
        this.remeshed=true;
      }
      // Level: n.p = (levelMm - up.t) / |n| along the unit normal (index units).
      entry.uniforms.uShift.value=shift;entry.uniforms.uSubShift.value=entry.hasSub&&sub!==null?sub:shift;
      entry.uniforms.uShare.value=share;
      if(native){
        const finish=nativeLevelFinish(share);
        entry.uniforms.uNativeMirror.value.copy(finish.mirror);
        entry.uniforms.uNativeFloor.value.copy(finish.floor);
        entry.uniforms.uDepthLoss.value=finish.depthLoss;
      }
      this.stats.push({id:b.id,cells:cells.length,levelMm:b.levelMm,bloodShare:b.bloodShare,inflowCells:inflow.length,settled:b.settled??null,drawn:'level',...(entry.hasSub?{lowerBasinCells:entry.lower}:{})});
    }
    for(const id of [...this.bodies.keys()])if(!seen.has(id)){this.dropBody(id);this.remeshed=true;}
    this.filmCells=filmCells;this.inflowCells=inflowCells;
  }
  /** The drawn wall's cavity clip (`CavityClip.uniforms`), read each frame: the liquid ends where the wall is. */
  private bindCavity(scene:THREE.Object3D,material:THREE.ShaderMaterial){
    const wall=scene.getObjectByName('source-cavity-wall');
    const clip=wall?.userData.cavityClip as {uCavityOn:{value:boolean};uCavity:{value:THREE.Data3DTexture|null};uCavityOrigin:{value:THREE.Vector3};uCavityStep:{value:number};uCavityLevel:{value:number}}|undefined;
    const s=this.shared;
    if(clip&&clip.uCavityOn.value&&clip.uCavity.value){
      s.uCavityOn.value=true;s.uCavity.value=clip.uCavity.value;s.uCavityOrigin.value.copy(clip.uCavityOrigin.value);s.uCavityStep.value=clip.uCavityStep.value;s.uCavityLevel.value=clip.uCavityLevel.value;
    }else {s.uCavityOn.value=false;s.uCavity.value=null;}
    const shift=wall?.userData.brainShiftUniforms as ReturnType<typeof brainShiftUniforms>|undefined;
    Object.assign(material.uniforms,s.uCavityOn.value&&shift?shift:this.unshifted);
    material.uniformsNeedUpdate=true;
    return wall;
  }
  private updateQuad(geometry:THREE.BufferGeometry,cells:readonly number[],nUnit:THREE.Vector3,shape:readonly number[]){
    const [,ny,nz]=shape;
    const e1=new THREE.Vector3(1,0,0).cross(nUnit);if(e1.lengthSq()<1e-6)e1.set(0,1,0).cross(nUnit);e1.normalize();
    const e2=new THREE.Vector3().crossVectors(nUnit,e1).normalize();
    let a0=Infinity,a1=-Infinity,b0=Infinity,b1=-Infinity;const p=new THREE.Vector3();
    for(const c of cells){p.set(Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz);const u=p.dot(e1),v=p.dot(e2);a0=Math.min(a0,u);a1=Math.max(a1,u);b0=Math.min(b0,v);b1=Math.max(b1,v);}
    // The quad covers the whole domain (cells plus its reach plus the filter): its edge is never drawn.
    const m=LEVEL_DOMAIN_MM+2.5,corners=[[a0-m,b0-m],[a1+m,b0-m],[a1+m,b1+m],[a0-m,b1+m]];
    const position=geometry.getAttribute('position') as THREE.BufferAttribute;
    const positions=position.array;
    corners.forEach(([u,v],i)=>{const q=e1.clone().multiplyScalar(u).addScaledVector(e2,v);positions.set([q.x,q.y,q.z],3*i);});
    position.needsUpdate=true;
    geometry.boundingSphere=null;
  }
  private buildBody(id:number,cells:readonly number[],domain:LevelDomain,key:string,nUnit:THREE.Vector3,shape:readonly number[],affine:number[][],native:boolean):BodyMesh{
    const mask=new THREE.Data3DTexture(domain.data,domain.size[2],domain.size[1],domain.size[0]);
    mask.format=THREE.RGBAFormat;mask.unpackAlignment=1;mask.minFilter=mask.magFilter=THREE.LinearFilter;
    mask.wrapS=mask.wrapT=mask.wrapR=THREE.ClampToEdgeWrapping;mask.needsUpdate=true;
    const kept=this.spare;
    if(kept&&kept.native===native&&kept.quads.length===(domain.lower?2:1)){
      this.spare=undefined;
      const {uniforms}=kept;
      uniforms.uMask.value=mask;uniforms.uMaskOrigin.value.fromArray(domain.origin);uniforms.uMaskSize.value.fromArray(domain.size);
      Object.assign(kept,{id,mask,key,hasSub:domain.lower>0,lower:domain.lower,nativeMask:undefined});
      this.updateQuad(kept.quads[0].mesh.geometry,cells,nUnit,shape);
      for(const {mesh,surface} of kept.quads){placeInSourceFrame(mesh,affine);placeInSourceFrame(surface,affine);this.group.add(mesh,surface);}
      this.bodies.set(id,kept);
      return kept;
    }
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(12),3));
    this.updateQuad(geometry,cells,nUnit,shape);
    geometry.setIndex([0,1,2,0,2,3]);
    const uniforms={uNativeMirror:{value:new THREE.Color()},uNativeFloor:{value:new THREE.Color()},uDepthLoss:{value:0},
      uShift:{value:0},uSubShift:{value:0},uShare:{value:0},uMask:{value:mask},uMaskOrigin:{value:new THREE.Vector3(...domain.origin)},uMaskSize:{value:new THREE.Vector3(...domain.size)}};
    const quads:Surface[]=[];
    for(const sub of domain.lower?[false,true]:[false]){
      const own={uIsSub:{value:sub?1:0}};
      const absorption=new THREE.Mesh(geometry,levelAbsorptionMaterial({...this.shared,...this.unshifted},uniforms,own));
      absorption.name='field:level-absorption';absorption.raycast=()=>{};absorption.renderOrder=3;absorption.frustumCulled=false;
      const surface=new THREE.Mesh(geometry,levelSurfaceMaterial({...this.shared,...this.unshifted},uniforms,own));
      if(native){
        absorption.material.defines.NATIVE_POOL=1;
        surface.material.defines.NATIVE_POOL=1;
      }
      surface.name='field:level-surface';surface.raycast=()=>{};surface.renderOrder=4;surface.frustumCulled=false;
      quads.push({mesh:absorption,surface});
    }
    const inverse=new THREE.Matrix4(),eye=new THREE.Vector3();
    const place=(object:THREE.Object3D,camera:THREE.Camera)=>{
      inverse.copy(object.matrixWorld).invert();
      camera.getWorldPosition(eye);this.shared.uCamIndex.value.copy(eye).applyMatrix4(inverse);
      this.shared.uOrtho.value=(camera as THREE.OrthographicCamera).isOrthographicCamera?1:0;
      camera.getWorldDirection(this.shared.uViewIndex.value).transformDirection(inverse);
    };
    const entry:BodyMesh={id,native,quads,mask,uniforms,key,hasSub:domain.lower>0,lower:domain.lower};
    for(const {mesh,surface} of quads){
      mesh.onBeforeRender=(_r,scene,camera)=>{entry.nativeMask?.upload(_r,entry.mask);place(mesh,camera);this.bindCavity(scene,mesh.material as THREE.ShaderMaterial);};
      surface.onBeforeRender=(_r,scene,camera)=>{
        entry.nativeMask?.upload(_r,entry.mask);
        place(surface,camera);
        const material=surface.material as THREE.ShaderMaterial,wall=this.bindCavity(scene,material);
        const u=material.uniforms;
        const mouth=wall?.userData.cavityMouth as {outwardVoxel:number[];top:number;spacing:number}|undefined;
        if(mouth){u.uMouthOutward.value.fromArray(mouth.outwardVoxel);u.uMouthTop.value=mouth.top;u.uMouthSpacing.value=mouth.spacing;}
        else u.uMouthSpacing.value=0;
        const lamp=scene.children.find(o=>o instanceof THREE.DirectionalLight&&o.name==='operative:lamp') as THREE.DirectionalLight|undefined;
        if(lamp){poolLampDirection(eye,lamp.target.position,camera.up,u.uLampDir.value);u.uLampIrradiance.value.copy(lamp.color).multiplyScalar(lamp.intensity);}
        else u.uLampIrradiance.value.setScalar(0);
      };
      placeInSourceFrame(mesh,affine);placeInSourceFrame(surface,affine);
      this.group.add(mesh,surface);
    }
    this.bodies.set(id,entry);
    return entry;
  }
  private dropBody(id:number){
    const e=this.bodies.get(id);if(!e)return;
    for(const {mesh,surface} of e.quads){mesh.removeFromParent();surface.removeFromParent();}
    e.mask.dispose();
    this.bodies.delete(id);
    this.dropSpare();
    this.spare=e;
  }
  private dropSpare(){
    if(!this.spare)return;
    for(const {mesh,surface} of this.spare.quads){(mesh.material as THREE.Material).dispose();(surface.material as THREE.Material).dispose();}
    this.spare.quads[0].mesh.geometry.dispose();
    this.spare=undefined;
  }
  dispose(){
    for(const id of [...this.bodies.keys()])this.dropBody(id);
    this.dropSpare();
    this.covered=new Set();this.filmCells=[];this.inflowCells=[];this.group.removeFromParent();
  }
}
/** Revision 4: the volume the renderer draws for a body: each free cell's voxel and each partial cell's open
 * sub-samples (`body.container`) below the body's level, with the engine's vertical extents (a cell `t`, a
 * sub-sample `t/n`). Equal to the ledger volume of a settled, non-spilling body up to whole-quantum rounding
 * (one quantum, 2^-20 mm^3, per cell). Null without a revision 4 container or for a body spilling over a saddle. */
export function containerDrawnVolumeMm3(record:FluidBodiesV2,body:FluidBodyV2,shape:readonly number[],affine:readonly (readonly number[])[]):number|null{
  const box=body.container;
  if(record.containerRevision!==4||!box||body.subLevelMm!==null&&body.subLevelMm!==undefined||!Number.isFinite(body.levelMm))return null;
  const [,ny,nz]=shape,up=record.upRasUnit,t=record.cellVerticalExtentMm,cap=record.cellCapacityMm3,n=box.subSamplesPerAxis;
  // Height of index-space point p: up . (A p + a).
  const h=(i:number,j:number,k:number)=>{let s=0;for(let r=0;r<3;r++)s+=up[r]*(affine[r][0]*i+affine[r][1]*j+affine[r][2]*k+affine[r][3]);return s;};
  const clip=(x:number)=>Math.max(0,Math.min(1,x));
  const partial=new Map(box.partial.map(([c,,words])=>[c,words] as const));
  const level=body.levelMm,sub=t/n,unit=cap/(n*n*n);
  let total=0;
  for(const c of body.cells){
    const i=Math.floor(c/(ny*nz)),j=Math.floor(c/nz)%ny,k=c%nz,words=partial.get(c);
    if(!words){total+=cap*clip((level-h(i,j,k))/t+.5);continue;}
    for(let a=0;a<n;a++)for(let b=0;b<n;b++)for(let d=0;d<n;d++){
      const bit=(a*n+b)*n+d;
      if(!((words[bit>>5]>>>(bit&31))&1))continue;
      total+=unit*clip((level-h(i+(a+.5)/n-.5,j+(b+.5)/n-.5,k+(d+.5)/n-.5))/sub+.5);
    }
  }
  return total;
}
function checksum(cells:readonly number[]){let h=0;for(const c of cells)h=(Math.imul(h,31)+c)|0;return h;}

const f3=(v:number)=>v.toFixed(4);
const LEVEL_COMMON=`
  #ifdef NATIVE_POOL
    uniform vec3 uNativeFloor;
    uniform vec3 uNativeMirror;
    uniform float uDepthLoss;
  #endif
  uniform highp sampler3D uMask;uniform vec3 uMaskOrigin;uniform vec3 uMaskSize;uniform vec3 uCamIndex;uniform vec3 uViewIndex;
  uniform float uOrtho;uniform float uSpacing;uniform vec3 uUpIndex;uniform float uShare;uniform float uShift;uniform float uSubShift;uniform float uIsSub;
  uniform bool uCavityOn;uniform highp sampler3D uCavity;uniform vec3 uCavityOrigin;uniform float uCavityStep;uniform float uCavityLevel;
  varying vec3 vIndex;varying vec3 vWorld;
  ${BRAIN_SHIFT_GLSL}
  // The body's domain (R), inflow (G) and lower basin (B) at an index-space point; outside the lattice: none.
  vec4 maskAt(vec3 p){vec3 s=(p-uMaskOrigin)/${f3(LEVEL_DOMAIN_STEP)}+.5;if(any(lessThan(s,vec3(0.)))||any(greaterThan(s,uMaskSize)))return vec4(0.);return texture(uMask,(s/uMaskSize).zyx);}
  // Invert the wall's deformation in index space. Keep liquid height and occupancy in the current frame.
  // A sample with no converged inverse is unknown, as is a sample outside the clip volume.
  float cavityAt(vec3 p){
    if(uShiftOn){
      vec3 rest=p;
      bool located=false;
      for(int iter=0;iter<8;iter++){
        vec3 next=p-displayedBrainDisplacement(rest),residual=next-rest;
        if(dot(residual,residual)<.000625){located=true;break;}
        rest=next;
      }
      if(!located)return -1.;
      p=rest;
    }
    vec3 uvw=((p-uCavityOrigin)/uCavityStep+.5).zyx/vec3(textureSize(uCavity,0));
    if(any(lessThanEqual(uvw,vec3(0.)))||any(greaterThanEqual(uvw,vec3(1.))))return -1.;return texture(uCavity,uvw).r;}
  float levelAt(vec4 m){return m.b>.5?uSubShift:uShift;}
  // March below the surface along the view ray: one-way optical depth (share-weighted path) and the light scattered
  // back out, per channel. The liquid ends where the ray leaves the body's domain, rises above its level, or, having
  // been in the removed space, crosses the drawn cavity wall (located between samples by the field's value).
  void marchLiquid(vec3 p,vec3 ext,float sigma,vec3 albedo,out vec3 tau,out vec3 back,out float path){
    vec3 d=normalize(uOrtho>.5?uViewIndex:p-uCamIndex);tau=vec3(0.);back=vec3(0.);path=0.;
    float h=${f3(LEVEL_MARCH_STEP)},ds=h*uSpacing,prev=uCavityOn?cavityAt(p):-1.;bool open=prev>uCavityLevel;
    for(int i=0;i<${LEVEL_MARCH_STEPS};i++){
      vec3 q=p+d*(h*(float(i)+.5));
      vec4 m=maskAt(q);
      if(m.r<=${f3(LEVEL_EDGE_FADE[0])}||dot(q,uUpIndex)>levelAt(m)+.02)break;
      float w=1.;
      if(uCavityOn){float c=cavityAt(q);
        if(c>uCavityLevel)open=true;
        else if(open&&c>=0.){w=clamp((prev-uCavityLevel)/max(prev-c,1e-4),0.,1.);}
        prev=c;}
      float f=mix(uShare,max(uShare,${f3(LEVEL_INFLOW_SHARE)}),m.g);
      back+=exp(-2.*tau)*(1.-exp(-2.*sigma*f*ds*w))*albedo;
      tau+=ext*f*ds*w;path+=ds*w;
      #ifdef NATIVE_POOL
      // Even opaque blood needs the path length for the depth finish.
      if(w<1.)break;
      #else
      if(w<1.||max(max(exp(-2.*tau.r),exp(-2.*tau.g)),exp(-2.*tau.b))<${f3(LEVEL_MARCH_FLOOR)})break;
      #endif
    }}
  // This quad's surface covers p: inside the domain and in this quad's basin (the drawn surfaces hide the rest).
  bool surfaceCovered(vec3 p){vec4 m=maskAt(p);if(m.r<=${f3(LEVEL_EDGE_FADE[0])})return false;if((m.b>.5)!=(uIsSub>.5))return false;
    return true;}
  // Where the domain ends in open space (no drawn surface bounds it there) the liquid thins out over about a
  // millimetre instead of stopping on a line: the engine's whole cells say nothing finer about its edge.
  float edgeWeight(vec3 p){return smoothstep(${f3(LEVEL_EDGE_FADE[0])},${f3(LEVEL_EDGE_FADE[1])},maskAt(p).r);}
  // Distance (mm) from p to the cavity wall along the field's gradient within the surface, and the gradient's
  // direction in the surface (into the cavity); large where there is no wall nearby.
  float wallDistance(vec3 p,out vec3 g){
    g=vec3(0.);if(!uCavityOn)return 1e3;float c=cavityAt(p);if(c<=uCavityLevel)return 1e3;
    float h=.5;g=vec3(cavityAt(p+vec3(h,0,0))-cavityAt(p-vec3(h,0,0)),cavityAt(p+vec3(0,h,0))-cavityAt(p-vec3(0,h,0)),cavityAt(p+vec3(0,0,h))-cavityAt(p-vec3(0,0,h)))/(2.*h);
    g-=dot(g,uUpIndex)*uUpIndex;float gl=length(g);if(gl<1e-4)return 1e3;g/=gl;
    return max(0.,c-uCavityLevel)/gl*uSpacing;}`;
const LEVEL_VERTEX=`uniform vec3 uUpIndex;uniform float uShift;uniform float uSubShift;uniform float uIsSub;varying vec3 vIndex;varying vec3 vWorld;varying vec3 vUpWorld;varying mat3 vIndexToWorld;
  #include <clipping_planes_pars_vertex>
  void main(){
    // The plane's normal is a covector in index space: to world by the inverse transpose (the recorded up).
    vUpWorld=normalize(transpose(inverse(mat3(modelMatrix)))*uUpIndex);vIndexToWorld=mat3(modelMatrix);
    vec3 p=position+uUpIndex*(uIsSub>.5?uSubShift:uShift);vIndex=p;vec4 world=modelMatrix*vec4(p,1.);vWorld=world.xyz;
    vec4 mvPosition=viewMatrix*world;gl_Position=projectionMatrix*mvPosition;
    #include <clipping_planes_vertex>
  }`;
const EXTINCTION=WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>mu+WHOLE_BLOOD_SCATTERING_PER_MM);
const MENISCUS=`vec3 gWall;float dWall=wallDistance(vIndex,gWall);
        float meniscus=mix(${f3(LEVEL_MENISCUS_SHADE)},1.,smoothstep(0.,${f3(LEVEL_MENISCUS_MM)},dWall));`;
function levelAbsorptionMaterial(shared:Record<string,THREE.IUniform>,body:Record<string,THREE.IUniform>,own:Record<string,THREE.IUniform>){
  return new THREE.ShaderMaterial({uniforms:{...shared,...body,...own,uExtinction:{value:new THREE.Vector3(...EXTINCTION)}},
    // Multiplied over the framebuffer (display-encoded, hence the 1/2.2 power): what the wall shows through the liquid.
    transparent:true,depthWrite:false,blending:THREE.MultiplyBlending,premultipliedAlpha:true,side:THREE.DoubleSide,clipping:true,toneMapped:false,
    vertexShader:LEVEL_VERTEX,
    fragmentShader:`uniform vec3 uExtinction;varying mat3 vIndexToWorld;${LEVEL_COMMON}
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        if(!surfaceCovered(vIndex))discard;
        vec3 tau,back;float path;marchLiquid(vIndex,uExtinction,${f3(WHOLE_BLOOD_SCATTERING_PER_MM)},vec3(0.),tau,back,path);
        ${MENISCUS}
        vec3 floorLight=exp(-2.*tau)*meniscus;
        #ifdef NATIVE_POOL
        floorLight*=uNativeFloor;
        #endif
        gl_FragColor=vec4(pow(mix(vec3(1.),floorLight,edgeWeight(vIndex)),vec3(1./2.2)),1.);
      }`});
}
function levelSurfaceMaterial(shared:Record<string,THREE.IUniform>,body:Record<string,THREE.IUniform>,own:Record<string,THREE.IUniform>){
  return new THREE.ShaderMaterial({
    uniforms:{...shared,...body,...own,uLampDir:{value:new THREE.Vector3(0,0,1)},uLampIrradiance:{value:new THREE.Color(0,0,0)},
      uLampRadius:{value:POOL_LAMP_RADIUS_MM},uRoughness:{value:LEVEL_SLOPE_SPREAD_RAD},uPeak:{value:LEVEL_GLINT_PEAK},uSurround:{value:LEVEL_SURROUND_RADIANCE},
      uMouthOutward:{value:new THREE.Vector3()},uMouthTop:{value:0},uMouthSpacing:{value:0},uExtinction:{value:new THREE.Vector3(...EXTINCTION)},
      uScatter:{value:new THREE.Vector3(...WHOLE_BLOOD_REFLECTANCE)}},
    // Screen blending (a + b - ab): light added over the transmitted field never pushes it past white.
    transparent:true,depthWrite:false,blending:THREE.CustomBlending,blendEquation:THREE.AddEquation,
    blendSrc:THREE.OneFactor,blendDst:THREE.OneMinusSrcColorFactor,side:THREE.DoubleSide,clipping:true,
    vertexShader:LEVEL_VERTEX,
    fragmentShader:`uniform vec3 uLampDir;uniform vec3 uLampIrradiance;uniform float uLampRadius;uniform float uRoughness;uniform float uPeak;
      uniform float uSurround;uniform vec3 uMouthOutward;uniform float uMouthTop;uniform float uMouthSpacing;uniform vec3 uExtinction;uniform vec3 uScatter;
      varying vec3 vUpWorld;varying mat3 vIndexToWorld;${LEVEL_COMMON}
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        if(!surfaceCovered(vIndex))discard;
        vec3 n0=normalize(vUpWorld),v=normalize(cameraPosition-vWorld);
        float facing=dot(n0,v)<0.?-1.:1.;n0*=facing;
        ${MENISCUS}
        // The meniscus: within its width the surface rises to the wall, its normal turned away from the wall.
        vec3 n=n0;
        if(dWall<${f3(6*LEVEL_MENISCUS_RISE_MM)}){vec3 away=normalize(vIndexToWorld*gWall);away-=dot(away,n0)*n0;
          if(dot(away,away)>1e-6){float a=${f3(LEVEL_MENISCUS_TILT_RAD)}*exp(-dWall/${f3(LEVEL_MENISCUS_RISE_MM)});n=normalize(n0*cos(a)+normalize(away)*sin(a));}}
        float dist=max(length(cameraPosition-vWorld),1.);
        vec3 l=normalize(uLampDir),h=normalize(l+v);
        float ndl=max(dot(n0,l),0.),ndh=max(dot(n,h),0.),vdh=max(dot(v,h),0.);
        // The lamp's image: a Gaussian spot in the half-vector angle, tone-mapped to a bounded peak.
        float a=uRoughness,al=uLampRadius/(2.*dist),a2=a*a+al*al;
        float t=acos(clamp(ndh,-1.,1.)),F=.02+.98*pow(1.-vdh,5.);
        vec3 specular=uPeak*uLampIrradiance/2.1*min(1.,F/.02)*exp(-t*t/a2);
        // The lamp's inverse square at the working distance below the mouth (the wall's law).
        float depth=uMouthSpacing>0.?(uMouthTop-dot(vIndex,uMouthOutward))*uMouthSpacing:0.;
        float shade=${LAMP_DEPTH_GAIN('depth')};
        vec3 tau,back;float path;marchLiquid(vIndex,uExtinction,${f3(WHOLE_BLOOD_SCATTERING_PER_MM)},uScatter,tau,back,path);
        vec3 body=meniscus*shade*uLampIrradiance*ndl*back*(1.-F)/3.14159265;
        float Fv=.02+.98*pow(1.-abs(dot(n,v)),5.);
        // What the surface mirrors: the corridor and the microscope, and next to the wall the dark wall itself.
        vec3 mirror=mix(vec3(${LEVEL_WALL_MIRROR.map(f3).join(',')}),vec3(uSurround),smoothstep(0.,${f3(LEVEL_WALL_MIRROR_MM)},dWall));
        #ifdef NATIVE_POOL
        // The broad reflection is visible even off the narrow lamp axis.
        float broad=.8+.55*exp(-t*t/.045);
        mirror+=uNativeMirror*broad*mix(.22,1.,smoothstep(0.,${f3(LEVEL_WALL_MIRROR_MM)},dWall));
        body*=exp(-uDepthLoss*path);
        #endif
        vec3 surround=shade*mirror*Fv;
        gl_FragColor=vec4((shade*specular+body+surround)*edgeWeight(vIndex),1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`});
}
