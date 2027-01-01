import * as THREE from 'three';
import {BoneCover} from './boneCover.ts';
import {NativeDrawRanges} from './nativeDrawRanges.ts';
import type {NativeDisplacement} from './nativeDisplacement.ts';
import {useReference} from './referencePaths.ts';
import {instrumentFinish} from './operativeInstrument.ts';
import {renderTargetBytes} from './renderResourceEstimate.ts';
import {renderAnatomyScene, type VesselSlabContext} from './vesselSlabContext.ts';

/** Illustrative operating-microscope optics for the surgeon view only: depth
 * of field about the current focus plane and a mild falloff toward the edge of
 * the circular field. Geometry, picking and measurements are unaffected; the
 * blur is a display convention, not a model of a particular microscope. */
export interface MicroscopeOpticsParameters {
  /** Camera-to-focus distance along the view axis, in mm. */
  focusDistanceMm: number;
  /** Width of the field at the focus plane, in mm. */
  fieldMm: number;
  /** The craniotomy (patient RAS centre and radius in mm): the periphery beyond
   * it falls darker, as under a microscope lamp, so the eye goes to the opening. */
  opening?: {centerMm: [number, number, number]; radiusMm: number} | null;
}

/** Circle-of-confusion radius in pixels for a surface `distanceMm` from the
 * camera. Within `toleranceMm` of the focus plane the image is sharp; beyond it
 * the radius grows with the defocus, scaled by the field's pixels per mm, up
 * to `maxPx`. */
export function defocusRadiusPx(distanceMm: number, p: MicroscopeOpticsParameters, heightPx: number,
  apertureRatio = 0.02, toleranceMm = 5, maxPx = 6): number {
  const defocus = Math.max(0, Math.abs(distanceMm - p.focusDistanceMm) - toleranceMm);
  return Math.min(maxPx, defocus * apertureRatio * heightPx / Math.max(1e-6, p.fieldMm));
}

/** Relative brightness at a normalised radius from the field centre (1 at the
 * inscribed circle of the pane): a mild optical falloff, not a mask. */
export function fieldFalloff(radius: number, strength = 0.3): number {
  const t = Math.min(1, Math.max(0, (radius - 0.62) / (1.12 - 0.62)));
  return 1 - strength * t * t * (3 - 2 * t);
}

/** Relative brightness at `distance` (any unit) from the opening centre for an
 * opening of `radius`: full inside the opening and its bone rim, falling
 * smoothly to `1 - strength` at about two opening radii (scalp and drapes). */
export const OPENING_FALLOFF = {start: 1.08, span: 0.9, strength: 0.6};
export function openingFalloff(distance: number, radius: number, strength = OPENING_FALLOFF.strength): number {
  if (!(radius > 0)) return 1;
  const t = Math.min(1, Math.max(0, (distance / radius - OPENING_FALLOFF.start) / OPENING_FALLOFF.span));
  return 1 - strength * t * t * (3 - 2 * t);
}

/** Centre and radius of the bone flap outline in patient RAS mm, from the
 * engine's bone body cells; null without one. */
export function openingFromCells(centres: ReadonlyArray<readonly [number, number, number]>, outward?: readonly [number, number, number] | null) {
  if (!centres.length) return null;
  const c = [0, 0, 0] as [number, number, number];
  for (const p of centres) for (let k = 0; k < 3; k++) c[k] += p[k] / centres.length;
  const n = outward ? Math.hypot(...outward) : 0, u = n ? outward!.map((v) => v / n) : null;
  let radius = 0;
  for (const p of centres) {
    const d = [p[0] - c[0], p[1] - c[1], p[2] - c[2]], along = u ? d[0] * u[0] + d[1] * u[1] + d[2] * u[2] : 0;
    radius = Math.max(radius, Math.hypot(d[0] - along * (u?.[0] ?? 0), d[1] - along * (u?.[1] ?? 0), d[2] - along * (u?.[2] ?? 0)));
  }
  return {centerMm: c, radiusMm: radius};
}

const fragmentShader = `
#include <packing>
uniform sampler2D uColor;
uniform sampler2D uDepth;
uniform vec2 uSize;
uniform float uNear;
uniform float uFar;
varying float vFocus;
uniform float uPixelAngle;
uniform float uPixelsPerMm;
uniform float uAperture;
uniform float uTolerance;
uniform float uMaxRadius;
uniform float uFalloff;
uniform vec3 uOpening;
uniform float uOpeningStrength;
varying vec2 vUv;
float distanceAt(vec2 uv){
  float d=texture2D(uDepth,uv).x;
  return d>=1.?uFar:-perspectiveDepthToViewZ(d,uNear,uFar);
}
float cocAt(vec2 uv){
  return min(uMaxRadius,max(0.,abs(distanceAt(uv)-vFocus)-uTolerance)*uAperture*uPixelsPerMm);
}
// Opposite horizon slopes cancel on a plane. Only a nearby rise above
// the tangent darkens a recess. Depth is from this draw, including tools.
// Beyond 5 mm we leave occlusion to the lamp's geometric shadow.
float horizon(float dz,float span){
  return dz*inversesqrt(span*span+dz*dz)*(1.-smoothstep(1.35,5.,abs(dz)));
}
float crease(vec2 axis,float z,float pixelMm,float radius){
  vec2 offset=round(axis*radius/pixelMm);
  vec2 delta=offset/uSize;
  if(any(greaterThanEqual(abs(vUv-.5)+abs(delta),vec2(.5))))return 0.;
  float span=length(offset)*pixelMm;
  float a=z-distanceAt(vUv+delta),b=z-distanceAt(vUv-delta);
  return max(0.,horizon(a,span)+horizon(b,span)-.08);
}
float contactLight(float z){
  float pixelMm=z*uPixelAngle;
  float nearSpan=max(2.*pixelMm,.24),farSpan=max(4.*pixelMm,1.25);
  float occ=0.;
  for(int i=0;i<4;i++){
    float a=float(i)*.78539816;
    occ+=crease(vec2(cos(a),sin(a)),z,pixelMm,nearSpan);
    occ+=crease(vec2(cos(a+.39269908),sin(a+.39269908)),z,pixelMm,farSpan);
  }
  return 1.-min(.65,.16*occ)*(1.-smoothstep(.16,.4,pixelMm));
}
void main(){
  float z=distanceAt(vUv);
  float coc=min(uMaxRadius,max(0.,abs(z-vFocus)-uTolerance)*uAperture*uPixelsPerMm);
  vec4 sum=texture2D(uColor,vUv);float weight=1.;
  bool retained=sum.a>1.;
  sum.a=min(1.,sum.a);
  if(coc>.5){
    // Golden-angle disk; a sample only spreads onto this pixel when it is
    // itself defocused, so sharp tissue in front does not bleed backwards.
    for(int i=1;i<24;i++){
      float r=sqrt(float(i)/24.)*coc,a=float(i)*2.39996;
      vec2 uv=vUv+vec2(cos(a),sin(a))*r/uSize;
      float c=cocAt(uv),w=smoothstep(r-1.,r+.5,c)+.02;
      vec4 tap=texture2D(uColor,uv);tap.a=min(1.,tap.a);
      sum+=tap*w;weight+=w;
    }
  }
  gl_FragColor=sum/weight;
  // The depth buffer is sharp. Do not put in-focus creases back over
  // the already defocused foreground at the edge of the opening.
  if(!retained&&uPixelAngle>0.&&z<uFar&&coc<3.)gl_FragColor.rgb*=mix(contactLight(z),1.,smoothstep(.5,3.,coc));
  vec2 centred=(vUv-.5)*uSize/(.5*min(uSize.x,uSize.y));
  float t=clamp((length(centred)-.62)/.5,0.,1.);
  gl_FragColor.rgb*=1.-uFalloff*t*t*(3.-2.*t);
  if(uOpening.z>0.){
    // Lamp spot on the opening (uOpening: centre in pixels, radius in pixels).
    float o=clamp((length(vUv*uSize-uOpening.xy)/uOpening.z-${OPENING_FALLOFF.start.toFixed(3)})/${OPENING_FALLOFF.span.toFixed(3)},0.,1.);
    gl_FragColor.rgb*=1.-uOpeningStrength*o*o*(3.-2.*o);
  }
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

/** In a running episode the microscope focuses itself, on what fills the middle of the field: the median of nine depths
 * about the centre, so that a tool or a gap there does not take the focus from the tissue. The camera's own target can lie
 * centimetres under an unopened scalp and blurred all of it. Elsewhere, and over empty space, the given distance stands. */
const vertexShader = `
#include <packing>
uniform sampler2D uDepth;
uniform float uNear;
uniform float uFar;
uniform float uFocus;
uniform bool uSelfFocus;
varying vec2 vUv;
varying float vFocus;
void main(){
  vUv=uv;gl_Position=vec4(position.xy,0.,1.);vFocus=uFocus;
  if(!uSelfFocus)return;
  float z[9];
  for(int i=0;i<9;i++){
    vec2 at=vec2(.5)+.08*vec2(float(i%3)-1.,float(i/3)-1.);
    float d=texture2D(uDepth,at).x;
    z[i]=d>=1.?uFar:-perspectiveDepthToViewZ(d,uNear,uFar);
    for(int j=i;j>0&&z[j]<z[j-1];j--){float held=z[j];z[j]=z[j-1];z[j-1]=held;}
  }
  if(z[4]<uFar)vFocus=z[4];
}`;

/** The orbit controls rebuild a resting camera each frame, and its last bits wander by some 1e-14.
 * The comparison is with the view that was drawn, so that wandering cannot add up. */
export function sameView(a:THREE.Matrix4,b:THREE.Matrix4,slack=useReference('native-exact-view')?0:1e-10){
  return a.elements.every((v,i)=>Math.abs(v-b.elements[i])<=slack*Math.max(1,Math.abs(v)));
}

export class MicroscopeOpticsPass {
  private target: THREE.WebGLRenderTarget | null = null;
  private readonly ranges=new NativeDrawRanges();
  private readonly cover=new BoneCover();
  private restRevision?:number;
  private readonly viewMatrix=new THREE.Matrix4();
  private readonly projection=new THREE.Matrix4();
  // Disposing the last tool can evict its program before the next
  // exchange. Keep one owner of each native tool variant on this pass.
  private nativeTools?: THREE.MeshStandardMaterial[];
  // Samples whose programs are linked and that were not drawn yet. The graphics driver builds a pipeline only at a
  // program's first draw, so linking alone still stalled the first cut.
  private firstDraws: THREE.Object3D[] = [];
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private readonly geometry = new THREE.PlaneGeometry(2, 2);
  readonly material = new THREE.ShaderMaterial({
    vertexShader,
    fragmentShader,
    depthTest: false,
    depthWrite: false,
    toneMapped: true,
    uniforms: {
      uPixelAngle: {value: 0}, uColor: {value: null}, uDepth: {value: null}, uSize: {value: new THREE.Vector2(1, 1)},
      uNear: {value: 0.1}, uFar: {value: 1000}, uFocus: {value: 160}, uSelfFocus: {value: false}, uPixelsPerMm: {value: 10},
      uAperture: {value: 0.02}, uTolerance: {value: 5}, uMaxRadius: {value: 6}, uFalloff: {value: 0.3},
      uOpening: {value: new THREE.Vector3()}, uOpeningStrength: {value: OPENING_FALLOFF.strength},
    },
  });
  constructor() {
    this.scene.add(new THREE.Mesh(this.geometry, this.material));
  }
  get estimatedTargetBytes() {
    return this.target ? renderTargetBytes(this.target) : 0;
  }
  render(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.PerspectiveCamera, width: number, height: number,
    optics: MicroscopeOpticsParameters, restore: () => void, context?: VesselSlabContext, native=false, restRevision?:number, walls?:()=>THREE.Object3D|undefined, atlas?:NativeDisplacement, redraw?:()=>void) {
    const ratio = renderer.getPixelRatio(),
      w = Math.max(1, Math.round(width * ratio)),
      h = Math.max(1, Math.round(height * ratio));
    // Only an unchanged, settled episode may reuse the resolved MSAA
    // colour/depth pair. Always composite to the current framebuffer.
    if(restRevision!==undefined)camera.updateWorldMatrix(true,false);
    const first=native&&!context?this.firstDraws.shift():undefined,samples=first?.parent;
    // The owner of a disposed sample hangs in the scene it was disposed with.
    const warm=first&&samples&&!samples.parent;
    const reuse=native&&!first&&restRevision!==undefined&&restRevision===this.restRevision&&!context&&
      this.target?.width===w&&this.target.height===h&&sameView(this.viewMatrix,camera.matrixWorld)&&
      sameView(this.projection,camera.projectionMatrix);
    if (!this.target) {
      this.target = new THREE.WebGLRenderTarget(w, h, {type: THREE.HalfFloatType, depthBuffer: true, samples: 4});
      this.target.texture.userData.retainedCoverage = true;
      this.target.depthTexture = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
    } else if (this.target.width !== w || this.target.height !== h) this.target.setSize(w, h);
    if(!reuse)try {
      this.restRevision=undefined;
      renderer.setRenderTarget(this.target);
      renderer.setScissorTest(false);
      renderer.setViewport(0, 0, w / ratio, h / ratio);
      renderer.clear();
      const draw=()=>renderAnatomyScene(renderer,scene,camera,context);
      // One sample a frame, without area, in the real scene: the lights, the lamp's shadow pass and this target are the ones
      // the first cut will use.
      if(warm){first.frustumCulled=false;scene.add(first);}
      try{
        if(native&&!context&&!useReference('native-all-indices')){
          const target=this.target,hide=!useReference('native-draw-hidden');
          this.ranges.render(scene,camera,atlas,draw,hide?this.cover:undefined,[w,h],()=>{
            try{this.cover.read(renderer,scene,camera,w,h,()=>redraw?.());}
            finally{
              renderer.setRenderTarget(target);
              renderer.setScissorTest(false);
              renderer.setViewport(0,0,w/ratio,h/ratio);
            }
          });
        }
        else draw();
      }finally{if(warm)samples.add(first);}
      if(native&&!this.nativeTools){
        // Compile against this render target and the actual scene lights.
        // Three prepares both sides of a translucent two-sided surface.
        this.nativeTools=[
          instrumentFinish(new THREE.MeshStandardMaterial()),
          instrumentFinish(new THREE.MeshStandardMaterial({side:THREE.DoubleSide})),
          instrumentFinish(new THREE.MeshStandardMaterial({side:THREE.DoubleSide,transparent:true,depthWrite:false})),
          instrumentFinish(new THREE.MeshStandardMaterial({transparent:true,depthWrite:false})),
          // The revision 2/3 CUSA wall uses both maps. This detached
          // compile sample needs the same defines, never a drawn texture.
          instrumentFinish(new THREE.MeshStandardMaterial({side:THREE.DoubleSide,
            metalnessMap:this.target.texture,roughnessMap:this.target.texture})),
        ];
        const variants=new THREE.Mesh(this.geometry,this.nativeTools);
        void renderer.compileAsync(variants,camera,scene).catch(()=>{});
      }
      const programs=native&&walls?.();
      if(programs)void renderer.compileAsync(programs,camera,scene).then(()=>{this.firstDraws=[...programs.children];redraw?.();}).catch(()=>{});
      if(first&&this.firstDraws.length)redraw?.();
      if(native&&restRevision!==undefined&&!context){
        this.viewMatrix.copy(camera.matrixWorld);
        this.projection.copy(camera.projectionMatrix);
        this.restRevision=restRevision;
      }
    } finally {
      renderer.setRenderTarget(null);
      renderer.setScissorTest(true);
      restore();
    }
    const u = this.material.uniforms;
    // Projection includes the actual zoom, which may differ from the
    // launch microscope's field after navigation.
    u.uPixelAngle.value = native ? 2 / (h * camera.projectionMatrix.elements[5]) : 0;
    u.uColor.value = this.target.texture;
    u.uDepth.value = this.target.depthTexture;
    u.uSize.value.set(w, h);
    u.uNear.value = camera.near;
    u.uFar.value = camera.far;
    u.uFocus.value = optics.focusDistanceMm;
    u.uSelfFocus.value = native;
    u.uPixelsPerMm.value = h / Math.max(1e-6, optics.fieldMm);
    if (optics.opening) {
      const centre = new THREE.Vector3(...optics.opening.centerMm).project(camera),
        distance = camera.position.distanceTo(new THREE.Vector3(...optics.opening.centerMm)),
        pixelsPerMm = h / (2 * distance * Math.tan((camera.fov * Math.PI) / 360));
      u.uOpening.value.set((centre.x * 0.5 + 0.5) * w, (centre.y * 0.5 + 0.5) * h, centre.z < 1 ? optics.opening.radiusMm * pixelsPerMm : 0);
    } else u.uOpening.value.set(0, 0, 0);
    renderer.render(this.scene, this.camera);
    return {adaptive: false, width: w, height: h, optics: 'microscope-depth-of-field'};
  }
  dispose() {
    this.restRevision=undefined;
    this.cover.dispose();
    this.firstDraws=[];
    for(const material of this.nativeTools??[])material.dispose();
    this.nativeTools=undefined;
    this.target?.dispose();
    this.material.dispose();
    this.geometry.dispose();
  }
}
