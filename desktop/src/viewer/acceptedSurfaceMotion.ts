import {runSize} from './nativeRayBlocks.ts';
import {bindProbeBounds,rayMeetsBox} from './sourcePickingBvh.ts';
import {vectorRows} from './nativeFieldRows.ts';
import type {NativeDisplacement} from './nativeDisplacement.ts';
import * as THREE from 'three';
import {displacementKeys,movedDestinations} from './nativeWorld.ts';
import {useReference} from './referencePaths.ts';
import type {SurgicalView} from '../surgical-types';
import type {Point3,Shape3} from './coordinates';
import {sameArray,sameFieldEntries,sameSurgicalGrid} from './surgicalDisplayInputs.ts';

const bucketSize=4;
const zero:Point3=[0,0,0];
const coordinates=(i:number,[,ny,nz]:Shape3):Point3=>[Math.floor(i/(ny*nz)),Math.floor(i/nz)%ny,i%nz];
const index=(x:number,y:number,z:number,[,ny,nz]:Shape3)=>(x*ny+y)*nz+z;
const bucket=(x:number,y:number,z:number,shape:Shape3)=>
  (Math.floor(x/bucketSize)*(Math.ceil(shape[1]/bucketSize)+2)+Math.floor(y/bucketSize))*(Math.ceil(shape[2]/bucketSize)+2)+Math.floor(z/bucketSize);
type Cell={shift:Point3;residual:Point3;ambiguous:boolean;vesselRegion?:number;stamp?:number};

// One reusable residual workspace per source. The identity token never
// points back to a view. Sampling an older field after a newer one simply
// invalidates this lookup and recomputes from that field's immutable rows.
// A native press often changes every displacement while keeping exactly
// the same active cells. Only their sorted ids, never the values, determine
// the touched buckets and the eight corner addresses of a resting vertex.
interface RestLayout {
  ids:Int32Array;shape:Shape3;bounds:THREE.Box3;buckets:Set<number>;
  bindings?:WeakMap<THREE.BufferGeometry,Map<number,Int32Array>>;
  slots?:Map<number,number>;
}
class RestWorkspace {
  layout?:RestLayout;
  token?:object;
  readonly cells=new Map<number,Cell>();
  readonly pool:Cell[]=[];
  readonly resolved:Array<Cell|undefined>=[];
  /** R1: the current unit's stamp. Cells and slots resolved under an older stamp are recomputed in place,
   * so a unit no longer clears and refills the map, the pool and the slot list (`native-temporary-buffers`: clear). */
  stamp=0;
  /** The stamp under which each slot of `resolved` was resolved: a slot belongs to an id of one layout. */
  readonly slotStamp:number[]=[];
  readonly persistent=!useReference('native-temporary-buffers');
}
const workspaces=new WeakMap<Uint16Array,RestWorkspace>();
const guards=new WeakMap<Uint16Array,{shape:string;labels:string;fixed:Map<number,number[]|null>}>();

function attachedVesselSites(view:SurgicalView,owner:Uint16Array,soft:Set<number>){
  const brain=view.physics?.brain, assignment=brain?.assignment, schema='resectionlab.generated-glioma-materials.v1';
  const supported=new Set<number>();
  if(brain?.model!==schema||assignment?.schema!==schema||assignment.kind!=='assigned-generated-research'||
    !Array.isArray(assignment.vesselAttachments))return supported;
  const retained=assignment.vesselMotionModel==='retained-source-segments-v1';
  if(!retained&&view.scene.source?.procedurePolicySourceClass!=='generated-engineering')return supported;
  const vessels=new Set(view.scene.regions.filter(r=>r.material==='vessel').map(r=>r.id));
  const removed=new Set(view.removed);
  const broken=new Set([...view.cutEdges??[],...view.transectedEdges??[]].map(([a,b])=>Math.min(a,b)+','+Math.max(a,b)));
  for(const [site,support] of assignment.vesselAttachments){
    const delta=view.deformation?.[site],donor=view.deformation?.[support];
    if(!vessels.has(owner[site])||!soft.has(owner[support])||removed.has(site)||
      delta?.length!==3||!delta.some(Boolean)||!delta.every(Number.isFinite))continue;
    if(retained||(!removed.has(support)&&!broken.has(Math.min(site,support)+','+Math.max(site,support))&&
      donor?.length===3&&delta.every((v,i)=>v===donor[i])))supported.add(site);
  }
  return supported;
}

/** The caller also requires the same immutable volume/geometry installation. */
export function sameAcceptedMotion(a:SurgicalView|undefined,b:SurgicalView|undefined):boolean {
  if(a===b)return true;
  // Retained exposure bodies are filtered out of the moved cells by the caller.
  if(!a||!b||(a.operativeExposureV1&&a.moved.length)||(b.operativeExposureV1&&b.moved.length))return false;
  return !!a.planarBladeManeuver===!!b.planarBladeManeuver&&sameSurgicalGrid(a.scene,b.scene)&&
    sameArray(a.scene.regions,b.scene.regions,(p,q)=>p.id===q.id&&p.name===q.name&&p.material===q.material)&&
    sameArray(a.removed,b.removed)&&sameArray(a.moved,b.moved,(p,q)=>sameArray(p,q))&&sameFieldEntries(a.deformation,b.deformation,(p,q)=>sameArray(p,q));
}

/** Accepted movement is defined on source cells. The displayed mask already
 * includes rounded transport. Carry only its subvoxel remainder onto soft
 * surfaces; reverse the integer part when looking up the registered MRI. */
export class AcceptedSurfaceMotion {
  readonly cells=new Map<number,Cell>();
  readonly movingVesselRegions=new Set<number>();
  readonly buckets=new Set<number>();
  readonly bounds=new THREE.Box3();
  readonly shape:Shape3;
  readonly voxelToWorldLinear:THREE.Matrix3;
  readonly reportVesselMotion:boolean;
  private hasRasterTransport=false;
  private hasRest?:(id:number)=>boolean;
  private resolveRest?:(id:number)=>Cell|undefined;
  private restRows=0;
  private layout?:RestLayout;
  // A layout on its first use: the CPU path builds corner addresses only from the second use; the GPU path needs them now.
  private fresh?:RestLayout;
  private resolved?:Array<Cell|undefined>;
  private activate?:()=>void;
  /** Whether a slot was resolved in the current unit; otherwise marks it resolved now (R1). The cleared
   * reference keeps `??=`: a defined slot is current. */
  private slotCurrent:(slot:number)=>boolean=slot=>this.resolved?.[slot]!==undefined;
  get rowCount(){return this.resolveRest?this.restRows:this.cells.size;}
  get nativeRest(){return !!this.resolveRest;}
  private cell(id:number){return this.resolveRest?this.resolveRest(id):this.cells.get(id);}
  constructor(view:SurgicalView,owner:Uint16Array){
    this.shape=view.scene.shape;
    this.reportVesselMotion=view.physics?.brain?.assignment?.vesselMotionModel==='retained-source-segments-v1';
    const shape=view.scene.shape, destinations=movedDestinations(view.moved), cleared=new Set([...view.removed,...destinations.keys()]);
    const incoming=new Map<number,number[]>();
    for(const [source,to] of destinations){
      const list=incoming.get(to)??[]; list.push(source); incoming.set(to,list);
    }
    const soft=new Set(view.scene.regions.filter(r=>['brain','soft_tissue','tumor'].includes(r.material)).map(r=>r.id));
    const attached=attachedVesselSites(view,owner,soft);
    const voxelToWorld=new THREE.Matrix4().fromArray(view.scene.affine.flat()).transpose();
    this.voxelToWorldLinear=new THREE.Matrix3().setFromMatrix4(voxelToWorld);
    const inverse=this.voxelToWorldLinear.clone().invert();
    const vector=new THREE.Vector3();
    if(!destinations.size&&!attached.size&&!view.scene.regions.some(r=>r.material==='vessel'&&this.reportVesselMotion)){
      // No raster transfer. The 27-cell rigid guard depends only on the
      // source labels and the removal ledger. Cache the source-only part.
      const [nx,ny,nz]=shape,labels=[...soft].join(',');
      let guard=guards.get(owner);
      if(!guard||guard.labels!==labels||guard.shape!==shape.join(',')){
        guard={labels,shape:shape.join(','),fixed:new Map()};guards.set(owner,guard);
      }
      const fixedGuard=guard.fixed;
      const residualAt=(id:number,x:number,y:number,z:number,delta:Point3,into?:Cell)=>{
        let residual=zero;
        if(soft.has(owner[id])){
          vector.set(delta[0],delta[1],delta[2]).applyMatrix3(inverse);
          if(Math.max(Math.abs(vector.x),Math.abs(vector.y),Math.abs(vector.z))<=.500001){
            let nearby=fixedGuard.get(id);
            if(nearby===undefined){
              nearby=[];
              for(let a=Math.max(0,x-1);a<=Math.min(nx-1,x+1);a++)
                for(let b=Math.max(0,y-1);b<=Math.min(ny-1,y+1);b++)
                  for(let c=Math.max(0,z-1);c<=Math.min(nz-1,z+1);c++){
                    const i=(a*ny+b)*nz+c;
                    if(owner[i]&&!soft.has(owner[i]))nearby.push(i);
                  }
              fixedGuard.set(id,nearby.length?nearby:null);
            }
            let free=true;
            if(nearby)for(let k=0;k<nearby.length&&free;k++)free=cleared.has(nearby[k]);
            if(free){
              residual=into?.residual??[0,0,0];
              vector.toArray(residual);
            }
          }
        }
        if(!into)return {shift:zero,residual,ambiguous:false};
        if(residual===zero)into.residual.fill(0);
        return into;
      };
      if(view.nativeWorldV1){
        // The sparse field includes the whole volume. Resolve the guard and RAS transform only
        // for cells in the displayed stencils. No scratch vector escapes sample or sampleRest.
        const rows=view.deformation,token={},packed=vectorRows(rows),scratch:Point3=[0,0,0];
        const workspace=workspaces.get(owner)??new RestWorkspace();
        workspaces.set(owner,workspace);
        this.hasRest=id=>{
          const d=packed?packed.read(id,scratch):rows?.[id];
          return !!(d&&owner[id]&&!cleared.has(id)&&(d[0]||d[1]||d[2]));
        };
        const activate=this.activate=()=>{
          if(workspace.token===token)return;
          workspace.token=token;
          if(workspace.persistent){
            workspace.stamp++;
            // Bound the resident map by the cells near the moving field, not by the whole session.
            if(workspace.cells.size>65536)workspace.cells.clear();
            return;
          }
          workspace.cells.clear();
          workspace.resolved.length=0;
        };
        this.resolveRest=id=>{
          const {cells,pool}=workspace;
          activate();
          const hit=cells.get(id);
          if(hit&&(!workspace.persistent||hit.stamp===workspace.stamp))return hit;
          const delta=packed?packed.read(id,scratch):rows?.[id];
          if(!delta||!owner[id]||cleared.has(id)||!(delta[0]||delta[1]||delta[2])){
            if(hit)cells.delete(id);
            return;
          }
          // residualAt writes every component of the residual: a reused cell carries nothing over.
          const cell=hit??(workspace.persistent?{shift:zero,residual:[0,0,0],ambiguous:false}:pool[cells.size]??={shift:zero,residual:[0,0,0],ambiguous:false});
          residualAt(id,Math.floor(id/(ny*nz)),Math.floor(id/nz)%ny,id%nz,delta,cell);
          cell.stamp=workspace.stamp;
          if(!hit)cells.set(id,cell);
          return cell;
        };
        this.slotCurrent=slot=>{
          if(!workspace.persistent)return workspace.resolved[slot]!==undefined;
          if(workspace.slotStamp[slot]===workspace.stamp)return true;
          workspace.slotStamp[slot]=workspace.stamp;
          return false;
        };
        const keys=displacementKeys(rows),prior=workspace.layout;
        // Filter first. A deletion, a guarded-out owner, a zero row or a
        // different active key invalidates the address table. Never hash.
        let ids=prior&&prior.shape.every((v,i)=>v===shape[i])?prior.ids:undefined;
        let next:Int32Array|undefined;
        for(let i=0;i<keys.length;i++){
          const id=keys[i];
          if(packed){
            const a=packed.values;
            if(!owner[id]||cleared.has(id)||!(a[3*i]||a[3*i+1]||a[3*i+2]))continue;
          }else if(!this.hasRest(id))continue;
          if(!next&&ids?.[this.restRows]!==id){
            next=new Int32Array(keys.length);
            if(ids)next.set(ids.subarray(0,this.restRows));
          }
          if(next)next[this.restRows]=id;
          this.restRows++;
        }
        if(prior&&!next&&ids?.length===this.restRows){
          this.bounds.copy(prior.bounds);
          this.buckets=prior.buckets;
          this.layout=prior;
          this.resolved=workspace.resolved;
          return;
        }
        ids=(next??ids??new Int32Array()).subarray(0,this.restRows);
        for(const id of ids){
          const x=Math.floor(id/(ny*nz)),y=Math.floor(id/nz)%ny,z=id%nz;
          this.bounds.expandByPoint(vector.set(x,y,z));
          for(let a=Math.floor((x-1)/bucketSize);a<=Math.floor((x+1)/bucketSize);a++)
            for(let b=Math.floor((y-1)/bucketSize);b<=Math.floor((y+1)/bucketSize);b++)
              for(let c=Math.floor((z-1)/bucketSize);c<=Math.floor((z+1)/bucketSize);c++)
                this.buckets.add(bucket(a*bucketSize,b*bucketSize,c*bucketSize,shape));
        }
        this.bounds.expandByScalar(1);
        workspace.layout={ids,shape,bounds:this.bounds.clone(),buckets:this.buckets};
        this.fresh=workspace.layout;
        this.resolved=workspace.resolved;
        return;
      }
      for(const key in view.deformation){
        const id=+key;
        if(cleared.has(id)||!owner[id])continue;
        const delta=view.deformation[id];if(!delta.some(Boolean))continue;
        const x=Math.floor(id/(ny*nz)),y=Math.floor(id/nz)%ny,z=id%nz;
        this.cells.set(id,residualAt(id,x,y,z,delta));
        this.bounds.expandByPoint(vector.set(x,y,z));
        for(let a=x-1;a<=x+1;a+=2)for(let b=y-1;b<=y+1;b+=2)for(let c=z-1;c<=z+1;c+=2)this.buckets.add(bucket(a,b,c,shape));
      }
      this.bounds.expandByScalar(1);
      return;
    }
    const targets=new Set([...incoming.keys(),...Object.keys(view.deformation??{}).map(id=>destinations.get(+id)??+id)]);
    const fixed=(source:number,vesselRegion?:number)=>!soft.has(owner[source])&&!attached.has(source)&&owner[source]!==vesselRegion;
    const fixedOwner=(i:number,vesselRegion?:number)=>(!cleared.has(i)&&owner[i]!==0&&fixed(i,vesselRegion))||
      incoming.get(i)?.some(source=>fixed(source,vesselRegion));
    for(const to of targets){
      const sources=[...(incoming.get(to)??[])];
      if(!cleared.has(to)&&owner[to])sources.push(to);
      if(!sources.length)continue;
      const source=sources[0],ambiguous=sources.length!==1;
      // A uniquely occupied stationary vertex with no displacement needs no storage.
      const delta=view.deformation?.[source];
      if(!ambiguous&&source===to&&!delta?.some(Boolean))continue;
      const origin=coordinates(source,shape),p=coordinates(to,shape);
      const shift=p.map((v,j)=>v-origin[j]) as Point3;
      const vesselRegion=attached.has(source)?owner[source]:undefined;
      let residual:Point3=zero;
      if(!ambiguous&&delta&&(soft.has(owner[source])||vesselRegion!==undefined)){
        const d=vector.set(...delta).applyMatrix3(inverse).toArray();
        const remainder=d.map((v,j)=>v-shift[j]) as Point3;
        // Reject inconsistent source/raster pairs. The parent's authoritative
        // mask remains exact even when a model has a different transport rule.
        if(remainder.every(v=>Number.isFinite(v)&&Math.abs(v)<=.500001)){
          let fixed=false;
          for(let x=Math.max(0,p[0]-1);x<=Math.min(shape[0]-1,p[0]+1)&&!fixed;x++)
            for(let y=Math.max(0,p[1]-1);y<=Math.min(shape[1]-1,p[1]+1)&&!fixed;y++)
              for(let z=Math.max(0,p[2]-1);z<=Math.min(shape[2]-1,p[2]+1);z++)
                if(fixedOwner(index(x,y,z,shape),vesselRegion)){fixed=true;break;}
          if(!fixed)residual=remainder;
        }
      }
      if(vesselRegion!==undefined&&residual.some(Boolean))this.movingVesselRegions.add(vesselRegion);
      this.cells.set(to,{shift,residual,ambiguous,vesselRegion});
      this.bounds.expandByPoint(vector.set(...p));
      // Rounded transport has a one-cell edge guard in addition to its interpolation stencil.
      const radius=ambiguous||shift.some(Boolean)?2:1;
      this.hasRasterTransport ||= radius===2;
      for(const x of [p[0]-radius,p[0]+radius])for(const y of [p[1]-radius,p[1]+radius])for(const z of [p[2]-radius,p[2]+radius])
        this.buckets.add(bucket(x,y,z,shape));
    }
    this.bounds.expandByScalar(this.hasRasterTransport?2:1);
  }
  /** Only materialise the binding on a second use of this support.
   * Row zero means stationary. Corner order is the interpolator's order. */
  restCorners(geometry:THREE.BufferGeometry,key:number,vertices:number[],base:Attribute,firstUse=false){
    const layout=this.layout??(firstUse?this.fresh:undefined);
    if(!layout)return;
    this.activate!();
    const bindings=layout.bindings??=new WeakMap();
    let blocks=bindings.get(geometry);
    if(!blocks)bindings.set(geometry,blocks=new Map());
    const prior=blocks.get(key);
    if(prior)return prior;
    if(!layout.slots){
      const slots=layout.slots=new Map<number,number>();
      layout.ids.forEach((id,i)=>slots.set(id,i+1));
    }
    const [nx,ny,nz]=this.shape,corners=new Int32Array(vertices.length*8);
    let offset=0;
    for(const i of vertices){
      const x=Math.floor(base.getX(i)),y=Math.floor(base.getY(i)),z=Math.floor(base.getZ(i));
      for(let a=x;a<=x+1;a++)for(let b=y;b<=y+1;b++)for(let c=z;c<=z+1;c++)
        corners[offset++]=a<0||a>=nx||b<0||b>=ny||c<0||c>=nz?0:layout.slots.get((a*ny+b)*nz+c)??0;
    }
    blocks.set(key,corners);
    return corners;
  }
  /** Allocation-free version of the same C1 stencil for an unmoved
   * raster. All reverse mappings are identity and only residuals vary. */
  sampleRest(p:Point3,mask:Uint8Array,out:Point3,g:Float64Array,onlyUnknown=false,corners?:Int32Array,start=0){
    const x=p[0],y=p[1],z=p[2],ix=Math.floor(x),iy=Math.floor(y),iz=Math.floor(z);
    const tx=x-ix,ty=y-iy,tz=z-iz;
    const hx=tx*tx*(3-2*tx),hy=ty*ty*(3-2*ty),hz=tz*tz*(3-2*tz);
    const ax=6*tx*(1-tx),ay=6*ty*(1-ty),az=6*tz*(1-tz);
    const nx=this.shape[0],ny=this.shape[1],nz=this.shape[2];
    let mapped=false,affected=false;
    if(!onlyUnknown){out.fill(0);g.fill(0);}
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      if(ix+a<0||ix+a>=nx||iy+b<0||iy+b>=ny||iz+c<0||iz+c>=nz)continue;
      const wx=a?hx:1-hx,wy=b?hy:1-hy,wz=c?hz:1-hz,w=wx*wy*wz;
      if(!w)continue;
      const id=((ix+a)*ny+iy+b)*nz+iz+c;
      if(mask[id]){
        if(onlyUnknown)return false;
        mapped=true;
      }
      if(onlyUnknown&&this.hasRest){
        // Unknown depends on support, never on the guarded residual.
        // Avoid constructing the cell vector and guard for a mask-only query.
        affected ||= this.hasRest(id);
        continue;
      }
      if(onlyUnknown&&affected)continue;
      const slot=corners?corners[start+4*a+2*b+c]-1:-1;
      const cell=corners?(slot<0?undefined:this.resolvedSlot(slot,id)):this.cell(id);
      if(!cell)continue;
      affected=true;
      if(onlyUnknown)continue;
      for(let j=0;j<3;j++){
        const d=cell.residual[j];
        out[j]+=w*d;
        g[3*j]+=d*(a?ax:-ax)*wy*wz;
        g[3*j+1]+=d*wx*(b?ay:-ay)*wz;
        g[3*j+2]+=d*wx*wy*(c?az:-az);
      }
    }
    return affected&&!mapped;
  }
  /** In an identity raster a raw signal vertex touching any cell of its
   * mask always has a known owner. Cache this immutable half of sampleRest. */
  knownAtRest(x:number,y:number,z:number,mask:Uint8Array){
    const [nx,ny,nz]=this.shape;
    for(let i=Math.floor(x);i<=Math.ceil(x);i++)for(let j=Math.floor(y);j<=Math.ceil(y);j++)
      for(let k=Math.floor(z);k<=Math.ceil(z);k++)
        if(i>=0&&i<nx&&j>=0&&j<ny&&k>=0&&k<nz&&mask[(i*ny+j)*nz+k])return true;
    return false;
  }
  get identityRaster(){return !this.hasRasterTransport;}
  private resolvedSlot(slot:number,id:number){
    const resolved=this.resolved!;
    return this.slotCurrent(slot)?resolved[slot]:resolved[slot]=this.cell(id);
  }
  /** The active native cells in slot order (slot i+1 is `layout.ids[i]`, the order of `restCorners`). Their guarded
   * residuals are what `sampleRest` interpolates; the GPU path uploads exactly these values (A12). */
  get layoutToken():object|undefined{return this.layout??this.fresh;}
  slotResiduals(write:(slot:number,residual:readonly number[])=>void,slots?:Iterable<number>){
    const layout=this.layout??this.fresh;
    if(!layout)return 0;
    this.activate!();
    const resolved=this.resolved!;
    for(const slot of slots??layout.ids.keys()){
      const i=slots?slot-1:slot as number;
      const cell=this.slotCurrent(i)?resolved[i]:resolved[i]=this.cell(layout.ids[i]);
      const r=cell?.residual??zero;
      write(i+1,r);
    }
    return layout.ids.length;
  }
  /** C1 interpolation of accepted neighboring center remainders. At material
   * boundaries the MRI may be transported only when all contributing owners
   * have the same reverse mapping. Ambiguous triangles get no inferred signal. */
  sample(position:Point3,mask:Uint8Array,registered=true,vesselRegion?:number){
    const shape=this.shape,base=position.map(Math.floor);
    const t=position.map((v,j)=>v-base[j]),h=t.map(v=>v*v*(3-2*v)),dh=t.map(v=>6*v*(1-v));
    const shift:Point3=[0,0,0],gradient=new Float64Array(9);
    const normalizeVessel=this.reportVesselMotion&&vesselRegion!==undefined;
    let vesselWeight=0;
    const vesselWeightGradient:Point3=[0,0,0];
    let mapped:Point3|undefined,ambiguous=false,affected=false;
    for(let dx=0;dx<2;dx++)for(let dy=0;dy<2;dy++)for(let dz=0;dz<2;dz++){
      const x=base[0]+dx,y=base[1]+dy,z=base[2]+dz;
      if(x<0||x>=shape[0]||y<0||y>=shape[1]||z<0||z>=shape[2])continue;
      const wx=dx?h[0]:1-h[0],wy=dy?h[1]:1-h[1],wz=dz?h[2]:1-h[2],weight=wx*wy*wz;
      if(!weight)continue;
      const id=index(x,y,z,shape),cell=this.cell(id);
      if(mask[id]){
        const gridShift=cell?.shift??zero;
        if(cell?.ambiguous||mapped?.some((v,j)=>v!==gridShift[j]))ambiguous=true;
        mapped=gridShift;
        if(normalizeVessel){
          vesselWeight+=weight;
          vesselWeightGradient[0]+=(dx?dh[0]:-dh[0])*wy*wz;
          vesselWeightGradient[1]+=wx*(dy?dh[1]:-dh[1])*wz;
          vesselWeightGradient[2]+=wx*wy*(dz?dh[2]:-dh[2]);
        }
      }
      // At a vessel boundary the donor tissue and other branches cannot
      // extend the vessel. Only its own attached sites contribute movement.
      if(!cell||(vesselRegion!==undefined&&(!mask[id]||cell.vesselRegion!==vesselRegion)))continue;
      affected=true;
      for(let j=0;j<3;j++){
        const d=cell.residual[j];shift[j]+=weight*d;
        gradient[3*j]+=d*(dx?dh[0]:-dh[0])*wy*wz;
        gradient[3*j+1]+=d*wx*(dy?dh[1]:-dh[1])*wz;
        gradient[3*j+2]+=d*wx*wy*(dz?dh[2]:-dh[2]);
      }
    }
    // Air provides no positional constraint on a moved vessel wall. Keep
    // stationary vessel samples in the normalization across adjacent cells.
    if(normalizeVessel&&vesselWeight>1e-12)for(let j=0;j<3;j++){
      shift[j]/=vesselWeight;
      for(let axis=0;axis<3;axis++){
        const k=3*j+axis;
        gradient[k]=(gradient[k]-shift[j]*vesselWeightGradient[axis])/vesselWeight;
      }
    }
    // An edge on a tetrahedron can join two otherwise individually valid
    // samples. Reject the one-cell rim between distinct reverse mappings so
    // fragment interpolation cannot sample across an unsupported source seam.
    if(registered&&this.hasRasterTransport&&mapped&&!ambiguous){
      for(let x=Math.max(0,base[0]-1);x<=Math.min(shape[0]-1,Math.ceil(position[0])+1)&&!ambiguous;x++)
        for(let y=Math.max(0,base[1]-1);y<=Math.min(shape[1]-1,Math.ceil(position[1])+1)&&!ambiguous;y++)
          for(let z=Math.max(0,base[2]-1);z<=Math.min(shape[2]-1,Math.ceil(position[2])+1);z++){
            const id=index(x,y,z,shape);
            if(!mask[id])continue;
            const neighbor=this.cell(id);
            if(neighbor?.ambiguous||mapped.some((v,j)=>v!==(neighbor?.shift[j]??0))){ambiguous=true;break;}
          }
    }
    return {shift,gradient,sourceShift:mapped??zero,ambiguous:ambiguous||(affected&&!mapped)};
  }
}

// --- A12: native accepted motion in the vertex stage -------------------------------------------------------------
// The direct native path (identity raster, moving geometry, not registered, no vessel region) keeps rest positions in
// the static buffer. Each tick uploads only the guarded residual of every active cell (one texel per slot); two corner
// attributes per vertex hold the slots of `restCorners`, rebuilt when the active cell set changes. The vertex stage
// evaluates the same C1 stencil, shift and cofactor normal as `sampleRest`. `accepted-surface-cpu-pose` selects the CPU.
const atlasWidth=1024;
const acceptedShader=`
uniform highp sampler2D acceptedResidual;
uniform int acceptedBase;
attribute vec4 acceptedCornersLo;
attribute vec4 acceptedCornersHi;
vec3 acceptedRead(float s){int i=acceptedBase+int(s+.5);return texelFetch(acceptedResidual,ivec2(i%${atlasWidth},i/${atlasWidth}),0).xyz;}
`;
const acceptedMain=`
  vec3 acceptedShift=vec3(0.),acceptedR0=vec3(0.),acceptedR1=vec3(0.),acceptedR2=vec3(0.);
  bool acceptedMoved=false;
  if(max(max(max(acceptedCornersLo.x,acceptedCornersLo.y),max(acceptedCornersLo.z,acceptedCornersLo.w)),
     max(max(acceptedCornersHi.x,acceptedCornersHi.y),max(acceptedCornersHi.z,acceptedCornersHi.w)))>.5){
    vec3 acceptedT=position-floor(position);
    vec3 acceptedH=acceptedT*acceptedT*(3.-2.*acceptedT),acceptedQ=6.*acceptedT*(1.-acceptedT);
    for(int c=0;c<8;c++){
      float slot=c<4?acceptedCornersLo[c]:acceptedCornersHi[c-4];
      if(slot<.5)continue;
      bool ax=(c&4)!=0,ay=(c&2)!=0,az=(c&1)!=0;
      float wx=ax?acceptedH.x:1.-acceptedH.x,wy=ay?acceptedH.y:1.-acceptedH.y,wz=az?acceptedH.z:1.-acceptedH.z,w=wx*wy*wz;
      if(w==0.)continue;
      vec3 d=acceptedRead(slot);
      acceptedShift+=w*d;
      vec3 g=vec3((ax?acceptedQ.x:-acceptedQ.x)*wy*wz,wx*(ay?acceptedQ.y:-acceptedQ.y)*wz,wx*wy*(az?acceptedQ.z:-acceptedQ.z));
      acceptedR0+=d.x*g;acceptedR1+=d.y*g;acceptedR2+=d.z*g;
    }
    acceptedMoved=any(notEqual(acceptedShift,vec3(0.)))||any(notEqual(acceptedR0,vec3(0.)))||
      any(notEqual(acceptedR1,vec3(0.)))||any(notEqual(acceptedR2,vec3(0.)));
  }
`;
const acceptedNormal=`
  if(acceptedMoved){
    float fa=1.+acceptedR0.x,fb=acceptedR0.y,fc=acceptedR0.z,fd=acceptedR1.x,fe=1.+acceptedR1.y,ff=acceptedR1.z,
      fh=acceptedR2.x,fj=acceptedR2.y,fk=1.+acceptedR2.z;
    vec3 n=objectNormal;
    vec3 m=vec3(dot(vec3(fe*fk-ff*fj,ff*fh-fd*fk,fd*fj-fe*fh),n),dot(vec3(fc*fj-fb*fk,fa*fk-fc*fh,fb*fh-fa*fj),n),
      dot(vec3(fb*ff-fc*fe,fc*fd-fa*ff,fa*fe-fb*fd),n));
    if(dot(m,m)>1e-14)objectNormal=normalize(m);
  }
`;
// The slots some GPU-posed vertex reads, per layout: only those residuals are resolved and uploaded each tick.
const usedSlots=new WeakMap<object,Set<number>>();
/** One residual texture per viewer for the GPU path of native accepted motion (A12). */
export class AcceptedResidualAtlas {
  readonly uniform:{value:THREE.DataTexture};
  private pixels=new Float32Array(4*atlasWidth*8);
  private first=true;
  private written=0;
  private field?:AcceptedSurfaceMotion;
  private shared?:NativeDisplacement;
  private readonly dirty=new Map<number,{start:number;count:number}>();
  private readonly materials=new WeakSet<THREE.Material>();
  constructor(){this.uniform={value:this.texture()};}
  private texture(){
    const tex=new THREE.DataTexture(this.pixels,atlasWidth,this.pixels.length/(4*atlasWidth),THREE.RGBAFormat,THREE.FloatType);
    tex.onUpdate=()=>{this.first=false;};
    tex.needsUpdate=true;
    return tex;
  }
  /** Upload this field's residuals: texels that changed, by row span. */
  rebind(shared?:NativeDisplacement){
    if(shared!==this.shared&&this.field)this.publish(this.field,shared);
  }
  publish(field:AcceptedSurfaceMotion,shared?:NativeDisplacement){
    if(this.field===field&&this.shared===shared)return;
    this.field=field;
    this.shared=shared;
    const count=field.rowCount+1;
    if(shared){
      shared.accepted(count,write=>field.slotResiduals(write,usedSlots.get(field.layoutToken!)??[]));
      return;
    }
    if(4*count>this.pixels.length){
      let rows=this.pixels.length/(4*atlasWidth);
      while(4*atlasWidth*rows<4*count)rows*=2;
      const grown=new Float32Array(4*atlasWidth*rows);grown.set(this.pixels);this.pixels=grown;
      this.uniform.value.dispose();this.uniform.value=this.texture();this.first=true;
    }
    const a=this.pixels;
    // The residual array is passed whole: doubles passed to a call that is not inlined are boxed (A12).
    const write=(slot:number,r:readonly number[])=>{
      const i=4*slot,x=Math.fround(r[0]),y=Math.fround(r[1]),z=Math.fround(r[2]);
      if(a[i]===x&&a[i+1]===y&&a[i+2]===z)return;
      a[i]=x;a[i+1]=y;a[i+2]=z;a[i+3]=1;
      if(this.first)return;
      const row=Math.floor(slot/atlasWidth),range=this.dirty.get(row);
      if(!range)this.dirty.set(row,{start:i,count:4});
      else{const end=Math.max(i+4,range.start+range.count);range.start=Math.min(range.start,i);range.count=end-range.start;}
    };
    // Unread slots keep whatever they held; no vertex of this layout addresses them.
    const written=field.slotResiduals(write,usedSlots.get(field.layoutToken!)??[])+1;
    this.written=written;
    const tex=this.uniform.value;
    if(this.first){tex.needsUpdate=true;}
    else if(this.dirty.size){
      for(const range of tex.updateRanges){
        const row=Math.floor(range.start/(4*atlasWidth)),held=this.dirty.get(row);
        if(!held)this.dirty.set(row,{...range});
        else{const end=Math.max(range.start+range.count,held.start+held.count);held.start=Math.min(held.start,range.start);held.count=end-held.start;}
      }
      tex.clearUpdateRanges();
      for(const range of this.dirty.values())tex.addUpdateRange(range.start,range.count);
      tex.needsUpdate=true;
    }
    this.dirty.clear();
  }
  /** Add the vertex stage to a material (and keep its other compile hooks). */
  install(material:THREE.Material){
    if(this.materials.has(material))return;
    this.materials.add(material);
    const prior=material.onBeforeCompile,key=material.customProgramCacheKey,base=key.call(material);
    material.onBeforeCompile=(program,renderer)=>{
      prior.call(material,program,renderer);
      const atlas=this;
      program.uniforms.acceptedResidual={get value(){return (atlas.shared??atlas).uniform.value;}};
      program.uniforms.acceptedBase={get value(){return atlas.shared?.acceptedBase??0;}};
      program.vertexShader=acceptedShader+program.vertexShader
        .replace('void main() {','void main() {'+acceptedMain)
        .replace('#include <beginnormal_vertex>','#include <beginnormal_vertex>'+acceptedNormal)
        .replace('#include <begin_vertex>','#include <begin_vertex>\n  if(acceptedMoved)transformed+=acceptedShift;');
    };
    material.customProgramCacheKey=()=>base+'/accepted-motion-gpu-v1';
    material.needsUpdate=true;
  }
}
/** A sheet that follows the native atlas (`NativeDisplacement.follow`) takes no motion here, only its UNKNOWN flags. */
export function holdAcceptedMotion(geometry:THREE.BufferGeometry,held:boolean){
  const state=states.get(geometry),gpu=state?.gpu;
  if(!gpu||!!gpu.held===held)return;
  gpu.held=held;gpu.layout={};
  gpuAcceptedMotion(geometry,state!,state!.field,state!.unknown&&gpu.mask);
}
/** The direct native path on the GPU: corner slots for the field's layout; positions stay at rest. */
function gpuAcceptedMotion(geometry:THREE.BufferGeometry,state:DisplayState,field:AcceptedSurfaceMotion|null,mask?:Uint8Array){
  const {base}=state;
  // A registered surface reads its rest point as position + offset. Positions stay at rest here, so the offset is
  // zero; the unknown flag (an active corner, none of them in the mask) depends only on the active cells and the mask.
  if(mask&&!state.offset){
    state.offset=new THREE.BufferAttribute(new Float32Array(base.count*3),3);
    state.unknown=new THREE.BufferAttribute(new Float32Array(base.count),1);
    geometry.setAttribute('corticalRestOffset',state.offset);geometry.setAttribute('corticalUnknown',state.unknown);
  }
  if(!state.gpu){
    const lo=new THREE.BufferAttribute(new Float32Array(4*base.count),4),hi=new THREE.BufferAttribute(new Float32Array(4*base.count),4);
    geometry.setAttribute('acceptedCornersLo',lo);geometry.setAttribute('acceptedCornersHi',hi);
    state.gpu={lo,hi};
    // A stencil shift is under one voxel (a guarded residual is at most half a voxel on each axis).
    geometry.boundingBox!.copy(state.bounds).expandByScalar(1);
    geometry.boundingSphere!.copy(state.sphere);geometry.boundingSphere!.radius+=1;
    prepareRayBlocks(geometry,state);
  }
  const gpu=state.gpu,layout=field?.layoutToken;
  if(gpu.layout===layout&&gpu.mask===mask)return;
  const lo=gpu.lo.array as Float32Array,hi=gpu.hi.array as Float32Array,unknown=mask?state.unknown!.array as Float32Array:undefined;
  lo.fill(0);hi.fill(0);unknown?.fill(0);
  const p:Point3=[0,0,0],shift:Point3=[0,0,0],g=new Float64Array(9);
  let used=layout?usedSlots.get(layout):undefined;
  if(layout&&!used)usedSlots.set(layout,used=new Set());
  if(field&&layout)for(const key of field.buckets){
    const vertices=state.buckets.get(key);
    if(!vertices)continue;
    const corners=field.restCorners(geometry,key,vertices,base,true);
    if(!corners)continue;
    for(let row=0;row<vertices.length;row++){
      const i=vertices[row],at=8*row;
      // Only ownership is needed here. The texture supplies the residual
      // and the shader evaluates the gradient. A changed mask can change
      // ownership even if all eight slot addresses stay put.
      if(unknown){p[0]=base.getX(i);p[1]=base.getY(i);p[2]=base.getZ(i);unknown[i]=Number(field.sampleRest(p,mask!,shift,g,true,corners,at));}
      if(gpu.held)continue;
      for(let k=0;k<8;k++)if(corners[at+k])used!.add(corners[at+k]);
      lo[4*i]=corners[at];lo[4*i+1]=corners[at+1];lo[4*i+2]=corners[at+2];lo[4*i+3]=corners[at+3];
      hi[4*i]=corners[at+4];hi[4*i+1]=corners[at+5];hi[4*i+2]=corners[at+6];hi[4*i+3]=corners[at+7];
    }
  }
  gpu.layout=layout;gpu.mask=mask;
  gpu.lo.needsUpdate=gpu.hi.needsUpdate=true;
  if(unknown){state.unknown!.needsUpdate=true;state.offset!.needsUpdate=true;}
}
const noMask=new Uint8Array(0);
/** Picking and probes on a GPU-posed surface: the same posed positions, computed only when a ray asks (A12). */
const posedForRays=new WeakMap<THREE.BufferGeometry,{field:AcceptedSurfaceMotion|null;geometry:THREE.BufferGeometry}>();
export function acceptedRayGeometry(geometry:THREE.BufferGeometry){
  const state=states.get(geometry);
  if(!state?.gpu)return geometry;
  const field=state.field;
  let held=posedForRays.get(geometry);
  if(held?.field===field)return held.geometry;
  if(!held){
    const g=new THREE.BufferGeometry();
    if(geometry.index)g.setIndex(geometry.index);
    g.setAttribute('position',state.base.clone());
    held={field:null,geometry:g};posedForRays.set(geometry,held);
  }
  const out=held.geometry.getAttribute('position') as Attribute,base=state.base;
  out.copyArray(base.array);
  if(field){
    const p:Point3=[0,0,0],shift:Point3=[0,0,0],g=new Float64Array(9);
    for(const key of field.buckets){
      const vertices=state.buckets.get(key);
      if(!vertices)continue;
      const corners=field.restCorners(geometry,key,vertices,base,true);
      for(let row=0;row<vertices.length;row++){
        const i=vertices[row];
        p[0]=base.getX(i);p[1]=base.getY(i);p[2]=base.getZ(i);
        field.sampleRest(p,noMask,shift,g,false,corners,row*8);
        if(shift[0]||shift[1]||shift[2])out.setXYZ(i,p[0]+shift[0],p[1]+shift[1],p[2]+shift[2]);
      }
    }
  }
  out.needsUpdate=true;
  held.geometry.setDrawRange(geometry.drawRange.start,geometry.drawRange.count);
  held.geometry.computeBoundingSphere();held.geometry.computeBoundingBox();
  held.field=field;
  return held.geometry;
}
/** Keep the expensive C1 interpolation lazy for depth probes too. The
 * accepted residual is at most .500001 voxel on each axis. C1 corner
 * weights are nonnegative and sum to one. Cover float storage as well. */
type RayBlocks={boxes:Float32Array;index:THREE.BufferGeometry['index'];version?:number;
  geometry:THREE.BufferGeometry;seen:Uint32Array;stamp:number;margin:number};
const rayBlocks=new WeakMap<THREE.BufferGeometry,RayBlocks>();
export function bindAcceptedRayBlocks(source:THREE.BufferGeometry,boxes:Float32Array){
  const state=states.get(source);
  if(!state?.gpu)return;
  const geometry=new THREE.BufferGeometry();
  if(source.index)geometry.setIndex(source.index);
  geometry.setAttribute('position',state.base.clone());
  geometry.boundingBox=source.boundingBox!.clone();
  geometry.boundingSphere=source.boundingSphere!.clone();
  const margin=.500001+2**-22*(1+Math.max(state.bounds.min.length(),state.bounds.max.length()));
  bindProbeBounds(geometry,boxes,margin);
  rayBlocks.set(source,{boxes,index:source.index,version:source.index?.version,
    geometry,seen:new Uint32Array(state.base.count),stamp:0,margin});
}
function prepareRayBlocks(source:THREE.BufferGeometry,state:DisplayState){
  const index=source.index,version=index?.version;
  if(typeof Worker==='undefined'||typeof window==='undefined'||!(state.base.array instanceof Float32Array)||
    (index&&!(index.array instanceof Uint16Array||index.array instanceof Uint32Array)))return;
  let worker:Worker|undefined;
  const close=()=>{worker?.terminate();worker=undefined;source.removeEventListener('dispose',close);};
  try{
    worker=new Worker(new URL('./nativeRayBlocks.worker.ts',import.meta.url),{type:'module'});
    source.addEventListener('dispose',close);
    worker.onerror=worker.onmessageerror=close;
    worker.onmessage=({data}:MessageEvent<Float32Array>)=>{
      if(worker&&source.index===index&&index?.version===version)bindAcceptedRayBlocks(source,data);
      close();
    };
    worker.postMessage({position:state.base.array,index:index?.array??null});
  }catch{close();}
}
/** Invoke the original raycaster on candidate runs in their original
 * order. Keep original face ids and all hits for subsequent clipping.
 * A pending build, unsupported layout or index change uses the full copy. */
export function acceptedRayRanges(source:THREE.BufferGeometry,ray:THREE.Ray,visit:(g:THREE.BufferGeometry)=>void){
  const state=states.get(source),blocks=rayBlocks.get(source);
  if(!state?.gpu||!blocks||blocks.index!==source.index||blocks.version!==source.index?.version||source.drawRange.start%3!==0)return false;
  const {geometry,boxes,seen,margin}=blocks,{base,field}=state;
  const target=geometry.getAttribute('position') as THREE.BufferAttribute,ids=geometry.index?.array;
  const {start,count}=source.drawRange,end=Math.min(start+count,ids?.length??base.count);
  const p:Point3=[0,0,0],shift:Point3=[0,0,0],gradient=new Float64Array(9);
  if(++blocks.stamp>0xffffffff){blocks.stamp=1;seen.fill(0);}
  let first=-1;
  for(let i=0,b=0;b<=boxes.length;b+=6,i+=runSize){
    if(b<boxes.length&&rayMeetsBox(ray,boxes,b,margin)){
      if(first<0)first=i;
      continue;
    }
    if(first<0)continue;
    const lo=Math.max(first,start),hi=Math.min(i,end);
    first=-1;
    if(lo>=hi)continue;
    for(let k=lo;k<hi;k++){
      const v=ids?ids[k]:k;
      if(seen[v]===blocks.stamp)continue;
      seen[v]=blocks.stamp;
      p[0]=base.getX(v);p[1]=base.getY(v);p[2]=base.getZ(v);
      if(field)field.sampleRest(p,noMask,shift,gradient);
      target.setXYZ(v,p[0]+shift[0],p[1]+shift[1],p[2]+shift[2]);
    }
    geometry.setDrawRange(lo,hi-lo);
    visit(geometry);
  }
  return true;
}
export function acceptedMotionOnGpu(geometry:THREE.BufferGeometry){return !!states.get(geometry)?.gpu;}

type Attribute=THREE.BufferAttribute;
type SurfaceMotionEvidence={movedVertices:number;maxSubvoxelVertexOffsetMm:number};
type DisplayState={support?:{layout:object;mask:Uint8Array};known?:{mask:Uint8Array;rows:Uint8Array};base:Attribute;normal?:Attribute;positions?:Attribute;normals?:Attribute;offset?:Attribute;unknown?:Attribute;
  bounds:THREE.Box3;sphere:THREE.Sphere;buckets:Map<number,number[]>;changed:number[];field:AcceptedSurfaceMotion|null;vesselMotion?:SurfaceMotionEvidence;
  gpu?:{layout?:object;held?:boolean;mask?:Uint8Array;lo:Attribute;hi:Attribute}};
const states=new WeakMap<THREE.BufferGeometry,DisplayState>();
/** Same rest coordinates for a resident clip before and after the first motion. */
export function acceptedRestPosition(geometry:THREE.BufferGeometry){
  return states.get(geometry)?.base ?? geometry.getAttribute('position');
}
const attr=(geometry:THREE.BufferGeometry,name:string)=>geometry.getAttribute(name) as Attribute|undefined;

export function acceptedVesselSurfaceMotion(geometry:THREE.BufferGeometry){
  return states.get(geometry)?.vesselMotion;
}

/** Private display attributes. Registered mask, raw geometry and worker/cache
 * arrays remain immutable. Per-frame work visits the changed 8-cell buckets. */
export function applyAcceptedSurfaceMotion(geometry:THREE.BufferGeometry,field:AcceptedSurfaceMotion|null,
  mask:Uint8Array,moveGeometry:boolean,registered:boolean,vesselRegion?:number,gpu=false):number{
  let state=states.get(geometry);
  if(!field?.rowCount)field=null;
  if((!state&&!field)||state?.field===field)return 0;
  if(!state){
    const base=attr(geometry,'position');if(!base)return 0;
    if(!geometry.boundingBox)geometry.computeBoundingBox();
    if(!field!.bounds.intersectsBox(geometry.boundingBox!))return 0;
    if(!geometry.boundingSphere)geometry.computeBoundingSphere();
    const buckets=new Map<number,number[]>(),shape=field!.shape;
    for(let i=0;i<base.count;i++){
      const key=bucket(base.getX(i),base.getY(i),base.getZ(i),shape),list=buckets.get(key)??[];
      list.push(i);buckets.set(key,list);
    }
    state={base,normal:attr(geometry,'normal'),bounds:geometry.boundingBox!.clone(),sphere:geometry.boundingSphere!.clone(),buckets,changed:[],field:null};states.set(geometry,state);
  }
  const {base,normal}=state;
  // An unposed registered surface needs only the UNKNOWN flag. In an
  // identity raster it depends exclusively on the active cells and mask.
  // Residual changes alone never dirty any of these static attributes.
  const support=!moveGeometry&&registered&&vesselRegion===undefined&&field?.identityRaster?field.layoutToken:undefined;
  if(support&&state.support?.layout===support&&state.support.mask===mask){
    state.field=field;
    return 0;
  }
  state.support=support?{layout:support,mask}:undefined;
  // A12: the direct native path in the vertex stage. Restore what an earlier CPU pose wrote, then bind slots.
  if(gpu&&moveGeometry&&vesselRegion===undefined&&(!field||(field.nativeRest&&field.identityRaster))){
    if(state.changed.length&&state.positions){
      let lo=base.count,hi=-1;
      for(const i of state.changed){
        lo=Math.min(lo,i);hi=Math.max(hi,i);
        state.positions.setXYZ(i,base.getX(i),base.getY(i),base.getZ(i));
        if(normal)state.normals?.setXYZ(i,normal.getX(i),normal.getY(i),normal.getZ(i));
        state.offset?.setXYZ(i,0,0,0);state.unknown?.setX(i,0);
      }
      for(const attribute of [state.positions,state.normals,state.offset,state.unknown])if(attribute){
        const size=attribute.itemSize;
        attribute.clearUpdateRanges();attribute.addUpdateRange(lo*size,(hi-lo+1)*size);attribute.needsUpdate=true;
      }
    }
    state.changed.length=0;state.field=field;state.vesselMotion=undefined;
    gpuAcceptedMotion(geometry,state,field,registered?mask:undefined);
    return 0;
  }
  // Reuse the geometry's change list. Track the union while restoring
  // and posing so an empty next field still uploads all restored rows.
  let first=base.count,last=-1;
  for(const i of state.changed){
    first=Math.min(first,i);last=Math.max(last,i);
    state.positions?.setXYZ(i,base.getX(i),base.getY(i),base.getZ(i));
    if(normal)state.normals?.setXYZ(i,normal.getX(i),normal.getY(i),normal.getZ(i));
    state.offset?.setXYZ(i,0,0,0);state.unknown?.setX(i,0);
  }
  let changed=0;state.field=field;
  state.vesselMotion=undefined;
  if(field&&(!field.nativeRest||moveGeometry||registered)){
    const n=new THREE.Vector3(),matrix=new THREE.Matrix3(),offset=new THREE.Vector3();
    let movedVertices=0,maxSubvoxelVertexOffsetMm=0;
    const direct=field.identityRaster&&vesselRegion===undefined;
    const unknownOnly=direct&&field.nativeRest&&!moveGeometry;
    if(unknownOnly&&state.known?.mask!==mask)state.known={mask,rows:new Uint8Array(base.count)};
    const known=unknownOnly?state.known?.rows:undefined;
    const p:Point3=[0,0,0],scratch={shift:[0,0,0] as Point3,gradient:new Float64Array(9),sourceShift:zero,ambiguous:false};
    for(const key of field.buckets){
      const vertices:number[]|undefined=state.buckets.get(key);
      if(!vertices)continue;
      const corners=direct&&moveGeometry?field.restCorners(geometry,key,vertices,base):undefined;
      for(let row=0;row<vertices.length;row++){
        const i=vertices[row];
        if(known?.[i]===1)continue;
        p[0]=base.getX(i);p[1]=base.getY(i);p[2]=base.getZ(i);
        if(known&&!known[i]){
          known[i]=field.knownAtRest(p[0],p[1],p[2],mask)?1:2;
          if(known[i]===1)continue;
        }
        if(direct)scratch.ambiguous=field.sampleRest(p,mask,scratch.shift,scratch.gradient,field.nativeRest&&!moveGeometry,corners,row*8);
        const {shift,gradient:g,sourceShift,ambiguous}=direct?scratch:field.sample(p,mask,registered,vesselRegion);
        // No raster shift is possible in the native rest path. Avoid callbacks on
        // each vertex, including the many registered vertices that are stationary.
        const deform=moveGeometry&&(field.nativeRest
          ?!!(shift[0]||shift[1]||shift[2]||g[0]||g[1]||g[2]||g[3]||g[4]||g[5]||g[6]||g[7]||g[8])
          :shift.some(Boolean)||g.some(Boolean));
        if(!deform&&!(registered&&(ambiguous||(!field.nativeRest&&sourceShift.some(Boolean)))))continue;
        if(deform){
          if(!state.positions){state.positions=base.clone();geometry.setAttribute('position',state.positions);}
          state.positions.setXYZ(i,p[0]+shift[0],p[1]+shift[1],p[2]+shift[2]);
          if(field.reportVesselMotion&&vesselRegion!==undefined&&shift.some(Boolean)){
            const length=offset.set(state.positions.getX(i)-p[0],state.positions.getY(i)-p[1],state.positions.getZ(i)-p[2])
              .applyMatrix3(field.voxelToWorldLinear).length();
            if(length>0){movedVertices++;maxSubvoxelVertexOffsetMm=Math.max(maxSubvoxelVertexOffsetMm,length);}
          }
          if(normal){
            if(!state.normals){state.normals=normal.clone();geometry.setAttribute('normal',state.normals);}
            // Cofactors transform the cross product of tangents, including
            // near-singular gradients, without inverting the deformation.
            const a=1+g[0],b=g[1],c=g[2],d=g[3],e=1+g[4],f=g[5],h=g[6],j=g[7],k=1+g[8];
            matrix.set(e*k-f*j,f*h-d*k,d*j-e*h, c*j-b*k,a*k-c*h,b*h-a*j, b*f-c*e,c*d-a*f,a*e-b*d);
            n.fromBufferAttribute(normal,i).applyMatrix3(matrix);
            if(n.lengthSq()>1e-14){n.normalize();state.normals.setXYZ(i,n.x,n.y,n.z);}
          }
        }
        if(registered){
          if(!state.offset){
            state.offset=new THREE.BufferAttribute(new Float32Array(base.count*3),3);
            state.unknown=new THREE.BufferAttribute(new Float32Array(base.count),1);
            geometry.setAttribute('corticalRestOffset',state.offset);geometry.setAttribute('corticalUnknown',state.unknown);
          }
          state.offset.setXYZ(i,-sourceShift[0]-(deform?shift[0]:0),-sourceShift[1]-(deform?shift[1]:0),-sourceShift[2]-(deform?shift[2]:0));
          state.unknown!.setX(i,Number(ambiguous));
        }
        first=Math.min(first,i);last=Math.max(last,i);
        state.changed[changed++]=i;
      }
    }
    if(movedVertices)state.vesselMotion={movedVertices,maxSubvoxelVertexOffsetMm};
  }
  state.changed.length=changed;
  const result=changed;
  if(last>=0){
    for(const attribute of [state.positions,state.normals,state.offset,state.unknown])if(attribute){
      const size=attribute.itemSize;
      // Coalesce pending edits if another accepted boundary precedes GPU submission.
      let start=first*size,end=(last+1)*size;
      for(const range of attribute.updateRanges){start=Math.min(start,range.start);end=Math.max(end,range.start+range.count);}
      attribute.clearUpdateRanges();attribute.addUpdateRange(start,end-start);attribute.needsUpdate=true;
    }
    if(state.positions){
      geometry.boundingBox!.copy(state.bounds);geometry.boundingSphere!.copy(state.sphere);
      const p=new THREE.Vector3();
      for(const i of state.changed){
        p.fromBufferAttribute(state.positions,i);
        geometry.boundingBox!.expandByPoint(p);geometry.boundingSphere!.expandByPoint(p);
      }
    }
  }
  return result;
}
