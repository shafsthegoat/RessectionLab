// What a hand's tool touches, as the hand card and the tag beside the tip say it, from the engine's own tick (POSE
// revision 4, docs/episode-stream-contract.md). Nothing is asked of the engine afterwards and nothing is kept: a name is
// said while the tick names it. A stream without the fields is worded from the late contact query instead (sandbox.ts).
import {cardDepthText,forceWords,namesStop,PLACED_LOAD_THRESHOLD_N} from './sandbox.ts';
import type {DepthCue} from './sandbox';
import type {AcceptedSlotPose,StopBody,MarginReadings} from './surgical-state-stream';
import {surfaceKind} from './viewer/surfacePolicy.ts';

const limitText = 'held at the contact limit';

export interface TouchFields {stiffForceN?: number | null; stopTip?: StopBody | null; stopShaft?: StopBody | null; instrumentTip?: StopBody | null; instrumentShaft?: StopBody | null}
/** The fields of a hand's accepted pose the words are made of. */
export type TouchedHand = TouchFields & MarginReadings & Pick<AcceptedSlotPose,'gripContents'|'gripReactionN'> & {softReactionN?: number; stopForceN?: number; held?: boolean; grip?: boolean; instrument?: string};
export function jawHoldText(hand?: TouchedHand): string {
  if (!hand?.gripContents) return 'Jaws gripping';
  const what = {attached: 'Attached tissue', free: 'Free piece', mixed: 'Attached tissue and free piece'}[hand.gripContents];
  return hand.gripReactionN === undefined ? what : `${what} · ${forceWords(hand.gripReactionN)}`;
}
/** A retractor holding where it was placed rests on what it touches: it is not a stopped hand. */
const placedHere = (h: TouchedHand) => !!h.held && !h.grip && h.instrument === 'brain_retractor';
export interface Touch {
  /** "estimated bone at the tip, estimated vein against the shaft"; empty where only the hand's own limit holds it. */
  on: string;
  /** What the named stiff things push the tool with, together, N (null: UNKNOWN; absent: only a free piece is met, whose push is not theirs). */
  forceN?: number | null;
  /** More than one thing is named: the force is not divided among them. */
  together: boolean;
  /** The blood vessels among them, "estimated vein": what load they bear without harm is not modelled. */
  vessels?: string;
}

const vesselBodies = new Set<StopBody>(['vein', 'artery', 'vessel']);
/** A contact limit is the hand's own, met against nothing: it has no body's word. */
const bodyWords: Record<StopBody, string | null> = {bone: 'bone', dura: 'dura', foldedDura: 'folded dura', foldedScalp: 'folded scalp', vein: 'vein', artery: 'artery',
  otherInstrument: 'the other instrument', placedInstrument: 'the holding instrument', contactLimit: null, vessel: 'vessel', scalp: 'scalp', tissue: 'stiff tissue',
  looseBody: 'a loose piece'};
type Layer = {kind?: string; provenance?: string};
/** The case's layers a stop body can be of (`bindings`: scalp is every stiff soft tissue of the head outside the brain). */
function layersOf(body: StopBody, layers: ReadonlyArray<Layer>): ReadonlyArray<Layer> {
  const kinds: Partial<Record<StopBody, string[]>> = {bone: ['bone', 'skull', 'diploe'], dura: ['dura'], foldedDura: ['dura'], scalp: ['scalp', 'galea'],
    foldedScalp: ['scalp', 'galea'], vein: ['vein'], artery: ['artery']};
  return body === 'vessel' ? layers.filter(l => surfaceKind(l.kind) === 'vessel') : layers.filter(l => kinds[body]?.includes(l.kind ?? ''));
}
/** The body's words, said to be an estimate (or assumed) where every layer of its kind in the case is one. */
function bodyName(body: StopBody, layers: ReadonlyArray<Layer>): string | null {
  const words = bodyWords[body], own = layersOf(body, layers);
  if (!words) return null;
  const all = (provenance: string) => own.length > 0 && own.every(l => l.provenance === provenance);
  // Layers of one kind from different sources: the tick does not say which was met.
  const mixed = own.length > 0 && !own.every(l => l.provenance === own[0].provenance) && own.some(l => l.provenance === 'estimated' || l.provenance === 'assumed');
  return all('estimated') ? `estimated ${words}` : all('assumed') ? `assumed ${words}` : mixed ? `${words} (mixed sources)` : words;
}

/** What the tick names: null when nothing, undefined on a stream without the fields. A code this page does not know is met and unnamed. */
export function touchOf(h: TouchFields | undefined, layers: ReadonlyArray<Layer> = []): Touch | null | undefined {
  if (h?.stiffForceN === undefined) return undefined;
  const end = (...bodies: (StopBody | null | undefined)[]) =>
    bodies.map(body => body === null ? null : body === undefined ? 'something this view cannot name' : bodyName(body, layers)).filter(n => n !== null);
  const tip = end(h.stopTip, h.instrumentTip), shaft = end(h.stopShaft, h.instrumentShaft);
  // The limit comes as the tip's and only when nothing else is named; it is said whatever the tissue pushes, with no body made up for it.
  if (!tip.length && !shaft.length) return h.stopTip === 'contactLimit' ? {on: '', together: false} : null;
  const tipWords = tip.join(' and '), shaftWords = shaft.join(' and ');
  const on = tipWords === shaftWords ? `${tipWords} at the tip and against the shaft`
    : [tip.length && `${tipWords} at the tip`, shaft.length && `${shaftWords} against the shaft`].filter(Boolean).join(', ');
  // A free piece comes as the tip's and has no place on the tool.
  if (h.stopTip === 'looseBody' && tip.length === 1 && !shaft.length) return {on: tipWords, together: false};
  const vessels = end(...[h.stopTip, h.stopShaft].filter(body => !!body && vesselBodies.has(body)));
  return {on, forceN: h.stiffForceN, together: new Set([...tip, ...shaft]).size > 1, ...(vessels.length ? {vessels: [...new Set(vessels)].join(' and ')} : {})};
}

/** What a hand is on for a Bring or a last effect: the tick's own names where the stream has them, and then nothing else is asked, so an
 * answer still on its way or one kept from before cannot name what has been left or withdrawn. On an older stream, `ask`'s answer. */
export async function namedNow(hand: TouchFields | null | undefined, layers: ReadonlyArray<Layer>, ask: () => Promise<string | null>): Promise<string | null> {
  const touch = touchOf(hand ?? undefined, layers);
  return touch === undefined ? ask() : touch?.on || null;
}
/** The note of a hand the engine stopped at contact: what it was on in that tick (a last effect is history, and says so); without the
 * tick's fields `kept`, what a query found at this pose. */
export function stopNote(hand: TouchFields | null | undefined, layers: ReadonlyArray<Layer>, kept: string | null): string {
  const touch = touchOf(hand ?? undefined, layers);
  if (touch === undefined) return kept ?? 'Stopped at contact.';
  return touch?.on ? `Stopped at contact · it was on ${touch.on}.` : 'Stopped at contact.';
}
/** The sentence of what is touched: a stop where the stiff things push with a load (or their push is UNKNOWN while the hand
 * pushes past the tissue), else a touch, then their own force. `resting`: a placed instrument, which is not a stopped hand. */
const stops = (h: {softReactionN?: number; stopForceN?: number}, force: number | null | undefined) =>
  force === null ? namesStop(h) : force !== undefined && force >= PLACED_LOAD_THRESHOLD_N;
export function touchText(h: {softReactionN?: number; stopForceN?: number}, touch: Touch, resting = false, loadName = ''): string {
  const force = touch.forceN;
  const stop = !resting && stops(h, force);
  if (!touch.on) return limitText;
  // A free piece's push is not part of the stiff things' force and no other field gives it.
  const said = force === undefined || force === null ? 'force unknown' : force === 0 ? 'no load' : loadName + forceWords(force) + (touch.together ? ' together' : '');
  return [`${stop ? 'stopped on' : 'touching'} ${touch.on}`, said, vesselText(touch, stop)].filter(Boolean).join(' · ');
}
/** A vessel that is pressed on: no injury by a blunt load is modelled and no published limit is known, so the sentence that names it
 * under load says its tolerance is UNKNOWN. Loaded: the stiff things' force is above zero, or the hand stands stopped on them; with
 * several things named the force is not divided, so the vessel may bear none of it. A force the engine does not resolve may be a load. */
function vesselText({vessels, forceN, together}: Touch, stop: boolean): string | null {
  if (!vessels || forceN === 0) return null;
  if (!stop && typeof forceN !== 'number') return `${vessels} tolerance UNKNOWN`;
  return `${vessels} ${together || forceN == null ? 'may be loaded' : 'loaded'} · tolerance UNKNOWN`;
}

export function marginWords(h: MarginReadings): string {
  const parts: string[] = [];
  if (h.underEdgeMm !== undefined && h.underEdgeMm > 0) parts.push(`foot under edge ${h.underEdgeMm.toFixed(2)} mm`);
  else if (h.footAgainstBone) parts.push('foot against bone');
  if (h.footLoadN !== undefined && h.footLoadN > 0) parts.push(`soft contact on foot ${forceWords(h.footLoadN)}`);
  else if (h.softContactN !== undefined && h.softContactN > 0) parts.push(`soft contact ${forceWords(h.softContactN)}`);
  if (h.tableAngleDeg !== undefined) parts.push(`about ${Math.round(h.tableAngleDeg)}° from local perpendicular`);
  return parts.join(' · ');
}

/** Everything the card and the tag can say of each hand's pose, as they would word it: any change of it redraws them at once.
 * A force is told apart from zero however small it is, and by the thresholds the words turn on. */
export function wordedKey(slots: Record<string, TouchedHand & {instrument?: string; inserted?: boolean; placed?: boolean; active?: boolean; contact?: boolean; contactLimited?: boolean; reactionN?: number; placedReactionN?: number}>): string {
  const force = (n: number | null | undefined) => n === undefined ? '' : n === null ? '?' : n === 0 ? '0' : `${forceWords(n)}${n >= PLACED_LOAD_THRESHOLD_N ? '!' : ''}`;
  return Object.entries(slots).map(([name, h]) => [name, h.instrument, h.inserted, h.contact, h.contactLimited, h.held, h.grip, h.gripContents, force(h.gripReactionN), h.active, h.placed,
    force(h.reactionN), force(h.softReactionN), force(h.stopForceN), force(h.placedReactionN), force(h.stiffForceN), namesStop(h),
    marginWords(h), String(h.stopTip), String(h.stopShaft), String(h.instrumentTip), String(h.instrumentShaft)].join(':')).join('|');
}
/** What the card and the tag know of a hand. With the tick's fields (`said` is a sentence, or null when nothing is named) nothing the late
 * query found is used. Without them `said` is undefined and `found`, the query's answer, words it as before. */
export function feltBy(forces: TouchedHand | undefined, found: {on: string | null; stiff: boolean} | null, layers?: ReadonlyArray<Layer>) {
  const touch = touchOf(forces, layers);
  if (touch === undefined) return {said: undefined, on: found?.on ?? null, stiff: !!found?.stiff, stopped: !!forces && namesStop(forces)};
  // The stiff reading is shared when both ends touch. Keep it distinct from the soft load on the foot.
  const tip = forces?.stopTip || forces?.instrumentTip, shaft = forces?.stopShaft || forces?.instrumentShaft;
  const loadName = forces?.footLoadN || forces?.softContactN
    ? tip && shaft ? 'combined stiff load ' : shaft ? 'shaft load ' : tip ? 'tip load ' : 'stiff load '
    : '';
  const contact = touch ? touchText(forces!, touch, placedHere(forces!), loadName) : null;
  const said = [contact, forces && marginWords(forces)].filter(Boolean).join(' · ') || null;
  return {said, on: null, stiff: !!touch && touch.forceN !== undefined, stopped: !!said?.startsWith('stopped')};
}
/** Only a stopped tip has a path length. A turn can load the shaft without moving the tip at all. */
export interface LastStop {body: StopBody; shaft?: true; instrument?: string; at: readonly number[]; left: readonly number[]; touching: boolean; clear: number}
const CLEAR_FRAMES = 20;
/** What the hand met, and no more: a tip the card calls stopped renews it, going on in contact moves `left` along, and a new touch after the tool stood
 * clear, or another instrument, forgets it. Distances are taken across the shaft: drawing a tool out along itself is not going on. */
export function lastStop(kept: LastStop | undefined, hand: (TouchedHand & Pick<AcceptedSlotPose, 'position' | 'quaternion' | 'contact' | 'contactLimited' | 'inserted'>) | undefined): LastStop | undefined {
  if (!hand || kept && kept.instrument !== hand.instrument) return hand ? lastStop(undefined, hand) : kept;
  const body = hand.stopTip, touching = hand.inserted && (hand.contact || (hand.softReactionN ?? 0) > 0);
  if (hand.inserted && body && body !== 'contactLimit' && body !== 'looseBody' && stops(hand, hand.stiffForceN))
    return {body, instrument: hand.instrument, at: [...hand.position], left: [...hand.position], touching: true, clear: 0};
  // Evidence from a submitted pose only. A later proximity query cannot
  // establish that an unloaded shaft was blocked while the hand turned.
  const side = hand.stopShaft ?? hand.instrumentShaft;
  if (hand.inserted && !body && !hand.instrumentTip && side && side !== 'looseBody' && !placedHere(hand) &&
      (stops(hand, hand.stiffForceN) || hand.contactLimited))
    return {body: side, shaft: true, instrument: hand.instrument, at: [...hand.position], left: [...hand.position], touching: true, clear: 0};
  if (!kept) return undefined;
  if (kept.shaft) {
    if (!hand.inserted || (touching && kept.clear > CLEAR_FRAMES)) return undefined;
    return {...kept, touching: side === kept.body, clear: touching ? 0 : kept.clear + 1};
  }
  if (!touching) return {...kept, touching: false, clear: kept.clear + 1};
  if (kept.clear > CLEAR_FRAMES) return undefined;
  const [x, y, z, w] = hand.quaternion, shaft = [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)];
  const gone = hand.position.map((v, i) => v - kept.left[i]), along = gone.reduce((sum, v, i) => sum + v * shaft[i], 0);
  return {...kept, left: kept.left.map((v, i) => v + gone[i] - along * shaft[i]), touching: true, clear: 0};
}
/** The line it makes on the card; null while the tool still stands on it. */
export function lastStopText(stop: LastStop | undefined, layers: ReadonlyArray<Layer> = []): string | null {
  const name = stop && bodyName(stop.body, layers);
  if (!name) return null;
  if (stop.shaft) return stop.touching ? null : `Last shaft stop · ${name}`;
  const mm = Math.round(Math.hypot(...stop.at.map((v, i) => v - stop.left[i])));
  if (stop.touching) return mm < 1 ? null : `Last stopped by ${name} ${mm} mm back`;
  return mm < 1 ? `Stopped by ${name} until it left the tissue` : `Last stopped by ${name} ${mm} mm before it left the tissue`;
}
/** The depth words beside a sentence that already says what is touched: "Touching" and where at the side are not said twice. */
export function besideTouch(words: string | null): string | null {
  if (words === null || !words.startsWith('Touching')) return words;
  const ahead = words.split(' · ')[1];
  return ahead ? ahead.charAt(0).toUpperCase() + ahead.slice(1) : null;
}
type Words = {words: string | null; atLimit: boolean; text: string | null};
/** The selected hand's depth line: the depth words, then the forces (`handForceText`, which carries the sentence). */
export function touchDepthText(words: Words, felt: {said?: string | null; stopped: boolean}, forces: string | null): string | null {
  if (!felt.said) return cardDepthText(words, forces, felt.stopped);
  return [besideTouch(words.words), forces, words.atLimit && !felt.stopped && !felt.said.startsWith(limitText) ? limitText : null].filter(Boolean).join(' · ') || null;
}
/** The instrument a hand is still drawn with after a tool change, or null. The engine's pose names the new tool at once; the picture
 * keeps the old one until the new one's shape has arrived (`drawn` is the hand's entry of the viewer's own frame record). */
export function stillDrawn(drawn: {instrument?: string; visible?: boolean; inView?: boolean} | undefined, held: string | undefined): string | null {
  if (!held || !drawn?.instrument || drawn.instrument === held) return null;
  return drawn.visible !== false || drawn.inView ? drawn.instrument : null;
}
const capital = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);
export const touchingLine = (forces: string | null) => forces && capital(forces);
/** The tag beside the tip, from a stream with the tick's fields: the card's own words of what is touched and what pushes back,
 * and how far the surface ahead still is where the drawn tip is clear of it. */
export function touchTag(cue: DepthCue, words: Words, felt: {said?: string | null; stopped: boolean}, forces: string | null): DepthCue {
  return {...cue, state: felt.said ? 'touching' : cue.state, text: touchDepthText(words, felt, forces)};
}
