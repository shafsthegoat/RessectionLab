import type {Point3} from './viewer/coordinates';

/** Accepted research exposure state. Source IDs index scene.shape in C order;
 * positions, vector axes and fixture locations use the scene's patient RAS. */
export type ExposureBodyName = 'scalp' | 'bone' | 'dura';

/** Keep engine refusal codes in the receipt and explain the obstacle in Plan and Rehearse. */
export function cusaAccessMessage(reason?:string) {
  const [code,layer]=reason?.split(':')??[];
  switch(code){
    case 'REFLECTED_OR_PARKED': return 'Moved tissue blocks the CUSA path'+(layer?' ('+layer.trim()+').':'.');
    case 'RETAINED': return 'The CUSA path crosses retained tissue'+(layer?' ('+layer.trim()+').':'.');
    case 'SHAFT_COLLISION': return 'The CUSA shaft or handpiece would collide with tissue.';
    case 'RETAINING_STAY': return 'A retaining stay blocks the CUSA path.';
    case 'OUTSIDE_DURAL_FOOTPRINT': return 'The CUSA does not fit through the opening in the dura.';
    case 'PROTECTED_STRUCTURE': return 'The CUSA path crosses a protected structure.';
    case 'STANDOFF_SURFACE_UNKNOWN': return 'The cortical surface could not be located along this axis.';
    case 'CUSA_STANDOFF_REMOVED_TISSUE': return 'The trial insertion removed tissue.';
    default: return 'Preparation could not establish a clear path for the full CUSA profile.';
  }
}
export interface OperativeExposureBody {
  cells: number[];
  /** Original body identities excluded from the parallel cells / centersMm arrays. */
  removedCells?: number[];
  centersMm: Point3[];
  status: string;
  heldBy: 'left' | 'right' | null;
  angleRad: number;
  hingeOriginMm: Point3;
  hingeAxis: Point3;
  cutCells: number[];
  seamEdges: Array<[number, number]>;
  cutCount: number;
  edgeCount: number;
  gripMm: Point3;
  anchorsMm: Point3[];
  closedAnchors: number[];
}
export interface OperativeExposureObject {
  id: string;
  kind: 'raney-clip' | 'retaining-stay' | 'cottonoid' | 'hemostat' | 'bone-anchor' | 'suture';
  positionMm: Point3;
  status: 'placed' | 'carried' | 'retrieved' | 'intended-retained';
  heldBy?: 'left' | 'right' | null;
  radiusMm: number;
  sourceCell?: number;
  normal?: Point3;
  endpointsMm?: [Point3, Point3];
  sourceContactMm?: Point3;
  clipSegments?: Array<{aMm: Point3; bMm: Point3; radiusMm: number}>;
  body: ExposureBodyName | 'field';
}
export interface PreparedExposureDeclaration {
  schema: string;
  mode: string;
  provenance: string;
  openingActions: number;
  sourceHostCaseHash: string;
  sourceHostRevision: number;
  rule: {
    schema: string;
    candidateRank: number;
    marginMm: number;
    extentPercentile: number;
    normalSource: 'calvarial-fit' | 'cortical-ray';
  };
  plannedOpening: {
    targetRasMm: Point3;
    entryRasMm: Point3;
    outwardRasUnit: Point3;
    boneRadiusMm: number;
    duralMarginMm: number;
  };
  duralOpening: {
    centerRasMm: Point3;
    radiusMm: number;
    columnRuns: Array<[number, number]>;
  };
  initial: {
    scalpAngleRad: number;
    duraAngleRad: number;
    kerfCellRuns: Array<[number, number]>;
  };
  carvedVolumesMm3: {
    kerfMm3: number;
    byLabelMm3: Record<string, number>;
  };
  missingLayers: string[];
  unknown: string[];
}
export interface OperativeExposure {
  schema: string;
  exteriorNormalRas?: Point3;
  boneRest?: {pads: Array<{aMm: Point3; bMm: Point3; radiusMm: number}>; engaged: boolean};
  preparedExposure?: PreparedExposureDeclaration;
  bodies: Record<ExposureBodyName, OperativeExposureBody>;
  objects: OperativeExposureObject[];
  accessOpen: boolean;
  complete: boolean;
}
