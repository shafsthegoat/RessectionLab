import {MaterialBandCore, type MaterialBandEdit, type MaterialBandInit, type MaterialBandRequest} from './materialBoundaryCore.ts';
// The material-boundary cut (wall, pial patch, weld) off the main thread (`materialBoundaryCore.ts`). `build` takes a
// full request (the reference build when asked); `apply` takes row edits against the rows of the previous job, which
// the incremental builder holds.
let core: MaterialBandCore | null = null;
type Message = {type: 'init'; init: MaterialBandInit} | {type: 'build'; seq: number; request: MaterialBandRequest; reference?: boolean}
  | {type: 'apply'; seq: number; edit: MaterialBandEdit};
self.onmessage = (event: MessageEvent<Message>) => {
  const message = event.data;
  try {
    if (message.type === 'init') { core = new MaterialBandCore(message.init); return; }
    const result = message.type === 'apply' ? core!.apply(message.edit) : core!.build(message.request, {reference: message.reference});
    const transfer = [result.positions, result.normals, result.owners, result.vertexNodes, result.vertexWeights, result.pialFace, result.pialBary, result.wall,
      result.nodes.positions, result.nodes.owners, result.patch.face, result.patch.bary, result.patch.triangles, result.patch.sourceFaces, result.hidden, result.carved.values, result.tint, result.tissue]
      .map(a => a.buffer as ArrayBuffer);
    (self as unknown as Worker).postMessage({seq: message.seq, result, build: message.type === 'build' && message.reference ? null : core!.lastBuild}, transfer);
  } catch (cause) {
    (self as unknown as Worker).postMessage({seq: (message as {seq?: number}).seq ?? -1, error: cause instanceof Error ? cause.message : String(cause)});
  }
};
