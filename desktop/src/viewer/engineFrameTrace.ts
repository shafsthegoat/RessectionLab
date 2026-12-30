/** Per-frame record of what the ENGINE changed in the drawn picture (display only; the live harness's
 * "visible physical change rate" and input-to-visible metrics read it from `anatomy-frame`).
 *
 * Install points mark a kind when they change what is drawn because of an accepted engine state:
 *   pose      an instrument's drawn position, orientation, activation or insertion changed
 *   geometry  removal or cavity geometry changed (field-wall result, modeled surface commit, bone/flap cut)
 *   tissue    tissue displacement changed (accepted surface motion, registered source motion)
 *   liquid    the drawn liquid changed (level bodies, pools, field films from the fluid ledger)
 * `take()` returns the kinds marked since the previous submitted frame and clears them, with the state
 * whose instrument poses are drawn (`poseStateId`), the drawn pose of each slot, and the state whose
 * geometry is completely drawn (`settledStateId`, null while any deferred layer is pending). Nothing here
 * changes a picture. */
export type EngineChangeKind = 'pose' | 'geometry' | 'tissue' | 'liquid';
export interface DrawnSlot {position: number[]; quaternion: number[]; active: boolean; inserted: boolean; instrument?:string;visible?:boolean;
  /** Tissue reaction on the drawn stay currently in this hand. A parked instrument reports through POSE. */
  stayForceN?:number;
  /** The opening the jaws are drawn at, where the pose stream gives one. */ jawOpeningMm?:number}
export interface EngineFrameRecord {
  changed: EngineChangeKind[];
  poseStateId: string | null;
  geometryStateId: string | null;
  settledStateId: string | null;
  slots: Record<string, DrawnSlot> | null;
  /** The engine tick (POSE revision or live quantum) whose poses are drawn, when the poses came from a stream. */
  poseRevision: number | null;
  /** Recorded removal of the geometry state (removal-field sub-samples and whole cells). */
  removal: {subSamples: number | null; cells: number; revision?:number} | null;
}

const poseKey = (slots: Record<string, DrawnSlot>) =>
  Object.keys(slots).sort().map(name => {
    const s = slots[name];
    return name + ':' + (s.instrument??'') + ':' + s.position.join(',') + ':' + s.quaternion.join(',') + ':' + (s.active ? 1 : 0) + (s.inserted ? 1 : 0) + ':' + (s.jawOpeningMm ?? '');
  }).join('|');

export class EngineFrameTrace {
  private marked = new Set<EngineChangeKind>();
  private slots: Record<string, DrawnSlot> | null = null;
  private key = '';
  poseStateId: string | null = null;
  poseRevision: number | null = null;
  geometryStateId: string | null = null;
  private removal: EngineFrameRecord['removal'] = null;

  mark(kind: EngineChangeKind) { this.marked.add(kind); }

  /** The accepted poses now drawn for `stateId`; marks `pose` only when a drawn pose or activation differs. */
  setPoses(stateId: string, slots: Record<string, {position: number[]; quaternion: number[]; active?: boolean; inserted?: boolean; instrument?:string;visible?:boolean;jawOpeningMm?:number}>, revision: number | null = null) {
    const drawn: Record<string, DrawnSlot> = {};
    for (const [name, s] of Object.entries(slots))
      drawn[name] = {position: [...s.position], quaternion: [...s.quaternion], active: !!s.active, inserted: !!s.inserted,
        ...(s.instrument===undefined?{}:{instrument:s.instrument}),...(s.visible===undefined?{}:{visible:s.visible}),...(s.jawOpeningMm===undefined?{}:{jawOpeningMm:s.jawOpeningMm})};
    const key = poseKey(drawn);
    if (key !== this.key && this.slots !== null) this.marked.add('pose');
    this.key = key;
    this.slots = drawn;
    this.poseStateId = stateId;
    this.poseRevision = revision;
  }

  /** The state whose tissue and removal inputs were installed (its deferred layers may still be pending). */
  setGeometryState(stateId: string | null, removal: EngineFrameRecord['removal'] = null) {
    this.geometryStateId = stateId;
    this.removal = removal;
  }

  clear() {
    this.marked.clear();
    this.slots = null;
    this.key = '';
    this.poseStateId = this.geometryStateId = null;
    this.poseRevision = null;
    this.removal = null;
  }

  take(settled: boolean): EngineFrameRecord {
    const changed = [...this.marked].sort() as EngineChangeKind[];
    this.marked.clear();
    return {changed, poseStateId: this.poseStateId, geometryStateId: this.geometryStateId,
      settledStateId: settled ? this.geometryStateId : null, slots: this.slots, poseRevision: this.poseRevision, removal: this.removal};
  }
}
