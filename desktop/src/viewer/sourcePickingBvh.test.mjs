import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
import * as THREE from 'three';

let server,cache,SourcePickingBvh,nativeProbeHits,markSheetProbeEdits,buildSourcePickingBvh;
before(async()=>{
  cache=await fs.mkdtemp(path.join(os.tmpdir(),'source-bvh-'));
  server=await createServer({root:fileURLToPath(new URL('../../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({SourcePickingBvh,nativeProbeHits,markSheetProbeEdits}=await server.ssrLoadModule('/src/viewer/sourcePickingBvh.ts'));
  ({buildSourcePickingBvh}=await server.ssrLoadModule('/src/viewer/sourcePickingBvhBuild.ts'));
});
after(async()=>{await server?.close();if(cache)await fs.rm(cache,{recursive:true,force:true});});

function fixture(options={}){
  const workers=[],events=[];
  class Worker {
    messages=[];terminated=false;
    postMessage(input,transfer){this.messages.push(structuredClone(input,{transfer}));}
    terminate(){this.terminated=true;}
    complete(){const input=this.messages.shift();this.onmessage({data:buildSourcePickingBvh(input)});}
  }
  const owner=new SourcePickingBvh({...options,onEvent:e=>{events.push(e);options.onEvent?.(e);},createWorker:()=>{const worker=new Worker();workers.push(worker);return worker;}});
  return {owner,workers,events};
}
function mesh(geometry=new THREE.BoxGeometry(2,2,2)){return new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));}
function hits(m,ray,reference=false){const out=[];(reference?THREE.Mesh.prototype.raycast:m.raycast).call(m,ray,out);return out.sort((a,b)=>a.distance-b.distance||a.faceIndex-b.faceIndex);}
function equalHits(a,b){assert.equal(a.length,b.length);for(let i=0;i<a.length;i++){assert.equal(a[i].faceIndex,b[i].faceIndex);assert.equal(a[i].face.materialIndex,b[i].face.materialIndex);assert(a[i].point.distanceTo(b[i].point)<1e-9);assert(Math.abs(a[i].distance-b[i].distance)<1e-9);}}

test('transient playback surfaces defer acceleration until demanded, preserve first-hit results and release unpicked bindings',()=>{
  const {owner,workers}=fixture(),a=mesh(),neverPicked=mesh();a.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));
  owner.install(a,a.geometry,false);owner.install(neverPicked,neverPicked.geometry,false);
  assert.equal(workers.length,0);assert.equal(owner.stats().copyBytes,0);assert.equal(owner.stats().buildsRequested,0);
  neverPicked.geometry.dispose();assert.equal(neverPicked.raycast,THREE.Mesh.prototype.raycast);
  equalHits(hits(a,ray),hits(a,ray,true));assert.equal(workers.length,1);assert.equal(owner.stats().buildsRequested,1);
  for(let i=0;i<4;i++)equalHits(hits(a,ray),hits(a,ray,true));
  assert.equal(owner.stats().buildsRequested,1);workers[0].complete();equalHits(hits(a,ray),hits(a,ray,true));
  assert.equal(owner.stats().acceleratedRaycasts,1);
  const boundary=mesh();owner.install(boundary,boundary.geometry,false);assert.equal(owner.stats().buildsRequested,1);
  owner.install(boundary,boundary.geometry);assert.equal(owner.stats().buildsRequested,2,'editable boundary may eagerly admit the same source geometry');
  owner.dispose();assert.equal(a.raycast,THREE.Mesh.prototype.raycast);assert.equal(boundary.raycast,THREE.Mesh.prototype.raycast);
});

test('retiring an eager surface releases its mesh binding when the BVH cannot admit it',()=>{
  const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));
  for(const options of [{maxInputBytes:1},{maxPending:1}]){
    const {owner,workers}=fixture(options),first=mesh(),retired=mesh();
    owner.install(first,first.geometry);
    retired.updateMatrixWorld(true);
    owner.install(retired,retired.geometry);
    assert.equal(owner.stats().buildsRequested,options.maxPending?1:0);
    equalHits(hits(retired,ray),hits(retired,ray,true));
    retired.geometry.dispose();
    assert.equal(retired.raycast,THREE.Mesh.prototype.raycast);
    if(workers.length)workers[0].complete();
    owner.dispose();
  }
});

test('one bounded worker copies only the active job, transfers disposable inputs, and preserves indices',()=>{
  const {owner,workers}=fixture(),a=mesh(),b=mesh(),positions=a.geometry.attributes.position.array,index=a.geometry.index.array;
  const initialPositions=positions.slice(),initialIndex=index.slice();owner.install(a,a.geometry);owner.install(b,b.geometry);
  assert.equal(workers.length,1);assert.equal(workers[0].messages.length,1);assert.equal(owner.stats().pendingGeometryRefs,1);
  assert.equal(owner.stats().copyBytes,positions.byteLength+index.byteLength);
  workers[0].complete();assert.equal(workers[0].messages.length,1);workers[0].complete();
  assert.equal(owner.stats().buildsCompleted,2);assert.equal(a.geometry.boundsTree.indirect,true);
  assert.equal(a.geometry.index.array,index);assert.deepEqual(index,initialIndex);assert.deepEqual(positions,initialPositions);
  owner.dispose();assert.equal(a.raycast,THREE.Mesh.prototype.raycast);assert.equal(a.geometry.boundsTree,undefined);
});
test('stable source IDs and unused historical positions preserve ordinary and accelerated triangle hits',()=>{
  const {owner,workers}=fixture(),reference=mesh(),source=reference.geometry,positions=source.attributes.position.array,normals=source.attributes.normal.array;
  const stable=new THREE.BufferGeometry(),p=new Float32Array(positions.length+3),n=new Float32Array(normals.length+3);p.set([1e6,-1e6,1e6]);p.set(positions,3);n.set(normals,3);
  stable.setAttribute('position',new THREE.BufferAttribute(p,3));stable.setAttribute('normal',new THREE.BufferAttribute(n,3));stable.setIndex(new THREE.BufferAttribute(Uint32Array.from(source.index.array,id=>id+1),1));
  source.computeBoundingBox();source.computeBoundingSphere();stable.boundingBox=source.boundingBox.clone();stable.boundingSphere=stable.boundingBox.getBoundingSphere(new THREE.Sphere());stable.userData.sourceIndexing='stable-source-ids';
  const actual=mesh(stable);actual.updateMatrixWorld(true);reference.updateMatrixWorld(true);const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));
  equalHits(hits(actual,ray,true),hits(reference,ray,true));owner.install(actual,stable);workers[0].complete();equalHits(hits(actual,ray),hits(reference,ray,true));
  assert.equal(stable.attributes.position.array,p);assert.equal(stable.index.array[0],source.index.array[0]+1);owner.dispose();actual.geometry.dispose();reference.geometry.dispose();
});

test('all source triangle IDs and physical hits match ordinary picking under affine transforms and deeper clipping',()=>{
  const {owner,workers}=fixture(),a=mesh(),b=mesh();b.position.z=-4;
  const parent=new THREE.Group();parent.add(a,b);parent.position.set(11,-7,23);parent.rotation.set(.2,.3,-.4);parent.scale.set(1.7,.8,2.1);parent.updateMatrixWorld(true);
  const origin=new THREE.Vector3(.17,.23,10).applyMatrix4(parent.matrixWorld),direction=new THREE.Vector3(0,0,-1).transformDirection(parent.matrixWorld);
  const ray=new THREE.Raycaster(origin,direction,0,100);ray.firstHitOnly=true;
  owner.install(a,a.geometry);owner.install(b,b.geometry);workers[0].complete();workers[0].complete();
  const accelerated=[...hits(a,ray),...hits(b,ray)].sort((a,b)=>a.distance-b.distance),reference=[...hits(a,ray,true),...hits(b,ray,true)].sort((a,b)=>a.distance-b.distance);
  equalHits(accelerated,reference);assert.equal(ray.firstHitOnly,true);assert(accelerated.length>=4);
  const clip=new THREE.Plane().setFromNormalAndCoplanarPoint(direction.clone(),new THREE.Vector3(0,0,-2).applyMatrix4(parent.matrixWorld));
  const selected=accelerated.find(h=>clip.distanceToPoint(h.point)>=0),expected=reference.find(h=>clip.distanceToPoint(h.point)>=0);
  assert(selected&&expected);assert.equal(selected.object,b);assert(selected.point.distanceTo(expected.point)<1e-9);owner.dispose();
});

test('fallback handles pending trees, smoothed display geometry, version changes and nonindexed source data',()=>{
  const {owner,workers}=fixture(),a=mesh(),source=a.geometry;const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));a.updateMatrixWorld(true);
  owner.install(a,source);equalHits(hits(a,ray),hits(a,ray,true));workers[0].complete();
  const smooth=source.clone();smooth.scale(.8,.8,.8);a.geometry=smooth;equalHits(hits(a,ray),hits(a,ray,true));
  a.geometry=source;source.attributes.position.setZ(0,1.1);source.attributes.position.needsUpdate=true;equalHits(hits(a,ray),hits(a,ray,true));
  const b=mesh(new THREE.BoxGeometry().toNonIndexed());b.updateMatrixWorld(true);owner.install(b,b.geometry);workers[0].complete();equalHits(hits(b,ray),hits(b,ray,true));
  assert.equal(b.geometry.index,null);assert(owner.stats().ordinaryRaycasts>=3);owner.dispose();
});

test('sheared source affine uses exact world near/far limits and restores the caller raycaster',()=>{
  const {owner,workers}=fixture(),a=mesh();a.matrixAutoUpdate=false;
  a.matrix.set(1,.7,.2,101,0,1,.3,-72,0,0,1,37,0,0,0,1);a.updateMatrixWorld(true);
  const origin=new THREE.Vector3(3,2,6).applyMatrix4(a.matrixWorld),target=new THREE.Vector3(0,.1,0).applyMatrix4(a.matrixWorld);
  const ray=new THREE.Raycaster(origin,target.sub(origin).normalize());const all=hits(a,ray,true);assert(all.length>0);
  ray.near=all[0].distance-.0001;ray.far=all[0].distance+.0001;const near=ray.near,far=ray.far;
  owner.install(a,a.geometry);workers[0].complete();equalHits(hits(a,ray),hits(a,ray,true));
  assert.equal(ray.near,near);assert.equal(ray.far,far);assert.equal(ray.firstHitOnly,undefined);owner.dispose();
});

test('overlapping grouped materials keep ordinary hit identity and downstream opacity selection',()=>{
  const {owner,workers}=fixture(),a=mesh(),b=mesh();b.position.z=-3;
  a.material=Array.from({length:6},(_,i)=>new THREE.MeshBasicMaterial({side:THREE.DoubleSide,transparent:true,opacity:i===4?0:.5}));
  a.position.set(.1,0,0);a.updateMatrixWorld(true);b.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(.17,.23,8),new THREE.Vector3(0,0,-1));
  owner.install(a,a.geometry);owner.install(b,b.geometry);workers[0].complete();workers[0].complete();
  const accelerated=[...hits(a,ray),...hits(b,ray)].sort((a,b)=>a.distance-b.distance),reference=[...hits(a,ray,true),...hits(b,ray,true)].sort((a,b)=>a.distance-b.distance);
  equalHits(accelerated,reference);
  const visible=h=>{const material=Array.isArray(h.object.material)?h.object.material[h.face.materialIndex]:h.object.material;return material.visible&&material.opacity>0;};
  const picked=accelerated.find(visible),expected=reference.find(visible);assert(picked&&expected);assert.equal(picked.faceIndex,expected.faceIndex);assert(picked.point.distanceTo(expected.point)<1e-9);owner.dispose();
});

test('retired and stale responses never attach trees, and failures release the queue with ordinary fallback',()=>{
  const {owner,workers}=fixture(),a=mesh(),b=mesh();owner.install(a,a.geometry);owner.install(b,b.geometry);
  a.geometry.dispose();assert.equal(a.raycast,THREE.Mesh.prototype.raycast);workers[0].complete();assert.equal(a.geometry.boundsTree,undefined);workers[0].complete();assert(b.geometry.boundsTree);
  const c=mesh(),d=mesh();owner.install(c,c.geometry);owner.install(d,d.geometry);workers[0].onerror();assert.equal(workers[0].terminated,true);assert.equal(c.geometry.boundsTree,undefined);
  assert.equal(workers.length,2);workers[1].complete();assert(d.geometry.boundsTree);
  const changed=mesh();owner.install(changed,changed.geometry);changed.geometry.attributes.position.needsUpdate=true;workers[1].complete();assert.equal(changed.geometry.boundsTree,undefined);
  owner.dispose();assert.equal(owner.stats().retainedRootBytes,0);
});

test('root/input/count caps bound retained memory and keep ordinary fallback available',()=>{
  const small=fixture({maxInputBytes:1}),a=mesh();small.owner.install(a,a.geometry);assert.equal(small.workers.length,0);assert.equal(a.geometry.boundsTree,undefined);small.owner.dispose();
  const roots=fixture({maxRetainedBytes:1}),oversized=mesh();roots.owner.install(oversized,oversized.geometry);roots.workers[0].complete();assert.equal(oversized.geometry.boundsTree,undefined);assert.equal(roots.owner.stats().retainedRootBytes,0);roots.owner.dispose();
  const {owner,workers}=fixture({maxGeometries:1,maxPending:2}),b=mesh(),c=mesh(),d=mesh();owner.install(b,b.geometry);owner.install(c,c.geometry);owner.install(d,d.geometry);
  assert.equal(owner.stats().pendingGeometryRefs,1);workers[0].complete();workers[0].complete();assert.equal(owner.stats().retainedGeometries,1);assert.equal(b.geometry.boundsTree,undefined);assert.equal(owner.stats().evictions,1);
  assert(owner.stats().retainedRootBytes<=owner.stats().maxRetainedBytes);owner.dispose();
});

test('LRU-evicted source trees re-admit on picking or reinstall without duplicate in-flight jobs',()=>{
  const {owner,workers}=fixture({maxGeometries:1}),a=mesh(),b=mesh();a.updateMatrixWorld(true);b.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));
  owner.install(a,a.geometry);workers[0].complete();owner.install(b,b.geometry);workers[0].complete();
  assert.equal(a.geometry.boundsTree,undefined);assert(b.geometry.boundsTree);
  const ordinary=owner.stats().ordinaryRaycasts,accelerated=owner.stats().acceleratedRaycasts;
  equalHits(hits(a,ray),hits(a,ray,true));
  assert.equal(owner.stats().ordinaryRaycasts,ordinary+1);assert.equal(owner.stats().acceleratedRaycasts,accelerated);
  assert.equal(owner.stats().buildsRequested,3);assert.equal(workers[0].messages.length,1);
  for(let i=0;i<4;i++)equalHits(hits(a,ray),hits(a,ray,true));
  owner.install(a,a.geometry);assert.equal(owner.stats().buildsRequested,3);assert.equal(workers[0].messages.length,1);
  workers[0].complete();equalHits(hits(a,ray),hits(a,ray,true));assert.equal(owner.stats().acceleratedRaycasts,accelerated+1);
  assert.equal(b.geometry.boundsTree,undefined);owner.install(b,b.geometry);owner.install(b,b.geometry);
  assert.equal(owner.stats().buildsRequested,4);assert.equal(workers[0].messages.length,1);
  workers[0].complete();assert(b.geometry.boundsTree);assert.equal(owner.stats().retainedGeometries,1);
  assert(owner.stats().retainedRootBytes<=owner.stats().maxRetainedBytes);owner.dispose();
});

test('worker failures and over-budget results stay fallback while an evicted source respects the queue cap',()=>{
  const ray=new THREE.Raycaster(new THREE.Vector3(.1,.2,8),new THREE.Vector3(0,0,-1));
  for(const kind of ['error','oversized']){
    const {owner,workers}=fixture(kind==='oversized'?{maxRetainedBytes:1}:{}),a=mesh();a.updateMatrixWorld(true);owner.install(a,a.geometry);
    if(kind==='error')workers[0].onerror();else workers[0].complete();
    for(let i=0;i<4;i++){equalHits(hits(a,ray),hits(a,ray,true));owner.install(a,a.geometry);}
    assert.equal(owner.stats().buildsRequested,1);assert.equal(owner.stats().activeJobs,0);assert.equal(owner.stats().pendingGeometryRefs,0);owner.dispose();
  }
  const {owner,workers}=fixture({maxGeometries:1,maxPending:2}),a=mesh(),b=mesh(),c=mesh(),d=mesh();a.updateMatrixWorld(true);
  owner.install(a,a.geometry);workers[0].complete();owner.install(b,b.geometry);workers[0].complete();
  b.geometry.dispose();
  owner.install(c,c.geometry);owner.install(d,d.geometry);const requested=owner.stats().buildsRequested;
  equalHits(hits(a,ray),hits(a,ray,true));assert.equal(owner.stats().buildsRequested,requested);assert.equal(owner.stats().pendingGeometryRefs,1);
  workers[0].complete();equalHits(hits(a,ray),hits(a,ray,true));assert.equal(owner.stats().buildsRequested,requested+1);assert.equal(owner.stats().pendingGeometryRefs,1);
  workers[0].complete();workers[0].complete();assert(a.geometry.boundsTree);assert.equal(owner.stats().retainedGeometries,1);owner.dispose();
});

test('every received active-job completion publishes settled worker/queue telemetry, including stale and capped results',()=>{
  for(const kind of ['ready','stale','capped','error']){
    const snapshots=[];
    const {owner,workers}=fixture({...kind==='capped'?{maxRetainedBytes:1}:{},onEvent:event=>{
      if(event.kind==='source-bvh-complete')snapshots.push({status:event.status,...owner.stats()});
    }}),a=mesh(),b=mesh();owner.install(a,a.geometry);owner.install(b,b.geometry);
    if(kind==='stale')a.geometry.dispose();
    if(kind==='error'){const input=workers[0].messages.shift();workers[0].onmessage({data:{id:input.id,error:'build failed'}});}
    else workers[0].complete();
    assert.equal(snapshots.length,1);assert.equal(snapshots[0].activeJobs,1);assert.equal(snapshots[0].pendingGeometryRefs,0);
    assert.equal(snapshots[0].status,kind==='ready'?'ready':'fallback');
    workers[0].complete();assert.equal(snapshots.length,2);assert.equal(snapshots[1].activeJobs,0);assert.equal(snapshots[1].pendingGeometryRefs,0);
    assert.equal(owner.stats().activeJobs,0);owner.dispose();
  }
});

test('native depth probes preserve all ordered hits and refit after position and index changes',()=>{
  const g=new THREE.SphereGeometry(8,80,48),material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const first=new THREE.Mesh(g,material),second=new THREE.Mesh(g.toNonIndexed(),material);
  const duplicate=new THREE.Mesh(g,material);
  const targets=[first,second,duplicate];
  for(const mesh of targets){
    mesh.position.set(-2,.5,1.5);
    mesh.scale.set(.75,1.1,.8);
    mesh.rotation.set(.25,.125,.75);
    mesh.updateMatrixWorld();
  }
  const check=()=>{
    for(const offset of [-20,-7,-4,-2,0,2,4,6,8,20]){
      const ray=new THREE.Raycaster(new THREE.Vector3(offset,1,20),new THREE.Vector3(0,0,-1));
      const simple=hits=>hits.map(({object,point,distance,faceIndex,uv,normal})=>[object.id,point.toArray(),distance,faceIndex,uv?.toArray(),normal?.toArray()]);
      assert.deepEqual(simple(nativeProbeHits(ray,targets)),simple(ray.intersectObjects(targets,false)));
    }
    assert.deepEqual(g.drawRange,{start:0,count:Infinity});
  };
  check();
  g.translate(14,0,0);
  check();
  g.index.array.reverse();g.index.needsUpdate=true;
  check();
  let custom=0;
  const ordinary=second.raycast;
  second.raycast=function(ray,hits){custom++;ordinary.call(this,ray,hits);};
  duplicate.layers.set(3);
  check();assert.equal(custom,20);
  g.dispose();second.geometry.dispose();material.dispose();
});

test('a depth probe that wants the first accepted hit finds the same one without searching behind it',()=>{
  let seed=7;const random=()=>(seed=seed*16807%2147483647)/2147483647,material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const shells=[8,7,5].map(r=>new THREE.Mesh(new THREE.SphereGeometry(r,80,48),material));
  shells.forEach((m,i)=>{m.scale.set(1+.2*i,.9,1.1);m.rotation.set(.3*i,.2,.1);m.updateMatrixWorld();});
  const twin=new THREE.Mesh(shells[1].geometry,material);twin.applyMatrix4(shells[1].matrixWorld);twin.updateMatrixWorld();
  const wrapped=new THREE.Mesh(shells[0].geometry,material);wrapped.scale.setScalar(1.05);wrapped.updateMatrixWorld();
  // A clip inside the surface's own raycast, as the native cut hides removed skin.
  wrapped.raycast=function(ray,out){const all=[];THREE.Mesh.prototype.raycast.call(this,ray,all);for(const h of all)if(h.point.x<1)out.push(h);};
  const targets=[...shells.toReversed(),twin,wrapped];
  const row=h=>h&&[targets.indexOf(h.object),h.distance,h.faceIndex,h.point.toArray()];
  // One raycaster for every ray, as the depth reading uses it: the order then starts with the last answers.
  const kept=new THREE.Raycaster();
  let found=0,fewer=0;
  for(let n=0;n<300;n++){
    const from=new THREE.Vector3(random()-.5,random()-.5,random()-.5).setLength(12+20*random());
    const at=new THREE.Vector3(random()-.5,random()-.5,random()-.5).multiplyScalar(14);
    const ray=new THREE.Raycaster(from,at.sub(from).normalize()),plane=new THREE.Plane(new THREE.Vector3(random()-.5,random()-.5,random()-.5).normalize(),12*random()-3);
    const accept=h=>h.object!==shells[0]&&plane.distanceToPoint(h.point)>=0;
    const all=nativeProbeHits(ray,targets),some=nativeProbeHits(ray,targets,accept);
    assert.deepEqual(row(some.find(accept)),row(all.find(accept)));
    kept.ray.copy(ray.ray);
    assert.deepEqual(row(nativeProbeHits(kept,targets,accept).find(accept)),row(all.find(accept)));
    assert.equal(kept.far,Infinity);
    assert.equal(ray.far,Infinity);
    found+=!!some.find(accept);fewer+=some.length<all.length;
  }
  assert.ok(found>150&&fewer>150,`${found} found, ${fewer} with less searched`);
  for(const m of shells)m.geometry.dispose();material.dispose();
});

test('native depth queries preserve clipped source hits through a pending BVH and a finite draw range',()=>{
  const {owner}=fixture(),g=new THREE.SphereGeometry(8,80,48),m=mesh(g);
  g.setDrawRange(300,g.index.count-600);
  const range={...g.drawRange};
  owner.install(m,g);
  const source=m.raycast;
  let calls=0;
  m.raycast=function(ray,out){
    calls++;
    const hits=[];
    source.call(this,ray,hits);
    for(const h of hits)if(h.point.z<0)out.push(h);
  };
  const ray=new THREE.Raycaster(new THREE.Vector3(.1,.1,20),new THREE.Vector3(0,0,-1));
  const check=()=>{
    const expected=hits(m,ray,true).filter(h=>h.point.z<0);
    assert.ok(expected.length);
    equalHits(nativeProbeHits(ray,[m]),expected);
    assert.deepEqual(g.drawRange,range);
  };
  check();
  g.translate(1,0,0);
  check();
  assert.equal(calls,2);
  assert.equal(owner.stats().ordinaryRaycasts,2);
  owner.dispose();g.dispose();m.material.dispose();
});

test('a depth probe refits the union of moved sheet runs, with a full fallback on missed versions',async()=>{
  const {vertexFaceAdjacency}=await server.ssrLoadModule('/src/viewer/incrementalVertexUpdate.ts');
  const geometry=new THREE.PlaneGeometry(10,10,80,80);
  const position=geometry.attributes.position;
  const adjacency=vertexFaceAdjacency(geometry.index.array,position.count);
  const mesh=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
  const check=()=>{
    for(const x of [-24,-3,3,24]){
      const ray=new THREE.Raycaster(new THREE.Vector3(x,.01,10),new THREE.Vector3(0,0,-1));
      const simple=hits=>hits.map(h=>[h.faceIndex,h.point.toArray(),h.distance]);
      const expected=simple(ray.intersectObject(mesh));
      assert.ok(expected.length);
      assert.deepEqual(simple(nativeProbeHits(ray,[mesh])),expected);
    }
  };
  geometry.userData.nativePoseVersion=0;
  nativeProbeHits(new THREE.Raycaster(),[mesh]);
  const move=(row,x,notify=true)=>{
    position.setX(row,x);geometry.computeBoundingSphere();
    geometry.userData.nativePoseVersion++;
    if(notify)markSheetProbeEdits(geometry,adjacency,[row]);
  };
  move(40*81,-35);move(40*81+80,35);check();
  move(40*81,-40,false);move(40*81+80,40);check();
  geometry.dispose();mesh.material.dispose();
});

test('the probe box test answers as Ray.intersectsBox on the grown run box (A12)',async()=>{
  const THREE=await import('three');
  const {rayMeetsBox}=await import('./sourcePickingBvh.ts');
  let seed=7;const rand=()=>((seed=(seed*1103515245+12345)>>>0)/4294967296)*8-4;
  const boxes=new Float32Array(6),ray=new THREE.Ray(),box=new THREE.Box3();
  let hits=0;
  for(let n=0;n<20000;n++){
    for(let k=0;k<3;k++){const a=rand(),b=rand();boxes[k]=Math.min(a,b);boxes[k+3]=n%97===0?boxes[k]:Math.max(a,b);}
    ray.origin.set(rand(),rand(),rand());
    // axis-aligned and zero components exercise the infinite and NaN slabs
    ray.direction.set(n%5===0?0:rand(),n%7===0?0:rand(),n%11===0?0:rand());
    if(n%13===0)ray.direction.set(0,0,n%2?1:-1);
    box.min.fromArray(boxes,0);box.max.fromArray(boxes,3);box.expandByScalar(1e-5);
    const want=ray.intersectsBox(box);
    assert.equal(rayMeetsBox(ray,boxes,0),want,'ray '+n);
    hits+=want?1:0;
  }
  assert.ok(hits>1000&&hits<19000);
});

test('the triangle reject keeps every triangle the ordinary ray test hits',async()=>{
  const {rayTriangles}=await import('./sourcePickingBvh.ts');
  let seed=7;const rand=()=>(seed=seed*16807%2147483647)/2147483647;
  const count=300,a=new THREE.Vector3(),b=new THREE.Vector3(),c=new THREE.Vector3(),out=new THREE.Vector3();
  let hits=0,kept=0;
  for(let trial=0;trial<200;trial++){
    const p=new Float32Array(9*count),scale=10**(4*rand()-2),at=200*rand();
    for(let i=0;i<count;i++)for(let k=0;k<3;k++){
      const centre=at+scale*(4*rand()-2);
      // Some are slivers or have a repeated coordinate.
      for(let v=0;v<3;v++)p[9*i+3*v+k]=centre+(rand()<.1?0:scale*(rand()-.5)*(rand()<.2?1e-4:2));
    }
    // Aim at shared corners as well as open space.
    const k=3*Math.floor(3*count*rand()),free=()=>at+scale*(40*rand()-20);
    const target=rand()<.6?new THREE.Vector3(p[k],p[k+1],p[k+2]):new THREE.Vector3(at,at,at);
    const origin=new THREE.Vector3(free(),free(),free()),ray=new THREE.Ray(origin,target.sub(origin).normalize());
    const keep=new Uint8Array(count);
    rayTriangles(ray,p,undefined,0,3*count,(start,size)=>{assert.equal(start%3+size%3,0);keep.fill(1,start/3,(start+size)/3);});
    for(let i=0;i<count;i++){
      kept+=keep[i];
      if(ray.intersectTriangle(a.fromArray(p,9*i),b.fromArray(p,9*i+3),c.fromArray(p,9*i+6),false,out)){hits++;assert.ok(keep[i]);}
    }
  }
  assert.ok(hits>400&&kept<1.2*hits,kept+' kept for '+hits+' hits');
});
