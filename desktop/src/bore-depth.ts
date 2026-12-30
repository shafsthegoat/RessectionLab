/** How deep a burr stands in the bone, against the bone surface as it was before anything was cut: what a surgeon reads by
 * eye at the rim of the hole. It says nothing of what is left under the burr. */
import type {Vec3} from './sandbox-probe.ts';

/** The burr's face below the surface it entered, along the shaft (mm; negative: still above it), and where the shaft crosses that surface. */
export interface BoreReading {depthMm: number; entry: Vec3}
/** Two crossings farther apart than this are two bores (mm): about the width of the burr. */
const SAME_BORE_MM = 4;
/** Less than this is the unevenness of a drawn surface, not a depth (mm). */
const LEAST_MM = .1;
const mm = (v: number) => `${v.toFixed(1)} mm`;

/** `faceMm`: how far the cutting face stands ahead of the pose along the shaft; `crossing`: from `backMm` behind the pose to the uncut surface. */
export function boreReading(position: readonly number[], axis: readonly number[], faceMm: number, backMm: number, crossing: number | null): BoreReading | null {
  if (crossing === null) return null;
  const ahead = crossing - backMm;
  return {depthMm: faceMm - ahead, entry: position.map((v, i) => v + ahead * axis[i]) as Vec3};
}

/** The bore each hand is in, or was in last. It is kept while the burr is out of it, until the burr enters the bone elsewhere. */
export class BoreDepths {
  private readonly bores = new Map<string, {instrument: string; entry: Vec3; deepest: number; now: number | null}>();
  /** `reading`: null while the hand is out of the field, or has nothing to be measured against. */
  take(slot: string, instrument: string | undefined, reading: BoreReading | null): string | null {
    let bore = this.bores.get(slot);
    if (bore && instrument !== bore.instrument) { this.bores.delete(slot); bore = undefined; }
    if (reading && instrument && reading.depthMm >= LEAST_MM) {
      if (!bore || Math.hypot(...reading.entry.map((v, i) => v - bore!.entry[i])) > SAME_BORE_MM)
        this.bores.set(slot, bore = {instrument, entry: reading.entry, deepest: 0, now: null});
      bore.now = reading.depthMm;
      bore.deepest = Math.max(bore.deepest, reading.depthMm);
    } else if (bore) bore.now = null;
    if (!bore) return null;
    if (bore.now === null) return `Last bore ${mm(bore.deepest)} below the bone surface`;
    return `Burr ${mm(bore.now)} below the bone surface it entered` + (bore.deepest - bore.now > .25 ? ` · deepest ${mm(bore.deepest)}` : '');
  }
  clear() { this.bores.clear(); }
}
