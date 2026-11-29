import * as THREE from 'three';
import type {MaterialSectionRequest, MaterialSectionResponse, SurgicalInteraction, SurgicalRegion} from '../surgical-types';
import {inverseAffine} from './coordinates.ts';
import type {Affine, Point3} from './coordinates';
import type {ViewerVolume} from './contracts';
import {paintSolidSection, sampleSection} from './operativeSection.ts';

const STEP_MM = 0.5, SIZE_MM = 170;

export type MaterialSectionStatus = 'hidden' | 'loading' | 'unavailable' | 'ready';
export interface MaterialSectionDisplayStatus {status:MaterialSectionStatus;unboundVesselSamples:number}
export type MaterialSectionClassification = 'solid' | 'open' | 'unresolved-vessel' | 'indeterminate' | 'outside';

/** Orient the section with the exterior side above the operative field. */
export function capAxes(normal: Point3, outward: Point3) {
  const n = new THREE.Vector3(...normal).normalize();
  const down = new THREE.Vector3(...outward).negate().projectOnPlane(n);
  if (down.length() < 0.2) down.set(...(Math.abs(n.z) > 0.9 ? [1, 0, 0] : [0, 0, 1]) as Point3).projectOnPlane(n);
  down.normalize();
  return {across: down.clone().cross(n).normalize().toArray(), down: down.toArray()};
}

/** Read the bounded raster only when its complete identity matches the displayed plane request. */
export function decodeSection(result: MaterialSectionResponse, request: MaterialSectionRequest,
  regions: readonly SurgicalRegion[], layers: ViewerVolume['compartments']): Uint16Array | null {
  if (result.status !== 'ready' || result.caseHash !== request.caseHash || result.sceneId !== request.sceneId ||
      result.stateId !== request.stateId || result.branchId !== request.branchId || result.position !== request.position ||
      result.frameIndex !== (request.frameIndex ?? null) || result.width !== request.plane.width ||
      result.height !== request.plane.height) return null;
  const plane = result.plane;
  if (!plane || plane.width !== result.width || plane.height !== result.height || plane.stepMm !== request.plane.stepMm ||
      (['origin', 'across', 'down'] as const).some(key => !Array.isArray(plane[key]) || plane[key].length !== 3 ||
        request.plane[key].some((value, i) => plane[key][i] !== value))) return null;
  const size = result.width * result.height;
  if (typeof result.regionIdsU16LE !== 'string' || result.regionIdsU16LE.length !== 4 * Math.ceil(size * 2 / 3)) return null;
  const bytes = atob(result.regionIdsU16LE);
  if (bytes.length !== size * 2) return null;
  const ids = new Map(regions.map(region => [region.id, layers.findIndex(layer => layer.name === region.name) + 1]));
  const labels = new Uint16Array(size);
  for (let i = 0; i < size; i++) {
    const id = bytes.charCodeAt(2 * i) | (bytes.charCodeAt(2 * i + 1) << 8);
    const label = ids.get(id);
    if (id && !label) return null;
    labels[i] = label ?? 0;
  }
  return labels;
}

function maskBit(mask:Uint8Array,index:number) { return (mask[index>>3] & (1<<(index&7)))!==0; }

/** A mask cannot mark solid pixels, exceed its section, or disagree with its coverage. */
export function decodeUnresolvedVessels(result:Extract<MaterialSectionResponse,{status:'ready'}>,labels:Uint16Array):Uint8Array|null|undefined {
  const encoded=result.unresolvedVesselMaskBitsLE,size=labels.length;
  if(encoded===undefined)return undefined;
  const length=Math.ceil(size/8);
  if(typeof encoded!=='string'||encoded.length!==4*Math.ceil(length/3))return null;
  try {
    const raw=atob(encoded);
    if(raw.length!==length)return null;
    const mask=Uint8Array.from(raw,character=>character.charCodeAt(0));
    let covered=0;
    for(let i=0;i<length*8;i++)if(maskBit(mask,i)){
      if(i>=size||labels[i]!==0)return null;
      covered++;
    }
    return covered>0&&covered===result.vascularCoverage?.unboundVesselSamples?mask:null;
  }catch{
    return null;
  }
}

/** A cut face through accepted solids. A bright scan never makes unowned space opaque. */
export class SectionCap {
  readonly mesh = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({
    side: THREE.DoubleSide, alphaTest: 0.5, toneMapped: false,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  }));
  status: MaterialSectionStatus = 'hidden';
  private wantedKey = '';
  private settledKey = '';
  private pending = false;
  private labels?: Uint16Array;
  private layers?: ViewerVolume['compartments'];
  private installed?: MaterialSectionRequest;
  private coverage?: Extract<MaterialSectionResponse,{status:'ready'}>['vascularCoverage'];
  private unresolvedVessels?: Uint8Array;

  constructor() {
    this.mesh.name = 'inspection-section-cap';
    this.mesh.visible = false;
    this.mesh.renderOrder = -1;
    this.mesh.frustumCulled = false;
  }

  update(plane: THREE.Plane | null, volume: ViewerVolume, rasAffine: Affine, centre: THREE.Vector3, outward: Point3,
    regions: readonly SurgicalRegion[], capability: SurgicalInteraction['materialSection'], refresh: () => void, fieldMm = SIZE_MM) {
    if (!plane || !capability || capability.identity.caseHash !== volume.caseHash) {
      this.status = plane ? 'unavailable' : 'hidden';
      this.mesh.visible = false;
      this.wantedKey = '';
      if (!this.labels) this.settledKey = '';
      return;
    }
    const {across, down} = capAxes(plane.normal.toArray() as Point3, outward);
    const a = new THREE.Vector3(...across), d = new THREE.Vector3(...down);
    // Inspect a narrower section at higher magnification so a small modeled
    // vessel bore can stay open at the same pixel scale as its rendered wall.
    const stepMm = fieldMm <= 12 ? .0625 : fieldMm <= 16 ? .125 : fieldMm < 34 ? .25 : STEP_MM;
    const widthMm = stepMm === STEP_MM ? SIZE_MM : Math.min(fieldMm * 2.8, stepMm * 400);
    const size = Math.ceil(widthMm / stepMm);
    const sizeMm = size * stepMm;
    const origin = centre.clone().addScaledVector(plane.normal, -plane.distanceToPoint(centre))
      .addScaledVector(a, -sizeMm / 2).addScaledVector(d, -sizeMm / 2).toArray() as Point3;
    const request: MaterialSectionRequest = {...capability.identity, plane: {origin, across, down, width: size, height: size, stepMm}};
    const key = JSON.stringify(request);
    this.wantedKey = key;
    if (key === this.settledKey) {
      this.status = this.labels ? 'ready' : 'unavailable';
      this.mesh.visible = !!this.labels;
      return;
    }
    this.mesh.visible = false;
    this.status = 'loading';
    if (this.pending) return;
    this.pending = true;
    void Promise.resolve().then(() => capability.read(request)).then(result => {
      if (this.wantedKey !== key) return;
      let labels = decodeSection(result, request, regions, volume.compartments);
      const unresolved = labels && result.status==='ready' ? decodeUnresolvedVessels(result,labels) : undefined;
      if(unresolved===null)labels=null;
      if (labels) this.install(request, volume, rasAffine, labels);
      this.labels = labels ?? undefined;
      this.installed = labels ? request : undefined;
      this.coverage = labels && result.status === 'ready' ? result.vascularCoverage : undefined;
      this.unresolvedVessels = unresolved ?? undefined;
      this.layers = volume.compartments;
      this.settledKey = key;
    }).catch(() => {
      if (this.wantedKey !== key) return;
      this.labels = undefined;
      this.installed = undefined;
      this.coverage = undefined;
      this.unresolvedVessels = undefined;
      this.settledKey = key;
    }).finally(() => {
      this.pending = false;
      if (this.wantedKey) refresh();
    });
  }

  layerAt(uv: THREE.Vector2 | undefined): string | null {
    const i = this.texelIndex(uv);
    return i === null || !this.labels ? null : this.layers?.[this.labels[i] - 1]?.name ?? null;
  }

  classificationAt(uv:THREE.Vector2|undefined):MaterialSectionClassification {
    const i=this.texelIndex(uv);
    if(i===null||!this.labels)return 'outside';
    if(this.labels[i])return 'solid';
    if(this.unresolvedVessels)return maskBit(this.unresolvedVessels,i)?'unresolved-vessel':'open';
    return this.coverage?.unboundVesselSamples===0?'open':'indeterminate';
  }

  rgbaAt(uv: THREE.Vector2 | undefined): number[] | null {
    const i = this.texelIndex(uv), data = (this.mesh.material.map?.image as {data?: unknown} | undefined)?.data;
    return i !== null && data instanceof Uint8ClampedArray ? Array.from(data.subarray(4 * i, 4 * i + 4)) : null;
  }

  private texelIndex(uv: THREE.Vector2 | undefined): number | null {
    const plane = this.inspection?.plane;
    if (!uv || !plane) return null;
    const {width, height} = plane;
    const x = THREE.MathUtils.clamp(Math.floor(uv.x * width), 0, width - 1);
    const y = THREE.MathUtils.clamp(Math.floor(uv.y * height), 0, height - 1);
    return y * width + x;
  }

  get inspection() { return this.mesh.visible ? this.installed : undefined; }
  get vascularCoverage() { return this.mesh.visible ? this.coverage : undefined; }

  private install(request: MaterialSectionRequest, volume: ViewerVolume, affine: Affine, labels: Uint16Array) {
    const sample = sampleSection(volume.compartments, volume.mri, volume.shape, inverseAffine(affine), request.plane, labels);
    const {origin, across, down, width, height, stepMm} = request.plane;
    const texture = new THREE.DataTexture(paintSolidSection(sample, volume.compartments), width, height, THREE.RGBAFormat);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.magFilter = THREE.NearestFilter;
    texture.minFilter = THREE.NearestFilter;
    texture.needsUpdate = true;
    const corner = (x: number, y: number) => origin.map((v, i) => v + stepMm * (x * width * across[i] + y * height * down[i]));
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute([...corner(0, 0), ...corner(1, 0), ...corner(1, 1), ...corner(0, 1)], 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
    geometry.setIndex([0, 1, 2, 0, 2, 3]);
    this.mesh.geometry.dispose();
    this.mesh.geometry = geometry;
    this.mesh.material.map?.dispose();
    this.mesh.material.map = texture;
    this.mesh.material.needsUpdate = true;
  }

  dispose() {
    this.wantedKey = '';
    this.mesh.geometry.dispose();
    this.mesh.material.map?.dispose();
    this.mesh.material.dispose();
  }
}
