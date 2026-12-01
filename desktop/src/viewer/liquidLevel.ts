import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';
import {placeInSourceFrame} from './sceneGeometry.ts';
import {LAMP_DEPTH_GAIN} from './cavityWallFinish.ts';
import {POOL_LAMP_RADIUS_MM,WHOLE_BLOOD_ABSORPTION_PER_MM,
  WHOLE_BLOOD_REFLECTANCE,WHOLE_BLOOD_SCATTERING_PER_MM,poolLampDirection} from './liquidOptics.ts';

/** Liquid under the hydrostatic fluid law (`fluidBodiesV2`, docs/surgical-physics-v2.md "Fluid law revision 2"):
 * every connected body is level, so each is drawn as its free surface, the plane {p : up . p = levelMm}, bounded by
 * where the liquid is. The plane is one quad per body over the body's footprint; the shader keeps the part of it
 * that lies in the body's cells, or within one cell of them where the resident cavity field (the same field the
 * cavity wall is extracted from, `CavityClip` uniforms on the drawn wall) says the space is open, so the surface
 * ends on the drawn wall along the true contact curve, not on cell faces. A level change moves the quad by a
 * uniform; a new cell set uploads a small mask (body, dilated body, inflow); nothing is remeshed.
 *
 * Optics, from the recorded state only: below the surface the shader marches the view ray through the liquid (to the
 * wall, where the cavity field closes, or out of the body's cells) and applies Beer-Lambert extinction of the body's
 * own blood share, down and back up (multiplied over the wall drawn beneath: shallow margins show the wall through a
 * pink film, deep parts go dark crimson, a mostly-irrigant body stays pale and clear), plus the light the red cells
 * scatter back. At recorded inflow sites (`bloodInflowCells`) the local mixture is whole blood over about one cell,
 * so fresh blood shows bright red where it enters near the surface and is hidden under deep liquid. The flat surface
 * reflects the near-coaxial lamp (the pool lamp model: a bounded Gaussian image, Fresnel-weighted) and the dim
 * corridor; a darker line marks the contact curve (`LEVEL_MENISCUS_MM`, a display choice: the engine records where
 * the line is, not its shape). The legacy law keeps `liquidBody.ts`. */
export type FluidBodyV2={id:number;cells:number[];volumeMm3:number;bloodShare:number|null;levelMm:number;subLevelMm:number|null;
  surfaceSpreadMm?:number;settled?:boolean;contactLineCells?:number[];bloodInflowCells?:number[];bloodInflowMm3PerSecond?:number;seedCell?:number};
export type FluidBodiesV2={revision:2;frame:string;upRasUnit:[number,number,number];cellCapacityMm3:number;cellVerticalExtentMm:number;bodies:FluidBodyV2[]};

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
/** Width (mm) of the darker line at the contact curve (display choice, about the meniscus' visible width). */
export const LEVEL_MENISCUS_MM=.3;
/** Darkening at the contact curve (multiplier on what is seen through the liquid there). */
export const LEVEL_MENISCUS_SHADE=.3;
/** Steps of the march below the surface (index units) and their count: 14 mm. */
export const LEVEL_MARCH_STEP=.25,LEVEL_MARCH_STEPS=56;
/** Slope spread (radians) of a free liquid surface in an open field: capillary ripples from irrigation, suction
 * and pulsation (assumed research parameter). It widens the lamp's image on the flat level surface into a soft
 * sheen; the legacy pool's perceptual roughness (`POOL_ROUGHNESS`, a = 0.0025 rad) made it a sub-pixel spot that
 * fell outside the pool at the microscope's working distance. */
export const LEVEL_SLOPE_SPREAD_RAD=.008;
/** Bounded peak of the lamp's glint on a level surface (linear, at lamp irradiance 2.1): brighter than the legacy
 * pool's (`POOL_HIGHLIGHT_PEAK`), still under clipping after the screen blend. */
export const LEVEL_GLINT_PEAK=.75;
/** Radiance of the corridor and microscope housing a level surface mirrors (Fresnel-weighted: a sheen that rises
 * toward grazing views; assumed). */
export const LEVEL_SURROUND_RADIANCE=.3;
/** Share of whole blood over an inflow site's cell (the fresh blood entering there; display choice). */
export const LEVEL_INFLOW_SHARE=.85;

type BodyMesh={id:number;mesh:THREE.Mesh;surface:THREE.Mesh;uniforms:{uShift:{value:number};uShare:{value:number}};key:string};
export class LevelLiquid {
  readonly group=new THREE.Group();
  /** Every wet cell drawn by a body (so none is drawn again as free liquid). */
  covered=new Set<number>();
  /** True when the last update rebuilt the mask or a quad (a new cell set); false for a level/share update. */
  remeshed=false;
  stats:Array<{id:number;cells:number;levelMm:number;bloodShare:number|null;inflowCells:number;settled:boolean|null}>=[];
  private bodies=new Map<number,BodyMesh>();
  private mask:THREE.Data3DTexture|null=null;
  private maskKey='';
  private readonly shared={uMask:{value:null as THREE.Data3DTexture|null},uMaskOrigin:{value:new THREE.Vector3()},uMaskSize:{value:new THREE.Vector3(1,1,1)},
    uCamIndex:{value:new THREE.Vector3()},uViewIndex:{value:new THREE.Vector3(0,0,-1)},uOrtho:{value:0},uSpacing:{value:1},uUpIndex:{value:new THREE.Vector3(0,0,1)},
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
    if(affineKey!==this.affineKey){this.affineKey=affineKey;this.maskKey='';for(const b of [...this.bodies.keys()])this.dropBody(b);}
    const valid=(c:number)=>Number.isSafeInteger(c)&&c>=0&&c<nx*ny*nz;
    const drawnBodies=record.bodies.filter(b=>Array.isArray(b.cells)&&b.cells.length&&Number.isFinite(b.levelMm));
    // The mask: one texture over every body (R body cell, G body or a neighbour, B inflow site), rebuilt only when
    // a cell set or an inflow set changes.
    let key='';
    for(const b of drawnBodies)key+=`${b.id}:${b.cells.length}:${b.cells[0]}:${b.cells[b.cells.length-1]}:${checksum(b.cells)}:${(b.bloodInflowCells??[]).length}:${checksum(b.bloodInflowCells??[])};`;
    this.remeshed=false;
    if(key!==this.maskKey){
      this.maskKey=key;this.remeshed=true;
      const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
      for(const b of drawnBodies)for(const c of b.cells)if(valid(c)){const p=[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]);hi[a]=Math.max(hi[a],p[a]);}}
      this.mask?.dispose();this.mask=null;this.covered=new Set();
      if(Number.isFinite(lo[0])){
        const origin=lo.map(v=>v-2),size=[0,1,2].map(a=>hi[a]-lo[a]+5) as [number,number,number];
        const data=new Uint8Array(size[0]*size[1]*size[2]*4);
        const at=(i:number,j:number,k:number)=>((i*size[1]+j)*size[2]+k)*4;
        for(const b of drawnBodies)for(const c of b.cells)if(valid(c)){
          this.covered.add(c);
          const i=Math.floor(c/(ny*nz))-origin[0],j=Math.floor(c/nz)%ny-origin[1],k=c%nz-origin[2];
          data[at(i,j,k)]=255;
          for(let a=-1;a<=1;a++)for(let b2=-1;b2<=1;b2++)for(let d=-1;d<=1;d++)data[at(i+a,j+b2,k+d)+1]=255;
        }
        for(const b of drawnBodies)for(const c of b.bloodInflowCells??[])if(valid(c)){
          const i=Math.floor(c/(ny*nz))-origin[0],j=Math.floor(c/nz)%ny-origin[1],k=c%nz-origin[2];
          if(i>=0&&j>=0&&k>=0&&i<size[0]&&j<size[1]&&k<size[2])data[at(i,j,k)+2]=255;
        }
        const texture=new THREE.Data3DTexture(data,size[2],size[1],size[0]);
        texture.format=THREE.RGBAFormat;texture.unpackAlignment=1;texture.minFilter=texture.magFilter=THREE.LinearFilter;
        texture.wrapS=texture.wrapT=texture.wrapR=THREE.ClampToEdgeWrapping;texture.needsUpdate=true;
        this.mask=texture;this.shared.uMaskOrigin.value.set(origin[0],origin[1],origin[2]);this.shared.uMaskSize.value.set(...size);
      }
      this.shared.uMask.value=this.mask;
    }
    const seen=new Set<number>(),f0=fraction===null?0:Math.max(0,Math.min(1,fraction));
    this.stats=[];
    for(const b of drawnBodies){
      seen.add(b.id);
      // The footprint quad (index space, on the plane n.p = 0) changes only with the cell set.
      const bodyKey=`${b.cells.length}:${b.cells[0]}:${b.cells[b.cells.length-1]}:${checksum(b.cells)}`;
      let entry=this.bodies.get(b.id);
      if(!entry||entry.key!==bodyKey){if(entry)this.dropBody(b.id);entry=this.buildBody(b,bodyKey,nUnit,[nx,ny,nz],view.scene.affine);this.remeshed=true;}
      // Level: n.p = (levelMm - up.t) / |n| along the unit normal (index units).
      entry.uniforms.uShift.value=(b.levelMm-offset)/nLength;
      const share=b.bloodShare===null||!Number.isFinite(b.bloodShare)?f0:Math.max(0,Math.min(1,b.bloodShare));
      entry.uniforms.uShare.value=share;
      this.stats.push({id:b.id,cells:b.cells.length,levelMm:b.levelMm,bloodShare:b.bloodShare,inflowCells:(b.bloodInflowCells??[]).length,settled:b.settled??null});
    }
    for(const id of [...this.bodies.keys()])if(!seen.has(id)){this.dropBody(id);this.remeshed=true;}
  }
  /** The drawn wall's cavity clip (`CavityClip.uniforms`), read each frame: the surface ends where the wall is. */
  private bindCavity(scene:THREE.Object3D){
    const wall=scene.getObjectByName('source-cavity-wall');
    const clip=wall?.userData.cavityClip as {uCavityOn:{value:boolean};uCavity:{value:THREE.Data3DTexture|null};uCavityOrigin:{value:THREE.Vector3};uCavityStep:{value:number};uCavityLevel:{value:number}}|undefined;
    const s=this.shared;
    if(clip&&clip.uCavityOn.value&&clip.uCavity.value){
      s.uCavityOn.value=true;s.uCavity.value=clip.uCavity.value;s.uCavityOrigin.value.copy(clip.uCavityOrigin.value);s.uCavityStep.value=clip.uCavityStep.value;s.uCavityLevel.value=clip.uCavityLevel.value;
    }else {s.uCavityOn.value=false;s.uCavity.value=null;}
    return wall;
  }
  private buildBody(b:FluidBodyV2,key:string,nUnit:THREE.Vector3,shape:readonly number[],affine:number[][]):BodyMesh{
    const [,ny,nz]=shape;
    const e1=new THREE.Vector3(1,0,0).cross(nUnit);if(e1.lengthSq()<1e-6)e1.set(0,1,0).cross(nUnit);e1.normalize();
    const e2=new THREE.Vector3().crossVectors(nUnit,e1).normalize();
    let a0=Infinity,a1=-Infinity,b0=Infinity,b1=-Infinity;const p=new THREE.Vector3();
    for(const c of b.cells){p.set(Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz);const u=p.dot(e1),v=p.dot(e2);a0=Math.min(a0,u);a1=Math.max(a1,u);b0=Math.min(b0,v);b1=Math.max(b1,v);}
    const m=2.5,corners=[[a0-m,b0-m],[a1+m,b0-m],[a1+m,b1+m],[a0-m,b1+m]];
    const positions=new Float32Array(12);
    corners.forEach(([u,v],i)=>{const q=e1.clone().multiplyScalar(u).addScaledVector(e2,v);positions.set([q.x,q.y,q.z],3*i);});
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.BufferAttribute(positions,3));
    // Facing +n (up in index space when the affine keeps handedness; both sides are drawn, the shader sorts it).
    geometry.setIndex([0,1,2,0,2,3]);
    const uniforms={uShift:{value:0},uShare:{value:0}};
    const mesh=new THREE.Mesh(geometry,levelAbsorptionMaterial(this.shared,uniforms));
    mesh.name='field:level-absorption';mesh.raycast=()=>{};mesh.renderOrder=3;mesh.frustumCulled=false;
    const surface=new THREE.Mesh(geometry,levelSurfaceMaterial(this.shared,uniforms));
    surface.name='field:level-surface';surface.raycast=()=>{};surface.renderOrder=4;surface.frustumCulled=false;
    const inverse=new THREE.Matrix4(),eye=new THREE.Vector3();
    const place=(object:THREE.Object3D,camera:THREE.Camera)=>{
      inverse.copy(object.matrixWorld).invert();
      camera.getWorldPosition(eye);this.shared.uCamIndex.value.copy(eye).applyMatrix4(inverse);
      this.shared.uOrtho.value=(camera as THREE.OrthographicCamera).isOrthographicCamera?1:0;
      camera.getWorldDirection(this.shared.uViewIndex.value).transformDirection(inverse);
    };
    mesh.onBeforeRender=(_r,scene,camera)=>{place(mesh,camera);this.bindCavity(scene);};
    let wall:THREE.Object3D|undefined;
    surface.onBeforeRender=(_r,scene,camera)=>{
      place(surface,camera);
      if(!wall?.parent)wall=this.bindCavity(scene);
      const u=(surface.material as THREE.ShaderMaterial).uniforms;
      const mouth=wall?.userData.cavityMouth as {outwardVoxel:number[];top:number;spacing:number}|undefined;
      if(mouth){u.uMouthOutward.value.fromArray(mouth.outwardVoxel);u.uMouthTop.value=mouth.top;u.uMouthSpacing.value=mouth.spacing;}
      else u.uMouthSpacing.value=0;
      const lamp=scene.children.find(o=>o instanceof THREE.DirectionalLight&&o.name==='operative:lamp') as THREE.DirectionalLight|undefined;
      if(lamp){poolLampDirection(eye,lamp.target.position,camera.up,u.uLampDir.value);u.uLampIrradiance.value.copy(lamp.color).multiplyScalar(lamp.intensity);}
      else u.uLampIrradiance.value.setScalar(0);
    };
    placeInSourceFrame(mesh,affine);placeInSourceFrame(surface,affine);
    // The lamp direction above is in world space (the camera's): the shader's normal is the world up.
    this.group.add(mesh,surface);
    const entry={id:b.id,mesh,surface,uniforms,key};
    this.bodies.set(b.id,entry);
    return entry;
  }
  private dropBody(id:number){
    const e=this.bodies.get(id);if(!e)return;
    e.mesh.removeFromParent();e.surface.removeFromParent();e.mesh.geometry.dispose();
    (e.mesh.material as THREE.Material).dispose();(e.surface.material as THREE.Material).dispose();
    this.bodies.delete(id);
  }
  dispose(){
    for(const id of [...this.bodies.keys()])this.dropBody(id);
    this.mask?.dispose();this.mask=null;this.shared.uMask.value=null;this.maskKey='';this.covered=new Set();this.group.removeFromParent();
  }
}
function checksum(cells:readonly number[]){let h=0;for(const c of cells)h=(Math.imul(h,31)+c)|0;return h;}

const LEVEL_COMMON=`uniform highp sampler3D uMask;uniform vec3 uMaskOrigin;uniform vec3 uMaskSize;uniform vec3 uCamIndex;uniform vec3 uViewIndex;
  uniform float uOrtho;uniform float uSpacing;uniform vec3 uUpIndex;uniform float uShare;
  uniform bool uCavityOn;uniform highp sampler3D uCavity;uniform vec3 uCavityOrigin;uniform float uCavityStep;uniform float uCavityLevel;
  varying vec3 vIndex;varying vec3 vWorld;
  vec4 maskAt(vec3 p){vec3 s=p-uMaskOrigin+.5;if(any(lessThan(s,vec3(0.)))||any(greaterThan(s,uMaskSize)))return vec4(0.);return texture(uMask,(s/uMaskSize).zyx);}
  // The cavity field: > uCavityLevel is open (removed or over the cut). Outside its box: unknown (-1).
  float cavityAt(vec3 p){vec3 uvw=((p-uCavityOrigin)/uCavityStep+.5).zyx/vec3(textureSize(uCavity,0));
    if(any(lessThanEqual(uvw,vec3(0.)))||any(greaterThanEqual(uvw,vec3(1.))))return -1.;return texture(uCavity,uvw).r;}
  // Liquid at p: a body cell, or (on the wall side) within a cell of one where the cavity is open.
  bool liquidAt(vec3 p,bool clip){vec4 m=maskAt(p);if(!clip)return m.r>.5;float c=cavityAt(p);return c<0.?m.r>.5:(m.g>.5&&c>uCavityLevel);}
  // March below the surface along the view ray through the body's recorded cells (trilinear, so the column depth
  // is smooth): one-way optical depth (share-weighted path) and the light scattered back out, per channel.
  void marchLiquid(vec3 p,bool clip,vec3 ext,float sigma,vec3 albedo,out vec3 tau,out vec3 back,out float path){
    vec3 d=normalize(uOrtho>.5?uViewIndex:p-uCamIndex);tau=vec3(0.);back=vec3(0.);path=0.;
    float ds=${LEVEL_MARCH_STEP.toFixed(3)}*uSpacing;
    for(int i=0;i<${LEVEL_MARCH_STEPS};i++){
      vec3 q=p+d*(${LEVEL_MARCH_STEP.toFixed(3)}*(float(i)+.5));
      if(maskAt(q).r<=.5&&!(i==0&&clip))break;
      float f=mix(uShare,max(uShare,${LEVEL_INFLOW_SHARE.toFixed(3)}),maskAt(q).b);
      back+=exp(-2.*tau)*(1.-exp(-2.*sigma*f*ds))*albedo;
      tau+=ext*f*ds;path+=ds;
    }}
  // Liquid coverage of this surface point and whether the cavity field bounds it (wall side).
  bool surfaceCovered(vec3 p,out bool clip){
    clip=uCavityOn&&cavityAt(p)>=0.;
    if(clip&&maskAt(p).r<=.5&&!liquidAt(p,true))return false;
    if(!clip&&maskAt(p).r<=.5)return false;
    return true;}
  // Distance (mm) from p to the wall along the cavity field's gradient (large where there is no wall nearby).
  float wallDistance(vec3 p){
    if(!uCavityOn)return 1e3;float c=cavityAt(p);if(c<0.)return 1e3;
    float h=.5;vec3 g=vec3(cavityAt(p+vec3(h,0,0))-cavityAt(p-vec3(h,0,0)),cavityAt(p+vec3(0,h,0))-cavityAt(p-vec3(0,h,0)),cavityAt(p+vec3(0,0,h))-cavityAt(p-vec3(0,0,h)))/(2.*h);
    g-=dot(g,uUpIndex)*uUpIndex; // along the surface
    return max(0.,c-uCavityLevel)/max(length(g),1e-4)*uSpacing;}`;
const LEVEL_VERTEX=`uniform vec3 uUpIndex;uniform float uShift;varying vec3 vIndex;varying vec3 vWorld;varying vec3 vUpWorld;
  #include <clipping_planes_pars_vertex>
  void main(){
    // The plane's normal is a covector in index space: to world by the inverse transpose (the recorded up).
    vUpWorld=normalize(transpose(inverse(mat3(modelMatrix)))*uUpIndex);
    vec3 p=position+uUpIndex*uShift;vIndex=p;vec4 world=modelMatrix*vec4(p,1.);vWorld=world.xyz;
    vec4 mvPosition=viewMatrix*world;gl_Position=projectionMatrix*mvPosition;
    #include <clipping_planes_vertex>
  }`;
const EXTINCTION=WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>mu+WHOLE_BLOOD_SCATTERING_PER_MM);
function levelAbsorptionMaterial(shared:Record<string,THREE.IUniform>,body:Record<string,THREE.IUniform>){
  return new THREE.ShaderMaterial({uniforms:{...shared,...body,uExtinction:{value:new THREE.Vector3(...EXTINCTION)}},
    // Multiplied over the framebuffer (display-encoded, hence the 1/2.2 power): what the wall shows through the liquid.
    transparent:true,depthWrite:false,blending:THREE.MultiplyBlending,premultipliedAlpha:true,side:THREE.DoubleSide,clipping:true,toneMapped:false,
    vertexShader:LEVEL_VERTEX,
    fragmentShader:`uniform vec3 uExtinction;${LEVEL_COMMON}
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        bool clip;if(!surfaceCovered(vIndex,clip))discard;
        vec3 tau,back;float path;marchLiquid(vIndex,clip,uExtinction,${WHOLE_BLOOD_SCATTERING_PER_MM.toFixed(3)},vec3(0.),tau,back,path);
        float meniscus=mix(${LEVEL_MENISCUS_SHADE.toFixed(3)},1.,smoothstep(0.,${LEVEL_MENISCUS_MM.toFixed(3)},wallDistance(vIndex)));
        gl_FragColor=vec4(pow(exp(-2.*tau)*meniscus,vec3(1./2.2)),1.);
      }`});
}
function levelSurfaceMaterial(shared:Record<string,THREE.IUniform>,body:Record<string,THREE.IUniform>){
  return new THREE.ShaderMaterial({
    uniforms:{...shared,...body,uLampDir:{value:new THREE.Vector3(0,0,1)},uLampIrradiance:{value:new THREE.Color(0,0,0)},
      uLampRadius:{value:POOL_LAMP_RADIUS_MM},uRoughness:{value:LEVEL_SLOPE_SPREAD_RAD},uPeak:{value:LEVEL_GLINT_PEAK},uSurround:{value:LEVEL_SURROUND_RADIANCE},
      uMouthOutward:{value:new THREE.Vector3()},uMouthTop:{value:0},uMouthSpacing:{value:0},uExtinction:{value:new THREE.Vector3(...EXTINCTION)},
      uScatter:{value:new THREE.Vector3(...WHOLE_BLOOD_REFLECTANCE)}},
    // Screen blending (a + b - ab): light added over the transmitted field never pushes it past white.
    transparent:true,depthWrite:false,blending:THREE.CustomBlending,blendEquation:THREE.AddEquation,
    blendSrc:THREE.OneFactor,blendDst:THREE.OneMinusSrcColorFactor,side:THREE.DoubleSide,clipping:true,
    vertexShader:LEVEL_VERTEX,
    fragmentShader:`uniform vec3 uLampDir;uniform vec3 uLampIrradiance;uniform float uLampRadius;uniform float uRoughness;uniform float uPeak;
      uniform float uSurround;uniform vec3 uMouthOutward;uniform float uMouthTop;uniform float uMouthSpacing;uniform vec3 uExtinction;uniform vec3 uScatter;
      varying vec3 vUpWorld;${LEVEL_COMMON}
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        bool clip;if(!surfaceCovered(vIndex,clip))discard;
        // The surface normal is up, in world space (the model matrix maps index space to RAS).
        vec3 n=normalize(vUpWorld),v=normalize(cameraPosition-vWorld);
        if(dot(n,v)<0.)n=-n;
        float dist=max(length(cameraPosition-vWorld),1.);
        vec3 l=normalize(uLampDir),h=normalize(l+v);
        float ndl=max(dot(n,l),0.),ndh=max(dot(n,h),0.),vdh=max(dot(v,h),0.);
        // The lamp's image (poolLampHighlight): a Gaussian spot in the half-vector angle, tone-mapped to a bounded peak.
        float a=uRoughness,al=uLampRadius/(2.*dist),a2=a*a+al*al;
        float t=acos(clamp(ndh,-1.,1.)),F=.02+.98*pow(1.-vdh,5.);
        vec3 specular=uPeak*uLampIrradiance/2.1*min(1.,F/.02)*exp(-t*t/a2);
        // The lamp's inverse square at the working distance below the mouth (the wall's law).
        float depth=uMouthSpacing>0.?(uMouthTop-dot(vIndex,uMouthOutward))*uMouthSpacing:0.;
        float shade=${LAMP_DEPTH_GAIN('depth')};
        vec3 tau,back;float path;marchLiquid(vIndex,clip,uExtinction,${WHOLE_BLOOD_SCATTERING_PER_MM.toFixed(3)},uScatter,tau,back,path);
        float meniscus=mix(${LEVEL_MENISCUS_SHADE.toFixed(3)},1.,smoothstep(0.,${LEVEL_MENISCUS_MM.toFixed(3)},wallDistance(vIndex)));
        vec3 body=meniscus*shade*uLampIrradiance*ndl*back*(1.-F)/3.14159265;
        float Fv=.02+.98*pow(1.-abs(dot(n,v)),5.);
        vec3 surround=vec3(shade*uSurround*Fv);
        gl_FragColor=vec4(shade*specular*meniscus+body+surround,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`});
}
