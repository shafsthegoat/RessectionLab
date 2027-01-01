/** The fit of the stationary dura (`stationaryDura`, retainedLeaf.ts) away from the page. The same code runs on the same
 * lattice in the same order, so the surface is the one the page would have fitted. */
import type {Affine, Shape3} from './coordinates.ts';
import type {HeadGeometry} from './retainedHead.ts';
import {SheetPieces, stationaryDura} from './retainedLeaf.ts';
import {guideSheet} from './retainedNormals.ts';

export interface MembraneInit {keys: Int32Array; shape: Shape3; affine: Affine; guide?: {positions: Float32Array; normals: Float32Array}}
/** `live`: for each of `keys`, 1 where its cell is whole and in its place and 0 where it is gone or has moved. */
export interface MembraneRequest {seq: number; live: Uint8Array}
export interface MembraneReply {seq: number; part?: HeadGeometry; ms: number}

export class MembraneFit {
  private readonly keys: number[];
  private readonly live: Uint8Array;
  private readonly held = new SheetPieces();
  private readonly finish?: (part: HeadGeometry) => void;
  private readonly source: MembraneInit;
  constructor(source: MembraneInit) {
    this.source = source;
    this.keys = Array.from(source.keys);
    this.live = new Uint8Array(source.shape[0] * source.shape[1] * source.shape[2]);
    const {guide} = source;
    this.finish = guide && (part => guideSheet(part, guide));
  }
  fit(live: Uint8Array) {
    this.keys.forEach((key, i) => { this.live[key] = live[i]; });
    return stationaryDura(this.keys, this.live, this.source.shape, this.source.affine, this.held, this.finish);
  }
}
/** A copy that can be handed over: the fit keeps its own for the next one. */
export function detachedPart(part: HeadGeometry): {part: HeadGeometry; transfer: ArrayBuffer[]} {
  const copy = {...part, positions: part.positions.slice(), normals: part.normals.slice(), indices: part.indices.slice(), cells: part.cells.slice(), faceCells: part.faceCells.slice()};
  return {part: copy, transfer: [copy.positions.buffer, copy.normals.buffer, copy.indices.buffer, copy.cells.buffer, copy.faceCells.buffer]};
}

/** The longest the drawing may wait for edits that keep coming before the page makes one fit itself. */
const PATIENCE_MS = 250;
/** The page's end of it. One fit is under way at a time; of the demands that come meanwhile only the newest is kept, because a
 * surface belongs to one state of the cells. */
export class MembraneWorker {
  private worker?: Worker;
  private seq = 0;
  private sent?: {live: Uint8Array; at: number; dropped?: boolean};
  private since?: number;
  private patience?: ReturnType<typeof setTimeout>;
  /** It has fitted the whole surface once. Until then an edit is the page's own to fit. */
  ready = false;
  private wanted?: Uint8Array;
  failed = false;
  private readonly done: (part: HeadGeometry | undefined, timing: {waitedMs: number; workerMs: number}) => void;
  constructor(init: MembraneInit, live: Uint8Array, done: MembraneWorker['done'], make = () => new Worker(new URL('./membraneFit.worker.ts', import.meta.url), {type: 'module'})) {
    this.done = done;
    try {
      this.worker = make();
      this.worker.onerror = this.worker.onmessageerror = () => this.fail();
      this.worker.onmessage = ({data}: MessageEvent<MembraneReply>) => {
        const sent = this.sent;
        if (!sent || data.seq !== this.seq) return;
        this.sent = undefined;
        const next = this.wanted;
        this.wanted = undefined;
        if (next) { this.ready = true; this.send(next); return; }
        // The first answer only tells that the worker holds the surface the page has already drawn.
        this.ready = true;
        if (data.seq === 1 || sent.dropped) return;
        this.settle();
        this.done(data.part, {waitedMs: performance.now() - sent.at, workerMs: data.ms});
      };
      const {keys, guide} = init;
      this.worker.postMessage({...init, keys: keys.slice(), guide: guide && {positions: guide.positions.slice(), normals: guide.normals.slice()}});
      this.send(live);
    } catch { this.fail(); }
  }
  /** A surface the drawing waits for. The first fit, of what is drawn already, is not one. */
  get pending() { return this.since !== undefined; }
  get overdue() { return this.since !== undefined && performance.now() - this.since > PATIENCE_MS; }
  /** The page made this fit itself. */
  forget() { this.settle(); this.wanted = undefined; if (this.sent) this.sent.dropped = true; }
  request(live: Uint8Array) {
    if (this.since === undefined) {
      this.since = performance.now();
      // The next edit is held back by this wait, so the limit cannot be left to it. The page then makes the fit.
      this.patience = setTimeout(() => { this.forget(); this.done(undefined, {waitedMs: PATIENCE_MS, workerMs: 0}); }, PATIENCE_MS);
    }
    if (this.sent) this.wanted = live;
    else this.send(live);
  }
  private send(live: Uint8Array) {
    this.sent = {live, at: performance.now()};
    const copy = live.slice();
    this.worker!.postMessage({seq: ++this.seq, live: copy} satisfies MembraneRequest, [copy.buffer]);
  }
  private settle() { clearTimeout(this.patience); this.since = undefined; }
  private fail() {
    if (this.failed) return;
    const owed = this.pending;
    this.failed = true;
    this.dispose();
    if (owed) this.done(undefined, {waitedMs: 0, workerMs: 0});
  }
  dispose() { this.worker?.terminate(); this.worker = undefined; this.settle(); this.sent = this.wanted = undefined; }
}
