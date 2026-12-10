/** The material-boundary cut (wall, pial patch, weld) with the wall's per-vertex tissue attributes, for a worker. */
import {buildMaterialBand, type BandSurface, type MaterialBoundaryRow} from './materialBoundarySurface.ts';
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
  build(request: MaterialBandRequest): MaterialBandResult {
    const {pial} = this.init;
    if (pial && !this.depthIndex) this.depthIndex = new PialDepthIndex(pial.positions, pial.normals, pial.triangles);
    const index = this.depthIndex;
    const surface = buildMaterialBand({shape: this.init.shape, n: this.init.n, spacingMm: this.init.spacingMm, quantumMm: request.quantumMm,
      law: request.law, rows: request.rows, labels: this.init.labels, pialRegions: this.regions, brainLabels: this.brain, outward: this.init.outward,
      pialDepth: index ? (x, y, z, reach) => index.depth(x, y, z, reach) : undefined, pial: pial ?? undefined});
    this.tissueField ??= new TissueClassField(this.init.labels, this.init.shape, this.init.regions);
    // Tissue at the cut: read just inside the wall (normals into the material).
    const inward = new Float32Array(surface.normals.length);
    for (let i = 0; i < inward.length; i++) inward[i] = -surface.normals[i];
    const {tint, tissue} = wallTissueAttributes(this.tissueField, surface.positions, inward);
    return {...surface, digest: request.digest, tint, tissue};
  }
}
