import {buildBody, type BodyJob} from './freeBodySurface.ts';

self.onmessage = ({data: {request, id, job}}: MessageEvent<{request: number; id: number; job: BodyJob}>) => {
  const surface = buildBody(job), arrays = Object.values(surface).filter(v => ArrayBuffer.isView(v));
  self.postMessage({request, id, surface}, {transfer: arrays.map(v => v.buffer)});
};
