import {HandOverlay} from './handOverlay';
import {episodeFieldTimingEnabled, measureEpisodeField, tracingPage, traceEpisodeUploads} from './episodeFieldTiming.ts';
import {episodeGeometryPending, type EpisodeDisplay} from '../surgical-episode.ts';
import {CachedSequentialWorker, CachedSurfaceWorker, surfaceCacheEnabled} from './surfaceWorkerCache';
import type {SurgicalView} from '../surgical-types';
import {cusaContactModel,SELECTIVE_CUSA_SCHEMA} from '../cusa-research';
import {effectsOutsideExposure,sourceCenter} from './exposureAnatomy';
import {fitOperativeShadow,type ShadowFit,type Vec3} from './operativeShadow';
import {generatedTissueFinish} from './generatedTissueFinish';
import {displayRemovalCells,maskCells,SCAN_SHADED_KINDS,scanTissueWindow} from './scanRemoval';
import {MicroscopeOpticsPass,openingFromCells} from './microscopeOptics';
import {OperativeExposureScene} from './operativeExposureScene';
import {materialBoundaryOf} from './materialBoundarySurface';
import {clipNativeSurface,materialBoundaryEnabled,OperativeSourceScene,releaseTextureBoxUpload,setTextureBoxUpload,type PreparedSceneVessels,type TextureBoxUpload,type SourceRole} from './operativeSourceScene';
import {SourceMotionPreparation} from './sourceMotionPreparation';
import {analyticShift,type BrainShiftGrid} from './brainShiftField';
import type {OperativeSourceAsset} from '../operative-source-surfaces';
import { ResultInspectionScene } from './ResultInspectionScene';
import {interactivePlanningGroup} from './interactivePlanningGeometry';
import {TransformControls} from "three/addons/controls/TransformControls.js";
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {cachedSurface,retainSurface} from './surfaceCache';
import type {SurfaceDiagnostics} from './surfacePolicy';
import {applyTubeVesselColor,applyWetVesselFinish,SurgicalFieldResources,SurgicalWetting} from "./surgicalFieldOptics";
import {InstrumentsInField,leftRows,releasedRows} from "./releasedInstruments";
import {prepareInstruments} from "./operativeInstrument";
import {Stays} from "./stays";
import {surgicalToolMesh,surgicalEffectGroup,surgicalToolGeometryKey,updateSurgicalToolMesh,updateSurgicalToolAnimation} from "./surgicalGeometry";
import {instrumentHit} from "./operativeInstrument";
import {surgicalFlowGroup,updateSurgicalFlowAnimation} from './surgicalFlowGeometry';
import {OperativeScenarioScene} from './operativeScenarioScene';
import type {SurgicalInteraction} from "../surgical-types";
import {InteractionSession, InteractionBudget, RefreshBudget, FenceWindow, nextTask, pollSoon} from './interactionBudget';
import {SliceFrameCache} from './sliceFrameCache';
import {GpuFrameTimer} from './gpuFrameTimer';
import {EngineFrameTrace,type DrawnSlot,type EngineChangeKind} from './engineFrameTrace';
import {renderAnatomyPng} from './anatomyExport';
import {GeometryByteCounter,geometryBufferBytes,renderTargetBytes} from './renderResourceEstimate';
import {SurfaceInteractionRenderer} from './surfaceInteractionRenderer';
import {NativeExteriorPass} from './nativeExterior';
import {VesselSlabContext} from './vesselSlabContext';
import {VesselDepthSeparation} from './vesselDepthSeparation';
import {LabelTextureUpdates} from './labelTextureUpdates';
import {MAX_ENGINE_REFERENCE_BYTES} from './engineImplicitSurface';
import type {EnginePartitionRequest,EngineSurfaceReference} from './engineImplicitSurface';
import {HOST_BRAIN_KINDS,HOST_HEAD_KINDS} from './hostSurfaceFairing';
import {holdsTissue,installCropSection,presentParkedTool} from './hostSceneDisplay';
import {fillsView} from '../sandbox.ts';
import {isLesionLayer,unassisted} from '../field-display.ts';
import {LABEL_ONLY_KINDS} from './scanTissue.ts';
import {SectionCap} from './sectionCap';
import {modeledAnatomy,modeledCandidates} from './modeledAnatomy';
import {maskCell} from './nativeMaskRows';
import {maskSurface} from './surface';
import {nativeProbeHits, SourcePickingBvh} from './sourcePickingBvh';
import {retainedHitVisible, retainedHitEvidence} from './retainedBrain';
import {prepareOperativeVessel} from './prepareSurface';
import type {PreparedDisplaySurface} from './displaySurfaceNormals';
import type {IncrementalSurfaceRequest} from './incrementalSurface';
import {scanFitPoints} from './scanCameraFit';
import {mprView,sourceSignalBounds} from './mprFraming';
import {applySourceContextMaterial} from './sourceContextMaterial';
import {isStructuralMrModality,mixedVesselLesion} from '../native-study-state';
import {isCtAngiography,usesAcquiredCtBone} from './volumeTransfer';
import {installNativeContextLighting,setNativeContextLighting} from './nativeContextLighting';
import {advectScoreWallLighting,displaySurfaceNormals,scoreWallLighting} from './displaySurfaceNormals';
import {applyCtaVesselFinish,ctaDisplayKind,applyVesselDepthMaterial,setVesselDepthAppearance,createVesselInspectionFocus,setVesselInspectionFocus,
  vesselInspectionContains,vesselWallFinish,type VesselInspectionFocus} from './anatomySurfaceMaterial';
import {microscopeFov} from './microscope';
import {cutLampUniform} from './sourceCutFace';
import type {CutLine} from './cutInspection';
import {applyOperativeSurface,ARACHNOID_OPACITY,neutralLesionAppearance,SourcePalette} from './operativeMaterial';
/** The wet coat follows cavity floors of up to this many displayed triangles (a large debulking cavity). */
/** Floor triangles the wet coat copies at most: a removal-field wall (sub-sample lattice) of a stage-4 cavity has
 * about 90 000; a whole-cell wall about 20 000. */
const WET_COAT_TRIANGLES=150000;
import {surfaceKind} from './surfacePolicy';
import {packAnatomyLabels,materializeLayerMask,MAX_ANATOMY_LAYERS} from './labelPacking';
import {checkedPublicGoal,PUBLIC_GOAL_COLOR} from './publicGoal';
import type {ViewerPublicGoal} from './publicGoal';
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { clippingForBounds, layerAppearance, usesPatientCutaway, validCameraState } from './workspaceSettings';
import type { ViewerCameraState, ViewerCutaway, ViewerWorkspaceSettings } from './workspaceSettings';
import { checkedFusionTransform } from './registeredFusion';
import type { ViewerRegisteredFusion } from './registeredFusion';
import {
  PLANE_AXES,
  inverseAffine,
  rasAffine,
  transformPoint,
  sampleTrilinear,
  volumeBounds,
} from "./coordinates";
import type { Affine, Bounds3, Point3, SlicePlane } from "./coordinates";
import type {
  ViewerReplay,
  ViewerPassiveReplay,
  ViewerRehearsalState,
  ViewerPriorLayer,
  ViewerRoute,
  ViewerStructuralProposal,
  ViewerVolume,
  ViewerVesselTrace,
  ViewerInspectionTool,
} from "./contracts";
import { InstrumentDisplayState } from "./inspectionTool";
import {tractColor,tractPreview} from './tractDisplay';
import type { InspectionToolDisplay, InstrumentCapsuleDisplay } from "./inspectionTool";
import { checkedPassiveRecordedTools, checkedRecordedEpisodeBounds, recordedToolDisplay } from "./recordedTool";
import type { RecordedEpisodeBounds, RecordedToolDisplay } from "./recordedTool";
import { instrumentCapsuleMeshes, inspectionToolMeshes } from "./inspectionToolGeometry";
import { fragmentShader, vertexShader } from "./shaders";
import { validateDiagnosticLayer } from "./diagnosticLayer";
import type { CheckedDiagnosticLayer, LoadedDiagnosticLayer } from "./diagnosticLayer";
import { physicalBounds, placeInSourceFrame } from "./sceneGeometry";
import { surfaceCameraDistance } from './surfaceCameraFit';
import {holdAcceptedMotion,acceptedRayGeometry,acceptedRayRanges,AcceptedResidualAtlas,acceptedRestPosition,AcceptedSurfaceMotion,acceptedVesselSurfaceMotion,applyAcceptedSurfaceMotion,sameAcceptedMotion} from './acceptedSurfaceMotion';
import {nativeFirstSurface,useReference} from './referencePaths';
import {deformOperativeVessel} from './operativeVesselSurface';
import {installCorticalSignal,type CorticalSignal} from './cranialDepth';
import { ScanVolumeRenderer } from './ScanVolumeRenderer';
import { intensityWindow, type VolumeRenderingSettings } from './volumeTransfer';
import { paneViewport } from "./layout";
import {OrientationGuide} from './orientationGuide';
import {
  PRIOR_COLORS,
  priorSamplingTolerance,
  validatePriorLayer,
} from "./priorLayer";
import { residualMask, validateReplay } from "./replay";
import {checkedRehearsalState, REHEARSAL_COLORS} from "./rehearsal";
import {
  STRUCTURAL_PROPOSAL_COLOR,
  validateStructuralProposal,
} from "./structuralProposal";
import {
  COMPARISON_COLORS,
  FAILURE_COLOR,
  routeAppearance,
} from "./routeAppearance";

type Panes = { anatomy: HTMLElement; orientationGuide: HTMLElement } & Record<SlicePlane, HTMLElement>;
type SurfacePair={mesh:THREE.Mesh;source:THREE.BufferGeometry;smooth:THREE.BufferGeometry;smoothingPrepared?:boolean;level?:boolean};
type SurfaceBuffers=Omit<PreparedDisplaySurface,'indices'>&{indices?:Uint32Array};
type InstalledSourceMotion={scene:OperativeSourceScene;ordinary:boolean;vessels:PreparedSceneVessels;shift?:{grid:BrainShiftGrid|null}};
type RequestedSourceMotion={scene:OperativeSourceScene;view:SurgicalView;next:ViewerVolume;interaction:SurgicalInteraction;
  ordinary:boolean;requestedAt:number;sourceGeneration:number};
type ModelStage={generation:number;next:ViewerVolume;interaction:SurgicalInteraction|null;sourceMotion?:InstalledSourceMotion;
  prepared:Map<string,SurfacePair|null>;jobs:Array<{layer:ViewerVolume['compartments'][number];indices?:Uint32Array;values?:Uint8Array}>;
  sourceAsset?:OperativeSourceAsset|null;sourceScene?:OperativeSourceScene|null;sourceOnly?:boolean;omitted?:Set<string>;
  pack:boolean;packed?:{data:Uint8Array;codes:Array<[number,number]>};patch?:{indices:Uint32Array;values:Uint8Array};
  waiting?:ViewerVolume['compartments'][number]|'pack';ready?:boolean;changedLayers:number;changedIndices:number;initialMapping:boolean;smoothing:boolean;requestedAt:number};
const workerPartitions=new WeakMap<Worker,EngineSurfaceReference>();
const SLICE_PLANES: SlicePlane[] = ["axial", "coronal", "sagittal"];
const RETIRED_SURFACE_BUDGET_BYTES=256*1024*1024;
/** Continuous frames continue this long after the last held input or accepted engine state (ms). */
export const CONTINUOUS_IDLE_MS=750;
/** Start-to-start time of frames that repeat an unchanged live native field (at least 30 a second). */
export const NATIVE_REST_FRAME_MS=28;
/** Main-thread time per admission-slice task before the rest waits for the next presented frame. */
export const ADMISSION_SLICE_MS=4;
const CONTEXT_SURFACES = new Set(['brain', 'head-envelope', 'outer-head-tissue', 'bone', 'skull']);

function matrix(affine: Affine): THREE.Matrix4 {
  return new THREE.Matrix4().set(
    ...(affine.flat() as [
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
    ]),
  );
}
function disposeObject(object: THREE.Object3D): void {
  object.traverse((child) => {
    if (child instanceof THREE.Mesh || child instanceof THREE.Line || child instanceof THREE.Points) {
      // Derived replay meshes retain both source and smoothed display buffers.
      // Dispose the inactive geometry too when a frame is replaced.
      const replayGeometry = child.userData.replayGeometry as {source:THREE.BufferGeometry;smooth:THREE.BufferGeometry}|undefined;
      for (const geometry of new Set([child.geometry, replayGeometry?.source, replayGeometry?.smooth]))
        geometry?.dispose();
      const materials = Array.isArray(child.material)
        ? child.material
        : [child.material];
      materials.forEach((material) => material.dispose());
      if(child instanceof THREE.InstancedMesh)child.dispose();
    }
  });
}

function extraCutawayPlanes({clipBox:box,obliqueClip:oblique}:ViewerCutaway):THREE.Plane[] {
  const planes:THREE.Plane[]=[];
  if(box?.enabled && [...box.min,...box.max].every(Number.isFinite))for(let i=0;i<3;i++){
    const n=new THREE.Vector3().setComponent(i,1);
    planes.push(new THREE.Plane(n,-box.min[i]),new THREE.Plane(n.clone().negate(),box.max[i]));
  }
  if(oblique?.enabled && [...oblique.normal,oblique.offset].every(Number.isFinite) && Math.hypot(...oblique.normal)>1e-5){
    planes.push(new THREE.Plane(new THREE.Vector3(...oblique.normal),oblique.offset).normalize());
  }
  return planes;
}
function dataTexture(
  data: Float32Array | Uint8Array,
  shape: [number, number, number],
): THREE.Data3DTexture {
  const texture = new THREE.Data3DTexture(data, shape[2], shape[1], shape[0]);
  texture.format = THREE.RedFormat;
  texture.type =
    data instanceof Float32Array ? THREE.FloatType : THREE.UnsignedByteType;
  texture.minFilter = THREE.NearestFilter;
  texture.magFilter = THREE.NearestFilter;
  texture.unpackAlignment = 1;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  return texture;
}

function anatomyLabelTexture(data:Uint8Array,shape:[number,number,number]):THREE.Data3DTexture {
  const channels=data.length/(shape[0]*shape[1]*shape[2]);
  if(channels!==1&&channels!==2&&channels!==4)throw Error('Invalid anatomy label texture size');
  const texture=dataTexture(data,shape);
  texture.format=channels===1?THREE.RedFormat:channels===2?THREE.RGFormat:THREE.RGBAFormat;
  return texture;
}

/** One GPU context shares the source textures across the 3-D scene and all MPRs. */
const sourceSignalSamples=new WeakMap<Float32Array,string>();
/** Bounded fingerprint of immutable source samples; not a replacement for the source SHA. */
function sourceSignalFingerprint(data:Float32Array):string {
  const cached=sourceSignalSamples.get(data);if(cached)return cached;
  const bits=new Uint32Array(data.buffer,data.byteOffset,data.length),count=Math.min(4096,data.length);
  let hash=2166136261;for(let i=0;i<count;i++){const index=count>1?Math.floor(i*(data.length-1)/(count-1)):0;hash=Math.imul(hash^bits[index],16777619)>>>0;}
  const value=`sampled-f32:${data.length}:${hash.toString(16).padStart(8,'0')}`;sourceSignalSamples.set(data,value);return value;
}

/** The source-surface worker. In a frozen-state studio its results persist across renderer reloads
 * (surfaceWorkerCache.ts); everywhere else it is the plain worker. */
function modeledSurfaceWorker(): Worker {
  let scriptUrl = '';
  const Worker = class extends globalThis.Worker { constructor(url: string | URL, options?: WorkerOptions) { super(url, options); scriptUrl = String(url); } };
  const worker = new Worker(new URL('./incrementalSurface.worker.ts', import.meta.url), {type: 'module'});
  return surfaceCacheEnabled(scriptUrl) ? new CachedSequentialWorker(worker, scriptUrl) as unknown as globalThis.Worker : worker;
}
function sourceSurfaceWorker(): Worker {
  let scriptUrl = '';
  // The local subclass only records the bundled script URL; the `new Worker(new URL(...))` form is what
  // the bundler recognises.
  const Worker = class extends globalThis.Worker { constructor(url: string | URL, options?: WorkerOptions) { super(url, options); scriptUrl = String(url); } };
  const worker = new Worker(new URL("./surface.worker.ts", import.meta.url), {type: "module"});
  return surfaceCacheEnabled(scriptUrl) ? new CachedSurfaceWorker(worker, scriptUrl) as unknown as globalThis.Worker : worker;
}

type PageScheduler={postTask(task:()=>void,options:{priority:string}):Promise<void>};
/** The page's scheduler while an input event waits for the running task to end, otherwise nothing. */
function schedulerForWaitingInput():PageScheduler|undefined{
  const scheduler=(globalThis as {scheduler?:PageScheduler}).scheduler;
  const input=typeof navigator==='undefined'?undefined:(navigator as {scheduling?:{isInputPending?():boolean}}).scheduling;
  return input?.isInputPending?.()?scheduler:undefined;
}

/** True when two interactions differ only in what the editing ghost reads (requested pose, path, mode,
 * parameters, callbacks): the accepted display installed for `previous` is then exactly the one for `next`. */
export function interactionOnlyChange(previous:SurgicalInteraction|null,next:SurgicalInteraction|null){
  if(!previous||!next||!next.view||previous.view!==next.view||(previous.preview??null)!==(next.preview??null))return false;
  const same=(a:unknown,b:unknown)=>a===b||JSON.stringify(a??null)===JSON.stringify(b??null);
  return previous.outcome===next.outcome&&previous.planningOverlay===next.planningOverlay&&previous.flowDisplay===next.flowDisplay&&
    same(previous.effectiveActivation,next.effectiveActivation)&&!!previous.readOnly===!!next.readOnly&&
    !!previous.insertedInstrumentsOnly===!!next.insertedInstrumentsOnly&&previous.selectedSlot===next.selectedSlot&&
    same(previous.practiceHud,next.practiceHud)&&same(previous.recordedFrame,next.recordedFrame)&&same(previous.playbackDisplay,next.playbackDisplay)&&
    previous.materialSection?.identity.stateId===next.materialSection?.identity.stateId&&
    previous.materialSection?.identity.caseHash===next.materialSection?.identity.caseHash;
}
type PosePacket={loopId:string;quantum:number;stateId:string;caseHash?:string;sceneId?:string;persistentEpisode?:true;
  pollEpisodeFence?:boolean;slotGeometryPending?:readonly string[];geometryRevision?:number;
  slots:Record<string,{instrument?:string;position:number[];quaternion:number[];active?:boolean;reactionN?:number;inserted?:boolean;jawOpeningMm?:number;driven?:boolean}>;
  left?:SurgicalView['leftInstruments']};
export class VolumeRenderer {
  readonly bounds: Bounds3;
  private readonly sourceClipBounds: Bounds3;
  private readonly patientClipBounds?: Bounds3;
  private readonly sliceSupportBounds: Bounds3;
  private sliceFramingSignature = '';
  readonly defaultWindow: [number, number];
  readonly affine: Affine;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly environmentTarget:THREE.WebGLRenderTarget;
  private readonly scanVolume: ScanVolumeRenderer;
  private readonly surfaceInteraction=new SurfaceInteractionRenderer();
  private readonly microscopeOptics=new MicroscopeOpticsPass();
  private readonly nativeExterior=new NativeExteriorPass(this.microscopeOptics.ranges,this.microscopeOptics.cover);
  private readonly labelTextureUpdates=new LabelTextureUpdates();
  private readonly picking=new SourcePickingBvh({maxInputBytes:128*1024*1024,onEvent:detail=>{
    this.canvas?.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail}));
    if(detail.kind==='source-bvh-ready'||detail.kind==='source-bvh-error')this.requestRender(false);
  }});
  private volumeModality = 'MRI';
  private interacting = false;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(34, 1, 0.1, 5000);
  private readonly orientationGuide:OrientationGuide;
  private readonly controls: OrbitControls;
  private readonly slices = new Map<
    SlicePlane,
    {
      scene: THREE.Scene;
      material: THREE.ShaderMaterial;
      camera: THREE.OrthographicCamera;
    }
  >();
  private readonly anatomy = new THREE.Group();
  private readonly tools = new THREE.Group();
  private readonly inspectionTools = new THREE.Group();
  private readonly recordedTools = new THREE.Group();
  private recordedDisplay: RecordedToolDisplay | null = null;
  private passiveDisplays: RecordedToolDisplay[] = [];
  private passiveActive = false;
  private rehearsalActive = false;
  private rehearsalDisplays: RecordedToolDisplay[] = [];
  private replayBounds: RecordedEpisodeBounds | null = null;
  private fittedReplayId: string | null = null;
  private readonly instrumentDisplay = new InstrumentDisplayState();
  private readonly replayGroup = new THREE.Group();
  private replayWorker: Worker | null = null;
  private replayGeneration = 0;
  private pendingReplayGroup: THREE.Group | null = null;
  private replayActive = false;
  private removedTexture: THREE.Data3DTexture;
  private proposalTexture: THREE.Data3DTexture;
  private diagnosticStateTexture: THREE.Data3DTexture;
  private diagnosticCoverageTexture: THREE.Data3DTexture;
  private priorTexture: THREE.Data3DTexture;
  private priorCoverageTexture: THREE.Data3DTexture;
  private readonly surfaces = new Map<string, THREE.Mesh>();
  private vesselSlabContext?:VesselSlabContext;
  private readonly vesselDepthSeparation = new VesselDepthSeparation();
  private overlapLesion?:string;
  private readonly tractObjects = new Map<string, THREE.LineSegments<THREE.BufferGeometry,THREE.LineBasicMaterial>>();
  private selectedStructure:string|null=null;
  private vesselTrace?:THREE.Line<THREE.BufferGeometry,THREE.LineBasicMaterial>;
  private vesselInspectionFocus?:VesselInspectionFocus;
  private readonly surfaceGeometry = new Map<string, { source: THREE.BufferGeometry; smooth: THREE.BufferGeometry; smoothingPrepared?:boolean; level?:boolean }>();
  private surfaceSmoothing = true;
  private patientBounds?:Bounds3;
  private scanFramingPoints:Float32Array=new Float32Array();
  private readonly corticalSignals=new Map<string,CorticalSignal>();
  private readonly mriTexture: THREE.Data3DTexture;
  private fusionTexture: THREE.Data3DTexture;
  private labelTexture: THREE.Data3DTexture;
  private readonly sourcePlane: THREE.Mesh<
    THREE.BufferGeometry,
    THREE.ShaderMaterial
  >;
  private readonly publicGoalObject = new THREE.Group();
  private readonly cursorObject: THREE.LineSegments;
  private readonly observer: ResizeObserver;
  private readonly worker: Worker;
  private sourceSurfaceGeneration=0;
  private sourceRemaining=0;
  private sourceFailed=false;
  private sourceWorkerActive=true;
  private readonly preparedSourceLayers=new Set<string>();
  private labelCodes:Array<[number,number]>=[];
  private modelWorker:Worker|null=null;
  private modelGeneration=0;
  private modelIdentityCounter=0;
  private readonly modelIdentities=new WeakMap<object,string>();
  private modelWorkerStates=new Map<string,string>();
  private modelStage:ModelStage|null=null;
  private requestedSourceMotion?:RequestedSourceMotion;
  private sourceMotionPool?:{scene:OperativeSourceScene;owner:Uint16Array|undefined;regions:string;preparation:SourceMotionPreparation};
  private failedModelState:{next:ViewerVolume;target:SurgicalInteraction['view']}|null=null;
  private rendering=false;
  private publishedSurgicalView:SurgicalInteraction['view']=null;
  private publishedSurgicalInteraction:SurgicalInteraction|null=null;
  private pendingSurgicalPublication:SurgicalInteraction|null=null;
  private lastSubmittedSurgicalView:SurgicalInteraction['view']|null=null;
  private initialSurgicalInteraction:SurgicalInteraction|null=null;
  private readonly retiredSurfaces:Array<{layer:Pick<ViewerVolume['compartments'][number],'name'|'kind'|'mask'>;pair:SurfacePair;bytes:number;partitionId?:string}>=[];
  private disposed = false;
  private frame = 0;
  private width = 0;
  private height = 0;
  private cursor: Point3;
  private visible: Record<string, boolean> = {};
  private opacity = 0.4;
  private workspaceSettings: ViewerWorkspaceSettings = {};
  private resultInspection:ResultInspectionScene|null=null;
  private operativeLight: THREE.DirectionalLight | null = null;
  private appearanceSignature: string | null = null;
  private visibilitySignature: string | null = null;
  private extraClipPlanes: THREE.Plane[] = [];
  private clipPlane: THREE.Plane | null = null;
  private cameraRestored = false;
  private activePlane: SlicePlane = "axial";
  private routeSignature = "";
  private selectedRouteIndex=-1;
  private mode: "anatomy" | "instruments" = "anatomy";
  private pendingFit: "anatomy" | "instruments" | null = null;
  private readonly pickRay = new THREE.Raycaster();
  private sliceRevision=0;
  private sceneRevision=0;
  private readonly sliceCaches=new Map<SlicePlane,SliceFrameCache>();
  private paneBounds: {root:DOMRect;panes:Map<HTMLElement,DOMRect>} | null=null;
  private gpuSync:WebGLSync|null=null;
  private checkNativeFence?:()=>void;
  private gpuPoll=0;
  private refineTimer:ReturnType<typeof setTimeout>|undefined;
  private needsFrame=false;
  private renderSerial=0;
  private gpuTimer:GpuFrameTimer|null=null;
  private anatomyExport:AbortController|null=null;
  private graphicsLost=false;
  private textureBoxUpload!:TextureBoxUpload;
  private graphicsRecovery:WEBGL_lose_context|null=null;
  private readonly budget=new InteractionBudget();
  private readonly motionBudget=new RefreshBudget();
  private readonly motionSerials=new Set<number>();
  private readonly restFence=new FenceWindow();
  private readonly interaction=new InteractionSession(active=>{
    this.interacting=active;
    if(active)this.refinementStarted=0;
    this.requestRender(false);
  });
  private readonly onLayout=()=>{this.paneBounds=null;this.requestRender();};
  /** Frozen-state studio only (visual bisection): list the drawn objects, or hide those whose name matches
   * `pattern` (null shows them again). No effect on the state or any engine data. */
  debugObjects(){const names:Record<string,number>={};this.scene.traverseVisible(o=>{if((o as THREE.Mesh).isMesh||(o as THREE.Line).isLine)names[o.name||'(unnamed)']=(names[o.name||'(unnamed)']??0)+1;});return names;}
  private debugHidden:THREE.Object3D[]=[];
  debugHide(pattern:string|null){
    // Layers, not visibility: the operative display rewrites `visible` every frame.
    for(const o of this.debugHidden)o.layers.enable(0);this.debugHidden=[];
    if(pattern){const test=new RegExp(pattern);this.scene.traverse(o=>{if(test.test(o.name)){o.layers.disable(0);this.debugHidden.push(o);}});}
    this.requestRender();return this.debugHidden.map(o=>o.name);
  }
  private readonly onScroll=(event:Event)=>{
    if(event.target===document||event.target===window||(event.target instanceof HTMLElement&&event.target.contains(this.container)))this.onLayout();
  };
  private readonly onBlur=()=>this.interaction.finish();
  private readonly onControlsChange = () => {this.updateOperativeLight();this.requestRender(false);};
  /** Continuous rendering (docs: viewer README, "Render loop"): while a manipulation control is held, and for
   * CONTINUOUS_IDLE_MS after the last held input or accepted engine state, a frame is drawn every display refresh
   * (requestAnimationFrame; one frame in flight), so the frame rate is the renderer's, not the rate states arrive.
   * Otherwise frames are drawn on demand as before. Frames add no motion of their own: between accepted poses the
   * instrument holds its last accepted pose. */
  private continuousHeld=false;
  private continuousUntil=0;
  private readonly onLiveActivity=(event:Event)=>this.setLiveActivity(!!(event as CustomEvent<{held?:boolean}>).detail?.held);
  setLiveActivity(held:boolean){
    this.continuousHeld=held;this.extendContinuous();
  }
  private extendContinuous(){
    this.continuousUntil=performance.now()+CONTINUOUS_IDLE_MS;
    if(!this.frame&&!this.rendering&&!this.gpuSync&&!this.disposed&&!this.graphicsLost&&!this.anatomyExport&&typeof requestAnimationFrame==='function')
      this.frame=requestAnimationFrame(()=>{this.frame=0;this.controls.update();this.render('raf');});
  }
  private continuousActive(){return this.continuousHeld||performance.now()<this.continuousUntil;}
  /** POSE stream adapter (contracts STATE-STREAM.md R1): an accepted quantum's instrument poses, delivered outside
   * React, are drawn on the next refresh over the installed (possibly older) tissue state of the same scene, and
   * kept over older full states until a full state of that id arrives or the loop ends. */
  private posePacket:{forces?:PosePacket['slots'];loopId:string;quantum:number;stateId:string;slots:SurgicalView['slots'];left?:SurgicalView['leftInstruments'];
    persistentEpisode?:true;pollEpisodeFence?:boolean;admittedAt:number}|null=null;
  private readonly onAcceptedPose=(event:Event)=>this.acceptPosePacket((event as CustomEvent).detail);
  private readonly onLiveEnd=()=>{this.posePacket=null;this.episodeGeometryDemand=null;this.pendingCorticalState=null;this.heldPoses=[];this.settledEpisode=null;};
  // A4 presentation rule (README "Pose and geometry of one tick"): a native POSE declares the newest field revision of its tick; it is installed
  // only over drawn geometry of a FIELD at least that revision. Until then pose and geometry both stay at the older tick (a counted hold).
  private heldPoses:Array<PosePacket&{receivedAt:number}>=[];
  private settledEpisode:{episodeId:string;revision:number}|null=null;
  private poseHoldsReleased:{at:number;quantum:number;geometryRevision:number;heldMs:number}[]=[];
  /** The FIELD revision whose geometry is completely drawn for `episodeId` (the installed view's when nothing of it is pending; else the last such). */
  private settledEpisodeRevision(episodeId:string):number|null{
    const display=this.surgicalInteraction?.view?.episodeDisplay;
    if(display?.episodeId===episodeId&&!this.surgicalInteraction?.preview){
      const wall=this.sourceScene?.episodeWallStatus;
      const drawn=!(wall&&wall.episodeId===episodeId&&(wall.pending||wall.fieldRevision>display.revision))&&!this.sourceScene?.episodePialPending&&
        !this.deferredPending&&!this.modelStage&&!this.requestedSourceMotion;
      if(drawn&&(this.settledEpisode?.episodeId!==episodeId||this.settledEpisode.revision<display.revision)){
        this.settledEpisode={episodeId,revision:display.revision};
        // A14's eligibility clock. This is the first fully installed
        // revision. A decoded successor waiting for its worker cannot
        // change what an already started frame was obliged to draw.
        if(this.surgicalInteraction?.view?.nativeWorldV1&&episodeFieldTimingEnabled())
          measureEpisodeField('native-content-ready',performance.now(),{...this.settledEpisode,
            serial:this.renderSerial,gpuBusy:!!this.gpuSync,rendering:this.rendering,queuedRaf:!!this.frame});
      }
    }
    return this.settledEpisode?.episodeId===episodeId?this.settledEpisode.revision:null;
  }
  /** Install the newest held POSE whose geometry is now drawn (at the start of a frame, so that frame draws both). */
  private releaseHeldPoses(){
    const first=this.heldPoses?.[0];
    if(!first)return;
    const settled=this.settledEpisodeRevision(first.loopId);
    if(settled===null)return;
    const ready=this.heldPoses.filter(p=>(p.geometryRevision??0)<=settled);
    if(!ready.length)return;
    const at=performance.now(),newest=ready.at(-1)!;
    for(const p of ready)this.poseHoldsReleased.push({at,quantum:p.quantum,geometryRevision:p.geometryRevision??0,heldMs:at-p.receivedAt});
    this.heldPoses=this.heldPoses.filter(p=>p.quantum>newest.quantum);
    this.installPosePacket(newest);
  }
  // A live state's material band goes to the band worker on receipt; its result waits for the state's install.
  private episodeGeometryDemand:EpisodeDisplay|null=null;
  private pendingCorticalState:{next:ViewerVolume;interaction:SurgicalInteraction;sourceOnly:boolean}|null=null;
  private readonly onEpisodeGeometryDemand=(event:Event)=>{
    const {display,sceneId,view,queued,ordered}=(event as CustomEvent<{display:EpisodeDisplay;sceneId:string;view:SurgicalView;queued?:boolean;ordered?:boolean}>).detail;
    if(this.surgicalInteraction?.view?.scene.sceneId!==sceneId)return;
    this.episodeGeometryDemand=display;
    this.checkNativeFence?.();
    if((!queued||ordered)&&display?.corticalRevision===undefined)this.sourceScene?.prefetchMaterialBand(view,ordered);
    this.checkNativeFence?.();
  };
  private restoreEpisodeUploads?:()=>void;
  private readonly onAcceptedField=(event:Event)=>{
    const {view,queuedUnit}=(event as CustomEvent<{view?:SurgicalView;queuedUnit?:boolean}>).detail??{};
    if(!view)return;
    if(view.episodeDisplay&&episodeFieldTimingEnabled()&&!this.restoreEpisodeUploads)
      this.restoreEpisodeUploads=traceEpisodeUploads(this.renderer.getContext(),()=>{
        const display=this.surgicalInteraction?.view?.episodeDisplay;
        return {episodeId:display?.episodeId,revision:display?.revision};
      });
    if(!view.episodeDisplay||queuedUnit)this.sourceScene?.prefetchMaterialBand(view,queuedUnit);
  };
  /** Hidden A/B check of the material band build (verify-live-practice --band-ab): rebuild the held band. */
  private readonly onRebuildBand=()=>{if(this.sourceScene?.rebuildMaterialBand())this.requestRender();};
  acceptPosePacket(packet:PosePacket|null|undefined){
    if(packet?.persistentEpisode&&packet.slots&&this.heldPoses){
      if(this.heldPoses.length&&this.heldPoses[0].loopId!==packet.loopId)this.heldPoses=[];
      const geometry=packet.geometryRevision??0;
      if(this.heldPoses.length||geometry>0&&(this.settledEpisodeRevision(packet.loopId)??-1)<geometry){
        // Held with its tick until the FIELD covering `geometry` is drawn; a newer POSE of the same loop is held behind it.
        if(!this.heldPoses.length||packet.quantum>this.heldPoses.at(-1)!.quantum)this.heldPoses.push({...packet,receivedAt:performance.now()});
        if(this.heldPoses.length>256)this.heldPoses.splice(0,this.heldPoses.length-256);
        return;
      }
    }
    this.installPosePacket(packet);
  }
  private installPosePacket(packet:PosePacket|null|undefined){
    const interaction=this.surgicalInteraction,installed=interaction?.view;
    if(!packet?.slots||!installed||!interaction?.practiceHud||interaction.preview||installed.stateId===packet.stateId)return;
    if(packet.caseHash&&packet.caseHash!==this.volume?.caseHash||packet.sceneId&&packet.sceneId!==installed.scene?.sceneId)return;
    const last=this.posePacket;
    if(last&&last.loopId===packet.loopId&&packet.quantum<=last.quantum)return;
    const slots:SurgicalView['slots']={...installed.slots};
    const pending=new Set(packet.slotGeometryPending);
    for(const [name,pose] of Object.entries(packet.slots)){
      const base=installed.slots[name];
      if(!base)return;
      const exchange=pose.instrument&&pose.instrument!==base.instrument;
      if(exchange&&!packet.persistentEpisode)return;
      if(exchange)pending.add(name);
      if(installed.episodeDisplay?.slotGeometryPending?.includes(name))pending.add(name);
      const toolState=exchange?{instrument:pose.instrument!,grip:[],parameters:{}}:base;
      slots[name]={...toolState,position:[...pose.position] as Point3,quaternion:[...pose.quaternion] as [number,number,number,number],
        active:pose.active??base.active,inserted:pose.inserted??base.inserted,jawOpeningMm:pose.jawOpeningMm,driven:pose.driven};
    }
    this.posePacket={forces:packet.slots,loopId:packet.loopId,quantum:packet.quantum,stateId:packet.stateId,slots,left:packet.left,persistentEpisode:packet.persistentEpisode,pollEpisodeFence:packet.pollEpisodeFence,admittedAt:performance.now()};
    this.showAcceptedPoses({...interaction,view:{...installed,stateId:packet.stateId,slots}},false,packet.persistentEpisode,pending);
    this.showLeftInstruments(installed,packet.left);
    const pose=this.posePacket;
    pose.admittedAt=performance.now();
    // A pose is a change of the scene: without a new scene revision the microscope could reuse its previous picture.
    if(installed.nativeWorldV1){this.requestSurgicalRender(installed,true);this.drawInstalled(()=>this.posePacket===pose);}
  }
  private refinementStarted=0;
  private readonly onControlsStart = () => { if (this.flight) { cancelAnimationFrame(this.flight.frame); this.flight = undefined; this.showInstruments(); } this.interaction.start(); };
  private readonly onControlsEnd = () => {
    this.interaction.end();
    this.refinementStarted=performance.now();
    this.requestRender(false);
    this.cameraRestored = true;
    this.onCameraChange?.(this.getCameraState());
  };
  private readonly onContextLost = (event: Event) => {
    event.preventDefault();
    this.anatomyExport?.abort(new Error('The graphics context was lost during the 3D export.'));
    this.graphicsLost=true;cancelAnimationFrame(this.frame);this.frame=0;cancelAnimationFrame(this.gpuPoll);this.gpuPoll=0;clearTimeout(this.refineTimer);
    this.gpuSync=null;this.checkNativeFence=undefined;this.needsFrame=false;this.lastSubmittedSurgicalView=null;
    const requested=this.requestedSourceMotion?.interaction??this.modelStage?.interaction??this.initialSurgicalInteraction??this.pendingSurgicalPublication??this.surgicalInteraction;
    this.stopSourceMotion(true);
    this.pendingSurgicalPublication=null;
    requested?.onDisplayError?.(requested.preview??requested.view,'The graphics context was lost. Restore graphics before continuing instrument actions.');
    this.gpuTimer?.dispose('context-lost');
    this.onGraphicsStatus?.('lost');
    this.onError(
      "The graphics context was lost. Use Retry graphics to restore the current source-image views.",
    );
  };
  private readonly onContextRestored=()=>{if(!this.disposed)this.onGraphicsStatus?.('ready');};

  constructor(
    private readonly container: HTMLElement,
    private readonly canvas: HTMLCanvasElement,
    private readonly panes: Panes,
    private volume: ViewerVolume,
    private readonly onError: (message: string) => void,
    private readonly onSurfaceStatus: (remaining: number) => void,
    private readonly onReplayError: (message: string) => void,
    private readonly onCameraChange?: (camera: ViewerCameraState) => void,
    private readonly onGraphicsStatus?: (status:'lost'|'ready') => void,
  ) {
    // Frozen recorded states only (development): the hidden studio inspects the scene graph, e.g. to measure
    // which pixels the cavity and field layers cover. Ordinary sessions never expose the renderer.
    if(typeof document!=='undefined'&&document.documentElement.dataset.frozenState!==undefined)(globalThis as {rlFrozenRenderer?:unknown}).rlFrozenRenderer=this;
    const count = volume.shape.reduce((a, b) => a * b, 1);
    if (
      volume.shape.some((x) => !Number.isInteger(x) || x < 2) ||
      volume.mri.length !== count
    )
      throw new Error("MRI array dimensions do not match the source grid.");
    const scanWithoutLayers=!!volume.displayIdentity&&!volume.compartments.length&&!modeledAnatomy(volume);
    const packedLabels=scanWithoutLayers
      ? {data:new Uint8Array(1),codes:Array.from({length:MAX_ANATOMY_LAYERS},()=>[0,0] as [number,number])}
      : volume.packedLabels??packAnatomyLabels(volume);
    this.labelCodes=packedLabels.codes;
    this.affine = rasAffine(volume.affine, volume.frame);
    const inverse = inverseAffine(this.affine);
    this.bounds = volumeBounds(volume.shape, this.affine);
    this.sourceClipBounds = volumeBounds(volume.shape, this.affine, true);
    this.sliceSupportBounds = sourceSignalBounds(volume.mri,volume.shape,this.affine);
    this.cursor = this.bounds[0].map(
      (x, i) => (x + this.bounds[1][i]) / 2,
    ) as Point3;
    this.defaultWindow = intensityWindow(volume.mri);
    this.scanFramingPoints=scanFitPoints(volume,this.defaultWindow);
    this.patientBounds=volume.patientContext?.boundsRasMm;
    this.patientClipBounds=this.patientBounds;
    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: "high-performance",
    });
    const gl = this.renderer.getContext() as WebGL2RenderingContext;
    this.graphicsRecovery=gl.getExtension('WEBGL_lose_context');
    // A box of a resident 3D texture (the material band's cavity clip): texSubImage3D from the held data through an
    // unuploaded texture object over the same array (copyTextureToTexture's CPU path). Not resident, or a whole
    // upload pending: false (the caller marks the texture for a whole upload).
    const renderer=this.renderer;
    this.textureBoxUpload=(texture,min,max)=>{
      if(!renderer.properties.has(texture))return false;
      const held=renderer.properties.get(texture) as {__webglTexture?:WebGLTexture;__version?:number};
      if(!held.__webglTexture||held.__version!==texture.version)return false;
      const image=texture.image as {data:Uint16Array;width:number;height:number;depth:number};
      const source=new THREE.Data3DTexture(image.data,image.width,image.height,image.depth);
      source.format=texture.format;source.type=texture.type;
      renderer.copyTextureToTexture(source,texture,new THREE.Box3(new THREE.Vector3(...min),new THREE.Vector3(...max)),new THREE.Vector3(...min));
      return true;
    };
    this.renderer.info.autoReset=false;
    this.gpuTimer=new GpuFrameTimer(gl,sample=>{
      if(this.motionSerials.delete(sample.serial)&&sample.milliseconds!==undefined)this.motionBudget.gpuTime(sample.milliseconds);
      this.canvas.dispatchEvent(new CustomEvent('anatomy-gpu-time',{bubbles:true,detail:sample}));
    });
    const maximum = gl.getParameter(gl.MAX_3D_TEXTURE_SIZE) as number;
    if (volume.shape.some((x) => x > maximum)) {
      this.renderer.dispose();
      throw new Error(
        `The source grid exceeds this GPU's ${maximum}-voxel 3-D texture limit.`,
      );
    }
    setTextureBoxUpload(this.textureBoxUpload);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setClearColor(0x000000, 1);
    this.renderer.autoClear = false;
    this.renderer.localClippingEnabled = true;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = .95;
    this.orientationGuide=new OrientationGuide(panes.orientationGuide);
    const lighting=new RoomEnvironment(),pmrem=new THREE.PMREMGenerator(this.renderer);
    this.environmentTarget=pmrem.fromScene(lighting,.04);
    this.scene.environment=this.environmentTarget.texture;this.scene.environmentIntensity=.45;
    lighting.dispose();pmrem.dispose();
    this.renderer.debug.onShaderError = () =>
      onError(
        "The GPU could not compile the source-image renderer. No image or route geometry has been substituted.",
      );
    this.canvas.addEventListener("webglcontextlost", this.onContextLost);
    this.canvas.addEventListener('webglcontextrestored',this.onContextRestored);
    this.mriTexture = dataTexture(volume.mri, volume.shape);
    this.scanVolume = new ScanVolumeRenderer(this.renderer, volume, this.defaultWindow,packedLabels.codes,this.mriTexture,
      ()=>{if(!this.anatomyExport)this.requestRender(false);});
    this.scanVolume.configure(undefined, this.volumeModality, null);
    this.fusionTexture = dataTexture(new Float32Array(1),[1,1,1]);
    volume.compartments.forEach(layer=>{this.visible[layer.name]=true;});
    this.labelTexture=anatomyLabelTexture(packedLabels.data,scanWithoutLayers?[1,1,1]:volume.shape);
    this.scanVolume.labels(this.labelTexture,this.visible,this.workspaceSettings,[]);
    this.removedTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.proposalTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.diagnosticStateTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.diagnosticCoverageTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.priorTexture = dataTexture(new Float32Array(1), [1, 1, 1]);
    this.priorCoverageTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    const material = (threeD: boolean, plane: SlicePlane) =>
      new THREE.ShaderMaterial({
        vertexShader,
        fragmentShader,
        glslVersion: THREE.GLSL3,
        side: THREE.DoubleSide,
        transparent: threeD,
        depthWrite: !threeD,
        toneMapped: false,
        uniforms: {
          uMri: { value: this.mriTexture },
          uFusion: { value: this.fusionTexture },
          uFusionActive: { value: 0 },
          uFusionOpacity: { value: .5 },
          uFusionShape: { value: new THREE.Vector3(1,1,1) },
          uWorldToFusion: { value: new THREE.Matrix4() },
          uFusionWindow: { value: new THREE.Vector2(0,1) },
          uLabels: { value: this.labelTexture },
          uRemoved: { value: this.removedTexture },
          uReplayActive: { value: 0 },
          uProposal: { value: this.proposalTexture },
          uProposalActive: { value: 0 },
          uDiagnosticState: { value: this.diagnosticStateTexture },
          uDiagnosticCoverage: { value: this.diagnosticCoverageTexture },
          uDiagnosticActive: { value: 0 },
          uProposalColor: {
            value: new THREE.Color(
              STRUCTURAL_PROPOSAL_COLOR,
            ).convertLinearToSRGB(),
          },
          uPrior: { value: this.priorTexture },
          uPriorCoverage: { value: this.priorCoverageTexture },
          uPriorActive: { value: 0 },
          uPriorKind: { value: 0 },
          uWorldToPrior: { value: new THREE.Matrix4() },
          uPriorShape: { value: new THREE.Vector3(1, 1, 1) },
          uPriorVoxelTolerance: { value: new THREE.Vector3() },
          uPriorColors: {
            value: PRIOR_COLORS.map((color) =>
              new THREE.Color(color).convertLinearToSRGB(),
            ),
          },
          uWorldToVoxel: { value: matrix(inverse) },
          uShape: { value: new THREE.Vector3(...volume.shape) },
          uLow: { value: new THREE.Vector3(...this.bounds[0]) },
          uHigh: { value: new THREE.Vector3(...this.bounds[1]) },
          uCursor: { value: new THREE.Vector3(...this.cursor) },
          uAxes: { value: new THREE.Vector3(...PLANE_AXES[plane]) },
          uRect: { value: new THREE.Vector4(0, 0, 1, 1) },
          uResolution: { value: new THREE.Vector2(1, 1) },
          uWindow: { value: new THREE.Vector2(...this.defaultWindow) },
          uOverlay: { value: this.opacity },
          uSliceContours: { value: 0 },
          uSourceOnly: { value: unassisted()?1:0 },
          uLayerOpacities: { value: new Float32Array(MAX_ANATOMY_LAYERS).fill(.66) },
          uSelectedLayer: {value:-1},
          uClipEnabled: { value: 0 },
          uClipPlane: { value: new THREE.Vector4(0,0,1,0) },
          uExtraClipCount: {value:0},
          uExtraClips: {value:Array.from({length:7},()=>new THREE.Vector4())},
          uThreeD: { value: threeD ? 1 : 0 },
          uLayerCount: {value:volume.compartments.length},
          uLayerCodes: {value:packedLabels.codes.map(c=>new THREE.Vector2(...c))},
          uLayerEnabled: {value:new Float32Array(MAX_ANATOMY_LAYERS).fill(1)},
          uVisibleBits: { value: (1 << volume.compartments.length) - 1 },
          uColors: {
            value: Array.from({ length: MAX_ANATOMY_LAYERS }, (_, i) =>
              new THREE.Color(
                volume.compartments[i]?.color || "#738c9e",
              ).convertLinearToSRGB(),
            ),
          },
          uRouteCount: { value: 0 },
          uSelectedRoute: {value:-1},
          uShaftStart: { value: Array.from({length:3},()=>new THREE.Vector3()) },
          uShaftEnd: { value: Array.from({length:3},()=>new THREE.Vector3()) },
          uTipEnd: { value: Array.from({length:3},()=>new THREE.Vector3()) },
          uRadii: { value: Array.from({length:3},()=>new THREE.Vector2()) },
          uRouteColors: {
            value: Object.values(COMPARISON_COLORS).map((color) =>
              new THREE.Color(color).convertLinearToSRGB(),
            ),
          },
        },
      });
    for (const plane of SLICE_PLANES) {
      const scene = new THREE.Scene(),
        shader = material(false, plane),
        camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 3);
      camera.position.z = 1;
      scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), shader));
      this.slices.set(plane, { scene, material: shader, camera });
    }
    const planeGeometry = new THREE.BufferGeometry();
    planeGeometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(new Float32Array(12), 3),
    );
    planeGeometry.setAttribute(
      "uv",
      new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2),
    );
    planeGeometry.setIndex([0, 1, 2, 0, 2, 3]);
    this.sourcePlane = new THREE.Mesh(planeGeometry, material(true, "axial"));
    this.sourcePlane.renderOrder = 1;
    this.scene.add(
      this.sourcePlane,
      this.anatomy,
      this.tools,
      this.inspectionTools,
      this.recordedTools,
      this.replayGroup,
    );
    this.scene.add(new THREE.HemisphereLight(0xb7d6df, 0x142738, .65));
    const centre = new THREE.Vector3(...this.cursor);
    const key = new THREE.DirectionalLight(0xe8f3f3, 2.0);
    key.name='anatomy:key';
    key.position.copy(centre).add(new THREE.Vector3(170, -220, 240));
    key.target.position.copy(centre);
    this.scanVolume.setAnatomyKey(key);
    const rim = new THREE.DirectionalLight(0x77bdb4, .75);
    rim.name='anatomy:rim';
    rim.position.copy(centre).add(new THREE.Vector3(-190, 160, 70));
    rim.target.position.copy(centre);
    this.scene.add(key, key.target, rim, rim.target);
    const cursorGeometry = new THREE.BufferGeometry().setAttribute(
      "position",
      new THREE.Float32BufferAttribute(
        [-3, 0, 0, 3, 0, 0, 0, -3, 0, 0, 3, 0, 0, 0, -3, 0, 0, 3],
        3,
      ),
    );
    this.cursorObject = new THREE.LineSegments(
      cursorGeometry,
      new THREE.LineBasicMaterial({
        color: 0xb4eadb,
        transparent: true,
        opacity: 0.95,
        depthTest: false,
      }),
    );
    this.cursorObject.renderOrder = 5;
    this.cursorObject.position.copy(centre);
    this.scene.add(this.cursorObject);
    this.scene.add(this.publicGoalObject);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, panes.anatomy);
    // Direct controls settle at pointer/wheel end, so saved camera equals the
    // displayed camera even if Save is pressed immediately after a gesture.
    this.controls.enableDamping = false;
    this.controls.rotateSpeed = 0.65;
    this.controls.zoomSpeed = 0.8;
    this.controls.minDistance = 5;
    this.controls.maxDistance = 2200;
    this.controls.addEventListener("change", this.onControlsChange);
    this.controls.addEventListener("start", this.onControlsStart);
    this.controls.addEventListener("end", this.onControlsEnd);
    this.observer = new ResizeObserver(this.onLayout);
    window.addEventListener('scroll',this.onScroll,true);
    window.addEventListener('blur',this.onBlur);
    panes.anatomy.addEventListener('pointercancel',this.onControlsEnd);
    panes.anatomy.addEventListener('operative-live-activity',this.onLiveActivity);
    document.addEventListener('surgical-accepted-pose',this.onAcceptedPose);
    document.addEventListener('surgical-live-end',this.onLiveEnd);
    document.addEventListener('surgical-accepted-field',this.onAcceptedField);
    document.addEventListener('surgical-episode-geometry-demand',this.onEpisodeGeometryDemand);
    document.addEventListener('rl-rebuild-material-band',this.onRebuildBand);
    this.observer.observe(container);
    Object.values(panes).forEach((pane) => this.observer.observe(pane));
    this.worker = sourceSurfaceWorker();
    const reference=modeledAnatomy(volume)?.surfaceReference;
    const sourceRequests=new Map<string,number>();
    this.displayWork.sourceWorkerBuilds++;
    const sourceGeneration=this.sourceSurfaceGeneration;
    let remaining = volume.compartments.length;
    this.sourceRemaining=remaining;
    onSurfaceStatus(remaining);
    this.worker.onmessage = (
      event: MessageEvent<Partial<PreparedDisplaySurface> & {name: string; error?: string}>,
    ) => {
      if (this.disposed||sourceGeneration!==this.sourceSurfaceGeneration) return;
      const requestStarted=sourceRequests.get(event.data.name);
      if(requestStarted!==undefined){
        sourceRequests.delete(event.data.name);
        const buffers=[event.data.positions,event.data.normals,event.data.smoothPositions,event.data.smoothNormals,event.data.indices,event.data.smoothIndices];
        const bytes=buffers.reduce((sum,array)=>sum+(array?.byteLength??0),0);
        this.displayWork.workerResultTransferBytes+=bytes;
        this.canvas.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'surface-preparation',scope:'source',name:event.data.name,
          requestToResultMs:performance.now()-requestStarted,preparationMs:event.data.diagnostics?.preparationMs??null,displayNormalsMs:event.data.displayNormalsMs??0,resultTransferBytes:bytes,error:event.data.error??null}}));
      }
      remaining--;
      this.sourceRemaining=remaining;
      if (!this.replayActive) onSurfaceStatus(remaining);
      if (event.data.error) {
        this.sourceFailed=true;
        this.initialSurgicalInteraction?.onDisplayError?.(this.initialSurgicalInteraction.preview??this.initialSurgicalInteraction.view,event.data.error);
        onError(`Source surface unavailable: ${event.data.error}`);
        return;
      }
      const layer = volume.compartments.find(
          (item) => item.name === event.data.name,
        ),
        positions = event.data.positions,
        normals = event.data.normals;
      if(!layer||!positions)return;
      this.preparedSourceLayers.add(layer.name);
      if (!normals || normals.length !== positions.length) {
        onError("Source surface normals do not match its unchanged geometry.");
        return;
      }

      if(event.data.indices&&event.data.representation!=='operative-vessel')retainSurface(layer.surfaceMask??layer.mask,this.affine,layer.kind,{...event.data,positions,normals:normals!,indices:event.data.indices},this.volume.shape,layer.cavity??reference);
      this.canvas.dispatchEvent(new CustomEvent('anatomy-surface',{bubbles:true,detail:{name:layer.name,diagnostics:event.data.diagnostics??layer.surfaceDiagnostics,qa:layer.qa,empty:!positions.length}}));
      if(remaining===0){this.worker.terminate();this.sourceWorkerActive=false;}
      if(!positions.length){
        if(remaining===0&&this.mode==='anatomy'&&!this.cameraRestored)this.fitCamera('anatomy');
        this.finishInitialSurgical();this.requestRender();return;
      }
      this.installSurface(layer,{...event.data,positions,normals});
      this.finishInitialSurgical();
      if (remaining === 0 && this.mode === "anatomy" && !this.cameraRestored) this.fitCamera("anatomy");
      this.requestRender();
    };
    this.worker.onerror = () => {
      this.sourceFailed=true;
      this.initialSurgicalInteraction?.onDisplayError?.(this.initialSurgicalInteraction.preview??this.initialSurgicalInteraction.view,'source surface worker failed');
      onError(
        "A source surface could not be prepared. The original MRI and labels remain available in the linked slices.",
      );
    };
    volume.compartments.forEach((layer) => {
      const vessel=modeledAnatomy(volume)?.vesselSurfaces?.get(layer.name);
      const displayNormalPasses=this.displayNormalPasses(layer);
      const cached=!layer.labelSet?cachedSurface(layer.surfaceMask??layer.mask,this.affine,layer.kind,this.volume.shape,true,layer.cavity??reference,displayNormalPasses):undefined;
      if(vessel){this.worker.onmessage?.(new MessageEvent('message',{data:{name:layer.name,...prepareOperativeVessel(vessel)}}));}
      else if(cached){this.worker.onmessage?.(new MessageEvent('message',{data:{name:layer.name,...cached}}));}
      else if (layer.surface&&!reference) {
        const s = layer.surface;
        this.worker.onmessage?.(new MessageEvent('message', {data: {name: layer.name,
          positions: s.source, normals: s.sourceNormals, smoothPositions: s.positions,
          smoothNormals: s.normals, indices: s.indices,diagnostics:layer.surfaceDiagnostics}}));
      } else {
        const mask=layer.surfaceMask??materializeLayerMask(this.volume,layer);sourceRequests.set(layer.name,performance.now());
        this.displayWork.sourceRemeshedLayers++;this.displayWork.workerInputCloneBytes+=mask.byteLength;
        this.worker.postMessage({name:layer.name,kind:layer.kind,mask,shape:volume.shape,affine:this.affine,displaySmoothing:true,displayNormalPasses,partition:this.partitionRequest(this.worker,reference,true,layer)});
      }
    });
    if(!remaining){this.worker.terminate();this.sourceWorkerActive=false;}
    (volume.tractography??[]).forEach((tract,index)=>{
      const preview=tractPreview(tract,this.affine);
      const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(preview.positions,3));
      const lines=new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({color:tractColor(index),transparent:true,opacity:.6,depthWrite:false}));
      lines.name=tract.label;lines.userData.tractId=tract.id;lines.userData.displayPreview={...preview,positions:undefined};
      this.tractObjects.set(tract.id,lines);this.anatomy.add(lines);
    });
    this.updateSourcePlane();
    this.fitCamera("anatomy");
    this.requestRender();
  }

  /** Diffusion passes for the lighting normals of a display surface; zero leaves them as prepared. */
  private displayNormalPasses(layer:ViewerVolume['compartments'][number]):number {
    const kind=layer.displayKind??layer.kind??'';
    const fair=surfaceKind(layer.kind)==='vessel'||layer.generatedFinish||CONTEXT_SURFACES.has(kind)||Boolean(layer.surface&&['brain-region','gray-matter','white-matter','cerebellar-cortex','dura','csf','ventricles'].includes(kind));
    if(!fair||layer.surfaceDiagnostics?.sourceSurfaceOnly)return 0;
    return layer.surfaceDiagnostics?.policy==='source-bound-publisher-cta-fairing-v2'?10:3;
  }

  private makeSurface(layer:ViewerVolume['compartments'][number],buffers:SurfaceBuffers,eagerPicking=true):SurfacePair|null {
    const {positions,normals,indices}=buffers,operativeVessel=buffers.representation==='operative-vessel';
    const onError=this.onError;
    const geometry = new THREE.BufferGeometry();
    const sourcePositions=new THREE.BufferAttribute(operativeVessel?positions.slice():positions,3);
    const sourceNormals=new THREE.BufferAttribute(operativeVessel?normals.slice():normals,3);
    if(operativeVessel){sourcePositions.setUsage(THREE.DynamicDrawUsage);sourceNormals.setUsage(THREE.DynamicDrawUsage);}
    geometry.setAttribute(
      "position",
      sourcePositions,
    );
    geometry.setAttribute("normal",sourceNormals);
    const { smoothPositions, smoothNormals } = buffers;
    const hasSmooth=!operativeVessel&&buffers.smoothingPrepared!==false&&!layer.surfaceDiagnostics?.sourceSurfaceOnly;
    const onlyNormals=operativeVessel&&indices&&buffers.diagnostics?.surfaceField==='native-probability';
    if (hasSmooth&&(!smoothPositions || !smoothNormals || (!buffers.smoothIndices && smoothPositions.length !== positions.length) || smoothNormals.length !== smoothPositions.length)) {
      geometry.dispose();
      onError("Display surface buffers do not match the source triangles.");
      return null;
    }
    // Raw display uses the exact source geometry, without fairing or derived
    // lighting normals, and does not allocate a duplicate GPU geometry.
    const smooth = hasSmooth||onlyNormals?new THREE.BufferGeometry():geometry;
    if (indices) {
      const sourceIndices=new THREE.BufferAttribute(indices,1);
      geometry.setIndex(sourceIndices);
      if(smooth!==geometry)smooth.setIndex(buffers.smoothIndices?new THREE.BufferAttribute(buffers.smoothIndices,1):sourceIndices);
    }
    if(buffers.representation==='stable-source-ids'){
      const bounds=buffers.activeBounds;
      if(hasSmooth||!buffers.indices?.length||!bounds||bounds.some(row=>row.length!==3||row.some(value=>!Number.isFinite(value)))||bounds[0].some((value,axis)=>value>bounds[1][axis])){
        geometry.dispose();if(smooth!==geometry)smooth.dispose();onError('Stable source display requires raw indexed triangles and active bounds.');return null;
      }
      // Historical registry slots must not affect framing, raycast rejection,
      // frustum culling or the centre used for transparent-object sorting.
      geometry.boundingBox=new THREE.Box3(new THREE.Vector3(...bounds[0]),new THREE.Vector3(...bounds[1]));
      geometry.boundingSphere=geometry.boundingBox.getBoundingSphere(new THREE.Sphere());
      geometry.userData.sourceIndexing='stable-source-ids';
    }
    if(hasSmooth)smooth.setAttribute("position", new THREE.BufferAttribute(smoothPositions!, 3));
    const vessel=surfaceKind(layer.kind)==='vessel';
    const displayKind=layer.displayKind??layer.kind??'';
    if(hasSmooth){
      // A worker result arrives with these normals already diffused.
      const passes=this.displayNormalPasses(layer);
      const lighting=passes&&buffers.indices&&!buffers.displayNormalsPrepared
        ?displaySurfaceNormals(smoothNormals!,buffers.smoothIndices??buffers.indices,this.affine,passes)
        :smoothNormals!;
      smooth.setAttribute('normal',new THREE.BufferAttribute(lighting,3));
    }
    if(onlyNormals&&indices){
      const baseline=displaySurfaceNormals(normals,indices,this.affine);
      const score=buffers.scoreLighting&&scoreWallLighting(normals,baseline,buffers.scoreLighting,this.affine);
      const lighting=score?.normals??baseline;
      smooth.setAttribute('position',sourcePositions);
      smooth.setAttribute('normal',new THREE.BufferAttribute(lighting.slice(),3).setUsage(THREE.DynamicDrawUsage));
      smooth.userData.restOperativeLightingNormals=lighting;
      if(score)smooth.userData.scoreWallLighting=score.supported;
    }
    const appearance = layerAppearance(layer.name,layer.color,this.workspaceSettings,layer.displayKind??layer.kind);
    const materialOptions: THREE.MeshStandardMaterialParameters = {
      color: appearance.color,
      metalness: 0,
      transparent: appearance.opacity < 1,
      opacity: appearance.opacity,
      clippingPlanes: [...this.extraClipPlanes, ...(this.clipPlane ? [this.clipPlane] : [])],
      side: THREE.DoubleSide,
      depthWrite: appearance.opacity >= 1,
    };
    const material = vessel && (this.volume.displayIdentity || operativeVessel)
      ? new THREE.MeshPhysicalMaterial({...materialOptions,...vesselWallFinish})
      : new THREE.MeshStandardMaterial(materialOptions);
    const mesh = new THREE.Mesh(this.surfaceSmoothing ? smooth : geometry,material);
    placeInSourceFrame(mesh, this.affine);
    mesh.castShadow=true;mesh.receiveShadow=true;
    if(layer.generatedFinish)generatedTissueFinish(mesh.material,displayKind,false);
    applyOperativeSurface(mesh.material,layer.displayKind??layer.kind,this.workspaceSettings);
    if(operativeVessel&&this.workspaceSettings.layerColor?.[layer.name])mesh.material.color.set(appearance.color);
    // The prepared wall says whether it is a tube wall: displaced and edited frames carry no tag
    // volume, and source-cell boxes drawn for a tube layer keep the layer colour.
    mesh.userData.tubeWall=operativeVessel&&buffers.tubeWall===true;
    if(mesh.userData.tubeWall){mesh.userData.vesselClasses=buffers.vesselClasses;applyWetVesselFinish(mesh.material);if(!this.workspaceSettings.layerColor?.[layer.name])applyTubeVesselColor(mesh,buffers.vesselClasses);}
    if(vessel){
      const grid=layer.surface&&!operativeVessel?this.vesselLabelGrid(this.volume.compartments.indexOf(layer)):undefined;
      if(this.volume.displayIdentity&&!operativeVessel)
        applyCtaVesselFinish(mesh.material,ctaDisplayKind(layer),this.workspaceSettings,this.volume.modality);
      const sourceShape=buffers.sourceVolumeBoundary?this.volume.shape:undefined;
      if(sourceShape){
        const rest=new THREE.BufferAttribute(positions,3);
        geometry.setAttribute('vesselRestNative',rest);
        if(smooth!==geometry)smooth.setAttribute('vesselRestNative',rest);
      }
      applyVesselDepthMaterial(mesh.material,this.patientBounds??this.bounds,grid,sourceShape);
      setVesselDepthAppearance(mesh.material,this.workspaceSettings,layer,grid);
      if(this.volume.displayIdentity&&!operativeVessel){
        this.vesselDepthSeparation.install(mesh.material);
        if(isCtAngiography(this.volume.modality??''))this.scanVolume.lightCtaVessel(mesh.material,layer.sourceSeries);
      }
    }
    applySourceContextMaterial(mesh.material,this.workspaceSettings.contextStyle==='shell'&&CONTEXT_SURFACES.has(layer.displayKind??layer.kind??''),
      ['bone','skull'].includes(layer.kind??''));
    mesh.visible = this.surfaceVisible(layer.name);
    if (vessel) mesh.name = 'source-surface:' + layer.name;
    mesh.userData.compartment = layer.name;
    mesh.userData.corticalContact = ['csf','ventricles','dura','skull','bone'].includes(displayKind);
    const source=layer.appearanceSource;
    // Keep the case signal available on retained and cut voxel walls.
    const scanShading=!source&&layer.generatedFinish&&SCAN_SHADED_KINDS.has(displayKind)?this.operativeScanSignal():undefined;
    if(scanShading)mesh.userData.corticalSignalEnabled=installCorticalSignal(mesh.material,scanShading,this.showCorticalSignal(mesh),false,LABEL_ONLY_KINDS.has(displayKind));
    mesh.userData.vesselCortexSource=!!source&&isStructuralMrModality(source.modality);
    mesh.userData.cranialBoundary=this.cranialBoundary(layer,this.workspaceSettings,mesh.userData.vesselCortexSource);
    const nativeCortex=['gray-matter','cerebral-cortex','cerebellar-cortex'].includes(displayKind);
    if(source&&(nativeCortex||['brain','soft_tissue'].includes(displayKind))){
      let signal=this.corticalSignals.get(source.seriesId);
      if(!signal){
        const active=source.data===this.volume.mri&&source.shape.every((n,i)=>n===this.volume.shape[i]);
        signal={texture:active?this.mriTexture:dataTexture(source.data,source.shape),
          window:source.softTissueWindow??(active?this.defaultWindow:intensityWindow(source.data)),
          contrast:source.nativeWallCrop ? 1.12 : source.softTissueWindow ? .62 : undefined,
          nativeWallCrop:source.nativeWallCrop,
          worldToVoxel:matrix(inverseAffine(source.affine))};
        this.corticalSignals.set(source.seriesId,signal);
      }
      mesh.userData.nativeCortex=nativeCortex;
      mesh.userData.corticalSignalEnabled=installCorticalSignal(mesh.material,signal,this.showCorticalSignal(mesh));
    }
    // A host head is cropped to the working grid: its crop faces are a section, not anatomy.
    if(layer.provenance&&layer.generatedFinish)installCropSection(mesh.material,this.volume.shape);
    this.exposure?.bindNativeSkinDomain(mesh,layer.name,layer.displayKind);
    this.surgicalWetting?.install(mesh.material);
    this.picking?.install(mesh,geometry,eagerPicking);
    return {mesh,source:geometry,smooth,smoothingPrepared:operativeVessel||hasSmooth||layer.surfaceDiagnostics?.sourceSurfaceOnly===true};
  }
  private operativeSignal?:{mri:Float32Array;signal:CorticalSignal|undefined};
  private operativeScanSignal(volume=this.volume):CorticalSignal|undefined{
    const mri=volume.mri;
    if(this.operativeSignal?.mri!==mri){
      // Source materials can be built before the prospective volume is
      // installed. Do not cache the old volume's lack of operative layers.
      const masks=volume.compartments.filter(l=>SCAN_SHADED_KINDS.has(l.displayKind??'')&&l.mask?.length===mri.length).map(l=>l.mask);
      if(!masks.length)return;
      const window=scanTissueWindow(mri,masks);
      this.operativeSignal={mri,signal:window&&{texture:this.mriTexture,window,contrast:.9,worldToVoxel:matrix(inverseAffine(this.affine))}};
    }
    return this.operativeSignal.signal;
  }
  private vesselLabelGrid(index:number){
    const code=this.labelCodes[index];
    return this.volume.displayIdentity&&code?.[1]?{texture:this.labelTexture,shape:this.volume.shape,worldToVoxel:matrix(inverseAffine(this.affine)),code}:undefined;
  }
  private cranialBoundary(layer:ViewerVolume['compartments'][number],settings:ViewerWorkspaceSettings,vesselCortexSource:boolean) {
    if(!this.volume.displayIdentity||settings.contextStyle!=='shell'||settings.operativeView==='surgeon')return undefined;
    const kind=layer.displayKind??layer.kind;
    if(layer.name===this.overlapLesion)return 'lesion';
    const structures=settings.presentation==='segmentation';
    const sourcedVessels=settings.presentation==='vascular'&&settings.sourcedVesselContext&&vesselCortexSource;
    if(!structures&&!sourcedVessels)return undefined;
    if(['gray-matter','cerebral-cortex','cerebellar-cortex'].includes(kind??''))return 'cortex';
    if(structures&&(kind==='outer-head-tissue'||kind==='head-envelope')&&this.volume.compartments.some(layer=>
      ['gray-matter','cerebral-cortex','cerebellar-cortex'].includes(layer.displayKind??layer.kind??'')))return 'head';
    return undefined;
  }

  private installSurface(layer:ViewerVolume['compartments'][number],buffers:SurfaceBuffers) {
    const pair=this.makeSurface(layer,buffers);if(!pair)return;
    // A newly installed geometry has not received the accepted motion yet.
    this.motionVolume=undefined;
    if (this.volume.displayIdentity && layer.surface && surfaceKind(layer.kind)==='context') {
      const displayKind=layer.displayKind??layer.kind??'';
      const softTissue=['brain','gray-matter','cerebral-cortex','cerebellar-cortex','white-matter','soft_tissue','dura','scalp'].includes(displayKind);
      installNativeContextLighting(pair.mesh.material as THREE.MeshStandardMaterial, this.patientBounds??this.bounds,
        this.surfaceSmoothing && this.workspaceSettings.operativeView !== 'surgeon',softTissue);
    }
    this.surfaceGeometry.set(layer.name,{source:pair.source,smooth:pair.smooth,smoothingPrepared:pair.smoothingPrepared,level:pair.level});this.surfaces.set(layer.name,pair.mesh);this.anatomy.add(pair.mesh);this.scenarios?.syncSurfaces(this.scenarioSurfaces(),this.affine);
    this.applyVesselTraceAppearance();
    this.applyStructureHighlight();
  }

  /** Append only, within an unchanged native source generation. */
  setAnatomyLayers(next:ViewerVolume) {
    if(next===this.volume)return;
    if(modeledAnatomy(this.volume))return; // source restoration is staged atomically below
    if(!next.displayIdentity||next.displayIdentity!==this.volume.displayIdentity||next.mri!==this.volume.mri||next.caseHash!==this.volume.caseHash||
      JSON.stringify([next.shape,next.affine,next.frame])!==JSON.stringify([this.volume.shape,this.volume.affine,this.volume.frame]))throw Error('Displayed source changed during layer installation');
    for(const old of this.volume.compartments)if(next.compartments.find(layer=>layer.name===old.name)!==old)throw Error('Resident anatomy replacement requires a new source generation');
    const firstLayers=this.volume.compartments.length===0;
    if(!next.compartments.length){this.volume=next;this.requestRender();return;}
    const packed=next.packedLabels;
    if(!packed||packed.codes.length!==MAX_ANATOMY_LAYERS)throw Error('Missing prepared anatomy labels');
    const channels=packed.data.length/next.mri.length;
    if(packed.codes.some(([channel])=>!Number.isInteger(channel)||channel<0||channel>=channels))throw Error('Invalid anatomy label channel');
    const added=next.compartments.filter(layer=>!this.volume.compartments.some(old=>old.name===layer.name));
    for(const layer of added){const s=layer.surface;if(!s||s.source.length!==s.positions.length||s.normals.length!==s.positions.length||s.sourceNormals.length!==s.positions.length)throw Error('Incremental anatomy requires valid prepared surfaces');}
    const texture=anatomyLabelTexture(packed.data,next.shape);
    this.beginInteraction();this.endInteraction();
    const previous=this.labelTexture;
    this.labelTexture=texture;this.volume=next;this.labelCodes=packed.codes;
    for(const layer of added){
      const s=layer.surface!;
      this.preparedSourceLayers.add(layer.name);
      if(s.source.length)this.installSurface(layer,{positions:s.source,normals:s.sourceNormals,smoothPositions:s.positions,smoothNormals:s.normals,indices:s.indices});
      this.canvas.dispatchEvent(new CustomEvent('anatomy-surface',{bubbles:true,
        detail:{name:layer.name,diagnostics:layer.surfaceDiagnostics,qa:layer.qa,empty:!s.source.length}}));
    }
    this.materials().forEach(shader=>{
      shader.uniforms.uLabels.value=texture;shader.uniforms.uLayerCount.value=next.compartments.length;
      packed.codes.forEach((code,i)=>shader.uniforms.uLayerCodes.value[i].set(...code));
      next.compartments.forEach((layer,i)=>shader.uniforms.uLayerEnabled.value[i]=this.visible[layer.name]!==false?1:0);
    });
    this.scanVolume.setLayers(next.compartments,packed.codes,next.labelSets);
    this.appearanceSignature=null;this.visibilitySignature=null;
    this.setWorkspaceSettings(this.workspaceSettings);
    if(firstLayers&&this.mode==='anatomy'&&!this.cameraRestored&&added.some(layer=>layer.surface!.source.length))
      this.fitCamera('anatomy');
    previous.dispose();this.requestRender();
  }

  private finishInitialSurgical(){
    if(this.sourceRemaining||this.sourceFailed||!this.initialSurgicalInteraction)return;
    const interaction=this.initialSurgicalInteraction;this.initialSurgicalInteraction=null;
    this.setSurgical(interaction);this.queueSurgicalPublication(interaction);
  }
  private creditInstalledUnit(submitted?:SurgicalInteraction|null){
    const interaction=this.pendingSurgicalPublication,view=interaction?.view,display=view?.episodeDisplay;
    if(!interaction?.onUnitInstalled||!view||!display||interaction.preview||this.surgicalInteraction?.view!==view||
      (this.settledEpisodeRevision(display.episodeId)??-1)<display.revision)return;
    // On the direct path installation can precede the next frame by a
    // whole refresh. Keep this slot through the upload and draw. A
    // synchronous listener can change the pending view during submission.
    if(view.nativeWorldV1&&nativeFirstSurface()){
      if(!submitted||submitted!==interaction||this.lastSubmittedSurgicalView!==view)return;
    }else if(submitted!==undefined)return;
    // Install the corresponding hands in the same turn, before accepting a successor.
    this.releaseHeldPoses();
    interaction.onUnitInstalled(view);
  }
  private queueSurgicalPublication(interaction:SurgicalInteraction|null){
    if(!interaction){this.pendingSurgicalPublication=null;this.publishedSurgicalView=null;this.publishedSurgicalInteraction=null;this.publishedSettledGeometry=false;return;}
    const target=interaction.preview??interaction.view;
    if(target===this.publishedSurgicalView&&target===this.lastSubmittedSurgicalView&&!this.pendingSurgicalPublication&&!this.graphicsLost&&
      (!interaction.requireSettledGeometry||this.publishedSettledGeometry)){this.publishedSurgicalInteraction=interaction;interaction.onDisplayReady?.(target);return;}
    this.pendingSurgicalPublication=interaction;this.creditInstalledUnit();this.requestSurgicalRender(target,!!interaction.onUnitInstalled);
    this.checkNativeFence?.();
    if(target?.nativeWorldV1&&interaction.onUnitInstalled&&!interaction.preview&&target!==this.lastSubmittedSurgicalView)
      this.drawInstalled(()=>this.pendingSurgicalPublication===interaction&&!this.deferredPending&&!this.modelStage&&!this.requestedSourceMotion);
  }
  /** Draw a native unit or pose as soon as it is installed, not at the next display refresh. Consumes the queued refresh
   * after the install stack has unwound; one frame and one fence stay in flight. */
  private drawInstalled(current:()=>boolean){
    if(!this.frame||this.gpuSync||useReference('native-timer-only'))return;
    const scheduled=this.frame;
    const draw=()=>{
      if(this.frame!==scheduled||this.gpuSync||this.rendering||this.disposed||this.graphicsLost||this.anatomyExport||!current())return;
      cancelAnimationFrame(scheduled);this.frame=0;
      this.controls.update();this.render('install');
    };
    queueMicrotask(()=>{
      // A key pressed during the install would otherwise wait for this draw and its readings as well. Only input
      // runs before a user-blocking task, so the same draw follows it, ahead of the next engine unit.
      const scheduler=useReference('native-draw-before-input')?undefined:schedulerForWaitingInput();
      if(scheduler)void scheduler.postTask(draw,{priority:'user-blocking'});
      else draw();
    });
  }
  /** Only a successfully fenced submission may publish its captured request.
   * Never certify a newer pending view with an older frame's completion. */
  private publishedSettledGeometry=false;
  /** When a completed frame last drew the state accepted at its submission. A running world replaces that state before a slow frame (a moving
   * view) is fenced, so it is never published, yet the picture keeps up. */
  acceptedFrameAt=0;
  private publishedEpisodeWall='';
  private finishSurgicalFrame(interaction:SurgicalInteraction|null=this.pendingSurgicalPublication,frameSerial?:number,settledGeometry=false){
    if(!interaction||interaction!==this.pendingSurgicalPublication||this.disposed||this.graphicsLost)return;
    const target=interaction.preview??interaction.view,installed=this.surgicalInteraction?.preview??this.surgicalInteraction?.view??null;
    if(target!==installed||interaction.requireSettledGeometry&&!settledGeometry)return;
    this.pendingSurgicalPublication=null;this.publishedSurgicalView=target;this.lastSubmittedSurgicalView=target;
    this.publishedSettledGeometry=settledGeometry;
    this.publishedSurgicalInteraction=interaction;
    if(frameSerial!==undefined)this.canvas.dispatchEvent(new CustomEvent('anatomy-surgical-display',{bubbles:true,detail:{frameSerial,...this.surgicalDisplayIdentity(this.volume,interaction)}}));
    if(this.disposed||this.graphicsLost||target!==(this.surgicalInteraction?.preview??this.surgicalInteraction?.view??null))return;
    interaction.onDisplayReady?.(target);
  }
  private failSurgicalFrame(interaction:SurgicalInteraction|null,message:string){
    if(!interaction){this.onError?.(message);return;}
    if(interaction!==this.pendingSurgicalPublication)return;
    this.pendingSurgicalPublication=null;
    if(interaction.onDisplayError)interaction.onDisplayError(interaction.preview??interaction.view,message);
    else this.onError?.(message);
  }
  private openingCache=new WeakMap<object,ReturnType<typeof openingFromCells>>();
  /** The bone flap outline the microscope lamp centres on (display only). */
  private microscopeOpening(view:SurgicalView|null|undefined){
    const exposure=view?.operativeExposureV1;
    if(!view||!exposure)return null;
    const bone=exposure.bodies.bone;
    if(!this.openingCache.has(bone))this.openingCache.set(bone,openingFromCells(bone.cells.map(id=>sourceCenter(id,view.scene.shape,view.scene.affine)),exposure.exteriorNormalRas));
    return this.openingCache.get(bone)!;
  }
  /** The Sandbox draws its tumour on the smooth outline of the label (`tumourSurface.ts`). In Rehearse a cut rebuilds the
   * mesh, and its wall belongs to the accepted cavity. */
  private wantsLevel(layer:ViewerVolume['compartments'][number],interaction?:SurgicalInteraction|null){
    return layer.kind==='tumor'&&!!this.sourceAsset&&!!interaction?.view?.nativeWorldV1&&!!layer.provenance&&!!layer.generatedFinish&&!layer.cavity&&
      !useReference('native-stepped-tumour')&&!useReference('native-cell-faces');
  }
  /** The view builds its meshes before the head's source surfaces arrive, so the tumour is prepared once more when they do. */
  private needsLevel(layer:ViewerVolume['compartments'][number],interaction?:SurgicalInteraction|null){
    const pair=this.surfaceGeometry.get(layer.name);
    return !!pair&&!pair.level&&this.wantsLevel(layer,interaction);
  }
  private partitionRequest(worker:Worker,reference:EngineSurfaceReference|undefined,smooth:boolean,layer:ViewerVolume['compartments'][number]):EnginePartitionRequest|undefined {
    if(!reference)return undefined;
    const request={key:this.modelIdentity(reference),cavity:layer.cavity,
      layerRegion:layer.appearanceSource?.nativeWallCrop?reference.nativeBrainRegion:undefined,
      // A host-head rehearsal declares each layer's provenance; generated phantoms declare none.
      ...(layer.provenance&&layer.generatedFinish?{hostFairing:true,hostGroups:this.hostGroups(reference),
        roundVessel:!!this.sourceAsset && surfaceKind(layer.kind)==='vessel' && !useReference('native-cell-faces'),
        levelTumour:this.wantsLevel(layer,this.modelStage?.interaction)}:{})};
    if(!smooth||workerPartitions.get(worker)===reference)return request;
    workerPartitions.set(worker,reference);
    const value=reference.owner.byteLength<=MAX_ENGINE_REFERENCE_BYTES?reference:null;
    this.displayWork.workerInputCloneBytes+=value?.owner.byteLength??0;
    return {...request,reference:value};
  }
  private sectionCap?:SectionCap;
  /** While navigating an operative exposure, the editing ghost of a parked tool is not drawn over the head. */
  private parkedGhost(interaction:SurgicalInteraction){
    const view=interaction.preview??interaction.view;
    return interaction.mode==='navigate'&&!!view?.operativeExposureV1&&!view.slots[interaction.selectedSlot]?.inserted;
  }
  /** Keep withdrawn meshes resident at their accepted poses, outside the microscope display. */
  private presentParkedTools(){
    const surgeon=this.workspaceSettings?.operativeView==='surgeon';
    const interaction=this.surgicalInteraction;
    const live=!!interaction?.view?.episodeDisplay&&!interaction.preview;
    for(const {group} of this.surgicalSlots?.values()??[]){
      const parked=group.userData.parked===true;
      presentParkedTool(group,parked&&(!live||surgeon));
    }
    if(!this.instrumentsHidden)return;
    const hands=(interaction?.preview??interaction?.view)?.episodeDisplay?.hands;
    for(const [name,{group}] of this.surgicalSlots??[])if(!holdsTissue(hands?.[name]))group.visible=false;
  }
  /** A host head is a modeled engine scene whose layers declare provenance. */
  private hostScene(){return !!modeledAnatomy(this.volume)&&this.volume.compartments.some(layer=>layer.provenance);}
  /** Inspection cutaway through a host head: cap the cut with the owning layer and scan intensity. */
  private updateSectionCap(){
    const settings=this.workspaceSettings,microscope=settings?.microscope;
    const plane=settings?.operativeView==='surgeon'&&microscope?.inspectionCutaway&&this.extraClipPlanes?.length===1&&this.hostScene()?this.extraClipPlanes[0]:null;
    if(!plane&&!this.sectionCap)return;
    if(!this.sectionCap){this.sectionCap=new SectionCap();this.scene.add(this.sectionCap.mesh);}
    const interaction=this.surgicalInteraction,view=interaction?.view;
    const capability=!interaction?.preview&&!interaction?.playbackDisplay?.playing&&
      interaction?.materialSection?.identity.stateId===view?.stateId?interaction?.materialSection:undefined;
    const outward=(view?.operativeExposureV1?.exteriorNormalRas??[this.affine[0][2],this.affine[1][2],this.affine[2][2]]) as Point3;
    const previous=this.sectionCap.status;
    this.sectionCap.update(plane,this.volume,this.affine,new THREE.Vector3(...(microscope?.target??[0,0,0])),outward,
      view?.scene.regions??[],capability,()=>this.requestRender(),microscope?.fieldMm);
    if(this.sectionCap.status!==previous)this.canvas?.dispatchEvent(new CustomEvent('anatomy-material-section',{
      detail:{status:this.sectionCap.status,unboundVesselSamples:this.sectionCap.vascularCoverage?.unboundVesselSamples??0},
    }));
  }
  private readonly hostGroupCache=new WeakMap<EngineSurfaceReference,number[][]>();
  /** Region ids of the brain and head-wall groups, read from where each layer's cells sit in the undeformed owner grid. */
  private hostGroups(reference:EngineSurfaceReference):number[][] {
    let groups=this.hostGroupCache.get(reference);
    if(groups)return groups;
    const brain=new Set<number>(),head=new Set<number>(),{owner}=reference;
    for(const layer of this.volume.compartments){
      const kind=layer.displayKind??layer.kind??'',target=HOST_BRAIN_KINDS.has(kind)?brain:HOST_HEAD_KINDS.has(kind)?head:undefined;
      if(!target||layer.mask.length!==owner.length)continue;
      const votes=new Map<number,number>();let seen=0;
      for(let i=0;i<layer.mask.length&&seen<64;i++)if(layer.mask[i]&&owner[i]){votes.set(owner[i],(votes.get(owner[i])??0)+1);seen++;}
      const id=[...votes].sort((a,b)=>b[1]-a[1])[0]?.[0];
      if(id)target.add(id);
    }
    groups=[[...brain],[...head]];this.hostGroupCache.set(reference,groups);
    return groups;
  }
  private modelIdentity(value:object){let key=this.modelIdentities.get(value);if(!key){key=`tissue-${++this.modelIdentityCounter}`;this.modelIdentities.set(value,key);}return key;}
  private disposeSurfacePair(pair:SurfacePair){
    disposeObject(pair.mesh);if(pair.source!==pair.mesh.geometry)pair.source.dispose();if(pair.smooth!==pair.mesh.geometry&&pair.smooth!==pair.source)pair.smooth.dispose();
  }
  private retireSurface(layer:ViewerVolume['compartments'][number],retain=true){
    const mesh=this.surfaces.get(layer.name),geometry=this.surfaceGeometry.get(layer.name);
    this.surfaces.delete(layer.name);this.surfaceGeometry.delete(layer.name);if(!mesh||!geometry)return;
    this.anatomy.remove(mesh);const pair={mesh,...geometry},bytes=geometryBufferBytes([geometry.source,geometry.smooth])+layer.mask.byteLength;
    const rim=this.nativeRims?.get(mesh);
    if(rim){rim.release();this.nativeRims?.delete(mesh);retain=false;}
    if(!retain){this.disposeSurfacePair(pair);return;}
    const reference=modeledAnatomy(this.volume)?.surfaceReference;
    this.retiredSurfaces.push({layer:{name:layer.name,kind:layer.kind,mask:layer.surfaceMask??layer.mask},pair,bytes,partitionId:layer.cavity?this.modelIdentity(layer.cavity):reference?this.modelIdentity(reference):undefined});let total=this.retiredSurfaces.reduce((sum,e)=>sum+e.bytes,0);
    while(total>RETIRED_SURFACE_BUDGET_BYTES||this.retiredSurfaces.length>16){const old=this.retiredSurfaces.shift()!;total-=old.bytes;this.disposeSurfacePair(old.pair);}
  }
  private clearModelStage(){
    if(this.modelStage)for(const pair of this.modelStage.prepared.values())if(pair)this.disposeSurfacePair(pair);
    const stagedSource=this.modelStage?.sourceScene;
    if(stagedSource&&stagedSource!==this.sourceScene&&stagedSource!==this.parkedSource?.scene)stagedSource.dispose();
    this.modelStage=null;
  }
  private installedModelGeneration=0;
  private surgicalDisplayIdentity(volume:ViewerVolume,interaction:SurgicalInteraction|null,generation=this.installedModelGeneration){
    const view=interaction?.preview??interaction?.view;
    return {sourceCaseHash:volume.caseHash,displayIdentity:volume.displayIdentity,surgicalStateId:view?.stateId??null,sceneId:view?.scene?.sceneId??null,
      surgicalFrame:interaction?.recordedFrame??null,preview:!!interaction?.preview,modelGeneration:generation,sourceSurfaceGeneration:this.sourceSurfaceGeneration};
  }
  private stopSourceMotion(dispose=false){
    if(!this.requestedSourceMotion&&!dispose)return;
    this.requestedSourceMotion=undefined;
    this.sourceMotionPool?.preparation.dispose();
    this.sourceMotionPool=undefined;
  }
  /** Start only large registered updates. Camera and input continue on the installed view while
   * the current demand owns all preparation. No geometry worker can publish a frame. */
  private stageSourceMotion(next:ViewerVolume,interaction:SurgicalInteraction,sourceOnly:boolean):boolean {
    const scene=this.sourceScene,view=interaction.view,ordinary=this.ordinaryOpaqueMicroscope();
    const older=this.requestedSourceMotion;
    if(older&&older.scene===scene&&older.view===view&&older.next===next&&older.ordinary===ordinary&&sourceOnly){
      older.interaction=interaction;return true;
    }
    this.stopSourceMotion();
    if(!sourceOnly||!scene||scene.asset!==this.sourceAsset||!view||view===this.surgicalInteraction?.view||
      this.sourceRemaining||this.sourceFailed||typeof Worker==='undefined')return false;
    const requestedAt=performance.now();
    const candidate=scene.prepareVesselMotion?.(view,modeledAnatomy(next)?.surfaceReference?.owner,ordinary);
    if(!candidate)return false;
    if(this.modelStage){this.modelWorker?.terminate();this.modelWorker=null;this.modelWorkerStates.clear();this.clearModelStage();this.onSurfaceStatus(0);}
    const owner=candidate.plan.source.owner,regions=[...candidate.plan.source.vesselRegions].sort((a,b)=>a-b).join(',');
    if(this.sourceMotionPool?.scene!==scene||this.sourceMotionPool.owner!==owner||this.sourceMotionPool.regions!==regions){
      this.stopSourceMotion(true);this.sourceMotionPool={scene,owner,regions,preparation:new SourceMotionPreparation()};
    }
    const demand:RequestedSourceMotion={scene,view,next,interaction,ordinary,requestedAt,sourceGeneration:this.sourceSurfaceGeneration};
    this.requestedSourceMotion=demand;
    const shift=view.brainShiftV1;
    this.sourceMotionPool!.preparation.prepare(candidate.plan.source,candidate.plan,candidate.counts,analyticShift(shift)?shift:undefined).then(result=>{
      if(this.requestedSourceMotion!==demand||this.disposed||this.graphicsLost)return;
      this.requestedSourceMotion=undefined;
      if(scene!==this.sourceScene||scene.asset!==this.sourceAsset)return;
      const matches=ordinary===this.ordinaryOpaqueMicroscope()&&demand.sourceGeneration===this.sourceSurfaceGeneration;
      this.canvas?.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'source-motion-preparation',
        ...this.surgicalDisplayIdentity(next,demand.interaction),startedAt:requestedAt,ms:performance.now()-requestedAt,
        cookMs:result.cookMs,transferBytes:result.transferBytes,vessels:result.walls.length,staleAppearance:!matches}}));
      const motion:InstalledSourceMotion|undefined=matches?{scene,ordinary,vessels:{plan:candidate.plan,walls:result.walls},
        ...(result.grid===undefined?{}:{shift:{grid:result.grid}})}:undefined;
      this.installAcceptedSurgicalState(next,demand.interaction,sourceOnly,motion??false);
    },()=>{
      if(this.requestedSourceMotion!==demand||this.disposed||this.graphicsLost)return;
      this.stopSourceMotion(true);
      this.installAcceptedSurgicalState(next,demand.interaction,sourceOnly,false);
    });
    return true;
  }

  /** Admission is private/source-owned, never a user-provided timeline index.
   * Keep the prior complete state until labels, changed surfaces and tools can
   * commit in one task. The source MRI/context and unaffected meshes survive.
   * True admits a request (which may be pending); false leaves it failed. */
  installSurgicalState(next:ViewerVolume,interaction:SurgicalInteraction|null,allowSourceOnly=false):boolean {
    // Ordered motion can reach us directly before React commits its effect
    // for the *previous*, already credited unit. Replaying that effect used
    // to cancel a newer worker request and strand the outstanding credit.
    // This applies only to repeats within the same live native stream.
    const display=interaction?.view?.episodeDisplay;
    if(display&&interaction?.view?.nativeWorldV1&&interaction.onUnitInstalled&&!interaction.preview){
      const olderThan=(other?:SurgicalInteraction|null)=>{
        const prior=other?.view?.episodeDisplay;
        return other?.onUnitInstalled&&!other.preview&&prior?.episodeId===display.episodeId&&prior.revision>display.revision;
      };
      if(olderThan(this.pendingCorticalState?.interaction)||olderThan(this.modelStage?.interaction))return true;
      if(olderThan(this.surgicalInteraction))return false;
    }
    return this.installAcceptedSurgicalState(next,interaction,allowSourceOnly);
  }
  private installAcceptedSurgicalState(next:ViewerVolume,interaction:SurgicalInteraction|null,allowSourceOnly:boolean,
    preparedMotion?:InstalledSourceMotion|false):boolean {
    const requestedAt=performance.now(),sourceMotion=preparedMotion||undefined;
    const target=interaction?.preview??interaction?.view??null;
    const episode=target?.episodeDisplay;
    if(episode&&preparedMotion===undefined)measureEpisodeField('view-admission',requestedAt,
      {episodeId:episode.episodeId,revision:episode.revision});
    // React can recreate callback wrappers after reporting failure. Keep that
    // exact failed request stopped; an explicit new view/seek may retry it.
    if(this.failedModelState?.next===next&&this.failedModelState.target===target)return false;
    this.failedModelState=null;
    if(preparedMotion===undefined&&interaction?.view&&!interaction.preview&&!interaction.onUnitInstalled)this.showAcceptedPoses(interaction);
    try{
      const a=modeledAnatomy(this.volume),b=modeledAnatomy(next),owner=a?.source??this.volume,nextOwner=b?.source??next;
      if(owner!==nextOwner||next.mri!==this.volume.mri||next.caseHash!==this.volume.caseHash||
        next!==this.volume&&JSON.stringify([next.shape,next.affine,next.frame])!==JSON.stringify([this.volume.shape,this.volume.affine,this.volume.frame]))throw Error('Modeled display source changed without a new renderer');
      const smoothing=this.surfaceSmoothing!==false;
      const sourceOnly=allowSourceOnly&&!this.pendingFallbackFit&&!!b&&!!interaction?.practiceHud&&!!interaction.view?.operativeExposureV1&&
        !interaction.preview&&!interaction.view.planarBladeManeuver&&!interaction.readOnly;
      const sourceChange=!!this.sourceScene&&this.sourceScene.asset!==this.sourceAsset;
      this.pendingCorticalState=null;
      if(episode&&target&&(episode.corticalRevision||materialBoundaryOf(target)?.nativeCutFront)&&interaction&&this.sourceScene&&!sourceChange&&
        !this.sourceScene.prepareCorticalBand(target,this.checkNativeFence)){
        this.stopSourceMotion();
        this.pendingCorticalState={next,interaction,sourceOnly:allowSourceOnly};
        this.requestRender();
        return true;
      }
      this.checkNativeFence?.();
      const staged=this.modelStage;
      const sameStage=staged?.next===next&&staged.smoothing===smoothing&&staged.sourceAsset===this.sourceAsset&&staged.sourceOnly===sourceOnly;
      const stagedView=staged?.interaction?.preview??staged?.interaction?.view??null;
      if(sameStage&&stagedView===target){staged.interaction=interaction;return true;}
      if(preparedMotion===undefined){
        if(interaction&&this.stageSourceMotion(next,interaction,sourceOnly))return true;
        if(!interaction)this.stopSourceMotion();
      }
      const missingFallbacks=!!this.omittedModelLayers?.size&&(!sourceOnly||sourceChange);
      if(sameStage&&!staged.sourceMotion){staged.interaction=interaction;return true;}
      if(next===this.volume&&!this.modelStage&&!missingFallbacks&&!(smoothing&&([...this.surfaceGeometry.values()].some(pair=>pair.smoothingPrepared===false)||next.compartments.some(layer=>this.needsLevel(layer,interaction))))){
        if(this.sourceFailed&&interaction?.view)throw Error('source surfaces are unavailable');
        if(this.sourceRemaining>0&&interaction?.view){this.initialSurgicalInteraction=interaction;return true;}
        this.setSurgical(interaction,sourceMotion);this.queueSurgicalPublication(interaction);return true;
      }
      // A blocked extraction cannot consume cancellation messages. Replacing
      // its sole worker discards the obsolete job and all of its resident cells.
      if(this.modelStage){this.modelWorker?.terminate();this.modelWorker=null;this.modelWorkerStates.clear();this.clearModelStage();}
      // An accepted tool-only state may still be waiting behind a GPU fence.
      // Restore the published tools/effects while a newer tissue state prepares.
      // An ordered native unit on screen is complete and newer than the published one: it stays until its successor is ready.
      const orderedUnit=!!target?.nativeWorldV1&&!!interaction?.onUnitInstalled&&!interaction.preview&&!useReference('native-timer-only');
      if(this.pendingSurgicalPublication){this.pendingSurgicalPublication=null;if(!orderedUnit)this.setSurgical(this.publishedSurgicalInteraction);}
      ++this.sourceSurfaceGeneration;this.worker.terminate();this.sourceWorkerActive=false;this.sourceRemaining=0;this.initialSurgicalInteraction=null;
      const sameLayout=!!a&&!!b&&a.mappingKey===b.mappingKey&&!next.labelSets&&!this.volume.labelSets&&this.labelTexture.image.data?.length===next.mri.length*4&&
        this.labelCodes.slice(0,next.compartments.length).every(([,code])=>code<0)&&
        next.compartments.length===this.volume.compartments.length&&next.compartments.every((l,i)=>l.name===this.volume.compartments[i].name&&l.kind===this.volume.compartments[i].kind);
      const candidates=sameLayout?modeledCandidates(a!,b!):null;
      const omitted=new Set<string>();
      const stage:ModelStage={generation:++this.modelGeneration,next,interaction,sourceMotion,prepared:new Map(),jobs:[],pack:!sameLayout,changedLayers:0,changedIndices:0,
        initialMapping:!a&&!!b&&!b.modifiedIndices.length,smoothing,requestedAt,sourceAsset:this.sourceAsset,sourceOnly,omitted};
      this.modelStage=stage;
      if(sourceOnly){
        stage.sourceScene=!sourceChange&&this.sourceScene&&a?.mappingKey===b?.mappingKey
          ?this.sourceScene:this.buildSourceScene(next,interaction?.view);
      }else if(sourceChange)stage.sourceScene=null;
      const partitionId=b?.surfaceReference?this.modelIdentity(b.surfaceReference):undefined;
      for(const layer of next.compartments){
        const old=this.volume.compartments.find(l=>l.name===layer.name);
        if(stage.sourceScene?.replaced.has(layer.name)){
          omitted.add(layer.name);
          if(this.preparedSourceLayers.has(layer.name))stage.prepared.set(layer.name,null);
          continue;
        }
        const vessel=b?.vesselSurfaces?.get(layer.name),oldVessel=a?.vesselSurfaces?.get(layer.name);
        if(vessel){
          if(vessel===oldVessel&&this.preparedSourceLayers.has(layer.name))continue;
          const buffers=prepareOperativeVessel(vessel);
          const pair=buffers.positions.length?this.makeSurface(layer,buffers,false):null;
          if(buffers.positions.length&&!pair)throw Error('Invalid operative vessel surface');
          stage.prepared.set(layer.name,pair);stage.changedLayers++;
          this.canvas.dispatchEvent(new CustomEvent('anatomy-surface',{bubbles:true,detail:{name:layer.name,diagnostics:buffers.diagnostics,qa:layer.qa,empty:!pair}}));
          continue;
        }
        const needsLevel=smoothing&&this.needsLevel(layer,interaction);
        const needsSmoothing=needsLevel||smoothing&&this.surfaceGeometry.get(layer.name)?.smoothingPrepared===false;
        const mesh=this.surfaces.get(layer.name),rim=mesh&&this.nativeRims?.get(mesh);
        if(rim&&!sourceChange&&!needsSmoothing&&layer.kind==='tumor'&&rim.scene===this.sourceScene&&
          rim.episode===episode?.episodeId&&materialBoundaryOf(target)?.nativeCutFront&&materialBoundaryEnabled())continue;
        let indices:Uint32Array|undefined,values:Uint8Array|undefined;
        if(!rim&&!oldVessel&&a?.surfaceReference===b?.surfaceReference&&old&&old.kind===layer.kind&&this.preparedSourceLayers.has(layer.name)){
          if(old.cavity===layer.cavity&&(old.surfaceMask??old.mask)===(layer.surfaceMask??layer.mask)&&!old.labelSet&&!layer.labelSet&&!needsSmoothing)continue;
          if(candidates&&!old.surfaceMask&&!layer.surfaceMask){const changed=candidates.filter(i=>old.mask[i]!==layer.mask[i]);if(!changed.length&&!needsSmoothing&&old.cavity===layer.cavity)continue;indices=Uint32Array.from(changed);values=Uint8Array.from(changed,i=>layer.mask[i]);stage.changedIndices+=changed.length;}
        }
        stage.changedLayers++;
        const retired=this.retiredSurfaces.findIndex(e=>e.partitionId===(layer.cavity?this.modelIdentity(layer.cavity):partitionId)&&e.layer.name===layer.name&&e.layer.kind===layer.kind&&e.layer.mask===(layer.surfaceMask??layer.mask)&&(!smoothing||e.pair.smoothingPrepared!==false)&&(!needsLevel||e.pair.level));
        if(retired>=0){stage.prepared.set(layer.name,this.retiredSurfaces.splice(retired,1)[0].pair);continue;}
        const cached=!layer.labelSet&&!needsLevel?cachedSurface(layer.surfaceMask??layer.mask,this.affine,layer.kind,next.shape,smoothing,layer.cavity??b?.surfaceReference,this.displayNormalPasses(layer)):undefined,s=b?.surfaceReference?undefined:layer.surface;
        const buffers=cached??(s?{positions:s.source,normals:s.sourceNormals,smoothPositions:s.positions,smoothNormals:s.normals,indices:s.indices}:undefined);
        if(buffers){const pair=buffers.positions.length?this.makeSurface(layer,buffers,!interaction?.readOnly):null;if(buffers.positions.length&&!pair)throw Error('Invalid prepared modeled surface');stage.prepared.set(layer.name,pair);}
        else stage.jobs.push({layer,indices,values});
      }
      for(const old of this.volume.compartments)if(!next.compartments.some(l=>l.name===old.name)){stage.prepared.set(old.name,null);stage.changedLayers++;}
      if(candidates){
        const indices:number[]=[],values:number[]=[],current=this.labelTexture.image.data as Uint8Array;
        const row=[0,0,0,0];
        for(const index of candidates){
          row.fill(0);
          for(let i=0;i<next.compartments.length;i++){
            const [channel,flag]=this.labelCodes[i];
            if(flag>=0)throw Error('Modeled label layout requires independent source masks');
            if(maskCell(next.compartments[i],index))row[channel]|=-flag;
          }
          const offset=index*4;
          if(row[0]!==current[offset]||row[1]!==current[offset+1]||row[2]!==current[offset+2]||row[3]!==current[offset+3]){
            indices.push(index);values.push(...row);
          }
        }
        stage.patch={indices:Uint32Array.from(indices),values:Uint8Array.from(values)};
      }else if(next.packedLabels){stage.packed=next.packedLabels;stage.pack=false;}
      this.canvas?.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'modeled-state-admission',...this.surgicalDisplayIdentity(next,interaction,stage.generation),
        startedAt:requestedAt,ms:performance.now()-requestedAt,changedLayers:stage.changedLayers,changedIndices:stage.changedIndices,workerJobs:stage.jobs.length+Number(stage.pack),
        sourceCoveredModelLayers:[...omitted]}}));
      if(this.modelStage!==stage)return true;
      this.onSurfaceStatus(stage.jobs.length+Number(stage.pack));
      this.sendModelJob();
      // Nothing is left to prepare: commit now, beside the frame on the GPU, not at the start of the next one.
      if(orderedUnit&&stage.ready&&this.modelStage===stage&&!this.rendering&&!this.graphicsLost&&!this.anatomyExport)this.commitModelStage(stage);
      return true;
    }catch(cause){this.failModelStage(cause instanceof Error?cause.message:String(cause),interaction,next);return false;}
    finally{
      // One synchronous slice, never the wait for the cortical or vessel worker.
      if(episode&&tracingPage())measureEpisodeField('page-prepare',requestedAt,{episodeId:episode.episodeId,revision:episode.revision});
    }
  }
  private failModelStage(message:string,interaction=this.modelStage?.interaction??null,next=this.modelStage?.next){
    if(next)this.failedModelState={next,target:interaction?.preview??interaction?.view??null};
    // The previous accepted state stays drawn, including its instruments.
    if(this.surgicalInteraction?.view&&!this.surgicalInteraction.preview)this.showAcceptedPoses(this.surgicalInteraction,true);
    this.pendingFallbackFit=undefined;
    this.modelWorker?.terminate();this.modelWorker=null;this.modelWorkerStates.clear();this.clearModelStage();this.onSurfaceStatus(0);
    const detail=`Modeled display retained its previous accepted state: ${message}`;
    if(interaction?.onDisplayError)interaction.onDisplayError(interaction.preview??interaction.view,detail);
    else this.onError(detail);
    this.requestRender();
  }
  private sendModelJob(){
    const stage=this.modelStage;if(!stage)return;
    const job=stage.jobs.shift();if(!job&&!stage.pack){stage.ready=true;this.requestRender();return;}
    if(!this.modelWorker){this.modelWorker=modeledSurfaceWorker();this.displayWork.modelWorkerBuilds++;}
    const worker=this.modelWorker;
    worker.onerror=()=>{
      if(this.disposed||this.modelWorker!==worker)return;
      if(this.modelStage!==stage){
        // An idle worker can fail after its last successful response. Release
        // its lost resident state; the next request admits a fresh worker.
        if(!this.modelStage){worker.terminate();this.modelWorker=null;this.modelWorkerStates.clear();}
        return;
      }
      this.failModelStage('surface worker failed');
    };
    let requestStarted=0;
    worker.onmessage=(event:MessageEvent<PreparedDisplaySurface&{jobId:number;layerId:string;identity:string;resident?:Array<{layerId:string;identity:string}>;work?:Record<string,unknown>;task?:'pack';packed?:{data:Uint8Array;codes:Array<[number,number]>};error?:string}>)=>{
      if(this.disposed||this.modelStage!==stage||event.data.jobId!==stage.generation)return;
      if(event.data.error){this.failModelStage(event.data.error);return;}
      const receivedAt=performance.now(),requestToResultMs=receivedAt-requestStarted;
      if(event.data.task==='pack'){
        const packed=event.data.packed;if(!packed||packed.data.length!==stage.next.mri.length*4){this.failModelStage('invalid modeled label buffers');return;}stage.packed=packed;
        this.displayWork.workerResultTransferBytes+=packed.data.byteLength;
        this.canvas.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'modeled-label-packing',...this.surgicalDisplayIdentity(stage.next,stage.interaction,stage.generation),
          startedAt:requestStarted,requestToResultMs,resultTransferBytes:packed.data.byteLength}}));
      }else{
        const layer=stage.waiting;if(!layer||layer==='pack'||layer.name!==event.data.layerId){this.failModelStage('unexpected modeled surface');return;}
        const buffers=event.data;if(!buffers.positions||!buffers.normals||buffers.positions.length!==buffers.normals.length||
          (buffers.smoothingPrepared!==false)!==stage.smoothing||
          (stage.smoothing&&(!buffers.smoothPositions||!buffers.smoothNormals||(!buffers.smoothIndices&&buffers.smoothPositions.length!==buffers.positions.length)||buffers.smoothNormals.length!==buffers.smoothPositions.length))){this.failModelStage('inconsistent modeled surface buffers');return;}
        const level=stage.smoothing&&this.wantsLevel(layer,stage.interaction);
        // The cache knows only the cells, which Rehearse draws on its own outline.
        if(!level)retainSurface(layer.surfaceMask??layer.mask,this.affine,layer.kind,buffers,stage.next.shape,layer.cavity??modeledAnatomy(stage.next)?.surfaceReference);
        const pair=buffers.positions.length?this.makeSurface(layer,buffers,!stage.interaction?.readOnly):null;if(buffers.positions.length&&!pair){this.failModelStage('invalid modeled surface');return;}
        if(pair)pair.level=level;
        const mainThreadBuildMs=performance.now()-receivedAt;
        const resultTransferBytes=[buffers.positions,buffers.normals,buffers.indices,buffers.smoothPositions,buffers.smoothNormals,buffers.smoothIndices].reduce((sum,a)=>sum+(a?.byteLength??0),0);
        this.displayWork.workerResultTransferBytes+=resultTransferBytes;
        stage.prepared.set(layer.name,pair);this.modelWorkerStates=new Map((event.data.resident??[]).map(e=>[e.layerId,e.identity]));
        this.canvas.dispatchEvent(new CustomEvent('anatomy-surface',{bubbles:true,detail:{name:layer.name,diagnostics:buffers.diagnostics,qa:layer.qa,empty:!buffers.positions.length}}));
        const work=event.data.work;this.displayWork.modelRemeshedLayers++;this.displayWork.modelRemeshedChunks+=Number(work?.remeshedChunks??0);
        this.canvas.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'modeled-surface-preparation',name:layer.name,...work,...this.surgicalDisplayIdentity(stage.next,stage.interaction,stage.generation),
          startedAt:requestStarted,requestToResultMs,mainThreadBuildMs,resultTransferBytes,displayNormalsMs:buffers.displayNormalsMs??0,vertices:buffers.positions.length/3,triangles:buffers.indices.length/3}}));
      }
      if(this.modelStage!==stage)return;
      stage.waiting=undefined;this.onSurfaceStatus(stage.jobs.length+Number(stage.pack));this.sendModelJob();
    };
    requestStarted=performance.now();
    if(job){
      stage.waiting=job.layer;const oldLayer=this.volume.compartments.find(l=>l.name===job.layer.name),previousIdentity=oldLayer?this.modelIdentity(oldLayer.surfaceMask??oldLayer.mask):'',identity=this.modelIdentity(job.layer.surfaceMask??job.layer.mask),incremental=job.indices&&this.modelWorkerStates.get(job.layer.name)===previousIdentity;
      const request:IncrementalSurfaceRequest={jobId:stage.generation,layerId:job.layer.name,previousIdentity,identity,shape:stage.next.shape,affine:this.affine,kind:job.layer.kind,retainChunks:!stage.initialMapping,smooth:stage.smoothing,
        displayNormalPasses:this.displayNormalPasses(job.layer),partition:this.partitionRequest(worker,modeledAnatomy(stage.next)?.surfaceReference,stage.smoothing,job.layer)};
      if(incremental){request.indices=job.indices;request.values=job.values;this.displayWork.workerInputTransferBytes+=job.indices!.byteLength+job.values!.byteLength;worker.postMessage(request,[job.indices!.buffer,job.values!.buffer]);}
      else {request.mask=job.layer.surfaceMask??materializeLayerMask(stage.next,job.layer);this.displayWork.workerInputCloneBytes+=request.mask.byteLength;worker.postMessage(request);}
    }else{
      stage.pack=false;stage.waiting='pack';
      this.displayWork.workerInputCloneBytes+=stage.next.compartments.reduce((sum,l)=>sum+l.mask.byteLength,0);
      worker.postMessage({task:'pack',jobId:stage.generation,volume:{shape:stage.next.shape,compartments:stage.next.compartments.map(({name,mask,labelSet,labelValue})=>({name,mask,labelSet,labelValue})),labelSets:stage.next.labelSets}});
    }
  }
  private commitModelStage(stage:ModelStage){
    if(this.disposed||this.modelStage!==stage)return;
    const startedAt=performance.now();
    const oldVolume=this.volume;
    const oldLabels=this.labelTexture;
    const replacement=stage.packed&&stage.packed.data.length!==oldLabels.image.data?.length
      ?anatomyLabelTexture(stage.packed.data,stage.next.shape):null;
    // Native pre-mapping pairs do not match modeled baseline/undo masks. Keep
    // their CPU surface cache for source restoration, but release GPU/BVH here.
    for(const [name,pair]of stage.prepared){const old=oldVolume.compartments.find(l=>l.name===name);if(old)this.retireSurface(old,!stage.initialMapping);
      if(stage.omitted?.has(name))this.preparedSourceLayers.delete(name);else this.preparedSourceLayers.add(name);
      if(pair){pair.mesh.geometry=this.surfaceSmoothing?pair.smooth:pair.source;pair.mesh.visible=this.visible[name]!==false;this.surfaceGeometry.set(name,{source:pair.source,smooth:pair.smooth,smoothingPrepared:pair.smoothingPrepared,level:pair.level});this.surfaces.set(name,pair.mesh);this.anatomy.add(pair.mesh);this.scenarios?.syncSurfaces(this.scenarioSurfaces(),this.affine);}}
    this.volume=stage.next;this.motionVolume=undefined;this.installedModelGeneration=stage.generation;
    this.omittedModelLayers=stage.omitted;
    const swapSource=stage.sourceScene!==undefined&&stage.sourceScene!==this.sourceScene;
    if(swapSource)this.attachSourceScene(stage.sourceScene??undefined,oldVolume);
    if(stage.packed){
      if(replacement)this.labelTexture=replacement;
      else this.labelTexture.image.data=stage.packed.data;
      this.labelCodes=stage.packed.codes;
    }
    if(stage.patch){const data=this.labelTexture.image.data as Uint8Array;stage.patch.indices.forEach((index,i)=>data.set(stage.patch!.values.subarray(i*4,i*4+4),index*4));}
    const labelUpload=this.labelTextureUpdates.update(this.renderer,this.labelTexture,this.volume.shape,stage.patch,!!stage.packed);
    const bits=this.volume.compartments.reduce((value,layer,i)=>value|(this.visible[layer.name]!==false?1<<i:0),0);
    this.materials().forEach(shader=>{if(replacement)shader.uniforms.uLabels.value=replacement;
      shader.uniforms.uLayerCount.value=this.volume.compartments.length;this.labelCodes.forEach((code,i)=>shader.uniforms.uLayerCodes.value[i].set(...code));
      shader.uniforms.uVisibleBits.value=bits;this.volume.compartments.forEach((layer,i)=>shader.uniforms.uLayerEnabled.value[i]=this.visible[layer.name]!==false?1:0);});
    this.scanVolume.setLayers(this.volume.compartments,this.labelCodes,this.volume.labelSets);this.appearanceSignature=null;this.visibilitySignature=null;this.setWorkspaceSettings(this.workspaceSettings);
    if(replacement)oldLabels.dispose();
    if(stage.changedLayers||stage.patch?.indices.length||stage.packed)this.engineTrace.mark('geometry');
    this.modelStage=null;this.displayWork.modelCommits++;this.onSurfaceStatus(0);this.setSurgical(stage.interaction,stage.sourceMotion);this.requestRender();
    if(swapSource)this.afterSourceSceneChange();
    const fit=this.pendingFallbackFit;this.pendingFallbackFit=undefined;
    if(fit){this.fitCamera(fit.mode,fit.preset);this.onCameraChange?.(this.getCameraState());}
    // The same engine view may change from registered to fallback geometry.
    // Only a fence from this installation may certify the new representation.
    this.lastSubmittedSurgicalView=null;
    this.queueSurgicalPublication(stage.interaction);
    this.canvas?.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'modeled-state-install',...this.surgicalDisplayIdentity(stage.next,stage.interaction,stage.generation),
      startedAt,ms:performance.now()-startedAt,requestToInstallMs:performance.now()-stage.requestedAt,changedLayers:stage.changedLayers,changedIndices:stage.changedIndices,labelUpload}}));
  }

  private materials(): THREE.ShaderMaterial[] {
    return [
      this.sourcePlane.material,
      ...Array.from(this.slices.values(), (slice) => slice.material),
    ];
  }

  update(
    cursor: Point3,
    visible: Record<string, boolean>,
    opacity: number,
    routes: ViewerRoute[],
    cameraMode: "anatomy" | "instruments",
  ): void {
    const cursorChanged = cursor.some((value, axis) => value !== this.cursor[axis]);
    const visibilitySignature = [...this.volume.compartments.map(layer=>layer.name),...(this.volume.tractography??[]).map(tract=>tract.id)].map(name=>visible[name]!==false?'1':'0').join('');
    const visibilityChanged = visibilitySignature !== this.visibilitySignature;
    if(visibilityChanged&&this.visibilitySignature!=null){this.beginInteraction();this.endInteraction();}
    const nextOpacity = Math.max(0, Math.min(1, opacity));
    const opacityChanged = nextOpacity !== this.opacity;
    this.visible = visible;
    this.opacity = nextOpacity;
    if (visibilityChanged) {
      this.exposure?.appearance(this.volume,this.workspaceSettings,name=>this.surfaceVisible(name));
      this.visibilitySignature = visibilitySignature;
      this.scanVolume.labels(this.labelTexture,visible,this.workspaceSettings,this.extraClipPlanes);
      let bits = 0;
      this.volume.compartments.forEach((layer, index) => {
        if (visible[layer.name] !== false) bits |= 1 << index;
        const mesh = this.surfaces.get(layer.name);
        if (mesh) mesh.visible = this.surfaceVisible(layer.name);
      });
      for (const group of [this.replayGroup, this.pendingReplayGroup])
        group?.children.forEach(mesh => this.applyReplaySurfaceAppearance(mesh));
      this.materials().forEach(shader => {
        shader.uniforms.uVisibleBits.value = bits;
        this.volume.compartments.forEach((layer,i) => { shader.uniforms.uLayerEnabled.value[i] = visible[layer.name] !== false ? 1 : 0; });
      });
      this.applyTractAppearance();
      this.applyVesselTraceAppearance();
      this.applySourceAppearance();
    }
    if (cursorChanged) {
      this.cursor = [...cursor];
      this.materials().forEach(shader => shader.uniforms.uCursor.value.set(...cursor));
      this.cursorObject.position.set(...cursor);
      this.updateSourcePlane();
    }
    if (opacityChanged) this.materials().forEach(shader => { shader.uniforms.uOverlay.value = this.opacity; });
    const signature = JSON.stringify(routes);
    const routesChanged = signature !== this.routeSignature;
    if (routesChanged) {
      this.routeSignature = signature;
      this.updateRoutes(routes);
    }
    const modeChanged = cameraMode !== this.mode;
    if (modeChanged) {
      this.mode = cameraMode;
      if(!this.cameraRestored)this.fitCamera(cameraMode);
    }
    if (cursorChanged || visibilityChanged || opacityChanged || routesChanged || modeChanged) this.requestRender();
  }

  setWindow(low: number, high: number): void {
    if (!Number.isFinite(low) || !Number.isFinite(high) || high <= low) return;
    this.materials().forEach((shader) =>
      shader.uniforms.uWindow.value.set(low, high),
    );
    this.requestRender();
  }

  setResultInspection(element:HTMLElement|null,parts:ViewerWorkspaceSettings['resultInspection'],camera:ViewerCameraState|null|undefined,save:(pose:ViewerCameraState)=>void) {
    if(this.resultInspection&&this.resultInspection.element!==element){this.resultInspection.dispose();this.resultInspection=null;}
    if(element&&parts){
      this.resultInspection??=new ResultInspectionScene(element,()=>this.requestRender(false),save);
      this.resultInspection.configure(parts,camera);
    }
    this.requestRender(false);
  }
  fitResultInspection(){this.resultInspection?.requestFit();this.requestRender(false);}

  setVesselSlabContext(slab?:{axis:number; min:number; max:number; prior:ViewerCutaway}):void {
    if(!slab){
      if(!this.vesselSlabContext)return;
      this.vesselSlabContext.dispose();
      this.vesselSlabContext=undefined;
    }else{
      const bounds=usesPatientCutaway(this.workspaceSettings,!!this.patientClipBounds)?this.patientClipBounds!:this.sourceClipBounds??this.bounds;
      const cut=clippingForBounds(slab.prior.clipping,bounds), planes=extraCutawayPlanes(slab.prior);
      if(cut.enabled){
        const normal=new THREE.Vector3().setComponent({x:0,y:1,z:2}[cut.axis],cut.flipped?-1:1);
        planes.push(new THREE.Plane(normal,cut.flipped?cut.value:-cut.value));
      }
      this.vesselSlabContext??=new VesselSlabContext();
      this.vesselSlabContext.configure(slab.axis,slab.min,slab.max,planes);
    }
    this.requestRender(false);
  }

  private visibleVesselSlabContext():VesselSlabContext|undefined {
    const context=this.vesselSlabContext;
    if(!context||!this.anatomy.visible||this.replayActive||this.passiveActive||this.vesselInspectionFocus||
        this.workspaceSettings.operativeView==='surgeon')return undefined;
    const surfaces=this.volume.compartments.flatMap(layer=>{
      const mesh=this.surfaces.get(layer.name);
      return surfaceKind(layer.kind)==='vessel'&&mesh?.material instanceof THREE.MeshStandardMaterial
        ?[mesh as THREE.Mesh<THREE.BufferGeometry,THREE.MeshStandardMaterial>]:[];
    });
    return context.update(surfaces)?context:undefined;
  }

  setWorkspaceSettings(settings: ViewerWorkspaceSettings,inspectLesionOverlap=false): void {
    if(this.workspaceSettings?.showOrientationGuide!==settings.showOrientationGuide)this.requestRender(false);
    const depthWasEnabled = this.workspaceSettings?.vesselDepthSeparation !== false;
    if (depthWasEnabled !== (settings.vesselDepthSeparation !== false)) this.requestRender(false);
    this.workspaceSettings = settings;
    this.overlapLesion=inspectLesionOverlap?mixedVesselLesion(this.volume,settings)?.name:undefined;
    this.updateFieldAppearance();
    if(this.surgicalGhost){
      const interaction=this.surgicalInteraction;
      this.surgicalGhost.visible=!!interaction&&!interaction.readOnly&&!this.parkedGhost(interaction)&&
        (interaction.mode!=='navigate'||(!interaction.practiceHud&&settings.operativeView!=='surgeon'));
    }
    const surgeon=settings.operativeView==='surgeon'&&settings.microscope;
    if(this.scene){
      this.scene.environmentIntensity=surgeon?.25:1;
      for(const object of this.scene.children){
        if(object instanceof THREE.HemisphereLight)object.intensity=surgeon?.2:.65;
        if(object instanceof THREE.DirectionalLight&&object.name==='anatomy:key')object.intensity=surgeon?.3:2;
        if(object instanceof THREE.DirectionalLight&&object.name==='anatomy:rim')object.intensity=surgeon?.1:.75;
      }
    }
    if(this.camera){
      const fov=surgeon?microscopeFov(surgeon):34;
      if(this.camera.fov!==fov){this.camera.fov=fov;this.camera.updateProjectionMatrix();this.requestRender();}
    }
    if(this.scene&&surgeon&&!this.operativeLight){
      this.operativeLight=new THREE.DirectionalLight(0xfff3e5,0);this.operativeLight.name='operative:lamp';
      this.operativeLight.shadow.mapSize.set(1024,1024);this.operativeLight.shadow.bias=-.0002;this.operativeLight.shadow.normalBias=.04;
      this.scene.add(this.operativeLight,this.operativeLight.target);
    }
    // Hardware depth comparison with linear filtering, sampled on a rotated disc of `shadow.radius` texels.
    if(this.renderer?.shadowMap){this.renderer.shadowMap.enabled=!!surgeon;this.renderer.shadowMap.type=THREE.PCFShadowMap;}
    if(this.operativeLight){
      this.operativeLight.castShadow=!!surgeon;
      this.operativeLight.shadow.radius=2;
    }
    if(this.operativeLight){this.operativeLight.intensity=surgeon?surgeon.light:0;this.updateOperativeLight();}
    if(this.panes?.anatomy)this.panes.anatomy.dataset.operativeView=surgeon?'surgeon':'external';
    const framingSignature=JSON.stringify(settings.sliceFraming);
    if(framingSignature!==this.sliceFramingSignature){this.sliceFramingSignature=framingSignature;this.requestRender();}
    // Camera persistence and toolbar/layout choices do not change anatomy
    // materials. Compare values so cloned or in-place edited settings work too.
    const signature = JSON.stringify([settings.layerOpacity, settings.layerColor,
      settings.clipping, settings.clipBox, settings.obliqueClip,
      settings.fusion?.opacity, settings.volumeRendering,settings.skullMode,settings.sliceOverlay,settings.contextStyle,settings.presentation,settings.sourcedVesselContext,settings.operativeView,settings.microscope?.inspectionTransparency,settings.microscope?.inspectionCutaway,settings.microscope?.tissueStyle,settings.vesselShading,this.overlapLesion,unassisted()]);
    if (signature === this.appearanceSignature) return;
    if(this.appearanceSignature!=null){this.beginInteraction();this.endInteraction();}
    this.appearanceSignature = signature;
    const operativeOcclusion=settings.operativeView==='surgeon'&&!settings.microscope?.inspectionCutaway;
    const clipBounds=usesPatientCutaway(settings,!!this.patientClipBounds)?this.patientClipBounds!:this.sourceClipBounds??this.bounds;
    const clipping = clippingForBounds(operativeOcclusion?undefined:settings.clipping,clipBounds);
    const normal = new THREE.Vector3();
    normal.setComponent({x:0,y:1,z:2}[clipping.axis],clipping.flipped ? -1 : 1);
    this.clipPlane = clipping.enabled ? new THREE.Plane(normal,clipping.flipped ? clipping.value : -clipping.value) : null;
    // A displayed acquisition at an explicit cut is the front section image.
    // Its real depth terminates scalar rays, so retained volume behind it
    // cannot veil the diagnostic texture. Uncut reference planes stay translucent.
    if(this.sourcePlane)this.sourcePlane.material.depthWrite=clipping.enabled;
    this.extraClipPlanes=operativeOcclusion?[]:extraCutawayPlanes(settings);
    this.volume.compartments.forEach((layer,index)=>{
      const appearance=layerAppearance(layer.name,layer.color,settings,layer.displayKind??layer.kind);
      const mesh=this.surfaces.get(layer.name);
      if(mesh){
        mesh.userData.cranialBoundary=this.cranialBoundary(layer,settings,mesh.userData.vesselCortexSource);
        if(mesh.userData.corticalSignalEnabled)mesh.userData.corticalSignalEnabled.value=this.showCorticalSignal(mesh);
        mesh.visible=this.surfaceVisible(layer.name);
        const material=mesh.material as THREE.MeshStandardMaterial;
        material.color.set(appearance.color);material.opacity=appearance.opacity;
        setNativeContextLighting(material,this.surfaceSmoothing && settings.operativeView !== 'surgeon');
        applyOperativeSurface(material,layer.displayKind??layer.kind,settings);
        const operativeVessel=modeledAnatomy(this.volume)?.vesselSurfaces?.has(layer.name);
        if(operativeVessel&&settings.layerColor?.[layer.name])material.color.set(appearance.color);
        if(operativeVessel&&mesh.userData.tubeWall){applyWetVesselFinish(material);if(!settings.layerColor?.[layer.name])applyTubeVesselColor(mesh,mesh.userData.vesselClasses);}
        if(surfaceKind(layer.kind)==='vessel'&&!operativeVessel){
          if(this.volume.displayIdentity)applyCtaVesselFinish(material,ctaDisplayKind(layer),settings,this.volume.modality);
          if(layer.surface)setVesselDepthAppearance(material,settings,layer,this.vesselLabelGrid(index));
        }
        applySourceContextMaterial(material,settings.contextStyle==='shell'&&CONTEXT_SURFACES.has(layer.displayKind??layer.kind??''),
        ['bone','skull'].includes(layer.kind??''));
        const transparent = appearance.opacity < 1;
        if (material.transparent !== transparent) {
          material.transparent = transparent;
          material.needsUpdate = true;
        }
        material.depthWrite = !transparent;
        material.clippingPlanes=[...this.extraClipPlanes,...(this.clipPlane ? [this.clipPlane] : [])];
      }
      this.materials().forEach(shader=>{
        shader.uniforms.uColors.value[index].set(appearance.color).convertLinearToSRGB();
        shader.uniforms.uLayerOpacities.value[index]=appearance.opacity;
      });
    });
    // Derived residuals and explicitly colored effects follow cutaway changes
    // even while the worker is preparing the rest of the snapshot.
    for (const group of [this.replayGroup, this.pendingReplayGroup])
      group?.children.forEach(mesh => this.applyReplaySurfaceAppearance(mesh));
    this.exposure?.appearance(this.volume,settings,name=>this.surfaceVisible(name));
    this.presentParkedTools();
    this.clipSurgicalFieldEffects();
    this.materials().forEach(shader=>{
      shader.uniforms.uSliceContours.value=settings.sliceOverlay==='contour'?1:0;
      if(shader.uniforms.uSourceOnly)shader.uniforms.uSourceOnly.value=unassisted()?1:0;
      shader.uniforms.uClipEnabled.value=clipping.enabled ? 1 : 0;
      shader.uniforms.uClipPlane.value.set(normal.x,normal.y,normal.z,clipping.flipped ? clipping.value : -clipping.value);
      if(shader.uniforms.uExtraClipCount){
        shader.uniforms.uExtraClipCount.value=this.extraClipPlanes.length;
        this.extraClipPlanes.forEach((plane,i)=>shader.uniforms.uExtraClips.value[i].set(plane.normal.x,plane.normal.y,plane.normal.z,plane.constant));
      }
      shader.uniforms.uFusionOpacity.value=Number.isFinite(settings.fusion?.opacity) ? Math.max(0,Math.min(1,settings.fusion!.opacity)) : .5;
    });
    this.scanVolume?.configure(settings.volumeRendering,this.volumeModality,this.clipPlane,this.balanceTofContext(settings));
    this.scanVolume.labels(this.labelTexture,this.visible,settings,this.extraClipPlanes);
    this.applyTractAppearance();
    this.applyVesselTraceAppearance();
    this.applyStructureHighlight();
    this.applySourceAppearance();
    this.requestRender();
  }

  private applyTractAppearance():void {
    (this.volume.tractography??[]).forEach((tract,index)=>{
      const lines=this.tractObjects?.get(tract.id);if(!lines)return;
      const appearance=layerAppearance(tract.id,tractColor(index),this.workspaceSettings,'tract');
      lines.visible=this.visible[tract.id]!==false;
      lines.material.color.set(appearance.color);
      lines.material.opacity=this.selectedStructure&&this.tractObjects.has(this.selectedStructure)&&this.selectedStructure!==tract.id?appearance.opacity*.35:appearance.opacity;
      if(this.selectedStructure===tract.id)lines.material.color.lerp(new THREE.Color('#ffffff'),.15);
      lines.material.clippingPlanes=[...this.extraClipPlanes,...(this.clipPlane?[this.clipPlane]:[])];
      lines.material.needsUpdate=true;
      lines.renderOrder=this.selectedStructure===tract.id?3:0;
    });
  }

  private applyVesselTraceAppearance():void {
    const line=this.vesselTrace;
    const focus=modeledAnatomy(this.volume)?.surfaceReference?undefined:this.vesselInspectionFocus;
    this.surfaces?.forEach((mesh,name)=>setVesselInspectionFocus(mesh.material as THREE.MeshStandardMaterial,name===line?.name?focus:undefined));
    if(!line)return;
    line.visible=this.visible[line.name]!==false;
    const planes=[...this.extraClipPlanes,...(this.clipPlane?[this.clipPlane]:[])];
    if(line.material.clippingPlanes?.length!==planes.length)line.material.needsUpdate=true;
    line.material.clippingPlanes=planes;
  }

  setVesselTrace(trace:ViewerVesselTrace|null):void {
    this.vesselInspectionFocus?.path.dispose();this.vesselInspectionFocus=undefined;
    if(this.vesselTrace){
      this.vesselTrace.removeFromParent();disposeObject(this.vesselTrace);this.vesselTrace=undefined;
    }
    if(trace&&trace.points.length>=2&&trace.points.length<=2048&&
        this.volume.compartments.some(layer=>layer.name===trace.layerId)&&
        trace.points.every(p=>p.length===3&&p.every(Number.isFinite))){
      this.vesselInspectionFocus=createVesselInspectionFocus(trace);
      const geometry=new THREE.BufferGeometry().setFromPoints(trace.points.map(p=>new THREE.Vector3(...p)));
      const material=new THREE.LineBasicMaterial({color:'#83f8ff',depthTest:false,depthWrite:false,toneMapped:false});
      this.vesselTrace=new THREE.Line(geometry,material);
      this.vesselTrace.name=trace.layerId;this.vesselTrace.renderOrder=6;
      this.scene.add(this.vesselTrace);
    }
    this.applyVesselTraceAppearance();
    this.requestRender();
  }

  private applyStructureHighlight():void {
    this.surfaces.forEach((mesh,name)=>{
      const material=mesh.material as THREE.MeshStandardMaterial;
      if(!material.emissive)return;
      material.emissive.set(name===this.selectedStructure?material.color:0x000000);
      material.emissiveIntensity=name===this.selectedStructure ? .35 : 0;
    });
    const index=this.volume.compartments.findIndex(layer=>layer.name===this.selectedStructure);
    this.materials().forEach(shader=>{if(shader.uniforms.uSelectedLayer)shader.uniforms.uSelectedLayer.value=index;});
  }

  setSelectedStructure(name:string|null):void {
    this.selectedStructure=name;this.applyTractAppearance();this.applyStructureHighlight();this.requestRender();
  }

  /** Explicit concern focus uses real displayed geometry and returns its RAS centre. */
  focusStructure(name:string,point?:Point3|null):Point3|null {
    const local=point?.length===3&&point.every(Number.isFinite);
    const object=this.surfaces.get(name)??this.tractObjects.get(name);if(!object&&!local)return null;
    const box=object?physicalBounds(object):new THREE.Box3();if(box.isEmpty()&&!local)return null;
    const centre=local?new THREE.Vector3(...point):box.getCenter(new THREE.Vector3()),size=box.getSize(new THREE.Vector3());
    const direction=this.camera.position.clone().sub(this.controls.target).normalize();
    const aspect=Math.max(.2,this.panes.anatomy.getBoundingClientRect().width/Math.max(1,this.panes.anatomy.getBoundingClientRect().height));
    const halfFov=Math.min(THREE.MathUtils.degToRad(this.camera.fov)/2,Math.atan(Math.tan(THREE.MathUtils.degToRad(this.camera.fov)/2)*aspect));
    const distance=local?Math.max(90,28/Math.tan(halfFov)):Math.max(65,Math.max(...size.toArray())*.65/Math.tan(halfFov));
    this.restoreCamera({position:centre.clone().addScaledVector(direction,distance).toArray() as Point3,target:centre.toArray() as Point3,up:this.camera.up.toArray() as Point3});
    this.onCameraChange?.(this.getCameraState());return centre.toArray() as Point3;
  }

  private nativeLamp=false;
  private updateOperativeLight():void {
    this.placeCutMarks();
    if(!this.operativeLight)return;
    this.operativeLight.position.copy(this.camera.position);
    // A small optical lighting offset reveals true descending walls. Shadow
    // maps still use the actual retained surfaces; no cavity is painted on.
    if(this.workspaceSettings?.operativeView==='surgeon'){
      const direction=this.camera.position.clone().sub(this.controls.target).normalize();
      const right=new THREE.Vector3().crossVectors(this.camera.up,direction).normalize();
      // The microscope lamp is close to the viewing axis; a small offset keeps descending walls legible.
      const field=this.workspaceSettings.microscope?.fieldMm??26;
      this.nativeLamp=!!(this.surgicalInteraction?.preview??this.surgicalInteraction?.view)?.nativeWorldV1;
      if(this.nativeLamp){
        // A fixed 6.6-degree lamp baseline. Offset perpendicular to
        // a side-entering shaft as well. Zoom does not move the light.
        const distance=this.camera.position.distanceTo(this.controls.target);
        if(this.cutInView){
          const along=new THREE.Vector3(...this.cutInView.along).projectOnPlane(direction).normalize();
          this.operativeLight.position.addScaledVector(along,distance*.115);
          this.operativeLight.target.position.copy(this.controls.target);
          return;
        }
        this.operativeLight.position.addScaledVector(right,-distance*.095);
        this.operativeLight.position.addScaledVector(right.crossVectors(direction,right),distance*.065);
      }else this.operativeLight.position.addScaledVector(right,field*.05);
    }
    this.operativeLight.target.position.copy(this.controls.target);
  }

  /** The lamp's shadow box follows the view: the visible receivers inside the craniotomy window, to the cavity's depth. */
  shadowFit?:ShadowFit;
  private shadowInputs?:{light:THREE.DirectionalLight;opening:unknown;values:number[]};
  private fitOperativeShadowCamera(){
    const light=this.operativeLight;
    if(!light||!light.castShadow||this.workspaceSettings?.operativeView!=='surgeon')return;
    const view=this.surgicalInteraction?.preview??this.surgicalInteraction?.view;
    // Opening a native state need not move the camera. Refit its
    // lamp as soon as the first publication replaces the static view.
    if(this.nativeLamp!==!!view?.nativeWorldV1)this.updateOperativeLight();
    const field=this.sourceScene?.cavity.field,opening=this.microscopeOpening(view)??null;
    // Pose and displacement alone change neither the lamp frustum nor
    // the opening. Test the actual camera and light, including a refit
    // after navigation while the episode is paused.
    if(view?.nativeWorldV1&&view.episodeDisplay){
      const old=this.shadowInputs,values=[...this.camera.position.toArray(),...this.controls.target.toArray(),
        this.camera.fov,this.camera.aspect,...light.position.toArray(),light.shadow.mapSize.x,
        ...(field?[...field.origin,...field.size,field.step,...this.sourceScene!.group.matrixWorld.elements]:[])];
      if(old?.light===light&&old.opening===opening&&old.values.length===values.length&&values.every((v,i)=>v===old.values[i]))return;
      this.shadowInputs={light,opening,values};
    }else this.shadowInputs=undefined;
    let corners:Vec3[]|null=null;
    if(field&&this.sourceScene){
      const m=this.sourceScene.group.matrixWorld,p=new THREE.Vector3();corners=[];
      for(let k=0;k<8;k++){p.set(...[0,1,2].map(a=>field.origin[a]+((k>>a)&1)*(field.size[a]-1)*field.step) as [number,number,number]).applyMatrix4(m);corners.push(p.toArray() as Vec3);}
    }
    const fit=fitOperativeShadow({camera:{position:this.camera.position.toArray() as Vec3,target:this.controls.target.toArray() as Vec3,fovDeg:this.camera.fov,aspect:this.camera.aspect},
      light:light.position.toArray() as Vec3,opening,cavityCorners:corners,mapSize:light.shadow.mapSize.x});
    const c=light.shadow.camera;
    if(c.right===fit.extent&&c.far===fit.far)return;
    c.left=-fit.extent;c.right=fit.extent;c.top=fit.extent;c.bottom=-fit.extent;c.near=fit.near;c.far=fit.far;c.updateProjectionMatrix();
    this.shadowFit=fit;
  }

  private microscopeTissueView(){
    return unassisted()||this.workspaceSettings?.operativeView==='surgeon'&&this.workspaceSettings.microscope?.tissueStyle!=='labels';
  }

  private microscopeScanContrast(){
    const microscope=this.workspaceSettings?.microscope;
    // A generated MRI lesion imprint is visible in scan review and inspection.
    // Suppress its modulation consistently across cortical surfaces and the cavity in ordinary white light.
    return this.microscopeTissueView()&&(!this.volume?.syntheticLesionSignal||this.scenarioAudit||
      microscope?.inspectionTransparency===true||microscope?.inspectionCutaway===true);
  }

  private showCorticalSignal(mesh:THREE.Mesh){
    return unassisted()||this.workspaceSettings?.operativeView==='surgeon'?this.microscopeScanContrast():
      mesh.userData.nativeCortex&&(this.workspaceSettings?.presentation==='segmentation'||
        this.workspaceSettings?.presentation==='vascular'&&this.workspaceSettings?.sourcedVesselContext===true&&mesh.userData.vesselCortexSource);
  }

  private updateCorticalSignalAppearance(){
    for(const mesh of this.surfaces?.values()??[])if(mesh.userData.corticalSignalEnabled)
      mesh.userData.corticalSignalEnabled.value=this.showCorticalSignal(mesh);
  }

  private updateFieldAppearance(){
    const optical=this.microscopeTissueView()&&!this.surgicalEffectsPreview;
    const operative=!!(optical||this.surgicalInteraction?.practiceHud||this.surgicalInteraction?.view?.operativeExposureV1);
    const showGlyphs=!operative||this.scenarioAudit===true;
    if(optical&&this.surgicalInteraction?.view){
      // Compile wet-capable materials as part of the regular dry microscope
      // draw. Admitting the first drop then changes uniforms, not programs.
      if(!this.surgicalWetting){
        this.surgicalWetting=new SurgicalWetting();
        for(const mesh of this.surfaces?.values()??[])if(mesh.material instanceof THREE.MeshStandardMaterial)this.surgicalWetting.install(mesh.material);
        this.sourceScene?.group.traverse(o=>{const m=(o as THREE.Mesh).material;if(m instanceof THREE.MeshStandardMaterial)this.surgicalWetting!.install(m);});
      }
      // Exposure walls are rebuilt with the accepted state; installing is idempotent.
      for(const mesh of this.exposure?.picks??[])this.surgicalWetting.install(mesh.material);
      // The cavity wall is built after the first admission (the field wall's worker): its films need the wetting too.
      for(const mesh of this.sourceScene?.cavityMeshes??[])if(mesh.material instanceof THREE.MeshStandardMaterial)this.surgicalWetting.install(mesh.material);
    }
    if(this.fieldOptics)this.fieldOptics.group.visible=optical;
    const accepted=this.surgicalInteraction?.view;
    const contactReady=!this.fieldOptics?.contact||!!(accepted&&this.fieldOptics.contactStateId===accepted.stateId&&
      this.sourceScene?.admittedCutWall(accepted));
    this.surgicalWetting?.update(this.fieldOptics,!!optical,contactReady);
    for(const child of this.surgicalEffects?.children??[]){
      if(child.name==='effect:fluid'||child.name==='effect:debris')child.visible=showGlyphs&&(!this.fieldOptics||!optical)&&!child.userData.sourceHidden;
      // Both fields are cumulative exposure records. A marker left at a former
      // contact cannot describe the instrument's current point of contact.
      if(child.name==='effect:contact'||child.name==='effect:thermal')child.visible=showGlyphs&&!optical;
      if(child.name==='effect:transection'||child.name==='effect:obstruction')child.visible=!!showGlyphs;
      if(child.name==='effect:cut'||child.name==='effect:cut-faces'){
        const material=(child as THREE.LineSegments<THREE.BufferGeometry,THREE.LineBasicMaterial>).material;
        material.color.set(optical?'#77554d':'#f4d16e');
        if(child.name==='effect:cut-faces')material.opacity=optical?.18:this.surgicalEffectsPreview?.16:.28;
      }
    }
    for(const child of this.surgicalFlow?.children??[]){
      if(child.name!=='flow:ledger-droplets')child.visible=!!showGlyphs;
    }
    // Observe deposits and moving droplets through the actual field.
    const droplets=this.surgicalFlow?.getObjectByName('flow:ledger-droplets') as THREE.Mesh|undefined;
    if(droplets)(droplets.material as THREE.Material).depthTest=operative&&!this.scenarioAudit;
  }

  /** A fixed Q1 maneuver may name one component within a larger layer. Keep
   * the unaffected mask surface and its picks in the same registered frame. */
  private updatePlanarPartition(view:SurgicalInteraction['view']|undefined){
    const maneuver=view?.planarBladeManeuver,ids=maneuver?.contactSurface?.sourceIds;
    if(!this.volume||!this.surfaces||(!ids?.length&&!this.planarBladeSurfaceLayers?.size))return;
    const source=modeledAnatomy(this.volume)?.source??this.volume;
    const declaration=ids?.length?(maneuver?.declarationId??JSON.stringify(ids)):undefined;
    if(this.planarSource===source&&this.planarDeclaration===declaration){
      for(const [name,rest] of this.planarRemainder??[]){
        const mesh=this.surfaces.get(name);
        if(mesh){rest.material=mesh.material;mesh.visible=this.surfaceVisible(name);}
      }
      return;
    }
    this.planarSource=source;this.planarDeclaration=declaration;
    this.planarBladeSurfaceLayers=new Set();
    this.planarRemainder??=new Map();
    for(const mesh of this.planarRemainder.values()){
      mesh.removeFromParent();mesh.geometry.dispose(); // Material belongs to the source mesh.
    }
    this.planarRemainder.clear();
    if(ids?.length){
      const body=new Set(ids),owner=modeledAnatomy(this.volume)?.surfaceReference?.owner;
      for(const layer of source.compartments){
        const mask=materializeLayerMask(source,layer);
        const region=view?.scene.regions?.find(item=>item.name===layer.name);
        const owns=(id:number)=>owner&&region?owner[id]===region.id:!!mask[id];
        if(!ids.some(owns))continue;
        this.planarBladeSurfaceLayers.add(layer.name);
        const mesh=this.surfaces.get(layer.name);
        if(!mesh||!mask.some((value,id)=>value&&owns(id)&&!body.has(id)))continue;
        const remainder=mask.map((value,id)=>Number(value&&owns(id)&&!body.has(id)));
        const geometry=new THREE.BufferGeometry();
        geometry.setAttribute('position',new THREE.BufferAttribute(maskSurface(remainder,this.volume.shape),3));
        geometry.computeVertexNormals();
        const rest=new THREE.Mesh(geometry,mesh.material);
        rest.userData.compartment=layer.name;rest.castShadow=true;rest.receiveShadow=true;
        placeInSourceFrame(rest,this.affine);
        this.anatomy.add(rest);this.planarRemainder.set(layer.name,rest);
      }
    }
    for(const [name,mesh] of this.surfaces)mesh.visible=this.surfaceVisible(name);
  }

  private surfaceVisible(name:string):boolean {
    let visible=unassisted()||this.workspaceSettings?.operativeView==='surgeon'&&!this.workspaceSettings.microscope?.inspectionTransparency||this.visible?.[name]!==false;
    if(visible&&this.acquiredCtBoneMode()){
      const kind=this.volume.compartments.find(layer=>layer.name===name)?.kind;
      visible=kind!=='bone'&&kind!=='skull';
    }
    // Unassisted, the brain is its pia and its cut walls, which carry every parenchymal cell whatever its label. A lesion layer without a sheet of
    // its own would show through the pia where the label reaches it, so it is not drawn (field-display.ts).
    if(visible&&unassisted()&&this.sourceScene?.drawsBrain&&isLesionLayer(this.volume.compartments.find(layer=>layer.name===name)))visible=false;
    const rest=this.planarRemainder?.get(name);
    if(rest)rest.visible=visible;
    return visible&&!this.planarBladeSurfaceLayers?.has(name)&&!this.sourceScene?.replaced.has(name)&&!this.sourceScene?.coversAtRest?.(name);
  }

  private acquiredCtBoneMode():boolean {
    const settings=this.workspaceSettings;
    return !!this.volume?.displayIdentity&&settings?.presentation==='scan'&&!settings.operativeView&&
      !this.replayActive&&!this.passiveActive&&!modeledAnatomy(this.volume)&&
      usesAcquiredCtBone(settings.volumeRendering,this.volumeModality);
  }

  /** Display-only styling for derived anatomy/effects. Instrument groups never
   * enter this path: their complete safety geometry stays visible and unclipped. */
  private applyReplaySurfaceAppearance(object: THREE.Object3D): void {
    if (!(object instanceof THREE.Mesh)) return;
    const material = object.material as THREE.MeshStandardMaterial;
    const layer = this.volume.compartments.find(item => item.name === object.userData.compartment);
    if (layer) {
      const appearance = layerAppearance(layer.name, layer.color, this.workspaceSettings,layer.displayKind??layer.kind);
      material.color.set(appearance.color);
      applyOperativeSurface(material,layer.kind,this.workspaceSettings);
      material.opacity = appearance.opacity;
      object.visible = this.surfaceVisible(layer.name);
    } else {
      // Effect overlays retain their explicit evidence colors and opacity.
      object.visible = true;
    }
    const transparent = material.opacity < 1;
    const clippingPlanes = [...this.extraClipPlanes, ...(this.clipPlane ? [this.clipPlane] : [])];
    if (material.transparent !== transparent || material.clippingPlanes?.length !== clippingPlanes.length)
      material.needsUpdate = true;
    material.transparent = transparent;
    material.depthWrite = !transparent;
    material.clippingPlanes = clippingPlanes;
  }

  setVolumeRendering(settings: VolumeRenderingSettings | undefined, modality: string): void {
    const wasAngiographic = this.ctAngiogramFrame();
    const wasAcquiredBone=this.acquiredCtBoneMode();
    this.volumeModality = modality;
    this.scanVolume.configure(settings,modality,this.clipPlane,this.balanceTofContext(this.workspaceSettings));
    if(wasAcquiredBone!==this.acquiredCtBoneMode())
      for(const [name,mesh] of this.surfaces)mesh.visible=this.surfaceVisible(name);
    if (this.mode === 'anatomy' && !this.cameraRestored && wasAngiographic !== this.ctAngiogramFrame())
      this.fitCamera('anatomy');
    this.requestRender();
  }

  private balanceTofContext(settings:ViewerWorkspaceSettings|undefined):boolean {
    return settings?.presentation==='vascular'&&settings.contextStyle==='shell'&&!settings.operativeView&&!this.extraClipPlanes?.length;
  }

  /** Reversible mesh-only display; masks, slice textures and metrics are untouched. */
  setSurfaceSmoothing(enabled: boolean): void {
    const changed=this.surfaceSmoothing!==enabled;
    this.surfaceSmoothing = enabled;
    this.exposure?.setSmooth(enabled);
    this.surfaces.forEach((mesh, name) => {
      const pair = this.surfaceGeometry.get(name);
      if (pair) mesh.geometry = enabled ? pair.smooth : pair.source;
      const transport=mesh.userData.corticalSignalEnabled?.transport;
      if(transport)transport.value=mesh.geometry.hasAttribute('corticalRestOffset');
      setNativeContextLighting(mesh.material as THREE.MeshStandardMaterial,
        enabled && this.workspaceSettings?.operativeView !== 'surgeon');
    });
    for (const group of [this.replayGroup, this.pendingReplayGroup])
      group?.children.forEach(mesh => {
        const pair = mesh.userData.replayGeometry as {source:THREE.BufferGeometry;smooth:THREE.BufferGeometry}|undefined;
        if (mesh instanceof THREE.Mesh && pair) mesh.geometry = enabled ? pair.smooth : pair.source;
      });
    if(changed){
      // A preference change cannot reuse an in-flight result of the other
      // quality. Re-admit its exact target through the ordinary cancellation
      // path; otherwise condition only the currently installed raw tissue.
      const pending=this.modelStage;
      this.failedModelState=null;
      if(pending)this.installSurgicalState(pending.next,pending.interaction,pending.sourceOnly);
      else if(enabled&&[...this.surfaceGeometry.values()].some(pair=>pair.smoothingPrepared===false))
        this.installSurgicalState(this.volume,this.surgicalInteraction??null);
    }
    this.requestRender();
  }

  setRegisteredFusion(fusion: ViewerRegisteredFusion|null): void {
    // Clear before validation so a rejected replacement never leaves stale fusion.
    this.materials().forEach(shader=>{shader.uniforms.uFusionActive.value=0;});
    this.fusionTexture.dispose();
    this.fusionTexture=dataTexture(new Float32Array(1),[1,1,1]);
    this.materials().forEach(shader=>{shader.uniforms.uFusion.value=this.fusionTexture;});
    this.requestRender();
    if(!fusion)return;
    const worldToFusion=checkedFusionTransform(this.volume,fusion);
    const gl=this.renderer.getContext() as WebGL2RenderingContext;
    if(fusion.volume.shape.some(n=>n>gl.getParameter(gl.MAX_3D_TEXTURE_SIZE)))throw new Error('Fusion image exceeds the GPU texture limit.');
    const window=intensityWindow(fusion.volume.mri);
    this.fusionTexture.dispose();this.fusionTexture=dataTexture(fusion.volume.mri,fusion.volume.shape);
    this.materials().forEach(shader=>{
      shader.uniforms.uFusion.value=this.fusionTexture;
      shader.uniforms.uFusionShape.value.set(...fusion.volume.shape);
      shader.uniforms.uWorldToFusion.value.copy(matrix(worldToFusion));
      shader.uniforms.uFusionWindow.value.set(...window);
      shader.uniforms.uFusionActive.value=1;
    });
    this.requestRender();
  }

  /** Width to height of the operative picture. */
  fieldAspect(): number { return this.camera.aspect; }
  getCameraState(): ViewerCameraState {
    return {position:this.camera.position.toArray() as Point3,target:this.controls.target.toArray() as Point3,up:this.camera.up.toArray() as Point3};
  }

  private exposure?:OperativeExposureScene;
  private sourceScene?:OperativeSourceScene;
  // The 3D workspace temporarily replaces a paused native field with the
  // original anatomy. Keep at most this episode's detached scene until return.
  private parkedSource?:{scene:OperativeSourceScene;episode:string;mapping:string};
  episodeSource(episode:string,caseHash:string){
    const saved=this.parkedSource;
    if(saved?.episode===episode&&saved.scene.asset.caseHash===caseHash)return saved.scene.asset;
    // A quick return may precede the fallback commit that detaches the group.
    const view=this.surgicalInteraction?.view;
    if(view?.nativeWorldV1&&view.episodeDisplay?.episodeId===episode&&this.sourceScene?.asset.caseHash===caseHash)
      return this.sourceScene.asset;
  }
  releaseEpisodeSource(episode?:string){
    const saved=this.parkedSource;
    if(!saved||episode!==undefined&&saved.episode!==episode)return;
    this.parkedSource=undefined;
    if(this.modelStage?.sourceScene!==saved.scene)saved.scene.dispose();
  }
  // The launch mesh already has full smoothing. The band supplies the new interior
  // surface, including the tissue mixture. Rebuilding a second, whole-cell wall
  // here would hide it behind an independently smoothed tumour cap.
  private nativeRims?:Map<THREE.Mesh,{scene:OperativeSourceScene;episode:string;release:()=>void}>;
  private syncNativeRims(view?:SurgicalView|null){
    const scene=this.sourceScene,episode=view?.episodeDisplay?.episodeId;
    const active=!!episode&&!!scene&&materialBoundaryEnabled()&&materialBoundaryOf(view)?.nativeCutFront;
    if(!active&&!this.nativeRims)return;
    this.nativeRims??=new Map();
    for(const [mesh,rim] of this.nativeRims)if(!active||rim.scene!==scene||rim.episode!==episode){
      rim.release();this.nativeRims.delete(mesh);
      holdAcceptedMotion(mesh.geometry,false);
    }
    if(!active||!scene||!episode)return;
    for(const layer of this.volume.compartments){
      if(layer.kind!=='tumor'||scene.replaced.has(layer.name))continue;
      const mesh=this.surfaces.get(layer.name),pair=this.surfaceGeometry.get(layer.name);
      if(!mesh||!pair)continue;
      if(!this.nativeRims.has(mesh)){
        for(const geometry of [pair.source,pair.smooth])geometry.setAttribute('nativeCutRest',acceptedRestPosition(geometry));
        const clip=clipNativeSurface(mesh,scene.cavity);
        this.nativeRims.set(mesh,{scene,episode,release:()=>{scene.nativeAtlas?.unfollow(mesh);clip();}});
      }
      // Inside the brain it is one more sheet of the tissue the walls are cut from.
      const follow=!!scene.nativeAtlas&&mesh.geometry===pair.smooth&&!useReference('accepted-surface-cpu-pose');
      if(follow)scene.nativeAtlas!.follow(mesh);
      holdAcceptedMotion(pair.smooth,follow);
    }
  }
  private sourceAsset:OperativeSourceAsset|null=null;
  private omittedModelLayers?:Set<string>;
  private pendingFallbackFit?:{mode:'anatomy'|'instruments';preset?:'oblique'|'anterior'|'left'|'superior'};
  /** Source-resolution surfaces of a host rehearsal replace the voxel meshes of the layers they draw. */
  setSourceSurfaces(asset:OperativeSourceAsset|null):string|null{
    if(asset!==this.sourceAsset){
      this.stopSourceMotion(true);
      this.sourceAsset=asset;this.sourceRefusal=null;
      // An accepted source-only frame must retain its actual geometry until the
      // next modeled commit has working fallbacks or a new registered scene.
      if(this.omittedModelLayers?.size)return null;
      if(this.sourceScene){this.attachSourceScene(undefined);this.afterSourceSceneChange();}
    }
    this.ensureSourceScene();
    return this.sourceRefusal;
  }
  private sourceRefusal:string|null=null;
  get sourceSurfaceRefusal(){return this.sourceRefusal;}
  /** Build a detached scene against the exact demanded host layers. The commit may still fail or be superseded. */
  private buildSourceScene(volume:ViewerVolume,view:SurgicalView|null|undefined):OperativeSourceScene|null{
    const asset=this.sourceAsset;
    if(!asset||!view||this.sourceRefusal||!modeledAnatomy(volume)||!volume.compartments.some(layer=>layer.provenance))return null;
    const same=asset.caseHash===volume.caseHash&&asset.grid.shape.length===volume.shape.length&&
      asset.grid.shape.every((n,i)=>n===volume.shape[i])&&asset.grid.affine.length===this.affine.length&&
      asset.grid.affine.every((row,i)=>row.length===this.affine[i].length&&row.every((v,j)=>Math.abs(v-this.affine[i][j])<1e-4));
    if(!same){this.sourceRefusal='the asset was built for another case or working grid';return null;}
    const saved=this.parkedSource;
    if(saved&&saved.scene.asset===asset&&view.nativeWorldV1&&view.episodeDisplay?.episodeId===saved.episode&&
      saved.mapping===modeledAnatomy(volume)?.mappingKey)return saved.scene;
    const outward=(view.operativeExposureV1?.exteriorNormalRas??[this.affine[0][2],this.affine[1][2],this.affine[2][2]]) as Point3;
    try{
      let building=true;
      const scene=new OperativeSourceScene(asset,volume.compartments,outward,
        (layer,kind,role)=>this.sourceMaterial(layer,kind,role,building?volume:this.volume),this.renderer);
      building=false;
      return scene;
    }catch(cause){this.sourceRefusal=cause instanceof Error?cause.message:String(cause);return null;}
  }
  /** Build for the installed view when there is no prospective replacement. */
  private ensureSourceScene(){
    if(this.sourceScene)return;
    const scene=this.buildSourceScene(this.volume,this.surgicalInteraction?.preview??this.surgicalInteraction?.view);
    if(!scene)return;
    this.attachSourceScene(scene);
    this.afterSourceSceneChange();
  }
  private attachSourceScene(scene:OperativeSourceScene|undefined,previous=this.volume){
    if(scene!==this.sourceScene)this.stopSourceMotion(true);
    this.syncNativeRims();
    if(scene&&scene===this.parkedSource?.scene)this.parkedSource=undefined;
    else this.releaseEpisodeSource();
    const current=this.surgicalInteraction?.view,episode=current?.nativeWorldV1&&current.episodeDisplay?.episodeId;
    const mapping=modeledAnatomy(previous)?.mappingKey;
    if(this.sourceScene&&!scene&&!this.sourceAsset&&episode&&mapping){
      this.sourceScene.group.removeFromParent();
      this.parkedSource={scene:this.sourceScene,episode,mapping};
    }else this.sourceScene?.dispose();
    this.sourceScene=scene;this.sourceStyle=undefined;
    // The incoming source asset changes which registered layers can draw.
    this.motionVolume=undefined;
    if(!scene)return;
    this.scene.add(scene.group);
    // The removal-field wall arrives from its worker after the state is admitted: redraw, and re-sync the
    // layers drawn on the cavity floor (pool, wet coat).
    let warmedWall=false;
    scene.onMaterialBandError = message => this.onError(message);
    scene.onLightChange=()=>{if(this.sourceScene===scene)this.requestSurgicalRender(this.surgicalInteraction?.view);};
    scene.onAsyncChange=()=>{
      if(this.sourceScene!==scene)return;
      const cortical=this.pendingCorticalState;
      if(cortical)this.installAcceptedSurgicalState(cortical.next,cortical.interaction,cortical.sourceOnly);
      const wall=scene.materialBandParts?.wall;
      if(!warmedWall&&wall){
        warmedWall=true;
        // Link the wall program at opening, even when the opening band has no cut triangles.
        void this.renderer.compileAsync(wall,this.camera,this.scene).catch(()=>{});
        // A detached sample shares the actual displacement texture and
        // per-tile depth program. It never participates in the scene.
        if(wall.customDepthMaterial){
          const shadow=new THREE.Mesh(wall.geometry,wall.customDepthMaterial);
          void this.renderer.compileAsync(shadow,this.camera,this.scene).catch(()=>{});
        }
      }
      this.engineTrace.mark('geometry');
      this.syncSourceDependentLayers();
      if(this.fieldOptics?.contact)this.updateFieldAppearance();
      this.requestRender();this.checkDeferred();
    };
  }
  private afterSourceSceneChange(){
    this.refreshSourceScene();
    for(const [name,mesh] of this.surfaces??[])mesh.visible=this.surfaceVisible(name);
    this.exposure?.setSourceSurfaces(!!this.sourceScene);
    if(this.exposure)this.exposure.appearance(this.volume,this.workspaceSettings,name=>this.surfaceVisible(name));
    if(this.panes?.anatomy&&!this.sourceScene)delete this.panes.anatomy.dataset.sourceSurfaces;
    this.surgicalEffects?.traverse(object=>{if(object.name==='field:debris'||object.name==='effect:debris'){object.userData.sourceHidden=!!this.sourceScene;if(object.name==='field:debris')object.visible=!this.sourceScene;}});
    this.syncSourceDependentLayers();
    this.updateFieldAppearance();
    this.requestRender();
  }
  /** Layers chosen by whether source surfaces exist (bed ooze beads, the pool and wet coat on the displayed
   * cavity floor) are rebuilt when the source scene arrives or leaves. Without this the order of the asset
   * reply and the first rehearsal state decided the picture: a state installed before the source scene kept
   * its voxel-era beads and free-field fluid until some later state change. */
  private syncSourceDependentLayers(){
    const interaction=this.surgicalInteraction,view=interaction?.preview??interaction?.view;
    if(!view)return;
    if(this.scenarios)this.updateScenarios(view);
    const accepted=interaction?.view;
    if(!accepted||interaction?.preview||!this.surgicalFieldResources||!this.surgicalEffects)return;
    const field=this.surgicalFieldResources.update(accepted,this.volume?.caseHash,this.scenarioAudit,
      !this.scenarioAudit&&accepted.fieldFilmSupportV1?this.sourceScene?.fluidFloorGeometry():undefined,
      !this.scenarioAudit?this.wetCoatFloor():undefined);
    if(this.fieldOptics&&this.fieldOptics.group!==field?.group)this.fieldOptics.group.removeFromParent();
    if(field&&field.group.parent!==this.surgicalEffects)this.surgicalEffects.add(field.group);
    this.fieldOptics=field;
  }
  get sourceSurfaceSummary(){return this.sourceScene?.summary()??null;}
  private sourceMaterial(layerName:string,kind:string,role:SourceRole,volume=this.volume):THREE.MeshStandardMaterial{
    const layer=volume.compartments.find(l=>l.name===layerName);
    const appearance=layerAppearance(layerName,layer?.color??'#c8a49a',this.workspaceSettings,kind);
    const options:THREE.MeshStandardMaterialParameters={color:appearance.color,metalness:0,transparent:appearance.opacity<1,opacity:appearance.opacity,
      clippingPlanes:[...this.extraClipPlanes,...(this.clipPlane?[this.clipPlane]:[])],side:THREE.DoubleSide,depthWrite:appearance.opacity>=1};
    const material=role==='vessel'?new THREE.MeshPhysicalMaterial({...options,...vesselWallFinish}):new THREE.MeshStandardMaterial(options);
    if(role==='vessel')applyWetVesselFinish(material);
    else if(layer?.generatedFinish||role==='wall'||role==='underside'||role==='cavity')generatedTissueFinish(material,kind,false,role==='registered-pia');
    applyOperativeSurface(material,kind,this.workspaceSettings);
    // Source surfaces and the cavity use the same scan contrast policy as voxel walls.
    if(SCAN_SHADED_KINDS.has(kind)||role==='cavity'){
      const signal=this.operativeScanSignal(volume);
      if(signal)material.userData.corticalSignalEnabled=installCorticalSignal(material,signal,this.microscopeScanContrast(),role==='registered-pia',role!=='cavity'&&LABEL_ONLY_KINDS.has(kind));
    }
    this.surgicalWetting?.install(material);
    return material;
  }
  private sourceLayerVisible(name:string){
    return unassisted()||this.workspaceSettings?.operativeView==='surgeon'&&!this.workspaceSettings.microscope?.inspectionTransparency||this.visible?.[name]!==false;
  }
  /** Apply the current engine view and appearance to the source surfaces. */
  private refreshSourceScene(preparedVessels?:PreparedSceneVessels){
    const scene=this.sourceScene;if(!scene)return;
    const view=this.surgicalInteraction?.preview??this.surgicalInteraction?.view;
    const anatomy=modeledAnatomy(this.volume);
    const cortex=[...scene.replaced].find(n=>/cortex/i.test(n));
    const shift=cortex&&this.scenarios?.shifts(cortex)?this.scenarios.brainShift:undefined;
    if(view){scene.setOwner(anatomy?.surfaceReference?.owner,view.scene.regions,!!view.nativeWorldV1&&!!view.episodeDisplay);scene.update(view,preparedVessels,shift);}
    const appearanceStarted=performance.now();
    this.applySourceAppearance(true);
    const surfaces=this.scenarioSurfaces();
    this.scenarios?.syncSurfaces(surfaces,this.affine);
    scene.syncCavityShift(shift);
    scene.syncInjuryMarks(this.scenarios?.marks.uniforms);
    // Drawn tissue over the engine's vacancy is discarded where it is displayed (after the shift).
    // `data-source-vacancy="off"` on the document is a hidden verification A/B switch, read on the next state.
    scene.vacancyEnabled=document.documentElement.dataset.sourceVacancy!=='off';
    scene.syncSourceVacancy(view??undefined,!this.surgicalInteraction?.preview);
    if(this.panes?.anatomy)this.panes.anatomy.dataset.sourceSurfaces=JSON.stringify(scene.summary());
    if(view?.episodeDisplay)measureEpisodeField('source-appearance-and-traversal',appearanceStarted,
      {episodeId:view.episodeDisplay.episodeId,revision:view.episodeDisplay.revision});
  }
  private ordinaryOpaqueMicroscope(){
    const settings=this.workspaceSettings;
    return (unassisted()||settings?.operativeView==='surgeon')&&!settings.microscope?.inspectionTransparency&&
      !settings.microscope?.inspectionCutaway&&!this.extraClipPlanes?.length&&!this.clipPlane;
  }
  private sourceStyle?:{scene:OperativeSourceScene;episode:string;volume:ViewerVolume;style:string|ViewerWorkspaceSettings;visibility:string|null;
    ordinary:boolean;accepted:boolean;signal:boolean;sharedPia:boolean;planes:THREE.Plane[]};
  private applySourceAppearance(afterUpdate=false){
    const scene=this.sourceScene,settings=this.workspaceSettings;if(!scene||!settings)return;
    const signal=this.microscopeScanContrast(),ordinary=this.ordinaryOpaqueMicroscope();
    const accepted=ordinary&&!!this.surgicalInteraction?.view&&!this.surgicalInteraction?.preview;
    const view=this.surgicalInteraction?.view;
    const episode=view?.nativeWorldV1&&!this.surgicalInteraction?.preview?view.episodeDisplay?.episodeId:undefined;
    const planes=[...this.extraClipPlanes,...(this.clipPlane?[this.clipPlane]:[])];
    const prior=this.sourceStyle,sharedPia=scene.sharedPia;
    const style=this.appearanceSignature??settings,visibility=this.visibilitySignature;
    const additionsOnly=afterUpdate&&!!episode&&prior?.episode===episode&&prior.scene===scene&&prior.volume===this.volume&&
      prior.style===style&&prior.visibility===visibility&&prior.ordinary===ordinary&&prior.accepted===accepted&&prior.signal===signal&&
      prior.sharedPia===sharedPia&&prior.planes.length===planes.length&&planes.every((p,i)=>p===prior.planes[i]);
    const palette=view?.nativeWorldV1?new SourcePalette():undefined;
    scene.appearance(name=>this.sourceLayerVisible(name),(mesh,layerName,kind)=>{
      const material=mesh.material as THREE.MeshStandardMaterial,layer=this.volume.compartments.find(l=>l.name===layerName);
      const appearance=layerAppearance(layerName,layer?.color??'#c8a49a',settings,kind);
      // The assumed arachnoid is a translucent membrane over the sulci in every view.
      const opacity=kind==='arachnoid'?Math.min(appearance.opacity,ARACHNOID_OPACITY):appearance.opacity;
      material.color.set(palette?.resolve(appearance.color)??appearance.color);material.opacity=opacity;
      const transparent=opacity<1;if(material.transparent!==transparent){material.transparent=transparent;material.needsUpdate=true;}
      material.depthWrite=!transparent;
      // The outer head was omitted under the old almost-coaxial lamp.
      // The retained indexed sheets and real cut walls now shadow the field.
      if(/^source-(?:surface|fixed|native-patch):(skin|skullInner|skullOuter)$|^source-native-wall:/.test(mesh.name))
        mesh.castShadow=!!palette;
      applyOperativeSurface(material,kind,settings,accepted&&mesh.userData.sharedPialBoundary===true,palette);
      // A sharp wet highlight on a sampled vessel can read as several
      // parallel tubes. Use the broad return of the unfitted vessel here.
      if(mesh.userData.retainedFaces && mesh.userData.vesselKind)material.roughness=Math.max(.5,material.roughness);
      if(material.userData.corticalSignalEnabled)material.userData.corticalSignalEnabled.value=signal;
    },settings.microscope?.tissueStyle==='labels'||!!settings.microscope?.inspectionTransparency||!!settings.microscope?.inspectionCutaway,
    planes,ordinary,palette,additionsOnly);
    if (!additionsOnly) for (const [name, mesh] of this.surfaces ?? []) mesh.visible = this.surfaceVisible(name);
    this.sourceStyle=episode?{scene,episode,volume:this.volume,style,visibility,ordinary,accepted,signal,sharedPia,planes}:undefined;
  }
  /** Layer meshes for the scenario display: source surfaces stand in for the layers they replace. */
  private scenarioSurfaces():ReadonlyMap<string,THREE.Mesh>{
    if(!this.sourceScene)return this.surfaces;
    const out=new Map(this.surfaces);
    for(const name of this.sourceScene.replaced)out.delete(name);
    for(const [name,mesh] of this.sourceScene.scenarioSurfaces())out.set(name,mesh);
    return out;
  }
  private surgicalGroup: THREE.Group | null = null;
  private planningGroup:THREE.Group|null=null;
  private planningOverlaySource:SurgicalInteraction['planningOverlay'];
  private trackedHands?: HandOverlay;
  private surgicalGhost: THREE.Group | null = null;
  private surgicalGizmo: TransformControls | null = null;
  private surgicalGhostOffset = new THREE.Vector3();
  private surgicalInteraction: SurgicalInteraction | null = null;
  private surgicalEffectsView: SurgicalInteraction['view'] = null;
  private surgicalEffectsOutcome: SurgicalInteraction['outcome'];
  private surgicalEffectsPreview = false;
  private surgicalEffects: THREE.Group | null = null;
  private surgicalAppearanceWork?:{stateId:string;startedAt:number;ms:number;motionMs:number;motionApplied:boolean;effectMs:number;sourceMs:number};
  private planarBladeSurfaceLayers = new Set<string>();
  private planarSource?:ViewerVolume;
  private planarDeclaration?:string;
  private planarRemainder=new Map<string,THREE.Mesh>();
  private motionView?:SurgicalView;
  private nativeMoved?:{bodies:object;source:SurgicalView['moved'];filtered:SurgicalView['moved']};
  private motionVolume?:ViewerVolume;
  private scanRemovalView?:SurgicalView;
  private scanRemovalVolume?:ViewerVolume;
  private updateAcceptedSurfaces(view:SurgicalView|undefined){
    const anatomy=this.volume&&modeledAnatomy(this.volume),owner=anatomy?.surfaceReference?.owner;
    // A fresh receipt with the same displacement inputs leaves the lattice
    // surfaces as they are. Operative vessel walls read further view fields.
    const prior=this.motionView;
    const sameEpisodeInputs=!!view?.episodeDisplay&&prior?.episodeDisplay?.episodeId===view.episodeDisplay.episodeId&&
      prior.scene===view.scene&&prior.moved===view.moved&&prior.removed===view.removed&&prior.deformation===view.deformation&&
      prior.operativeExposureV1===view.operativeExposureV1&&prior.planarBladeManeuver===view.planarBladeManeuver&&
      prior.vesselMechanics===view.vesselMechanics&&prior.physics===view.physics&&
      prior.cutEdges===view.cutEdges&&prior.transectedEdges===view.transectedEdges;
    // The native consumer retains unchanged records. Comparing two new deformation
    // dictionaries would enumerate both full volumes before reapplying the field.
    const sameInputs=prior===view||sameEpisodeInputs||(!view?.nativeWorldV1&&!!owner&&!anatomy?.vesselSurfaces?.size&&sameAcceptedMotion(prior,view));
    if(this.motionVolume===this.volume&&sameInputs){this.motionView=view;return false;}
    this.motionView=view;this.motionVolume=this.volume;
    let motion=view;
    if(view?.operativeExposureV1&&view.moved.length){
      // These retained bodies have their own continuous surfaces. Their
      // raster destinations must not deform or texture neighboring brain.
      const bodies=view.operativeExposureV1.bodies,prior=this.nativeMoved;
      if(view.nativeWorldV1&&prior?.bodies===bodies&&prior.source===view.moved){
        motion={...view,moved:prior.filtered};
      }else{
        const bodySources=new Set(Object.values(bodies).flatMap(body=>body.cells));
        const filtered=view.moved.filter(([source])=>!bodySources.has(source));
        if(view.nativeWorldV1)this.nativeMoved={bodies,source:view.moved,filtered};
        motion={...view,moved:filtered};
      }
    }
    if(!view?.nativeWorldV1)this.nativeMoved=undefined;
    const fieldStart=performance.now();
    const field=owner&&motion&&!motion.planarBladeManeuver&&(motion.moved.length||(motion.nativeWorldV1?!!motion.deformation:Object.keys(motion.deformation??{}).length))
      ?new AcceptedSurfaceMotion(motion,owner):null;
    if(view?.nativeWorldV1)measureEpisodeField('accepted-field-build',fieldStart,
      {episodeId:view.episodeDisplay?.episodeId,revision:view.episodeDisplay?.revision,rows:field?.rowCount});
    let gpuField:AcceptedSurfaceMotion|undefined;
    for(const layer of this.volume?.compartments??[]){
      const pair=this.surfaceGeometry?.get(layer.name);if(!pair)continue;
      // Replaced layers have no draw or pick pass (surfaceVisible). Their
      // source-resolution equivalents are posed by OperativeSourceScene.
      if(view?.nativeWorldV1&&this.sourceScene?.replaced?.has(layer.name))continue;
      const mesh=this.surfaces.get(layer.name),signal=mesh?.userData.corticalSignalEnabled;
      const vessel=anatomy?.vesselSurfaces?.get(layer.name);
      if(vessel){
        const geometry=pair.source,lighting=pair.smooth.userData.restOperativeLightingNormals as Float32Array|undefined;
        const display=view?deformOperativeVessel(vessel,view,this.affine):{...vessel,movedVertices:0,maxVertexOffsetMm:0,maxMotionWitness:undefined};
        const previous=geometry.userData.operativeVessel;
        if(display.movedVertices||previous?.movedVertices){
          for(const [name,values] of [['position',display.positions],['normal',display.normals]] as const){
            const attribute=geometry.getAttribute(name);attribute.array.set(values);attribute.needsUpdate=true;
          }
          if(lighting){
            const normals=pair.smooth.getAttribute('normal');
            let current=display.movedVertices?displaySurfaceNormals(display.normals,vessel.indices,this.affine):lighting;
            const support=pair.smooth.userData.scoreWallLighting as Uint8Array|undefined;
            if(display.movedVertices&&support)
              current=advectScoreWallLighting(vessel.normals,lighting,display.normals,current,support,this.affine);
            normals.array.set(current);
            normals.needsUpdate=true;
          }
          geometry.computeBoundingBox();geometry.computeBoundingSphere();
          if(lighting){pair.smooth.boundingBox=geometry.boundingBox;pair.smooth.boundingSphere=geometry.boundingSphere;}
        }
        const receipt={mode:vessel.mode,triangles:vessel.indices.length/3,
          movedVertices:display.movedVertices,maxVertexOffsetMm:display.maxVertexOffsetMm,maxMotionWitness:display.maxMotionWitness,
          geometryIdentity:vessel.geometryIdentity,
          sourceVolumeBoundary:geometry.hasAttribute('vesselRestNative'),
          ...(view?.vesselMechanics?.vertexDisplacementsByLabel?.[vessel.region]?{
            vertexGeometryBinding:vessel.geometryBinding,vertices:vessel.sourceCells.length}:{}),
          ...((vessel.cuboidCount??0)>0?{cuboidCount:vessel.cuboidCount}:{})};
        geometry.userData.operativeVessel={...receipt,normalStyle:'physical-indexed'};
        if(lighting)pair.smooth.userData.operativeVessel={...receipt,
          normalStyle:pair.smooth.userData.scoreWallLighting?'source-score-gradient-0.30mm':'bounded-lighting'};
        continue;
      }
      const generatedTissue=layer.generatedFinish&&['grayMatter','whiteMatter','tract','tumor','artery','vein'].includes(layer.displayKind??'');
      const registered=!!signal||!!generatedTissue;
      const soft=['brain','soft_tissue','tumor'].includes(layer.kind??'');
      const vesselRegion=layer.kind==='vessel'?motion?.scene.regions.find(r=>r.name===layer.name&&r.material==='vessel')?.id:undefined;
      const movingVessel=vesselRegion!==undefined&&field?.movingVesselRegions.has(vesselRegion)===true;
      const scope={episodeId:view?.episodeDisplay?.episodeId,revision:view?.episodeDisplay?.revision};
      let surfaceAt=performance.now();
      if(registered){
        const rows=applyAcceptedSurfaceMotion(pair.source,field,layer.mask,false,true);
        if(view?.nativeWorldV1)measureEpisodeField('accepted-surface',surfaceAt,{...scope,family:layer.name+':registered',rows});
      }
      if(pair.smooth!==pair.source&&(soft||registered||vesselRegion!==undefined)){
        surfaceAt=performance.now();
        // A12: the direct native path is posed in the vertex stage (reference path `accepted-surface-cpu-pose`).
        const gpu=!!view?.nativeWorldV1&&soft&&!movingVessel&&!useReference('accepted-surface-cpu-pose');
        if(gpu&&mesh?.geometry===pair.smooth)this.installAcceptedGpu(mesh);
        const rows=applyAcceptedSurfaceMotion(pair.smooth,field,layer.mask,soft||movingVessel,registered,movingVessel?vesselRegion:undefined,gpu);
        if(gpu&&field)gpuField=field;
        if(view?.nativeWorldV1)measureEpisodeField('accepted-surface',surfaceAt,{...scope,
          family:layer.name+(movingVessel?':vessel':soft?':moved':':registered-smooth'),rows});
      }
      if(generatedTissue)for(const g of [pair.source,pair.smooth]){
        if(g.hasAttribute('corticalRestOffset')){
          g.setAttribute('finishRestOffset',g.getAttribute('corticalRestOffset'));
          g.setAttribute('finishRestUnknown',g.getAttribute('corticalUnknown'));
        }
      }
      if(signal?.transport)signal.transport.value=mesh!.geometry.hasAttribute('corticalRestOffset');
    }
    if(gpuField)this.acceptedAtlas.publish(gpuField,this.sourceScene?.nativeAtlas);
    return true;
  }
  private readonly acceptedAtlas=new AcceptedResidualAtlas();
  private readonly acceptedGpuMeshes=new WeakSet<THREE.Mesh>();
  /** The vertex stage on the mesh's material and shadow depth material; rays use the posed positions. */
  private installAcceptedGpu(mesh:THREE.Mesh){
    if(this.acceptedGpuMeshes.has(mesh))return;
    this.acceptedGpuMeshes.add(mesh);
    for(const material of Array.isArray(mesh.material)?mesh.material:[mesh.material])this.acceptedAtlas.install(material);
    if(!mesh.customDepthMaterial)mesh.customDepthMaterial=new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking});
    this.acceptedAtlas.install(mesh.customDepthMaterial);
    const raycast=mesh.raycast,sphere=new THREE.Sphere(),localRay=new THREE.Ray(),inverse=new THREE.Matrix4();
    mesh.raycast=function(this:THREE.Mesh,caster,hits){
      const original=this.geometry;
      // The rest bounds are expanded by the largest stencil shift: a ray that misses them misses the posed surface,
      // so it needs no posed copy (A12).
      if(original.boundingSphere&&!caster.ray.intersectsSphere(sphere.copy(original.boundingSphere).applyMatrix4(this.matrixWorld)))return;
      if(this.matrixWorld.determinant()!==0){
        localRay.copy(caster.ray).applyMatrix4(inverse.copy(this.matrixWorld).invert());
        if(acceptedRayRanges(original,localRay,g=>{
          this.geometry=g;
          try{raycast.call(this,caster,hits);}finally{this.geometry=original;}
        }))return;
      }
      const posed=acceptedRayGeometry(original);
      if(posed===original){raycast.call(this,caster,hits);return;}
      this.geometry=posed;
      try{raycast.call(this,caster,hits);}finally{this.geometry=original;}
    };
  }
  private displayedVesselMotion(view:SurgicalView|null){
    if(view?.physics?.brain?.assignment?.vesselMotionModel!=='retained-source-segments-v1')return null;
    return [...this.surfaces].flatMap(([name,mesh])=>{
      const motion=mesh.visible?acceptedVesselSurfaceMotion(mesh.geometry):undefined;
      return motion?[{layer:name,...motion}]:[];
    });
  }
  private displayedOperativeVessels(){
    return [...this.surfaces].flatMap(([layer,mesh])=>mesh.visible&&mesh.geometry.userData.operativeVessel?
      [{layer,...mesh.geometry.userData.operativeVessel}]:[]);
  }
  private scenarios?:OperativeScenarioScene;
  private scenarioAudit=false;
  setScenarioAudit(enabled:boolean) {
    if(this.scenarioAudit===enabled)return;
    this.scenarioAudit=enabled;
    if(this.volume?.syntheticLesionSignal){
      this.updateCorticalSignalAppearance();
      this.applySourceAppearance();
    }
    this.updateScenarios(this.surgicalInteraction?.preview??this.surgicalInteraction?.view??undefined);
    if(this.surgicalInteraction?.view&&!this.surgicalInteraction.preview&&this.surgicalFieldResources){
      const view=this.surgicalInteraction.view;
      this.fieldOptics=this.surgicalFieldResources.update(view,this.volume?.caseHash,enabled,
        !enabled&&view.fieldFilmSupportV1?this.sourceScene?.fluidFloorGeometry():undefined,
        !enabled?this.wetCoatFloor():undefined);
    }
    this.updateFieldAppearance();
    this.requestRender(false);
  }
  private scenarioPulse?:ReturnType<typeof setTimeout>;
  /** Opt-in engine scenarios (brain shift, mapping, wounds, injury) drawn from the view. */
  private updateScenarios(view:SurgicalView|undefined,shift?:{grid:BrainShiftGrid|null}){
    const wanted=!!view&&!!(view.brainShiftV1||view.vesselBleedingV1||view.surgicalInjuryV1||view.observations?.some(o=>o.kind==='model-estimate'));
    if(!wanted&&!this.scenarios)return;
    if(!this.scenarios){this.scenarios=new OperativeScenarioScene();}
    if(!this.scenarios.group.parent&&this.scene)this.scene.add(this.scenarios.group);
    this.scenarios.setWoundSnap(this.sourceScene?(p=>this.sourceScene?.nearestVesselPoint(p)??p):undefined);
    // Source surfaces draw bed ooze as spots and streaks on the cavity wall.
    this.scenarios.drawBedOoze=!this.sourceScene;
    this.scenarios.update(wanted?view:undefined,this.affine,this.scenarioSurfaces(),this.scenarioAudit,shift);
    this.scenarios.setClipping([...this.extraClipPlanes,...(this.clipPlane?[this.clipPlane]:[])]);
  }
  private fieldOptics:ReturnType<SurgicalFieldResources['update']>=null;
  private surgicalFieldResources?:SurgicalFieldResources;
  private readonly fieldViewDirection=new THREE.Vector3();
  private surgicalWetting?:SurgicalWetting;
  private surgicalFlow: THREE.Group | null = null;
  private surgicalFlowSource: SurgicalInteraction['flowDisplay'];
  private surgicalAnimation:{key:string;startedAt:number;speed:number;startSeconds:number;endSeconds:number}|null=null;
  private surgicalAnimationKey:string|null=null;
  private releasedInstruments?:InstrumentsInField;
  private leftInstruments?:InstrumentsInField;
  private stays?:Stays;
  private surgicalSlots = new Map<string,{key:string;group:THREE.Group;instrument?:string}>();
  /** What the engine changed in the drawn picture since the last submitted frame (`engineFrameTrace.ts`). */
  private engineTraceState?:EngineFrameTrace;
  private engineTracedView?:SurgicalView;
  private get engineTrace(){return this.engineTraceState??=new EngineFrameTrace();}
  private surgicalGhostKey: string | null = null;
  private surgicalPath: THREE.Line | null = null;
  private surgicalPathSource: SurgicalInteraction['path'] | null = null;
  private readonly displayWork = {surgicalUpdates:0,toolBuilds:0,effectBuilds:0,pathBufferBuilds:0,previewStateInstalls:0,modelWorkerBuilds:0,modelRemeshedLayers:0,modelRemeshedChunks:0,modelCommits:0,ghostOnlyUpdates:0,acceptedPoseUpdates:0,admissionSlices:0,
    sourceWorkerBuilds:0,replayWorkerBuilds:0,sourceRemeshedLayers:0,replayRemeshedLayers:0,workerInputCloneBytes:0,workerInputTransferBytes:0,workerResultTransferBytes:0};
  /** Field evidence follows the 3D cutaway; complete tools, ghosts and paths do not. */
  private clipSurgicalFieldEffects(){
    const planes=[...(this.extraClipPlanes??[]),...(this.clipPlane?[this.clipPlane]:[])];
    for(const group of [this.surgicalFlow,this.surgicalEffects,this.exposure?.group])group?.traverse(object=>{
      if(object instanceof THREE.Mesh||object instanceof THREE.Points||object instanceof THREE.Line){
        for(const material of Array.isArray(object.material)?object.material:[object.material]){
          if(material.clippingPlanes?.length!==planes.length)material.needsUpdate=true;
          material.clippingPlanes=planes;
        }
      }
    });
  }
  setSurgical(interaction: SurgicalInteraction | null,sourceMotion?:InstalledSourceMotion): void {
    const startedAt=performance.now();
    if(!sourceMotion&&this.surgicalGroup&&interactionOnlyChange(this.surgicalInteraction,interaction)){
      // Only the requested pose, path, mode or parameters changed: the accepted display is already installed.
      const view=interaction!.preview??interaction!.view!;
      this.surgicalInteraction=interaction;this.displayWork.ghostOnlyUpdates++;
      this.presentParkedTools();
      this.updateSurgicalGhost(interaction!,view,cusaContactModel(view)?.profile.schema===SELECTIVE_CUSA_SCHEMA);
      // A request that moves no ghost leaves the picture alone: microscopeRevision compares what is drawn.
      this.requestSurgicalRender(view,!!interaction!.onUnitInstalled&&!useReference('native-request-again'));return;
    }
    const incomingView=interaction?.preview??interaction?.view;
    const fieldDisplay=incomingView?.episodeDisplay;
    const fieldScope=fieldDisplay&&{episodeId:fieldDisplay.episodeId,revision:fieldDisplay.revision};
    const appearanceChanged=this.surgicalEffectsView!==incomingView||this.surgicalEffectsOutcome!==interaction?.outcome||this.surgicalEffectsPreview!==!!interaction?.preview;
    const incomingFlow=interaction?.preview?undefined:interaction?.flowDisplay;
    if(incomingFlow&&(!incomingView||incomingFlow.stateId!==incomingView.stateId||incomingFlow.sceneId!==incomingView.scene.sceneId||incomingFlow.actionIndex!==interaction?.recordedFrame?.position||incomingFlow.frameIndex!==interaction?.recordedFrame?.frameIndex))throw Error('Recorded field transfer glyphs differ from the demanded frame.');
    // Validate/build before replacing any accepted display objects. Failure must
    // leave both the previous endpoint and its transfer evidence installed.
    const preparedFlow=incomingFlow!==this.surgicalFlowSource?(incomingFlow?surgicalFlowGroup(incomingView!,incomingFlow):null):undefined;
    this.surgicalInteraction=interaction;
    // Both roots are fixed in RAS. Avoid forcing all source children to
    // multiply their world matrices every draw. Tools still auto-update,
    // and placeInSourceFrame marks each newly assigned affine dirty.
    const fixedRoots=!!incomingView?.nativeWorldV1&&!!incomingView.episodeDisplay;
    if(this.scene)this.scene.matrixAutoUpdate=!fixedRoots;
    if(this.sourceScene?.group)this.sourceScene.group.matrixAutoUpdate=!fixedRoots;
    if(this.surgicalEffectsView!==incomingView)this.updateCorticalSignalAppearance();
    const motionStarted=performance.now(),motionApplied=this.updateAcceptedSurfaces(incomingView??undefined),motionMs=performance.now()-motionStarted;
    const traceInstall=fieldScope&&globalThis.document?.documentElement.dataset.episodeLatency!==undefined;
    if(traceInstall)measureEpisodeField('accepted-surfaces',motionStarted,fieldScope);
    const prepared=sourceMotion&&sourceMotion.scene===this.sourceScene&&sourceMotion.ordinary===this.ordinaryOpaqueMicroscope()?sourceMotion:undefined;
    const scenarioStarted=performance.now();
    this.updateScenarios(incomingView??undefined,prepared?.shift);
    this.updatePlanarPartition(incomingView);
    if(fieldScope)measureEpisodeField('scenario-and-partition',scenarioStarted,fieldScope);
    if(!this.replayActive){
      const prior=this.scanRemovalView;
      const sameRemoval=!!incomingView?.episodeDisplay&&prior?.episodeDisplay?.episodeId===incomingView.episodeDisplay.episodeId&&
        this.scanRemovalVolume===this.volume&&prior.scene===incomingView.scene&&prior.operativeExposureV1===incomingView.operativeExposureV1&&
        prior.removed===incomingView.removed;
      if(!sameRemoval){
        const scanStarted=performance.now();
        this.scanVolume?.setRemoval?.(incomingView?displayRemovalCells(incomingView):null,
          !!incomingView?.nativeWorldV1&&!!incomingView.episodeDisplay);
        if(fieldScope)measureEpisodeField('scan-removal',scanStarted,{...fieldScope,family:'removed'});
      }
      this.scanRemovalView=incomingView??undefined;this.scanRemovalVolume=this.volume;
    }else this.scanRemovalView=undefined;
    const exposureOwner=incomingView?.operativeExposureV1&&modeledAnatomy(this.volume)?.surfaceReference?.owner;
    if(incomingView&&exposureOwner){
      if(!this.exposure){this.exposure=new OperativeExposureScene();this.exposure.setSmooth(this.surfaceSmoothing!==false);this.scene.add(this.exposure.group);}
      const exposureStarted=performance.now();
      this.exposure.update(incomingView,this.volume,exposureOwner);
      if(fieldScope)measureEpisodeField('native-exposure-geometry',exposureStarted,{...fieldScope,family:'operativeExposureV1'});
      const appearanceStarted=performance.now();
      for(const [name,mesh] of this.surfaces??[])this.exposure.bindNativeSkinDomain(mesh,name,this.volume.compartments.find(l=>l.name===name)?.displayKind);
      this.exposure.appearance(this.volume,this.workspaceSettings,name=>this.surfaceVisible(name));
      if(this.panes?.anatomy)this.panes.anatomy.dataset.exposureGeometry=JSON.stringify({
        ...(!incomingView.nativeWorldV1&&incomingView.operativeExposureV1!.boneRest?{boneRest:incomingView.operativeExposureV1!.boneRest}:{}),
        ...(this.exposure.exteriorEvidence?{exteriorSkin:this.exposure.exteriorEvidence}:{}),
        surfaces:this.exposure.picks.map(m=>({name:m.name,vertices:m.geometry.attributes.position.count})),
        objects:incomingView.operativeExposureV1!.objects.filter(o=>o.status!=='retrieved').map(o=>o.id),
        edges:Object.fromEntries(Object.entries(incomingView.operativeExposureV1!.bodies).map(([k,b])=>[k,b.cutCount]))});
      if(fieldScope)measureEpisodeField('native-exposure-appearance',appearanceStarted,{...fieldScope,family:'operativeExposureV1'});
    }else if(this.exposure){
      this.exposure.clear();this.exposure.group.removeFromParent();this.exposure=undefined;
      if(this.panes?.anatomy)delete this.panes.anatomy.dataset.exposureGeometry;
    }
    if(incomingView&&!this.sourceScene)this.ensureSourceScene();
    if(this.exposure)this.exposure.setSourceSurfaces(!!this.sourceScene);
    const sourceStarted=performance.now();
    if(this.sourceScene&&incomingView)this.refreshSourceScene(prepared?.vessels);
    this.acceptedAtlas?.rebind(this.sourceScene?.nativeAtlas);
    this.syncNativeRims(incomingView);
    const sourceMs=performance.now()-sourceStarted;
    const frame=interaction?.recordedFrame,display=interaction?.preview?undefined:interaction?.playbackDisplay;
    const animationKey=frame?JSON.stringify([frame.branchId,frame.position,frame.frameIndex,incomingView?.stateId]):null;
    if(animationKey!==this.surgicalAnimationKey){
      this.surgicalAnimationKey=animationKey;
      this.surgicalAnimation=animationKey&&display?.playing&&Number.isFinite(display.startSeconds)&&Number.isFinite(display.endSeconds)&&display.endSeconds>display.startSeconds&&Number.isFinite(display.speed)&&display.speed>0?
        {key:animationKey,startedAt:performance.now(),...display}:null;
    }else if(!display?.playing||display.speed!==this.surgicalAnimation?.speed)this.surgicalAnimation=null;
    if(!this.surgicalGroup){this.surgicalGroup=new THREE.Group();this.scene.add(this.surgicalGroup);}
    if(!this.trackedHands && typeof window!=='undefined' && window.resectionApi?.handsAvailable){
      this.trackedHands=new HandOverlay();
      this.scene.add(this.trackedHands.group);
      this.trackedHands.bind(window,()=>this.requestRender(false),()=>this.panes?.anatomy);
    }
    // Pose editing is independent of the accepted tissue/effect state. Keep its
    // geometry resident while the ghost and recorded tools move by transforms.
    if(!interaction?.view){
      this.surgicalFieldResources?.clear();this.fieldOptics=null;this.surgicalWetting?.update(null,false);
      disposeObject(this.surgicalGroup);this.surgicalGroup.clear();this.surgicalSlots?.clear();this.releasedInstruments=this.leftInstruments=this.stays=undefined;
      if(this.panes?.anatomy){
        const data=this.panes.anatomy.dataset;
        for(const key of ['releasedTools','renderedToolSlots','surgicalStateId','removedCells','positionEffects','maxShiftMm','acceptedTools','steerProjection'])delete data[key];
      }
      this.surgicalEffects=null;this.surgicalEffectsView=null;this.surgicalEffectsOutcome=undefined;
      this.engineTrace.clear();this.engineTracedView=undefined;
      this.surgicalAppearanceWork=undefined;
      this.surgicalFlow=null;this.surgicalFlowSource=undefined;
      this.surgicalAnimation=null;this.surgicalAnimationKey=null;
      this.surgicalPath=null;this.surgicalPathSource=null;
      this.planningGroup=null;this.planningOverlaySource=undefined;
      this.surgicalGizmo?.detach();if(this.surgicalGhost)this.surgicalGhost.visible=false;
      this.controls.enabled=true;this.requestRender();return;
    }
    // Lazily initialize for the CPU-only renderer seams used by regression tests.
    this.surgicalSlots??=new Map();
    this.displayWork.surgicalUpdates++;
    const view=interaction.preview??interaction.view;
    if(view.nativeWorldV1?.assembliesV1)prepareInstruments(view.nativeWorldV1.assembliesV1);
    if(this.panes?.anatomy){
      this.panes.anatomy.dataset.surgicalStateId=view.stateId;
      if(view.episodeDisplay)this.panes.anatomy.dataset.episodeStale=JSON.stringify(view.episodeDisplay.stale);
      else delete this.panes.anatomy.dataset.episodeStale;
      this.panes.anatomy.dataset.removedCells=String(view.removed.length);
      // The recorded removal and liquid a picture can be checked against (hidden harness reads): removal-field
      // sub-samples removed, whole cells removed, and each law-2 body's id, level (mm) and volume (mm3).
      {const rf=(view as {cusaV4?:{removalFieldV1?:{removedSubSamples?:number;declaration?:{subSamplesPerAxis?:number}}}}).cusaV4?.removalFieldV1;
        const bodies=(view as {fluidBodiesV2?:{bodies?:Array<{id:number;levelMm:number;volumeMm3:number}>}}).fluidBodiesV2?.bodies;
        this.panes.anatomy.dataset.recordedRemoval=JSON.stringify({subSamples:rf?.removedSubSamples??null,cells:view.removed.length,
          liquid:bodies?bodies.map(b=>[b.id,Number.isFinite(b.levelMm)?+b.levelMm.toFixed(3):null,+(+b.volumeMm3).toFixed(2)]):null});}
      this.panes.anatomy.dataset.positionEffects=JSON.stringify(view.positionEffects??null);
      this.panes.anatomy.dataset.maxShiftMm=String(view.metrics.brainMaxDisplacementMm??0);
      this.panes.anatomy.dataset.acceptedTools=JSON.stringify(Object.fromEntries(Object.entries(view.slots).map(([name,s])=>[name,{instrument:s.instrument,position:s.position,quaternion:s.quaternion,inserted:s.inserted}])));
    }
    if(preparedFlow!==undefined){
      if(this.surgicalFlow){disposeObject(this.surgicalFlow);this.surgicalGroup.remove(this.surgicalFlow);}
      this.surgicalFlow=preparedFlow;this.surgicalFlowSource=incomingFlow;
      if(preparedFlow)this.surgicalGroup.add(preparedFlow);
    }
    const effectStarted=performance.now();
    if(appearanceChanged){
      if(interaction.preview)this.displayWork.previewStateInstalls++;
      const previous=this.surgicalEffectsView;
      const reuse=!!this.surgicalEffects&&!!view.nativeWorldV1&&!!view.episodeDisplay&&
        previous?.episodeDisplay?.episodeId===view.episodeDisplay.episodeId&&!interaction.preview&&!this.surgicalEffectsPreview&&
        this.surgicalEffectsOutcome===interaction.outcome&&previous.scene===view.scene&&previous.physics===view.physics&&
        previous.operativeExposureV1===view.operativeExposureV1&&previous.planarBladeManeuver===view.planarBladeManeuver&&
        previous.moved===view.moved&&previous.removed===view.removed&&previous.contact===view.contact&&
        previous.thermal===view.thermal&&previous.fluid===view.fluid&&previous.debris===view.debris&&
        previous.drillingV2===view.drillingV2&&previous.cutEdges===view.cutEdges&&previous.cuts===view.cuts&&
        previous.transectedEdges===view.transectedEdges&&previous.meshSeams===view.meshSeams&&previous.history===view.history;
      const effects=reuse?this.surgicalEffects!:surgicalEffectGroup(effectsOutsideExposure(view),!!interaction.preview,interaction.outcome);
      const previousField=this.fieldOptics;
      try{
        const floorStart=performance.now();
        this.fieldOptics=interaction.preview?null:this.fieldResources().update(
          view,this.volume?.caseHash,this.scenarioAudit,
          !this.scenarioAudit&&view.fieldFilmSupportV1?this.sourceScene?.fluidFloorGeometry():undefined,
          !this.scenarioAudit?this.wetCoatFloor():undefined);
        if(traceInstall)measureEpisodeField('liquid-surface-and-floor',floorStart,fieldScope);
      }catch(error){if(!reuse)disposeObject(effects);throw error;}
      previousField?.group.removeFromParent();
      if(reuse){effects.name='surgical-effects:'+view.stateId;effects.userData.stateId=view.stateId;}
      else if(this.surgicalEffects){disposeObject(this.surgicalEffects);this.surgicalGroup.remove(this.surgicalEffects);}
      this.surgicalEffects=effects;
      if(this.fieldOptics){
        this.surgicalEffects.add(this.fieldOptics.group);
      }
      // Source surfaces close the kerf with a smooth wall; per-cell bone dust is not drawn over it.
      this.surgicalEffects.traverse(object=>{if(object.name==='field:debris'||object.name==='effect:debris'){object.userData.sourceHidden=!!this.sourceScene;if(object.name==='field:debris')object.visible=!this.sourceScene;}});
      const body=this.surgicalEffects.getObjectByName('effect:planar-blade-q1-surface');
      if(body&&this.planarBladeSurfaceLayers?.size===1)body.userData.compartment=[...this.planarBladeSurfaceLayers][0];
      if(!reuse){this.surgicalGroup.add(this.surgicalEffects);this.displayWork.effectBuilds++;}
      this.surgicalEffectsView=view;this.surgicalEffectsOutcome=interaction.outcome;this.surgicalEffectsPreview=!!interaction.preview;
    }
    this.updateFieldAppearance();
    const effectMs=performance.now()-effectStarted;
    if(traceInstall)measureEpisodeField('field-effects',effectStarted,fieldScope);
    if(interaction.planningOverlay!==this.planningOverlaySource){
      if(this.planningGroup){disposeObject(this.planningGroup);this.surgicalGroup.remove(this.planningGroup);}
      this.planningOverlaySource=interaction.planningOverlay;
      this.planningGroup=interaction.planningOverlay?interactivePlanningGroup(interaction.planningOverlay):null;
      if(this.planningGroup)this.surgicalGroup.add(this.planningGroup);
      if(this.panes?.anatomy){
        this.panes.anatomy.dataset.planningRoutes=JSON.stringify(interaction.planningOverlay?.routes.map(r=>r.id)??[]);
        this.panes.anatomy.dataset.recordedGeometrySeal=interaction.planningOverlay?.recorded?.geometrySeal??'';
        this.panes.anatomy.dataset.recordedPolicyHash=interaction.planningOverlay?.recorded?.policyHash??'';
        this.panes.anatomy.dataset.recordedSelectedBranch=interaction.planningOverlay?.recorded?.selectedBranchId??'';
      }
    }
    this.clipSurgicalFieldEffects();
    const selectiveCusa=cusaContactModel(view)?.profile.schema===SELECTIVE_CUSA_SCHEMA;
    if(view.releasedInstrumentsV1||this.releasedInstruments){
      const released=this.releasedInstruments??=new InstrumentsInField('rigidBody');
      released.show(this.surgicalGroup,view,releasedRows(view),disposeObject);
      if(this.panes?.anatomy)this.panes.anatomy.dataset.releasedTools=JSON.stringify([...released.drawn].map(([id,{group,slot}])=>
        ({id,instrument:slot.instrument,position:group.position.toArray(),quaternion:group.quaternion.toArray(),revision:view.episodeDisplay?.fieldRevisions.rigidBodies})));
    }
    if(view.staysV1||this.stays)(this.stays??=new Stays()).update(this.surgicalGroup,view,disposeObject);
    const override=!interaction.preview&&interaction.practiceHud?this.posePacket:null;
    this.showLeftInstruments(view,override?.persistentEpisode?override.left:view.leftInstruments);
    const retained=new Set<string>();
    for(const [name,stateSlot] of Object.entries(view.slots)){
      const newest=override?.persistentEpisode?override.slots[name]:null;
      if(!(newest??stateSlot).instrument)continue;
      const old=this.surgicalSlots.get(name);
      // The scene's assembly draws a taken-up instrument at once; without one its geometry is still to come.
      const pending=!this.instrumentFor(view,(newest??stateSlot).instrument)?.assembly&&
        (view.episodeDisplay?.slotGeometryPending?.includes(name)||newest&&newest.instrument!==stateSlot.instrument);
      if(pending&&old){
        updateSurgicalToolMesh(old.group,newest??stateSlot);
        old.group.userData.parked=!!view.operativeExposureV1&&!(newest??stateSlot).inserted;
        retained.add(name);
        continue;
      }
      const recordedSlot=newest?{...stateSlot,instrument:newest.instrument,position:newest.position,quaternion:newest.quaternion,active:newest.active,
        inserted:newest.inserted,jawOpeningMm:newest.jawOpeningMm,driven:newest.driven}:stateSlot;
      // Planning guides remain visible through the existing exposure; canonical
      // withdrawn poses still belong to acceptedTools and collision state.
      if((interaction.planningOverlay||interaction.insertedInstrumentsOnly)&&!recordedSlot.inserted)continue;
      // The explicitly parked second hand stays outside this one-tool field.
      // Its canonical pose is retained for collision/admission and replay.
      if(view.planarBladeManeuver&&name!=='left'&&!recordedSlot.inserted)continue;
      const effective=interaction.effectiveActivation?.[name];
      const slot=typeof effective==='boolean'?{...recordedSlot,active:effective}:recordedSlot;
      const tool=this.instrumentFor(view,slot.instrument);if(!tool)continue;
      retained.add(name);const key=surgicalToolGeometryKey(tool,slot,false,selectiveCusa);
      if(old?.key===key)updateSurgicalToolMesh(old.group,slot);
      else {
        if(old){disposeObject(old.group);this.surgicalGroup.remove(old.group);}
        const group=surgicalToolMesh(tool,slot,false,selectiveCusa);this.surgicalSlots.set(name,{key,group,instrument:slot.instrument});this.surgicalGroup.add(group);this.displayWork.toolBuilds++;
      }
      // Latched slot activation alone does not prove that the observed
      // microstep applied a working part. Animate only explicit evidence.
      this.surgicalSlots.get(name)!.group.userData.effectiveActive=interaction.effectiveActivation?.[name]===true;
      this.surgicalSlots.get(name)!.group.userData.parked=!!view.operativeExposureV1&&!recordedSlot.inserted;
    }
    for(const [name,old] of this.surgicalSlots)if(!retained.has(name)){
      disposeObject(old.group);this.surgicalGroup.remove(old.group);this.surgicalSlots.delete(name);
    }
    this.presentParkedTools();
    if(this.panes?.anatomy)this.panes.anatomy.dataset.renderedToolSlots=JSON.stringify([...this.surgicalSlots.keys()]);
    if(override?.stateId===view.stateId)this.posePacket=null;
    else if(override&&!override.persistentEpisode&&this.surgicalSlots.size)for(const [name,entry] of this.surgicalSlots){
      const slot=override.slots[name],tool=slot&&this.instrumentFor(view,slot.instrument);
      if(tool&&surgicalToolGeometryKey(tool,slot,false,selectiveCusa)===entry.key)updateSurgicalToolMesh(entry.group,slot);
    }
    if(!interaction.preview)this.traceEngineState(view,interaction,motionApplied||!!prepared,this.posePacket?.stateId===override?.stateId?override:null);
    this.updateSurgicalGhost(interaction,view,selectiveCusa);
    if(appearanceChanged||motionApplied)this.surgicalAppearanceWork={stateId:view.stateId,startedAt,ms:performance.now()-startedAt,motionMs,motionApplied,effectMs,sourceMs};
    if(view.episodeDisplay)measureEpisodeField('viewer-install',startedAt,{episodeId:view.episodeDisplay.episodeId,revision:view.episodeDisplay.revision});
    if(!interaction.preview){this.admitDeferred(view.stateId);if(interaction.practiceHud)this.extendContinuous();}
    this.requestSurgicalRender(view,!!interaction.onUnitInstalled);
  }
  private instrumentFor(view:SurgicalView,id:string){
    const navigationInstrument=view.navigationV1?.instrument;
    const tool=view.catalog.find(tool=>tool.id===id)??(navigationInstrument?.id===id?navigationInstrument:undefined);
    const assembly=view.nativeWorldV1?.assembliesV1?.find(row=>row.instrument===id);
    return tool&&assembly?{...tool,assembly}:tool;
  }
  /** An instrument left on its arm in the field: no hand draws it and it is no free body, yet it collides and holds tissue. */
  private showLeftInstruments(view:SurgicalView,left:SurgicalView['leftInstruments']){
    if(this.surgicalGroup&&(left?.length||this.leftInstruments))
      (this.leftInstruments??=new InstrumentsInField('leftInstrument')).show(this.surgicalGroup,view,leftRows(left),disposeObject);
  }
  private positionSurgicalGhost(interaction:SurgicalInteraction){
    const ghost=this.surgicalGhost,gizmo=this.surgicalGizmo;
    if(!ghost||!gizmo||gizmo.dragging)return;
    const beside=!!interaction.practiceHud&&!interaction.preview&&this.workspaceSettings?.operativeView==='surgeon';
    this.surgicalGhostOffset.set(0,0,0);
    if(beside){
      const depth=this.controls.target.clone().project(this.camera).z;
      this.surgicalGhostOffset.set(.72,.46,depth).unproject(this.camera).sub(new THREE.Vector3(...interaction.pose.position));
    }
    ghost.position.set(...interaction.pose.position).add(this.surgicalGhostOffset);
    ghost.scale.setScalar(beside ? .14 : 1);
    gizmo.setSize(beside ? .52 : 1);
  }
  /** The editing ghost (requested pose), its transform handles and the drawn path: interaction state only. */
  private updateSurgicalGhost(interaction:SurgicalInteraction,view:SurgicalView,selectiveCusa:boolean){
    const {pose,path,selectedSlot,mode}=interaction;
    if(!this.surgicalGhost){
      this.surgicalGhost=new THREE.Group();this.scene.add(this.surgicalGhost);
      this.surgicalGizmo=new TransformControls(this.camera,this.panes.anatomy);
      this.scene.add(this.surgicalGizmo.getHelper());
      this.surgicalGizmo.addEventListener('dragging-changed',event=>{this.controls.enabled=!event.value;if(event.value)this.beginInteraction();else this.endInteraction();});
      this.surgicalGizmo.addEventListener('objectChange',()=>{
        if(this.surgicalGhost&&this.surgicalInteraction){
          const position=this.surgicalGhost.position.clone().sub(this.surgicalGhostOffset).toArray();
          this.surgicalInteraction.onPose({position,quaternion:this.surgicalGhost.quaternion.toArray()});
          this.requestRender();
        }
      });
    }
    this.surgicalGhost.visible=!interaction.readOnly&&!this.parkedGhost(interaction)&&!view.episodeDisplay?.slotGeometryPending?.includes(selectedSlot)&&
      (mode!=='navigate'||(!interaction.practiceHud&&this.workspaceSettings?.operativeView!=='surgeon'));
    this.positionSurgicalGhost(interaction);this.surgicalGhost.quaternion.set(...pose.quaternion);
    const selected=view.slots[selectedSlot],tool=selected?this.instrumentFor(view,selected.instrument):undefined;
    const ghostSlot=selected?{...selected,parameters:{...selected.parameters,...interaction.parameters},position:[0,0,0] as Point3,quaternion:[0,0,0,1] as [number,number,number,number]}:null;
    const ghostKey=tool&&ghostSlot?surgicalToolGeometryKey(tool,ghostSlot,true,selectiveCusa):null;
    if(ghostKey!==this.surgicalGhostKey){
      disposeObject(this.surgicalGhost);this.surgicalGhost.clear();this.surgicalGhostKey=ghostKey;
      if(tool&&ghostSlot){this.surgicalGhost.add(surgicalToolMesh(tool,ghostSlot,true,selectiveCusa));this.displayWork.toolBuilds++;}
    }
    if(mode==='translate'||mode==='rotate'){this.surgicalGizmo!.attach(this.surgicalGhost);this.surgicalGizmo!.setMode(mode);}else this.surgicalGizmo!.detach();
    this.controls.enabled=mode!=='draw';
    if(path!==this.surgicalPathSource){
      this.surgicalPathSource=path;
      if(path.length>1){
        const capacity=this.surgicalPath?.geometry.getAttribute('position').count??0;
        if(capacity<path.length){
          if(this.surgicalPath){disposeObject(this.surgicalPath);this.surgicalGroup!.remove(this.surgicalPath);}
          const geometry=new THREE.BufferGeometry(),size=2**Math.ceil(Math.log2(Math.max(16,path.length)));
          geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(size*3),3).setUsage(THREE.DynamicDrawUsage));
          this.surgicalPath=new THREE.Line(geometry,new THREE.LineBasicMaterial({color:'#8cffe0'}));
          this.surgicalPath.frustumCulled=false;this.surgicalGroup!.add(this.surgicalPath);this.displayWork.pathBufferBuilds++;
        }
        const attribute=this.surgicalPath!.geometry.getAttribute('position') as THREE.BufferAttribute;
        path.forEach((p,i)=>attribute.setXYZ(i,...p.position));attribute.needsUpdate=true;
        this.surgicalPath!.geometry.setDrawRange(0,path.length);this.surgicalPath!.visible=true;
      }else if(this.surgicalPath)this.surgicalPath.visible=false;
    }
  }
  /** Draw the instruments at a newly accepted state's poses and activation at once, before its tissue geometry is
   * admitted (which may wait for workers): the next frame shows the engine's accepted instrument. Only transforms
   * of the installed tool meshes change; a tool whose geometry would change waits for the full admission. */
  /** Whether some vertex of the slot's drawn tool mesh lies inside the main camera's view volume (meter only; occlusion is not tested,
   * as for the tip). */
  private toolMeshInView(name:string):boolean{
    const group=this.surgicalSlots?.get(name)?.group;
    if(!group?.visible)return false;
    const frustum=new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(this.camera.projectionMatrix,this.camera.matrixWorldInverse));
    const v=new THREE.Vector3(),sphere=new THREE.Sphere();
    let seen=false;
    group.updateWorldMatrix(true,true);
    group.traverseVisible(object=>{
      if(seen||!(object instanceof THREE.Mesh))return;
      const position=object.geometry?.getAttribute('position') as THREE.BufferAttribute|undefined;
      if(!position)return;
      // A mesh whose bounding sphere misses the view has no vertex in it: skip its vertices.
      if(!object.geometry.boundingSphere)object.geometry.computeBoundingSphere();
      if(object.geometry.boundingSphere&&!frustum.intersectsSphere(sphere.copy(object.geometry.boundingSphere).applyMatrix4(object.matrixWorld)))return;
      for(let i=0;i<position.count&&!seen;i++)if(frustum.containsPoint(v.fromBufferAttribute(position,i).applyMatrix4(object.matrixWorld)))seen=true;
    });
    return seen;
  }
  private showAcceptedPoses(interaction:SurgicalInteraction,restore=false,persistentEpisode=false,pendingGeometry:ReadonlySet<string>=new Set()){
    if(this.posePacket?.persistentEpisode&&!persistentEpisode)return;
    const view=interaction.view!,installed=this.surgicalInteraction?.view;
    if(!installed||(installed===view&&!restore)||this.surgicalInteraction?.preview||installed.scene?.sceneId!==view.scene?.sceneId||!this.surgicalSlots?.size)return;
    const selectiveCusa=cusaContactModel(view)?.profile.schema===SELECTIVE_CUSA_SCHEMA,updates:Array<[THREE.Group,SurgicalView['slots'][string]]>=[];
    for(const [name,entry] of this.surgicalSlots){
      const recorded=view.slots[name],effective=interaction.effectiveActivation?.[name];
      if(!recorded)return;
      const slot=typeof effective==='boolean'?{...recorded,active:effective}:recorded,tool=this.instrumentFor(view,slot.instrument);
      if(persistentEpisode&&pendingGeometry.has(name)&&!tool?.assembly){updates.push([entry.group,slot]);continue;}
      if(!tool)return;
      const key=surgicalToolGeometryKey(tool,slot,false,selectiveCusa);
      if(key!==entry.key){
        if(!persistentEpisode||!this.surgicalGroup)return;
        const group=surgicalToolMesh(tool,slot,false,selectiveCusa);
        disposeObject(entry.group);this.surgicalGroup.remove(entry.group);
        this.surgicalGroup.add(group);entry.group=group;entry.key=key;entry.instrument=slot.instrument;this.displayWork.toolBuilds++;
      }
      updates.push([entry.group,slot]);
    }
    for(const [group,slot] of updates)updateSurgicalToolMesh(group,slot);
    if(persistentEpisode){
      for(const [group,slot] of updates)group.userData.parked=!!view.operativeExposureV1&&!slot.inserted;
      this.presentParkedTools();
    }
    this.displayWork.acceptedPoseUpdates++;
    const slots:Record<string,DrawnSlot>={};
    for(const [name,{group,instrument}] of this.surgicalSlots){const slot=view.slots[name],effective=interaction.effectiveActivation?.[name];
      slots[name]={position:slot.position,quaternion:slot.quaternion,active:typeof effective==='boolean'?effective:!!slot.active,inserted:!!slot.inserted,instrument:view.nativeWorldV1?instrument??slot.instrument:slot.instrument,visible:group.visible,jawOpeningMm:slot.jawOpeningMm};}
    for(const [name,slot] of Object.entries(view.slots))slots[name]??={position:slot.position,quaternion:slot.quaternion,active:!!slot.active,inserted:!!slot.inserted,instrument:slot.instrument,visible:false};
    this.engineTrace.setPoses(view.stateId,slots,this.posePacket?.quantum??null);
    this.extendContinuous();
  }
  /** Record which engine-driven parts of the picture this accepted state changes (display only). Removal geometry
   * drawn by the asynchronous field wall is marked when its result is applied, not here. */
  private traceEngineState(view:SurgicalView,interaction:SurgicalInteraction,tissueMoved:boolean,
    pose:{stateId:string;quantum?:number;slots:SurgicalView['slots']}|null=null){
    const trace=this.engineTrace,previous=this.engineTracedView;this.engineTracedView=view;
    const slots:Record<string,DrawnSlot>={};
    for(const [name,slot] of Object.entries(pose?.slots??view.slots)){
      const effective=interaction.effectiveActivation?.[name];
      slots[name]={position:slot.position,quaternion:slot.quaternion,active:typeof effective==='boolean'?effective:!!slot.active,inserted:!!slot.inserted,
        instrument:view.nativeWorldV1?this.surgicalSlots.get(name)?.instrument??slot.instrument:slot.instrument,
        visible:this.surgicalSlots.get(name)?.group.visible??false,jawOpeningMm:slot.jawOpeningMm};
    }
    const field=(view as {cusaV4?:{removalFieldV1?:{removedSubSamples?:number}}}).cusaV4?.removalFieldV1;
    // An episode view (surgical-episode.ts episodeView) names the POSE revision of its hands.
    const episodeRevision=view.episodeDisplay?.poseRevision??null;
    trace.setPoses(pose?.stateId??view.stateId,slots,pose?pose.quantum??null:episodeRevision);
    trace.setGeometryState(view.stateId,{subSamples:field?.removedSubSamples??null,cells:view.removed.length,
      ...(view.episodeDisplay?{revision:view.episodeDisplay.fieldRevisions.removed}: {})});
    if(!previous||previous===view)return;
    const fields=view as unknown as Record<string,unknown>,before=previous as unknown as Record<string,unknown>;
    const differs=(names:string[])=>names.some(name=>fields[name]!==before[name]);
    if(tissueMoved||differs(['brainShiftV1','cutBoundaryTransportV1','sourcePialBoundaryV1','deformation','moved']))trace.mark('tissue');
    if(differs(['removed','operativeExposureV1','cuts'])&&!this.sourceScene?.fieldWallPending)trace.mark('geometry');
    if(differs(['fluid','fluidBodiesV2','displayFieldPoolsV1']))trace.mark('liquid');
  }
  /** The floor the wet coat lines, built only if the coat is drawn (test doubles may offer only the eager floor). */
  private wetCoatFloor(){
    const scene=this.sourceScene;
    return typeof scene?.fluidFloorLazy==='function'?scene.fluidFloorLazy(WET_COAT_TRIANGLES):scene?.fluidFloorGeometry(WET_COAT_TRIANGLES);
  }
  private fieldResources(){
    if(!this.surgicalFieldResources){
      this.surgicalFieldResources=new SurgicalFieldResources();
      // The liquid bodies arrive from their worker after the state is admitted (deferred tier): redraw.
      this.surgicalFieldResources.onAsync=()=>{
        const field=this.surgicalFieldResources?.retained??null;
        if(field&&this.surgicalEffects&&field.group.parent!==this.surgicalEffects)this.surgicalEffects.add(field.group);
        if(!this.surgicalInteraction?.preview){this.fieldOptics=field;this.engineTrace.mark('liquid');}
        this.clipSurgicalFieldEffects();this.updateFieldAppearance();this.requestRender();this.checkDeferred();};
    }
    return this.surgicalFieldResources;
  }
  /** Tiered admission. `setSurgical` applies an accepted state at once (tools, activation, HUD, exposure, the field
   * diff sent to its worker, level liquid uniforms, films); the costly layers (the removal-field wall's chunk
   * re-extraction, the legacy liquid bodies) are computed off the main thread and swapped in when ready, each for
   * the newest state it was asked for (intermediate work is dropped, never queued). Here the renderer tracks, per
   * admitted state, when that deferred tier drained: `dataset.deferredPending` ('1' while any is pending),
   * `deferredSettled()` (a promise for stills and measurements that need the exact picture) and an
   * `anatomy-deferred` event per drain with each covered state's pending window. */
  private deferredStates:{stateId:string;acceptedAt:number}[]=[];
  private deferredWaiters:(()=>void)[]=[];
  get deferredPending(){return !!this.pendingCorticalState||!!this.sourceScene?.fieldWallPending||!!this.surgicalFieldResources?.pending||!!this.admissionSlices?.size;}
  /** Admission slices let the main thread defer display work until after an accepted state's first frame.
   * Each task takes at least one slice, with a budget of ADMISSION_SLICE_MS. Only the newest slice per key runs.
   * Pending slices keep the state unsettled, so stills and the harness wait for them. `kind` marks the per-frame
   * engine record of the frame that draws the result. */
  private admissionSlices?:Map<string,{run:()=>void;kind:EngineChangeKind}>;
  private admissionSliceTimer:ReturnType<typeof setTimeout>|null=null;
  scheduleAdmissionSlice(key:string,run:()=>void,kind:EngineChangeKind='geometry'){
    (this.admissionSlices??=new Map()).delete(key);
    this.admissionSlices.set(key,{run,kind});
    this.checkDeferred();
    this.requestRender();
  }
  private queueAdmissionSlices(){
    if(!this.admissionSlices?.size||this.admissionSliceTimer!==null||this.disposed)return;
    this.admissionSliceTimer=setTimeout(()=>{this.admissionSliceTimer=null;this.runAdmissionSlices();},0);
  }
  private runAdmissionSlices(){
    const slices=this.admissionSlices;if(!slices?.size||this.disposed)return;
    const started=performance.now();
    for(const [key,slice] of slices){
      slices.delete(key);
      try{slice.run();}catch(cause){this.onError(`Display admission slice ${key} failed: ${cause instanceof Error?cause.message:String(cause)}`);}
      this.engineTrace.mark(slice.kind);this.displayWork.admissionSlices++;
      if(performance.now()-started>=ADMISSION_SLICE_MS)break;
    }
    this.requestRender();this.checkDeferred();
  }
  deferredSettled(){return this.deferredPending?new Promise<void>(resolve=>(this.deferredWaiters??=[]).push(resolve)):Promise.resolve();}
  private admitDeferred(stateId:string){
    this.deferredStates??=[];
    if(this.deferredStates.at(-1)?.stateId!==stateId)this.deferredStates.push({stateId,acceptedAt:performance.now()});
    if(this.deferredStates.length>64)this.deferredStates.splice(0,this.deferredStates.length-64);
    this.checkDeferred();
  }
  private checkDeferred(){
    const pending=this.deferredPending;
    if(this.panes?.anatomy)this.panes.anatomy.dataset.deferredPending=pending?'1':'0';
    if(pending)return;
    const drainedAt=performance.now(),states=(this.deferredStates??=[]).splice(0);
    if(states.length&&this.canvas)this.canvas.dispatchEvent(new CustomEvent('anatomy-deferred',{bubbles:true,detail:{drainedAt,
      states:states.map(s=>({stateId:s.stateId,acceptedAt:s.acceptedAt,pendingMs:drainedAt-s.acceptedAt}))}}));
    for(const resolve of (this.deferredWaiters??=[]).splice(0))resolve();
  }

  private advanceSurgicalAnimation(now:number):boolean {
    let animation=this.surgicalAnimation;
    let workingPart=false;
    for(const {group} of this.surgicalSlots?.values()??[])if(group.userData.effectiveActive&&(
      group.children.some(child=>typeof child.userData.jawBaseX==='number')||
      (group.getObjectByName('instrument:drill-bit')&&Number.isFinite(group.userData.recordedRpm)&&group.userData.recordedRpm>0)))workingPart=true;
    if(!workingPart&&!this.surgicalFlow?.userData.flowAnimation)animation=this.surgicalAnimation=null;
    const elapsed=animation?(now-animation.startedAt)*animation.speed/1000:null;
    const duration=animation?animation.endSeconds-animation.startSeconds:0;
    const active=elapsed!==null&&elapsed>=0&&elapsed<duration;
    if(this.surgicalFlow)updateSurgicalFlowAnimation(this.surgicalFlow,active?elapsed:null);
    for(const {group} of this.surgicalSlots?.values()??[])updateSurgicalToolAnimation(group,active?animation!.startSeconds+elapsed!:null,active?elapsed!/duration:null);
    if(!active)this.surgicalAnimation=null;
    return active;
  }

  setImageCursorVisible(visible:boolean){
    this.cursorObject.visible=visible;this.requestRender();
  }
  setNavigationMode(mode: 'orbit'|'pan'): void {
    this.controls.mouseButtons.LEFT=mode==='pan' ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE;
    this.controls.touches.ONE=mode==='pan' ? THREE.TOUCH.PAN : THREE.TOUCH.ROTATE;
  }

  beginInteraction():void { this.interaction.start(); }
  endInteraction():void { this.refinementStarted=performance.now();this.interaction.end(); }
  retryGraphics():void {
    if(this.disposed)return;
    const gl=this.renderer.getContext() as WebGL2RenderingContext;
    if(!gl.isContextLost()){this.onGraphicsStatus?.('ready');return;}
    const recovery=this.graphicsRecovery;
    if(recovery)recovery.restoreContext();
    else this.onError('Graphics recovery is unavailable in this session. Restart the application to restore the source-image views.');
  }

  restoreCamera(state: ViewerCameraState|null|undefined): void {
    if(!validCameraState(state))return;
    this.cameraRestored=true;this.pendingFit=null;
    const unchanged = this.camera.position.equals(new THREE.Vector3(...state.position)) &&
      this.controls.target.equals(new THREE.Vector3(...state.target)) &&
      this.camera.up.equals(new THREE.Vector3(...state.up).normalize());
    if(!unchanged)this.pendingFallbackFit=undefined;
    const distance = new THREE.Vector3(...state.position).distanceTo(new THREE.Vector3(...state.target));
    const near = Math.max(.1,distance/1000), far = Math.max(1000,distance*8);
    if (unchanged && this.camera.near === near && this.camera.far === far) return;
    this.camera.position.set(...state.position);this.controls.target.set(...state.target);this.camera.up.set(...state.up).normalize();
    this.camera.near=near;this.camera.far=far;
    this.camera.updateProjectionMatrix();this.controls.update();this.requestRender(false);
    this.updateOperativeLight();
    if(this.panes?.anatomy)this.panes.anatomy.dataset.opticalCamera=JSON.stringify(this.getCameraState());
  }

  cameraPreset(preset: 'oblique'|'anterior'|'left'|'superior'): void {
    this.fitCamera(this.mode,preset);
    this.cameraRestored=true;
    this.onCameraChange?.(this.getCameraState());
  }

  /** Explicit fit is independent of implicit workbench/mode/route updates. */
  frameCamera(mode: 'anatomy'|'instruments'=this.mode):void {
    this.mode=mode;this.fitCamera(mode);this.cameraRestored=true;
    this.onCameraChange?.(this.getCameraState());
  }

  setSourcePlane(plane: SlicePlane | null): void {
    this.sourcePlane.visible = plane !== null;
    if (plane !== null) this.activePlane = plane;
    this.updateSourcePlane();
    this.requestRender();
  }

  /** Declared task marker only; never tissue, removal, route or measurement. */
  setPublicGoal(input: ViewerPublicGoal | null): void {
    disposeObject(this.publicGoalObject); this.publicGoalObject.clear();
    const goal = checkedPublicGoal(this.volume, input);
    if (goal) {
      const marker = new THREE.Mesh(new THREE.SphereGeometry(.38, 12, 8), new THREE.MeshBasicMaterial({color: PUBLIC_GOAL_COLOR, wireframe: true, depthTest: false}));
      marker.position.set(...goal.rasMm); marker.renderOrder = 10;
      marker.userData.publicGoal = goal; this.publicGoalObject.add(marker);
    }
    this.requestRender();
  }

  /** A certified effect overlays the original MRI; source labels remain immutable. */
  setReplay(replay: ViewerReplay | null): void {
    // A requested mode switch clears an unexecuted tool even if replay rejects.
    if (replay) {
      this.setInspectionTool(null);
      this.setDiagnosticLayer(null, null);
    }
    if (this.replayActive) this.onSurfaceStatus(0);
    ++this.replayGeneration;
    this.replayWorker?.terminate();
    this.replayWorker = null;
    if (this.pendingReplayGroup) disposeObject(this.pendingReplayGroup);
    this.pendingReplayGroup = null;
    disposeObject(this.replayGroup);
    this.replayGroup.clear();
    this.replayActive = false;
    if(!this.surgicalInteraction)this.scanVolume?.setRemoval?.(null);
    this.recordedDisplay = null;
    this.passiveActive = false;
    this.passiveDisplays = [];
    this.rehearsalActive = false;
    this.rehearsalDisplays = [];
    this.replayBounds = null;
    disposeObject(this.recordedTools);
    this.recordedTools.clear();
    this.anatomy.visible = true;
    this.instrumentDisplay.setReplay(false);
    this.syncInstrumentDisplay();
    this.materials().forEach((shader) => {
      shader.uniforms.uReplayActive.value = 0;
    });
    this.requestRender();
    if (!replay) return;
    validateReplay(this.volume, replay);
    const recorded = recordedToolDisplay(this.volume, replay);
    const cameraBounds = checkedRecordedEpisodeBounds(this.volume, replay);
    this.setStructuralProposal(null);
    this.setPriorLayer(null);

    // Legacy certificates retain their original validation before entering the
    // shared display-only surface builder.
    const removed = replay.removedMask.slice();
    this.installRemovalDisplay(removed, removed, recorded ? [recorded] : [], cameraBounds,
      "executed-generated-episode", [{id:"modeled-removal",name:"Modeled removal",color:"#b7f0d8",mask:removed,removed:true}]);
  }

  /** Separate patient-source research gate; never calls generated replay acceptance. */
  setRehearsal(state: ViewerRehearsalState | null): void {
    if (!state) { if (this.rehearsalActive) this.setReplay(null); return; }
    // Withhold an invalid replacement before retaining any older effect.
    let checked: ReturnType<typeof checkedRehearsalState>;
    try { checked = checkedRehearsalState(this.volume, state); }
    catch (cause) { this.setReplay(null); throw cause; }
    if (this.rehearsalActive) {
      ++this.replayGeneration;
      // A busy worker cannot process a cancellation message while extracting a
      // surface. Replace it safely; an idle worker survives completed seeks.
      if(this.pendingReplayGroup){this.replayWorker?.terminate();this.replayWorker=null;}
      if (this.pendingReplayGroup) disposeObject(this.pendingReplayGroup);
      this.pendingReplayGroup=null;
      disposeObject(this.recordedTools);this.recordedTools.clear();
    } else this.setReplay(null);
    this.setInspectionTool(null);
    this.setDiagnosticLayer(null, null);
    this.setStructuralProposal(null);
    this.setPriorLayer(null);
    this.rehearsalActive = true;
    this.rehearsalDisplays = checked.displays;
    this.installRemovalDisplay(checked.voidMask, checked.effectMask, checked.displays,
      checked.bounds, state.scope, [
        {id:"assumed-exposure",name:"Assumed initial exposure",color:REHEARSAL_COLORS.exposure,mask:state.assumedExposureMask.slice(),removed:true},
        {id:"rehearsal-removal",name:"Modeled episode removal",color:REHEARSAL_COLORS.removal,mask:state.removedMask.slice(),removed:true},
        {id:"rehearsal-field-contact",name:"Modeled field-management contact",color:REHEARSAL_COLORS.field_management,mask:residualMask(state.fieldContactMask,checked.voidMask),removed:true},
      ]);
  }

  /** Builds derived meshes and textures only. Original source arrays never change. */
  private installRemovalDisplay(removed: Uint8Array, effects: Uint8Array,
    displays: RecordedToolDisplay[], cameraBounds: RecordedEpisodeBounds | null,
    scope: string, overlays: Array<{id:string;name:string;color:string;mask:Uint8Array;removed:boolean}>): void {
    const generation = this.replayGeneration;
    const texture = dataTexture(effects, this.volume.shape);
    // The displayed scan is carved by the same accepted removal, not hidden.
    this.scanVolume?.setRemoval?.(maskCells(removed));
    this.removedTexture.dispose();
    this.removedTexture = texture;
    this.materials().forEach((shader) => {
      shader.uniforms.uRemoved.value = texture;
      shader.uniforms.uReplayActive.value = 1;
      shader.uniforms.uRouteCount.value = 0;
    });
    this.replayActive = true;
    this.instrumentDisplay.setReplay(true);
    this.recordedDisplay = this.rehearsalActive ? null : (displays[0] ?? null);
    this.replayBounds = cameraBounds;
    for (const display of displays) this.recordedTools.add(instrumentCapsuleMeshes(display, scope, display.identity));
    disposeObject(this.inspectionTools);
    this.inspectionTools.clear();
    this.syncInstrumentDisplay();
    this.anatomy.visible = false;
    if (this.mode === "instruments" && cameraBounds && this.fittedReplayId !== cameraBounds.episodeId)
      this.fitCamera("instruments");
    this.tools.visible = false;
    const pending = new THREE.Group();
    this.pendingReplayGroup = pending;
    const layers = this.volume.compartments.map((layer, index) => ({
      id: `residual-${index}`,name: layer.name,color: layer.color,removed: false,
      kind:layer.kind,mask: residualMask(materializeLayerMask(this.volume,layer), removed),
    }));
    layers.push(...overlays.map(layer=>({...layer,kind:undefined})));
    const waiting = new Map(layers.map((layer) => [layer.id, layer]));
    this.onSurfaceStatus(waiting.size);
    const worker = this.replayWorker??new Worker(new URL("./surface.worker.ts", import.meta.url), {type: "module"});
    if(!this.replayWorker&&this.displayWork)this.displayWork.replayWorkerBuilds++;
    this.replayWorker = worker;
    let nextLayer=0,requestStarted=0;
    const sendNext=()=>{
      const layer=layers[nextLayer++];if(!layer)return;
      requestStarted=performance.now();
      // Legacy removal uses the same derived array for texture and overlay.
      // Transfer a disposable copy in that case, never the resident texture.
      const mask=layer.mask.buffer===effects.buffer?layer.mask.slice():layer.mask;
      if(this.displayWork){this.displayWork.replayRemeshedLayers++;this.displayWork.workerInputTransferBytes+=mask.byteLength;}
      // Residuals/overlays are disposable derived arrays. Source masks, MRI and
      // effect-texture storage stay owned by the renderer and are never detached.
      worker.postMessage({name:layer.id,mask,shape:this.volume.shape,affine:this.affine,kind:layer.kind,
        displaySmoothing:!layer.removed,requestGeneration:generation},[mask.buffer]);
    };
    const failed = (message: string) => {
      if (this.disposed || generation !== this.replayGeneration) return;
      this.setReplay(null);
      this.onSurfaceStatus(0);
      this.onReplayError(`Modeled anatomy could not be displayed: ${message}. The original source anatomy has been restored.`);
    };
    worker.onerror = () => failed("surface preparation failed");
    worker.onmessage = (event: MessageEvent<{name:string;positions?:Float32Array;normals?:Float32Array;smoothPositions?:Float32Array;smoothNormals?:Float32Array;smoothIndices?:Uint32Array;indices?:Uint32Array;error?:string;requestGeneration?:number;diagnostics?:SurfaceDiagnostics}>) => {
      if (this.disposed || generation !== this.replayGeneration) return;
      if(event.data.requestGeneration!==undefined&&event.data.requestGeneration!==generation)return;
      if (event.data.error) {failed(event.data.error);return;}
      const layer = waiting.get(event.data.name);
      if (!layer) {failed("unexpected surface response");return;}
      waiting.delete(event.data.name);
      const positions = event.data.positions, normals = event.data.normals;
      if (!positions || !normals || normals.length !== positions.length) {failed("missing or inconsistent source-grid surface");return;}
      const resultBytes=[positions,normals,event.data.indices,event.data.smoothPositions,event.data.smoothNormals].reduce((sum,array)=>sum+(array?.byteLength??0),0);
      if(this.displayWork)this.displayWork.workerResultTransferBytes+=resultBytes;
      this.canvas?.dispatchEvent(new CustomEvent('anatomy-work',{bubbles:true,detail:{kind:'surface-preparation',scope:'rehearsal',name:event.data.name,
        requestToResultMs:performance.now()-requestStarted,preparationMs:event.data.diagnostics?.preparationMs??null,resultTransferBytes:resultBytes}}));
      if (positions.length) {
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute("position",new THREE.BufferAttribute(positions, 3));
        geometry.setAttribute("normal",new THREE.BufferAttribute(normals, 3));
        if (event.data.indices) geometry.setIndex(new THREE.BufferAttribute(event.data.indices,1));
        let smooth = geometry;
        if (!layer.removed) {
          const {smoothPositions,smoothNormals} = event.data;
          if (!smoothPositions || !smoothNormals || smoothPositions.length !== positions.length || smoothNormals.length !== positions.length) {
            geometry.dispose();failed("smoothed residual surface buffers do not match source geometry");return;
          }
          smooth = new THREE.BufferGeometry();
          smooth.setAttribute("position",new THREE.BufferAttribute(smoothPositions,3));
          smooth.setAttribute("normal",new THREE.BufferAttribute(smoothNormals,3));
          if (event.data.indices) smooth.setIndex(new THREE.BufferAttribute(event.data.indices,1));
        }
        const mesh = new THREE.Mesh(this.surfaceSmoothing ? smooth : geometry,new THREE.MeshStandardMaterial({
          color: layer.color,roughness: 0.42,metalness: 0,transparent: true,
          opacity: layer.removed ? 0.78 : 0.66,side: THREE.DoubleSide,depthWrite: false,wireframe: layer.removed,
        }));
        placeInSourceFrame(mesh, this.affine);
        this.picking?.install(mesh,geometry);
        if (!layer.removed) {
          mesh.userData.compartment = layer.name;
          mesh.userData.replayGeometry = {source:geometry,smooth};
        }
        this.applyReplaySurfaceAppearance(mesh);
        pending.add(mesh);
      }
      this.onSurfaceStatus(waiting.size);
      if (!waiting.size) {
        disposeObject(this.replayGroup);this.replayGroup.clear();
        for (const child of [...pending.children]) this.replayGroup.add(child);
        this.pendingReplayGroup = null;this.requestRender();
      }else sendNext();
    };
    sendNext();
    this.requestRender();
  }

  /** Separate generated passive replay: two persistent capsules, no removal mask.
   * Acceptance is source-bound and fails closed before any pose is displayed. */
  setPassiveReplay(replay: ViewerPassiveReplay | null): void {
    if (!replay) {
      if (this.passiveActive) this.setReplay(null);
      return;
    }
    // Clear any prior legacy effect and both old capsules before validation.
    this.setReplay(null);
    this.setInspectionTool(null);
    this.setDiagnosticLayer(null, null);
    this.setStructuralProposal(null);
    this.setPriorLayer(null);
    const checked = checkedPassiveRecordedTools(this.volume, replay);
    this.passiveActive = true;
    this.replayActive = true;
    this.instrumentDisplay.setReplay(true);
    this.passiveDisplays = checked.displays;
    this.replayBounds = checked.bounds;
    for (const display of checked.displays)
      this.recordedTools.add(instrumentCapsuleMeshes(display, replay.scope, display.identity));
    // Generated passive motion has no removal effect; labels and MRI remain the
    // unchanged source. The existing two capsule shader slots cover every MPR.
    this.materials().forEach((shader) => { shader.uniforms.uReplayActive.value = 0; });
    this.syncInstrumentDisplay();
    if (this.mode === "instruments" && this.fittedReplayId !== replay.episodeId)
      this.fitCamera("instruments");
    this.requestRender();
  }

  /** Estimates are isolated MRI contour textures, never source or target masks. */
  setStructuralProposal(proposal: ViewerStructuralProposal | null): void {
    // Clear first so rejected or superseded evidence cannot leave a stale contour.
    this.materials().forEach((shader) => {
      shader.uniforms.uProposalActive.value = 0;
    });
    this.proposalTexture.dispose();
    this.proposalTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.materials().forEach((shader) => {
      shader.uniforms.uProposal.value = this.proposalTexture;
    });
    this.requestRender();
    if (!proposal || this.replayActive) return;
    validateStructuralProposal(this.volume, proposal);
    this.setDiagnosticLayer(null, null);
    this.setPriorLayer(null);
    const snapshot = proposal.mask.slice();
    this.proposalTexture.dispose();
    this.proposalTexture = dataTexture(snapshot, this.volume.shape);
    this.materials().forEach((shader) => {
      shader.uniforms.uProposal.value = this.proposalTexture;
      shader.uniforms.uProposalActive.value = 1;
    });
    this.requestRender();
  }

  /** A separate MRI-plane diagnostic; no route, replay, or planning data. */
  setDiagnosticLayer(layer: LoadedDiagnosticLayer | null,
                     selectedSourceSha256: string | null): CheckedDiagnosticLayer | null {
    this.materials().forEach((shader) => { shader.uniforms.uDiagnosticActive.value = 0; });
    this.diagnosticStateTexture.dispose();
    this.diagnosticCoverageTexture.dispose();
    this.diagnosticStateTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.diagnosticCoverageTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.materials().forEach((shader) => {
      shader.uniforms.uDiagnosticState.value = this.diagnosticStateTexture;
      shader.uniforms.uDiagnosticCoverage.value = this.diagnosticCoverageTexture;
    });
    this.requestRender();
    if (!layer) return null;
    // A rejected diagnostic must not leave an earlier planning overlay visible.
    // Keep the null path narrow so hiding this layer does not alter other modes.
    this.setReplay(null);
    this.setStructuralProposal(null);
    this.setPriorLayer(null);
    this.setInspectionTool(null);
    this.setPublicGoal(null);
    this.routeSignature = "[]";
    this.updateRoutes([]);
    if (!selectedSourceSha256) throw new Error("The displayed diagnostic source SHA is unavailable.");
    const checked = validateDiagnosticLayer(layer, this.volume, selectedSourceSha256);
    const positive = new Uint8Array(layer.stateXYZ.length);
    for (let i = 0; i < positive.length; i++) positive[i] = layer.stateXYZ[i] === 1 ? 1 : 0;
    this.diagnosticStateTexture.dispose();
    this.diagnosticCoverageTexture.dispose();
    this.diagnosticStateTexture = dataTexture(positive, checked.shape);
    this.diagnosticCoverageTexture = dataTexture(layer.coverageXYZ.slice(), checked.shape);
    this.materials().forEach((shader) => {
      shader.uniforms.uDiagnosticState.value = this.diagnosticStateTexture;
      shader.uniforms.uDiagnosticCoverage.value = this.diagnosticCoverageTexture;
      shader.uniforms.uDiagnosticActive.value = 1;
    });
    this.requestRender();
    return checked;
  }

  /** Population maps have independent values, FOV coverage, and physical frame. */
  setPriorLayer(layer: ViewerPriorLayer | null): ViewerPriorLayer | null {
    this.materials().forEach((shader) => {
      shader.uniforms.uPriorActive.value = 0;
    });
    this.priorTexture.dispose();
    this.priorCoverageTexture.dispose();
    this.priorTexture = dataTexture(new Float32Array(1), [1, 1, 1]);
    this.priorCoverageTexture = dataTexture(new Uint8Array(1), [1, 1, 1]);
    this.materials().forEach((shader) => {
      shader.uniforms.uPrior.value = this.priorTexture;
      shader.uniforms.uPriorCoverage.value = this.priorCoverageTexture;
    });
    this.requestRender();
    if (!layer || this.replayActive) return null;
    validatePriorLayer(this.volume, layer);
    this.setDiagnosticLayer(null, null);
    const snapshot: ViewerPriorLayer = {
      ...layer,
      values: layer.values.slice(),
      coverage: layer.coverage.slice(),
      shape: [...layer.shape],
      affine: layer.affine.map((row) => [...row]),
    };
    // A selected prior and an estimated envelope are separate inspection modes.
    this.setStructuralProposal(null);
    this.priorTexture.dispose();
    this.priorCoverageTexture.dispose();
    this.priorTexture = dataTexture(snapshot.values, snapshot.shape);
    this.priorCoverageTexture = dataTexture(snapshot.coverage, snapshot.shape);
    const inverse = inverseAffine(snapshot.affine);
    const tolerance = priorSamplingTolerance(snapshot)!;
    this.materials().forEach((shader) => {
      shader.uniforms.uPrior.value = this.priorTexture;
      shader.uniforms.uPriorCoverage.value = this.priorCoverageTexture;
      shader.uniforms.uPriorActive.value = 1;
      shader.uniforms.uPriorKind.value =
        snapshot.mapKind === "structural_mask" ? 1 : 0;
      shader.uniforms.uWorldToPrior.value.copy(matrix(inverse));
      shader.uniforms.uPriorShape.value.set(...snapshot.shape);
      shader.uniforms.uPriorVoxelTolerance.value.set(...tolerance);
    });
    this.requestRender();
    return snapshot;
  }

  private updateSourcePlane(): void {
    const [a, b, c] = PLANE_AXES[this.activePlane],
      values = this.sourcePlane.geometry.attributes.position
        .array as Float32Array;
    [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
    ].forEach(([u, v], index) => {
      const point = [...this.cursor];
      point[a] = this.bounds[u][a];
      point[b] = this.bounds[v][b];
      point[c] = this.cursor[c];
      values.set(point, index * 3);
    });
    this.sourcePlane.geometry.attributes.position.needsUpdate = true;
    this.sourcePlane.geometry.computeBoundingSphere();
  }

  private sourceToRas(point: number[]): THREE.Vector3 {
    const sign = this.volume.frame.startsWith("LPS") ? -1 : 1;
    return new THREE.Vector3(point[0] * sign, point[1] * sign, point[2]);
  }

  private updateRoutes(routes: ViewerRoute[]): void {
    disposeObject(this.tools);
    this.tools.clear();
    const shown = routes.slice(0, 3);
    this.selectedRouteIndex=shown.findIndex(route=>route.scope==='geometric-approach'&&route.selected);
    const capsules: InstrumentCapsuleDisplay[] = [];
    shown.forEach((route, index) => {
      const entry = this.sourceToRas(route.entry_mm),
        tip = this.sourceToRas(route.target_mm),
        axis = tip.clone().sub(entry).normalize();
      const shaftStart = tip
          .clone()
          .addScaledVector(axis, -route.tool.working_length_mm),
        shaftEnd = tip.clone().addScaledVector(axis, -route.tool.tip_length_mm);
      const { color, slot } = routeAppearance(route, index);
      const geometric=route.scope==='geometric-approach';
      const selected=route.selected!==false;
      const addPart = (part: THREE.Object3D) => {
        part.userData.comparisonSlot = slot;
        part.userData.routeId = route.route_id;
        this.tools.add(part);
      };
      const capsule = (
        a: THREE.Vector3,
        b: THREE.Vector3,
        radius: number,
        active: boolean,
      ) => {
        const mesh = new THREE.Mesh(
          new THREE.CapsuleGeometry(radius, a.distanceTo(b), 5, 16),
          new THREE.MeshStandardMaterial({
            color,
            metalness: active ? 0.2 : 0.62,
            roughness: active ? 0.3 : 0.23,
            transparent: true,
            opacity: geometric ? (selected ? .22 : .08) : active ? 1 : 0.9,
            depthWrite: !geometric,
          }),
        );
        mesh.position.copy(a).add(b).multiplyScalar(0.5);
        mesh.quaternion.setFromUnitVectors(
          new THREE.Vector3(0, 1, 0),
          b.clone().sub(a).normalize(),
        );
        addPart(mesh);
      };
      if(geometric){
        capsule(entry,tip,route.tool.shaft_radius_mm,false);
        const axisStart=entry.clone().addScaledVector(axis,-18),axisEnd=tip.clone();
        const instrument=new THREE.Mesh(new THREE.CylinderGeometry(.32,.32,axisStart.distanceTo(axisEnd),12),new THREE.MeshStandardMaterial({color,roughness:.35,transparent:true,opacity:selected ? .95 : .35}));
        instrument.position.copy(axisStart).add(axisEnd).multiplyScalar(.5);instrument.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),axis);instrument.userData.geometryRole='virtual-axis';addPart(instrument);
        for(const [position,role,radius] of [[entry,'entry',1.2],[tip,'target',1.6]] as const){
          const marker=new THREE.Mesh(new THREE.SphereGeometry(radius,16,12),new THREE.MeshBasicMaterial({color,depthTest:false,transparent:true,opacity:selected?1:.55}));marker.position.copy(position);marker.userData.geometryRole=role;marker.renderOrder=5;addPart(marker);
        }
        const ring=new THREE.Mesh(new THREE.RingGeometry(Math.max(.5,route.tool.shaft_radius_mm-.2),route.tool.shaft_radius_mm+.2,48),new THREE.MeshBasicMaterial({color,side:THREE.DoubleSide,transparent:true,opacity:selected ? .95 : .4,depthTest:false}));
        ring.position.copy(entry);ring.quaternion.setFromUnitVectors(new THREE.Vector3(0,0,1),axis);ring.userData.geometryRole='entry-footprint';ring.renderOrder=4;addPart(ring);
      }else{
        capsule(shaftStart, shaftEnd, route.tool.shaft_radius_mm, false);
        capsule(shaftEnd, tip, route.tool.tip_radius_mm, true);
      }
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([entry, tip]),
        new THREE.LineDashedMaterial({
          color,
          transparent: true,
          opacity: selected ? .85 : .3,
          dashSize: 2,
          gapSize: 1.4,
          depthTest: false,
        }),
      );
      line.computeLineDistances();
      line.renderOrder = 4;
      addPart(line);
      if (route.window) {
        const ring = new THREE.Mesh(
          new THREE.RingGeometry(
            Math.max(0.1, route.window.radius_mm - 0.24),
            route.window.radius_mm + 0.24,
            48,
          ),
          new THREE.MeshBasicMaterial({
            color,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: 0.95,
          }),
        );
        ring.position.copy(this.sourceToRas(route.window.center_mm));
        ring.quaternion.setFromUnitVectors(
          new THREE.Vector3(0, 0, 1),
          this.sourceToRas(route.window.normal_inward).normalize(),
        );
        addPart(ring);
      }
      const failure = route.geometry?.failures?.[0];
      if (failure) {
        const marker = new THREE.Mesh(
          new THREE.SphereGeometry(1.5, 16, 12),
          new THREE.MeshBasicMaterial({
            color: FAILURE_COLOR,
            depthTest: false,
          }),
        );
        marker.position.copy(this.sourceToRas(failure.position_mm));
        marker.renderOrder = 6;
        marker.userData.failure = failure.reason;
        addPart(marker);
      }
      capsules.push({ shaftStart: (geometric?entry:shaftStart).toArray(), shaftEnd: (geometric?tip:shaftEnd).toArray(), tip: tip.toArray(),
        shaftRadius: route.tool.shaft_radius_mm, tipRadius: route.tool.tip_radius_mm, color });
    });
    this.instrumentDisplay.setRoutes(capsules);
    this.syncInstrumentDisplay();
    if (this.mode === "instruments"&&!this.cameraRestored) this.fitCamera("instruments");
  }

  /** Canonical RAS initial pose only; no route conversion, motion or tissue effect. */
  setInspectionTool(input: ViewerInspectionTool | null): InspectionToolDisplay | null {
    disposeObject(this.inspectionTools);
    this.inspectionTools.clear();
    try {
      const display = this.instrumentDisplay.setInspection(this.volume, input);
      if (!display) return null;
      this.inspectionTools.add(inspectionToolMeshes(display));
      return display;
    } catch (cause) {
      this.instrumentDisplay.setInspection(this.volume, null);
      disposeObject(this.inspectionTools);
      this.inspectionTools.clear();
      throw cause;
    } finally {
      this.syncInstrumentDisplay();
      this.requestRender();
    }
  }

  /** Shader slots describe visible capsules, independently of A/B route identity. */
  private syncInstrumentDisplay(): void {
    this.tools.visible = this.instrumentDisplay.routeVisible;
    this.inspectionTools.visible = this.instrumentDisplay.inspected !== null;
    this.recordedTools.visible = this.replayActive && (this.recordedDisplay !== null || this.passiveDisplays.length > 0 || this.rehearsalDisplays.length > 0);
    const shown = this.rehearsalActive ? this.rehearsalDisplays : this.passiveActive ? this.passiveDisplays :
      this.recordedTools.visible ? [this.recordedDisplay!] : this.instrumentDisplay.displayed;
    this.materials().forEach((shader) => {
      shader.uniforms.uRouteCount.value = shown.length;
      if(shader.uniforms.uSelectedRoute)shader.uniforms.uSelectedRoute.value=this.instrumentDisplay.routeVisible?this.selectedRouteIndex:-1;
      shown.forEach((capsule, index) => {
        const set = (name: string, point: readonly number[]) => shader.uniforms[name].value[index].set(point[0], point[1], point[2]);
        set("uShaftStart", capsule.shaftStart);
        set("uShaftEnd", capsule.shaftEnd);
        set("uTipEnd", capsule.tip);
        shader.uniforms.uRadii.value[index].set(capsule.shaftRadius, capsule.tipRadius);
        shader.uniforms.uRouteColors.value[index].set(capsule.color).convertLinearToSRGB();
      });
    });
  }

  private ctAngiogramFrame(): boolean {
    return !!this.volume.displayIdentity && /\bCTA\b|\bCT[- _]+angiogra/i.test(this.volumeModality) &&
      (this.workspaceSettings?.presentation === 'segmentation' || this.workspaceSettings?.presentation === 'vascular') &&
      this.volume.compartments.some(layer => surfaceKind(layer.kind) === 'vessel' && this.visible[layer.name] !== false);
  }

  fitCamera(mode: "anatomy" | "instruments" = this.mode, preset?: 'oblique'|'anterior'|'left'|'superior'): void {
    if(this.omittedModelLayers?.size){
      // Explicit fitting still uses the exact modeled geometry of the prior
      // fit policy, including hidden layers. Acquire it only for this demand.
      this.pendingFallbackFit={mode,preset};
      const requested=this.requestedSourceMotion;
      this.installSurgicalState(requested?.next??this.modelStage?.next??this.volume,requested?.interaction??this.modelStage?.interaction??this.surgicalInteraction);
      return;
    }
    const pane = this.panes.anatomy.getBoundingClientRect();
    if (pane.width < 1 || pane.height < 1) {
      this.pendingFit = mode;
      return;
    }
    this.pendingFit = null;
    const contextBounds=this.workspaceSettings?.presentation==='scan'?this.bounds:this.patientBounds??this.bounds;
    let box = physicalBounds(this.anatomy);
    if (box.isEmpty())
      box = new THREE.Box3(
        new THREE.Vector3(...contextBounds[0]),
        new THREE.Vector3(...contextBounds[1]),
      );
    else box.expandByScalar(12);
    const framingPoints=this.scanFramingPoints;
    if(this.scanVolume?.active&&framingPoints.length){const support=new THREE.Box3().setFromArray(framingPoints);box.union(support.expandByScalar(3));}
    const visibleTools = this.recordedTools.visible ? this.recordedTools : this.instrumentDisplay.inspected ? this.inspectionTools : this.tools;
    if (mode === "instruments" && this.replayActive && this.replayBounds) {
      const [low, high] = this.replayBounds.boundsRasMm;
      box.union(new THREE.Box3(new THREE.Vector3(...low), new THREE.Vector3(...high))).expandByScalar(8);
      this.fittedReplayId = this.replayBounds.episodeId;
    } else if (mode === "instruments" && visibleTools.visible && !new THREE.Box3().setFromObject(visibleTools).isEmpty())
      box.union(new THREE.Box3().setFromObject(visibleTools)).expandByScalar(8);
    if(mode==='instruments'&&this.surgicalGroup?.visible){
      // Standard rehearsal slots are separate from legacy route/replay tools.
      // Include both complete bodies, even when a recorded slot is withdrawn;
      // the edit ghost and effect markers are not framing evidence.
      for(const {group} of this.surgicalSlots.values())if(group.visible){
        const toolBounds=physicalBounds(group);
        if(!toolBounds.isEmpty())box.union(toolBounds.expandByScalar(8));
      }
    }
    const centre = box.getCenter(new THREE.Vector3()),
      size = box.getSize(new THREE.Vector3());
    const aspect = Math.max(0.2, pane.width / Math.max(pane.height, 1));
    const vertical = THREE.MathUtils.degToRad(this.camera.fov),
      horizontal = 2 * Math.atan(Math.tan(vertical / 2) * aspect);
    // An anterior approach usually places the posterior dural sinuses behind
    // the arteries. Keep full anatomy in the frame and leave named views and
    // restored cameras at their requested physical poses.
    const orientation = preset ?? (mode === 'anatomy' && this.ctAngiogramFrame() ? 'cta-anterior-oblique' : 'oblique');
    const directions = {oblique:[.88,-1.65,.8],anterior:[0,1,0],left:[-1,0,0],superior:[0,0,1],
      'cta-anterior-oblique':[.12,.88,.46]};
    const direction = new THREE.Vector3(...directions[orientation] as [number,number,number]).normalize();
    this.camera.up.set(...(preset==='superior' ? [0,1,0] : [0,0,1]) as [number,number,number]);
    const right = new THREE.Vector3()
      .crossVectors(this.camera.up, direction)
      .normalize();
    const up = new THREE.Vector3().crossVectors(direction, right).normalize();
    let distance = 40;
    for (const x of [box.min.x, box.max.x])
      for (const y of [box.min.y, box.max.y])
        for (const z of [box.min.z, box.max.z]) {
          const relative = new THREE.Vector3(x, y, z).sub(centre),
            depth = relative.dot(direction);
          distance = Math.max(
            distance,
            depth + Math.abs(relative.dot(right)) / Math.tan(horizontal / 2),
            depth + Math.abs(relative.dot(up)) / Math.tan(vertical / 2),
          );
        }
    distance *= 1.06;
    // Rounded patient anatomy leaves most expanded AABB corners empty. Fit
    // its actual unchanged vertices; recorded instrument/replay envelopes keep
    // the conservative complete-bounds calculation above.
    const surfaceDistance=mode==='anatomy' && !this.replayActive && !this.passiveActive
      ? surfaceCameraDistance(this.anatomy,centre,direction,right,up,vertical,aspect) : null;
    if(surfaceDistance!==null)distance=surfaceDistance;
    if(this.scanVolume?.active&&framingPoints.length){
      let scanDistance=40;const p=new THREE.Vector3();
      for(let i=0;i<framingPoints.length;i+=3){p.fromArray(framingPoints,i).sub(centre);const depth=p.dot(direction);scanDistance=Math.max(scanDistance,depth+(Math.abs(p.dot(right))+3)/Math.tan(horizontal/2),depth+(Math.abs(p.dot(up))+3)/Math.tan(vertical/2));}
      distance=Math.max(distance,scanDistance*1.08);
    }
    this.camera.position.copy(centre).addScaledVector(direction, distance);
    this.panes.anatomy.dataset.cameraFit = JSON.stringify({
      mode,
      orientation,
      centre: centre.toArray(),
      size: size.toArray(),
      distanceMm: distance,
      fitGeometry: surfaceDistance===null ? 'complete-bounds' : 'source-surface-vertices',
      surfaces: this.surfaces.size,
    });
    this.controls.target.copy(centre);
    this.camera.near = Math.max(0.1, distance / 1000);
    this.camera.far = Math.max(1000, distance * 8);
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.requestRender();
  }

  /** Select the accepted section material without changing the linked source-image cursor. */
  pickMaterialSection(clientX:number,clientY:number):string|null{
    const cap=this.sectionCap,inspection=cap?.inspection;
    if(!cap||!inspection)return null;
    const rect=this.panes.anatomy.getBoundingClientRect();
    this.pickRay.setFromCamera(new THREE.Vector2((clientX-rect.left)*2/rect.width-1,1-(clientY-rect.top)*2/rect.height),this.camera);
    const [hit]=this.pickRay.intersectObject(cap.mesh);
    const layer=cap.layerAt(hit?.uv);
    const admitted=this.surgicalInteraction?.view;
    const surface=admitted?.vesselLumenV1&&this.sourceScene?.picks;
    const vesselHits=surface?this.pickRay.intersectObjects(surface.filter(mesh=>
      mesh.name.startsWith('operative-vessel-lumen:')||mesh.name.startsWith('source-vessels:')),false)
      .filter(item=>(this.extraClipPlanes??[]).every(plane=>plane.distanceToPoint(item.point)>=-1e-5))
      .slice(0,12).map(item=>({mesh:item.object.name,point:item.point.toArray(),distance:item.distance})):undefined;
    this.canvas?.dispatchEvent(new CustomEvent('anatomy-material-section-pick',{bubbles:true,detail:{
      stateId:inspection.stateId,layer,regionId:admitted?.scene.regions.find(region=>region.name===layer)?.id??0,
      classification:cap.classificationAt(hit?.uv),point:hit?.point.toArray()??null,rgba:cap.rgbaAt(hit?.uv),vesselHits,
    }}));
    return layer;
  }

  /** The objects a pick ray may hit (displayed anatomy, the exposure and source surfaces, replay geometry). */
  private pickTargets(): THREE.Object3D[] {
    return [
        ...(this.sourcePlane.visible ? [this.sourcePlane] : []),
        ...(this.sectionCap?.mesh.visible?[this.sectionCap.mesh]:[]),
        ...(this.anatomy.visible
          ? Array.from(this.surfaces.values()).filter((mesh) => mesh.visible && (mesh.material as THREE.MeshStandardMaterial).opacity > 0)
          : []),
        ...(this.anatomy.visible?(this.exposure?.picks??[]):[]),
        ...(this.anatomy.visible?(this.sourceScene?.picks??[]).filter(mesh=>(mesh.material as THREE.MeshStandardMaterial).opacity>0):[]),
        ...(this.anatomy.visible?[...(this.planarRemainder?.values()??[])].filter(mesh=>mesh.visible&&(mesh.material as THREE.MeshStandardMaterial).opacity>0):[]),
        ...(this.anatomy.visible?(this.surgicalEffects?.children??[]).filter(object=>object.name==='effect:planar-blade-q1-surface'&&object.visible):[]),
        ...this.replayGroup.children.filter((mesh) => mesh.visible &&
          (!(mesh instanceof THREE.Mesh)||Array.isArray(mesh.material)||mesh.material.opacity>0)),
    ];
  }
  /** Viewer-only. A new double-click off the registered cortex clears the mark. */
  markCortex(clientX:number,clientY:number){
    const view=this.surgicalInteraction?.view,scene=this.sourceScene;
    if(!view?.nativeWorldV1||!view.episodeDisplay||!scene?.sharedPia||this.surgicalInteraction?.preview)return;
    const rect=this.panes.anatomy.getBoundingClientRect();
    this.pickRay.setFromCamera(new THREE.Vector2(2*(clientX-rect.left)/rect.width-1,1-2*(clientY-rect.top)/rect.height),this.camera);
    const hit=this.firstSurfaceHit();
    scene.pialAppearance.mark(view.episodeDisplay.episodeId,hit);
    this.requestRender(false);
  }
  instrumentUnder(clientX:number, clientY:number) {
    const r=this.panes.anatomy.getBoundingClientRect();
    if(!(r.width>0 && r.height>0))return null;
    this.pickRay.setFromCamera(new THREE.Vector2(2*(clientX-r.left)/r.width-1,1-2*(clientY-r.top)/r.height),this.camera);
    return instrumentHit(this.pickRay,this.surgicalSlots,[...(this.extraClipPlanes??[]),...(this.clipPlane?[this.clipPlane]:[])]);
  }
  private displayedHitAt(clientX: number, clientY: number) {
    const rect = this.panes.anatomy.getBoundingClientRect();
    if (!(rect.width > 0 && rect.height > 0) || clientX < rect.left || clientY < rect.top ||
        clientX > rect.right || clientY > rect.bottom) return null;
    this.pickRay.setFromCamera(new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, (-(clientY - rect.top) / rect.height) * 2 + 1), this.camera);
    return this.firstSurfaceHit();
  }
  private depthSubmission?:{serial:number;scene:number;resolved?:number};
  /** The renderer may already have installed another field, pose or camera
   * before the queued reader runs. A failed submission cannot supply depth. */
  submittedSurface(serial:number,episodeId:string):string|null {
    const sent=this.depthSubmission,view=this.lastSubmittedSurgicalView;
    if(!sent||sent.serial!==serial||serial!==this.renderSerial||sent.scene!==this.sceneRevision||
       this.disposed||this.graphicsLost||!this.gpuSync||!view?.nativeWorldV1||view.episodeDisplay?.episodeId!==episodeId||
       this.surgicalInteraction?.view!==view||this.surgicalInteraction.preview)return null;
    return sent.resolved===undefined?'frame:'+serial:'microscope:'+sent.resolved;
  }
  /** The first displayed operative surface at this screen point, in RAS mm. */
  surfaceUnder(clientX: number, clientY: number): Point3 | null {
    return this.displayedHitAt(clientX, clientY)?.point.toArray() ?? null;
  }
  surfaceSite(clientX:number,clientY:number) {
    const hit=this.displayedHitAt(clientX,clientY);
    const local=hit?.normal??hit?.face?.normal;
    if(!hit||!local)return null;
    const normal=local.clone().applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld));
    if(!(normal.lengthSq()>.99))return null;
    if(normal.dot(this.pickRay.ray.direction)>0)normal.negate();
    return {point:hit.point.toArray(),normal:normal.toArray(),object:hit.object.name};
  }
  /** Sandbox, read-only: the first displayed operative surface along a ray from `origin` (RAS mm, unit `direction`): its distance and
   * the material of the region it belongs to, or null. The caller decides what a distance means. */
  surfaceAlong(origin: Point3, direction: Point3): {distance: number; material: string | null; object: string} | null {
    // R1: the same ray against the same installed scene has the same answer. Every installation, pose,
    // pending admission, clip and camera change bumps `sceneRevision` (requestRender); only the fence poll
    // does not, and it changes no geometry. A source motion or model stage in progress always recomputes.
    // `native-depth-ray-every-call` recomputes every call.
    const planes = [...(this.extraClipPlanes ?? []), ...(this.clipPlane ? [this.clipPlane] : [])];
    const key = [...origin, ...direction, ...planes.flatMap(p => [p.normal.x, p.normal.y, p.normal.z, p.constant])].join(',');
    const held = this.surfaceAlongHeld;
    const reusable = !this.requestedSourceMotion && !this.modelStage && !useReference('native-depth-ray-every-call');
    if (reusable && held && held.key === key && held.revision === this.sceneRevision) return held.hit && {...held.hit};
    this.pickRay.set(new THREE.Vector3(...origin), new THREE.Vector3(...direction).normalize());
    const hit = this.firstSurfaceHit();
    let answer: {distance: number; material: string | null; object: string} | null = null;
    if (hit) {
      const name = hit.object?.userData?.compartment;
      const material = typeof name === 'string' ? this.surgicalInteraction?.view?.scene?.regions?.find(region => region.name === name)?.material ?? null : null;
      answer = {distance: hit.distance, material, object: hit.object.name, ...retainedHitEvidence(hit)};
    }
    this.surfaceAlongHeld = reusable ? {key, revision: this.sceneRevision, hit: answer && {...answer}} : undefined;
    return answer;
  }
  private surfaceAlongHeld?: {key: string; revision: number; hit: {distance: number; material: string | null; object: string} | null};
  /** Sandbox, read-only: how far along a ray (RAS mm, unit `direction`) the outer surface of the skull lies as it was before any cut. */
  uncutBoneAlong(origin: Point3, direction: Point3): number | null {
    this.pickRay.set(new THREE.Vector3(...origin), new THREE.Vector3(...direction).normalize());
    return this.sourceScene?.uncutBoneAlong(this.pickRay) ?? null;
  }
  /** Sandbox, read-only: the latest cut as drawn (rim, floor samples, ray test against the drawn surfaces), or null. */
  inspectionGeometry(preferBone = false, near: Point3 | null = null) { return this.sourceScene?.inspectionGeometry(preferBone, near) ?? null; }
  /** The inspection view looks at the tissue. An instrument that holds tissue is drawn, since the wound is open because of it, and so are lines and
   * instruments left in the field. A hand's instrument that holds nothing is not drawn (a handpiece on the bore's axis fills the view and hides
   * the cut), nor are the effect marks; both are drawn again on return. Only the drawing changes; poses, contact and the engine are untouched. */
  setInstrumentsHidden(hidden: boolean): void {
    this.instrumentsHidden = hidden;
    this.presentParkedTools();
    this.showInstruments();
    this.requestRender(false);
  }
  private instrumentsHidden = false;
  /** Inspect cut looks along this cut (null: no longer): the lamp stands off the view along the cut and not across it, where one lip would shade
   * the other and the floor. A length of 5 mm is shown at the depth looked at. In the assisted display
   * (viewer.css) its depth stands beside the cut at even steps. */
  setCutInView(line: CutLine | null): void {
    this.cutInView = line;
    cutLampUniform.value = line ? 1 : 0;
    this.cutMarks?.remove(); this.cutMarks = undefined;
    if (line) {
      const marks = this.cutMarks = document.createElement('div'), add = (name: string, text: string) => {
        const mark = document.createElement('div'); mark.className = name; mark.textContent = text; marks.append(mark); return mark;
      };
      marks.className = 'inspect-marks';
      add('inspect-scale', '5 mm').setAttribute('aria-label', 'Scale: 5 mm');
      for (const {depthMm} of line.probes) add('inspect-depth', depthMm.toFixed(1)).setAttribute('aria-label', `Depth ${depthMm.toFixed(1)} mm`);
      this.panes.anatomy.append(marks);
    }
    this.updateOperativeLight();
    this.requestRender(false);
  }
  private cutInView: CutLine | null = null;
  private cutMarks?: HTMLElement;
  private placeCutMarks(): void {
    const line = this.cutInView;
    if (!line || !this.cutMarks) return;
    const {clientWidth: width, clientHeight: height} = this.panes.anatomy, point = new THREE.Vector3();
    const heightMm = 2 * this.camera.position.distanceTo(this.controls.target) * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2);
    const [scale, ...depths] = Array.from(this.cutMarks.children) as HTMLElement[];
    scale.style.width = `${(5 * height / heightMm).toFixed(1)}px`;
    this.camera.updateMatrixWorld();
    const at = line.probes.map(probe => { point.set(...probe.at).project(this.camera); return [(point.x + 1) * width / 2, (1 - point.y) * height / 2]; });
    depths.forEach((mark, i) => {
      // Off the line, on the side that is upper in the picture.
      const from = at[Math.max(0, i - 1)], to = at[Math.min(at.length - 1, i + 1)], long = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1;
      const side = to[0] < from[0] ? -1 : 1, x = at[i][0] + 18 * side * (to[1] - from[1]) / long, y = at[i][1] - 18 * side * (to[0] - from[0]) / long;
      mark.style.transform = `translate(${Math.max(14, Math.min(width - 14, x)).toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,-50%)`;
      mark.style.visibility = x > 0 && x < width && y > 0 && y < height ? '' : 'hidden';
    });
  }
  /** A flight past an instrument's body draws the instruments again as soon as none of them fills the view, at the latest when it ends. */
  private showInstruments(): void {
    if (!this.surgicalGroup) return;
    const pane = this.panes.anatomy, view = {camera: {position: this.camera.position.toArray(), target: this.controls.target.toArray(), up: this.camera.up.toArray(),
      verticalFovDeg: this.camera.fov}, pane: {width: pane.clientWidth, height: pane.clientHeight}};
    if (this.surgicalEffects) this.surgicalEffects.visible = !this.instrumentsHidden;
    this.surgicalGroup.visible = !(this.flight && [...this.surgicalSlots?.values() ?? []].some(({group}) =>
      fillsView(view, {tip: group.position.toArray(), axis: new THREE.Vector3(0, 0, 1).applyQuaternion(group.quaternion).toArray()})));
  }
  /** Move the camera, target, up and field of view to a state over `ms` (ease in-out); `done` runs once at the end. Any other camera
   * change, a drag or a new flight, ends the flight where it is. */
  flyCamera(state: ViewerCameraState, fovDeg: number, ms: number, done?: () => void): void {
    if (this.flight) cancelAnimationFrame(this.flight.frame);
    this.interaction.start();   // frames of the flight are interaction frames; the settled frame follows its end (as after a drag)
    const from = {position: this.camera.position.clone(), target: this.controls.target.clone(), up: this.camera.up.clone(), fov: this.camera.fov};
    const to = {position: new THREE.Vector3(...state.position), target: new THREE.Vector3(...state.target), up: new THREE.Vector3(...state.up).normalize(), fov: fovDeg};
    const start = performance.now(), flight = {frame: 0};
    this.flight = flight;
    const step = () => {
      if (this.flight !== flight || this.disposed) return;
      const t = Math.min(1, (performance.now() - start) / ms), e = t < .5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
      this.camera.position.lerpVectors(from.position, to.position, e); this.controls.target.lerpVectors(from.target, to.target, e);
      this.camera.up.lerpVectors(from.up, to.up, e).normalize(); this.camera.fov = from.fov + (to.fov - from.fov) * e;
      this.camera.updateProjectionMatrix(); this.controls.update(); this.requestRender(false); this.updateOperativeLight();
      if (t < 1) { flight.frame = requestAnimationFrame(step); this.showInstruments(); }
      else { this.flight = undefined; this.showInstruments(); this.cameraRestored = true; this.endInteraction(); done?.(); }
    };
    flight.frame = requestAnimationFrame(step);
  }
  private flight?: {frame: number};
  private firstSurfaceHit(): THREE.Intersection | null {
    const planes = [...(this.extraClipPlanes ?? []), ...(this.clipPlane ? [this.clipPlane] : [])];
    const view=this.surgicalInteraction?.view,started=performance.now();
    // On return from Anatomy, depth probes start while the first native
    // wall is still building. Accelerate the ray on the *displayed* meshes
    // then too, without using the pending geometry for the answer.
    const native=view?.nativeWorldV1?view:this.pendingCorticalState?.interaction.view??this.modelStage?.interaction?.view;
    const shown=(item:THREE.Intersection)=>item.object !== this.sourcePlane &&
      planes.every(plane => plane.distanceToPoint(item.point) >= 0) && retainedHitVisible(item);
    const whole=useReference('native-ray-through');
    const hits=native?.nativeWorldV1?nativeProbeHits(this.pickRay,this.pickTargets(),whole?undefined:shown):this.pickRay.intersectObjects(this.pickTargets(), false);
    if(native?.nativeWorldV1)measureEpisodeField('native-surface-ray',started,
      {episodeId:native.episodeDisplay?.episodeId,revision:native.episodeDisplay?.revision,rows:hits.length});
    return hits.find(shown) ?? null;
  }
  /** A click on displayed source MRI/surfaces updates the same RAS cursor. */
  pick(clientX: number, clientY: number, onLayer?: (name: string | null) => void): Point3 | null {
    const started=performance.now();
    const rect = this.panes.anatomy.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      (-(clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.pickRay.setFromCamera(ndc, this.camera);
    // Cursor picking remains on the original isosurface in either display mode.
    // Raycasting is synchronous; restore display geometry before any rendering.
    const displayed = new Map<THREE.Mesh, THREE.BufferGeometry>();
    this.surfaces.forEach((mesh, name) => {
      const pair = this.surfaceGeometry.get(name);
      if (pair) {
        displayed.set(mesh, mesh.geometry);
        mesh.geometry = pair.source;
      }
    });
    for(const object of this.replayGroup.children){
      const mesh=object as THREE.Mesh,pair=mesh.userData.replayGeometry as {source:THREE.BufferGeometry}|undefined;
      if(pair){displayed.set(mesh,mesh.geometry);mesh.geometry=pair.source;}
    }
    this.exposure?.useSourceForPick(displayed);
    let hits: THREE.Intersection[];
    try {
      const targets=this.pickTargets();
      hits=this.surgicalInteraction?.view?.nativeWorldV1?nativeProbeHits(this.pickRay,targets):this.pickRay.intersectObjects(targets,false);
    } finally { displayed.forEach((geometry, mesh) => { mesh.geometry = geometry; }); }
    const planes=[...(this.extraClipPlanes??[]),...(this.clipPlane?[this.clipPlane]:[])];
    let resolved:{cell:number;point:Point3;layer:string}|null=null;
    let sectionLayer:string|null=null;
    const hit=hits.find(item=>{
      if(this.sectionCap&&item.object===this.sectionCap.mesh)return !!(sectionLayer=this.sectionCap.layerAt(item.uv));
      if(!planes.every(plane=>plane.distanceToPoint(item.point)>=0))return false;
      // A source surface resolves to the engine cell of its hit vertex; a clipped (removed) hit lets the next one through.
      if(item.object?.userData?.sourceSurface)return !!(resolved=this.sourceScene?.resolve(item,cell=>this.engineCellCentre(cell))??null);
      const focus=this.vesselInspectionFocus;
      if(focus&&!modeledAnatomy(this.volume)?.surfaceReference&&item.object.userData.compartment===this.vesselTrace?.name&&
        !vesselInspectionContains(focus,item.point))return false;
      if(item.object!==this.sourcePlane)return true;
      // The source-plane shader discards empty/out-of-field pixels. A quad
      // intersection there must allow the next visible anatomy hit through.
      const point=item.point.clone().applyMatrix4(this.sourcePlane.material.uniforms.uWorldToVoxel.value).toArray() as Point3;
      if(point.some((v,a)=>v<-.0001||v>this.volume.shape[a]-.9999))return false;
      const voxel=point.map((v,a)=>Math.max(0,Math.min(this.volume.shape[a]-1,v))) as Point3;
      const signal=sampleTrilinear(this.volume.mri,this.volume.shape,voxel);
      return Number.isFinite(signal)&&Math.abs(signal)>=.000001;
    });
    this.canvas?.dispatchEvent(new CustomEvent('anatomy-pick',{bubbles:true,detail:{milliseconds:performance.now()-started,
      measurement:'CPU-source-surface-raycast-and-clip',intersections:hits.length,selected:!!hit}}));
    const picked=resolved as {cell:number;point:Point3;layer:string}|null;
    const name = sectionLayer??picked?.layer??hit?.object?.userData?.compartment;
    const layer = typeof name==='string' ? this.volume?.compartments?.find(item => item.name === name) : undefined;
    const view=this.surgicalInteraction?.preview??this.surgicalInteraction?.view;
    const material=typeof name==='string'?view?.scene?.regions?.find(region=>region.name===name)?.material:undefined;
    const neutral = !this.scenarioAudit && (neutralLesionAppearance(layer?.kind, this.workspaceSettings) ||
      neutralLesionAppearance(layer?.displayKind, this.workspaceSettings) || neutralLesionAppearance(material,this.workspaceSettings));
    if(picked&&!neutral)this.canvas?.dispatchEvent(new CustomEvent('anatomy-pick-cell',{bubbles:true,
      detail:{cell:picked.cell,layer:picked.layer,point:picked.point,surface:hit?.object.name}}));
    onLayer?.(typeof name === 'string' && !neutral && !unassisted() ? name : null);
    return picked?[...picked.point]:hit
      ? [hit.point.x, hit.point.y, hit.point.z]
      : null;
  }
  /** Current RAS centre of an engine cell: its body's accepted centre when a body moved it, else its rest centre. */
  private engineCellCentre(cell:number):Point3{
    const view=this.surgicalInteraction?.preview??this.surgicalInteraction?.view;
    for(const body of Object.values(view?.operativeExposureV1?.bodies??{})){const i=body.cells.indexOf(cell);if(i>=0)return [...body.centersMm[i]] as Point3;}
    const [,ny,nz]=this.volume.shape;
    return transformPoint(this.affine,[Math.floor(cell/(ny*nz)),Math.floor(cell/nz)%ny,cell%nz]);
  }

  private readonly geometryCounter=new GeometryByteCounter();
  private estimateAllocation(){
    const geometries=this.geometryCounter;
    geometries.reset();
    const instances=new Set<THREE.BufferAttribute>();
    const gather=(root:THREE.Object3D)=>root.traverse(object=>{const geometry=(object as THREE.Mesh).geometry;if(geometry)geometries.add(geometry);
      if(object instanceof THREE.InstancedMesh){instances.add(object.instanceMatrix);if(object.instanceColor)instances.add(object.instanceColor);}
    });
    gather(this.scene);this.slices.forEach(slice=>gather(slice.scene));
    const retainedField=this.surgicalFieldResources?.retained;
    if(retainedField?.group&&!retainedField.group.parent)gather(retainedField.group);
    this.surfaceGeometry.forEach(pair=>{geometries.add(pair.source);geometries.add(pair.smooth);});
    if(this.pendingReplayGroup)gather(this.pendingReplayGroup);
    for(const entry of this.retiredSurfaces){geometries.add(entry.pair.source);geometries.add(entry.pair.smooth);}
    if(this.modelStage)for(const pair of this.modelStage.prepared.values())if(pair){geometries.add(pair.source);geometries.add(pair.smooth);}
    const corticalTextures=Array.from(this.corticalSignals.values(),signal=>signal.texture);
    const textures=[...(retainedField?.texture?[retainedField.texture]:[]),...corticalTextures,...(this.scanVolume.supportTexture?[this.scanVolume.supportTexture]:[]),this.mriTexture,this.labelTexture,this.fusionTexture,this.removedTexture,this.proposalTexture,
      this.diagnosticStateTexture,this.diagnosticCoverageTexture,this.priorTexture,this.priorCoverageTexture];
    const geometryBytes=geometries.bytes,textureBytes=[...new Set(textures)].reduce((sum,texture)=>{
      const data=texture.image?.data as ArrayBufferView|undefined;return sum+(data?.byteLength??0);
    },0);
    const targetBytes=this.scanVolume.estimatedTargetBytes+this.surfaceInteraction.estimatedTargetBytes+this.nativeExterior.estimatedTargetBytes+this.vesselDepthSeparation.bytes+
      renderTargetBytes(this.environmentTarget)+[...this.sliceCaches.values()].reduce((sum,cache)=>sum+cache.estimatedTargetBytes,0);
    const instanceBytes=[...instances].reduce((sum,attribute)=>sum+attribute.array.byteLength,0);
    return {geometryBytes,instanceBytes,textureBytes,labelTextureBytes:this.labelTexture.image.data?.byteLength??0,
      targetBytes,totalKnownBytes:geometryBytes+instanceBytes+textureBytes+targetBytes,
      meaning:'Uncompressed buffers and known render attachments; excludes driver, programs, default-framebuffer and allocation overhead'};
  }

  private hasTranslucentCranialSurfaces() {
    return Array.from(this.surfaces.values()).some(mesh=>mesh.visible&&mesh.userData.cranialBoundary&&
      !Array.isArray(mesh.material)&&mesh.material.opacity>0&&mesh.material.opacity<1);
  }

  private prepareVesselDepth(camera: THREE.PerspectiveCamera, width: number, height: number, longEdge: number) {
    const settings = this.workspaceSettings;
    const enabled = this.anatomy.visible && this.volume.displayIdentity && !settings.operativeView && !this.scanVolume.cinematicActive &&
      !this.replayActive && !this.passiveActive && !this.vesselInspectionFocus &&
      settings.vesselDepthSeparation !== false &&
      (settings.presentation === 'vascular' || settings.presentation === 'segmentation');
    const meshes = enabled ? this.volume.compartments.flatMap(layer => {
      const mesh = this.surfaces.get(layer.name);
      if (surfaceKind(layer.kind) !== 'vessel' || !mesh?.visible ||
          !(mesh.material instanceof THREE.MeshStandardMaterial) || mesh.material.opacity !== 1) return [];
      mesh.updateWorldMatrix(true, false);
      return [mesh as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>];
    }) : [];
    this.vesselDepthSeparation.capture(this.renderer, camera, meshes, width, height, longEdge);
    this.scanVolume.setVesselDepthSeparation(this.vesselDepthSeparation.active,
      meshes.some(mesh=>mesh.material.userData.ctaVesselReceiver===true));
  }

  async exportAnatomyPng(signal:AbortSignal):Promise<Blob> {
    signal.throwIfAborted();
    if(this.anatomyExport)throw new Error('A 3D export is already running.');
    if(this.graphicsLost||this.disposed)throw new Error('The 3D view is unavailable for export.');
    if(this.sourceRemaining||this.sourceFailed||this.modelStage||this.resultInspection)
      throw new Error('Wait for the anatomy view to finish preparing before exporting it.');
    if(this.interacting||this.pendingFit)throw new Error('Let the 3D view settle before exporting it.');
    const viewport=paneViewport(this.container.getBoundingClientRect(),this.panes.anatomy.getBoundingClientRect());
    if(!viewport)throw new Error('Open the 3D pane before exporting it.');

    const job=new AbortController();
    const stop=()=>job.abort(signal.reason);
    signal.addEventListener('abort',stop,{once:true});
    this.anatomyExport=job;
    try {
      // Let the on-screen GPU submission finish before running queued export samples.
      while(this.gpuSync||this.rendering){
        job.signal.throwIfAborted();
        await new Promise(resolve=>setTimeout(resolve,8));
      }
      job.signal.throwIfAborted();
      this.labelTextureUpdates.sync(this.renderer,this.labelTexture);
      const camera=this.camera.clone();
      camera.aspect=viewport.width/viewport.height;
      camera.updateProjectionMatrix();
      this.prepareVesselDepth(camera, viewport.width * 2, viewport.height * 2, 960);
      const scan=(!this.replayActive||this.scanVolume.carvedCells>0)&&!this.passiveActive&&
        (this.scanVolume.active||this.hasTranslucentCranialSurfaces())?this.scanVolume:null;
      const {blob,metrics}=await renderAnatomyPng(this.renderer,this.scene,camera,scan,job.signal,this.visibleVesselSlabContext());
      this.canvas.dispatchEvent(new CustomEvent('anatomy-export',{bubbles:true,detail:metrics}));
      return blob;
    } finally {
      signal.removeEventListener('abort',stop);
      this.anatomyExport=null;
      this.needsFrame=false;
      // Rebind the live peel textures before starting its usual refinement.
      this.requestRender(false);
    }
  }


  // A native publication advances the clock even at rest. It must still
  // install, composite, fence and publish. Only its resolved microscope
  // colour and depth can survive, and only across unit/pose requests.
  private resolvedUnit?:{revision:number;view:SurgicalView;inputs:string;outcome:SurgicalInteraction['outcome']};
  private handsDrawn=false;
  private microscopeRevision(view:SurgicalView):number|undefined{
    const d=view.episodeDisplay,ui=this.surgicalInteraction,prior=this.resolvedUnit;
    this.resolvedUnit=undefined;
    const hands=!!this.trackedHands?.drawn,moving=hands||this.handsDrawn;   // and the frame that first leaves them out
    this.handsDrawn=hands;
    // They fade without a request, so the scene's number does not tell two such frames apart.
    if(moving)return undefined;
    if(!d||!ui?.onUnitInstalled||ui.preview||this.surgicalGhost?.visible||this.surgicalPath?.visible||
      ui.planningOverlay||ui.flowDisplay||ui.playbackDisplay||ui.materialSection||this.surgicalFieldResources?.pending||
      useReference('native-unit-redraw'))return this.sceneRevision;
    // Ordered FIELD keeps untouched lanes by identity. Compare their revisions
    // as well (an ordered buffer can be edited in place). POSE can run ahead
    // of the view, and either hand can leave an instrument on its arm.
    const inputs=JSON.stringify([d.episodeId,d.fieldRevisions,d.corticalRevision,d.slotGeometryRevisions,d.slotGeometryPending,
      d.hands,d.stale,view.slots,view.leftInstruments,this.posePacket?.slots,this.posePacket?.left,
      ui.effectiveActivation,ui.selectedSlot,ui.mode,ui.readOnly,ui.insertedInstrumentsOnly]);
    const same=prior&&inputs===prior.inputs&&ui.outcome===prior.outcome&&
      Object.keys(view).length===Object.keys(prior.view).length&&
      (Object.keys(view) as (keyof SurgicalView)[]).every(k=>k==='stateId'||k==='episodeDisplay'||k==='slots'||k==='leftInstruments'||
        view[k]===prior.view[k]);
    const revision=same?prior.revision:this.sceneRevision;
    this.resolvedUnit={revision,view,inputs,outcome:ui.outcome};
    return revision;
  }

  private requestSurgicalRender(view?:SurgicalView|null,unit=false){
    // Surgical overlays, pose and field lighting live in the 3D scene.
    // Raster commits, cursor, layers, framing, layout and fusion have
    // independent slice invalidations even in the same installation.
    this.requestRender(!(view?.nativeWorldV1&&view.episodeDisplay&&!useReference('native-full-redraw')),false,unit);
  }
  private requestRender(slicesChanged=true,continuousRefresh=false,unit=false): void {
    if(!continuousRefresh&&!unit)this.resolvedUnit=undefined;
    this.scanVolume?.invalidate?.();
    clearTimeout(this.refineTimer);this.refineTimer=undefined;
    if(slicesChanged)this.sliceRevision++;
    if(!continuousRefresh)this.sceneRevision++;
    if(this.disposed||this.graphicsLost)return;
    if(this.anatomyExport){
      this.anatomyExport.abort(new Error('The 3D view changed during export. Export again when it settles.'));
      return;
    }
    if(this.rendering){this.needsFrame=true;return;}
    if(this.gpuSync){this.needsFrame=true;return;}
    if(this.frame)return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.controls.update();
      this.render('raf');
    });
  }

  private harnessExposed=false;
  private render(trigger:'raf'|'install'|'fence'|'paced'='paced'): void {
    // Measured hidden sessions (episode field timing) expose the renderer to the harness's diagnostics (A12).
    if(!this.harnessExposed&&episodeFieldTimingEnabled()){(globalThis as {rlFrozenRenderer?:unknown}).rlFrozenRenderer=this;this.harnessExposed=true;}
    if (this.disposed||this.graphicsLost||this.anatomyExport) return;
    const frameStarted=performance.now();
    if(!this.paneBounds)this.paneBounds={root:this.container.getBoundingClientRect(),panes:new Map(Object.values(this.panes).map(pane=>[pane,pane.getBoundingClientRect()]))};
    const root = this.paneBounds.root,
      width = Math.round(root.width),
      height = Math.round(root.height);
    if (width < 1 || height < 1) return;
    this.renderer.info.reset();
    const serial=++this.renderSerial;
    this.gpuTimer?.begin(serial);
    this.rendering=true;
    const programCountBefore=this.renderer.info.programs?.length??null,installStart=performance.now();
    if(this.modelStage?.ready)this.commitModelStage(this.modelStage);
    const installMs=performance.now()-installStart;
    // After the stage commit: the cavity box the shadow covers is the one drawn in this frame.
    this.fitOperativeShadowCamera();
    this.creditInstalledUnit();
    this.releaseHeldPoses();
    const surgicalAnimationActive=this.advanceSurgicalAnimation(performance.now());
    // Capture before any synchronous telemetry listener can replace the view.
    const publication=this.pendingSurgicalPublication,renderedView=this.surgicalInteraction?.preview??this.surgicalInteraction?.view??null;
    const wallStatus=this.sourceScene?.episodeWallStatus??null;
    const episodeWaiting=!this.surgicalInteraction?.preview&&
      (episodeGeometryPending(renderedView?.episodeDisplay,this.episodeGeometryDemand)||!!wallStatus?.pending||
        !!(renderedView?.episodeDisplay&&this.sourceScene?.episodePialPending));
    const poseRevision=wallStatus&&this.posePacket?.loopId===wallStatus.episodeId?this.posePacket.quantum:null;
    const episodeWall=wallStatus?{...wallStatus,pending:episodeWaiting||wallStatus.pending,
      ageTicks:wallStatus.wallRevision!==null&&poseRevision!==null?
        Math.max(wallStatus.ageTicks??0,poseRevision-wallStatus.wallRevision):wallStatus.ageTicks}:null;
    const display=this.surgicalDisplayIdentity(this.volume,this.surgicalInteraction),sourceShape=[...this.volume.shape],sourceSignal=sourceSignalFingerprint(this.volume.mri),routeSignature=this.routeSignature,cursor=[...this.cursor],selectedStructure=this.selectedStructure;
    const labelSyncStart=performance.now();
    this.labelTextureUpdates?.sync(this.renderer,this.labelTexture);
    const labelSyncMs=performance.now()-labelSyncStart;
    // Interaction quality changes only offscreen 3D targets. The shared canvas
    // and linked slices retain their display resolution throughout a gesture.
    const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
    if (pixelRatio !== this.renderer.getPixelRatio()) this.renderer.setPixelRatio(pixelRatio);
    if (width !== this.width || height !== this.height) {
      this.width = width;
      this.height = height;
      this.renderer.setSize(width, height, false);
    }
    this.renderer.setScissorTest(false);
    this.renderer.clear();
    this.renderer.setScissorTest(true);
    const viewport = (element: HTMLElement) => {
      const rect = paneViewport(root, this.paneBounds!.panes.get(element)!);
      if (!rect) return null;
      this.renderer.setViewport(
        rect.left,
        rect.bottom,
        rect.width,
        rect.height,
      );
      this.renderer.setScissor(rect.left, rect.bottom, rect.width, rect.height);
      return { w: rect.width, h: rect.height };
    };
    const main = viewport(this.panes.anatomy);
    this.updateSectionCap();
    const anatomyStart=performance.now();
    // Native live frames keep settled optical quality during a gesture.
    const reducedResolution=this.interacting && (!renderedView?.nativeWorldV1 || !renderedView.episodeDisplay ||
      useReference('native-motion-resolution'));
    let orientationGuideVisible=false;
    let surfaceQuality:{adaptive:boolean;width:number;height:number}|null=null;
    let scanQuality:ReturnType<ScanVolumeRenderer['render']>|null=null;
    let resolvedMicroscope:number|undefined;
    let slabContext:VesselSlabContext|undefined;
    if(main&&this.resultInspection&&renderedView&&!this.surgicalInteraction?.preview&&modeledAnatomy(this.volume)?.surfaceReference){
      this.resultInspection.render(this.renderer,this.volume,renderedView,this.surfaces,main.w,main.h);
    } else if (main) {
      this.sourceScene?.pialAppearance.syncEpisode(renderedView?.episodeDisplay?.episodeId,this.scene,renderedView?.scene.shape,
        (renderedView as {bodyCellsV1?:import('../surgical-episode').NativeRows}|undefined)?.bodyCellsV1);
      if (this.pendingFit) this.fitCamera(this.pendingFit);
      this.camera.aspect = main.w / main.h;
      this.camera.updateProjectionMatrix();
      if(this.surgicalInteraction)this.positionSurgicalGhost(this.surgicalInteraction);
      if(this.trackedHands){
        const operating=!!renderedView?.nativeWorldV1 && !!renderedView.episodeDisplay && !this.surgicalInteraction?.preview;
        const episode=renderedView?.episodeDisplay;
        const loads=this.posePacket && this.posePacket.loopId===episode?.episodeId &&
          this.posePacket.quantum>=(episode.poseRevision??0)?this.posePacket.forces:episode?.hands;
        this.trackedHands.draw(this.camera,this.controls.target,this.surgicalSlots,operating,loads,
          this.surgicalInteraction?.selectedSlot,renderedView??undefined);
        // A Hands request is a point, never a second instrument.
        if(this.trackedHands.enabled && operating && this.surgicalGhost)this.surgicalGhost.visible=false;
      }
      if(this.surgicalFieldResources?.hasSupportedFilm)this.surgicalFieldResources.setFilmView(
        this.camera.getWorldDirection(this.fieldViewDirection),this.sourceScene?.fluidFloorVisible()===true);
      this.prepareVesselDepth(this.camera, main.w * pixelRatio, main.h * pixelRatio,
        reducedResolution ? Math.min(320, this.budget.longEdge) : 640);
      const cranialSurfaces=!this.scanVolume.active&&this.hasTranslucentCranialSurfaces();
      slabContext=this.visibleVesselSlabContext();
      // A replay with carved removal keeps the scan volume; passive replay has no removal to carve.
      const microscope=this.workspaceSettings.microscope;
      const unchanged=()=>renderedView?.nativeWorldV1&&renderedView.episodeDisplay&&!this.surgicalInteraction?.preview&&
        !this.scenarios?.hasArterialPulse&&!surgicalAnimationActive&&!this.deferredPending&&!episodeWaiting&&
        !this.interacting&&!this.requestedSourceMotion&&!this.modelStage&&!useReference('native-full-redraw')?
        this.microscopeRevision(renderedView):undefined;
      if(!reducedResolution&&!this.scanVolume.active&&microscope&&this.microscopeTissueView()){
        resolvedMicroscope=unchanged();
        // Settled surgeon view: illustrative depth of field about the focus plane and field falloff.
        surfaceQuality=this.microscopeOptics.render(this.renderer,this.scene,this.camera,main.w,main.h,
          {focusDistanceMm:this.camera.position.distanceTo(this.controls.target),fieldMm:microscope.fieldMm,opening:this.microscopeOpening(renderedView)},()=>{viewport(this.panes.anatomy);},
          slabContext,!!(renderedView?.nativeWorldV1&&renderedView.episodeDisplay),
          resolvedMicroscope,()=>this.sourceScene?.headWallSamples(),this.sourceScene?.nativeAtlas,()=>this.requestRender());
      }
      else if(renderedView?.nativeWorldV1&&renderedView.episodeDisplay&&!reducedResolution&&!this.scanVolume.active&&!cranialSurfaces&&
        !slabContext&&!this.replayActive&&!this.passiveActive&&!useReference('native-exterior'))
        surfaceQuality=this.nativeExterior.render(this.renderer,this.scene,this.camera,main.w,main.h,()=>{viewport(this.panes.anatomy);},
          this.sourceScene?.nativeAtlas,unchanged(),()=>this.requestRender());
      else if ((this.replayActive&&!this.scanVolume.carvedCells) || this.passiveActive||(!this.scanVolume.active&&!cranialSurfaces))
        surfaceQuality=this.surfaceInteraction.render(this.renderer,this.scene,this.camera,main.w,main.h,reducedResolution,this.budget.longEdge,()=>{viewport(this.panes.anatomy);},slabContext);
      else scanQuality=this.scanVolume.render(this.scene,this.camera,main.w,main.h,reducedResolution,()=>{viewport(this.panes.anatomy);},
        this.scanVolume.cinematicActive?this.motionBudget.longEdge:this.budget.longEdge,cranialSurfaces,slabContext)??null;
      if(this.workspaceSettings.showOrientationGuide!==false){
        this.orientationGuide.setPosture(renderedView?.positionEffects);
        orientationGuideVisible=this.orientationGuide.render(this.renderer,this.camera,root,this.paneBounds!.panes.get(this.panes.orientationGuide)!,
          renderedView?.nativeWorldV1&&renderedView.episodeDisplay?this.sourceScene?.asset.surfaces.get('skin'):undefined);
      }
    }
    const slicesStarted=performance.now(),anatomyMs=slicesStarted-anatomyStart;
    let sliceDraws=0;
    for (const plane of SLICE_PLANES) {
      const size = viewport(this.panes[plane]);
      if (!size) continue;
      const slice = this.slices.get(plane)!,
        view = mprView(this.bounds,this.sliceSupportBounds,plane,size.w,size.h,this.workspaceSettings.sliceFraming),
        rect = view.rect;
      slice.material.uniforms.uLow.value.set(...view.bounds[0]);
      slice.material.uniforms.uHigh.value.set(...view.bounds[1]);
      slice.material.uniforms.uRect.value.set(
        rect.left / size.w,
        1 - (rect.top + rect.height) / size.h,
        rect.width / size.w,
        rect.height / size.h,
      );
      slice.material.uniforms.uResolution.value.set(size.w, size.h);
      let cached=this.sliceCaches.get(plane);
      if(!cached){cached=new SliceFrameCache();this.sliceCaches.set(plane,cached);}
      if(cached.render(this.renderer,slice.scene,slice.camera,size.w,size.h,this.sliceRevision,()=>{viewport(this.panes[plane]);}))sliceDraws++;
    }
    this.renderer.setScissorTest(false);
    this.gpuTimer?.end();
    this.queueAdmissionSlices();
    // Replaced wall materials stay alive until their successors have been drawn (one shared program).
    this.sourceScene?.releaseRetiredMaterials();
    this.lastSubmittedSurgicalView=renderedView;
    // A newer queued FIELD still counts as stale for the latency meter.
    // It cannot prevent the admitted geometry from releasing its own slot.
    const ready=!this.deferredPending&&!this.modelStage&&!this.requestedSourceMotion;
    const settledGeometry=!episodeWaiting&&ready;
    const admittedReady=ready&&!!renderedView?.episodeDisplay&&!!materialBoundaryOf(renderedView)?.nativeCutFront&&
      !wallStatus?.pending&&!this.sourceScene?.episodePialPending;
    // R2: on the worker-first path a successor is nearly always pending. The drawn view's own content is complete
    // when its band, displacement, removal and transport are the ones drawn and no liquid, slice or source motion of it
    // is outstanding (`native-content-admitted-only`: only the stricter admission above).
    const drawnReady=!admittedReady&&!useReference('native-content-admitted-only')&&!this.modelStage&&!this.requestedSourceMotion&&
      !this.surgicalFieldResources?.pending&&!this.admissionSlices?.size&&!!renderedView?.episodeDisplay&&
      !!renderedView.nativeWorldV1&&renderedView===this.surgicalInteraction?.view&&!!this.sourceScene?.drawnBandIs(renderedView);
    const engineFrame=this.surgicalInteraction?.view&&!this.surgicalInteraction.preview?this.engineTrace.take(settledGeometry):null;
    if(engineFrame?.poseStateId?.startsWith('episode:')&&engineFrame.slots){
      const tip=new THREE.Vector3();
      engineFrame.slots=Object.fromEntries(Object.entries(engineFrame.slots).map(([name,slot])=>{
        tip.set(slot.position[0],slot.position[1],slot.position[2]).project(this.camera);
        const hidden=!main?'no main pass':slot.visible===false?'hidden mesh':
          ![tip.x,tip.y,tip.z].every(value=>Math.abs(value)<=1)?'tip off screen':null;
        // A4: with the tip off screen, whether any vertex of the drawn tool mesh is inside the view (the first visible response).
        const inView=hidden==='tip off screen'&&renderedView?.nativeWorldV1?this.toolMeshInView(name):undefined;
        const stayForceN=main&&renderedView?.nativeWorldV1?this.stays?.loadAt(slot):undefined;
        return [name,{...slot,visible:!hidden,...(renderedView?.nativeWorldV1&&hidden?{hidden}:{}),...(inView===undefined?{}:{inView}),
          ...(stayForceN===undefined?{}:{stayForceN})}];
      }));
    }
    // R2: each drawn tool's tip on screen (normalised device coordinates) and whether its mesh is drawn, for the hidden app's tool-pixel
    // check; written to the pane only when it changes.
    if(main&&this.surgicalSlots?.size&&this.panes?.anatomy&&this.surgicalInteraction?.view?.nativeWorldV1){
      const tips:Record<string,{ndc:[number,number];drawn:boolean}>={},at=new THREE.Vector3();
      for(const [name,{group}] of this.surgicalSlots){
        group.getWorldPosition(at).project(this.camera);
        tips[name]={ndc:[+at.x.toFixed(3),+at.y.toFixed(3)],drawn:group.visible&&!!this.surgicalGroup?.visible&&Math.abs(at.z)<=1};
      }
      const text=JSON.stringify(tips);
      if(this.panes.anatomy.dataset.toolTips!==text)this.panes.anatomy.dataset.toolTips=text;
    }
    const interactive=this.interacting,submittedAt=performance.now(),cpuMs=submittedAt-frameStarted,cameraState=this.getCameraState(),renderedTractIds=this.tractObjects?[...this.tractObjects].filter(([,object])=>object.visible&&(object.geometry.getAttribute('position')?.count??0)>0).map(([id])=>id):[];
    if(this.surgicalInteraction?.view){
      const data=this.panes.anatomy.dataset;
      if(main&&!this.resultInspection){
        const projection=JSON.stringify({...cameraState,verticalFovDeg:this.camera.getEffectiveFOV(),heightPx:main.h});
        if(data.steerProjection!==projection)data.steerProjection=projection;
      }else delete data.steerProjection;
    }
    const gl=this.renderer.getContext() as WebGL2RenderingContext;
    const depthScene=this.sceneRevision;
    // Start the draws before the listeners (including native-depth-sync).
    // Keep the final fence and flush after all work they submit themselves.
    if(renderedView?.nativeWorldV1&&renderedView.episodeDisplay&&!useReference('native-late-flush')){
      try{gl.flush();}
      catch{this.rendering=false;this.failSurgicalFrame(publication,'The GPU could not submit the requested image frame. Reopen the source before continuing.');return;}
    }
    this.canvas.dispatchEvent(new CustomEvent('anatomy-frame',{bubbles:true,detail:{serial,at:frameStarted,submittedAt,cpuMs,trigger,cpuMeasurement:'CPU-frame-submission',interactive,reducedResolution,volume:this.scanVolume.active,sliceDraws,vesselSlabContext:!!slabContext,vesselDepthSeparation:this.vesselDepthSeparation.active,longEdge:scanQuality?Math.max(scanQuality.width,scanQuality.height):reducedResolution?this.budget.longEdge:1300,scanQuality,
      resources:{...this.renderer.info.memory},drawCalls:this.renderer.info.render.calls,drawStatistics:{...this.renderer.info.render},gpuTimingSupported:this.gpuTimer?.supported??false,
      estimatedAllocation:this.estimateAllocation(),displayWork:{...this.displayWork},workers:{source:this.sourceWorkerActive?1:0,replay:this.replayWorker?1:0,modeled:this.modelWorker?1:0,picking:this.picking?.stats().workerLive??0},surfaceQuality,
      surfaceCache:{budgetBytes:RETIRED_SURFACE_BUDGET_BYTES,retiredBytes:this.retiredSurfaces.reduce((sum,entry)=>sum+entry.bytes,0),retiredEntries:this.retiredSurfaces.length},
      labelUploads:this.labelTextureUpdates?.work??null,
      renderStages:{installMs,labelSyncMs,anatomyMs,slicesMs:submittedAt-slicesStarted,programCountBefore,programCountAfter:this.renderer.info.programs?.length??null},
      surgicalAppearance:this.surgicalAppearanceWork,fieldWork:this.surgicalFieldResources?{...this.surgicalFieldResources.work}:null,
      sourceAsync:this.sourceScene?.asyncLog.length?this.sourceScene.asyncLog.splice(0):null,
      ...display,sourceShape,sourceSignalFingerprint:sourceSignal,cameraState,cursor,selectedStructure,routeSignature,renderedTractIds,
      ...(this.sectionCap?.inspection?{materialSection:{request:this.sectionCap.inspection,vascularCoverage:this.sectionCap.vascularCoverage,
        worldToClip:this.camera.projectionMatrix.clone().multiply(this.camera.matrixWorldInverse).toArray()}}:{}),
      orientationGuide:orientationGuideVisible?this.orientationGuide.snapshot():null,
      recordedFlow:this.surgicalFlowSource?{startSeconds:this.surgicalFlowSource.startSeconds,endSeconds:this.surgicalFlowSource.endSeconds,operations:this.surgicalFlowSource.operations.length,truncated:this.surgicalFlowSource.truncated,
        animated:surgicalAnimationActive,approximation:'Retrospective source-interval overlay; 3x radius display gain',
        glyphInstances:this.surgicalFlow?.children.reduce((sum,object)=>sum+(object instanceof THREE.InstancedMesh&&object.name!=='flow:ledger-droplets'?object.count:0),0)??0,
        dropletInstances:(this.surgicalFlow?.getObjectByName('flow:ledger-droplets') as THREE.InstancedMesh|undefined)?.count??0}:null,
      fieldOptics:this.fieldOptics?.group.visible?this.fieldOptics.group.userData.fieldSummary:null,
      displacedVesselSurfaces:this.displayedVesselMotion(renderedView),
      operativeVesselSurfaces:this.displayedOperativeVessels(),
      sourceSurfaces:this.sourceScene?this.sourceScene.summary():this.sourceAsset?{refused:this.sourceRefusal}:null,
      picking:this.picking?.stats()??null,
      episodeFluidRevision:renderedView?.nativeWorldV1?renderedView.episodeDisplay?.fieldRevisions.fluid:undefined,
      episodeWall,episodeGeometryStale:episodeWaiting,engineFrame,
      bothHandsEpochMs:this.trackedHands?.bothHandsEpochMs??null,
      // Keep the legacy settled-state marker intact. A newer geometry
      // demand may suppress it even when this drawn pair is complete.
      episodeContent:(admittedReady||drawnReady)&&main&&renderedView?.nativeWorldV1&&renderedView.episodeDisplay?
        {episodeId:renderedView.episodeDisplay.episodeId,revision:renderedView.episodeDisplay.revision}:null,
      ...(this.heldPoses?.length||this.poseHoldsReleased?.length?{episodePoseHold:{released:this.poseHoldsReleased.splice(0),
        ...(this.heldPoses.length?{held:{quantum:this.heldPoses.at(-1)!.quantum,geometryRevision:this.heldPoses.at(-1)!.geometryRevision??0,
          drawn:this.posePacket?.quantum??null,settled:this.settledEpisode?.revision??null}}:{})}}:{}),episodePoseAdmittedAt:this.posePacket?.quantum===engineFrame?.poseRevision?this.posePacket?.admittedAt:undefined}}));
    if(surgicalAnimationActive)this.needsFrame=true;
    const pulse=this.scenarios?.tick(performance.now(),!!this.microscopeTissueView());
    if(pulse!=null&&!this.scenarioPulse)this.scenarioPulse=setTimeout(()=>{this.scenarioPulse=undefined;this.requestRender(false);},pulse);
    if(this.disposed||this.graphicsLost){this.rendering=false;return;}
    let sync:WebGLSync|null=null;
    try{sync=gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0);}catch{/* Report the matching request below. */}
    if(!sync){this.rendering=false;this.failSurgicalFrame(publication,'The GPU could not fence the requested image frame. Reopen the source before continuing.');
      if(this.needsFrame){this.needsFrame=false;this.requestRender(false);}return;}
    this.gpuSync=sync;
    try{gl.flush();}catch{gl.deleteSync(sync);this.gpuSync=null;this.rendering=false;this.failSurgicalFrame(publication,'The GPU could not submit the requested image frame. Reopen the source before continuing.');
      if(this.needsFrame){this.needsFrame=false;this.requestRender(false);}return;}
    const fenceSubmittedAt=performance.now(),refinement=!interactive?this.refinementStarted:0;
    this.depthSubmission=main&&renderedView?.nativeWorldV1&&renderedView.episodeDisplay&&!this.resultInspection?
      {serial,scene:depthScene,resolved:this.resolvedUnit?.view===renderedView?resolvedMicroscope:undefined}:undefined;
    // Path-traced refinement does not wait for a display refresh between
    // samples until the view has settled; after that it runs at half duty.
    // A path-traced motion frame is checked at the next refresh like any
    // other, but one that is late is then followed up within a millisecond,
    // not a refresh later: clock scaling can stretch it just past one refresh.
    // Those fences are polled on a 1 ms timer rather than back-to-back tasks,
    // which would hold a core for the whole GPU frame; a settling sample is
    // polled back to back only around its predicted completion.
    const pathTraced=scanQuality?.mode==='cinematic'&&scanQuality.shadowSampling==='path-traced';
    const pace=pathTraced?interactive?'motion':this.scanVolume.cinematicPace:null;
    const pollEpisodeFence=this.posePacket?.pollEpisodeFence===true;
    const pollFenceSoon=pace==='fast'||pace==='motion'||pollEpisodeFence;
    if(pace==='motion'){this.motionSerials.add(serial);if(this.motionSerials.size>16)this.motionSerials.delete(this.motionSerials.values().next().value!);}
    // Hidden timing only. The signal lies between the last unsuccessful check
    // (or fence submission) and the successful poll. Keep the poll cadence intact.
    const trace=tracingPage();
    if(trace)measureEpisodeField('page-draw',frameStarted,{serial});
    const checks=this.harnessExposed?{count:0,firstAt:0,lastTimeoutAt:null as number|null}:undefined;
    const check=(time?:number,duringInstall=false)=>{
      if(this.disposed||this.graphicsLost||this.gpuSync!==sync)return;
      if(!duringInstall)this.gpuPoll=0;
      if(pace==='motion'&&time!==undefined)this.motionBudget.frame(time);
      const checkAt=checks?performance.now():0;
      if(checks&&++checks.count===1)checks.firstAt=checkAt;
      let status:number;try{status=gl.clientWaitSync(sync,0,0);}catch{status=gl.WAIT_FAILED;}
      if(status===gl.TIMEOUT_EXPIRED){
        if(checks)checks.lastTimeoutAt=checkAt;
        // A checkpoint shares the ordinary poll. It never schedules a second one.
        if(duringInstall)return;
        if(pace==='fast'&&this.restFence.eager(performance.now()-frameStarted))nextTask(poll);
        else if(pollFenceSoon)pollSoon(poll);else this.gpuPoll=requestAnimationFrame(poll);
        return;}
      if(duringInstall&&this.gpuPoll){cancelAnimationFrame(this.gpuPoll);this.gpuPoll=0;}
      this.checkNativeFence=undefined;
      gl.deleteSync(sync);this.gpuSync=null;
      const completionAt=performance.now(),elapsed=completionAt-frameStarted;
      if(pace==='fast')this.restFence.completed(elapsed);else if(interactive)this.restFence.reset();
      if(interactive&&(status===gl.ALREADY_SIGNALED||status===gl.CONDITION_SATISFIED)){if(pace==='motion')this.motionBudget.sample(elapsed);else this.budget.sample(elapsed);}
      const completed=status===gl.ALREADY_SIGNALED||status===gl.CONDITION_SATISFIED;
      this.canvas.dispatchEvent(new CustomEvent('anatomy-gpu',{bubbles:true,detail:{serial,...display,episodeWall,sourceSignalFingerprint:sourceSignal,completed,milliseconds:elapsed,
        completionPollMs:elapsed,fenceSubmittedAt,completionAt,checks,duringInstall,fenceAfterSubmitMs:completionAt-fenceSubmittedAt,measurement:'submission-to-fence-poll-upper-bound'}}));
      if(this.disposed||this.graphicsLost)return;
      if(completed){
        const wallKey=wallStatus?JSON.stringify({...wallStatus,pending:episodeWall!.pending}):'';
        if(wallKey!==(this.publishedEpisodeWall??'')){
          this.publishedEpisodeWall=wallKey;
          this.canvas.dispatchEvent(new CustomEvent('surgical-episode-wall',{bubbles:true,detail:episodeWall}));
        }
        if(publication&&(publication.preview??publication.view)===renderedView)this.acceptedFrameAt=completionAt;
        this.finishSurgicalFrame(publication,serial,settledGeometry||admittedReady);
      }
      else this.failSurgicalFrame(publication,'The GPU did not complete the requested image frame. Reopen the source before continuing.');
      if(this.disposed||this.graphicsLost)return;
      if(!interactive&&(!this.replayActive||this.scanVolume.carvedCells)&&!this.passiveActive&&this.scanVolume.needsRefinement)this.needsFrame=true;
      if(refinement&&this.refinementStarted===refinement&&!this.interacting&&!this.needsFrame&&!this.scanVolume.opticsPending){
        this.refinementStarted=0;
        this.canvas.dispatchEvent(new CustomEvent('anatomy-refined',{bubbles:true,detail:{completed,milliseconds:performance.now()-refinement,volume:this.scanVolume.active}}));
      }
      if(this.needsFrame||this.continuousActive()){const requested=this.needsFrame;this.needsFrame=false;if(!this.frame){
        // Do not re-enter render in the middle of an install. The next
        // frame can read the new buffers only after the whole swap.
        // A request that had to wait has already invalidated what it changed;
        // asking again must not make an unchanged unit look like a new scene.
        if(duringInstall){this.requestRender(false,pollEpisodeFence&&!useReference('native-request-again'));return;}
        const newerAccepted=this.posePacket?.quantum!==engineFrame?.poseRevision||this.surgicalInteraction?.view!==renderedView;
        const refreshIntervalMs=1000/60;
        // Drawing an unchanged native field again would only make the next unit or pose wait for the GPU.
        if(pollEpisodeFence&&renderedView?.nativeWorldV1&&!newerAccepted&&!requested&&!useReference('native-timer-only')){
          this.refineTimer=setTimeout(()=>{this.refineTimer=undefined;if(!this.frame&&!this.gpuSync)this.requestRender(false,true);},
            Math.max(0,NATIVE_REST_FRAME_MS-elapsed));
          return;
        }
        if(pollEpisodeFence&&!newerAccepted&&elapsed<refreshIntervalMs){this.requestRender(false,true);return;}
        if(pace==='paced'&&this.scanVolume.cinematicPace==='paced')this.refineTimer=setTimeout(()=>{
          this.refineTimer=undefined;
          if(!this.disposed&&!this.graphicsLost&&!this.frame&&!this.rendering&&!this.gpuSync){this.controls.update();this.render();}
        },elapsed);
        else{this.controls.update();this.render('fence');}
      }}
    };
    const poll=trace?(time?:number,duringInstall=false)=>{
      const at=performance.now();
      try{check(time,duringInstall);}
      finally{measureEpisodeField('page-fence',at,{serial,family:duringInstall?'install':'timer'});}
    }:check;
    this.rendering=false;
    if(renderedView?.nativeWorldV1&&renderedView.episodeDisplay&&!useReference('native-timer-only')&&!useReference('native-fence-timer'))
      this.checkNativeFence=()=>poll(undefined,true);
    // The first look at a live frame's fence is after 4 ms, then about every
    // millisecond: a later first look would report a finished frame late.
    if(pollEpisodeFence)setTimeout(poll,renderedView?.nativeWorldV1&&useReference('native-timer-only')?10:4);
    else if(pace==='fast')pollSoon(poll);else this.gpuPoll=requestAnimationFrame(poll);
    // Commands and their fence have now been flushed. Completion and
    // display publication still require a successful clientWaitSync.
    if(publication&&publication.view===renderedView&&ready&&!wallStatus?.pending&&!this.sourceScene?.episodePialPending)
      this.creditInstalledUnit(publication);
    if(trace)measureEpisodeField('page-after-flush',fenceSubmittedAt,{serial});
  }

  dispose(): void {
    this.trackedHands?.dispose();
    this.restoreEpisodeUploads?.();
    this.clearModelStage();
    this.exposure?.clear();this.exposure?.group.removeFromParent();
    this.stopSourceMotion(true);
    this.syncNativeRims();
    this.releaseEpisodeSource();
    this.sourceScene?.dispose();this.sourceScene=undefined;this.sourceStyle=undefined;
    this.resultInspection?.dispose();
    this.picking?.dispose();
    if (this.disposed) return;
    if (this.cutInView) { cutLampUniform.value = 0; this.cutMarks?.remove(); }
    this.surgicalFieldResources?.dispose();this.fieldOptics=null;this.surgicalWetting?.update(null,false);
    this.vesselInspectionFocus?.path.dispose();
    this.vesselSlabContext?.dispose();
    this.vesselDepthSeparation.dispose();
    this.updatePlanarPartition(undefined);
    this.disposed = true;
    this.anatomyExport?.abort(new Error('The 3D view was closed during export.'));
    this.pendingSurgicalPublication=null;
    if(this.surgicalGizmo){this.scene.remove(this.surgicalGizmo.getHelper());this.surgicalGizmo.dispose();}
    this.gpuTimer?.dispose();
    cancelAnimationFrame(this.frame);
    cancelAnimationFrame(this.gpuPoll);
    clearTimeout(this.refineTimer);
    if(this.admissionSliceTimer!==null){clearTimeout(this.admissionSliceTimer);this.admissionSliceTimer=null;}this.admissionSlices?.clear();
    if(this.gpuSync)(this.renderer.getContext() as WebGL2RenderingContext).deleteSync(this.gpuSync);
    this.gpuSync=null;
    this.checkNativeFence=undefined;
    this.interaction.dispose();
    this.sliceCaches.forEach(cache=>cache.dispose());this.sliceCaches.clear();
    window.removeEventListener('scroll',this.onScroll,true);
    window.removeEventListener('blur',this.onBlur);
    this.panes.anatomy.removeEventListener('pointercancel',this.onControlsEnd);
    this.panes.anatomy.removeEventListener('operative-live-activity',this.onLiveActivity);
    document.removeEventListener('surgical-accepted-pose',this.onAcceptedPose);
    document.removeEventListener('surgical-accepted-field',this.onAcceptedField);
    document.removeEventListener('surgical-episode-geometry-demand',this.onEpisodeGeometryDemand);
    document.removeEventListener('surgical-live-end',this.onLiveEnd);
    document.removeEventListener('rl-rebuild-material-band',this.onRebuildBand);
    this.observer.disconnect();
    this.worker.terminate();
    this.modelWorker?.terminate();this.modelWorker=null;
    for(const entry of this.retiredSurfaces)this.disposeSurfacePair(entry.pair);this.retiredSurfaces.length=0;
    this.replayWorker?.terminate();
    if (this.pendingReplayGroup) disposeObject(this.pendingReplayGroup);
    this.controls.removeEventListener("change", this.onControlsChange);
    this.controls.removeEventListener("start", this.onControlsStart);
    this.controls.removeEventListener("end", this.onControlsEnd);
    this.controls.dispose();
    this.canvas.removeEventListener("webglcontextlost", this.onContextLost);
    this.canvas.removeEventListener('webglcontextrestored',this.onContextRestored);
    this.surfaceGeometry.forEach((pair, name) => {
      const displayed = this.surfaces.get(name)?.geometry;
      if (pair.source !== displayed) pair.source.dispose();
      if (pair.smooth !== displayed) pair.smooth.dispose();
    });
    this.surfaceGeometry.clear();
    disposeObject(this.scene);
    this.slices.forEach((slice) => disposeObject(slice.scene));
    for(const texture of new Set([...this.corticalSignals.values()].map(signal=>signal.texture)))
      if(texture!==this.mriTexture)texture.dispose();
    this.corticalSignals.clear();
    this.mriTexture.dispose();
    this.scanVolume.dispose();
    this.surfaceInteraction.dispose();this.nativeExterior.dispose();this.microscopeOptics.dispose();
    this.orientationGuide.dispose();
    this.operativeLight?.dispose();
    this.sectionCap?.dispose();
    this.environmentTarget.dispose();
    this.fusionTexture.dispose();
    this.labelTexture.dispose();
    this.removedTexture.dispose();
    this.proposalTexture.dispose();
    this.diagnosticStateTexture.dispose();
    this.diagnosticCoverageTexture.dispose();
    this.priorTexture.dispose();
    this.priorCoverageTexture.dispose();
    releaseTextureBoxUpload(this.textureBoxUpload);
    this.renderer.dispose();
  }
}
