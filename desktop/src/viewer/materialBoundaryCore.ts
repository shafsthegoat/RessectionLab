/** The material-boundary cut (wall, pial patch, weld) with the wall's per-vertex tissue attributes, for a worker. */
import {buildMaterialBand, MaterialBandBuilder, type BandBase, type BandEdit, type BandSurface, type MaterialBoundaryRow} from './materialBoundarySurface.ts';
import {TissueClassField, wallTissueAttributes} from './cavityTissue.ts';
import {PialDepthIndex} from './pialDepthIndex.ts';
import type {Shape3} from './coordinates';

export interface MaterialBandInit {
  shape: Shape3; n: number; spacingMm: number;
  labels: Uint16Array;
  pialRegions: number[];
  regions: Array<{id: number; name: string; material: string}>;
  outward: [number, number, number];
  /** Rest registered pia in voxel coordinates (triangles indexed, the pristine source triangles). */
  pial: {positions: Float32Array; normals: Float32Array; triangles: Uint32Array} | null;
}
export interface MaterialBandRequest {rows: MaterialBoundaryRow[]; quantumMm: number; digest: string; law?: string}
/** Row edits against the rows of the core's last request (`MaterialBandBuilder`), for the band of `digest`. */
export type MaterialBandEdit = BandEdit & {digest: string};
export type MaterialBandResult = BandSurface & {digest: string; tint: Float32Array; tissue: Float32Array};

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
  constructor(init: MaterialBandInit) { this.init = init; this.regions = new Set(init.pialRegions); this.brain = brainLabelsOf(init.regions); }
  private builder?: MaterialBandBuilder;
  private base(): BandBase {
    const {pial} = this.init;
    if (pial && !this.depthIndex) this.depthIndex = new PialDepthIndex(pial.positions, pial.normals, pial.triangles);
    const index = this.depthIndex;
    return {shape: this.init.shape, n: this.init.n, spacingMm: this.init.spacingMm, labels: this.init.labels, pialRegions: this.regions,
      brainLabels: this.brain, outward: this.init.outward, pialDepth: index ? (x, y, z, reach) => index.depth(x, y, z, reach) : undefined, pial: pial ?? undefined};
  }
  /** Build the band of all `request.rows`. `reference`: the full build (`buildMaterialBand`); otherwise the incremental
   * builder takes these rows as its new state. */
  build(request: MaterialBandRequest, options: {reference?: boolean} = {}): MaterialBandResult {
    let surface: BandSurface;
    if (options.reference) {
      // The incremental state is kept: the next whole request is diffed against its rows.
      surface = buildMaterialBand({...this.base(), quantumMm: request.quantumMm, law: request.law, rows: request.rows});
    } else surface = (this.builder ??= new MaterialBandBuilder(this.base())).build(request.rows, request.quantumMm, request.law);
    return this.finish(surface, request.digest);
  }
  /** Apply row edits to the rows of the last (non-reference) request and build. */
  apply(edit: MaterialBandEdit): MaterialBandResult {
    if (!this.builder) throw new Error('MATERIAL_BAND_NO_BASE: an edit needs a built band');
    return this.finish(this.builder.apply(edit), edit.digest);
  }
  /** What the last incremental build did (mode, cells rewritten, region points). */
  get lastBuild() { return this.builder?.last ?? null; }
  private finish(surface: BandSurface, digest: string): MaterialBandResult {
    this.tissueField ??= new TissueClassField(this.init.labels, this.init.shape, this.init.regions);
    // Tissue at the cut: read just inside the wall (normals into the material).
    const inward = new Float32Array(surface.normals.length);
    for (let i = 0; i < inward.length; i++) inward[i] = -surface.normals[i];
    const {tint, tissue} = wallTissueAttributes(this.tissueField, surface.positions, inward);
    return {...surface, digest, tint, tissue};
  }
}
