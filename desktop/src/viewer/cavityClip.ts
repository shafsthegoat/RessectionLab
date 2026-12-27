// Shader clips of the operative scene: the carved cavity field and the vacated-source mask, with their probes.
import * as THREE from 'three';
import type {Point3} from './coordinates';
import {sampleCavity, CAVITY_LEVEL, type CavityField} from './sourceCavityField.ts';
import {UNDER_PIA_GATE, VACANCY_GATE_LEVEL} from './sourceSceneGeometry.ts';
import {useReference} from './referencePaths.ts';

// FIELD 6 samples are quantised *before* packing for the shader. All 255
// distances from -127 to 127 have distinct half-float codes. Recover the
// original Float32, including either side of the clip threshold, for CPU
// interpolation. Decoding an arbitrary half float would change picks.
const clipSample = new Float32Array(0x3c01);
for (let d = -127; d <= 127; d++) {
  const value = Math.fround(.5 - d / 254);
  clipSample[THREE.DataUtils.toHalfFloat(value)] = value;
}
class PackedClip implements CavityField {
  readonly step = .25;
  readonly origin: Point3;
  readonly size: Point3;
  readonly data: Uint16Array;
  mirror?: Float32Array;
  constructor(origin: Point3, size: Point3, data: Uint16Array) {
    this.origin = origin; this.size = size; this.data = data;
  }
  at(i: number) { return this.mirror ? this.mirror[i] : clipSample[this.data[i]]; }
  // A bulk reader or a non-native value can still request the full array.
  get values() { return this.mirror ??= Float32Array.from(this.data, code => clipSample[code]); }
}

/** Install the cavity clip in a surface material: fragments whose rest position (probed `probe` cells
 * inward along the rest normal, for the brain surfaces) lies where the field exceeds `level` are discarded.
 * The resection cavity's wall is the isosurface of the same field at the same level. */
/** Upload one box of a resident 3D texture's held data (texture texels: x along width, y height, z depth; [min, max)).
 * Set by the renderer that draws the scene (`VolumeRenderer`); false when the texture is not resident on the GPU. */
export type TextureBoxUpload = (texture: THREE.Data3DTexture, min: [number, number, number], max: [number, number, number]) => boolean;
let textureBoxUpload: TextureBoxUpload | null = null;
export function setTextureBoxUpload(upload: TextureBoxUpload | null) { textureBoxUpload = upload; }
/** Clear `upload` if it is the one set (a disposed renderer). */
export function releaseTextureBoxUpload(upload: TextureBoxUpload) { if (textureBoxUpload === upload) textureBoxUpload = null; }

export class CavityClip {
  readonly uniforms = {uCavityOn: {value: false}, uCavity: {value: null as THREE.Data3DTexture | null},
    uCavityOrigin: {value: new THREE.Vector3()}, uCavityStep: {value: 0.5}, uCavityLevel: {value: CAVITY_LEVEL}, uCavityProbe: {value: 0}};
  private installed = new WeakSet<THREE.Material>();
  private texels?: Uint8Array;
  private ownedTexture: THREE.Data3DTexture | null = null;
  // Only a native clip built from empty has a complete list of populated
  // cells. Positions and half floats still use the original dense layout.
  private nativeCells?: Set<number>;
  field: CavityField | null = null;
  readonly probe: number;
  constructor(probe = 0) { this.probe = probe; this.uniforms.uCavityProbe.value = probe; }
  get level() { return this.uniforms.uCavityLevel.value; }
  /** A texture owned elsewhere (the removal-field wall's resident clip volume, updated per chunk). */
  setResident(field: CavityField, texture: THREE.Data3DTexture, level = CAVITY_LEVEL) {
    this.nativeCells = undefined;
    if (this.ownedTexture !== texture) {
      this.ownedTexture?.dispose();
      this.ownedTexture = null;
    }
    this.uniforms.uCavity.value = texture;
    this.texels = undefined;
    this.field = field;
    this.uniforms.uCavityLevel.value = level;
    this.uniforms.uCavityOrigin.value.set(...field.origin);
    this.uniforms.uCavityStep.value = field.step;
    this.uniforms.uCavityOn.value = true;
  }
  /** `reuse`: a field of the held texture's size, origin and step rewrites only the texels whose value changed in
   * the held texture (the same texels as a new texture, without converting and reallocating every one). `region`
   * ([lo, hi) field samples): the values outside it equal the held field's, so only it is compared. The changed texels'
   * bounding box is uploaded alone when the renderer can (`setTextureBoxUpload`), else the whole texture. Returns
   * what was done (for the timing log). */
  set(field: CavityField | null, level = CAVITY_LEVEL, reuse = false, region?: {lo: number[]; hi: number[]}) {
    this.nativeCells = undefined;
    const held = this.field, texture = this.uniforms.uCavity.value;
    if (reuse && texture && texture === this.ownedTexture && field && held && held.values.length === field.values.length && held.step === field.step &&
      held.size.every((v, a) => v === field.size[a]) && held.origin.every((v, a) => v === field.origin[a])) {
      const data = texture.image.data as Uint16Array, before = held.values, after = field.values, [sx, sy, sz] = field.size;
      const lo = region ? region.lo.map(v => Math.max(0, v)) : [0, 0, 0], hi = region ? region.hi.map((v, a) => Math.min(field.size[a], v)) : [sx, sy, sz];
      let changed = 0;
      const min = [Infinity, Infinity, Infinity], max = [-1, -1, -1];
      for (let x = lo[0]; x < hi[0]; x++) for (let y = lo[1]; y < hi[1]; y++) {
        const row = (x * sy + y) * sz;
        for (let z = lo[2]; z < hi[2]; z++) {
          const i = row + z;
          if (before[i] === after[i]) continue;
          data[i] = THREE.DataUtils.toHalfFloat(Math.max(0, Math.min(1, after[i])));
          changed++;
          if (x < min[0]) min[0] = x; if (x > max[0]) max[0] = x;
          if (y < min[1]) min[1] = y; if (y > max[1]) max[1] = y;
          if (z < min[2]) min[2] = z; if (z > max[2]) max[2] = z;
        }
      }
      this.texels = undefined;
      this.field = field;
      this.uniforms.uCavityLevel.value = level;
      this.uniforms.uCavityOn.value = true;
      // Texture axes: width = field z, height = field y, depth = field x.
      const box = changed ? {min: [min[2], min[1], min[0]] as [number, number, number], max: [max[2] + 1, max[1] + 1, max[0] + 1] as [number, number, number]} : null;
      const uploaded = !!box && !!textureBoxUpload && textureBoxUpload(texture, box.min, box.max);
      if (changed && !uploaded) texture.needsUpdate = true;
      return {compared: (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2]), changed,
        upload: !changed ? 'none' : uploaded ? 'box' : 'whole', texels: box ? box.max.reduce((a, v, k) => a * (v - box.min[k]), 1) : 0};
    }
    return this.replaceField(field, level);
  }
  private replaceField(field: CavityField | null, level: number, packed?: Uint16Array) {
    this.ownedTexture?.dispose();
    this.ownedTexture = null;
    this.uniforms.uCavity.value = null;
    this.texels = undefined;
    this.field = field;
    this.uniforms.uCavityLevel.value = level;
    if (field) {
      // Half floats, not bytes: where a surface runs nearly along the level set (the pia at the cavity
      // mouth) 1/255 steps of the field cut its edge into teeth.
      const data = packed ?? new Uint16Array(field.values.length);
      if (!packed) for (let i = 0; i < data.length; i++) data[i] = THREE.DataUtils.toHalfFloat(Math.max(0, Math.min(1, field.values[i])));
      this.texels = undefined;
      const texture = new THREE.Data3DTexture(data, field.size[2], field.size[1], field.size[0]);
      texture.format = THREE.RedFormat;
      texture.type = THREE.HalfFloatType;
      texture.unpackAlignment = 1;
      texture.minFilter = texture.magFilter = THREE.LinearFilter;
      texture.needsUpdate = true;
      this.ownedTexture = this.uniforms.uCavity.value = texture;
      this.uniforms.uCavityOrigin.value.set(...field.origin);
      this.uniforms.uCavityStep.value = field.step;
    }
    this.uniforms.uCavityOn.value = !!field;
    const count = packed?.length ?? field?.values.length ?? 0;
    return {compared: 0, changed: count, upload: field ? 'new' : 'none', texels: count};
  }
  /** Native FIELD 6 changes. Positive distances stay below the .5 clip
   * level. Leave capacity around the opening for later strokes. */
  patchNative(changes:Map<number,Int8Array|null>,shape:readonly number[],reset:boolean){
    if(reset)this.set(null);
    if(!changes.size)return;
    const [,ny,nz]=shape;
    const xyz=(c:number)=>[Math.floor(c/(ny*nz)),Math.floor(c/nz)%ny,c%nz];
    const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
    for(const cell of changes.keys()){
      const p=xyz(cell);
      for(let a=0;a<3;a++){low[a]=Math.min(low[a],p[a]);high[a]=Math.max(high[a],p[a]+1);}
    }
    const held=this.field;
    if(!held)this.nativeCells=new Set();
    const live=this.nativeCells;
    let packed:Uint16Array|undefined;
    let field=held,base=held?.origin.map(x=>Math.round(x+.375))??[0,0,0];
    if(!held||low.some((x,a)=>x<=base[a]||high[a]>=base[a]+held.size[a]/4)){
      const end=high.map((v,a)=>Math.max(v+12,held?base[a]+held.size[a]/4:v));
      const old=base;
      base=low.map((v,a)=>Math.min(v-12,held?base[a]:v));
      const size=end.map((v,a)=>4*(v-base[a])) as Point3;
      // Avoid touching the empty padding or scanning the space between
      // distant cuts. Zero-initialised pages already match both formats.
      const length=size[0]*size[1]*size[2],origin=base.map(v=>v-.375) as Point3;
      if(live)packed=new Uint16Array(length);
      field=packed&&!useReference('native-cavity-dense')?
        new PackedClip(origin,size,packed):{values:new Float32Array(length),origin,size,step:.25};
      if(held&&live&&packed){
        const [,sy,sz]=held.size;
        // Preserve even samples outside the native range supplied by callers.
        const values=field instanceof PackedClip&&held instanceof PackedClip&&!held.mirror?undefined:field.values;
        for(const cell of live){
          if(changes.has(cell))continue;
          const [i,j,k]=xyz(cell);
          const from=4*((i-old[0])*sy*sz+(j-old[1])*sz+k-old[2]);
          const to=4*((i-base[0])*size[1]*size[2]+(j-base[1])*size[2]+k-base[2]);
          for(let a=0;a<4;a++)for(let b=0;b<4;b++)for(let c=0;c<4;c++){
            const index=from+(a*sy+b)*sz+c;
            const at=to+(a*size[1]+b)*size[2]+c;
            if(!values&&held instanceof PackedClip)packed[at]=held.data[index];
            else {
              const value=held.values[index];
              values![at]=value;
              packed[at]=THREE.DataUtils.toHalfFloat(Math.max(0,Math.min(1,value)));
            }
          }
        }
      }else if(held){
        const [dx,dy,dz]=old.map((v,a)=>4*(v-base[a]));
        const [sx,sy,sz]=held.size;
        for(let x=0;x<sx;x++)for(let y=0;y<sy;y++){
          const i=(x*sy+y)*sz;
          field.values.set(held.values.subarray(i,i+sz),((x+dx)*size[1]+y+dy)*size[2]+dz);
        }
      }
    }
    const texture=this.uniforms.uCavity.value;
    const data=field===held&&texture&&texture===this.ownedTexture?texture.image.data as Uint16Array:null;
    // A borrowed clip includes CPU values as well as the texture. A patch
    // inside the held bounds still needs private values before writing.
    if(held&&field===held&&!data)field={...held,values:held.values.slice()};
    const {size:[,sy,sz]}=field!;
    let values=field instanceof PackedClip?field.mirror:field!.values;
    let changed=0;
    for(const [cell,d] of changes){
      if(d)live?.add(cell);else live?.delete(cell);
      // -128 lies outside the engine range and clamps to the same texture
      // value as -127. Keep the original CPU value for such imported rows.
      if(!values&&d?.includes(-128))values=field!.values;
      const [x,y,z]=xyz(cell).map((v,a)=>4*(v-base[a]));
      for(let a=0;a<4;a++)for(let b=0;b<4;b++)for(let c=0;c<4;c++){
        const i=((x+a)*sy+y+b)*sz+z+c,value=d?Math.fround(.5-d[(a*4+b)*4+c]/254):0;
        if((values?values[i]:clipSample[(data??packed)![i]])===value)continue;
        if(values)values[i]=value;
        if(data)data[i]=THREE.DataUtils.toHalfFloat(value);
        if(packed)packed[i]=THREE.DataUtils.toHalfFloat(Math.max(0,Math.min(1,value)));
        changed++;
      }
    }
    if(!data||!texture)return this.replaceField(field,.5,packed);
    const lo=low.map((v,a)=>4*(v-base[a])).reverse() as Point3,hi=high.map((v,a)=>4*(v-base[a])).reverse() as Point3;
    const uploaded=changed&&textureBoxUpload?.(texture,lo,hi);
    if(changed&&!uploaded)texture.needsUpdate=true;
    this.texels=undefined;
    return {compared:changes.size*64,changed,upload:!changed?'none':uploaded?'box':'whole',texels:hi.reduce((n,v,a)=>n*(v-lo[a]),1)};
  }
  /** `inward`: test the point `probe` cells under the surface (the pia and the arachnoid lie on the brain's
   * boundary, half over the open space above, so their own position would not decide). */
  install(material: THREE.Material, sourceAttribute?: string, inward = false, levelScale = 1) {
    if (this.installed.has(material)) return;
    this.installed.add(material);
    const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
    const previousKey = material.customProgramCacheKey;
    const probe = inward && this.probe > 0 && !sourceAttribute;
    const gate = {value: true};
    this.gates.set(material, gate);
    material.onBeforeCompile = (shader, renderer) => {
      previous.call(material, shader, renderer);
      Object.assign(shader.uniforms, this.uniforms, {uCavityGate: gate});
      const attribute = sourceAttribute ? `attribute vec3 ${sourceAttribute};\n` : '';
      const rest = sourceAttribute ?? (probe ? 'position-uCavityProbe*normalize(normal)' : 'position');
      shader.vertexShader = attribute + 'uniform float uCavityProbe;varying vec3 vCavityRest;\n' +
        shader.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>\nvCavityRest=${rest};`);
      shader.fragmentShader = 'uniform bool uCavityOn;uniform bool uCavityGate;uniform highp sampler3D uCavity;uniform vec3 uCavityOrigin;uniform float uCavityStep;uniform float uCavityLevel;varying vec3 vCavityRest;\n' +
        shader.fragmentShader.replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
        if(uCavityOn&&uCavityGate){
          vec3 uvw=((vCavityRest-uCavityOrigin)/uCavityStep+.5).zyx/vec3(textureSize(uCavity,0));
          if(all(greaterThan(uvw,vec3(0.)))&&all(lessThan(uvw,vec3(1.)))&&texture(uCavity,uvw).r>uCavityLevel${levelScale === 1 ? '' : '*' + levelScale.toFixed(3)})discard;
        }`);
    };
    material.customProgramCacheKey = () => key + '/source-cavity-clip-v3/' + (sourceAttribute ?? (probe ? 'probe' : 'position')) + '/' + levelScale;
    material.needsUpdate = true;
    return () => {
      this.installed.delete(material);
      this.gates.delete(material);
      material.onBeforeCompile=previous;
      material.customProgramCacheKey=previousKey;
      material.needsUpdate=true;
    };
  }
  private readonly gates = new WeakMap<THREE.Material, {value: boolean}>();
  /** Switch the clip of one installed material (the registered pia under a material-boundary band is clipped by
   * geometry instead). */
  gate(material: THREE.Material, on: boolean) { const gate = this.gates.get(material); if (gate) gate.value = on; }
  gated(material: THREE.Material) { return this.gates.get(material)?.value !== false; }
  private readonly probePoint = [0, 0, 0];
  /** CPU equivalent for picking and audits; `normal` (rest, unit) applies the inward probe. */
  removed(voxel: readonly number[], normal?: readonly number[], levelScale = 1) {
    if (!this.field) return false;
    const p = normal && this.probe > 0 ? this.probePoint : voxel;
    if (normal && this.probe > 0) for (let a = 0; a < 3; a++) this.probePoint[a] = voxel[a] - this.probe * normal[a];
    return sampleCavity(this.field, p, this.texels) > this.level * levelScale;
  }
  dispose() { this.set(null); }
}

/** An already faired, modeled surface crossing the native cut. Clip the colour,
 * lamp depth and CPU pick at the same interpolated rest point. */
export function clipNativeSurface(mesh: THREE.Mesh, clip: CavityClip) {
  const material = mesh.material as THREE.Material;
  const depth = new THREE.MeshDepthMaterial({depthPacking: THREE.RGBADepthPacking});
  mesh.customDepthMaterial = depth;
  const release=clip.install(material,'nativeCutRest');
  clip.install(depth,'nativeCutRest');
  const raycast = mesh.raycast;
  mesh.raycast = function(ray, hits) {
    const start = hits.length;
    raycast.call(this, ray, hits);
    if (!clip.field || hits.length === start) return;
    const geometry = this.geometry, p = geometry.getAttribute('position'), rest = geometry.getAttribute('nativeCutRest');
    const tri = new THREE.Triangle(), weights = new THREE.Vector3();
    let end = start;
    for (let i = start; i < hits.length; i++) {
      const hit = hits[i], f = hit.face;
      if (f) {
        tri.setFromAttributeAndIndices(p, f.a, f.b, f.c);
        if (tri.getBarycoord(this.worldToLocal(hit.point.clone()), weights)) {
          tri.setFromAttributeAndIndices(rest, f.a, f.b, f.c);
          const point = tri.a.multiplyScalar(weights.x).addScaledVector(tri.b, weights.y).addScaledVector(tri.c, weights.z);
          if (clip.removed(point.toArray())) continue;
        }
      }
      hits[end++] = hit;
    }
    hits.length = end;
  };
  return () => {
    mesh.raycast = raycast;
    release?.();
    mesh.customDepthMaterial = undefined;
    depth.dispose();
  };
}

/** Discard drawn tissue over the engine's current vacancy (`sourceVacancyV1`). The test is made where
 * a fragment is DISPLAYED (after flap transport and the brain-shift display), on a smooth field of the
 * vacant cells, and only where the fragment's REST position lies on or beside removed tissue (a smooth
 * gate field of the removed cells): a natural pial surface over CSF far from any removal stays. Both
 * fields are smooth, so the withheld edge is a curve, not the triangles of the mesh. */
export class VacancyClip {
  readonly uniforms = {uVacancyOn: {value: false}, uVacancy: {value: null as THREE.Data3DTexture | null},
    uVacancyOrigin: {value: new THREE.Vector3()}, uVacancyStep: {value: 0.5},
    uVacancyGate: {value: null as THREE.Data3DTexture | null}, uVacancyGateOrigin: {value: new THREE.Vector3()}, uVacancyGateStep: {value: 0.5},
    uUnderPiaHidden: {value: false}};
  private readonly installed = new WeakSet<THREE.Material>();
  private texels?: Uint8Array;
  private gateTexels?: Uint8Array;
  field: CavityField | null = null;
  gate: CavityField | null = null;
  private static texture(field: CavityField) {
    const data = new Uint8Array(field.values.length);
    for (let i = 0; i < data.length; i++) data[i] = Math.round(255 * Math.max(0, Math.min(1, field.values[i])));
    const texture = new THREE.Data3DTexture(data, field.size[2], field.size[1], field.size[0]);
    texture.format = THREE.RedFormat;
    texture.type = THREE.UnsignedByteType;
    texture.unpackAlignment = 1;
    texture.minFilter = texture.magFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    return {texture, data};
  }
  set(field: CavityField | null, gate: CavityField | null = null) {
    const u = this.uniforms;
    u.uVacancy.value?.dispose(); u.uVacancyGate.value?.dispose();
    u.uVacancy.value = u.uVacancyGate.value = null;
    this.texels = this.gateTexels = undefined;
    this.field = field && gate ? field : null;
    this.gate = field && gate ? gate : null;
    if (this.field && this.gate) {
      const shown = VacancyClip.texture(this.field), near = VacancyClip.texture(this.gate);
      this.texels = shown.data; this.gateTexels = near.data;
      u.uVacancy.value = shown.texture; u.uVacancyGate.value = near.texture;
      u.uVacancyOrigin.value.set(...this.field.origin); u.uVacancyStep.value = this.field.step;
      u.uVacancyGateOrigin.value.set(...this.gate.origin); u.uVacancyGateStep.value = this.gate.step;
    }
    u.uVacancyOn.value = !!this.field;
  }
  /** `discardVacant` false: only the under-pia rule (brain surfaces, which the cavity field clips). */
  install(material: THREE.Material, discardVacant = true) {
    if (this.installed.has(material)) return;
    this.installed.add(material);
    const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
    material.onBeforeCompile = (shader, renderer) => {
      previous.call(material, shader, renderer);
      Object.assign(shader.uniforms, this.uniforms);
      // Rest position at <begin_vertex>; displayed position after every displacement (the brain
      // shift inserts its own before <project_vertex>).
      shader.vertexShader = 'varying vec3 vVacancyRest;varying vec3 vVacancyShown;\n' + shader.vertexShader
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvVacancyRest=position;')
        .replace('#include <clipping_planes_vertex>', `vVacancyShown=transformed-${VACANCY_PROBE_CELLS.toFixed(2)}*normalize(objectNormal);\n#include <clipping_planes_vertex>`);
      shader.fragmentShader = 'uniform bool uUnderPiaHidden;uniform bool uVacancyOn;uniform highp sampler3D uVacancy;uniform vec3 uVacancyOrigin;uniform float uVacancyStep;' +
        'uniform highp sampler3D uVacancyGate;uniform vec3 uVacancyGateOrigin;uniform float uVacancyGateStep;varying vec3 vVacancyRest;varying vec3 vVacancyShown;\n' +
        shader.fragmentShader.replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
        #ifdef UNDER_PIA
        if(uUnderPiaHidden){
          float near=0.;
          if(uVacancyOn){
            vec3 q=((vVacancyRest-uVacancyGateOrigin)/uVacancyGateStep+.5).zyx/vec3(textureSize(uVacancyGate,0));
            if(all(greaterThan(q,vec3(0.)))&&all(lessThan(q,vec3(1.))))near=texture(uVacancyGate,q).r;
          }
          if(near<${UNDER_PIA_GATE.toFixed(3)})discard;
        }
        #endif
        if(${discardVacant ? 'uVacancyOn' : 'false'}){
          vec3 g=((vVacancyRest-uVacancyGateOrigin)/uVacancyGateStep+.5).zyx/vec3(textureSize(uVacancyGate,0));
          vec3 uvw=((vVacancyShown-uVacancyOrigin)/uVacancyStep+.5).zyx/vec3(textureSize(uVacancy,0));
          if(all(greaterThan(g,vec3(0.)))&&all(lessThan(g,vec3(1.)))&&texture(uVacancyGate,g).r>${VACANCY_GATE_LEVEL.toFixed(2)}&&
            all(greaterThan(uvw,vec3(0.)))&&all(lessThan(uvw,vec3(1.)))&&texture(uVacancy,uvw).r>${CAVITY_LEVEL.toFixed(2)})discard;
        }`);
    };
    material.customProgramCacheKey = () => key + '/source-vacancy-clip-v3' + (discardVacant ? '' : '/under-pia-only');
    material.needsUpdate = true;
  }
  /** CPU equivalent of the under-pia rule: an outer white-matter or tumour fragment far from removal. */
  hiddenUnderPia(rest: readonly number[]) {
    return this.uniforms.uUnderPiaHidden.value && (!this.gate || sampleCavity(this.gate, rest, this.gateTexels) < UNDER_PIA_GATE);
  }
  /** CPU equivalent for picking and audits: the rest position of a fragment and its displayed
   * position probed `VACANCY_PROBE_CELLS` under the surface (`probe`). */
  removed(rest: readonly number[], shown: readonly number[]) {
    return !!this.field && !!this.gate && sampleCavity(this.gate, rest, this.gateTexels) > VACANCY_GATE_LEVEL &&
      sampleCavity(this.field, shown, this.texels) > CAVITY_LEVEL;
  }
  dispose() { this.set(null); }
}
/** The displayed test probes this far (cells) under the surface, along its outward normal: whether
 * the engine holds material just beneath it (a pia lies on the tissue's boundary, half over air). */
export const VACANCY_PROBE_CELLS = 0.5;
/** A displayed voxel point moved `VACANCY_PROBE_CELLS` under the surface along its interpolated normal. */
export function vacancyProbe(shown: THREE.Vector3, geometry: THREE.BufferGeometry, face: {a: number; b: number; c: number}, bary?: THREE.Vector3 | null) {
  const normal = geometry.getAttribute('normal') as THREE.BufferAttribute;
  const n = bary ? THREE.Triangle.getInterpolatedAttribute(normal, face.a, face.b, face.c, bary, new THREE.Vector3())
    : new THREE.Vector3().fromBufferAttribute(normal, face.a);
  if (n.lengthSq() < 1e-12) return shown.toArray();
  return shown.clone().addScaledVector(n.normalize(), -VACANCY_PROBE_CELLS).toArray();
}
