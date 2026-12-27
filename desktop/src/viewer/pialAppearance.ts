/** Anatomy-driven appearance of the registered cortical surface (display only; no vertex moves).
 *
 * - Fold field: where each part of the registered pia lies in its gyral pattern, from the pial mesh alone.
 *   The mesh is Laplacian-smoothed at gyral scale (`FOLD_ITERATIONS`); a vertex's offset from the smoothed
 *   sheet along its outward normal is positive on gyral crowns and negative in sulci. The per-vertex offsets
 *   are averaged into the 1 mm working grid and filled two cells out, a byte 3-D texture sampled at each
 *   fragment's rest point (`sourcePialVoxel`), so the registered pial mesh and the material band's pial part
 *   (`materialBoundaryDisplay.ts`) read the same value at the same tissue point and the seam between them
 *   carries no colour step. Computed once per asset.
 * - Shading (`installPialAppearance`): crowns slightly paler, sulci darker and more violet-red (the sulcal
 *   veins and CSF under the arachnoid); a wrapped red-shifted scattering term for the light carried under the
 *   surface (subsurface approximation for a coaxial lamp, evaluated with the viewing direction); an arachnoid
 *   film over sulci, a faint grazing sheen that is absent where the cut has opened the surface (the cavity
 *   clip's carved/opening indicator at the rest point). All of it is illustrative: none of it is measured
 *   optics, and it never paints vessels the case does not carry. */
import * as THREE from 'three';
import type {NativeRows} from '../surgical-episode';

/** Smoothing iterations (λ = 0.5 umbrella) defining the gyral scale: about 6 mm on a 0.7 mm pial mesh. */
export const FOLD_ITERATIONS = 40;
/** Offset (voxel units, 1 mm) mapped to a full crown (+1) or fundus (−1). */
export const FOLD_SCALE = 1.6;

export interface FoldField {values: Uint8Array; size: [number, number, number]; origin: [number, number, number]; step: number; ms: number}

/** Per-vertex fold value in [−1, 1] (crown positive) of a closed or open triangle mesh, voxel coordinates. */
export function pialFold(positions: Float32Array, normals: Float32Array, triangles: Uint32Array, iterations = FOLD_ITERATIONS): Float32Array {
  const count = positions.length / 3;
  // Undirected neighbour lists (CSR) from the triangles.
  const degree = new Uint32Array(count + 1);
  for (let t = 0; t < triangles.length; t += 3) for (let e = 0; e < 3; e++) { degree[triangles[t + e]] += 2; }
  const start = new Uint32Array(count + 1);
  for (let v = 0; v < count; v++) start[v + 1] = start[v] + degree[v];
  const fill = start.slice(0, count), raw = new Uint32Array(start[count]);
  for (let t = 0; t < triangles.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = triangles[t + e], b = triangles[t + (e + 1) % 3], c = triangles[t + (e + 2) % 3];
    raw[fill[a]++] = b; raw[fill[a]++] = c;
  }
  let smooth = Float32Array.from(positions), next = new Float32Array(positions.length);
  for (let it = 0; it < iterations; it++) {
    for (let v = 0; v < count; v++) {
      const s = start[v], e = start[v + 1];
      if (e === s) { next[3 * v] = smooth[3 * v]; next[3 * v + 1] = smooth[3 * v + 1]; next[3 * v + 2] = smooth[3 * v + 2]; continue; }
      let x = 0, y = 0, z = 0;
      for (let i = s; i < e; i++) { const u = raw[i]; x += smooth[3 * u]; y += smooth[3 * u + 1]; z += smooth[3 * u + 2]; }
      const k = 1 / (e - s);
      next[3 * v] = .5 * smooth[3 * v] + .5 * x * k; next[3 * v + 1] = .5 * smooth[3 * v + 1] + .5 * y * k; next[3 * v + 2] = .5 * smooth[3 * v + 2] + .5 * z * k;
    }
    [smooth, next] = [next, smooth];
  }
  const fold = new Float32Array(count);
  for (let v = 0; v < count; v++) {
    const nx = normals[3 * v], ny = normals[3 * v + 1], nz = normals[3 * v + 2], l = Math.hypot(nx, ny, nz) || 1;
    fold[v] = ((positions[3 * v] - smooth[3 * v]) * nx + (positions[3 * v + 1] - smooth[3 * v + 1]) * ny + (positions[3 * v + 2] - smooth[3 * v + 2]) * nz) / l;
  }
  // The smoothing also shrinks the sheet as a whole; its median offset is that shrink, not a fold.
  const sorted = Float32Array.from(fold).sort(), median = sorted.length ? sorted[sorted.length >> 1] : 0;
  for (let v = 0; v < count; v++) fold[v] = Math.max(-1, Math.min(1, (fold[v] - median) / FOLD_SCALE));
  return fold;
}

/** The fold values averaged into the working grid over the mesh's bounds (one-cell margin), filled two cells out. */
export function foldField(positions: Float32Array, normals: Float32Array, triangles: Uint32Array): FoldField {
  const started = performance.now();
  const fold = pialFold(positions, normals, triangles);
  const count = fold.length, lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let v = 0; v < count; v++) for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], positions[3 * v + a]); hi[a] = Math.max(hi[a], positions[3 * v + a]); }
  const origin = lo.map(v => Math.floor(v) - 3) as [number, number, number];
  const size = hi.map((v, a) => Math.ceil(v) + 4 - origin[a]) as [number, number, number];
  const cells = size[0] * size[1] * size[2], sum = new Float32Array(cells), weight = new Float32Array(cells);
  const at = (x: number, y: number, z: number) => (x * size[1] + y) * size[2] + z;
  for (let v = 0; v < count; v++) {
    const x = Math.round(positions[3 * v] - origin[0]), y = Math.round(positions[3 * v + 1] - origin[1]), z = Math.round(positions[3 * v + 2] - origin[2]);
    sum[at(x, y, z)] += fold[v]; weight[at(x, y, z)]++;
  }
  // Fill: two passes of the 26-neighbourhood mean of known cells into unknown cells.
  for (let pass = 0; pass < 2; pass++) {
    const known = Uint8Array.from(weight, w => w > 0 ? 1 : 0), add = new Float32Array(cells), addW = new Float32Array(cells);
    for (let x = 1; x < size[0] - 1; x++) for (let y = 1; y < size[1] - 1; y++) for (let z = 1; z < size[2] - 1; z++) {
      const c = at(x, y, z);
      if (known[c]) continue;
      let s = 0, w = 0;
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
        const q = at(x + dx, y + dy, z + dz);
        if (known[q]) { s += sum[q] / weight[q]; w++; }
      }
      if (w) { add[c] = s / w; addW[c] = 1; }
    }
    for (let c = 0; c < cells; c++) if (addW[c]) { sum[c] = add[c]; weight[c] = 1; }
  }
  const values = new Uint8Array(cells);
  for (let c = 0; c < cells; c++) values[c] = weight[c] ? Math.round((sum[c] / weight[c] + 1) * 127.5) : 128;
  return {values, size, origin, step: 1, ms: performance.now() - started};
}

/** Strengths of the illustrative terms (exported for the tests and the README). */
export const PIAL_APPEARANCE = {crownLift: .07, sulcusShade: [.80, .66, .70] as const, scatter: .55, scatterTint: [1, .42, .32] as const,
  arachnoid: .16};

export class PialAppearance {
  readonly uniforms = {uFoldOn: {value: false}, uFold: {value: null as THREE.Data3DTexture | null}, uFoldOrigin: {value: new THREE.Vector3()},
    uFoldStep: {value: 1}, uFoldOutward: {value: new THREE.Vector3(0, 0, 1)}};
  // A small ink ring on the registered material, never a billboard on
  // top of the field. Clipped source faces take their part of it away.
  private readonly landmark={value:new THREE.Vector4(0,0,0,0)};
  private markedEpisode?:string;
  private fragment?:{id:number;ink:THREE.Mesh<THREE.BufferGeometry,THREE.ShaderMaterial>};
  private clearMark(){
    this.landmark.value.w=0;
    this.markedEpisode=undefined;
    this.fragment?.ink.removeFromParent();
    this.fragment?.ink.material.dispose(); // The body owns its geometry.
    this.fragment=undefined;
  }
  mark(episode:string,hit:THREE.Intersection|null){
    this.clearMark();
    const mesh=hit?.object,face=hit?.face,w=hit?.barycoord;
    const rest=mesh instanceof THREE.Mesh&&mesh.geometry.getAttribute('sourcePialVoxel');
    if(!rest||!face||!w)return;
    const point=new THREE.Vector3(),corner=new THREE.Vector3();
    for(const [index,weight] of [[face.a,w.x],[face.b,w.y],[face.c,w.z]])
      point.addScaledVector(corner.fromBufferAttribute(rest,index),weight);
    this.markedEpisode=episode;
    this.landmark.value.set(point.x,point.y,point.z,.46);
  }
  // X2's bodyCellsV1 rows are sorted by rest cell. Transfer only the
  // selected sub-sample, never the closest piece or the whole voxel.
  syncEpisode(episode?:string,root?:THREE.Object3D,shape?:readonly number[],cells?:NativeRows){
    const p=this.landmark.value;
    if(!this.markedEpisode)return;
    if(this.markedEpisode!==episode){this.clearMark();return;}
    if(!root||!shape||cells?.width!==3){if(!p.w)this.clearMark();return;}
    const x=Math.round(p.x),y=Math.round(p.y),z=Math.round(p.z);
    if(x<0||x>=shape[0]||y<0||y>=shape[1]||z<0||z>=shape[2])return;
    const key=(x*shape[1]+y)*shape[2]+z;
    let lo=0,hi=cells.keys.length;
    while(lo<hi){const mid=(lo+hi)>>>1;if(cells.keys[mid]<key)lo=mid+1;else hi=mid;}
    const bit=16*Math.floor((p.x-x+.5)*4)+4*Math.floor((p.y-y+.5)*4)+Math.floor((p.z-z+.5)*4);
    const held=cells.keys[lo]===key&&(cells.rows[lo*3+1+(bit>>>5)]&(1<<(bit&31)));
    if(!held){if(!p.w||cells.keys[lo]===key)this.clearMark();return;}
    const id=cells.rows[lo*3];
    // Once transferred, do not reappear on the intact sheet. If a body
    // splits, use the new owner of this same retained material sample.
    p.w=0;
    const body=root.getObjectByName('free-body:'+id);
    if(this.fragment&&(this.fragment.id!==id||this.fragment.ink.parent!==body)){
      this.fragment.ink.removeFromParent();
      this.fragment.ink.material.dispose();
      this.fragment=undefined;
    }
    if(!(body instanceof THREE.Mesh)||body.userData.nativeBody!==id)return;
    if(this.fragment){this.fragment.ink.geometry=body.geometry;return;}
    // Reuse the drawn triangles and their parent's transform. Only pixels
    // that passed the actual body's depth test may receive ink.
    const material=this.fragmentMaterial(new THREE.Vector3(p.x,p.y,p.z));
    const ink=new THREE.Mesh(body.geometry,material);
    ink.renderOrder=body.renderOrder+1;
    ink.raycast=()=>{};
    body.add(ink);
    this.fragment={id,ink};
  }
  fragmentMaterial(rest=new THREE.Vector3()){
    return new THREE.ShaderMaterial({
      uniforms:{rest:{value:rest}},
      side:THREE.DoubleSide,depthFunc:THREE.EqualDepth,depthWrite:false,
      vertexShader:`uniform vec3 rest;varying vec3 delta;
        void main(){delta=mat3(modelMatrix)*(position-rest);gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));}`,
      fragmentShader:`varying vec3 delta;
        void main(){
          float d=abs(length(delta)-.46);
          if(d>.125)discard;
          gl_FragColor=vec4(mix(vec3(.17,1.,.76),vec3(.012,.025,.028),smoothstep(.04,.09,d)),1.);
          #include <colorspace_fragment>
        }`,
    });
  }
  private installed = new WeakSet<THREE.Material>();
  field: FoldField | null = null;
  set(field: FoldField | null, outwardVoxel?: readonly number[]) {
    this.uniforms.uFold.value?.dispose();
    this.uniforms.uFold.value = null; this.uniforms.uFoldOn.value = false; this.field = field;
    if (outwardVoxel) this.uniforms.uFoldOutward.value.set(outwardVoxel[0], outwardVoxel[1], outwardVoxel[2]).normalize();
    if (!field) return;
    const texture = new THREE.Data3DTexture(field.values, field.size[2], field.size[1], field.size[0]);
    texture.format = THREE.RedFormat; texture.type = THREE.UnsignedByteType; texture.unpackAlignment = 1;
    texture.minFilter = texture.magFilter = THREE.LinearFilter; texture.needsUpdate = true;
    this.uniforms.uFold.value = texture;
    this.uniforms.uFoldOrigin.value.set(...field.origin);
    this.uniforms.uFoldStep.value = field.step;
    this.uniforms.uFoldOn.value = true;
  }
  /** CPU twin of the shader's fold lookup (rest voxel point), for tests. */
  foldAt(point: readonly number[]) {
    const f = this.field;
    if (!f) return 0;
    const u = point.map((v, a) => (v - f.origin[a]) / f.step), i0 = u.map(Math.floor), t = u.map((v, a) => v - i0[a]);
    let value = 0;
    for (let c = 0; c < 8; c++) {
      const idx = [i0[0] + (c >> 2 & 1), i0[1] + (c >> 1 & 1), i0[2] + (c & 1)];
      const inside = idx.every((v, a) => v >= 0 && v < f.size[a]);
      const w = (c & 4 ? t[0] : 1 - t[0]) * (c & 2 ? t[1] : 1 - t[1]) * (c & 1 ? t[2] : 1 - t[2]);
      value += w * (inside ? f.values[(idx[0] * f.size[1] + idx[1]) * f.size[2] + idx[2]] : 128);
    }
    return value / 127.5 - 1;
  }
  /** Install on a pial material: `attribute` is the rest point (sourcePialVoxel); `cavity` the cavity clip's
   * uniforms (its carved/opening indicator removes the arachnoid film over an opening). */
  install(material: THREE.Material, attribute: string, cavity?: {uCavityOn: {value: boolean}; uCavity: {value: THREE.Data3DTexture | null};
    uCavityOrigin: {value: THREE.Vector3}; uCavityStep: {value: number}}) {
    if (this.installed.has(material)) return;
    this.installed.add(material);
    const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
    const operative=material.userData.operativePia={value:false};
    const A = PIAL_APPEARANCE, v3 = (v: readonly number[]) => `vec3(${v.map(x => x.toFixed(3)).join(',')})`;
    material.onBeforeCompile = (shader, renderer) => {
      previous.call(material, shader, renderer);
      Object.assign(shader.uniforms, this.uniforms,{uOperativePia:operative,uLandmark:this.landmark});
      if (cavity) Object.assign(shader.uniforms, {uFoldCavityOn: cavity.uCavityOn, uFoldCavity: cavity.uCavity, uFoldCavityOrigin: cavity.uCavityOrigin,
        uFoldCavityStep: cavity.uCavityStep});
      const declare = shader.vertexShader.includes(`attribute vec3 ${attribute};`) ? '' : `attribute vec3 ${attribute};\n`;
      shader.vertexShader = declare + 'uniform vec4 uLandmark;varying vec3 vMarkDelta;varying vec3 vFoldRest;\n' +
        shader.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>\nvFoldRest=${attribute};vMarkDelta=mat3(modelMatrix)*(vFoldRest-uLandmark.xyz);`);
      const opening = cavity ? `if(uFoldCavityOn){vec3 q=vFoldRest+.6*uFoldOutward;
          vec3 c=((q-uFoldCavityOrigin)/uFoldCavityStep+.5).zyx/vec3(textureSize(uFoldCavity,0));
          if(all(greaterThan(c,vec3(0.)))&&all(lessThan(c,vec3(1.))))foldOpen=texture(uFoldCavity,c).r;}` : '';
      shader.fragmentShader = 'uniform bool uOperativePia;uniform vec4 uLandmark;varying vec3 vMarkDelta;uniform bool uFoldOn;uniform highp sampler3D uFold;uniform vec3 uFoldOrigin;uniform float uFoldStep;uniform vec3 uFoldOutward;varying vec3 vFoldRest;\n' +
        (cavity ? 'uniform bool uFoldCavityOn;uniform highp sampler3D uFoldCavity;uniform vec3 uFoldCavityOrigin;uniform float uFoldCavityStep;\n' : '') +
        shader.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
        float foldValue=0.,foldOpen=0.;
        if(uFoldOn){
          vec3 uvw=((vFoldRest-uFoldOrigin)/uFoldStep+.5).zyx/vec3(textureSize(uFold,0));
          if(all(greaterThan(uvw,vec3(0.)))&&all(lessThan(uvw,vec3(1.))))foldValue=texture(uFold,uvw).r*2.-1.;
          ${opening}
          float crown=smoothstep(.05,.85,foldValue),sulcus=smoothstep(.05,.85,-foldValue);
          diffuseColor.rgb*=(1.+${A.crownLift.toFixed(3)}*crown)*mix(vec3(1.),${v3(A.sulcusShade)},sulcus);
        }`).replace('#include <opaque_fragment>', `if(uFoldOn){
          // Coaxial lamp: the light direction is the viewing direction. Irradiance estimate from the lit diffuse.
          vec3 eyeDir=normalize(vViewPosition);float ndv=max(dot(normal,eyeDir),0.);
          vec3 lit=reflectedLight.directDiffuse+reflectedLight.indirectDiffuse;
          float albedo=max(dot(diffuseColor.rgb,vec3(.2126,.7152,.0722)),.04);
          float irradiance=dot(lit,vec3(.2126,.7152,.0722))/albedo/max(ndv,.25);
          // Wrapped scattering: light entering near the terminator re-emerges reddened (haemoglobin absorbs blue/green).
          float wrap=clamp((ndv+.5)/1.5,0.,1.)-ndv*.6667;
          outgoingLight+=${A.scatter.toFixed(3)}*irradiance*wrap*diffuseColor.rgb*${v3(A.scatterTint)}*(1.-ndv*.5)*.35;
          // Arachnoid film bridging the sulci: a faint cool grazing sheen, absent over an opening.
          float sulcusFilm=smoothstep(.1,.7,-foldValue)*(1.-smoothstep(.3,.6,foldOpen));
          outgoingLight+=${A.arachnoid.toFixed(3)}*irradiance*sulcusFilm*(.08+pow(1.-ndv,3.))*vec3(.86,.9,.95)*.25;
        }
        if(uOperativePia){
          // Coated, softly scattering surface. Use the shadowed lamp return
          // and the posed normal, without making tissue transparent.
          float viewCos=clamp(dot(normal,normalize(vViewPosition)),0.,1.);
          vec3 key=reflectedLight.directDiffuse;
          // A broad oblique component of the same illuminator shapes
          // the slopes of the registered sheet. Redistribute the direct
          // return only, so a tool or rim shadow still occludes it.
          float oblique=max(dot(normal,normalize(vec3(-.42,.44,.8))),0.);
          float slope=clamp(oblique/max(.35,viewCos),0.,1.5);
          outgoingLight+=key*(.64*(slope-1.)+vec3(.19,.08,.055)*(1.-viewCos));
          vec3 reflection=reflect(-normalize(vViewPosition),normal);
          // The scope's annular illuminator reflects most strongly on
          // slightly tilted tissue. The second, wider return softens
          // the shoulders without brightening every flat patch.
          float tilt=1.-viewCos;
          float ring=exp2(-1500.*(tilt-.048)*(tilt-.048));
          float softbox=pow(max(0.,dot(reflection,normalize(vec3(.85,.28,.45)))),16.);
          float light=clamp(dot(key,vec3(.21,.72,.07))/max(.05,dot(diffuseColor.rgb,vec3(.21,.72,.07))),0.,1.);
          outgoingLight+=vec3(.34,.32,.30)*(.45*ring+.9*softbox)*light;
          if(uLandmark.w>0.){
            float d=abs(length(vMarkDelta)-uLandmark.w);
            float w=clamp(.65*fwidth(d),.025,.105);
            outgoingLight=mix(outgoingLight,vec3(.012,.025,.028),1.-smoothstep(.125-w,.125+w,d));
            outgoingLight=mix(outgoingLight,vec3(.17,1.,.76),1.-smoothstep(.065-w,.065+w,d));
          }
        }
        #include <opaque_fragment>`).replace('#include <roughnessmap_fragment>',`#include <roughnessmap_fragment>
          if(uOperativePia)roughnessFactor=mix(.255,.405,smoothstep(-.4,.55,foldValue));`);
    };
    material.customProgramCacheKey = () => key + '/pial-appearance-v2/' + attribute + (cavity ? '/open' : '');
    material.needsUpdate = true;
  }
  dispose() { this.clearMark();this.set(null); }
}
