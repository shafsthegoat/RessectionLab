import {FieldWallCore} from './fieldWallCore.ts';
import type {FieldCoreInit, FieldCoreUpdate} from './fieldWallCore.ts';
// The removal-field wall's resident state and extraction, off the main thread (`fieldWallCore.ts`).
let core: FieldWallCore | null = null;
self.onmessage = (event: MessageEvent<{type: 'init'; init: FieldCoreInit} | {type: 'update'; seq: number; change: FieldCoreUpdate; force?: boolean}>) => {
  const message = event.data;
  try {
    if (message.type === 'init') { core = new FieldWallCore(message.init); return; }
    const result = core!.update(message.change, message.force);
    const transfer: ArrayBuffer[] = [];
    for (const c of result.changed) for (const a of [c.positions, c.normals, c.ownerNormal, c.indices, c.keep, c.tint, c.tissue, c.open, c.blood, c.clot, c.values, c.half]) transfer.push(a.buffer as ArrayBuffer);
    for (const f of result.films ?? []) transfer.push(f.blood.buffer as ArrayBuffer, f.clot.buffer as ArrayBuffer);
    (self as unknown as Worker).postMessage({seq: message.seq, result}, transfer);
  } catch (cause) {
    (self as unknown as Worker).postMessage({seq: (message as {seq?: number}).seq ?? -1, error: cause instanceof Error ? cause.message : String(cause)});
  }
};
