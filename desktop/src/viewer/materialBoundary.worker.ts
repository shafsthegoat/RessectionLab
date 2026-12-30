import {MaterialBandCore, type MaterialBandEdit, type MaterialBandInit, type MaterialBandRequest} from './materialBoundaryCore.ts';
import {MaterialBandScheduler, type MaterialBandPost} from './materialBandScheduler.ts';
// The material-boundary cut (wall, pial patch, weld) off the main thread (`materialBoundaryCore.ts`). `build` takes a
// full request (the reference build when asked), built at once; `apply` takes row edits against the rows of the edits
// before it, merged by `MaterialBandScheduler` (one outstanding build; edits arriving during it are built together next).
let scheduler: MaterialBandScheduler | null = null, core: MaterialBandCore | null = null;
type Message = {type: 'init'; init: MaterialBandInit; persistent?:boolean} | {type: 'build'; seq: number; request: MaterialBandRequest; reference?: boolean}
  | {type: 'apply'; seq: number; edit: MaterialBandEdit} | {type: 'head'; args: Parameters<MaterialBandCore['attachHead']>};
const channel = new MessageChannel();
const waiting: Array<() => void> = [];
channel.port1.onmessage = () => waiting.shift()?.();
const yieldTask = () => new Promise<void>(resolve => { waiting.push(resolve); channel.port2.postMessage(0); });
const post = ({seq, result, build, edits, oldestWaitMs}: MaterialBandPost) => {
  const head = result.headCuts ?? [];
  for(const cut of result.nativeUpdate?.head?.values()??[])if(cut)head.push(cut);
  const transfer = [result.positions, result.normals, result.owners, result.vertexNodes, result.vertexWeights, result.pialFace, result.pialBary, result.wall,
    result.nodes.positions, result.nodes.owners, result.patch.face, result.patch.bary, result.patch.triangles, result.patch.sourceFaces, result.hidden, result.carved.values, result.tint, result.tissue,
    ...head.flatMap(c => [...(c.boneSamples ? [c.boneSamples.values] : []), c.depth, c.total, ...(c.marrow ? [c.marrow] : []), c.opening.removed, ...Object.values(c.wall), ...(c.facing ? [c.facing.vertex, ...(c.facing.piece ? [c.facing.piece] : [])] : []),
      ...c.patches.flatMap(p => [p.hidden, ...Object.values(p.patch)])]),
    ...(result.skin&&result.skinOwners&&result.wallOwners&&result.labelRestPositions?
      [result.skin,result.skinOwners,result.wallOwners,result.labelRestPositions]:[])]
    .map(a => a.buffer as ArrayBuffer);
  const order=result.nativeUpdate?.rimOrder;
  if(order)transfer.push(order.vertices.buffer as ArrayBuffer,order.faces.buffer as ArrayBuffer);
  if(result.patch.wallVertex)transfer.push(result.patch.wallVertex.buffer as ArrayBuffer);
  if(result.depthMm)transfer.push(result.depthMm.buffer as ArrayBuffer);
  if(result.nativeUpdate)for(const tile of result.nativeUpdate.tiles.values())if(tile){
    if(tile.depthMm)transfer.push(tile.depthMm.buffer as ArrayBuffer);
    for(const a of [tile.positions,tile.normals,tile.owners,tile.vertexNodes,tile.vertexWeights,tile.pialFace,tile.pialBary,
      tile.wall,tile.nodes.positions,tile.nodes.owners,tile.tint,tile.tissue])transfer.push(a.buffer as ArrayBuffer);
  }
  (self as unknown as Worker).postMessage({seq, result, build, merge: {edits, oldestWaitMs}}, transfer);
};
const fail = (seq: number, cause: unknown) => (self as unknown as Worker).postMessage({seq, error: cause instanceof Error ? cause.message : String(cause)});
self.onmessage = (event: MessageEvent<Message>) => {
  const message = event.data;
  try {
    if (message.type === 'init') { core = new MaterialBandCore(message.init,true,false,false,message.persistent); scheduler = new MaterialBandScheduler({core, post, fail, yieldTask}); return; }
    // The sender asks while idle, or beside the engine's wall, when no build here spans two messages. A refusal makes it build the next job whole, with these layers.
    if (message.type === 'head') { if (!core!.attachHead(...message.args)) fail(-1, 'head layers not attached'); return; }
    if (message.type === 'apply') scheduler!.apply(message.seq, message.edit);
    else scheduler!.build(message.seq, message.request, !!message.reference);
  } catch (cause) { fail((message as {seq?: number}).seq ?? -1, cause); }
};
