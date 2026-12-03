import {Quaternion, Vector3} from 'three';
import {supportsFrazierCutWallGrip} from './cusa-research.ts';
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
 * overlapping draft. Quaternion sign does not change physical orientation. */
export function practiceViewportMode(mode: SurgicalInteraction['mode'], pose: SurgicalPose,
  accepted: SurgicalPose | undefined, publishing: boolean): SurgicalInteraction['mode'] {
  if (mode !== 'navigate' || !accepted || publishing) return mode;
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

/** Stepping law a new episode asks for: none (legacy revision 1) or revision 2 at a world-clock rate. */
export type SteppingChoice = 'legacy' | 'r2-20' | 'r2-40';
export const steppingChoices: Array<{value: SteppingChoice; label: string}> = [
  {value: 'legacy', label: 'Revision 1 · legacy reference law'},
  {value: 'r2-20', label: 'Revision 2 · world clock 20 Hz'},
  {value: 'r2-40', label: 'Revision 2 · world clock 40 Hz'},
];
export type PracticeFluidLaw = false | 2 | 3;
const requestedFluidRevision = (fluidLaw: PracticeFluidLaw | true) => fluidLaw === true ? 2 : fluidLaw;
export function steppingRequest(choice: SteppingChoice, removalField = false, fluidLaw: PracticeFluidLaw | true = false): {steppingRevision?: 2; worldClockHz?: number; removalField?: true; fluidLawRevision?: 2|3} {
  if (choice === 'legacy') return {};
  return {steppingRevision: 2, worldClockHz: choice === 'r2-20' ? 20 : 40, ...(removalField ? {removalField: true as const} : {}),
    ...(fluidLaw ? {fluidLawRevision: fluidLaw === true ? 2 : fluidLaw} : {})};
}
/** The opt-in sub-cell removal field, declared after the stepping law; a legacy episode never switches model. */
export const removalFieldOption = 'Sub-cell removal field (removalFieldV1)';
/** The opt-in hydrostatic fluid law (revision 2), declared last; a legacy episode never switches law. */
export const fluidLawOption = 'Hydrostatic fluid law (revision 2)';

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
export function declaredStepping(child: SurgicalResponse, hz: number | undefined, removalField = false, fluidLaw: PracticeFluidLaw | true = false) {
  if (hz === undefined) return !child.view.steppingModelV1 && !removalField && !fluidLaw && !child.view.removalModelV1 && !child.view.fluidLawModelV1;
  const rows = child.timeline ?? child.view.history, n = declarations(hz, removalField, fluidLaw);
  const row = rows.at(-n), removal = removalField ? rows.at(-n + 1) : undefined, fluid = fluidLaw ? rows.at(-1) : undefined;
  const stepping = child.view.steppingModelV1?.revision === 2 && child.view.steppingModelV1.worldClockHz === hz &&
    row?.action.operation === 'configure' && row.action.steppingRevision === 2 && row.action.worldClockHz === hz;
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

export function matchesPracticeParent(parent: SurgicalResponse, child: SurgicalResponse, worldClockHz?: number, removalField = false, fluidLaw: PracticeFluidLaw | true = false) {
  const episode = child.practiceEpisode;
  const declared = worldClockHz !== undefined;
  return !!episode && child.caseHash === parent.caseHash && child.view.scene.sceneId === parent.view.scene.sceneId &&
    episode.schema === 'resectionlab.surgical-practice.v1' && episode.parent.caseHash === parent.caseHash &&
    episode.parent.sceneId === parent.view.scene.sceneId && episode.parent.checkpointSeal === parent.practiceAdmission?.checkpointSeal &&
    child.position === parent.position + declarations(worldClockHz, removalField, fluidLaw) && child.branchId === episode.episodeId && child.branchId !== parent.branchId && !child.readOnly && !child.verification?.readOnly &&
    !child.playback && (declared || child.view.stateId === parent.view.stateId) && episode.parent.stateId === parent.view.stateId &&
    episode.parent.branchId === parent.branchId && episode.parent.position === parent.position &&
    declaredStepping(child, worldClockHz, removalField, fluidLaw);
}

/** A resumed saved state is a new episode whose parent is the package's own checkpoint, labelled unverified. */
export function matchesResumedState(child: SurgicalResponse, worldClockHz?: number, removalField = false, fluidLaw: PracticeFluidLaw | true = false) {
  const episode = child.practiceEpisode, resumed = child.savedStateResume;
  if (!episode || !resumed || resumed.replayVerified !== false || resumed.episodeId !== child.branchId ||
    child.branchId !== episode.episodeId || episode.parent.position !== resumed.position ||
    episode.parent.stateId !== resumed.stateId || episode.parent.branchId !== resumed.sourceBranchId ||
    child.readOnly || child.verification?.readOnly || child.playback) return false;
  const n = child.position - resumed.position, v = child.view;
  if (!Number.isInteger(n) || n < 0 || n > declarations(worldClockHz, removalField, fluidLaw)) return false;
  if (worldClockHz !== undefined && (v.steppingModelV1?.revision !== 2 || v.steppingModelV1.worldClockHz !== worldClockHz) ||
    removalField && v.removalModelV1?.model !== 'removalFieldV1' || fluidLaw && v.fluidLawModelV1?.revision !== requestedFluidRevision(fluidLaw)) return false;
  if (n === 0) return v.stateId === resumed.stateId;
  // A requested law can be inherited or appear in the new suffix. The suffix can only contain the requested
  // configuration rows, in order, with an accepted receipt for each action.
  const rows = (child.timeline ?? v.history ?? []).slice(-n);
  const declared = (action: SurgicalAction) => {
    if (action.operation !== 'configure') return -1;
    if (worldClockHz !== undefined && action.steppingRevision === 2 && action.worldClockHz === worldClockHz) return 0;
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
  if (view.operativeExposureV1 && view.steppingModelV1?.revision === 2) {
    if (!slot.inserted || slot.active || slot.grip.length || view.holds?.[hand] ||
      Object.values(view.operativeExposureV1.bodies).some(body => body.heldBy === hand) ||
      view.operativeExposureV1.objects?.some(object => object.heldBy === hand)) return null;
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
