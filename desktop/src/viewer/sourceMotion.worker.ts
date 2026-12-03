import {brainShiftGrid} from './brainShiftField.ts';
import {buildVesselMotion,vesselFacesByPath,type VesselMotionSource} from './sourceMotionGeometry.ts';
import type {SourceMotionRequest,SourceMotionReply} from './sourceMotionPreparation';

let source:VesselMotionSource|undefined;
let faces:ReturnType<typeof vesselFacesByPath>|undefined;
const channel=self as unknown as Worker;
self.onmessage=({data}:MessageEvent<SourceMotionRequest>)=>{
  if(data.type==='init'){
    source=data.source;
    faces=undefined;
    return;
  }
  const started=performance.now();
  try{
    if(data.type==='shift'){
      const grid=brainShiftGrid(data.view,data.affine);
      const transfer=grid?[grid.data.buffer,...(grid.dense?[grid.dense.data.buffer]:[])]:[];
      const reply:SourceMotionReply={type:'shift',seq:data.seq,grid,cookMs:performance.now()-started};
      channel.postMessage(reply,transfer as ArrayBuffer[]);
      return;
    }
    if(!source)throw Error('Source vessel data is unavailable');
    if(data.plan.walls.some(wall=>wall.exterior))faces??=vesselFacesByPath(source.asset);
    const walls=buildVesselMotion(source,data.plan,faces);
    const transfer=walls.flatMap(({positions,normals,indices,cells})=>[positions.buffer,normals.buffer,indices.buffer,cells.buffer]);
    const reply:SourceMotionReply={type:'vessels',seq:data.seq,walls,cookMs:performance.now()-started};
    channel.postMessage(reply,transfer as ArrayBuffer[]);
  }catch(cause){
    channel.postMessage({type:'error',seq:data.seq,message:cause instanceof Error?cause.message:String(cause)} satisfies SourceMotionReply);
  }
};
