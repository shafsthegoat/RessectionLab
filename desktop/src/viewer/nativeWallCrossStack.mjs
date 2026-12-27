// Driven by test_physics_grid.py with actual native FIELD records, both full-band and sparse.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parseRecord,applyRecord} from '../surgical-state-stream.ts';
import {EpisodeMaterialWall} from '../surgical-episode.ts';
import {MaterialBandCore} from './materialBoundaryCore.ts';
import {normalsToVoxel,rasToVoxel} from './sourceSurfaceGeometry.ts';
import {readNativeWall} from './nativeWallRecord.ts';

const {shape,labels,regions,affine,pial:sheet,frames}=JSON.parse(fs.readFileSync(0,'utf8'));
const pial={positions:rasToVoxel(Float32Array.from(sheet.positions.flat()),affine),normals:normalsToVoxel(Float32Array.from(sheet.normals.flat()),affine),
  triangles:Uint32Array.from(sheet.triangles.flat())};
const init={shape,regions,labels:Uint16Array.from(labels),n:4,spacingMm:Math.hypot(affine[0][0],affine[1][0],affine[2][0]),pialRegions:[1,2],outward:[0,0,1],pial};
const meta={wallRowWords:35,subSamplesPerAxis:4,materialBoundary:'pia-clipped-v2',wallLayout:'material-mask-v1'};
const draw=(buffer)=>{
  const {rows}=new EpisodeMaterialWall(meta).view(buffer,'test');
  return new MaterialBandCore(init).build({rows,nativeFront:true,nativeGapRows:true,quantumMm:.001,uncutQuantumMm:.5/127,digest:'test'});
};
const decode=b64=>parseRecord(Uint8Array.from(Buffer.from(b64,'base64')),35);
// The band worker's own core, fed the same edits as the engine's wall.
const core=new MaterialBandCore(init,true,false,false,true);
const edit=record=>{
  const {rows}=new EpisodeMaterialWall(meta).view({field:6,width:35,revision:record.revision,rows:record.keys.length,data:record.data,keys:record.keys},'test');
  if(!core.lastBuild)return core.build({rows,nativeFront:true,nativeGapRows:true,quantumMm:.001,digest:'test'});
  core.stage({set:rows,drop:[...record.deleted??[]],quantumMm:.001,digest:'test'});
  return core.surfaceSteps('test').next().value;
};
const surface=['nativeFront','positions','normals','owners','vertexNodes','vertexWeights','nodes','pialFace','pialBary','wall','patch','hidden',
  'tint','tissue','depthMm'];
const counts=['rows','latticePoints','vertices','wallTriangles','patchTriangles','hiddenTriangles','weldTriangles','pialLoops','wallLoops',
  'weldedLoops','flippedLoops','rimVertices','rimFallbacks','rimEstimatedNormals'];
let held,lone=0;
for(const [full,packed,built] of frames){
  const page=edit(decode(packed)),bytes=Uint8Array.from(Buffer.from(built,'base64')),engine=readNativeWall(bytes.buffer,'test');
  for(const key of surface)assert.deepEqual(engine[key],page[key],'engine wall '+key);
  for(const key of counts)assert.equal(engine.stats[key],page.stats[key]??0,'engine wall '+key);
  const {tiles,...update}=page.nativeUpdate,{tiles:engineTiles,...engineUpdate}=engine.nativeUpdate;
  assert.deepEqual([...engineTiles.keys()],[...tiles.keys()]);
  for(const [id,tile] of tiles)for(const key of surface)assert.deepEqual(engineTiles.get(id)?.[key],tile?.[key],'engine tile '+id+' '+key);
  for(const tile of engineTiles.values())lone+=+!!(tile?.owners.length&&!tile.wall.length);
  delete update.head;
  if(!update.rimOrder)delete update.rimOrder;
  assert.deepEqual(engineUpdate,update);
  held=applyRecord(held,decode(packed));
  const a=draw(applyRecord(undefined,decode(full))),b=draw(held);
  if(held.rows)assert.ok(a.stats.rimVertices>0);
  for(const key of ['positions','wall','normals','patch','hidden','depthMm','tint','tissue','owners','pialBary','pialFace'])
    assert.deepEqual(b[key],a[key],key);
  assert.deepEqual([...b.nativeUpdate.tiles.keys()].sort(),[...a.nativeUpdate.tiles.keys()].sort());
  for(const [id,tile] of a.nativeUpdate.tiles)for(const key of ['positions','wall','normals','owners','depthMm','tint','tissue'])
    assert.deepEqual(b.nativeUpdate.tiles.get(id)?.[key],tile?.[key],id+' '+key);
}
assert.ok(lone,'a tile with a vertex and no triangle was compared');
