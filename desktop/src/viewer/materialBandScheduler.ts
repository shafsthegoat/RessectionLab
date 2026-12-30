/** One outstanding material-band build for a stream of row edits (the band worker's loop; `materialBoundary.worker.ts`).
 *
 * - An edit that arrives while a surface is being built waits in a queue: the surface reads the lattice, so nothing is
 *   staged under it. When the surface is posted, every queued edit is staged on top (their union) and the next surface
 *   is built of it: at most one build outstanding, the latest state wins, no result discarded. An edit therefore
 *   waits at most for the build in progress and one build of the union; the queue holds what arrived during one
 *   build. (Stopping a surface at a phase boundary to merge newer edits was measured and is not done: on recorded
 *   cuts replayed at 25-50 ms it halved the results drawn and raised the p95 wait.)
 * - The surface runs by phases (`MaterialBandCore.surfaceSteps`) with a task boundary between them, so arrivals are
 *   received (and timed) while it runs and a full request can drop it.
 * - A surface built in one step (`MaterialBandCore.atOnce`, the native world's) lets nothing arrive while it runs, so a task
 *   boundary comes before its edits are staged: without it every edit was built alone and the queue grew in the worker's port.
 * - A posted result carries the sequence number and digest of the newest edit it contains; every edit is in exactly
 *   one posted result.
 * - A full request (`build`) replaces everything: the running surface and the queue are dropped and it is built
 *   whole, at once. */
import type {MaterialBandCore, MaterialBandEdit, MaterialBandRequest, MaterialBandResult} from './materialBoundaryCore.ts';

export interface MaterialBandPost {
  seq: number; result: MaterialBandResult; build: MaterialBandCore['lastBuild'];
  /** Edits in this result and the time the oldest of them waited for its post. */
  edits: number; oldestWaitMs: number;
}
export interface MaterialBandSchedulerOptions {
  core: MaterialBandCore;
  post: (message: MaterialBandPost) => void;
  fail: (seq: number, cause: unknown) => void;
  /** Resolve after the pending messages of the worker have been delivered (a new task). */
  yieldTask: () => Promise<void>;
  now?: () => number;
}

export class MaterialBandScheduler {
  private readonly options: MaterialBandSchedulerOptions;
  private readonly queue: Array<{seq: number; edit: MaterialBandEdit; at: number}> = [];
  private running = false;
  /** Bumped by a full request: a suspended surface of an older generation is dropped. */
  private generation = 0;
  constructor(options: MaterialBandSchedulerOptions) { this.options = options; }
  private get now() { return this.options.now ?? (() => performance.now()); }

  /** A full request: built at once (the reference build when asked); drops the running surface and the queue. */
  build(seq: number, request: MaterialBandRequest, reference = false) {
    this.generation++;
    this.queue.length = 0;
    // A suspended surface of the older generation ends at its next step without posting.
    this.running = false;
    try {
      const result = this.options.core.build(request, {reference});
      this.options.post({seq, result, build: reference ? null : this.options.core.lastBuild, edits: 1, oldestWaitMs: 0});
    } catch (cause) { this.options.fail(seq, cause); }
  }
  /** Row edits against the rows of the edits before it. */
  apply(seq: number, edit: MaterialBandEdit) {
    this.queue.push({seq, edit, at: this.now()});
    if (!this.running) void this.run();
  }
  /** Edits waiting (not yet staged). */
  get queued() { return this.queue.length; }

  private async run() {
    const {core, post, fail, yieldTask} = this.options;
    this.running = true;
    const generation = this.generation;
    let latest: {seq: number; digest: string} | null = null, edits = 0, oldest = Infinity;
    const stageQueued = () => {
      for (const job of this.queue) { core.stage(job.edit); latest = {seq: job.seq, digest: job.edit.digest}; edits++; oldest = Math.min(oldest, job.at); }
      this.queue.length = 0;
    };
    const arrive = async () => { if (core.atOnce) await yieldTask(); return this.generation === generation; };
    try {
      if (!await arrive()) return;
      stageQueued();
      while (latest) {
        const target: {seq: number; digest: string} = latest;
        const steps = core.surfaceSteps(target.digest);
        let result: MaterialBandResult;
        for (;;) {
          const next = steps.next();
          if (next.done) { result = next.value; break; }
          await yieldTask();
          if (this.generation !== generation) return;
        }
        post({seq: target.seq, result, build: core.lastBuild, edits, oldestWaitMs: this.now() - oldest});
        latest = null; edits = 0; oldest = Infinity;
        // Edits that arrived during the last phases: the next surface.
        if (!await arrive()) return;
        stageQueued();
      }
    } catch (cause) {
      fail((latest as {seq: number} | null)?.seq ?? -1, cause);
    } finally {
      if (this.generation === generation) this.running = false;
    }
  }
}
