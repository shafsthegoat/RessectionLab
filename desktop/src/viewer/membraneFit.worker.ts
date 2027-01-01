import {MembraneFit, detachedPart, type MembraneInit, type MembraneReply, type MembraneRequest} from './membraneFit.ts';

let resident: MembraneFit;
self.onmessage = ({data}: MessageEvent<MembraneInit | MembraneRequest>) => {
  if ('keys' in data) { resident = new MembraneFit(data); return; }
  const started = performance.now(), fitted = resident.fit(data.live), made = fitted && detachedPart(fitted);
  const reply: MembraneReply = {seq: data.seq, part: data.seq > 1 ? made?.part : undefined, ms: performance.now() - started};
  (self as unknown as Worker).postMessage(reply, data.seq > 1 ? made?.transfer ?? [] : []);
};
