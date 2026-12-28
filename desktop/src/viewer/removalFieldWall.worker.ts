import {FieldWallCore} from './fieldWallCore.ts';
import type {FieldCoreInit, FieldCoreUpdate} from './fieldWallCore.ts';
import {createResidentWallFilmScope} from './cavityWallFinish.ts';
// The removal-field wall's resident state and extraction, off the main thread (`fieldWallCore.ts`).
let core: FieldWallCore | null = null;
let updateFilms = createResidentWallFilmScope();
let recordTiming = false;
self.onmessage = (event: MessageEvent<{type: 'init'; init: FieldCoreInit; timing?: boolean; reuseRestPialDepth?: boolean}
  | {type: 'update'; seq: number; change: FieldCoreUpdate; force?: boolean}>) => {
  const message = event.data;
  try {
    if (message.type === 'init') {
      core = new FieldWallCore(message.init, {reuseRestPialDepth: message.reuseRestPialDepth !== false});
      updateFilms = createResidentWallFilmScope();
      recordTiming = !!message.timing;
      return;
    }
    const startedAtEpochMs = recordTiming ? performance.timeOrigin + performance.now() : 0;
    const result = updateFilms(() => core!.update(message.change, message.force));
    updateFilms.forget(result.removed);
    const transfer: ArrayBuffer[] = [];
    // Film-only updates read the positions of every resident chunk. Clone those positions in
    // postMessage so the worker can still read them after publishing the mesh.
    for (const c of result.changed) for (const a of [c.normals, c.ownerNormal, c.indices, c.keep, c.tint, c.tissue, c.open, c.blood, c.clot, c.values, c.half]) transfer.push(a.buffer as ArrayBuffer);
    for (const f of result.films ?? []) transfer.push(f.blood.buffer as ArrayBuffer, f.clot.buffer as ArrayBuffer);
    const timing = recordTiming ? {startedAtEpochMs, finishedAtEpochMs: performance.timeOrigin + performance.now()} : undefined;
    (self as unknown as Worker).postMessage({seq: message.seq, result, ...(timing ? {timing} : {})}, transfer);
  } catch (cause) {
    (self as unknown as Worker).postMessage({seq: (message as {seq?: number}).seq ?? -1, error: cause instanceof Error ? cause.message : String(cause)});
  }
};
