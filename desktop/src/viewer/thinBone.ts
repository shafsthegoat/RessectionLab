/** Keep a thin floor opaque to depth tests and the lamp. Blend just its colour
 * with the already drawn bed. No second rendering or anatomy lookup. */
import * as THREE from 'three';
import type {BoneSamples} from './nativeHeadBand.ts';

// ASSUMED display law. How much of the bed's colour comes through bone `mm` thick: light passes the bone twice, so the
// share falls as the square of the diffuse transmission of a slab. With the scattering and absorption measured on pig skull at
// 650 nm (Firbank 1993, 10.1088/0031-9155/38/4/002: 35 and 0.04 per mm, g 0.925) that square falls by about e per 2/3 mm.
// Carrying it to a human skull and to the whole visible range is an assumption, and so is the largest share. No thickness at
// which a surgeon first sees the dura through bone was found in the literature. The onset is where the share is one twentieth.
export const THIN_BONE_MM = 2;
const MAX_TRANSMISSION = .65, FALL_PER_MM = 1.5, AT_ONSET = Math.exp(-FALL_PER_MM * THIN_BONE_MM);
export const boneTransmission = (mm: number) =>
  mm >= THIN_BONE_MM ? 0 : MAX_TRANSMISSION * (Math.exp(-FALL_PER_MM * mm) - AT_ONSET) / (1 - AT_ONSET);

const trace = `
varying vec3 vBoneRay;
uniform highp usampler3D uBoneSamples;
uniform vec3 uBoneOrigin, uBoneOut;
uniform float uBoneN, uBonePitch, uBoneScale;
uniform bool uBoneTransmission;

// Lengths between successive sample faces along this eye ray in the
// undeformed voxel frame. A positive length must survive a cut and end
// at a backing surface. Never infer a hole or thickness from wall depth.
float boneTransmission(){
  vec3 ray=normalize(vBoneRay);
  vec3 face=cross(dFdx(vCutRest),dFdy(vCutRest));
  if(!uBoneTransmission || !gl_FrontFacing || vCutDepth<=0. || dot(ray,uBoneOut)>=0. ||
     abs(dot(face,uBoneOut)) <= .7*length(face))return 0.;
  float span=uBoneScale/uBonePitch;
  vec3 pos=(vCutRest+.5)*uBoneN-uBoneOrigin;
  // Traverse the entire local slab. A second table or a ledge separated
  // by a cut still contributes. A window centred on the smoothed surface
  // could omit the first interval and show the bed through thick bone.
  ivec3 size=textureSize(uBoneSamples,0).zyx;
  vec3 stepSize=1./max(abs(ray),vec3(1.e-8));
  bvec3 forward=greaterThanEqual(ray,vec3(0.));
  vec3 extent=vec3(size);
  vec3 before=mix(extent-pos,pos,forward)*stepSize;
  vec3 start=clamp(pos-min(before.x,min(before.y,before.z))*ray,vec3(0.),extent);
  ivec3 cell=clamp(ivec3(floor(start)),ivec3(0),size-1),stride=ivec3(sign(ray));
  vec3 offset=start-vec3(cell);
  vec3 next=mix(offset,1.-offset,forward)*stepSize;
  float t=0.,path=0.;
  bool cut=false,backed=false;
  // Bound cost at grazing angles. If the ray is incomplete, stay opaque.
  for(int k=0;k<192;++k){
    if(any(lessThan(cell,ivec3(0)))||any(greaterThanEqual(cell,size)))
      return path>0. && backed ? ${MAX_TRANSMISSION}*(exp(-${FALL_PER_MM}*path*uBonePitch)-${AT_ONSET})/${1 - AT_ONSET} : 0.;
    float end=min(next.x,min(next.y,next.z));
    uint sampleKind=texelFetch(uBoneSamples,cell.zyx,0).r;
    if(end>t){
      if(sampleKind==2u){
        if(!cut)return 0.;
        backed=false;
        path+=end-t;
        if(path>=span)return 0.;
      }else if(sampleKind==3u)backed=true;
      else if(sampleKind==1u)cut=true;
    }
    bvec3 crossFace=lessThanEqual(next,vec3(end));
    cell+=ivec3(crossFace)*stride;
    next+=vec3(crossFace)*stepSize;
    t=end;
  }
  return 0.;
}`;

export function installBoneTransmission(mesh:THREE.Mesh, samples:BoneSamples) {
  const m=mesh.material as THREE.MeshStandardMaterial;
  const originalBlend=m.blending;
  const {size,values,spacingMm,n,origin,outward}=samples;
  const texture=new THREE.Data3DTexture(values,size[2],size[1],size[0]);
  texture.format=THREE.RedIntegerFormat;
  texture.type=THREE.UnsignedByteType;
  texture.needsUpdate=true;
  m.addEventListener('dispose',()=>texture.dispose());
  // The source sheets precede the wall in the opaque queue. Leave that
  // order intact for depth ties at the rim. Source alpha is a colour
  // weight only. Depth, picking, shadow caster and geometry are unchanged.
  m.blending=THREE.CustomBlending;
  m.blendSrc=THREE.SrcAlphaFactor;
  m.blendDst=THREE.OneMinusSrcAlphaFactor;
  m.blendSrcAlpha=THREE.OneFactor;
  m.blendDstAlpha=THREE.OneMinusSrcAlphaFactor;
  const cueBlend=m.blending;
  const enabled=m.userData.boneTransmission={value:true};
  m.userData.setBoneTransmission=(show:boolean)=>{
    if(show===enabled.value)return;
    enabled.value=show;
    m.blending=show?cueBlend:originalBlend;
    // Keep the regular shader and render state in labels and inspection.
    m.defines={...m.defines};
    if(show)delete m.defines.BONE_OPAQUE_VIEW;
    else m.defines.BONE_OPAQUE_VIEW=1;
    m.needsUpdate=true;
  };
  const prior=m.onBeforeCompile,key=m.customProgramCacheKey();
  m.onBeforeCompile=(s,r)=>{
    prior.call(m,s,r);
    if(m.defines?.BONE_OPAQUE_VIEW)return;
    Object.assign(s.uniforms,{
      uBoneSamples:{value:texture},uBoneTransmission:enabled,
      uBoneOrigin:{value:new THREE.Vector3().fromArray(origin)},
      uBoneOut:{value:new THREE.Vector3().fromArray(outward).normalize()},
      uBoneN:{value:n},uBoneScale:{value:THIN_BONE_MM},uBonePitch:{value:spacingMm/n}
    });
    s.vertexShader='varying vec3 vBoneRay;\n'+s.vertexShader.replace('#include <project_vertex>',`#include <project_vertex>
      vBoneRay=transpose(mat3(modelViewMatrix))*(isOrthographic?vec3(0.,0.,-1.):mvPosition.xyz);`);
    s.fragmentShader=s.fragmentShader.replace('void main() {',trace+'\nvoid main() {')
      .replace('#include <dithering_fragment>', '#include <dithering_fragment>\ngl_FragColor.a*=1.-boneTransmission();');
  };
  m.customProgramCacheKey=()=>key+'/bone-transmission-2';
  m.needsUpdate=true;
}
