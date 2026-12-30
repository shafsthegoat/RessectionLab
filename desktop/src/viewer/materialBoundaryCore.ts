/** The material-boundary cut (wall, pial patch, weld) with the wall's per-vertex tissue attributes, for a worker. */
import {buildMaterialBand,emptyBand,labelBoundaryRow, MaterialBandBuilder, type BandBase, type BandEdit, type BandSurface, type MaterialBoundaryRow} from './materialBoundarySurface.ts';
import {DeepProbes,NativeTissueTable,TissueClassField, wallTissueAttributes} from './cavityTissue.ts';
import {PialDepthIndex} from './pialDepthIndex.ts';
import {NativeHeadCuts, buildHeadCuts, corticalRows, type HeadCut, type HeadSource} from './nativeHeadBand.ts';
import {TiledHeadCuts} from './headCutTiles.ts';
import {NativeFrontTiles, type NativeUpdate} from './nativeFrontTiles.ts';
import type {Shape3} from './coordinates';

export interface MaterialBandInit {
  /** `whole`: every cut in one piece, built whole at each edit (`native-head-whole`). */
  head?: HeadSource & {bandMm:number; whole?:boolean};
  shape: Shape3; n: number; spacingMm: number;
  labels: Uint16Array;
  pialRegions: number[];
  regions: Array<{id: number; name: string; material: string}>;
  outward: [number, number, number];
  /** Rest registered pia in voxel coordinates (triangles indexed, the pristine source triangles). */
  pial: {positions: Float32Array; normals: Float32Array; triangles: Uint32Array} | null;
}
/** `headOnly`: the scalp, bone and dura openings alone, for a brain wall the engine built. */
export interface MaterialBandRequest {headOnly?:boolean; nativeFront?:boolean; nativeGapRows?:boolean; uncutQuantumMm?: number; rows: MaterialBoundaryRow[]; quantumMm: number; digest: string; law?: string}
/** Row edits against the rows of the core's last request (`MaterialBandBuilder`), for the band of `digest`. */
export type MaterialBandEdit = BandEdit & {digest: string};
export type MaterialBandResult = BandSurface & {probes?:DeepProbes;depthMm?:Float32Array; nativeUpdate?:NativeUpdate; headCuts?: HeadCut[]; digest: string; tint: Float32Array; tissue: Float32Array};

/** Labels the band surface draws: brain parenchyma, tumour and vessels. Scalp, bone and the dura have their own
 * layers (and the craniotomy removed them whole), so inside the band they are outside the drawn material. */
export function brainLabelsOf(regions: MaterialBandInit['regions']) {
  return new Set(regions.filter(r => ['soft_tissue', 'functional_region', 'tumor', 'vessel'].includes(r.material) &&
    !/scalp|galea|subcutaneous|head tissue|skin|muscle|fat|fascia/i.test(r.name)).map(r => r.id));
}

export class MaterialBandCore {
  private readonly init: MaterialBandInit;
  private readonly regions: Set<number>;
  private readonly brain: Set<number>;
  private depthIndex?: PialDepthIndex;
  private tissueField?: TissueClassField;
  private readonly compactNativeRim:boolean;
  private readonly direct:boolean;
  private readonly refine:boolean;
  private readonly persistent:boolean;
  constructor(init: MaterialBandInit, compactNativeRim=false, direct=false, refine=false, persistent=false) {
    this.persistent=persistent;
    this.refine=refine;
    this.direct=direct;
    this.compactNativeRim=compactNativeRim;
    this.init = direct?{...init}:init; this.regions = new Set(init.pialRegions); this.brain = brainLabelsOf(init.regions); }
  private builder?: MaterialBandBuilder;
  private native?: NativeFrontTiles;
  private headOnly=false;
  private head?:NativeHeadCuts|TiledHeadCuts;
  private headCuts(base:BandBase,source:NonNullable<MaterialBandInit['head']>,quantum:number,gaps?:boolean){
    return source.whole||!this.persistent?new NativeHeadCuts(base,source,this.init.regions,quantum,gaps,this.persistent):
      new TiledHeadCuts(base,source,this.init.regions,quantum,gaps);
  }
  /** A native scalp, skull or dura edit can arrive after cortical
   * cutting. Index the existing row base once, including companion
   * distances. The next edit is relative to that exact same base. */
  attachHead(source:NonNullable<MaterialBandInit['head']>,rows:MaterialBoundaryRow[],quantum:number,gaps:boolean){
    if(this.head||this.stagedNative)return false;
    this.init.head=source;
    if(!this.native)return true;   // the first build makes them
    this.head=this.headCuts(this.base(),source,quantum,gaps);
    this.head.stage({set:rows,drop:[]});
    return true;
  }
  private stagedNative=false;
  private nativeBuild?:MaterialBandBuilder['last'];
  private nativeTissue=new Map<number,MaterialBandCore['tissueHeld']>();
  private nativeTables=new Map<number,NativeTissueTable>();
  private finishTile(surface:BandSurface,key:number,digest:string):MaterialBandResult{
    const t0=performance.now();
    this.tissueField??=new TissueClassField(this.init.labels,this.init.shape,this.init.regions);
    let table=this.nativeTables.get(key);
    if(!table)this.nativeTables.set(key,table=new NativeTissueTable());
    const {tint,tissue,hits,probes}=table.update(this.tissueField,surface.positions,surface.normals,this.refine);
    surface.stats.ms.tissue=performance.now()-t0;
    if(surface.stats.reuse)surface.stats.reuse.tissue=[hits,surface.positions.length/3-hits];
    return {...surface,digest,tint,tissue,...(probes?{probes}:{})};
  }
  private finishNative(digest:string){
    this.stagedNative=false;
    const result:MaterialBandResult=this.headOnly?{...emptyBand(0),digest,tint:new Float32Array(0),tissue:new Float32Array(0),
      nativeUpdate:{reset:false,tiles:new Map(),clip:new Map(),rim:false}}:this.native!.build((s,key)=>{
      this.tissueHeld=this.nativeTissue.get(key)??null;
      const part=this.persistent&&s.nativeFront&&s.positions.length?this.finishTile(s,key,digest):this.finish(s,digest,true);
      if(this.depthIndex)part.depthMm=this.native!.depths(s.positions);
      if(s.positions.length&&this.tissueHeld)this.nativeTissue.set(key,this.tissueHeld);
      this.tissueHeld=null;
      return part;
    },this.compactNativeRim);
    if(this.head){
      const start=performance.now();
      result.nativeUpdate!.head=this.head.build();
      if(this.head instanceof TiledHeadCuts)result.nativeUpdate!.headFacing=this.head.facing;
      result.stats.ms.head=performance.now()-start;
      result.stats.ms.total+=result.stats.ms.head;
    }
    for(const [key,tile] of result.nativeUpdate!.tiles)if(!tile){this.nativeTissue.delete(key);this.nativeTables.delete(key);}
    if(result.nativeUpdate!.rim&&!result.positions.length){this.nativeTissue.delete(-1);this.nativeTables.delete(-1);}
    // Count the worker's tissue columns, excluding the arrays transferred to the renderer.
    let tissueBytes=0;
    for(const held of this.nativeTissue.values())if(held)tissueBytes+=held.keys.byteLength+held.values.byteLength;
    for(const table of this.nativeTables.values())tissueBytes+=table.bytes;
    if(this.native)result.stats.nativeCache={...this.native.retained(),tissueTiles:this.nativeTissue.size+this.nativeTables.size,tissueBytes};
    this.nativeBuild={mode:result.nativeUpdate!.reset?'full':'local',cells:result.stats.rows,regionPoints:result.stats.latticePoints};
    return result;
  }
  private base(): BandBase {
    const pial = this.headOnly ? null : this.init.pial;   // the openings do not read it
    if (pial && !this.depthIndex) this.depthIndex = new PialDepthIndex(pial.positions, pial.normals, pial.triangles);
    const index = this.depthIndex;
    return {shape: this.init.shape, n: this.init.n, spacingMm: this.init.spacingMm, labels: this.init.labels, pialRegions: this.regions,
      brainLabels: this.brain, outward: this.init.outward, pialDepth: index ? (x, y, z, reach) => index.depth(x, y, z, reach) : undefined, pial: pial ?? undefined};
  }
  /** Build the band of all `request.rows`. `reference`: the full build (`buildMaterialBand`); otherwise the incremental
   * builder takes these rows as its new state. */
  build(request: MaterialBandRequest, options: {reference?: boolean} = {}): MaterialBandResult {
    this.native=undefined;this.nativeTissue.clear();this.nativeTables.clear();
    this.stagedNative=false;
    this.head=undefined;
    this.headOnly=!!request.headOnly;
    if(request.nativeFront){
      // A verified Reset can draw the prepared (non-native) box on
      // this same backend. Its edits cannot be a base for native rows.
      if(this.persistent)this.builder=undefined;
      const base=this.base();
      if(!this.headOnly)this.native=new NativeFrontTiles(base,request.quantumMm,this.depthIndex,request.nativeGapRows,options.reference,this.direct||this.persistent,this.persistent);
      if(this.init.head)this.head=this.headCuts(base,this.init.head,request.uncutQuantumMm??request.quantumMm,request.nativeGapRows);
      this.stage({set:request.rows,drop:[],quantumMm:request.quantumMm,digest:request.digest});
      const whole=this.finishNative(request.digest);
      whole.nativeUpdate!.headWhole=true;
      return whole;
    }
    if (this.init.head) {
      const started = performance.now(), base = this.base();
      const rows = corticalRows(base,request.rows,this.init.head.bandMm);
      const surface = buildMaterialBand({...base, rows, quantumMm: request.quantumMm, law:request.law});
      const headCuts = buildHeadCuts(base,this.init.head,this.init.regions,request.rows,request.uncutQuantumMm ?? request.quantumMm);
      surface.stats.ms.total = performance.now() - started;
      surface.stats.rows = request.rows.length;
      return {...this.finish(surface, request.digest), headCuts};
    }
    let surface: BandSurface;
    const reference=options.reference||labelBoundaryRow(request.rows[0]);
    if (reference) {
      // The incremental state is kept: the next whole request is diffed against its rows.
      surface = buildMaterialBand({...this.base(), quantumMm: request.quantumMm, law: request.law, rows: request.rows});
    } else surface = (this.builder ??= new MaterialBandBuilder(this.base())).build(request.rows, request.quantumMm, request.law);
    return this.finish(surface, request.digest, !reference);
  }
  /** Apply row edits to the rows of the last (non-reference) request and build. */
  apply(edit: MaterialBandEdit): MaterialBandResult {
    if(this.isNative){this.stage(edit);return this.finishNative(edit.digest);}
    if (!this.builder) throw new Error('MATERIAL_BAND_NO_BASE: an edit needs a built band');
    return this.finish(this.builder.apply(edit), edit.digest, true);
  }
  /** Stage row edits (lattice only) for the next `surfaceSteps`; edits staged before one surface are built together. */
  stage(edit: MaterialBandEdit) {
    if(this.isNative){this.head?.stage(edit);this.native?.stage(edit);this.stagedNative=true;return;}
    if (!this.builder) throw new Error('MATERIAL_BAND_NO_BASE: an edit needs a built band');
    this.builder.stage(edit);
  }
  private get isNative() { return this.headOnly||!!this.native; }
  /** The surface is built in one step: no message is received while it runs. */
  get atOnce() { return this.isNative; }
  get hasStaged() { return this.isNative?this.stagedNative:!!this.builder?.hasStaged; }
  /** The surface of the staged edits as phase steps (see `MaterialBandBuilder.surfaceSteps`), for `digest`. */
  *surfaceSteps(digest: string): Generator<void, MaterialBandResult> {
    if(this.isNative)return this.finishNative(digest);
    const surface = yield* this.builder!.surfaceSteps();
    return this.finish(surface, digest, true);
  }
  /** What the last incremental build did (mode, cells rewritten, region points). */
  get lastBuild() { return this.isNative?this.nativeBuild!:this.builder?.last ?? null; }
  /** Tissue attributes of the last incremental build's wall vertices, by position and normal (bits): a vertex whose
   * both are unchanged reads the same field the same way, so its attributes are reused as they are. */
  private tissueHeld: {slot: Map<number, number>; keys: Int32Array; values: Float32Array} | null = null;
  private finish(surface: BandSurface, digest: string, reuse = false): MaterialBandResult {
    const t0 = performance.now();
    this.tissueField ??= new TissueClassField(this.init.labels, this.init.shape, this.init.regions);
    // Tissue at the cut: read just inside the wall (normals into the material).
    const {positions, normals} = surface, count = positions.length / 3;
    const tint = new Float32Array(positions.length), tissue = new Float32Array(count * 4);
    const P = new Int32Array(positions.buffer, positions.byteOffset, positions.length), N = new Int32Array(normals.buffer, normals.byteOffset, normals.length);
    const held = reuse ? this.tissueHeld : null;
    const keys = new Int32Array(6 * count), values = new Float32Array(7 * count), slot = new Map<number, number>();
    const missing: number[] = [];
    for (let v = 0; v < count; v++) {
      let h = 0;
      for (let k = 0; k < 3; k++) { h = Math.imul(h ^ P[3 * v + k], 0x9e3779b1); h = Math.imul(h ^ N[3 * v + k], 0x85ebca6b); }
      h >>>= 1;
      for (let k = 0; k < 3; k++) { keys[6 * v + k] = P[3 * v + k]; keys[6 * v + 3 + k] = N[3 * v + k]; }
      slot.set(h, v);
      const at = held?.slot.get(h);
      if (at !== undefined) {
        let same = true;
        for (let k = 0; k < 6 && same; k++) same = held!.keys[6 * at + k] === keys[6 * v + k];
        if (same) {
          for (let k = 0; k < 3; k++) tint[3 * v + k] = held!.values[7 * at + k];
          for (let k = 0; k < 4; k++) tissue[4 * v + k] = held!.values[7 * at + 3 + k];
          continue;
        }
      }
      missing.push(v);
    }
    let probes:DeepProbes|undefined;
    if (missing.length) {
      const m = missing.length, mp = new Float32Array(3 * m), mn = new Float32Array(3 * m);
      for (let j = 0; j < m; j++) for (let k = 0; k < 3; k++) { mp[3 * j + k] = positions[3 * missing[j] + k]; mn[3 * j + k] = -normals[3 * missing[j] + k]; }
      if(this.refine&&surface.nativeFront)probes=new DeepProbes(m,this.persistent);
      const out = wallTissueAttributes(this.tissueField, mp, mn, undefined, undefined, surface.nativeFront,probes);
      if(probes?.count){
        // Until refined, do not reuse a provisional tint on a later edit.
        for(let i=0;i<probes.count;i++){
          const v=probes.indices[i]=missing[probes.indices[i]];
          let h=0;
          for(let k=0;k<3;k++){h=Math.imul(h^P[3*v+k],0x9e3779b1);h=Math.imul(h^N[3*v+k],0x85ebca6b);}
          slot.delete(h>>>1);
        }
      }else probes=undefined;
      for (let j = 0; j < m; j++) {
        const v = missing[j];
        for (let k = 0; k < 3; k++) tint[3 * v + k] = out.tint[3 * j + k];
        for (let k = 0; k < 4; k++) tissue[4 * v + k] = out.tissue[4 * j + k];
      }
    }
    for (let v = 0; v < count; v++) {
      for (let k = 0; k < 3; k++) values[7 * v + k] = tint[3 * v + k];
      for (let k = 0; k < 4; k++) values[7 * v + 3 + k] = tissue[4 * v + k];
    }
    this.tissueHeld = {slot, keys, values};
    surface.stats.ms.tissue = performance.now() - t0;
    surface.stats.reuse && (surface.stats.reuse.tissue = [count - missing.length, missing.length]);
    return {...surface, digest, tint, tissue, ...(probes?{probes}:{})};
  }
}
