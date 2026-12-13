/** Display of the engine's opt-in brain-shift scenario (`brainShiftV1`).
 *
 * The engine moves tissue by an analytic field that it describes compactly in
 * its view: opening frame, decay lengths, current peak and up to 512 lattice
 * samples. The field is
 *
 *   d(p) = peak · 2^(-max(depth(p) - surface, 0) / halfDepth)
 *               · exp(-max(lateral(p) - radius, 0) / lateralDecay)
 *               · taper(p) · gravity,
 *
 * with depth and lateral measured from the dural opening (`surgical_brain_shift.py`,
 * `_Geometry.evaluate`). The taper toward rigid supports and the engine's
 * pull-back away from rigid cells depend on the full label grid, so the renderer
 * evaluates the analytic part exactly and recovers taper·pull-back from the
 * samples (their ratio to the analytic value), interpolated with a Gaussian
 * kernel that falls to zero beyond the sampled domain.
 *
 * Display only: the drawn brain moves while source cells, counts and the
 * linked preoperative slices keep their original coordinates. */
import * as THREE from 'three';
import type {Affine, Point3} from './coordinates';
import {inverseAffine} from './coordinates.ts';

export interface BrainShiftSample {positionRasMm:Point3;displacementMm:Point3}
export interface BrainShiftViewV1 {
  schema:string;scenario:string;evidenceClass:string;
  declaration:{gravityRasUnit:Point3|string;peakSagMm:number;depthHalfLengthMm:number|string;lateralDecayMm:number;boundaryTaperMm:number;
    settlingSeconds:number;settlingSteps:number;onset:string;limits?:string[]};
  resolved:{depthHalfLengthMm:number;openingCenterRasMm:Point3;openingInwardRas:Point3;openingRadiusMm:number};
  state:{gravityRasUnit:Point3;level:number;settlingSteps:number;peakSagMm:number;onsetSeconds:number;directionSource?:string}|null;
  started:boolean;currentPeakMm:number;latticeSamples:BrainShiftSample[];
  plannedTargetRasMm:Point3|null;shiftedTargetRasMm:Point3|null;
  /** Added by the desktop bridge from the engine's cached field geometry. */
  display?:{regionIds:number[];surfaceDepthMm:number;cellMm:number;lattice?:BrainShiftLattice};
}

/** The engine's own displacement under the opening (bridge `brainShiftV1.display.lattice`): magnitude
 * along `directionVox` on every working cell of a box, uint8 quanta of `quantumVox` voxels, C order. */
export interface BrainShiftLattice {schema:string;low:Point3;shape:[number,number,number];directionVox:Point3;quantumVox:number;magnitudeU8:string;provenance:string}
function decodeLattice(lattice:BrainShiftLattice|undefined):BrainShiftGrid['dense'] {
  if(!lattice||lattice.schema!=='resectionlab.brain-shift-lattice.v1')return undefined;
  const count=lattice.shape[0]*lattice.shape[1]*lattice.shape[2];
  let bytes:string;try{bytes=atob(lattice.magnitudeU8);}catch{return undefined;}
  if(bytes.length!==count||!(lattice.quantumVox>0))return undefined;
  const data=new Uint8Array(count);
  for(let i=0;i<count;i++)data[i]=bytes.charCodeAt(i);
  return {data,size:lattice.shape,origin:lattice.low,direction:lattice.directionVox,scale:255*lattice.quantumVox};
}
export interface AnalyticShift {
  center:Point3;inward:Point3;radius:number;surface:number;halfDepth:number;lateralDecay:number;peak:number;direction:Point3;
}

const dot=(a:readonly number[],b:readonly number[])=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];

/** Analytic parameters of the active field, or null before onset, at level 0 or without the bridge's display geometry. */
export function analyticShift(view:BrainShiftViewV1|undefined|null):AnalyticShift|null {
  if(!view?.started||!view.state||!view.display||!(view.currentPeakMm>0))return null;
  const direction=view.state.gravityRasUnit,inward=view.resolved.openingInwardRas;
  if(!Array.isArray(direction)||direction.length!==3||!direction.every(Number.isFinite))return null;
  return {center:view.resolved.openingCenterRasMm,inward,radius:view.resolved.openingRadiusMm,surface:view.display.surfaceDepthMm,
    halfDepth:view.resolved.depthHalfLengthMm,lateralDecay:view.declaration.lateralDecayMm,peak:view.currentPeakMm,direction};
}

/** Unit-peak analytic amplitude at a RAS point, before the rigid-support taper. */
export function analyticAmplitude(shift:AnalyticShift,point:readonly number[]):number {
  const offset=[point[0]-shift.center[0],point[1]-shift.center[1],point[2]-shift.center[2]];
  const depth=dot(offset,shift.inward);
  const lateral=Math.hypot(offset[0]-depth*shift.inward[0],offset[1]-depth*shift.inward[1],offset[2]-depth*shift.inward[2]);
  return 2**(-Math.max(depth-shift.surface,0)/shift.halfDepth)*Math.exp(-Math.max(lateral-shift.radius,0)/shift.lateralDecay);
}

/** Taper·pull-back of each sample: its displacement over the analytic value, in [0, 1]. */
export function sampleRatios(shift:AnalyticShift,samples:readonly BrainShiftSample[]):number[] {
  return samples.map(s=>{
    const expected=analyticAmplitude(shift,s.positionRasMm)*shift.peak;
    const along=dot(s.displacementMm,shift.direction);
    return expected>1e-9?Math.min(1,Math.max(0,along/expected)):0;
  });
}

/** Typical spacing of the engine's sample lattice (its stride in millimetres). */
export function sampleSpacingMm(samples:readonly BrainShiftSample[]):number {
  let best=Infinity;
  const n=Math.min(samples.length,512);
  for(let i=0;i<n;i++)for(let j=i+1;j<n;j++){
    const a=samples[i].positionRasMm,b=samples[j].positionRasMm,d=Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
    if(d>1e-6&&d<best)best=d;
  }
  return Number.isFinite(best)?best:4;
}

/** Interpolated taper ratio at a point: Gaussian-weighted mean of the sample
 * ratios, fading to zero where fewer samples support the point than one at the
 * lattice spacing would. */
export class TaperInterpolator {
  private readonly cell:number;
  private readonly limit:number;
  private readonly inverseVariance:number;
  private readonly buckets=new Map<number,Map<number,Map<number,number[]>>>();

  constructor(samples:readonly BrainShiftSample[],ratios:readonly number[],spacingMm=sampleSpacingMm(samples)){
    const sigma=Math.max(spacingMm,1e-3);
    this.cell=2.5*sigma;
    this.limit=this.cell*this.cell;
    this.inverseVariance=-.5/(sigma*sigma);
    for(const [i,sample] of samples.entries()){
      const [x,y,z]=sample.positionRasMm.map(v=>Math.floor(v/this.cell));
      let ys=this.buckets.get(x);
      if(!ys){ys=new Map();this.buckets.set(x,ys);}
      let zs=ys.get(y);
      if(!zs){zs=new Map();ys.set(y,zs);}
      const bin=zs.get(z);
      const [px,py,pz]=sample.positionRasMm;
      if(bin)bin.push(px,py,pz,ratios[i]);else zs.set(z,[px,py,pz,ratios[i]]);
    }
  }

  at(point:readonly number[]):number {
    const [px,py,pz]=point, {cell,limit,inverseVariance}=this;
    const x=Math.floor(px/cell),y=Math.floor(py/cell),z=Math.floor(pz/cell);
    let sum=0,weight=0;
    for(let dx=-1;dx<=1;dx++){
      const ys=this.buckets.get(x+dx);if(!ys)continue;
      for(let dy=-1;dy<=1;dy++){
        const zs=ys.get(y+dy);if(!zs)continue;
        for(let dz=-1;dz<=1;dz++){
          const bin=zs.get(z+dz);if(!bin)continue;
          for(let i=0;i<bin.length;i+=4){
            const d2=(bin[i]-px)**2+(bin[i+1]-py)**2+(bin[i+2]-pz)**2;
            if(d2>limit)continue;
            const w=Math.exp(d2*inverseVariance);sum+=w*bin[i+3];weight+=w;
          }
        }
      }
    }
    return weight>0?sum/Math.max(weight,Math.exp(-.5)):0;
  }
}

/** Displacement (RAS mm) of the displayed tissue at a point. */
export function shiftAt(shift:AnalyticShift,taper:TaperInterpolator,point:readonly number[]):Point3 {
  const magnitude=shift.peak*analyticAmplitude(shift,point)*taper.at(point);
  return [shift.direction[0]*magnitude,shift.direction[1]*magnitude,shift.direction[2]*magnitude];
}

export interface BrainShiftGrid {
  /** RGBA8, displacement in source voxel units encoded as (d/scale + 1)/2. */
  data:Uint8Array;size:[number,number,number];origin:Point3;step:number;scale:number;maxMm:number;
  /** The engine's own field under the opening (1-voxel lattice): R8 magnitude along `direction`, times `scale`. */
  dense?:{data:Uint8Array;size:[number,number,number];origin:Point3;direction:Point3;scale:number};
}

export interface WallBackgroundShiftPacket {
  revision:1;
  phaseIndex:Point3;
  subSamplesPerAxis:number;
  /** Sorted nonzero wall-collar nodes: uint32 id, then three float64 RAS-mm components, little endian. */
  nodesLE:string;
}

/** The engine's continuous, scene-fixed Hex8 field on the published wall collar. */
export class WallBackgroundShift {
  private readonly origin:Point3;
  private readonly size:Point3;
  private readonly stride:number;
  private readonly nodes:Map<number,Point3>;
  readonly subSamplesPerAxis:number;

  private constructor(origin:Point3,size:Point3,stride:number,nodes:Map<number,Point3>,subSamplesPerAxis:number) {
    this.origin=origin;this.size=size;this.stride=stride;this.nodes=nodes;this.subSamplesPerAxis=subSamplesPerAxis;
  }

  static decode(packet:WallBackgroundShiftPacket,originIndex:Point3,shape:Point3,stride:number,
    inverse:THREE.Matrix3,boundMm:number) {
    if(packet?.revision!==1||!Array.isArray(packet.phaseIndex)||packet.phaseIndex.length!==3||
      !packet.phaseIndex.every((p,a)=>Number.isSafeInteger(p)&&p>=0&&p<stride&&(originIndex[a]-p)%stride===0)||
      ![2,4,8].includes(packet.subSamplesPerAxis)||typeof packet.nodesLE!=='string')return undefined;
    const first=packet.phaseIndex.map(p=>p>0?p-stride:p);
    const size=shape.map((n,a)=>Math.ceil((n-first[a])/stride)+1) as Point3;
    const limit=size[0]*size[1]*size[2], width=28;
    if(!Number.isSafeInteger(limit)||limit>2**32||packet.nodesLE.length>4*Math.ceil(width*limit/3))return undefined;
    let bytes:string;
    try{bytes=atob(packet.nodesLE);}catch{return undefined;}
    if(bytes.length%width)return undefined;
    const view=new DataView(Uint8Array.from(bytes,c=>c.charCodeAt(0)).buffer);
    const nodes=new Map<number,Point3>(), delta=new THREE.Vector3();
    let previous=-1;
    for(let i=0;i<bytes.length;i+=width){
      const id=view.getUint32(i,true);
      delta.set(view.getFloat64(i+4,true),view.getFloat64(i+12,true),view.getFloat64(i+20,true));
      const magnitude=delta.length();
      if(id<=previous||id>=limit||!Number.isFinite(magnitude)||magnitude>boundMm+1e-6)return undefined;
      const voxel=delta.applyMatrix3(inverse).toArray() as Point3;
      if(!voxel.every(Number.isFinite))return undefined;
      nodes.set(id,voxel);
      previous=id;
    }
    return new WallBackgroundShift(first.map(v=>v-.5) as Point3,size,stride,nodes,packet.subSamplesPerAxis);
  }

  sample(point:Point3,target:THREE.Vector3,gradient?:THREE.Matrix3) {
    const {origin,size,stride,nodes}=this;
    const r=point.map((p,a)=>(p-origin[a])/stride), low=r.map(Math.floor), t=r.map((v,a)=>v-low[a]);
    const g=gradient?.identity().elements;
    target.set(0,0,0);
    for(let dx=0;dx<=1;dx++)for(let dy=0;dy<=1;dy++)for(let dz=0;dz<=1;dz++){
      const x=low[0]+dx,y=low[1]+dy,z=low[2]+dz;
      if(x<0||x>=size[0]||y<0||y>=size[1]||z<0||z>=size[2])continue;
      const vector=nodes.get((x*size[1]+y)*size[2]+z);
      if(!vector)continue;
      const a=dx?t[0]:1-t[0],b=dy?t[1]:1-t[1],c=dz?t[2]:1-t[2],w=a*b*c;
      target.x+=w*vector[0];target.y+=w*vector[1];target.z+=w*vector[2];
      if(g){
        const x=(dx?1:-1)*b*c/stride,y=(dy?1:-1)*a*c/stride,z=(dz?1:-1)*a*b/stride;
        for(let d=0;d<3;d++){
          g[d]+=x*vector[d];g[3+d]+=y*vector[d];g[6+d]+=z*vector[d];
        }
      }
    }
    return target;
  }
}

/** Weight of the dense engine field at a voxel: 1 inside its box, falling to 0 over the outer two voxels. */
function denseWeight(dense:NonNullable<BrainShiftGrid['dense']>,voxel:THREE.Vector3){
  const p=[voxel.x,voxel.y,voxel.z];
  let w=1;
  for(let a=0;a<3;a++){const d=Math.min(p[a]-dense.origin[a],dense.origin[a]+dense.size[a]-1-p[a]);w=Math.min(w,THREE.MathUtils.clamp(d/2,0,1));}
  return w;
}
function sampleDense(dense:NonNullable<BrainShiftGrid['dense']>,voxel:THREE.Vector3){
  const [nx,ny,nz]=dense.size;
  const x=THREE.MathUtils.clamp(voxel.x-dense.origin[0],0,nx-1),y=THREE.MathUtils.clamp(voxel.y-dense.origin[1],0,ny-1),z=THREE.MathUtils.clamp(voxel.z-dense.origin[2],0,nz-1);
  const ix=Math.min(Math.floor(x),nx-2),iy=Math.min(Math.floor(y),ny-2),iz=Math.min(Math.floor(z),nz-2),lx=x-ix,ly=y-iy,lz=z-iz;
  let m=0;
  for(let dx=0;dx<=1;dx++)for(let dy=0;dy<=1;dy++)for(let dz=0;dz<=1;dz++)
    m+=(dx?lx:1-lx)*(dy?ly:1-ly)*(dz?lz:1-lz)*dense.data[((ix+dx)*ny+iy+dy)*nz+iz+dz];
  return m/255*dense.scale;
}

/** Sample the same linear, clamp-to-edge RGBA8 field as the display vertex shader. */
export function sampleBrainShiftGrid(grid:BrainShiftGrid,voxel:THREE.Vector3,target:THREE.Vector3) {
  const [nx,ny,nz]=grid.size;
  const x=THREE.MathUtils.clamp((voxel.x-grid.origin[0])/grid.step,0,nx-1);
  const y=THREE.MathUtils.clamp((voxel.y-grid.origin[1])/grid.step,0,ny-1);
  const z=THREE.MathUtils.clamp((voxel.z-grid.origin[2])/grid.step,0,nz-1);
  const ix=Math.floor(x),iy=Math.floor(y),iz=Math.floor(z);
  const lx=x-ix,ly=y-iy,lz=z-iz;
  target.set(0,0,0);
  for(let dx=0;dx<=1;dx++)for(let dy=0;dy<=1;dy++)for(let dz=0;dz<=1;dz++){
    const weight=(dx?lx:1-lx)*(dy?ly:1-ly)*(dz?lz:1-lz);
    if(!weight)continue;
    // Data3DTexture width is z. The shader swizzles the voxel coordinates to zyx.
    const i=4*(((ix+dx)*ny+iy+dy)*nz+iz+dz);
    target.x+=weight*grid.data[i];
    target.y+=weight*grid.data[i+1];
    target.z+=weight*grid.data[i+2];
  }
  target.multiplyScalar(2/255).addScalar(-1).multiplyScalar(grid.scale);
  const dense=grid.dense;
  if(dense){
    const w=denseWeight(dense,voxel);
    if(w>0){const m=sampleDense(dense,voxel);target.multiplyScalar(1-w).add(new THREE.Vector3(...dense.direction).multiplyScalar(w*m));}
  }
  return target;
}

/** Displacement on a coarse lattice in source voxel space, covering the samples
 * with a margin; trilinear texture interpolation reproduces the smooth field. */
export function brainShiftGrid(view:BrainShiftViewV1,affine:Affine,step=2):BrainShiftGrid|null {
  const shift=analyticShift(view);
  if(!shift||!view.latticeSamples.length)return null;
  const samples=view.latticeSamples,ratios=sampleRatios(shift,samples),spacing=sampleSpacingMm(samples);
  const taper=new TaperInterpolator(samples,ratios,spacing),inverse=inverseAffine(affine);
  const toIjk=(p:readonly number[])=>[0,1,2].map(a=>inverse[a][0]*p[0]+inverse[a][1]*p[1]+inverse[a][2]*p[2]+inverse[a][3]);
  const voxelMm=Math.max(...[0,1,2].map(c=>Math.hypot(affine[0][c],affine[1][c],affine[2][c])));
  const margin=Math.ceil((2.5*spacing+shift.peak)/voxelMm);
  const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  const sampleVoxels=samples.map(s=>toIjk(s.positionRasMm));
  for(const ijk of sampleVoxels)for(let a=0;a<3;a++){low[a]=Math.min(low[a],ijk[a]);high[a]=Math.max(high[a],ijk[a]);}
  const origin=low.map(v=>Math.floor(v)-margin) as Point3;
  const size=high.map((v,a)=>Math.min(160,Math.ceil((Math.ceil(v)+margin-origin[a])/step)+1)) as [number,number,number];
  const [nx,ny,nz]=size,count=nx*ny*nz,vectors=new Float32Array(count*3);
  // Bound each sample's finite Gaussian support in voxel coordinates. The
  // inverse affine maps a RAS ball into an ellipsoid whose coordinate extents
  // are the inverse row norms times its radius. Pad by a grid point and let
  // the original RAS distance decide every candidate on the boundary.
  const extent=inverse.slice(0,3).map(row=>2.5*spacing*Math.hypot(row[0],row[1],row[2]));
  const supported=new Uint8Array(count);
  for(const sample of sampleVoxels){
    const first=sample.map((v,a)=>Math.max(0,Math.floor((v-extent[a]-origin[a])/step)-1));
    const last=sample.map((v,a)=>Math.min(size[a]-1,Math.ceil((v+extent[a]-origin[a])/step)+1));
    if(last[2]<first[2])continue;
    for(let x=first[0];x<=last[0];x++)for(let y=first[1];y<=last[1];y++){
      const start=(x*ny+y)*nz;
      supported.fill(1,start+first[2],start+last[2]+1);
    }
  }
  // Linear part of the inverse affine maps a RAS displacement to voxel units.
  const [ax,ay,az]=affine,[ix,iy,iz]=inverse;
  const [dx,dy,dz]=shift.direction;
  let scale=0,maxMm=0;
  for(let x=0;x<nx;x++)for(let y=0;y<ny;y++)for(let z=0;z<nz;z++){
    const index=(x*ny+y)*nz+z;
    if(!supported[index])continue;
    const px=origin[0]+x*step,py=origin[1]+y*step,pz=origin[2]+z*step;
    const ras=[ax[0]*px+ax[1]*py+ax[2]*pz+ax[3],ay[0]*px+ay[1]*py+ay[2]*pz+ay[3],az[0]*px+az[1]*py+az[2]*pz+az[3]];
    const ratio=taper.at(ras);
    if(ratio===0)continue;
    const magnitude=shift.peak*analyticAmplitude(shift,ras)*ratio;
    const mx=dx*magnitude,my=dy*magnitude,mz=dz*magnitude;
    const vx=ix[0]*mx+ix[1]*my+ix[2]*mz,vy=iy[0]*mx+iy[1]*my+iy[2]*mz,vz=iz[0]*mx+iz[1]*my+iz[2]*mz;
    const offset=index*3;
    vectors[offset]=vx;vectors[offset+1]=vy;vectors[offset+2]=vz;
    scale=Math.max(scale,Math.abs(vx),Math.abs(vy),Math.abs(vz));maxMm=Math.max(maxMm,Math.hypot(mx,my,mz));
  }
  if(!(scale>0))return null;
  const data=new Uint8Array(count*4);
  for(let i=0;i<count;i++){
    for(let c=0;c<3;c++)data[i*4+c]=Math.round(255*(vectors[i*3+c]/scale+1)/2);
    data[i*4+3]=255;
  }
  const dense=decodeLattice(view.display?.lattice);
  return {data,size,origin,step,scale,maxMm,...(dense?{dense}:{})};
}

export function brainShiftUniforms() {
  return {uShiftOn:{value:false},uShiftField:{value:null as THREE.Data3DTexture|null},uShiftOrigin:{value:new THREE.Vector3()},
    uShiftStep:{value:1},uShiftScale:{value:0},uShiftDenseOn:{value:false},uShiftDense:{value:null as THREE.Data3DTexture|null},
    uShiftDenseOrigin:{value:new THREE.Vector3()},uShiftDenseSize:{value:new THREE.Vector3(1,1,1)},uShiftDenseDirection:{value:new THREE.Vector3()},uShiftDenseScale:{value:0}};
}

/** Shared by the displaced wall and consumers of its rest-space distance field. */
export const BRAIN_SHIFT_GLSL = `
  uniform bool uShiftOn;
  uniform highp sampler3D uShiftField;
  uniform vec3 uShiftOrigin;
  uniform float uShiftStep;
  uniform float uShiftScale;
  uniform bool uShiftDenseOn;
  uniform highp sampler3D uShiftDense;
  uniform vec3 uShiftDenseOrigin;
  uniform vec3 uShiftDenseSize;
  uniform vec3 uShiftDenseDirection;
  uniform float uShiftDenseScale;

  vec3 displayedBrainDisplacement(vec3 rest) {
    vec3 uvw=((rest-uShiftOrigin)/uShiftStep+.5).zyx/vec3(textureSize(uShiftField,0));
    vec3 displacement=(texture(uShiftField,uvw).xyz*2.-1.)*uShiftScale;
    if(uShiftDenseOn){
      vec3 local=rest-uShiftDenseOrigin;
      vec3 edge=min(local,uShiftDenseSize-1.-local);
      float weight=clamp(min(edge.x,min(edge.y,edge.z))/2.,0.,1.);
      vec3 duvw=((clamp(local,vec3(0.),uShiftDenseSize-1.))+.5).zyx/uShiftDenseSize.zyx;
      displacement=mix(displacement,uShiftDenseDirection*texture(uShiftDense,duvw).r*uShiftDenseScale,weight);
    }
    return displacement;
  }`;

/** Capture every numeric and dense-text input used by the grid. A complete
 * copy detects later changes even when the caller reuses its view object. */
function gridContentKey(view:BrainShiftViewV1|undefined|null,affine:Affine){
  const shift=analyticShift(view);
  if(!shift||!view?.latticeSamples.length)return '';
  const dense=view.display?.lattice;
  return JSON.stringify([shift,affine,view.latticeSamples.map(({positionRasMm,displacementMm})=>[positionRasMm,displacementMm]),
    dense&&[dense.schema,dense.low,dense.shape,dense.directionVox,dense.quantumVox,dense.magnitudeU8]],
    (_key,value)=>Object.is(value,-0)?'-0':value);
}

/** Shared uniforms for every shifted material; one texture per accepted state. */
export class BrainShiftDisplay {
  readonly uniforms=brainShiftUniforms();
  private readonly active=this.uniforms.uShiftOn;
  private readonly field=this.uniforms.uShiftField;
  private readonly origin=this.uniforms.uShiftOrigin;
  private readonly step=this.uniforms.uShiftStep;
  private readonly scale=this.uniforms.uShiftScale;
  private readonly installed=new WeakMap<THREE.Material, {value:boolean}>();
  private key='';
  grid:BrainShiftGrid|null=null;

  /** Rebuild the lattice when the field changes; returns whether anything is displaced. */
  update(view:BrainShiftViewV1|undefined|null,affine:Affine,prepared?:{grid:BrainShiftGrid|null}):boolean {
    const key=gridContentKey(view,affine);
    if(key!==this.key){
      this.key=key;this.field.value?.dispose();this.field.value=null;
      const u=this.uniforms;u.uShiftDense.value?.dispose();u.uShiftDense.value=null;u.uShiftDenseOn.value=false;
      this.grid=prepared?prepared.grid:view?brainShiftGrid(view,affine):null;
      if(this.grid){
        const [nx,ny,nz]=this.grid.size,texture=new THREE.Data3DTexture(this.grid.data,nz,ny,nx);
        texture.format=THREE.RGBAFormat;texture.type=THREE.UnsignedByteType;texture.unpackAlignment=1;
        texture.minFilter=texture.magFilter=THREE.LinearFilter;texture.needsUpdate=true;
        this.field.value=texture;this.origin.value.set(...this.grid.origin);this.step.value=this.grid.step;this.scale.value=this.grid.scale;
        const dense=this.grid.dense;
        if(dense){
          const t=new THREE.Data3DTexture(dense.data,dense.size[2],dense.size[1],dense.size[0]);
          t.format=THREE.RedFormat;t.type=THREE.UnsignedByteType;t.unpackAlignment=1;t.minFilter=t.magFilter=THREE.LinearFilter;t.needsUpdate=true;
          u.uShiftDense.value=t;u.uShiftDenseOn.value=true;u.uShiftDenseOrigin.value.set(...dense.origin);u.uShiftDenseSize.value.set(...dense.size);
          u.uShiftDenseDirection.value.set(...dense.direction);u.uShiftDenseScale.value=dense.scale;
        }
      }
    }
    this.active.value=!!this.field.value;
    return this.active.value;
  }

  /** Displace a source-voxel-space surface and its shadow caster by the field. */
  installMesh(mesh:THREE.Mesh){
    const preShifted=mesh.userData.sharedPialBoundary===true;
    mesh.userData.brainShiftUniforms=preShifted?undefined:this.uniforms;
    for(const material of Array.isArray(mesh.material)?mesh.material:[mesh.material])this.install(material,preShifted);
    if(!mesh.customDepthMaterial){
      mesh.customDepthMaterial=new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking});
      mesh.userData.brainShiftDepthMaterial=true;
    }
    if(mesh.userData.brainShiftDepthMaterial)this.install(mesh.customDepthMaterial,preShifted);
  }

  /** Displace a source-voxel-space surface material by the field (vertex stage only). */
  private install(material:THREE.Material,preShifted:boolean){
    const existing=this.installed.get(material);
    if(existing){ existing.value=preShifted; return; }
    const uMeshAlreadyShifted={value:preShifted};
    this.installed.set(material,uMeshAlreadyShifted);
    const previous=material.onBeforeCompile,key=material.customProgramCacheKey();
    material.onBeforeCompile=(shader,renderer)=>{
      previous.call(material,shader,renderer);
      Object.assign(shader.uniforms,this.uniforms,{uMeshAlreadyShifted});
      shader.vertexShader=BRAIN_SHIFT_GLSL+'\nuniform bool uMeshAlreadyShifted;\n'+
        shader.vertexShader.replace('#include <project_vertex>',`if(uShiftOn&&!uMeshAlreadyShifted)transformed+=displayedBrainDisplacement(transformed);
        #include <project_vertex>`);
    };
    material.customProgramCacheKey=()=>key+'/brain-shift-scenario-v2';material.needsUpdate=true;
  }

  dispose(){this.field.value?.dispose();this.field.value=null;this.uniforms.uShiftDense.value?.dispose();this.uniforms.uShiftDense.value=null;
    this.uniforms.uShiftDenseOn.value=false;this.active.value=false;this.key='';this.grid=null;}
}

/** Readout values: the scenario peak and how far the target centroid moved. */
export function brainShiftSummary(view:BrainShiftViewV1|undefined|null) {
  if(!view)return null;
  const planned=view.plannedTargetRasMm,shifted=view.shiftedTargetRasMm;
  const moved=planned&&shifted?Math.hypot(shifted[0]-planned[0],shifted[1]-planned[1],shifted[2]-planned[2]):null;
  return {started:view.started,peakMm:view.currentPeakMm,declaredPeakMm:view.declaration.peakSagMm,targetMovedMm:moved,
    level:view.state?.level??0,steps:view.state?.settlingSteps??view.declaration.settlingSteps};
}
