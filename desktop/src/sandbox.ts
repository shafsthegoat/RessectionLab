// Pure helpers of the Sandbox mode of Rehearse (docs/desktop-workflow.md "Sandbox"). The Sandbox is the Rehearse tab
// with a `sandbox` flag: one useSurgical hook, one episode controller, one LiveManipulation, one viewer. Nothing here
// touches React, the DOM or the bridge; the hook injects the port that does.
import {Quaternion,Vector3} from 'three';
import {surfaceKind} from './viewer/surfacePolicy.ts';
import {microscopeBasis,projectToPane} from './live-manipulation.ts';
import type {SurgicalResponse,SurgicalTool,SurgicalView,WorkingSpace} from './surgical-types';
import type {EpisodeGoal,EpisodeInputEffect,EpisodeSlot} from './surgical-episode';

export type SandboxInputMode = 'operate' | 'navigate';

/** The starts the Sandbox can open: the prepared exposure (assumed before rehearsal) and the intact head (opening planned, not performed). */
export const sandboxStages = ['prepared_exposure_assumed', 'intact_opening_planned'] as const;
export type SandboxStage = typeof sandboxStages[number];
export interface SandboxStartInfo {stage: SandboxStage; kind: 'intact' | 'prepared'; label: string; planLine: string | null; /** A prepared field: the opening is declared on an intact start and exists only in the Sandbox's native world. */ declared?: true}
/** A start's declared removal of scalp, bone and dura (surgical_start_edits.py), as the engine names it with the loaded case. */
export interface StartEdits {revision: number; solids: number; digest: string}
export const startEditsOf = (artifacts: unknown): StartEdits | null => {
  const found = (artifacts as {startEdits?: StartEdits} | null | undefined)?.startEdits;
  return found && typeof found.digest === 'string' ? found : null;
};
/** What the field says while the prepared field's own world is not up: the scene before it still holds the closed head. */
export const PREPARED_FIELD_OPENING = 'Opening the prepared field…';
export const PREPARED_FIELD_SANDBOX_ONLY = 'This start is a prepared field. Its opening exists only in the Sandbox; Rehearse would show an intact head. Open it in the Sandbox, or open the intact start here.';
/** The cover of a prepared field's 3-D view: the viewer lifts it when a view of the native world is on screen, which never happens in Rehearse. */
export const preparedFieldNotice = (edits: StartEdits | null, sandbox: boolean): string | undefined =>
  edits ? sandbox ? PREPARED_FIELD_OPENING : PREPARED_FIELD_SANDBOX_ONLY : undefined;
const stageOf = (metadata: unknown): Record<string, unknown> | undefined =>
  (metadata as {integrated_rehearsal?: Record<string, unknown>} | null | undefined)?.integrated_rehearsal;
/** Whether an open case is a Sandbox-capable start (either stage). */
export function isSandboxStart(metadata: unknown): boolean {
  return sandboxStages.includes(stageOf(metadata)?.stage as SandboxStage);
}
/** The start's own words: the intact label from the case, one plain line on what is planned and not done, never "opened". */
export function sandboxStartInfo(metadata: unknown, showPlan = true, edits: StartEdits | null = null): SandboxStartInfo | null {
  const ir = stageOf(metadata), stage = ir?.stage as SandboxStage | undefined;
  if (!ir || !stage || !sandboxStages.includes(stage)) return null;
  if (edits) return {stage, kind: 'prepared', declared: true, label: 'Prepared exposure · scalp, bone and dura removed by declaration',
    planLine: 'Straight box edges, no scalp flap. Not an operated opening. Tracts, function and anything the scans do not show stay UNKNOWN.'};
  if (stage === 'prepared_exposure_assumed') return {stage, kind: 'prepared', label: 'Prepared exposure · assumed before rehearsal', planLine: null};
  if (!showPlan) return {stage, kind: 'intact', label: 'Intact head', planLine: null};
  const plan = ir.openingPlan as {performed?: boolean; boneRadiusMm?: number; duralMarginMm?: number} | undefined;
  const opening = typeof ir.openingActions === 'number' ? ir.openingActions : 0;
  const label = typeof ir.label === 'string' && ir.label ? ir.label : `Intact head · opening planned, not performed · ${opening} opening actions`;
  const size = typeof plan?.boneRadiusMm === 'number' ? ` (bone flap Ø ${(2 * plan.boneRadiusMm).toFixed(0)} mm${typeof plan.duralMarginMm === 'number' ? `, dural margin ${plan.duralMarginMm.toFixed(0)} mm` : ''})` : '';
  return {stage, kind: 'intact', label, planLine: plan && plan.performed === false
    ? `Planned, not done: scalp incision, burr hole, bone flap and dural opening${size}. Tracts, function and anything the scans do not show stay UNKNOWN.`
    : 'The opening plan is not recorded in this start. Tracts, function and anything the scans do not show stay UNKNOWN.'};
}
export type SandboxWorldId = 'intact' | 'prepared';
export interface SandboxWorldOption {id: SandboxWorldId; label: string; current: boolean}
export const sandboxWorldLabels: Record<SandboxWorldId, string> = {intact: 'Intact head', prepared: 'Prepared exposure (assumed)'};
/** The World switch's options: the current start plus its siblings, intact first; no switch without a sibling. */
export function sandboxWorldOptions(current: SandboxWorldId | null, siblings: SandboxWorldId[]): SandboxWorldOption[] {
  if (!current) return [];
  const ids = [...new Set([current, ...siblings])];
  if (ids.length < 2) return [];
  return (['intact', 'prepared'] as SandboxWorldId[]).filter(id => ids.includes(id)).map(id => ({id, label: sandboxWorldLabels[id], current: id === current}));
}
/** Entering the Sandbox opens the intact world when the case has one beside it, else stays on the prepared exposure. */
export function sandboxEntryWorld(current: SandboxWorldId | null, siblings: SandboxWorldId[]): SandboxWorldId | null {
  return siblings.includes('intact') && current !== 'intact' ? 'intact' : null;
}

/** What the Sandbox can open from the current workspace. Only the two prepared-start routes exist in this version. */
export type SandboxWorld =
  | {kind: 'ready'}
  | {kind: 'opening'; message: string}
  | {kind: 'failed'; message: string}
  | {kind: 'empty'; reason: 'no-case' | 'not-cached' | 'no-prepared-start' | 'saved-package'; message: string; offersPlan: boolean};

export interface SandboxWorldInput {
  hasCase: boolean;
  /** The Rehearse tab is showing a prepared start (App: `viewingPrepared`). */
  viewingPrepared: boolean;
  /** A native patient study is bound (the Plan route). */
  studyBound: boolean;
  /** `rehearsalOpen` is running for the bound study. */
  opening: boolean;
  /** `rehearsalOpen` answered that the study has no cached prepared start. */
  notCached: boolean;
  /** The open case carries a saved practice branch (a package that is not a prepared start). */
  savedPackage: boolean;
  /** The last attempt to open the prepared field failed (App: `preparedOpenError`): say so instead of waiting for it. */
  openFailed?: boolean;
}

export function sandboxWorld(input: SandboxWorldInput): SandboxWorld {
  if (input.viewingPrepared) return {kind: 'ready'};
  if (!input.hasCase && !input.studyBound)
    return {kind: 'empty', reason: 'no-case', message: 'Open a patient case from Cases to use the Sandbox.', offersPlan: false};
  if (input.studyBound) {
    if (input.notCached) return {kind: 'empty', reason: 'not-cached', offersPlan: true,
      message: 'This study has no prepared rehearsal start yet. Prepare it for rehearsal in Plan; the Sandbox opens it from there.'};
    if (input.openFailed && !input.opening) return {kind: 'failed', message: 'The prepared field could not be opened.'};
    return {kind: 'opening', message: 'Opening the prepared field…'};
  }
  if (input.opening) return {kind: 'opening', message: 'Opening the prepared field…'};
  if (input.savedPackage) return {kind: 'empty', reason: 'saved-package', offersPlan: false,
    message: 'This case is a saved practice package, not a prepared start. The Sandbox opens prepared starts only in this version. Use Rehearse to replay or resume it.'};
  return {kind: 'empty', reason: 'no-prepared-start', offersPlan: false,
    message: 'This case has no prepared exposure. Prepare a patient study for rehearsal in Plan, then open the Sandbox.'};
}

/** Sandbox hotkeys, acted on only when no field, select or button owns the key. Mouse and the steering keys stay with
 * LiveManipulation (arrows, W/S, Q/E, Space, G, X, P, Escape). Tab takes the other hand and [ ] step through the tool tray;
 * a focused button keeps Tab for ordinary keyboard navigation. A held Tab on the field is consumed (`stay`): it neither
 * switches again nor moves the keyboard away, which would put both hands down. Shift+Tab stays ordinary navigation. */
export function sandboxHotkey(event: {code: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; repeat: boolean;
  shiftKey?: boolean; target?: unknown}): 'mode' | 'pause' | 'hand' | 'stay' | 'bring' | 'letGo' | 'inspect' | 'toolNext' | 'toolPrevious' | null {
  if (event.ctrlKey || event.metaKey || event.altKey || event.repeat && event.code !== 'Tab') return null;
  const target = event.target as {tagName?: string; isContentEditable?: boolean; getAttribute?: (name: string) => string | null} | null | undefined;
  const tag = target?.tagName?.toUpperCase();
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target?.isContentEditable) return null;
  if (event.code === 'Tab') {
    // Tab moves between hands from the field, the steering pad or the page itself; anywhere else it is keyboard navigation.
    const steering = target?.getAttribute?.('role') === 'application' || target?.getAttribute?.('data-operative-steering') !== undefined &&
      target?.getAttribute?.('data-operative-steering') !== null;
    return !event.shiftKey && (!tag || tag === 'BODY' || steering) ? event.repeat ? 'stay' : 'hand' : null;
  }
  return event.code === 'KeyM' ? 'mode' : event.code === 'KeyK' ? 'pause' : event.code === 'KeyF' ? 'bring' : event.code === 'KeyL' ? 'letGo' : event.code === 'KeyI' ? 'inspect' : event.code === 'BracketRight' ? 'toolNext'
    : event.code === 'BracketLeft' ? 'toolPrevious' : null;
}

export type SandboxRun = 'starting' | 'running' | 'pausing' | 'paused' | 'resetting' | 'ending' | 'failed';

/** Name the actual engine only after the sidecar has answered. The legacy started event has no engine tag. */
export function sandboxStatus(state: {episode: {paused?: boolean; behind: boolean; simulatedS?: number | null} | null; intent: 'run' | 'paused';
  started?: Record<string,unknown> | null;
  pausing: boolean; resetting: boolean; ending: boolean; clockS?: number | null; fault?: boolean}): {run: SandboxRun; text: string; clock: string | null} {
  const e = state.episode;
  const engine = !state.started ? '' : state.started.engine === 'native' ? ' · C++ engine' : ' · Python engine';
  const seconds = state.clockS !== undefined ? state.clockS : e?.simulatedS;
  const clock = seconds != null && Number.isFinite(seconds) ? sandboxClockText(seconds) : null;
  if (state.ending) return {run: 'ending', text: 'Ending…', clock};
  if (state.resetting) return {run: 'resetting', text: 'Resetting…', clock: null};
  if (state.fault) return {run: 'failed', text: 'Stopped', clock};
  if (e?.paused) return {run: 'paused', text: 'Paused' + engine, clock};
  if (state.pausing) return {run: 'pausing', text: 'Pausing…', clock};
  if (!e) return state.intent === 'paused' ? {run: 'paused', text: 'Paused', clock} : {run: 'starting', text: 'Starting…', clock};
  return {run: 'running', text: (e.behind ? 'Running · slower than real time' : 'Running · real time') + engine, clock};
}

/** The Sandbox clock of one session. Its origin is the engine's cumulative clock at the prepared start: the first pose of the
 * first episode gives it (`elapsedSeconds - simulatedS`). Later episodes of the same session (after a restart) read the same
 * origin, so the clock only goes forward; `reset` is the one thing that returns it to the start. */
export class SessionClock {
  private origin: number | null = null;
  take(pose: {elapsedSeconds: number; simulatedS: number}): number | null {
    if (this.origin === null && Number.isFinite(pose.elapsedSeconds) && Number.isFinite(pose.simulatedS)) this.origin = pose.elapsedSeconds - pose.simulatedS;
    return sandboxClock(pose.elapsedSeconds, this.origin);
  }
  /** The chip of the viewer: the engine's cumulative seconds as session seconds (null until the origin is known). */
  read(elapsedSeconds: number | null | undefined): number | null { return sandboxClock(elapsedSeconds, this.origin); }
  reset() { this.origin = null; }
}

/** Simulated seconds of the session as shown beside the status and in the viewer's chip (minutes and seconds). */
export const sandboxClockText = (seconds: number) => `${seconds.toFixed(1)} s simulated`;

/** The Sandbox clock: simulated seconds since the prepared start, from the engine's own cumulative clock (which survives an
 * episode restart, a pause and a visit to another tab). `origin` is that clock at the prepared start: the first pose of the
 * first episode after it was installed gives it as `elapsedSeconds - simulatedS`. */
export function sandboxClock(elapsedS: number | null | undefined, origin: number | null | undefined): number | null {
  if (typeof elapsedS !== 'number' || typeof origin !== 'number' || !Number.isFinite(elapsedS) || !Number.isFinite(origin)) return null;
  return Math.max(0, elapsedS - origin);
}

/** The prepared start a Sandbox session returns to. Held from the first resume that asked to retain it. */
export interface SandboxBaseline {caseHash: string; stateId: string; position: number; checkpointSeal: string | null;
  originalTargetVolumeMm3: number | null}

export function sandboxBaselineOf(response: SurgicalResponse): SandboxBaseline | null {
  const episode = response.practiceEpisode;
  if (!episode || !response.savedStateResume || response.savedStateResume.replayVerified !== false) return null;
  return {caseHash: response.caseHash, stateId: response.view.stateId, position: response.position,
    checkpointSeal: episode.parent.checkpointSeal ?? null, originalTargetVolumeMm3: response.practiceMetrics?.originalTargetVolumeMm3 ?? null};
}

/** A reset reply is the retained baseline under a new episode: same case, parent, target and state id, a new episode id. */
export function matchesResetBaseline(baseline: SandboxBaseline, previousEpisodeId: string, next: SurgicalResponse): boolean {
  const episode = next.practiceEpisode, resumed = next.savedStateResume;
  return !!episode && !!resumed && resumed.replayVerified === false && next.caseHash === baseline.caseHash &&
    next.branchId === episode.episodeId && episode.episodeId !== previousEpisodeId && !next.readOnly && !next.playback && !next.verification?.readOnly &&
    next.view.stateId === baseline.stateId && next.position === baseline.position &&
    (episode.parent.checkpointSeal ?? null) === baseline.checkpointSeal &&
    (next.practiceMetrics?.originalTargetVolumeMm3 ?? null) === baseline.originalTargetVolumeMm3;
}

/** The engine side of the Sandbox as the lifecycle needs it. Every method is the production path of the hook. */
export interface SandboxPort {
  /** End every held hand input of the renderer: the goals are cancelled and a suction grip is released through the
   * ordinary deactivation, stamped with the input that asked for it. Returns when the release has been posted. */
  endHands(reason: string, slot?: string, inputAt?: number): void;
  /** Ask the engine to pause (mailbox `pauseEpisode`). False: nothing running to pause. */
  pauseEngine(): boolean;
  resumeEngine(): boolean;
  /** Stop showing the episode and end it without inspecting the endpoint; resolves when the engine ended it (false: it did not stop in time). */
  discardAndStop(reason: string): Promise<boolean | void>;
  /** The bridge's `resetPractice` (a new episode id on the retained baseline), installed and shown. Rejects with the reason it could not. */
  resetToBaseline(): Promise<boolean>;
  /** Start the idle episode on the accepted state. */
  startIdle(): boolean;
}

/** What stopped a Sandbox session in the panel: the plain message and the step it belongs to (Retry repeats that step). */
export interface SandboxFault {kind: 'open' | 'start' | 'reset' | 'engine'; message: string}
/** The research engine process itself exited: its own fault, with its own words. */
export const sandboxEngineStopped = 'The research engine stopped. Retry restarts it and reopens the prepared field; what you did in this Sandbox session is lost.';
/** A later failure never replaces the stated engine exit: it is the cause the others follow from. */
export const keepEngineFault = (current: SandboxFault | null, next: SandboxFault | null): SandboxFault | null => current?.kind === 'engine' && next ? current : next;
/** Retry of an engine exit: restart the engine (any request does), then reopen the same prepared start, which resumes it retaining the
 * baseline and starts the idle episode. Resolves to the message of a restart that did not work (the engine keeps stopping), else null. */
export async function retryAfterEngineExit(port: {restart(): Promise<unknown>; reopen(): Promise<unknown>}): Promise<string | null> {
  try { await port.restart(); } catch (cause) { return 'The research engine could not be restarted. ' + (cause instanceof Error ? cause.message : String(cause)); }
  await port.reopen();
  return null;
}
/** How long the Sandbox waits for each step before it says so (the engine's own request limits are longer). */
export const sandboxWaits = {openMs: 120000, startMs: 20000, installMs: 30000, resetMs: 120000};
/** `work`, or a rejection with `message` once `ms` have passed. The work is not cancelled; its late answer is ignored by its owner. */
export function withinMs<T>(work: Promise<T>, ms: number, message: string, signal?: AbortSignal): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let abort: (() => void) | undefined;
  return Promise.race([work, new Promise<never>((_, reject) => {
    abort = () => reject(new Error('Cancelled'));
    if (signal?.aborted) return abort();
    signal?.addEventListener('abort', abort, {once: true});
    timer = setTimeout(() => reject(new Error(message)), ms);
  })]).finally(() => {
    clearTimeout(timer);
    if (abort) signal?.removeEventListener('abort', abort);
  });
}

/** The one owner of every Sandbox transition, held for the session (the hook keeps it in a ref, never per render). A hand input
 * is ended before the engine is asked to pause, reset or end, so a held key or drag can never outlive the state it was made for.
 * Reset and End run alone: a second one is refused; a pause or leaving the tab meanwhile is coalesced (the transition finishes
 * paused); resume, exchange and bring are refused. */
export class SandboxLifecycle {
  private transition: 'reset' | 'end' | null = null;
  private wantPaused = false;
  private port: SandboxPort;
  /** Counts every pause, reset and end: a multi-goal sequence begun earlier (a tool change, a bring) is stale once it moves. */
  epoch = 0;
  /** Why the last reset or end stopped, and at which step; null after a success. */
  failure: {step: 'stop' | 'restore' | 'start'; message: string} | null = null;
  constructor(port: SandboxPort) { this.port = port; }
  /** The hook's closures are new each render; the owner stays. */
  bind(port: SandboxPort) { this.port = port; }
  get working() { return this.transition !== null; }
  get busyReason() { return this.transition ? `The Sandbox is ${this.transition === 'reset' ? 'resetting' : 'ending'}; wait for it to finish.` : null; }
  pause(reason = 'Paused.', inputAt?: number) {
    if (this.transition) { this.wantPaused = true; return true; }
    this.epoch++;
    this.port.endHands(reason, undefined, inputAt);
    return this.port.pauseEngine();
  }
  /** Navigate sends no tool input: every held input ends first. */
  navigate(inputAt?: number) { if (this.transition) return false; this.port.endHands('Navigate mode.', undefined, inputAt); return true; }
  /** An exchange replaces the tool a held input was made for. The other hand keeps what it holds. */
  exchange(slot: string, inputAt?: number) { if (this.transition) return false; this.port.endHands('Exchange ' + slot + '.', slot, inputAt); return true; }
  /** Bringing a tool to the working point moves it by goals of its own: that hand's held input ends first. */
  bring(slot: string, inputAt?: number) { if (this.transition) return false; this.port.endHands('Bring ' + slot + ' to the working point.', slot, inputAt); return true; }
  /** Leaving the Sandbox tab pauses; the session and its state stay. */
  leave(inputAt?: number) { return this.pause('Left the Sandbox.', inputAt); }
  resume() { return !this.transition && (this.port.resumeEngine() || this.port.startIdle()); }
  private begin(kind: 'reset' | 'end', reason: string) {
    if (this.transition) return false;
    this.transition = kind; this.wantPaused = false; this.failure = null; this.epoch++;
    this.port.endHands(reason);
    return true;
  }
  private fail(step: 'stop' | 'restore' | 'start', message: string) { this.failure = {step, message}; return false; }
  private async restore(reason: string) {
    if (await this.port.discardAndStop(reason) === false) return this.fail('stop', 'The episode did not stop within 30 seconds.');
    if (!await this.port.resetToBaseline()) return this.fail('restore', 'The prepared start was not restored.');
    return true;
  }
  async reset(): Promise<boolean> {
    if (!this.begin('reset', 'Reset.')) return false;
    try {
      if (!await this.restore('Reset.')) return false;
      // Paused or left meanwhile: the session sits on the prepared start, and Resume starts the idle episode.
      return this.wantPaused || this.port.startIdle() || this.fail('start', 'The idle episode could not be started.');
    } catch (cause) { return this.fail('restore', cause instanceof Error ? cause.message : String(cause)); }
    finally { this.transition = null; }
  }
  /** Ending the session returns the baseline to the practice state, so nothing of the Sandbox is left in Rehearse. */
  async end(): Promise<boolean> {
    if (!this.begin('end', 'Sandbox ended.')) return false;
    try { return await this.restore('Sandbox ended.'); }
    catch (cause) { return this.fail('restore', cause instanceof Error ? cause.message : String(cause)); }
    finally { this.transition = null; }
  }
}

/** Whether the idle episode should be started now: the visible Sandbox with an episode to run and nothing in the way. A
 * failed episode, or four endings within ten seconds, is not restarted. Returns the restart history to keep. */
export function sandboxAutoStart(state: {visible: boolean; intent: 'run' | 'paused'; running: boolean; resetting: boolean; ending: boolean;
  baselineRetained: boolean; lastEnd: {at: number; clean: boolean} | null; restarts: readonly number[]; now: number; fault?: boolean}): {start: boolean; restarts: number[]} {
  const recent = state.restarts.filter(at => state.now - at < 10000);
  if (!state.visible || state.intent !== 'run' || state.running || state.resetting || state.ending || !state.baselineRetained || state.fault) return {start: false, restarts: recent};
  const end = state.lastEnd;
  if (end && !end.clean) return {start: false, restarts: recent};
  if (end && end.at > 0 && recent.length >= 4) return {start: false, restarts: recent};
  return {start: true, restarts: recent};
}

// --- the tool tray ----------------------------------------------------------------------------------------------------
export interface TrayTool {id: string; name: string; short: string; action: string}
export interface ToolGroup {category: string; tools: TrayTool[]}
/** The order a surgeon reaches for them; a category the catalogue adds that is not listed follows, in catalogue order. */
const categoryOrder = ['Bone', 'Removal', 'Cutting', 'Separation', 'Manipulation', 'Fluid', 'Energy', 'Mapping', 'Hemostasis', 'Field materials', 'Closure'];
// Long names keep their full catalogue name for focus, hover and click by name.
const trayNames: Record<string,string> = {dissector:'Dissector', cortical_probe:'Cortical probe', subcortical_probe:'Subcortical probe',
  raney_clip_applier:'Raney clip applier', fixation_driver:'Fixation driver'};
export function toolGroups(catalog: readonly Pick<SurgicalTool, 'id' | 'name' | 'category' | 'effect'>[]): ToolGroup[] {
  const groups = new Map<string, TrayTool[]>();
  for (const tool of catalog) {
    const category = tool.category || 'Other';
    if (!groups.has(category)) groups.set(category, []);
    groups.get(category)!.push({id: tool.id, name: tool.name, short: trayNames[tool.id] ?? tool.name.split(' / ')[0],
      action: tool.effect === 'remove' && tool.category === 'Bone' ? 'drills bone' : handKeys(tool, false).apply});
  }
  const rank = (category: string) => { const i = categoryOrder.indexOf(category); return i < 0 ? categoryOrder.length : i; };
  return [...groups.entries()].map(([category, tools], index) => ({category, tools, index}))
    .sort((a, b) => rank(a.category) - rank(b.category) || a.index - b.index).map(({category, tools}) => ({category, tools}));
}
/** The tool next to `current` in tray order (wrapping), for the bracket keys. */
export function adjacentTool(groups: readonly ToolGroup[], current: string, step: 1 | -1): string | null {
  const ids = groups.flatMap(group => group.tools.map(tool => tool.id));
  if (!ids.length) return null;
  const at = ids.indexOf(current);
  return ids[at < 0 ? (step > 0 ? 0 : ids.length - 1) : (at + step + ids.length) % ids.length];
}

// --- what the keys do for a tool, from the catalogue's own `effect` -------------------------------------------------------
const applyVerbs: Record<string, string> = {punch: 'bites between the jaws', remove: 'removes tissue', coagulate: 'coagulates', suction: 'aspirates', irrigate: 'irrigates',
  incise: 'cuts', transect: 'cuts', sheet_cut: 'cuts membrane', dissect: 'dissects', elevate: 'elevates', retract: 'retracts', grasp: 'grasps',
  probe: 'stimulates', navigate: 'reports position', kerf: 'cuts bone', burr: 'drills bone', apply_clip: 'applies a clip', place_dressing: 'places a dressing',
  approximate: 'approximates tissue', fixate: 'fixes bone', stay: 'hooks the tissue at the tip, or unhooks it'};
export interface HandKeys {
  /** Space, held: what applying does for this tool. */
  apply: string;
  /** G: a hold the hand keeps until it is released. `momentary` (suction): held key, released with the key. */
  take: null | {type: 'suction' | 'hold' | 'grasp'; momentary: boolean; noun: string; /** taken where the hand is, without a closing stroke. */ still?: true};
  /** X: pull what is grasped out (only for a grasping tool). */
  extract: boolean;
  /** What a held Space adds to the tool's parameters: jaws and blades act closed (the engine acts at <= 0.5 mm). A coagulating
   *  tool is not closed: its electrodes pass current through the tissue between its tips at the aperture it holds. */
  closing: Record<string, number>;
}
/** How far the closing stroke of a hold or grasp may advance along the shaft, and how fast (mm, mm/s). An inactive
 *  instrument stops at contact short of the tissue, so an in-place hold or grasp there takes nothing. */
export const takeStroke = {advanceMm: 4, speedMmPerSecond: 2};
// Space closes these jaws. Not a coagulating tool's: shut, its tips meet with no tissue between them and pass no current;
// at its aperture the tissue between the tips takes the heat (fluid.hpp, coagulation).
const closedJaws = new Set(['grasp', 'transect', 'sheet_cut', 'punch']);
/** The pose `mm` ahead of `pose` along the shaft (the tool's +z). */
export function advanceAlongShaft(pose: {position: readonly number[]; quaternion: readonly number[]}, mm: number) {
  const [x, y, z, w] = pose.quaternion, n = Math.hypot(x, y, z, w) || 1;
  const [a, b, c, d] = [x / n, y / n, z / n, w / n];
  const axis = [2 * (a * c + d * b), 2 * (b * c - d * a), 1 - 2 * (a * a + b * b)];
  return {position: pose.position.map((v, i) => v + axis[i] * mm) as [number, number, number],
    quaternion: [a, b, c, d] as [number, number, number, number]};
}
/** The engine's extraction law (surgical_engine.py:1982-1987): only these instruments extract, and only what is in the hand's retained
 * tissue hold (`state.holds`), never an exposure body or object. A flap held by membrane forceps is in no such hold, so the engine
 * answers `GRASP_BEFORE_EXTRACTION`: X is not offered for it. */
export const extractionTools: readonly string[] = ['tumor_forceps', 'bone_flap_holder', 'membrane_forceps'];
export function handKeys(tool: Pick<SurgicalTool, 'effect' | 'id'> | undefined, suctionGrip: boolean): HandKeys {
  const effect = tool?.effect ?? '';
  const apply = applyVerbs[effect] ?? 'applies the tool';
  const closing: Record<string, number> = closedJaws.has(effect) ? {jawOpeningMm: 0} : {};
  if (effect === 'retract') return {apply, take: {type: 'hold', momentary: false, noun: 'tissue held by the retractor'}, extract: false, closing};
  if (effect === 'grasp') return {apply, take: {type: 'grasp', momentary: false, noun: 'grasped tissue'}, extract: !tool?.id || extractionTools.includes(tool.id), closing};
  if (effect === 'stay') return {apply, take: {type: 'hold', momentary: false, noun: 'the line, on the self-retaining arm', still: true}, extract: false, closing};
  if (effect === 'suction' && suctionGrip) return {apply, take: {type: 'suction', momentary: true, noun: 'tissue held by suction'}, extract: false, closing};
  return {apply, take: null, extract: false, closing};
}
/** The goal G sends for a hand: take (nothing held yet) or release (held). Suction is a momentary grip owned by LiveManipulation.
 * `softLoadN`: the tissue load the hand's card reads. A retractor that already carries tissue is held where it is; the closing stroke would
 * drive it past the wall it was drawn against. */
export function takeGoal(keys: HandKeys, slot: EpisodeSlot, held: boolean, parameters: Record<string, number>,
  accepted?: {position: readonly number[]; quaternion: readonly number[]}, softLoadN = 0): EpisodeGoal | null {
  const take = keys.take;
  if (!take || take.momentary) return null;
  if (held) return {kind: 'release', slot};
  if (take.type === 'hold' && (take.still || softLoadN >= PLACED_LOAD_THRESHOLD_N)) return {kind: 'hold', slot};
  // The episode's closing stroke (episode stream contract, `hold` and `grasp` with a pose): the hand advances along its
  // shaft at the stroke speed until it holds. The goal names no path (the panel's path-carrying hold is refused).
  const stroke = accepted ? {pose: advanceAlongShaft(accepted, takeStroke.advanceMm), speedMmPerSecond: takeStroke.speedMmPerSecond} : {};
  return take.type === 'hold' ? {kind: 'hold', slot, ...stroke} : {kind: 'grasp', slot, parameters: {...parameters, ...keys.closing}, ...stroke};
}
/** The goal X sends: pull out what the hand grasps. Nothing is sent when nothing is held, or when what is held is an exposure body
 * or object (`what` names it: the engine's extraction takes only a retained tissue hold, so a flap is released with G, not extracted). */
export function extractGoal(keys: HandKeys, slot: EpisodeSlot, held: boolean, what: string | null = 'tissue'): EpisodeGoal | null {
  return keys.extract && held && (what === null || what === 'tissue') ? {kind: 'extract', slot} : null;
}
/** The keys line of a hand card; the G hint follows the state of the hold (`active`: the tool is on, so a suction grip asked and not taken). */
export function handKeysText(keys: HandKeys, held: boolean, active = false, what: string | null = 'tissue') {
  const take = keys.take;
  const extractable = keys.extract && (!held || what === null || what === 'tissue');
  const g = !take ? null : take.momentary ? held ? 'Release G to let go' : active ? 'G (hold) grips · nothing gripped yet, press the tip to tissue' : 'G (hold) grips tissue'
    : held ? 'G releases' : take.still ? 'G leaves it on the self-retaining arm' : `G ${take.type === 'grasp' ? 'grasps' : 'holds'} tissue at the tip`;
  return [`Space (hold) ${keys.apply}`, g, extractable ? (held ? 'X extracts' : 'X extracts what is grasped') : null, 'F brings the tool to the working point'].filter(Boolean).join(' · ');
}
/** Whether a hand holds something. The engine's newest hand state decides on tissue: the drawn field trails it, so just after a
 * grip is lost it still shows the hold. A held flap or object is named only by the view (`what`, heldWhat). */
export const handHolds = (newest: {grip: boolean; held: boolean} | null | undefined, drawn: {grip: boolean; held: boolean} | undefined, what: string | null) =>
  newest ? newest.held || newest.grip || (!!what && what !== 'tissue') : !!(drawn?.held || drawn?.grip || what);
/** What the moves of a grasping tool tell its jaws. The tray's jaw opening is what the surgeon last set, not a standing order: a move sends it
 * until a device finger sets the aperture or the hand closes on something (G, or a grip the engine reports). A move then leaves the jaws as the finger, grasp
 * or the release left them, whether the grip is kept, released (G, X) or lost (slip, tear). The tray's value goes with the moves again after the
 * surgeon sets another one, after a Space stroke, after a take that gripped nothing and with a new instrument. */
export class HandJaws {
  /** A hand listed here sends no jaw opening. `edit`: the surgeon's settings of it so far; `take`: a closing goal not yet known to hold anything,
   * with its mailbox entry and the revision it ended at. */
  private readonly kept=new Map<string,{edit:number;take?:{entry:{seq:number|null};ended:number|null}}>();
  /** G: a closing goal was sent. */
  take(slot:string,edit:number,entry:{seq:number|null}){this.kept.set(slot,{edit,take:{entry,ended:null}});}
  /** The engine ended the closing goal of this sequence at `revision`. */
  takeEnded(slot:string,seq:number|null,revision:number){const take=this.kept.get(slot)?.take;if(take&&take.entry.seq===seq)take.ended=revision;}
  /** This closing goal never reached the engine. */
  missed(slot:string,entry:{seq:number|null}){if(this.kept.get(slot)?.take?.entry===entry)this.kept.delete(slot);}
  /** A release, extraction or interrupted stroke leaves the jaws as the engine reports them. */
  keep(slot:string,edit:number){this.kept.set(slot,{edit});}
  reset(slot?:string){if(slot)this.kept.delete(slot);else this.kept.clear();}
  preserving(slot:string,edit:number){return this.kept.get(slot)?.edit===edit;}
  /** Every POSE of the hand: a grip, however it was made, is kept from moves; a take that ended without one is over. */
  pose(slot:string,grip:boolean,quantum:number,edit:number){
    if(grip){this.kept.set(slot,{edit});return;}
    const ended=this.kept.get(slot)?.take?.ended;
    if(ended!=null&&quantum>=ended)this.kept.delete(slot);
  }
  /** The parameters of a command made now, from the hand's newest grip. `apply`: a Space stroke, which closes the jaws itself. */
  parameters(slot:string,tray:Record<string,number>,now:{grip:boolean;apply:boolean;edit:number}):Record<string,number>{
    if(now.grip)this.kept.set(slot,{edit:now.edit});
    else{const held=this.kept.get(slot);if(held&&(now.apply||held.edit!==now.edit))this.kept.delete(slot);}
    if(!this.kept.has(slot))return tray;
    const {jawOpeningMm:_,...rest}=tray;
    return rest;
  }
}
/** What a hand holds, in words: "Holding tissue", "Holding the dural flap"; a suction grip that holds nothing says so ("Suction on ·
 * nothing gripped"). Null when the hand takes nothing or no grip is asked. `what` is the named thing held (heldWhat). */
export function holdingText(_tool: string | undefined, keys: HandKeys, live: {grip: boolean; held: boolean} | undefined, what?: string | null, active = false) {
  // A flap or object held through the exposure bodies is not in the POSE hold flags: the view's holder names it.
  if ((live && (live.grip || live.held)) || (what && what !== 'tissue')) return `Holding ${what ?? 'tissue'}`;
  return keys.take?.momentary && active ? 'Suction on · nothing gripped' : null;
}

// --- the engine's words, plain -------------------------------------------------------------------------------------------
const reasonWords: Record<string, string> = {
  TOOL_HAS_NO_JAWS: 'this tool has no jaws',
  GRIP_TEAR: 'the held tissue tore', GRIP_SLIP: 'the grip slipped', SEAL_BROKEN: 'the suction seal broke',
  GRIPPED_MATERIAL_LOST: 'the held material separated', CLAMP_FORCE_LIMIT: 'the load exceeded the clamp force',
  MOVE_HELD_TOOL: 'steer the tool while holding tissue', JAWS_OPENED: 'the jaws opened', SUCTION_OFF: 'suction stopped',
  // An elastic stay (physics/stay.hpp).
  LINE_BROKE: 'the line broke', LINE_CUT: 'the line was cut', LINE_DROPPED: 'the line went with the instrument',
  BITE_PULLED_OUT: 'the bite pulled out of the tissue', BITE_CUT_AWAY: 'the tissue it held was cut away',
  NO_PURCHASE: 'this tissue holds no hook or stitch',
  NO_TISSUE_AT_TIP: 'no tissue is at the tip', LINE_BLOCKED: 'bone is in the way of the line',
  EPISODE_PAUSED: 'the session is paused', NO_TISSUE_IN_CUTTING_REGION: 'no tissue in the cutting region',
  BELOW_CUTTING_LOAD: 'the tool did not press hard enough to cut this tissue',
  BELOW_SCRAPING_PRESSURE: 'the elevator glides on the pericranium: press it harder on the bone (W) while you move it',
  NO_SCRAPING_MOVEMENT: 'the elevator is pressed on the pericranium: move it along the bone to strip it',
  BELOW_SCRAPING_LOAD: 'the pericranium ahead of the elevator holds: push on along the bone',
  BLADE_FLAT_ACROSS_CUT: 'the flat of the blade is across the cut: turn the blade into the line with Q or E',
  CUTTING_CAPACITY_BELOW_SUB_SAMPLE: 'the cut was below the smallest removable amount',
  NO_RETAINED_MATERIAL_OR_LIQUID_CHANGE: 'nothing was removed or aspirated', TOOL_STATE_ALREADY_SET: 'the instrument was already in that state',
  NO_GOAL_TO_CANCEL: 'nothing to stop', GRASP_BEFORE_EXTRACTION: 'nothing is held that can be extracted (a held flap is released with G)',
  UNSUPPORTED_EXTRACTION: 'this instrument has no extraction', MOVE_FRAGMENT_THROUGH_EXIT_BEFORE_EXTRACTION: 'the held fragment has to be carried out through the opening first',
  OPERATIVE_BODY_ALREADY_HELD: 'the other hand already holds it', OPERATIVE_BODY_HAS_CLOSURE_ANCHORS: 'it is already closed with anchors',
  // The opening tools on an intact head: the engine's stage guards, as the layer that is still in the way.
  OPERATIVE_INTRACRANIAL_ACCESS_CLOSED: 'the scalp incision is not complete here', OPERATIVE_SKULL_COVERED: 'the skull is still covered by scalp',
  OPERATIVE_DURA_COVERED: 'the dura is still covered by bone', OPERATIVE_BODY_STILL_ATTACHED: 'this flap is still attached',
  MISSING_ATTACHMENT_PROPERTIES: 'this head declares no attachment of this tissue to cut', UNSUPPORTED_MATERIAL: 'this tool does not act on this tissue here'};
/** Benign no-ops of steering that are not worth saying. */
const quietReasons = new Set(['TARGET_ALREADY_REACHED', 'ZERO_STEERING_VELOCITY', 'NO_GOAL_TO_CANCEL', 'TOOL_STATE_ALREADY_SET']);
/** The engine's refusal codes whose detail after the colon is a hand or an object, in words. `TOOL_COLLISION:right` is the
 * pair guard of surgical_engine.py (a swept instrument against the other hand's instrument): the detail names that hand. */
const otherHand = (detail: string) => detail === 'left' || detail === 'right' ? `the ${detail} instrument` : detail;
const codedWords: Record<string, (detail: string) => string> = {
  TOOL_COLLISION: detail => `the instrument would hit ${otherHand(detail)}`,
  BONE_FLAP_OTHER_TOOL_COLLISION: detail => `the bone flap would hit ${otherHand(detail)}`,
  MEMBRANE_PATCH_OTHER_TOOL_COLLISION: detail => `the membrane would hit ${otherHand(detail)}`,
  OPERATIVE_SPECIMEN_TOOL_COLLISION: detail => `the specimen would hit ${otherHand(detail)}`,
  OPERATIVE_CARRIED_BODY_TOOL_COLLISION: detail => `the carried flap would hit ${otherHand(detail)}`,
};
const codeWords: Record<string, string> = {
  CONTACT_NO_TRAVEL: 'the instrument made contact and did not move',
  NO_POSE_CHANGE: 'the instrument stayed in the same position and orientation',
  NO_CUTTER_FEED: 'the cutter did not advance',
  NO_TISSUE_WITHIN_REACH: 'no tissue within reach',
  NO_LIQUID_AT_MOUTH: 'no liquid at the suction mouth',
  NO_ELECTRODE_HEAT_DELIVERED: 'the electrodes delivered no heat',
  NO_MATERIAL_BETWEEN_JAWS: 'no material between the jaws: closed jaws act as one solid probe. Rest the open jaws on the tissue, then close them (G)',
  TOOL_NOT_INSERTED: 'the instrument is withdrawn. Bring it to the working point first (F)',
  OPERATIVE_EXTERIOR_REQUIRED: 'the whole instrument must be clear above the entry surface',
  OPERATIVE_EXTERIOR_OCCUPIED: 'something is in the way outside the head',
  WITHDRAW_BEFORE_PLACE: 'the instrument is still inside the field',
  RELEASE_BEFORE_WITHDRAWAL: 'tissue is still held',
  CRANIAL_ACCESS_WITHDRAWAL_NOT_AT_EXTERIOR_EXIT: 'the instrument has not reached the exit of the opening',
  CRANIAL_ACCESS_DEPTH_OUTSIDE: 'the instrument would go deeper than the opening allows',
  CRANIAL_ACCESS_WINDOW_OUTSIDE: 'the instrument would leave the bone opening',
  NOT_YET_NATIVE: 'this tool cannot do that here',
  ON_ITS_ARM: 'the retractor holding the tissue stays on its arm; choose it again in this hand, bring it there, then release',
  HOLDS_TISSUE_ASIDE: 'this tool is holding tissue aside; draw it back first',
  SHAFT_COLLISION: 'the shaft would press on tissue', PATH_TOO_LONG: 'the move is too long for one step',
  BONE_FLAP_SHAFT_COLLISION: 'the shaft would hit the bone flap'};
/** An engine reason as a sentence a person can read: codes become words, `CODE: message` keeps its message, `CODE:detail`
 * names what it concerns (`TOOL_COLLISION:right` is the other instrument, never just "right"). */
export function plainReason(reason: string | null | undefined): string {
  // A refused quantum control names its hand first (`QUANTUM_CONTROL_REJECTED:left: <reason>`): the card is already that hand's.
  const text = (reason ?? '').trim().replace(/^QUANTUM_CONTROL_(?:REJECTED|REFUSED):(?:left|right):\s*/, '');
  if (!text) return 'the engine gave no reason';
  const coded = /^([A-Z][A-Z0-9_]+):([a-z][a-z0-9_-]*)$/.exec(text);
  if (coded && codedWords[coded[1]]) return codedWords[coded[1]](coded[2]);
  const bare = /^([A-Z][A-Z0-9_]+)(?::\s*(.*))?$/.exec(text);
  if (bare && codeWords[bare[1]]) return codeWords[bare[1]];
  // A step record's `message: CODE` keeps no sentence of its own: the last code is the reason.
  const trailing = /:\s*([A-Z][A-Z0-9_]+)$/.exec(text);
  if (trailing && (reasonWords[trailing[1]] ?? codeWords[trailing[1]]) && !/^[A-Z][A-Z0-9_]+:/.test(text)) return reasonWords[trailing[1]] ?? codeWords[trailing[1]];
  const word = /^[A-Z][A-Z0-9_]+$/.test(text) ? text : /^([A-Z][A-Z0-9_]+):\s*(.+)$/.exec(text)?.[2];
  if (word === text) return reasonWords[text] ?? text.toLowerCase().replace(/_/g, ' ');
  return (word ?? text).replace(/\.$/, '');
}
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1) + (/[.…]$/.test(text) ? '' : '.');

export type NoteTone = 'effect' | 'none' | 'refused';
/** A card note: its sentence, and beside it what the sentence says, so that nothing reads a sentence back. */
export interface Note {
  text: string; tone: NoteTone;
  admissionRefused?: boolean;
  /** Why nothing happened or nothing was cut, in words; `idle`: said as "Nothing happened", which a press still running words "Nothing removed yet". */
  nothing?: string; idle?: boolean; pending?: boolean; /** The cutter found no tissue ahead of it. */ pastIt?: boolean;
  /** What an effect did besides removing tissue. */ also?: string;
  /** The sentence of what this press has cut, aspirated or irrigated. */ cut?: string;
  /** A stop or a touch: it follows a cut in the same sentence. */ stop?: boolean;
  took?: 'grasp' | 'hold'; /** The hand's own flags showed no purchase. */ missed?: 'grasp' | 'hold';
}
export type HandNote = Note & {at: number};
const behindRefusal: Note = {text: 'Simulation behind. Motion not started. Release and retry.', tone: 'refused', admissionRefused: true};
/** POSE lag is in seconds. The started event declares the native threshold in whole ticks. */
export function inputBehind(lagS: number, started: unknown) {
  const meta = started as {rateHz?: number; nativeWorld?: {inputAdmissionRevision?: number; inputAdmission?: {warnTicks?: number}}} | undefined;
  const world = meta?.nativeWorld, threshold = world?.inputAdmission?.warnTicks;
  return [2,3,4,5,6].includes(world?.inputAdmissionRevision ?? 0) && !!threshold && !!meta?.rateHz && Math.round(lagS * meta.rateHz) >= threshold;
}
/** The card's warning, with how far behind: the engine goes on with what it is told, and refuses new motions only further behind (`behindRefusal`). */
export const behindText = (lagS: number, started: unknown) => inputBehind(lagS, started) ? `Simulation behind · ${lagS.toFixed(1)} s` : null;
const appliedWords: Record<string, string> = {remove: 'Removed tissue', coagulate: 'Coagulated tissue', suction: 'Aspirated', irrigate: 'Irrigated',
  incise: 'Cut tissue', transect: 'Cut tissue', sheet_cut: 'Cut membrane', dissect: 'Dissected', elevate: 'Elevated', retract: 'Retracted', grasp: 'Grasped',
  probe: 'Stimulated', kerf: 'Cut bone', burr: 'Drilled bone', apply_clip: 'Applied a clip', place_dressing: 'Placed a dressing'};
const rotaryContact: Record<string,string> = {
  FOOT_ON_STIFF: 'guard foot against stiff tissue', POST_ON_STIFF: 'guard post against stiff tissue',
  FLUTE_ON_STIFF: 'flute against stiff tissue', HEAD_ON_STIFF: 'burr against stiff tissue',
  ROUTER_FOOT_ON_BONE: 'guard foot against bone', ROUTER_POST_ON_BONE: 'guard post against bone',
  ROUTER_FLUTE_ON_BONE: 'flute against bone', BURR_ON_BONE: 'burr against bone',
};
/** The last effect of a hand's engine effect row in plain words, or null when the row says nothing worth showing (a plain move). */
export function effectNote(effect: EpisodeInputEffect, tool?: Pick<SurgicalTool, 'effect'> & Partial<Pick<SurgicalTool, 'id'>>): Note | null {
  if (effect.status === 'superseded' || effect.status === 'cancelled') return null;
  // A driven tool can move while its working end achieves nothing.
  // In that case the native row keeps the reason alongside the motion.
  const reason = effect.noEffectReason ?? (effect.operation === 'apply' ? effect.noRemovalReason : null);
  if (effect.status === 'refused' || effect.status === 'rejected') {
    if (reason === 'SIMULATION_BEHIND') return behindRefusal;
    if (reason && quietReasons.has(reason)) return null;
    return {text: sentence('Refused: ' + plainReason(reason)), tone: 'refused'};
  }
  if (tool?.effect === 'punch' && effect.operation === 'apply') {
    if (effect.removedSubSamples) return {text: 'Took a bite between the jaws.', tone: 'effect'};
    // A held squeeze must leave the result of the closing tick on the card.
    if (reason === 'PUNCH_CLOSED') return null;
    const why = reason && ({
      PUNCH_OPEN: 'jaws open',
      PUNCH_BLOCKED: 'jaw path blocked', PUNCH_TOO_THICK: 'bite too thick',
      PUNCH_UNKNOWN_RESISTANCE: 'material resistance unknown', PUNCH_OVER_CAPACITY: 'bite exceeds jaw force',
      NO_TISSUE_IN_CUTTING_REGION: 'empty jaws',
    } as Record<string,string>)[reason];
    if (why) return {text: sentence('No bite · ' + why), tone: 'none', nothing: why, idle: true};
  }
  if (effect.pointer) return null;   // the card says the reading itself (`navigation`)
  const parts: string[] = [];
  if (effect.electricalJ) parts.push(`Delivered ${effect.electricalJ.toPrecision(3)} J of heat`);
  if ((effect.removedSubSamples ?? 0) > 0 || (effect.removedCells ?? 0) > 0) parts.push('Removed tissue');
  if ((effect.aspiratedMm3 ?? 0) > 0) parts.push(`${parts.length ? 'a' : 'A'}spirated ${effect.aspiratedMm3!.toFixed(2)} mm³`);
  if ((effect.irrigatedMm3 ?? 0) > 0) parts.push(`${parts.length ? 'i' : 'I'}rrigated ${effect.irrigatedMm3!.toFixed(2)} mm³`);
  if (parts.length) return {text: sentence(parts.join(' · ')), tone: 'effect', also: parts.filter(part => part !== 'Removed tissue').join(' · ')};
  // Cutting v10 (O1): a blade drawn with its flat across the cut is told so on a steer too (not only an apply).
  if (effect.noRemovalReason === 'BLADE_FLAT_ACROSS_CUT') return {text: sentence('Nothing cut: ' + plainReason('BLADE_FLAT_ACROSS_CUT')), tone: 'none',
    nothing: plainReason('BLADE_FLAT_ACROSS_CUT')};
  const part = effect.noRemovalReason && rotaryContact[effect.noRemovalReason];
  if (part) return {text: sentence('Stopped with the ' + part), tone: 'effect', stop: true};
  if (effect.contactStop) return {text: 'Stopped at contact.', tone: 'effect', stop: true};
  if (effect.operation === 'apply' || effect.operation === 'activate') {
    // A suction tool's own state ("Suction on · nothing gripped", "Holding tissue") is the card's hold line; "Activated" adds nothing.
    if (effect.operation === 'activate' && tool?.effect === 'suction' && !reason) return null;
    if (reason && quietReasons.has(reason)) return null;
    // An empty rotary sweep alone cannot identify a shortage of load.
    if (reason === 'BELOW_CUTTING_LOAD' && (tool?.effect === 'kerf' || tool?.effect === 'burr' || tool?.id === 'cranial_drill'))
      return {text: 'No new chip at the cutting edge.', tone: 'none', nothing: 'no new chip at the cutting edge', idle: true};
    if (reason) return {text: sentence('Nothing happened: ' + plainReason(reason)), tone: 'none', nothing: plainReason(reason), idle: true,
      pastIt: reason === 'NO_TISSUE_IN_CUTTING_REGION'};
    if (effect.toolStateChanged || effect.materialChanged || effect.liquidChanged)
      return {text: sentence(effect.operation === 'apply' ? appliedWords[tool?.effect ?? ''] ?? 'Applied' : 'Activated'), tone: 'effect'};
    return {text: tool?.effect === 'coagulate' && effect.operation === 'apply' ? 'Coagulated tissue.' : effect.operation === 'apply' ? 'Applied · nothing measurable changed.' : 'Activated.', tone: 'effect'};
  }
  return null;
}
/** Whether an effect row answers a tool the user applied. Such an answer replaces the card's note of an earlier stopped tool change;
 * a plain move does not, because the stopped change itself reports moves. */
export const answersAppliedTool = (effect: EpisodeInputEffect, note: {text: string} | null) =>
  !!note && (effect.operation === 'apply' || effect.operation === 'activate');
/** A retractor's hold let go by G: the grip is gone, the blade has not moved. Both are said. */
const retractorReleased = 'Hold released. The blade still stands against the tissue: draw it back to let the tissue settle.';
/** The note of a hold the engine reports ended (`holdEnded`). `inHand`: the retractor it names is the instrument this hand has. */
export const holdEndText = (reason: string, inHand: boolean) => inHand && reason === 'RELEASED' ? retractorReleased : `Hold ended · ${plainReason(reason)}.`;
/** What a finished discrete goal did, in plain words, for the hand's card; null for steering goals that ended normally. */
export function goalNote(event: {goal: string; status: string; outcomeClass: string | null; reason?: string | null}, noPurchase = false, toolEffect?: string): Note | null {
  const discrete = ['hold', 'release', 'grasp', 'extract', 'activate', 'deactivate', 'exchange', 'withdraw', 'letGo'].includes(event.goal);
  if (event.status === 'cancelled' && ['hold','grasp','extract'].includes(event.goal))
    return {text: event.goal === 'extract' ? 'Extraction cancelled.' : 'Closing stroke cancelled.', tone: 'none'};
  if (event.status === 'cancelled' || event.status === 'replaced' || event.status === 'superseded') return null;
  const refused = event.status === 'refused' || event.status === 'rejected' || (event.outcomeClass ?? '').startsWith('refused');
  if (refused && event.reason === 'SIMULATION_BEHIND') return behindRefusal;
  if (refused) return {text: sentence('Refused: ' + plainReason(event.reason ?? ({'refused-tool': 'the instrument is not in the right state', 'refused-workspace': 'outside the workspace',
    'refused-guard': 'a guard stopped it', 'refused-other': 'the engine refused it'} as Record<string, string>)[event.outcomeClass ?? ''] ?? null)), tone: 'refused'};
  // A closing stroke or a move stopped by the other instrument is that, not a contact limit of the tissue.
  if (/TOOL_COLLISION:(left|right)/.test(event.reason ?? '') && (event.status === 'partial' || event.outcomeClass === 'contact-limit' || event.outcomeClass === 'contact-stop'))
    return {text: sentence(`${plainReason(event.reason)}. Move the other instrument clear, then try again`), tone: 'refused'};
  if (!discrete) return event.outcomeClass === 'contact-stop' ? {text: 'Stopped at contact.', tone: 'effect', stop: true}
    : event.outcomeClass === 'contact-limit' ? {text: 'Contact limit reached.', tone: 'effect', stop: true} : null;
  if (event.status !== 'done' && event.status !== 'accepted') {
    // A hold, grasp or extraction that ended short of its effect (a `partial` stroke stopped at a contact limit, a guard) says what it did not do,
    // in the engine's words: G is never silent (docs/desktop-workflow.md, Sandbox).
    const missed: Record<string, string> = {hold: 'Nothing was held', grasp: 'Nothing was grasped', extract: 'Nothing was extracted'};
    if (!missed[event.goal]) return null;
    // A closing stroke that stopped at the tissue (`partial`, a contact limit) may still have taken its hold: `noPurchase` is the hand's own flags after it.
    if (event.status === 'partial' && !noPurchase && (event.goal === 'hold' || event.goal === 'grasp'))
      return {text: event.goal === 'hold' ? 'Hold taken.' : 'Grasp taken.', tone: 'effect', took: event.goal};
    const why = event.reason ? plainReason(event.reason) : event.outcomeClass === 'contact-limit' ? 'the tool stopped at contact before the hold formed' : null;
    return {text: sentence(missed[event.goal] + (why ? `: ${why}` : '')), tone: 'none'};
  }
  if (event.goal === 'activate' && toolEffect === 'suction') return null;
  // A released retractor is given back to the hand where it stands, still in the tissue (the engine's hand-back).
  if (event.goal === 'release' && toolEffect === 'retract') return {text: retractorReleased, tone: 'effect'};
  const why = noPurchase && event.reason ? `: ${plainReason(event.reason)}.` : '.';
  const done: Record<string, string> = {hold: noPurchase ? `Hold requested · nothing was held${why}` : 'Hold taken.', grasp: noPurchase ? `Grasp requested · nothing was grasped${why}` : 'Grasp taken.',
    release: 'Released.', extract: 'Extracted.', activate: 'Activated.', deactivate: 'Deactivated.', exchange: 'Instrument exchanged.', withdraw: 'Withdrawn.', letGo: 'Instrument released.'};
  const closing = event.goal === 'hold' || event.goal === 'grasp' ? event.goal : undefined;
  return {text: done[event.goal], tone: noPurchase ? 'none' : 'effect', ...closing && (noPurchase ? {missed: closing} : {took: closing})};
}

/** The last thing each hand did, shown on its card and fading to neutral after `fadeMs`. Repeats of the same note refresh its
 * time without being a change (`take` returns true only when the words changed). */
export class HandNotes {
  static readonly fadeMs = 6000;
  /** A stroke's last ticks and its goal's end still arrive this long after the key is released. */
  static readonly tailMs = 1500;
  private readonly notes = new Map<string, HandNote>();
  /** What each hand's present press of a tool has removed, aspirated and irrigated so far. The engine reports a press tick by tick (a row's volume is
   * one tick's), and the ticks after the cutter has passed what it took say that nothing was cut: the card says what the whole press did. */
  private pressed = 0;
  private readonly presses = new Map<string, {id: number; closedAt: number | null; removed: boolean; subSamples: number; byLabel: Record<string, number>; cutMm?: number; lastFeed?: string; rotaryStop?: string; aspiratedMm3: number; irrigatedMm3: number}>();
  /** Whether the hand's tool is being applied now: an open press. The press is checked and powered tick by tick, so the engine's latched
   * `active` flag stays off through it. */
  applying(slot: string) { return this.presses.get(slot)?.closedAt === null; }
  /** The latest press of the hand, by number. */
  pressOf(slot: string) { return this.presses.get(slot)?.id ?? null; }
  /** `applying`: the hand's tool is being applied. A press opens when it starts and closes when it ends. True when the card has to be said again. */
  press(slot: string, applying: boolean, now: number) {
    const press = this.presses.get(slot);
    if (applying) {
      if (press && press.closedAt === null) return false;
      this.presses.set(slot, {id: ++this.pressed, closedAt: null, removed: false, subSamples: 0, byLabel: {}, aspiratedMm3: 0, irrigatedMm3: 0});
      return true;
    }
    if (!press || press.closedAt !== null) return false;
    press.closedAt = now;
    const note = this.notes.get(slot);
    if (note?.pending) this.notes.set(slot, {...note, pending: false, text: sentence('Nothing happened: ' + note.nothing)});
    return true;
  }
  /** An effect row's note (`effectNote`), said of the press it belongs to. `subSampleMm3`: the volume of one removal sub-sample, when known; `regionName`: how the card names a region of `removedByLabel`; null (the unassisted display) says the volume alone.
   * `blade`: a press of the scalpel is said by how far its edge travelled while the engine reported it cutting, measured from the accepted moves and compared with no planned length. */
  takeEffect(slot: string, effect: EpisodeInputEffect, note: Note | null, now: number, subSampleMm3?: number, regionName: ((label: string) => string) | null = label => label, blade = false) {
    const press = this.presses.get(slot), applied = effect.operation === 'apply' || effect.operation === 'activate';
    const live = !!press && (press.closedAt === null || applied && now - press.closedAt < HandNotes.tailMs);
    if (!live) return this.take(slot, note, now);
    if (effect.thrustN !== undefined && effect.feedMmPerSecond !== undefined && effect.feedMmPerSecond > 0)
      press.lastFeed = `Last feed · ${effect.thrustN.toFixed(2)} N thrust · ${effect.feedMmPerSecond.toFixed(2)} mm/s.`;
    if ((effect.removedSubSamples ?? 0) > 0 || (effect.removedCells ?? 0) > 0) {
      press.rotaryStop = undefined;
      press.removed = true;
      press.subSamples += effect.removedSubSamples ?? 0;
      press.cutMm = (press.cutMm ?? 0) + (effect.movedMm ?? 0);
      for (const [label, n] of Object.entries(effect.removedByLabel ?? {})) press.byLabel[label] = (press.byLabel[label] ?? 0) + n;
    }
    const own = !!(effect.aspiratedMm3 || effect.irrigatedMm3);
    press.aspiratedMm3 += effect.aspiratedMm3 ?? 0;
    press.irrigatedMm3 += effect.irrigatedMm3 ?? 0;
    // A row that moved liquid says the press's total, not its own tick's.
    if (own && note) note = effectNote({...effect, aspiratedMm3: press.aspiratedMm3, irrigatedMm3: press.irrigatedMm3});
    if (!note) return false;
    // A single guard contact can be followed by many empty sweeps. Describe
    // the last specific stop since the last chip, never a bridge inferred from it.
    if (effect.operation === 'apply' && note.tone !== 'refused') {
      const code = effect.noRemovalReason ?? '', part = rotaryContact[code];
      if (code === 'NO_TISSUE_IN_CUTTING_REGION') press.rotaryStop = undefined;
      if (part && note.stop) {
        const check = code.includes('POST') ? 'roll' : code.includes('FOOT') ? 'the opening' : 'alignment';
        press.rotaryStop = `Stopped with the ${part}. Back off and check ${check}.`;
      }
      if (press.rotaryStop && (part || code === 'BELOW_CUTTING_LOAD' || code === 'NO_CUTTER_FEED'))
        note = {text: press.rotaryStop, tone: 'effect', stop: true};
    }
    const liquid = [press.aspiratedMm3 && `aspirated ${press.aspiratedMm3.toFixed(2)} mm³`, press.irrigatedMm3 && `irrigated ${press.irrigatedMm3.toFixed(2)} mm³`]
      .filter(Boolean).join(' · ');
    if (!press.removed && !liquid) {
      if (press.lastFeed && !note.admissionRefused && note.tone !== 'refused')
        return this.take(slot, {...note, text: `${press.lastFeed} ${note.text}`}, now);
      return this.take(slot, press.closedAt === null && note.idle ? {...note, pending: true, text: sentence('Nothing removed yet: ' + note.nothing)} : note, now);
    }
    if (!press.removed && (own || note.tone === 'effect' && !note.stop)) {
      const text = own ? note.text : sentence(liquid);
      return this.take(slot, {...note, text, cut: text}, now);
    }
    const mm3 = subSampleMm3 ? press.subSamples * subSampleMm3 : 0;
    const volume = (v: number) => v < .1 ? 'under 0.1' : v < 10 ? v.toFixed(1) : String(Math.round(v));
    // What the press took by region, largest first; nothing is listed on a stream that does not say (no `removedByLabel`) or for a total under 0.1 mm³.
    const regions = mm3 < .1 || !regionName ? '' : Object.entries(press.byLabel).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).map(([label, n]) => `${volume(n * subSampleMm3!)} ${regionName(label)}`).join(', ');
    const removed = !press.removed ? '' : mm3 ? `Removed ${mm3 < .1 ? '' : 'about '}${volume(mm3)} mm³${regions ? `: ${regions}` : ' of tissue'}.` : 'Removed tissue.';
    const cut = blade && (press.cutMm ?? 0) >= .5 ? `Cut along ${Math.round(press.cutMm!) || 1} mm.` : removed;
    const done = [cut, press.lastFeed, !own && liquid ? sentence(liquid) : ''].filter(Boolean).join(' ');
    const rest = (note.nothing ?? note.also ?? note.text).replace(/\.$/, '');
    const then = note.pastIt ? 'The cutter is now past it.' : !rest ? ''
      : own && !effect.electricalJ ? `${rest.charAt(0).toUpperCase()}${rest.slice(1)}.` : `Then ${rest.charAt(0).toLowerCase()}${rest.slice(1)}.`;
    return this.take(slot, {text: then ? `${done} ${then}` : done, tone: 'effect', cut: done}, now);
  }
  take(slot: string, note: Note | null, now: number) {
    if (!note) return false;
    const before = this.notes.get(slot), press = this.presses.get(slot);
    // A stop reported for the press that has just cut or moved liquid keeps that in front of it.
    if ((press?.removed || press?.aspiratedMm3 || press?.irrigatedMm3) && before?.cut && note.stop && (press.closedAt === null || now - press.closedAt < HandNotes.tailMs))
      note = {text: `${before.cut} Then ${note.text.charAt(0).toLowerCase()}${note.text.slice(1)}`, tone: 'effect', cut: before.cut, stop: true};
    this.notes.set(slot, {...note, at: now});
    return before?.text !== note.text || before?.tone !== note.tone || now - before.at >= HandNotes.fadeMs;
  }
  /** A native grasp can finish with purchase and then lose it under load. Keep the
   * original fade time. A later release or extraction has its own goal note. */
  reconcileGrasp(slot: string, hand: {held: boolean; grip: boolean}, now: number) {
    if (hand.held || hand.grip) return false;
    const note = this.get(slot, now);
    if (note?.took !== 'grasp') return false;
    this.notes.set(slot, {at: note.at, tone: 'none', text: 'Grip lost · nothing was grasped securely.'});
    return true;
  }
  get(slot: string, now: number): HandNote | null {
    const note = this.notes.get(slot);
    return note && now - note.at < HandNotes.fadeMs ? note : null;
  }
  /** Milliseconds until the newest note of any hand fades, or null when none is showing. */
  nextFade(now: number) {
    const times = [...this.notes.values()].map(note => note.at + HandNotes.fadeMs - now).filter(ms => ms > 0);
    return times.length ? Math.min(...times) : null;
  }
  clear() { this.notes.clear(); this.presses.clear(); }
}

/** A flap held through its exposure body is not in the hand's grip flags, so the closing stroke's note reads "nothing was grasped" until the stream's
 * exposure field names the holder; once it does, the note says what happened. */
export function noteForBodyHold(note: Note | null, heldBody: string | null): Note | null {
  if (!note || !heldBody || !note.missed) return note;
  return {text: note.missed === 'grasp' ? 'Grasp taken.' : 'Hold taken.', tone: 'effect', took: note.missed};
}

// --- changing a hand's tool: withdraw, then exchange ----------------------------------------------------------------------
export interface HandNow {instrument: string; inserted: boolean; active: boolean; grip: boolean; held: boolean; /** native: an instrument of this hand is left in the field */ placed?: boolean;
  /** the tissue's push on the instrument placed by this hand (POSE revision 3) */ placedReactionN?: number}
export interface GoalResult {ok: boolean; /** the engine's status for the goal; `cancelled` when something stopped it first. */ status: string; reason: string | null}
export interface ToolChangePort {
  hand(slot: EpisodeSlot): (HandNow & {position?: readonly number[]; quaternion?: readonly number[]}) | null;
  /** Send one goal and resolve when the engine has ended it. */
  send(goal: EpisodeGoal): Promise<GoalResult>;
  /** Resolve true when the hand's newest pose satisfies `ready`, false after `ms`. */
  whenHand(slot: EpisodeSlot, ready: (hand: HandNow) => boolean, ms: number): Promise<boolean>;
  /** The other hand, for the sentence that says what blocks a motion. */
  other?(slot: EpisodeSlot): {inserted: boolean; holding?: boolean} | undefined;
  /** The native world keeps an instrument it holds with (a retractor on tissue) in the field when its hand changes tool: the change
   * then needs no release and no withdrawal, and the instrument stays a hold of the world (a Python-engine episode refuses it). */
  keepsPlaced?: boolean;
  /** The instrument this hand left in the field and the pose it holds there (this client's memory of a change that left it). */
  placedLeft?(slot: EpisodeSlot): {instrument: string; pose: HandPose} | null;
  /** Remember (or, with null, forget) the instrument a hand left in the field. */
  rememberPlaced?(slot: EpisodeSlot, placed: {instrument: string; pose: HandPose} | null): void;
  /** Where the hand's tool was working, remembered before it is withdrawn (null: it was not in the field). */
  working?(slot: EpisodeSlot): HandPose | null;
  /** Bring the new tool to the PLACE where the old tool was working (`working`: only its position is a place; the old tool's pose is not reused), by the clearance query for
   * the NEW tool: its own shaft, its own way. A tool change never enters tissue: `options.noPress` asks for ways clear of soft tissue as well, and with none the new tool stays
   * withdrawn with the refusal and what is in the way. */
  bring?(slot: EpisodeSlot, working: HandPose | null, progress: (stage: BringStage, told?: BringTold) => void, options?: {noPress: boolean}): Promise<{ok: boolean; message: string | null}>;
}
/** What a Bring tells the card beside its stage (`changeText`). */
export interface BringTold {asking?: boolean; arriving?: readonly number[]}
export type ToolChangeStage = 'deactivating' | 'withdrawing' | 'exchanging' | BringStage;
const handLabel = (slot: string) => slot === 'left' ? 'left' : 'right';
/** The one-click sequence behind a tray button: switch off, withdraw if inserted, exchange, then bring the new tool to where the old
 * one was working. Every stop is told in words: a refusal names what blocked it and what to do, and a stop partway says where the
 * hand was left. */
export async function changeTool(port: ToolChangePort, slot: EpisodeSlot, to: string, progress: (stage: ToolChangeStage, told?: BringTold) => void,
  toolName: (id: string) => string = id => id): Promise<{ok: boolean; message: string | null}> {
  const now = port.hand(slot) as (HandNow & {position?: readonly number[]; quaternion?: readonly number[]}) | null;
  if (!now) return {ok: false, message: 'The hand state is not available yet.'};
  if (now.instrument === to) return {ok: true, message: null};
  const leaves = !!port.keepsPlaced && now.held && !now.grip;   // a placed hold: the instrument stays where it holds
  if (now.grip || (now.held && !leaves)) return {ok: false, message: 'Release the held tissue first (press G), then choose the tool.'};
  const mate = port.other?.(slot);
  const stopped = (result: GoalResult, motion: MotionKind, doing: string, left: string) => result.status === 'cancelled' || result.status === 'replaced' || result.status === 'superseded'
    ? `Stopped while ${doing}. ${left}` : `${refusalSentence(slot, motion, result.reason, mate)} ${left}`;
  // Where the old tool was working, for the new one (null: it was withdrawn already).
  const working = now.inserted ? port.working?.(slot) ?? null : null;
  // Choosing the instrument this hand left in the field takes it back: after the usual withdrawal the hand's tool changes to it and it is
  // placed where it holds (the engine picks it up within its pickup radius of that pose).
  const takeBack = !!port.keepsPlaced && !now.held ? port.placedLeft?.(slot) ?? null : null;
  const taking = takeBack && takeBack.instrument === to ? takeBack : null;
  if (leaves) {
    // The instrument stays in the field holding what it holds; the hand changes tool without releasing or withdrawing it.
    progress('exchanging');
    const left = {instrument: now.instrument, pose: {position: [...(now.position ?? [0, 0, 0])] as Vec3, quaternion: [...(now.quaternion ?? [0, 0, 0, 1])] as HandPose['quaternion']}};
    const swapped = await port.send({kind: 'exchange', slot, instrument: to});
    if (!swapped.ok) return {ok: false, message: stopped(swapped, 'exchange', 'exchanging', `The ${handLabel(slot)} hand still holds the ${toolName(now.instrument)}.`)};
    if (await port.whenHand(slot, hand => !!hand.placed, 1500)) port.rememberPlaced?.(slot, left);
    if (port.bring) {
      const brought = await port.bring(slot, working, progress, {noPress: true});
      return {ok: true, message: brought.ok ? null : `${brought.message ?? 'The new tool did not reach the working point.'} The ${toolName(to)} is in the ${handLabel(slot)} hand; press F to try again.`};
    }
    return {ok: true, message: null};
  }
  if (now.active) {
    progress('deactivating');
    const off = await port.send({kind: 'deactivate', slot});
    if (!off.ok) return {ok: false, message: stopped(off, 'switch-off', 'switching off', `The ${handLabel(slot)} hand's tool is still on.`)};
  }
  if (port.hand(slot)?.inserted ?? now.inserted) {
    progress('withdrawing');
    const out = await port.send({kind: 'withdraw', slot});
    if (!out.ok) {
      // A withdrawal is retracted tick by tick: a refusal on the way leaves the hand partly out, and the card says how far.
      const at = port.hand(slot), back = at?.position && now.position ? Math.hypot(...at.position.map((v, i) => v - now.position![i])) : 0;
      return {ok: false, message: stopped(out, 'withdraw', 'withdrawing', back > 1
        ? `The ${toolName(now.instrument)} is partly withdrawn, ${back.toFixed(0)} mm back and still in the field.` : `The ${toolName(now.instrument)} has not moved and is still in the field.`)};
    }
    if (!await port.whenHand(slot, hand => !hand.inserted, 5000))
      return {ok: false, message: `The withdrawal finished but the ${handLabel(slot)} hand still reads as inserted. Choose the tool again.`};
  }
  progress('exchanging');
  const swapped = await port.send({kind: 'exchange', slot, instrument: to});
  if (!swapped.ok) return {ok: false, message: stopped(swapped, 'exchange', 'exchanging', `The ${handLabel(slot)} hand is withdrawn and still holds the ${toolName(now.instrument)}.`)};
  if (taking) {
    const placed = await port.send({kind: 'place', slot, pose: {position: [...taking.pose.position] as Vec3, quaternion: [...taking.pose.quaternion] as HandPose['quaternion']}});
    if (placed.ok && await port.whenHand(slot, hand => !hand.placed, 1500)) port.rememberPlaced?.(slot, null);
    return {ok: true, message: placed.ok ? null : `The ${toolName(to)} is in the ${handLabel(slot)} hand but did not reach the instrument left in the field (${plainReason(placed.reason)}).`};
  }
  if (port.bring) {
    const brought = await port.bring(slot, working, progress, {noPress: true});
    // The exchange succeeded either way; a failed bring says where the new tool is and that F tries again.
    return {ok: true, message: brought.ok ? null : `${brought.message ?? 'The new tool did not reach the working point.'} The ${toolName(to)} is in the ${handLabel(slot)} hand; press F to try again.`};
  }
  return {ok: true, message: null};
}

// --- two hands: why a motion is refused, in words a surgeon reads, with what to do ---------------------------------------
const handWord = (slot: string) => slot === 'left' ? 'left' : 'right';
const otherSlot = (slot: string) => slot === 'left' ? 'right' : 'left';
export type MotionKind = 'withdraw' | 'exchange' | 'place' | 'move' | 'switch-off';
const motionWords: Record<MotionKind, string> = {withdraw: 'withdraw', exchange: 'change tools', place: 'move outside the head', move: 'reach the working point',
  'switch-off': 'switch off'};
/** One sentence for a hand's refusal and, when the engine's reason has one, the remedy. `TOOL_COLLISION:<hand>` is the engine's
 * pair guard (surgical_engine.py, swept shaft against the other instrument at its current pose): a geometry law, so the remedy is
 * to withdraw that other hand first. Everything else keeps the engine's words, cleaned up. */
export function refusalSentence(slot: string, motion: MotionKind, reason: string | null | undefined, other?: {inserted: boolean; holding?: boolean}): string {
  const text = (reason ?? '').trim().replace(/^QUANTUM_CONTROL_(?:REJECTED|REFUSED):(?:left|right):\s*/, '');
  const name = handWord(slot), mate = otherSlot(slot);
  const collision = /^TOOL_COLLISION:(left|right)$/.exec(text);
  if (collision) {
    const hit = collision[1];
    // A hand that holds tissue cannot simply be withdrawn: it is released first (G), then withdrawn.
    const first = other?.holding ? `Release the ${hit} hand's hold (choose it, press G), withdraw it` : `Withdraw the ${hit} hand first (choose it, then Withdraw)`;
    if (other?.holding) return motion === 'withdraw'
      ? `The ${name} instrument cannot be withdrawn: its path out crosses the ${hit} instrument, which holds tissue. ${first}, then the ${name} hand.`
      : `The ${name} instrument cannot ${motion === 'exchange' ? 'be changed' : 'get there'}: its path crosses the ${hit} instrument, which holds tissue. ${first}, then try again.`;
    return motion === 'withdraw'
      ? `The ${name} instrument cannot be withdrawn: its path out crosses the ${hit} instrument. Withdraw the ${hit} hand first (choose it, then Withdraw), then the ${name} hand.`
      : `The ${name} instrument cannot ${motion === 'exchange' ? 'be changed' : 'get there'}: its path crosses the ${hit} instrument. Withdraw the ${hit} hand first (choose it, then Withdraw), or move it clear, then try again.`;
  }
  // The native world has no sweep guard: a hand held at contact by its force cap is stopped after a moment (use-surgical `stallLimits`).
  if (/^CONTACT_FORCE_LIMIT\b/.test(text)) return `The ${name} instrument stopped against something in its way${other?.inserted ? `; the ${mate} instrument may be what it met` : ''}. Steer it clear by hand${other?.inserted ? ` or move the ${mate} instrument away` : ''}, then press F.`;
  if (/^RELEASE_BEFORE_WITHDRAWAL\b/.test(text)) return `The ${name} hand still holds tissue. Release it (press G) first, then ${motionWords[motion]}.`;
  const inside = /^PLACE_OCCUPIED: (.+)$/.exec(text)?.[1];
  if (inside) return `The ${name} instrument does not fit on the way there: it would start inside ${inside}. Point at another place and press F.`;
  if (/^OPERATIVE_EXTERIOR_(REQUIRED|OCCUPIED)\b/.test(text))
    return `The ${name} instrument has no clear way in from outside the head${other?.inserted ? `; the ${mate} instrument may be in the way. Withdraw the ${mate} hand first` : '. Move it out with the Withdraw button first'}, then press F.`;
  if (/^CRANIAL_ACCESS_/.test(text)) return `The ${name} instrument cannot pass the bone opening at that angle. Point the pointer at another place and press F, or steer it in by hand.`;
  return `The ${name} hand could not ${motionWords[motion]}: ${plainReason(reason)}.`;
}

// --- bringing a tool to the working point --------------------------------------------------------------------------------
export type Vec3 = [number, number, number];
export interface HandPose {position: Vec3; quaternion: [number, number, number, number]}
export type OpeningTargetKind = 'planned-incision' | 'burr-port' | 'kerf-course' | 'dural-seam';
export type WorkingSource = 'pointer' | 'last-tip' | 'other-tip' | 'prepared-site' | 'planned-opening' | 'registered-site' | OpeningTargetKind;
export const workingSourceText: Record<WorkingSource, string> = {pointer: 'pointed surface', 'last-tip': 'last tip', 'other-tip': 'other hand', 'prepared-site': 'prepared site', 'planned-opening': 'planned opening on the scalp', 'registered-site': 'registered cortex site',
  'planned-incision': 'planned incision', 'burr-port': 'burr port', 'kerf-course': 'start of the kerf course', 'dural-seam': 'start of the dural seam'};
export const bringLimits = {
  /** Bound the question and the entire sequence including retries, independently per hand. */
  siteMs: 3500,
  totalMs: 25000,
  /** A pointed Bring taken to a registered site farther than this from the pointed place says so on the card (about the 1 mm grid; chosen, not measured). */
  saidOffsetMm: 1,
  /** The stand-off: the tip stops this far short of the working point along its approach. */
  standoffMm: 4,
  /** A hand that was never in the field leans toward its own side by this much from the prepared approach axis. */
  tiltDeg: 20,
  /** Distances behind the stand-off tried for the exterior placement, shortest first. The engine requires the whole instrument
   * above the entry surface; a refusal for that reason goes to the next one. */
  exteriorMm: [30, 50, 80, 120, 170, 220],
  /** A tool set down nearer than that starts this far outside the edge of the picture, and never nearer the stand-off than `startMinMm`
   * (`arrivalStart`). */
  startOutsideMm: 1.5,
  startMinMm: 5,
  /** One placement may not be longer than the engine's path limit (250 mm; the harness hops at 200). */
  hopMm: 200,
  /** The engine's steering speed cap, which the move runs at. */
  speedMmPerSecond: 15,
  /** The accepted tip counts as at the stand-off within this. */
  reachedMm: 1.5,
  /** The working point taken from another instrument's tip (the other hand, the prepared site) is shifted this far toward the hand's own
   * side, so the two tools do not meet at one point (a closing stroke there hit the other instrument: TOOL_COLLISION). */
  separationMm: 12,
  /** On a start that answers the engine's working-site query, the site is at least this far from the other hand's tip. */
  siteSeparationMm: 6,
};
const vec = (v: readonly number[]) => new Vector3(v[0], v[1], v[2]);
const arr = (v: Vector3): Vec3 => [v.x, v.y, v.z];
const unit = (v: readonly number[]): Vec3 | null => { const n = Math.hypot(v[0], v[1], v[2]); return n > 1e-9 ? [v[0] / n, v[1] / n, v[2] / n] : null; };
const quat = (q: readonly number[]) => new Quaternion(q[0], q[1], q[2], q[3]).normalize();
/** The shaft direction (toward the tip) of a pose: the tool's +z. */
export const shaftAxis = (pose: {quaternion: readonly number[]}): Vec3 => arr(new Vector3(0, 0, 1).applyQuaternion(quat(pose.quaternion)));
/** The orientation whose shaft points along `axis`, keeping the roll of `roll` (the shortest turn from it). */
export function orientAlong(axis: readonly number[], roll?: readonly number[] | null): HandPose['quaternion'] {
  const base = roll ? quat(roll) : new Quaternion();
  const turn = new Quaternion().setFromUnitVectors(new Vector3(0, 0, 1).applyQuaternion(base).normalize(), vec(axis).normalize());
  return turn.multiply(base).normalize().toArray() as HandPose['quaternion'];
}

export interface Approach {axis: Vec3; quaternion: HandPose['quaternion']; source: 'last-in-field' | 'prepared'}
/** The direction a hand approaches the working point along. A hand that has been in the field keeps the pose it had there. A
 * hand that never was takes the prepared approach (the right hand's baseline shaft, else the inward exterior normal) tilted
 * toward its own side by `bringLimits.tiltDeg` about the lateral axis perpendicular to it, so the two shafts do not coincide.
 * Left leans toward -x, right toward +x, the way the engine parks them. RAS millimetres; null when nothing declares one. */
export function approachFor(slot: string, memory: {last?: HandPose | null; baseline?: HandPose | null; outward?: readonly number[] | null}): Approach | null {
  if (memory.last) return {axis: shaftAxis(memory.last), quaternion: [...memory.last.quaternion] as HandPose['quaternion'], source: 'last-in-field'};
  const base = memory.baseline ? shaftAxis(memory.baseline) : memory.outward ? unit(memory.outward.map(v => -v)) : null;
  if (!base) return null;
  const axis = vec(base).normalize();
  let lateral = new Vector3(1, 0, 0).addScaledVector(axis, -axis.x);
  if (lateral.lengthSq() < 1e-6) lateral = new Vector3(0, 1, 0).addScaledVector(axis, -axis.y);
  lateral.normalize();
  const side = slot === 'left' ? -1 : 1, rad = bringLimits.tiltDeg * Math.PI / 180;
  const tilted = axis.clone().multiplyScalar(Math.cos(rad)).addScaledVector(lateral, -side * Math.sin(rad)).normalize();
  return {axis: arr(tilted), quaternion: orientAlong(arr(tilted), memory.baseline?.quaternion ?? null), source: 'prepared'};
}

export interface WorkingPointMemory {
  /** The surface point under the pointer in the 3D field (viewer picking), or null. */
  pointer?: readonly number[] | null;
  /** This hand's last accepted pose while it was in the field. */
  last?: HandPose | null;
  other?: {inserted: boolean; position: readonly number[]} | null;
  /** The prepared start's site: the right hand's pose at the baseline. */
  site?: HandPose | null;
  /** An intact head's planned opening on the scalp surface: the working point while nothing else is defined (it comes before the parked hand). */
  planned?: readonly number[] | null;
}
/** The planned opening on the scalp surface of an intact start: the plan's pilot site, lifted outward and projected back onto the displayed
 * surface along the inward axis. Null while the viewer measures no surface (the hand's own parked pose is then the only site). */
export function plannedOpeningSite(plan: {pilotCenterRasMm?: readonly number[]} | null | undefined, outward: readonly number[] | null | undefined,
  surface: (from: Vec3, axis: Vec3) => Vec3 | null): Vec3 | null {
  const centre = plan?.pilotCenterRasMm, n = outward ? unit(outward) : null;
  if (!centre || centre.length !== 3 || !centre.every(Number.isFinite) || !n) return null;
  const lifted = centre.map((v, i) => v + n[i] * 30) as Vec3;
  return surface(lifted, n.map(v => -v) as Vec3);
}
/** The working point, in the order: pointer, this hand's last tip, the other hand's tip, the planned opening, the prepared site. */
export function workingPoint(memory: WorkingPointMemory): {point: Vec3; source: WorkingSource} | null {
  if (memory.pointer && memory.pointer.length === 3 && memory.pointer.every(Number.isFinite)) return {point: [...memory.pointer] as Vec3, source: 'pointer'};
  if (memory.last) return {point: [...memory.last.position] as Vec3, source: 'last-tip'};
  if (memory.other?.inserted) return {point: [...memory.other.position] as Vec3, source: 'other-tip'};
  if (memory.planned && memory.planned.length === 3) return {point: [...memory.planned] as Vec3, source: 'planned-opening'};
  if (memory.site) return {point: [...memory.site.position] as Vec3, source: 'prepared-site'};
  return null;
}
/** The pose a few millimetres clear of the working point along the approach (tip short of it by `standoffMm`). */
export function standoffPose(point: readonly number[], approach: Pick<Approach, 'axis' | 'quaternion'>, standoffMm = bringLimits.standoffMm): HandPose {
  return {position: arr(vec(point).addScaledVector(vec(approach.axis), -standoffMm)), quaternion: [...approach.quaternion] as HandPose['quaternion']};
}
/** The exterior placement `lengthMm` behind the stand-off on the approach line, same orientation: the straight move from it to the
 * stand-off follows the approach. */
export function exteriorPlacement(standoff: HandPose, lengthMm: number): HandPose {
  return {position: arr(vec(standoff.position).addScaledVector(vec(shaftAxis(standoff)), -lengthMm)), quaternion: [...standoff.quaternion] as HandPose['quaternion']};
}
/** How far behind the stand-off, along the way in, the tip first leaves the picture (mm); null when it starts outside or never leaves
 * within `maxMm`. A straight way crosses the edge of the view once. */
export function leavesPicture(view: FieldView, standoff: HandPose, maxMm = bringLimits.exteriorMm[0]): number | null {
  const basis = microscopeBasis(view.camera), {width, height} = view.pane, back = vec(shaftAxis(standoff)).negate();
  if (!basis) return null;
  const inside = (mm: number) => {
    const at = projectToPane(basis, vec(standoff.position).addScaledVector(back, mm).toArray(), fovOf(view), width, height);
    return !!at && at[0] >= 0 && at[0] <= width && at[1] >= 0 && at[1] <= height;
  };
  if (!inside(0) || inside(maxMm)) return null;
  let near = 0, far = maxMm;
  while (far - near > .05) { const mid = (near + far) / 2; if (inside(mid)) near = mid; else far = mid; }
  return far;
}
/** Where a tool is set down when the engine says the way from the usual start is open (`BringPlan.openStartMm`): just outside the picture,
 * so it comes into view at once and is still seen to arrive. Null: the usual start. What is left out touches nothing (the engine's own
 * strict sweep), the placement is refused inside anything as before, and the move in is the same move. */
export function arrivalStart(plan: Pick<BringPlan, 'standoff' | 'openStartMm'>, view: FieldView | null | undefined): number | null {
  if (plan.openStartMm === undefined || !view) return null;
  const edge = leavesPicture(view, plan.standoff);
  const start = edge === null ? null : Math.max(edge + bringLimits.startOutsideMm, plan.openStartMm, bringLimits.startMinMm);
  return start !== null && start < bringLimits.exteriorMm[0] ? start : null;
}
/** Placements of at most `hopMm` from `from` to `to`, the last being `to` (the engine refuses a longer path). */
export function placementHops(from: readonly number[], to: HandPose, hopMm = bringLimits.hopMm): HandPose[] {
  const gap = vec(to.position).distanceTo(vec(from));
  const n = Math.max(1, Math.ceil(gap / hopMm - 1e-9));
  return Array.from({length: n}, (_, i) => i === n - 1 ? to
    : {position: arr(vec(from).lerp(vec(to.position), (i + 1) / n)), quaternion: [...to.quaternion] as HandPose['quaternion']});
}
/** The mm the accepted tip is from the stand-off. */
export const standoffGap = (accepted: readonly number[], standoff: HandPose) => vec(accepted).distanceTo(vec(standoff.position));

export interface BringPlan {
  source: WorkingSource;
  /** The user pointed at this place for this Bring (the pointer was used), whichever kind of site answered: a pointed Bring that stops at contact stays where it met the tissue. */
  pointed?: boolean;
  /** Registered sites only: how far the site taken lies from the point the engine was asked about, mm. */
  offsetMm?: number;
  bore?: {followed: boolean; offsetMm: number; reason?: string};
  approach: Approach['source'];
  point: Vec3;
  standoff: HandPose;
  /** Whether the instrument's proximal shaft and handle keep the centre of the operative field clear from the camera
   * (`clearanceRule`); null when no camera was given to judge it. */
  clear: boolean | null;
  /** The worst clearance of the shaft, as a fraction of the pane height (negative: inside the central region). */
  marginFraction: number | null;
  /** Degrees from the approach the hand would otherwise have taken. */
  deviationDeg: number;
  /** The engine's estimate of vessel voxels on the site's axis, told on the card by the native world (it does not move the site there); absent elsewhere. */
  vesselVoxels?: number;
  /** The region or instrument the native world found under the pointed place when no registered site was offered (W1): scalp, bone, dura, cortex, the wall
   * or floor of a cut, an instrument left in the field. */
  surface?: string;
  /** Soft regions (brain, tumour, scalp) the way presses aside because no way is clear of them: the contact law, not the plan, decides how far the tool gets. */
  yielding?: string[];
  /** A hand already in the field whose straight way to the stand-off is blocked by another tool, while the way down the corridor is clear (native world): it is
   * drawn out first and comes in from outside (`bringToStandoff`). */
  viaExterior?: boolean;
  /** A hand already in the field whose straight way would touch tissue (a blade on it would cut it): drawn back this far along its shaft, taken over, and let
   * down along the new approach. */
  liftMm?: number;
  /** The engine's strict sweep of this way from the usual start: how near the stand-off the tool may be set down with nothing passed over
   * (`physics_clearance.open_start`). Absent: not known, or something is met early. */
  openStartMm?: number;
  /** Where that hand stood in the engine when its way was found: what the desktop last received can be seconds older, and still in the cut. */
  liftFrom?: HandPose;
}

// --- G1: an approach that keeps the field visible -------------------------------------------------------------------------------
/** The rule for the approach of a brought hand, seen from the operative camera (December 13). The instrument behind the tip is sampled every
 * `stepMm` from `shaftFromMm` to `handleToMm` (the distal `shaftFromMm` is the working part and may cross the centre: it is what the user
 * steers). Each sample is a disc in the image of the half-width of the shaft (`shaftHalfWidthMm` up to `shaftToMm`) or the handle
 * (`handleHalfWidthMm` beyond), at its own depth, so a near handle is large. The approach keeps the centre clear when every such disc lies
 * outside the central region: a disc of `centreRadiusFraction` of the pane height around the working point's image. A sample behind the
 * camera is not drawn and counts as clear. Candidates are the default approach and cones about the prepared axis of `tiltsDeg` at every
 * `azimuthStepDeg`; the engine admits or refuses each sweep. */
export const clearanceRule = {
  shaftFromMm: 35,
  shaftToMm: 80,
  handleToMm: 190,
  stepMm: 5,
  shaftHalfWidthMm: 2.5,
  handleHalfWidthMm: 9,
  centreRadiusFraction: 0.2,
  tiltsDeg: [10, 20, 30, 40, 50],
  azimuthStepDeg: 30,
  /** A candidate whose shaft lies within this of the other hand's shaft is skipped (the two shafts must not coincide). */
  minSeparationDeg: 20,
  /** Candidates whose handle falls on the side of the image away from the hand are ranked this many degrees worse. */
  wrongSideDeg: 15,
  /** At most this many approaches are tried before the best admitted one is taken: the best ranked ones, and the default approach always last (the
   * engine refused steeper ones on a start whose retained tissue stands in the way; every refused sweep costs a withdrawal). */
  maxTries: 3,
  /** An approach the engine refused is not tried again for a working point within this distance (mm) and axis within `avoidDeg` of it. */
  avoidMm: 25, avoidDeg: 8,
};
export interface FieldView {
  camera: {position: number[]; target: number[]; up: number[]; verticalFovDeg?: number; fovDeg?: number};
  pane: {width: number; height: number};
}
const fovOf = (view: FieldView) => view.camera.verticalFovDeg ?? view.camera.fovDeg ?? 0;
/** How far the instrument along `axis` (tip at `point`, shaft toward the tip) stays out of the central region of the image. */
export function shaftClearance(view: FieldView, point: readonly number[], axis: readonly number[]): {clear: boolean; marginFraction: number; handleDx: number | null} {
  const basis = microscopeBasis(view.camera), fov = fovOf(view), {width, height} = view.pane;
  const at = basis && projectToPane(basis, point, fov, width, height);
  if (!basis || !at) return {clear: true, marginFraction: Infinity, handleDx: null};
  const radius = clearanceRule.centreRadiusFraction * height, direction = vec(axis).normalize();
  let margin = Infinity, handleDx: number | null = null;
  for (let s = clearanceRule.shaftFromMm; s <= clearanceRule.handleToMm + 1e-9; s += clearanceRule.stepMm) {
    const sample = vec(point).addScaledVector(direction, -s);
    const depth = sample.clone().sub(basis.position).dot(basis.forward);
    if (!(depth > 1)) continue;
    const pixel = projectToPane(basis, sample.toArray(), fov, width, height);
    if (!pixel) continue;
    const scale = (height / 2) / Math.tan(fov * Math.PI / 360) / depth;
    const half = (s <= clearanceRule.shaftToMm ? clearanceRule.shaftHalfWidthMm : clearanceRule.handleHalfWidthMm) * scale;
    margin = Math.min(margin, Math.hypot(pixel[0] - at[0], pixel[1] - at[1]) - half - radius);
    if (s >= 120 && handleDx === null) handleDx = pixel[0] - at[0];
  }
  return {clear: margin >= 0, marginFraction: Number.isFinite(margin) ? margin / height : Infinity, handleDx};
}
export interface RankedApproach extends Approach {clear: boolean | null; marginFraction: number | null; deviationDeg: number; isDefault?: boolean}
const angleBetween = (a: readonly number[], b: readonly number[]) => Math.acos(Math.max(-1, Math.min(1, vec(a).normalize().dot(vec(b).normalize())))) * 180 / Math.PI;
/** The approaches to try for a hand, best first: those that keep the centre clear (nearest the default approach first, the hand's own side
 * preferred), then the rest by how much of the centre they leave clear. Without a camera the default alone. `other` is the other hand's
 * shaft axis when it is in the field. */
export function rankApproaches(slot: string, memory: {last?: HandPose | null; baseline?: HandPose | null; outward?: readonly number[] | null},
  point: readonly number[], view?: FieldView | null, other?: readonly number[] | null): RankedApproach[] {
  const base = approachFor(slot, memory);
  if (!base) return [];
  const standard: RankedApproach = {...base, clear: null, marginFraction: null, deviationDeg: 0, isDefault: true};
  if (!view || !microscopeBasis(view.camera) || !(view.pane.width > 0 && view.pane.height > 0)) return [standard];
  const prepared = memory.baseline ? shaftAxis(memory.baseline) : memory.outward ? unit(memory.outward.map(v => -v)) : base.axis;
  const root = vec(prepared ?? base.axis).normalize();
  const e1 = new Vector3(1, 0, 0).addScaledVector(root, -root.x);
  if (e1.lengthSq() < 1e-6) e1.set(0, 1, 0).addScaledVector(root, -root.y);
  e1.normalize();
  const e2 = new Vector3().crossVectors(root, e1).normalize();
  const roll = memory.last?.quaternion ?? memory.baseline?.quaternion ?? null;
  const axes: Vec3[] = [base.axis];
  for (const tilt of clearanceRule.tiltsDeg) for (let az = 0; az < 360; az += clearanceRule.azimuthStepDeg) {
    const a = az * Math.PI / 180, t = tilt * Math.PI / 180;
    axes.push(arr(root.clone().multiplyScalar(Math.cos(t)).addScaledVector(e1, Math.sin(t) * Math.cos(a)).addScaledVector(e2, Math.sin(t) * Math.sin(a)).normalize()));
  }
  const own = slot === 'left' ? -1 : 1;
  const rows = axes.map((axis, index) => {
    const clearance = shaftClearance(view, point, axis), deviation = index === 0 ? 0 : angleBetween(axis, base.axis);
    const wrongSide = clearance.handleDx !== null && clearance.handleDx * own < 0 ? clearanceRule.wrongSideDeg : 0;
    return {index, axis, clearance, deviation, key: deviation + wrongSide};
  }).filter(row => row.index === 0 || !other || angleBetween(row.axis, other) >= clearanceRule.minSeparationDeg);
  const clear = rows.filter(row => row.clearance.clear).sort((a, b) => a.key - b.key);
  const rest = rows.filter(row => !row.clearance.clear).sort((a, b) => b.clearance.marginFraction - a.clearance.marginFraction);
  return [...clear, ...rest].map(row => ({axis: row.axis, quaternion: row.index === 0 ? [...base.quaternion] as HandPose['quaternion'] : orientAlong(row.axis, roll),
    source: base.source, clear: row.clearance.clear, marginFraction: row.clearance.marginFraction, deviationDeg: row.deviation, isDefault: row.index === 0}));
}

/** How a drawn instrument is sampled for `fillsView`: a section every `stepMm` behind its tip, as wide as the shaft or the handle is drawn. */
const drawnSectionRule = {fromMm: 0, toMm: 190, stepMm: 5, shaftToMm: 80, shaftHalfWidthMm: 2.5, handleHalfWidthMm: 9};
type DrawnHand = {tip: readonly number[]; axis: readonly number[]};
/** The sections of a drawn instrument in front of the camera: image centre and half-width in pixels. */
function* drawnSections(view: FieldView, hand: DrawnHand, basis: NonNullable<ReturnType<typeof microscopeBasis>>) {
  const fov = fovOf(view), {width, height} = view.pane, direction = vec(hand.axis).normalize();
  for (let s = drawnSectionRule.fromMm; s <= drawnSectionRule.toMm + 1e-9; s += drawnSectionRule.stepMm) {
    const sample = vec(hand.tip).addScaledVector(direction, -s);
    const depth = sample.clone().sub(basis.position).dot(basis.forward);
    if (!(depth > 1)) continue;
    const pixel = projectToPane(basis, sample.toArray(), fov, width, height);
    if (pixel) yield {pixel, half: (s <= drawnSectionRule.shaftToMm ? drawnSectionRule.shaftHalfWidthMm : drawnSectionRule.handleHalfWidthMm) * (height / 2) / Math.tan(fov * Math.PI / 360) / depth};
  }
}
/** Whether an instrument is so near the camera that one section of it covers half the pane's height or more: a camera flight passing it would show
 * its body and nothing of the field. */
export function fillsView(view: FieldView, hand: DrawnHand): boolean {
  const basis = microscopeBasis(view.camera), {width, height} = view.pane;
  if (!basis || !(height > 0)) return false;
  for (const {pixel, half} of drawnSections(view, hand, basis))
    if (half > .25 * height && pixel[0] > -half && pixel[0] < width + half && pixel[1] > -half && pixel[1] < height + half) return true;
  return false;
}

/** Where a hand's tool goes and along what: null (with the words why) when nothing says. Pure; the hook sends the goals. `alternatives`
 * are the other approaches to try, in order, when the engine refuses the first (G1: `rankApproaches`), each built when asked; `plan` is the first. */
export function planBring(slot: string, memory: WorkingPointMemory & {baseline?: HandPose | null; outward?: readonly number[] | null;
  /** The displayed surface ahead of a point along an axis (the viewer's read-only probe), or null. */ surface?: (from: Vec3, axis: Vec3) => Vec3 | null;
  /** The operative camera and pane, to keep the centre of the field clear. */ view?: FieldView | null;
  /** The other hand's shaft axis while it is in the field. */ otherAxis?: readonly number[] | null;
  /** Approaches the engine refused earlier in this session (their axis and working point): skipped near the same point. */ avoid?: ReadonlyArray<{axis: readonly number[]; point: readonly number[]}>;
  /** The approach this hand was last admitted along (axis and working point): tried first near the same point, with no search. */ admitted?: {axis: readonly number[]; point: readonly number[]} | null;
  /** The hand is already in the field: it keeps its own approach (a new aim from inside risks the tissue), so there is no search. */ inserted?: boolean}):
  {ok: true; plan: BringPlan; alternatives: Array<() => BringPlan>} | {ok: false; message: string} {
  const target = workingPoint(memory);
  if (!target) return {ok: false, message: `The ${handWord(slot)} hand has no working point yet. Point at the field and press F, or move the other hand into it first.`};
  const ranked0 = rankApproaches(slot, {last: memory.last, baseline: memory.baseline, outward: memory.outward}, target.point, memory.inserted ? null : memory.view, memory.otherAxis);
  // A hand that was admitted along an approach near this point goes first along it again, without a search.
  const near = memory.admitted && vec(memory.admitted.point).distanceTo(vec(target.point)) <= clearanceRule.avoidMm ? memory.admitted : null;
  const roll0 = memory.last?.quaternion ?? memory.baseline?.quaternion ?? null;
  const known: RankedApproach | null = near && ranked0.length ? (() => {
    const axis = unit(near.axis);
    const clearance = axis && memory.view ? shaftClearance(memory.view, target.point, axis) : null;
    return axis ? {axis, quaternion: orientAlong(axis, roll0), source: ranked0[0].source, clear: clearance ? clearance.clear : null, marginFraction: clearance ? clearance.marginFraction : null,
      deviationDeg: 0, isDefault: true} : null;
  })() : null;
  const ranked = known ? [known, ...ranked0.filter(r => !r.isDefault && angleBetween(r.axis, known.axis) > 1)] : ranked0;
  const avoided = (r: RankedApproach) => !r.isDefault && (memory.avoid ?? []).some(a => vec(a.point).distanceTo(vec(target.point)) <= clearanceRule.avoidMm && angleBetween(a.axis, r.axis) <= clearanceRule.avoidDeg);
  const ordered = ranked.filter(r => !avoided(r));
  // The best ranked approaches, then the default one last, so a start that refuses the steeper ones still gets the approach that always worked.
  const standardRow = ordered.find(r => r.isDefault) ?? ranked.find(r => r.isDefault);
  const head = (memory.inserted || known ? ordered.slice(0, 1) : ordered).slice(0, clearanceRule.maxTries - 1);
  const list: RankedApproach[] = (memory.inserted || known) ? head : standardRow && !head.includes(standardRow) ? [...head, standardRow] : head;
  if (!list.length) return {ok: false, message: `This prepared start declares no approach direction for the ${handWord(slot)} hand. Steer it in by hand.`};
  // The viewer's surface probe is a raycast: only the approach tried first is probed now, the others when (and if) the engine refuses it.
  const build = (approach: RankedApproach): BringPlan => {
    let point = target.point;
    if (target.source === 'other-tip' || target.source === 'prepared-site') {
      const axis = vec(approach.axis);
      let lateral = new Vector3(1, 0, 0).addScaledVector(axis, -axis.x);
      if (lateral.lengthSq() < 1e-6) lateral = new Vector3(0, 1, 0).addScaledVector(axis, -axis.y);
      point = arr(vec(point).addScaledVector(lateral.normalize(), (slot === 'left' ? -1 : 1) * bringLimits.separationMm));
    }
    // A tip is not the working point, the tissue under it is: the stand-off is `standoffMm` clear of that surface, so the tip need not have been
    // clear (a cutting tip is in the cut) and bringing again, or changing tools again, does not back off further each time.
    if (target.source !== 'pointer') point = memory.surface?.(point, approach.axis) ?? point;
    return {source: target.source, approach: approach.source, point, standoff: standoffPose(point, approach), clear: approach.clear, marginFraction: approach.marginFraction,
      deviationDeg: approach.deviationDeg};
  };
  return {ok: true, plan: build(list[0]), alternatives: list.slice(1).map(approach => () => build(approach))};
}

/** The engine's answer to "where can a tool work here" (desktop_bridge.sandbox_working_site): a registered pial site and the approach axis, the corridor's
 * own outward axis (leaning away from the other hand's tip when it is in the opening). The tool comes in along that axis (the engine's own approach,
 * tests/test_surgical_episode_tool_matrix.py `_approach`), stops `standoffMm` clear and takes a hold with the short closing stroke along it. No
 * clearance search and no sideways offset: both landed outside what a narrow dural opening admits. */
export interface EngineSite {openStartMm?: number; siteRasMm: readonly number[]; outwardRasUnit: readonly number[]; approachRasUnit?: readonly number[]; surface?: string; standoffMm?: number; touchBackMm?: number}
export function siteBringPlan(site: EngineSite, roll: readonly number[] | null | undefined, source: WorkingSource = 'registered-site'): BringPlan | null {
  const axis = unit((site.approachRasUnit ?? site.outwardRasUnit ?? []).map(v => -v));
  if (!axis || site.siteRasMm.length !== 3 || !site.siteRasMm.every(Number.isFinite)) return null;
  const approach: Approach = {axis, quaternion: orientAlong(axis, roll ?? null), source: 'prepared'};
  const point = [...site.siteRasMm] as Vec3;
  // The engine's stand-off: 4 mm, and farther back where the way first touches soft tissue (the tool stops there, it is not driven in).
  const standoffMm = Number.isFinite(site.standoffMm) && (site.standoffMm ?? 0) > 0 ? site.standoffMm! : bringLimits.standoffMm;
  return {source, approach: approach.source, point, standoff: standoffPose(point, approach, standoffMm), clear: null, marginFraction: null, deviationDeg: 0};
}

/** The arguments of the engine's working-site question. On the native world the choice of site is the world's own (`physics_clearance`): the nearest
 * registered site from which this hand's tool has a clear approach given every other tool in the field now, so no separation from the other tip is
 * asked and the hand's own roll goes with the question. The Python engine keeps its fixed rule (6 mm from the other tip, leaning away). */
export function siteQuestion(native: boolean, slot: string, point: readonly number[], other: {inserted: boolean; position: readonly number[]} | null | undefined,
  roll: readonly number[] | null | undefined, noPress = false): {pointRasMm: number[]; avoidRasMm?: number[]; minSeparationMm?: number; slot?: string; rollQuaternion?: number[]; noPress?: boolean} {
  if (native) return {pointRasMm: [...point], slot, ...(roll ? {rollQuaternion: [...roll]} : {}), ...(noPress ? {noPress: true} : {})};
  return {pointRasMm: [...point], ...(other?.inserted ? {avoidRasMm: [...other.position], minSeparationMm: bringLimits.siteSeparationMm} : {})};
}
/** What the engine's answer means for a bring: a plan, or the sentence for a hand that cannot be brought (the control says it on the card and moves nothing),
 * or null where the Python engine's start answers a legacy refusal and the rules of `planBring` apply. Every refusal reaches the card with the engine's own reason;
 * the advice after it is chosen by the refusal's CODE, never by reading the sentence. */
export type SiteReply = (EngineSite & {status: 'site'; bore?: BringPlan['bore']; veinEstimateVoxels?: number; routeViaExterior?: boolean;
    routeLiftMm?: number; routeFrom?: {position: readonly number[]; quaternion: readonly number[]} | null; distanceFromPointMm?: number; yielding?: string[]})
  | ({status: 'refused'; reason: string} & Blocked);
type Blocked = {code: string; straightStopMm?: number; instrumentInTheWay?: {name: string; everyWay: boolean}};
/** The reason of a refusal in the unassisted display, by code: the engine's own sentence can name a structure that is not in view. Only another instrument is named. */
const plainRefusal = ({code, straightStopMm: stop, instrumentInTheWay: tool}: Blocked): string => ({
  NO_FACING_WAY: 'no way in faces that surface', NO_SURFACE: 'no surface was found at that place', OWN_INSTRUMENT: 'that place is on the tool itself',
} as Record<string, string>)[code] ?? `${tool?.everyWay ? `the ${tool.name} is in the way` : `something is in the way${tool ? `, in some directions the ${tool.name}` : ''}`}${
  stop === undefined ? '' : `; straight in, the tool would stop ${stop < .5 ? 'just' : `${Math.round(stop)} mm`} short of the stand-off`}`;
/** The advice that follows a refusal's reason, by code (engine: desktop_bridge.sandbox_working_site, physics_clearance.Refusal). */
export const refusalAdvice = (code: string, slot: string): string | null => ({
  NO_CLEAR_APPROACH: `Move the ${otherSlot(slot)} instrument away or point at another place, then press F.`,   // the registered sites: the other tool is in the way
  SURFACE_BLOCKED: 'Point at another place, or move what is in the way, then press F.',
  NO_FACING_WAY: 'Point at another place, then press F.',
  NO_SURFACE: 'Point at a surface the field draws (tissue, not open space), then press F.',
  OWN_INSTRUMENT: `Point at the tissue, not at the ${handWord(slot)} hand's own instrument, then press F.`,
} as Record<string, string>)[code] ?? null;
/** The legacy refusals of the registered-site search: on the Python engine they leave the rules of `planBring`; the native world answers every pointed place itself, so
 * one of them there means its query was not available (no world yet). */
const registeredOnly = new Set(['NO_REGISTERED_PIA', 'CORTEX_NOT_EXPOSED', 'NO_SITE_NEAR']);
export function siteFailure(slot: string, message: string): {refused: string} {
  return {refused: `The engine could not be asked where the ${handWord(slot)} tool can work: ${message}. Try again; the tool has not moved.`};
}
export function siteOutcome(slot: string, reply: SiteReply | null | undefined, roll: readonly number[] | null | undefined, native = false, labels = true): {plan: BringPlan} | {refused: string} | null {
  if (reply?.status === 'refused') {
    const advice = refusalAdvice(reply.code, slot);
    if (advice) return {refused: `There is no clear way to the working point: ${labels ? reply.reason : plainRefusal(reply)}. ${advice}`};
    if (!native && registeredOnly.has(reply.code)) return null;
    if (native && registeredOnly.has(reply.code)) return {refused: `The physics world is not ready to say where the ${handWord(slot)} tool can work${labels ? ` (${reply.reason})` : ''}. Try again in a moment; the tool has not moved.`};
    return {refused: `The engine refused the working point${labels ? ` (${reply.code}): ${reply.reason}` : ''}. The ${handWord(slot)} tool has not moved.`};
  }
  if (native && !reply) return {refused: `The engine gave no answer to where the ${handWord(slot)} tool can work. Try again; the tool has not moved.`};
  if (reply?.status !== 'site') return null;
  const plan = siteBringPlan(reply, roll, reply.surface ? 'pointer' : 'registered-site');
  if (!plan) return null;
  // A registered site can lie beside the point asked for. A surface answer is the pointed place itself.
  if (reply.surface) plan.surface = reply.surface;
  else plan.offsetMm = reply.distanceFromPointMm;
  if (reply.bore) plan.bore = reply.bore;
  if (native && Number.isFinite(reply.openStartMm)) plan.openStartMm = reply.openStartMm;
  if (reply.yielding?.length) plan.yielding = reply.yielding;
  if (native && (reply.veinEstimateVoxels ?? 0) > 0) plan.vesselVoxels = reply.veinEstimateVoxels;
  if (native && reply.routeViaExterior) plan.viaExterior = true;
  if (native && (reply.routeLiftMm ?? 0) > 0) {
    plan.liftMm = reply.routeLiftMm;
    if (reply.routeFrom) plan.liftFrom = {position: arr(vec(reply.routeFrom.position)), quaternion: [...reply.routeFrom.quaternion] as HandPose['quaternion']};
  }
  return {plan};
}
/** What the card says on arriving at the working point: the distance of its pose reference from the point, and (native world) that the engine estimates a vessel on the way to it.
 * Without `labels` (the unassisted display) it says only what the user did and the distance: no tissue, no authored site, nothing that is not in view. */
export function arrivalText(plan: BringPlan, clearMm: number, labels = true): string {
  const {source, vesselVoxels, surface, yielding, bore} = plan;
  const offsetMm = plan.pointed ? plan.offsetMm : undefined;
  const vessel = labels && vesselVoxels ? ` · vessel estimated on the way to it (${vesselVoxels} voxels)` : '';
  // `offsetMm`: how far the registered site taken lies from the place the user pointed at. Past about one grid cell the tool is not at that place.
  if ((offsetMm ?? 0) > bringLimits.saidOffsetMm) return `Brought to ${labels ? 'the nearest registered site,' : 'a surface'} ${offsetMm!.toFixed(1)} mm from the place pointed at · steer to it by hand${vessel}`;
  // Said as what the last Bring did: the note outlives the arrival, and the tool may have moved on.
  const direction = bore?.followed ? 'parallel to the opening' : bore?.reason === 'not-facing' ? 'opening direction does not face the surface' : 'opening direction blocked';
  const note = bore ? ` · ${direction} · point ${bore.offsetMm.toFixed(1)} mm off centre` : '';
  const from = labels ? workingSourceText[source] : source === 'registered-site' ? offsetMm === undefined ? 'surface nearby' : 'surface near the pointer'
    : source === 'pointer' || source === 'last-tip' || source === 'other-tip' ? workingSourceText[source] : '';
  const where = `Last Bring: at the working point${from && ` · ${from}`}${surface ? ` (${surface})` : ''}${note}`;
  // A way that meets soft tissue ends at the first touch (the way in is narrower than the tool): it says what it touched and how far short of the point it stopped.
  if (yielding?.length) return `${where} · stopped at first contact with ${yielding.join(', ')}, ${Math.round(clearMm)} mm short of the point: the way in is narrower than the tool${vessel}`;
  return `${where} · tool reference ${Math.round(clearMm)} mm away${vessel}`;
}
/** What a hand's memory keeps of where it worked, and what a failed Bring leaves of it: nothing a later action (a tool change, F) could reuse. */
export function forgetWorking(memory: {last: Record<string, unknown>; anchor: Record<string, unknown>}, slot: string): void {
  delete memory.last[slot];
  delete memory.anchor[slot];
}
/** Whether a stopped hand's contact is asked of the engine: once per stop. The question restores a copy of the world, so it is not repeated while the hand stays where it was asked
 * (moved less than 0.5 mm and turned less than 5 degrees), and again only after 30 s. */
export function contactAskNeeded(last: {at: number; pos: readonly number[]; axis?: readonly number[]} | undefined, now: number, pos: readonly number[], axis?: readonly number[]): boolean {
  if (!last) return true;
  return toolMoved(last, pos, axis, .5) || now - last.at > 30000;
}
/** Whether a tool has left the pose an answer about it was given for: its tip moved more than `mm`, or its shaft turned more than 5 degrees. A lean turns
 * the shaft about a still tip, so what lies against the shaft changes with no movement of the tip. */
export function toolMoved(from: {pos: readonly number[]; axis?: readonly number[]}, pos: readonly number[], axis: readonly number[] | undefined, mm: number): boolean {
  if (Math.hypot(pos[0] - from.pos[0], pos[1] - from.pos[1], pos[2] - from.pos[2]) > mm) return true;
  return !!axis && !!from.axis && axis[0] * from.axis[0] + axis[1] * from.axis[1] + axis[2] * from.axis[2] < Math.cos(5 * Math.PI / 180);
}
/** What the card says when a tool has come to rest (a lean stopped by turning gives no stop effect and next to no force): named only when stiff anatomy or the other tool is against
 * the shaft, which the view and the depth tag at the tip do not show; said as touching, since resting there does not show that it stopped the hand. */
export function restContactNote(contacts: Parameters<typeof contactText>[0]): string | null {
  return contacts?.some(c => c.kind !== 'soft' && c.part === 'shaft') ? `Touching ${contactList(contacts)}.` : null;
}
type Contact = {what: string; kind: string; depthMm: number; part?: string};
function namedContacts(contacts: ReadonlyArray<Contact> | null | undefined) {
  const all = [...contacts ?? []].sort((x, y) => Number(x.kind === 'soft') - Number(y.kind === 'soft'));
  return [...all.filter(c => c.part !== 'shaft').slice(0, 3), ...all.filter(c => c.part === 'shaft').slice(0, 2)];
}
/** A region of `removedByLabel` as the card names it, marked as the cut-face legend marks its colours: the tumour labels and the vessels are said to be estimates where their layer is one.
 * Every name is the model's label of the tissue, which the card's tooltip says. */
export function regionWords(layers: ReadonlyArray<{name: string; kind?: string; provenance?: string}> = []) {
  return (label: string) => {
    const layer = layers.find(l => l.name === label), words = label.toLowerCase().replace(/^cerebral /, '');
    return layer?.provenance === 'estimated' && surfaceKind(layer.kind) !== 'context' ? `estimated ${words}` : words;
  };
}
/** The card's words for a vessel the case declares an estimate: `estimated vein`, in a contact's name and in an engine refusal that names it. The stroke
 * refusal names no body (`a vessel`), so it says `estimated` only where every vessel layer of the case is an estimate. */
export function estimatedWords(layers: ReadonlyArray<{name: string; kind?: string; provenance?: string}> = []) {
  const vessels = layers.filter(l => surfaceKind(l.kind) === 'vessel'), estimates = vessels.filter(l => l.provenance === 'estimated').map(l => l.name);
  const all = vessels.length > 0 && estimates.length === vessels.length;
  return <T extends string | null | undefined>(text: T): T => {
    if (!text) return text;
    let said: string = all ? text.replace('a vessel blocks the cutter', 'an estimated vessel blocks the cutter') : text;
    for (const name of estimates) said = said.split(name).join(`estimated ${name[0].toLowerCase()}${name.slice(1)}`);
    return said as T;
  };
}
const contactPlace = (c: {what: string; kind?: string; part?: string}) =>
  `${c.kind === 'tool' ? 'the ' : ''}${c.what}${c.part === 'tip' ? ' at the tip' : c.part === 'shaft' ? ' against the shaft' : ''}`;
/** What the card says of a hand stopped at contact, from the engine's `touching` answer (physics_clearance.tool_contacts): the regions and tools the tool is on or in, what does not
 * give way (stiff anatomy, the other tool) before soft tissue and then deepest first, at the tip and against the shaft apart (at most three at the tip and two against the shaft, so a
 * deeper dent in brain never crowds out the bone or vein that stops the tool; a reach into material is given in mm). Null when the answer names nothing. */
export function contactText(contacts: ReadonlyArray<Contact> | null | undefined): string | null {
  const named = contactList(contacts);
  return named && `Stopped on ${named}.`;
}
/** The places themselves, for a sentence of one's own. */
export function contactList(contacts: ReadonlyArray<Contact> | null | undefined): string | null {
  return namedContacts(contacts).map(c => c.kind !== 'tool' && c.depthMm > 0.05 ? `${contactPlace(c)} (${c.depthMm.toFixed(1)} mm in)` : contactPlace(c)).join(', ') || null;
}
/** What a hand is stopped on, in a few words: what is at the tip and what is against the shaft, else the first thing named. */
export function stoppedOnWords(contacts: ReadonlyArray<Contact> | null | undefined): string | null {
  const named = namedContacts(contacts);
  const ends = ['tip', 'shaft'].map(part => named.find(c => c.part === part)).filter((c): c is Contact => !!c);
  return (ends.length ? ends : named.slice(0, 1)).map(contactPlace).join(' and ') || null;
}
/** A tool is at rest once it has kept its pose (0.2 mm, 5 degrees) this long. */
export const restedMs = 250;
/** Whether the working space of a hand's tool can be asked for: a tool of the native world, inserted, at rest and switched off, touching or not, with no tool being changed or
 * brought and no measure under way. The measure leans the tool about its tip where it stands, so it needs no contact. */
export function spaceOffered(hand: {native: boolean; inserted: boolean; active: boolean; stillMs: number; busy: boolean; measuring: boolean}): boolean {
  return hand.native && hand.inserted && !hand.active && !hand.busy && !hand.measuring && hand.stillMs >= restedMs;
}
/** The working space at a resting tip is measured only when asked for: what the card says while it is being measured and when it was not. */
export const measuringText = 'Measuring the working space…';
export const notMeasuredText = 'Working space not measured';
const notMeasuredWhy = {budget: 'it took too long here', input: 'a tool was used', busy: 'a tool is on, or a measure is already running', failed: 'the measure failed'};
/** One line of the card: the volume of surgical freedom (a 10 mm cone) with the tool stopped by stiff anatomy and other instruments only, then without
 * leaning on soft tissue, then what limits the most directions (physics_clearance.surgical_freedom). */
export function workingSpaceText(hard: WorkingSpace | undefined, free: WorkingSpace | undefined): string | null {
  if (!hard || !free) return null;
  if ('notMeasured' in hard) return `${notMeasuredText}: ${notMeasuredWhy[hard.notMeasured]}.`;
  if (!hard.defined) return `No working space at the tip: ${hard.blockedBy.slice(0, 2).map(contactPlace).join(' and ')}`;
  const limits = (space: WorkingSpace) => {
    const count = new Map<string, number>();
    for (const direction of space.defined ? space.directions : []) for (const what of new Set(direction.limit.map(l => l.what))) count.set(what, (count.get(what) ?? 0) + 1);
    return [...count].sort((a, b) => b[1] - a[1])[0]?.[0];
  };
  const most = limits(hard) ?? limits(free);
  const soft = free.defined ? `${Math.round(free.volumeMm3)} mm³ without leaning on tissue` : 'notMeasured' in free ? 'not measured without leaning on tissue'
    : 'none without leaning on tissue';
  // With nothing met in any direction there is nothing to name: the line says how far the tool was leaned instead.
  const limit = most ? `limited most by ${most}` : `${free.defined ? 'nothing' : 'nothing stiff'} limits a lean of up to ${Math.round(Math.max(...hard.directions.map(d => d.leanDeg)))}°`;
  return `Working space at the tip ${Math.round(hard.volumeMm3)} mm³, ${soft} · ${limit}`;
}
/** Whether a hand holds tissue, as its card says it (`placedHoldText`): an instrument on its arm that nothing loads holds none, and a motion of
 * the hand takes it back. Without the load (an older stream) a placed instrument counts as holding. */
export const holdsTissue = (hand: Pick<HandNow, 'grip' | 'held' | 'placedReactionN'>): boolean =>
  hand.grip || (hand.held && !(hand.placedReactionN !== undefined && hand.placedReactionN < PLACED_LOAD_THRESHOLD_N));
export type BringStage = 'switching-off' | 'placing' | 'moving';
export const bringText: Record<BringStage, string> = {'switching-off': 'Switching the tool off…', placing: 'Moving out of the way…', moving: 'Bringing it to the working point…'};
/** What a stroke answer puts on the hand's card: null clears it, a sentence says why nothing was powered, and undefined leaves the card alone,
 * because a tool change of that hand began before the answer came and its progress is what the card shows. */
export function strokeCard(answer: {status: 'stroke'} | {status: 'refused'; reason: string}, changing: boolean): string | null | undefined {
  return changing ? undefined : answer.status === 'stroke' ? null : `Cannot cut here. ${answer.reason}. Point nearby and press F.`;
}
/** The card while a tool change or a Bring runs. `asking`: the engine has not answered yet where the tool can work. `arriving` is set once it has
 * answered with a way in: the tool is named and on its way. */
export const changeText = (change: {stage: ToolChangeStage; asking?: boolean; arriving?: readonly number[]}, tool: string): string =>
  change.asking ? 'Finding a clear way in…' : change.arriving && (change.stage === 'placing' || change.stage === 'moving') ? `${tool} arriving…` : toolChangeText[change.stage];
export const toolChangeText: Record<ToolChangeStage, string> = {deactivating: 'Switching the tool off…', withdrawing: 'Withdrawing…', exchanging: 'Exchanging…', ...bringText};
export interface BringPort {
  send(goal: EpisodeGoal): Promise<GoalResult>;
  /** The engine ends a move goal that carries `parameters.stopOnContact` on the tick the hand's own contact report first turns on (`started.nativeWorld.stopOnContact`). */
  stopOnContact?: boolean;
  /** What the hand is touching now, in words (the engine's `touching` answer), or null. */
  contactName?(slot: EpisodeSlot): Promise<string | null>;
  /** The operative camera now, to set a tool down just outside the picture (absent: the usual start). */
  view?(): FieldView | null;
  /** The hand's newest accepted pose (null before the first). */
  hand(slot: EpisodeSlot): (HandNow & HandPose) | null;
}
/** Bring the hand's tool to `plan.standoff` through ordinary goals only: switch off if on, a `place` outside the head when it is
 * withdrawn (the engine requires an exterior start; each distance is tried until the entry-surface guard accepts), then a `move` at
 * the steering speed cap. Every sweep is admitted or refused by the engine's own guards; a refusal says in words what it was and
 * where the hand was left. */
export async function bringToStandoff(port: BringPort, slot: EpisodeSlot, plan: BringPlan, progress: (stage: BringStage) => void,
  other: () => {inserted: boolean; holding?: boolean} | undefined = () => undefined): Promise<{ok: boolean; message: string | null; reachedMm?: number; cause?: 'no-hand' | 'held' | 'stopped' | 'refused' | 'short'; contactStop?: boolean}> {
  const name = handWord(slot), now = port.hand(slot);
  if (!now) return {ok: false, message: 'The hand state is not available yet.', cause: 'no-hand'};
  if (holdsTissue(now)) return {ok: false, message: `The ${name} hand still holds tissue. Release it (press G) first, then press F.`, cause: 'held'};
  if (now.active) {
    progress('switching-off');
    const off = await port.send({kind: 'deactivate', slot});
    if (!off.ok) return {ok: false, message: `${refusalSentence(slot, 'switch-off', off.reason, other())} The ${name} tool is still on.`, cause: 'refused'};
  }
  let where = 'where it was', drawnOut = false;
  if (plan.viaExterior && (port.hand(slot)?.inserted ?? now.inserted)) {
    // The straight way to the stand-off meets another tool (the world's own clearance said so): draw the hand out and come in down the corridor.
    progress('placing');
    const out = await port.send({kind: 'withdraw', slot});
    if (!out.ok) return {ok: false, cause: out.status === 'cancelled' || out.status === 'replaced' ? 'stopped' : 'refused',
      message: `The ${name} instrument could not be drawn back out before taking the clear way in: ${plainReason(out.reason)}.`};
    where = 'outside the head';
    drawnOut = true;
  }
  if (drawnOut || !(port.hand(slot)?.inserted ?? now.inserted)) {
    progress('placing');
    const from = port.hand(slot)?.position ?? now.position;
    let last: GoalResult | null = null;
    const near = arrivalStart(plan, port.view?.());
    for (const length of near === null ? bringLimits.exteriorMm : [near, ...bringLimits.exteriorMm]) {
      let placed = true;
      for (const hop of placementHops(from, exteriorPlacement(plan.standoff, length))) {
        last = await port.send({kind: 'place', slot, pose: hop});
        if (!last.ok) { placed = false; break; }
      }
      if (placed) break;
      // The tissue moved since the sweep: the usual start is asked too.
      if (length === near && last?.status === 'refused') continue;
      if (!/^OPERATIVE_EXTERIOR_(REQUIRED|OCCUPIED)/.test(last?.reason ?? '')) break;
    }
    const placedNow = port.hand(slot);
    if (!last?.ok) return {ok: false, cause: last?.status === 'cancelled' || last?.status === 'replaced' ? 'stopped' : 'refused', message: `${last?.status === 'cancelled' || last?.status === 'replaced' ? `Stopped while moving out of the way. The ${name} instrument stays ${where}.` :
      `${refusalSentence(slot, 'place', last?.reason, other())} The ${name} instrument stays ${placedNow && placedNow.position.some((v, i) => Math.abs(v - from[i]) > 1) ? 'where it stopped, outside the head' : where}.`}`};
    where = 'outside the head';
  }
  progress('moving');
  const raised = (pose: HandPose, mm: number): HandPose => ({...pose, position: arr(vec(pose.position).addScaledVector(vec(shaftAxis(pose)), -mm))});
  const here = port.hand(slot);
  if (plan.liftMm && !drawnOut && here?.inserted) for (const pose of [raised(plan.liftFrom ?? {position: here.position, quaternion: here.quaternion}, plan.liftMm), raised(plan.standoff, plan.liftMm)]) {
    const over = await port.send({kind: 'move', slot, pose, speedMmPerSecond: bringLimits.speedMmPerSecond});
    if (!over.ok) return {ok: false, cause: over.status === 'cancelled' || over.status === 'replaced' ? 'stopped' : 'refused',
      message: `${refusalSentence(slot, 'move', over.reason, other())} The ${name} instrument is above the tissue, on its way over.`, contactStop: over.reason === 'CONTACT_FORCE_LIMIT'};
  }
  // The way was planned on the undeformed material; the tissue may have moved since (a hold, a neighbour's retraction). Where the engine can, the move ends on the tick the hand
  // first touches anything, never at the hand's cap: arriving at the stand-off of a way that ends at a touch is that contact; any earlier one is the tissue having moved.
  const moved = await port.send({kind: 'move', slot, pose: plan.standoff, speedMmPerSecond: bringLimits.speedMmPerSecond, ...(port.stopOnContact ? {parameters: {stopOnContact: 1}} : {})});
  const end = port.hand(slot), gap = end ? standoffGap(end.position, plan.standoff) : undefined;
  // What the card says is left to go is to the working point itself; `gap` (to the stand-off, `standoffMm` behind it) only judges arrival.
  const short = end ? vec(end.position).distanceTo(vec(plan.point)).toFixed(0) : undefined;
  const onWhat = async () => await port.contactName?.(slot).catch(() => null) ?? null;
  if (moved.reason === 'FIRST_CONTACT') {
    const arrived = gap !== undefined && gap <= bringLimits.reachedMm;
    if (!arrived) {
      const met = await port.contactName?.(slot).catch(() => null);
      return {ok: false, cause: 'short', reachedMm: gap, message: `The ${name} instrument met ${met ?? 'tissue'}${short === undefined ? '' : `, ${short} mm short of the working point`}: the tissue has moved since this place was clear. Press F again or point at another place.`};
    }
    return {ok: true, message: null, reachedMm: gap};
  }
  if (moved.status === 'cancelled' || moved.status === 'replaced' || moved.status === 'superseded')
    return {ok: false, cause: 'stopped', message: `Stopped on the way. The ${name} instrument is ${end?.inserted ? 'in the field' : 'outside the head'}${short === undefined ? '' : `, ${short} mm from the working point`}.`, reachedMm: gap};
  if (!moved.ok) {
    const contactStop = moved.reason === 'CONTACT_FORCE_LIMIT';
    const met = contactStop ? await onWhat() : null;
    const location = `${end?.inserted ? 'in the field' : 'outside the head'}${short === undefined ? '' : `, ${short} mm short of the working point`}`;
    const message = met
      ? `The ${name} instrument stopped ${location}. It was touching ${met}. Steer it clear or point elsewhere.`
      : `${refusalSentence(slot, 'move', moved.reason, other())} The ${name} instrument is ${location}.`;
    return {ok: false, cause: 'refused', message, reachedMm: gap, contactStop};
  }
  if (gap !== undefined && gap > bringLimits.reachedMm) {
    // The way was offered and the tool still stopped on it: with what it is on known, the card says so (pressing F again would meet the same thing).
    const met = await onWhat();
    return {ok: false, cause: 'short', message: met ? `The ${name} instrument stopped ${short} mm short of the working point, where it was on ${met}: the offered way does not get past it. Steer it by hand or point at another place.` :
      `The ${name} instrument stopped ${short} mm short of the working point${moved.reason ? `: ${plainReason(moved.reason)}` : ' at contact'}. Press F again or steer it the rest of the way.`, reachedMm: gap};
  }
  return {ok: true, message: null, reachedMm: gap};
}

/** The plans of a Bring the user pointed, marked so (whichever kind of site answered, `BringPlan.pointed`). */
export function markPointed(pointed: boolean, plans: ReadonlyArray<BringPlan | (() => BringPlan)>): Array<BringPlan | (() => BringPlan)> {
  return pointed ? plans.map(p => typeof p === 'function' ? () => ({...p(), pointed: true}) : {...p, pointed: true}) : [...plans];
}

/** Bring the hand along the first of `plans` the engine admits (G1): a refused sweep leaves the hand outside or partly in; it is withdrawn and
 * the next approach is tried, at most `clearanceRule.maxTries`. The note says so when the admitted approach does not keep the centre of the
 * field clear. A hand that holds tissue, a stopped goal and a missing hand state end the attempt at once. */
export async function bringWithApproaches(port: BringPort, slot: EpisodeSlot, plans: ReadonlyArray<BringPlan | (() => BringPlan)>, progress: (stage: BringStage, plan: BringPlan) => void,
  other: () => {inserted: boolean; holding?: boolean} | undefined = () => undefined):
  Promise<{ok: boolean; message: string | null; note: string | null; plan: BringPlan | null; tried: number; reachedMm?: number; refused: BringPlan[]}> {
  let first: {message: string | null} | null = null;
  const refused: BringPlan[] = [];
  const limit = Math.min(plans.length, clearanceRule.maxTries);
  for (let i = 0; i < limit; i++) {
    const plan = typeof plans[i] === 'function' ? (plans[i] as () => BringPlan)() : plans[i] as BringPlan;
    const result = await bringToStandoff(port, slot, plan, stage => progress(stage, plan), other);
    if (result.ok) {
      const note = plan.clear === false ? 'No approach the engine admits keeps the centre of the field clear; this one leaves the most of it free.' : null;
      return {ok: true, message: null, note, plan, tried: i + 1, reachedMm: result.reachedMm, refused};
    }
    first ??= result;
    if (result.cause === 'refused' || result.cause === 'short') refused.push(plan);
    // A POINTED Bring that ends short at contact keeps the tool where it met the tissue, inserted and touching: the user pointed there, and steers the rest of the way or takes a hold
    // (a retractor is pushed in by the user after it touches). Only a Bring the user did not point is drawn back out, so the hand's remembered place is never one the engine refused.
    // The same when the tool was stopped against something (the other instrument, the tissue: the hand's cap held it): the user pointed there and can see what it met.
    if ((result.cause === 'short' || result.contactStop) && (plan.pointed ?? plan.source === 'pointer') && port.hand(slot)?.inserted)
      return {ok: false, message: result.message, note: null, plan, tried: i + 1, reachedMm: result.reachedMm, refused};
    const last = !result.cause || result.cause === 'held' || result.cause === 'stopped' || result.cause === 'no-hand' || i + 1 >= limit;
    const noRetry = !result.cause || result.cause === 'held' || result.cause === 'stopped' || result.cause === 'no-hand';
    // A refused sweep leaves the instrument outside the head or partly in the field: it is drawn back out (before another approach, and after the last
    // one), so the hand's remembered position is never a place the engine would not let it go.
    if (!noRetry && port.hand(slot)?.inserted) {
      const out = await port.send({kind: 'withdraw', slot});
      if (!out.ok) return {ok: false, message: `${result.message} The ${handWord(slot)} instrument could not be drawn back out: ${plainReason(out.reason)}.`, note: null,
        plan, tried: i + 1, reachedMm: result.reachedMm, refused};
      if (last) return {ok: false, message: `${first.message} The ${handWord(slot)} instrument was drawn back out; point at another place and press F.`, note: null, plan, tried: i + 1, reachedMm: result.reachedMm, refused};
    }
    if (last) return {ok: false, message: result.message, note: null, plan, tried: i + 1, reachedMm: result.reachedMm, refused};
  }
  return {ok: false, message: first?.message ?? 'The hand could not be brought to the working point.', note: null, plan: null, tried: limit, refused};
}

// --- depth: how far the tip is from the tissue ---------------------------------------------------------------------------
export type DepthState = 'above' | 'touching' | 'inside' | 'unknown';
export interface DepthCue {state: DepthState; text: string | null; mm: number | null; /** `text` without the contact limit, and whether the engine's flag says it. */ words: string | null; atLimit: boolean}
export const depthLimits = {
  /** Within this of the displayed surface (and no engine contact flag) still reads as touching: the display mesh is finer than this. */
  touchMm: 0.5,
  /** Touching with the surface along the shaft further off than this: the card and the tag give that distance too. */
  besideMm: 2,
};
/** The engine's contact flags as the words beside the tip use them: a tool against something drops them for a few ticks at a time, and the words must not.
 * A flag stays for ``minMs`` after it was last on, and up to ``holdMs`` while the tool has not moved (0.2 mm or 5 degrees) from where it was last on. */
export interface ContactLatch {pos: readonly number[]; axis: readonly number[]; contactAt: number; limitedAt: number}
export function latchContact(held: ContactLatch | null, hand: {pos: readonly number[]; axis: readonly number[]; contact: boolean; limited: boolean}, now: number,
  holdMs = 3000, minMs = 1000): {latch: ContactLatch; contact: boolean; limited: boolean} {
  const still = !!held && !toolMoved(held, hand.pos, hand.axis, .2);
  const keep = (on: boolean, at = -Infinity) => on ? now : now - at < (still ? holdMs : minMs) ? at : -Infinity;
  const seen = hand.contact || hand.limited || !held ? hand : held;
  const latch = {pos: [...seen.pos], axis: [...seen.axis], contactAt: keep(hand.contact, held?.contactAt), limitedAt: keep(hand.limited, held?.limitedAt)};
  return {latch, contact: latch.contactAt > -Infinity, limited: latch.limitedAt > -Infinity};
}
/** The words of a hand held back at its contact limit. The flag does not say what holds it, so no distance to the surface ahead is said beside it. */
const atLimitText = (words: string) => `${words.startsWith('Touching') ? 'Touching' : words} · held at the contact limit`;
/** A cue of `words`, said as held at the contact limit when the engine's flag is on. */
const cueOf = (state: DepthState, mm: number | null, words: string | null, atLimit = false): DepthCue =>
  ({state, mm, words, atLimit, text: words && atLimit ? atLimitText(words) : words});
/** What the cue says. `contact` is the engine's per-hand POSE flag; `aboveMm` is the signed distance of the accepted tip above the
 * displayed operative surface along the shaft (negative: past it), or null when the viewer could not measure one; `trustInside` is
 * whether that measure may be called "inside" (the ray started in open air in front of the surface). The numbers are never guessed:
 * with no measure, the engine's flag alone says "Touching" and nothing else; a drawn surface behind a tip the engine says touches nothing
 * is not called a depth inside tissue. */
export function depthCue(input: {inserted: boolean; contact: boolean; contactLimited?: boolean; aboveMm: number | null; trustInside?: boolean; exact?: boolean}): DepthCue {
  if (!input.inserted) return cueOf('unknown', null, null);
  const s = input.aboveMm !== null && Number.isFinite(input.aboveMm) ? input.aboveMm : null;
  if (s !== null && s < -depthLimits.touchMm && input.trustInside)
    return cueOf('inside', -s, input.contact ? `${(-s).toFixed(1)} mm past the drawn surface on axis` : null, !!input.contactLimited);
  // The flag says some part of the tool touches something; the measure is from the tip along the shaft. With the drawn surface well ahead of the tip,
  // what is touched is at the tool's side. The distance reads the same with and without contact, so a contact that comes and goes only adds or drops its own words.
  const distance = s === null ? '' : `${Math.max(0, s).toFixed(1)} mm ahead on axis only`;
  // `exact`: the flag is the tick's own (POSE revision 4), so a surface close ahead is a distance, not a contact.
  const near = s !== null && Math.abs(s) <= depthLimits.touchMm;
  if (input.contact || (near && !input.exact))
    return cueOf('touching', s === null ? null : Math.max(0, s), s !== null && s > depthLimits.besideMm ? `Touching at the side · surface ${distance}` : 'Touching', !!input.contactLimited);
  if (s !== null && (s > depthLimits.touchMm || near)) return cueOf('above', Math.max(0, s), `Surface ${distance}`);
  return cueOf('unknown', null, null);
}

/** The depth words beside the engine's forces of the same hand (POSE revision 3). The depth is measured along the shaft from
 * the drawn surface, so it is not said while stiff anatomy or the other tool stops the hand: the tool stands on that, not
 * inside tissue. A limit flag while only tissue pushes back (no stop force, nothing stiff named) is a soft touch and is not
 * called a limit; `limited` says whether the card's force words may still use the flag. */
export function depthWords(cue: DepthCue, forces: {softReactionN?: number; stopForceN?: number} | undefined, stiffNamed: boolean,
  stopped = !!forces && namesStop(forces)): {words: string | null; atLimit: boolean; text: string | null; limited: boolean} {
  const limited = stopped || stiffNamed || !((forces?.softReactionN ?? 0) > 0);
  const words = stopped && cue.state === 'inside' && cue.words ? 'Touching' : cue.words;
  const atLimit = cue.atLimit && limited;
  return {words, atLimit, text: cueOf(cue.state, cue.mm, words, atLimit).text, limited};
}

/** Compare drawn displacement with local X/Z after roll. The native flatLeads
 * test uses drive, not displacement. Small settling motions at a stop do not
 * tell the operator which way the blade is being driven. */
export function bladeMotion(before:(HandPose & {instrument:string;inserted:boolean})|undefined,now:HandPose & {instrument:string}){
  if(!before?.inserted||before.instrument!==now.instrument)return null;
  const d=vec(now.position).sub(vec(before.position));
  if(d.length()<=.05)return null; // mm between pictures, contact tolerance
  d.applyQuaternion(new Quaternion(...now.quaternion).normalize().invert());
  return Math.abs(d.y)>Math.hypot(d.x,d.z)?'The flat is across the motion.':'The edge leads.';
}

/** Cells the engine has recorded as loaded past what their tissue is modelled to bear, with nothing removed (injuryV1
 * cause 256, overload without removal). */
export function overloadCells(rows: {rows: ArrayLike<number>; width: number} | null | undefined): number {
  let count = 0;
  for (let i = 0; rows && i < rows.rows.length; i += rows.width) if (rows.rows[i] & 256) count++;
  return count;
}
export function handRotaryInjury(slot: string, instrument: string, surface: 'burr' | 'flute'): string {
  return `Recorded · ${slot} ${instrument.replaceAll('_', ' ')} · ${surface} removed soft tissue`;
}
export function handOverload(slot: string, instrument: string, body: string): string {
  const tissue = ['bone', 'scalp', 'dura', 'vein', 'artery', 'vessel'].includes(body) ? body : 'tissue';
  return `Recorded · ${slot} ${instrument.replaceAll('_', ' ')} · ${tissue} overloaded`;
}
/** The injury ledger is global. It records neither the responsible tool nor whether a different
 * mechanism removed material during the same action. */
export const overloadNotice = 'New simulated overload · pressure or strain exceeded the model limit. Tool and site unknown.';

/** Where the tag's tool is in the pane (CSS px from its corner): the tip as the viewer drew it (`data-tool-tips`; without that the projected accepted tip),
 * or null when the pane draws no tip there: no tool, no tag. */
export function drawnTip(drawn: {ndc: readonly number[]; drawn: boolean} | undefined, projected: [number, number] | null, width: number, height: number): [number, number] | null {
  const at: [number, number] | null = !drawn ? projected : drawn.drawn ? [(drawn.ndc[0] + 1) / 2 * width, (1 - drawn.ndc[1]) / 2 * height] : null;
  return at && at[0] >= 0 && at[0] <= width && at[1] >= 0 && at[1] <= height ? at : null;
}

/** The tag beside the tip wraps within this box, so its whole sentence stays inside the field at either window size. */
export const depthChipBox = {width: 180, height: 58};
export function depthChipPosition(field: {left: number; right: number; top: number; bottom: number}, tip: readonly [number, number]): {x: number; y: number; before: boolean} {
  // Right of the tip where the widest tag fits there, else left of it (`x` is then the tag's right edge): a tag slid back to fit would stand away from its tool.
  const before = tip[0] + 46 + depthChipBox.width > field.right - 6;
  return {before, x: before ? Math.max(field.left + 6 + depthChipBox.width, Math.min(field.right - 6, tip[0] - 24)) : Math.max(field.left + 6, tip[0] + 46),
    y: Math.max(field.top + 6, Math.min(field.bottom - depthChipBox.height, tip[1] + 30))};
}

// --- what a hand holds, and what its grip took ---------------------------------------------------------------------------
const bodyWords: Record<string, string> = {dura: 'the dural flap', bone: 'the bone flap', scalp: 'the scalp flap'};
const objectWords: Record<string, string> = {'raney-clip': 'a Raney clip', 'retaining-stay': 'a retaining stay', cottonoid: 'a cottonoid', hemostat: 'a hemostat',
  'bone-anchor': 'a bone anchor', suture: 'a suture'};
/** What the hand holds, from the exposure bodies and objects it holds (named) or else the engine's held cells ("tissue"). */
export function heldWhat(view: Pick<SurgicalView, 'operativeExposureV1' | 'holds'> | undefined | null, slot: string): string | null {
  const exposure = view?.operativeExposureV1;
  for (const [name, body] of Object.entries(exposure?.bodies ?? {})) if (body?.heldBy === slot && bodyWords[name]) return bodyWords[name];
  const object = exposure?.objects?.find(o => o.heldBy === slot && o.status === 'carried');
  if (object) return objectWords[object.kind] ?? 'an object';
  return view?.holds?.[slot]?.cells.length ? 'tissue' : null;
}

// --- the compact hand card (G2) ------------------------------------------------------------------------------------------------------
export interface HandCardInput {/** What the navigation system last said of this hand's pointer. */ navigation?: string | null; slot: string; tool: string; inserted: boolean; active: boolean; holding: string | null; progress: string | null; stopped: string | null;
  depth: string | null; /** Previous tip or shaft stop (`lastStopText`). */ felt?: string | null; depthState?: string; /** The working space at the resting tip (`workingSpaceText`), and whether it can be asked for now. */
  space?: string | null; spaceAsk?: boolean;
  /** Tissue loaded past what it bears, newly recorded by the engine. */ injury?: string | null;
  /** An attributed event can persist beyond contact. Keep it ahead of the pose, including on the other card. */ directInjury?: string | null;
  /** Keep removal distinct from overload even when both occur together. */
  rotaryInjury?: string | null;
  /** What the tool of a hand that is not selected touches and what pushes back on it, from the engine's tick. */ touching?: string | null;
  /** How deep this hand's burr is in the bone, or was last (`bore-depth.ts`). */ bore?: string | null;
  /** The planned line under the tip and how much of it the engine says is cut. */ line?: string | null; effect: Note | null; selected: boolean}
export interface HandCardModel {
  /** Always the first thing on the card: "Left hand". */
  title: string;
  tool: string;
  /** "Inserted · inactive", "Withdrawn". */
  state: string;
  /** The lines below the header, in order: what the hand holds, its progress or why it stopped, the last effect, the depth cue, the working space there. */
  /** `again`: the working space said can be asked for anew. */
  lines: Array<{kind: 'holding' | 'touching' | 'progress' | 'stopped' | 'line' | 'depth' | 'bore' | 'felt' | 'space' | 'spaceAsk' | 'injury' | 'navigation' | 'effect'; text: string; tone?: NoteTone; again?: boolean}>;
}
/** The card of a hand keeps its name, tool, state, cue and last effect, each as short as it can be said (docs/desktop-workflow.md, Sandbox). */
export function handCardModel(input: HandCardInput): HandCardModel {
  const lines: HandCardModel['lines'] = [];
  if (input.rotaryInjury) lines.push({kind: 'injury', text: input.rotaryInjury});
  if (input.directInjury) lines.push({kind: 'injury', text: input.directInjury});
  if (input.effect?.admissionRefused) lines.push({kind: 'effect', text: input.effect.text, tone: input.effect.tone});
  if (input.holding) lines.push({kind: 'holding', text: input.holding});
  if (!input.selected && input.touching) lines.push({kind: 'touching', text: input.touching});
  if (input.progress) lines.push({kind: 'progress', text: input.progress});
  else if (input.stopped) lines.push({kind: 'stopped', text: input.stopped});
  // What the last action did comes before what is said of the pose: it is the line that must not be lost below the card's edge.
  if (!input.progress && !input.stopped && input.effect && !input.effect.admissionRefused) {
    const {text, tone} = input.effect;
    // A mechanical edge can cut on withdrawal, before the pose that now supplies the depth.
    const removed = tone === 'effect' && /^(?:Delivered [^·]+ · )?(?:Removed |Cut |Took a bite)/.test(text);
    lines.push({kind: 'effect', text: removed ? `Last effect · ${text}` : text, tone});
  }
  if (input.navigation) lines.push({kind: 'navigation', text: input.navigation});
  if (input.selected && input.line) lines.push({kind: 'line', text: input.line});
  if (input.selected && input.depth) lines.push({kind: 'depth', text: input.depth});
  if (input.bore) lines.push({kind: 'bore', text: input.bore});
  if (input.selected && input.felt) lines.push({kind: 'felt', text: input.felt});
  if (input.selected && !input.progress) {
    if (input.space) lines.push({kind: 'space', text: input.space, ...(input.spaceAsk ? {again: true} : {})});
    else if (input.spaceAsk) lines.push({kind: 'spaceAsk', text: 'Measure working space'});
  }
  if (input.injury) lines.push({kind: 'injury', text: input.injury});
  return {title: input.slot === 'left' ? 'Left hand' : input.slot === 'right' ? 'Right hand' : input.slot, tool: input.tool || 'Empty',
    state: !input.tool ? 'Choose a tool' : input.inserted ? `Inserted · ${input.active ? 'active' : 'inactive'}` : 'Withdrawn', lines};
}

/** A force as the card says it: two decimals under 1 N, three under 0.01 N, one decimal above. */
/** A force in newtons at the card's precision. A value just under a threshold that is acted on (5 mN, 0.1 N) is not rounded up to it. */
export const newtons = (n: number) => {
  const digits = n < .01 ? 3 : n < 1 ? 2 : 1, written = n.toFixed(digits);
  return `${[PLACED_LOAD_THRESHOLD_N, .1].some(at => n < at && Number(written) >= at) ? (Math.floor(n * 10 ** (digits + 1)) / 10 ** (digits + 1)).toFixed(digits + 1) : written} N`;
};
/** A force that is there: below the display's precision it is its bound, never zero. */
export const forceWords = (n: number) => n > 0 && n < .001 ? '<0.001 N' : newtons(n);
/** A placed instrument (a retractor held by G, or left in the field) whose soft load is below this is said to carry no load:
 * the engine places it where contact has it, and resting on stiff anatomy (bone, a vessel) it loads no tissue (grasp.cpp). */
export const PLACED_LOAD_THRESHOLD_N = .005;
/** What a placed instrument does, as the engine has it (POSE revision 3 placedReactionN): holding tissue with its load, or
 * placed and resting on what it touches with no load. Without the field (an older stream) the earlier words. `left`: the
 * hand changed tool and the instrument stays in the field. `touching`: what the hand was stopped on, when the card knows. */
export function placedHoldText(tool: string, reactionN: number | undefined, left: boolean, touching: string | null = null): string {
  if (reactionN === undefined) return left ? `${tool} stays in the field holding tissue` : 'Holding tissue';
  // The placed load is the tissue's push on it: what stiff anatomy bears is in the touching line.
  if (reactionN < PLACED_LOAD_THRESHOLD_N) return `${tool} ${left ? 'left in the field' : 'placed'}${touching ? `, resting on ${touching}` : ''} · ${reactionN === 0 ? 'no load on tissue' : `${forceWords(reactionN)} on tissue`}`;
  return left ? `${tool} stays in the field holding tissue · ${newtons(reactionN)}` : `Holding tissue · ${newtons(reactionN)} · moving or withdrawing this hand takes it back, another tool leaves it`;
}
/** The card's one sentence of where the tip is and what pushes back: the depth words, then the forces. A named stop says the contact limit itself. */
export function cardDepthText(said: {words: string | null; atLimit: boolean}, forces: string | null, stopNamed: boolean): string | null {
  return [said.words && said.atLimit && !stopNamed ? atLimitText(said.words) : said.words, forces].filter(Boolean).join(' · ') || null;
}
/** Whether a stop by stiff anatomy or the other tool carries force of its own, so that `handForceText` may say the hand is stopped. The engine's stop
 * force is the hand's whole force from the moment something stiff is met: with less than `PLACED_LOAD_THRESHOLD_N` in it beyond the tissue's reaction
 * the load is the tissue's, and a soft load is not a stop. */
export function namesStop(h: {softReactionN?: number; stopForceN?: number}): boolean {
  return (h.stopForceN ?? 0) - (h.softReactionN ?? 0) >= PLACED_LOAD_THRESHOLD_N;
}
/** What stops a tool, as the card and the tag both say it. */
const stopText = (stopForceN: number, stoppedOn: string | null) => `stopped on ${stoppedOn ?? 'something stiff'} · ${newtons(stopForceN)}`;
/** The tag beside the tip: what stops the tool, in the card's words, when a stop carries force; else the card's depth words (`text`), and at the
 * contact limit what the hand is against where the card names it. */
export function depthTag(cue: DepthCue, text: string | null, h: {softReactionN?: number; stopForceN?: number; contactLimited?: boolean} | undefined, stoppedOn: string | null): DepthCue {
  if (!h || !namesStop(h))
    return h?.contactLimited && stoppedOn ? {...cue, state: 'touching', text: `Held at the contact limit · in contact with ${stoppedOn}`} : {...cue, text};
  const stop = stopText(h.stopForceN!, stoppedOn);
  return {...cue, state: 'touching', text: stop.charAt(0).toUpperCase() + stop.slice(1)};
}
/** What pushes back on a hand's tool (POSE revision 3): a stop by stiff anatomy or the other tool says what it is stopped on
 * and the force the stop balances, with the soft reaction after it when there is one worth saying; soft contact alone says
 * the tissue's reaction. A hand at its contact limit with no such stop (a lean held by its turning, not by a push) says what it is in contact with,
 * never that it is stopped on it. A revision 2 stream (no split) says its one reaction. Null when the tool touches nothing.
 * `said`: the sentence of what is touched from the engine's own tick (POSE revision 4, sandbox-touch.ts), null when it names
 * nothing; it stands for the stop words above. */
export function handForceText(h: {reactionN?: number; softReactionN?: number; softContactN?: number; footLoadN?: number; stopForceN?: number; contact: boolean; contactLimited?: boolean}, stoppedOn: string | null,
  said?: string | null): string | null {
  if (h.softReactionN === undefined) return tissueText(h.reactionN, h.contact);
  // A foot can carry only part of the total. Preserve both when they differ.
  const soft = h.softReactionN, reported = h.footLoadN || h.softContactN;
  const tissue = soft > 0 && !(said && soft === reported) ? `tissue ${forceWords(soft)}` : null;
  const what = said !== undefined ? said : namesStop(h) ? stopText(h.stopForceN!, stoppedOn) : h.contactLimited && stoppedOn ? `in contact with ${stoppedOn}` : null;
  return [what, tissue].filter(Boolean).join(' · ') || null;
}
/** What the tissue pushes back on a hand's tool, shown whenever it touches something (POSE revision 2); null otherwise. */
export function tissueText(reactionN:number|undefined,contact:boolean):string|null {
  if(reactionN===undefined||(!contact&&!(reactionN>0)))return null;
  return `tissue ${newtons(reactionN)}`;
}
