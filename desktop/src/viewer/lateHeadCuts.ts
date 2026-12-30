import type {HeadCut} from './nativeHeadBand.ts';
import type {Facing} from './cutGap.ts';

export type HeadDelta = {head: Map<string, HeadCut | null>; facing?: Map<string, Facing>};
/** A build of the scalp, skull and dura cuts that the picture does not wait for: `after` is the band whose view must be
 * drawn before it, `wallRevision` the newest wall it shows, `at` when its oldest edit was sent. */
export type LateHeadJob = {after: number; wallRevision: number; at: number; stateId?: string; retried?: boolean};
/** `whole`: every opening there is, in place of those drawn. */
export type LateHeadCut = LateHeadJob & HeadDelta & {workerMs: number; edits: number; whole?: boolean};

/** Add what an earlier delta changed to the one after it, which was built on top of it. */
export function mergeHeadDelta(earlier: HeadDelta, later: HeadDelta): HeadDelta {
  const {head} = later;
  let {facing} = later;
  for (const [key, faces] of earlier.facing ?? []) if (!facing?.has(key)) {
    // The piece itself may be among those held over: it is drawn with what it faces now.
    const cut = head.get(key);
    if (cut) cut.facing ??= faces; else if (cut === undefined) (facing ??= new Map()).set(key, faces);
  }
  for (const [key, cut] of earlier.head) if (!head.has(key)) {
    const faces = facing?.get(key);
    if (cut && faces) { cut.facing = faces; facing!.delete(key); }
    head.set(key, cut);
  }
  return {head, facing};
}

/** The cuts of the head follow the tools late: a unit is drawn with the engine's new wall, poses and tissue motion at
 * once, and the scalp, skull and dura surfaces of its edit when their build ends. A build takes every edit sent before
 * it began, so the drawn surface falls behind by at most the build in progress and the next one, and once edits stop it
 * is the surface of all of them. No build is drawn before the view of its own unit: tissue is never shown cut that the
 * engine still held in the drawn state. */
export class LateHeadCuts {
  private readonly sent = new Map<number, LateHeadJob>();
  private ready?: LateHeadCut;
  /** Builds not yet drawn. */
  get waiting() { return this.sent.size + (this.ready ? 1 : 0); }
  has(seq: number) { return this.sent.has(seq); }
  send(seq: number, job: LateHeadJob) { this.sent.set(seq, job); }
  /** Forget the jobs answered by the reply to `seq`: it holds their edits too. */
  answered(seq: number): (LateHeadJob & {edits: number}) | undefined {
    let job: LateHeadJob & {edits: number} | undefined;
    for (const [at, next] of this.sent) if (at <= seq) {
      job = {...next, at: Math.min(job?.at ?? next.at, next.at), edits: (job?.edits ?? 0) + 1};
      this.sent.delete(at);
    }
    return job;
  }
  reply(seq: number, delta: HeadDelta, workerMs: number, whole = false) {
    const job = this.answered(seq), was = this.ready;
    if (!job) return;
    this.ready = {...job, ...(was && !whole ? mergeHeadDelta(was, delta) : delta), workerMs, whole: whole || was?.whole,
      at: Math.min(was?.at ?? job.at, job.at), edits: job.edits + (was?.edits ?? 0)};
  }
  /** What can be drawn beside the band `drawn`. */
  take(drawn: number): LateHeadCut | undefined {
    const next = this.ready;
    if (!next || next.after > drawn) return;
    this.ready = undefined;
    return next;
  }
  clear() { this.sent.clear(); this.ready = undefined; }
}
