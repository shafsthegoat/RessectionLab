import {NativeBandPose,type PoseInit,type PoseInput} from './nativeBandPose.ts';

let resident:NativeBandPose;
self.onmessage=({data}:MessageEvent<PoseInit|PoseInput>)=>{
  if('labels' in data){resident=new NativeBandPose(data);return;}
  const reply=resident.prepare(data);
  const transfer=[reply.corrections.buffer];
  if(reply.sheetBoxes)transfer.push(reply.sheetBoxes.buffer);
  if(reply.sheetMargins)transfer.push(reply.sheetMargins.buffer);
  if(reply.floor)for(const row of reply.floor.values())transfer.push(row.buffer);
  if(reply.clots)for(const row of reply.clots.values())transfer.push(row.buffer);
  if(reply.sheet)transfer.push(reply.sheet.indices.buffer,reply.sheet.positions.buffer);
  (self as unknown as Worker).postMessage(reply,transfer as ArrayBuffer[]);
};
