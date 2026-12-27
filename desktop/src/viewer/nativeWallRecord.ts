/** The cavity wall as the engine built it (`wall_record` in src/resectionlab/physics/wall.cpp), read as the result the
 * band worker would have posted for the same rows. What the page keeps past the next build is copied out of the record;
 * the rims' new slots are views on it, which `RimReader` copies into its own arrays. */
import {emptyBand,type MaterialBoundaryView} from './materialBoundarySurface.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';

const VERSION=1, COLUMNS=36;

/** The wall that came with a wall view, as the changes from the wall of the view `base` (null: from nothing), and why
 * the scene could not use it. */
export const engineWalls=new WeakMap<MaterialBoundaryView,{base:string|null|undefined;record:ArrayBuffer;refused?:string}>();
export const startsAnew=(record:ArrayBuffer)=>record.byteLength>=8&&new Int32Array(record,4,1)[0]===1;

export function readNativeWall(record:ArrayBuffer,digest:string):MaterialBandResult{
  if(record.byteLength<4*(26+COLUMNS)||record.byteLength%4)throw Error('NATIVE_WALL_RECORD: header');
  const words=new Int32Array(record);
  if(words[0]!==VERSION)throw Error('NATIVE_WALL_RECORD: version '+words[0]);
  let next=0;
  const head=(n:number)=>words.subarray(next,next+=n);
  const [,reset,rim]=head(3),counts=head(17);
  const [sequence,vertexWrites,faceWrites,vertexLimit,faceLimit,columns]=head(6),lengths=head(columns);
  // Validate counts before slicing columns or growing the retained rim slots.
  if(columns!==COLUMNS||lengths.some(n=>n<0)||(reset>>>0)>1||(rim>>>0)>1)throw Error('NATIVE_WALL_RECORD: header');
  let column=0,at=4*next;
  const read=<T>(C:{new(buffer:ArrayBuffer,byteOffset:number,length:number):T;BYTES_PER_ELEMENT:number},width=1)=>{
    const n=width*lengths[column++],a=new C(record,at,n);
    at+=4*Math.ceil(n*C.BYTES_PER_ELEMENT/4);
    return a;
  };
  const vertices=()=>({positions:read(Float32Array),normals:read(Float32Array),owners:read(Int32Array),
    vertexNodes:read(Int32Array),vertexWeights:read(Float32Array),
    nodes:{positions:read(Float32Array),owners:read(Int32Array)},
    wall:read(Uint32Array),tint:read(Float32Array),tissue:read(Float32Array),depthMm:read(Float32Array)});
  const table=read(Int32Array,4),all=vertices(),edge=vertices();
  const pialFace=read(Int32Array),pialBary=read(Float32Array);
  const face=read(Int32Array),bary=read(Float32Array),wallVertex=read(Int32Array);
  const patch={wallVertex,face,bary,triangles:read(Uint32Array),sourceFaces:read(Uint32Array)};
  const hidden=read(Uint32Array).slice(),slots=read(Int32Array),faces=read(Int32Array);
  const cells=read(Int32Array),samples=read(Int8Array).slice(),held=read(Uint8Array);
  if(at!==record.byteLength||column!==columns||cells.length!==held.length||samples.length!==64*cells.length)
    throw Error('NATIVE_WALL_RECORD: length');
  const checkSlots=(indices:Int32Array,limit:number,writes:number)=>{
    // RimWriter clears the old map at 4x the new size, then binds at most one new slot per entry.
    if(limit<0||limit>5*indices.length)throw Error('NATIVE_WALL_RECORD: slot limit');
    let changed=0;
    for(const slot of indices){
      if((slot<0?~slot:slot)>=limit)throw Error('NATIVE_WALL_RECORD: slot');
      if(slot<0)changed++;
    }
    if(changed!==writes)throw Error('NATIVE_WALL_RECORD: slot writes');
  };
  checkSlots(slots,vertexLimit,vertexWrites);
  checkSlots(faces,faceLimit,faceWrites);

  const tiles=new Map<number,MaterialBandResult|null>();
  let v=0,n=0,w=0;
  for(let t=0;t<table.length;t+=4){
    const [key,vertexCount,nodeCount,triangles]=table.subarray(t,t+4);
    // A tile can hold a vertex and no triangle; only an emptied one has neither.
    if(vertexCount<0||nodeCount<0||triangles<0||!vertexCount&&(nodeCount||triangles))
      throw Error('NATIVE_WALL_RECORD: tile');
    if(!vertexCount){tiles.set(key,null);continue;}
    const of=<T extends Float32Array|Int32Array>(a:T,width:number)=>a.slice(width*v,width*(v+vertexCount)) as T;
    const tile=emptyBand(0);
    tile.stats.vertices=vertexCount;tile.stats.wallTriangles=triangles;
    tiles.set(key,Object.assign(tile,{nativeFront:true,digest,positions:of(all.positions,3),normals:of(all.normals,3),owners:of(all.owners,1),
      vertexNodes:of(all.vertexNodes,4),vertexWeights:of(all.vertexWeights,4),tint:of(all.tint,3),tissue:of(all.tissue,4),depthMm:of(all.depthMm,1),
      nodes:{positions:all.nodes.positions.slice(3*n,3*(n+nodeCount)),owners:all.nodes.owners.slice(n,n+nodeCount)},
      wall:all.wall.slice(3*w,3*(w+triangles)),
      pialFace:new Int32Array(vertexCount).fill(-1),pialBary:new Float32Array(3*vertexCount)}));
    v+=vertexCount;n+=nodeCount;w+=triangles;
  }
  if(v!==all.owners.length||n!==all.nodes.owners.length||3*w!==all.wall.length||all.positions.length!==3*v||
     all.normals.length!==3*v||all.nodes.positions.length!==3*n||all.vertexWeights.length!==4*v||all.vertexNodes.length!==4*v)
    throw Error('NATIVE_WALL_RECORD: tile columns');
  const clip=new Map<number,Int8Array|null>();
  for(let i=0;i<cells.length;i++)clip.set(cells[i],held[i]?samples.subarray(64*i,64*(i+1)):null);
  const result:MaterialBandResult=Object.assign(emptyBand(0),edge,{digest,pialFace,pialBary,hidden});
  if(slots.length)Object.assign(result,{nativeFront:true,patch});
  const names=['rows','latticePoints','vertices','wallTriangles','patchTriangles','hiddenTriangles','weldTriangles','pialLoops',
    'wallLoops','weldedLoops','flippedLoops','rimVertices','rimFallbacks','rimEstimatedNormals'] as const;
  names.forEach((name,i)=>{result.stats[name]=counts[i];});
  const [rebuiltRims,reusedWalks,reusedSteps]=counts.subarray(names.length);
  result.nativeUpdate={reset:!!reset,rim:!!rim,tiles,clip,rebuiltRims,reusedWalks,reusedSteps,
    ...(rim?{rimOrder:{sequence,vertices:slots,faces,vertexWrites,faceWrites,vertexLimit,faceLimit}}:{})};
  return result;
}
