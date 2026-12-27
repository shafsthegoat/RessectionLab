import {nativeTileAtlas,type NativeDisplacement} from './nativeDisplacement.ts';
import * as THREE from 'three';
import {joinedFreeField,type FieldSample} from './freeFieldSurface.ts';
import type {SurgicalView} from '../surgical-types';
import type {Point3} from './coordinates';
import {placeInSourceFrame} from './sceneGeometry.ts';
import {liquidBodies,LIQUID_BODY_STEP,liquidBodyBackend,type LiquidBodies,type LiquidBodyBackend,type LiquidBodyBackendFactory} from './liquidBody.ts';
import {sameSurgicalGrid,sameFieldEntries} from './surgicalDisplayInputs.ts';
import {FRESH_FILM_BACKSCATTER,FRESH_FILM_TRANSMITTANCE,LAMP_DEPTH_GAIN} from './cavityWallFinish.ts';
import {CLEAR_FLUID,CLEAR_POOL,WHOLE_BLOOD_ABSORPTION_PER_MM,WHOLE_BLOOD_SCATTERING_PER_MM,WHOLE_BLOOD_REFLECTANCE,POOL_ROUGHNESS,POOL_LAMP_RADIUS_MM,POOL_LAMP_OFF_AXIS_DEG,POOL_HIGHLIGHT_PEAK,POOL_SURROUND_RADIANCE,poolLampDirection} from './liquidOptics.ts';
export {WHOLE_BLOOD_ABSORPTION_PER_MM,WHOLE_BLOOD_SCATTERING_PER_MM,WHOLE_BLOOD_REFLECTANCE,POOL_ROUGHNESS,POOL_LAMP_RADIUS_MM,POOL_LAMP_OFF_AXIS_DEG,POOL_HIGHLIGHT_PEAK,POOL_SURROUND_RADIANCE,poolLampDirection} from './liquidOptics.ts';
import {LevelLiquid,fluidBodiesV2,levelLiquidEnabled} from './liquidLevel.ts';
import {SupportedFluidGeometry,withinFluidIncidence,type FluidFloorSource,type FluidFloorTriangle,type FluidFloorVertex} from './supportedFluidFilm.ts';
import {hydrostaticContactFrame,WET_CONTACT_REACH_MM,type HydrostaticContactFrame} from './hydrostaticWetContact.ts';
import {useReference} from './referencePaths.ts';

/** Display the current native free-cell inventories. Reservoirs have no spatial
 * extent and total modeled blood is never apportioned among mixed field cells. */
function samples(field:Record<string,number>|undefined,shape:Point3):FieldSample[] {
  const [nx,ny,nz]=shape,result:FieldSample[]=[];
  for(const [key,amount] of Object.entries(field??{})){
    const cell=Number(key);
    if(Number.isSafeInteger(cell)&&cell>=0&&cell<nx*ny*nz&&Number.isFinite(amount)&&amount>0)
      result.push({cell:[Math.floor(cell/(ny*nz)),Math.floor(cell/nz)%ny,cell%nz],amount});
  }
  return result;
}
function woundOnlyField(view:SurgicalView):boolean{
  if(!view.operativeExposureV1||!view.sources?.length||view.sources.some(s=>s.kind!=='modeled-vessel-wound'))return false;
  const added=view.metrics.fluidAddedMm3,blood=view.metrics.modeledVesselFluidGeneratedMm3;
  // With an initially empty generated field and a single kind of input, all
  // occupied free cells have that origin. Following irrigation the ledger
  // carries a mixture with unknown per-cell proportions.
  return typeof added==='number'&&typeof blood==='number'&&blood>0&&Math.abs(added-blood)<=1e-10*Math.max(1,added);
}
/** Whole-case teaching estimate. The mixed fluid ledger has no per-cell composition. */
export function bloodShare(view:SurgicalView):number{
  if(woundOnlyField(view))return 1;
  const deposited=view.vesselBleedingV1?.depositedMm3,added=view.metrics?.fluidAddedMm3;
  if(typeof deposited!=='number'||!(deposited>0)||typeof added!=='number'||!(added>0))return 0;
  return Math.min(1,deposited/added);
}

function acceptsModeledBlood(view:SurgicalView):boolean{
  const evidence=view.fieldCompositionV1;
  return evidence?.revision===1&&evidence.source==='modeled-blood'&&
    typeof evidence.sceneId==='string'&&typeof evidence.stateId==='string'&&
    evidence.sceneId===view.scene.sceneId&&evidence.stateId===view.stateId;
}
/** Pooled blood hides what lies under it until suctioned: opaque once blood dominates the field. */
export function fieldLiquidAppearance(share:number|null){
  // Unknown local composition: irrigation and CSF are clear, so draw it clear (not grey).
  if(share===null)return {color:new THREE.Color(CLEAR_FLUID),opacity:1,opaque:false};
  const blood=new THREE.Color('#7e1f1a'),clear=new THREE.Color(CLEAR_POOL);
  const opaque=share>=.5;
  return {color:clear.lerp(blood,Math.min(1,share*1.6)),opacity:opaque?1:.57+.4*share,opaque};
}
/** Clear fluid (irrigation, CSF): a faint cool white seen through its own sheen. */
export {CLEAR_FLUID} from './liquidOptics.ts';
/** Colour of a clear fluid layer `depthMm` deep holding a blood fraction `fraction` (Beer-Lambert). */
export function fluidTint(fraction:number,depthMm:number){
  const clear=new THREE.Color(CLEAR_FLUID),f=Math.max(0,Math.min(1,fraction)),d=Math.max(0,depthMm);
  const [r,g,b]=WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>Math.exp(-mu*f*d));
  return new THREE.Color(clear.r*r,clear.g*g,clear.b*b);
}
/** The ledger's whole-case blood share of this state (`fieldBloodFractionV1`), or null when unknown. */
export function knownBloodFraction(view:SurgicalView){
  const packet=view.fieldBloodFractionV1;
  return packet&&packet.stateId===view.stateId&&Number.isFinite(packet.fraction)?packet.fraction:null;
}
/** Caption for retained liquid composition. */
export function fluidCaption(view:SurgicalView){
  if(!Object.values(view.fluid??{}).some(v=>v>0))return null;
  const fraction=knownBloodFraction(view);
  if(view.fluidLawModelV1?.revision===3)return fraction===null?'Overall blood share unknown':
    `${(100*fraction).toFixed(1)}% blood overall · fluid ledger`;
  return fraction===null?'pool composition unknown · drawn clear':
    `pool tinted as a uniform mixture, ${(100*fraction).toFixed(1)}% blood (fluid ledger)`;
}

/** The recorded free liquid (`liquidBody.ts`) as liquid optics over the drawn cavity: one smooth closed body per
 * face-connected set of wet cells (the engine's pools, `displayFieldPoolsV1`), holding each body's recorded volume.
 * The engine's liquid is not level (its columns end at different heights and cells against tissue hold more
 * than their volume), so the body follows the recorded cells, not one plane: its upward faces are the free
 * surface wherever the liquid ends, and it meets the drawn wall along a smooth contact line. Only faces seen
 * from the air side are drawn (front faces; the faces against the wall face into tissue). Two layers share it:
 * - transmission (`field:pool-absorption`, multiplied over the wall and floor drawn under it): Beer-Lambert
 *   attenuation of the ledger's blood share over the liquid's extent along each view ray (marched through the
 *   bodies' own field, `opticalField`), down and back up, so a shallow margin leaves the wall visible through a
 *   pink film and a deep part goes dark; the extent falls to zero at the contact line;
 * - surface (`field:pool-surface`, screen-blended): the liquid's own reflection of the microscope lamp (water,
 *   F0 0.02) from a lamp `POOL_LAMP_OFF_AXIS_DEG` off the viewing axis: the lamp's image, a Gaussian spot in the
 *   half-vector angle whose width is the lamp's angular radius and the liquid's slope spread (`POOL_ROUGHNESS`),
 *   tone-mapped to a bounded peak (`POOL_HIGHLIGHT_PEAK`, the camera's highlight compression), and the light the
 *   blood cells scatter back out of the turbid mixture.
 * With an unknown share the liquid is drawn clear (no attenuation, no scatter): only the surface remains. Every
 * wet cell is drawn by its body (`userData.covered`), so none is drawn again as free liquid. */
export const POOL_SURFACE_MIN_CELLS=2;
/** The liquid is rebuilt when the wet cells change, any cell's liquid changes by more than
 * `FLUID_REDRAW_CELL_MM3` (1.5 % of a 1 mm cell) or the total by more than `FLUID_REDRAW_TOTAL_FRACTION`
 * since the drawn state. A held step of the live engine changes the ledger by ulps to a few thousandths of a
 * mm³ per cell; rebuilding the bodies for that (about 300 ms) dominated the renderer's admission. The drawn
 * liquid is then at most these amounts behind the record. */
export const FLUID_REDRAW_CELL_MM3=.015,FLUID_REDRAW_TOTAL_FRACTION=.005;
export function fluidVisiblyChanged(drawn:Record<string,number>|undefined,next:Record<string,number>|undefined){
  if(drawn===next)return false;
  if(!drawn||!next)return true;
  const a=Object.keys(drawn),b=Object.keys(next);
  if(a.length!==b.length)return true;
  let ta=0,tb=0;
  for(const k of b){const x=drawn[k],y=next[k];if(x===undefined||(x>0)!==(y>0)||Math.abs(x-y)>FLUID_REDRAW_CELL_MM3)return true;ta+=x;tb+=y;}
  return Math.abs(ta-tb)>FLUID_REDRAW_TOTAL_FRACTION*Math.max(ta,tb,1e-9);
}
/** The pool's lamp reflection (linear radiance) for the cosines of the half vector with the normal (`ndh`) and
 * the view with the half vector (`vdh`), lamp irradiance `irradiance` and distance `distMm`: the lamp's image,
 * a Gaussian in the half-vector angle of width the lamp's angular radius (half of it in half-vector space) and
 * the liquid's slope spread, Fresnel-weighted (Schlick, F0 0.02) and tone-mapped to the bounded peak. The
 * lamp's true radiance clips any camera; its image's size and place are kept, its peak is not. The shader
 * evaluates the same expression. */
export function poolLampHighlight(ndh:number,vdh:number,irradiance:number,distMm:number){
  const a=POOL_ROUGHNESS*POOL_ROUGHNESS,al=POOL_LAMP_RADIUS_MM/(2*Math.max(distMm,1)),a2=a*a+al*al;
  const t=Math.acos(Math.min(1,Math.max(-1,ndh))),F=(.02+.98*Math.pow(1-Math.max(vdh,0),5))/.02;
  return POOL_HIGHLIGHT_PEAK*irradiance/2.1*Math.min(1,F)*Math.exp(-t*t/a2);
}
/** Transmittance of liquid `thicknessMm` thick holding a blood fraction, down and back up (linear RGB). */
export function poolTransmittance(fraction:number|null,thicknessMm:number){
  if(fraction===null)return [1,1,1];
  const f=Math.max(0,Math.min(1,fraction)),d=2*Math.max(0,thicknessMm);
  return WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>Math.exp(-(mu+WHOLE_BLOOD_SCATTERING_PER_MM)*f*d));
}
/** Steps (index units) and count of the march along each view ray through the liquid's field (12 mm). */
export const POOL_MARCH_STEP=.25,POOL_MARCH_STEPS=48;
/** Blood share of each drawn body (by `components`, the face-connected wet cells) from the hydrostatic law's
 * per-body record (`fluidBodiesV2`): the recorded body holding most of the component's cells. Null without it. */
export function bodyBloodShares(view:SurgicalView,components:number[][]){
  const v2=(view as {fluidBodiesV2?:{bodies?:Array<{cells:number[];bloodShare:number|null}>}}).fluidBodiesV2;
  if(!v2?.bodies?.length)return null;
  const of=new Map<number,number>();
  v2.bodies.forEach((b,i)=>{for(const c of b.cells)of.set(c,i);});
  return components.map(cells=>{
    const votes=new Map<number,number>();
    for(const c of cells){const i=of.get(c);if(i!==undefined)votes.set(i,(votes.get(i)??0)+1);}
    let best=-1,n=0;for(const [i,k] of votes)if(k>n){best=i;n=k;}
    return best<0?null:v2.bodies![best].bloodShare;
  });
}
/** The liquid-body inputs of a state (null when it draws no pool): the ledger, grid and cell volume. */
export function poolInput(view:SurgicalView){
  const pools=view.displayFieldPoolsV1,fluid=view.fluid;
  if(!pools?.pools?.length||!fluid)return null;
  const A=view.scene.affine;
  const capacity=Math.abs(new THREE.Matrix3().set(A[0][0],A[0][1],A[0][2],A[1][0],A[1][1],A[1][2],A[2][0],A[2][1],A[2][2]).determinant());
  if(!(capacity>1e-12))return null;
  return {fluid,shape:view.scene.shape,capacity};
}
export function poolSurface(view:SurgicalView,fraction:number|null){
  const input=poolInput(view);
  return input?poolGroup(view,fraction,liquidBodies(input.fluid,input.shape,input.capacity)):null;
}
/** The pool's two optical layers over already computed liquid bodies (`liquidBodies`, possibly from the worker). */
export function poolGroup(view:SurgicalView,fraction:number|null,body:LiquidBodies|null,filmSmall=false){
  const pools=view.displayFieldPoolsV1,input=poolInput(view);
  if(!body||!pools||!input)return null;
  const capacity=input.capacity;
  const group=new THREE.Group();group.name='field:pool';
  group.userData.covered=body.covered;group.userData.bodies=body.bodies;
  // Ordinary microscope: a body of a drop or two (FIELD_FILM_MAX_MM3) is a film on the wall it wets, not a closed bead.
  let indices=body.indices;
  if(filmSmall){
    const small=new Set<number>(),films=new Map<number,number>(),fluid=view.fluid??{};
    body.bodies.forEach((b,i)=>{if(b.recordedMm3<=FIELD_FILM_MAX_MM3){small.add(i);for(const c of body.components[i]??[])films.set(c,fluid[String(c)]??0);}});
    if(small.size){
      const kept:number[]=[];
      for(let t=0;t<indices.length;t+=3)if(!small.has(body.vertexBody[indices[t]]))kept.push(indices[t],indices[t+1],indices[t+2]);
      indices=new Uint32Array(kept);group.userData.filmCells=films;
    }
  }
  if(!indices.length)return group;
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.BufferAttribute(body.positions,3));
  geometry.setAttribute('normal',new THREE.BufferAttribute(body.normals,3));
  geometry.setIndex(new THREE.BufferAttribute(indices,1));
  // Blood share per body: the hydrostatic law (fluidBodiesV2) records it per connected body; otherwise the
  // ledger's field-wide share (one mixture), or none (drawn clear).
  const shares=bodyBloodShares(view,body.components),f0=fraction===null?0:Math.max(0,Math.min(1,fraction));
  const share=new Float32Array(body.vertexBody.length);
  for(let v=0;v<share.length;v++){const s=shares?.[body.vertexBody[v]];share[v]=s===undefined||s===null?f0:Math.max(0,Math.min(1,s));}
  geometry.setAttribute('bloodShare',new THREE.BufferAttribute(share,1));
  group.userData.bodyShares=shares;
  let texture:THREE.Data3DTexture|null=null;
  if(body.optical){
    const [sx,sy,sz]=body.optical.size;
    texture=new THREE.Data3DTexture(body.optical.data,sz,sy,sx);
    texture.format=THREE.RedFormat;texture.unpackAlignment=1;texture.minFilter=texture.magFilter=THREE.LinearFilter;
    texture.wrapS=texture.wrapT=texture.wrapR=THREE.ClampToEdgeWrapping;texture.needsUpdate=true;
  }
  const f=fraction===null?0:Math.max(0,Math.min(1,fraction)),spacing=Math.cbrt(capacity);
  const shared={uField:{value:texture},uFieldOrigin:{value:new THREE.Vector3(...(body.optical?.origin??[0,0,0]))},
    uFieldSize:{value:new THREE.Vector3(...(body.optical?.size??[1,1,1]))},uCamIndex:{value:new THREE.Vector3()},
    uViewIndex:{value:new THREE.Vector3(0,0,-1)},uOrtho:{value:0},uSpacing:{value:spacing}};
  const up=Array.isArray(pools.gravityRasUnit)?new THREE.Vector3(...pools.gravityRasUnit).negate().normalize():new THREE.Vector3(0,0,1);
  const absorption=new THREE.Mesh(geometry,poolAbsorptionMaterial(shared,f));
  absorption.name='field:pool-absorption';absorption.raycast=()=>{};absorption.renderOrder=3;absorption.visible=fraction!==null||!!shares;
  const surface=new THREE.Mesh(geometry,poolSurfaceMaterial(shared,f,up));
  surface.name='field:pool-surface';surface.raycast=()=>{};surface.renderOrder=4;
  // The camera in voxel index space, for the march (both layers share the uniforms).
  const inverse=new THREE.Matrix4(),eye=new THREE.Vector3();
  const place=(mesh:THREE.Object3D,camera:THREE.Camera)=>{
    inverse.copy(mesh.matrixWorld).invert();
    camera.getWorldPosition(eye);shared.uCamIndex.value.copy(eye).applyMatrix4(inverse);
    shared.uOrtho.value=(camera as THREE.OrthographicCamera).isOrthographicCamera?1:0;
    camera.getWorldDirection(shared.uViewIndex.value).transformDirection(inverse);
  };
  absorption.onBeforeRender=(_renderer,_scene,camera)=>place(absorption,camera);
  // The lamp: the operative light the renderer keeps at the microscope (a direct child of the scene).
  let wall:THREE.Object3D|undefined;
  surface.onBeforeRender=(_renderer,scene,camera)=>{
    place(surface,camera);
    const uniforms=(surface.material as THREE.ShaderMaterial).uniforms;
    // The cavity mouth of the drawn wall: the pool's light falls off with depth by the wall's own law.
    if(!wall?.parent)wall=scene.getObjectByName('source-cavity-wall');
    const mouth=wall?.userData.cavityMouth as {outwardVoxel:number[];top:number;spacing:number}|undefined;
    if(mouth){uniforms.uMouthOutward.value.fromArray(mouth.outwardVoxel);uniforms.uMouthTop.value=mouth.top;uniforms.uMouthSpacing.value=mouth.spacing;}
    else uniforms.uMouthSpacing.value=0;
    const lamp=scene.children.find(o=>o instanceof THREE.DirectionalLight&&o.name==='operative:lamp') as THREE.DirectionalLight|undefined;
    if(lamp){
      poolLampDirection(eye,lamp.target.position,camera.up,uniforms.uLampDir.value);
      uniforms.uLampIrradiance.value.copy(lamp.color).multiplyScalar(lamp.intensity);
    }else uniforms.uLampIrradiance.value.setScalar(0);
  };
  group.add(absorption,surface);
  placeInSourceFrame(absorption,view.scene.affine);placeInSourceFrame(surface,view.scene.affine);
  group.userData.texture=texture;
  return group;
}
/** GLSL: the liquid's extent (mm) from a surface point along the view ray, through the bodies' field. */
const POOL_MARCH=`uniform highp sampler3D uField;uniform vec3 uFieldOrigin;uniform vec3 uFieldSize;uniform vec3 uCamIndex;uniform vec3 uViewIndex;
  uniform float uOrtho;uniform float uSpacing;
  float liquidAt(vec3 p){vec3 s=(p-uFieldOrigin)/${LIQUID_BODY_STEP.toFixed(2)}+.5;
    if(any(lessThan(s,vec3(0.)))||any(greaterThan(s,uFieldSize)))return 0.;
    return smoothstep(.4,.6,texture(uField,(s/uFieldSize).zyx).r);}
  float liquidPath(vec3 p){
    vec3 d=normalize(uOrtho>.5?uViewIndex:p-uCamIndex);float L=0.;
    for(int i=0;i<${POOL_MARCH_STEPS};i++)L+=liquidAt(p+d*(${POOL_MARCH_STEP.toFixed(3)}*(float(i)+.5)));
    return L*${POOL_MARCH_STEP.toFixed(3)}*uSpacing;}`;
const POOL_VERTEX=`attribute float bloodShare;varying float vShare;varying vec3 vIndex;varying vec3 vWorld;varying vec3 vNormalW;
  #include <clipping_planes_pars_vertex>
  void main(){
    vShare=bloodShare;vIndex=position;vec4 world=modelMatrix*vec4(position,1.);vWorld=world.xyz;
    vNormalW=normalize(transpose(inverse(mat3(modelMatrix)))*normal);
    vec4 mvPosition=viewMatrix*world;gl_Position=projectionMatrix*mvPosition;
    #include <clipping_planes_vertex>
  }`;
function poolAbsorptionMaterial(shared:Record<string,THREE.IUniform>,f:number){
  // Extinction of whole blood; scaled per vertex by the body's blood share (attribute `bloodShare`).
  const k=WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>mu+WHOLE_BLOOD_SCATTERING_PER_MM);void f;
  return new THREE.ShaderMaterial({uniforms:{...shared,uExtinction:{value:new THREE.Vector3(...k)}},
    // Multiplied over the framebuffer (display-encoded, hence the 1/2.2 power).
    transparent:true,depthWrite:false,blending:THREE.MultiplyBlending,premultipliedAlpha:true,side:THREE.FrontSide,clipping:true,
    polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,toneMapped:false,
    vertexShader:POOL_VERTEX,
    fragmentShader:`uniform vec3 uExtinction;${POOL_MARCH}
      varying float vShare;varying vec3 vIndex;varying vec3 vWorld;varying vec3 vNormalW;
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        float L=liquidPath(vIndex);
        gl_FragColor=vec4(pow(exp(-2.*L*uExtinction*vShare),vec3(1./2.2)),1.);
      }`});
}
function poolSurfaceMaterial(shared:Record<string,THREE.IUniform>,f:number,up:THREE.Vector3){
  return new THREE.ShaderMaterial({
    uniforms:{...shared,uUp:{value:up.clone()},uLampDir:{value:new THREE.Vector3(0,0,1)},uLampIrradiance:{value:new THREE.Color(0,0,0)},
      uLampRadius:{value:POOL_LAMP_RADIUS_MM},uRoughness:{value:POOL_ROUGHNESS},uPeak:{value:POOL_HIGHLIGHT_PEAK},
      uSurround:{value:POOL_SURROUND_RADIANCE},uMouthOutward:{value:new THREE.Vector3()},uMouthTop:{value:0},uMouthSpacing:{value:0},
      uScatter:{value:new THREE.Vector3(...WHOLE_BLOOD_REFLECTANCE)},uTurbidity:{value:WHOLE_BLOOD_SCATTERING_PER_MM}},
    // Screen blending (a + b - ab): light added over the transmitted field never pushes it past white.
    transparent:true,depthWrite:false,blending:THREE.CustomBlending,blendEquation:THREE.AddEquation,
    blendSrc:THREE.OneFactor,blendDst:THREE.OneMinusSrcColorFactor,side:THREE.FrontSide,clipping:true,
    polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2,
    vertexShader:POOL_VERTEX,
    fragmentShader:`uniform vec3 uUp;uniform vec3 uLampDir;uniform vec3 uLampIrradiance;uniform float uLampRadius;
      uniform float uRoughness;uniform float uPeak;uniform vec3 uScatter;uniform float uTurbidity;uniform float uSurround;
      uniform vec3 uMouthOutward;uniform float uMouthTop;uniform float uMouthSpacing;${POOL_MARCH}
      varying float vShare;varying vec3 vIndex;varying vec3 vWorld;varying vec3 vNormalW;
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        vec3 v=normalize(cameraPosition-vWorld),n=normalize(vNormalW);
        if(dot(n,v)<0.)n=-n;
        float dist=max(length(cameraPosition-vWorld),1.);
        vec3 l=normalize(uLampDir),h=normalize(l+v);
        float ndl=max(dot(n,l),0.),ndh=max(dot(n,h),0.),vdh=max(dot(v,h),0.);
        // The lamp's image (poolLampHighlight): a Gaussian spot in the half-vector angle, its width the lamp's
        // angular radius and the liquid's slope spread, tone-mapped to a bounded peak.
        float a=uRoughness*uRoughness,al=uLampRadius/(2.*dist),a2=a*a+al*al;
        float t=acos(clamp(ndh,-1.,1.)),F=.02+.98*pow(1.-vdh,5.);
        vec3 specular=uPeak*uLampIrradiance/2.1*min(1.,F/.02)*exp(-t*t/a2);
        // The wall's depth law (cavityWallFinish): down the corridor the rim shadows the liquid and the lamp
        // falls off like the wall beside it, so a deep pool is darker, not a uniform lit red.
        float depth=uMouthSpacing>0.?(uMouthTop-dot(vIndex,uMouthOutward))*uMouthSpacing:0.;
        // The lamp's inverse square at the working distance (the wall's law, cavityWallFinish).
        float shade=${LAMP_DEPTH_GAIN('depth')},specShade=shade;
        // Light the red cells scatter back out of the mixture before reaching the wall (thin film: none).
        vec3 body=shade*uLampIrradiance*ndl*uScatter*(1.-exp(-2.*uTurbidity*vShare*liquidPath(vIndex)))*(1.-F)/3.14159265;
        // The surface mirrors the dim corridor too (Fresnel: a faint sheen toward grazing views only), weighted
        // by the view's angle to the level (the pool's mean surface): the steps where unsettled columns end
        // would otherwise draw grazing white seams.
        float Fv=.02+.98*pow(1.-abs(dot(normalize(uUp),v)),5.);
        vec3 surround=vec3(shade*uSurround*Fv);
        gl_FragColor=vec4(specShade*specular+body+surround,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`});
}

/** Normal ripple of the wet coat: enough to break a flat facet's highlight, not the wall's own shading (a
 * stronger ripple drew worm-shaped glints over the cavity). */
export const WET_COAT_RIPPLE=.08;
export const WET_COAT_REACH=[.6,1.2] as const;
function coatMaterial(){
  const material=new THREE.MeshPhysicalMaterial({vertexColors:true,transparent:true,depthWrite:false,roughness:.3,metalness:0,
    clearcoat:0,specularIntensity:.55,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1});
  // A fluid surface over irregular tissue: a fine normal ripple breaks the lamp's highlight into glints.
  const previous=material.onBeforeCompile;
  material.onBeforeCompile=(shader,renderer)=>{
    previous.call(material,shader,renderer);
    shader.vertexShader='varying vec3 vCoatRest;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nvCoatRest=position;');
    shader.fragmentShader=`#define COAT_RIPPLE ${WET_COAT_RIPPLE.toFixed(3)}\n`+'varying vec3 vCoatRest;\nfloat coatHash(vec3 q){q=fract(q*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}\n'+
      'float coatNoise(vec3 p){vec3 c=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(coatHash(c),coatHash(c+vec3(1,0,0)),f.x),mix(coatHash(c+vec3(0,1,0)),coatHash(c+vec3(1,1,0)),f.x),f.y),mix(mix(coatHash(c+vec3(0,0,1)),coatHash(c+vec3(1,0,1)),f.x),mix(coatHash(c+vec3(0,1,1)),coatHash(c+vec3(1,1,1)),f.x),f.y),f.z);}\n'+
      shader.fragmentShader.replace('#include <normal_fragment_maps>',`#include <normal_fragment_maps>
      normal=normalize(normal+COAT_RIPPLE*(vec3(coatNoise(vCoatRest*4.5),coatNoise(vCoatRest*4.5+7.),coatNoise(vCoatRest*4.5+19.))-.5));`)
      // The clearcoat lobe uses the unperturbed geometry normal: ripple it too, or a flat floor facet
      // reflects the lamp as a crisp square highlight.
      .replace('#include <clearcoat_normal_fragment_maps>',`#include <clearcoat_normal_fragment_maps>
      #ifdef USE_CLEARCOAT
      clearcoatNormal=normalize(clearcoatNormal+COAT_RIPPLE*(vec3(coatNoise(vCoatRest*4.5),coatNoise(vCoatRest*4.5+7.),coatNoise(vCoatRest*4.5+19.))-.5));
      #endif`);
  };
  material.customProgramCacheKey=()=>'field-wet-coat-v6';
  return material;
}

/** Borrowed only for one synchronous native wet-coat update. Keep the
 * high-water storage on the coat so a new ledger never retains a scene,
 * a tile or a previous view. Other floor readers get independent values. */
type FloorBounds={low:Point3;high:Point3};
type FloorBlock={
  vectors?:Float64Array;display:Float32Array;bounds?:FloorBounds;sampled:boolean;shape?:Point3;
  values:Map<number,number|undefined>;offsets:number[];cells:number[];
};

function wetCellBounds(wet:Record<string,number>,[nx,ny,nz]:Point3):FloorBounds|undefined {
  const plane=ny*nz,limit=nx*plane;
  if(!Number.isSafeInteger(limit)||![nx,ny,nz].every(n=>Number.isSafeInteger(n)&&n>0)||wet.NaN>0)return undefined;
  const low:Point3=[Infinity,Infinity,Infinity],high:Point3=[-Infinity,-Infinity,-Infinity];
  for(const key in wet){
    if(!(wet[key]>0))continue;
    const cell=Number(key);
    if(!Number.isSafeInteger(cell)||cell<0||cell>=limit)continue;
    const x=Math.floor(cell/plane),y=Math.floor(cell/nz)%ny,z=cell%nz;
    low[0]=Math.min(low[0],x);low[1]=Math.min(low[1],y);low[2]=Math.min(low[2],z);
    high[0]=Math.max(high[0],x);high[1]=Math.max(high[1],y);high[2]=Math.max(high[2],z);
  }
  // In cell coordinates each probe can move a centroid by at most its
  // reach on each axis. Include half a cell for Math.round, plus double
  // precision slack for the centroid, normalized normal and subtraction.
  const margin=Math.max(...WET_COAT_REACH)+.5+16*Number.EPSILON*Math.max(nx,ny,nz);
  for(let i=0;i<3;i++){low[i]-=margin;high[i]+=margin;}
  return {low,high};
}

export function posedFloorBounds(display:Float32Array):FloorBounds {
  const low:Point3=[Infinity,Infinity,Infinity],high:Point3=[-Infinity,-Infinity,-Infinity];
  for(let i=0;i<display.length;i+=3){
    const x=display[i],y=display[i+1],z=display[i+2];
    low[0]=Math.min(low[0],x);low[1]=Math.min(low[1],y);low[2]=Math.min(low[2],z);
    high[0]=Math.max(high[0],x);high[1]=Math.max(high[1],y);high[2]=Math.max(high[2],z);
  }
  return {low,high};
}

function sameFloorShape(a:Point3|undefined,b:Point3|undefined){
  return a===b||!!a&&!!b&&a[0]===b[0]&&a[1]===b[1]&&a[2]===b[2];
}

export class WetFloorBuffer {
  readonly adoptions:WetRange[]=[];
  private readonly tokens=new WeakMap<THREE.BufferGeometry,object>();
  readonly triangles:FluidFloorTriangle[]=[];
  readonly cells:number[]=[];
  private readonly pool:FluidFloorTriangle[]=[];
  private readonly vertices:FluidFloorVertex[]=[];
  private readonly slots:number[]=[];
  private count=0;
  private first=0;
  private readonly rejectDisjoint:boolean;
  atlas?:NativeDisplacement;
  private lookup?:THREE.BufferAttribute|THREE.InterleavedBufferAttribute;
  readonly bindings=new WeakMap<FluidFloorVertex,{base:number;guard:number}>();
  private wetBox(wet:Record<string,number>,shape:Point3){
    let entry=this.wetBounds.get(wet);
    if(!entry||!sameFloorShape(entry.shape,shape)){
      entry={shape:[...shape],bounds:wetCellBounds(wet,shape)};
      this.wetBounds.set(wet,entry);
    }
    return entry.bounds;
  }
  /** Worker broad phase. Rest bounds and motion are in voxel axes. The
   * wet box already includes inward reach and nearest-cell rounding. */
  outsideWetLedger(box:FloorBounds,wet:Record<string,number>,shape:Point3,margin:number){
    if(!this.rejectDisjoint||!Number.isFinite(margin))return false;
    const wetBox=this.wetBox(wet,shape);
    if(!wetBox)return false;
    for(let i=0;i<3;i++)if(box.high[i]+margin<wetBox.low[i]||box.low[i]-margin>wetBox.high[i])return true;
    return false;
  }
  /** Reject only when the entire displaced block misses even the padded
   * ledger. A displacement-only update then needs no dry vertex mirror. */
  disjoint(g:THREE.BufferGeometry,wet:Record<string,number>,shape:Point3){
    const atlas=nativeTileAtlas(g);
    if(!this.rejectDisjoint||!atlas||!g.boundingBox||!Number.isFinite(atlas.margin))return false;
    const box=this.wetBox(wet,shape);
    if(!box)return false;
    const {min,max}=g.boundingBox,{low,high}=box,d=atlas.margin;
    return max.x+d<low[0]||min.x-d>high[0]||max.y+d<low[1]||min.y-d>high[1]||max.z+d<low[2]||min.z-d>high[2];
  }
  constructor(rejectDisjoint=!useReference('wet-floor-bounds')){this.rejectDisjoint=rejectDisjoint;}
  reset(){
    this.adoptions.length=0;
    this.atlas=undefined;this.lookup=undefined;
    const faces=this.triangles.length;
    // Discard the unused tail after a large contraction. The face pool
    // points into vertices, so trim both even when only one shrank.
    if(this.pool.length>4*faces||this.vertices.length>4*this.count){
      this.pool.length=this.cells.length=faces;
      this.vertices.length=this.count;
    }
    this.count=0;this.triangles.length=0;this.slots.fill(-1);
  }
  // Native tile indices and owner normals are immutable until the geometry
  // is replaced. Store the two probe vectors once per face, preserving
  // reach * component / length in double precision at rounding boundaries.
  private readonly probes=new WeakMap<THREE.BufferGeometry,FloorBlock>();
  private readonly wetBounds=new WeakMap<Record<string,number>,{shape:Point3;bounds:FloorBounds|undefined}>();
  private display:Float32Array=new Float32Array(0);
  private adopted:Float32Array=new Float32Array(0);
  // Adjacent triangles usually hit the same few cells. A tag collision
  // falls through to the ledger. Only the dependency map survives a tile.
  private readonly probeKeys=new Int32Array(256);
  private readonly probeValues=new Float64Array(256);
  tile(geometry:THREE.BufferGeometry,indices:ArrayLike<number>,p:ArrayLike<number>,m:ArrayLike<number>,width:number,n:ArrayLike<number>,
       wet:Record<string,number>,shape?:Point3){
    this.first=this.count;
    this.atlas=nativeTileAtlas(geometry);
    this.lookup=this.atlas?geometry.getAttribute('nativeLookup'):undefined;
    let block=this.probes.get(geometry);
    if(!block){
      block={display:new Float32Array(p.length),sampled:false,values:new Map(),offsets:[],cells:[]};
      this.probes.set(geometry,block);
    }
    // A ledger replacement may add water to a formerly dry probe, or
    // switch the winner at a tie. Retain both cells, including absences.
    const {display,values,offsets,cells}=block;
    this.display=display;
    let moved=false;
    for(let i=0,j=0;i<p.length;i+=3,j+=width){
      const x=Math.fround(p[i]+m[j]),y=Math.fround(p[i+1]+m[j+1]),z=Math.fround(p[i+2]+m[j+2]);
      if(Object.is(display[i],x)&&Object.is(display[i+1],y)&&Object.is(display[i+2],z))continue;
      moved=true;display[i]=x;display[i+1]=y;display[i+2]=z;
    }
    if(moved)block.bounds=undefined;
    // Float32 owner normals keep reach * component in double precision's
    // normal range. An arbitrary numeric array could underflow that product.
    if(this.rejectDisjoint&&shape&&n instanceof Float32Array){
      const wetBox=this.wetBox(wet,shape);
      if(wetBox){
        const {low,high}=block.bounds??=posedFloorBounds(display);
        const {low:wetLow,high:wetHigh}=wetBox;
        if(wetLow[0]===Infinity||
           high[0]<wetLow[0]||low[0]>wetHigh[0]||
           high[1]<wetLow[1]||low[1]>wetHigh[1]||
           high[2]<wetLow[2]||low[2]>wetHigh[2]){
          // A later wet box or pose can overlap the tile. Probe it anew
          // because this update recorded no cell dependencies.
          block.sampled=false;
          return null;
        }
      }
    }
    if(!block.vectors){
      const vectors=new Float64Array(WET_COAT_REACH.length*indices.length);
      for(let i=0;i<indices.length;i+=3){
        const a=3*indices[i],b=3*indices[i+1],c=3*indices[i+2];
        const x=(n[a]+n[b]+n[c])/3,y=(n[a+1]+n[b+1]+n[c+1])/3,z=(n[a+2]+n[b+2]+n[c+2])/3;
        const length=Math.hypot(x,y,z)||1;
        for(let j=0;j<WET_COAT_REACH.length;j++){
          const reach=WET_COAT_REACH[j],at=WET_COAT_REACH.length*i+3*j;
          vectors[at]=reach*x/length;vectors[at+1]=reach*y/length;vectors[at+2]=reach*z/length;
        }
      }
      block.vectors=vectors;
    }
    let changed=moved||!block.sampled||!sameFloorShape(block.shape,shape);
    if(!changed)for(const [id,value] of values)if(wet[id]!==value){changed=true;break;}
    if(changed){
      this.probeKeys.fill(-1);
      values.clear();offsets.length=0;cells.length=0;
      block.sampled=true;
      if(!sameFloorShape(block.shape,shape))block.shape=shape&&[...shape];
    }else for(let i=0;i<offsets.length;i++){
      const k=offsets[i];
      this.add(this.vertex(indices[k],p,n),this.vertex(indices[k+1],p,n),this.vertex(indices[k+2],p,n),cells[i]);
    }
    return changed?block:null;
  }
  cell(block:FloorBlock,offset:number,a:number,b:number,c:number,nx:number,ny:number,nz:number,wet:Record<string,number>){
    const p=this.display;
    const x=(p[a]+p[b]+p[c])/3,y=(p[a+1]+p[b+1]+p[c+1])/3,z=(p[a+2]+p[b+2]+p[c+2])/3;
    let best=0,cell=-1;
    const start=WET_COAT_REACH.length*offset,vectors=block.vectors!;
    for(let at=start;at<start+3*WET_COAT_REACH.length;at+=3){
      const i=Math.round(x-vectors[at]),j=Math.round(y-vectors[at+1]),k=Math.round(z-vectors[at+2]);
      if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)continue;
      const id=(i*ny+j)*nz+k,slot=(id^(id>>>8)^(id>>>16))&255;
      if(this.probeKeys[slot]!==id){
        const amount=wet[id];
        this.probeKeys[slot]=id;
        this.probeValues[slot]=amount??0;
        block.values.set(id,amount);
      }
      const value=this.probeValues[slot];
      if(value>best){best=value;cell=id;}
    }
    if(cell>=0){block.offsets.push(offset);block.cells.push(cell);}
    return cell;
  }
  /** Worker side. The immutable block keeps its probe vectors and
   * dependency ledger. Send only the winning faces in source order and
   * their displayed float32 corners for the cross-block seam reduction. */
  sampleBlock(geometry:THREE.BufferGeometry,indices:Uint32Array,p:Float32Array,m:Float32Array,n:Float32Array,
    wet:Record<string,number>,shape:Point3){
    this.reset();
    const block=this.tile(geometry,indices,p,m,4,n,wet,shape);
    if(block)for(let k=0;k<indices.length;k+=3){
      const a=indices[k],b=indices[k+1],c=indices[k+2];
      if(a!==b&&b!==c&&a!==c)this.cell(block,k,3*a,3*b,3*c,shape[0],shape[1],shape[2],wet);
    }
    const held=this.probes.get(geometry);
    if(!held?.sampled||!held.offsets.length)return;
    const out=new Int32Array(11*held.offsets.length),values=new Float32Array(out.buffer);
    for(let i=0;i<held.offsets.length;i++){
      const k=held.offsets[i],at=11*i;
      out[at]=k;out[at+1]=held.cells[i];
      for(let j=0;j<3;j++)for(let a=0;a<3;a++)
        values[at+2+3*j+a]=held.display[3*indices[k+j]+a];
    }
    return out;
  }
  /** Renderer side. Rejoin worker face offsets to the current immutable
   * index and attribute slots. Leave positions on the GPU at rest. */
  adoptBlock(geometry:THREE.BufferGeometry,rows:Int32Array){
    let token=this.tokens.get(geometry);
    if(!token)this.tokens.set(geometry,token={});
    this.adoptions.push({token,start:this.triangles.length,end:this.triangles.length+rows.length/11});
    this.first=this.count;
    this.atlas=nativeTileAtlas(geometry);
    this.lookup=this.atlas?geometry.getAttribute('nativeLookup'):undefined;
    const indices=geometry.index!.array,p=geometry.getAttribute('position').array,n=geometry.getAttribute('ownerNormal').array;
    const values=new Float32Array(rows.buffer,rows.byteOffset,rows.length);
    if(this.adopted.length<p.length)this.adopted=new Float32Array(p.length);
    this.display=this.adopted;
    for(let at=0;at<rows.length;at+=11){
      const k=rows[at];
      for(let j=0;j<3;j++)for(let a=0;a<3;a++)
        this.display[3*indices[k+j]+a]=values[at+2+3*j+a];
      this.add(this.vertex(indices[k],p,n),this.vertex(indices[k+1],p,n),this.vertex(indices[k+2],p,n),rows[at+1]);
    }
  }
  vertex(i:number,p:ArrayLike<number>,n:ArrayLike<number>){
    const old=this.slots[i];
    if(old>=this.first)return this.vertices[old];
    const index=this.slots[i]=this.count++;
    const v=this.vertices[index]??=[0,0,0,0,0,0,0,0,0];
    if(this.lookup){
      let slot=this.bindings.get(v);
      if(!slot)this.bindings.set(v,slot={base:0,guard:0});
      slot.base=this.lookup.getX(i);slot.guard=this.lookup.getY(i);
    }
    for(let j=0;j<3;j++){
      v[j]=this.display[3*i+j];
      v[j+3]=p[3*i+j];v[j+6]=n[3*i+j];
    }
    return v;
  }
  add(a:FluidFloorVertex,b:FluidFloorVertex,c:FluidFloorVertex,cell:number){
    const i=this.triangles.length,face=this.pool[i]??=[a,b,c];
    face[0]=a;face[1]=b;face[2]=c;
    this.cells[i]=cell;this.triangles.push(face);
  }
}

// Same groups as x.toFixed(3) on the sampled floor. Float32 times 1000
// is exact in double precision. Round ties away from zero and keep a
// negative value rounded to "-0.000" distinct from zero (including -0).
function seamCoordinate(x:number){
  return x<0?-1-Math.round(-x*1000):Math.round(x*1000);
}

// Indexed corners across tiles can coincide. Reuse one open-addressed
// table and the corner-to-slot list, with no references to the prior floor.
class WetSeams {
  private keys=new Float64Array(0);
  private totals=new Float64Array(0);
  private counts=new Uint32Array(0);
  private slots=new Uint32Array(0);
  reset(corners:number){
    if(this.slots.length<corners||this.slots.length>Math.max(8,4*corners)){
      let size=16;
      while(size<2*corners)size*=2;
      this.slots=new Uint32Array(size/2);
      this.counts=new Uint32Array(size);
      this.totals=new Float64Array(size);
      this.keys=new Float64Array(3*size);
    }else this.counts.fill(0);
  }
  add(corner:number,v:FluidFloorVertex,fill:number){
    const x=seamCoordinate(v[0]),y=seamCoordinate(v[1]),z=seamCoordinate(v[2]);
    this.accumulate(corner,x,y,z,fill);
  }
  accumulate(corner:number,x:number,y:number,z:number,fill:number){
    const {counts,keys,totals}=this,mask=counts.length-1;
    let i=(Math.imul(x,73856093)^Math.imul(y,19349663)^Math.imul(z,83492791))&mask;
    while(counts[i]&&(keys[3*i]!==x||keys[3*i+1]!==y||keys[3*i+2]!==z))i=(i+1)&mask;
    if(!counts[i]){
      keys[3*i]=x;keys[3*i+1]=y;keys[3*i+2]=z;
      totals[i]=0;
    }
    this.slots[corner]=i;
    totals[i]+=fill;counts[i]++;
  }
  fill(corner:number){
    const i=this.slots[corner];
    return this.totals[i]/this.counts[i];
  }
}

type WetRange={token:object;start:number;end:number};
type WetSummary={
  xyz:Float32Array;keys:Float64Array;fill:Float64Array;gravity:number[]|null;low:number;high:number;
};

/** A wet triangle has exactly one winning cell. Its seam contribution is
 * ordered by draw row, including at a shared edge between two blocks.
 * Keep a private comparison image, since a later pose may reuse the same
 * row and vertex objects. No reference to a retired geometry is held. */
export class WetBlocks {
  private blocks=new WeakMap<object,WetSummary>();
  private previous:WetSummary[]=[];
  readonly seams=new WetSeams();
  low=Infinity;
  high=-Infinity;
  rebuilt=0;
  resolve(floor:WetFloorBuffer,fluid:Record<string,number>|undefined,capacity:number,down:number[]|null){
    const ranges=floor.adoptions;
    if(!ranges.length||ranges[0].start!==0||ranges[ranges.length-1].end!==floor.triangles.length)return false;
    this.low=Infinity;this.high=-Infinity;this.rebuilt=0;
    let remap=this.previous.length!==ranges.length;
    for(let i=0;i<ranges.length;i++){
      const {token,start,end}=ranges[i],length=end-start;
      if(i&&ranges[i-1].end!==start){this.previous.length=0;return false;}
      let block=this.blocks.get(token);
      if(!block||block.fill.length!==length){
        block={xyz:new Float32Array(9*length).fill(NaN),keys:new Float64Array(9*length),
          fill:new Float64Array(length),gravity:null,low:Infinity,high:-Infinity};
        this.blocks.set(token,block);
      }
      const {keys,xyz,fill,gravity}=block;
      let moved=!!gravity!==!!down||!!down&&!!gravity&&
        (gravity[0]!==down[0]||gravity[1]!==down[1]||gravity[2]!==down[2]);
      if(this.previous[i]!==block)remap=true;
      this.previous[i]=block;
      for(let r=start;r<end;r++){
        const best=fluid?.[floor.cells[r]];
        if(!best){this.blocks.delete(token);this.previous.length=0;return false;}
        const value=Math.min(1,best/capacity);
        if(value!==fill[r-start]){fill[r-start]=value;remap=true;}
        const tri=floor.triangles[r];
        for(let j=0;j<3;j++){
          const v=tri[j],at=9*(r-start)+3*j;
          if(v[0]===xyz[at]&&v[1]===xyz[at+1]&&v[2]===xyz[at+2])continue;
          moved=true;
          for(let a=0;a<3;a++){
            xyz[at+a]=v[a];
            const key=seamCoordinate(v[a]);
            if(keys[at+a]!==key){keys[at+a]=key;remap=true;}
          }
        }
      }
      if(moved){
        this.rebuilt++;
        block.gravity=down&&down.slice();
        let low=Infinity,high=-Infinity;
        if(down)for(let k=0;k<xyz.length;k+=3){
          const h=xyz[k]*down[0]+xyz[k+1]*down[1]+xyz[k+2]*down[2];
          low=Math.min(low,h);high=Math.max(high,h);
        }
        block.low=low;block.high=high;
      }
      this.low=Math.min(this.low,block.low);this.high=Math.max(this.high,block.high);
    }
    this.previous.length=ranges.length;
    // A changed mean can affect a stationary neighbour. Replay all terms
    // in face order only when an address, order or contribution changed.
    if(remap){
      this.seams.reset(3*floor.triangles.length);
      let count=0;
      for(const {keys,fill} of this.previous)for(let r=0;r<fill.length;r++)
        for(let k=9*r;k<9*r+9;k+=3)this.seams.accumulate(count++,keys[k],keys[k+1],keys[k+2],fill[r]);
    }
    return true;
  }
}

// The native floor is already filtered to potentially wet triangles. Use
// scalar probes and one resident non-indexed draw buffer. Keep draw order
// and the original decimal seam keys, also for coincident tile vertices.
class NativeCoat {
  readonly floor=new WetFloorBuffer();
  private readonly seams=new WetSeams();
  private readonly blocks=useReference('native-full-reductions')?undefined:new WetBlocks();
  private mesh?:THREE.Mesh<THREE.BufferGeometry,THREE.MeshPhysicalMaterial>;
  private triangles:FluidFloorTriangle[]=[];
  private shared=new Map<string,[number,number]>();
  private indexed=new Map<readonly number[],[number,number]>();
  private attached=new Set<number>();
  // Global seam means and gravity extrema can change colour in an
  // otherwise unchanged block. Compare their resolved inputs per corner.
  private prior=new Float64Array(0);
  private used=0;
  private coatBinding?:{atlas:NativeDisplacement;material:THREE.Material};
  private mixture=NaN;
  private thickness=NaN;
  private clear=new THREE.Color(CLEAR_FLUID);
  update(view:SurgicalView,floor:FluidFloorSource,capacity:number,fraction:number|null,
    material:THREE.MeshPhysicalMaterial|undefined,down:number[]|null){
    const {triangles,attached,indexed,shared,clear}=this;
    const [nx,ny,nz]=view.scene.shape,fluid=view.fluid;
    attached.clear();indexed.clear();shared.clear();
    let low=Infinity,high=-Infinity,count=0;
    const sampled=floor.triangles===this.floor.triangles;
    const resolved=sampled&&this.blocks?.resolve(this.floor,fluid,capacity,down)?this.blocks:undefined;
    if(resolved){low=resolved.low;high=resolved.high;}
    else if(sampled)this.seams.reset(3*floor.triangles.length);
    for(let row=0;row<floor.triangles.length;row++){
      const tri=floor.triangles[row];
      let cell=sampled?this.floor.cells[row]:-1,best=cell>=0?fluid?.[cell]??0:0;
      if(!sampled){
        const a=tri[0],b=tri[1],c=tri[2];
        const x=(a[0]+b[0]+c[0])/3,y=(a[1]+b[1]+c[1])/3,z=(a[2]+b[2]+c[2])/3;
        const dx=(a[6]+b[6]+c[6])/3,dy=(a[7]+b[7]+c[7])/3,dz=(a[8]+b[8]+c[8])/3;
        const len=Math.hypot(dx,dy,dz)||1;
        for(const reach of WET_COAT_REACH){
          const i=Math.round(x-reach*dx/len),j=Math.round(y-reach*dy/len),k=Math.round(z-reach*dz/len);
          if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)continue;
          const id=(i*ny+j)*nz+k,value=fluid?.[id]??0;
          if(value>best){best=value;cell=id;}
        }
      }
      if(!best)continue;
      attached.add(cell);
      triangles[count++]=tri;
      if(resolved)continue;
      const fill=Math.min(1,best/capacity);
      for(let j=0;j<3;j++){
        const v=tri[j];
        if(sampled)this.seams.add(3*(count-1)+j,v,fill);
        else{
          // Arbitrary floor providers can supply double-precision positions.
          let entry=indexed.get(v);
          if(!entry){
            const key=`${v[0].toFixed(3)},${v[1].toFixed(3)},${v[2].toFixed(3)}`;
            entry=shared.get(key);
            if(!entry)shared.set(key,entry=[0,0]);
            indexed.set(v,entry);
          }
          entry[0]+=fill;entry[1]++;
        }
        if(down){
          const h=v[0]*down[0]+v[1]*down[1]+v[2]*down[2];
          low=Math.min(low,h);high=Math.max(high,h);
        }
      }
    }
    triangles.length=count;
    if(!count)return null;
    const vertices=3*count;
    const atlas=sampled?this.floor.atlas:undefined;
    const capacityRows=this.mesh?.geometry.getAttribute('position').count??0;
    if(!this.mesh||capacityRows<vertices||capacityRows>4*vertices||!!atlas!==this.mesh.geometry.hasAttribute("nativeLookup")){
      const limit=capacityRows<vertices?Math.max(vertices,capacityRows*2):vertices;
      this.mesh?.geometry.dispose();
      const g=new THREE.BufferGeometry();
      for(const [name,width] of [['position',3],['normal',3],['color',4]] as const)
        g.setAttribute(name,new THREE.BufferAttribute(new Float32Array(limit*width),width).setUsage(THREE.DynamicDrawUsage));
      if(atlas)g.setAttribute('nativeLookup',new THREE.BufferAttribute(new Float32Array(3*limit),3));
      this.mesh=new THREE.Mesh(g,material??coatMaterial());
      this.mesh.name='field:wet-coat';this.mesh.raycast=()=>{};this.mesh.renderOrder=2;
    }
    const mesh=this.mesh,g=mesh.geometry,p=g.getAttribute('position') as THREE.BufferAttribute;
    const n=g.getAttribute('normal') as THREE.BufferAttribute,color=g.getAttribute('color') as THREE.BufferAttribute;
    const f=Math.max(0,Math.min(1,fraction??0)),depth=Math.cbrt(capacity),mu=WHOLE_BLOOD_ABSORPTION_PER_MM;
    if(this.prior.length!==8*p.count){this.prior=new Float64Array(8*p.count);this.used=0;}
    const prev=this.prior,changed=this.mixture!==f||this.thickness!==depth;
    // Plain float attributes: write the arrays as setXYZ/setXYZW would, without boxing three to four doubles per call (A12).
    const P=p.array as Float32Array,Nn=n.array as Float32Array,C=color.array as Float32Array;
    const lookup=g.getAttribute('nativeLookup') as THREE.BufferAttribute|undefined;
    if(this.coatBinding&&(this.coatBinding.atlas!==atlas||this.coatBinding.material!==mesh.material)){
      this.coatBinding.atlas.releaseMaterial(this.coatBinding.material);
      this.coatBinding=undefined;
    }
    if(atlas){
      atlas.bindCoat(mesh.material,down,low,high,clear,mu,f*depth);
      this.coatBinding??={atlas,material:mesh.material};
    }
    // A nearly horizontal pool may span less than the float32 round-off
    // in a height projection. Keep its normalized height in that case.
    const resolveLevel=!atlas||high-low<.01;
    let start=vertices,end=0,from=vertices,to=0;
    const bounds=atlas?new THREE.Box3():undefined,posed=new THREE.Vector3();
    for(let i=0;i<count;i++)for(let j=0;j<3;j++){
      const v=triangles[i][j],entry=sampled?undefined:indexed.get(v);
      const k=3*i+j,o=8*k;
      const fill=entry?entry[0]/entry[1]:(resolved?.seams??this.seams).fill(k);
      const lowPoint=!resolveLevel?-1:down&&high>low?(v[0]*down[0]+v[1]*down[1]+v[2]*down[2]-low)/(high-low):0;
      if(atlas&&lookup&&bounds){
        const slot=this.floor.bindings.get(v)!;
        if(k>=this.used||lookup.getX(k)!==slot.base||lookup.getY(k)!==slot.guard||
          P[3*k]!==v[3]||P[3*k+1]!==v[4]||P[3*k+2]!==v[5]||
          prev[o+3]!==v[6]||prev[o+4]!==v[7]||prev[o+5]!==v[8]){
          const m=Math.hypot(v[6],v[7],v[8])||1;
          lookup.setXYZ(k,slot.base,slot.guard,0);
          p.setXYZ(k,v[3],v[4],v[5]);n.setXYZ(k,-v[6]/m,-v[7]/m,-v[8]/m);
          for(let a=0;a<3;a++)prev[o+3+a]=v[6+a];
          start=Math.min(start,k);end=k+1;
        }
        bounds.expandByPoint(posed.set(v[0]+.12*Nn[3*k],v[1]+.12*Nn[3*k+1],v[2]+.12*Nn[3*k+2]));
      }else if(k>=this.used||!Object.is(prev[o],v[0])||!Object.is(prev[o+1],v[1])||!Object.is(prev[o+2],v[2])||
          !Object.is(prev[o+3],v[6])||!Object.is(prev[o+4],v[7])||!Object.is(prev[o+5],v[8])){
        const m=Math.hypot(v[6],v[7],v[8])||1;
        P[3*k]=v[0]-.12*v[6]/m;P[3*k+1]=v[1]-.12*v[7]/m;P[3*k+2]=v[2]-.12*v[8]/m;
        Nn[3*k]=-v[6]/m;Nn[3*k+1]=-v[7]/m;Nn[3*k+2]=-v[8]/m;
        for(let a=0;a<3;a++){prev[o+a]=v[a];prev[o+3+a]=v[6+a];}
        start=Math.min(start,k);end=k+1;
      }
      if(k<this.used&&(atlas||!changed)&&prev[o+6]===fill&&prev[o+7]===lowPoint)continue;
      prev[o+6]=fill;prev[o+7]=lowPoint;
      if(atlas){
        C[4*k]=fill;C[4*k+1]=lowPoint;
        from=Math.min(from,k);to=k+1;
        continue;
      }
      const d=depth*fill*(1+2.5*lowPoint),shade=1-.25*fill-.2*lowPoint;
      C[4*k]=clear.r*Math.exp(-mu[0]*f*d)*shade;C[4*k+1]=clear.g*Math.exp(-mu[1]*f*d)*shade;
      C[4*k+2]=clear.b*Math.exp(-mu[2]*f*d)*shade;C[4*k+3]=.05+.17*fill+.12*lowPoint;
      from=Math.min(from,k);to=k+1;
    }
    // Keep spare rows out of the bounds used to sort transparent objects.
    if(vertices<this.used||start===0)
      for(let k=vertices;k<p.count;k++)p.setXYZ(k,p.getX(0),p.getY(0),p.getZ(0));
    g.setDrawRange(0,vertices);
    if(bounds)bounds.getBoundingSphere(g.boundingSphere??=new THREE.Sphere());
    else if(end||vertices!==this.used)g.computeBoundingSphere();
    this.used=vertices;this.mixture=f;this.thickness=depth;
    for(const attr of lookup?[p,n,color,lookup]:[p,n,color]){
      const lo=attr===color?from:start,hi=attr===color?to:end;
      if(hi>lo){attr.addUpdateRange(lo*attr.itemSize,(hi-lo)*attr.itemSize);attr.needsUpdate=true;}
    }
    placeInSourceFrame(mesh,view.scene.affine);
    return {mesh,attached};
  }
  dispose(){
    if(this.coatBinding)this.coatBinding.atlas.releaseMaterial(this.coatBinding.material);
    this.coatBinding=undefined;
    this.mesh?.geometry.dispose();
  }
}

/** A thin film of pooled fluid coating the displayed cavity floor and wall where the engine holds
 * fluid: each floor triangle whose cavity-side cell is wet is copied 0.12 cell into the cavity, with an
 * opacity and darkening growing with that cell's fill and a Beer-Lambert tint of the known blood
 * fraction (clear when unknown). No volume, no flat faces: a wet meniscus on the tissue. */
export function fluidCoat(view:SurgicalView,floor:FluidFloorSource,capacity:number,fraction:number|null,
  retainedMaterial?:THREE.MeshPhysicalMaterial,resident?:NativeCoat){
  const [nx,ny,nz]=view.scene.shape;
  const amount=(p:number[])=>{
    const [i,j,k]=p.map(Math.round);
    if(i<0||j<0||k<0||i>=nx||j>=ny||k>=nz)return [0,-1] as const;
    const cell=(i*ny+j)*nz+k,v=view.fluid?.[String(cell)]??0;
    return [v>0?v:0,cell] as const;
  };
  // Gravity in voxel space (the engine's shift direction, from the patient position): the pool's
  // lowest part holds the most blood and reads darker.
  const gravity=view.brainShiftV1?.state?.gravityRasUnit,affine=view.scene.affine;
  let down:number[]|null=null;
  if(gravity){
    const m=new THREE.Matrix3().set(affine[0][0],affine[0][1],affine[0][2],affine[1][0],affine[1][1],affine[1][2],affine[2][0],affine[2][1],affine[2][2]).invert();
    down=new THREE.Vector3(...gravity).applyMatrix3(m).normalize().toArray();
  }
  if(view.nativeWorldV1)return (resident??new NativeCoat()).update(view,floor,capacity,fraction,retainedMaterial,down);
  const rows:{tri:FluidFloorTriangle;n:number[];len:number;fill:number}[]=[],attached=new Set<number>();
  for(const triangle of floor.triangles){
    const c=[0,1,2].map(a=>(triangle[0][a]+triangle[1][a]+triangle[2][a])/3);
    const n=[0,1,2].map(a=>(triangle[0][6+a]+triangle[1][6+a]+triangle[2][6+a])/3),len=Math.hypot(...n)||1;
    // The owner normal points into tissue: the wet cell lies on the other side.
    let best=0,cell=-1;
    for(const reach of WET_COAT_REACH){
      const [v,id]=amount(c.map((x,a)=>x-reach*n[a]/len));
      if(v>best){best=v;cell=id;}
    }
    if(!(best>0))continue;
    attached.add(cell);
    rows.push({tri:triangle,n,len,fill:Math.min(1,best/capacity)});
  }
  // Per-vertex fill averaged over the triangles sharing a position: no triangle edges in the film.
  const keyOf=(v:readonly number[])=>`${v[0].toFixed(3)},${v[1].toFixed(3)},${v[2].toFixed(3)}`;
  const shared=new Map<string,[number,number]>();
  let low=Infinity,high=-Infinity;
  for(const {tri,fill} of rows)for(const v of tri){
    const k=keyOf(v),e=shared.get(k)??[0,0];shared.set(k,e);
    e[0]+=fill;e[1]++;
    if(down){const h=v[0]*down[0]+v[1]*down[1]+v[2]*down[2];low=Math.min(low,h);high=Math.max(high,h);}
  }
  const positions:number[]=[],colors:number[]=[],normals:number[]=[];
  for(const {tri} of rows)for(const vertex of tri){
    const [sum,count]=shared.get(keyOf(vertex))!,fill=sum/count;
    // 0 at the highest coated point, 1 at the lowest (along gravity).
    const lowness=down&&high>low?(vertex[0]*down[0]+vertex[1]*down[1]+vertex[2]*down[2]-low)/(high-low):0;
    const tint=fraction===null?new THREE.Color(CLEAR_FLUID):fluidTint(fraction,Math.cbrt(capacity)*fill*(1+2.5*lowness));
    const shade=1-.25*fill-.2*lowness;
    // Offset along the vertex's own normal (not the triangle's): a shared vertex lands at one point in
    // every triangle, so the film has no seams or overlaps that would draw the triangle edges.
    const m=Math.hypot(vertex[6],vertex[7],vertex[8])||1;
    positions.push(vertex[0]-.12*vertex[6]/m,vertex[1]-.12*vertex[7]/m,vertex[2]-.12*vertex[8]/m);
    // Smooth shading from the floor's own vertex normals (facing the cavity), not flat facets.
    normals.push(-vertex[6]/m,-vertex[7]/m,-vertex[8]/m);
    // Clear fluid shows mostly as its sheen: low opacity, deepening with the fill and toward the lowest point.
    colors.push(tint.r*shade,tint.g*shade,tint.b*shade,.05+.17*fill+.12*lowness);
  }
  if(!positions.length)return null;
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,4));
  geometry.setAttribute('normal',new THREE.Float32BufferAttribute(normals,3));
  const material=retainedMaterial??coatMaterial();
  const mesh=new THREE.Mesh(geometry,material);
  mesh.name='field:wet-coat';mesh.raycast=()=>{};mesh.renderOrder=2;
  placeInSourceFrame(mesh,view.scene.affine);
  return {mesh,attached};
}

/** Moist lumen wall of a centerline-tube vessel: a broad soft film highlight
 * along the tube with a faint tighter glint from the wall beneath. */
export const wetVesselFinish={roughness:.24,specularIntensity:.42,clearcoat:1,clearcoatRoughness:.3,sheen:0};
/** Tube wall albedo: the rooted display's vessel red (#aa352b) lifted to the volume-lighting
 * vessel albedo, which reads the same once lit. Veins take the same colour. */
export const tubeVesselColors={artery:'#c4553a',vein:'#c4553a'} as const;

export function applyWetVesselFinish(material:THREE.Material){
  if(!(material instanceof THREE.MeshPhysicalMaterial))return false;
  Object.assign(material,wetVesselFinish);
  material.userData.wetVessel=true;
  return true;
}

/** Colour a tube wall by the vein flag of each vertex. Rest and edited walls
 * carry classes aligned with their own vertices; without them the wall is artery-coloured. */
export function applyTubeVesselColor(mesh:THREE.Mesh,classes?:Uint8Array){
  const material=mesh.material as THREE.MeshStandardMaterial,geometry=mesh.geometry;
  const count=geometry.getAttribute('position')?.count??0;
  const veins=classes?classes.reduce((sum,value)=>sum+value,0):0;
  if(classes&&classes.length!==count)classes=undefined;
  const mixed=!!classes&&veins>0&&veins<count;
  if(mixed){
    const artery=new THREE.Color(tubeVesselColors.artery),vein=new THREE.Color(tubeVesselColors.vein),colors=new Float32Array(count*3);
    classes!.forEach((value,i)=>(value?vein:artery).toArray(colors,i*3));
    geometry.setAttribute('color',new THREE.BufferAttribute(colors,3));
    material.color.set('#ffffff');
  }else{
    if(geometry.hasAttribute('color'))geometry.deleteAttribute('color');
    material.color.set(classes&&veins*2>classes.length?tubeVesselColors.vein:tubeVesselColors.artery);
  }
  if(material.vertexColors!==mixed){material.vertexColors=mixed;material.needsUpdate=true;}
}

/** Diffuse colour of a small free deposit of liquid of blood fraction `fraction` one cell (`depthMm`) deep
 * on cavity tissue: the light its red cells scatter back plus the tissue seen through it, down and back
 * (the pool's optics in one colour). Never near-white: clear liquid shows the tissue under it. */
export function depositColor(fraction:number,depthMm:number){
  const t=poolTransmittance(fraction,depthMm),tissue=new THREE.Color(CAVITY_UNDER_LIQUID);
  const turbid=1-Math.exp(-2*Math.max(0,Math.min(1,fraction))*WHOLE_BLOOD_SCATTERING_PER_MM*Math.max(0,depthMm));
  return new THREE.Color(...[tissue.r,tissue.g,tissue.b].map((c,i)=>WHOLE_BLOOD_REFLECTANCE[i]*turbid+c*t[i]) as [number,number,number]);
}
/** Cavity tissue (linear) under a free deposit: the cut-wall tone between cortex and white matter. */
export const CAVITY_UNDER_LIQUID='#b8968e';
/** Thickness (mm) of a deposit drawn as a film on the wall (a drop spread over its cell's wall). */
export const FIELD_FILM_DEPTH_MM=.3;
/** The film look: the state's up in voxel index space (rivulets of fresh blood run against it) and the colour of a
 * deposit film of the field's mixture, or of whole blood where no whole-case share is recorded (the native world):
 * the wet texture then scales it by each film body's own share. */
function filmLook(view:SurgicalView){
  const law=fluidBodiesV2(view),gravity=view.displayFieldPoolsV1?.gravityRasUnit;
  const upRas=law?new THREE.Vector3(...law.upRasUnit):Array.isArray(gravity)?new THREE.Vector3(...gravity).negate():new THREE.Vector3(0,0,1);
  const A=view.scene.affine,lin=new THREE.Matrix3().set(A[0][0],A[0][1],A[0][2],A[1][0],A[1][1],A[1][2],A[2][0],A[2][1],A[2][2]);
  const up=upRas.applyMatrix3(lin.invert()).normalize();
  const fraction=Math.max(0,Math.min(1,knownBloodFraction(view)??1)),t=poolTransmittance(fraction,FIELD_FILM_DEPTH_MM);
  const turbid=1-Math.exp(-2*fraction*WHOLE_BLOOD_SCATTERING_PER_MM*FIELD_FILM_DEPTH_MM);
  return {up,transmittance:new THREE.Vector3(t[0],t[1],t[2]),backscatter:new THREE.Vector3(...WHOLE_BLOOD_REFLECTANCE.map(r=>r*turbid))};
}
/** A recorded drop at most this large (mm3) on the wall is drawn as a liquid film on the tissue it wets, in the
 * ordinary microscope: a free 1 mm cell of liquid is not a floating ball (a saturated disc from above). */
export const FIELD_FILM_MAX_MM3=2;
function fieldComponent(scene:SurgicalView['scene'],entries:FieldSample[],capacity:number,liquid:boolean,
                        share:number|null=null,modeledBlood=false,fraction?:number|null,filmIsolated=false) {
  if(!entries.length)return null;
  const joined=liquid?joinedFreeField(entries,scene.shape,capacity):null;
  const [,ny,nz]=scene.shape;
  // Isolated deposits remain volume-scaled. Adjacent free cells share one
  // neutral optical surface. A confined or overfilled cell adds no extra reach.
  const geometry=liquid?new THREE.SphereGeometry(.5,12,8):new THREE.IcosahedronGeometry(.5);
  const look=fieldLiquidAppearance(share);
  // Ordinary modeled blood uses the existing sample geometry and opacity. No
  // fraction is assigned to mixed fluid or to tissue behind the surface.
  const liquidColor=modeledBlood?'#7e1f1a':liquid&&fraction!==undefined&&fraction!==null&&share===null?depositColor(fraction,Math.cbrt(capacity)):look.color;
  const material=new THREE.MeshStandardMaterial({color:liquid?liquidColor:'#bbaa8b',roughness:liquid?.14:.86,
    metalness:0,transparent:liquid&&!look.opaque,opacity:liquid?look.opacity:1,depthWrite:!liquid||look.opaque});
  if(liquid&&share===null){
    // Thin mixed fluid is translucent. One local voxel-equivalent obscures the
    // bed as in the axial surface inspection; stacked thin layers also attenuate.
    const opacity=(amount:number)=>.4+.6*Math.min(1,amount/capacity);
    const colors=new Float32Array(entries.length*4).fill(1);
    entries.forEach(({amount},n)=>{colors[4*n+3]=opacity(amount);});
    geometry.setAttribute('color',new THREE.InstancedBufferAttribute(colors,4));
    material.vertexColors=true;
    if(joined){
      const amounts=new Map(entries.map(({cell:[i,j,k],amount})=>[(i*ny+j)*nz+k,amount]));
      const position=joined.geometry.getAttribute('position'),colors=new Float32Array(position.count*4).fill(1);
      for(let n=0;n<position.count;n++){
        const i=Math.round(position.getX(n)),j=Math.round(position.getY(n)),k=Math.round(position.getZ(n));
        colors[4*n+3]=opacity(amounts.get((i*ny+j)*nz+k)??0);
      }
      joined.geometry.setAttribute('color',new THREE.BufferAttribute(colors,4));
    }
  }
  const objects:Array<THREE.Mesh<THREE.BufferGeometry,THREE.MeshStandardMaterial>>=[];
  if(joined){
    const pool=new THREE.Mesh(joined.geometry,material.clone());pool.name='field:free-surface';
    placeInSourceFrame(pool,scene.affine);
    pool.receiveShadow=true;pool.raycast=()=>{};objects.push(pool);
  }
  const mesh=new THREE.InstancedMesh(geometry,material,entries.length);
  mesh.name=liquid?'field:fluid':'field:debris';mesh.raycast=()=>{};mesh.receiveShadow=true;
  placeInSourceFrame(mesh,scene.affine);
  const matrix=new THREE.Matrix4(),film:FieldSample[]=[];
  entries.forEach((entry,index)=>{
    const {cell,amount}=entry;
    const inPool=joined?.joined.has((cell[0]*ny+cell[1])*nz+cell[2]);
    // Ordinary microscope: an isolated deposit is a film on the wall (`SurgicalWetting`), not a ball.
    const asFilm=liquid&&filmIsolated&&!inPool;
    if(asFilm)film.push(entry);
    const diameter=inPool||asFilm?0:Math.cbrt(Math.min(1,amount/capacity));
    matrix.makeScale(diameter,diameter,diameter).setPosition(...cell);
    mesh.setMatrixAt(index,matrix);
  });
  mesh.visible=!liquid||(joined?.joined.size??0)+film.length!==entries.length;
  mesh.instanceMatrix.needsUpdate=true;
  objects.push(mesh);
  return {objects,cells:entries.length,mm3:entries.reduce((sum,item)=>sum+item.amount,0),joinedFluidCells:joined?.joined.size??0,film};
}

/** Wet cells for the wetting of drawn tissue (`SurgicalWetting`): R the liquid each wet cell holds, and, when the
 * state has them, G the recorded fresh-blood inflow cells (law 2), B the liquid of deposits drawn as a film on
 * the wall (law-2 film bodies, small legacy bodies and isolated drops) and A that liquid times its share of the
 * film colour (`share` by cell, 0 where unrecorded; without it every film is the field's one mixture). Without G
 * and B the texture is one channel, as before. */
export type WetFilm={fresh:readonly number[];film:ReadonlyMap<number,number>;share?:ReadonlyMap<number,number>};
type WetContact={frame:HydrostaticContactFrame;shares:ReadonlyMap<number,number>};
function wetTexture(fluid:FieldSample[],capacity:number,shape:readonly number[],extra?:WetFilm,contact?:WetContact) {
  const lower:Point3=[Infinity,Infinity,Infinity],upper:Point3=[-Infinity,-Infinity,-Infinity];
  const [,ny,nz]=shape,ijk=(c:number):Point3=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
  const grow=(cell:readonly number[])=>{for(let axis=0;axis<3;axis++){lower[axis]=Math.min(lower[axis],cell[axis]);upper[axis]=Math.max(upper[axis],cell[axis]);}};
  for(const {cell} of fluid)grow(cell);
  const films=!!extra&&(extra.fresh.length>0||extra.film.size>0);
  if(films){for(const c of extra!.fresh)grow(ijk(c));for(const c of extra!.film.keys())grow(ijk(c));}
  const size=upper.map((v,i)=>v-lower[i]+3) as Point3; // one dry texel border
  const texels=size[0]*size[1]*size[2],channels=films||contact?4:1,bytes=texels*channels;
  let texture:THREE.Data3DTexture|null=null;
  if((fluid.length||films)&&size.every(n=>n<=256)&&bytes<=16*1024*1024){
    const data=new Uint8Array(bytes);
    const at=(cell:readonly number[])=>{const [x,y,z]=cell.map((n,a)=>n-lower[a]+1);return ((x*size[1]+y)*size[2]+z)*channels;};
    if(contact){
      for(const {cell,amount} of fluid){
        const [i,j,k]=cell, id=(i*ny+j)*nz+k, share=contact.shares.get(id);
        if(share===undefined)continue;
        const index=at(cell),height=contact.frame.packedHeight(amount/capacity);
        data[index]=height>>>8;data[index+1]=height&255;data[index+2]=Math.round(share*255);
        data[index+3]=extra?.film.has(id)?255:128;
      }
    }else for(const {cell,amount} of fluid)data[at(cell)]=Math.round(255*Math.min(1,amount/capacity));
    if(films&&!contact){
      for(const c of extra!.fresh)data[at(ijk(c))+1]=255;
      for(const [c,amount] of extra!.film){
        const index=at(ijk(c))+2,liquid=Math.round(255*Math.min(1,Math.max(.25,amount/capacity)));
        data[index]=liquid;data[index+1]=Math.round(liquid*(extra!.share?extra!.share.get(c)??0:1));
      }
    }
    texture=new THREE.Data3DTexture(data,size[2],size[1],size[0]);
    texture.format=channels===4?THREE.RGBAFormat:THREE.RedFormat;texture.unpackAlignment=1;
    texture.minFilter=texture.magFilter=contact?THREE.NearestFilter:THREE.LinearFilter;texture.needsUpdate=true;
  }
  return {texture,bytes:texture?bytes:0,origin:texture?new THREE.Vector3(...lower).subScalar(1):new THREE.Vector3(),
    films:films&&!!texture&&!contact,contact:contact?.frame};
}

type FieldComponent=ReturnType<typeof fieldComponent>;
type Field={group:THREE.Group;texture:THREE.Data3DTexture|null;worldToCell:THREE.Matrix4;origin:THREE.Vector3;
  films?:{up:THREE.Vector3;transmittance:THREE.Vector3;backscatter:THREE.Vector3};contact?:HydrostaticContactFrame;contactStateId?:string}|null;
function wetContactEnabled(view:SurgicalView){
  const transient=view.fluidLawModelV1?.revision===3;
  try{
    const comparison=globalThis.localStorage?.getItem('rl.hydrostaticWetContact');
    return comparison==='on'||(transient&&comparison!=='off');
  }catch{return transient;}
}
type SupportedField=NonNullable<ReturnType<SupportedFluidGeometry['update']>>;
function releaseComponent(component:FieldComponent){
  for(const mesh of component?.objects??[]){
    mesh.removeFromParent();mesh.geometry.dispose();mesh.material.dispose();
    if(mesh instanceof THREE.InstancedMesh)mesh.dispose();
  }
}

/** A displayed cavity floor built only when a layer needs it (`OperativeSourceScene.fluidFloorLazy`): the same
 * object while the floor is unchanged, so identity still says whether the floor changed. */
export type LazyFluidFloor={readonly lazy:true;get(coatView?:SurgicalView,buffer?:WetFloorBuffer):FluidFloorSource|undefined};
type FloorInput=FluidFloorSource|LazyFluidFloor;
const resolveFloor=(floor:FloorInput|undefined,view:SurgicalView,buffer?:WetFloorBuffer)=>floor&&'lazy' in floor
  ?view.nativeWorldV1?floor.get(view,buffer):floor.get():floor;
const poolDrawsBodies=(pool:THREE.Group|undefined)=>!!(pool?.userData.bodies as {drawnMm3:number}[]|undefined)?.some(b=>b.drawnMm3>0);

/** One current component per ledger on the installed source grid. Ownership
 * stays here across effect-marker replacement and temporarily hidden previews.
 *
 * Admission is tiered. Everything here is applied with the state, except the legacy liquid bodies (`liquidBody.ts`,
 * about 100-300 ms on a large pool), which are computed by `liquidBodyBackend` (a worker in the app) and swapped in
 * when the result for the newest requested ledger arrives (`onAsync`). At most one request is in flight; a ledger
 * admitted meanwhile replaces the queued one (never a backlog). `pending` says whether the drawn liquid is behind
 * the newest admitted state; once it drains the drawn liquid is exactly what a synchronous build of the newest
 * state draws. The wet coat, which only lines the floor where no liquid body is drawn, is built only then. */
export class SurgicalFieldResources {
  private scene?:SurgicalView['scene'];
  private sourceCaseHash?:string;
  private fluidLedger?:SurgicalView['fluid'];
  private debrisLedger?:SurgicalView['debris'];
  private bloodShare:number|null=null;
  private modeledBlood=false;
  private fluid:FieldComponent=null;
  private debris:FieldComponent=null;
  private filmResolver=new SupportedFluidGeometry();
  private film?:SupportedField;
  private filmRemainder:FieldComponent=null;
  // Releasing the last owner on each wet FIELD makes Three delete the
  // linked program. Only geometry and per-vertex wetness vary on this path.
  private nativeCoat?:NativeCoat;
  private nativeCoatMaterial?:THREE.MeshPhysicalMaterial;
  private coat?:{mesh:THREE.Mesh<THREE.BufferGeometry,THREE.MeshPhysicalMaterial>;attached:Set<number>};
  private pool?:THREE.Group;
  private level?:LevelLiquid;
  private nativeLevel?:{episode:string;record:object;fraction:number|null};
  private levelActive=false;
  private wetContactKey='';
  private wetContactLedger?:SurgicalView['fluid'];
  private coatFloor?:FloorInput;
  private coatView?:SurgicalView;
  private filmAuthority?:FluidFloorSource;
  private filmBinding='';
  private filmVisible=false;
  private stockVisibility=new Map<THREE.Object3D,boolean>();
  private debrisAudit?:boolean;
  private wet?:ReturnType<typeof wetTexture>;
  // The inputs of the last wet texture build. A level update can leave
  // the existing texture in place when a ledger edit is below its redraw threshold.
  private nativeWet?:{episode:string;scene:SurgicalView['scene'];sourceCaseHash?:string;record:object;
    fraction:number|null;fluid:SurgicalView['fluid'];contactKey:string};
  private readonly wetTextureReference=useReference('native-wet-texture');
  private current:Field=null;
  private liquid?:LiquidBodyBackend;
  private liquidSeq=0;
  /** The pool request in flight and the newest one waiting behind it (a newer state replaces it). */
  private liquidInFlight:{seq:number;view:SurgicalView;fraction:number|null;cancelled?:boolean}|null=null;
  private liquidQueued:{view:SurgicalView;fraction:number|null}|null=null;
  readonly work={fluidBuilds:0,debrisBuilds:0,wetTextureBuilds:0,wetTextureReuses:0,unchanged:0,poolRequests:0,poolInstalls:0,poolDropped:0,levelRemeshes:0,levelUpdates:0,coatBuilds:0};
  private readonly options:{liquid?:LiquidBodyBackendFactory;onAsync?:()=>void};
  constructor(options:{liquid?:LiquidBodyBackendFactory;onAsync?:()=>void}={}){this.options=options;}
  /** Called when a deferred layer (the liquid bodies) has been installed: redraw. */
  onAsync?:()=>void;
  get retained(){return this.current;}
  /** True while the drawn liquid is behind the newest admitted state (the deferred tier is not drained). */
  get pending(){return (!!this.liquidInFlight&&!this.liquidInFlight.cancelled)||!!this.liquidQueued;}

  update(view:SurgicalView,sourceCaseHash?:string,audit=false,filmAuthority?:FluidFloorSource,coatFloor?:FloorInput):Field {
    const sameGrid=this.scene&&this.sourceCaseHash===sourceCaseHash&&sameSurgicalGrid(this.scene,view.scene);
    const share=audit?bloodShare(view):null;
    const modeledBlood=acceptsModeledBlood(view);
    const support=view.fieldFilmSupportV1;
    const binding=!audit&&filmAuthority&&support?.stateId===view.stateId&&support.sceneId===view.scene.sceneId&&
      view.fieldCompositionV1?.stateId===view.stateId&&view.fieldCompositionV1.sceneId===view.scene.sceneId&&
      view.fieldCompositionV1.revision===1
      ?JSON.stringify([support.outwardRas,support.cells,view.fieldCompositionV1.source]):'';
    const ground=binding&&!(!audit&&coatFloor)?filmAuthority:undefined;
    const colorChanged=this.bloodShare===null||share===null?this.bloodShare!==share:Math.abs(this.bloodShare-share)>.02;
    // Under the hydrostatic law (`fluidBodiesV2`) the ordinary microscope draws each body as its level surface
    // (`liquidLevel.ts`): a level is a uniform, a new cell set a small mask upload, every state, no remesh.
    const coat=!audit?coatFloor:undefined;
    // A body adopted at the law's declaration has no solved level until the first world tick (levelMm null):
    // such a state is drawn from its cells by the legacy bodies, never as a guessed level.
    // A native episode's liquid (viewer/nativeWorld.ts) is always a level record: drawn as levels with or without the
    // wet coat's floor (a pool on dura in a burr hole has no cortical cavity floor).
    const record=(coat||!audit&&!!view.nativeWorldV1)&&levelLiquidEnabled()?fluidBodiesV2(view):null;
    const law2=record&&record.bodies.every(b=>Number.isFinite(b.levelMm))?record:null;
    const transport=view.cutBoundaryTransportV1;
    const contact=law2&&wetContactEnabled(view)&&transport?.schema==='resectionlab.cut-boundary-transport.v1'&&
      transport.sceneId===view.scene.sceneId?hydrostaticContactFrame(view.scene.affine,law2.upRasUnit):undefined;
    const levelChanged=!!law2!==this.levelActive;
    const updateFluid=!sameGrid||colorChanged||this.modeledBlood!==modeledBlood||levelChanged||fluidVisiblyChanged(this.fluidLedger,view.fluid);
    const updateDebris=!sameGrid||!sameFieldEntries(this.debrisLedger,view.debris)||this.debrisAudit!==audit;
    const updateFilm=(!!ground||!!this.filmAuthority)&&
      (updateFluid||binding!==this.filmBinding||ground!==this.filmAuthority);
    // The wet coat is rebuilt with the local fluid (or its floor); a remote change of the ledger's blood
    // share alone does not retint an unchanged local pool.
    // In the ordinary microscope the wet coat replaces the supported film and the free-field volumes
    // of the pool it lines; the teaching audit keeps the stock composition display.
    const updateCoat=coat!==this.coatFloor||(!!coat&&updateFluid)||!!contact!==!!this.wetContactKey;
    // The native consumer replaces the immutable body record on any
    // species, wound, liquid or wall edit. A newly posed floor may still
    // need a new coat, independently of these level uniforms and masks.
    const episode=view.nativeWorldV1?view.episodeDisplay?.episodeId:undefined;
    const fraction=law2?knownBloodFraction(view):null;
    const sameLevel=!!episode&&sameGrid&&this.nativeLevel?.episode===episode&&
      this.nativeLevel.record===law2&&this.nativeLevel.fraction===fraction;
    if(law2&&!sameLevel){
      (this.level??=new LevelLiquid()).update(view,law2,fraction);
      this.work.levelUpdates++;if(this.level.remeshed)this.work.levelRemeshes++;
    }
    this.nativeLevel=episode&&law2?{episode,record:law2,fraction}:undefined;
    const contactKey=contact&&law2?JSON.stringify([law2.upRasUnit,law2.bodies.map(b=>[b.id,b.bloodShare,b.cells]),this.level?.filmCells]):'';
    const contactLedger=contact?view.fluid:undefined;
    const wetInputs=this.nativeWet;
    const reuseWet=!this.wetTextureReference&&!!coat&&!!this.coatFloor&&coat!==this.coatFloor&&sameLevel&&!updateFluid&&
      !!this.wet?.texture&&!!wetInputs&&!this.pool&&!this.liquidInFlight&&!this.liquidQueued&&
      wetInputs.episode===episode&&wetInputs.record===law2&&wetInputs.fraction===fraction&&
      wetInputs.sourceCaseHash===sourceCaseHash&&sameSurgicalGrid(wetInputs.scene,view.scene)&&
      wetInputs.contactKey===contactKey&&this.wetContactKey===contactKey&&sameFieldEntries(wetInputs.fluid,view.fluid)&&
      sameFieldEntries(this.wetContactLedger,contactLedger);
    const updateWet=!reuseWet&&(updateFluid||updateCoat||contactKey!==this.wetContactKey||!sameFieldEntries(this.wetContactLedger,contactLedger));
    this.levelActive=!!law2;
    if(updateCoat){
      // The pool depends on the ledger only: a new wall floor with an unchanged ledger keeps it.
      const keepPool=!!coat&&!!this.pool&&!updateFluid&&!!this.coatFloor&&!law2;
      this.releaseCoat();
      this.coatFloor=coat;this.coatView=view;
      // The pool's free surface goes with the wet coat (ordinary microscope). The drawn pool stays until the
      // bodies of the newest ledger replace it (at most the deferred tier's pending window behind).
      if(!keepPool){
        if(coat&&!law2&&poolInput(view))this.requestPool(view,knownBloodFraction(view));
        else {this.cancelPool();this.dropPool();}
      }
      if(!this.pending)this.refreshCoat(!!contact);
    }
    if(updateFluid||updateDebris||updateFilm||updateCoat||updateWet){
      const grid=new THREE.Matrix4().fromArray(view.scene.affine.flat()).transpose();
      const capacity=Math.abs(grid.determinant());
      if(!Number.isFinite(capacity)||capacity<1e-12){this.clear();return null;}
      // A retained native level already accounts for all free liquid. A
      // changed floor still rebuilds its coat, using the view's raw ledger.
      const fluid=!reuseWet&&(updateFluid||updateCoat)?samples(view.fluid,view.scene.shape):null;
      let newFluid:FieldComponent=null,newDebris:FieldComponent=null,wet:ReturnType<typeof wetTexture>|undefined;
      let newFilm:SupportedField|null=null,newRemainder:FieldComponent=null;
      try{
        // Fluid the wet coat lines (and the pool cells beside it, under its meniscus) is not drawn again
        // as a free-field volume; isolated deposits elsewhere keep the stock display. The liquid bodies (legacy
        // law) and the level surfaces (law 2) draw every wet cell, so with either no cell is free.
        const [,ny,nz]=view.scene.shape,attached=this.coat?.attached;
        const lined=(i:number,j:number,k:number)=>{
          if(!attached)return false;
          for(let a=-1;a<=1;a++)for(let b=-1;b<=1;b++)for(let c=-1;c<=1;c++)if(attached.has(((i+a)*ny+j+b)*nz+k+c))return true;
          return false;
        };
        const allPooled=!!law2||!!coat&&(!!this.pool||!!this.liquidInFlight||!!this.liquidQueued);
        const free=fluid&&!allPooled&&attached?fluid.filter(({cell:[i,j,k]})=>!lined(i,j,k)):allPooled?[]:fluid;
        if(free?.length){newFluid=fieldComponent(view.scene,free,capacity,true,share,modeledBlood,audit?undefined:knownBloodFraction(view),!!coat);}
        if(updateWet){
          const wetCells=fluid??samples(view.fluid,view.scene.shape);
          const films=this.wetFilm(view,law2?this.level:undefined,newFluid?.film,this.pending?undefined:this.pool);
          const shares=new Map<number,number>();
          if(contact&&law2)for(const body of law2.bodies){
            if(!Array.isArray(body.cells))continue;
            const share=body.bloodShare!==null&&Number.isFinite(body.bloodShare)?Math.max(0,Math.min(1,body.bloodShare)):0;
            for(const cell of body.cells)shares.set(cell,share);
          }
          if(wetCells.length||law2)wet=wetTexture(wetCells,(contact&&law2?.cellCapacityMm3)||capacity,view.scene.shape,films,contact?{frame:contact,shares}:undefined);
        }
        // In the ordinary microscope the ledger's bone dust standing in the drilled-out bone cells themselves
        // (one full cell per removed cell) is not drawn as blobs filling the kerf; the teaching audit keeps it.
        if(updateDebris){
          const removed=audit?null:new Set(view.removed??[]),[,ny,nz]=view.scene.shape;
          const dust=samples(view.debris,view.scene.shape).filter(({cell:[i,j,k]})=>!removed?.has((i*ny+j)*nz+k));
          newDebris=fieldComponent(view.scene,dust,capacity,false);
        }
        if(updateFilm&&ground){
          newFilm=this.filmResolver.update(view,ground,capacity);
          if(newFilm){
            const [,ny,nz]=view.scene.shape;
            const remainder=(fluid??samples(view.fluid,view.scene.shape)).filter(({cell:[i,j,k]})=>!newFilm!.attached.has((i*ny+j)*nz+k));
            newRemainder=fieldComponent(view.scene,remainder,capacity,true,null,modeledBlood);
          }
        }
      }catch(error){
        releaseComponent(newFluid);releaseComponent(newDebris);releaseComponent(newRemainder);wet?.texture?.dispose();
        newFilm?.mesh.geometry.dispose();newFilm?.mesh.material.dispose();throw error;
      }
      if(updateFilm){
        this.releaseFilm();
        this.film=newFilm??undefined;this.filmRemainder=newRemainder;
        if(!ground)this.filmResolver.clear();
      }
      if(fluid||updateCoat){
        releaseComponent(this.fluid);this.fluid=newFluid;
        if(newFluid)this.work.fluidBuilds++;
      }
      if(updateWet){
        this.wet?.texture?.dispose();this.wet=wet;
        this.nativeWet=!this.wetTextureReference&&wet?.texture&&episode&&law2&&!this.pool&&!this.liquidInFlight&&!this.liquidQueued?
          {episode,scene:view.scene,sourceCaseHash,record:law2,fraction,fluid:view.fluid,contactKey}:undefined;
        if(wet?.texture)this.work.wetTextureBuilds++;
      }else if(reuseWet)this.work.wetTextureReuses++;
      if(updateDebris){
        releaseComponent(this.debris);this.debris=newDebris;
        if(newDebris)this.work.debrisBuilds++;
      }
      this.assemble(view,updateFilm,grid.invert());
    }else this.work.unchanged++;
    this.scene=view.scene;this.sourceCaseHash=sourceCaseHash;if(updateFluid)this.fluidLedger=view.fluid;this.debrisLedger=view.debris;this.debrisAudit=audit;
    this.bloodShare=share;this.modeledBlood=modeledBlood;this.filmAuthority=ground;this.filmBinding=binding;
    this.wetContactKey=contactKey;this.wetContactLedger=contactLedger;
    if(this.current?.contact)this.current.contactStateId=view.stateId;
    this.summarize(view,share,modeledBlood);
    return this.current;
  }

  /** The field group's children from the current layers. */
  private assemble(view:SurgicalView,updateFilm:boolean,worldToCell?:THREE.Matrix4){
    const level=this.levelActive?this.level:undefined;
    if(this.fluid||this.debris||this.coat||this.pool||level||this.pending){
      const group=this.current?.group??new THREE.Group();
      // Where the liquid bodies draw every wet cell the wet coat is not drawn: it would draw the same liquid
      // again, and its outline follows the floor triangles it copies (saw-teeth at a steep wall).
      const bodies=poolDrawsBodies(this.pool)||!!level?.drawn;
      group.name='effect:retained-field';
      group.clear();
      for(const item of this.fluid?.objects??[])group.add(item);
      for(const item of this.debris?.objects??[])group.add(item);
      if(this.coat&&!bodies)group.add(this.coat.mesh);
      if(this.pool)group.add(this.pool);
      if(level)group.add(level.group);
      if(this.film){
        group.add(this.film.mesh,...(this.filmRemainder?.objects??[]));
        if(updateFilm){
          for(const item of this.fluid?.objects??[])this.stockVisibility.set(item,item.visible);
          this.film.mesh.visible=false;
          for(const item of this.filmRemainder?.objects??[])item.visible=false;
        }
      }
      const toCell=worldToCell??this.current?.worldToCell??new THREE.Matrix4().fromArray(view.scene.affine.flat()).transpose().invert();
      this.current={group,texture:this.wet?.texture??null,worldToCell:toCell,origin:this.wet?.origin??new THREE.Vector3(),
        ...(this.wet?.films?{films:filmLook(view)}:{}),...(this.wet?.contact?{contact:this.wet.contact}:{})};
    }else {this.current?.group.removeFromParent();this.current=null;}
  }
  private summarize(view:SurgicalView,share:number|null,modeledBlood:boolean){
    if(this.current)this.current.group.userData.fieldSummary={stateId:view.stateId,
      ...(view.operativeExposureV1?{fluidOrigin:modeledBlood?'modeled blood only':share===null?'local composition unknown':share>=1?'vascular sources only':share>0?`mixed, ${Math.round(100*share)}% blood overall`:'mixed or unknown'}:{}),fluidCells:this.fluid?.cells??0,
      ...(this.coat?{wetCoatCells:this.coat.attached.size}:{}),...(view.operativeExposureV1?{fluidCaption:fluidCaption(view)}:{}),debrisCells:this.debris?.cells??0,
      fluidMm3:this.fluid?.mm3??0,debrisMm3:this.debris?.mm3??0,wetTextureBytes:this.wet?.bytes??0,joinedFluidCells:this.fluid?.joinedFluidCells??0,
      ...(this.wet?.contact?{wetContactReachMm:WET_CONTACT_REACH_MM}:{}),
      ...(this.levelActive&&this.level?{levelBodies:this.level.stats}:{}),...(this.pending?{liquidPending:true}:{})};
  }
  /** The wall films of this state: law-2 film bodies and inflow cells, isolated drops (ordinary microscope) and the
   * small bodies of the installed legacy pool. */
  private wetFilm(view:SurgicalView,level:LevelLiquid|undefined,isolated:FieldSample[]|undefined,pool:THREE.Group|undefined):WetFilm|undefined{
    const film=new Map<number,number>(),fluid=view.fluid??{},[,ny,nz]=view.scene.shape;
    for(const c of level?.filmCells??[])film.set(c,fluid[String(c)]??0);
    for(const {cell:[i,j,k],amount} of isolated??[])film.set((i*ny+j)*nz+k,amount);
    for(const [c,amount] of (pool?.userData.filmCells as Map<number,number>|undefined)??[])film.set(c,amount);
    const fresh=level?.inflowCells??[];
    if(!fresh.length&&!film.size)return undefined;
    if(knownBloodFraction(view)!==null)return {fresh,film};
    const share=new Map<number,number>();
    for(const body of level?fluidBodiesV2(view)?.bodies??[]:[])for(const c of body.cells)share.set(c,body.bloodShare??0);
    return {fresh,film,share};
  }
  /** Ask the backend for the liquid bodies of this state's ledger; with one request in flight, queue it (replacing
   * any queued one: never a backlog). */
  private requestPool(view:SurgicalView,fraction:number|null){
    if(this.liquidInFlight){if(this.liquidQueued)this.work.poolDropped++;this.liquidQueued={view,fraction};return;}
    const input=poolInput(view)!;
    this.liquid??=(this.options.liquid??liquidBodyBackend)((seq,result)=>this.installPool(seq,result));
    const seq=++this.liquidSeq;
    this.liquidInFlight={seq,view,fraction};this.work.poolRequests++;
    this.liquid.request(seq,input.fluid,input.shape,input.capacity);
  }
  private installPool(seq:number,result:LiquidBodies|null){
    const job=this.liquidInFlight;
    if(!job||job.seq!==seq)return;
    this.liquidInFlight=null;
    const queued=this.liquidQueued;this.liquidQueued=null;
    // A result for a state older than the queued one is dropped; the queued (newest) one is requested now.
    if(queued){this.work.poolDropped++;this.requestPool(queued.view,queued.fraction);return;}
    if(job.cancelled)return;
    this.dropPool();
    this.pool=poolGroup(job.view,job.fraction,result,!!this.coatFloor)??undefined;
    this.work.poolInstalls++;
    // Small bodies of this pool are drawn as films on the wall: the wetting texture carries them.
    if((this.pool?.userData.filmCells as Map<number,number>|undefined)?.size){
      const grid=new THREE.Matrix4().fromArray(job.view.scene.affine.flat()).transpose(),capacity=Math.abs(grid.determinant());
      this.wet?.texture?.dispose();
      this.wet=wetTexture(samples(job.view.fluid,job.view.scene.shape),capacity,job.view.scene.shape,this.wetFilm(job.view,undefined,undefined,this.pool));
      this.nativeWet=undefined;
    }
    this.refreshCoat();
    this.assemble(job.view,false);
    this.summarize(job.view,this.bloodShare,this.modeledBlood);
    (this.options.onAsync??this.onAsync)?.();
  }
  /** The wet coat lines the displayed floor only where no liquid body is drawn: built only then. */
  private refreshCoat(wetContact=!!this.wetContactKey){
    const view=this.coatView,floor=this.coatFloor;
    const want=!!view&&!!floor&&!wetContact&&!poolDrawsBodies(this.pool)&&!(this.levelActive&&this.level?.drawn);
    if(this.coat&&!want)this.releaseCoat();
    if(!want||this.coat)return;
    // fluidCoat rejects every triangle without a positive ledger sample.
    // A dry wall needs no CPU copy of its geometry.
    if(!view?.fluid||!Object.values(view.fluid).some(v=>v>0)){
      this.nativeCoat?.dispose();this.nativeCoat=undefined;
      return;
    }
    const native=view.nativeWorldV1?(this.nativeCoat??=new NativeCoat()):undefined;
    const resolved=resolveFloor(floor,view,native?.floor);
    const grid=new THREE.Matrix4().fromArray(view!.scene.affine.flat()).transpose(),capacity=Math.abs(grid.determinant());
    this.coat=resolved&&Number.isFinite(capacity)&&capacity>1e-12?fluidCoat(view!,resolved,capacity,
      knownBloodFraction(view!),view?.nativeWorldV1?(this.nativeCoatMaterial??=coatMaterial()):undefined,
      native)??undefined:undefined;
    if(this.coat)this.work.coatBuilds++;
  }
  private cancelPool(){if(this.liquidInFlight)this.liquidInFlight.cancelled=true;this.liquidQueued=null;}
  private dropPool(){
    if(this.pool){this.pool.removeFromParent();this.pool.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(o.material as THREE.Material).dispose();}});(this.pool.userData.texture as THREE.Data3DTexture|null)?.dispose();}
    this.pool=undefined;
  }

  get hasSupportedFilm(){return !!this.film;}

  setFilmView(direction:THREE.Vector3,groundVisible:boolean){
    const film=this.film;
    if(!film)return;
    const enabled=groundVisible&&withinFluidIncidence(direction,film.outward);
    if(enabled!==this.filmVisible){
      for(const [item,visible] of this.stockVisibility)item.visible=!enabled&&visible;
      film.mesh.visible=enabled;
      for(const item of this.filmRemainder?.objects??[])item.visible=enabled;
      this.filmVisible=enabled;
    }
    const summary=this.current?.group.userData.fieldSummary;
    if(summary){summary.supportedFilmVisible=enabled;summary.supportedFilmMm3=enabled?film.volumeMm3:0;}
  }

  private releaseCoat(){
    if(this.coat){
      this.coat.mesh.removeFromParent();
      if(this.coat.mesh.material!==this.nativeCoatMaterial){
        this.coat.mesh.geometry.dispose();this.coat.mesh.material.dispose();
      }
    }
    this.coat=undefined;
  }

  private releaseFilm(){
    for(const [item,visible] of this.stockVisibility)item.visible=visible;
    this.stockVisibility.clear();
    if(this.film){
      this.film.mesh.removeFromParent();this.film.mesh.geometry.dispose();this.film.mesh.material.dispose();
      this.film=undefined;
    }
    releaseComponent(this.filmRemainder);this.filmRemainder=null;this.filmVisible=false;
  }

  clear(){
    this.cancelPool();
    this.nativeCoat?.dispose();this.nativeCoat=undefined;
    this.nativeCoatMaterial?.dispose();
    this.releaseFilm();this.releaseCoat();this.nativeCoatMaterial=undefined;this.dropPool();this.coatFloor=undefined;this.coatView=undefined;this.filmResolver.clear();this.filmAuthority=undefined;this.filmBinding='';
    this.level?.dispose();this.level=undefined;this.nativeLevel=undefined;this.levelActive=false;this.wetContactKey='';this.wetContactLedger=undefined;
    releaseComponent(this.fluid);releaseComponent(this.debris);this.wet?.texture?.dispose();this.current?.group.removeFromParent();
    this.fluid=null;this.debris=null;this.wet=undefined;this.nativeWet=undefined;this.current=null;
    this.scene=undefined;this.sourceCaseHash=undefined;this.fluidLedger=undefined;this.debrisLedger=undefined;
    this.bloodShare=null;this.modeledBlood=false;
  }
  dispose(){this.clear();this.liquid?.dispose();this.liquid=undefined;}
}

export class SurgicalWetting {
  private readonly active={value:false};
  private readonly density={value:null as THREE.Data3DTexture|null};
  private readonly worldToCell={value:new THREE.Matrix4()};
  private readonly origin={value:new THREE.Vector3()};
  private readonly films={value:false};
  private readonly up={value:new THREE.Vector3(0,0,1)};
  private readonly filmT={value:new THREE.Vector3(1,1,1)};
  private readonly filmBack={value:new THREE.Vector3()};
  private readonly contact={value:false};
  private readonly contactHeight={value:new THREE.Vector3()};
  private readonly contactExtent={value:0};
  private readonly contactReach={value:new THREE.Vector3()};
  private readonly contactToRas={value:new THREE.Matrix3()};
  private readonly installed=new WeakSet<THREE.MeshStandardMaterial>();

  update(field:Field,enabled:boolean,cutWallReady=true){
    if(field?.texture){
      this.worldToCell.value.copy(field.worldToCell);
      this.origin.value.copy(field.origin);
    }
    this.density.value=field?.texture??null;this.active.value=!!this.density.value&&enabled&&(!field?.contact||cutWallReady);
    this.films.value=!!field?.films&&this.active.value;
    if(field?.films){this.up.value.copy(field.films.up);this.filmT.value.copy(field.films.transmittance);this.filmBack.value.copy(field.films.backscatter);}
    const contact=field?.contact;
    this.contact.value=!!contact&&this.active.value;
    if(contact){
      this.contactHeight.value.copy(contact.height);this.contactExtent.value=contact.extentMm;
      this.contactReach.value.copy(contact.reach);this.contactToRas.value.copy(contact.cellToRas);
    }
  }

  install(material:THREE.MeshStandardMaterial){
    if(this.installed.has(material))return;
    this.installed.add(material);
    const previous=material.onBeforeCompile,key=material.customProgramCacheKey();
    material.onBeforeCompile=(shader,renderer)=>{
      previous.call(material,shader,renderer);
      const cutWall=material.userData.cutWallPosition===true&&material.userData.cavityWallFinish===true;
      Object.assign(shader.uniforms,{uWetVisible:this.active,uWetCell:this.worldToCell,uWetDensity:this.density,uWetOrigin:this.origin,
        uWetFilms:this.films,uWetUp:this.up,uWetFilmT:this.filmT,uWetFilmBack:this.filmBack,uWetContactMode:this.contact,
        uWetContactHeight:this.contactHeight,uWetContactExtent:this.contactExtent,uWetContactReach:this.contactReach,uWetContactToRas:this.contactToRas});
      shader.vertexShader='uniform mat4 uWetCell;varying vec3 vWetCell;\n'+shader.vertexShader.replace(
        '#include <worldpos_vertex>','#include <worldpos_vertex>\nvWetCell=(uWetCell*modelMatrix*vec4(transformed,1.)).xyz;');
      shader.fragmentShader='uniform bool uWetVisible;uniform highp sampler3D uWetDensity;uniform vec3 uWetOrigin;varying vec3 vWetCell;\n'+
        'uniform bool uWetFilms;uniform vec3 uWetUp;uniform vec3 uWetFilmT;uniform vec3 uWetFilmBack;uniform bool uWetContactMode;\n'+
        (cutWall?WET_CONTACT_SHADER:'')+shader.fragmentShader.replace(
        '#include <roughnessmap_fragment>',`#include <roughnessmap_fragment>
        ${cutWall?`if (uWetVisible && uWetContactMode) {
          vec3 contact=wetWallContact(vWetCell);
          roughnessFactor=mix(roughnessFactor,min(roughnessFactor,.16),contact.x);
          diffuseColor.rgb*=1.-.20*contact.x;
          float thickness=2.*min(contact.y,${FIELD_FILM_DEPTH_MM})*contact.z;
          vec3 transmission=exp(-thickness*vec3(${WHOLE_BLOOD_ABSORPTION_PER_MM.map(x=>x+WHOLE_BLOOD_SCATTERING_PER_MM).join(',')}));
          float scattered=1.-exp(-thickness*${WHOLE_BLOOD_SCATTERING_PER_MM});
          diffuseColor.rgb=mix(diffuseColor.rgb,diffuseColor.rgb*transmission+scattered*vec3(${WHOLE_BLOOD_REFLECTANCE.join(',')}),contact.x);
        }`:''}
        if (uWetVisible && !uWetContactMode) {
          vec3 wetSize=vec3(textureSize(uWetDensity,0));
          vec3 uvw=(vWetCell-uWetOrigin+0.5).zyx/wetSize;
          vec4 wet4=texture(uWetDensity,uvw);
          float wet=wet4.r;
          float film=smoothstep(.015,.62,wet);
          roughnessFactor=mix(roughnessFactor,min(roughnessFactor,.16),film);
          diffuseColor.rgb*=1.-.20*film;
          if(uWetFilms){
            // A deposit drawn as a film: the tissue seen through a thin layer of its liquid, glossy. A over B is the
            // liquid's share of the film colour, kept through the filtering at a deposit's edge.
            float dep=smoothstep(.12,.55,wet4.b),share=clamp(wet4.a/max(wet4.b,.001),0.,1.);
            diffuseColor.rgb=mix(diffuseColor.rgb,diffuseColor.rgb*pow(max(uWetFilmT,vec3(1e-6)),vec3(share))+uWetFilmBack*share,dep);
            // Fresh blood at the recorded inflow cells, running down the wall (read up the slope: a point is wet
            // where an inflow cell lies above it), thinning with distance.
            float fresh=0.;
            for(int i=0;i<6;i++){float s=float(i)*.5;vec3 q=(vWetCell+uWetUp*s-uWetOrigin+0.5).zyx/wetSize;
              fresh=max(fresh,texture(uWetDensity,q).g*exp(-s/1.8));}
            fresh=smoothstep(.18,.6,fresh);
            diffuseColor.rgb=mix(diffuseColor.rgb,diffuseColor.rgb*vec3(${FRESH_FILM_TRANSMITTANCE.map(v=>v.toFixed(3)).join(',')})+vec3(${FRESH_FILM_BACKSCATTER.map(v=>v.toFixed(3)).join(',')}),.9*fresh);
            roughnessFactor=mix(roughnessFactor,min(roughnessFactor,.12),max(dep,fresh));
          }
        }`);
    };
    material.customProgramCacheKey=()=>key+'/retained-field-wetting-v3';material.needsUpdate=true;
  }
}

/** Nearest filled point of the cells that touch the posed fragment. A dry texel can never carry colour. */
const WET_CONTACT_SHADER=`uniform vec3 uWetContactHeight;uniform float uWetContactExtent;
  uniform vec3 uWetContactReach;uniform mat3 uWetContactToRas;
  vec3 wetWallContact(vec3 p){
    p-=uWetOrigin;
    ivec3 low=ivec3(floor(p+.5-uWetContactReach)),high=ivec3(floor(p+.5+uWetContactReach));
    ivec3 size=textureSize(uWetDensity,0).zyx;
    vec3 best=vec3(0.);
    for(int x=0;x<2;x++)for(int y=0;y<2;y++)for(int z=0;z<2;z++){
      ivec3 cell=low+ivec3(x,y,z);
      if(any(lessThan(cell,ivec3(0)))||any(greaterThan(cell,min(high,size-1))))continue;
      vec4 fill=texelFetch(uWetDensity,cell.zyx,0);
      if(fill.a==0.)continue;
      vec3 local=p-vec3(cell),nearest=clamp(local,-.5,.5);
      float distanceMm=length(uWetContactToRas*(local-nearest));
      float height=dot(round(fill.rg*255.),vec2(256.,1.))/65535.;
      float depth=(height-dot(nearest,uWetContactHeight)-.5)*uWetContactExtent;
      float coverage=smoothstep(0.,.10,depth)*(1.-smoothstep(0.,${WET_CONTACT_REACH_MM},distanceMm));
      if(coverage>best.x)best=vec3(coverage,fill.a>.9?depth:0.,fill.b);
    }
    return best;
  }\n`;
