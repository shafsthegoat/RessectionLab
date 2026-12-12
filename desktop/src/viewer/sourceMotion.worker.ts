import {brainShiftGrid} from './brainShiftField.ts';
import {buildVesselMotion,vesselFacesByPath,type VesselMotionSource} from './sourceMotionGeometry.ts';
import {prepareEpisodePia, type EpisodePialRequest, type EpisodePialSource} from './episodePialRows.ts';
import {prepareEpisodeWallPose,type EpisodeWallPoseRequest} from './materialBoundaryDisplay.ts';
import type {SourceMotionRequest,SourceMotionReply} from './sourceMotionPreparation';

let source:VesselMotionSource|undefined;
let faces:ReturnType<typeof vesselFacesByPath>|undefined;
let pial:EpisodePialSource|undefined;
const channel=self as unknown as Worker;
self.onmessage=({data}:MessageEvent<SourceMotionRequest|EpisodePialRequest|EpisodeWallPoseRequest>)=>{
  if(data.type==='init'){
    source=data.source;
    faces=undefined;
    return;
  }
  if(data.type==='pial-init'){pial=data.source;return;}
  const started=performance.now();
  try{
    if(data.type==='band-pose'){
      const result=prepareEpisodeWallPose(data);
      channel.postMessage({type:'band-pose',seq:data.seq,result,cookMs:performance.now()-started},
        [result.motion.buffer,result.posedNormal.buffer,result.current.buffer] as ArrayBuffer[]);
      return;
    }
    if(data.type==='pial'){
      if(!pial)throw Error('Source pial data is unavailable');
      const result=prepareEpisodePia(data.packet,pial);
      channel.postMessage({type:'pial',seq:data.seq,result,cookMs:performance.now()-started},
        [result.positions.buffer,result.normals.buffer,result.moved.buffer] as ArrayBuffer[]);
      return;
    }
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
