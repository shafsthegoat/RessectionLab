import {Quaternion, Vector3} from 'three';
import {supportsFrazierCutWallGrip} from './cusa-research.ts';
import integratedConfiguration from './integrated-configuration.json' with {type: 'json'};
import type {LocalTissueDeclaration, SurgicalAction, SurgicalInteraction, SurgicalPose, SurgicalResponse, SurgicalView} from './surgical-types';

type Jog = {offset: [number, number, number]} | {pitch: number; yaw: number};

export function practiceJogKey(key: string, tilt = false): Jog | null {
  const horizontal = Number(key === 'ArrowRight') - Number(key === 'ArrowLeft');
  const vertical = Number(key === 'ArrowUp') - Number(key === 'ArrowDown');
  const depth = Number(key === 'PageDown') - Number(key === 'PageUp');
  if (tilt && (vertical || horizontal)) return {pitch: -2 * vertical, yaw: 2 * horizontal};
  return horizontal || vertical || depth ? {offset: [horizontal * .5, vertical * .5, depth * .5]} : null;
}

/** Instrument-local +Z advances the tip. A drag proposes at most 4 mm from
 * its start, independent of event count and the number of display frames. */
export function practiceDrag(dx: number, dy: number, depth: boolean): Jog {
  const delta = new Vector3(dx / 20, -dy / 20, 0).clampLength(0, 4);
  return {offset: depth ? [0, 0, delta.y] : [delta.x, delta.y, 0]};
}

export function jogPracticePose(start: SurgicalPose, jog: Jog): SurgicalPose {
  const orientation = new Quaternion(...start.quaternion).normalize();
  if ('offset' in jog) {
    const delta = new Vector3(...jog.offset).applyQuaternion(orientation);
    return {position: delta.add(new Vector3(...start.position)).toArray(), quaternion: [...start.quaternion]};
  }
  const pitch = new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), jog.pitch * Math.PI / 180);
  const yaw = new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), jog.yaw * Math.PI / 180);
  return {position: [...start.position], quaternion: orientation.multiply(yaw).multiply(pitch).normalize().toArray()};
}

/** A numeric edit or jog temporarily reveals the transform handles. Explicit
 * viewport choices survive submission, while an acknowledged pose has no
 * overlapping draft. In a running episode the engine moves the hands, so a draft
 * left behind is not an edit. Quaternion sign does not change physical orientation. */
export function practiceViewportMode(mode: SurgicalInteraction['mode'], pose: SurgicalPose,
  accepted: SurgicalPose | undefined, publishing: boolean, episode = false): SurgicalInteraction['mode'] {
  if (mode !== 'navigate' || !accepted || publishing || episode) return mode;
  const moved = pose.position.some((value,i) => Math.abs(value - accepted.position[i]) > 1e-5);
  const dot = pose.quaternion.reduce((sum,value,i) => sum + value * accepted.quaternion[i], 0);
  const rotated = 1 - Math.abs(dot) > 1e-9;
  return moved || rotated ? 'translate' : 'navigate';
}

export function practiceStartIssue(result: SurgicalResponse | null, studyRecording: boolean, preview: boolean) {
  if (studyRecording) return 'This study authorizes recorded playback only.';
  if (result?.playback) return 'Return to a recorded action boundary to check practice availability.';
  if (result?.verification?.readOnly) return 'Verify the saved replay before starting practice.';
  if (preview) return 'Cancel the preview to use its accepted checkpoint.';
  if (!result?.practiceAdmission?.available || !result.practiceAdmission.checkpointSeal)
    return result?.practiceAdmission?.reason || 'This checkpoint has no verified practice authorization.';
  return null;
}

/** Stepping law a new episode asks for: none (legacy revision 1), revision 2 at a world-clock rate, or revision 3 at
 * 40 Hz (the persistent episode loop: free movement of both hands, surgical-episode-run.ts). */
export type SteppingChoice = 'legacy' | 'r2-20' | 'r2-40' | 'r3-40';
export const steppingChoices: Array<{value: SteppingChoice; label: string}> = [
  {value: 'legacy', label: 'Revision 1 · legacy reference law'},
  {value: 'r2-20', label: 'Revision 2 · world clock 20 Hz'},
  {value: 'r2-40', label: 'Revision 2 · world clock 40 Hz'},
  {value: 'r3-40', label: 'Revision 3 · persistent episode, world clock 40 Hz'},
];
export type PracticeFluidLaw = false | 2 | 3;
const requestedFluidRevision = (fluidLaw: PracticeFluidLaw | true) => fluidLaw === true ? 2 : fluidLaw;
export function steppingRequest(choice: SteppingChoice, removalField = false, fluidLaw: PracticeFluidLaw | true = false): {steppingRevision?: 2 | 3; worldClockHz?: number; removalField?: true; fluidLawRevision?: 2|3} {
  if (choice === 'legacy') return {};
  return {steppingRevision: choice === 'r3-40' ? 3 : 2, worldClockHz: choice === 'r2-20' ? 20 : 40, ...(removalField ? {removalField: true as const} : {}),
    ...(fluidLaw ? {fluidLawRevision: fluidLaw === true ? 2 : fluidLaw} : {})};
}
/** The opt-in sub-cell removal field, declared after the stepping law; a legacy episode never switches model. */
export const removalFieldOption = 'Sub-cell removal field (removalFieldV1)';
/** The opt-in hydrostatic fluid law (revision 2), declared last; a legacy episode never switches law. */
export const fluidLawOption = 'Hydrostatic fluid law (revision 2)';

/** Named practice configurations. 'current' is the existing choice (stepping law plus optional removal field revision 1
 * and fluid law 2/3 at the start); 'integrated' declares, after the start, the integrated set of opt-in engine models
 * (scripts/integrated_rehearsal.py and the December 10 additions) through ordinary recorded configure actions. */
export type PracticeConfiguration = 'current' | 'integrated';
export const practiceConfigurations: Array<{value: PracticeConfiguration; label: string}> = [
  {value: 'current', label: 'Current · chosen stepping law and options'},
  {value: 'integrated', label: 'Integrated · continuum, coupling, injury and fluid'},
];
/** Setup declares the remaining models after both instruments are withdrawn. */
export const integratedStepping = integratedConfiguration.stepping;
export function practiceStartRequest(configuration: PracticeConfiguration, choice: SteppingChoice, removalField = false,
  fluidLaw: PracticeFluidLaw = false) {
  if(configuration==='integrated')return {steppingRevision:integratedStepping.steppingRevision as 2|3,worldClockHz:integratedStepping.worldClockHz};
  return steppingRequest(choice,removalField,fluidLaw);
}

export type IntegratedItem = 'removalField2' | 'tissueMechanics4' | 'cusaPassiveContact' | 'embeddedVessels' | 'membranes' | 'fluidLaw4';
/** Declaration order: scripts/integrated_rehearsal.py (removal field 2, Hex8 revision 4, CUSA passive contact, embedded
 * vessels, membranes; each later item needs the earlier ones), then fluid law revision 4, whose container is the open
 * space of the material field declared first. */
export const integratedOrder = integratedConfiguration.order as IntegratedItem[];
export const integratedLabels: Record<IntegratedItem, string> = {
  removalField2: 'Removal field revision 2 · open CUSA tube (tip revision 3), pia-clipped material, Frazier acquisition on the material',
  tissueMechanics4: `Tissue mechanics revision 4 · Hex8 with cut-boundary transport, Frazier, passive contact, shift membership revision ${integratedConfiguration.tissueMechanics.shiftMembershipRevision}, persistence revision ${integratedConfiguration.tissueMechanics.persistenceRevision} and tube contact revision ${integratedConfiguration.tissueMechanics.tubeContactRevision}`,
  cusaPassiveContact: 'Inactive CUSA contact revision 1',
  embeddedVessels: 'Embedded vessel rods revision 1',
  membranes: 'Arachnoid membrane revision 1',
  fluidLaw4: 'Fluid law revision 4 · open-space container',
};
/** Every value of the integrated set is read from `integrated-configuration.json`, the one file the desktop and the
 * scripts (`scripts/integrated_rehearsal.py`) share: change a law there. surgical_removal_field revision 2 declares only
 * the versions; every other value takes the engine default. The material-boundary law: the engine also knows
 * 'pia-clipped-v2' and, with tip revision 3, 'pia-clipped-v3'; it refuses a combination it does not accept, and the
 * refusal is shown. */
export const integratedMaterialBoundary = integratedConfiguration.removalField.materialBoundary as 'pia-clipped-v1' | 'pia-clipped-v2' | 'pia-clipped-v3';
export const integratedRemovalField = {...integratedConfiguration.removalField, materialBoundary: integratedMaterialBoundary} as const;
/** The patch: half-width, source cells per element edge, vessels within the margin of the patch, the arachnoid disc at
 * the patch centre, rod node spacing and the engine's path limit. */
export const integratedPatch = {...integratedConfiguration.patch, cellsPerElement: integratedConfiguration.patch.cellsPerElement as 2};
// The engine's declared versions (the types the action contract accepts; the engine refuses any it does not know).
const integratedTissueMechanics = integratedConfiguration.tissueMechanics as {revision: 4; cutBoundaryRevision: 1; frazierContactRevision: 1; passiveContactRevision: 1; shiftMembershipRevision: 1; persistenceRevision: 1; tubeContactRevision: 2};
const integratedRevisions = {cusaPassiveContact: integratedConfiguration.cusaPassiveContactRevision as 1,
  embeddedVessels: integratedConfiguration.embeddedVesselsRevision as 1, membranes: integratedConfiguration.membranesRevision as 1,
  fluidLaw: integratedConfiguration.fluidLawRevision as 4};

type Row = {action: SurgicalAction; status: string; reason?: string | null};
type IntegratedView = Pick<SurgicalView, 'slots' | 'holds' | 'steppingModelV1' | 'fluidLawModelV1' | 'physics' | 'cusaPassiveContactModel' |
  'vesselLumenV1' | 'scene' | 'surgicalInjuryV1' | 'vesselBleedingV1' | 'operativeExposureV1' | 'declaredModelsV1'> & {cusaV4?: {removalFieldV1?: {revision?: number; declaration?: Record<string, unknown>}}};
/** 'not-applicable': embedded vessels where no uncut lumen lies within the declared reach of the patch centre (the work
 * site is never moved to find a vessel); counted as complete. */
export interface IntegratedItemState {item: IntegratedItem; state: 'active' | 'absent' | 'different' | 'not-applicable'; evidence: 'state' | 'receipt' | null; detail: string | null}
export interface IntegratedStatus {stepping: {revision: number | null; worldClockHz: number | null}; items: IntegratedItemState[]; complete: boolean;
  /** RAS mm, or null when UNKNOWN (see integratedPatchCentre). */
  patchCentre: number[] | null;
  sceneProperties: {injuryLedger: boolean; vesselBleeding: boolean}}

const acceptedConfigure = (rows: Row[], test: (action: SurgicalAction) => boolean) =>
  rows.some(row => row.status === 'accepted' && row.action.operation === 'configure' && test(row.action));
const tissueDeclaration = (view: Pick<SurgicalView, 'physics'>) => {
  const brain = view.physics?.brain;
  return brain?.model === 'tissueMechanicsV3' ? brain.declaration : undefined;
};

/** Patch centre: the centre the state already declares, else a landmark passed in, else null (UNKNOWN). Never the dura
 * flap's centroid (about 10 mm outside the cortex on a measured case: the engine's rule steps inward to the first brain
 * cell, which needs the label volume the desktop does not have) and never a tool pose. The desktop passes no landmark
 * until the bridge publishes the engine's centre. */
export function integratedPatchCentre(view: Pick<SurgicalView, 'physics'>, landmark: number[] | null = null) {
  const declared = tissueDeclaration(view)?.centerRasMm;
  if (declared) return [...declared];
  return landmark ? [...landmark] : null;
}
/** The items that need the patch centre: Hex8 revision 4 and everything declared on it (all but the removal field and the
 * fluid law). With the centre UNKNOWN none of them is declared. */
const centreItems: ReadonlySet<IntegratedItem> = new Set(['tissueMechanics4', 'cusaPassiveContact', 'embeddedVessels', 'membranes']);
export const integratedCentreUnknown = 'Patch centre UNKNOWN until the engine publishes it: nothing is declared from tissue mechanics revision 4 onward.';

/** What the state actually carries, item by item. Embedded vessels and membranes have no operator view field, so their
 * evidence is the accepted configure receipt in this episode's recorded actions (a refused or absent row is absent).
 * Embedded vessels with no qualifying lumen within reach of the patch centre are not applicable there. */
export function integratedStatus(view: IntegratedView, rows: Row[], landmark: number[] | null = null): IntegratedStatus {
  const field = view.cusaV4?.removalFieldV1, declared = field?.declaration;
  const tissue = tissueDeclaration(view);
  const items: IntegratedItemState[] = integratedOrder.map(item => {
    const state = (s: IntegratedItemState['state'], evidence: IntegratedItemState['evidence'], detail: string | null = null) => ({item, state: s, evidence, detail});
    switch (item) {
    case 'removalField2':
      if (!field) return state('absent', 'state');
      return field.revision === 2 && Object.entries(integratedRemovalField).every(([k, v]) => k === 'schema' || declared?.[k] === v)
        ? state('active', 'state') : state('different', 'state', `revision ${field.revision}` +
          (field.revision === 2 ? ` · tip ${String(declared?.cusaTipRevision)} · ${String(declared?.materialBoundary)}` : ''));
    case 'tissueMechanics4': {
      if (!tissue) return state('absent', 'state');
      const d = tissue as typeof tissue & {revision: number; shiftMembershipRevision?: unknown; persistenceRevision?: unknown; tubeContactRevision?: unknown};
      return Object.entries(integratedTissueMechanics).every(([k, v]) => (d as unknown as Record<string, unknown>)[k] === v)
        ? state('active', 'state') : state('different', 'state', `revision ${d.revision}` +
          (d.revision === 4 ? ` · shift membership ${String(d.shiftMembershipRevision ?? 'absent')} · persistence ${String(d.persistenceRevision ?? 'absent')}` +
            ` · tube contact ${String(d.tubeContactRevision ?? 'absent')}` : ''));
    }
    case 'cusaPassiveContact':
      return view.cusaPassiveContactModel?.revision === integratedConfiguration.cusaPassiveContactRevision ? state('active', 'state')
        : state('absent', view.cusaPassiveContactModel ? 'state' : null);
    case 'embeddedVessels': {
      if (view.declaredModelsV1?.embeddedVesselsV1) return state('active', 'state');
      if (acceptedConfigure(rows, a => !!a.embeddedVessels)) return state('active', 'receipt');
      const centre = integratedPatchCentre(view, landmark), reach = centre ? integratedVesselReach(view, centre) : null;
      if (reach && !reach.paths.length) return state('not-applicable', null, `nearest lumen ${reach.nearestMm === null ? 'none in this case' :
        reach.nearestMm.toFixed(1) + ' mm'}; reach ${reach.reachMm} mm`);
      const tissueActive = !!tissue && Object.entries(integratedTissueMechanics).every(([k, v]) => (tissue as unknown as Record<string, unknown>)[k] === v);
      // Prepared staging checks movable nodes before the membrane declaration.
      // An ordinary membrane declaration does not establish that this check ran.
      if (tissueActive && view.operativeExposureV1?.preparedExposure && view.declaredModelsV1?.membranesV1
        && !rows.some(row => row.action.embeddedVessels))
        return state('not-applicable', 'state', 'no rods declared for the prepared work column');
      return state('absent', null);
    }
    case 'membranes':
      if (view.declaredModelsV1?.membranesV1) return state('active', 'state');
      return acceptedConfigure(rows, a => !!a.membranes) ? state('active', 'receipt') : state('absent', null);
    case 'fluidLaw4': {
      const revision = view.fluidLawModelV1?.revision;
      return revision === integratedConfiguration.fluidLawRevision ? state('active', 'state') : revision ? state('different', 'state', `revision ${revision}`) : state('absent', 'state');
    }
    }
  });
  const stepping = view.steppingModelV1;
  return {stepping: {revision: stepping?.revision ?? null, worldClockHz: stepping?.worldClockHz ?? null}, items,
    complete: (stepping?.revision === integratedStepping.steppingRevision || stepping?.revision === 3) && stepping.worldClockHz === integratedStepping.worldClockHz &&
      items.every(row => row.state === 'active' || row.state === 'not-applicable'),
    patchCentre: integratedPatchCentre(view, landmark),
    sceneProperties: {injuryLedger: !!view.surgicalInjuryV1, vesselBleeding: !!view.vesselBleedingV1}};
}

/** Desktop precondition shown before any declaration is sent (the engine checks it again). */
export function integratedSetupIssue(view: Pick<SurgicalView, 'slots' | 'holds' | 'steppingModelV1'>) {
  if (view.steppingModelV1?.revision !== integratedStepping.steppingRevision||view.steppingModelV1.worldClockHz!==integratedStepping.worldClockHz)
    return `The integrated configuration needs stepping revision ${integratedStepping.steppingRevision} at ${integratedStepping.worldClockHz} Hz.`;
  if (Object.values(view.slots).some(hand => hand.inserted || hand.active) || Object.keys(view.holds ?? {}).length > 0)
    return 'Withdraw both instruments and release held tissue before setup.';
  return null;
}

const invert = (a: number[][]) => {
  const [[a0, a1, a2], [b0, b1, b2], [c0, c1, c2]] = a;
  const det = a0 * (b1 * c2 - b2 * c1) - a1 * (b0 * c2 - b2 * c0) + a2 * (b0 * c1 - b1 * c0);
  return [[(b1 * c2 - b2 * c1) / det, (a2 * c1 - a1 * c2) / det, (a1 * b2 - a2 * b1) / det],
    [(b2 * c0 - b0 * c2) / det, (a0 * c2 - a2 * c0) / det, (a2 * b0 - a0 * b2) / det],
    [(b0 * c1 - b1 * c0) / det, (a1 * c0 - a0 * c1) / det, (a0 * b1 - a1 * b0) / det]];
};
/** RAS mm -> continuous source index (i, j, k) through the scene affine. */
export function rasToIndex(affine: number[][], point: number[]) {
  const inverse = invert(affine.slice(0, 3).map(row => row.slice(0, 3)));
  const d = [0, 1, 2].map(i => point[i] - affine[i][3]);
  return inverse.map(row => row[0] * d[0] + row[1] * d[1] + row[2] * d[2]);
}
/** Centre of source cell `cell` (C order over `shape`) in RAS mm. */
export function cellToRas(affine: number[][], shape: number[], cell: number) {
  const k = cell % shape[2], j = Math.floor(cell / shape[2]) % shape[1], i = Math.floor(cell / (shape[1] * shape[2]));
  return [0, 1, 2].map(r => affine[r][0] * i + affine[r][1] * j + affine[r][2] * k + affine[r][3]);
}

/** Vessel lumen paths of this case that pass through the declared patch (half-width plus margin, in source cells per
 * axis), not cut or breached, nearest first, at most 32 (the engine limit). The engine re-checks each path. */
export function integratedVesselPaths(view: Pick<SurgicalView, 'vesselLumenV1' | 'scene'>, centerRasMm: number[],
  halfWidthMm = integratedPatch.halfWidthMm, marginMm = integratedPatch.vesselMarginMm) {
  const affine = view.scene.affine as unknown as number[][], spacing = view.scene.resolutionMm;
  const centre = rasToIndex(affine, centerRasMm);
  const reach = spacing.map(s => (halfWidthMm + marginMm) / s);
  const rows: Array<{id: string; distance: number}> = [];
  for (const segment of view.vesselLumenV1?.segments ?? []) {
    if (segment.cut || segment.lateralBreach) continue;
    // The engine's rod spans the arc of the points inside the patch, widened by the margin and clipped to the path;
    // it refuses a span under two rod nodes (EMBEDDED_VESSELS_PATH_TOO_SHORT_IN_PATCH). Mirror that here.
    let nearest = Infinity, station = 0, first = Infinity, last = -Infinity;
    segment.pointsRasMm.forEach((point, k) => {
      if (k) station += Math.hypot(...point.map((v, i) => v - segment.pointsRasMm[k - 1][i]));
      const index = rasToIndex(affine, point);
      if (!index.every((v, i) => Math.abs(v - centre[i]) <= reach[i])) return;
      nearest = Math.min(nearest, Math.hypot(...point.map((v, i) => v - centerRasMm[i])));
      first = Math.min(first, station); last = Math.max(last, station);
    });
    const span = Math.min(station, last + marginMm) - Math.max(0, first - marginMm);
    if (Number.isFinite(nearest) && span >= 2 * integratedPatch.vesselNodeSpacingMm && !rows.some(row => row.id === segment.id))
      rows.push({id: segment.id, distance: nearest});
  }
  return rows.sort((a, b) => a.distance - b.distance || a.id.localeCompare(b.id)).slice(0, integratedPatch.maxVesselPaths).map(row => row.id);
}

/** The paths `integratedVesselPaths` selects, the nearest point distance (mm) from the centre over every uncut,
 * unbreached lumen segment of the case (null: none), and the declared reach (half-width plus margin). */
export function integratedVesselReach(view: Pick<SurgicalView, 'vesselLumenV1' | 'scene'>, centerRasMm: number[]) {
  let nearest = Infinity;
  for (const segment of view.vesselLumenV1?.segments ?? []) {
    if (segment.cut || segment.lateralBreach) continue;
    for (const point of segment.pointsRasMm) nearest = Math.min(nearest, Math.hypot(...point.map((v, i) => v - centerRasMm[i])));
  }
  return {paths: integratedVesselPaths(view, centerRasMm), nearestMm: Number.isFinite(nearest) ? nearest : null,
    reachMm: integratedPatch.halfWidthMm + integratedPatch.vesselMarginMm};
}

/** The next configure action of the integrated set, or the desktop reason it cannot be built, or null when every
 * item is active. An item the state carries differently is still sent: the engine decides (a revision 1 removal field
 * that has not carved and a resting revision 3 patch are replaced; anything else is refused with the engine's reason). */
export function integratedNextAction(view: IntegratedView, rows: Row[], slot: string, landmark: number[] | null = null):
  {item: IntegratedItem; action: SurgicalAction} | {item: IntegratedItem; issue: string} | null {
  const status = integratedStatus(view, rows, landmark);
  // Embedded vessels not applicable at the centre are skipped (counted complete); the work site is never moved.
  const pending = status.items.filter(row => row.state !== 'active' && row.state !== 'not-applicable');
  const found = status.patchCentre;
  // With the centre UNKNOWN only the items that do not need it are sent (removal field, fluid law); then the reason.
  const next = found ? pending[0] : pending.find(row => !centreItems.has(row.item));
  if (!next) return pending.length ? {item: pending[0].item, issue: integratedCentreUnknown} : null;
  const configure = (fields: Partial<SurgicalAction>): {item: IntegratedItem; action: SurgicalAction} =>
    ({item: next.item, action: {slot, operation: 'configure', duration: 1, ...fields}});
  const centre = (found ?? [0, 0, 0]) as [number, number, number];
  switch (next.item) {
  case 'removalField2': return configure({removalField: {...integratedRemovalField}});
  case 'tissueMechanics4': return configure({tissueMechanics: {...integratedTissueMechanics, centerRasMm: centre, halfWidthMm: integratedPatch.halfWidthMm,
    cellsPerElement: tissueDeclaration(view)?.cellsPerElement ?? integratedPatch.cellsPerElement}});
  case 'cusaPassiveContact': return configure({cusaPassiveContactRevision: integratedRevisions.cusaPassiveContact});
  case 'embeddedVessels': return configure({embeddedVessels: {revision: integratedRevisions.embeddedVessels,
    paths: integratedVesselPaths(view, centre), marginMm: integratedPatch.vesselMarginMm}});
  case 'membranes': return configure({membranes: {revision: integratedRevisions.membranes,
    arachnoid: {centerRasMm: centre, radiusMm: integratedPatch.arachnoidRadiusMm}}});
  case 'fluidLaw4': return configure({fluidLawRevision: integratedRevisions.fluidLaw});
  }
}

/** Compact, machine-readable field targets of the shown state (hidden harness and scripted sessions): the target
 * regions, pooled liquid (free-surface tops), open bleeding wounds (centroid of their source cells) and ooze sources.
 * Positions are RAS mm in the scene frame; an absent field is null (UNKNOWN), never an empty field. */
/** Uncut, unbreached vessel lumen paths with a point within `reachMm` of `centre`: the nearest point of each, nearest
 * first (at most `limit`). The engine decides whether an instrument can reach or open one. */
const lumenNearCache = new WeakMap<object, {key: string; rows: Array<{id: string; pointRasMm: number[]; distanceMm: number}>}>();
export function practiceLumenNear(view: Pick<SurgicalView, 'vesselLumenV1'>, centre: number[] | null, reachMm = 15, limit = 6) {
  if (!centre || !view.vesselLumenV1) return null;
  // Published with every shown state: computed once per lumen record and centre.
  const key = JSON.stringify([centre, reachMm, limit]), cached = lumenNearCache.get(view.vesselLumenV1);
  if (cached?.key === key) return cached.rows;
  const rows: Array<{id: string; pointRasMm: number[]; distanceMm: number}> = [];
  for (const segment of view.vesselLumenV1.segments) {
    if (segment.cut || segment.lateralBreach) continue;
    let best: {id: string; pointRasMm: number[]; distanceMm: number} | null = null;
    for (const point of segment.pointsRasMm) {
      const distanceMm = Math.hypot(...point.map((v, i) => v - centre[i]));
      if (distanceMm <= reachMm && (!best || distanceMm < best.distanceMm)) best = {id: segment.id, pointRasMm: [...point], distanceMm};
    }
    if (best && !rows.some(row => row.id === best.id)) rows.push(best);
  }
  const sorted = rows.sort((a, b) => a.distanceMm - b.distanceMm || a.id.localeCompare(b.id)).slice(0, limit);
  lumenNearCache.set(view.vesselLumenV1, {key, rows: sorted});
  return sorted;
}

export function practiceFieldTargets(view: Pick<SurgicalView, 'stateId' | 'scene' | 'displayFieldPoolsV1' | 'vesselBleedingV1' | 'metrics' |
  'slots' | 'holds' | 'catalog'> & Partial<Pick<SurgicalView, 'vesselLumenV1' | 'physics' | 'fluid' | 'history'>>) {
  const affine = view.scene.affine as unknown as number[][], shape = view.scene.shape as unknown as number[];
  const bleeding = view.vesselBleedingV1;
  // The working centre: the declared local tissue patch, else the first inserted instrument.
  const declared = (view.physics?.brain?.declaration as {centerRasMm?: number[]} | undefined)?.centerRasMm;
  const workCentreRasMm = declared ?? Object.values(view.slots).find(s => s.inserted)?.position ?? null;
  const number = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? v : null;
  return {stateId: view.stateId, targetRegions: view.scene.regions.filter(r => r.target).map(r => r.name),
    hands: Object.fromEntries(Object.entries(view.slots).map(([hand, s]) => {
      const tip = (s as typeof s & {cusaTip?: {revision?: number; metal?: {kind?: string}}}).cusaTip;
      return [hand, {instrument: s.instrument, inserted: s.inserted, active: s.active, held: !!view.holds?.[hand],
        ...(view.holds?.[hand] ? {heldCells: view.holds[hand].cells.length} : {}),
        ...(tip ? {cusaTipRevision: tip.revision ?? null, cusaTipMetal: tip.metal?.kind ?? null} : {})}];
    })),
    workCentreRasMm, lumenNear: practiceLumenNear(view, workCentreRasMm),
    elapsedSeconds: number(view.metrics.elapsedSeconds), historyLength: view.history?.length ?? null,
    fluidHeldMm3: view.fluid ? Object.values(view.fluid).reduce((a, v) => a + v, 0) : null,
    instruments: view.catalog.map(t => ({id: t.id, effect: t.effect})),
    pools: view.displayFieldPoolsV1 ? view.displayFieldPoolsV1.pools.map(p => ({volumeMm3: p.volumeMm3, topRasMm: p.topCellRasMm}))
      .sort((a, b) => b.volumeMm3 - a.volumeMm3) : null,
    bleeding: bleeding ? Object.values(bleeding.wounds).filter(w => w.rateMm3PerSecond > 0).map(w => {
      const points = w.cells.map(cell => cellToRas(affine, shape, cell));
      return {id: w.id, rateMm3PerSecond: w.rateMm3PerSecond, sealFraction: w.sealFraction,
        centroidRasMm: points.length ? [0, 1, 2].map(i => points.reduce((s, p) => s + p[i], 0) / points.length) : null};
    }) : null,
    oozeSourcesRasMm: bleeding?.oozeSourceRasMm ? Object.values(bleeding.oozeSourceRasMm) : null,
    removalFieldRemovedMm3: typeof view.metrics.removalFieldV1RemovedMm3 === 'number' ? view.metrics.removalFieldV1RemovedMm3 : null};
}

/** The local tissue solve of the shown state as the engine reports it (iterations and residual of its last tick). */
export function practiceSolverReading(view: Pick<SurgicalView, 'stateId' | 'physics'>) {
  const brain = view.physics?.brain;
  if (brain?.model !== 'tissueMechanicsV3') return null;
  const tick = brain.lastTick as Record<string, unknown> | null | undefined;
  const number = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? v : null;
  return {stateId: view.stateId, revision: (brain.declaration as {revision?: number} | undefined)?.revision ?? null,
    iterations: number(tick?.iterations), relativeResidual: number(tick?.relativeResidual),
    acceptedIncrementFraction: number(tick?.acceptedIncrementFraction)};
}

type LocalTissueSetupView = Pick<SurgicalView, 'removalModelV1' | 'metrics' | 'sourcePialBoundaryV1'>
  & Parameters<typeof supportsFrazierCutWallGrip>[0];

export function cutBoundarySetupIssue(view: LocalTissueSetupView) {
  if (view.removalModelV1?.model !== 'removalFieldV1' || view.removalModelV1.revision !== 1)
    return 'Enable the sub-cell removal field when starting practice to use cut-boundary transport.';
  const removedVolume = view.metrics.removalFieldV1RemovedMm3;
  if (typeof removedVolume !== 'number' || !Number.isFinite(removedVolume) || removedVolume < 0)
    return 'This checkpoint has no confirmed sub-cell removal total.';
  return removedVolume > 0 ? 'Use a checkpoint before any sub-cell cutting to declare cut-boundary transport.' : null;
}

export function supportsPassiveBluntContact(view: Pick<SurgicalView, 'operativeExposureV1' | 'sourcePialBoundaryV1'>) {
  return !!view.operativeExposureV1 && view.sourcePialBoundaryV1?.schema === 'resectionlab.source-pial-boundary.v1';
}

export function localTissueConfigureAction(view: LocalTissueSetupView, slot: string,
  centerRasMm: LocalTissueDeclaration['centerRasMm'], cellsPerElement: LocalTissueDeclaration['cellsPerElement'],
  cutBoundaryRequested: boolean, frazierCutWallGrip = false, passiveBluntContact = false): SurgicalAction | null {
  if (cutBoundaryRequested && cutBoundarySetupIssue(view)) return null;
  if (frazierCutWallGrip && (!cutBoundaryRequested || !supportsFrazierCutWallGrip(view))) return null;
  if (passiveBluntContact && !supportsPassiveBluntContact(view)) return null;
  return {slot, operation: 'configure', duration: 1, tissueMechanics: {revision: 3, centerRasMm: [...centerRasMm],
    halfWidthMm: 6, cellsPerElement, ...(cutBoundaryRequested ? {cutBoundaryRevision: 1 as const} : {}),
    ...(frazierCutWallGrip ? {frazierContactRevision: 1 as const} : {}),
    ...(passiveBluntContact ? {passiveContactRevision: 1 as const} : {})}};
}

export function cusaPassiveConfigureAction(view: Pick<SurgicalView, 'cusaPassiveContactModel' | 'slots' | 'holds'>,
  slot: string): SurgicalAction | null {
  if (view.cusaPassiveContactModel?.revision !== 0 || Object.values(view.slots).some(hand => hand.inserted || hand.active)
    || Object.keys(view.holds ?? {}).length > 0) return null;
  return {slot, operation: 'configure', duration: 1, cusaPassiveContactRevision: 1};
}

/** The child's first recorded actions are the declared models, when requested: the stepping law, then the removal
 * field. A resumed saved state has no prefix rows, so the declarations are checked as the last rows of the new episode. */
/** The configure row of a requested stepping law: revision 2 or 3 at `hz`; a resumed revision-2 state's upgrade to
 * revision 3 is declared without a rate (the clock keeps its own, surgical_bridge._upgrade_declaration). */
const steppingRow = (action: SurgicalAction | undefined, hz: number, revision: 2 | 3) => action?.operation === 'configure' &&
  action.steppingRevision === revision && (action.worldClockHz === hz || (revision === 3 && action.worldClockHz === undefined));
export function declaredStepping(child: SurgicalResponse, hz: number | undefined, removalField = false, fluidLaw: PracticeFluidLaw | true = false, revision: 2 | 3 = 2) {
  if (hz === undefined) return !child.view.steppingModelV1 && !removalField && !fluidLaw && !child.view.removalModelV1 && !child.view.fluidLawModelV1;
  const rows = child.timeline ?? child.view.history, n = declarations(hz, removalField, fluidLaw);
  const row = rows.at(-n), removal = removalField ? rows.at(-n + 1) : undefined, fluid = fluidLaw ? rows.at(-1) : undefined;
  const stepping = child.view.steppingModelV1?.revision === revision && child.view.steppingModelV1.worldClockHz === hz &&
    steppingRow(row?.action, hz, revision);
  const field = removalField
    ? child.view.removalModelV1?.model === 'removalFieldV1' && removal?.action.operation === 'configure' && !!removal.action.removalField
    : !child.view.removalModelV1;
  const law = fluidLaw
    ? child.view.fluidLawModelV1?.revision === requestedFluidRevision(fluidLaw) && fluid?.action.operation === 'configure' &&
      fluid.action.fluidLawRevision === requestedFluidRevision(fluidLaw)
    : !child.view.fluidLawModelV1;
  return stepping && field && law;
}
const declarations = (hz: number | undefined, removalField: boolean, fluidLaw: PracticeFluidLaw | true = false) => (hz === undefined ? 0 : 1) + (removalField ? 1 : 0) + (fluidLaw ? 1 : 0);

export function matchesPracticeParent(parent: SurgicalResponse, child: SurgicalResponse, worldClockHz?: number, removalField = false, fluidLaw: PracticeFluidLaw | true = false, revision: 2 | 3 = 2) {
  const episode = child.practiceEpisode;
  const declared = worldClockHz !== undefined;
  return !!episode && child.caseHash === parent.caseHash && child.view.scene.sceneId === parent.view.scene.sceneId &&
    episode.schema === 'resectionlab.surgical-practice.v1' && episode.parent.caseHash === parent.caseHash &&
    episode.parent.sceneId === parent.view.scene.sceneId && episode.parent.checkpointSeal === parent.practiceAdmission?.checkpointSeal &&
    child.position === parent.position + declarations(worldClockHz, removalField, fluidLaw) && child.branchId === episode.episodeId && child.branchId !== parent.branchId && !child.readOnly && !child.verification?.readOnly &&
    !child.playback && (declared || child.view.stateId === parent.view.stateId) && episode.parent.stateId === parent.view.stateId &&
    episode.parent.branchId === parent.branchId && episode.parent.position === parent.position &&
    declaredStepping(child, worldClockHz, removalField, fluidLaw, revision);
}

/** A resumed saved state is a new episode whose parent is the package's own checkpoint, labelled unverified. */
export function matchesResumedState(child: SurgicalResponse, worldClockHz?: number, removalField = false, fluidLaw: PracticeFluidLaw | true = false, revision: 2 | 3 = 2) {
  const episode = child.practiceEpisode, resumed = child.savedStateResume;
  if (!episode || !resumed || resumed.replayVerified !== false || resumed.episodeId !== child.branchId ||
    child.branchId !== episode.episodeId || episode.parent.position !== resumed.position ||
    episode.parent.stateId !== resumed.stateId || episode.parent.branchId !== resumed.sourceBranchId ||
    child.verification?.readOnly || child.playback) return false;
  const n = child.position - resumed.position, v = child.view;
  // An obstructed opening is inspectable only at its unchanged, withdrawn checkpoint.
  if (child.readOnly || child.preparedViewOnlyReason !== undefined) {
    if (!child.readOnly || !child.preparedViewOnlyReason || child.practiceAdmission?.available !== false ||
        !v.operativeExposureV1?.preparedExposure || n !== 0 || !v.slots?.left || !v.slots?.right ||
        Object.values(v.slots).some(hand=>hand.inserted || hand.active)) return false;
  }
  if (!Number.isInteger(n) || n < 0 || n > declarations(worldClockHz, removalField, fluidLaw)) return false;
  if (worldClockHz !== undefined && (v.steppingModelV1?.revision !== revision || v.steppingModelV1.worldClockHz !== worldClockHz) ||
    removalField && v.removalModelV1?.model !== 'removalFieldV1' || fluidLaw && v.fluidLawModelV1?.revision !== requestedFluidRevision(fluidLaw)) return false;
  if (n === 0) return v.stateId === resumed.stateId;
  // A requested law can be inherited or appear in the new suffix. The suffix can only contain the requested
  // configuration rows, in order, with an accepted receipt for each action.
  const rows = (child.timeline ?? v.history ?? []).slice(-n);
  const declared = (action: SurgicalAction) => {
    if (action.operation !== 'configure') return -1;
    if (worldClockHz !== undefined && steppingRow(action, worldClockHz, revision)) return 0;
    if (removalField && action.removalField) return 1;
    if (fluidLaw && action.fluidLawRevision === requestedFluidRevision(fluidLaw)) return 2;
    return -1;
  };
  return rows.length === n && rows.every((row, i) => row?.status === 'accepted' &&
    declared(row.action) > (i === 0 ? -1 : declared(rows[i - 1].action)));
}

/** Only routes a saved child to Rehearse. The engine replays its checkpoint
 * before the controller or HUD receives any practice authority. */
export function savedPracticeEpisode(artifacts: Record<string,unknown> | undefined): boolean {
  const archive = artifacts?.surgical_toolbox as {
    branchId?: string; practiceEpisodeId?: string; practiceEpisodes?: Record<string,{episodeId?: string}>;
  } | undefined;
  const id = archive?.branchId;
  return !!id && id.startsWith('practice-') && (archive?.practiceEpisodeId === id || archive?.practiceEpisodes?.[id]?.episodeId === id);
}

export function checkPracticeReceipt(previous: SurgicalResponse, next: SurgicalResponse) {
  if (!previous.practiceEpisode) return;
  if (next.caseHash !== previous.caseHash || next.branchId !== previous.branchId ||
    next.practiceEpisode?.episodeId !== previous.practiceEpisode.episodeId ||
    next.practiceEpisode?.parent.checkpointSeal !== previous.practiceEpisode.parent.checkpointSeal ||
    !next.practiceMetrics || next.practiceMetrics.originalTargetVolumeMm3 !== previous.practiceMetrics?.originalTargetVolumeMm3)
    throw Error('The engine receipt differs from the displayed practice episode or source target.');
}

/** Latest accepted exterior placement for this hand and this tool exchange.
 * Cursors can inspect earlier actions, so later placements are excluded. */
export function practiceWithdrawalPose(result: SurgicalResponse, hand: string): SurgicalPose | undefined {
  const timeline = result.timeline ?? result.view.history;
  for (let i=Math.min(result.position,timeline.length)-1; i>=0; i--) {
    const {action,status} = timeline[i];
    if (action.slot !== hand || status === 'rejected') continue;
    if (action.operation === 'exchange') return;
    if (action.operation === 'place' && status === 'accepted') {
      const placed = action.pose ?? (action.path?.length === 1 ? action.path[0] : undefined);
      if (placed?.position?.length === 3 && placed.quaternion?.length === 4 &&
        [...placed.position,...placed.quaternion].every(Number.isFinite)) return placed;
      return;
    }
  }
}

export function practiceWithdrawalAction(result: SurgicalResponse, hand: string, duration: number,
  explicitPose?: SurgicalPose): SurgicalAction | null {
  const view = result.view, slot = view.slots[hand];
  if (!slot) return null;
  const action = {slot: hand, operation: 'withdraw', duration};
  if (view.operativeExposureV1 && (view.steppingModelV1?.revision === 2 || view.steppingModelV1?.revision === 3)) {
    const liveHand=view.episodeDisplay?.hands[hand];
    const held=liveHand ? liveHand.grip||liveHand.held : slot.grip.length>0||!!view.holds?.[hand]||
      Object.values(view.operativeExposureV1.bodies).some(body => body.heldBy === hand)||
      view.operativeExposureV1.objects?.some(object => object.heldBy === hand);
    if (!slot.inserted || slot.active || held) return null;
    // The ordinary pathless engine withdrawal retracts along the accepted shaft
    // and checks the complete instrument at the declared exterior.
    return explicitPose ? {...action, pose: explicitPose} : action;
  }
  const pose = practiceWithdrawalPose(result, hand) ?? explicitPose;
  return pose ? {...action, pose} : null;
}

export type PracticeHoldKind = 'advance' | 'retract' | 'apply';
export const practiceHoldStepMs = 100;
export const practiceHoldLimit = 20;

export function practiceHoldPose(kind: PracticeHoldKind, accepted: SurgicalPose): SurgicalPose {
  return jogPracticePose(accepted,{offset:[0,0,kind === 'advance' ? .5 : kind === 'retract' ? -.5 : 0]});
}

/** A repeated slice must have an acknowledged native endpoint. Refusals,
 * partial progress, and contact-limited work require a new user gesture. */
export function practiceHoldStop(before: SurgicalResponse, after: SurgicalResponse): string | null {
  if (!before.practiceEpisode || after.branchId !== before.branchId || after.caseHash !== before.caseHash ||
      after.practiceEpisode?.parent.checkpointSeal !== before.practiceEpisode.parent.checkpointSeal ||
      after.practiceEpisode?.episodeId !== before.practiceEpisode.episodeId || after.readOnly || after.playback)
    return 'Practice state changed.';
  const outcome = after.outcome;
  if (!outcome || outcome.status !== 'accepted') return outcome?.status === 'partial' ? 'Contact limit · partial action retained.' :
    outcome?.status === 'rejected' ? 'Action refused.' : 'No accepted action.';
  if (after.position !== before.position+1 || after.view.stateId === before.view.stateId) return 'No new accepted endpoint.';
  if (outcome.reason || (outcome.completedFraction !== undefined && outcome.completedFraction < 1) ||
      outcome.events.some(event => event.kind === 'contact_stop')) return 'Engine limit reached.';
  return null;
}
