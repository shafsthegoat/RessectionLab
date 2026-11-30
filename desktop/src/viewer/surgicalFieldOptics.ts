import * as THREE from 'three';
import {joinedFreeField,type FieldSample} from './freeFieldSurface.ts';
import type {SurgicalView} from '../surgical-types';
import type {Point3} from './coordinates';
import {placeInSourceFrame} from './sceneGeometry.ts';
import {clipSheet,partAttribute} from './sourceSurfaceGeometry.ts';
import {sameSurgicalGrid,sameFieldEntries} from './surgicalDisplayInputs.ts';
import {CAVITY_DEPTH_FALLOFF_MM,CAVITY_FLOOR_BRIGHTNESS,CAVITY_FLOOR_SPECULAR} from './cavityWallFinish.ts';
import {SupportedFluidGeometry,withinFluidIncidence,type FluidFloorSource,type FluidFloorTriangle} from './supportedFluidFilm.ts';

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
  const blood=new THREE.Color('#7e1f1a'),clear=new THREE.Color('#a8bdc1');
  const opaque=share>=.5;
  return {color:clear.lerp(blood,Math.min(1,share*1.6)),opacity:opaque?1:.57+.4*share,opaque};
}
/** Clear fluid (irrigation, CSF): a faint cool white seen through its own sheen. */
export const CLEAR_FLUID='#eef3f2';
/** Absorption (1/mm) of whole blood in the display's red, green and blue: weak in red, strong in green
 * and blue (haemoglobin); illustrative round figures. */
export const WHOLE_BLOOD_ABSORPTION_PER_MM=[.35,26,30] as const;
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
/** Caption for the pooled fluid: its tint and where it comes from. */
export function fluidCaption(view:SurgicalView){
  if(!Object.values(view.fluid??{}).some(v=>v>0))return null;
  const fraction=knownBloodFraction(view);
  return fraction===null?'pool composition unknown · drawn clear':
    `pool tinted as a uniform mixture, ${(100*fraction).toFixed(1)}% blood (fluid ledger)`;
}

/** Each connected pool the engine records (`displayFieldPoolsV1`) as liquid optics over the drawn cavity. The
 * free surface is a level sheet normal to gravity at the pool's recorded height, over the pool's top layer of
 * wet cells (in-plane footprint low-passed, cut along its smooth contour, where it meets the wall). Two layers
 * share the sheet:
 * - transmission (`field:pool-absorption`, multiplied over the wall and floor drawn under it): Beer-Lambert
 *   attenuation of the ledger's blood share over the local liquid thickness, down and back up. The thickness
 *   under each point is the liquid volume the engine records in the cells of that column divided by the
 *   column's area, so a shallow margin leaves the wall visible through a pink film and a deep part goes
 *   dark; it falls to zero at the contact line;
 * - surface (`field:pool-surface`, screen-blended): the liquid's own reflection of the microscope lamp (water,
 *   F0 0.02) from a lamp `POOL_LAMP_OFF_AXIS_DEG` off the viewing axis: the lamp's image, a Gaussian spot in the
 *   half-vector angle whose width is the lamp's angular radius and the liquid's slope spread (`POOL_ROUGHNESS`),
 *   tone-mapped to a bounded peak (`POOL_HIGHLIGHT_PEAK`, the camera's highlight compression), so a pool facing
 *   the scope shows a small soft lamp reflection, not a blown-out disc or a veil; a meniscus
 *   where the liquid climbs the wall at the contact line, and the light the blood cells scatter back out of the
 *   turbid mixture.
 * With an unknown share the liquid is drawn clear (no attenuation, no scatter): only the surface remains.
 * A pool of a single cell is left to the free deposit display. Each pool is drawn over its own connected cells,
 * found from its recorded top cell, so its sheet never reaches over a neighbouring pool (all wet cells at its
 * level when the component cannot be reproduced; a small pool, under `POOL_COMPONENT_CELLS`, is then not
 * drawn), and a small pool's drawn liquid integrates to the recorded volume of its cells. */
export const POOL_SURFACE_MIN_CELLS=2,POOL_COMPONENT_CELLS=20;
/** Reduced scattering coefficient of whole blood (1/mm) in the display's red, green and blue; illustrative
 * round figures with the absorption above (red cells scatter strongly and nearly evenly). */
export const WHOLE_BLOOD_SCATTERING_PER_MM=1.5;
/** Diffuse reflectance of an optically thick layer of whole blood (display red, green, blue). */
export const WHOLE_BLOOD_REFLECTANCE=[.3,.015,.015] as const;
/** Free-surface roughness (GGX, perceptual) of a liquid in an open field (capillary ripples from irrigation,
 * suction and pulsation; assumed research parameter), the lamp's radius (mm: the illumination aperture of the
 * objective, assumed) and the meniscus height (mm) at the contact line. */
export const POOL_ROUGHNESS=.05,POOL_LAMP_RADIUS_MM=1.5,POOL_MENISCUS_MM=.35;
/** Angle (degrees) between the microscope's illumination and observation axes: a stereo operating microscope
 * lights through the objective a few degrees off each observation path (assumed research optical parameter).
 * The pool's lamp reflection uses it; the scene lamp is unchanged. */
export const POOL_LAMP_OFF_AXIS_DEG=4;
/** Bounded peak (linear radiance, before tone mapping, at a lamp irradiance of 2.1) of the lamp's image in the
 * pool: the camera's highlight compression, so the reflection never clips to white over the field. */
export const POOL_HIGHLIGHT_PEAK=.45;
/** Radiance (linear) of what a pool surface mirrors besides the lamp: the dim corridor walls and the
 * microscope housing (assumed). Weighted by Fresnel, so it shows only toward grazing views. */
export const POOL_SURROUND_RADIANCE=.12;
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
/** Lamp direction for the pool (unit, toward the lamp): the viewing axis turned `POOL_LAMP_OFF_AXIS_DEG` toward
 * the side the scene lamp is offset to (the camera's right). */
export function poolLampDirection(cameraPosition:THREE.Vector3,target:THREE.Vector3,cameraUp:THREE.Vector3,out=new THREE.Vector3()){
  const axis=cameraPosition.clone().sub(target).normalize(),right=new THREE.Vector3().crossVectors(cameraUp,axis);
  if(right.lengthSq()<1e-12)right.set(1,0,0).cross(axis);
  right.normalize();
  const t=THREE.MathUtils.degToRad(POOL_LAMP_OFF_AXIS_DEG);
  return out.copy(axis).multiplyScalar(Math.cos(t)).addScaledVector(right,Math.sin(t)).normalize();
}
/** Transmittance of liquid `thicknessMm` thick holding a blood fraction, down and back up (linear RGB). */
export function poolTransmittance(fraction:number|null,thicknessMm:number){
  if(fraction===null)return [1,1,1];
  const f=Math.max(0,Math.min(1,fraction)),d=2*Math.max(0,thicknessMm);
  return WHOLE_BLOOD_ABSORPTION_PER_MM.map(mu=>Math.exp(-(mu+WHOLE_BLOOD_SCATTERING_PER_MM)*f*d));
}
type Mat16=[number,number,number,number,number,number,number,number,number,number,number,number,number,number,number,number];
export function poolSurface(view:SurgicalView,fraction:number|null){
  const pools=view.displayFieldPoolsV1,fluid=view.fluid;
  if(!pools?.pools?.length||!fluid||!Array.isArray(pools.gravityRasUnit))return null;
  const up=new THREE.Vector3(...pools.gravityRasUnit).negate().normalize();
  const reference=Math.abs(up.z)>.9?new THREE.Vector3(1,0,0):new THREE.Vector3(0,0,1);
  const e1=reference.clone().cross(up).normalize(),e2=up.clone().cross(e1);
  const [,ny,nz]=view.scene.shape,A=view.scene.affine;
  const spacing=Math.cbrt(Math.abs(new THREE.Matrix3().set(A[0][0],A[0][1],A[0][2],A[1][0],A[1][1],A[1][2],A[2][0],A[2][1],A[2][2]).determinant()))||1;
  const ras=(cell:number)=>{const x=Math.floor(cell/(ny*nz)),y=Math.floor(cell/nz)%ny,z=cell%nz;
    return new THREE.Vector3(A[0][0]*x+A[0][1]*y+A[0][2]*z+A[0][3],A[1][0]*x+A[1][1]*y+A[1][2]*z+A[1][3],A[2][0]*x+A[2][1]*y+A[2][2]*z+A[2][3]);};
  const cells=Object.entries(fluid).filter(([,v])=>v>0).map(([k,amount])=>{const p=ras(Number(k));return {id:Number(k),u:p.dot(e1),v:p.dot(e2),h:p.dot(up),amount};});
  const covered=new Set<number>();
  const positions:number[]=[],indices:number[]=[],thickness:number[]=[],edges:number[]=[];
  const step=.5,sigma=.6,half=.5*spacing;
  const byId=new Map(cells.map(c=>[c.id,c])),inverse=new THREE.Matrix4().set(...A.flat() as Mat16).invert();
  // The connected wet cells of a pool from its recorded top cell (the engine's pools are face-connected
  // components; all 26 neighbours when that does not reproduce the recorded count).
  const component=(pool:{cells:number;topCellRasMm?:number[]})=>{
    if(!Array.isArray(pool.topCellRasMm))return null;
    const q=new THREE.Vector3(...pool.topCellRasMm as [number,number,number]).applyMatrix4(inverse);
    const [nx]=view.scene.shape,start=(Math.round(q.x)*ny+Math.round(q.y))*nz+Math.round(q.z);
    if(!byId.has(start))return null;
    for(const reach of [1,3]){
      const seen=new Set([start]),queue=[start];
      while(queue.length){const id=queue.pop()!,x=Math.floor(id/(ny*nz)),y=Math.floor(id/nz)%ny,z=id%nz;
        for(let a=-1;a<=1;a++)for(let b=-1;b<=1;b++)for(let c=-1;c<=1;c++){
          if(Math.abs(a)+Math.abs(b)+Math.abs(c)>reach||!(a||b||c))continue;
          const X=x+a,Y=y+b,Z=z+c;if(X<0||Y<0||Z<0||X>=nx||Y>=ny||Z>=nz)continue;
          const n=(X*ny+Y)*nz+Z;if(!seen.has(n)&&byId.has(n)){seen.add(n);queue.push(n);}}}
      if(seen.size===pool.cells)return seen;
    }
    return null;
  };
  for(const pool of pools.pools){
    if(!(pool.cells>=POOL_SURFACE_MIN_CELLS)||!Number.isFinite(pool.freeSurfaceHeightMm))continue;
    const h=pool.freeSurfaceHeightMm;
    const own=component(pool),small=pool.cells<POOL_COMPONENT_CELLS;
    if(small&&!own)continue;
    const mine=own?[...own].map(id=>byId.get(id)!):cells;
    // The pool's top layer: wet cells within a cell and a half under its free surface.
    const top=mine.filter(c=>{const d=h-c.h;return d>-.6&&d<1.6;});
    if(top.length<(small?1:3))continue;
    let u0=Infinity,u1=-Infinity,v0=Infinity,v1=-Infinity;
    for(const {u,v} of top){u0=Math.min(u0,u);u1=Math.max(u1,u);v0=Math.min(v0,v);v1=Math.max(v1,v);}
    u0-=3;v0-=3;u1+=3;v1+=3;
    const su=Math.ceil((u1-u0)/step)+1,sv=Math.ceil((v1-v0)/step)+1,mask=new Float32Array(su*sv),volume=new Float32Array(su*sv);
    const footprint=(u:number,v:number,visit:(k:number,n:number)=>void)=>{
      const i0=Math.max(0,Math.floor((u-half-u0)/step)),i1=Math.min(su-1,Math.ceil((u+half-u0)/step));
      const j0=Math.max(0,Math.floor((v-half-v0)/step)),j1=Math.min(sv-1,Math.ceil((v+half-v0)/step));
      const hit:number[]=[];
      for(let i=i0;i<=i1;i++)for(let j=j0;j<=j1;j++)if(Math.abs(u0+i*step-u)<=half+1e-6&&Math.abs(v0+j*step-v)<=half+1e-6)hit.push(i*sv+j);
      for(const k of hit)visit(k,hit.length);
    };
    for(const {u,v} of top)footprint(u,v,k=>{mask[k]=1;});
    // Liquid thickness under each point: the recorded liquid volume of the column under the free surface
    // (cells below it, down to 12 mm) spread over the column's area.
    for(const c of mine){const below=h-c.h;if(below>-.6&&below<12)footprint(c.u,c.v,(k,n)=>{volume[k]+=c.amount/(n*step*step);});}
    for(let k=0;k<volume.length;k++)if(!(mask[k]>0))volume[k]=0;
    blurPlane(mask,su,sv,sigma/step);blurPlane(volume,su,sv,sigma/step);
    // Wet cells of the column under the drawn sheet are the pool's: the sheet and its thickness draw them.
    let target=0;
    for(const c of mine){const below=h-c.h,i=Math.round((c.u-u0)/step),j=Math.round((c.v-v0)/step);
      if(below>-.6&&below<12&&i>=0&&j>=0&&i<su&&j<sv&&mask[i*sv+j]>=.4&&!covered.has(c.id)){covered.add(c.id);target+=c.amount;}}
    // A level grid over the box, cut along the mask's 0.4 line (marching triangles: smooth outline).
    const base=positions.length/3,grid=new Float32Array(su*sv*3),value=new Float32Array(su*sv),tris:number[]=[];
    for(let i=0;i<su;i++)for(let j=0;j<sv;j++){
      const p=up.clone().multiplyScalar(h).addScaledVector(e1,u0+i*step).addScaledVector(e2,v0+j*step);
      grid.set([p.x,p.y,p.z],3*(i*sv+j));value[i*sv+j]=mask[i*sv+j]-.4;
    }
    for(let i=0;i+1<su;i++)for(let j=0;j+1<sv;j++){const a=i*sv+j,b=a+sv,c=a+1,d=b+1;tris.push(a,b,c,c,b,d);}
    const normals=new Float32Array(grid.length);for(let k=0;k<normals.length;k+=3)normals.set([up.x,up.y,up.z],k);
    const part=clipSheet(grid,normals,tris,value);
    const partVolume=partAttribute(part,volume),partEdge=partAttribute(part,mask);
    for(let k=0;k<part.positions.length;k++)positions.push(part.positions[k]);
    for(let k=0;k<part.indices.length;k++)indices.push(base+part.indices[k]);
    // The film thins to nothing at the contact line (mask 0.4) over about a cell.
    const first=thickness.length;
    for(let k=0;k<partVolume.length;k++){const e=Math.min(1,Math.max(0,(partEdge[k]-.4)/.45));thickness.push(partVolume[k]*e);edges.push(1-e);}
    // A small pool's drawn liquid holds the recorded volume of its cells (the low-pass and the taper to the
    // contact line otherwise lose much of it); a larger pool keeps each column's recorded depth inside.
    let drawn=0;
    for(let t=0;t<part.indices.length;t+=3){
      const [a,b,c]=[part.indices[t],part.indices[t+1],part.indices[t+2]],P=part.positions;
      const ab=new THREE.Vector3(P[3*b]-P[3*a],P[3*b+1]-P[3*a+1],P[3*b+2]-P[3*a+2]),ac=new THREE.Vector3(P[3*c]-P[3*a],P[3*c+1]-P[3*a+1],P[3*c+2]-P[3*a+2]);
      drawn+=ab.cross(ac).length()/2*(thickness[first+a]+thickness[first+b]+thickness[first+c])/3;
    }
    if(small&&drawn>0&&target>0){const scale=target/drawn;for(let k=first;k<thickness.length;k++)thickness[k]*=scale;}
  }
  if(!indices.length)return null;
  // To the source frame (the field's meshes are placed in it): RAS -> voxel.
  const voxel=new Float32Array(positions.length),q=new THREE.Vector3();
  for(let k=0;k<positions.length;k+=3){q.set(positions[k],positions[k+1],positions[k+2]).applyMatrix4(inverse);voxel.set([q.x,q.y,q.z],k);}
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.BufferAttribute(voxel,3));geometry.setIndex(indices);
  geometry.setAttribute('poolThickness',new THREE.BufferAttribute(new Float32Array(thickness),1));
  geometry.setAttribute('poolEdge',new THREE.BufferAttribute(new Float32Array(edges),1));
  // Transmission, multiplied over the framebuffer (display-encoded, hence the 1/2.2 power).
  const transmit=new Float32Array(thickness.length*3);
  thickness.forEach((d,k)=>transmit.set(poolTransmittance(fraction,d).map(t=>Math.pow(t,1/2.2)),3*k));
  geometry.setAttribute('color',new THREE.BufferAttribute(transmit,3));
  const absorption=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({vertexColors:true,transparent:true,depthWrite:false,
    blending:THREE.MultiplyBlending,premultipliedAlpha:true,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,toneMapped:false}));
  absorption.name='field:pool-absorption';absorption.raycast=()=>{};absorption.renderOrder=3;absorption.visible=fraction!==null;
  const surface=new THREE.Mesh(geometry,poolSurfaceMaterial(up,fraction));
  surface.name='field:pool-surface';surface.raycast=()=>{};surface.renderOrder=4;
  // The lamp: the operative light the renderer keeps at the microscope (a direct child of the scene).
  const eye=new THREE.Vector3();
  let wall:THREE.Object3D|undefined;
  surface.onBeforeRender=(_renderer,scene,camera)=>{
    const uniforms=(surface.material as THREE.ShaderMaterial).uniforms;
    // The cavity mouth of the drawn wall: the pool's light falls off with depth by the wall's own law.
    if(!wall?.parent)wall=scene.getObjectByName('source-cavity-wall');
    const mouth=wall?.userData.cavityMouth as {outwardVoxel:number[];top:number;spacing:number}|undefined;
    if(mouth){uniforms.uMouthOutward.value.fromArray(mouth.outwardVoxel);uniforms.uMouthTop.value=mouth.top;uniforms.uSpacing.value=mouth.spacing;}
    else uniforms.uSpacing.value=0;
    const lamp=scene.children.find(o=>o instanceof THREE.DirectionalLight&&o.name==='operative:lamp') as THREE.DirectionalLight|undefined;
    if(lamp){
      camera.getWorldPosition(eye);
      poolLampDirection(eye,lamp.target.position,camera.up,uniforms.uLampDir.value);
      uniforms.uLampIrradiance.value.copy(lamp.color).multiplyScalar(lamp.intensity);
    }else uniforms.uLampIrradiance.value.setScalar(0);
  };
  const group=new THREE.Group();group.name='field:pool';group.add(absorption,surface);group.userData.covered=covered;
  placeInSourceFrame(absorption,view.scene.affine);placeInSourceFrame(surface,view.scene.affine);
  return group;
}
function poolSurfaceMaterial(up:THREE.Vector3,fraction:number|null){
  const f=fraction===null?0:Math.max(0,Math.min(1,fraction));
  return new THREE.ShaderMaterial({
    uniforms:{uUp:{value:up.clone()},uLampDir:{value:new THREE.Vector3(0,0,1)},uLampIrradiance:{value:new THREE.Color(0,0,0)},
      uLampRadius:{value:POOL_LAMP_RADIUS_MM},uRoughness:{value:POOL_ROUGHNESS},uMeniscus:{value:POOL_MENISCUS_MM},uPeak:{value:POOL_HIGHLIGHT_PEAK},
      uSurround:{value:POOL_SURROUND_RADIANCE},uMouthOutward:{value:new THREE.Vector3()},uMouthTop:{value:0},uSpacing:{value:0},
      uScatter:{value:new THREE.Vector3(...WHOLE_BLOOD_REFLECTANCE)},uTurbidity:{value:f*WHOLE_BLOOD_SCATTERING_PER_MM}},
    // Screen blending (a + b - ab): light added over the transmitted field never pushes it past white.
    transparent:true,depthWrite:false,blending:THREE.CustomBlending,blendEquation:THREE.AddEquation,
    blendSrc:THREE.OneFactor,blendDst:THREE.OneMinusSrcColorFactor,side:THREE.DoubleSide,clipping:true,
    polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2,
    vertexShader:`attribute float poolThickness;attribute float poolEdge;uniform vec3 uMouthOutward;uniform float uMouthTop;uniform float uSpacing;
      varying vec3 vWorld;varying float vThickness;varying float vEdge;varying float vDepth;
      #include <clipping_planes_pars_vertex>
      void main(){
        vec4 world=modelMatrix*vec4(position,1.);vWorld=world.xyz;vThickness=poolThickness;vEdge=poolEdge;
        // Depth below the cavity mouth (mm; the position is in voxels, like the wall's).
        vDepth=uSpacing>0.?(uMouthTop-dot(position,uMouthOutward))*uSpacing:0.;
        vec4 mvPosition=viewMatrix*world;gl_Position=projectionMatrix*mvPosition;
        #include <clipping_planes_vertex>
      }`,
    fragmentShader:`uniform vec3 uUp;uniform vec3 uLampDir;uniform vec3 uLampIrradiance;uniform float uLampRadius;
      uniform float uRoughness;uniform float uMeniscus;uniform float uPeak;uniform vec3 uScatter;uniform float uTurbidity;uniform float uSurround;
      varying vec3 vWorld;varying float vThickness;varying float vEdge;varying float vDepth;
      #include <clipping_planes_pars_fragment>
      void main(){
        #include <clipping_planes_fragment>
        vec3 v=normalize(cameraPosition-vWorld),n=normalize(uUp);
        if(dot(n,v)<0.)n=-n;
        // Meniscus: the liquid climbs the wall over the last cell before the contact line (a height field
        // whose gradient tilts the normal; surface-gradient bump mapping).
        float H=uMeniscus*vEdge*vEdge;
        vec3 dx=dFdx(vWorld),dy=dFdy(vWorld),r1=cross(dy,n),r2=cross(n,dx);
        float det=dot(dx,r1);
        if(abs(det)>1e-12)n=normalize(abs(det)*n-sign(det)*(dFdx(H)*r1+dFdy(H)*r2));
        float dist=max(length(cameraPosition-vWorld),1.);
        vec3 l=normalize(uLampDir),h=normalize(l+v);
        float ndl=max(dot(n,l),0.),ndv=max(dot(n,v),1e-3),ndh=max(dot(n,h),0.),vdh=max(dot(v,h),0.);
        // The lamp's image (poolLampHighlight): a Gaussian spot in the half-vector angle, its width the lamp's
        // angular radius and the liquid's slope spread, tone-mapped to a bounded peak.
        float a=uRoughness*uRoughness,al=uLampRadius/(2.*dist),a2=a*a+al*al;
        float t=acos(clamp(ndh,-1.,1.)),F=.02+.98*pow(1.-vdh,5.);
        vec3 specular=uPeak*uLampIrradiance/2.1*min(1.,F/.02)*exp(-t*t/a2);
        // The wall's depth law (cavityWallFinish): down the corridor the rim shadows the liquid and the lamp
        // falls off like the wall beside it, so a deep pool is darker, not a uniform lit red.
        float fall=smoothstep(.3,${CAVITY_DEPTH_FALLOFF_MM.toFixed(1)},vDepth);
        float shade=mix(1.,${CAVITY_FLOOR_BRIGHTNESS.toFixed(2)},fall),specShade=mix(1.,${CAVITY_FLOOR_SPECULAR.toFixed(2)},fall);
        // Light the red cells scatter back out of the mixture before reaching the wall (thin film: none).
        vec3 body=shade*uLampIrradiance*ndl*uScatter*(1.-exp(-2.*uTurbidity*vThickness))*(1.-F)/3.14159265;
        // The surface mirrors the dim corridor too (Fresnel: a faint sheen toward grazing views only).
        float Fv=.02+.98*pow(1.-ndv,5.);
        vec3 surround=vec3(shade*uSurround*Fv);
        gl_FragColor=vec4(specShade*specular+body+surround,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`});
}
function blurPlane(values:Float32Array,su:number,sv:number,sigma:number){
  const radius=Math.max(1,Math.ceil(3*sigma)),kernel:number[]=[];let total=0;
  for(let k=-radius;k<=radius;k++){const w=Math.exp(-k*k/(2*sigma*sigma));kernel.push(w);total+=w;}
  const line=new Float32Array(Math.max(su,sv));
  for(let i=0;i<su;i++){for(let j=0;j<sv;j++)line[j]=values[i*sv+j];
    for(let j=0;j<sv;j++){let a=0;for(let k=-radius;k<=radius;k++){const m=j+k;if(m>=0&&m<sv)a+=kernel[k+radius]*line[m];}values[i*sv+j]=a/total;}}
  for(let j=0;j<sv;j++){for(let i=0;i<su;i++)line[i]=values[i*sv+j];
    for(let i=0;i<su;i++){let a=0;for(let k=-radius;k<=radius;k++){const m=i+k;if(m>=0&&m<su)a+=kernel[k+radius]*line[m];}values[i*sv+j]=a/total;}}
}

/** A thin film of pooled fluid coating the displayed cavity floor and wall where the engine holds
 * fluid: each floor triangle whose cavity-side cell is wet is copied 0.12 cell into the cavity, with an
 * opacity and darkening growing with that cell's fill and a Beer-Lambert tint of the known blood
 * fraction (clear when unknown). No volume, no flat faces: a wet meniscus on the tissue. */
/** Normal ripple of the wet coat: enough to break a flat facet's highlight, not the wall's own shading (a
 * stronger ripple drew worm-shaped glints over the cavity). */
export const WET_COAT_RIPPLE=.08;
export function fluidCoat(view:SurgicalView,floor:FluidFloorSource,capacity:number,fraction:number|null){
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
  const rows:{tri:FluidFloorTriangle;n:number[];len:number;fill:number}[]=[],attached=new Set<number>();
  for(const triangle of floor.triangles){
    const c=[0,1,2].map(a=>(triangle[0][a]+triangle[1][a]+triangle[2][a])/3);
    const n=[0,1,2].map(a=>(triangle[0][6+a]+triangle[1][6+a]+triangle[2][6+a])/3),len=Math.hypot(...n)||1;
    // The owner normal points into tissue: the wet cell lies on the other side.
    let best=0,cell=-1;
    for(const reach of [.6,1.2]){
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
    const k=keyOf(v),e=shared.get(k)??[0,0];e[0]+=fill;e[1]++;shared.set(k,e);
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
function fieldComponent(scene:SurgicalView['scene'],entries:FieldSample[],capacity:number,liquid:boolean,
                        share:number|null=null,modeledBlood=false,fraction?:number|null) {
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
  const matrix=new THREE.Matrix4();
  entries.forEach(({cell,amount},index)=>{
    const inPool=joined?.joined.has((cell[0]*ny+cell[1])*nz+cell[2]);
    const diameter=inPool?0:Math.cbrt(Math.min(1,amount/capacity));
    matrix.makeScale(diameter,diameter,diameter).setPosition(...cell);
    mesh.setMatrixAt(index,matrix);
  });
  mesh.visible=!liquid||joined?.joined.size!==entries.length;
  mesh.instanceMatrix.needsUpdate=true;
  objects.push(mesh);
  return {objects,cells:entries.length,mm3:entries.reduce((sum,item)=>sum+item.amount,0),joinedFluidCells:joined?.joined.size??0};
}

function wetTexture(fluid:FieldSample[],capacity:number) {
  const lower:Point3=[Infinity,Infinity,Infinity],upper:Point3=[-Infinity,-Infinity,-Infinity];
  for(const {cell} of fluid)for(let axis=0;axis<3;axis++){
    lower[axis]=Math.min(lower[axis],cell[axis]);upper[axis]=Math.max(upper[axis],cell[axis]);
  }
  const size=upper.map((v,i)=>v-lower[i]+3) as Point3; // one dry texel border
  const bytes=size[0]*size[1]*size[2];
  let texture:THREE.Data3DTexture|null=null;
  if(fluid.length&&size.every(n=>n<=256)&&bytes<=4*1024*1024){
    const data=new Uint8Array(bytes);
    for(const {cell,amount} of fluid){
      const [x,y,z]=cell.map((n,a)=>n-lower[a]+1);
      data[(x*size[1]+y)*size[2]+z]=Math.round(255*Math.min(1,amount/capacity));
    }
    texture=new THREE.Data3DTexture(data,size[2],size[1],size[0]);
    texture.format=THREE.RedFormat;texture.unpackAlignment=1;
    texture.minFilter=texture.magFilter=THREE.LinearFilter;texture.needsUpdate=true;
  }
  return {texture,bytes:texture?bytes:0,origin:texture?new THREE.Vector3(...lower).subScalar(1):new THREE.Vector3()};
}

type FieldComponent=ReturnType<typeof fieldComponent>;
type Field={group:THREE.Group;texture:THREE.Data3DTexture|null;worldToCell:THREE.Matrix4;origin:THREE.Vector3}|null;
type SupportedField=NonNullable<ReturnType<SupportedFluidGeometry['update']>>;
function releaseComponent(component:FieldComponent){
  for(const mesh of component?.objects??[]){
    mesh.removeFromParent();mesh.geometry.dispose();mesh.material.dispose();
    if(mesh instanceof THREE.InstancedMesh)mesh.dispose();
  }
}

/** One current component per ledger on the installed source grid. Ownership
 * stays here across effect-marker replacement and temporarily hidden previews. */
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
  private coat?:{mesh:THREE.Mesh<THREE.BufferGeometry,THREE.MeshPhysicalMaterial>;attached:Set<number>};
  private pool?:THREE.Group;
  private coatFloor?:FluidFloorSource;
  private filmAuthority?:FluidFloorSource;
  private filmBinding='';
  private filmVisible=false;
  private stockVisibility=new Map<THREE.Object3D,boolean>();
  private debrisAudit?:boolean;
  private wet?:ReturnType<typeof wetTexture>;
  private current:Field=null;
  readonly work={fluidBuilds:0,debrisBuilds:0,wetTextureBuilds:0,unchanged:0};
  get retained(){return this.current;}

  update(view:SurgicalView,sourceCaseHash?:string,audit=false,filmAuthority?:FluidFloorSource,coatFloor?:FluidFloorSource):Field {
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
    const updateFluid=!sameGrid||colorChanged||this.modeledBlood!==modeledBlood||!sameFieldEntries(this.fluidLedger,view.fluid);
    const updateDebris=!sameGrid||!sameFieldEntries(this.debrisLedger,view.debris)||this.debrisAudit!==audit;
    const updateFilm=(!!ground||!!this.filmAuthority)&&
      (updateFluid||binding!==this.filmBinding||ground!==this.filmAuthority);
    // The wet coat is rebuilt with the local fluid (or its floor); a remote change of the ledger's blood
    // share alone does not retint an unchanged local pool.
    // In the ordinary microscope the wet coat replaces the supported film and the free-field volumes
    // of the pool it lines; the teaching audit keeps the stock composition display.
    const coat=!audit?coatFloor:undefined;
    const updateCoat=coat!==this.coatFloor||(!!coat&&updateFluid);
    if(updateCoat){
      this.releaseCoat();
      const grid=new THREE.Matrix4().fromArray(view.scene.affine.flat()).transpose();
      const capacity=Math.abs(grid.determinant());
      this.coat=coat&&Number.isFinite(capacity)&&capacity>1e-12?fluidCoat(view,coat,capacity,knownBloodFraction(view))??undefined:undefined;
      // The pool's free surface goes with the wet coat (ordinary microscope).
      this.pool=coat?poolSurface(view,knownBloodFraction(view))??undefined:undefined;
      this.coatFloor=coat;
    }
    if(updateFluid||updateDebris||updateFilm||updateCoat){
      const grid=new THREE.Matrix4().fromArray(view.scene.affine.flat()).transpose();
      const capacity=Math.abs(grid.determinant());
      if(!Number.isFinite(capacity)||capacity<1e-12){this.clear();return null;}
      const fluid=updateFluid||updateCoat?samples(view.fluid,view.scene.shape):null;
      let newFluid:FieldComponent=null,newDebris:FieldComponent=null,wet:ReturnType<typeof wetTexture>|undefined;
      let newFilm:SupportedField|null=null,newRemainder:FieldComponent=null;
      try{
        // Fluid the wet coat already draws is not drawn again as a free-field volume.
        // Fluid the wet coat lines (and the pool cells beside it, under its meniscus) is not drawn again
        // as a free-field volume; isolated deposits elsewhere keep the stock display.
        const [,ny,nz]=view.scene.shape,attached=this.coat?.attached;
        const lined=(i:number,j:number,k:number)=>{
          if(!attached)return false;
          for(let a=-1;a<=1;a++)for(let b=-1;b<=1;b++)for(let c=-1;c<=1;c++)if(attached.has(((i+a)*ny+j+b)*nz+k+c))return true;
          return false;
        };
        const pooled=this.pool?.userData.covered as Set<number>|undefined;
        const free=fluid&&(attached||pooled)?fluid.filter(({cell:[i,j,k]})=>!lined(i,j,k)&&!pooled?.has((i*ny+j)*nz+k)):fluid;
        if(free?.length){newFluid=fieldComponent(view.scene,free,capacity,true,share,modeledBlood,audit?undefined:knownBloodFraction(view));}
        if(fluid?.length)wet=wetTexture(fluid,capacity);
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
        releaseComponent(this.fluid);this.wet?.texture?.dispose();
        this.fluid=newFluid;this.wet=wet;
        if(newFluid)this.work.fluidBuilds++;
        if(wet?.texture)this.work.wetTextureBuilds++;
      }
      if(updateDebris){
        releaseComponent(this.debris);this.debris=newDebris;
        if(newDebris)this.work.debrisBuilds++;
      }
      if(this.fluid||this.debris||this.coat||this.pool){
        const group=this.current?.group??new THREE.Group();
        group.name='effect:retained-field';group.clear().add(...(this.fluid?.objects??[]),...(this.debris?.objects??[]),...(this.coat?[this.coat.mesh]:[]),...(this.pool?[this.pool]:[]));
        if(this.film){
          group.add(this.film.mesh,...(this.filmRemainder?.objects??[]));
          if(updateFilm){
            for(const item of this.fluid?.objects??[])this.stockVisibility.set(item,item.visible);
            this.film.mesh.visible=false;
            for(const item of this.filmRemainder?.objects??[])item.visible=false;
          }
        }
        this.current={group,texture:this.wet?.texture??null,worldToCell:grid.invert(),origin:this.wet?.origin??new THREE.Vector3()};
      }else {this.current?.group.removeFromParent();this.current=null;}
    }else this.work.unchanged++;
    this.scene=view.scene;this.sourceCaseHash=sourceCaseHash;this.fluidLedger=view.fluid;this.debrisLedger=view.debris;this.debrisAudit=audit;
    this.bloodShare=share;this.modeledBlood=modeledBlood;this.filmAuthority=ground;this.filmBinding=binding;
    if(this.current)this.current.group.userData.fieldSummary={stateId:view.stateId,
      ...(view.operativeExposureV1?{fluidOrigin:modeledBlood?'modeled blood only':share===null?'local composition unknown':share>=1?'vascular sources only':share>0?`mixed, ${Math.round(100*share)}% blood overall`:'mixed or unknown'}:{}),fluidCells:this.fluid?.cells??0,
      ...(this.coat?{wetCoatCells:this.coat.attached.size}:{}),...(view.operativeExposureV1?{fluidCaption:fluidCaption(view)}:{}),debrisCells:this.debris?.cells??0,
      fluidMm3:this.fluid?.mm3??0,debrisMm3:this.debris?.mm3??0,wetTextureBytes:this.wet?.bytes??0,joinedFluidCells:this.fluid?.joinedFluidCells??0};
    return this.current;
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
    if(this.coat){this.coat.mesh.removeFromParent();this.coat.mesh.geometry.dispose();this.coat.mesh.material.dispose();}
    if(this.pool){this.pool.removeFromParent();this.pool.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(o.material as THREE.Material).dispose();}});}
    this.coat=undefined;this.pool=undefined;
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
    this.releaseFilm();this.releaseCoat();this.coatFloor=undefined;this.filmResolver.clear();this.filmAuthority=undefined;this.filmBinding='';
    releaseComponent(this.fluid);releaseComponent(this.debris);this.wet?.texture?.dispose();this.current?.group.removeFromParent();
    this.fluid=null;this.debris=null;this.wet=undefined;this.current=null;
    this.scene=undefined;this.sourceCaseHash=undefined;this.fluidLedger=undefined;this.debrisLedger=undefined;
    this.bloodShare=null;this.modeledBlood=false;
  }
}

export class SurgicalWetting {
  private readonly active={value:false};
  private readonly density={value:null as THREE.Data3DTexture|null};
  private readonly worldToCell={value:new THREE.Matrix4()};
  private readonly origin={value:new THREE.Vector3()};
  private readonly installed=new WeakSet<THREE.MeshStandardMaterial>();

  update(field:Field,enabled:boolean){
    if(field?.texture){
      this.worldToCell.value.copy(field.worldToCell);
      this.origin.value.copy(field.origin);
    }
    this.density.value=field?.texture??null;this.active.value=!!this.density.value&&enabled;
  }

  install(material:THREE.MeshStandardMaterial){
    if(this.installed.has(material))return;
    this.installed.add(material);
    const previous=material.onBeforeCompile,key=material.customProgramCacheKey();
    material.onBeforeCompile=(shader,renderer)=>{
      previous.call(material,shader,renderer);
      Object.assign(shader.uniforms,{uWetVisible:this.active,uWetCell:this.worldToCell,uWetDensity:this.density,uWetOrigin:this.origin});
      shader.vertexShader='uniform mat4 uWetCell;varying vec3 vWetCell;\n'+shader.vertexShader.replace(
        '#include <worldpos_vertex>','#include <worldpos_vertex>\nvWetCell=(uWetCell*modelMatrix*vec4(transformed,1.)).xyz;');
      shader.fragmentShader='uniform bool uWetVisible;uniform highp sampler3D uWetDensity;uniform vec3 uWetOrigin;varying vec3 vWetCell;\n'+shader.fragmentShader.replace(
        '#include <roughnessmap_fragment>',`#include <roughnessmap_fragment>
        if (uWetVisible) {
          vec3 uvw=(vWetCell-uWetOrigin+0.5).zyx/vec3(textureSize(uWetDensity,0));
          float wet=texture(uWetDensity,uvw).r;
          float film=smoothstep(.015,.62,wet);
          roughnessFactor=mix(roughnessFactor,min(roughnessFactor,.16),film);
          diffuseColor.rgb*=1.-.20*film;
        }`);
    };
    material.customProgramCacheKey=()=>key+'/retained-field-wetting-v1';material.needsUpdate=true;
  }
}
