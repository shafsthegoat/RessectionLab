// Driven by test_physics_grid.py with actual native FIELD records, both full-band and sparse.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parseRecord,applyRecord} from '../surgical-state-stream.ts';
import {EpisodeMaterialWall} from '../surgical-episode.ts';
import {MaterialBandCore} from './materialBoundaryCore.ts';
import {normalsToVoxel,rasToVoxel} from './sourceSurfaceGeometry.ts';
import {engineWalls,readNativeWall,startsAnew} from './nativeWallRecord.ts';
import {EpisodeRun} from '../surgical-episode-run.ts';
import {OperativeSourceScene} from './operativeSourceScene.ts';
import * as THREE from 'three';

const {shape,labels,regions,affine,pial:sheet,frames,units}=JSON.parse(fs.readFileSync(0,'utf8'));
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
const firstWire = Uint8Array.from(Buffer.from(frames[0][2],'base64')).buffer;
for(const n of [0,3,4,7,8,firstWire.byteLength-1]){
  const truncated = firstWire.slice(0,n);
  assert.doesNotThrow(()=>startsAnew(truncated));
  assert.throws(()=>readNativeWall(truncated,'test'),/NATIVE_WALL_RECORD: header/);
}
for(const [index,word] of [[25,35],[26,-1],[23,2147483647],[24,-1]]){
  const bad = firstWire.slice(0);
  new Int32Array(bad)[index] = word;
  assert.throws(()=>readNativeWall(bad,'test'),/NATIVE_WALL_RECORD:/);
}
let held,lone=0;
for(const [full,packed,built] of frames){
  const page=edit(decode(packed)),bytes=Uint8Array.from(Buffer.from(built,'base64')),engine=readNativeWall(bytes.buffer,'test');
  for(const key of surface)assert.deepEqual(engine[key],page[key],'engine wall '+key);
  for(const key of counts)assert.equal(engine.stats[key],page.stats[key]??0,'engine wall '+key);
  const {tiles,...update}=page.nativeUpdate,{tiles:engineTiles,...engineUpdate}=engine.nativeUpdate;
  assert.deepEqual([...engineTiles.keys()],[...tiles.keys()]);
  for(const [id,tile] of tiles)for(const key of surface)assert.deepEqual(engineTiles.get(id)?.[key],tile?.[key],'engine tile '+id+' '+key);
  for(const tile of engineTiles.values())lone+=+!!(tile?.owners.length&&!tile.wall.length);
  // The page's own marks for the scalp and skull cuts, which the engine's wall does not carry.
  delete update.head;
  delete update.headWhole;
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

// The same units through the episode and the scene, with the engine's wall and with the page's own.
const plane=(z,up)=>{
  const positions=[],normals=[],triangles=[],[nx,ny]=shape;
  const ras=([x,y,z],w)=>affine.slice(0,3).map(r=>r[0]*x+r[1]*y+r[2]*z+r[3]*w);
  for(let i=0;i<nx;i++)for(let j=0;j<ny;j++){
    const a=ny*i+j;
    positions.push(...ras([i,j,z],1));normals.push(0,0,up);
    if(i&&j)triangles.push(...(up>0?[a-ny-1,a-1,a,a-ny-1,a,a-ny]:[a-ny-1,a,a-1,a-ny-1,a-ny,a]));
  }
  return {positions:Float32Array.from(positions),normals:Float32Array.from(normals),triangles:Uint32Array.from(triangles)};
};
const wallMeta={...meta,wordBits:32,schema:'resectionlab.material-boundary-view.v2',shape,affine,bandMm:2,nativeCutFront:1,nativeGapRows:1,
  pialDistanceQuantumMm:.001,uncutDistanceQuantumMm:.5/127,declaration:{materialBoundary:meta.materialBoundary}};
// What is drawn, whatever order the vertices and faces are held in.
const triangles=scene=>{
  const all=[];
  scene.group.traverse(({name,visible,geometry:g})=>{
    if(!g?.index)return;
    const held=Object.keys(g.attributes).sort().map(k=>g.attributes[k]),order=g.index.array;
    const corner=v=>held.map(({array,itemSize:n})=>array.subarray(n*v,n*v+n).join()).join(' ');
    for(let i=0;i<order.length;i+=3){
      const [a,b,c]=order.subarray(i,i+3);
      if(a===b||b===c||c===a)continue;
      const points=[a,b,c].map(corner),first=points.indexOf([...points].sort()[0]);
      all.push([name,visible,...points.slice(first),...points.slice(0,first)].join('|'));
    }
  });
  // The cavity clip's box keeps the room of earlier cuts: its samples by their place in the grid.
  const {values,origin,size:[,ny,nz]}=scene.cavity.field;
  values.forEach((v,i)=>{if(v)all.push([v,...[Math.floor(i/(ny*nz)),Math.floor(i/nz)%ny,i%nz].map((n,a)=>origin[a]+n/4)].join());});
  return all.sort();
};
const cells=[];
for(let x=8;x<12;x++)for(let y=7;y<12;y++)for(let z=8;z<12;z++)cells.push((x*shape[1]+y)*shape[2]+z);
const at=affine.slice(0,3).map(r=>r[0]*9.5+r[1]*9+r[2]*9+r[3]);
const loose={detachedCells:{keys:Int32Array.from(cells),rows:new Uint32Array(cells.length).fill(1),width:1},
  rigidBodies:{keys:Int32Array.of(1),rows:Float64Array.from([...at,0,0,0,1,0,0,0,0,0,0]),width:13}};
// In step (`native-head-in-step`) a unit waits for its openings, so every picture of a session can be compared. Otherwise the openings follow.
async function session(engineWall,inStep=true){
  process.env.RESECTIONLAB_REFERENCE_PATHS=[...engineWall?[]:['episode-page-wall'],...inStep?['native-head-in-step']:[]].join();
  const surfaces=new Map();
  for(const [name,body,layer,mesh] of [['pial',null,'Cortex',{positions:Float32Array.from(sheet.positions.flat()),normals:Float32Array.from(sheet.normals.flat()),triangles:pial.triangles}],['skullOuter','bone','Skull',plane(11.4,1)],['skullInner','bone','Skull',plane(7.6,-1)]]){
    const cells=new Int32Array(mesh.positions.length/3);
    surfaces.set(name,{...mesh,name,body,cells,ownerCells:cells,layers:[layer]});
  }
  const scene=new OperativeSourceScene({surfaces,grid:{shape,affine},outlines:{},tracts:[]},regions,[0,0,1],()=>new THREE.MeshStandardMaterial());
  scene.setOwner(init.labels,regions);
  const drawn=[],built=[],acks=[],waited=[],tries=[];
  let run,event,stream,finish,done;
  for(const [episode,revision,unit] of units){
    if(run?.id!==episode){
      finish?.({status:'stopped'});await done;
      const api={surgicalEpisode:()=>new Promise(resolve=>{finish=resolve;}),episodeFieldConsumed:async()=>true,
        episodeInput:async args=>{if(args.command==='episodeAck')acks.push(args.reason);return {episodeId:episode,accepted:true,inputSeq:1};},
        onEvent:cb=>{event=cb;return()=>{};},onStream:cb=>{stream=cb;return()=>{};}};
      const onView=view=>{
        if(!view.episodeDisplay?.revision)return;
        const mb=scene.materialBand,{revision}=view.episodeDisplay,sent=engineWalls.get(view.materialBoundaryV1);
        // The bone on one side of the opening comes loose with the first bone cut and sinks: the sheets have moved when
        // the second one re-cuts the opening. The page's own wall is built as in its worker, from a copy of them.
        if(episode==='first'&&revision>4)Object.assign(view,loose);
        if(!engineWall&&revision===2){
          const {attachHead}=mb.backend;
          mb.backend.attachHead=(...args)=>attachHead(...structuredClone(args));
        }
        if(sent&&revision===7)new Int32Array(sent.record,0,1)[0]=9;
        if(engineWall&&inStep&&mb?.engineRims){
          // Hold back the worker's openings: the engine's wall of this unit is there, and nothing of it is drawn.
          const {backend}=mb,{build}=backend,jobs=[],before=triangles(scene);
          backend.build=job=>jobs.push(job);
          const ready=scene.prepareCorticalBand(view);
          backend.build=build;
          assert.equal(ready,!jobs.length);
          waited.push([revision,...jobs.map(job=>job.request.headOnly?'openings':'wall')].join());
          for(const job of jobs){
            if(!job.request.headOnly){build(job);continue;}
            assert.equal(scene.prepareCorticalBand(view),false);
            assert.equal(jobs.length,1);
            // An answer for another wall is not joined to this one.
            scene.applyMaterialBand(job.seq-1,{digest:'late',nativeUpdate:{head:new Map()}});
            assert.equal(scene.prepareCorticalBand(view),false);
            assert.deepEqual(triangles(scene),before);
            build(job);
          }
        }
        // Without a worker the page's own wall is there at the second try, and the engine's at the first.
        const ready=scene.prepareCorticalBand(view);
        if(!ready)assert.ok(scene.prepareCorticalBand(view));
        tries.push(ready?1:2);
        scene.update(view);
        drawn.push(triangles(scene));
        built.push(scene.asyncLog.splice(0).filter(e=>e.kind==='band').map(e=>e.outcome==='applied'?e.build.split(':')[0]:e.outcome).join());
        assert.ok(run.unitInstalled(view));
      };
      run=new EpisodeRun({id:episode,api,onView,onPose:()=>{},onGoal:()=>{},base:{stateId:'s',scene:{sceneId:'test',shape,affine,regions},removed:[],moved:[],slots:{}}});
      done=run.run('case','s','branch');
      // A Reset can find the job of a wall before it still in flight. The engine's new wall does not wait for it.
      if(engineWall&&scene.materialBand)scene.materialBand.inFlight=++scene.materialBand.seq;
      event({id:episode,event:'live',live:{kind:'started',engine:'native',unitWindow:1,nativeWorld:{},materialBoundary:wallMeta}});
    }
    const bytes=Uint8Array.from(Buffer.from(unit,'base64'));
    stream({loopId:episode,kind:'unit',seq:revision,quantum:revision,inputSeq:0,bytes});
    assert.equal(run.failed??undefined,undefined);
  }
  finish({status:'stopped'});await done;scene.dispose();
  return {drawn,built,acks,waited,tries};
}
const engine=await session(true),page=await session(false);
const no=undefined,missing='the wall before it is not the one here';
assert.deepEqual(engine.built,['engine','full','engine-refused,local','engine','engine','engine','engine-refused,full','engine','engine']);
assert.deepEqual(engine.acks,[no,no,missing,no,no,no,'NATIVE_WALL_RECORD: version 9',no,no]);
assert.deepEqual(engine.tries,[1,1,2,1,1,1,1,1,1]);
assert.deepEqual(page.tries,Array(9).fill(2));
assert.deepEqual(engine.waited,['2,wall','5,openings','6,openings','7,wall','1']);
assert.deepEqual(page.built,['full',...Array(8).fill('local')]);
assert.ok(page.acks.every(reason=>!reason));
engine.drawn.forEach((unit,i)=>assert.equal(unit.join('\n')===page.drawn[i].join('\n'),true,'unit '+i+' is drawn as from the page\'s own wall'));
// The session as it runs by default draws the same. How late an opening may be is checked in headCutTiles.test.mjs.
const following=await session(true,false);
following.drawn.forEach((unit,i)=>assert.equal(unit.join('\n')===page.drawn[i].join('\n'),true,'unit '+i+' ends as from the page\'s own wall'));
for(const [i,skull] of [[3,false],[4,true],[6,true],[7,true],[8,false]])
  assert.equal(engine.drawn[i].some(t=>t.startsWith('source-native-wall:bone')),skull,'skull opening in unit '+i);
