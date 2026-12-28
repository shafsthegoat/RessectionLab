/** What the Sandbox shows of the reconstruction's own tissue labels.
 *
 * `unassisted` (how every Sandbox opens): nothing in the window derives from a tumour label or from which parenchymal label a cell carries.
 * Cut tissue is coloured from the registered scan (`viewer/scanTissue.ts`), the slices are the source scan alone, a removal is said as a volume and
 * the pointer as a position. No authored plan of the opening is shown or aimed at either: where to go is the operator's to say. Bone, dura, scalp, brain, a drawn vessel, an instrument, a loose piece and liquid keep their names.
 * `assisted`: the labelled visualization (tissue tints, slice overlays, legend, layer controls), unchanged.
 *
 * Display only. The engine, its stream and its recordings carry the labels in both; outside the Sandbox the labelled display always applies. */
import {useEffect, useLayoutEffect, useState} from 'react';
import type {ReactNode} from 'react';
import {surfaceKind} from './viewer/surfacePolicy.ts';
import {rasAffine, transformPoint, type Point3} from './viewer/coordinates.ts';
import type {ViewerWorkspaceSettings} from './viewer/workspaceSettings.ts';
import {pointerText} from './pointer-reading.ts';
import type {ScenarioLine} from './operative-scenarios.ts';

export type FieldDisplay = 'unassisted' | 'assisted';
export const FIELD_DISPLAYS: readonly FieldDisplay[] = ['unassisted', 'assisted'];
/** `display`: what the window showed from `at` (ISO time) on; `outside-sandbox` while another workspace, with its labels, was up; `withheld` while the unassisted
 * display was chosen and could not be given (`unassistedWithheld`), so the field was covered. */
export interface FieldDisplayChange {display: FieldDisplay | 'outside-sandbox' | 'withheld'; at: string}

/** A hidden run chooses the display it opens in before the page loads; without it a Sandbox opens unassisted. */
export const FIELD_DISPLAY_LAUNCH_KEY = 'rl.sandboxFieldDisplay';
function launchDisplay(): FieldDisplay {
  try { return globalThis.localStorage?.getItem(FIELD_DISPLAY_LAUNCH_KEY) === 'assisted' ? 'assisted' : 'unassisted'; }
  catch { return 'unassisted'; }
}

let chosen: FieldDisplay = launchDisplay(), inSandbox = false, withheld = false, history: readonly FieldDisplayChange[] = [];
const listeners = new Set<() => void>();
/** Read by every tissue shader of the window: true while the unassisted display applies. */
export const unassistedUniform = {value: false};

function changed() {
  unassistedUniform.value = inSandbox && chosen === 'unassisted';
  const display = !inSandbox ? 'outside-sandbox' : withheld && chosen === 'unassisted' ? 'withheld' : chosen;
  if (history.at(-1)?.display !== display && (history.length || inSandbox)) history = [...history, {display, at: new Date().toISOString()}];
  // For a take's receipt: which display was up, and when it changed.
  (globalThis as {__rlFieldDisplay?: object}).__rlFieldDisplay = {display, history};
  for (const listener of listeners) listener();
}
export const chosenFieldDisplay = () => chosen;
export const fieldDisplayHistory = () => history;
export const unassisted = () => unassistedUniform.value;
export function chooseFieldDisplay(display: FieldDisplay) { if (display !== chosen) { chosen = display; changed(); } }
/** The Sandbox panel is up (`true`) or has gone (`false`). */
export function showSandboxField(up: boolean) { if (up !== inSandbox) { inSandbox = up; changed(); } }
/** The viewer says whether it has to withhold the unassisted field of the case it shows. */
export function withholdUnassisted(on: boolean) { if (on !== withheld) { withheld = on; changed(); } }
/** The current value, read again whenever the choice or the workspace changes. */
function useCurrent<T>(read: () => T, effect = useLayoutEffect): T {
  const [, again] = useState(0), value = read();
  effect(() => {
    const listener = () => again(n => n + 1);
    listeners.add(listener);
    // It may have changed between this component's first render and here (`SandboxField` announces the Sandbox in its layout effect).
    if (read() !== value) listener();
    return () => { listeners.delete(listener); };
  }, []);
  return value;
}
/** For the panel's words; the viewer uses `useUnassisted`, which is told before anything is painted. */
export const useFieldDisplay = () => useCurrent(chosenFieldDisplay, useEffect);
export const useUnassisted = () => useCurrent(unassisted);
/** Mounted by the Sandbox panel: while it is up, the window follows the Sandbox's display choice. */
export function SandboxField() {
  useLayoutEffect(() => { showSandboxField(true); return () => showSandboxField(false); }, []);
  return null;
}

/** What only the assisted display shows, for a component that reads no display of its own; `instead` stands in its place unassisted. */
export function AssistedOnly({children, instead = null}: {children: ReactNode; instead?: ReactNode}): ReactNode { return useUnassisted() ? instead : children; }

type Layer = {name: string; color?: string; kind?: string; displayKind?: string};
/** One colour for every parenchymal surface seen from outside, whatever its label. */
export const UNASSISTED_BRAIN = '#b38b8b';
export const UNASSISTED_VEIN = '#5a4058';
const named = new Set(['bone', 'skull', 'dura', 'membrane', 'scalp', 'galea', 'outer-head-tissue', 'extracranial']);

/** A layer that exists only because of the lesion label. Its surface is not drawn in the unassisted display: even in the brain's own colour, where it stands is the label's. */
export const isLesionLayer = (layer?: {kind?: string; displayKind?: string}) => /^tumou?r/i.test(layer?.displayKind ?? '') || /^tumou?r/i.test(layer?.kind ?? '');
/** Whether an unassisted field cannot be given: the case labels a lesion and no prepared surface of the whole brain is there to draw. The label surfaces would
 * then be the brain, and the lesion's own would show its shape, drawn or left out. */
export const unassistedWithheld = (layers: readonly {kind?: string; displayKind?: string}[], brainSurface: boolean) => !brainSurface && layers.some(isLesionLayer);
export const UNASSISTED_WITHHELD = 'This start has no prepared brain surface, so its tissue labels would show where the lesion is. Use a start with a prepared brain surface, or the Assisted display.';
/** The settings the viewer draws from in the unassisted display: the user's own, without the choices that show labels or look through tissue. */
export function unassistedSettings(settings: ViewerWorkspaceSettings, layers: readonly Layer[]): ViewerWorkspaceSettings {
  const {clipping: _c, clipBox: _b, obliqueClip: _o, resultInspection: _r, sourcedVesselContext: _v, ...rest} = settings;
  const keeps = (layer: Layer) => named.has(layer.displayKind ?? layer.kind ?? '') || named.has(layer.kind ?? '') || surfaceKind(layer.kind) === 'vessel';
  return {...rest,
    layerOpacity: Object.fromEntries(layers.map(layer => [layer.name, 1])),
    layerColor: Object.fromEntries(layers.filter(layer => !keeps(layer)).map(layer => [layer.name, UNASSISTED_BRAIN])),
    volumeRendering: {...settings.volumeRendering, enabled: false, isolateLabels: false},
    ...(settings.microscope ? {microscope: {...settings.microscope, tissueStyle: 'operative' as const, inspectionTransparency: false, inspectionCutaway: false}} : {})};
}
/** A change made in the unassisted display, as it is stored: the assisted choices it does not show stay as they were. */
export function keepAssistedChoices(next: ViewerWorkspaceSettings, stored: ViewerWorkspaceSettings): ViewerWorkspaceSettings {
  const {clipping, clipBox, obliqueClip, resultInspection, sourcedVesselContext, layerOpacity, layerColor, volumeRendering} = stored, m = stored.microscope;
  return {...next, clipping, clipBox, obliqueClip, resultInspection, sourcedVesselContext, layerOpacity, layerColor, volumeRendering,
    ...(next.microscope ? {microscope: {...next.microscope, tissueStyle: m?.tissueStyle, inspectionTransparency: m?.inspectionTransparency, inspectionCutaway: m?.inspectionCutaway}} : {})};
}

const shown = /^(suction-grip-|local-field$|vessel-)/;
/** The readings beside the field: the pointer gives its position and the declared registration error, never a label or a distance to one. */
export function unassistedReadings(lines: readonly ScenarioLine[], pointer?: {reportedImageRasMm: readonly number[]; registration?: {declaredTargetErrorRmsMm: number} | null} | null): ScenarioLine[] {
  return lines.flatMap(line => shown.test(line.key) ? [line]
    : line.key === 'nav' && pointer ? [{...line, text: pointerText({reportedImageRasMm: pointer.reportedImageRasMm, registrationRmsMm: pointer.registration?.declaredTargetErrorRmsMm})}]
    : line.key === 'map' ? [{...line, tone: 'unknown' as const, text: 'Patient functional response UNKNOWN'}] : []);
}

type Named = {name: string; kind?: string; displayKind?: string};
/** A region the unassisted display may name: bone, dura, scalp and a vessel; every parenchymal region, tumour or not, is `brain`. */
const spoken = (layer: Named) => named.has(layer.displayKind ?? layer.kind ?? '') || named.has(layer.kind ?? '') || surfaceKind(layer.kind) === 'vessel';
/** An engine sentence (a refusal, a working space) with each parenchymal region's name said as `brain`. */
export function unassistedWords(layers: readonly Named[] = []): <T extends string | null | undefined>(text: T) => T {
  const hidden = layers.filter(layer => !spoken(layer)).map(layer => layer.name).sort((a, b) => b.length - a.length);
  return text => (text ? hidden.reduce<string>((said, name) => said.split(name).join('brain'), text) : text) as typeof text;
}
export const unassistedNames = (names: readonly string[], layers?: readonly Named[]) => [...new Set(names.map(unassistedWords(layers)))];
/** Contacts as the unassisted card names them. Two parenchymal regions met by the same part of a tool are one: a second name, even the same, would tell of a boundary. */
export function unassistedContacts<C extends {what: string; kind: string; depthMm: number; part?: string}>(contacts: readonly C[], layers?: readonly Named[]): C[] {
  const words = unassistedWords(layers), met = new Map<string, C>();
  for (const contact of contacts) {
    const what = words(contact.what), key = `${what}|${contact.part}|${contact.kind}`, before = met.get(key);
    if (!before || before.depthMm < contact.depthMm) met.set(key, {...contact, what});
  }
  return [...met.values()];
}

/** The start's words without its plan: an intact head says what it is, not what was planned to be done to it. */
export function unassistedStart<S extends {kind: string; label: string; planLine: string | null}>(start: S): S {
  return start.kind !== 'intact' ? start : {...start, label: 'Started from an intact head', planLine: 'Tracts, function and anything the scans do not show stay UNKNOWN.'};
}
/** Where the slices open: the middle of the scan, not the middle of a label. */
export function scanCentre(volume: {shape: readonly number[]; affine: readonly (readonly number[])[]; frame: string}): Point3 {
  return transformPoint(rasAffine(volume.affine as Parameters<typeof rasAffine>[0], volume.frame), volume.shape.map(n => (n - 1) / 2) as Point3);
}
