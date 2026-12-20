import {NativeBandPose,type PoseInit,type PoseInput} from './nativeBandPose.ts';

let resident:NativeBandPose;
self.onmessage=({data}:MessageEvent<PoseInit|PoseInput>)=>{
  if('labels' in data){resident=new NativeBandPose(data);return;}
  const reply=resident.prepare(data);
  const transfer=[reply.corrections.buffer];
  if(reply.sheet)transfer.push(reply.sheet.indices.buffer,reply.sheet.positions.buffer);
  (self as unknown as Worker).postMessage(reply,transfer as ArrayBuffer[]);
};
