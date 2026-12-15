// Driven by test_physics_grid.py with actual native FIELD records, both full-band and sparse.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parseRecord,applyRecord} from '../surgical-state-stream.ts';
import {EpisodeMaterialWall} from '../surgical-episode.ts';
import {MaterialBandCore} from './materialBoundaryCore.ts';

const {shape,labels,regions,frames}=JSON.parse(fs.readFileSync(0,'utf8'));
const pial={positions:Float32Array.of(0,0,6, 14,0,6, 14,13,6, 0,13,6),
  normals:Float32Array.of(0,0,1, 0,0,1, 0,0,1, 0,0,1),triangles:Uint32Array.of(0,1,2,0,2,3)};
const init={shape,regions,labels:Uint16Array.from(labels),n:4,spacingMm:1,pialRegions:[1,2],outward:[0,0,1],pial};
const meta={wallRowWords:35,subSamplesPerAxis:4,materialBoundary:'pia-clipped-v2',wallLayout:'material-mask-v1'};
const draw=(buffer)=>{
  const {rows}=new EpisodeMaterialWall(meta).view(buffer,'test');
  return new MaterialBandCore(init).build({rows,nativeFront:true,nativeGapRows:true,quantumMm:.001,uncutQuantumMm:.5/127,digest:'test'});
};
const decode=b64=>parseRecord(Uint8Array.from(Buffer.from(b64,'base64')),35);
let held;
for(const [full,packed] of frames){
  held=applyRecord(held,decode(packed));
  const a=draw(applyRecord(undefined,decode(full))),b=draw(held);
  if(held.rows)assert.ok(a.stats.rimVertices>0);
  for(const key of ['positions','wall','normals','patch','hidden','depthMm','tint','tissue','owners','pialBary','pialFace'])
    assert.deepEqual(b[key],a[key],key);
  assert.deepEqual([...b.nativeUpdate.tiles.keys()].sort(),[...a.nativeUpdate.tiles.keys()].sort());
  for(const [id,tile] of a.nativeUpdate.tiles)for(const key of ['positions','wall','normals','owners','depthMm','tint','tissue'])
    assert.deepEqual(b.nativeUpdate.tiles.get(id)?.[key],tile?.[key],id+' '+key);
}
