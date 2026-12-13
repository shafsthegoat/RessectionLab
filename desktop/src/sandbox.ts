// Pure helpers of the Sandbox mode of Rehearse (docs/desktop-workflow.md "Sandbox"). The Sandbox is the Rehearse tab
// with a `sandbox` flag: one useSurgical hook, one episode controller, one LiveManipulation, one viewer. Nothing here
// touches React, the DOM or the bridge; the hook injects the port that does.
import type {SurgicalResponse} from './surgical-types';

export type SandboxInputMode = 'operate' | 'navigate';

/** What the Sandbox can open from the current workspace. Only the two prepared-start routes exist in this version. */
export type SandboxWorld =
  | {kind: 'ready'}
  | {kind: 'opening'; message: string}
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
}

export function sandboxWorld(input: SandboxWorldInput): SandboxWorld {
  if (input.viewingPrepared) return {kind: 'ready'};
  if (!input.hasCase && !input.studyBound)
    return {kind: 'empty', reason: 'no-case', message: 'Open a patient case from Cases to use the Sandbox.', offersPlan: false};
  if (input.studyBound) {
    if (input.notCached) return {kind: 'empty', reason: 'not-cached', offersPlan: true,
      message: 'This study has no prepared rehearsal start yet. Prepare it for rehearsal in Plan; the Sandbox opens it from there.'};
    return {kind: 'opening', message: 'Opening the prepared field…'};
  }
  if (input.opening) return {kind: 'opening', message: 'Opening the prepared field…'};
  if (input.savedPackage) return {kind: 'empty', reason: 'saved-package', offersPlan: false,
    message: 'This case is a saved practice package, not a prepared start. The Sandbox opens prepared starts only in this version. Use Rehearse to replay or resume it.'};
  return {kind: 'empty', reason: 'no-prepared-start', offersPlan: false,
    message: 'This case has no prepared exposure. Prepare a patient study for rehearsal in Plan, then open the Sandbox.'};
}

/** Why an instrument exchange is unavailable for a hand (the engine's own condition, shown instead of failing silently). */
export function exchangeBlock(slot: {inserted: boolean; active: boolean} | undefined, hand: {grip: boolean; held: boolean} | undefined,
  held = false): string | null {
  if (!slot) return 'Hand state unavailable.';
  const reasons = [slot.active ? 'deactivate it' : '', held || hand?.grip || hand?.held ? 'release the held tissue' : '',
    slot.inserted ? 'withdraw it' : ''].filter(Boolean);
  return reasons.length ? `To exchange: ${reasons.join(', ')} first.` : null;
}

/** Sandbox hotkeys, acted on only when no field, select or button owns the key. Mouse and the steering keys stay with
 * LiveManipulation (arrows, W/S, Q/E, Space, G, P, Escape). */
export function sandboxHotkey(event: {code: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; repeat: boolean;
  target?: unknown}): 'mode' | 'pause' | null {
  if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return null;
  const target = event.target as {tagName?: string; isContentEditable?: boolean} | null | undefined;
  const tag = target?.tagName?.toUpperCase();
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target?.isContentEditable) return null;
  return event.code === 'KeyM' ? 'mode' : event.code === 'KeyK' ? 'pause' : null;
}

export type SandboxRun = 'starting' | 'running' | 'pausing' | 'paused' | 'resetting' | 'ending';

/** The status line: the state the engine reported plus the simulated clock; honest about a slower-than-real-time tick. */
export function sandboxStatus(state: {episode: {paused?: boolean; behind: boolean; simulatedS?: number | null} | null; intent: 'run' | 'paused';
  pausing: boolean; resetting: boolean; ending: boolean}): {run: SandboxRun; text: string; clock: string | null} {
  const e = state.episode;
  const clock = e?.simulatedS != null && Number.isFinite(e.simulatedS) ? `${e.simulatedS.toFixed(1)} s simulated` : null;
  if (state.ending) return {run: 'ending', text: 'Ending', clock};
  if (state.resetting) return {run: 'resetting', text: 'Resetting', clock: null};
  if (e?.paused) return {run: 'paused', text: 'Paused', clock};
  if (state.pausing) return {run: 'pausing', text: 'Pausing', clock};
  if (!e) return state.intent === 'paused' ? {run: 'paused', text: 'Paused · simulation stopped', clock: null} : {run: 'starting', text: 'Starting', clock: null};
  return {run: 'running', text: e.behind ? 'Running · slower than real time' : 'Running · real time', clock};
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
   * ordinary deactivation. Returns when the release has been posted. */
  endHands(reason: string): void;
  /** Ask the engine to pause (mailbox `pauseEpisode`). False: nothing running to pause. */
  pauseEngine(): boolean;
  resumeEngine(): boolean;
  /** Stop showing the episode and end it without inspecting the endpoint; resolves when the engine ended it. */
  discardAndStop(reason: string): Promise<void>;
  /** The bridge's `resetPractice` (a new episode id on the retained baseline), installed and shown. */
  resetToBaseline(): Promise<boolean>;
  /** Start the idle episode on the accepted state. */
  startIdle(): boolean;
}

/** The order of every Sandbox transition. A hand input is ended before the engine is asked to pause, reset or end, so a
 * held key or drag can never outlive the state it was made for. Transitions never overlap. */
export class SandboxLifecycle {
  private busy = false;
  private readonly port: SandboxPort;
  constructor(port: SandboxPort) { this.port = port; }
  get working() { return this.busy; }
  pause(reason = 'Paused.') {
    this.port.endHands(reason);
    return this.port.pauseEngine();
  }
  /** Navigate sends no tool input: every held input ends first. */
  navigate() { this.port.endHands('Navigate mode.'); }
  /** An exchange replaces the tool a held input was made for. */
  exchange(slot: string) { this.port.endHands('Exchange ' + slot + '.'); }
  /** Leaving the Sandbox tab pauses; the session and its state stay. */
  leave() { return this.pause('Left the Sandbox.'); }
  resume() { return this.port.resumeEngine() || this.port.startIdle(); }
  async reset(): Promise<boolean> {
    if (this.busy) return false;
    this.busy = true;
    try {
      this.port.endHands('Reset.');
      await this.port.discardAndStop('Reset.');
      if (!await this.port.resetToBaseline()) return false;
      return this.port.startIdle();
    } finally { this.busy = false; }
  }
  /** Ending the session returns the baseline to the practice state, so nothing of the Sandbox is left in Rehearse. */
  async end(): Promise<boolean> {
    if (this.busy) return false;
    this.busy = true;
    try {
      this.port.endHands('Sandbox ended.');
      await this.port.discardAndStop('Sandbox ended.');
      return await this.port.resetToBaseline();
    } finally { this.busy = false; }
  }
}

/** Whether the idle episode should be started now: the visible Sandbox with an episode to run and nothing in the way. A
 * failed episode, or four endings within ten seconds, is not restarted. Returns the restart history to keep. */
export function sandboxAutoStart(state: {visible: boolean; intent: 'run' | 'paused'; running: boolean; resetting: boolean; ending: boolean;
  baselineRetained: boolean; lastEnd: {at: number; clean: boolean} | null; restarts: readonly number[]; now: number}): {start: boolean; restarts: number[]} {
  const recent = state.restarts.filter(at => state.now - at < 10000);
  if (!state.visible || state.intent !== 'run' || state.running || state.resetting || state.ending || !state.baselineRetained) return {start: false, restarts: recent};
  const end = state.lastEnd;
  if (end && !end.clean) return {start: false, restarts: recent};
  if (end && end.at > 0 && recent.length >= 4) return {start: false, restarts: recent};
  return {start: true, restarts: recent};
}
