import {measureEpisodeField, tracingPage} from './episodeFieldTiming.ts';
import {runSize as probeRun} from './nativeRayBlocks.ts';
import type {VertexAdjacency} from './incrementalVertexUpdate.ts';
import {useReference} from './referencePaths.ts';
import * as THREE from 'three';
import {acceleratedRaycast,MeshBVH} from 'three-mesh-bvh';
import type {SourceBvhInput,SourceBvhResult} from './sourcePickingBvhBuild';

type Geometry=THREE.BufferGeometry;
type Signature={position:THREE.BufferAttribute;array:Float32Array;version:number;index:THREE.BufferAttribute|null;indexArray:Uint16Array|Uint32Array|null;indexVersion:number;layout:string};
type Entry={id:number;geometry:Geometry;signature:Signature;tree:MeshBVH|null;bytes:number;status:'queued'|'building'|'ready'|'evicted'|'fallback';dispose:()=>void};
type Binding={source:Geometry;original:THREE.Mesh['raycast'];bound:THREE.Mesh['raycast'];deferred:boolean;dispose:()=>void};
interface Options {
  maxRetainedBytes?:number;maxPending?:number;maxInputBytes?:number;maxGeometries?:number;
  onEvent?:(detail:Record<string,unknown>)=>void;
  createWorker?:()=>Worker;
}
const ordinaryRaycast=THREE.Mesh.prototype.raycast;

/** One source-owned visual picking worker. This never checks surgical contact.
 * Source attributes are immutable between ordinary Three.js version updates.
 * Pending requests retain geometry references; only the active job copies data.
 */
export class SourcePickingBvh {
  private readonly entries=new Map<Geometry,Entry>();
  private readonly ready=new Map<Geometry,Entry>();
  private readonly bindings=new Map<THREE.Mesh,Binding>();
  private queue:Entry[]=[];
  private active:Entry|null=null;
  private worker:Worker|null=null;
  private serial=0;
  private disposed=false;
  private retained=0;
  private readonly maxRetainedBytes:number;
  private readonly maxPending:number;
  private readonly maxInputBytes:number;
  private readonly maxGeometries:number;
  private readonly options:Options;
  private readonly counters={buildsRequested:0,buildsCompleted:0,workerStarts:0,workerFailures:0,copyBytes:0,transferredInputBytes:0,transferredResultBytes:0,evictions:0,fallbacks:0,staleResults:0,acceleratedRaycasts:0,ordinaryRaycasts:0};
  constructor(options:Options={}){
    this.options=options;
    this.maxRetainedBytes=options.maxRetainedBytes??128*1024**2;
    this.maxPending=options.maxPending??128;
    this.maxInputBytes=options.maxInputBytes??64*1024**2;
    this.maxGeometries=options.maxGeometries??128;
    if([this.maxRetainedBytes,this.maxPending,this.maxInputBytes,this.maxGeometries].some(v=>!Number.isSafeInteger(v)||v<1))throw Error('Positive integer BVH budgets required');
  }
  private signature(geometry:Geometry):Signature|null {
    const position=geometry.getAttribute('position'),index=geometry.getIndex();
    if(!(position instanceof THREE.BufferAttribute)||!(position.array instanceof Float32Array)||position.itemSize!==3||position.normalized)return null;
    if(index&&(!(index.array instanceof Uint16Array||index.array instanceof Uint32Array)||index.itemSize!==1||index.normalized))return null;
    return {position,array:position.array,version:position.version+(geometry.userData.nativePoseVersion??0),index,indexArray:index?.array as Uint16Array|Uint32Array|null??null,
      indexVersion:index?.version??0,layout:JSON.stringify([geometry.groups,geometry.drawRange])};
  }
  private current(entry:Entry):boolean {
    const now=this.signature(entry.geometry),old=entry.signature;
    return !!now&&now.position===old.position&&now.array===old.array&&now.version===old.version&&now.index===old.index&&now.indexArray===old.indexArray&&now.indexVersion===old.indexVersion&&now.layout===old.layout;
  }
  prepare(geometry:Geometry):boolean {
    if(this.disposed)return false;
    const previous=this.entries.get(geometry);
    if(previous){
      if(this.current(previous)){
        // Only an LRU eviction is eligible for re-admission. Failed builds and
        // over-budget results stay ordinary instead of retrying on every pick.
        if(previous.status==='evicted'&&!geometry.boundsTree&&this.queue.length+(this.active?1:0)<this.maxPending){
          previous.id=++this.serial;previous.status='queued';this.queue.push(previous);this.counters.buildsRequested++;this.pump();
        }
        return previous.status==='ready';
      }
      this.drop(previous);
    }
    const signature=this.signature(geometry);
    if(!signature||geometry.boundsTree||this.queue.length+(this.active?1:0)>=this.maxPending||this.entries.size>=this.maxPending+this.maxGeometries){this.counters.fallbacks++;return false;}
    const inputBytes=signature.array.byteLength+(signature.indexArray?.byteLength??0);
    if(inputBytes>this.maxInputBytes){this.counters.fallbacks++;return false;}
    const entry:Entry={id:++this.serial,geometry,signature,tree:null,bytes:0,status:'queued',dispose:()=>this.forget(geometry)};
    geometry.addEventListener('dispose',entry.dispose);this.entries.set(geometry,entry);this.queue.push(entry);this.counters.buildsRequested++;
    this.pump();return false;
  }
  /** Transient read-only frames bind exact ordinary picking immediately. Their
   * acceleration is demanded only by a real pick, avoiding a full tree/copy
   * for a surface that the next observed microstep will replace. */
  install(mesh:THREE.Mesh,sourceGeometry:Geometry,eager=true):void {
    if(this.disposed)return;
    const previous=this.bindings.get(mesh);
    if(previous?.source===sourceGeometry){if(eager){previous.deferred=false;this.prepare(sourceGeometry);}return;}
    if(previous)this.forget(mesh);
    const owner=this,original=mesh.raycast;
    const bound:THREE.Mesh['raycast']=function(this:THREE.Mesh,raycaster,hits){
      const entry=owner.entries.get(sourceGeometry);
      if(this.geometry===sourceGeometry&&entry?.tree&&sourceGeometry.boundsTree===entry.tree&&owner.current(entry)){
        owner.ready.delete(sourceGeometry);owner.ready.set(sourceGeometry,entry);owner.counters.acceleratedRaycasts++;
        const sample=sampledRay.get(raycaster);
        if(sample)sample.path='bvh';
        // All hits are required: a clipped nearer hit must allow a deeper one.
        const first=raycaster.firstHitOnly,near=raycaster.near,far=raycaster.far,start=hits.length;
        // The library scales local near/far by decomposed axis lengths, which
        // is insufficient for sheared source affines. Collect all local hits,
        // then apply Three.js's original world-distance interval exactly.
        try{raycaster.firstHitOnly=false;raycaster.near=0;raycaster.far=Infinity;acceleratedRaycast.call(this,raycaster,hits);}
        finally{raycaster.near=near;raycaster.far=far;if(first===undefined)delete raycaster.firstHitOnly;else raycaster.firstHitOnly=first;}
        let write=start;for(let read=start;read<hits.length;read++)if(!(hits[read].distance<near||hits[read].distance>far))hits[write++]=hits[read];hits.length=write;
      }else{
        // This call keeps the ordinary comparator. Repeated picks while the
        // replacement is queued/building cannot enqueue a duplicate job.
        if(this.geometry===sourceGeometry&&(binding.deferred||entry?.status==='evicted')){binding.deferred=false;owner.prepare(sourceGeometry);}
        owner.counters.ordinaryRaycasts++;
        const probe=activeProbe.get(raycaster);
        if(probe)probe(this,hits);
        else ordinaryRaycast.call(this,raycaster,hits);
      }
    };
    const binding:Binding={source:sourceGeometry,original,bound,deferred:!eager,dispose:()=>this.forget(mesh)};
    // A geometry can be disposed without ever getting a BVH entry. Keep the
    // mesh binding's lifetime tied to the geometry even if prepare refuses it.
    sourceGeometry.addEventListener('dispose',binding.dispose);
    mesh.raycast=bound;this.bindings.set(mesh,binding);if(eager)this.prepare(sourceGeometry);
  }
  private pump():void {
    if(this.disposed||this.active)return;
    const entry=this.queue.shift();if(!entry)return;
    if(this.entries.get(entry.geometry)!==entry||!this.current(entry)){this.drop(entry);this.pump();return;}
    try{
      this.active=entry;entry.status='building';
      if(!this.worker){
        this.worker=this.options.createWorker?.()??new Worker(new URL('./sourcePickingBvh.worker.ts',import.meta.url),{type:'module'});
        this.counters.workerStarts++;
        this.worker.onmessage=event=>this.receive(event.data);
        this.worker.onerror=()=>this.failure('source BVH worker failed');
      }
      const positions=new Float32Array(entry.signature.array),index=entry.signature.indexArray?.slice()??null;
      const input:SourceBvhInput={id:entry.id,positions,index,groups:entry.geometry.groups.map(g=>({...g})),drawRange:{...entry.geometry.drawRange}};
      const transfer:Transferable[]=[positions.buffer];if(index)transfer.push(index.buffer as ArrayBuffer);
      const bytes=positions.byteLength+(index?.byteLength??0);this.counters.copyBytes+=bytes;this.counters.transferredInputBytes+=bytes;
      this.worker.postMessage(input,transfer);
    }catch(cause){this.failure(cause instanceof Error?cause.message:String(cause));}
  }
  private receive(result:SourceBvhResult&{error?:string}):void {
    const entry=this.active;if(!entry||result.id!==entry.id){this.counters.staleResults++;return;}
    this.active=null;
    if(this.disposed)return;
    if(result.error){entry.status='fallback';this.counters.fallbacks++;this.emit({kind:'source-bvh-error',error:result.error});this.pump();this.emit({kind:'source-bvh-complete',id:result.id,status:'fallback'});return;}
    const bytes=result.serialized.roots.reduce((n,b)=>n+b.byteLength,0)+(result.serialized.indirectBuffer?.byteLength??0);
    this.counters.transferredResultBytes+=bytes;
    if(this.entries.get(entry.geometry)!==entry||!this.current(entry)||entry.geometry.boundsTree||bytes>this.maxRetainedBytes){
      entry.status='fallback';this.counters.fallbacks++;this.counters.staleResults++;this.pump();this.emit({kind:'source-bvh-complete',id:result.id,status:'fallback'});return;
    }
    try{
      while(this.ready.size&&(this.retained+bytes>this.maxRetainedBytes||this.ready.size>=this.maxGeometries)){
        const oldest=this.ready.values().next().value as Entry;this.releaseTree(oldest);oldest.status='evicted';this.counters.evictions++;
      }
      entry.tree=MeshBVH.deserialize(result.serialized,entry.geometry,{setIndex:false});entry.geometry.boundsTree=entry.tree;
      entry.bytes=bytes;entry.status='ready';this.retained+=bytes;this.ready.set(entry.geometry,entry);this.counters.buildsCompleted++;
      this.emit({kind:'source-bvh-ready',id:entry.id,inputBytes:entry.signature.array.byteLength+(entry.signature.indexArray?.byteLength??0),rootBytes:bytes,buildMs:result.buildMs});
    }catch(cause){entry.status='fallback';this.counters.fallbacks++;this.emit({kind:'source-bvh-error',error:String(cause)});}
    this.pump();this.emit({kind:'source-bvh-complete',id:result.id,status:entry.status});
  }
  private failure(message:string):void {
    this.counters.workerFailures++;if(this.active){this.active.status='fallback';this.counters.fallbacks++;}this.active=null;
    this.worker?.terminate();this.worker=null;this.emit({kind:'source-bvh-error',error:message});this.pump();
  }
  private emit(detail:Record<string,unknown>){this.options.onEvent?.(detail);}
  private releaseTree(entry:Entry){
    if(entry.tree&&entry.geometry.boundsTree===entry.tree)delete entry.geometry.boundsTree;
    this.retained-=entry.bytes;entry.bytes=0;entry.tree=null;this.ready.delete(entry.geometry);
  }
  private drop(entry:Entry){
    this.releaseTree(entry);entry.geometry.removeEventListener('dispose',entry.dispose);
    if(this.entries.get(entry.geometry)===entry)this.entries.delete(entry.geometry);
    this.queue=this.queue.filter(item=>item!==entry);
  }
  forget(target:THREE.Mesh|Geometry):void {
    if(target instanceof THREE.Mesh){const binding=this.bindings.get(target);if(binding){if(target.raycast===binding.bound)target.raycast=binding.original;binding.source.removeEventListener('dispose',binding.dispose);this.bindings.delete(target);}return;}
    for(const [mesh,binding] of this.bindings)if(binding.source===target)this.forget(mesh);
    const entry=this.entries.get(target);if(entry)this.drop(entry);
  }
  stats(){return {...this.counters,workerLive:this.worker?1:0,activeJobs:this.active?1:0,
    activeBuildInputBytes:this.active?this.active.signature.array.byteLength+(this.active.signature.indexArray?.byteLength??0):0,
    pendingGeometryRefs:this.queue.length,retainedGeometries:this.ready.size,retainedRootBytes:this.retained,
    maxRetainedBytes:this.maxRetainedBytes,maxInputBytes:this.maxInputBytes,maxPending:this.maxPending,
    memoryMeaning:'Retained serialized roots plus indirect triangle buffers; source geometry stays with renderer; one disposable input copy is bounded separately'};}
  dispose():void {
    if(this.disposed)return;this.disposed=true;this.worker?.terminate();this.worker=null;this.active=null;
    for(const mesh of [...this.bindings.keys()])this.forget(mesh);
    for(const entry of [...this.entries.values()])this.drop(entry);
    this.queue=[];
  }
}

/** Native depth probes must query the displayed triangles, including surfaces posed too frequently
 * for an asynchronous BVH. Reject runs of faces only when the ray misses their entire local box.
 * Keep the original face order, side, normals, UVs, distance limits and clip filtering in Three. */
const restBounds=new WeakMap<Geometry,{boxes:Float32Array;margin:number|Float64Array;version:number;index:Geometry['index']}>();
/** `margin`: how far the drawn faces can lie outside the rest boxes, for all runs or for each. */
export function bindProbeBounds(geometry:Geometry,boxes:Float32Array|undefined,margin:number|Float64Array){
  if(!boxes){restBounds.delete(geometry);return;}
  const version=(geometry.getAttribute('position') as THREE.BufferAttribute).version+(geometry.userData.nativePoseVersion??0);
  restBounds.set(geometry,{boxes,margin,version,index:geometry.index});
}
interface ProbeBoxes {
  position:THREE.BufferAttribute;version:number;index:THREE.BufferAttribute|null;indexVersion?:number;
  positions:THREE.BufferAttribute['array'];indices?:THREE.BufferAttribute['array'];boxes:Float32Array;dirty?:Uint8Array;
}
const probeBoxes=new WeakMap<THREE.BufferGeometry,ProbeBoxes>();

/** The displayed sheet uses the pristine triangles with hidden faces
 * collapsed in place. Thus a moved vertex can only affect the runs of
 * its original faces. Mark the union across installs until the next ray.
 * A full write, skipped version or index edit still reboxes everything. */
export function markSheetProbeEdits(geometry:Geometry,adjacency:VertexAdjacency,changed:ArrayLike<number>&Iterable<number>){
  if(restBounds.has(geometry))return;
  const prior=probeBoxes.get(geometry);
  if(!prior||!changed.length||!prior.index||prior.index!==geometry.index||prior.indexVersion!==prior.index.version||
    prior.indices!==prior.index.array||geometry.getAttribute('position')!==prior.position||prior.positions!==prior.position.array||
    prior.version+1!==prior.position.version+(geometry.userData.nativePoseVersion??0))return;
  const flags=prior.dirty??=new Uint8Array(prior.boxes.length/6);
  const {offsets,faces}=adjacency;
  for(const v of changed)for(let j=offsets[v];j<offsets[v+1];j++)flags[Math.floor(faces[j]*3/probeRun)]=1;
  prior.version++;
}

/** What the run boxes of a drawn surface were made from. */
export const probeState=(geometry:Geometry)=>({position:geometry.getAttribute('position'),index:geometry.index,indexVersion:geometry.index?.version,
  version:(geometry.getAttribute('position') as THREE.BufferAttribute).version+(geometry.userData.nativePoseVersion??0)});
/** The owner of a surface has moved or hidden only the triangles that `visit` names (first places in the index) since `was`: the next ray
 * boxes their runs again and keeps the others. Boxes that were not of `was` are made anew, as after any other edit. */
export function markProbeTriangles(geometry:Geometry,was:ReturnType<typeof probeState>,visit:(mark:(first:number)=>void)=>void){
  const prior=probeBoxes.get(geometry);
  if(!prior||restBounds.has(geometry)||prior.position!==was.position||prior.index!==was.index||prior.version!==was.version||prior.indexVersion!==was.indexVersion||
    geometry.index!==was.index||geometry.getAttribute('position')!==was.position||prior.positions!==prior.position.array||prior.indices!==prior.index?.array)return;
  const flags=prior.dirty??=new Uint8Array(prior.boxes.length/6);
  visit(first=>{flags[Math.floor(first/probeRun)]=1;});
  ({version:prior.version,indexVersion:prior.indexVersion}=probeState(geometry));
}

function probeBounds(geometry:THREE.BufferGeometry,position:THREE.BufferAttribute,count:number){
  const index=geometry.index,prior=probeBoxes.get(geometry);
  const current=prior?.position===position&&prior.version===position.version+(geometry.userData.nativePoseVersion??0)&&prior.positions===position.array&&
     prior.index===index&&prior.indexVersion===index?.version&&prior.indices===index?.array;
  const dirty=current?prior.dirty:undefined;
  if(current&&!dirty)return prior.boxes;
  // A pose changes positions without changing topology. Refill the same
  // bounds in place. They are private to this synchronous depth query.
  const p=position.array,ids=index?.array,size=6*Math.ceil(count/probeRun);
  const boxes=prior?.boxes.length===size?prior.boxes:new Float32Array(size);
  for(let start=0,b=0;start<count;start+=probeRun,b+=6){
    if(dirty&&!dirty[b/6])continue;
    let lx=Infinity,ly=Infinity,lz=Infinity,hx=-Infinity,hy=-Infinity,hz=-Infinity;
    const end=Math.min(start+probeRun,count);
    for(let i=start;i<end;i++){
      const k=3*(ids?ids[i]:i),x=p[k],y=p[k+1],z=p[k+2];
      lx=Math.min(lx,x);ly=Math.min(ly,y);lz=Math.min(lz,z);
      hx=Math.max(hx,x);hy=Math.max(hy,y);hz=Math.max(hz,z);
    }
    boxes[b]=lx;boxes[b+1]=ly;boxes[b+2]=lz;boxes[b+3]=hx;boxes[b+4]=hy;boxes[b+5]=hz;
  }
  if(dirty){dirty.fill(0);return boxes;}
  probeBoxes.set(geometry,{position,positions:p,version:position.version+(geometry.userData.nativePoseVersion??0),index,indices:ids,indexVersion:index?.version,boxes});
  return boxes;
}

// A clipped source mesh wraps the source BVH binding. Let that binding
// accelerate its ordinary fallback too, inside the clip test. The wrapper
// still receives every hit, including those behind a clipped nearer face.
type Probe=(mesh:THREE.Mesh,hits:THREE.Intersection[])=>void;
const activeProbe=new WeakMap<THREE.Raycaster,Probe>();
let probeSequence=0;
const sampledRay=new WeakMap<THREE.Raycaster,{path:string;candidates:number}>();
/** `Ray.intersectsBox` on the run box at boxes[b..b+5] grown by 1e-5 (`Box3.expandByScalar`), in the same operations,
 * in locals: the Box3 and the call returning a point boxed a number per test (A12). A box that the ray enters only
 * beyond `most` is left out. */
export function rayMeetsBox(ray:THREE.Ray,boxes:Float32Array,b:number,pad=1e-5,most=Infinity){
  const minX=boxes[b]+(-pad),minY=boxes[b+1]+(-pad),minZ=boxes[b+2]+(-pad);
  const maxX=boxes[b+3]+pad,maxY=boxes[b+4]+pad,maxZ=boxes[b+5]+pad;
  const {origin,direction}=ray;
  let tmin:number,tmax:number,tymin:number,tymax:number,tzmin:number,tzmax:number;
  const invdirx=1/direction.x,invdiry=1/direction.y,invdirz=1/direction.z;
  if(invdirx>=0){tmin=(minX-origin.x)*invdirx;tmax=(maxX-origin.x)*invdirx;}
  else{tmin=(maxX-origin.x)*invdirx;tmax=(minX-origin.x)*invdirx;}
  if(invdiry>=0){tymin=(minY-origin.y)*invdiry;tymax=(maxY-origin.y)*invdiry;}
  else{tymin=(maxY-origin.y)*invdiry;tymax=(minY-origin.y)*invdiry;}
  if((tmin>tymax)||(tymin>tmax))return false;
  if(tymin>tmin||isNaN(tmin))tmin=tymin;
  if(tymax<tmax||isNaN(tmax))tmax=tymax;
  if(invdirz>=0){tzmin=(minZ-origin.z)*invdirz;tzmax=(maxZ-origin.z)*invdirz;}
  else{tzmin=(maxZ-origin.z)*invdirz;tzmax=(minZ-origin.z)*invdirz;}
  if((tmin>tzmax)||(tzmin>tmax))return false;
  if(tzmin>tmin||tmin!==tmin)tmin=tzmin;
  if(tzmax<tmax||tmax!==tmax)tmax=tzmax;
  return !(tmax<0)&&!(tmin>most);
}
/** Visit, in face order, the triangles of positions lo..hi that the ray can meet. This is the plane and edge test of
 * `Ray.intersectTriangle` with room for rounding, so it only leaves out triangles which that test rejects. The
 * caller runs the ordinary raycast on what is left. Side, distance and clipping stay with it. */
export function rayTriangles(ray:THREE.Ray,p:ArrayLike<number>,ids:ArrayLike<number>|undefined,lo:number,hi:number,visit:(start:number,count:number)=>void){
  const {origin,direction}=ray,ox=origin.x,oy=origin.y,oz=origin.z,dx=direction.x,dy=direction.y,dz=direction.z;
  let first=-1;
  for(let i=lo;i+2<hi;i+=3){
    const a=3*(ids?ids[i]:i),b=3*(ids?ids[i+1]:i+1),c=3*(ids?ids[i+2]:i+2);
    const ax=p[a],ay=p[a+1],az=p[a+2],ux=p[b]-ax,uy=p[b+1]-ay,uz=p[b+2]-az,vx=p[c]-ax,vy=p[c+1]-ay,vz=p[c+2]-az;
    const qx=ox-ax,qy=oy-ay,qz=oz-az;
    // ray x edge, so that one product serves the plane and the first edge.
    const hx=dy*vz-dz*vy,hy=dz*vx-dx*vz,hz=dx*vy-dy*vx,det=ux*hx+uy*hy+uz*hz;
    const kx=qy*uz-qz*uy,ky=qz*ux-qx*uz,kz=qx*uy-qy*ux;
    const s=det<0?-1:1,u=s*(qx*hx+qy*hy+qz*hz),v=s*(dx*kx+dy*ky+dz*kz);
    const size=Math.abs(ux)+Math.abs(uy)+Math.abs(uz)+Math.abs(vx)+Math.abs(vy)+Math.abs(vz);
    const slack=1e-10*size*(Math.abs(qx)+Math.abs(qy)+Math.abs(qz)+size);
    // NaN never rejects.
    if(u<-slack||v<-slack||u+v>s*det+slack){
      if(first>=0){visit(first,i-first);first=-1;}
    }else if(first<0)first=i;
  }
  if(first>=0)visit(first,hi-first);
}
/** All hits of the ray on the displayed triangles, nearest first. With `accept` the caller wants only the first hit it accepts: what lies
 * farther than the nearest accepted one so far is not searched, so later hits may be missing. That first one is the same,
 * among equal distances too. */
export function nativeProbeHits(raycaster:THREE.Raycaster,targets:THREE.Object3D[],accept?:(hit:THREE.Intersection)=>boolean){
  const hits:THREE.Intersection[]=[],local=new THREE.Ray(),inverse=new THREE.Matrix4(),sphere=new THREE.Sphere();
  const far=raycaster.far;
  const sample=tracingPage()&&++probeSequence%32===1?{path:'',candidates:0}:undefined;
  const whole=useReference('native-ray-runs');
  const probe:Probe=(mesh,out)=>{
    const geometry=mesh.geometry,position=geometry.getAttribute('position');
    const count=geometry.index?.count??position?.count??0;
    const {start,count:limit}=geometry.drawRange;
    if(count<probeRun*8||start%3!==0||!(position instanceof THREE.BufferAttribute)||
      !(position.array instanceof Float32Array)||position.itemSize!==3||position.normalized||
      geometry.morphAttributes.position||Array.isArray(mesh.material)){
      if(sample){sample.path='full';sample.candidates+=Math.floor(count/3);}
      ordinaryRaycast.call(mesh,raycaster,out);
      return;
    }
    if(sample)sample.path='bounds';
    // Same broad phase as Mesh.raycast, before reading hundreds of
    // triangle runs on an off-axis vessel or fixed piece of skull.
    if(geometry.boundingSphere){
      if(!raycaster.ray.intersectsSphere(sphere.copy(geometry.boundingSphere).applyMatrix4(mesh.matrixWorld)))return;
      if(raycaster.ray.origin.distanceTo(sphere.center)-sphere.radius>raycaster.far+probeSlackMm)return;
    }
    const held=restBounds.get(geometry);
    const fixed=held?.index===geometry.index&&held.version===position.version+(geometry.userData.nativePoseVersion??0);
    const boxes=fixed?held.boxes:probeBounds(geometry,position,count);
    const margin=fixed?held.margin:0;
    local.copy(raycaster.ray).applyMatrix4(inverse.copy(mesh.matrixWorld).invert());
    const most=localReach(raycaster,mesh,local);
    let first=-1;
    // As in cursor picking, restrict the synchronous query only. Restore the original draw range
    // before rendering, including when a raycast throws.
    try{
      for(let b=0,i=0;b<=boxes.length;b+=6,i+=probeRun){
        if(b<boxes.length){
          if(rayMeetsBox(local,boxes,b,(typeof margin==='number'?margin:margin[b/6])+1e-5,most)){if(first<0)first=i;continue;}
        }
        if(first<0)continue;
        const lo=Math.max(first,start),hi=Math.min(i,count,start+limit);
        if(hi>lo){
          if(sample)sample.candidates+=Math.floor((hi-lo)/3);
          const cast=(from:number,size:number)=>{geometry.setDrawRange(from,size);ordinaryRaycast.call(mesh,raycaster,out);};
          if(whole)cast(lo,hi-lo);
          else rayTriangles(local,position.array,geometry.index?.array,lo,hi,cast);
        }
        first=-1;
      }
    }finally{geometry.setDrawRange(start,limit);}
  };
  const previous=activeProbe.get(raycaster),order=new Map<THREE.Intersection,number>();
  // The nearest surfaces first: most often one of them hides the rest.
  // The surfaces that answered this raycaster last go before all others. The order changes only the cost:
  // equal distances still go by the place in the list.
  const won=accept&&!whole?answered.get(raycaster)??[]:[];
  const turns=targets.map((object,place)=>({object,place,near:won.includes(object)?-1:accept?nearest(raycaster,object,sphere):0}));
  if(accept)turns.sort((a,b)=>a.near-b.near||a.place-b.place);
  const saved=sample&&sampledRay.get(raycaster);
  if(sample)sampledRay.set(raycaster,sample);
  activeProbe.set(raycaster,probe);
  try{
    for(const {object,place} of turns){
      if(!object.layers.test(raycaster.layers))continue;
      const start=hits.length,at=sample?performance.now():0;
      if(sample){sample.path='custom';sample.candidates=0;}
      if(object instanceof THREE.Mesh&&object.raycast===ordinaryRaycast)probe(object,hits);
      else object.raycast(raycaster,hits);
      if(sample)measureEpisodeField('page-probe',at,{family:object.name||object.type,
        probePath:sample.path,candidates:sample.candidates,rows:hits.length-start});
      if(accept)for(let i=start;i<hits.length;i++){
        order.set(hits[i],place);
        if(hits[i].distance<raycaster.far&&accept(hits[i]))raycaster.far=hits[i].distance;
      }
    }
  }finally{
    raycaster.far=far;
    if(sample){if(saved)sampledRay.set(raycaster,saved);else sampledRay.delete(raycaster);}
    if(previous)activeProbe.set(raycaster,previous);
    else activeProbe.delete(raycaster);
  }
  hits.sort((a,b)=>a.distance-b.distance||(accept?order.get(a)!-order.get(b)!:0));
  if(accept&&!whole){
    const first=hits.find(accept)?.object;
    // A depth reading alternates between the shaft and the view direction.
    if(first&&won[0]!==first)answered.set(raycaster,[first,...won.filter(o=>o!==first)].slice(0,2));
  }
  return hits;
}
const answered=new WeakMap<THREE.Raycaster,THREE.Object3D[]>();
const linear=new THREE.Matrix3(),probeSlackMm=1e-3;
/** How far along the local ray a hit can still be within `raycaster.far`, which is measured in the world. */
export function localReach(raycaster:THREE.Raycaster,mesh:THREE.Mesh,local:THREE.Ray){
  return (raycaster.far+probeSlackMm)/along.copy(local.direction).applyMatrix3(linear.setFromMatrix4(mesh.matrixWorld)).length();
}
const along=new THREE.Vector3();
/** A lower bound of the distance at which the ray can meet the object; 0 when nothing is known of it. */
function nearest(raycaster:THREE.Raycaster,object:THREE.Object3D,sphere:THREE.Sphere){
  const bound=(object as THREE.Mesh).geometry?.boundingSphere;
  if(!bound)return 0;
  sphere.copy(bound).applyMatrix4(object.matrixWorld);
  return Math.max(0,raycaster.ray.origin.distanceTo(sphere.center)-sphere.radius);
}
