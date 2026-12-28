import {liquidBodies} from './liquidBody.ts';
// The recorded liquid's smooth bodies (`liquidBody.ts`), off the main thread: the deferred tier of admission.
self.onmessage = (event: MessageEvent<{seq: number; fluid: Record<string, number>; shape: number[]; capacity: number}>) => {
  const {seq, fluid, shape, capacity} = event.data;
  try {
    const result = liquidBodies(fluid, shape, capacity);
    const transfer: ArrayBuffer[] = [];
    if (result) for (const a of [result.positions, result.normals, result.indices, result.vertexBody, result.optical?.data]) if (a) transfer.push(a.buffer as ArrayBuffer);
    (self as unknown as Worker).postMessage({seq, result}, transfer);
  } catch (cause) {
    (self as unknown as Worker).postMessage({seq, error: cause instanceof Error ? cause.message : String(cause)});
  }
};
