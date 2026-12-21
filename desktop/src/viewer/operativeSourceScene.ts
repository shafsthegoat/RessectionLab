import {NativeWallLight} from './nativeWallLight.ts';
import {rimBlock} from './nativeFilmBlocks.ts';
import {siteLimit} from './cavityWallFinish.ts';
import {liquidJob,installLiquid} from './nativeLiquidJob.ts';
import {fluidRows,vectorRows} from './nativeFieldRows.ts';
import {NativeBandPose,type PoseInit,type PoseInput,type PoseReply,type GuardWall} from './nativeBandPose.ts';
import {nativeFirstSurface,useReference} from './referencePaths.ts';
import type {SourcePalette} from './operativeMaterial.ts';
import {episodeFieldTimingEnabled, measureEpisodeField} from './episodeFieldTiming.ts';
/** Source-resolution surfaces of a host rehearsal, drawn under the engine's state.
 *
 * The asset (`operative-source-surfaces.npz`) carries smooth skin, skull,
 * dura, cortex, white matter, tumour, vessel tube walls and tract streamlines
 * built from the source images, each vertex bound to the engine working cell
 * it lies in. This scene replaces the voxel-meshed drawing of those layers:
 *
 * - scalp, bone and dura vertices inside a body's outline move with that
 *   body's engine cells by the same per-cell rigid transforms the voxel flap
 *   uses (`ExposureBodyTransport`), split along the outline with a narrow kerf
 *   and closed by a wall between the outer and inner surfaces;
 * - accepted bone removal clips the bound outer and inner tables in their
 *   original material frame. Surviving cortical and diploic cut faces stay
 *   attached to their stationary or transported side;
 * - removed cells (and CUSA's pending fraction) clip the brain, tumour and
 *   vessel surfaces through a smooth half-cell field, and its 0.5 level is
 *   drawn as the cavity wall where the remaining material supports it.
 *
 * Display only: the engine keeps cells, counts and picking; a pick on these
 * surfaces resolves to a retained engine cell bound to the visible surface. */
import * as THREE from 'three';
import type {OperativeSourceAsset, SourceBodyName, SourceOutline, SourceSurface} from '../operative-source-surfaces';
import type {SourcePialBoundaryView} from '../operative-source-surfaces';
import {episodePialMoves, largeEpisodePialEdit, updateEpisodePialRanges, type EpisodePialPacket,
  type EpisodePialRequest, type EpisodePialResult} from './episodePialRows.ts';
import {bindProbeBounds,markSheetProbeEdits} from './sourcePickingBvh.ts';
import {applyMovedVertices, containMovedVertices, updatePialTarget, vertexFaceAdjacency, type VertexAdjacency} from './incrementalVertexUpdate.ts';
import {updateIndexedVertexNormals} from './surfaceNormals.ts';
import type {OperativeExposureBody} from '../operative-exposure-types';
import type {SurgicalView} from '../surgical-types';
import type {Affine, Point3, Shape3} from './coordinates';
import {ExposureBodyTransport} from './exposureBodySurface.ts';
import {bodyIsDisplaced, sourceCenter, sourceVoxel} from './exposureAnatomy.ts';
import {placeInSourceFrame} from './sceneGeometry.ts';
import {tractColor} from './tractDisplay.ts';
import {bindToBody, clipSheet, compactPart, directionToVoxel, fillSmallHoles, foldVertices, hingeFoldProfile, kerfWall, normalsToVoxel, PlanarLoop, partAttribute, rasToVoxel, sheetEdgeWall, splitSheet, transportVertices, voxelToRas,
  type BodyBinding, type HingeFold, type MeshPart} from './sourceSurfaceGeometry.ts';
import {NativeHeatFinish, boneSurfaceFinish, cutFaceFinish, duraSheetFinish, type CutFaceKind} from './sourceCutFace.ts';
import {POOL_SURFACE_MIN_CELLS,WET_COAT_REACH,type LazyFluidFloor,type WetFloorBuffer} from './surgicalFieldOptics.ts';
import {WallLining} from './wallLining.ts';
import {bleedingFilms, cavityDepths, cavityMouthTop, cavityWallFinish, type OozeSite} from './cavityWallFinish.ts';
import {TissueClassField, wallTissueAttributes} from './cavityTissue.ts';
import {ScalpIncision} from './scalpIncision.ts';
import {alignChain, contourChains, orientTriangles, smoothContour, triangulatePolygon, zipper} from './boneCutMesh.ts';
import type {VesselLumenSegment} from './operativeVesselLumen';
import {NativeVesselBatches} from './nativeVesselBatches.ts';
import {buildVesselMotion,vesselFacesByPath,vesselWallOwner,type VesselMotionBuffers,type VesselMotionPlan,type VesselMotionSource} from './sourceMotionGeometry.ts';
import {detachedVesselEstimates,vacatedVesselEstimate,type DetachedVesselEstimate} from './sourceVesselEstimates.ts';
import {cavityField, cavitySurface, cavityWallField, columnCutField, flapKerfField, distanceToRemovedBoundary, relaxCavityWall, removalOccupancy, sampleCavity, CAVITY_LEVEL, CAVITY_STEP, type CavityField} from './sourceCavityField.ts';
import {sameArray} from './surgicalDisplayInputs.ts';
import {unchangedFields} from './incrementalAdmission.ts';
import {OPENING_CELLS, OPENING_PIA_DEPTH, SDF_CLAMP} from './removalFieldWall.ts';
import {FieldClipVolume, FieldWallGeometry, type ChunkVertices} from './fieldWallGeometry.ts';
import {FieldWallCore, type CoreResult, type FieldCoreInit, type FieldCoreUpdate} from './fieldWallCore.ts';
import {nativeResetBands,nativeBandEdits,hasBandRows,labelBoundaryRow,materialBoundaryOf, type MaterialBoundaryRow, type MaterialBoundaryView} from './materialBoundarySurface.ts';
import {headKind, type HeadSheet, type HeadCut, type HeadSource} from './nativeHeadBand.ts';
import {NativeDisplacement,syncNativeTile} from './nativeDisplacement.ts';
import {NativeCorticalMotion} from './nativeCorticalMotion.ts';
import {movedDestinations, displacementKeys, invertAffine, nativeHeatBox, NO_TISSUE, nativeBodyCells, nativeBodyPoses, NativeDeformation, DeformationIndex, nativePose, nativeRestCentre, nativeWounds, poseNativeGeometry, REST_NORMAL, REST_POSITION, type NativePose, type Vec3 as NativeVec3} from './nativeWorld.ts';
import {RimReader} from './nativeRimSlots.ts';
import {MaterialBandCore, type MaterialBandEdit, type MaterialBandInit, type MaterialBandRequest, type MaterialBandResult} from './materialBoundaryCore.ts';
import {hidePialTriangles, materialWallGeometry, reuseNativeWallBuffers, poseMaterialWallInPlace, posePialPatch, posePialWeldInPlace, wallPoseInput,
  type EpisodeWallPoseRequest, type MaterialWallPose, type PialSource} from './materialBoundaryDisplay.ts';
import {foldField, PialAppearance} from './pialAppearance.ts';
import {sampleBrainShiftGrid, type BrainShiftDisplay, type BrainShiftGrid} from './brainShiftField.ts';
import {CUT_WALL_MOTION, CUT_WALL_NORMAL, CutBoundaryTransport, CutWallDisplay, RestCutSupportIndex, installCutWallMesh, interimCutWallMotion} from './cutBoundaryTransport.ts';
import type {InspectionSurface} from './cutInspection.ts';
import type {FluidFloorSource,FluidFloorTriangle,FluidFloorVertex} from './supportedFluidFilm.ts';

export type SourceRole = 'surface' | 'registered-pia' | 'vessel' | 'cavity' | 'wall' | 'underside';
/** `view.cusaV4.removalFieldV1` as the renderer reads it (see docs/cusa-contact-model.md). */
export type RemovalFieldView = {cells: Record<string, number[]>; emptied?: number[]; declaration?: {subSamplesPerAxis?: number}};
export type SourceMaterialFactory = (layer: string, kind: string, role: SourceRole) => THREE.MeshStandardMaterial;

/** Vessel colours by the asset's segment kind. A tube the asset could not classify
 * keeps the label UNKNOWN but is drawn in a muted red-violet, distinct from
 * classified arteries (red) and veins (blue), so the cortical vessels stay visible. */
export const SOURCE_VESSEL_COLORS = {artery: '#b33a2e', vein: '#3f4f86', unknown: '#8a4560'} as const;
/** Kerf half-widths (mm) on each side of a body outline once the body has moved.
 * The scalp's is the wound edge's retraction: skin tension opens an incision. The bone's kerf is the
 * engine's removed bone (`columnCutField`), so its sheets split exactly at the outline and the cut clips them. */
export const KERF_HALF_MM: Record<SourceBodyName, number> = {scalp: 1.1, bone: 0, dura: 0.3};
/** The fixed scalp edge slopes: its skin retracts this much more than its galea (mm). */
export const SCALP_GAPE_BEVEL_MM = 0.8;
/** Assumed dural membrane thickness drawn on its cut edge (mm), when the asset gives none. */
export const DURA_THICKNESS_MM = 0.6;
const SEAM_COLORS: Record<SourceBodyName, string> = {scalp: '#5d2420', bone: '#5e5040', dura: '#6e3a36'};
const PLANNED_COLOR = '#4b2f78';
const STATIC_SHADOWLESS = new Set(['white', 'skullInner', 'skin', 'skullOuter']);
/** Display-only inward offset (mm) of the surfaces that lie under the pia: where the source cortical
 * ribbon is thinner than the pia's registration band, white matter and the generated tumour would poke
 * through the pial surface as pale ovals. Their cut faces are the cavity wall, not these surfaces. */
export const UNDER_PIA_SURFACES = new Set(['source-surface:tumourRim', 'source-surface:tumourCore']);
/** Gate level (removed-tissue field) below which an outer white or tumour fragment is not drawn. */
export const UNDER_PIA_GATE = 0.02;
export const UNDER_PIA_INSET_MM: Partial<Record<string, number>> = {white: 0.6, tumourRim: 0.6, tumourCore: 0.6};
/** Display-only outward offset of the assumed dura sheet (mm): clears the cortical vessels lying on the pia. */
export const DURA_DISPLAY_LIFT_MM = 0.2;

type Piece = {mesh: THREE.Mesh; layer: string; kind: string; cells: Int32Array; group: 'brain' | 'vessel' | 'head'};
type VesselScenePlan = VesselMotionPlan & {
  source:VesselMotionSource; baseKey:string; key:string; maskKey:string; hasDeclaration:boolean;
  replacedPaths:Set<number>; lostPaths:Set<number>; suppressedSpans:Map<number,Set<number>>; unresolvedSpans:Map<number,Set<number>>;
  exteriorPaths:Set<number>; geometryKeys:Map<number,string>;
};
type VesselExteriorDisplay = NonNullable<VesselMotionBuffers['exterior']> & {
  path:number; base?:Uint16Array|Uint32Array; masked:DetachedVesselEstimate[];
  candidates?:{owner:Uint16Array; estimates:DetachedVesselEstimate[]};
};
export type PreparedSceneVessels = {plan:VesselScenePlan; walls:VesselMotionBuffers[]};
/** The engine's current vacancy in a box of cells (`sourceVacancyV1`), decoded once per state. */
export type DecodedVacancy = {stateId: string; low: Point3; shape: Shape3; vacant: Uint8Array};
export type SourceVacancyPacket = NonNullable<SurgicalView['sourceVacancyV1']>;

/** Decode `sourceVacancyV1` (alternating LEB128 run lengths, first run occupied, C order).
 * Returns null for a malformed packet, a box outside the grid or runs not covering the box. */
export function decodeSourceVacancy(packet: SourceVacancyPacket | undefined, grid: Shape3): DecodedVacancy | null {
  if (!packet || packet.schema !== 'resectionlab.source-vacancy.v1') return null;
  const {low, shape} = packet;
  if (!Array.isArray(low) || !Array.isArray(shape) || low.length !== 3 || shape.length !== 3 ||
    low.some((x, i) => !Number.isSafeInteger(x) || x < 0 || !Number.isSafeInteger(shape[i]) ||
      shape[i] <= 0 || x + shape[i] > grid[i]) || typeof packet.vacantRunsLE128 !== 'string') return null;
  const cells = shape[0] * shape[1] * shape[2];
  let bytes: string;
  try { bytes = atob(packet.vacantRunsLE128); } catch { return null; }
  const vacant = new Uint8Array(cells);
  let at = 0, value = 0, shift = 0, run = 0;
  for (let i = 0; i < bytes.length; i++) {
    const byte = bytes.charCodeAt(i);
    value += (byte & 0x7f) * 2 ** shift;
    shift += 7;
    if (byte & 0x80) { if (shift > 35) return null; continue; }
    if (at + value > cells) return null;
    if (run & 1) vacant.fill(1, at, at + value);
    at += value; run++; value = 0; shift = 0;
  }
  if (shift || at !== cells) return null;
  return {stateId: packet.stateId, low: [low[0], low[1], low[2]], shape: [shape[0], shape[1], shape[2]], vacant};
}
type Flap = {
  piece: Piece; restRas: Float32Array; restNormalsRas: Float32Array | null; restVoxel: Float32Array; binding: BodyBinding;
  primary: Int32Array; reach: number; baseIndex: Uint32Array; goneIds?: number[];
};
type BodyDisplay = {
  intact: Piece[]; fixed: Piece[]; flaps: Flap[]; built: boolean;
  transport?: ExposureBodyTransport; members?: string; displaced: boolean; fold?: HingeFold;
  lines: THREE.Group; lineKey?: string;
};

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
    return {compared: 0, changed: field?.values.length ?? 0, upload: field ? 'new' : 'none', texels: field?.values.length ?? 0};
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
      const values=new Float32Array(size[0]*size[1]*size[2]);
      field={values,origin:base.map(v=>v-.375) as Point3,size,step:.25};
      // Avoid touching the empty padding or scanning the space between
      // distant cuts. Zero-initialised pages already match both formats.
      if(live)packed=new Uint16Array(values.length);
      if(held&&live&&packed){
        const [,sy,sz]=held.size;
        for(const cell of live){
          if(changes.has(cell))continue;
          const [i,j,k]=xyz(cell);
          const from=4*((i-old[0])*sy*sz+(j-old[1])*sz+k-old[2]);
          const to=4*((i-base[0])*size[1]*size[2]+(j-base[1])*size[2]+k-base[2]);
          for(let a=0;a<4;a++)for(let b=0;b<4;b++)for(let c=0;c<4;c++){
            const value=held.values[from+(a*sy+b)*sz+c];
            const at=to+(a*size[1]+b)*size[2]+c;
            values[at]=value;
            packed[at]=THREE.DataUtils.toHalfFloat(Math.max(0,Math.min(1,value)));
          }
        }
      }else if(held){
        const [dx,dy,dz]=old.map((v,a)=>4*(v-base[a]));
        const [sx,sy,sz]=held.size;
        for(let x=0;x<sx;x++)for(let y=0;y<sy;y++){
          const i=(x*sy+y)*sz;
          values.set(held.values.subarray(i,i+sz),((x+dx)*size[1]+y+dy)*size[2]+dz);
        }
      }
    }
    const texture=this.uniforms.uCavity.value;
    const data=field===held&&texture&&texture===this.ownedTexture?texture.image.data as Uint16Array:null;
    // A borrowed clip includes CPU values as well as the texture. A patch
    // inside the held bounds still needs private values before writing.
    if(held&&field===held&&!data)field={...held,values:held.values.slice()};
    const {size:[,sy,sz],values}=field!;
    let changed=0;
    for(const [cell,d] of changes){
      if(d)live?.add(cell);else live?.delete(cell);
      const [x,y,z]=xyz(cell).map((v,a)=>4*(v-base[a]));
      for(let a=0;a<4;a++)for(let b=0;b<4;b++)for(let c=0;c<4;c++){
        const i=((x+a)*sy+y+b)*sz+z+c,value=d?Math.fround(.5-d[(a*4+b)*4+c]/254):0;
        if(values[i]===value)continue;
        values[i]=value;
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
/** Gate level of the removed-tissue field (σ 0.6 cell): about a cell beyond the removed boundary. */
export const VACANCY_GATE_LEVEL = 0.12;
/** Taubin rounds of the cavity wall: enough to round a cut's corners to the half-cell bound. */
export const CAVITY_RELAX_ROUNDS = 24;
/** Depth (cells) under themselves at which the pia and the arachnoid are tested against the cavity field
 * (0: at their own position; the field already includes the open space over the cut, so it crosses the
 * pia at the mouth and the pial edge and the wall's top are one curve). */
export const CAVITY_PIA_PROBE_CELLS = 0;
/** Arachnoid membrane left as an island by the cavity clip below this area (mm²) is not drawn (`openArachnoid`). */
export const ARACHNOID_ISLAND_MM2 = 6;
/** In-plane low-pass of the removed bone columns whose iso-line cuts the skull tables, and the arc-length
 * σ (mm) over which the cut edge is smoothed along the table (vertices slide along their own edges). */
export const BONE_TABLE_CUT_SIGMA_CELLS = 0.7, BONE_RIM_SMOOTH_MM = 1.5;
/** Cells a lifted bone flap's vertex may lie from the flap's own cells and still move with it (its edge
 * is the rim's contour, a kerf and a sloped vault away). */
export const BONE_FLAP_BIND_REACH = 10;
/** Cells of open space outside the brain over a removed brain cell that join the cavity field. */
export const CAVITY_OPENING_CELLS = OPENING_CELLS;
/** White matter and tumour surfaces are clipped at this fraction of the cavity level, so their cut edge
 * lies just behind the wall (they never peek past the pial edge at the mouth). */
export const CAVITY_INSIDE_LEVEL_SCALE = 0.7;
/** Smoothing (cells) of the displayed vacancy and of the removed-tissue gate. */
export const VACANCY_SIGMA_CELLS = 0.5;
/** Step (cells) from a bone table surface into its bone for the clip coordinate. */
export const BONE_BIND_STEP = 0.6;
export const VACANCY_GATE_SIGMA_CELLS = 0.6;

/** RGBA vertex colours (white) whose alpha rises from 0 on a mesh's open boundary to 1 at `rings` edges in. */
export function edgeFade(triangles: Uint32Array, count: number, rings: number) {
  const neighbours: number[][] = Array.from({length: count}, () => []), uses = new Map<string, number>();
  for (let t = 0; t < triangles.length; t += 3) for (let k = 0; k < 3; k++) {
    const a = triangles[t + k], b = triangles[t + (k + 1) % 3], key = a < b ? a + ',' + b : b + ',' + a;
    uses.set(key, (uses.get(key) ?? 0) + 1); neighbours[a].push(b);
  }
  const ring = new Int32Array(count).fill(-1), queue: number[] = [];
  for (const [key, n] of uses) if (n === 1) for (const v of key.split(',').map(Number)) if (ring[v] < 0) { ring[v] = 0; queue.push(v); }
  for (let head = 0; head < queue.length; head++) {
    const v = queue[head];
    if (ring[v] >= rings) continue;
    for (const u of neighbours[v]) if (ring[u] < 0) { ring[u] = ring[v] + 1; queue.push(u); }
  }
  const out = new Float32Array(4 * count).fill(1);
  for (let v = 0; v < count; v++) out[4 * v + 3] = ring[v] < 0 ? 1 : Math.min(1, ring[v] / rings);
  return out;
}

/** Average a per-vertex attribute over mesh neighbours `rounds` times (no band steps per cell). */
/** Whether a hit on a bone cut wall falls outside the vault (above the outer or below the inner table),
 * where the cut-face shader discards it. */
export function outsideVault(mesh: THREE.Mesh, hit: THREE.Intersection) {
  const depth = mesh.geometry.getAttribute('cutDepth') as THREE.BufferAttribute | undefined, total = mesh.geometry.getAttribute('cutTotal') as THREE.BufferAttribute | undefined;
  if (!depth || !total || !hit.face || !hit.barycoord || (mesh.material as THREE.Material).userData.cutFace !== 'bone') return false;
  const {a, b, c} = hit.face, w = hit.barycoord;
  const d = depth.getX(a) * w.x + depth.getX(b) * w.y + depth.getX(c) * w.z, t = total.getX(a) * w.x + total.getX(b) * w.y + total.getX(c) * w.z;
  return d < 0 || d > t;
}

/** Per cavity wall vertex: how far it may be drawn (≥ 0 drawn), from its signed depth under the pia
 * (cells, positive inside the brain, along the nearest pial vertex's normal). The cavity field continues
 * through the pia into the opening, so the wall is drawn up to the pia and the pial edge (the same field,
 * the same level) meets its top. Where it faces outward it is held `CAVITY_PIA_PROBE_CELLS` deeper (0 by
 * default). Without a pia within 2.5 cells (deep inside) it is drawn. */
export function cavityWallKeep(positions: Float32Array, normals: Float32Array, pialPositions: Float32Array, pialNormals: Float32Array,
  index = bucketPoints(pialPositions, 1.5)) {
  const count = positions.length / 3, keep = new Float32Array(count).fill(4);
  const p = new THREE.Vector3(), q = new THREE.Vector3(), n = new THREE.Vector3();
  for (let v = 0; v < count; v++) {
    p.fromArray(positions, 3 * v);
    const i = index.nearest(p, 2.5);
    if (i < 0) continue;
    q.fromArray(pialPositions, 3 * i); n.fromArray(pialNormals, 3 * i).normalize();
    const depth = q.sub(p).dot(n);
    const facing = normals[3 * v] * n.x + normals[3 * v + 1] * n.y + normals[3 * v + 2] * n.z;
    const t = Math.max(0, Math.min(1, (facing - .3) / .5));
    keep[v] = depth - CAVITY_PIA_PROBE_CELLS * t * t * (3 - 2 * t);
  }
  return keep;
}

/** A table sheet relaxed around a cut field's box (Laplacian, `TABLE_RELAX_ROUNDS` rounds), the step tapering from 1 well
 * inside the box to 0 four cells outside it; the sheet's adjacency is cached on `base`. */
const TABLE_RELAX_ROUNDS = 20, TABLE_RELAX_PASS = [.5];
function relaxTableAround(base: {positions: Float32Array; indices: ArrayLike<number>; adjacency?: {offsets: Int32Array; list: Int32Array}}, field: CavityField) {
  const n = base.positions.length / 3;
  if (!base.adjacency) {
    const degree = new Int32Array(n + 1), I = base.indices;
    for (let t = 0; t < I.length; t++) degree[I[t] + 1] += 2;
    for (let v = 0; v < n; v++) degree[v + 1] += degree[v];
    const list = new Int32Array(degree[n]), fill = degree.slice(0, n);
    for (let t = 0; t + 2 < I.length; t += 3) for (let k = 0; k < 3; k++) {
      const a = I[t + k], b = I[t + (k + 1) % 3], c = I[t + (k + 2) % 3];
      list[fill[a]++] = b; list[fill[a]++] = c;
    }
    base.adjacency = {offsets: degree, list};
  }
  const {offsets, list} = base.adjacency, P = Float32Array.from(base.positions);
  const lo = field.origin, hi = field.size.map((m, a) => field.origin[a] + (m - 1) * field.step), margin = 4;
  const weight = new Float32Array(n), active: number[] = [];
  for (let v = 0; v < n; v++) {
    const d = Math.min(...[0, 1, 2].map(a => Math.min(P[3 * v + a] - (lo[a] - margin), (hi[a] + margin) - P[3 * v + a])));
    if (d <= 0) continue;
    weight[v] = Math.min(1, d / margin); active.push(v);
  }
  const step = new Float32Array(3 * n);
  for (let r = 0; r < TABLE_RELAX_ROUNDS; r++) for (const factor of TABLE_RELAX_PASS) {
    for (const v of active) {
      const from = offsets[v], to = offsets[v + 1];
      if (to <= from) continue;
      let x = 0, y = 0, z = 0;
      for (let k = from; k < to; k++) { const u = list[k]; x += P[3 * u]; y += P[3 * u + 1]; z += P[3 * u + 2]; }
      const m = to - from, f = factor * weight[v];
      step[3 * v] = f * (x / m - P[3 * v]); step[3 * v + 1] = f * (y / m - P[3 * v + 1]); step[3 * v + 2] = f * (z / m - P[3 * v + 2]);
    }
    for (const v of active) { P[3 * v] += step[3 * v]; P[3 * v + 1] += step[3 * v + 1]; P[3 * v + 2] += step[3 * v + 2]; }
  }
  return P;
}

/** In-plane signed distance (cells) inside the band within `reach` cells of a column of the set (columns
 * keyed x·ny + y): positive within the band, zero on its edge, sampled bilinearly from a node grid so the
 * band's edge is a smooth curve (union of discs), not cell steps. The kerf beside the flap is at most three
 * cells wide; the band stops short of the far side of a burr hole. */
export function columnBand(columns: ReadonlySet<number>, ny: number, reach = 3) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const c of columns) { const x = Math.floor(c / ny), y = c - x * ny; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const pad = reach + 2, ox = x0 - pad, oy = y0 - pad, w = x1 - x0 + 2 * pad + 1, h = y1 - y0 + 2 * pad + 1, far = reach + 1;
  const grid = new Float32Array(w * h).fill(-far);
  if (!columns.size) return () => -far;
  for (const c of columns) {
    const cx = Math.floor(c / ny) - ox, cy = c - Math.floor(c / ny) * ny - oy;
    for (let a = -far; a <= far; a++) for (let b = -far; b <= far; b++) {
      const i = cx + a, j = cy + b;
      if (i < 0 || j < 0 || i >= w || j >= h) continue;
      const d = reach - Math.hypot(a, b);
      if (d > grid[i * h + j]) grid[i * h + j] = d;
    }
  }
  return (x: number, y: number) => {
    const u = x - ox, v = y - oy, i = Math.floor(u), j = Math.floor(v);
    if (i < 0 || j < 0 || i + 1 >= w || j + 1 >= h) return -far;
    const fu = u - i, fv = v - j, g = (a: number, b: number) => grid[(i + a) * h + j + b];
    return (g(0, 0) * (1 - fu) + g(1, 0) * fu) * (1 - fv) + (g(0, 1) * (1 - fu) + g(1, 1) * fu) * fv;
  };
}

/** Nearest-point lookup in a bucket grid of voxel points (bucket edge `size` cells, numeric keys). */
export function bucketPoints(points: Float32Array, size = 2) {
  const key = (x: number, y: number, z: number) => ((x + 512) * 1024 + (y + 512)) * 1024 + (z + 512);
  const lists = new Map<number, number[]>();
  for (let i = 0; i < points.length / 3; i++) {
    const k = key(Math.floor(points[3 * i] / size), Math.floor(points[3 * i + 1] / size), Math.floor(points[3 * i + 2] / size));
    const list = lists.get(k);
    if (list) list.push(i); else lists.set(k, [i]);
  }
  const buckets = new Map<number, Int32Array>();
  for (const [k, list] of lists) buckets.set(k, Int32Array.from(list));
  return {
    /** Indices of all points within `reach` cells. */
    within(p: THREE.Vector3, reach: number) {
      const out: number[] = [], r2 = reach * reach;
      const lo = [Math.floor((p.x - reach) / size), Math.floor((p.y - reach) / size), Math.floor((p.z - reach) / size)];
      const hi = [Math.floor((p.x + reach) / size), Math.floor((p.y + reach) / size), Math.floor((p.z + reach) / size)];
      for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) for (let z = lo[2]; z <= hi[2]; z++) {
        const list = buckets.get(key(x, y, z));
        if (!list) continue;
        for (let k = 0; k < list.length; k++) {
          const i = 3 * list[k], dx = points[i] - p.x, dy = points[i + 1] - p.y, dz = points[i + 2] - p.z;
          if (dx * dx + dy * dy + dz * dz <= r2) out.push(list[k]);
        }
      }
      return out;
    },
    /** Index of the nearest point within `reach` cells, or -1. */
    nearest(p: THREE.Vector3, reach: number) {
      const lo = [Math.floor((p.x - reach) / size), Math.floor((p.y - reach) / size), Math.floor((p.z - reach) / size)];
      const hi = [Math.floor((p.x + reach) / size), Math.floor((p.y + reach) / size), Math.floor((p.z + reach) / size)];
      let best = reach * reach, found = -1;
      for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) for (let z = lo[2]; z <= hi[2]; z++) {
        const list = buckets.get(key(x, y, z));
        if (!list) continue;
        for (let n = 0; n < list.length; n++) {
          const i = 3 * list[n], dx = points[i] - p.x, dy = points[i + 1] - p.y, dz = points[i + 2] - p.z, d = dx * dx + dy * dy + dz * dz;
          if (d < best) { best = d; found = list[n]; }
        }
      }
      return found;
    },
  };
}

function smoothAttribute(values: Float32Array, indices: Uint32Array, rounds: number) {
  const n = values.length, sum = new Float32Array(n), count = new Float32Array(n);
  for (let r = 0; r < rounds; r++) {
    sum.fill(0); count.fill(0);
    for (let t = 0; t < indices.length; t += 3) for (let k = 0; k < 3; k++) {
      const a = indices[t + k], b = indices[t + (k + 1) % 3];
      sum[a] += values[b]; count[a]++; sum[b] += values[a]; count[b]++;
    }
    for (let v = 0; v < n; v++) if (count[v]) values[v] = .5 * values[v] + .5 * sum[v] / count[v];
  }
}

/** The cut-face kind of a tumour region on the cavity wall. The core reads as lesion tissue; the
 * infiltrating rim keeps a near-brain tone because an infiltrating margin is not visible to the eye
 * (`CAVITY_TUMOUR_PROVENANCE`). The tumour is generated, not imaged. */
/** The bone left under each cut column (grid third axis = the exterior normal), outside the flap's own
 * cells. `through`: columns with no engine bone left under the cut (the display opens them a little
 * below the last removed cell, so the smooth inner table does not show as flecks). `remnants`: a single
 * fixed cell left under the cut, which the display opens through once the flap is free. Columns of the
 * flap itself are left alone (the bone clip also travels with the flap). */
export function boneCutColumns(removed: ReadonlySet<number>, flapCells: readonly number[], owner: Uint16Array,
  boneRegions: ReadonlySet<number>, [, , nz]: Shape3, outwardZ: number) {
  const flap = new Set(flapCells), inward = outwardZ > 0 ? -1 : 1, deepest = new Map<number, number>();
  const flapColumns = new Set(flapCells.map(cell => Math.floor(cell / nz)));
  // The innermost removed cell of each cut column; the remnant is the bone run just inside it.
  for (const cell of removed) {
    const column = Math.floor(cell / nz), z = cell % nz, best = deepest.get(column);
    if (flapColumns.has(column)) continue;
    if (best === undefined || (z - best) * inward > 0) deepest.set(column, z);
  }
  const through = new Set<number>(), remnants: number[] = [];
  for (const [column, z0] of deepest) {
    const left: number[] = [];
    for (let z = z0 + inward; z >= 0 && z < nz && left.length < 2; z += inward) {
      const cell = column * nz + z;
      if (removed.has(cell) || flap.has(cell)) continue;
      if (!boneRegions.has(owner[cell])) break;
      left.push(cell);
    }
    if (!left.length) through.add(column);
    else if (left.length === 1) remnants.push(left[0]);
  }
  return {through, remnants};
}

/** Shown when a view carries active ooze sites but no ooze-only rate (`vesselBleedingV1.oozeRateMm3PerSecond`). */
export const OOZE_RATE_MISSING_NOTE = 'Bed ooze: this state predates the engine\'s ooze-only rate; active ooze sites are ' +
  'drawn without a film because the recorded field rate also holds vessel-wound flow.';

/** The bed-ooze rate shared among active ooze sites (mm³/s), or null with a note when the view lacks it.
 * `rateMm3PerSecond` sums wound and ooze flow and is never used for ooze sites. */
export function oozeFieldRate(bleeding: SurgicalView['vesselBleedingV1'] | undefined): {rate: number | null; note: string | null} {
  const rate = (bleeding as {oozeRateMm3PerSecond?: unknown} | undefined)?.oozeRateMm3PerSecond;
  return typeof rate === 'number' && Number.isFinite(rate) && rate >= 0 ? {rate, note: null} : {rate: null, note: OOZE_RATE_MISSING_NOTE};
}

export function cavityTumourKind(name: string) { return /core/i.test(name) ? 'tumorCore' : 'tumorRim'; }
export const CAVITY_TUMOUR_PROVENANCE = 'Cavity wall: colour of the tissue at the cut from the engine label just inside the wall (cortex grey matter, white matter, ' +
  'generated tumour rim and core, vessel), the labels smoothed (sigma 0.8 cell) and sharpened so a boundary is drawn where the label boundary lies, about 0.4 mm wide; ' +
  'the generated tumour is not imaged and its optical appearance is assumed.';

function geometryOf(positions: Float32Array, normals: Float32Array, indices: Uint32Array, dynamic = false) {
  const g = new THREE.BufferGeometry();
  const p = new THREE.BufferAttribute(positions, 3), n = new THREE.BufferAttribute(normals, 3);
  if (dynamic) { p.setUsage(THREE.DynamicDrawUsage); n.setUsage(THREE.DynamicDrawUsage); }
  g.setAttribute('position', p);
  g.setAttribute('normal', n);
  g.setIndex(new THREE.BufferAttribute(indices, 1));
  g.computeBoundingSphere();
  g.computeBoundingBox();
  return g;
}

function cellsOfPart(part: MeshPart, cells: Int32Array) {
  const out = new Int32Array(part.source.length);
  for (let i = 0; i < out.length; i++) out[i] = part.source[i] >= 0 ? cells[part.source[i]] : cells[part.between[3 * i + 2] < 0.5 ? part.between[3 * i] : part.between[3 * i + 1]];
  return out;
}

function voxelCells(voxel: Float32Array, shape: Shape3) {
  const [nx, ny, nz] = shape, out = new Int32Array(voxel.length / 3);
  for (let i = 0; i < out.length; i++) {
    const x = Math.round(voxel[3 * i]), y = Math.round(voxel[3 * i + 1]), z = Math.round(voxel[3 * i + 2]);
    out[i] = x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
  }
  return out;
}

function tube(points: number[][], radius: number, color: string, closed: boolean) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)), closed, 'centripetal');
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.max(8, points.length * 2), radius, 6, closed),
    new THREE.MeshStandardMaterial({color, roughness: 0.7, metalness: 0}));
  mesh.raycast = () => {};
  mesh.userData.displayOnly = true;
  return mesh;
}

/** Cells (RAS centres) of the body edges the engine reports cut, as outline point flags. */
export function cutOutlinePoints(outline: SourceOutline, seamEdges: ReadonlyArray<[number, number]>, shape: Shape3, affine: Affine, reachMm = 2.2) {
  const n = outline.hinge.length, flags = new Uint8Array(n);
  if (!seamEdges.length) return flags;
  const mids = seamEdges.map(([a, b]) => {
    const p = sourceCenter(a, shape, affine), q = sourceCenter(b, shape, affine);
    return [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (p[2] + q[2]) / 2];
  });
  const cell = reachMm, buckets = new Map<string, number[][]>();
  const key = (p: readonly number[]) => p.map((v) => Math.floor(v / cell)).join(',');
  for (const m of mids) (buckets.get(key(m)) ?? buckets.set(key(m), []).get(key(m))!).push(m);
  for (let i = 0; i < n; i++) {
    if (outline.hinge[i]) continue;
    const p = [outline.points[3 * i], outline.points[3 * i + 1], outline.points[3 * i + 2]], b = p.map((v) => Math.floor(v / cell));
    search: for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
      for (const m of buckets.get(`${b[0] + dx},${b[1] + dy},${b[2] + dz}`) ?? [])
        if (Math.hypot(m[0] - p[0], m[1] - p[1], m[2] - p[2]) <= reachMm) { flags[i] = 1; break search; }
  }
  return flags;
}

/** Runs of consecutive flagged points of a closed outline. */
function runs(flags: Uint8Array) {
  const n = flags.length, out: number[][] = [];
  if (flags.every(Boolean)) return [[...Array(n).keys(), 0]];
  const start = flags.findIndex((f, i) => f > 0 && !flags[(i - 1 + n) % n]);
  if (start < 0) return out;
  for (let k = 0; k < n; k++) {
    const i = (start + k) % n;
    if (flags[i] && !flags[(i - 1 + n) % n]) out.push([]);
    if (flags[i]) out[out.length - 1].push(i);
  }
  return out.filter((r) => r.length > 1);
}

/** The assumed dura sheet is the inner table where the engine's dura lies within 3 mm,
 * so it has small gaps that read as holes once the bone is off: close loops under 40 mm. */
export function closeDuraGaps(surface: SourceSurface): SourceSurface {
  const filled = fillSmallHoles(surface.positions, surface.normals, surface.triangles, 40);
  if (!filled.loops.length) return surface;
  const extend = <T extends Int32Array | Uint8Array | Float32Array>(values: T | undefined, pick: (loop: number[]) => number): T | undefined => {
    if (!values) return values;
    const out = new (values.constructor as {new (n: number): T})(values.length + filled.loops.length);
    out.set(values);
    filled.loops.forEach((loop, i) => (out[values.length + i] = pick(loop)));
    return out;
  };
  return {...surface, positions: filled.positions, normals: filled.normals, triangles: filled.triangles,
    cells: extend(surface.cells, (loop) => surface.cells[loop[0]])!, ownerCells: extend(surface.ownerCells, (loop) => surface.ownerCells[loop[0]])!,
    bodyCode: extend(surface.bodyCode, (loop) => surface.bodyCode![loop[0]]),
    bodyEdgeMm: extend(surface.bodyEdgeMm, (loop) => loop.reduce((sum, v) => sum + surface.bodyEdgeMm![v], 0) / loop.length)};
}

/** A surface's triangles with every vertex outside the working grid (`cells` −1), compacted, and the
 * surface without them (vertex arrays unchanged, so every per-vertex binding still indexes them). */
export function splitOutsideGrid(surface: SourceSurface) {
  const t = surface.triangles, kept: number[] = [], out: number[] = [];
  for (let i = 0; i < t.length; i += 3) {
    const outside = surface.cells[t[i]] < 0 && surface.cells[t[i + 1]] < 0 && surface.cells[t[i + 2]] < 0;
    (outside ? out : kept).push(t[i], t[i + 1], t[i + 2]);
  }
  if (!out.length) return {inside: surface, outside: null};
  const map = new Map<number, number>(), positions: number[] = [], normals: number[] = [];
  const triangles = Uint32Array.from(out, (v) => {
    let index = map.get(v);
    if (index === undefined) {
      map.set(v, (index = map.size));
      positions.push(surface.positions[3 * v], surface.positions[3 * v + 1], surface.positions[3 * v + 2]);
      normals.push(surface.normals[3 * v], surface.normals[3 * v + 1], surface.normals[3 * v + 2]);
    }
    return index;
  });
  return {inside: {...surface, triangles: Uint32Array.from(kept)},
    outside: {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles}};
}

/** Triangles grouped by the `size` mm cube their centroid falls in. */
export function tileTriangles(positions: Float32Array, triangles: Uint32Array, size: number) {
  const tiles = new Map<string, number[]>();
  for (let t = 0; t < triangles.length; t += 3) {
    const key = [0, 1, 2].map((a) => Math.floor((positions[3 * triangles[t] + a] + positions[3 * triangles[t + 1] + a] + positions[3 * triangles[t + 2] + a]) / (3 * size))).join(',');
    let list = tiles.get(key);
    if (!list) tiles.set(key, (list = []));
    list.push(triangles[t], triangles[t + 1], triangles[t + 2]);
  }
  return [...tiles.values()].map((list) => Uint32Array.from(list));
}

/** Hidden verification A/B switch: `localStorage['rl.removalFieldWall'] = 'off'` draws a removal-field state
 * with the legacy whole-cell wall (read when a state is installed; survives a studio reload). */
export function removalFieldWallEnabled() {
  try { return globalThis.localStorage?.getItem('rl.removalFieldWall') !== 'off'; } catch { return true; }
}

function fieldWallTimingEnabled() {
  try { return globalThis.localStorage?.getItem('rl.fieldWallTiming') === '1'; } catch { return false; }
}

type FieldWallState = {n: number; owner: Uint16Array; regions: SurgicalView['scene']['regions']; backend: FieldBackend; gpu: FieldWallGeometry;
  clip: FieldClipVolume; piece?: Piece; tops: Map<number, number>; top: number;
  sent: {removed: Set<number>; partial: Map<number, string>; emptied: Set<number>};
  target: {stateId: string; removed: ReadonlySet<number>; partial: Map<number, string>; rows: Record<string, number[]>; emptied: Set<number>} | null;
  cut?: {transport: CutBoundaryTransport; topologyChanged: boolean; display?: CutWallDisplay;
    drawn?: {transport: CutBoundaryTransport; display: CutWallDisplay; grid: BrainShiftGrid | null | undefined};
    dirty: Set<number>};
  filmsKey?: string; pendingFilms?: {sites: OozeSite[]; down: number[]};
  timing: boolean; seq: number; inFlight: number; sentAt: Map<number, {at: number; diffMs: number; cells: number; stateId?: string}>};
type FieldWorkerTrace = {startedAtEpochMs: number; finishedAtEpochMs: number};
/** One entry of `OperativeSourceScene.asyncLog` (times are `performance.now()` of the renderer). */
export type SourceAsyncEntry = {kind: 'band' | 'band-pose' | 'field'; outcome: 'applied' | 'stale' | 'failed'; seq?: number; stateId?: string;
  sentAt?: number; doneAt: number; firstSurfaceMs?:number; workerMs?: number; mainMs?: number; vertices?: number; triangles?: number; chunks?: number; cells?: number;
  rebuilt?: 'mesh' | 'ranges'; cause?: string; phases?: Record<string, number>; latticePoints?: number; shellCells?: number; depthQueries?: number;
  superseded?: boolean; digest?: string; edited?: number | null; build?: string;
  nativeCache?: MaterialBandResult['stats']['nativeCache'];
  /** band-pose in place: the most vertices rewritten in one attribute. */
  changed?: number;
  /** band applied: the renderer's follow-up after `doneAt` (`onAsyncChange`). */
  followMs?: number;
  /** band applied: main-thread stages (cavity texture, hidden pial faces, wall pose, arachnoid). */
  mainStages?: Record<string, number>;
  /** band applied: the edits the worker built together in it, the oldest one's wait in the worker, and when the
   * first of them was sent. */
  merge?: MaterialBandMerge & {firstSentAt?: number};
  /** band applied: the cavity clip's samples compared, texels changed, and how they reached the GPU. */
  cavityUpload?: {compared: number; changed: number; upload: string; texels: number};
  /** band applied: how long its result waited for its state's install (sent ahead of the install). */
  heldMs?: number};
/** FNV-1a (32-bit, hex) over a band's drawn arrays: equal bytes, equal digest (A/B checks). */
export function bandBytesDigest(band: MaterialBandResult) {
  let h = 0x811c9dc5;
  for (const a of [band.positions, band.normals, band.wall, band.vertexNodes, band.vertexWeights, band.pialFace, band.pialBary, band.nodes.positions,
    band.patch.face, band.patch.bary, band.patch.triangles, band.hidden, band.carved.values, band.tint, band.tissue]) {
    const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
    for (let i = 0; i < u.length; i++) { h ^= u[i]; h = Math.imul(h, 0x01000193) >>> 0; }
  }
  return h.toString(16).padStart(8, '0');
}
type FieldBackend = {update(seq: number, change: FieldCoreUpdate, sync?: boolean): void; dispose(): void};
/** The field wall's worker in a browser; the same core run synchronously where there is no Worker (tests). */
function fieldBackend(init: FieldCoreInit, timing: boolean,
  onResult: (seq: number, result: CoreResult, worker?: FieldWorkerTrace) => void): FieldBackend {
  if (typeof Worker !== 'undefined' && typeof window !== 'undefined') {
    const worker = new Worker(new URL('./removalFieldWall.worker.ts', import.meta.url), {type: 'module'});
    let reuseRestPialDepth = true;
    try { reuseRestPialDepth = window.localStorage?.getItem('rl.fieldWallRestPialDepth') !== 'off'; } catch {}
    worker.postMessage({type: 'init', init, reuseRestPialDepth, ...(timing ? {timing} : {})});
    // The first build of a wall is synchronous (part of opening the state, so the pool and wet coat are built on
    // it); the worker builds the same resident state and its reply to that request is dropped.
    let first: FieldWallCore | null = new FieldWallCore(init), dropped = -1;
    worker.onmessage = (event: MessageEvent<{seq: number; result?: CoreResult; error?: string; timing?: FieldWorkerTrace}>) => {
      if (event.data.error) { console.error('removal-field wall worker:', event.data.error); return; }
      if (event.data.seq === dropped) return;
      onResult(event.data.seq, event.data.result!, event.data.timing);
    };
    return {update: (seq, change, sync) => {
      worker.postMessage({type: 'update', seq, change});
      if (sync && first) { dropped = seq; const result = first.update(change); first = null; onResult(seq, result); }
    }, dispose: () => worker.terminate()};
  }
  const core = new FieldWallCore(init);
  return {update: (seq, change) => onResult(seq, core.update(change)), dispose: () => {}};
}

/** Hidden verification A/B switch: `localStorage['rl.pialAppearance'] = 'off'` draws the pia without the
 * anatomy-driven shading (read when the source scene is built). */
export function pialAppearanceEnabled() {
  try { return globalThis.localStorage?.getItem('rl.pialAppearance') !== 'off'; } catch { return true; }
}
/** Hidden verification A/B switch: `localStorage['rl.materialBoundary'] = 'off'` draws a revision-2 material-boundary
 * state with the removal-field wall instead of the material band surface (read when a state is installed). */
export function materialBoundaryEnabled() {
  try { return globalThis.localStorage?.getItem('rl.materialBoundary') !== 'off'; } catch { return true; }
}
/** One worker job: the full request (the target's rows, always kept for recovery) and, when the worker holds the
 * rows of the previous job, the edits against them. `reference`: the full reference build. */
type MaterialBandJob = {seq: number; request: MaterialBandRequest; edit?: MaterialBandEdit; reference?: boolean};
/** The worker's account of a result: the edits built together in it and the oldest one's wait in the worker. */
type MaterialBandMerge = {edits: number; oldestWaitMs: number};
type MaterialBandBackend = {build(job: MaterialBandJob): void; dispose(): void;
  attachHead?:(...args:Parameters<MaterialBandCore['attachHead']>)=>boolean};
/** Hidden A/B switch: `localStorage['rl.materialBandBuild'] = 'reference'` builds every band whole with the reference
 * build and drops a result whose band is no longer the target's (the protocol before the incremental build). Read at
 * each request. */
export function materialBandReference() {
  try { return globalThis.localStorage?.getItem('rl.materialBandBuild') === 'reference'; } catch { return false; }
}
/** One request at a time. If the worker becomes unavailable, finish the outstanding job with the same core (from
 * its full request, which also gives that core the rows the next edits are made against). */
function materialBandBackend(init: MaterialBandInit, direct:boolean,
  onResult: (seq: number, result: MaterialBandResult, build: MaterialBandCore['lastBuild'], merge?: MaterialBandMerge) => void,
  onFailure: (seq: number, cause: unknown) => void): MaterialBandBackend {
  let worker: Worker | undefined, inline: MaterialBandCore | undefined;
  // Jobs sent and not yet answered (a result answers its own job and the older ones merged into it); `pending` is the
  // newest, rebuilt whole inline if the worker fails.
  const rimReader=new RimReader();
  const outstanding = new Map<number, string>();
  let pending: MaterialBandJob | undefined;
  const runInline = (job: MaterialBandJob) => {
    let result: MaterialBandResult;
    const core = inline ??= new MaterialBandCore(init,false,direct,direct&&typeof Worker!=='undefined',direct&&!useReference('native-temporary-buffers'));
    try { result = job.edit && core.lastBuild ? core.apply(job.edit) : core.build(job.request, {reference: job.reference}); }
    catch (cause) { onFailure(job.seq, cause); return; }
    onResult(job.seq, result, core.lastBuild);
  };
  const stopWorker = () => { worker?.terminate(); worker = undefined; };
  const recover = () => {
    stopWorker();
    const job = pending;
    pending = undefined; outstanding.clear();
    // The inline core holds no rows yet: the full request, never the edits.
    if (job) runInline({...job, edit: undefined});
  };
  if (!direct && typeof Worker !== 'undefined' && typeof window !== 'undefined') {
    try {
      worker = new Worker(new URL('./materialBoundary.worker.ts', import.meta.url), {type: 'module'});
      worker.onerror = worker.onmessageerror = recover;
      worker.onmessage = (event: MessageEvent<{seq: number; result?: MaterialBandResult; error?: string; build?: MaterialBandCore['lastBuild']; merge?: MaterialBandMerge}>) => {
        const digest = outstanding.get(event.data.seq);
        if (!worker || (event.data.seq !== -1 && digest === undefined)) return;
        if (!event.data.result || event.data.result.digest !== digest) { recover(); return; }
        // Advance even when a later request is already in flight. Retained
        // slots name the previous worker result, independent of presentation.
        try { rimReader.install(event.data.result); } catch { recover(); return; }
        for (const seq of [...outstanding.keys()]) if (seq <= event.data.seq) outstanding.delete(seq);
        if (pending?.seq === event.data.seq) pending = undefined;
        onResult(event.data.seq, event.data.result, event.data.build ?? null, event.data.merge);
      };
      worker.postMessage({type: 'init', init, persistent:!useReference('native-temporary-buffers')});
    } catch { stopWorker(); }
  }
  return {attachHead:(...args)=>inline?.attachHead(...args)??false,build(job) {
    if (!worker) { runInline(job); return; }
    pending = job; outstanding.set(job.seq, job.request.digest);
    try {
      worker.postMessage(job.edit ? {type: 'apply', seq: job.seq, edit: job.edit} : {type: 'build', seq: job.seq, request: job.request, reference: !!job.reference});
    } catch { recover(); }
  }, dispose() { pending = undefined; outstanding.clear(); stopWorker(); }};
}
/** Same row (identity, else the same label, mask words and distance strings). */
function sameBandRow(a: MaterialBoundaryRow, b: MaterialBoundaryRow) {
  if (a === b) return true;
  if(labelBoundaryRow(a)||labelBoundaryRow(b))return a.length===b.length&&a.every((value,i)=>value===b[i]);
  if (a[0] !== b[0] || a[1] !== b[1] || a[3] !== b[3] || (a[4] ?? null) !== (b[4] ?? null) || a.length !== b.length) return false;
  const u = a[2], v = b[2];
  if (u === v) return true;
  if (!u || !v || u.length !== v.length) return false;
  for (let i = 0; i < u.length; i++) if (u[i] !== v[i]) return false;
  return true;
}
/** Hidden recording of the material band's worker inputs (`localStorage['rl.materialBandRecord'] = 'on'`, read when
 * a band is created): `globalThis.__rlMaterialBandRecord = {init, requests}`, for offline verification of the build. */
type MaterialBandRecord = {init: MaterialBandInit; requests: Array<MaterialBandRequest & {stateId: string; at: number}>};
function materialBandRecorder(init: MaterialBandInit): MaterialBandRecord | undefined {
  try { if (globalThis.localStorage?.getItem('rl.materialBandRecord') !== 'on') return undefined; } catch { return undefined; }
  const record: MaterialBandRecord = {init, requests: []};
  (globalThis as {__rlMaterialBandRecord?: MaterialBandRecord}).__rlMaterialBandRecord = record;
  // Every band of the session, in creation order (a head band replaces the first one mid-episode).
  ((globalThis as {__rlMaterialBandRecords?: MaterialBandRecord[]}).__rlMaterialBandRecords ??= []).push(record);
  return record;
}
type BandSent = {at: number; stateId: string; edited?: number | null; reference?: boolean; wallRevision?:number; cortical?:boolean};
type BandPoseTarget = {deformation?:SurgicalView['deformation'];removed?:SurgicalView['removed'];result:MaterialBandResult;packet:SurgicalView['cutBoundaryTransportV1'];
  grid:BrainShiftGrid|null|undefined;pia?:SourcePialBoundaryView;moved?:SurgicalView['moved']};
const sameBandPose = (a: BandPoseTarget | undefined, b: BandPoseTarget) => !!a &&
  a.result === b.result && a.packet === b.packet && a.grid === b.grid && a.pia === b.pia && a.moved === b.moved &&
  a.deformation === b.deformation && a.removed === b.removed;
type MaterialBandState = {
  wallMaterial?: THREE.MeshStandardMaterial;
  nativeFront?:boolean;
  tiles?:Map<number,{piece:Piece;result:MaterialBandResult}>;
  pendingNative?:MaterialBandResult;
  mouth?:number;
  light?:NativeWallLight; direct:boolean; head: boolean; backend: MaterialBandBackend; owner: Uint16Array; seq: number; inFlight: number;
  /** The newest job whose result was applied (results of older jobs are dropped). */
  appliedSeq: number; record?: MaterialBandRecord;
  /** Band digests sent ahead of their state's install, oldest first (`prefetchMaterialBand`), and the newest result
   * received for one of them, held until its state is installed. */
  ahead: string[]; held?: {seq: number; result: MaterialBandResult; build: MaterialBandCore['lastBuild']; merge?: MaterialBandMerge; at: number};
  /** The rows the worker's incremental builder holds after the last job sent (null: send the next job whole). */
  sentRows?: Map<number, MaterialBoundaryRow> | null;
  /** A/B rebuild (`rebuildMaterialBand`): pending until a job is sent, then that job's seq. */
  rebuild?: {seq: number | null};
  target: {view: SurgicalView; material: MaterialBoundaryView} | null; sentDigest: string | null; result?: MaterialBandResult;
  drawn?: BandPoseTarget & {wallRevision?:number; transport?:CutBoundaryTransport};
  poseWorker?: {worker:Worker; seq:number; sentAt?:number; viewRevision?:number; requested?:BandPoseTarget};
  poseWorkerFailed?: boolean;
  guardFailed?:boolean;
  guard?:{worker?:Worker;direct?:NativeBandPose;seq:number;digest?:string;removed?:number[];deformation?:SurgicalView['deformation'];
    fluid?:SurgicalView['fluid'];sheetBoxes?:Float32Array;wounds?:SurgicalView['woundsV1'];coag?:SurgicalView['coagulationV1'];
    packet?:EpisodePialPacket;reply?:PoseReply};
  resultWallRevision?:number; resultSeq?:number; resultBaseSeq?:number; drawnClipSeq?:number;
  wall?: Piece; patch?: THREE.Mesh; hidden?: Uint32Array; stats?: Record<string, number>};

export class OperativeSourceScene {
  readonly group = new THREE.Group();
  readonly cavity = new CavityClip(CAVITY_PIA_PROBE_CELLS);
  readonly asset: OperativeSourceAsset;
  /** Every layer name this scene draws (its voxel meshes are not drawn while it is active). */
  readonly replaced = new Set<string>();
  private readonly affine: Affine;
  private readonly shape: Shape3;
  private readonly outwardRas: THREE.Vector3;
  private readonly outwardVoxel: Point3;
  private readonly pieces: Piece[] = [];
  // Incremental native installs create a few pieces among hundreds of
  // stationary vessels. New pieces always append. A removal must never
  // keep the old geometry alive waiting for another appearance pass.
  private readonly styled=new WeakSet<Piece>();
  private addedPieces=false;
  private readonly sourceVesselPieces:{piece:Piece;indices:Uint32Array}[] = [];
  private readonly lumenPieces=new Map<number,{piece:Piece;geometryKey:string}>();
  private readonly vesselExteriors=new Map<THREE.Mesh,VesselExteriorDisplay>();
  private vesselEstimateEvidence?:{view:SurgicalView; vacancy:DecodedVacancy|null};
  private vesselHostDeparture?:{removed:SurgicalView['removed']; moved:SurgicalView['moved']; cells:Set<number>};
  private sourceVesselFaces?:Map<number,number[]>;
  private readonly sourceWallOwners = new Map<number, number[]>();
  private vesselDeclaration?:SurgicalView['vesselLumenV1'];
  private ordinaryVesselExterior=false;
  private lumenKey='';
  private lumenPathsKey='';
  private lumenCoverage:{renderedPaths:number;sourcePaths:number;openCuts:number;sourceExteriorPaths:number}|null=null;
  private readonly bodies = new Map<SourceBodyName, BodyDisplay>();
  private scalpCut?: {profile: ScalpIncision; members: string; owner?: Uint16Array; original: THREE.BufferAttribute; remainder: THREE.BufferAttribute;
    skin: Piece; open: boolean; covered: Uint8Array; depths: Float32Array; key: string; revision: number;
    banks: Array<{piece: Piece; part: MeshPart; samples: Int32Array; weight: Float32Array; cells: Int32Array; mobile: boolean}>};
  private readonly voxel = new Map<string, {positions: Float32Array; normals: Float32Array}>();
  /** The asset's surfaces as drawn (the assumed dura with its small gaps closed). */
  private readonly surfaces = new Map<SourceSurface['name'], SourceSurface>();
  private tracts: Array<{lines: THREE.LineSegments<THREE.BufferGeometry, THREE.LineBasicMaterial>; layer: string}> = [];
  private readonly cavityWalls: Piece[] = [];
  private cavityFilms?: {positions: Float32Array; blood: THREE.BufferAttribute; clot: THREE.BufferAttribute; key: string};
  /** Why active ooze sites are drawn without a film (an older bundle without the ooze-only rate); else null. */
  oozeRateNote: string | null = null;
  private pialMesh?: THREE.Mesh;
  /** The assumed arachnoid over sulci the engine's grid fills (asset surface `arachnoid`). */
  private arachnoidMesh?: THREE.Mesh;
  // A cut changes the mask, never the registered sheet's triangle graph.
  private arachnoidClip?: {
    index: THREE.BufferAttribute; version: number; neighbours: number[][];
    kept: Uint8Array; parent: Int32Array; area: Float64Array; ring: Uint8Array; queue: Int32Array;
  };
  /** Drawn tissue surfaces subject to the engine's vacancy (brain, tumour and the dura sheet). */
  private readonly vacancyBound: THREE.Mesh[] = [];
  readonly vacancy = new VacancyClip();
  private vacancyKey?: {decoded: DecodedVacancy | null; owner?: Uint16Array; removed: ReadonlySet<number>; fieldWall: boolean; content: string};
  private admitted?: {owner?: Uint16Array; vesselRegions: ReadonlySet<number>; exposure: unknown; lumen: unknown; ordinary: unknown;
    removed: SurgicalView['removed']; boneCells?:readonly number[]};
  private decodedVacancy?: {packet: SourceVacancyPacket | undefined; value: DecodedVacancy | null};
  /** Verification switch: withhold faces over vacancy (default) or draw every face the clip leaves. */
  vacancyEnabled = true;
  private readonly cavityPickShifts = new WeakMap<THREE.Mesh, BrainShiftDisplay>();
  private cutWallShift?: BrainShiftDisplay;
  private fluidFloor?:{first:THREE.Mesh;grid:BrainShiftGrid|undefined;value:FluidFloorSource;limit:number};
  private readonly cavityLayerKinds: ReadonlyMap<string, string | undefined>;
  private cavityInput?: {occupancy: ReadonlyMap<number, number>; owner?: Uint16Array; moved: SurgicalView['moved'];
    removed: SurgicalView['removed']; regions: SurgicalView['scene']['regions']};
  private cavitySourceAt?: (destination: number) => number;
  private readonly boneClip = new CavityClip();
  /** The fixed skull's clip: the kerf, plus (with the flap free) the flap's columns, where the engine has
   * no fixed bone, so source inner-table triangles bound to the fixed side there are not drawn as flecks. */
  private readonly fixedBoneClip = new CavityClip();
  private buildingFixedBone = false;
  private cavityInward = false;
  private cavityInside = false;
  private boneWallDisplaced = false;
  private boneField: CavityField | null = null;
  private cutBoneCells = new Set<number>();
  private removedSourceCells: ReadonlySet<number> = new Set();
  private boneWalls: Array<{piece: Piece; onFlap: boolean}> = [];
  /** The cut tables of the visible side and their field (inspection and audits). */
  boneRim: {outer: MeshPart; inner: MeshPart; field: CavityField; displaced: boolean} | null = null;
  /** The lifted flap's cut tables at rest (inspection and audits). */
  flapRim?: {outer?: MeshPart; inner?: MeshPart};
  private boneWallTransport?: ExposureBodyTransport;
  private boneWallOwner?: Uint16Array;
  private boneRegions = new Set<number>();
  private brainRegions = new Set<number>();
  private vesselRegions = new Set<number>();
  private owner?: Uint16Array;
  private regionName = new Map<number, string>();
  readonly timings: Record<string, number> = {};
  readonly vesselSummary: {unknownMm: number; arteryMm: number; veinMm: number};
  /** Thickness of the assumed dural membrane drawn on its cut edge (the asset's, else the default). */
  private readonly duraThicknessMm: number;

  private readonly material: SourceMaterialFactory;
  private readonly clipRenderer?: THREE.WebGLRenderer;
  constructor(asset: OperativeSourceAsset, layers: ReadonlyArray<{name: string; kind?: string; displayKind?: string}>, outwardRas: Point3,
    material: SourceMaterialFactory, clipRenderer?: THREE.WebGLRenderer) {
    const started = performance.now();
    this.material = material;
    this.clipRenderer = clipRenderer;
    this.asset = asset;
    this.affine = asset.grid.affine;
    this.shape = asset.grid.shape;
    this.group.name = 'operative-source-surfaces';
    this.outwardRas = new THREE.Vector3(...outwardRas).normalize();
    this.outwardVoxel = directionToVoxel(outwardRas, this.affine);
    this.duraThicknessMm = asset.duraThicknessMm ?? DURA_THICKNESS_MM;
    const byName = new Map(layers.map((l) => [l.name, l]));
    this.cavityLayerKinds = new Map(layers.map((layer) => [layer.name, layer.displayKind ?? layer.kind]));
    const kindOf = (name: string, fallback: string) => byName.get(name)?.displayKind ?? byName.get(name)?.kind ?? fallback;
    const layerFor = (surface: SourceSurface) => surface.layers.find((name) => byName.has(name)) ?? surface.layers[0] ?? surface.name;
    for (const surface of asset.surfaces.values()) for (const name of surface.layers) if (byName.has(name)) this.replaced.add(name);
    for (const t of asset.tracts) if (byName.has(t.layer)) this.replaced.add(t.layer);
    const vesselLayers = layers.filter((l) => ['artery', 'vein', 'vessel', 'vessels', 'sinus'].includes(l.displayKind ?? l.kind ?? ''));
    if (asset.vessels) for (const l of vesselLayers) this.replaced.add(l.name);
    // Head layers the skin and skull replace (soft tissue between scalp and bone).
    const extracranial = layers.filter((l) => ['galea', 'extracranial', 'tissue'].includes(l.displayKind ?? ''));
    if (asset.surfaces.has('skin') && asset.surfaces.has('skullOuter')) for (const l of extracranial) this.replaced.add(l.name);
    let skinContext: {positions: Float32Array; normals: Float32Array; triangles: Uint32Array} | null = null;
    for (const raw of asset.surfaces.values()) {
      let surface = raw.name === 'dura' ? closeDuraGaps(raw) : raw;
      // The whole-head skin: the part wholly outside the working grid is static context (the overview's
      // complete head), drawn as its own mesh so the microscope culls it and a flap split never visits it.
      if (surface.name === 'skin') {
        const parts = splitOutsideGrid(surface);
        if (parts.outside) { surface = parts.inside; skinContext = parts.outside; }
      }
      this.surfaces.set(raw.name, surface);
    }
    for (const surface of this.surfaces.values()) {
      // The assumed dura sheet is coarser than the cortex, whose crowns would show through it: draw it a little outward.
      const lift = surface.name === 'dura' ? DURA_DISPLAY_LIFT_MM : UNDER_PIA_INSET_MM[surface.name] ? -UNDER_PIA_INSET_MM[surface.name]! : 0;
      const raised = lift ? surface.positions.map((v, i) => v + lift * surface.normals[i]) : surface.positions;
      const positions = rasToVoxel(raised, this.affine), normals = normalsToVoxel(surface.normals, this.affine);
      this.voxel.set(surface.name, {positions, normals});
      const layer = layerFor(surface), kind = surface.name === 'skullOuter' || surface.name === 'skullInner' ? 'skull' :
        surface.name === 'arachnoid' ? 'arachnoid' : kindOf(layer, surface.name);
      const brain = ['pial', 'white', 'tumourRim', 'tumourCore', 'arachnoid'].includes(surface.name);
      const vacancyBound = brain || surface.name === 'dura';
      const triangles = surface.name === 'pial' ? surface.triangles.slice() : surface.triangles;
      const sharedPia = surface.name === 'pial' && asset.pialContactBound;
      const geometry = sharedPia ? geometryOf(positions.slice(), normals.slice(), triangles, true) : geometryOf(positions, normals, triangles);
      if (sharedPia) geometry.setAttribute('sourcePialVoxel', new THREE.BufferAttribute(positions, 3));
      this.cavityInward = surface.name === 'pial' || surface.name === 'arachnoid';
      this.cavityInside = surface.name === 'white' || /^tumour/.test(surface.name);
      const piece = this.piece(geometry, layer, kind, sharedPia ? 'registered-pia' : 'surface',
        surface.ownerCells.map((c, i) => (c >= 0 ? c : surface.cells[i])) as Int32Array, brain ? 'brain' : 'head');
      this.cavityInward = false; this.cavityInside = false;
      piece.mesh.name = 'source-surface:' + surface.name;
      if (UNDER_PIA_SURFACES.has('source-surface:' + surface.name)) {
        const material = piece.mesh.material as THREE.MeshStandardMaterial;
        material.defines = {...(material.defines ?? {}), UNDER_PIA: 1};
        piece.mesh.userData.underPia = true;
      }
      // Brain surfaces are clipped by the cavity field (the same field as the cavity wall), not by the
      // engine's current vacancy: one field gives one edge. The dura keeps the vacancy clip.
      if (vacancyBound) this.bindVacancy(piece.mesh, surface.name === 'dura', surface.name === 'dura');
      if (surface.name === 'pial') { this.pialMesh = piece.mesh; this.installPialAppearance(piece.mesh, positions, normals, triangles, !!sharedPia); }
      if (surface.name === 'arachnoid') {
        this.arachnoidMesh = piece.mesh; piece.mesh.castShadow = false; piece.mesh.renderOrder = 1;
        // A membrane thins out at its edges: no hard-edged patch where it leaves the pia.
        piece.mesh.geometry.setAttribute('color', new THREE.BufferAttribute(edgeFade(surface.triangles, positions.length / 3, 3), 4));
        (piece.mesh.material as THREE.MeshStandardMaterial).vertexColors = true;
        piece.mesh.userData.arachnoidBaseAlpha = Float32Array.from((piece.mesh.geometry.getAttribute('color').array as Float32Array).filter((_, i) => i % 4 === 3));
      }
      if (surface.name === 'skin' && surface.bodyEdgeMm && asset.outlines.scalp?.inner && this.outwardVoxel[2] >= .99999) {
        // The first real skin draw compiles the same material its wound banks will use.
        // Intact vertices have zero cut depth and bypass the cut-face shading.
        const intact = new THREE.BufferAttribute(new Uint8Array(positions.length / 3), 1);
        piece.mesh.geometry.setAttribute('cutDepth', intact);
        piece.mesh.geometry.setAttribute('cutTotal', intact);
        cutFaceFinish(piece.mesh.material as THREE.MeshStandardMaterial, 'scalp', true);
      }
      // Under the near-coaxial lamp the large static sheets cast no visible shadow; leave them out of the shadow pass.
      piece.mesh.castShadow = !STATIC_SHADOWLESS.has(surface.name);
      if (surface.body) {
        const display = this.bodyDisplay(surface.body);
        display.intact.push(piece);
      }
      if (surface.name === 'skin' && skinContext) {
        // In 60 mm tiles, so a microscope field culls the far head.
        const voxelPositions = rasToVoxel(skinContext.positions, this.affine), voxelNormals = normalsToVoxel(skinContext.normals, this.affine);
        for (const tile of tileTriangles(skinContext.positions, skinContext.triangles, 60)) {
          // Compact each tile so its bounds (and buffers) are its own.
          const map = new Map<number, number>(), p: number[] = [], q: number[] = [];
          const indices = Uint32Array.from(tile, (v) => {
            let i = map.get(v);
            if (i === undefined) { map.set(v, (i = map.size)); p.push(voxelPositions[3 * v], voxelPositions[3 * v + 1], voxelPositions[3 * v + 2]); q.push(voxelNormals[3 * v], voxelNormals[3 * v + 1], voxelNormals[3 * v + 2]); }
            return i;
          });
          const context = this.piece(geometryOf(Float32Array.from(p), Float32Array.from(q), indices), layer, kind, 'surface', new Int32Array(map.size).fill(-1), 'head');
          context.mesh.name = 'source-surface:skin-context';
          context.mesh.castShadow = false;
          context.mesh.receiveShadow = false;
        }
      }
    }
    const v = asset.vessels;
    const mm = {unknownMm: 0, arteryMm: 0, veinMm: 0};
    if (v) {
      const positions = rasToVoxel(v.wallPositions, this.affine), normals = normalsToVoxel(v.wallNormals, this.affine);
      const segments = v.segmentKind.length;
      const kindOfVertex = (i: number) => (v.wallSegment[i] < segments ? v.segmentKind[v.wallSegment[i]] : 0);
      const named = (kind: string) => vesselLayers.find((l) => (l.displayKind ?? l.kind) === kind)?.name;
      const unknownLayer = vesselLayers.find((l) => !['artery', 'vein'].includes(l.displayKind ?? l.kind ?? ''))?.name ?? 'Vessel (source estimate)';
      for (const [code, kind, layer] of [[1, 'artery', named('artery') ?? unknownLayer], [2, 'vein', named('vein') ?? unknownLayer], [0, 'unknown', unknownLayer]] as const) {
        const indices: number[] = [];
        for (let t = 0; t < v.wallTriangles.length; t += 3) if (kindOfVertex(v.wallTriangles[t]) === code) indices.push(v.wallTriangles[t], v.wallTriangles[t + 1], v.wallTriangles[t + 2]);
        if (!indices.length) continue;
        const original=Uint32Array.from(indices);
        const piece = this.piece(geometryOf(positions, normals, original), layer, kind === 'unknown' ? 'vessel' : kind, 'vessel', v.wallCells, 'vessel');
        piece.mesh.name = 'source-vessels:' + kind;
        piece.mesh.userData.vesselKind = kind;
        (piece.mesh.material as THREE.MeshStandardMaterial).color.set(SOURCE_VESSEL_COLORS[kind]);
        this.sourceVesselPieces.push({piece,indices:original});
      }
      for (let s = 0; s < segments; s++) {
        let length = 0;
        for (let i = v.centrelineOffsets[s] + 1; i < v.centrelineOffsets[s + 1]; i++)
          length += Math.hypot(...[0, 1, 2].map((a) => v.centrelinePoints[3 * i + a] - v.centrelinePoints[3 * i - 3 + a]));
        if (v.segmentKind[s] === 1) mm.arteryMm += length; else if (v.segmentKind[s] === 2) mm.veinMm += length; else mm.unknownMm += length;
      }
    }
    this.vesselSummary = mm;
    asset.tracts.forEach((tract, index) => {
      const voxel = rasToVoxel(tract.points, this.affine), segments: number[] = [];
      for (let s = 0; s + 1 < tract.offsets.length; s++)
        for (let i = tract.offsets[s]; i + 1 < tract.offsets[s + 1]; i++) segments.push(...voxel.subarray(3 * i, 3 * i + 6));
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(segments, 3));
      const lines = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({color: tractColor(index), transparent: true, opacity: 0.75, depthWrite: false}));
      lines.name = 'source-tract:' + tract.bundle;
      lines.raycast = () => {};
      placeInSourceFrame(lines, this.affine);
      this.group.add(lines);
      this.tracts.push({lines, layer: tract.layer});
    });
    this.timings.buildMs = performance.now() - started;
  }

  private piece(geometry: THREE.BufferGeometry, layer: string, kind: string, role: SourceRole, cells: Int32Array, group: Piece['group'],
    material = this.material(layer, kind, role), clipCavity=true): Piece {
    const index = geometry.index?.array, count = geometry.getAttribute('position').count;
    let top = -1;
    if (index) for (let i = 0; i < index.length; i++) if (index[i] > top) top = index[i];
    for (const [name, attribute] of Object.entries(geometry.attributes))
      if (attribute.count < count || top >= attribute.count) console.error(`source surface ${layer}/${kind}/${role}: attribute ${name} has ${attribute.count} of ${count} vertices, index reaches ${top}`);
    // Surfaces inside the brain (white matter, tumour) stop a little short of the wall, behind it.
    const levelScale = this.cavityInside ? CAVITY_INSIDE_LEVEL_SCALE : 1;
    const pialSource = geometry.hasAttribute('sourcePialVoxel') ? 'sourcePialVoxel' : undefined;
    if (group !== 'head' && clipCavity) this.cavity.install(material, pialSource, this.cavityInward, levelScale);
    if (role === 'surface' && kind === 'skull') boneSurfaceFinish(material);
    if (role === 'surface' && kind === 'dura') duraSheetFinish(material);
    const mesh = new THREE.Mesh(geometry, material);
    if (group !== 'head' && role !== 'cavity' && clipCavity) { mesh.userData.removalClip = this.cavity; mesh.userData.cavityProbe = this.cavityInward; mesh.userData.cavityLevelScale = levelScale; }
    if (group === 'head' && (kind === 'skull' || kind === 'diploe') && cells.length) {
      // The high-resolution surfaces can sit outside their working-grid labels. Interpolate the
      // asset's bound bone cells on the smooth sheet; the same coordinates travel with a flap.
      const coordinates = Float32Array.from(geometry.getAttribute('position').array);
      geometry.setAttribute('sourceBoneVoxel', new THREE.BufferAttribute(coordinates, 3));
      if (role === 'surface') {
        geometry.userData.boneBindingCells = cells;
        this.bindBoneVoxels(geometry);
      }
      // The fixed skull of a split vault has its own clip: it also opens the flap's columns once the flap is free.
      const clip = this.buildingFixedBone ? this.fixedBoneClip : this.boneClip;
      clip.install(material, 'sourceBoneVoxel');
      mesh.customDepthMaterial = new THREE.MeshDepthMaterial({depthPacking: THREE.RGBADepthPacking});
      clip.install(mesh.customDepthMaterial, 'sourceBoneVoxel');
      mesh.userData.removalClip = clip;
    }
    placeInSourceFrame(mesh, this.affine);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.compartment = layer;
    mesh.userData.sourceSurface = true;
    mesh.userData.sourceCells = cells;
    this.group.add(mesh);
    const piece = {mesh, layer, kind, cells, group};
    this.pieces.push(piece);
    this.addedPieces=true;
    return piece;
  }

  /** Bone clip coordinates of a table surface: its own position stepped half a cell into the bone
   * it bounds (so the clip follows the smooth removed-bone field, not cell centres); the bound cell
   * centre where neither side is bone or before the owner grid is known. */
  private bindBoneVoxels(geometry: THREE.BufferGeometry) {
    const cells = geometry.userData.boneBindingCells as Int32Array | undefined, target = geometry.getAttribute('sourceBoneVoxel') as THREE.BufferAttribute | undefined;
    if (!cells || !target) return;
    const position = geometry.getAttribute('position'), normal = geometry.getAttribute('normal');
    const out = target.array as Float32Array, owner = this.owner, [nx, ny, nz] = this.shape;
    const bone = (x: number, y: number, z: number) => {
      const i = Math.round(x), j = Math.round(y), k = Math.round(z);
      return !!owner && i >= 0 && j >= 0 && k >= 0 && i < nx && j < ny && k < nz && this.boneRegions.has(owner[(i * ny + j) * nz + k]);
    };
    for (let v = 0; v < cells.length; v++) {
      const x = position.getX(v), y = position.getY(v), z = position.getZ(v);
      const a = normal.getX(v) * BONE_BIND_STEP, b = normal.getY(v) * BONE_BIND_STEP, c = normal.getZ(v) * BONE_BIND_STEP;
      if (bone(x - a, y - b, z - c)) out.set([x - a, y - b, z - c], 3 * v);
      else if (bone(x + a, y + b, z + c)) out.set([x + a, y + b, z + c], 3 * v);
      else if (cells[v] >= 0) out.set(sourceVoxel(cells[v], this.shape), 3 * v);
      else out.set([x, y, z], 3 * v);
    }
    target.needsUpdate = true;
  }

  private bodyDisplay(name: SourceBodyName) {
    let display = this.bodies.get(name);
    if (!display) {
      display = {intact: [], fixed: [], flaps: [], built: false, displaced: false, lines: new THREE.Group()};
      display.lines.name = 'source-outline:' + name;
      this.group.add(display.lines);
      this.bodies.set(name, display);
    }
    return display;
  }

  private nativeOwnerRegions?:ReadonlyArray<{id:number;name:string;material:string}>;
  /** Bind the engine's owner grid: region names and which regions are brain tissue (for the cavity wall). */
  setOwner(owner: Uint16Array | undefined, regions: ReadonlyArray<{id: number; name: string; material: string}>, immutable=false) {
    if(immutable&&this.owner===owner&&this.nativeOwnerRegions===regions)return;
    this.nativeOwnerRegions=immutable?regions:undefined;
    this.owner = owner;
    this.regionName = new Map(regions.map((r) => [r.id, r.name]));
    this.brainRegions = new Set(regions.filter((r) => (r.material === 'soft_tissue' || r.material === 'tumor' || r.material === 'functional_region') &&
      !/scalp|galea|subcutaneous|head tissue|skin/i.test(r.name)).map((r) => r.id));
    this.boneRegions = new Set(regions.filter((r) => r.material === 'bone').map((r) => r.id));
    this.vesselRegions = new Set(regions.filter((r) => r.material==='vessel').map((r) => r.id));
    // setOwner runs on every refresh: rebind the bone clip coordinates only when the grid changes.
    const boneKey = [...this.boneRegions].join(',');
    if (owner !== this.boneBindingOwner || boneKey !== this.boneBindingRegions) {
      this.boneBindingOwner = owner;
      this.boneBindingRegions = boneKey;
      for (const piece of this.pieces) if (piece.mesh.geometry.userData.boneBindingCells) this.bindBoneVoxels(piece.mesh.geometry);
    }
  }
  private boneBindingOwner?: Uint16Array;
  private boneBindingRegions = '';

  get pialSourceMesh() { return this.pialMesh; }
  get arachnoidSourceMesh() { return this.arachnoidMesh; }

  /** Bind a drawn tissue surface to the vacancy clip. The dura's large sheet takes the clip (and the
   * fragment discard that disables early depth rejection) only once removed dura is in the gate. */
  private bindVacancy(mesh: THREE.Mesh, lazy = false, discardVacant = true) {
    mesh.userData.vacancyDiscard = discardVacant;
    this.vacancyBound.push(mesh);
    if (lazy) this.lazyVacancy.add(mesh);
    else this.installVacancy(mesh);
  }
  private installVacancy(mesh: THREE.Mesh) {
    this.vacancy.install(mesh.material as THREE.Material, mesh.userData.vacancyDiscard !== false);
    mesh.userData.vacancyClip = this.vacancy;
  }
  private readonly lazyVacancy = new Set<THREE.Mesh>();

  /** Withhold drawn tissue where the engine holds no material (`VacancyClip`): brain, tumour and dura
   * fragments at rest on or beside removed tissue are discarded where they are displayed over the
   * engine's current vacancy. The packet must belong to this state and scene. */
  syncSourceVacancy(view: SurgicalView | undefined, acceptedView=true) {
    if (!this.vacancyBound.length&&!this.vesselExteriors.size) return;
    const supplied = view?.sourceVacancyV1;
    const same = (a?: SourceVacancyPacket, b?: SourceVacancyPacket) => a === b || !!a && !!b &&
      a.sceneId === b.sceneId && a.vacantRunsLE128 === b.vacantRunsLE128 && sameArray(a.low, b.low) && sameArray(a.shape, b.shape);
    if (!this.decodedVacancy || !same(this.decodedVacancy.packet, supplied))
      this.decodedVacancy = {packet: supplied, value: decodeSourceVacancy(supplied, this.shape)};
    const decoded = this.decodedVacancy.value;
    const display=view?.episodeDisplay;
    const sampleId=display?.corticalRevision?`episode:${display.episodeId}:${display.corticalRevision}`:view?.stateId;
    const vacancy = this.vacancyEnabled && decoded && this.owner && supplied?.stateId === sampleId &&
      supplied?.sceneId === view?.scene.sceneId ? decoded : null;
    this.vesselEstimateEvidence=acceptedView&&view?{view,vacancy}:undefined;
    this.syncVacatedVesselEstimates();
    if (!this.vacancyBound.length) return;
    // A new state id with the same vacant runs and the same removed cells draws the same fields: keep them
    // (a held tool move used to rebuild both fields on every engine state).
    const previous = this.vacancyKey;
    const compatible = previous && previous.owner === this.owner && previous.removed === this.removedSourceCells &&
      previous.fieldWall === !!this.fieldWall;
    if (compatible && previous.decoded === vacancy) return;
    const content = vacancy ? [supplied!.vacantRunsLE128, ...supplied!.low, ...supplied!.shape].join('|') : '';
    this.vacancyKey = {decoded: vacancy, owner: this.owner, removed: this.removedSourceCells, fieldWall: !!this.fieldWall, content};
    if (compatible && previous.content === content) return;
    if (!vacancy) return this.vacancy.set(null);
    // Vacated cells only: empty now but tissue at rest. A cell the grid holds as CSF or air at rest is
    // not a removal, so a pial surface over a sulcus never opens.
    const {low, shape, vacant} = vacancy, [, ny, nz] = this.shape, cells = new Map<number, number>(), rest = this.owner!;
    // Under the removal-field wall, removed brain and vessel cells are clipped by the field itself at sub-sample
    // precision (the same distance as the wall): the whole-cell vacancy field would open the pia a cell wider than
    // the wall and leave slits at the mouth.
    const fieldOwned = this.fieldWall ? (cell: number) => this.removedSourceCells.has(cell) && (this.brainRegions.has(rest[cell]) || this.vesselRegions.has(rest[cell])) : null;
    for (let x = 0, n = 0; x < shape[0]; x++) for (let y = 0; y < shape[1]; y++) for (let z = 0; z < shape[2]; z++, n++) {
      const cell = ((x + low[0]) * ny + y + low[1]) * nz + z + low[2];
      if (vacant[n] && rest[cell] && !fieldOwned?.(cell)) cells.set(cell, 1);
    }
    // Removed drawn tissue (not bone or scalp) gates the test at rest.
    const owner = this.owner!, removed = new Map<number, number>();
    for (const cell of this.removedSourceCells)
      if (this.brainRegions.has(owner[cell]) || this.vesselRegions.has(owner[cell]) || /dura/i.test(this.regionName.get(owner[cell]) ?? '')) removed.set(cell, 1);
    if (this.lazyVacancy.size && [...removed.keys()].some(cell => /dura/i.test(this.regionName.get(owner[cell]) ?? ''))) {
      for (const mesh of this.lazyVacancy) this.installVacancy(mesh);
      this.lazyVacancy.clear();
    }
    this.vacancy.set(cavityField(cells, this.shape, CAVITY_STEP, VACANCY_SIGMA_CELLS, 3),
      cavityField(removed, this.shape, CAVITY_STEP, VACANCY_GATE_SIGMA_CELLS, 3));
  }

  private syncVacatedVesselEstimates() {
    if(!this.vesselExteriors.size)return;
    const asset=this.asset.vessels!,owner=this.owner,evidence=this.vesselEstimateEvidence;
    const available=this.ordinaryVesselExterior&&this.vacancyEnabled&&owner&&evidence?.vacancy;
    if(available&&evidence&&(this.vesselHostDeparture?.removed!==evidence.view.removed||this.vesselHostDeparture?.moved!==evidence.view.moved)){
      const {removed,moved}=evidence.view,cells=new Set(removed);
      for(const [from,to] of moved??[])if(from!==to)cells.add(from);
      this.vesselHostDeparture={removed,moved,cells};
    }
    for(const [mesh,display] of this.vesselExteriors){
      const departed=this.vesselHostDeparture?.cells;
      let masked:DetachedVesselEstimate[]=[];
      if(available&&departed?.size){
        if(display.candidates?.owner!==owner){
          const faces=this.vesselFacesByPath(asset).get(display.path)!;
          display.candidates={owner,estimates:detachedVesselEstimates(asset,faces,display.fullyEstimatedFaces,owner,this.vesselRegions)};
        }
        masked=display.candidates.estimates.filter(estimate=>vacatedVesselEstimate(estimate,owner,departed,available,this.shape));
      }
      if(masked.length===display.masked.length&&masked.every((estimate,i)=>estimate===display.masked[i]))continue;
      display.masked=masked;
      this.lumenBatches?.invalidate();
      const geometry=mesh.geometry,index=geometry.getIndex()!,array=index.array as Uint16Array|Uint32Array;
      const base=display.base??=array.slice(), hidden=new Set(masked.flatMap(estimate=>estimate.faces)), estimates=new Set<number>();
      let output=0;
      for(let i=0;i<base.length;i+=3){
        if(hidden.has(i/3))continue;
        if(display.estimates.has(i/3))estimates.add(output/3);
        array[output++]=base[i]; array[output++]=base[i+1]; array[output++]=base[i+2];
      }
      index.needsUpdate=true;
      geometry.setDrawRange(0,output);
      geometry.userData.sourceExteriorTriangles=display.sourceTriangles-hidden.size;
      mesh.userData.sourceEstimateFaces=estimates;
      mesh.userData.vacatedSourceVesselEstimates=masked;
    }
  }

  /** Build the cut halves of one body's surfaces the first time the body moves. */
  private buildSplit(name: SourceBodyName, display: BodyDisplay, body: OperativeExposureBody, view: SurgicalView) {
    const started = performance.now();
    const outline = this.asset.outlines[name];
    const gap = KERF_HALF_MM[name];
    const surfaces = name === 'scalp' ? ['skin'] : name === 'bone' ? ['skullOuter', 'skullInner'] : ['dura'];
    const innerLoop = outline?.inner ? new PlanarLoop(rasToVoxel(outline.inner.points, this.affine), this.outwardVoxel) : null;
    const outerLoop = outline ? new PlanarLoop(rasToVoxel(outline.outer.points, this.affine), this.outwardVoxel) : null;
    const hingeAt = (p: ArrayLike<number>) => (outline && outerLoop ? outline.outer.hinge[outerLoop.query(p).index] : 0);
    const flapTables = new Map<string, MeshPart>();
    for (const surfaceName of surfaces) {
      const surface = this.surfaces.get(surfaceName as SourceSurface['name']);
      if (!surface?.bodyEdgeMm) continue;
      const {positions, normals} = this.voxel.get(surface.name)!;
      const edge = surface.bodyEdgeMm;
      const hinge = new Uint8Array(edge.length);
      if (outline) for (let i = 0; i < edge.length; i++) if (Math.abs(edge[i]) < 3 * gap + 1.5 && hingeAt(positions.subarray(3 * i, 3 * i + 3))) hinge[i] = 1;
      let {flap, fixed} = splitSheet(positions, normals, surface.triangles, edge, gap, hinge);
      // The bone flap is the complementary side of the same cut as the fixed rim (the same field, relaxed
      // tables and smoothing), so its edge and the rim are one contour and would fit back together.
      let flapBound = (i: number) => flap.source[i] < 0 || edge[flap.source[i]] > 0;
      if (name === 'bone' && (surface.name === 'skullOuter' || surface.name === 'skullInner') && this.owner) {
        const owner = this.owner, removedBone = new Set((view.removed ?? []).filter(c => this.boneRegions.has(owner[c])));
        const fields = this.boneTableFields(removedBone, body.cells, true, owner), base = this.tableBase(surface.name);
        if (fields && base) {
          // The complementary side of the rim's cut, bounded smoothly to the flap's columns and the kerf beside
          // them (not the far side of a burr hole or the far skull); unused skull vertices are dropped, since
          // the flap binds each of its vertices to the body.
          const flapColumns = new Set(body.cells.map(c => Math.floor(c / this.shape[2])));
          flap = this.cutTable(surface.name, base, fields.outer, fields.inner, true, true, columnBand(flapColumns, this.shape[1]));
          flap = compactPart(flap, flap.indices);
          flapBound = () => true;
          (this.flapRim ??= {})[surface.name === 'skullOuter' ? 'outer' : 'inner'] = flap;
        }
      }
      const intact = display.intact.find((p) => p.mesh.name === 'source-surface:' + surface.name)!;
      this.buildingFixedBone = name === 'bone';
      const fixedPiece = this.piece(geometryOf(fixed.positions, fixed.normals, fixed.indices), intact.layer, intact.kind, 'surface', cellsOfPart(fixed, surface.ownerCells.map((c, i) => (c >= 0 ? c : surface.cells[i])) as Int32Array), 'head');
      this.buildingFixedBone = false;
      fixedPiece.mesh.castShadow = !STATIC_SHADOWLESS.has(surface.name);
      fixedPiece.mesh.name = `source-fixed:${surface.name}`;
      display.fixed.push(fixedPiece);
      if (name === 'dura') this.bindVacancy(fixedPiece.mesh, true);
      if (name === 'bone') flapTables.set(surface.name, flap);
      // The bone flap's cut edge lies on the rim's contour, up to a kerf beyond its own cells: bind farther.
      const flapPiece = this.flapPiece(flap, partAttribute(flap, edge), intact.layer, intact.kind, 'surface', cellsOfPart(flap, surface.ownerCells.map((c, i) => (c >= 0 ? c : surface.cells[i])) as Int32Array), body, view, flapBound, name === 'bone' ? BONE_FLAP_BIND_REACH : 4);
      flapPiece.piece.mesh.name = `source-flap:${surface.name}`;
      display.flaps.push(flapPiece);
      // Cut faces: a smooth wall from the outer surface's cut edge down to the inner outline
      // (scalp and bone), or the membrane's own thickness (dura), drawn with its tissue layers.
      const outerSurface = name === 'scalp' ? surface.name === 'skin' : name === 'bone' ? surface.name === 'skullOuter' : name === 'dura';
      // Bone: the kerf walls are the drilled walls of the engine's removed bone (`buildBoneWalls`).
      if (outerSurface && name !== 'bone' && (innerLoop || name === 'dura')) {
        const wallLayer = name === 'dura' ? intact.layer : (this.layerOfKind('galea') ?? intact.layer);
        const wallKind = name === 'dura' ? 'dura' : 'extracranial'; // the cut scalp shows dermis and fat, not galea
        const faceKind: CutFaceKind = name === 'dura' ? 'dura' : 'scalp';
        const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
        for (const [part, side] of [[fixed, 'fixed'], [flap, 'flap']] as const) {
          if (!part.cutEdges.length) continue;
          const wall = name === 'dura' ? sheetEdgeWall(part, this.duraThicknessMm / spacing)
            : kerfWall(part, innerLoop!, this.outwardVoxel, 0, name === 'scalp' && side === 'fixed' ? SCALP_GAPE_BEVEL_MM / spacing : 0);
          const geometry = new THREE.BufferGeometry();
          geometry.setAttribute('position', new THREE.BufferAttribute(wall.positions, 3));
          geometry.setIndex(new THREE.BufferAttribute(wall.indices, 1));
          geometry.computeVertexNormals();
          const normalsWall = geometry.getAttribute('normal').array as Float32Array;
          let piece: Piece;
          if (side === 'fixed') {
            piece = this.piece(geometryOf(wall.positions, normalsWall, wall.indices), wallLayer, wallKind, 'wall', voxelCells(wall.positions, this.shape), 'head');
            piece.mesh.name = `source-kerf-wall:${name}:fixed`;
            display.fixed.push(piece);
          } else {
            const wallPart: MeshPart = {positions: wall.positions, normals: normalsWall, indices: wall.indices, source: new Int32Array(wall.positions.length / 3).fill(-1),
              between: new Float32Array(wall.positions.length), cutEdges: new Uint32Array()};
            const flapWall = this.flapPiece(wallPart, null, wallLayer, wallKind, 'wall', voxelCells(wall.positions, this.shape), body, view, () => true);
            flapWall.piece.mesh.name = `source-kerf-wall:${name}:flap`;
            display.flaps.push(flapWall);
            piece = flapWall.piece;
          }
          const target = piece.mesh.geometry;
          target.setAttribute('cutDepth', new THREE.BufferAttribute(wall.cutDepth.map((v) => v * spacing), 1));
          target.setAttribute('cutTotal', new THREE.BufferAttribute(wall.cutTotal.map((v) => v * spacing), 1));
          cutFaceFinish(piece.mesh.material as THREE.MeshStandardMaterial, faceKind);
          geometry.dispose();
        }
      }
    }
    // The bone flap's edge: a ruled strip between its outer and inner table edges (shared positions),
    // carried with the flap.
    const flapOuter = flapTables.get('skullOuter'), flapInner = flapTables.get('skullInner');
    if (name === 'bone' && flapOuter && flapInner) this.buildFlapEdgeWall(flapOuter, flapInner, body, view);
    // The scalp flap's underside: the outer table under the scalp outline, carried with the scalp.
    if (name === 'scalp' && innerLoop) {
      const skull = this.surfaces.get('skullOuter');
      const voxel = this.voxel.get('skullOuter');
      if (skull && voxel) {
        const bounds = [Infinity, -Infinity, Infinity, -Infinity];
        for (let i = 0; i < innerLoop.u.length; i++) {
          bounds[0] = Math.min(bounds[0], innerLoop.u[i]); bounds[1] = Math.max(bounds[1], innerLoop.u[i]);
          bounds[2] = Math.min(bounds[2], innerLoop.v[i]); bounds[3] = Math.max(bounds[3], innerLoop.v[i]);
        }
        const distance = new Float32Array(voxel.positions.length / 3).fill(-1e3);
        const {e1, e2} = innerLoop.basis;
        for (let i = 0; i < distance.length; i++) {
          const p = voxel.positions.subarray(3 * i, 3 * i + 3);
          const u = p[0] * e1[0] + p[1] * e1[1] + p[2] * e1[2], v = p[0] * e2[0] + p[1] * e2[1] + p[2] * e2[2];
          if (u < bounds[0] - 3 || u > bounds[1] + 3 || v < bounds[2] - 3 || v > bounds[3] + 3) continue;
          distance[i] = innerLoop.query(p).distance;
        }
        const {flap} = splitSheet(voxel.positions, voxel.normals, skull.triangles, distance, gap, undefined,
          (t) => distance[skull.triangles[3 * t]] > -5);
        const layer = this.layerOfKind('galea') ?? 'Subcutaneous tissue and galea';
        // Its normals face the skull; the flap's underside faces away from the skin.
        for (let i = 0; i < flap.normals.length; i++) flap.normals[i] = -flap.normals[i];
        const under = this.flapPiece(flap, null, layer, 'galea', 'underside', cellsOfPart(flap, skull.ownerCells.map((c, i) => (c >= 0 ? c : skull.cells[i])) as Int32Array), body, view, () => true);
        under.piece.mesh.name = 'source-flap:scalp-underside';
        display.flaps.push(under);
      }
    }
    display.built = true;
    this.timings[`split-${name}Ms`] = performance.now() - started;
  }

  private layerOfKind(kind: string) {
    for (const piece of this.pieces) if (piece.kind === kind) return piece.layer;
    return [...this.replaced].find((name) => kind === 'galea' ? /galea|subcutaneous/i.test(name) : kind === 'diploe' ? /diplo/i.test(name) : false);
  }

  /** Subdivide only the narrow strip along the source skin outline. Its two banks share the
   * original surface at rest. Their common floor can recede only through contiguous severed cells. */
  private updateAttachedScalp(display: BodyDisplay, body: OperativeExposureBody) {
    const surface = this.surfaces.get('skin'), outline = this.asset.outlines.scalp;
    if (!surface?.bodyEdgeMm || !outline?.inner || this.outwardVoxel[2] < .99999) return;
    const active = !display.displaced && body.seamEdges.length > 0 && body.status !== 'closed';
    let cut = this.scalpCut;
    if (!cut && (display.displaced || body.status === 'closed')) return;
    const key = active ? JSON.stringify([body.seamEdges,body.closedAnchors]) : '';
    if (cut && cut.key === key && cut.members === display.members && cut.owner===this.owner) return;
    const outer = () => rasToVoxel(outline.outer.points, this.affine);
    const profile = () => new ScalpIncision(outer(), rasToVoxel(outline.inner!.points, this.affine), outline.outer.hinge, body.cells, this.shape, this.owner);
    const spacing = Math.hypot(this.affine[0][2],this.affine[1][2],this.affine[2][2]);
    const rebind = !!cut && (cut.members !== display.members || cut.owner !== this.owner);
    if (!cut) {
      const started = performance.now();
      const skin = display.intact.find(p=>p.mesh.name==='source-surface:skin')!;
      const original = skin.mesh.geometry.index!;
      const near: number[] = [], rest: number[] = [], edge=surface.bodyEdgeMm;
      const sourceIndex=surface.triangles;
      for(let i=0;i<sourceIndex.length;i+=3){
        const a=sourceIndex[i],b=sourceIndex[i+1],c=sourceIndex[i+2];
        const outside=Math.min(edge[a],edge[b],edge[c])>KERF_HALF_MM.scalp || Math.max(edge[a],edge[b],edge[c]) < -KERF_HALF_MM.scalp;
        (outside?rest:near).push(a,b,c);
      }
      const {positions,normals}=this.voxel.get('skin')!;
      const parts=splitSheet(positions,normals,Uint32Array.from(near),edge,0);
      const source=profile();
      const banks=[parts.flap,parts.fixed].map((part,side)=>{
        const cells=cellsOfPart(part,skin.cells);
        const geometry=geometryOf(part.positions.slice(),part.normals.slice(),part.indices,true);
        const piece=this.piece(geometry,skin.layer,skin.kind,'surface',cells.slice(),'head',skin.mesh.material as THREE.MeshStandardMaterial);
        piece.mesh.name=side===0?'source-incision:scalp:mobile':'source-incision:scalp:fixed';
        const signed=partAttribute(part,edge);
        const samples=new Int32Array(cells.length).fill(-1), weight=new Float32Array(cells.length), total=new Float32Array(cells.length);
        for(let i=0;i<cells.length;i++){
          const p=part.positions.subarray(3*i,3*i+3), nearest=source.outer.query(p);
          if(Math.abs(p[2]-nearest.outward)>2 || cells[i]<0) continue;
          samples[i]=nearest.index;
          weight[i]=Math.max(0,1-Math.abs(signed[i])/KERF_HALF_MM.scalp);
          total[i]=source.thickness[nearest.index]*spacing;
        }
        geometry.setAttribute('cutDepth',new THREE.BufferAttribute(new Float32Array(cells.length),1).setUsage(THREE.DynamicDrawUsage));
        geometry.setAttribute('cutTotal',new THREE.BufferAttribute(total,1));
        return {piece,part,samples,weight,cells,mobile:side===0};
      });
      cut=this.scalpCut={skin,original,remainder:new THREE.BufferAttribute(Uint32Array.from(rest),1),banks,
        profile:source,members:display.members!,owner:this.owner,covered:new Uint8Array(outline.outer.hinge.length),
        depths:new Float32Array(outline.outer.hinge.length),open:false,key:'',revision:0};
      this.timings.scalpIncisionBuildMs = performance.now() - started;
    } else if (rebind) {
      cut.profile=profile();
      cut.members=display.members!;
      cut.owner=this.owner;
    }
    cut.key=key;
    cut.revision++;
    if (active) {
      const sutured=new Set<number>();
      for (const anchor of body.closedAnchors??[]) {
        const point=body.anchorsMm[anchor];
        const voxel=rasToVoxel(Float32Array.from(point),this.affine);
        sutured.add(Math.round(voxel[0])*this.shape[1]+Math.round(voxel[1]));
      }
      cut.profile.update(body,sutured);
      let changed = rebind;
      for (let i = 0; i < cut.depths.length; i++) {
        const depth = cut.profile.depth(i);
        if (depth !== cut.depths[i]) changed = true;
        cut.depths[i] = depth;
      }
      if (!changed) return;
      cut.covered.fill(0);
      cut.open=false;
      for(const bank of cut.banks) {
        const geometry=bank.piece.mesh.geometry;
        const pos=geometry.getAttribute('position') as THREE.BufferAttribute;
        const depth=geometry.getAttribute('cutDepth') as THREE.BufferAttribute;
        pos.copyArray(bank.part.positions);
        bank.piece.cells.set(bank.cells);
        for(let i=0;i<bank.cells.length;i++) {
          const sample=bank.samples[i], dz=sample<0?0:bank.weight[i]*cut.depths[sample];
          depth.setX(i,dz*spacing);
          if(dz<=1e-5) continue;
          pos.setZ(i,bank.part.positions[3*i+2]-dz);
          bank.piece.cells[i]=cut.profile.cell(sample,dz,bank.mobile);
          cut.covered[sample]=1; cut.open=true;
        }
        pos.needsUpdate=depth.needsUpdate=true;
        geometry.computeVertexNormals();
        const normal=geometry.getAttribute('normal') as THREE.BufferAttribute;
        for(let i=0;i<depth.count;i++) if(depth.getX(i)===0)
          normal.setXYZ(i,bank.part.normals[3*i],bank.part.normals[3*i+1],bank.part.normals[3*i+2]);
        normal.needsUpdate=true;
        geometry.computeBoundingBox(); geometry.computeBoundingSphere();
      }
    } else {
      cut.depths.fill(0);
      cut.covered.fill(0);
      cut.open=false;
    }
    cut.skin.mesh.geometry.setIndex(cut.open?cut.remainder:cut.original);
  }

  private flapPiece(part: MeshPart, _edge: Float32Array | null, layer: string, kind: string, role: SourceRole, cells: Int32Array,
    body: OperativeExposureBody, view: SurgicalView, bound: (i: number) => boolean, reach = 4): Flap {
    const byId = new Map(body.cells.map((id, i) => [id, i]));
    const binding = bindToBody(part.positions, bound, byId, view.scene.shape, reach);
    const restVoxel = part.positions.slice();
    const restRas = voxelToRas(restVoxel, this.affine);
    // Voxel normals back to RAS (affine linear part; spacing is uniform on the working grid).
    const restNormalsRas = new Float32Array(part.normals.length);
    for (let i = 0; i < part.normals.length; i += 3) {
      let len = 0;
      for (let a = 0; a < 3; a++) {
        const value = this.affine[a][0] * part.normals[i] + this.affine[a][1] * part.normals[i + 1] + this.affine[a][2] * part.normals[i + 2];
        restNormalsRas[i + a] = value;
        len += value * value;
      }
      len = Math.sqrt(len) || 1;
      for (let a = 0; a < 3; a++) restNormalsRas[i + a] /= len;
    }
    const geometry = geometryOf(part.positions.slice(), part.normals.slice(), part.indices.slice(), true);
    geometry.setAttribute('finishRestOffset', new THREE.BufferAttribute(new Float32Array(part.positions.length), 3).setUsage(THREE.DynamicDrawUsage));
    const piece = this.piece(geometry, layer, kind, role, cells, 'head');
    // Ownership is a source ID, independent of the compacted array of remaining poses.
    // Reconstruct the original footprint on cold reopen so clipping matches continued practice.
    const sources = body.removedCells?.length ? body.cells.concat(body.removedCells) : body.cells;
    const original = sources === body.cells ? binding :
      bindToBody(restVoxel, bound, new Map(sources.map((id,i) => [id,i])), view.scene.shape, reach);
    const primary = new Int32Array(part.positions.length / 3).fill(-1);
    for (let v = 0; v < primary.length; v++) {
      let best = -1, weight = -1;
      for (let i = original.offsets[v]; i < original.offsets[v + 1]; i++) if (original.weights[i] > weight) { weight = original.weights[i]; best = sources[original.anchors[i]]; }
      primary[v] = best;
    }
    return {piece, restRas, restNormalsRas, restVoxel, binding, primary, reach, baseIndex: part.indices.slice()};
  }

  /** Apply the engine state: body motion, cut seams, planned outlines and removed tissue. */
  update(view: SurgicalView, preparedVessels?:PreparedSceneVessels, shift?:BrainShiftDisplay) {
    const started = performance.now();
    const revision = view.episodeDisplay?.revision;
    const episodeId = view.episodeDisplay?.episodeId;
    this.pialEpisodeDisplay = view.episodeDisplay;
    const nativeFront=!!view.episodeDisplay&&!!materialBoundaryOf(view)?.nativeCutFront;
    if(view.episodeDisplay?.corticalRevision!==undefined||nativeFront)this.cutWallShift=shift;
    const stage = (name: string, from: number, family?: string) => {
      if (episodeId) measureEpisodeField(name, from, {episodeId, revision, family});
      return performance.now();
    };
    // Install a prepared native rim with its own sheet positions in the same turn.
    if(!nativeFront)this.updateSharedPia(view.sourcePialBoundaryV1);
    let at = stage('shared-pia', started, 'sourcePialBoundaryV1');
    const exposure = view.operativeExposureV1;
    const last = this.admitted;
    const held = this.removedSourceCells, removed = last?.removed === view.removed ? held : new Set(view.removed);
    const sameCells = removed === held || (removed.size === held.size && view.removed.every(cell => held.has(cell)));
    if (!sameCells) this.removedSourceCells = removed;
    // Incremental admission: a layer whose inputs are the same objects as at the last update (the bridge's
    // field-level delta keeps unchanged view fields identical) and whose removed cells are unchanged is not
    // touched. Without that identity every layer runs its own cheaper content check, as before.
    const sameRemoved = !!last && sameCells && last.owner === this.owner;
    const boneCells = exposure?.bodies.bone?.cells;
    this.admitted = {owner: this.owner, vesselRegions: this.vesselRegions, exposure, lumen: view.vesselLumenV1, ordinary: this.ordinaryVesselExterior,
      removed:view.removed,boneCells};
    const sameExposureRemoval = sameRemoved || !!view.episodeDisplay && last?.owner === this.owner && !!exposure &&
      (['scalp', 'bone', 'dura'] as const).every(name =>
        exposure.bodies[name].cells.every(cell => held.has(cell) === removed.has(cell)));
    const exposureSame = sameExposureRemoval && !!exposure && last?.exposure === exposure &&
      (!!view.episodeDisplay || unchangedFields(view, ['operativeExposureV1']));
    if (exposure && !exposureSame) for (const name of ['scalp', 'bone', 'dura'] as const) {
      const body = exposure.bodies[name];
      const display = this.bodies.get(name);
      if (!display || !body) continue;
      const displaced = bodyIsDisplaced(body, view.scene.shape, view.scene.affine);
      display.displaced = displaced;
      if (displaced && !display.built) this.buildSplit(name, display, body, view);
      const members = body.cells.join(',');
      if (display.members !== members) {
        const transport = new ExposureBodyTransport(body, view.scene);
        // Membership can shrink on a cut or grow on replay. Offsets into the previous transport are invalid.
        if (display.transport) for (const flap of display.flaps) {
          flap.binding = bindToBody(flap.restVoxel, v => flap.primary[v] >= 0, transport.byId, this.shape, flap.reach);
          flap.piece.mesh.userData.transported = false;
        }
        display.transport = transport;
        display.members = members;
        display.fold = undefined;
      }
      if (name === 'scalp') this.updateAttachedScalp(display,body);
      const changed = display.transport!.update(body.centersMm);
      // The dural leaf folds about the engine's hinge by the bend the engine gave its cells (a sheet
      // one cell thick: per-cell frames tear it at the hinge); other bodies follow their cells.
      const fold = name === 'dura' && changed && body.hingeAxis && body.hingeOriginMm
        ? hingeFoldProfile(display.transport!.rest, display.transport!.current, body.hingeOriginMm, body.hingeAxis, this.outwardRas.toArray()) : null;
      if (fold) display.fold = fold;
      if (displaced) for (const flap of display.flaps) this.moveFlap(flap, display.transport!, changed, removed, body, display.fold);
      this.updateLines(name, display, body, view, exposure);
    }
    const boneChanged = !sameRemoved && (last?.owner !== this.owner || !this.owner ||
      [...removed].some(cell => !held.has(cell) && this.boneRegions.has(this.owner![cell])) ||
      [...held].some(cell => !removed.has(cell) && this.boneRegions.has(this.owner![cell])));
    if (!exposureSame || boneChanged || last?.boneCells !== boneCells) {
      // The legacy kerf owns the authored start only. A new native hole, even a whole
      // cell, must have just one wall and one opening in each table.
      const baseline = (view as {materialBoundaryV1?:MaterialBoundaryView}).materialBoundaryV1?.nativeBaselineRemoved;
      this.updateBoneRemoval(baseline ? new Set(baseline) : removed, boneCells);
    }
    at = stage('exposure-and-bone', at, 'removed');
    this.updateCavity(view, removed);
    at = stage('cavity-update', at, 'materialBoundaryV1');
    this.updateBleeding(view);
    if (this.fieldWall) {
      const sendStarted = performance.now();
      this.sendField();
      this.timings.cavityMs += performance.now() - sendStarted;
    }
    this.wallLining.update(view);
    at = stage('bleeding-and-lining', at, 'vesselBleedingV1');
    this.shareLumenMaterials(!!view.nativeWorldV1&&!!view.episodeDisplay);
    this.vesselDeclaration=view.vesselLumenV1;
    const sameWalls = sameRemoved || (nativeFront && this.sameVesselRemoval(last, held, removed));
    if (!(sameWalls && last && last.lumen === view.vesselLumenV1 && last.ordinary === this.ordinaryVesselExterior &&
      (!!view.episodeDisplay || unchangedFields(view, ['vesselLumenV1'])))) this.updateVesselLumens(removed, preparedVessels);
    at = stage('vessel-update', at, 'vesselLumenV1');
    if(!view.nativeWorldV1||!view.episodeDisplay||!exposureSame||this.addedPieces)this.refreshVisibility();
    this.syncLumenBatches();
    stage('source-visibility', at);
    this.poseNativeHead(view);
    this.updateNativeHeat(view);
    this.timings.updateMs = performance.now() - started;
  }

  /** Native episodes (unit D2, nativeWorld.ts): the scalp, skull and dura sheets, their clipped edges and the cut walls
   * follow the world. A vertex bound to a cell of a rigid body (`detachedCells`) moves rigidly with that body's pose
   * (`rigidBodies`); every other vertex moves by the trilinear `deformation` field of the soft regions at its rest
   * position. Sheet edges and wall rims share their rest points, so the same map keeps them welded. Rest positions stay
   * in each geometry's `nativeRestVoxel` attribute, which the band worker reads. No authored hinge or seam is read. */
  private nativePoseView?: SurgicalView;
  private nativePoseKey: unknown[] = [];
  private nativeRest = new Map<number, {cells: string; centre: NativeVec3}>();
  nativePoseStats = {posedVertices: 0, bodies: 0, deformedCells: 0, poseMs: 0};
  private poseNativeHead(view?: SurgicalView) {
    view ??= this.nativePoseView;
    if (!view?.nativeWorldV1) return;
    this.nativePoseView = view;
    const sheets = (['skin', 'skullOuter', 'skullInner', 'dura'] as const).map(name => this.headPiece(name)?.mesh).filter((m): m is THREE.Mesh => !!m);
    const meshes = [...sheets, ...this.headPatches.map(p => p.patch), ...[...this.headWalls.values()].map(w => w.piece.mesh)];
    const key = [view.deformation, view.rigidBodies, view.detachedCells, view.removed, this.owner, view.scene.regions, ...meshes.map(m => m.geometry)];
    if (key.length === this.nativePoseKey.length && key.every((k, i) => k === this.nativePoseKey[i])) return;
    this.nativePoseKey = key;
    const started = performance.now();
    const kinds = new Map<number, string | undefined>(view.scene.regions.map(r => [r.id, headKind(r)]));
    const removed = this.admitted?.removed === view.removed ? this.removedSourceCells : new Set(view.removed ?? []);
    const owner = this.owner;
    // Cortex displacements cannot contribute to the scalp or dura stencil. Cells at rest still count
    // in its denominator through the tissue predicate below.
    // R1: a persistent row index and tissue rules memoised per topology (`native-head-pose-maps`: the maps of A12).
    const dense = !useReference('native-head-pose-maps');
    const deformation = new NativeDeformation(view.deformation, this.shape, cell => {
      const kind = owner && kinds.get(owner[cell]);
      return !!kind && kind !== 'bone' && !removed.has(cell);
    }, dense ? this.headDeformationIndex ??= new DeformationIndex() : undefined);
    const trace = {episodeId:view.episodeDisplay?.episodeId,revision:view.episodeDisplay?.revision};
    measureEpisodeField('native-deformation', started, {...trace,rows:deformation.cells.size});
    const bodyStart = performance.now();
    const cells = nativeBodyCells(view.detachedCells), poses = nativeBodyPoses(view.rigidBodies);
    for (const id of this.nativeRest.keys()) if (!cells.has(id)) this.nativeRest.delete(id);
    let wall: ReturnType<OperativeSourceScene['nativeWallRows']> | null = null;
    const rest = new Map<number, NativeVec3>();
    for (const [id, list] of cells) {
      // The rest centre of a body's cells is fixed once its cells are known (their masks do not change once owned).
      const signature = list.join(',');
      let held = this.nativeRest.get(id);
      if (!held || held.cells !== signature) {
        if (wall === null) wall = this.nativeWallRows(view);
        this.nativeRest.set(id, held = {cells: signature, centre: nativeRestCentre(list, this.shape, this.affine, wall)});
      }
      rest.set(id, held.centre);
    }
    const pose: NativePose | null = deformation.empty && !cells.size ? null : nativePose(this.shape, this.affine, deformation, poses, cells, rest);
    if (pose && dense) pose.shareBins = true;
    // Each sheet deforms with its own tissue's cells (scalp or dura; bone only moves with a body), never across a
    // removed cell. The sheet edge and the wall rim of one tissue use the same rule, so they stay welded.
    const tissue = (kind: string | undefined) => kind === 'bone' || !kind || !owner ? NO_TISSUE
      : dense ? this.headTissueRule(kind, owner, view.removed, view.scene.regions, kinds, removed)
      : (cell: number) => kinds.get(owner[cell]) === kind && !removed.has(cell);
    const sheetKind = (name: string) => name.endsWith(':skin') ? 'scalp' : name.endsWith(':dura') ? 'dura' : 'bone';
    const meshKind = new Map<THREE.Mesh, string | undefined>([...sheets.map(m => [m, sheetKind(m.name)] as const),
      ...this.headPatches.map(p => [p.patch, sheetKind(p.patch.name)] as const),
      ...[...this.headWalls.values()].map(w => [w.piece.mesh, w.kind] as const)]);
    const rules = new Map<string | undefined, (cell: number) => boolean>();
    measureEpisodeField('native-bodies', bodyStart, {...trace,rows:cells.size});
    const sheetStart = performance.now();
    let moved = 0;
    for (const mesh of meshes) {
      const kind = meshKind.get(mesh);
      if (!rules.has(kind)) rules.set(kind, tissue(kind));
      const n = poseNativeGeometry(mesh.geometry, pose, array => new THREE.BufferAttribute(array, 3), rules.get(kind));
      moved += n;
      if (n) mesh.frustumCulled = false;
    }
    measureEpisodeField('native-sheets', sheetStart, {...trace,rows:moved});
    this.nativePoseStats = {posedVertices: moved, bodies: poses.size, deformedCells: deformation.rowCount, poseMs: performance.now() - started};
  }
  private headDeformationIndex?: DeformationIndex;
  private headTissue = new Map<string, {owner: Uint16Array; removed: unknown; regions: unknown; pages: (Uint8Array | undefined)[];
    rule: (cell: number) => boolean}>();
  /** Membership of a head tissue (scalp or dura, not removed), memoised per cell until the labels, removal or regions
   * change (R1). The same rule object is returned for the same topology, so the sheets of a kind share their bins. */
  private headTissueRule(kind: string, owner: Uint16Array, removedRows: unknown, regions: unknown,
    kinds: Map<number, string | undefined>, removed: ReadonlySet<number>) {
    const held = this.headTissue.get(kind);
    if (held && held.owner === owner && held.removed === removedRows && held.regions === regions) return held.rule;
    const pages: (Uint8Array | undefined)[] = [];
    const rule = (cell: number) => {
      const page = pages[cell >>> 12] ??= new Uint8Array(4096), at = cell & 4095, known = page[at];
      if (known) return known === 2;
      const member = kinds.get(owner[cell]) === kind && !removed.has(cell);
      page[at] = member ? 2 : 1;
      return member;
    };
    this.headTissue.set(kind, {owner, removed: removedRows, regions, pages, rule});
    return rule;
  }
  private heat = new NativeHeatFinish();
  private heatInputs?: {temperature: SurgicalView['temperatureV1']; damage: SurgicalView['coagulationV1']; owner?: Uint16Array};
  private updateNativeHeat(view: SurgicalView) {
    const temperature = view.nativeWorldV1 ? view.temperatureV1 : undefined;
    const damage = view.nativeWorldV1 ? view.coagulationV1 : undefined;
    const owner = this.owner, last = this.heatInputs;
    if (!owner || (!temperature?.keys.length && !damage?.keys.length)) {
      if (last) this.heat.set(null);
      this.heatInputs = undefined;
      return;
    }
    if (!last || temperature !== last.temperature || damage !== last.damage || owner !== last.owner) {
      this.heat.set(nativeHeatBox(this.shape, cell => this.boneRegions.has(owner[cell]), temperature, damage));
      this.heatInputs = {temperature, damage, owner};
    }
    this.bindNativeHeat();
  }
  private bindNativeHeat() {
    if (!this.heatInputs) return;
    // sourceBoneVoxel can jump to a remote owner cell on a smooth table. Keep heat in continuous rest
    // coordinates, aliased to position until the first displacement.
    const head = (mesh: THREE.Mesh) => {
      const g = mesh.geometry;
      const bone = mesh.name.endsWith(':bone') || mesh.name.endsWith(':skullInner') || mesh.name.endsWith(':skullOuter');
      g.setAttribute('heatRest', g.getAttribute(REST_POSITION) ?? g.getAttribute('position'));
      this.heat.install(mesh.material as THREE.Material, bone, 'heatRest');
    };
    for (const name of ['skin', 'skullOuter', 'skullInner', 'dura'] as const) {
      const sheet = this.headPiece(name);
      if (sheet) head(sheet.mesh);
    }
    for (const {patch} of this.headPatches) head(patch);
    for (const {piece} of this.headWalls.values()) head(piece.mesh);
    if (this.pialMesh) this.heat.install(this.pialMesh.material as THREE.Material, false,
      this.pialMesh.geometry.hasAttribute('sourcePialVoxel') ? 'sourcePialVoxel' : 'position');
    if (this.materialBand?.wallMaterial) this.heat.install(this.materialBand.wallMaterial, false);
  }
  /** The wall field's raw rows of a native view, for rest centres (retained masks), when the view still holds them. */
  private nativeWallRows(view: SurgicalView) {
    const rows = (view as {materialBoundaryV1?: {rows?: unknown[]}}).materialBoundaryV1?.rows as Array<[number, number, number[] | null]> | undefined;
    if (!rows?.length) return undefined;
    const keys = new Int32Array(rows.length), data = new Uint32Array(rows.length * 3);
    rows.forEach((row, i) => { keys[i] = row[0]; const mask = row[2]; data[3 * i] = mask ? 0 : 1 << 16; data[3 * i + 1] = mask?.[0] ?? 0; data[3 * i + 2] = mask?.[1] ?? 0; });
    return {keys, data, width: 3, rows: rows.length};
  }

  private pialBoundaryPacket?: EpisodePialPacket;
  private pialEpisodeDisplay?: SurgicalView['episodeDisplay'];
  private pialWorker?: {worker: Worker; seq: number; sentAt?:number; requested?: EpisodePialPacket; wanted?: EpisodePialPacket};
  private pialWorkerFailed = false;
  get episodePialPending() { return !!this.pialWorker?.requested; }
  private stopPialWorker() { this.pialWorker?.worker.terminate(); this.pialWorker = undefined; }

  private queuePialWorker(packet: EpisodePialPacket, mesh: THREE.Mesh, rest: {positions: Float32Array; normals: Float32Array},
    triangles: Uint32Array) {
    if (this.pialWorkerFailed || typeof Worker === 'undefined' || typeof window === 'undefined') return false;
    try {
      if (!this.pialWorker) {
        const worker = new Worker(new URL('./sourceMotion.worker.ts', import.meta.url), {type: 'module'});
        const queue = this.pialWorker = {worker, seq: 0} as NonNullable<OperativeSourceScene['pialWorker']>;
        const fail = () => {
          if (this.pialWorker !== queue) return;
          const wanted = queue.wanted;
          this.stopPialWorker();
          this.pialWorkerFailed = true;
          if (wanted) this.updateSharedPia(wanted);
          this.poseMaterialBand(); this.onAsyncChange?.();
        };
        worker.onerror = worker.onmessageerror = fail;
        worker.onmessage = ({data}: MessageEvent<{type: string; seq: number; result?: EpisodePialResult; cookMs?: number}>) => {
          if (this.pialWorker !== queue || data.seq !== queue.seq || !queue.requested) return;
          if (data.type !== 'pial' || !data.result) { fail(); return; }
          const prepared = queue.requested, wanted = queue.wanted!;
          queue.requested = undefined;
          if(queue.sentAt!==undefined)measureEpisodeField('shared-pia-worker',queue.sentAt,
            {family:'sourcePialBoundaryV1',episodeId:this.pialEpisodeDisplay?.episodeId,
              sampleRevision:prepared.episodeRows?.revision,workerMs:data.cookMs});
          if (prepared !== wanted) { this.queuePialWorker(wanted, mesh, rest, triangles); return; }
          const start = performance.now();
          const {positions, normals, moved, valid, min, max, centre, radius} = data.result;
          for (const [name, values] of [['position', positions], ['normal', normals]] as const) {
            const attr = mesh.geometry.getAttribute(name) as THREE.BufferAttribute;
            attr.clearUpdateRanges();
            attr.set(values);
            attr.needsUpdate = true;
          }
          mesh.geometry.boundingBox ??= new THREE.Box3();
          mesh.geometry.boundingBox.min.fromArray(min); mesh.geometry.boundingBox.max.fromArray(max);
          mesh.geometry.boundingSphere ??= new THREE.Sphere();
          mesh.geometry.boundingSphere.center.fromArray(centre); mesh.geometry.boundingSphere.radius = radius;
          mesh.userData.sharedPialBoundary = valid;
          this.pialTarget = moved.length ? positions : undefined;
          this.pialTargetMoved = moved;
          this.pialNormalsComputed = !!moved.length;
          this.pialBoundaryPacket = prepared;
          this.reposeDrawnPialPatch();
          const ms = performance.now() - start;
          this.pialAdmission = {incremental: 0, changed: positions.length / 3, renormalised: normals.length / 3,
            ms, workerMs: data.cookMs};
          measureEpisodeField('shared-pia-worker-install', start, {family: 'sourcePialBoundaryV1',
            episodeId:this.pialEpisodeDisplay?.episodeId, revision:this.pialEpisodeDisplay?.revision,
            sampleRevision:prepared.episodeRows?.revision, workerMs:data.cookMs,
            rows: positions.length / 3, bytes: positions.byteLength + normals.byteLength});
          this.poseMaterialBand(); this.onAsyncChange?.();
        };
        const source = {positions: rest.positions.slice(), normals: rest.normals.slice(), triangles: triangles.slice(),
          digests: this.surfaces.get('pial')?.sourceDigests};
        worker.postMessage({type: 'pial-init', source} satisfies EpisodePialRequest,
          [source.positions.buffer, source.normals.buffer, source.triangles.buffer]);
      }
      const queue = this.pialWorker;
      queue.wanted = packet;
      if (!queue.requested) {
        const rows = packet.episodeRows!, copy = rows.data.slice();
        queue.requested = packet;
        queue.sentAt = performance.now();
        const request: EpisodePialRequest = {type: 'pial', seq: ++queue.seq, packet: {...packet, episodeRows: {...rows, data: copy}}};
        queue.worker.postMessage(request, [copy.buffer]);
      }
      return true;
    } catch {
      this.stopPialWorker();
      this.pialWorkerFailed = true;
      return false;
    }
  }

  private displacement?:NativeDisplacement;
  get nativeAtlas(){return this.displacement?.lazyRim?this.displacement:undefined;}
  private corticalMotion?:{removed:ReadonlySet<number>;field:NativeCorticalMotion;owner:Uint16Array;regions:ReadonlySet<number>};
  private sampledPia=false;
  private updateSharedPia(packet: EpisodePialPacket | undefined,nativeFront=false,field?:NativeCorticalMotion,hidden?:Uint32Array,prepared?:PoseReply) {
    const mesh = this.pialMesh, rest = this.voxel.get('pial');
    if (!mesh || !rest || !this.asset.pialContactBound) return;
    const prior = this.pialBoundaryPacket;
    const sampling=!!(field&&hidden?.length),resample=sampling||this.sampledPia;
    if (!resample&&(packet === prior || (packet && prior && !packet.episodeRows && !prior.episodeRows && packet.schema === prior.schema &&
        packet.positionsSha256 === prior.positionsSha256 && packet.trianglesSha256 === prior.trianglesSha256 &&
        packet.ownersSha256 === prior.ownersSha256 && packet.positionsByVertexLE === prior.positionsByVertexLE))) return;
    const pristine = this.surfaces.get('pial')?.triangles;
    if (!nativeFront&&this.pialEpisodeDisplay?.corticalRevision===undefined&&packet?.episodeRows && pristine &&
      (this.episodePialPending || largeEpisodePialEdit(prior, packet)) &&
      this.queuePialWorker(packet, mesh, rest, pristine)) return;
    if (!packet?.episodeRows) this.stopPialWorker();
    const started = performance.now();
    const direct = !resample && this.pialTarget && prior && packet && mesh.userData.sharedPialBoundary ?
      updateEpisodePialRanges(this.pialTarget, prior, packet) : null;
    let moves = !direct && packet ? episodePialMoves(packet, rest.positions, this.surfaces.get('pial')?.sourceDigests) : null;
    mesh.userData.sharedPialBoundary = !!(direct || moves);
    this.sampledPia=sampling;
    if(field&&hidden?.length&&pristine instanceof Uint32Array){
      this.pialAdjacency??=vertexFaceAdjacency(pristine,rest.positions.length/3);
      moves=prepared?.sheet??field.sheet(rest.positions,pristine,this.pialAdjacency,hidden,moves);
    }
    this.pialBoundaryPacket = packet?.episodeRows ? packet : packet && {...packet};
    const geometry = mesh.geometry;
    // The packet lists every vertex away from rest. `pialTarget` is rest plus the current packet, kept resident and
    // changed only at the previous and current packet's vertices, so a state costs its moved count, not the mesh.
    let next = rest.positions, candidates: Uint32Array | number[] | null = null;
    if (direct) {
      candidates = direct;
      next = this.pialTarget!;
    } else if (moves?.indices.length) {
      const target = this.pialTarget ??= rest.positions.slice();
      candidates = updatePialTarget(target, rest.positions, this.pialTargetMoved, moves.indices, moves.positions);
      this.pialTargetMoved = moves.indices;
      next = target;
    } else if (this.pialTarget) {
      updatePialTarget(this.pialTarget, rest.positions, this.pialTargetMoved, new Uint32Array(0), new Float32Array(0));
      this.pialTargetMoved = new Uint32Array(0);
    }
    const attribute = geometry.getAttribute('position') as THREE.BufferAttribute;
    const normals = geometry.getAttribute('normal') as THREE.BufferAttribute;
    // Admission by sub-range (incrementalVertexUpdate.ts): once the normals are this full recompute's own, a moved
    // state writes and uploads only its changed vertex rows and the normals of their faces, bit-identically.
    // Normals come from the pristine source triangles: triangles hidden under a material-boundary cut still shade
    // their neighbours as before.
    if (next !== rest.positions && this.pialNormalsComputed && pristine instanceof Uint32Array) {
      this.pialAdjacency ??= vertexFaceAdjacency(pristine, attribute.count);
      const update = applyMovedVertices(geometry, next, candidates, this.pialAdjacency, pristine);
      if (update) {
        if(this.displacement)markSheetProbeEdits(geometry,this.pialAdjacency,update.changedVertices);
        containMovedVertices(geometry, attribute.array as Float32Array, update.changedVertices);
        if(update.normalVertices)this.displacement?.sheetRows(geometry,update.normalVertices);
        if (update.changed && !nativeFront) this.reposeDrawnPialPatch();
        this.pialAdmission = {incremental: 1, changed: update.changed, renormalised: update.renormalised, ms: performance.now() - started};
        return;
      }
    }
    attribute.clearUpdateRanges();
    normals.clearUpdateRanges();
    attribute.set(next);
    if(this.displacement)geometry.userData.nativePoseVersion=(geometry.userData.nativePoseVersion??0)+1;
    else attribute.needsUpdate = true;
    this.pialNormalsComputed = next !== rest.positions;
    if (next !== rest.positions) {
      const indices = pristine ?? geometry.index?.array;
      if (indices instanceof Uint32Array && normals.array instanceof Float32Array) {
        updateIndexedVertexNormals(next, indices, normals.array);
        if(!this.displacement)normals.needsUpdate = true;
      } else geometry.computeVertexNormals();
    } else {
      normals.set(rest.normals);
      if(!this.displacement)normals.needsUpdate = true;
    }
    geometry.computeBoundingBox();
    geometry.computeBoundingSphere();
    this.displacement?.sheetRows(geometry);
    if(!nativeFront)this.reposeDrawnPialPatch();
    this.pialAdmission = {incremental: 0, changed: attribute.count, renormalised: attribute.count, ms: performance.now() - started};
  }
  private pialNormalsComputed = false;
  private pialTarget?: Float32Array;
  private pialTargetMoved: Uint32Array = new Uint32Array(0);
  private pialAdjacency?: VertexAdjacency;
  /** The last shared-pia admission: incremental or whole, vertices written and renormalised, main-thread ms. */
  pialAdmission: {incremental: number; changed: number; renormalised: number; ms: number; workerMs?: number} | null = null;

  // vesselWallOwner rejects every non-vessel cell of a registered grid.
  // A changing brain mask alone cannot change a station, breach or exterior.
  private sameVesselRemoval(last: OperativeSourceScene['admitted'], before: ReadonlySet<number>, after: ReadonlySet<number>) {
    const owner = this.owner;
    if (!owner || last?.owner !== owner || last.vesselRegions.size !== this.vesselRegions.size) return false;
    for (const id of last.vesselRegions) if (!this.vesselRegions.has(id)) return false;
    for (const cell of before) if (!after.has(cell) && this.vesselRegions.has(owner[cell])) return false;
    for (const cell of after) if (!before.has(cell) && this.vesselRegions.has(owner[cell])) return false;
    return true;
  }

  /** Plan a large motion update against the installed source, without mutating scene or pick objects. */
  prepareVesselMotion(view:SurgicalView,owner:Uint16Array|undefined,ordinary:boolean) {
    // In the first-frame path admit any lumen edit with its cut. The
    // synchronous planner uses the very same source paths and ownership.
    if(view.nativeWorldV1&&view.episodeDisplay&&this.materialBand?.direct)return undefined;
    if(!owner||owner!==this.owner||ordinary!==this.ordinaryVesselExterior)return undefined;
    if(this.admitted?.lumen===view.vesselLumenV1&&
      (view.episodeDisplay?this.admitted?.removed===view.removed:unchangedFields(view,['vesselLumenV1','removed'])))return undefined;
    const vesselIds=view.scene.regions.filter(region=>region.material==='vessel').map(region=>region.id);
    if(vesselIds.length!==this.vesselRegions.size||vesselIds.some(id=>!this.vesselRegions.has(id)))return undefined;
    const removed=new Set(view.removed);
    if(view.episodeDisplay&&materialBoundaryOf(view)?.nativeCutFront&&this.admitted?.lumen===view.vesselLumenV1&&
      this.admitted?.ordinary===ordinary&&this.sameVesselRemoval(this.admitted,this.removedSourceCells,removed))return undefined;
    const plan=this.planVesselLumens(view.vesselLumenV1,removed);
    if(!plan||plan.walls.length<64)return undefined;
    const counts=new Map<number,number>();
    if(plan.exteriorPaths.size)for(const index of plan.exteriorPaths)
      counts.set(index,(this.vesselFacesByPath(plan.source.asset).get(index)?.length??0)/3);
    return {plan,counts};
  }

  private planVesselLumens(declaration:SurgicalView['vesselLumenV1'],removed:ReadonlySet<number>):VesselScenePlan|undefined {
    const asset=this.asset.vessels;
    if(!asset||(!this.lumenKey&&!declaration))return;
    const sourcePaths=asset.segmentKind.length;
    const paths=new Map<number,VesselLumenSegment>();
    const replacedPaths=new Set<number>();
    const lostPaths=new Set<number>();
    const suppressedSpans=new Map<number,Set<number>>();
    const unresolvedSpans=new Map<number,Set<number>>();
    const exteriorPaths=new Set<number>();
    const source={asset,affine:this.affine,owner:this.owner,vesselRegions:this.vesselRegions,cellCount:this.shape[0]*this.shape[1]*this.shape[2]};
    const wallOwner=(cell:number|null)=>vesselWallOwner(source,removed,cell);
    if(asset.centrelineSha256&&asset.centrelineSha256===declaration?.sourceCentrelineSha256){
      for(const row of declaration.segments){
        const i=row.sourcePathIndex;
        if(!Number.isInteger(i)||i<0||i>=sourcePaths||replacedPaths.has(i)||
          row.pointsRasMm.length!==asset.centrelineOffsets[i+1]-asset.centrelineOffsets[i])continue;
        replacedPaths.add(i);
        if(row.continuity==='source-wall-support-removed'){
          lostPaths.add(i);
          continue;
        }
        if(row.unsupportedSpans?.length)suppressedSpans.set(i,new Set(row.unsupportedSpans));
        if(row.unresolvedSourceSpans?.length)unresolvedSpans.set(i,new Set(row.unresolvedSourceSpans));
        const breach=row.lateralBreach;
        paths.set(i,{...row,sourceCells:row.sourceCells.map(wallOwner),
          localizedEndClippingRevision:declaration.localizedEndClippingRevision,
          ...(breach&&breach.sourceCell!==undefined?{lateralBreach:{...breach,sourceCell:wallOwner(breach.sourceCell)}}:{})});
        // A local source-coverage boundary is not an operative cut. Keep a
        // single native exterior through it in the ordinary microscope only.
        const unresolved=row.unresolvedSourceSpans?.length??0;
        if(this.ordinaryVesselExterior&&unresolved>0&&unresolved<row.pointsRasMm.length-1&&
            !row.unsupportedSpans?.length&&!row.cut&&!breach){
          const faces=this.vesselFacesByPath(asset).get(i);
          if(faces?.length)exteriorPaths.add(i);
        }
      }
    }
    const shapeKeys=new Map([...paths].map(([index,row])=>[index,JSON.stringify([row.pointsRasMm,row.lumenRadiiMm,
      row.wallThicknessMm,row.cut,row.unsupportedSpans,row.unresolvedSourceSpans,row.localizedEndClippingRevision])]));
    const pieceKeys=new Map([...paths].map(([index,{id,sourceCells,lateralBreach:b}])=>{
      // The signed source exterior has its own wall owners, independent of the lumen stations.
      let excluded: number[] | undefined;
      if (exteriorPaths.has(index)) {
        let owners = this.sourceWallOwners.get(index);
        if (!owners) {
          const faces = this.vesselFacesByPath(asset).get(index)!;
          owners = [...new Set(faces.map(vertex => asset.wallCells[vertex]))].filter(cell => cell >= 0);
          this.sourceWallOwners.set(index, owners);
        }
        excluded = owners.filter(cell => wallOwner(cell) === null);
      }
      return [index,JSON.stringify([id,shapeKeys.get(index),sourceCells,excluded,b&&[b.station,b.sourceCell,b.innerRasMm,b.outerRasMm,b.openingRadiusMm]])] as const;
    }));
    const spanMask=(rows:Map<number,Set<number>>)=>[...rows].sort(([a],[b])=>a-b).map(([index,spans])=>[index,[...spans]]);
    const maskKey=JSON.stringify([[...replacedPaths].sort((a,b)=>a-b),[...lostPaths].sort((a,b)=>a-b),
      spanMask(suppressedSpans),spanMask(unresolvedSpans),[...exteriorPaths].sort((a,b)=>a-b)]);
    const key=JSON.stringify([!!declaration,maskKey,[...pieceKeys]]);
    if(this.lumenKey===key)return;
    const point=(i:number)=>new THREE.Vector3().fromArray(asset.centrelinePoints,3*i);
    const ends=new Map([...replacedPaths].map(i=>{
      const a=asset.centrelineOffsets[i],b=asset.centrelineOffsets[i+1]-1;
      const start=point(a),end=point(b);
      return [i,[start,end]] as const;
    }));
    const byNode=new Map<string,Set<number>>();
    const node=(point:THREE.Vector3)=>point.toArray().join(',');
    for(const [index,terminals] of ends)for(const point of terminals){
      const key=node(point),paths=byNode.get(key)??new Set<number>();
      paths.add(index);
      byNode.set(key,paths);
    }
    const walls:VesselMotionPlan['walls']=[],geometryKeys=new Map<number,string>();
    for(const index of paths.keys()){
      const [start,end]=ends.get(index)!;
      const atStart=byNode.get(node(start))!,atEnd=byNode.get(node(end))!;
      const neighbors=new Set([...atStart,...atEnd]);
      neighbors.delete(index);
      const adjacent=[...neighbors].filter(i=>paths.has(i)).sort((a,b)=>a-b);
      const unresolved=[atStart.size===1,atEnd.size===1] as const;
      const exterior=exteriorPaths.has(index);
      const geometryKey=JSON.stringify([pieceKeys.get(index),exterior,unresolved,adjacent.map(i=>shapeKeys.get(i))]);
      if(this.lumenPieces.get(index)?.geometryKey===geometryKey)continue;
      walls.push({index,adjacent,unresolved,exterior});
      geometryKeys.set(index,geometryKey);
    }
    return {source,baseKey:this.lumenKey,key,maskKey,hasDeclaration:!!declaration,walls,paths,removed,
      replacedPaths,lostPaths,suppressedSpans,unresolvedSpans,exteriorPaths,geometryKeys};
  }

  // Each path keeps its own triangles, source cells, visibility and ray
  // target. In a native episode a layer, vessel kind and side fully
  // determine the material. Three uploads its uniforms once per run.
  private lumenMaterials?:Map<string,THREE.MeshStandardMaterial>;
  private lumenBatches?:NativeVesselBatches;
  private lumenBatchDirty=false;
  private syncLumenBatches(){
    if(!this.lumenBatches||!this.lumenBatchDirty)return;
    this.lumenBatches.sync(this.lumenPieces.values());
    this.lumenBatchDirty=false;
  }
  private lumenMaterial(layer:string,kind:string,exterior:boolean){
    const key=JSON.stringify([layer,kind,exterior]);
    const prior=this.lumenMaterials?.get(key);
    if(prior)return prior;
    const material=this.material(layer,kind,'vessel');
    if(exterior)material.side=THREE.FrontSide;
    this.lumenMaterials?.set(key,material);
    return material;
  }
  private shareLumenMaterials(share:boolean){
    const previous=this.lumenMaterials;
    if(share===!!previous)return;
    this.lumenBatches?.dispose();
    this.lumenBatches=share&&!useReference('native-vessel-paths')?new NativeVesselBatches(this.group):undefined;
    this.lumenBatchDirty=share;
    this.lumenMaterials=share?new Map():undefined;
    // A prepared scene can be reused on entry or return to Rehearse.
    for(const {piece:{mesh,layer,kind}} of this.lumenPieces.values()){
      const old=mesh.material as THREE.MeshStandardMaterial;
      const material=this.lumenMaterial(layer,kind,this.vesselExteriors.has(mesh));
      material.color.copy(old.color);
      mesh.material=material;
      if(!previous)old.dispose();
    }
    previous?.forEach(material=>material.dispose());
  }

  private updateVesselLumens(removed:ReadonlySet<number>,prepared?:PreparedSceneVessels) {
    const canUsePrepared=prepared&&prepared.plan.source.owner===this.owner&&prepared.plan.baseKey===this.lumenKey;
    const plan=canUsePrepared?prepared.plan:this.planVesselLumens(this.vesselDeclaration,removed);
    if(!plan)return;
    const {source,key,maskKey,paths,replacedPaths,lostPaths,suppressedSpans,unresolvedSpans,exteriorPaths,geometryKeys}=plan;
    const asset=source.asset, sourcePaths=asset.segmentKind.length;
    const walls=canUsePrepared?prepared.walls:buildVesselMotion(source,plan,exteriorPaths.size?this.vesselFacesByPath(asset):undefined);
    if(this.lumenPathsKey!==maskKey){
      const spanForVertex=new Map<number,number>();
      const sourceSpan=(vertex:number,owner:number)=>{
        const known=spanForVertex.get(vertex);
        if(known!==undefined)return known;
        const world=new THREE.Vector3().fromArray(asset.wallPositions,3*vertex);
        const first=asset.centrelineOffsets[owner],last=asset.centrelineOffsets[owner+1]-1;
        const axis=new THREE.Line3();
        const candidate=new THREE.Vector3();
        let closest=-1,best=Infinity;
        for(let i=first;i<last;i++){
          axis.start.fromArray(asset.centrelinePoints,3*i);
          axis.end.fromArray(asset.centrelinePoints,3*(i+1));
          const distance=axis.closestPointToPoint(world,true,candidate).distanceToSquared(world);
          if(distance<best){best=distance;closest=i-first;}
        }
        spanForVertex.set(vertex,closest);
        return closest;
      };
      // Source-only continuations remain visible but have no authoritative
      // wall pick. Accepted erasure also suppresses mixed stock faces.
      for(const {piece,indices} of this.sourceVesselPieces){
        const keep:number[]=[];
        const estimates=new Set<number>();
        if(replacedPaths.size)for(let i=0;i<indices.length;i+=3){
          const ids=[indices[i],indices[i+1],indices[i+2]];
          const owners=ids.map(v=>asset.wallSegment[v]);
          if(owners.every(owner=>owner===owners[0])&&exteriorPaths.has(owners[0]))continue;
          if(ids.some((id,i)=>lostPaths.has(owners[i])||suppressedSpans.get(owners[i])?.has(sourceSpan(id,owners[i]))))continue;
          const unknown=ids.map((id,i)=>unresolvedSpans.get(owners[i])?.has(sourceSpan(id,owners[i]))??false);
          const outsideModel=owners.map(owner=>!replacedPaths.has(owner));
          if(!outsideModel.some(Boolean)&&!unknown.every(Boolean))continue;
          if(unknown.some(Boolean))estimates.add(keep.length/3);
          keep.push(...ids);
        }
        piece.mesh.geometry.setIndex(new THREE.BufferAttribute(replacedPaths.size?Uint32Array.from(keep):indices,1));
        piece.mesh.userData.sourceEstimateFaces=estimates;
      }
      this.lumenPathsKey=maskKey;
    }
    const replaced=new Set(walls.map(wall=>wall.index));
    for(const [index,{piece}] of this.lumenPieces)if(!paths.has(index)||replaced.has(index)){
      this.lumenBatchDirty=true;
      this.vesselExteriors.delete(piece.mesh);
      piece.mesh.removeFromParent();
      piece.mesh.geometry.dispose();
      piece.mesh.customDepthMaterial?.dispose();
      if(!this.lumenMaterials)(piece.mesh.material as THREE.Material).dispose();
      this.pieces.splice(this.pieces.indexOf(piece),1);
      this.lumenPieces.delete(index);
    }
    if(walls.length)this.lumenBatchDirty=true;
    for(const {index,positions,normals,indices,cells,rimTriangles,exterior} of walls){
      const kind=asset.segmentKind[index]===1?'artery':asset.segmentKind[index]===2?'vein':'unknown';
      const stock=this.sourceVesselPieces.find(({piece})=>piece.mesh.userData.vesselKind===kind)?.piece;
      const layer=stock?.layer??this.sourceVesselPieces[0]?.piece.layer??'Vessel (source estimate)';
      const geometry=new THREE.BufferGeometry();
      geometry.setAttribute('position',new THREE.BufferAttribute(positions,3));
      geometry.setAttribute('normal',new THREE.BufferAttribute(normals,3));
      geometry.setIndex(new THREE.BufferAttribute(indices,1));
      geometry.computeBoundingSphere();
      const tissue=kind==='unknown'?'vessel':kind;
      const wall=this.piece(geometry,layer,tissue,'vessel',cells,'vessel',this.lumenMaterial(layer,tissue,!!exterior),false);
      wall.mesh.name=(exterior?'operative-vessel-source-exterior:':'operative-vessel-lumen:')+paths.get(index)!.id;
      if(exterior){
        this.vesselExteriors.set(wall.mesh,{...exterior,path:index,masked:[]});
        geometry.userData.sourceExteriorTriangles=exterior.sourceTriangles;
        geometry.userData.acceptedLiningTriangles=exterior.liningTriangles;
        wall.mesh.userData.sourceEstimateFaces=exterior.estimates;
        // From inside the supported bore, see the inward-facing analytic lining.
        (wall.mesh.material as THREE.MeshStandardMaterial).side=THREE.FrontSide;
      }
      wall.mesh.userData.vesselKind=kind;
      wall.mesh.userData.openRimTriangles=rimTriangles;
      (wall.mesh.material as THREE.MeshStandardMaterial).color.set(SOURCE_VESSEL_COLORS[kind]);
      this.lumenPieces.set(index,{piece:wall,geometryKey:geometryKeys.get(index)!});
    }
    const displayed=[...this.lumenPieces.values()].filter(({piece})=>(piece.mesh.geometry.index?.count??0)>0);
    this.lumenCoverage=plan.hasDeclaration?{renderedPaths:displayed.length-exteriorPaths.size,sourcePaths,sourceExteriorPaths:exteriorPaths.size,
      openCuts:displayed.filter(({piece})=>piece.mesh.userData.openRimTriangles>0).length}:null;
    this.lumenKey=key;
  }

  private vesselFacesByPath(asset:NonNullable<OperativeSourceAsset['vessels']>) {
    return this.sourceVesselFaces??=vesselFacesByPath(asset);
  }

  private moveFlap(flap: Flap, transport: ExposureBodyTransport, changed: boolean, removed: ReadonlySet<number>, body: OperativeExposureBody, fold?: HingeFold) {
    const geometry = flap.piece.mesh.geometry;
    const position = geometry.getAttribute('position') as THREE.BufferAttribute, normal = geometry.getAttribute('normal') as THREE.BufferAttribute;
    if (changed || !flap.piece.mesh.userData.transported) {
      if (fold) foldVertices(fold, flap.restRas, flap.restNormalsRas, this.affine, position.array as Float32Array, normal.array as Float32Array);
      else transportVertices(flap.binding, transport, flap.restRas, flap.restNormalsRas, this.affine, position.array as Float32Array, normal.array as Float32Array);
      const offset = geometry.getAttribute('finishRestOffset') as THREE.BufferAttribute, o = offset.array as Float32Array, p = position.array as Float32Array;
      for (let i = 0; i < o.length; i++) o[i] = flap.restVoxel[i] - p[i];
      position.needsUpdate = normal.needsUpdate = offset.needsUpdate = true;
      geometry.computeBoundingSphere();
      geometry.computeBoundingBox();
      flap.piece.mesh.userData.transported = true;
    }
    // Body cells the engine removed (a kerf, an evacuated flap) take their part of the flap with them.
    const gone = (body.removedCells ?? []).concat(body.cells.filter(id => removed.has(id)));
    const last = flap.goneIds;
    if (last && last.length === gone.length && gone.every((id, i) => id === last[i])) return;
    flap.goneIds = gone;
    const goneSet = new Set(gone);
    const base = flap.baseIndex, kept: number[] = [];
    for (let t = 0; t < base.length; t += 3) {
      const a = flap.primary[base[t]], b = flap.primary[base[t + 1]], c = flap.primary[base[t + 2]];
      if ((a >= 0 && goneSet.has(a)) && (b >= 0 && goneSet.has(b)) && (c >= 0 && goneSet.has(c))) continue;
      kept.push(base[t], base[t + 1], base[t + 2]);
    }
    geometry.setIndex(new THREE.BufferAttribute(Uint32Array.from(kept), 1));
  }

  private updateLines(name: SourceBodyName, display: BodyDisplay, body: OperativeExposureBody, view: SurgicalView,
    exposure: NonNullable<SurgicalView['operativeExposureV1']>) {
    const outline = this.asset.outlines[name]?.outer;
    if (!outline) return;
    // The layer above must be open before this outline is visible at all.
    const above = name === 'scalp' ? null : name === 'bone' ? exposure.bodies.scalp : exposure.bodies.bone;
    const exposed = !above || bodyIsDisplaced(above, view.scene.shape, view.scene.affine);
    const key = JSON.stringify([display.displaced, exposed, body.cutCount, body.seamEdges.length, body.seamEdges[0], body.seamEdges.at(-1),
      name==='scalp'?this.scalpCut?.revision:0]);
    if (key === display.lineKey) return;
    display.lineKey = key;
    for (const child of [...display.lines.children]) {
      child.removeFromParent();
      const mesh = child as THREE.Mesh;
      mesh.geometry.dispose();
      (mesh.material as THREE.Material).dispose();
    }
    if (display.displaced || !exposed) return;
    const cut = cutOutlinePoints(outline, body.cutCount >= body.edgeCount && body.edgeCount > 0 ? [] : body.seamEdges, view.scene.shape, view.scene.affine);
    if (body.cutCount >= body.edgeCount && body.edgeCount > 0) for (let i = 0; i < cut.length; i++) cut[i] = outline.hinge[i] ? 0 : 1;
    if (name === 'scalp' && this.scalpCut?.open)
      for (let i=0; i<cut.length; i++) if (this.scalpCut.covered[i]) cut[i]=1;
    const lift = name === 'scalp' ? 0.2 : 0.15;
    const point = (i: number) => [0, 1, 2].map((a) => outline.points[3 * i + a] + this.outwardRas.getComponent(a) * lift);
    const planned = new Uint8Array(cut.length);
    // The hinge (the flap's uncut base) is not part of the planned cut.
    for (let i = 0; i < cut.length; i++) planned[i] = cut[i] || outline.hinge[i] ? 0 : 1;
    const marked = name==='scalp' && this.scalpCut?.open ? cut.map((flag,i)=>this.scalpCut!.covered[i]?0:flag) : cut;
    // The bone's cut is drawn as the kerf itself (the engine's removed bone), not a seam line on the plan.
    if (name !== 'bone') for (const run of runs(marked)) display.lines.add(Object.assign(tube(run.map(point), name === 'scalp' ? 0.22 : 0.3, SEAM_COLORS[name], false), {name: `source-seam:${name}`}));
    if (planned.every(Boolean)) display.lines.add(Object.assign(tube([...Array(cut.length).keys()].map(point), 0.3, PLANNED_COLOR, true), {name: `source-planned:${name}`}));
    else for (const run of runs(planned)) display.lines.add(Object.assign(tube(run.map(point), 0.25, PLANNED_COLOR, false), {name: `source-planned:${name}`}));
  }

  /** Clip the two skull tables and expose just those cut faces which abut surviving bone.
   * All input is in the original material frame. The bone flap is a rigid engine body. */
  /** Materials of replaced bone and drilled-hole walls. Disposing one before its successor (same shader) is
   * first drawn releases the shared WebGL program, so the next frame compiles it again. They are disposed
   * after the next submitted frame (`releaseRetiredMaterials`, called by the renderer) or with the scene. */
  private readonly retiredMaterials: THREE.Material[] = [];
  private retireMaterial(material: THREE.Material) { this.retiredMaterials.push(material); }
  releaseRetiredMaterials() {
    if (!this.retiredMaterials.length) return;
    for (const material of this.retiredMaterials.splice(0)) material.dispose();
  }
  private updateBoneRemoval(removed: ReadonlySet<number>, flapCells?: readonly number[]) {
    const owner = this.owner, bone = this.bodies.get('bone');
    if (!bone) return;
    const cells = new Set<number>();
    if (owner) for (const cell of removed) if (this.boneRegions.has(owner[cell])) cells.add(cell);
    // Columns cut through the vault open a little below the last removed cell (no inner-table flecks on
    // the dura); once the flap is free a single fixed cell left under a cut is not drawn either.
    let through: Set<number> | undefined;
    if (owner && flapCells?.length && Math.abs(this.outwardVoxel[2]) > 0.999) {
      const columns = boneCutColumns(cells, flapCells, owner, this.boneRegions, this.shape, this.outwardVoxel[2]);
      through = columns.through;
      if (bone.displaced) for (const cell of columns.remnants) { cells.add(cell); through.add(Math.floor(cell / this.shape[2])); }
    }
    const bindingChanged = cells.size > 0 && (owner !== this.boneWallOwner || bone.transport !== this.boneWallTransport);
    const cutChanged = bindingChanged || cells.size !== this.cutBoneCells.size || [...cells].some(cell => !this.cutBoneCells.has(cell));
    if (cutChanged) {
      this.cutBoneCells = cells;
      this.boneWallOwner = owner;
      this.boneWallTransport = bone.transport;
      // A bone cut runs through the vault along the exterior normal: draw it as smooth columns (one
      // kerf whose two sides are the rim and the flap edge) when the grid's third axis is that normal.
      // Along a bone flap the kerf is a band of constant width just outside its smooth outline.
      const field = Math.abs(this.outwardVoxel[2]) <= 0.999 ? cavityField(removalOccupancy(cells), this.shape)
        : flapCells?.length ? flapKerfField(cells, flapCells, this.shape, undefined, through) : columnCutField(cells, this.shape);
      this.boneField = field;
    }
    if (cutChanged || bone.displaced !== this.boneWallDisplaced) {
      const started = performance.now();
      this.boneWallDisplaced = bone.displaced;
      // With the flap free the fixed skull is also open through the flap's columns (no fixed bone there).
      let fixedField = this.boneField;
      if (fixedField && owner && bone.displaced && flapCells?.length && Math.abs(this.outwardVoxel[2]) > 0.999) {
        const open = new Set([...cells, ...flapCells]);
        fixedField = flapKerfField(open, flapCells, this.shape, undefined, boneCutColumns(open, [], owner, this.boneRegions, this.shape, this.outwardVoxel[2]).through);
      }
      // The tables are cut by geometry (below); the fixed skull has no fragment clip. The lifted flap keeps
      // a clip only for holes drilled within the flap itself (its rim is the planned outline, cut exactly).
      this.fixedBoneClip.set(null);
      const flapColumns = new Set((flapCells ?? []).map(c => Math.floor(c / this.shape[2])));
      const onFlap = [...cells].filter(c => flapColumns.has(Math.floor(c / this.shape[2])));
      this.boneClip.set(bone.displaced && onFlap.length && Math.abs(this.outwardVoxel[2]) > 0.999 ? columnCutField(onFlap, this.shape) : null);
      for (const {piece} of this.boneWalls) {
        piece.mesh.removeFromParent();
        piece.mesh.geometry.dispose();
        this.retireMaterial(piece.mesh.material as THREE.Material);
        this.pieces.splice(this.pieces.indexOf(piece), 1);
      }
      this.boneWalls = [];
      // The tables are cut along the iso-line of the engine's removed bone columns (σ 0.7 cell, open from the
      // removed bottom up), smoothed along the cut: before the flap moves the intact tables; once it is free
      // the whole fixed table, with the flap's columns open too (no fixed bone there).
      let cutField = this.boneField, innerField = this.boneField;
      const fields = owner ? this.boneTableFields(cells, flapCells, bone.displaced, owner) : null;
      if (fields) ({outer: cutField, inner: innerField} = fields);
      else if (bone.displaced) cutField = innerField = fixedField;
      const columnar = !!fields;
      const side = this.cutBoneTables(bone.displaced ? bone.fixed : bone.intact, cutField, innerField, columnar), sideField = cutField;
      const wallStarted = performance.now();
      if (sideField && owner && side.outer && side.inner) this.buildBoneCutWall(side.outer, side.inner, sideField, owner);
      this.timings.boneWallMs = performance.now() - wallStarted;
      this.boneRim = sideField && side.outer && side.inner ? {outer: side.outer, inner: side.inner, field: sideField, displaced: bone.displaced} : null;
      this.timings.boneCutMs = performance.now() - started;
    }
  }

  /** Cut the outer and inner table pieces of a side along the field's iso-line (`clipSheet`): the kept
   * part is where the field is below its level, at each vertex's own (rest) position, so on the oblique
   * vault each table's contour lies where the engine's cut columns pass through that table. */
  /** The fields the skull tables are cut along: the engine's removed bone columns (with the flap's columns
   * open once it is free) low-passed in plane, and, for the inner table, the columns cut through the whole
   * vault. Null unless the grid's third axis is the exterior normal (the engine cuts columns along it). */
  private boneTableFields(cells: ReadonlySet<number>, flapCells: readonly number[] | undefined, displaced: boolean, owner: Uint16Array) {
    if (Math.abs(this.outwardVoxel[2]) <= 0.999 || !cells.size) return null;
    const open = displaced && flapCells?.length ? new Set([...cells, ...flapCells]) : cells;
    const openThrough = boneCutColumns(open, displaced || !flapCells ? [] : flapCells, owner, this.boneRegions, this.shape, this.outwardVoxel[2]).through;
    const outer = columnCutField(open, this.shape, BONE_TABLE_CUT_SIGMA_CELLS, undefined, openThrough);
    // The inner table is cut only under columns cut through the whole vault (the same low-pass), so its
    // edge lies under the outer edge along the cut columns and the floor of a partial cut stays bone.
    const nz = this.shape[2], throughCells = [...open].filter(c => openThrough.has(Math.floor(c / nz)));
    const inner = throughCells.length ? columnCutField(throughCells, this.shape, BONE_TABLE_CUT_SIGMA_CELLS, undefined, openThrough) : null;
    return {outer, inner};
  }

  /** The whole table `name` (relaxed around the cut) cut along its field's iso-line and smoothed along the
   * cut: the bone side, or with `complementary` the other side (the lifted flap), on the same contour. */
  private cutTable(name: 'skullOuter' | 'skullInner', base: {positions: Float32Array; normals: Float32Array; indices: Uint32Array},
    outerField: CavityField | null, innerField: CavityField | null, innerInPlane: boolean, complementary = false,
    limit?: (x: number, y: number) => number) {
    const count = base.positions.length / 3, value = new Float32Array(count).fill(complementary ? -1 : 1);
    // The registered tables carry sub-millimetre height noise that would show along a cut edge: they are
    // relaxed around the cut, tapering to the stored surface.
    const field = name === 'skullOuter' ? outerField : innerField;
    let mark = performance.now();
    const positions = field ? relaxTableAround(base, field) : base.positions;
    this.timings[`boneRelax-${name}Ms`] = performance.now() - mark; mark = performance.now();
    const o = this.outwardVoxel, into = name === 'skullOuter' ? -1 : 1;
    if (field) {
      const [x0, y0, z0] = field.origin, [x1, y1, z1] = field.size.map((n, a) => field.origin[a] + (n - 1) * field.step);
      for (let v = 0; v < count; v++) {
        const x = positions[3 * v], y = positions[3 * v + 1], z = positions[3 * v + 2];
        // Only this vault (the inner table may lie a few cells under the field's box; never the far skull).
        if (x < x0 - 2 || y < y0 - 2 || x > x1 + 2 || y > y1 + 2 || z > z1 + 2 || z < z0 - (name === 'skullInner' ? 5 : 2)) continue;
        const nx = base.normals[3 * v], ny = base.normals[3 * v + 1], nz = base.normals[3 * v + 2];
        const s = Math.sign(nx * o[0] + ny * o[1] + nz * o[2]) * into || into;
        // With the engine's cut columns along the grid's third axis (the cutter axis) both tables are read
        // along it: the outer half a cell down into the vault, the inner in plane where every through-cut
        // column is open (the top of the field's box). An in-plane step along the table's own normal would
        // carry its normal noise into the edge.
        const f = CAVITY_LEVEL - sampleCavity(field, innerInPlane ? (name === 'skullInner' ? [x, y, z1 - field.step] : [x, y, z - .5 * o[2]])
          : [x + s * nx, y + s * ny, z + s * nz]);
        value[v] = complementary ? -f : f;
        // A second smooth bound (the intersection of both cuts): the flap's side of the kerf only.
        if (limit) value[v] = Math.min(value[v], limit(x, y));
      }
    }
    const part = clipSheet(positions, base.normals, base.indices, value);
    this.timings[`boneClip-${name}Ms`] = performance.now() - mark; mark = performance.now();
    smoothContour(part, {positions, normals: base.normals}, BONE_RIM_SMOOTH_MM);
    this.timings[`boneSmooth-${name}Ms`] = performance.now() - mark;
    return part;
  }

  /** The base (whole, unclipped) sheet of a skull table. */
  private tableBase(name: string) {
    const surface = this.surfaces.get(name as SourceSurface['name']), voxel = this.voxel.get(name);
    return surface && voxel ? {positions: voxel.positions, normals: voxel.normals, indices: surface.triangles,
      cells: surface.ownerCells.map((c, i) => (c >= 0 ? c : surface.cells[i])) as Int32Array} : null;
  }

  private cutBoneTables(pieces: Piece[], outerField: CavityField | null, innerField: CavityField | null, innerInPlane = false) {
    const out: {outer: MeshPart | null; inner: MeshPart | null} = {outer: null, inner: null};
    for (const piece of pieces) {
      const name = piece.mesh.name.replace(/^source-(surface|fixed):/, '');
      if (name !== 'skullOuter' && name !== 'skullInner') continue;
      const mesh = piece.mesh;
      // The fixed skull is static: it is the whole table cut by the fixed side's field (which also opens
      // the flap's columns), not the sheet split at the planned outline, so it ends on one contour.
      const base = (mesh.userData.boneBase ??= this.tableBase(name) ?? {
        positions: Float32Array.from(mesh.geometry.getAttribute('position').array), normals: Float32Array.from(mesh.geometry.getAttribute('normal').array),
        indices: Uint32Array.from(mesh.geometry.getIndex()!.array), cells: (mesh.userData.sourceCells as Int32Array).slice(),
      }) as {positions: Float32Array; normals: Float32Array; indices: Uint32Array; cells: Int32Array};
      const part = this.cutTable(name, base, outerField, innerField, innerInPlane);
      const geometry = geometryOf(part.positions, part.normals, part.indices);
      geometry.setAttribute('sourceBoneVoxel', new THREE.BufferAttribute(Float32Array.from(part.positions), 3));
      const old = mesh.geometry;
      mesh.geometry = geometry;
      old.dispose();
      const cells = cellsOfPart(part, base.cells);
      mesh.userData.sourceCells = cells; piece.cells = cells;
      if (name === 'skullOuter') out.outer = part; else out.inner = part;
    }
    return out;
  }

  /** The lifted bone flap's cut edge: each outer-table edge loop zipped to the inner-table loop under it,
   * as a flap piece with the three bands. */
  private buildFlapEdgeWall(outer: MeshPart, inner: MeshPart, body: OperativeExposureBody, view: SurgicalView) {
    const innerChains = contourChains(inner).filter(c => c.vertices.length > 2), positions: number[] = [], top: boolean[] = [], indices: number[] = [];
    let cx = 0, cy = 0;
    for (let i = 0; i < outer.positions.length; i += 3) { cx += outer.positions[i]; cy += outer.positions[i + 1]; }
    cx /= outer.positions.length / 3; cy /= outer.positions.length / 3;
    for (const chain of contourChains(outer)) {
      if (chain.vertices.length < 3) continue;
      // The inner chain whose points lie nearest in plane.
      const mean = (part: MeshPart, c: number[]) => [0, 1].map(a => c.reduce((sum, v) => sum + part.positions[3 * v + a], 0) / c.length);
      const m = mean(outer, chain.vertices);
      const match = innerChains.filter(c => c.closed === chain.closed).sort((a, b) => {
        const ma = mean(inner, a.vertices), mb = mean(inner, b.vertices);
        return Math.hypot(ma[0] - m[0], ma[1] - m[1]) - Math.hypot(mb[0] - m[0], mb[1] - m[1]);
      })[0];
      if (!match) continue;
      const lower = alignChain(outer.positions, chain.vertices, inner.positions, match.vertices, chain.closed);
      const t0 = positions.length / 3;
      for (const v of chain.vertices) { positions.push(outer.positions[3 * v], outer.positions[3 * v + 1], outer.positions[3 * v + 2]); top.push(true); }
      const b0 = positions.length / 3;
      for (const v of lower) { positions.push(inner.positions[3 * v], inner.positions[3 * v + 1], inner.positions[3 * v + 2]); top.push(false); }
      for (const [s0, i0, s1, i1, s2, i2] of zipper(outer.positions, chain.vertices, inner.positions, lower, chain.closed, true))
        indices.push(...[[s0, i0], [s1, i1], [s2, i2]].map(([side, i]) => (side ? b0 : t0) + i));
    }
    if (!indices.length) return;
    const p = Float32Array.from(positions);
    // Lit outward from the flap (its edge faces away from the flap's middle).
    const index = orientTriangles(Uint32Array.from(indices), (a, b, c) => {
      const u = [0, 1, 2].map(k => p[3 * b + k] - p[3 * a + k]), w = [0, 1, 2].map(k => p[3 * c + k] - p[3 * a + k]);
      const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2]];
      return Math.sign(n[0] * (p[3 * a] - cx) + n[1] * (p[3 * a + 1] - cy));
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(p, 3)); geometry.setIndex(new THREE.BufferAttribute(index, 1));
    geometry.computeVertexNormals();
    const normals = Float32Array.from(geometry.getAttribute('normal').array);
    geometry.dispose();
    const wallPart: MeshPart = {positions: p, normals, indices: index, source: new Int32Array(p.length / 3).fill(-1), between: new Float32Array(p.length), cutEdges: new Uint32Array()};
    const layer = this.layerOfKind('diploe') ?? [...this.boneRegions].map(r => this.regionName.get(r)).find(Boolean) ?? 'bone';
    const wall = this.flapPiece(wallPart, null, layer, 'skull', 'wall', voxelCells(p, this.shape), body, view, () => true, BONE_FLAP_BIND_REACH);
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    const tables = this.tableDepths(p, true);
    const depth = new Float32Array(p.length / 3), total = new Float32Array(p.length / 3);
    for (let v = 0; v < depth.length; v++) {
      const t = tables && tables.depth[v] > -1 ? Math.max(.6, tables.total[v]) : 2;
      total[v] = t * spacing; depth[v] = (top[v] ? .001 : t - .001) * spacing;
    }
    wall.piece.mesh.geometry.setAttribute('cutDepth', new THREE.BufferAttribute(depth, 1));
    wall.piece.mesh.geometry.setAttribute('cutTotal', new THREE.BufferAttribute(total, 1));
    cutFaceFinish(wall.piece.mesh.material as THREE.MeshStandardMaterial, 'bone');
    wall.piece.mesh.name = 'source-drilled-wall:flap';
    wall.piece.mesh.castShadow = false;
    this.bodies.get('bone')!.flaps.push(wall);
  }

  /** The cut wall of the fixed side: a ruled strip from each outer-table contour down to the matching
   * inner-table contour (shared vertices, so the rim is watertight), or, where the engine still holds bone
   * under the cut, down to the field's floor with a smooth floor across. Three bands by depth through the
   * vault. Faces carry the engine bone cell behind them for picking. */
  private buildBoneCutWall(outer: MeshPart, inner: MeshPart, field: CavityField, owner: Uint16Array) {
    const positions: number[] = [], depthTop: number[] = [], indices: number[] = [];
    // Bottom points of walls that stop on the floor, and the floor's own vertices.
    const floorEdge = new Set<number>(), floorFace = new Set<number>();
    const innerChains = contourChains(inner), outerChains = contourChains(outer);
    // In-plane lookup of inner contour vertices (the column field is invariant along the third axis).
    const innerAt = new Map<string, number[]>(), key = (x: number, y: number) => `${Math.floor(x)},${Math.floor(y)}`;
    const innerChainOf = new Int32Array(inner.positions.length / 3).fill(-1);
    innerChains.forEach((chain, c) => chain.vertices.forEach(v => {
      innerChainOf[v] = c;
      const k = key(inner.positions[3 * v], inner.positions[3 * v + 1]);
      (innerAt.get(k) ?? innerAt.set(k, []).get(k)!).push(v);
    }));
    const nearestInner = (x: number, y: number) => {
      let best = 1, found = -1;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (const v of innerAt.get(key(x + a, y + b)) ?? []) {
        const d = Math.hypot(inner.positions[3 * v] - x, inner.positions[3 * v + 1] - y);
        if (d < best) { best = d; found = v; }
      }
      return found;
    };
    const push = (p: ArrayLike<number>, i: number) => { positions.push(p[3 * i], p[3 * i + 1], p[3 * i + 2]); return positions.length / 3 - 1; };
    // The floor under a cut that stops in the vault: walk down the column just inside the cut.
    const out = this.outwardVoxel[2] > 0 ? 1 : -1;
    const floorBelow = (x: number, y: number, z: number) => {
      const e = .35, gx = sampleCavity(field, [x + e, y, z]) - sampleCavity(field, [x - e, y, z]), gy = sampleCavity(field, [x, y + e, z]) - sampleCavity(field, [x, y - e, z]);
      const g = Math.hypot(gx, gy) || 1, ix = x + .4 * gx / g, iy = y + .4 * gy / g;
      let t = 0;
      while (t < 15 && sampleCavity(field, [ix, iy, z - out * (t + .25)]) > CAVITY_LEVEL) t += .25;
      return z - out * t;
    };
    let zipped = 0, floored = 0;
    for (const chain of outerChains) {
      if (chain.vertices.length < 2) continue;
      // Which inner chain lies under this one (most of its vertices within a cell in plane)?
      const votes = new Map<number, number>(), match = chain.vertices.map(v => {
        const i = nearestInner(outer.positions[3 * v], outer.positions[3 * v + 1]);
        if (i >= 0) votes.set(innerChainOf[i], (votes.get(innerChainOf[i]) ?? 0) + 1);
        return i;
      });
      const [best, bestVotes] = [...votes].sort((a, b) => b[1] - a[1])[0] ?? [-1, 0];
      const top = chain.vertices.map(v => push(outer.positions, v));
      for (let k = 0; k < top.length; k++) depthTop.push(1);
      // Zip only to an inner chain lying under (nearly) all of this one, of similar length: a cut through the
      // vault all round. Otherwise each point goes down to the inner contour where the cut is through there,
      // else to the floor (no strip triangle may span across the cut).
      const length = (part: MeshPart, c: number[], closed: boolean) => { let l = 0; for (let k = 1; k < c.length + (closed ? 1 : 0); k++) {
        const a = c[k - 1], b = c[k % c.length]; l += Math.hypot(part.positions[3 * a] - part.positions[3 * b], part.positions[3 * a + 1] - part.positions[3 * b + 1]); } return l; };
      const similar = best >= 0 && Math.abs(length(inner, innerChains[best].vertices, innerChains[best].closed) / (length(outer, chain.vertices, chain.closed) || 1) - 1) < .15;
      if (best >= 0 && similar && bestVotes >= .97 * chain.vertices.length && innerChains[best].closed === chain.closed && innerChains[best].vertices.length > 1) {
        // Through the vault: zip the outer contour to the inner contour (every vertex of both used).
        zipped++;
        const lower = alignChain(outer.positions, chain.vertices, inner.positions, innerChains[best].vertices, chain.closed);
        const bottom = lower.map(v => push(inner.positions, v));
        for (let k = 0; k < bottom.length; k++) depthTop.push(0);
        for (const [s0, i0, s1, i1, s2, i2] of zipper(outer.positions, chain.vertices, inner.positions, lower, chain.closed, true))
          indices.push(...[[s0, i0], [s1, i1], [s2, i2]].map(([side, i]) => side ? bottom[i] : top[i]));
        continue;
      }
      // Into the vault: each outer contour point goes down to the inner contour under it where the cut is
      // through, else to the floor of the cut; the floor closes a closed chain.
      const bottom = chain.vertices.map((v, k) => {
        const x = outer.positions[3 * v], y = outer.positions[3 * v + 1], z = outer.positions[3 * v + 2];
        depthTop.push(0);
        if (match[k] >= 0) return push(inner.positions, match[k]);
        positions.push(x, y, floorBelow(x, y, z));
        floorEdge.add(positions.length / 3 - 1);
        return positions.length / 3 - 1;
      });
      floored++;
      const n = top.length, last = chain.closed ? n : n - 1;
      for (let k = 0; k < last; k++) { const a = k, b = (k + 1) % n; indices.push(top[a], top[b], bottom[b], top[a], bottom[b], bottom[a]); }
      if (chain.closed && n >= 3) {
        const xy = bottom.flatMap(i => [positions[3 * i], positions[3 * i + 1]]);
        const holes = innerChains.filter(c => c.closed);
        const inHole = (x: number, y: number) => holes.some(c => {
          let inside = false;
          for (let i = 0, j = c.vertices.length - 1; i < c.vertices.length; j = i++) {
            const ax = inner.positions[3 * c.vertices[j]], ay = inner.positions[3 * c.vertices[j] + 1], bx = inner.positions[3 * c.vertices[i]], by = inner.positions[3 * c.vertices[i] + 1];
            if ((ay > y) !== (by > y) && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside;
          }
          return inside;
        });
        const floor = triangulatePolygon(xy);
        // The floor has its own vertices (same positions as the wall's bottom: watertight) so it is lit as
        // a floor facing out of the vault, not averaged with the wall.
        const own = new Map<number, number>(), floorVertex = (i: number) => {
          let f = own.get(i);
          if (f === undefined) { positions.push(positions[3 * i], positions[3 * i + 1], positions[3 * i + 2]); depthTop.push(0); f = positions.length / 3 - 1; own.set(i, f); floorFace.add(f); }
          return f;
        };
        for (let t = 0; t < floor.length; t += 3) {
          const [a, b, c] = [bottom[floor[t]], bottom[floor[t + 1]], bottom[floor[t + 2]]];
          const cx = (positions[3 * a] + positions[3 * b] + positions[3 * c]) / 3, cy = (positions[3 * a + 1] + positions[3 * b + 1] + positions[3 * c + 1]) / 3;
          if (!inHole(cx, cy)) indices.push(floorVertex(a), floorVertex(b), floorVertex(c));
        }
      }
    }
    this.timings.boneZippedChains = zipped; this.timings.boneFlooredChains = floored;
    this.timings.boneZippedChains = zipped; this.timings.boneFlooredChains = floored;
    if (!indices.length) return;
    const p = Float32Array.from(positions);
    // Consistent winding per connected piece, lit toward the cut (the field rises into it).
    const index = orientTriangles(Uint32Array.from(indices), (a, b, c) => {
      const u = [0, 1, 2].map(k => p[3 * b + k] - p[3 * a + k]), w = [0, 1, 2].map(k => p[3 * c + k] - p[3 * a + k]);
      const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
      if (floorFace.has(a)) return Math.sign(n[0] * this.outwardVoxel[0] + n[1] * this.outwardVoxel[1] + n[2] * this.outwardVoxel[2]);
      const m = [0, 1, 2].map(k => (p[3 * a + k] + p[3 * b + k] + p[3 * c + k]) / 3);
      const gx = sampleCavity(field, [m[0] + .35, m[1], m[2]]) - sampleCavity(field, [m[0] - .35, m[1], m[2]]);
      const gy = sampleCavity(field, [m[0], m[1] + .35, m[2]]) - sampleCavity(field, [m[0], m[1] - .35, m[2]]);
      return Math.sign(n[0] * gx + n[1] * gy);
    });
    const final = new THREE.BufferGeometry();
    final.setAttribute('position', new THREE.BufferAttribute(p, 3)); final.setIndex(new THREE.BufferAttribute(index, 1));
    final.computeVertexNormals();
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    const tables = this.tableDepths(p, true);
    const depth = new Float32Array(p.length / 3), total = new Float32Array(p.length / 3);
    for (let v = 0; v < depth.length; v++) {
      const t = tables && tables.depth[v] > -1 ? Math.max(.6, tables.total[v]) : 2;
      // The outer contour is depth 0; everything else its depth below the outer table, inside the vault;
      // the floor of a cut that stops in the vault (and the wall's foot on it) reads as diploe.
      const d = depthTop[v] ? 0 : floorEdge.has(v) || floorFace.has(v) ? t / 2 : tables ? tables.depth[v] : t;
      total[v] = t * spacing; depth[v] = Math.min(t - .001, Math.max(.001, d)) * spacing;
    }
    // The floor faces out of the vault.
    const lit = final.getAttribute('normal') as THREE.BufferAttribute, up = this.outwardVoxel;
    for (const v of floorFace) lit.setXYZ(v, up[0], up[1], up[2]);
    final.setAttribute('cutDepth', new THREE.BufferAttribute(depth, 1));
    final.setAttribute('cutTotal', new THREE.BufferAttribute(total, 1));
    final.setAttribute('normal', new THREE.BufferAttribute(Float32Array.from(final.getAttribute('normal').array), 3));
    // The way into the bone at each vertex (down the field's in-plane gradient): picks resolve the engine
    // cell just behind the hit point, not behind a face spanning the whole vault.
    const inward = new Float32Array(p.length);
    for (let v = 0; v < p.length / 3; v++) {
      const x = p[3 * v], y = p[3 * v + 1], z = p[3 * v + 2];
      const gx = sampleCavity(field, [x + .35, y, z]) - sampleCavity(field, [x - .35, y, z]), gy = sampleCavity(field, [x, y + .35, z]) - sampleCavity(field, [x, y - .35, z]);
      const g = Math.hypot(gx, gy) || 1;
      inward[3 * v] = -gx / g; inward[3 * v + 1] = -gy / g;
    }
    final.setAttribute('boneInward', new THREE.BufferAttribute(inward, 3));
    // The engine bone cell behind each face (away from the cut), for picking.
    const [nx, ny, nz] = this.shape, faceCells = new Int32Array(index.length / 3).fill(-1);
    for (let t = 0; t < index.length; t += 3) {
      const c = [0, 1, 2].map(a => (p[3 * index[t] + a] + p[3 * index[t + 1] + a] + p[3 * index[t + 2] + a]) / 3);
      const gx = sampleCavity(field, [c[0] + .35, c[1], c[2]]) - sampleCavity(field, [c[0] - .35, c[1], c[2]]), gy = sampleCavity(field, [c[0], c[1] + .35, c[2]]) - sampleCavity(field, [c[0], c[1] - .35, c[2]]);
      const g = Math.hypot(gx, gy) || 1;
      for (const reach of [.6, 1.1, 1.7]) {
        const [x, y, z] = [c[0] - reach * gx / g, c[1] - reach * gy / g, c[2]].map(Math.round);
        if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) break;
        const cell = (x * ny + y) * nz + z;
        if (this.boneRegions.has(owner[cell]) && !this.cutBoneCells.has(cell)) { faceCells[t / 3] = cell; break; }
      }
    }
    const layer = this.layerOfKind('diploe') ?? [...this.boneRegions].map(r => this.regionName.get(r)).find(Boolean) ?? 'bone';
    const piece = this.piece(final, layer, 'skull', 'wall', new Int32Array(0), 'head');
    cutFaceFinish(piece.mesh.material as THREE.MeshStandardMaterial, 'bone');
    piece.mesh.name = 'source-drilled-wall:fixed';
    piece.mesh.userData.faceCells = faceCells;
    piece.mesh.castShadow = false;
    this.boneWalls.push({piece, onFlap: false});
  }

  /** Depth below the drawn outer table and the drawn vault thickness at each voxel point: the outer and
   * inner table surfaces nearest in the plane (so the cut face's bands match the drawn tables and keep
   * the asset's thickness at that site). Null without both tables. */
  private tableDepths(positions: Float32Array, signed = false) {
    const outer = this.voxel.get('skullOuter')?.positions, inner = this.voxel.get('skullInner')?.positions;
    if (!outer || !inner) return null;
    const out = this.outwardVoxel, ref = Math.abs(out[2]) > .9 ? [1, 0, 0] : [0, 0, 1];
    const u = new THREE.Vector3(...ref).cross(new THREE.Vector3(...out)).normalize(), w = new THREE.Vector3(...out).cross(u);
    const plane = (p: ArrayLike<number>, i: number) => [p[i] * u.x + p[i + 1] * u.y + p[i + 2] * u.z, p[i] * w.x + p[i + 1] * w.y + p[i + 2] * w.z];
    const height = (p: ArrayLike<number>, i: number) => p[i] * out[0] + p[i + 1] * out[1] + p[i + 2] * out[2];
    // Only table vertices near the cut matter: index those within the cut's in-plane box.
    let lo = [Infinity, Infinity], hi = [-Infinity, -Infinity];
    for (let i = 0; i < positions.length; i += 3) { const q = plane(positions, i); lo = [Math.min(lo[0], q[0]), Math.min(lo[1], q[1])]; hi = [Math.max(hi[0], q[0]), Math.max(hi[1], q[1])]; }
    const index = (table: Float32Array) => {
      const buckets = new Map<string, number[]>();
      for (let i = 0; i < table.length; i += 3) {
        const q = plane(table, i);
        if (q[0] < lo[0] - 3 || q[0] > hi[0] + 3 || q[1] < lo[1] - 3 || q[1] > hi[1] + 3) continue;
        const k = `${Math.floor(q[0])},${Math.floor(q[1])}`;
        (buckets.get(k) ?? buckets.set(k, []).get(k)!).push(i);
      }
      return buckets;
    };
    const outerIndex = index(outer), innerIndex = index(inner);
    const dura = signed ? this.voxel.get('dura')?.positions : undefined, duraIndex = dura ? index(dura) : null;
    const nearest = (table: Float32Array, buckets: Map<string, number[]>, q: number[], h: number, above: boolean) => {
      let best = Infinity, value = NaN, sum = 0, weight = 0;
      for (let a = -2; a <= 2; a++) for (let b = -2; b <= 2; b++)
        for (const i of buckets.get(`${Math.floor(q[0]) + a},${Math.floor(q[1]) + b}`) ?? []) {
          const r = plane(table, i), d = (r[0] - q[0]) ** 2 + (r[1] - q[1]) ** 2, th = height(table, i);
          // The table of this vault at this site: the nearest in plane on the expected side, within 12 cells.
          if (Math.abs(th - h) > 12 || (above ? th < h - 1 : th > h + 1)) continue;
          if (d < best) { best = d; value = th; }
          // Signed (cut-wall) depths: a smooth height, inverse-distance weighted within 1.5 cells in plane,
          // so the per-fragment edge where the wall leaves the vault is a smooth line, not vertex noise.
          if (signed && d < 2.25) { const w = 1 / (d + .05); sum += w * th; weight += w; }
        }
      return signed && weight > 0 ? sum / weight : value;
    };
    const count = positions.length / 3, depth = new Float32Array(count), total = new Float32Array(count);
    let found = 0;
    for (let v = 0; v < count; v++) {
      const q = plane(positions, 3 * v), h = height(positions, 3 * v);
      const top = nearest(outer, outerIndex, q, h, true), bottom = nearest(inner, innerIndex, q, h, false);
      if (!Number.isFinite(top) || !Number.isFinite(bottom) || top <= bottom) { depth[v] = signed ? -1 : 0; total[v] = 1; continue; }
      found++;
      depth[v] = signed ? top - h : Math.max(0, top - h); total[v] = Math.max(.5, top - bottom);
      // The cut wall ends where it meets the drawn dura, if that lies above the inner table: one clean line.
      if (dura && duraIndex) {
        const sheet = nearest(dura, duraIndex, q, h, false);
        if (Number.isFinite(sheet) && sheet > bottom) total[v] = Math.max(.5, top - sheet);
      }
    }
    return found > .5 * count ? {depth, total} : null;
  }

  /** Removed brain, tumour and vessel cells: the clip field and the cavity wall. */
  private updateCavity(view: SurgicalView, removed: ReadonlySet<number>) {
    const owner = this.owner;
    const field = (view as unknown as {cusaV4?: {removalFieldV1?: RemovalFieldView}}).cusaV4?.removalFieldV1;
    const material = materialBoundaryOf(view);
    const streamed=!!view.episodeDisplay?.fieldRevisions.materialBoundaryV1;
    if (owner && material && hasBandRows(material) && (streamed||(field?.declaration as {materialBoundary?: string} | undefined)?.materialBoundary === material.materialBoundary) &&
      !(this.failedBand?.owner === owner && this.failedBand.digest === material.bandDigest) && materialBoundaryEnabled()) { this.updateMaterialBand(view, material, owner); return; }
    if (this.materialBand) this.dropMaterialBand();
    if (material?.nativeCutFront && view.episodeDisplay) this.updateSharedPia(view.sourcePialBoundaryV1,true);
    if (field && owner && removalFieldWallEnabled()) { this.updateFieldCavity(view, removed, field, owner); return; }
    if (this.fieldWall) this.dropFieldWall();
    const include = (cell: number) => !owner || this.brainRegions.has(owner[cell]) || this.vesselRegions.has(owner[cell]);
    const occupancy = removalOccupancy(removed, view.cusaProgressV1, include);
    const moved = occupancy.size ? (view.moved ?? []) : [];
    const regions = view.scene.regions;
    const previous = this.cavityInput;
    const sameOccupancy = previous && previous.occupancy.size === occupancy.size &&
      [...occupancy].every(([cell, fraction]) => previous.occupancy.get(cell) === fraction);
    if (previous && sameOccupancy && previous.owner === owner &&
      sameArray(previous.moved, moved, (a, b) => a[0] === b[0] && a[1] === b[1]) &&
      (!occupancy.size || sameArray(previous.removed, view.removed)) &&
      sameArray(previous.regions, regions, (a, b) => a.id === b.id && a.name === b.name && a.material === b.material)) return;
    this.cavityInput = {occupancy, owner, moved, removed: view.removed, regions};
    const started = performance.now();
    if (!sameOccupancy) {
      // One field per cut: the wall is its isosurface and the brain surfaces are clipped by it.
      const fieldStarted = performance.now();
      // The open space just outside the brain over the cut belongs to the cavity: the field then crosses
      // the pia at the mouth, so the pial edge and the wall's top are the same curve (no probe needed).
      const wall = cavityWallField(occupancy, this.shape, this.cavityOpening(occupancy, removed));
      this.timings.cavityFieldMs = performance.now() - fieldStarted;
      this.cavity.set(wall?.field ?? null, wall?.level ?? CAVITY_LEVEL);
      this.openArachnoid();
      this.cavityVolume = wall ? {cells: wall.volumeCells, level: wall.level, removedField: wall.removedField} : null;
    }
    for (const piece of this.cavityWalls) {
      piece.mesh.removeFromParent();
      piece.mesh.geometry.dispose();
      piece.mesh.customDepthMaterial?.dispose();
      (piece.mesh.material as THREE.Material).dispose();
      this.pieces.splice(this.pieces.indexOf(piece), 1);
    }
    this.cavityWalls.length = 0;
    this.cavityFilms = undefined;
    this.cavitySourceAt = undefined;
    this.fluidFloor = undefined;
    if (this.cavity.field && owner) this.buildCavityWalls(regions, removed, this.cavity.field, this.cavity.level, moved, owner);
    this.timings.cavityMs = performance.now() - started;
  }
  /** Removal field revision 2 with a pia-clipped material field (`materialBoundarySurface.ts`): the registered pial
   * mesh stays the pia everywhere; where the uncut field says tissue was carved its triangles are hidden (by
   * sub-range, the pristine index still giving the normals) and replaced by a clipped PATCH of the same triangles
   * (a child mesh with the pial material, attributes interpolated). The cut WALL is the zero set of the piecewise-
   * linear uncut field on the engine's tetrahedral split inside the lattice pia, welded to the patch's edge, posed
   * node by node through `cutBoundaryTransportV1`. Built in a worker for the newest admitted band (one request in
   * flight; a newer state replaces the queued one). */
  private materialBand?: MaterialBandState;
  private failedBand?: {owner: Uint16Array; digest: string};
  onMaterialBandError?: (message: string) => void;
  /** Anatomy-driven pial shading (gyral crowns and sulci, scattering, arachnoid film): `pialAppearance.ts`. */
  readonly pialAppearance = new PialAppearance();
  private foldWorker?: Worker;
  private installPialAppearance(mesh: THREE.Mesh, positions: Float32Array, normals: Float32Array, triangles: Uint32Array, sharedPia: boolean) {
    if (!pialAppearanceEnabled()) return;
    this.pialAppearance.install(mesh.material as THREE.Material, sharedPia ? 'sourcePialVoxel' : 'position', this.cavity.uniforms);
    const apply = (field: ReturnType<typeof foldField>) => { this.pialAppearance.set(field, [...this.outwardVoxel]); this.onAsyncChange?.(); };
    if (typeof Worker !== 'undefined' && typeof window !== 'undefined') {
      const worker = this.foldWorker = new Worker(new URL('./pialFold.worker.ts', import.meta.url), {type: 'module'});
      worker.onmessage = (event: MessageEvent<ReturnType<typeof foldField>>) => { apply(event.data); worker.terminate(); if (this.foldWorker === worker) this.foldWorker = undefined; };
      worker.postMessage({positions: positions.slice(), normals: normals.slice(), triangles: triangles.slice()});
    } else apply(foldField(positions, normals, triangles));
  }
  /** Measurements of the last applied band (rows, vertices, triangles, worker and main-thread ms). */
  materialBandStats: Record<string, number> | null = null;
  get materialBandPending() {
    const mb = this.materialBand;
    return !!mb && (mb.inFlight > 0 || !!mb.poseWorker?.requested ||
      (!!mb.target && mb.target.material.bandDigest !== mb.drawn?.result.digest));
  }
  get episodeWallStatus():import('../surgical-episode').EpisodeWallStatus|null {
    const mb=this.materialBand,display=mb?.target?.view.episodeDisplay;
    if(!display||!mb?.target)return null;
    const wallRevision=mb.drawn?(display.corticalRevision??mb.drawn.wallRevision??0):null;
    return {episodeId:display.episodeId,fieldRevision:display.revision,wallRevision,
      ageTicks:wallRevision===null?null:Math.max(0,display.revision-wallRevision),
      pending:this.episodePialPending||!!mb.poseWorker?.requested||mb.target.material.bandDigest!==mb.drawn?.result.digest};
  }
  /** R2: whether the drawn native band is exactly `view`'s: its band digest, displacement, removal and cut transport, with
   * no pial worker outstanding. True while a newer successor still waits for its wall or pose, because what is on
   * screen is then wholly this view's (the hidden audit's ready-content evidence on the worker-first path). */
  drawnBandIs(view: SurgicalView) {
    const drawn = this.materialBand?.drawn, material = materialBoundaryOf(view);
    return !!drawn && !!material?.nativeCutFront && !this.episodePialPending && drawn.result.digest === material.bandDigest &&
      drawn.deformation === view.deformation && drawn.removed === view.removed && drawn.packet === view.cutBoundaryTransportV1;
  }
  /** The material band's drawn parts (audits): the wall mesh, the pial patch and the hidden source triangles. */
  get materialBandParts() {
    const mb = this.materialBand;
    return mb ? {wall: mb.wall?.mesh, patch: mb.patch, hidden: mb.hidden, result: mb.drawn?.result} : undefined;
  }
  /** Borrow live geometry only for synchronous inspection or the worker's postMessage snapshot.
   * Never transfer buffers still in use by the GPU, the picker or a later native unit. */
  private readNativePatch(){
    const mb=this.materialBand,pial=this.pialSource();
    if(!mb?.patch||!mb.wall||!mb.drawn||!pial||!this.displacement?.lazyRim)return;
    const g=mb.patch.geometry,result=mb.drawn.result;
    this.displacement.readPatch(g,mb.wall.mesh.geometry,(current,field)=>posePialPatch(result,pial,g,current,field));
  }
  inspectionGeometry() {
    this.readNativePatch();
    const mb = this.materialBand, wall = mb?.wall?.mesh;
    if (!mb || !wall?.geometry.index) return null;
    const surface = (mesh: THREE.Mesh, posed: boolean): InspectionSurface => {
      mesh.updateWorldMatrix(true, false);
      const g = mesh.geometry;
      if (posed) syncNativeTile(g);
      const attribute = (key: string) => {
        const value = g.getAttribute(key);
        return value && {array: value.array, itemSize: value.itemSize, normalized: value.normalized};
      };
      return {matrix: mesh.matrixWorld.elements, index: g.index?.array ?? null, position: attribute('position'),
        normal: posed ? attribute('normal') : undefined, motion: posed ? attribute(CUT_WALL_MOTION) : undefined,
        posedNormal: posed ? attribute(CUT_WALL_NORMAL) : undefined};
    };
    const others = [mb.patch, this.pialMesh].filter((m): m is THREE.Mesh => !!m?.geometry && m.visible !== false);
    return {outward: this.outwardRas.toArray() as Point3, others: others.map(m => surface(m, false)),
      walls: [surface(wall, true), ...Array.from(mb.tiles?.values() ?? [], t => surface(t.piece.mesh, true))]};
  }
  private pialSource(): PialSource | undefined {
    const geometry = this.pialMesh?.geometry, triangles = this.surfaces.get('pial')?.triangles;
    return geometry && triangles ? {geometry, triangles} : undefined;
  }
  /** Where the registered pia is clipped, its replacement shares the same posed source faces. */
  private reposeDrawnPialPatch(){
    const mb=this.materialBand,pial=this.pialSource();
    if(!pial||!mb?.drawn)return;
    if(mb.patch)posePialPatch(mb.drawn.result,pial,mb.patch.geometry);
    if(mb.wall)posePialWeldInPlace(mb.wall.mesh.geometry,mb.drawn.result,pial);
  }
  private readonly headPatches: {key:string;hidden:Uint32Array;mesh: THREE.Mesh; geometry: THREE.BufferGeometry; original: THREE.BufferAttribute; patch: THREE.Mesh; sourceFaces: Uint32Array}[] = [];
  private readonly headInk = new Map<THREE.BufferGeometry, THREE.BufferAttribute>();
  private trimInk(kind: CutFaceKind, {axis,from,size,n,removed}: HeadCut['opening']) {
    for (const child of this.bodies.get(kind)?.lines.children ?? []) {
      const g = (child as THREE.Mesh).geometry;
      if (!g.index) continue;
      const p = rasToVoxel(g.getAttribute('position').array as Float32Array, this.affine);
      const outside = (v:number) => {
        const i = Math.floor((p[3*v+(axis+1)%3] - from[0] + .5)*n);
        const j = Math.floor((p[3*v+(axis+2)%3] - from[1] + .5)*n);
        return i<0 || j<0 || i>=size[0] || j>=size[1] || !removed[i*size[1]+j];
      };
      const t = g.index.array, kept: number[] = [];
      for (let k=0;k<t.length;k+=3) if (outside(t[k]) && outside(t[k+1]) && outside(t[k+2]))
        kept.push(t[k],t[k+1],t[k+2]);
      if (kept.length === t.length) continue;
      if(!this.headInk.has(g))this.headInk.set(g,g.index);
      g.setIndex(kept);
    }
  }
  private readonly headWalls = new Map<string,{piece:Piece;kind:CutFaceKind;opening:HeadCut['opening']}>();
  private headPiece(sheet: HeadSheet) {
    const display = this.bodies.get(sheet === 'skin' ? 'scalp' : sheet === 'dura' ? 'dura' : 'bone');
    return (display?.displaced ? display.fixed : display?.intact)?.find(p => p.mesh.name.endsWith(':'+sheet));
  }
  private headSource(baseline: readonly number[]): HeadSource {
    const sheets: HeadSource['sheets'] = {};
    for (const name of ['skin', 'skullOuter', 'skullInner', 'dura'] as const) {
      const g = this.headPiece(name)?.mesh.geometry;
      // A native pose (nativeWorld.ts) moves the drawn positions; the band is built in rest space.
      if (g?.index) sheets[name] = {positions:(g.getAttribute(REST_POSITION) ?? g.getAttribute('position')).array as Float32Array,
        normals:(g.getAttribute(REST_NORMAL) ?? g.getAttribute('normal')).array as Float32Array, triangles:g.index.array as Uint32Array};
    }
    return {sheets, baseline, duraThicknessMm:this.duraThicknessMm};
  }
  private clearHeadCuts() {
    for (const [g,index] of this.headInk) g.setIndex(index);
    this.headInk.clear();
    for (const {geometry,original,patch} of this.headPatches) {
      patch.removeFromParent(); patch.geometry.dispose();
      geometry.setIndex(original);
    }
    this.headPatches.length = 0;
    for (const {piece} of this.headWalls.values()) {
      this.removePiece(piece,true);
      this.retireMaterial(piece.mesh.material as THREE.Material);
    }
    this.headWalls.clear();
  }
  private installHeadCuts(cuts: HeadCut[]) {
    this.clearHeadCuts();
    this.updateHeadCuts(new Map(cuts.map(c=>[c.kind,c])));
  }
  private updateHeadCuts(delta:Map<string,HeadCut|null>) {
    if(!delta.size)return;
    // Several independent openings can share a source index. Restore only
    // the changed patches. Keep the original for picks and the last reset.
    // A re-cut opening on the same sheet updates the working index in place
    // (only the triangles whose hiding changed are written and uploaded).
    const retiring:{key:string;mesh:THREE.Mesh;geometry:THREE.BufferGeometry;original:THREE.BufferAttribute;hidden:Uint32Array}[]=[];
    for(let i=this.headPatches.length-1;i>=0;i--){
      const {key,mesh,geometry,original,patch,hidden}=this.headPatches[i];
      if(!delta.has(key))continue;
      patch.removeFromParent();patch.geometry.dispose();
      this.headPatches.splice(i,1);
      retiring.push({key,mesh,geometry,original,hidden});
    }
    for(const [key,cut] of delta){
      const old=this.headWalls.get(key);
      if(old){
        this.removePiece(old.piece,true);
        this.retireMaterial(old.piece.mesh.material as THREE.Material);
        this.headWalls.delete(key);
      }
      if(!cut)continue;
      const {kind,wall,patches,depth,total,rims,welded,opening}=cut;
      const layer = this.bodies.get(kind)?.intact[0]?.layer;
      if (!layer) continue;
      for (const {sheet,hidden,patch:part} of patches) {
        const mesh = this.headPiece(sheet)?.mesh;
        const held=this.headPatches.find(p=>p.mesh===mesh);
        const original=held?.original??retiring.find(r=>r.mesh===mesh)?.original??mesh?.geometry.index;
        if (!mesh || !original) continue;
        const triangles = original.array as Uint32Array;
        const patch = new THREE.Mesh(posePialPatch({patch:part},{geometry:mesh.geometry,triangles}),mesh.material);
        patch.name = 'source-native-patch:'+sheet;
        patch.castShadow = mesh.castShadow; patch.receiveShadow = mesh.receiveShadow;
        patch.customDepthMaterial = mesh.customDepthMaterial;
        const at = retiring.findIndex(r=>r.key===key&&r.mesh===mesh&&r.original===original&&mesh.geometry.index!==original);
        if (at >= 0) {
          hidePialTriangles(mesh.geometry.index!,triangles,retiring[at].hidden,hidden);
          retiring.splice(at,1);
        } else {
          const working = held || retiring.some(r=>r.mesh===mesh&&r.original===original)&&mesh.geometry.index!==original;
          const index = working ? mesh.geometry.index! : new THREE.BufferAttribute(triangles.slice(),1);
          hidePialTriangles(index,triangles,undefined,hidden);
          mesh.geometry.setIndex(index);
        }
        mesh.add(patch);
        this.headPatches.push({key,hidden,mesh,geometry:mesh.geometry,original,patch,sourceFaces:part.sourceFaces});
      }
      const geometry = geometryOf(wall.positions,wall.normals,wall.wall);
      geometry.setAttribute('cutDepth',new THREE.BufferAttribute(depth,1));
      geometry.setAttribute('cutTotal',new THREE.BufferAttribute(total,1));
      const piece = this.piece(geometry, layer, kind==='scalp'?'extracranial':kind==='bone'?'diploe':'dura',
        'wall',wall.owners,'head');
      cutFaceFinish(piece.mesh.material as THREE.MeshStandardMaterial,kind);
      piece.mesh.name = 'source-native-wall:'+kind;
      piece.mesh.userData.rims = {rims,welded,rimVertices:cut.rimVertices,rimFallbacks:cut.rimFallbacks};
      piece.mesh.castShadow = false;
      piece.mesh.visible = this.visibility(layer);
      this.headWalls.set(key,{piece,kind,opening});
    }
    // Openings that ended (or moved to another sheet): unhide their triangles, or restore the original index.
    for(const {geometry,original,hidden} of retiring){
      if(geometry.index===original)continue;
      if(!this.headPatches.some(p=>p.geometry===geometry))geometry.setIndex(original);
      else hidePialTriangles(geometry.index!,original.array as Uint32Array,hidden,new Uint32Array());
    }
    for(const [g,index] of this.headInk)g.setIndex(index);
    this.headInk.clear();
    for(const {kind,opening} of this.headWalls.values())this.trimInk(kind,opening);
  }
  /** The band a native head band replaces, still drawn until the new band's first result. */
  private retiringBand?: MaterialBandState;
  private dropRetiringBand() {
    const mb=this.retiringBand;
    if(!mb)return;
    this.retiringBand=undefined;
    this.displacement?.dispose();
    this.displacement=undefined;
    this.corticalMotion=undefined;
    if (mb.wall) this.removePiece(mb.wall, true);
    if(mb.tiles)for(const {piece} of mb.tiles.values())this.removePiece(piece,true);
    mb.wallMaterial?.dispose();
    if (mb.patch) { mb.patch.removeFromParent(); mb.patch.geometry.dispose(); }
    const pial = this.pialSource(), index = pial?.geometry.index;
    if (pial && index && mb.hidden?.length) hidePialTriangles(index, pial.triangles, mb.hidden, new Uint32Array(0));
    if (mb.tiles || this.cavity.field === mb.drawn?.result.carved) this.cavity.set(null);
    this.cavityFilms = undefined; this.fluidFloor = undefined; this.lazyFloor = undefined;
  }
  private dropMaterialBand(keepWorker=false) {
    this.dropRetiringBand();
    this.clearHeadCuts();
    const mb = this.materialBand!;
    this.displacement?.dispose();
    this.displacement=undefined;
    this.corticalMotion=undefined;
    if (mb.wall) this.removePiece(mb.wall, true);
    if(mb.tiles)for(const {piece} of mb.tiles.values())this.removePiece(piece,true);
    mb.wallMaterial?.dispose();
    if (mb.patch) { mb.patch.removeFromParent(); mb.patch.geometry.dispose(); }
    const pial = this.pialSource(), index = pial?.geometry.index;
    if (pial && index && mb.hidden?.length) hidePialTriangles(index, pial.triangles, mb.hidden, new Uint32Array(0));
    if (this.pialMesh) this.cavity.gate(this.pialMesh.material as THREE.Material, true);
    if (this.arachnoidMesh) this.arachnoidMesh.castShadow = !STATIC_SHADOWLESS.has('arachnoid');
    mb.light?.dispose();
    mb.guard?.worker?.terminate();
    if(!keepWorker)mb.backend.dispose();
    mb.poseWorker?.worker.terminate();
    this.bandSentAt.clear();
    this.bandHeld.clear();
    if (mb.tiles || this.cavity.field === mb.drawn?.result.carved) this.cavity.set(null);
    this.materialBand = undefined;
    this.cavityFilms = undefined; this.fluidFloor = undefined; this.lazyFloor = undefined;
  }
  private removePiece(piece: Piece, geometry: boolean) {
    piece.mesh.removeFromParent();
    if (geometry) piece.mesh.geometry.dispose();
    const at = this.pieces.indexOf(piece); if (at >= 0) this.pieces.splice(at, 1);
    const wall = this.cavityWalls.indexOf(piece); if (wall >= 0) this.cavityWalls.splice(wall, 1);
  }
  /** A new cut through scalp, skull or dura needs a different worker and source sheets.
   * The prepared opening alone does not. Use the same test at receipt and at install. */
  private needsHeadBand(view: SurgicalView, material: MaterialBoundaryView) {
    const baseline = material.nativeBaselineRemoved;
    if (!baseline) return false;
    const edit=nativeBandEdits.get(material),mb=this.materialBand;
    if(mb?.nativeFront&&mb.head&&material.nativeCutFront)return true;
    if(mb?.nativeFront&&mb.sentDigest===material.bandDigest)return false;
    const check=edit&&mb?.nativeFront&&mb.sentDigest===edit.base?edit.set:material.rows;
    const existing = new Set(baseline);
    const labels = new Set(view.scene.regions.filter(headKind).map(r => r.id));
    return check.some(([c, label, mask]) => Array.isArray(mask) && labels.has(label) && !existing.has(c));
  }
  private ensureMaterialBand(view: SurgicalView, material: MaterialBoundaryView, owner: Uint16Array) {
    const head = this.needsHeadBand(view, material);
    const prior=this.materialBand;
    const direct=!!(prior?.direct&&nativeResetBands.has(material)||view.nativeWorldV1&&view.episodeDisplay&&
      material.nativeCutFront&&material.subSamplesPerAxis===4&&nativeFirstSurface()&&
      !useReference('native-display-cpu')&&!materialBandReference());
    if(head&&direct&&prior?.direct&&!prior.head&&prior.owner===owner&&!prior.inFlight&&prior.sentRows&&
      prior.target?.material.nativeBaselineRemoved===material.nativeBaselineRemoved&&prior.target?.view.episodeDisplay?.episodeId===view.episodeDisplay?.episodeId){
      const source={...this.headSource(material.nativeBaselineRemoved!),bandMm:material.bandMm};
      if(prior.backend.attachHead?.(source,[...prior.sentRows.values()],material.uncutDistanceQuantumMm??material.pialDistanceQuantumMm,
        !!material.nativeGapRows))prior.head=true;
    }
    if(prior&&(prior.direct!==direct||prior.head!==head||this.displacement&&!(view.nativeWorldV1&&view.episodeDisplay&&material.nativeCutFront))){
      // An idle worker can keep its registered pial index across a native
      // Reset. Forget all display data and row bases. The next request is
      // whole and must finish before any native successor can be installed.
      const old=prior.target;
      const keep=!!(nativeResetBands.has(material)&&prior.direct===direct&&prior.nativeFront&&!head&&!prior.head&&!prior.inFlight&&
        prior.owner===owner&&old?.view.nativeWorldV1&&old.material.subSamplesPerAxis===material.subSamplesPerAxis&&
        JSON.stringify(old.view.scene.regions)===JSON.stringify(view.scene.regions));
      // A native cut front gaining head cuts (the first scalp, bone or dura edit) needs a whole new band. Keep the
      // drawn walls, tiles and pial hiding until that band draws its first result (A11): dropping them first left the
      // cavity without a wall for the whole rebuild.
      const handover=!keep&&head&&!prior.head&&!!prior.drawn&&!this.retiringBand&&
        !!material.nativeCutFront&&!!view.nativeWorldV1&&!!view.episodeDisplay;
      if(handover){
        this.retiringBand=prior;
        prior.light?.dispose();
        prior.guard?.worker?.terminate();
        prior.backend.dispose();
        prior.poseWorker?.worker.terminate();
        this.bandSentAt.clear();
        this.bandHeld.clear();
        this.materialBand=undefined;
      }else this.dropMaterialBand(keep);
      if(keep)this.materialBand={head,direct,backend:prior.backend,owner,seq:prior.seq,inFlight:0,appliedSeq:prior.seq,
        ahead:[],target:null,sentDigest:null,record:prior.record};
    }
    if (!this.materialBand) {
      const pia = this.voxel.get('pial'), triangles = this.surfaces.get('pial')?.triangles;
      const init: MaterialBandInit = {shape: this.shape, n: material.subSamplesPerAxis, spacingMm: Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1,
        labels: owner, pialRegions: [...this.brainRegions], regions: view.scene.regions.map(r => ({id: r.id, name: r.name, material: r.material})),
        outward: [...this.outwardVoxel] as [number, number, number], pial: pia && triangles ? {positions: pia.positions, normals: pia.normals, triangles} : null};
      if (head) init.head = {...this.headSource(material.nativeBaselineRemoved!), bandMm:material.bandMm};
      const backend = materialBandBackend(init,direct,
        (seq, result, build, merge) => { if (this.materialBand?.backend === backend) this.applyMaterialBand(seq, result, build, merge); },
        (seq, cause) => { if (this.materialBand?.backend === backend) this.failMaterialBand(seq, cause); });
      this.materialBand = {head, direct, backend, owner, seq: 0, inFlight: 0, appliedSeq: 0, ahead: [], target: null, sentDigest: null, record: materialBandRecorder(init)};
    }
    return this.materialBand;
  }
  /** Resolve the ordered sliver constraints before letting a unit replace
   * the drawn one. Send only changed topology. The worker owns all of its
   * rest arrays, never a decoder base or a live GL attribute. */
  private prepareNativePose(mb:MaterialBandState,view:SurgicalView,result:MaterialBandResult){
    const update=result.nativeUpdate,rows=view.deformation,packet=view.sourcePialBoundaryV1;
    const rest=this.voxel.get('pial')?.positions,triangles=this.surfaces.get('pial')?.triangles;
    if(!view.nativeWorldV1||!update||!rest||!triangles||!rows||mb.guardFailed||
      (!mb.direct&&(typeof Worker==='undefined'||typeof window==='undefined'))||useReference('native-display-cpu'))return true;
    const keys=displacementKeys(rows);
    if(!keys.length)return true;
    const previous=mb.guard;
    if(previous?.digest===result.digest&&previous.deformation===rows&&previous.removed===view.removed&&
      previous.packet===packet&&previous.fluid===view.fluid&&previous.wounds===view.woundsV1&&previous.coag===view.coagulationV1)return !!previous.reply;
    const stop=()=>{
      mb.guard?.worker?.terminate();mb.guard=undefined;mb.guardFailed=true;
    };
    try{
      if(!mb.guard){
        const init:PoseInit={labels:mb.owner,shape:this.shape,affine:this.affine,regions:[...this.brainRegions],rest,triangles,
          persistent:!useReference('native-temporary-buffers'),fullReductions:useReference('native-full-reductions')};
        if(mb.direct)mb.guard={direct:new NativeBandPose(init),seq:0};
        else{
          const worker=new Worker(new URL('./nativeBandPose.worker.ts',import.meta.url),{type:'module'});
          mb.guard={worker,seq:0};
          worker.onerror=worker.onmessageerror=()=>{
            if(this.materialBand!==mb||mb.guard?.worker!==worker)return;
            stop();this.onAsyncChange?.();
          };
          worker.postMessage(init);
        }
      }
      const guard=mb.guard,started=performance.now(),packed=vectorRows(rows);
      const input:PoseInput={seq:++guard.seq,keys:keys instanceof Int32Array?keys:Int32Array.from(keys),
        values:packed?.values??new Float64Array(3*keys.length)};
      if(!packed)for(let i=0;i<keys.length;i++){
        const row=rows[keys[i]];
        input.values[3*i]=row[0];input.values[3*i+1]=row[1];input.values[3*i+2]=row[2];
      }
      if(guard.removed!==view.removed)input.removed=Int32Array.from(view.removed);
      const part=({positions,wall,normals}:GuardWall)=>({positions,wall,normals});
      if(guard.digest!==result.digest){
        const fresh=guard.digest===undefined||guard.digest!==mb.drawn?.result.digest||update.reset;
        const pending=mb.drawn?.result!==result;
        const rim=update.rim||!pending?result:mb.drawn?.result;
        if(!rim){stop();return true;}
        if(fresh||update.rim){
          input.rim=part(rim);input.hidden=rim.hidden;
        }
        input.reset=fresh;
        const tiles=input.tiles=new Map<number,GuardWall|null>();
        if(fresh&&!(pending&&update.reset))for(const [id,t] of mb.tiles??[])tiles.set(id,part(t.result));
        if(pending)for(const [id,t] of update.tiles){
          tiles.delete(id);tiles.set(id,t?part(t):null);
        }
      }
      input.packet=packet?episodePialMoves(packet,rest,this.surfaces.get('pial')?.sourceDigests):null;
      const record=(view as {fluidBodiesV2?:object}).fluidBodiesV2;
      if(input.reset||guard.wounds!==view.woundsV1||guard.coag!==view.coagulationV1){
        const {sites,spacing}=this.nativeFilmSites(view);
        const stopped=sites.length>siteLimit?sites.filter(site=>!site.active):[];
        input.film=stopped.length&&sites.length-stopped.length<=siteLimit?
          {spacing,points:Float64Array.from(stopped.flatMap(s=>s.point))}:null;
        guard.wounds=view.woundsV1;
        guard.coag=view.coagulationV1;
      }
      input.liquid=liquidJob(record);
      if(!input.liquid)input.wet=fluidRows(view.fluid);
      guard.fluid=view.fluid;
      guard.digest=result.digest;guard.removed=view.removed;guard.deformation=rows;guard.packet=packet;
      guard.reply=undefined;
      const episode=view.episodeDisplay;
      const install=(data:PoseReply)=>{
        if(this.materialBand!==mb||guard!==mb.guard||data.seq!==guard.seq)return;
        if(record&&data.liquid)installLiquid(record,data.liquid);
        if(data.sheetBoxes)guard.sheetBoxes=data.sheetBoxes;
        guard.reply=data;
        measureEpisodeField('native-pose-ready',started,{episodeId:episode?.episodeId,revision:episode?.revision,
          ...(guard.direct?{family:'direct'}:{workerMs:data.ms}),rows:data.vertices,bytes:data.corrections.byteLength});
      };
      if(guard.direct){
        install(guard.direct.prepare(input,packed));
        return true;
      }
      guard.worker!.onmessage=({data}:MessageEvent<PoseReply>)=>{
        if(this.materialBand!==mb||guard!==mb.guard||data.seq!==guard.seq)return;
        install(data);
        this.onAsyncChange?.();
      };
      guard.worker!.postMessage(input,packed?[]:[input.values.buffer as ArrayBuffer]);
      return false;
    }catch{stop();return true;}
  }
  /** Prepare the unposed band while every visible cortical part still belongs to the installed sample. */
  prepareCorticalBand(view: SurgicalView,checkFence?:()=>void) {
    const material=materialBoundaryOf(view),owner=this.owner;
    if(!owner||!material||!hasBandRows(material)||!materialBoundaryEnabled())return true;
    if(this.failedBand?.owner===owner&&this.failedBand.digest===material.bandDigest)
      throw Error('The cortical sample could not build its material boundary.');
    const mb=this.ensureMaterialBand(view,material,owner);
    const ready=mb.held?.result.digest===material.bandDigest?mb.held.result:mb.result;
    if(ready?.digest===material.bandDigest)return this.prepareNativePose(mb,view,ready);
    if(!mb.inFlight){
      mb.target??={view,material};
      mb.ahead=[material.bandDigest];
      this.sendMaterialBand(material,view,true);
      if(mb.direct){
        checkFence?.();
        if(mb.held?.result.digest!==material.bandDigest)throw Error('Native first surface does not match its unit');
        return this.prepareNativePose(mb,view,mb.held.result);
      }
    }
    return false;
  }
  private updateMaterialBand(view: SurgicalView, material: MaterialBoundaryView, owner: Uint16Array) {
    const started = performance.now();
    if (this.fieldWall) this.dropFieldWall();
    for (const piece of [...this.cavityWalls]) if (piece !== this.materialBand?.wall && !piece.mesh.userData.nativeTile) {
      this.removePiece(piece, true); piece.mesh.customDepthMaterial?.dispose(); (piece.mesh.material as THREE.Material).dispose();
    }
    if (this.materialBand && this.materialBand.owner !== owner) this.dropMaterialBand();
    const mb = this.ensureMaterialBand(view,material,owner);
    // The registered pia is clipped by geometry (hidden triangles and the patch), not by the cavity texture.
    if (this.pialMesh) this.cavity.gate(this.pialMesh.material as THREE.Material, false);
    // Depth-only rendering ignores the transparent membrane's vertex alpha
    // and the cavity discard. Its clipped-out islands must not occlude the lamp.
    if (this.arachnoidMesh) this.arachnoidMesh.castShadow = !material.nativeCutFront;
    mb.target = {view, material};
    // States prefetched up to this one are installed (a coalesced state is never installed); a held result whose state
    // is now installed, or was passed over, is drawn now.
    const installed = mb.ahead.indexOf(material.bandDigest);
    if (installed >= 0) mb.ahead.splice(0, installed + 1);
    const moved = view.moved ?? [], previous = this.cavityInput;
    if (!this.cavitySourceAt || previous?.owner !== owner || previous.moved !== moved || previous.removed !== view.removed)
      this.cavitySourceAt = this.cavityResolver(moved, this.removedSourceCells, owner);
    this.cavityInput = {occupancy: new Map(), owner, moved, removed: view.removed, regions: view.scene.regions};
    const held = mb.held;
    if (held?.result.digest===material.bandDigest||held&&!material.nativeCutFront&&view.episodeDisplay?.corticalRevision===undefined&&!mb.ahead.includes(held.result.digest)) {
      mb.held = undefined; this.drawMaterialBand(held.seq, held.result, held.build, held.merge, held.at);
    }
    this.sendMaterialBand();
    // The same band under a new transport or pia (traction, release): re-pose only.
    this.poseMaterialBand();
    this.timings.cavityMs = performance.now() - started;
  }
  /** Send the target band: as row edits against the rows the worker holds (so every result is a base for the next
   * and cuts arriving during a build never restart it), or whole when the worker holds none or under the reference
   * switch. One job in flight. */
  private sendMaterialBand(material = this.materialBand?.target?.material, view = this.materialBand?.target?.view, prefetch=false) {
    const mb = this.materialBand;
    if (!mb?.target || !material) return;
    // The worker already holds the edits for a later view. An earlier admission must not reverse them.
    if (!prefetch && view?.episodeDisplay && mb.ahead.length) return;
    const {pialDistanceQuantumMm, bandDigest, materialBoundary} = material;
    if (bandDigest === mb.sentDigest) return;
    const reference = mb.head&&!material.nativeCutFront || !!material.labelBoundary||materialBandReference();
    // Incremental protocol: edits go to the worker as they come (it merges those arriving during a build into the
    // next one); a whole request, and every job of the reference protocol, waits for the job in flight.
    if (mb.inFlight && (reference || !mb.sentRows)) return;
    const nativeFront=!!material.nativeCutFront&&material.subSamplesPerAxis===4;
    if(nativeFront!==!!mb.nativeFront){mb.sentRows=null;mb.nativeFront=nativeFront;}
    const request: MaterialBandRequest = {nativeFront, nativeGapRows:!!material.nativeGapRows, get rows(){return material.rows;}, quantumMm: pialDistanceQuantumMm,
      uncutQuantumMm: material.uncutDistanceQuantumMm, digest: bandDigest, law: materialBoundary};
    const delta=nativeBandEdits.get(material);
    let edit: MaterialBandEdit | undefined;
    if (!reference && mb.sentRows && nativeFront && delta && mb.sentDigest===delta.base) {
      const {set,drop}=delta;
      for(const c of drop)mb.sentRows.delete(c);
      for(const row of set)mb.sentRows.set(row[0],row);
      edit={set,drop,quantumMm:pialDistanceQuantumMm,law:materialBoundary,digest:bandDigest,nativeCortex:true};
    } else {
      const rows=material.rows;
      const target = new Map<number, MaterialBoundaryRow>();
      for (const row of rows) target.set(row[0], row);
      if (!reference && mb.sentRows) {
        const set: MaterialBoundaryRow[] = [], drop: number[] = [];
        for (const row of rows) { const held = mb.sentRows.get(row[0]); if (!held || !sameBandRow(held, row)) set.push(row); }
        for (const cell of mb.sentRows.keys()) if (!target.has(cell)) drop.push(cell);
        edit = {set, drop, quantumMm: pialDistanceQuantumMm, law: materialBoundary, digest: bandDigest,
          nativeCortex: !!material.nativeBaselineRemoved};
      }
      mb.sentRows = reference ? null : target;
    }
    mb.sentDigest = bandDigest;
    mb.inFlight = ++mb.seq;
    if (mb.rebuild && mb.rebuild.seq === null) mb.rebuild.seq = mb.seq;
    this.bandSentAt.set(mb.seq, {at: performance.now(), stateId: view?.stateId ?? '', edited: edit ? edit.set.length + edit.drop.length : null,
      reference,wallRevision:view?.episodeDisplay?.fieldRevisions.materialBoundaryV1??0,
      cortical:view?.episodeDisplay?.corticalRevision!==undefined||!!(nativeFront&&view?.episodeDisplay)});
    mb.backend.build({seq: mb.seq, request, edit, reference});
    mb.record?.requests.push({rows:material.rows, nativeFront, nativeGapRows:!!material.nativeGapRows, quantumMm: pialDistanceQuantumMm, uncutQuantumMm: material.uncutDistanceQuantumMm, digest: bandDigest, law: materialBoundary, stateId: view?.stateId ?? '', at: performance.now()});
  }
  /** A live state's band, sent to the worker when the state is received, before it is installed (the install waits for
   * the view merge, the React transition and a frame: 50-440 ms on scenario-11). Its result is held until that state
   * is installed and drawn with it, so no frame shows the band of a state whose other fields are not drawn. Only as
   * edits to a band of the same scene and law under the incremental protocol; false when not sent. */
  prefetchMaterialBand(view: SurgicalView, ordered = false) {
    const mb = this.materialBand;
    // An ordered cut can overlap an earlier motion install, never another cut.
    // Its admission retries after the preceding worker result is consumed.
    if (ordered && mb && (mb.inFlight || mb.held || mb.ahead.length)) return false;
    if (!mb?.target || !mb.sentRows || mb.owner !== this.owner || materialBandReference()) return false;
    const material = materialBoundaryOf(view);
    if (!material || !hasBandRows(material) || material.labelBoundary || material.materialBoundary !== mb.target.material.materialBoundary ||
      material.pialDistanceQuantumMm !== mb.target.material.pialDistanceQuantumMm || material.bandDigest === mb.sentDigest) return false;
    // Overlap native cortex work with modeled surface preparation. The ahead list
    // also prevents a temporary restore of the published view from undoing this edit.
    if (material.nativeBaselineRemoved && (!view.episodeDisplay || mb.head!==this.needsHeadBand(view, material))) return false;
    mb.ahead.push(material.bandDigest);
    this.sendMaterialBand(material, view, true);
    return true;
  }
  /** Hidden A/B check: build the held target's band again from its full rows, by the build the reference switch
   * names, and announce it (`rl-material-band-rebuilt`) once it is drawn. False: no band. */
  rebuildMaterialBand() {
    const mb = this.materialBand;
    if (!mb?.target) return false;
    mb.sentDigest = null; mb.sentRows = null; mb.rebuild = {seq: null}; mb.ahead = []; mb.held = undefined;
    this.sendMaterialBand();
    return true;
  }
  private failMaterialBand(seq: number, cause: unknown) {
    const mb = this.materialBand;
    if (!mb?.target || seq <= mb.appliedSeq || seq > mb.seq || mb.sentDigest === null) return;
    const sent = this.bandSentAt.get(seq);
    this.bandSentAt.delete(seq);
    this.logAsync({kind: 'band', outcome: 'failed', seq, stateId: sent?.stateId, sentAt: sent?.at, doneAt: performance.now()});
    const {view} = mb.target;
    this.failedBand = {owner: mb.owner, digest: mb.sentDigest};
    if(mb.ahead.includes(mb.sentDigest)&&sent?.cortical){
      mb.inFlight=0;mb.sentDigest=null;mb.sentRows=null;mb.ahead=[];
      this.onAsyncChange?.();
      return;
    }
    this.dropMaterialBand();
    this.onMaterialBandError?.(`Material boundary unavailable: ${cause instanceof Error ? cause.message : String(cause)}`);
    // Retry a newer target, or use the removal-field display for this failed digest.
    this.updateCavity(view, this.removedSourceCells);
    this.updateBleeding(view);
    this.sendField();
    this.refreshVisibility();
    this.onAsyncChange?.();
  }
  private applyMaterialBand(seq: number, result: MaterialBandResult, build: MaterialBandCore['lastBuild'] = null, merge?: MaterialBandMerge) {
    const mb = this.materialBand;
    // A result answers its own job and the jobs merged into it (all older); a result older than the drawn one is not
    // sent by the worker.
    if (!mb?.target || seq <= mb.appliedSeq || seq > mb.seq) return;
    // Results are deltas. A coalesced response must carry every tile changed
    // since the last install, even if an earlier request was never displayed.
    const update=result.nativeUpdate,prior=mb.pendingNative;
    if(update&&prior?.nativeUpdate&&!update.reset){
      const previous=prior.nativeUpdate;
      for(const [k,v] of previous.tiles)if(!update.tiles.has(k))update.tiles.set(k,v);
      for(const [k,v] of previous.clip)if(!update.clip.has(k))update.clip.set(k,v);
      if(previous.head&&update.head)for(const [k,v] of previous.head)if(!update.head.has(k))update.head.set(k,v);
      update.reset=previous.reset;
      if(previous.rim&&!update.rim){update.rim=true;result={...prior,nativeUpdate:update,digest:result.digest,stats:result.stats};}
    }
    mb.pendingNative=update?result:undefined;
    if(update&&mb.target.view.nativeWorldV1&&mb.held&&mb.held.seq<seq){
      // The new delta now includes this skipped prefetch. If the successor was
      // admitted before its reply, the held slot would otherwise never empty.
      const held=mb.held;
      this.logSkippedBand(held.seq,held.result,this.bandHeld.get(held.seq)?.sent,held.at);
      this.bandHeld.delete(held.seq);mb.held=undefined;
    }
    const baseSeq = mb.appliedSeq;
    mb.appliedSeq = seq;
    if (mb.inFlight === seq) mb.inFlight = 0;
    const sent = this.bandSentAt.get(seq);
    let firstSentAt = sent?.at;
    for (const [s, at] of this.bandSentAt) if (s <= seq) { firstSentAt = Math.min(firstSentAt ?? at.at, at.at); this.bandSentAt.delete(s); }
    // A band older than the target is drawn (it is newer than the drawn one) and the newest is sent as edits against
    // it; the reference protocol dropped it and sent the newest whole.
    const superseded = result.digest !== mb.target.material.bandDigest;
    if (superseded && !sent?.cortical && !mb.target.view.episodeDisplay && (sent?.reference ?? materialBandReference())) {
      this.logAsync({kind: 'band', outcome: 'stale', seq, stateId: sent?.stateId, sentAt: sent?.at, doneAt: performance.now(), workerMs: result.stats.ms.total, phases: {...result.stats.ms},
        vertices: result.stats.vertices, triangles: result.stats.wallTriangles});
      this.sendMaterialBand(); return;
    }
    // The band of a state not installed yet: held (a newer one replaces it) until that state is installed.
    if (mb.ahead.includes(result.digest)) {
      mb.held = {seq, result, build, merge, at: performance.now()};
      this.bandHeld.clear();
      this.bandHeld.set(seq, {sent, firstSentAt, baseSeq});
      if(sent?.cortical&&!mb.direct)this.onAsyncChange?.();
      return;
    }
    if (superseded && mb.target.material.nativeCutFront) {
      if(mb.target.view.nativeWorldV1)this.logSkippedBand(seq,result,sent,performance.now());
      this.sendMaterialBand();
      return;
    }
    this.drawMaterialBand(seq, result, build, merge, undefined, {sent, firstSentAt, baseSeq});
  }
  private logSkippedBand(seq:number,result:MaterialBandResult,sent:BandSent|undefined,doneAt:number){
    const {stats}=result;
    this.logAsync({kind:'band',outcome:'stale',seq,stateId:sent?.stateId,sentAt:sent?.at,doneAt,
      workerMs:stats.ms.total,phases:{...stats.ms},vertices:stats.vertices,triangles:stats.wallTriangles});
  }
  private readonly bandHeld = new Map<number, {sent?: BandSent; firstSentAt?: number; baseSeq?: number}>();
  private drawMaterialBand(seq: number, result: MaterialBandResult, build: MaterialBandCore['lastBuild'], merge: MaterialBandMerge | undefined,
    heldAt?: number, timing?: {sent?: BandSent; firstSentAt?: number; baseSeq?: number}) {
    const mb = this.materialBand!;
    if (heldAt !== undefined) { timing = this.bandHeld.get(seq); this.bandHeld.clear(); }
    const sent = timing?.sent, firstSentAt = timing?.firstSentAt;
    const superseded = result.digest !== mb.target!.material.bandDigest;
    const started = performance.now();
    // Swap in the same task: the retired band's pieces go just before this band's first result is drawn.
    this.dropRetiringBand();
    if(result.nativeUpdate)mb.pendingNative=undefined;
    mb.result = result;
    mb.resultWallRevision=sent?.wallRevision;
    mb.resultSeq=seq;
    mb.resultBaseSeq=timing?.baseSeq;
    this.poseMaterialBand();
    if(mb.direct&&result.nativeUpdate){
      const schedule=(key:number,part?:MaterialBandResult|null,g?:THREE.BufferGeometry)=>{
        if(part?.probes){
          mb.light??=new NativeWallLight({shape:this.shape,labels:mb.owner,regions:mb.target!.view.scene.regions},
            ()=>this.onLightChange?.(),!useReference('native-temporary-buffers'));
        }
        mb.light?.replace(key,seq,g,part?.probes);
        if(part)part.probes=undefined;
      };
      if(result.nativeUpdate.rim)schedule(-1,result,mb.wall?.mesh.geometry);
      for(const [key,part] of result.nativeUpdate.tiles)schedule(key,part,mb.tiles?.get(key)?.piece.mesh.geometry);
    }
    const {stats} = result;
    this.materialBandStats = {rows: stats.rows, shellCells: stats.shellCells, vertices: stats.vertices, wallTriangles: stats.wallTriangles,
      patchTriangles: stats.patchTriangles, hiddenTriangles: stats.hiddenTriangles, weldTriangles: stats.weldTriangles, pialLoops: stats.pialLoops,
      rimVertices: stats.rimVertices ?? 0, rimFallbacks: stats.rimFallbacks ?? 0, rimEstimatedNormals: stats.rimEstimatedNormals ?? 0,
      wallLoops: stats.wallLoops, weldedLoops: stats.weldedLoops, flippedLoops: stats.flippedLoops, carvedSamples: stats.carvedSamples,
      depthQueries: stats.depthQueries, piaVsFieldN: stats.piaVsField.n, piaVsFieldP95Mm: stats.piaVsField.p95 ?? NaN, piaVsFieldMaxMm: stats.piaVsField.max ?? NaN,
      workerMs: mb.direct?0:stats.ms.total, mainApplyMs: performance.now() - started, updates: (this.materialBandStats?.updates ?? 0) + 1};
    const entry: SourceAsyncEntry = {kind: 'band', outcome: 'applied', seq, stateId: sent?.stateId, sentAt: sent?.at, doneAt: performance.now(), ...(mb.direct?{firstSurfaceMs:stats.ms.total}:{workerMs:stats.ms.total}), phases: {...stats.ms},
      mainMs: performance.now() - started, vertices: stats.vertices, triangles: stats.wallTriangles, cells: stats.rows, rebuilt: 'mesh',
      latticePoints: stats.latticePoints, shellCells: stats.shellCells, depthQueries: stats.depthQueries, superseded, digest: result.digest,
      ...(stats.nativeCache ? {nativeCache: stats.nativeCache} : {}),
      edited: sent?.edited ?? null, build: sent?.reference ? 'reference' : build ? `${build.mode}:${build.cells}:${build.regionPoints}` : 'whole',
      ...(heldAt !== undefined ? {heldMs: started - heldAt} : {}),
      ...(merge ? {merge: {...merge, firstSentAt}} : {})};
    this.logAsync(entry);
    if (mb.rebuild?.seq === seq) {
      mb.rebuild = undefined;
      globalThis.document?.dispatchEvent(new CustomEvent('rl-material-band-rebuilt', {detail: {digest: result.digest, stateId: sent?.stateId,
        build: sent?.reference ? 'reference' : 'incremental', workerMs: stats.ms.total, vertices: stats.vertices, bytes: bandBytesDigest(result)}}));
    }
    this.sendMaterialBand();
    // The renderer's follow-up (layers on the cavity floor, field appearance): timed for the gate, after `doneAt`.
    const followed = performance.now();
    if(!mb.direct)this.onAsyncChange?.();
    entry.followMs = performance.now() - followed;
  }
  private queueMaterialWallPose(mb: MaterialBandState, target: BandPoseTarget, view: SurgicalView, pial?:PialSource) {
    if(mb.poseWorkerFailed || typeof Worker === 'undefined' || typeof window === 'undefined') return false;
    try {
      if (!mb.poseWorker) {
        const worker = new Worker(new URL('./sourceMotion.worker.ts', import.meta.url), {type:'module'});
        const queue: NonNullable<MaterialBandState['poseWorker']> = mb.poseWorker = {worker,seq:0};
        const fail = () => {
          if (this.materialBand !== mb || mb.poseWorker !== queue) return;
          worker.terminate();
          mb.poseWorker = undefined;
          mb.poseWorkerFailed = true;
          this.poseMaterialBand(); this.onAsyncChange?.();
        };
        worker.onerror = worker.onmessageerror = fail;
        worker.onmessage = ({data}: MessageEvent<{seq:number;type:string;result?:MaterialWallPose;cookMs:number}>) => {
          if(this.materialBand !== mb || mb.poseWorker !== queue || data.seq !== queue.seq || !queue.requested)return;
          if(data.type !== 'band-pose' || !data.result){fail();return;}
          const prepared = {target:queue.requested, pose:data.result, workerMs:data.cookMs};
          queue.requested = undefined;
          if(queue.sentAt!==undefined)measureEpisodeField('wall-pose-worker',queue.sentAt,
            {family:'materialBoundaryV1',episodeId:mb.target?.view.episodeDisplay?.episodeId,
              revision:queue.viewRevision,workerMs:data.cookMs});
          this.poseMaterialBand(prepared);
          this.onAsyncChange?.();
        };
      }
      const queue = mb.poseWorker;
      if (!queue.requested) {
        const {input,weld,transfer} = wallPoseInput(target.result,pial);
        const request:EpisodeWallPoseRequest = {type:'band-pose',seq:++queue.seq,input,weld,sceneId:view.scene.sceneId,
          grid:target.grid,moved:target.moved,packet:target.packet,shape:this.shape,affine:this.affine};
        queue.requested = target;
        queue.sentAt = performance.now();
        queue.viewRevision = view.episodeDisplay?.revision;
        queue.worker.postMessage(request,transfer);
      }
      return true;
    } catch {
      mb.poseWorker?.worker.terminate();
      mb.poseWorker = undefined;
      mb.poseWorkerFailed = true;
      return false;
    }
  }

  /** Pose the wall (nodes through the cut transport, weld vertices on the pia) and the pial patch. */
  private poseMaterialBand(prepared?:{target:BandPoseTarget;pose:MaterialWallPose;workerMs:number}) {
    const mb = this.materialBand, result = mb?.result;
    // Incremental protocol: the drawn band follows the newest transport and pia while a newer band is built.
    if (!mb?.target || !result || (!mb.target.view.episodeDisplay&&(mb.target.material.labelBoundary||materialBandReference()) &&
      (mb.inFlight || result.digest !== mb.target.material.bandDigest))) return;
    const {view} = mb.target;
    const piaStart=performance.now();
    const native=!!(view.nativeWorldV1 && result.nativeUpdate);
    const deformation=native?view.deformation:undefined,removed=native?view.removed:undefined;
    // Never mutate a field still used by the drawn tiles on a delayed reply.
    const front=mb.target.material.nativeCutFront && view.episodeDisplay;
    if(front&&result.digest!==mb.target.material.bandDigest)return;
    if(native&&mb.drawn?.result===result&&mb.drawn.deformation===deformation&&mb.drawn.removed===removed&&
      mb.drawn.pia===view.sourcePialBoundaryV1&&mb.drawn.packet===view.cutBoundaryTransportV1&&mb.drawn.grid===this.cutWallShift?.grid)return;
    let field:NativeCorticalMotion|undefined;
    if(deformation&&displacementKeys(deformation).length){
      const held=this.removedSourceCells;
      const prior=this.corticalMotion,retained=(cell:number)=>this.brainRegions.has(mb.owner[cell])&&!held.has(cell);
      if(prior?.removed===held)field=prior.field.update(deformation);
      else if(prior&&prior.owner===mb.owner&&prior.regions===this.brainRegions&&!useReference('native-cortical-fresh-field')){
        // A12: a cut changes the retained cells near it only. Keep every other stencil (and its cubes).
        const changed:number[]=[];
        for(const cell of held)if(!prior.removed.has(cell))changed.push(cell);
        for(const cell of prior.removed)if(!held.has(cell))changed.push(cell);
        field=prior.field.retain(retained,changed).update(deformation);
        this.corticalMotion={removed:held,field,owner:mb.owner,regions:this.brainRegions};
      }else{
        field=new NativeCorticalMotion(this.shape,this.affine,deformation,retained);
        this.corticalMotion={removed:held,field,owner:mb.owner,regions:this.brainRegions};
      }
    }
    const guard=mb.guard;
    const resolved=guard&&guard.digest===result.digest&&guard.deformation===deformation&&guard.removed===removed&&
      guard.packet===view.sourcePialBoundaryV1?guard.reply:undefined;
    if(front){
      if(native&&this.pialMesh?.geometry.hasAttribute('sourcePialVoxel'))
        this.displacement??=new NativeDisplacement(this.pialMesh,this.shape,
          typeof window!=='undefined'&&!useReference('native-display-cpu'));
      const prior=mb.drawn;
      if(prior?.result!==result||prior.deformation!==deformation||prior.removed!==removed||prior.pia!==view.sourcePialBoundaryV1)
        this.updateSharedPia(view.sourcePialBoundaryV1,true,field,result.nativeUpdate?.rim?result.hidden:prior?.result.hidden,resolved);
    }
    if(native&&this.pialMesh)bindProbeBounds(this.pialMesh.geometry,resolved?.sheet?guard?.sheetBoxes:undefined,resolved?.sheetMargin??0);
    const packet = view.cutBoundaryTransportV1, grid = this.cutWallShift?.grid, pia = this.pialBoundaryPacket;
    const moved=result.labelSamplesPerAxis?view.moved:undefined;
    const drawn = mb.drawn;
    const target = {result,packet,grid,pia,moved,deformation,removed};
    if (sameBandPose(drawn, target)) return;
    const started = performance.now();
    const trace = {episodeId: view.episodeDisplay?.episodeId, revision: view.episodeDisplay?.revision};
    if(native && episodeFieldTimingEnabled()){
      const admission=this.pialAdmission;
      measureEpisodeField('native-pia',piaStart,{...trace,rows:admission?.changed,
        bytes:12*((admission?.changed??0)+(admission?.renormalised??0))});
    }
    const pial = this.pialSource();
    const ready = prepared && sameBandPose(prepared.target, target) ? prepared : undefined;
    if (!result.nativeUpdate && view.episodeDisplay && view.episodeDisplay.corticalRevision===undefined && !ready) {
      if (this.episodePialPending) return;
      if (result.positions.length >= 4096 * 3 && this.queueMaterialWallPose(mb,target,view,pial)) {
        measureEpisodeField('wall-pose-submit', started, {...trace, family:'materialBoundaryV1'});
        return;
      }
    }
    const transport = drawn?.packet === packet ? drawn?.transport :
      CutBoundaryTransport.decode(packet, view.scene.sceneId, this.shape, this.affine);
    measureEpisodeField('cut-transport-decode', started, {...trace, family: 'cutBoundaryTransportV1'});
    let stageAt = performance.now();
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    if(field&&resolved){
      field.adopt(resolved.corrections,this.voxel.get('pial')!.positions,this.surfaces.get('pial')!.triangles);
      measureEpisodeField('native-protect',stageAt,{...trace,rows:resolved.vertices,bytes:resolved.corrections.byteLength,
        ...(guard?.direct?{family:'direct'}:{workerMs:resolved.ms})});
    }else if(field){
      const pieces=[result.nativeUpdate?.rim?result:drawn?.result??result];
      const incoming=result!==drawn?.result?result.nativeUpdate?.tiles:undefined;
      if(mb.tiles)for(const [key,tile] of mb.tiles)if(!incoming?.has(key))pieces.push(tile.result);
      if(incoming)for(const part of incoming.values())if(part)pieces.push(part);
      field.protect(pieces);
      if(episodeFieldTimingEnabled()){
        const vertices=pieces.reduce((n,p)=>n+p.positions.length/3,0);
        measureEpisodeField('native-protect',stageAt,{...trace,rows:vertices,bytes:vertices*40});
      }
    }
    const atlas=this.displacement;
    const publish=()=>{
      if(!atlas)return;
      const from=performance.now();
      if(mb.patch&&mb.wall){
        const patch=mb.result!.patch;
        if(atlas.lazyRim&&pial)atlas.bindPatch(mb.patch.geometry,mb.wall.mesh.geometry,patch,pial.triangles);
        else atlas.patch(mb.patch.geometry,mb.wall.mesh.geometry,patch.wallVertex);
      }
      const bytes=atlas.publish(field);
      measureEpisodeField('native-texture',from,{...trace,bytes});
    };
    const tilesStart=performance.now();
    if (!atlas && mb.tiles && drawn && (field||drawn.grid!==grid||drawn.packet!==packet||drawn.deformation!==deformation||drawn.removed!==removed)) {
      for(const [key,{piece,result:tile}] of mb.tiles){
        if(result!==drawn.result && result.nativeUpdate?.tiles.has(key))continue;
        poseMaterialWallInPlace(piece.mesh.geometry,tile,transport,grid,this.shape,undefined,undefined,field?.pose(tile));
      }
    }
    if(native && episodeFieldTimingEnabled()){
      const update=result!==drawn?.result?result.nativeUpdate:undefined;
      measureEpisodeField('native-tiles',tilesStart,{...trace,rows:mb.tiles?.size,bytes:result.positions.byteLength,
        family:update?.rim?'rim':update?'tiles':'motion',changedTiles:update?.tiles.size??0,patchVertices:result.patch.face.length});
    }
    if (drawn?.result === result && mb.wall) {
      // The same band under a new transport, shift or pia: re-pose the drawn wall in place (motion and posed normal
      // rewritten where they changed, uploaded by sub-range) and the patch on the current pia.
      const geometry = mb.wall.mesh.geometry as THREE.BufferGeometry;
      const mirrorAt=performance.now();
      const {bound, boundNodes, changed,current} = atlas?.lazyRim?
        {bound:result.positions.length/3,boundNodes:0,changed:result.positions.length/3,current:undefined}:atlas?.mirror(geometry,result,field)??poseMaterialWallInPlace(geometry, result, transport, grid, this.shape, pial,moved,field?.pose(result)??ready?.pose);
      if(native&&mb.patch&&pial&&!atlas?.lazyRim)posePialPatch(result,pial,mb.patch.geometry,current,field);
      if(native)measureEpisodeField('native-rim-mirror',mirrorAt,{...trace,rows:result.positions.length/3});
      publish();
      measureEpisodeField('wall-pose', stageAt, {...trace, family: 'materialBoundaryV1'});
      this.fluidFloor = undefined; this.lazyFloor = undefined;
      this.updateBleeding(view);
      mb.drawn = {...target,transport,wallRevision:mb.resultWallRevision};
      mb.stats = {bound, boundNodes, vertices: result.positions.length / 3, poseMs: performance.now() - started};
      this.logAsync({kind: 'band-pose', outcome: 'applied', stateId: view.stateId, doneAt: performance.now(), mainMs: mb.stats.poseMs,
        workerMs: ready?.workerMs,
        vertices: mb.stats.vertices, triangles: geometry.index ? geometry.index.count / 3 : 0, rebuilt: 'ranges', changed,
        cause: [drawn.packet !== packet && 'transport', drawn.grid !== grid && 'shift', drawn.pia !== pia && 'pia'].filter(Boolean).join('+')});
      return;
    }
    if(result.nativeUpdate&&!result.nativeUpdate.rim&&drawn&&mb.wall&&mb.wallMaterial){
      const update=result.nativeUpdate;
      const installed={...drawn.result,digest:result.digest,nativeUpdate:update,stats:result.stats};
      const installAt=performance.now();
      this.installNativeTiles(mb,update,spacing,mb.wall.layer,grid,transport,field);
      if(native)measureEpisodeField('native-tile-install',installAt,{...trace,rows:update.tiles.size});
      mb.result=installed;
      mb.drawn={...target,result:installed,transport,wallRevision:mb.resultWallRevision};
      if(native){
        const mirrorAt=performance.now();
        const {current}=atlas?.lazyRim?{current:undefined}:atlas?.mirror(mb.wall.mesh.geometry,installed,field)??poseMaterialWallInPlace(mb.wall.mesh.geometry,installed,transport,grid,this.shape,pial,moved,field?.pose(installed));
        if(mb.patch&&pial&&!atlas?.lazyRim)posePialPatch(installed,pial,mb.patch.geometry,current,field);
        measureEpisodeField('native-rim-mirror',mirrorAt,{...trace,rows:installed.positions.length/3});
        publish();
      }else this.reposeDrawnPialPatch();
      return;
    }
    const {wall, top, bound, boundNodes,current} = materialWallGeometry(result, transport, grid, [...this.outwardVoxel], spacing, this.shape, pial,moved,field?.pose(result)??ready?.pose);
    measureEpisodeField('wall-mesh-build', stageAt, {...trace, family: 'materialBoundaryV1'});
    if (mb.wall) {
      if(atlas&&result.nativeUpdate)reuseNativeWallBuffers(mb.wall.mesh.geometry,wall);
      this.removePiece(mb.wall,true);
    }
    const regions = this.cavityInput?.regions ?? [];
    const cortex = regions.find(r => /cortex/i.test(r.name)) ?? regions.find(r => this.brainRegions.has(r.id));
    const layer = cortex?.name ?? 'cavity';
    // The v1 band already supplies posed gradients of its 0.25 mm binary field. Keep them for lighting.
    // A separate facet normal on every tetrahedron made the depth read as stripes.
    const shading = mb.target.material.nativeCutFront ? 'front' : mb.target.material.materialBoundary === 'pia-clipped-v1' ? 'field' : 'facet';
    if(mb.wallMaterial&&mb.wallMaterial.userData.bandShading!==shading){
      mb.wallMaterial.dispose();
      mb.wallMaterial=undefined;
    }
    const created = !mb.wallMaterial;
    const wallPiece = this.piece(wall, layer, this.cavityLayerKinds.get(layer) ?? 'cortex', 'cavity', new Int32Array(), 'brain', mb.wallMaterial, false);
    mb.wallMaterial = wallPiece.mesh.material as THREE.MeshStandardMaterial;
    if (created) {
      mb.wallMaterial.userData.bandShading=shading;
      cavityWallFinish(mb.wallMaterial, this.cavity.uniforms, {...this.wallMarks, sourceRest: true}, this.wallLining.uniforms, shading);
    }
    wallPiece.mesh.name = 'source-cavity-wall';
    wallPiece.mesh.userData.materialBoundary = true;
    if(result.wallOwners)wallPiece.mesh.userData.labelOwners={wall:result.wallOwners,wallFaces:result.wall.length/3,
      skin:pial?undefined:result.skinOwners};
    wallPiece.mesh.visible = this.visibility(layer);
    wallPiece.mesh.userData.cavityClip = this.cavity.uniforms;
    wallPiece.mesh.userData.cavityOwnerNormals = wall.getAttribute('ownerNormal');
    wallPiece.mesh.userData.cavityMouth = {outwardVoxel: [...this.outwardVoxel], top, spacing};
    wallPiece.mesh.castShadow = false;
    atlas?.wall(wallPiece.mesh,atlas.lazyRim?result:undefined);
    installCutWallMesh(wallPiece.mesh,!!atlas);
    wallPiece.mesh.userData.brainShiftUniforms = this.cutWallShift?.uniforms;
    mb.wall = wallPiece;
    this.cavityWalls.push(wallPiece);
    // The patch: the pial material itself on the clipped source triangles (a child of the pial mesh, so it follows
    // its visibility, transform and draw order).
    stageAt = performance.now();
    if (pial && this.pialMesh) {
      if (!mb.patch || mb.patch.geometry.getIndex()?.array !== result.patch.triangles) {
        const geometry=posePialPatch(result, pial,undefined,field?current:undefined,field);
        if(mb.patch){
          if(atlas&&result.nativeUpdate)reuseNativeWallBuffers(mb.patch.geometry,geometry);
          mb.patch.removeFromParent();
          mb.patch.geometry.dispose();
        }
        const patch = new THREE.Mesh(geometry, this.pialMesh.material);
        if(atlas?.lazyRim){
          const original=patch.raycast;
          patch.raycast=(ray,hits)=>{this.readNativePatch();original.call(patch,ray,hits);};
        }
        patch.name = 'source-surface:pial-patch';
        patch.userData.materialBoundary = true;
        patch.userData.sourceSurface = true;
        patch.castShadow = this.pialMesh.castShadow; patch.receiveShadow = this.pialMesh.receiveShadow;
        patch.renderOrder = this.pialMesh.renderOrder;
        patch.customDepthMaterial = this.pialMesh.customDepthMaterial;
        patch.frustumCulled = false;
        this.pialMesh.add(patch);
        mb.patch = patch;
      } else posePialPatch(result, pial, mb.patch.geometry,field?current:undefined,field);
    }
    measureEpisodeField('pial-patch-mesh', stageAt, {...trace, family: 'sourcePialBoundaryV1'});
    // The wall, clipped pia and cavity texture become visible together. The worker's dirty
    // region is relative to its immediately preceding result, which may have been coalesced.
    stageAt = performance.now();
    if (result.headCuts) { this.installHeadCuts(result.headCuts); this.poseNativeHead(); }
    if(result.nativeUpdate&&Number.isFinite(top))mb.mouth=top;
    const cavityUpload = result.nativeUpdate?this.installNativeTiles(mb,result.nativeUpdate,spacing,layer,grid,transport,field):this.cavity.set(result.headCuts && !result.carved.values.length ? null : result.carved, .5, !materialBandReference() && !mb.target.material.labelBoundary,
      mb.drawnClipSeq === mb.resultBaseSeq && this.cavity.field === drawn?.result.carved ? result.carvedRegion : undefined);
    publish();
    const cavityAt = performance.now();
    const index = pial?.geometry.index;
    if (pial && index) { hidePialTriangles(index, pial.triangles, mb.hidden, result.hidden); mb.hidden = result.hidden; }
    const hiddenAt = performance.now();
    mb.drawnClipSeq=mb.resultSeq;
    this.openArachnoid();
    const mainStages = {cavity: cavityAt - stageAt, hide: hiddenAt - cavityAt, arachnoid: performance.now() - hiddenAt};
    this.cavityFilms = {positions: wall.getAttribute('position').array as Float32Array, blood: wall.getAttribute('bloodFilm') as THREE.BufferAttribute,
      clot: wall.getAttribute('clotFilm') as THREE.BufferAttribute, key: ''};
    this.fluidFloor = undefined; this.lazyFloor = undefined;
    this.updateBleeding(view);
    mb.drawn = {...target,transport,wallRevision:mb.resultWallRevision};
    mb.stats = {bound, boundNodes, vertices: result.positions.length / 3, poseMs: performance.now() - started};
    this.logAsync({kind: 'band-pose', outcome: 'applied', stateId: view.stateId, doneAt: performance.now(), mainMs: mb.stats.poseMs,
      workerMs: ready?.workerMs, mainStages, cavityUpload,
      vertices: mb.stats.vertices, triangles: wall.index ? wall.index.count / 3 : 0, rebuilt: 'mesh',
      cause: [drawn?.result !== result && 'band', drawn?.packet !== packet && 'transport', drawn?.grid !== grid && 'shift', drawn?.pia !== pia && 'pia'].filter(Boolean).join('+')});
  }
  private installNativeTiles(mb:MaterialBandState,update:NonNullable<MaterialBandResult['nativeUpdate']>,spacing:number,layer:string,grid:BrainShiftGrid|null|undefined,transport?:CutBoundaryTransport,field?:NativeCorticalMotion){
    const held=mb.tiles??=new Map();
    if(update.reset)this.clearHeadCuts();
    if(update.head)this.updateHeadCuts(update.head);
    this.bindNativeHeat();
    if(update.reset){
      for(const {piece} of held.values())this.removePiece(piece,true);
      held.clear();
    }
    for(const [key,tile] of update.tiles){
      const old=held.get(key);
      if(!tile){
        if(old){this.removePiece(old.piece,true);held.delete(key);}
        continue;
      }
      const {wall,top}=materialWallGeometry(tile,transport,grid,[...this.outwardVoxel],spacing,this.shape,undefined,undefined,mb.direct&&this.displacement?.lazyRim?
        {current:new Float32Array(0),motion:new Float32Array(4*tile.owners.length),posedNormal:new Float32Array(tile.normals.length),
          bound:tile.owners.length,boundNodes:0}:field?.pose(tile));
      const depth=wall.getAttribute('cavityDepth');
      if(!tile.depthMm&&Number.isFinite(top)&&mb.mouth!==undefined)for(let i=0;i<depth.count;i++)depth.setX(i,depth.getX(i)+(mb.mouth-top)*spacing);
      if(old){
        if(this.displacement)reuseNativeWallBuffers(old.piece.mesh.geometry,wall);
        this.removePiece(old.piece,true);held.delete(key);
      }
      const piece=this.piece(wall,layer,this.cavityLayerKinds.get(layer)??'cortex','cavity',new Int32Array(),'brain',mb.wallMaterial,false);
      const mesh=piece.mesh;
      mesh.name='source-cavity-wall';
      Object.assign(mesh.userData,{materialBoundary:true,nativeTile:true,nativeTileKey:key,cavityClip:this.cavity.uniforms,
        cavityOwnerNormals:wall.getAttribute('ownerNormal'),cavityMouth:{outwardVoxel:[...this.outwardVoxel],top:mb.mouth??top,spacing},
        brainShiftUniforms:this.cutWallShift?.uniforms});
      mesh.visible=this.visibility(layer);
      mesh.castShadow=false;
      this.displacement?.wall(mesh,tile);
      installCutWallMesh(mesh,!!this.displacement);
      held.set(key,{piece,result:tile});
      this.cavityWalls.push(piece);
    }
    this.fluidFloor=undefined;this.lazyFloor=undefined;
    return this.cavity.patchNative(update.clip,this.shape,update.reset);
  }
  /** Display work of this scene for the hidden harness, without effect on drawing: each worker request of the
   * material band and the field wall with its outcome (`stale`: the result's band digest was no longer the
   * target's, so it was dropped and the newest band sent), and each main-thread pose of the band wall. The
   * renderer's frame record drains it; at most 512 entries are held. */
  readonly asyncLog: SourceAsyncEntry[] = [];
  private readonly bandSentAt = new Map<number, BandSent>();
  private logAsync(entry: SourceAsyncEntry) {
    this.asyncLog.push(entry);
    if (this.asyncLog.length > 512) this.asyncLog.splice(0, this.asyncLog.length - 512);
  }
  /** Under `removalFieldV1` the wall is the field's own surface (`removalFieldWall.ts`): extracted on the
   * sub-sample lattice from the cells the engine removes and collides with, re-extracted per chunk where
   * cells changed, and written into the GPU buffers of those chunks only. The clip field of the source
   * surfaces is the same signed distance, so the pial edge meets the wall. */
  private fieldWall?: FieldWallState;
  /** Measurements of the last applied field update (cells changed, chunks, worker and main-thread ms, bytes). */
  fieldWallStats: Record<string, number> | null = null;
  /** Called when an asynchronous field-wall update has been applied (the renderer redraws and re-syncs). */
  onLightChange?:()=>void;
  onAsyncChange?: () => void;
  private dropFieldWall() {
    const fw = this.fieldWall!;
    if (fw.piece) {
      fw.piece.mesh.removeFromParent();
      fw.piece.mesh.customDepthMaterial?.dispose();
      (fw.piece.mesh.material as THREE.Material).dispose();
      this.pieces.splice(this.pieces.indexOf(fw.piece), 1);
      const at = this.cavityWalls.indexOf(fw.piece);
      if (at >= 0) this.cavityWalls.splice(at, 1);
    }
    fw.backend.dispose();
    fw.gpu.geometry.dispose();
    if (fw.clip.texture && this.cavity.uniforms.uCavity.value === fw.clip.texture) this.cavity.set(null);
    fw.clip.dispose();
    this.fieldWall = undefined;
    this.cavityFilms = undefined;
    this.fluidFloor = undefined;
    this.lazyFloor = undefined;
  }
  /** Stage a field state. `update` sends it with the same accepted view's film inputs. */
  private updateFieldCavity(view: SurgicalView, removed: ReadonlySet<number>, field: RemovalFieldView, owner: Uint16Array) {
    const started = performance.now();
    const regions = view.scene.regions, n = field.declaration?.subSamplesPerAxis ?? 4;
    const supplied = view.cutBoundaryTransportV1, prior = this.fieldWall?.cut?.transport;
    const transport = prior && prior.packet === supplied ? prior :
      CutBoundaryTransport.decode(supplied, view.scene.sceneId, this.shape, this.affine);
    // Legacy cavity pieces (a state drawn before the field was declared) go.
    for (const piece of [...this.cavityWalls]) if (piece !== this.fieldWall?.piece) {
      piece.mesh.removeFromParent(); piece.mesh.geometry.dispose(); piece.mesh.customDepthMaterial?.dispose();
      (piece.mesh.material as THREE.Material).dispose();
      this.pieces.splice(this.pieces.indexOf(piece), 1);
      this.cavityWalls.splice(this.cavityWalls.indexOf(piece), 1);
    }
    const sameRegions = (a: SurgicalView['scene']['regions']) => sameArray(a, regions, (x, y) => x.id === y.id && x.name === y.name && x.material === y.material);
    if (this.fieldWall && (this.fieldWall.n !== n || this.fieldWall.owner !== owner ||
      !sameRegions(this.fieldWall.regions) || !!this.fieldWall.cut !== !!transport)) this.dropFieldWall();
    if (!this.fieldWall) {
      const pia = this.voxel.get('pial'), timing = fieldWallTimingEnabled();
      const init: FieldCoreInit = {shape: this.shape, n, owner, brainIds: [...this.brainRegions], vesselIds: [...this.vesselRegions],
        regions: regions.map(r => ({id: r.id, name: r.name, material: r.material})),
        pial: pia ? {...pia, triangles: this.surfaces.get('pial')?.triangles} : null,
        outward: [...this.outwardVoxel] as [number, number, number], spacing: Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1};
      const backend = fieldBackend(init, timing, (seq, result, worker) => {
        const field = this.fieldWall;
        if (field?.backend === backend && field.sentAt.has(seq)) this.applyField(seq, result, worker);
      });
      this.fieldWall = {n, owner, regions, timing, backend,
        gpu: new FieldWallGeometry({ownerNormal: 3, cavityDepth: 1, cavityOpen: 1, cavityKeep: 1, wallTint: 3, wallTissue: 4, bloodFilm: 1, clotFilm: 1,
          ...(transport ? {[CUT_WALL_MOTION]: 4, [CUT_WALL_NORMAL]: 3} : {})}),
        clip: new FieldClipVolume(n, 8 * n, this.clipRenderer), tops: new Map(), top: NaN, sent: {removed: new Set(), partial: new Map(), emptied: new Set()},
        target: null, seq: 0, inFlight: 0, sentAt: new Map(), ...(transport ? {cut: {transport, topologyChanged: true, dirty: new Set<number>()}} : {})};
    }
    const fw = this.fieldWall;
    const partial = new Map<number, string>(), emptied = new Set(field.emptied ?? []);
    for (const [name, words] of Object.entries(field.cells)) partial.set(Number(name), words.join(','));
    if (fw.cut && transport) {
      const before = fw.target;
      fw.cut.topologyChanged ||= !before || removed.size !== before.removed.size || partial.size !== before.partial.size ||
        emptied.size !== before.emptied.size || [...emptied].some(cell => !before.emptied.has(cell)) ||
        [...removed].some(cell => !before.removed.has(cell)) || [...partial].some(([cell, key]) => before.partial.get(cell) !== key);
      fw.cut.transport = transport;
    }
    fw.target = {stateId: view.stateId, removed, partial, rows: field.cells, emptied};
    this.cavityInput = {occupancy: new Map(), owner, moved: view.moved ?? [], removed: view.removed, regions};
    this.cavitySourceAt = this.cavityResolver(view.moved ?? [], removed, owner);
    this.timings.cavityMs = performance.now() - started;
  }
  /** Send the difference between the latest admitted state and what the worker holds (one request in flight). */
  private sendField(force = false) {
    const fw = this.fieldWall;
    if (!fw || !fw.target || (fw.inFlight && !force)) return;
    const t0 = performance.now(), {sent, target} = fw;
    const removedAdded: number[] = [], removedDropped: number[] = [], emptiedAdded: number[] = [], emptiedDropped: number[] = [];
    const rows: Array<[number, number[] | null]> = [];
    for (const c of target.removed) if (!sent.removed.has(c)) removedAdded.push(c);
    for (const c of sent.removed) if (!target.removed.has(c)) removedDropped.push(c);
    for (const c of target.emptied) if (!sent.emptied.has(c)) emptiedAdded.push(c);
    for (const c of sent.emptied) if (!target.emptied.has(c)) emptiedDropped.push(c);
    for (const [c, key] of target.partial) if (sent.partial.get(c) !== key) rows.push([c, target.rows[String(c)]]);
    for (const c of sent.partial.keys()) if (!target.partial.has(c)) rows.push([c, null]);
    const films = fw.pendingFilms;
    if (!removedAdded.length && !removedDropped.length && !emptiedAdded.length && !emptiedDropped.length && !rows.length && !films && fw.piece) return;
    fw.sent = {removed: new Set(target.removed), partial: new Map(target.partial), emptied: new Set(target.emptied)};
    fw.pendingFilms = undefined;
    const seq = ++fw.seq;
    fw.inFlight++;
    fw.sentAt.set(seq, {at: performance.now(), diffMs: performance.now() - t0, cells: removedAdded.length + removedDropped.length + rows.length,
      ...(fw.timing ? {stateId: target.stateId} : {})});
    fw.backend.update(seq, {removedAdded, removedDropped, partial: rows, emptiedAdded, emptiedDropped, ...(films ? {films} : {})}, !fw.piece);
  }
  /** Apply a worker result: GPU sub-ranges of the changed chunks, the clip blocks, depth when the mouth moved. */
  private applyField(seq: number, result: CoreResult, worker?: FieldWorkerTrace) {
    const fw = this.fieldWall;
    if (!fw) return;
    fw.inFlight = Math.max(0, fw.inFlight - 1);
    const started = performance.now(), sent = fw.sentAt.get(seq);
    fw.sentAt.delete(seq);
    for (const c of result.changed) { if (Number.isFinite(c.top)) fw.tops.set(c.key, c.top); else fw.tops.delete(c.key); }
    for (const key of result.removed) fw.tops.delete(key);
    let top = -Infinity;
    for (const t of fw.tops.values()) top = Math.max(top, t);
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1, o = this.outwardVoxel;
    const depthOf = (chunk: {positions: Float32Array}) => {
      const p = chunk.positions, d = new Float32Array(p.length / 3);
      for (let v = 0; v < d.length; v++) d[v] = (top - (p[3 * v] * o[0] + p[3 * v + 1] * o[1] + p[3 * v + 2] * o[2])) * spacing;
      return d;
    };
    const interimShift = fw.cut && this.fieldWallPending ? this.cutWallShift?.grid : undefined;
    const vertices: ChunkVertices[] = result.changed.map(c => ({key: c.key, positions: c.positions, normals: c.normals, indices: c.indices,
      extra: {ownerNormal: c.ownerNormal, cavityDepth: depthOf(c), cavityOpen: c.open, cavityKeep: c.keep, wallTint: c.tint, wallTissue: c.tissue, bloodFilm: c.blood, clotFilm: c.clot,
        ...(fw.cut ? {[CUT_WALL_MOTION]: interimCutWallMotion(c.positions, interimShift), [CUT_WALL_NORMAL]: new Float32Array(c.positions.length)} : {})}}));
    const bytesBefore = fw.gpu.stats.bytes;
    const grown = fw.gpu.apply(vertices, result.removed);
    for (const f of result.films ?? []) { fw.gpu.writeChunk(f.key, 'bloodFilm', f.blood); fw.gpu.writeChunk(f.key, 'clotFilm', f.clot); }
    if (top !== fw.top) { fw.gpu.rewrite('cavityDepth', depthOf); fw.top = top; }
    fw.clip.apply(result.changed, result.removed, SDF_CLAMP);
    if (fw.clip.texture) this.cavity.setResident(fw.clip.field, fw.clip.texture, .5);
    const geometry = fw.gpu.geometry;
    const regions = fw.regions;
    if (!fw.piece || grown || result.changed.length || result.removed.length) {
      // A new mesh object (same material and buffers) so consumers caching by mesh see the new wall.
      const previous = fw.piece, material = previous ? previous.mesh.material as THREE.MeshStandardMaterial : undefined;
      if (previous) {
        previous.mesh.removeFromParent();
        this.pieces.splice(this.pieces.indexOf(previous), 1);
        this.cavityWalls.splice(this.cavityWalls.indexOf(previous), 1);
      }
      const cortex = regions.find(r => /cortex/i.test(r.name)) ?? regions.find(r => this.brainRegions.has(r.id));
      const layer = cortex?.name ?? 'cavity';
      const piece = this.piece(geometry, layer, this.cavityLayerKinds.get(layer) ?? 'cortex', 'cavity', new Int32Array(), 'brain', material, false);
      if (!material) cavityWallFinish(piece.mesh.material as THREE.MeshStandardMaterial, this.cavity.uniforms,
        {...this.wallMarks, sourceRest: true}, this.wallLining.uniforms);
      piece.mesh.name = 'source-cavity-wall';
      piece.mesh.userData.removalField = true;
      piece.mesh.userData.cavityClip = this.cavity.uniforms;
      piece.mesh.userData.cavityOwnerNormals = geometry.getAttribute('ownerNormal');
      piece.mesh.castShadow = false;
      if (fw.cut) {
        installCutWallMesh(piece.mesh);
        piece.mesh.userData.brainShiftUniforms = this.cutWallShift?.uniforms;
      }
      fw.piece = piece;
      this.cavityWalls.push(piece);
      this.cavityFilms = {positions: geometry.getAttribute('position').array as Float32Array, blood: geometry.getAttribute('bloodFilm') as THREE.BufferAttribute,
        clot: geometry.getAttribute('clotFilm') as THREE.BufferAttribute, key: this.cavityFilms?.key ?? ''};
      this.fluidFloor = undefined;
    }
    fw.piece.mesh.userData.cavityMouth = {outwardVoxel: [...o], top, spacing};
    if (result.changed.length || result.removed.length) this.openArachnoid();
    if (fw.cut) {
      for (const c of result.changed) fw.cut.dirty.add(c.key);
      this.syncFieldCutMotion();
    }
    const done = performance.now();
    this.logAsync({kind: 'field', outcome: 'applied', seq, stateId: sent?.stateId, sentAt: sent?.at, doneAt: done, workerMs: result.timings.totalMs,
      mainMs: done - started, chunks: result.timings.chunks, cells: result.timings.cellsChanged, rebuilt: !fw.piece || grown ? 'mesh' : 'ranges'});
    this.fieldWallStats = {cellsChanged: result.timings.cellsChanged, chunks: result.timings.chunks, workerMs: result.timings.totalMs,
      workerExtractMs: result.timings.extractMs, workerAttributesMs: result.timings.attributesMs, workerFilmsMs: result.timings.filmsMs,
      mainSendMs: sent?.diffMs ?? 0, mainApplyMs: done - started, sendToApplyMs: sent ? done - sent.at : 0,
      uploadBytes: fw.gpu.stats.bytes - bytesBefore, grown: grown ? 1 : 0, liveChunks: fw.tops.size, vertices: fw.gpu.stats.vertices, triangles: fw.gpu.stats.triangles,
      updates: (this.fieldWallStats?.updates ?? 0) + 1};
    this.sendField();
    const dependentsStarted = fw.timing ? performance.now() : 0;
    this.onAsyncChange?.();
    if (fw.timing && sent?.stateId) {
      const epoch = performance.timeOrigin;
      window.dispatchEvent(new CustomEvent('anatomy-wall-timing', {detail: {
        stateId: sent.stateId, seq, sentAt: sent.at, receivedAt: started, appliedAt: done, finishedAt: performance.now(),
        dependentsStarted, workerStartedAt: worker && worker.startedAtEpochMs - epoch,
        workerFinishedAt: worker && worker.finishedAtEpochMs - epoch, ...this.fieldWallStats,
      }}));
    }
  }
  /** Match bindings to the wall's admitted rest topology before applying a
   * motion receipt. A held-only update rewrites local display attributes. */
  private syncFieldCutMotion() {
    const fw = this.fieldWall, cut = fw?.cut, target = fw?.target;
    if (!fw || !cut || !target || !fw.piece || this.fieldWallPending) return;
    const grid = this.cutWallShift?.grid;
    if (!cut.topologyChanged && cut.drawn?.transport === cut.transport && cut.drawn.grid === grid && !cut.dirty.size) return;
    if (!cut.display || cut.topologyChanged) {
      const tissue = new Set([...this.brainRegions, ...this.vesselRegions]);
      cut.display = new CutWallDisplay(new RestCutSupportIndex(this.shape, fw.n, fw.owner, tissue, target.removed,
        target.rows, this.affine, target.emptied), this.affine);
      cut.topologyChanged = false;
    }
    const previous = cut.drawn, display = cut.display;
    const poseChanged = previous?.transport !== cut.transport || previous?.display !== display;
    let applied = false;
    for (const [key, chunk] of fw.gpu.liveChunks) {
      if (previous?.grid === grid && !cut.dirty.has(key) && !(poseChanged &&
        (display.overlaps(chunk, cut.transport) || (previous && previous.display.overlaps(chunk, previous.transport))))) continue;
      const values = display.bake(chunk, cut.transport, grid);
      fw.gpu.writeChunk(key, CUT_WALL_MOTION, values.motion);
      fw.gpu.writeChunk(key, CUT_WALL_NORMAL, values.normal);
      applied = true;
    }
    cut.dirty.clear();
    cut.drawn = {transport: cut.transport, display, grid};
    if (applied) { this.fluidFloor = undefined; this.lazyFloor = undefined; }
  }
  /** The assumed arachnoid where the cavity field opens it: the fragment clip alone left small islands of
   * membrane (pale capsules about 1 x 3 mm at the cavity mouth, over retained cortex) and a hard cut edge.
   * Components of the membrane that survive the clip and are smaller than `ARACHNOID_ISLAND_MM2` are not drawn,
   * and the membrane thins out over three vertex rings toward the clip, as at its own edge. */
  private openArachnoid() {
    const mesh = this.arachnoidMesh, base = mesh?.userData.arachnoidBaseAlpha as Float32Array | undefined;
    if (!mesh || !base) return;
    const g = mesh.geometry, color = g.getAttribute('color') as THREE.BufferAttribute, index = g.index?.array, P = g.getAttribute('position').array as Float32Array;
    const N = g.getAttribute('normal')?.array as Float32Array | undefined;
    if (!index) return;
    const n = base.length;
    let scratch = this.arachnoidClip;
    if (!scratch || scratch.index !== g.index || scratch.version !== g.index.version || scratch.kept.length !== n) {
      const neighbours: number[][] = Array.from({length: n}, () => []);
      for (let t = 0; t < index.length; t += 3) {
        const a = index[t], b = index[t + 1], c = index[t + 2];
        neighbours[a].push(b, c); neighbours[b].push(a, c); neighbours[c].push(a, b);
      }
      this.arachnoidClip = scratch = {index: g.index!, version: g.index!.version, neighbours, kept: new Uint8Array(n),
        parent: new Int32Array(n), area: new Float64Array(n), ring: new Uint8Array(n), queue: new Int32Array(n)};
    }
    const {kept, neighbours, parent, area, ring, queue} = scratch;
    const level = mesh.userData.cavityLevelScale ?? 1, point = [0, 0, 0], nn = [0, 0, 0];
    for (let v = 0; v < n; v++) {
      parent[v] = v;
      const l = N ? Math.hypot(N[3 * v], N[3 * v + 1], N[3 * v + 2]) || 1 : 1;
      for (let k = 0; k < 3; k++) {
        point[k] = P[3 * v + k];
        if (N) nn[k] = N[3 * v + k] / l;
      }
      kept[v] = this.cavity.field && this.cavity.removed(point, N ? nn : undefined, level) ? 0 : 1;
    }
    const find = (a: number) => { while (parent[a] !== a) { parent[a] = parent[parent[a]]; a = parent[a]; } return a; };
    for (let t = 0; t < index.length; t += 3) {
      const a = index[t], b = index[t + 1], c = index[t + 2];
      if (kept[a] && kept[b] && kept[c]) { parent[find(b)] = find(a); parent[find(c)] = find(a); }
    }
    area.fill(0);
    const u = [0, 0, 0], w = [0, 0, 0];
    for (let t = 0; t < index.length; t += 3) {
      const a = index[t], b = index[t + 1], c = index[t + 2];
      if (!(kept[a] && kept[b] && kept[c])) continue;
      for (let k = 0; k < 3; k++) { u[k] = P[3 * b + k] - P[3 * a + k]; w[k] = P[3 * c + k] - P[3 * a + k]; }
      const r = find(a);
      area[r] += .5 * Math.hypot(u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]);
    }
    // Rings from the clip (breadth-first over the mesh, up to three).
    ring.fill(3);
    let tail = 0;
    for (let v = 0; v < n; v++) if (!kept[v]) { ring[v] = 0; queue[tail++] = v; }
    for (let head = 0; head < tail; head++) {
      const v = queue[head];
      if (ring[v] >= 2) continue;
      for (const u of neighbours[v]) if (ring[u] > ring[v] + 1) { ring[u] = ring[v] + 1; queue[tail++] = u; }
    }
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1, out = color.array as Float32Array;
    let islands = 0, first = n, last = -1;
    for (let v = 0; v < n; v++) {
      const island = kept[v] && area[find(v)] * spacing * spacing < ARACHNOID_ISLAND_MM2;
      if (island) islands++;
      const alpha = island ? 0 : Math.fround(base[v] * Math.min(1, ring[v] / 3));
      if (out[4 * v + 3] !== alpha) {
        out[4 * v + 3] = alpha;
        first = Math.min(first, v); last = v;
      }
    }
    if (last >= first) {
      color.addUpdateRange(4 * first, 4 * (last - first + 1));
      color.needsUpdate = true;
    }
    mesh.userData.arachnoidIslandVertices = islands;
  }
  /** Picking: the retained cell behind a wall point (a transported solid may stand there now). */
  private cavityResolver(moved: SurgicalView['moved'], removed: ReadonlySet<number>, owner: Uint16Array) {
    const transport = new Map(moved.filter(([source, destination]) => source !== destination && owner[source] && !removed.has(source)));
    const incoming = new Map<number, number>();
    for (const [source, destination] of transport) {
      if (destination < 0 || destination >= owner.length) continue;
      const stationary = owner[destination] && !removed.has(destination) && !transport.has(destination);
      incoming.set(destination, stationary || incoming.has(destination) ? -1 : source);
    }
    return (destination: number) => {
      if (destination < 0) return -1;
      const source = incoming.get(destination) ?? (removed.has(destination) || transport.has(destination) ? -1 : destination);
      return source >= 0 && this.brainRegions.has(owner[source]) ? source : -1;
    };
  }
  /** Removal occupancy plus the open space over the cut: the cells outside the brain (rest labels not
   * brain or vessel, at or above the registered pia) straight above a removed brain cell along the exterior
   * normal, up to `CAVITY_OPENING_CELLS`. The wall then continues straight through the pia instead of
   * closing under it, so the pial edge and the wall's top are one curve. */
  private cavityOpening(occupancy: ReadonlyMap<number, number>, removed: ReadonlySet<number>) {
    const owner = this.owner, pia = this.voxel.get('pial');
    if (!owner || !occupancy.size) return occupancy;
    const [nx, ny, nz] = this.shape, out = new Map(occupancy), o = this.outwardVoxel;
    const index = pia ? (this.pialIndex ??= bucketPoints(pia.positions, 1.5)) : null;
    const p = new THREE.Vector3(), q = new THREE.Vector3(), n = new THREE.Vector3();
    for (const [cell, fraction] of occupancy) {
      if (fraction < 1) continue;
      const x0 = Math.floor(cell / (ny * nz)), y0 = Math.floor(cell / nz) % ny, z0 = cell % nz;
      for (let t = 1; t <= CAVITY_OPENING_CELLS; t += .5) {
        const x = Math.round(x0 + t * o[0]), y = Math.round(y0 + t * o[1]), z = Math.round(z0 + t * o[2]);
        if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) break;
        const c = (x * ny + y) * nz + z;
        if (out.has(c)) continue;
        // Retained brain above: the cut is under an intact roof here.
        if (!removed.has(c) && (this.brainRegions.has(owner[c]) || this.vesselRegions.has(owner[c]))) break;
        if (index && pia) {
          const i = index.nearest(p.set(x, y, z), 3);
          // Deep under the pia (a ventricle beside the cavity), or no pia near: not the opening.
          if (i < 0 || q.fromArray(pia.positions, 3 * i).sub(p).dot(n.fromArray(pia.normals, 3 * i).normalize()) > OPENING_PIA_DEPTH) break;
        }
        out.set(c, 1);
      }
    }
    return out;
  }

  /** The engine's removed volume (cells) the cavity field encloses, and the level that matches it. */
  cavityVolume: {cells: number; level: number; removedField: CavityField} | null = null;

  /** The cavity wall: one isosurface of the cavity field (no per-cell or per-triangle selection), drawn
   * under the pia (`cavityKeep`), coloured from the retained tissue behind it. */
  private buildCavityWalls(regions: SurgicalView['scene']['regions'], removed: ReadonlySet<number>,
    field: CavityField, level: number, moved: SurgicalView['moved'], owner: Uint16Array) {
    const transport = new Map(moved.filter(([source, destination]) => source !== destination && owner[source] && !removed.has(source)));
    const incoming = new Map<number, number>();
    for (const [source, destination] of transport) {
      if (destination < 0 || destination >= owner.length) continue;
      const stationary = owner[destination] && !removed.has(destination) && !transport.has(destination);
      incoming.set(destination, stationary || incoming.has(destination) ? -1 : source);
    }
    // Picking: the retained cell behind a wall point (a transported solid may stand there now).
    const sourceAt = (destination: number) => {
      if (destination < 0) return -1;
      const source = incoming.get(destination) ?? (removed.has(destination) || transport.has(destination) ? -1 : destination);
      return source >= 0 && this.brainRegions.has(owner[source]) ? source : -1;
    };
    this.cavitySourceAt = sourceAt;

    let mark = performance.now();
    const lap = (name: string) => { const now = performance.now(); this.timings[name] = now - mark; mark = now; };
    const {positions, normals, indices} = cavitySurface(field, level);
    lap('cavitySurfaceMs');
    if (!indices.length) return;
    const count = positions.length / 3;
    const keep = this.cavityKeep(positions, normals, removed, owner);
    lap('cavityKeepMs');
    const {tint, tissue} = wallTissueAttributes(this.tissueField(owner, regions), positions, normals);
    lap('cavityTintMs');
    // The field normals point out of the removed region (into retained tissue): light the side facing the cavity.
    const lightingNormals = normals.map(value => -value);
    const ownerNormals = new THREE.BufferAttribute(normals, 3);
    // Depth below the cavity mouth (the highest drawn wall point), the rim shadowing the floor.
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    const depths = cavityDepths(positions, this.outwardVoxel, spacing, keep);
    const blood = new THREE.BufferAttribute(new Float32Array(count), 1).setUsage(THREE.DynamicDrawUsage);
    const clot = new THREE.BufferAttribute(new Float32Array(count), 1).setUsage(THREE.DynamicDrawUsage);
    this.cavityFilms = {positions, blood, clot, key: ''};
    const geometry = geometryOf(positions, lightingNormals, indices);
    geometry.setAttribute('cavityDepth', new THREE.BufferAttribute(depths, 1));
    // How far each wall vertex faces the cavity mouth (cosine of its cavity-side normal with the outward
    // direction): steep walls see less of the opening (shading only; positions are unchanged).
    const open = new Float32Array(count), out = new THREE.Vector3(...this.outwardVoxel).normalize();
    for (let v = 0; v < count; v++) {
      const nx = lightingNormals[3 * v], ny = lightingNormals[3 * v + 1], nz = lightingNormals[3 * v + 2], m = Math.hypot(nx, ny, nz) || 1;
      open[v] = (nx * out.x + ny * out.y + nz * out.z) / m;
    }
    geometry.setAttribute('cavityOpen', new THREE.BufferAttribute(open, 1));
    geometry.setAttribute('cavityKeep', new THREE.BufferAttribute(keep, 1));
    geometry.setAttribute('wallTint', new THREE.BufferAttribute(tint, 3));
    geometry.setAttribute('wallTissue', new THREE.BufferAttribute(tissue, 4));
    geometry.setAttribute('bloodFilm', blood);
    geometry.setAttribute('clotFilm', clot);
    const cortex = regions.find(r => /cortex/i.test(r.name)) ?? regions.find(r => this.brainRegions.has(r.id));
    const layer = cortex?.name ?? 'cavity';
    const piece = this.piece(geometry, layer, this.cavityLayerKinds.get(layer) ?? 'cortex', 'cavity', new Int32Array(), 'brain', undefined, false);
    cavityWallFinish(piece.mesh.material as THREE.MeshStandardMaterial, this.cavity.uniforms, this.wallMarks, this.wallLining.uniforms);
    piece.mesh.name = 'source-cavity-wall';
    piece.mesh.userData.cavityOwnerNormals = ownerNormals;
    piece.mesh.userData.cavityClip = this.cavity.uniforms;
    // The cavity mouth (voxel units along the outward direction) and the grid spacing, so liquid drawn in the
    // cavity takes the same depth law as the wall (`cavityMouth`).
    piece.mesh.userData.cavityMouth = {outwardVoxel: [...this.outwardVoxel], top: cavityMouthTop(positions, this.outwardVoxel, keep), spacing};
    // A deep narrow pit self-shadows into dark seams under the near-coaxial lamp; the depth term shades it.
    piece.mesh.castShadow = false;
    this.cavityWalls.push(piece);
  }

  /** Per wall vertex keep value (`cavityWallKeep`) against the registered rest pia. */
  private cavityKeep(positions: Float32Array, normals: Float32Array, removed: ReadonlySet<number>, owner: Uint16Array) {
    const pia = this.voxel.get('pial');
    const keep = pia ? cavityWallKeep(positions, normals, pia.positions, pia.normals, this.pialIndex ??= bucketPoints(pia.positions, 1.5))
      : new Float32Array(positions.length / 3).fill(4);
    // With no pia nearby, a face whose far side (out of the removed region) is not retained brain is the
    // field's open top: not drawn.
    const [nx, ny, nz] = this.shape;
    for (let v = 0; v < keep.length; v++) {
      if (keep[v] < 4) continue;
      const [x, y, z] = [0, 1, 2].map(a => Math.round(positions[3 * v + a] + 0.75 * normals[3 * v + a]));
      const cell = x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
      if (cell < 0 || removed.has(cell) || !(this.brainRegions.has(owner[cell]) || this.vesselRegions.has(owner[cell]))) keep[v] = -1;
    }
    return keep;
  }
  private pialIndex?: ReturnType<typeof bucketPoints>;

  /** Smoothed tissue-class indicators of the owner grid (labels never change; cached per owner and regions). */
  private tissueFieldCache?: {owner: Uint16Array; key: string; field: TissueClassField};
  private tissueField(owner: Uint16Array, regions: SurgicalView['scene']['regions']) {
    const key = regions.map(r => `${r.id}:${r.name}:${r.material}`).join('|'), cache = this.tissueFieldCache;
    if (cache && cache.owner === owner && cache.key === key) return cache.field;
    const field = new TissueClassField(owner, this.shape, regions);
    this.tissueFieldCache = {owner, key, field};
    return field;
  }

  /** Spots, streaks and clots on the cavity wall from the engine's ooze cells (rest frame, like the wall). */
  private updateBleeding(view: SurgicalView) {
    if (view.nativeWorldV1) { this.updateNativeBleeding(view); return; }
    const fw = this.fieldWall, films = this.cavityFilms;
    if (!fw && (!films || !this.cavityWalls.length)) return;
    const ooze = view.vesselBleedingV1?.oozeCells ?? {};
    const gravity = view.brainShiftV1?.state?.gravityRasUnit;
    // Keyed by the inputs the films are drawn from (sites, rates, gravity, pool levels), not the state id: a
    // held step that changes none of them keeps the films (it used to recompute them on every engine state).
    const pools0 = view.displayFieldPoolsV1;
    const key = JSON.stringify([ooze, gravity, oozeFieldRate(view.vesselBleedingV1).rate,
      pools0?.gravityRasUnit ?? null, (pools0?.pools ?? []).map(p => [p.cells, p.freeSurfaceHeightMm])]);
    if (fw) {
      if (key === fw.filmsKey) return;
      fw.filmsKey = key;
    } else {
      if (key === films!.key) return;
      films!.key = key;
    }
    // Each site's rate: the engine's ooze law is a per-area rate (`tumourOozeMm3PerSecondPerMm2`), so the
    // recorded bed-ooze rate is shared among the active sites by their recorded open area. Vessel-wound flow
    // is not drawn here (it belongs at the recorded wound sites). A bundle without the ooze-only rate draws
    // no film at active sites rather than share wound flow among them (`oozeRateNote`).
    const rows = Object.entries(ooze).map(([cell, row]) => [cell, row as number[]] as const);
    const openArea = rows.reduce((sum, [, row]) => sum + (row[1] > 0 && !row[3] ? row[1] : 0), 0);
    const {rate: fieldRate, note} = oozeFieldRate(view.vesselBleedingV1);
    this.oozeRateNote = rows.some(([, row]) => row[1] > 0 && !row[3]) ? note : null;
    // The drawn pools' free surfaces (mm along the upward unit): a rivulet runs down to the highest one below it.
    const pools = view.displayFieldPoolsV1, up = pools?.gravityRasUnit ? new THREE.Vector3(...pools.gravityRasUnit).negate().normalize() : null;
    const surfaces = (pools?.pools ?? []).filter(p => p.cells >= POOL_SURFACE_MIN_CELLS && Number.isFinite(p.freeSurfaceHeightMm)).map(p => p.freeSurfaceHeightMm);
    const A = this.affine, ras = new THREE.Vector3();
    const sites: OozeSite[] = [];
    for (const [cell, row] of rows) {
      const [, area, source, stopped] = row;
      const removedCell = Number(cell);
      // Active as the engine counts it (open area, not stopped); a stopped site keeps its mark (the engine
      // zeroes its area when it stops it); a site that dried out on its own leaves nothing.
      if (!Number.isSafeInteger(removedCell) || !Number.isSafeInteger(source) || !(area > 0 || stopped)) continue;
      // The site is the exposed face between the source (retained) cell and the removed cell.
      const a = sourceVoxel(source, this.shape), b = sourceVoxel(removedCell, this.shape);
      const point = [0, 1, 2].map(i => (a[i] + b[i]) / 2), active = !stopped && area > 0;
      let runMm: number | undefined;
      if (active && up && surfaces.length) {
        ras.set(A[0][0] * point[0] + A[0][1] * point[1] + A[0][2] * point[2] + A[0][3], A[1][0] * point[0] + A[1][1] * point[1] + A[1][2] * point[2] + A[1][3],
          A[2][0] * point[0] + A[2][1] * point[1] + A[2][2] * point[2] + A[2][3]);
        // The pool whose level is nearest the site's height (a site under a level is submerged: runMm < 0).
        const h = ras.dot(up);
        runMm = surfaces.reduce((best, s) => Math.abs(h - s) < Math.abs(best) ? h - s : best, Infinity);
      }
      if (active && fieldRate === null) continue;
      sites.push({point, active, rate: active && openArea > 0 && fieldRate !== null ? fieldRate * area / openArea : 0, stop: stopped, ...(runMm === undefined ? {} : {runMm})});
    }
    // Gravity of the declared patient position (the engine's shift direction); else into the opening.
    const down = gravity ? directionToVoxel(gravity as Point3, this.affine) : this.outwardVoxel.map(v => -v);
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    if (fw) {
      // The worker applies these sites to newly extracted chunks and refreshes the other chunks in that job.
      fw.pendingFilms = {sites, down};
      return;
    }
    const {blood, clot} = bleedingFilms(films!.positions, sites, down, spacing);
    (films!.blood.array as Float32Array).set(blood); (films!.clot.array as Float32Array).set(clot);
    films!.blood.needsUpdate = films!.clot.needsUpdate = true;
  }


  /** Native episodes (viewer/nativeWorld.ts): the existing wall films from the native world's wounds and coagulation.
   * An open wound is an active site at its current position (rate: its outflow); a sealed wound and every coagulated
   * cell (thermal damage integral at or above 1, `coagulationV1`) are stopped sites with the bipolar code, which the
   * wall finish draws as the blanched, charred coagulated bed (`clotFilm`). Sample the rim and interior with the same sites. */
  private nativeFilmsKey = '';
  private readonly nativeFilmPieces = new WeakMap<THREE.BufferGeometry, {sites: string; array: ArrayLike<number>; version: number;
    blood: THREE.BufferAttribute; clot: THREE.BufferAttribute}>();
  private nativeFilmSites(view:SurgicalView){
    const wounds = nativeWounds(view.woundsV1), coag = view.coagulationV1;
    const gravity = view.nativeWorldV1?.gravityRasUnit;
    const inverse = invertAffine(this.affine), voxel = (p: readonly number[]) => [0, 1, 2].map(r => inverse[r][0] * p[0] + inverse[r][1] * p[1] + inverse[r][2] * p[2] + inverse[r][3]);
    const sites: OozeSite[] = wounds.map(w => ({point: voxel(w.position), active: !w.sealed && w.flowMm3PerS > 0, rate: w.sealed ? 0 : w.flowMm3PerS, stop: w.sealed ? 1 : 0}));
    const [, ny, nz] = this.shape;
    if (coag) for (let i = 0; i < coag.keys.length; i++) if (coag.rows[i] >= 1) {
      const c = coag.keys[i];
      sites.push({point: [Math.floor(c / (ny * nz)), Math.floor(c / nz) % ny, c % nz], active: false, rate: 0, stop: 1});
    }
    const down = gravity ? directionToVoxel(gravity as Point3, this.affine) : this.outwardVoxel.map(v => -v);
    const spacing = Math.hypot(this.affine[0][0], this.affine[1][0], this.affine[2][0]) || 1;
    return {sites,spacing,down,gravity};
  }
  private updateNativeBleeding(view: SurgicalView) {
    const tiles = this.materialBand?.tiles;
    const rim = this.materialBand?.wall;
    if (!tiles || !rim) return;
    const started = performance.now();
    const {sites,down,spacing,gravity}=this.nativeFilmSites(view);
    const guard=this.materialBand?.guard;
    const dense=guard&&guard.wounds===view.woundsV1&&guard.coag===view.coagulationV1&&
      guard.digest===this.materialBand?.drawn?.result.digest?guard.reply?.clots:undefined;
    if(dense&&this.displacement?.films){
      for(const [id,values] of dense){
        const piece=id===rimBlock?rim:tiles.get(id)?.piece;
        const a=piece?.mesh.geometry.getAttribute('clotFilm') as THREE.BufferAttribute|undefined;
        if(!a||a.count!==values.length)throw Error('Native film block differs from its wall');
        let lo=0,hi=values.length;
        while(lo<hi&&values[lo]===a.array[lo])lo++;
        while(hi>lo&&values[hi-1]===a.array[hi-1])hi--;
        if(hi>lo){
          a.array.set(values.subarray(lo,hi),lo);
          a.addUpdateRange(lo,hi-lo);
          a.needsUpdate=true;
        }
        this.nativeFilmPieces.delete(piece!.mesh.geometry);
      }
      this.nativeFilmsKey='';
      this.displacement.films.update(sites.filter(s=>s.active),down,spacing,true);
      measureEpisodeField('native-films',started,{episodeId:view.episodeDisplay?.episodeId,
        revision:view.episodeDisplay?.revision,rows:sites.length,changedTiles:dense.size});
      return;
    }
    if(this.displacement?.films?.update(sites,down,spacing)){
      measureEpisodeField('native-films',started,{episodeId:view.episodeDisplay?.episodeId,
        revision:view.episodeDisplay?.revision,rows:sites.length});
      return;
    }
    const sitesKey = JSON.stringify([sites, gravity]);
    const key = JSON.stringify([sitesKey, rim.mesh.id, ...Array.from(tiles.values(), t => t.piece.mesh.id)]);
    if (key === this.nativeFilmsKey) return;
    this.nativeFilmsKey = key;
    for (const piece of [rim, ...Array.from(tiles.values(), t => t.piece)]) {
      const g = piece.mesh.geometry, blood = g.getAttribute('bloodFilm') as THREE.BufferAttribute | undefined, clot = g.getAttribute('clotFilm') as THREE.BufferAttribute | undefined;
      if (!blood || !clot) continue;
      // A piece whose positions and sites are those of its last films keeps them: a cut that replaces one
      // tile no longer refilms the whole wall (the same function of the same inputs, A11).
      const position = g.getAttribute('position') as THREE.BufferAttribute;
      const held = this.nativeFilmPieces.get(g);
      if (held && held.sites === sitesKey && held.array === position.array && held.version === position.version &&
        held.blood === blood && held.clot === clot) continue;
      this.nativeFilmPieces.set(g, {sites: sitesKey, array: position.array, version: position.version, blood, clot});
      const films = bleedingFilms(position.array as Float32Array, sites, down, spacing);
      (blood.array as Float32Array).set(films.blood); (clot.array as Float32Array).set(films.clot);
      blood.needsUpdate = clot.needsUpdate = true;
    }
    measureEpisodeField('native-films', started, {episodeId:view.episodeDisplay?.episodeId,
      revision:view.episodeDisplay?.revision,rows:sites.length});
  }

  private cavitySideCell(point: THREE.Vector3, outward: THREE.Vector3) {
    const [nx, ny, nz] = this.shape;
    const x = Math.round(point.x + 0.75 * outward.x), y = Math.round(point.y + 0.75 * outward.y), z = Math.round(point.z + 0.75 * outward.z);
    return x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
  }

  /** Meshes of brain tissue that move with a brain-shift field (by layer name), for the scenario display. */
  scenarioSurfaces(): Map<string, THREE.Mesh> {
    const out = new Map<string, THREE.Mesh>();
    for (const piece of this.pieces) if ((piece.group === 'brain' || piece.group === 'vessel') && piece.mesh.name.startsWith('source-') && !out.has(piece.layer) && piece.mesh.name !== 'source-cavity-wall') out.set(piece.layer, piece.mesh);
    return out;
  }
  get cavityMeshes() { return this.cavityWalls.map(piece => piece.mesh); }

  /** Sparse fluid projection uses these same displayed triangles and source-owner lookup. */
  fluidFloorVisible(){
    return this.cavityWalls.length>0&&this.cavityWalls.every(({mesh})=>
      mesh.visible&&!Array.isArray(mesh.material)&&mesh.material.opacity===1);
  }

  /** The displayed cavity floor as a `LazyFluidFloor`: the same object while the floor is unchanged (identity says
   * whether it changed), built only when a layer asks for it. Building it reads every wall vertex (about 100-200 ms
   * on a large removal-field wall); the wet coat, its only large consumer, is not drawn where liquid bodies are. */
  fluidFloorLazy(limit=4096):LazyFluidFloor|undefined {
    const first=this.cavityWalls[0]?.mesh;
    if(!first||!this.cavitySourceAt||!this.cavityInput||!this.fluidFloorVisible())return undefined;
    const grid=this.cavityPickShifts.get(first)?.grid??undefined,c=this.lazyFloor;
    if(c&&c.first===first&&c.grid===grid&&c.limit===limit)return c.value;
    let built=false,floor:FluidFloorSource|undefined;
    const value:LazyFluidFloor={lazy:true,get:(coatView,buffer)=>{
      // A restricted floor belongs only to this coat. Never reuse it for a
      // different liquid ledger or as the complete supported-film authority.
      if(coatView?.nativeWorldV1&&this.materialBand?.tiles)return this.fluidFloorGeometry(limit,coatView,buffer);
      if(!built){floor=this.fluidFloorGeometry(limit);built=true;}
      return floor;
    }};
    this.lazyFloor={first,grid,limit,value};
    return value;
  }
  private lazyFloor?:{first:THREE.Mesh;grid:unknown;limit:number;value:LazyFluidFloor};
  /** True while the removal-field wall drawn is behind the newest admitted state (a worker update in flight or
   * waiting to be sent): the deferred tier of admission is not drained. */
  get fieldWallPending(){const fw=this.fieldWall;return this.episodePialPending||this.materialBandPending||!!fw&&(fw.inFlight>0||!!fw.target&&!this.fieldSent(fw));}
  admittedCutWall(view:SurgicalView){
    const mb = this.materialBand;
    if (mb) {
      const drawn = mb.drawn, material = materialBoundaryOf(view);
      return !!(mb.wall && drawn && mb.target?.view.stateId === view.stateId && mb.target.view.scene.sceneId === view.scene.sceneId &&
        material?.sceneId === view.scene.sceneId && material.materialBoundary === mb.target.material.materialBoundary &&
        drawn.result.digest === material.bandDigest && drawn.transport?.packet === view.cutBoundaryTransportV1 &&
        drawn.packet === view.cutBoundaryTransportV1 && drawn.pia === this.pialBoundaryPacket &&
        (!view.nativeWorldV1||drawn.deformation===view.deformation) && drawn.grid === this.cutWallShift?.grid && !this.materialBandPending);
    }
    const fw=this.fieldWall,cut=fw?.cut;
    return !!(fw?.piece&&fw.target?.stateId===view.stateId&&cut?.drawn&&cut.drawn.transport===cut.transport&&
      cut.drawn.transport.packet===view.cutBoundaryTransportV1&&cut.drawn.grid===this.cutWallShift?.grid&&!this.fieldWallPending);
  }
  private fieldSent(fw:FieldWallState){
    const {sent,target}=fw;if(!target)return true;
    if(sent.removed.size!==target.removed.size||sent.partial.size!==target.partial.size||sent.emptied.size!==target.emptied.size)return false;
    for(const [c,k] of target.partial)if(sent.partial.get(c)!==k)return false;
    for(const c of target.removed)if(!sent.removed.has(c))return false;
    for(const c of target.emptied)if(!sent.emptied.has(c))return false;
    return !fw.pendingFilms;
  }
  /** The displayed cavity floor for fluid. The supported film's tile solver takes at most 4096 triangles;
   * the wet coat (`limit` larger) scales with a large debulking cavity. */
  fluidFloorGeometry(limit=4096,coatView?:SurgicalView,buffer?:WetFloorBuffer):FluidFloorSource|undefined {
    const first=this.cavityWalls[0]?.mesh;
    const resolve=this.cavitySourceAt, input=this.cavityInput;
    if(!first||!resolve||!input||!this.fluidFloorVisible())return undefined;
    const grid=this.cavityPickShifts.get(first)?.grid??undefined;
    if(this.fluidFloor?.first===first&&this.fluidFloor.grid===grid&&this.fluidFloor.limit>=limit)
      return this.fluidFloor.value.triangles.length<=limit?this.fluidFloor.value:undefined;
    // Native chunks have no spare or vacated slots. Reject an over-budget
    // film before copying the vertices of the first few chunks.
    if(this.materialBand?.tiles){
      let faces=0;
      for(const {mesh} of this.cavityWalls){
        faces+=(mesh.geometry.index?.count??0)/3;
        if(faces>limit)return undefined;
      }
    }
    const wet=coatView?.nativeWorldV1&&this.materialBand?.tiles?coatView.fluid:undefined;
    const scratch=wet?buffer:undefined;
    const guard=this.materialBand?.guard;
    const prepared=scratch&&guard&&guard.fluid===wet&&guard.deformation===coatView?.deformation&&
      guard.digest===this.materialBand?.drawn?.result.digest&&this.displacement?.lazyRim?guard.reply?.floor:undefined;
    scratch?.reset();
    const triangles:FluidFloorTriangle[]=scratch?.triangles??[];
    const [nx,ny,nz]=this.shape;
    const rest=new THREE.Vector3(),normal=new THREE.Vector3(),display=new THREE.Vector3(),delta=new THREE.Vector3();
    for(const {mesh} of this.cavityWalls){
      const position=mesh.geometry.getAttribute('position'),normals=mesh.userData.cavityOwnerNormals as THREE.BufferAttribute;
      const indices=mesh.geometry.getIndex(),keep=mesh.geometry.getAttribute('cavityKeep') as THREE.BufferAttribute|undefined;
      if(prepared&&scratch){
        const rows=prepared.get(mesh.userData.nativeTileKey??rimBlock);
        if(rows)scratch.adoptBlock(mesh.geometry,rows);
        continue;
      }
      if(wet&&scratch?.disjoint(mesh.geometry,wet,this.shape))continue;
      syncNativeTile(mesh.geometry,!!wet);
      const motion=mesh.geometry.getAttribute(CUT_WALL_MOTION);
      // A removal-field wall keeps vacated slots as degenerate triangles and spare capacity past its draw range.
      const end=indices?Math.min(indices.count,mesh.geometry.drawRange.count):0,live=(o:number)=>{const a=indices!.getX(o),b=indices!.getX(o+1),c=indices!.getX(o+2);return a!==b&&b!==c&&a!==c;};
      let count=0;if(indices)for(let offset=0;offset<end;offset+=3)if(live(offset))count++;
      if(!indices||!normals||triangles.length+count>limit)return undefined;
      // Only the drawn wall (under the pia) carries fluid.
      // Plain float attributes (the material-band wall): read the arrays directly, the same values as below.
      const plain=(x:THREE.BufferAttribute|THREE.InterleavedBufferAttribute|undefined):x is THREE.BufferAttribute=>!!x&&!(x as THREE.InterleavedBufferAttribute).isInterleavedBufferAttribute&&!x.normalized;
      if(motion&&plain(position)&&plain(normals)&&plain(motion)&&(!keep||plain(keep))&&plain(indices)&&position.itemSize===3&&normals.itemSize===3){
        const I=indices.array,P=position.array,N=normals.array,M=motion.array,ms=motion.itemSize,K=keep?.array,ks=keep?.itemSize??1;
        // A tile's indexed corners share one immutable sample during this coat build.
        const probes=wet&&scratch?scratch.tile(mesh.geometry,I,P,M,ms,N,wet,this.shape):undefined;
        if(probes===null)continue;
        const sampled=wet&&!scratch?new Map<number,FluidFloorVertex>():undefined;
        const vertex=(index:number):FluidFloorVertex=>{
          if(scratch)return scratch.vertex(index,P,N);
          const prior=sampled?.get(index);
          if(prior)return prior;
          const v:FluidFloorVertex=[Math.fround(P[3*index]+M[ms*index]),Math.fround(P[3*index+1]+M[ms*index+1]),Math.fround(P[3*index+2]+M[ms*index+2]),
            P[3*index],P[3*index+1],P[3*index+2],N[3*index],N[3*index+1],N[3*index+2]];
          sampled?.set(index,v);
          return v;
        };
        for(let offset=0;offset<end;offset+=3){
          const a=I[offset],b=I[offset+1],c=I[offset+2];
          if(a===b||b===c||a===c)continue;
          if(K&&!(K[ks*a]>=0||K[ks*b]>=0||K[ks*c]>=0))continue;
          if(scratch&&probes&&wet){
            const cell=scratch.cell(probes,offset,3*a,3*b,3*c,nx,ny,nz,wet);
            if(cell>=0)scratch.add(vertex(a),vertex(b),vertex(c),cell);
            continue;
          }
          if(wet){
            // Same float32 display positions, mean owner normal and both probes
            // as fluidCoat. Only allocate a triangle if the coat could attach.
            const x=(Math.fround(P[3*a]+M[ms*a])+Math.fround(P[3*b]+M[ms*b])+Math.fround(P[3*c]+M[ms*c]))/3;
            const y=(Math.fround(P[3*a+1]+M[ms*a+1])+Math.fround(P[3*b+1]+M[ms*b+1])+Math.fround(P[3*c+1]+M[ms*c+1]))/3;
            const z=(Math.fround(P[3*a+2]+M[ms*a+2])+Math.fround(P[3*b+2]+M[ms*b+2])+Math.fround(P[3*c+2]+M[ms*c+2]))/3;
            const dx=(N[3*a]+N[3*b]+N[3*c])/3,dy=(N[3*a+1]+N[3*b+1]+N[3*c+1])/3,dz=(N[3*a+2]+N[3*b+2]+N[3*c+2])/3;
            const length=Math.hypot(dx,dy,dz)||1;
            let best=0,cell=-1;
            for(const reach of WET_COAT_REACH){
              const i=Math.round(x-reach*dx/length),j=Math.round(y-reach*dy/length),k=Math.round(z-reach*dz/length);
              if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)continue;
              const id=(i*ny+j)*nz+k,value=wet[id];
              if(value>best){cell=id;best=value;}
            }
            if(cell<0)continue;
          }
          triangles.push([vertex(a),vertex(b),vertex(c)]);
        }
        continue;
      }
      // An interleaved tile has no probe cache. Resolve the complete
      // floor independently so the coat never reads partial cell data.
      if(scratch)return this.fluidFloorGeometry(limit,coatView);
      for(let offset=0;offset<end;offset+=3)if(live(offset)&&(!keep||[0,1,2].some(k=>keep.getX(indices.getX(offset+k))>=0)))triangles.push([0,1,2].map(vertex=>{
        const index=indices.getX(offset+vertex);
        rest.fromBufferAttribute(position,index);normal.fromBufferAttribute(normals,index);display.copy(rest);
        if(motion)display.add(delta.set(motion.getX(index),motion.getY(index),motion.getZ(index)));
        else if(grid)display.add(sampleBrainShiftGrid(grid,rest,delta));
        return [...display.toArray().map(Math.fround),...rest.toArray(),...normal.toArray()] as FluidFloorVertex;
      }) as FluidFloorTriangle);
    }
    const moved=movedDestinations(input.moved);
    const value:FluidFloorSource={triangles,destination:owner=>{
      const target=moved.get(owner)??owner;
      return resolve(target)===owner?sourceVoxel(target,this.shape):null;
    }};
    if(!wet)this.fluidFloor={first,grid,value,limit};
    return value;
  }

  /** Use the display shader's lattice for cavity picking, while preserving the source mesh for rendering and ownership. */
  /** The engine's recorded injury (`TissueMarks` uniforms, contused and lacerated cells) for the cavity wall:
   * the cut wall is where lacerated tissue was torn out. Values are copied into the wall's own uniforms. */
  /** Retained dressings on the cavity wall over their recorded footprint (`wallLining.ts`). */
  readonly wallLining = new WallLining();
  readonly wallMarks = {uMarksOn: {value: false}, uMarks: {value: null as THREE.Data3DTexture | null}, uMarksOrigin: {value: new THREE.Vector3()}};
  syncInjuryMarks(source?: {uMarksOn: {value: boolean}; uMarks: {value: THREE.Data3DTexture | null}; uMarksOrigin: {value: THREE.Vector3}}) {
    this.wallMarks.uMarksOn.value = !!source?.uMarksOn.value && !!source.uMarks.value;
    this.wallMarks.uMarks.value = source?.uMarks.value ?? null;
    if (source) this.wallMarks.uMarksOrigin.value.copy(source.uMarksOrigin.value);
  }
  syncCavityShift(display?: BrainShiftDisplay) {
    this.cutWallShift = display;
    this.poseMaterialBand();
    if (this.fieldWall?.cut && this.fieldWall.piece)
      this.fieldWall.piece.mesh.userData.brainShiftUniforms = display?.uniforms;
    this.syncFieldCutMotion();
    if (!display) return;
    // The arachnoid shares the cortex layer but is not the layer's scenario mesh: it moves with the cortex.
    if (this.arachnoidMesh && !this.cavityPickShifts.has(this.arachnoidMesh)) {
      display.installMesh(this.arachnoidMesh);
      this.cavityPickShifts.set(this.arachnoidMesh, display);
    }
    for (const {mesh} of this.cavityWalls) {
      if (mesh.geometry.hasAttribute(CUT_WALL_MOTION) || this.cavityPickShifts.has(mesh)) continue;
      display.installMesh(mesh);
      this.cavityPickShifts.set(mesh, display);
      const source = mesh.geometry, raycast = mesh.raycast;
      let cachedGrid: BrainShiftGrid | undefined, cachedGeometry: THREE.BufferGeometry | undefined;
      mesh.raycast = (raycaster, intersections) => {
        const grid = display.grid;
        if (!grid) {
          raycast.call(mesh, raycaster, intersections);
          return;
        }
        if (!cachedGeometry) {
          const count = source.getAttribute('position').count;
          cachedGeometry = new THREE.BufferGeometry();
          cachedGeometry.setIndex(source.getIndex());
          cachedGeometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 3), 3));
        }
        if (grid !== cachedGrid) {
          const from = source.getAttribute('position'), to = cachedGeometry.getAttribute('position');
          const point = new THREE.Vector3(), displacement = new THREE.Vector3();
          for (let i = 0; i < from.count; i++) {
            point.fromBufferAttribute(from, i);
            point.add(sampleBrainShiftGrid(grid, point, displacement));
            to.setXYZ(i, point.x, point.y, point.z);
          }
          cachedGeometry.computeBoundingSphere();
          cachedGrid = grid;
        }
        mesh.geometry = cachedGeometry;
        try { raycast.call(mesh, raycaster, intersections); }
        finally { mesh.geometry = source; }
      };
    }
  }

  private visibility: (layer: string) => boolean = () => true;
  private tractsShown = false;
  appearance(isVisible: (layer: string) => boolean, apply: (mesh: THREE.Mesh, layer: string, kind: string) => void, tractsShown: boolean, planes: THREE.Plane[],
    ordinaryVesselExterior=false, palette?:SourcePalette, additionsOnly=false) {
    this.visibility = isVisible;
    this.tractsShown = tractsShown;
    if(this.ordinaryVesselExterior!==ordinaryVesselExterior){
      this.ordinaryVesselExterior=ordinaryVesselExterior;
      this.updateVesselLumens(this.removedSourceCells);
      this.syncVacatedVesselEstimates();
    }
    let start=additionsOnly?this.pieces.length:0;
    while(start&&!this.styled.has(this.pieces[start-1]))start--;
    for(let i=start;i<this.pieces.length;i++){
      const piece=this.pieces[i];
      this.styled.add(piece);
      const before=piece.mesh.material as THREE.MeshPhysicalMaterial;
      const transparent=before.transparent||!!before.transmission;
      apply(piece.mesh, piece.layer, piece.kind);
      if(this.lumenBatches&&piece.group==='vessel'&&transparent!==(before.transparent||!!before.transmission))
        this.lumenBatchDirty=true;
      const material = piece.mesh.material as THREE.MeshStandardMaterial;
      const kind = piece.mesh.userData.vesselKind as keyof typeof SOURCE_VESSEL_COLORS | undefined;
      if (kind) {
        const color=SOURCE_VESSEL_COLORS[kind];
        material.color.set(palette?.resolve(color)??color);
      }
      if (material.clippingPlanes?.length !== planes.length) material.needsUpdate = true;
      material.clippingPlanes = planes;
    }
    for (const {lines} of this.tracts) {
      if (lines.material.clippingPlanes?.length !== planes.length) lines.material.needsUpdate = true;
      lines.material.clippingPlanes = planes;
    }
    for (const display of this.bodies.values()) display.lines.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (mesh.isMesh) (mesh.material as THREE.Material).clippingPlanes = planes;
    });
    this.addedPieces=false;
    // update() just established visibility for every new piece using
    // the same layer settings. Settings changes take the full pass.
    if(!additionsOnly)this.refreshVisibility();
    this.syncLumenBatches();
  }

  get sharedPia(){return this.pialMesh?.userData.sharedPialBoundary===true;}

  private refreshVisibility() {
    const state = new Map<THREE.Mesh, boolean>();
    if (this.scalpCut) for(const bank of this.scalpCut.banks) state.set(bank.piece.mesh,this.scalpCut.open);
    for (const display of this.bodies.values()) {
      for (const p of display.intact) state.set(p.mesh, !display.displaced);
      for (const p of display.fixed) state.set(p.mesh, display.displaced);
      for (const f of display.flaps) state.set(f.piece.mesh, display.displaced);
      display.lines.visible = !!this.visibility(display.intact[0]?.layer ?? '');
    }
    for (const piece of this.pieces) piece.mesh.visible = (state.get(piece.mesh) ?? true) && this.visibility(piece.layer);
    this.lumenBatches?.invalidate();
    // In the ordinary opaque microscope the outer surface of the generated tumour is drawn only beside
    // removed tissue (behind a cut): elsewhere its coarse mesh pokes through the pia as pale rings.
    this.vacancy.uniforms.uUnderPiaHidden.value = this.ordinaryVesselExterior;
    for (const {lines, layer} of this.tracts) lines.visible = this.tractsShown && this.visibility(layer);
  }

  /** Pickable meshes (visible surfaces, not lines). */
  get picks() {
    const meshes = this.pieces.map(p => p.mesh).filter(mesh => mesh.visible);
    for (const {mesh,patch} of this.headPatches) if (mesh.visible && patch.visible) meshes.push(patch);
    const patch = this.materialBand?.patch;
    if (patch?.visible && this.pialMesh?.visible) meshes.push(patch);
    return meshes;
  }

  /** Resolve a hit to the contacted engine cell, its current centre and owner layer. */
  resolve(hit: THREE.Intersection, centre: (cell: number) => Point3): {cell: number; point: Point3; layer: string} | null {
    const mb = this.materialBand;
    if (hit.object === mb?.patch && hit.faceIndex != null) {
      const pial = this.pialMesh, source = this.pialSource();
      const sourceFace = mb?.result?.patch.sourceFaces[hit.faceIndex];
      if (!source || !pial || sourceFace === undefined || !hit.face) return null;
      const [a, b, c] = source.triangles.subarray(3 * sourceFace, 3 * sourceFace + 3);
      const position = pial.geometry.getAttribute('position');
      const vertex = (i: number) => new THREE.Vector3().fromBufferAttribute(position, i);
      const barycoord = THREE.Triangle.getBarycoord(pial.worldToLocal(hit.point.clone()), vertex(a), vertex(b), vertex(c), new THREE.Vector3());
      if (!barycoord) return null;
      // Resolve the original pial face at the clicked position, including its retained-owner and clip checks.
      return this.resolve({...hit, object: pial, faceIndex: sourceFace, face: {...hit.face, a, b, c}, barycoord}, centre);
    }
    for (const {mesh,original,patch,sourceFaces} of this.headPatches) {
      if (hit.object !== patch || hit.faceIndex == null || !hit.face) continue;
      const f = sourceFaces[hit.faceIndex], t = original.array;
      return this.resolve({...hit,object:mesh,faceIndex:f,face:{...hit.face,a:t[3*f],b:t[3*f+1],c:t[3*f+2]}},centre);
    }
    const mesh = hit.object as THREE.Mesh, cells = mesh.userData.sourceCells as Int32Array | undefined;
    if (!cells || !hit.face) return null;
    if((mesh.userData.sourceEstimateFaces as Set<number>|undefined)?.has(hit.faceIndex??-1))return null;
    if (mesh.name === 'source-cavity-wall') return this.resolveCavity(hit, mesh, hit.face, centre);
    const faceCells = mesh.userData.faceCells as Int32Array | undefined;
    if (faceCells) {
      let cell = faceCells[hit.faceIndex ?? -1];
      // A cut wall: the bone cell just behind the hit point.
      const inward = mesh.geometry.getAttribute('boneInward') as THREE.BufferAttribute | undefined;
      if (inward && hit.face && hit.barycoord && this.owner) {
        const local = mesh.worldToLocal(hit.point.clone()), d = THREE.Triangle.getInterpolatedAttribute(inward, hit.face.a, hit.face.b, hit.face.c, hit.barycoord, new THREE.Vector3());
        const [nx, ny, nz] = this.shape;
        for (const reach of [.6, 1.1, 1.7]) {
          const [x, y, z] = [local.x + reach * d.x, local.y + reach * d.y, local.z].map(Math.round);
          const at = x >= 0 && y >= 0 && z >= 0 && x < nx && y < ny && z < nz ? (x * ny + y) * nz + z : -1;
          if (at >= 0 && this.boneRegions.has(this.owner[at]) && !this.removedSourceCells.has(at)) { cell = at; break; }
        }
      }
      if (cell === undefined || cell < 0 || this.removedSourceCells.has(cell) || outsideVault(mesh, hit)) return null;
      const region = this.owner?.[cell];
      return {cell, point: centre(cell), layer: (region ? this.regionName.get(region) : undefined) ?? mesh.userData.compartment};
    }
    const position = mesh.geometry.getAttribute('position');
    const local = mesh.worldToLocal(hit.point.clone());
    const clip = mesh.userData.removalClip as CavityClip | undefined;
    if (clip?.field && clip.gated(mesh.material as THREE.Material)) {
      const source = mesh.geometry.getAttribute('sourceBoneVoxel') ?? mesh.geometry.getAttribute('sourcePialVoxel');
      let coordinate = local;
      if (source) {
        const {a, b, c} = hit.face;
        const at = (i: number) => new THREE.Vector3().fromBufferAttribute(position, i);
        const weights = hit.barycoord ?? THREE.Triangle.getBarycoord(local, at(a), at(b), at(c), new THREE.Vector3());
        if (!weights) return null;
        coordinate = THREE.Triangle.getInterpolatedAttribute(source, a, b, c, weights, new THREE.Vector3());
      }
      const normal = mesh.userData.cavityProbe && hit.face && hit.barycoord ? THREE.Triangle.getInterpolatedAttribute(mesh.geometry.getAttribute('normal') as THREE.BufferAttribute,
        hit.face.a, hit.face.b, hit.face.c, hit.barycoord, new THREE.Vector3()).normalize().toArray() : undefined;
      if (clip.removed(coordinate.toArray(), normal, mesh.userData.cavityLevelScale ?? 1)) return null;
    }
    // Picking rays meet the undisplaced mesh: its rest and displayed positions coincide.
    const vacancy = mesh.userData.vacancyClip as VacancyClip | undefined;
    if (vacancy?.field && mesh.userData.vacancyDiscard !== false && hit.face && vacancy.removed(local.toArray(), vacancyProbe(local, mesh.geometry, hit.face, hit.barycoord))) return null;
    if (vacancy && mesh.userData.underPia && vacancy.hiddenUnderPia(local.toArray())) return null;
    let best = -1, distance = Infinity;
    for (const v of [hit.face.a, hit.face.b, hit.face.c]) {
      const d = local.distanceToSquared(new THREE.Vector3().fromBufferAttribute(position, v));
      if (cells[v] >= 0 && d < distance && !this.removedSourceCells.has(cells[v])) {
        distance = d; best = cells[v];
      }
    }
    if (best < 0) return null;
    const region = this.owner?.[best];
    return {cell: best, point: centre(best), layer: (region ? this.regionName.get(region) : undefined) ?? mesh.userData.compartment};
  }

  private resolveCavity(hit: THREE.Intersection, mesh: THREE.Mesh, {a, b, c}: THREE.Face, centre: (cell: number) => Point3) {
    if (!this.cavitySourceAt || !this.cavityWalls.some(piece => piece.mesh === mesh)) return null;
    const keep = mesh.geometry.getAttribute('cavityKeep') as THREE.BufferAttribute | undefined, bary = hit.barycoord;
    if (keep && bary && keep.getX(a) * bary.x + keep.getX(b) * bary.y + keep.getX(c) * bary.z < 0) return null;
    const position = mesh.geometry.getAttribute('position');
    const ownerNormals = mesh.userData.cavityOwnerNormals as THREE.BufferAttribute;
    const vertex = (i: number) => new THREE.Vector3().fromBufferAttribute(position, i);
    // The ray's barycentric weights are measured on the displayed triangle. Reuse them on
    // the same source vertices so ownership stays correct even under nonuniform displacement.
    const shifted = this.cavityPickShifts.get(mesh)?.grid || mesh.geometry.hasAttribute(CUT_WALL_MOTION);
    const weights = hit.barycoord ??
      (shifted ? null : THREE.Triangle.getBarycoord(mesh.worldToLocal(hit.point.clone()), vertex(a), vertex(b), vertex(c), new THREE.Vector3()));
    if (!weights) return null;
    const labelOwners=mesh.userData.labelOwners as {wall:Int32Array;wallFaces:number;skin?:Int32Array}|undefined;
    if(labelOwners&&hit.faceIndex!==undefined&&hit.faceIndex!==null){
      const face=hit.faceIndex,cell=face<labelOwners.wallFaces?labelOwners.wall[2*face]:labelOwners.skin?.[2*(face-labelOwners.wallFaces)];
      if(cell!==undefined){
        const layer=this.regionName.get(this.owner?.[cell]??0);
        return layer&&this.visibility(layer)?{cell,point:hit.point.toArray(),layer}:null;
      }
    }
    const point = THREE.Triangle.getInterpolatedAttribute(position, a, b, c, weights, new THREE.Vector3());
    const cut = mesh.geometry.hasAttribute(CUT_WALL_MOTION) ? this.fieldWall?.cut?.drawn : undefined;
    const support = cut?.display.support.nearest(point.toArray());
    const offset = new THREE.Vector3();
    if (cut && support && cut.transport.owns(support.owner)) {
      if (!cut.transport.sample(support, offset)) return null;
      if (this.removedSourceCells.has(support.owner)) return null;
      const layer = this.regionName.get(this.owner?.[support.owner] ?? 0);
      if (!layer || !this.visibility(layer)) return null;
      return {cell: support.owner, point: mesh.localToWorld(offset.add(new THREE.Vector3(...support.point))).toArray(), layer};
    }
    const outward = THREE.Triangle.getInterpolatedAttribute(ownerNormals, a, b, c, weights, new THREE.Vector3()).normalize();
    const destination = this.cavitySideCell(point, outward);
    const cell = this.cavitySourceAt(destination);
    if (cell < 0 || this.removedSourceCells.has(cell)) return null;
    const layer = this.regionName.get(this.owner?.[cell] ?? 0);
    if (!layer || !this.visibility(layer)) return null;
    return {cell, point: destination === cell ? centre(cell) : sourceCenter(destination, this.shape, this.affine), layer};
  }

  /** Nearest vessel centreline point to a RAS point (within reach), for wound markers. */
  nearestVesselPoint(p: Point3, reachMm = 4): Point3 | null {
    const v = this.asset.vessels;
    if (!v) return null;
    let best = reachMm * reachMm, out: Point3 | null = null;
    for (let i = 0; i < v.centrelineRadii.length; i++) {
      const d = (v.centrelinePoints[3 * i] - p[0]) ** 2 + (v.centrelinePoints[3 * i + 1] - p[1]) ** 2 + (v.centrelinePoints[3 * i + 2] - p[2]) ** 2;
      if (d < best) { best = d; out = [v.centrelinePoints[3 * i], v.centrelinePoints[3 * i + 1], v.centrelinePoints[3 * i + 2]]; }
    }
    return out;
  }

  summary(includeHiddenVesselCuts=false) {
    const triangles = this.pieces.reduce((sum, {mesh}) => sum + (mesh.visible ?
      Math.min(mesh.geometry.index?.count ?? 0, mesh.geometry.drawRange.count) / 3 : 0), 0);
    const {renderedPaths,sourcePaths,openCuts,sourceExteriorPaths}=this.lumenCoverage??{};
    const vacatedSourceEstimateComponents=[...this.vesselExteriors.values()].reduce((n,display)=>n+display.masked.length,0);
    return {asset: this.asset.assetName, loadMs: Math.round(this.asset.loadMs), buildMs: Math.round(this.timings.buildMs ?? 0),
      ...(this.asset.pialContactBound ? {sourcePialContact: this.pialMesh?.userData.sharedPialBoundary ? 'shared' : 'unknown'} : {}),
      bodies: Object.fromEntries([...this.bodies].map(([k, d]) => [k, {displaced: d.displaced, built: d.built}])),
      scalpIncisionSamples: this.scalpCut?.covered.reduce((count,covered)=>count+covered,0) ?? 0,
      visibleTriangles: triangles, cavityTriangles: this.cavityWalls.reduce((n, {mesh}) => n + (mesh.userData.removalField ? this.fieldWall?.gpu.stats.triangles ?? 0 : (mesh.geometry.index?.count ?? 0) / 3), 0),
      removedBoneCells: this.cutBoneCells.size,
      boneCutWallTriangles: this.boneWalls.reduce((n, {piece}) => n + (piece.mesh.geometry.index?.count ?? 0) / 3, 0),
      ...(this.lumenCoverage?{vesselLumenCoverage:{renderedPaths,sourcePaths,...(sourceExteriorPaths?{sourceExteriorPaths}:{}),
        ...(vacatedSourceEstimateComponents?{vacatedSourceEstimateComponents}:{}),
        ...(includeHiddenVesselCuts?{openCuts}:{})}}:{}),
      vesselsUnknownMm: Math.round(this.vesselSummary.unknownMm), timings: Object.fromEntries(Object.entries(this.timings).map(([k, v]) => [k, Math.round(v)]))};
  }

  dispose() {
    this.heat.set(null);
    this.vacancy.dispose();
    // Detach the wall before the general traversal. Its worker and
    // resident clip belong to the wall, even before its first mesh arrives.
    if (this.fieldWall) this.dropFieldWall();
    this.stopPialWorker();
    this.lumenBatches?.dispose();this.lumenBatches=undefined;
    const materials = new Set<THREE.Material>(this.lumenMaterials?.values());
    this.lumenMaterials=undefined;
    this.group.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (mesh.geometry) mesh.geometry.dispose();
      mesh.customDepthMaterial?.dispose();
      const m = mesh.material as THREE.Material | THREE.Material[] | undefined;
      if (Array.isArray(m)) m.forEach(x => materials.add(x)); else if (m) materials.add(m);
    });
    for (const material of materials) material.dispose();
    this.releaseRetiredMaterials();
    this.dropRetiringBand();
    if (this.materialBand) this.dropMaterialBand();
    this.foldWorker?.terminate();
    this.pialAppearance.dispose();
    this.cavity.dispose();
    this.boneClip.dispose();
    this.fixedBoneClip.dispose();
    this.group.removeFromParent();
  }
}
