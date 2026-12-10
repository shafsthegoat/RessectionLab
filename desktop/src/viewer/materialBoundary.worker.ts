import {MaterialBandCore, type MaterialBandInit, type MaterialBandRequest} from './materialBoundaryCore.ts';
// The material-boundary cut (wall, pial patch, weld) off the main thread (`materialBoundaryCore.ts`).
let core: MaterialBandCore | null = null;
self.onmessage = (event: MessageEvent<{type: 'init'; init: MaterialBandInit} | {type: 'build'; seq: number; request: MaterialBandRequest}>) => {
  const message = event.data;
  try {
    if (message.type === 'init') { core = new MaterialBandCore(message.init); return; }
    const result = core!.build(message.request);
    const transfer = [result.positions, result.normals, result.owners, result.vertexNodes, result.vertexWeights, result.pialFace, result.pialBary, result.wall,
      result.nodes.positions, result.nodes.owners, result.patch.face, result.patch.bary, result.patch.triangles, result.patch.sourceFaces, result.hidden, result.carved.values, result.tint, result.tissue]
      .map(a => a.buffer as ArrayBuffer);
    (self as unknown as Worker).postMessage({seq: message.seq, result}, transfer);
  } catch (cause) {
    (self as unknown as Worker).postMessage({seq: (message as {seq?: number}).seq ?? -1, error: cause instanceof Error ? cause.message : String(cause)});
  }
};
