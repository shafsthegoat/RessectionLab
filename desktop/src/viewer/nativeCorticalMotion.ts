import {useReference} from './referencePaths.ts';
import {Matrix3,Vector3} from 'three';
import type {VertexAdjacency} from './incrementalVertexUpdate.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import type {MaterialWallPose} from './materialBoundaryDisplay.ts';

// Topology is static until the worker supplies a new set of clipped faces.
const neighbourhoods=new WeakMap<Uint32Array,Map<number,number>>();
function neighbours(hidden:Uint32Array,triangles:Uint32Array,{offsets,faces}:VertexAdjacency){
  const prior=neighbourhoods.get(hidden);
  if(prior)return prior;
  const rings=new Map<number,number>();
  let next:number[]=[];
  const visit=(f:number,ring:number)=>{
    for(let k=3*f;k<3*f+3;k++){
      const v=triangles[k];
      if(!rings.has(v)){rings.set(v,ring);next.push(v);}
    }
  };
  for(const f of hidden)visit(f,0);
  for(let ring=1;ring<=12;ring++){
    const current=next;
    next=[];
    for(const v of current)for(let j=offsets[v];j<offsets[v+1];j++)visit(faces[j],ring);
  }
  neighbourhoods.set(hidden,rings);
  return rings;
}

type Wall=Pick<MaterialBandResult,'positions'|'wall'>;
type Stencil={value:Vector3;weights:number[];total:number};
// Reference path: re-evaluate every stencil on every unit, as before A12.
const fullStencilUpdate=useReference('native-cortical-full-update');
// Sample each corner once per protect call. A tile can survive replacement
// of the motion field, so use a pass id shared across fields.
let nextPass=0;
class Corner extends Vector3 {
  pass=0;
  delta=new Vector3();
}
type Sliver={a:Corner;b:Corner;c:Corner;t:number;limit:number;normal?:Vector3};
const constraints=new WeakMap<Float32Array,Sliver[]>();
/** A nearly collinear triangle can reverse under an arbitrarily small
 * curvature. Record the short altitude and its foot on the long edge. */
function slivers({positions:p,wall}:Wall){
  const prior=constraints.get(p);
  if(prior)return prior;
  const list:Sliver[]=[],points=[new Vector3(),new Vector3(),new Vector3()];
  // Adjacent slivers often use the same corner. Intern by vertex within
  // this immutable tile so protect() samples its displacement just once.
  const corners=new Map<number,Corner>();
  const corner=(index:number,point:Vector3)=>{
    let value=corners.get(index);
    if(!value){value=new Corner().copy(point);corners.set(index,value);}
    return value;
  };
  const e=new Vector3(),f=new Vector3();
  for(let i=0;i<wall.length;i+=3){
    for(let k=0;k<3;k++)points[k].fromArray(p,3*wall[i+k]);
    let longest=0,start=0;
    for(let k=0;k<3;k++){
      const l=points[k].distanceToSquared(points[(k+1)%3]);
      if(l>longest){longest=l;start=k;}
    }
    if(!longest)continue;
    const a=points[start],b=points[(start+1)%3],c=points[(start+2)%3];
    e.subVectors(b,a);f.subVectors(c,a);
    const t=e.dot(f)/longest,h=f.addScaledVector(e,-t).length();
    // At a voxel boundary even a 1:8 weld can turn over. Keep the
    // tighter bend bound for slivers. For wider faces test orientation
    // before changing any displacement.
    if(h*h<=longest/64)list.push({a:corner(wall[i+start],a),b:corner(wall[i+(start+1)%3],b),
      c:corner(wall[i+(start+2)%3],c),t,limit:h*.45,normal:h*h<.0025*longest?undefined:e.clone().cross(f)});
  }
  constraints.set(p,list);
  return list;
}

type Patch=MaterialBandResult['patch'];
const interiors=new WeakMap<Patch,{vertices:number[];positions:Float32Array}>();
/** The patch perimeter joins unsplit source faces by linear interpolation.
 * Only its interior may follow the curved extension independently. */
function patchInterior(patch:Patch,rest:Float32Array,triangles:Uint32Array){
  const prior=interiors.get(patch);
  if(prior)return prior;
  const {face,bary,triangles:T,wallVertex}=patch;
  const edges=new Set<number>(),size=face.length;
  for(let i=0;i<T.length;i++){
    const a=T[i],b=T[i%3===2?i-2:i+1],key=Math.min(a,b)*size+Math.max(a,b);
    if(!edges.delete(key))edges.add(key);
  }
  const outer=new Set<number>();
  for(const key of edges){outer.add(Math.floor(key/size));outer.add(key%size);}
  const vertices:number[]=[],positions:number[]=[];
  for(let i=0;i<size;i++){
    if(outer.has(i)||(wallVertex?.[i]??-1)>=0)continue;
    vertices.push(i);
    for(let a=0;a<3;a++){
      let x=0;
      for(let k=0;k<3;k++)x+=bary[3*i+k]*rest[3*triangles[3*face[i]+k]+a];
      positions.push(x);
    }
  }
  const result={vertices,positions:Float32Array.from(positions)};
  interiors.set(patch,result);
  return result;
}

/** A single continuous extension of the native cell-centre field into the
 * opening. A missing row in retained tissue is zero. Removed cells and other
 * layers cannot anchor a cut to rest. Cache the extension at integer centres
 * so all tiles and the weld interpolate exactly the same eight vectors. */
export class NativeCorticalMotion {
  private readonly cache=new Map<number,Vector3>();
  // The tent-filtered corners depend on this FIELD only. Many fine
  // lattice vertices share their enclosing voxel and its eight lookups.
  private readonly cubes=new Map<number,Vector3[]>();
  cube(x:number,y:number,z:number){
    const key=((x+1)*(this.shape[1]+2)+y+1)*(this.shape[2]+2)+z+1;
    let values=this.cubes.get(key);
    if(!values){
      values=[];
      for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++)values.push(this.centre(x+a,y+b,z+c));
      this.cubes.set(key,values);
    }
    return values;
  }
  private readonly inverse:Matrix3;
  private readonly shape:readonly number[];
  private retained:(cell:number)=>boolean;
  private readonly stencilAt=new Map<number,Stencil>();
  private rows:Record<string,readonly number[]>;
  constructor(shape:readonly number[],affine:readonly (readonly number[])[],rows:Record<string,readonly number[]>,
    retained:(cell:number)=>boolean){
    this.shape=shape;this.rows=rows;this.retained=retained;
    const [a,b,c]=affine;
    this.inverse=new Matrix3().set(a[0],a[1],a[2],b[0],b[1],b[2],c[0],c[1],c[2]).invert();
  }
  // Membership and integer tent weights depend only on retained topology.
  // Refresh the live vectors in place so cubes and binding lists stay valid.
  private readonly stencils:Stencil[]=[];
  // The stencils that weigh each cell, so a unit that changes few rows re-evaluates only theirs (A12).
  private readonly readers=new Map<number,Stencil[]>();
  private readonly dirty=new Set<Stencil>();
  update(rows:Record<string,readonly number[]>){
    this.pass=++nextPass;
    const prior=this.rows;
    this.rows=rows;
    // A row whose value is unchanged keeps its array (`episodeViewFields`), so identity finds the changed rows.
    // Past a quarter of the stencils, the full pass is cheaper.
    if(!fullStencilUpdate&&prior!==rows){
      const dirty=this.dirty,limit=this.stencils.length>>2;
      dirty.clear();
      const mark=(cell:number)=>{
        const list=this.readers.get(cell);
        if(list)for(const stencil of list)dirty.add(stencil);
        return dirty.size<=limit;
      };
      let fits=true;
      for(const key in rows)if(rows[key]!==prior[key]&&!(fits=mark(+key)))break;
      if(fits)for(const key in prior)if(!(key in rows)&&!(fits=mark(+key)))break;
      if(fits){
        for(const stencil of dirty)this.evaluate(stencil);
        dirty.clear();
        return this;
      }
      dirty.clear();
    }
    for(const stencil of this.stencils)this.evaluate(stencil);
    return this;
  }
  private evaluate({value,weights,total}:Stencil){
    const rows=this.rows;
    value.set(0,0,0);
    for(let i=0;i<weights.length;i+=2){
      const d=rows[weights[i]];
      if(d){
        const w=weights[i+1];
        value.x+=w*d[0];value.y+=w*d[1];value.z+=w*d[2];
      }
    }
    if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
  }
  private centre(x:number,y:number,z:number){
    const [,ny,nz]=this.shape,key=((x+1)*(ny+2)+y+1)*(nz+2)+z+1;
    const held=this.cache.get(key);
    if(held)return held;
    const stencil:Stencil={value:new Vector3(),weights:[],total:0};
    this.weigh(stencil,x,y,z);
    this.stencils.push(stencil);
    this.stencilAt.set(key,stencil);
    this.cache.set(key,stencil.value);
    return stencil.value;
  }
  /** Normalized tent filter. Use the same support on both sides of
   * the last retained centre, including the quarter-cell gap samples. */
  private weigh(stencil:Stencil,x:number,y:number,z:number){
    for(let i=0;i<stencil.weights.length;i+=2){
      const list=this.readers.get(stencil.weights[i]);
      const at=list?list.indexOf(stencil):-1;
      if(at>=0){list![at]=list![list!.length-1];list!.pop();}
    }
    const [nx,ny,nz]=this.shape,{value}=stencil,weights:number[]=[];
    value.set(0,0,0);
    let total=0;
    for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++){
      if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)continue;
      const cell=(i*ny+j)*nz+k;
      if(!this.retained(cell))continue;
      const w=(i===x?2:1)*(j===y?2:1)*(k===z?2:1);
      total+=w;weights.push(cell,w);
      const d=this.rows[cell];
      if(d){value.x+=w*d[0];value.y+=w*d[1];value.z+=w*d[2];}
    }
    if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
    stencil.weights=weights;stencil.total=total;
    for(let i=0;i<weights.length;i+=2){
      let list=this.readers.get(weights[i]);
      if(!list)this.readers.set(weights[i],list=[]);
      list.push(stencil);
    }
  }
  /** A cut changed the retained cells: rebuild only the stencils within one cell of a changed cell (A12). Every other
   * stencil has the same support and weights; values follow the next `update`. */
  retain(retained:(cell:number)=>boolean,changed:Iterable<number>){
    this.retained=retained;
    const [,ny,nz]=this.shape,seen=new Set<number>();
    for(const cell of changed){
      const x=Math.floor(cell/(ny*nz)),y=Math.floor(cell/nz)%ny,z=cell%nz;
      for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++){
        const key=((i+1)*(ny+2)+j+1)*(nz+2)+k+1;
        if(seen.has(key))continue;
        seen.add(key);
        const stencil=this.stencilAt.get(key);
        if(stencil)this.weigh(stencil,i,j,k);
      }
    }
    return this;
  }
  sample(x:number,y:number,z:number,offset:Vector3,J?:Matrix3){
    const i=Math.floor(x),j=Math.floor(y),k=Math.floor(z);
    const u=x-i,v=y-j,w=z-k;
    offset.set(0,0,0);
    const m=J?.identity().elements,corners=this.cube(i,j,k);
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      const d=corners[a*4+b*2+c],p=a?u:1-u,q=b?v:1-v,r=c?w:1-w;
      offset.addScaledVector(d,p*q*r);
      if(!m)continue;
      const dx=(a?1:-1)*q*r,dy=p*(b?1:-1)*r,dz=p*q*(c?1:-1);
      m[0]+=dx*d.x;m[1]+=dx*d.y;m[2]+=dx*d.z;
      m[3]+=dy*d.x;m[4]+=dy*d.y;m[5]+=dy*d.z;
      m[6]+=dz*d.x;m[7]+=dz*d.y;m[8]+=dz*d.z;
    }
  }
  private pass=0;
  private readonly adjusted=new Map<number,{p:Vector3;d:Vector3;pass:number}[]>();
  private topology:Float32Array[]=[];
  private edges:Sliver[]=[];
  private retry:Sliver[]=[];
  private foot=new Vector3();
  private bend=new Vector3();
  private edge=new Vector3();
  private side=new Vector3();
  correction(x:number,y:number,z:number){
    if(!this.adjusted.size)return;
    const entries=this.adjusted.get(Math.trunc(x*65536));
    if(entries)for(let i=0;i<entries.length;i++){
      const row=entries[i];
      if(row.pass===this.pass&&row.p.x===x&&row.p.y===y&&row.p.z===z)return row.d;
    }
  }
  /** Every correction of the current pass (one per rest position), for publishing only what protection changed. */
  eachCorrection(visit:(x:number,y:number,z:number,d:Vector3)=>void){
    if(!this.adjusted.size)return;
    for(const entries of this.adjusted.values())for(const row of entries)
      if(row.pass===this.pass)visit(row.p.x,row.p.y,row.p.z,row.d);
  }
  private read(p:Corner){
    const known=this.correction(p.x,p.y,p.z);
    if(known)return known;
    if(p.pass!==this.pass){
      this.sample(p.x,p.y,p.z,p.delta);
      p.pass=this.pass;
    }
    return p.delta;
  }
  private adjust(p:Corner){
    const key=Math.trunc(p.x*65536);
    let entries=this.adjusted.get(key);
    if(!entries)this.adjusted.set(key,entries=[]);
    for(const row of entries)if(row.p.x===p.x&&row.p.y===p.y&&row.p.z===p.z){
      row.pass=this.pass;
      return row.d;
    }
    const d=new Vector3();
    entries.push({p,d,pass:this.pass});
    return d;
  }
  /** Limit transverse motion relative to the long edge only on slivers.
   * Key by rest position, so copies on different tiles cannot separate. */
  protect(parts:Wall[]){
    this.pass=++nextPass;
    if(this.topology.length!==parts.length||parts.some((p,i)=>p.positions!==this.topology[i])){
      this.topology=parts.map(p=>p.positions);
      this.edges=parts.flatMap(slivers);
      // Rows of an earlier pass are never read (`correction` matches the pass), so a new tile keeps the index (A12);
      // it is emptied only when stale rows outnumber the live slivers.
      if(this.adjusted.size>4*this.edges.length+1024)this.adjusted.clear();
      this.retry=[];
    }
    const {foot,bend,edge,side,retry}=this;
    let edges=this.edges;
    for(let pass=0;pass<12;pass++){
      let count=0;
      for(let i=0;i<edges.length;i++){
        const {a,b,c,t,limit,normal}=edges[i];
        foot.copy(this.read(a)).lerp(this.read(b),t);
        bend.subVectors(this.read(c),foot);
        if(bend.lengthSq()<=limit*limit)continue;
        if(normal){
          edge.subVectors(b,a).add(this.read(b)).sub(this.read(a));
          side.subVectors(c,a).add(this.read(c)).sub(this.read(a));
          if(edge.cross(side).dot(normal)>0)continue;
        }
        this.adjust(c).copy(foot).add(bend.setLength(limit*.95));
        count++;
      }
      if(!count)break;
      if(pass===0){
        let n=0;
        for(const item of edges){
          const {a,b,c}=item;
          if(this.correction(a.x,a.y,a.z)||this.correction(b.x,b.y,b.z)||this.correction(c.x,c.y,c.z))retry[n++]=item;
        }
        retry.length=n;
        edges=retry;
      }
    }
  }
  private source?:{rest:Float32Array;triangles:Uint32Array};
  patch(patch:Patch,out:Float32Array){
    if(!this.source)return;
    const {vertices,positions:p}=patchInterior(patch,this.source.rest,this.source.triangles);
    const d=new Vector3();
    vertices.forEach((v,i)=>{
      this.sample(p[3*i],p[3*i+1],p[3*i+2],d);
      for(let a=0;a<3;a++)out[3*v+a]=p[3*i+a]+d.getComponent(a);
    });
  }
  private sheetBinding?:{hidden:Uint32Array;packet:Uint32Array;indices:Uint32Array;source:Int32Array;weight:Float64Array};
  /** Replace the packet in and around the opening, including vertices
   * with no packet row. Taper back to the original surface over six rings. */
  sheet(rest:Float32Array,triangles:Uint32Array,adjacency:VertexAdjacency,hidden:Uint32Array,
    packet?:{indices:Uint32Array;positions:Float32Array}|null){
    this.source={rest,triangles};
    let binding=this.sheetBinding;
    const ids=packet?.indices;
    // A packet may reuse its typed buffer. Compare to our private copy
    // before reusing the weld neighbourhood and its packet addresses.
    if(!binding||binding.hidden!==hidden||binding.packet.length!==(ids?.length??0)||
      ids?.some((v,i)=>v!==binding!.packet[i])){
      const rings=neighbours(hidden,triangles,adjacency),rows=new Map<number,number>();
      ids?.forEach((id,i)=>rows.set(id,i));
      for(const id of rings.keys())if(!rows.has(id))rows.set(id,-1);
      const indices=Uint32Array.from(rows.keys()).sort(),source=new Int32Array(indices.length),weight=new Float64Array(indices.length);
      indices.forEach((id,i)=>{
        source[i]=rows.get(id)!;
        const ring=rings.get(id);
        if(ring===undefined){weight[i]=-1;return;}
        const t=Math.max(0,(ring-6)/7);
        weight[i]=t*t*(3-2*t);
      });
      binding=this.sheetBinding={hidden,packet:ids?.slice()??new Uint32Array(),indices,source,weight};
    }
    const {indices,source,weight}=binding,positions=new Float32Array(3*indices.length);
    const offset=new Vector3();
    indices.forEach((id,i)=>{
      const w=weight[i],j=source[i];
      if(w<0){
        for(let a=0;a<3;a++)positions[3*i+a]=packet!.positions[3*j+a];
        return;
      }
      const at=3*id;
      this.sample(rest[at],rest[at+1],rest[at+2],offset);
      for(let a=0;a<3;a++){
        const target=j<0?rest[at+a]:packet!.positions[3*j+a];
        positions[3*i+a]=(rest[at+a]+offset.getComponent(a))*(1-w)+target*w;
      }
    });
    return {indices,positions};
  }
  /** The wet floor uses immutable owner normals. Sample only its positions,
   * with the same guarded offset and float32 rounding as the full mirror. */
  offsets(p:Float32Array,motion:Float32Array){
    const d=new Vector3();
    for(let i=0,j=0;i<p.length;i+=3,j+=4){
      this.sample(p[i],p[i+1],p[i+2],d);
      const moved=this.correction(p[i],p[i+1],p[i+2])??d;
      motion[j]=moved.x;motion[j+1]=moved.y;motion[j+2]=moved.z;motion[j+3]=1;
    }
  }
  pose({positions:p,normals}:Pick<MaterialBandResult,'positions'|'normals'>,into?:MaterialWallPose):MaterialWallPose{
    const current=into?.current??new Float32Array(p.length),posedNormal=into?.posedNormal??normals.slice(),
      motion=into?.motion??new Float32Array(p.length/3*4);
    const d=new Vector3(),J=new Matrix3(),n=new Vector3();
    for(let i=0,j=0;i<p.length;i+=3,j+=4){
      this.sample(p[i],p[i+1],p[i+2],d,J);
      const moved=this.correction(p[i],p[i+1],p[i+2])??d;
      motion[j]=moved.x;motion[j+1]=moved.y;motion[j+2]=moved.z;
      motion[j+3]=1;
      // Same rounding as the position + offset in the vertex shader.
      for(let a=0;a<3;a++)current[i+a]=p[i+a]+motion[j+a];
      if(J.determinant()>1e-8){
        n.set(normals[i],normals[i+1],normals[i+2]).applyMatrix3(J.invert().transpose()).normalize();
        posedNormal[i]=n.x;posedNormal[i+1]=n.y;posedNormal[i+2]=n.z;
      }else if(into){
        posedNormal[i]=normals[i];posedNormal[i+1]=normals[i+1];posedNormal[i+2]=normals[i+2];
      }
    }
    return {motion,posedNormal,current,bound:p.length/3,boundNodes:0};
  }
}
