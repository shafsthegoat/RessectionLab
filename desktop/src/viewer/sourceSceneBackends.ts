// Worker and in-thread backends of the removal-field wall and the material band, with their job and trace records.
import {NativeWallLight} from './nativeWallLight.ts';
import {NativeBandPose, type PoseReply} from './nativeBandPose.ts';
import {useReference} from './referencePaths.ts';
import * as THREE from 'three';
import type {SourcePialBoundaryView} from '../operative-source-surfaces';
import {type EpisodePialPacket} from './episodePialRows.ts';
import type {SurgicalView} from '../surgical-types';
import {type OozeSite} from './cavityWallFinish.ts';
import {FieldClipVolume, FieldWallGeometry} from './fieldWallGeometry.ts';
import {FieldWallCore, type CoreResult, type FieldCoreInit, type FieldCoreUpdate} from './fieldWallCore.ts';
import {labelBoundaryRow, type MaterialBoundaryRow, type MaterialBoundaryView} from './materialBoundarySurface.ts';
import {RimReader} from './nativeRimSlots.ts';
import {MaterialBandCore, type MaterialBandEdit, type MaterialBandInit, type MaterialBandRequest, type MaterialBandResult} from './materialBoundaryCore.ts';
import {type BrainShiftGrid} from './brainShiftField.ts';
import {CutBoundaryTransport, CutWallDisplay} from './cutBoundaryTransport.ts';
import {type Piece} from './sourceSceneGeometry.ts';
import type {LateHeadCuts} from './lateHeadCuts.ts';

/** Hidden verification A/B switch: `localStorage['rl.removalFieldWall'] = 'off'` draws a removal-field state
 * with the legacy whole-cell wall (read when a state is installed; survives a studio reload). */
export function removalFieldWallEnabled() {
  try { return globalThis.localStorage?.getItem('rl.removalFieldWall') !== 'off'; } catch { return true; }
}

export function fieldWallTimingEnabled() {
  try { return globalThis.localStorage?.getItem('rl.fieldWallTiming') === '1'; } catch { return false; }
}

export type FieldWallState = {n: number; owner: Uint16Array; regions: SurgicalView['scene']['regions']; backend: FieldBackend; gpu: FieldWallGeometry;
  clip: FieldClipVolume; piece?: Piece; tops: Map<number, number>; top: number;
  sent: {removed: Set<number>; partial: Map<number, string>; emptied: Set<number>};
  target: {stateId: string; removed: ReadonlySet<number>; partial: Map<number, string>; rows: Record<string, number[]>; emptied: Set<number>} | null;
  cut?: {transport: CutBoundaryTransport; topologyChanged: boolean; display?: CutWallDisplay;
    drawn?: {transport: CutBoundaryTransport; display: CutWallDisplay; grid: BrainShiftGrid | null | undefined};
    dirty: Set<number>};
  filmsKey?: string; pendingFilms?: {sites: OozeSite[]; down: number[]};
  timing: boolean; seq: number; inFlight: number; sentAt: Map<number, {at: number; diffMs: number; cells: number; stateId?: string}>};
export type FieldWorkerTrace = {startedAtEpochMs: number; finishedAtEpochMs: number};
/** One entry of `OperativeSourceScene.asyncLog` (times are `performance.now()` of the renderer). */
export type SourceAsyncEntry = {kind: 'band' | 'band-pose' | 'field' | 'head-cut'; outcome: 'applied' | 'stale' | 'failed' | 'engine-refused'; seq?: number; stateId?: string;
  sentAt?: number; doneAt: number; firstSurfaceMs?:number; workerMs?: number; mainMs?: number; vertices?: number; triangles?: number; chunks?: number; cells?: number;
  rebuilt?: 'mesh' | 'ranges'; cause?: string; phases?: Record<string, number>; latticePoints?: number; shellCells?: number; depthQueries?: number;
  superseded?: boolean; digest?: string; edited?: number | null; build?: string;
  nativeCache?: MaterialBandResult['stats']['nativeCache'];
  /** head-cut applied: the newest wall whose scalp, skull and dura openings are drawn. */
  wallRevision?: number;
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
export function fieldBackend(init: FieldCoreInit, timing: boolean,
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
export type MaterialBandMerge = {edits: number; oldestWaitMs: number};
type MaterialBandBackend = {build(job: MaterialBandJob): void; dispose(): void;
  /** Add the scalp, skull and dura layers to the band this backend holds (false: it cannot). */
  attachHead?:(...args:Parameters<MaterialBandCore['attachHead']>)=>boolean};
/** Hidden A/B switch: `localStorage['rl.materialBandBuild'] = 'reference'` builds every band whole with the reference
 * build and drops a result whose band is no longer the target's (the protocol before the incremental build). Read at
 * each request. */
export function materialBandReference() {
  try { return globalThis.localStorage?.getItem('rl.materialBandBuild') === 'reference'; } catch { return false; }
}
/** One request at a time. If the worker becomes unavailable, finish the outstanding job with the same core (from
 * its full request, which also gives that core the rows the next edits are made against). */
export function materialBandBackend(init: MaterialBandInit, direct:boolean,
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
  const started = !!worker;
  return {attachHead(...args) {
    if (inline) return inline.attachHead(...args);
    if (started && !worker) return false;   // it died: a new band starts another
    try { worker?.postMessage({type: 'head', args}); } catch { return false; }
    init.head = args[0];
    return true;
  }, build(job) {
    if (!worker) { runInline(job); return; }
    pending = job; outstanding.set(job.seq, job.request.digest);
    try {
      worker.postMessage(job.edit ? {type: 'apply', seq: job.seq, edit: job.edit} : {type: 'build', seq: job.seq, request: job.request, reference: !!job.reference});
    } catch { recover(); }
  }, dispose() { pending = undefined; outstanding.clear(); stopWorker(); }};
}
/** Same row (identity, else the same label, mask words and distance strings). */
export function sameBandRow(a: MaterialBoundaryRow, b: MaterialBoundaryRow) {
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
export function materialBandRecorder(init: MaterialBandInit): MaterialBandRecord | undefined {
  try { if (globalThis.localStorage?.getItem('rl.materialBandRecord') !== 'on') return undefined; } catch { return undefined; }
  const record: MaterialBandRecord = {init, requests: []};
  (globalThis as {__rlMaterialBandRecord?: MaterialBandRecord}).__rlMaterialBandRecord = record;
  // Every band of the session, in creation order (a head band replaces the first one mid-episode).
  ((globalThis as {__rlMaterialBandRecords?: MaterialBandRecord[]}).__rlMaterialBandRecords ??= []).push(record);
  return record;
}
export type BandSent = {at: number; stateId: string; edited?: number | null; reference?: boolean; engine?: boolean; wallRevision?:number; cortical?:boolean};
export type BandPoseTarget = {deformation?:SurgicalView['deformation'];removed?:SurgicalView['removed'];result:MaterialBandResult;packet:SurgicalView['cutBoundaryTransportV1'];
  grid:BrainShiftGrid|null|undefined;pia?:SourcePialBoundaryView;moved?:SurgicalView['moved']};
export const sameBandPose = (a: BandPoseTarget | undefined, b: BandPoseTarget) => !!a &&
  a.result === b.result && a.packet === b.packet && a.grid === b.grid && a.pia === b.pia && a.moved === b.moved &&
  a.deformation === b.deformation && a.removed === b.removed;
export type MaterialBandState = {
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
  /** While the engine builds the wall: its rim arrays, whose changes the next unit carries. */
  engineRims?: RimReader;
  /** The engine's wall whose scalp, bone and dura openings the backend is building (job `seq`), and the cells of those
   * layers the backend holds. */
  engineWall?: {seq: number; result: MaterialBandResult}; headCells?: Set<number>;
  /** Openings the picture does not wait for, the unit last sent to the backend, and the free bodies it had. */
  lateHead?: LateHeadCuts; headSent?: {view: SurgicalView; material: MaterialBoundaryView; seq: number}; headBodies?: SurgicalView['bodyCellsV1'];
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
