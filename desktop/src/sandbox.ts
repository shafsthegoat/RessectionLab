// Pure helpers of the Sandbox mode of Rehearse (docs/desktop-workflow.md "Sandbox"). The Sandbox is the Rehearse tab
// with a `sandbox` flag: one useSurgical hook, one episode controller, one LiveManipulation, one viewer. Nothing here
// touches React, the DOM or the bridge; the hook injects the port that does.
import type {SurgicalResponse,SurgicalTool} from './surgical-types';
import type {EpisodeGoal,EpisodeInputEffect,EpisodeSlot} from './surgical-episode';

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
 * LiveManipulation (arrows, W/S, Q/E, Space, G, X, P, Escape). Tab takes the other hand and [ ] step through the tool tray;
 * a focused button keeps Tab for ordinary keyboard navigation. */
export function sandboxHotkey(event: {code: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; repeat: boolean;
  shiftKey?: boolean; target?: unknown}): 'mode' | 'pause' | 'hand' | 'toolNext' | 'toolPrevious' | null {
  if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return null;
  const target = event.target as {tagName?: string; isContentEditable?: boolean; getAttribute?: (name: string) => string | null} | null | undefined;
  const tag = target?.tagName?.toUpperCase();
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target?.isContentEditable) return null;
  if (event.code === 'Tab') {
    // Tab moves between hands from the field, the steering pad or the page itself; anywhere else it is keyboard navigation.
    const steering = target?.getAttribute?.('role') === 'application' || target?.getAttribute?.('data-operative-steering') !== undefined &&
      target?.getAttribute?.('data-operative-steering') !== null;
    return !event.shiftKey && (!tag || tag === 'BODY' || steering) ? 'hand' : null;
  }
  return event.code === 'KeyM' ? 'mode' : event.code === 'KeyK' ? 'pause' : event.code === 'BracketRight' ? 'toolNext'
    : event.code === 'BracketLeft' ? 'toolPrevious' : null;
}

export type SandboxRun = 'starting' | 'running' | 'pausing' | 'paused' | 'resetting' | 'ending';

/** The status line: only whether the session is running or paused, the session clock and, when it is true, that the
 * engine is slower than real time. What a hand just did is shown on its own card (HandNotes). */
export function sandboxStatus(state: {episode: {paused?: boolean; behind: boolean; simulatedS?: number | null} | null; intent: 'run' | 'paused';
  pausing: boolean; resetting: boolean; ending: boolean; clockS?: number | null}): {run: SandboxRun; text: string; clock: string | null} {
  const e = state.episode;
  const seconds = state.clockS !== undefined ? state.clockS : e?.simulatedS;
  const clock = seconds != null && Number.isFinite(seconds) ? sandboxClockText(seconds) : null;
  if (state.ending) return {run: 'ending', text: 'Ending…', clock};
  if (state.resetting) return {run: 'resetting', text: 'Resetting…', clock: null};
  if (e?.paused) return {run: 'paused', text: 'Paused', clock};
  if (state.pausing) return {run: 'pausing', text: 'Pausing…', clock};
  if (!e) return state.intent === 'paused' ? {run: 'paused', text: 'Paused', clock} : {run: 'starting', text: 'Starting…', clock};
  return {run: 'running', text: e.behind ? 'Running · slower than real time' : 'Running · real time', clock};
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

// --- the tool tray ----------------------------------------------------------------------------------------------------
export interface TrayTool {id: string; name: string; short: string}
export interface ToolGroup {category: string; tools: TrayTool[]}
/** The order a surgeon reaches for them; a category the catalogue adds that is not listed follows, in catalogue order. */
const categoryOrder = ['Bone', 'Removal', 'Cutting', 'Separation', 'Manipulation', 'Fluid', 'Energy', 'Mapping', 'Hemostasis', 'Field materials', 'Closure'];
/** The tray's groups, from the episode's own catalogue (its `category` field): nothing here names a tool. */
export function toolGroups(catalog: readonly Pick<SurgicalTool, 'id' | 'name' | 'category'>[]): ToolGroup[] {
  const groups = new Map<string, TrayTool[]>();
  for (const tool of catalog) {
    const category = tool.category || 'Other';
    if (!groups.has(category)) groups.set(category, []);
    groups.get(category)!.push({id: tool.id, name: tool.name, short: tool.name.split(' / ')[0]});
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
const applyVerbs: Record<string, string> = {remove: 'removes tissue', coagulate: 'coagulates', suction: 'aspirates', irrigate: 'irrigates',
  incise: 'cuts', transect: 'cuts', sheet_cut: 'cuts membrane', dissect: 'dissects', elevate: 'elevates', retract: 'retracts', grasp: 'grasps',
  probe: 'stimulates', kerf: 'cuts bone', burr: 'drills bone', apply_clip: 'applies a clip', place_dressing: 'places a dressing',
  approximate: 'approximates tissue', fixate: 'fixes bone'};
export interface HandKeys {
  /** Space, held: what applying does for this tool. */
  apply: string;
  /** G: a hold the hand keeps until it is released. `momentary` (suction): held key, released with the key. */
  take: null | {type: 'suction' | 'hold' | 'grasp'; momentary: boolean; noun: string};
  /** X: pull what is grasped out (only for a grasping tool). */
  extract: boolean;
  /** What a held Space adds to the tool's parameters: jaws, electrodes and blades act closed (the engine acts at <= 0.5 mm). */
  closing: Record<string, number>;
}
/** How far the closing stroke of a hold or grasp may advance along the shaft, and how fast (mm, mm/s). An inactive
 *  instrument stops at contact short of the tissue, so an in-place hold or grasp there takes nothing. */
export const takeStroke = {advanceMm: 4, speedMmPerSecond: 2};
const closedJaws = new Set(['grasp', 'coagulate', 'transect', 'sheet_cut']);
/** The pose `mm` ahead of `pose` along the shaft (the tool's +z). */
export function advanceAlongShaft(pose: {position: readonly number[]; quaternion: readonly number[]}, mm: number) {
  const [x, y, z, w] = pose.quaternion, n = Math.hypot(x, y, z, w) || 1;
  const [a, b, c, d] = [x / n, y / n, z / n, w / n];
  const axis = [2 * (a * c + d * b), 2 * (b * c - d * a), 1 - 2 * (a * a + b * b)];
  return {position: pose.position.map((v, i) => v + axis[i] * mm) as [number, number, number],
    quaternion: [a, b, c, d] as [number, number, number, number]};
}
export function handKeys(tool: Pick<SurgicalTool, 'effect' | 'id'> | undefined, suctionGrip: boolean): HandKeys {
  const effect = tool?.effect ?? '';
  const apply = applyVerbs[effect] ?? 'applies the tool';
  const closing: Record<string, number> = closedJaws.has(effect) ? {jawOpeningMm: 0} : {};
  if (effect === 'retract') return {apply, take: {type: 'hold', momentary: false, noun: 'tissue held by the retractor'}, extract: false, closing};
  if (effect === 'grasp') return {apply, take: {type: 'grasp', momentary: false, noun: 'grasped tissue'}, extract: true, closing};
  if (effect === 'suction' && suctionGrip) return {apply, take: {type: 'suction', momentary: true, noun: 'tissue held by suction'}, extract: false, closing};
  return {apply, take: null, extract: false, closing};
}
/** The goal G sends for a hand: take (nothing held yet) or release (held). Suction is a momentary grip owned by LiveManipulation. */
export function takeGoal(keys: HandKeys, slot: EpisodeSlot, held: boolean, parameters: Record<string, number>,
  accepted?: {position: readonly number[]; quaternion: readonly number[]}): EpisodeGoal | null {
  const take = keys.take;
  if (!take || take.momentary) return null;
  if (held) return {kind: 'release', slot};
  // The episode's closing stroke (episode stream contract, `hold` and `grasp` with a pose): the hand advances along its
  // shaft at the stroke speed until it holds. The goal names no path (the panel's path-carrying hold is refused).
  const stroke = accepted ? {pose: advanceAlongShaft(accepted, takeStroke.advanceMm), speedMmPerSecond: takeStroke.speedMmPerSecond} : {};
  return take.type === 'hold' ? {kind: 'hold', slot, ...stroke} : {kind: 'grasp', slot, parameters: {...parameters, ...keys.closing}, ...stroke};
}
/** The goal X sends: pull out what the hand grasps. Nothing is sent when nothing is held. */
export function extractGoal(keys: HandKeys, slot: EpisodeSlot, held: boolean): EpisodeGoal | null {
  return keys.extract && held ? {kind: 'extract', slot} : null;
}
/** The keys line of a hand card. */
export function handKeysText(keys: HandKeys, held: boolean) {
  return [`Space (hold) ${keys.apply}`,
    keys.take ? keys.take.momentary ? 'G (hold) grips tissue' : held ? 'G releases' : `G ${keys.take.type === 'grasp' ? 'grasps' : 'holds'} tissue` : null,
    keys.extract ? 'X extracts' : null].filter(Boolean).join(' · ');
}
/** What a hand holds, in words, or null. */
export function holdingText(tool: string | undefined, keys: HandKeys, live: {grip: boolean; held: boolean} | undefined) {
  if (!live || !(live.grip || live.held)) return null;
  return `Holding · ${keys.take?.noun ?? 'tissue'}${tool ? ' (' + tool.split(' / ')[0] + ')' : ''}`;
}

// --- the engine's words, plain -------------------------------------------------------------------------------------------
const reasonWords: Record<string, string> = {
  EPISODE_PAUSED: 'the session is paused', NO_TISSUE_IN_CUTTING_REGION: 'no tissue in the cutting region',
  CUTTING_CAPACITY_BELOW_SUB_SAMPLE: 'the cut was below the smallest removable amount',
  NO_RETAINED_MATERIAL_OR_LIQUID_CHANGE: 'nothing was removed or aspirated', TOOL_STATE_ALREADY_SET: 'the instrument was already in that state',
  NO_GOAL_TO_CANCEL: 'nothing to stop'};
/** Benign no-ops of steering that are not worth saying. */
const quietReasons = new Set(['TARGET_ALREADY_REACHED', 'ZERO_STEERING_VELOCITY', 'NO_GOAL_TO_CANCEL', 'TOOL_STATE_ALREADY_SET']);
/** An engine reason as a sentence a person can read: codes become words, `CODE: message` keeps its message. */
export function plainReason(reason: string | null | undefined): string {
  const text = (reason ?? '').trim();
  if (!text) return 'the engine gave no reason';
  const word = /^[A-Z][A-Z0-9_]+$/.test(text) ? text : /^([A-Z][A-Z0-9_]+):\s*(.+)$/.exec(text)?.[2];
  if (word === text) return reasonWords[text] ?? text.toLowerCase().replace(/_/g, ' ');
  return (word ?? text).replace(/\.$/, '');
}
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1) + (/[.…]$/.test(text) ? '' : '.');

export type NoteTone = 'effect' | 'none' | 'refused';
export interface HandNote {text: string; tone: NoteTone; at: number}
const appliedWords: Record<string, string> = {remove: 'Removed tissue', coagulate: 'Coagulated tissue', suction: 'Aspirated', irrigate: 'Irrigated',
  incise: 'Cut tissue', transect: 'Cut tissue', sheet_cut: 'Cut membrane', dissect: 'Dissected', elevate: 'Elevated', retract: 'Retracted', grasp: 'Grasped',
  probe: 'Stimulated', kerf: 'Cut bone', burr: 'Drilled bone', apply_clip: 'Applied a clip', place_dressing: 'Placed a dressing'};
/** The last effect of a hand's engine effect row in plain words, or null when the row says nothing worth showing (a plain move). */
export function effectNote(effect: EpisodeInputEffect, tool?: Pick<SurgicalTool, 'effect'>): {text: string; tone: NoteTone} | null {
  if (effect.status === 'superseded' || effect.status === 'cancelled') return null;
  const reason = effect.noEffectReason ?? null;
  if (effect.status === 'refused' || effect.status === 'rejected') {
    if (reason && quietReasons.has(reason)) return null;
    return {text: sentence('Refused: ' + plainReason(reason)), tone: 'refused'};
  }
  const parts: string[] = [];
  if ((effect.removedSubSamples ?? 0) > 0 || (effect.removedCells ?? 0) > 0) parts.push('Removed tissue');
  if ((effect.aspiratedMm3 ?? 0) > 0) parts.push(`${parts.length ? 'a' : 'A'}spirated ${effect.aspiratedMm3!.toFixed(2)} mm³`);
  if (parts.length) return {text: sentence(parts.join(' · ')), tone: 'effect'};
  if (effect.contactStop) return {text: 'Stopped at contact.', tone: 'effect'};
  if (effect.operation === 'apply' || effect.operation === 'activate') {
    if (reason && quietReasons.has(reason)) return null;
    if (reason) return {text: sentence('Nothing happened: ' + plainReason(reason)), tone: 'none'};
    if (effect.toolStateChanged || effect.materialChanged || effect.liquidChanged)
      return {text: sentence(effect.operation === 'apply' ? appliedWords[tool?.effect ?? ''] ?? 'Applied' : 'Activated'), tone: 'effect'};
    return {text: tool?.effect === 'coagulate' && effect.operation === 'apply' ? 'Coagulated tissue.' : effect.operation === 'apply' ? 'Applied · nothing measurable changed.' : 'Activated.', tone: 'effect'};
  }
  return null;
}
/** What a finished discrete goal did, in plain words, for the hand's card; null for steering goals that ended normally. */
export function goalNote(event: {goal: string; status: string; outcomeClass: string | null; reason?: string | null}, noPurchase = false): {text: string; tone: NoteTone} | null {
  const discrete = ['hold', 'release', 'grasp', 'extract', 'activate', 'deactivate', 'exchange', 'withdraw'].includes(event.goal);
  if (event.status === 'cancelled' || event.status === 'replaced' || event.status === 'superseded') return null;
  const refused = event.status === 'refused' || event.status === 'rejected' || (event.outcomeClass ?? '').startsWith('refused');
  if (refused) return {text: sentence('Refused: ' + plainReason(event.reason ?? ({'refused-tool': 'the instrument is not in the right state', 'refused-workspace': 'outside the workspace',
    'refused-guard': 'a guard stopped it', 'refused-other': 'the engine refused it'} as Record<string, string>)[event.outcomeClass ?? ''] ?? null)), tone: 'refused'};
  if (!discrete) return event.outcomeClass === 'contact-stop' ? {text: 'Stopped at contact.', tone: 'effect'}
    : event.outcomeClass === 'contact-limit' ? {text: 'Contact limit reached.', tone: 'effect'} : null;
  if (event.status !== 'done' && event.status !== 'accepted') return null;
  const done: Record<string, string> = {hold: noPurchase ? 'Hold requested · nothing was held.' : 'Hold taken.', grasp: noPurchase ? 'Grasp requested · nothing was grasped.' : 'Grasp taken.',
    release: 'Released.', extract: 'Extracted.', activate: 'Activated.', deactivate: 'Deactivated.', exchange: 'Instrument exchanged.', withdraw: 'Withdrawn.'};
  return {text: done[event.goal], tone: noPurchase ? 'none' : 'effect'};
}

/** The last thing each hand did, shown on its card and fading to neutral after `fadeMs`. Repeats of the same note refresh its
 * time without being a change (`take` returns true only when the words changed). */
export class HandNotes {
  static readonly fadeMs = 6000;
  private readonly notes = new Map<string, HandNote>();
  take(slot: string, note: {text: string; tone: NoteTone} | null, now: number) {
    if (!note) return false;
    const before = this.notes.get(slot);
    this.notes.set(slot, {...note, at: now});
    return before?.text !== note.text || before?.tone !== note.tone || now - before.at >= HandNotes.fadeMs;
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
  clear() { this.notes.clear(); }
}

// --- changing a hand's tool: withdraw, then exchange ----------------------------------------------------------------------
export interface HandNow {instrument: string; inserted: boolean; active: boolean; grip: boolean; held: boolean}
export interface GoalResult {ok: boolean; /** the engine's status for the goal; `cancelled` when something stopped it first. */ status: string; reason: string | null}
export interface ToolChangePort {
  hand(slot: EpisodeSlot): HandNow | null;
  /** Send one goal and resolve when the engine has ended it. */
  send(goal: EpisodeGoal): Promise<GoalResult>;
  /** Resolve true when the hand's newest pose satisfies `ready`, false after `ms`. */
  whenHand(slot: EpisodeSlot, ready: (hand: HandNow) => boolean, ms: number): Promise<boolean>;
}
export type ToolChangeStage = 'deactivating' | 'withdrawing' | 'exchanging';
export const toolChangeText: Record<ToolChangeStage, string> = {deactivating: 'Switching the tool off…', withdrawing: 'Withdrawing…', exchanging: 'Exchanging…'};
const handLabel = (slot: string) => slot === 'left' ? 'left' : 'right';
/** The one-click sequence behind a tray button: switch off, withdraw if inserted, then exchange. Every stop is told in words: a
 * refusal names the engine's reason, and a stop partway says where the hand was left. */
export async function changeTool(port: ToolChangePort, slot: EpisodeSlot, to: string, progress: (stage: ToolChangeStage) => void,
  toolName: (id: string) => string = id => id): Promise<{ok: boolean; message: string | null}> {
  const now = port.hand(slot);
  if (!now) return {ok: false, message: 'The hand state is not available yet.'};
  if (now.instrument === to) return {ok: true, message: null};
  if (now.grip || now.held) return {ok: false, message: 'Release the held tissue first (press G), then choose the tool.'};
  const stopped = (result: GoalResult, doing: string, left: string) => result.status === 'cancelled' || result.status === 'replaced' || result.status === 'superseded'
    ? `Stopped while ${doing}. ${left}` : `${sentence(`The ${handLabel(slot)} hand could not ${doing === 'exchanging' ? 'exchange tools' : doing === 'withdrawing' ? 'withdraw' : 'switch off'}: ${plainReason(result.reason)}`)} ${left}`;
  if (now.active) {
    progress('deactivating');
    const off = await port.send({kind: 'deactivate', slot});
    if (!off.ok) return {ok: false, message: stopped(off, 'switching off', `The ${handLabel(slot)} hand's tool is still on.`)};
  }
  if (port.hand(slot)?.inserted ?? now.inserted) {
    progress('withdrawing');
    const out = await port.send({kind: 'withdraw', slot});
    if (!out.ok) return {ok: false, message: stopped(out, 'withdrawing', `The ${handLabel(slot)} hand is partly withdrawn; choose the tool again to continue.`)};
    if (!await port.whenHand(slot, hand => !hand.inserted, 5000))
      return {ok: false, message: `The withdrawal finished but the ${handLabel(slot)} hand still reads as inserted. Choose the tool again.`};
  }
  progress('exchanging');
  const swapped = await port.send({kind: 'exchange', slot, instrument: to});
  if (!swapped.ok) return {ok: false, message: stopped(swapped, 'exchanging', `The ${handLabel(slot)} hand is withdrawn and still holds the ${toolName(now.instrument)}.`)};
  return {ok: true, message: null};
}
