import {useReference} from './referencePaths.ts';
import {vectorRows,type VectorRows} from './nativeFieldRows.ts';
import {Matrix3,Vector3} from 'three';
import type {VertexAdjacency} from './incrementalVertexUpdate.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import type {MaterialWallPose} from './materialBoundaryDisplay.ts';

// Topology is static until the worker supplies a new set of clipped faces.
function neighbours(hidden:Uint32Array,triangles:Uint32Array,{offsets,faces}:VertexAdjacency){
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
  const ids=Uint32Array.from(rings.keys()).sort();
  const weights=Float64Array.from(ids,id=>{
    const t=Math.max(0,(rings.get(id)!-6)/7);
    return t*t*(3-2*t);
  });
  return {ids,weights};
}

type Rings=ReturnType<typeof neighbours>;
/** Union of the weld and the packet, in vertex order. Episode packets
 * already arrive sorted. A stable ordering of other packets preserves
 * the original last-row-wins rule for repeated vertices. */
function sheetRows(rings:Rings,packet:Uint32Array){
  let order:Uint32Array|undefined;
  for(let i=1;i<packet.length;i++)if(packet[i]<packet[i-1]){
    order=Uint32Array.from({length:packet.length},(_,i)=>i).sort((a,b)=>packet[a]-packet[b]);
    break;
  }
  const capacity=rings.ids.length+packet.length;
  const indices=new Uint32Array(capacity),source=new Int32Array(capacity),weight=new Float64Array(capacity);
  let i=0,j=0,n=0;
  while(i<rings.ids.length||j<packet.length){
    const ringId=i<rings.ids.length?rings.ids[i]:Infinity;
    const packetId=j<packet.length?packet[order?order[j]:j]:Infinity;
    const id=Math.min(ringId,packetId);
    indices[n]=id;
    weight[n]=id===ringId?rings.weights[i++]:-1;
    source[n]=-1;
    while(j<packet.length&&packet[order?order[j]:j]===id){
      source[n]=order?order[j]:j;
      j++;
    }
    n++;
  }
  return {indices:indices.subarray(0,n),source:source.subarray(0,n),weight:weight.subarray(0,n)};
}

function sameIds(a:Uint32Array,b?:Uint32Array){
  if(!b)return !a.length;
  if(a.length!==b.length)return false;
  for(let i=0;i<a.length;i++)if(a[i]!==b[i])return false;
  return true;
}

// The guard and the pial sheet need only the offset. Adjacent z corners
// share the first two factors. Keep sampleIn's order of products and sums.
function sampleOffset(corners:Vector3[],u:number,v:number,w:number,out:Vector3){
  let x=0,y=0,z=0;
  for(let i=0;i<8;i+=2){
    const pq=(i&4?u:1-u)*(i&2?v:1-v),lo=pq*(1-w),hi=pq*w;
    const l=corners[i],h=corners[i+1];
    x+=l.x*lo;y+=l.y*lo;z+=l.z*lo;
    x+=h.x*hi;y+=h.y*hi;z+=h.z*hi;
  }
  out.set(x,y,z);
}

// Each entry holds a cell id, weight and offset into the current packed
// values. A negative offset distinguishes an unchecked cell from an absent one.
const unbound=-2,absent=-1;
type Stencil={value:Vector3;weights:number[];total:number};
type Wall=Pick<MaterialBandResult,'positions'|'wall'>;
// Sample each corner once per protect call. A tile can survive replacement
// of the motion field, so use a pass id shared across fields.
let nextPass=0;
class Corner extends Vector3 {
  pass=0;
  delta=new Vector3();
  cube?:Vector3[];
  clampDelta?:Vector3;
  pins=0;
  slot=-1;
  next?:Corner;
  // Only the independent tile path needs this array. Its corners are immutable.
  // Pooled corners read their current coordinates directly after every rebind.
  private xyz?:Float64Array;
  get at(){return this.xyz??=Float64Array.of(this.x,this.y,this.z);}
}
type Sliver={a:Corner;b:Corner;c:Corner;t:number;limit:number;normal?:Vector3};
const constraints=new WeakMap<Float32Array,Sliver[]>();

/** One rest point for every exact XYZ, including across block seams.
 * Cube entries are the stable tent vectors refreshed by update/retain.
 * Only the addresses are cached. Each pass samples fresh displacements
 * and applies the same ordered clamps as the independent tile path. */
class GuardBlocks {
  private points=new Map<number,Corner>();
  private blocks=new Map<Float32Array,{list:Sliver[];stamp:number;ids?:Int32Array;terms?:Float64Array}>();
  private spare:Corner[]=[];
  private stamp=0;
  // The same points and edges in columns, so a sweep over tens of thousands of them reads memory in order.
  // A point keeps its slot while it is pinned. Three slots per edge; t, limit and the normal (NaN without one).
  readonly corners:(Corner|undefined)[]=[];
  private vacant:number[]=[];
  rest=new Float64Array(0);
  drawn=new Float64Array(0);
  clamped=new Uint8Array(0);
  ids=new Int32Array(0);
  terms=new Float64Array(0);
  retry=new Int32Array(0);
  count=0;
  private readonly columns:boolean;
  constructor(columns=false){this.columns=columns;}
  private place(c:Corner){
    const s=c.slot=this.vacant.pop()??this.corners.length;
    this.corners[s]=c;
    if(3*s>=this.rest.length){const rest=new Float64Array(Math.max(3072,6*s));rest.set(this.rest);this.rest=rest;}
    this.rest[3*s]=c.x;this.rest[3*s+1]=c.y;this.rest[3*s+2]=c.z;
  }
  private gather(parts:Wall[],edges:number){
    this.count=edges;
    if(this.terms.length<5*edges){
      this.ids=new Int32Array(6*edges);this.terms=new Float64Array(10*edges);this.retry=new Int32Array(2*edges);
    }
    if(this.drawn.length!==this.rest.length){this.drawn=new Float64Array(this.rest.length);this.clamped=new Uint8Array(this.rest.length/3);}
    let n=0;
    for(const part of parts){
      const block=this.blocks.get(part.positions)!,{list}=block;
      if(!block.ids){
        const ids=block.ids=new Int32Array(3*list.length),terms=block.terms=new Float64Array(5*list.length);
        list.forEach(({a,b,c,t,limit,normal},i)=>{
          ids[3*i]=a.slot;ids[3*i+1]=b.slot;ids[3*i+2]=c.slot;
          terms[5*i]=t;terms[5*i+1]=limit;
          terms[5*i+2]=normal?normal.x:NaN;terms[5*i+3]=normal?normal.y:NaN;terms[5*i+4]=normal?normal.z:NaN;
        });
      }
      this.ids.set(block.ids,3*n);this.terms.set(block.terms!,5*n);
      n+=list.length;
    }
  }
  /** Every pinned point's own displacement, before any clamp. */
  sample(){
    const {corners,rest,drawn}=this,d=new Vector3();
    this.clamped.fill(0);
    for(let s=0,i=0;s<corners.length;s++,i+=3){
      const cube=corners[s]?.cube;
      if(!cube)continue;
      const x=rest[i],y=rest[i+1],z=rest[i+2];
      sampleOffset(cube,x-Math.floor(x),y-Math.floor(y),z-Math.floor(z),d);
      drawn[i]=d.x;drawn[i+1]=d.y;drawn[i+2]=d.z;
    }
  }
  private key(p:Vector3){
    return Math.imul(Math.floor(p.x*65536),73856093)^Math.imul(Math.floor(p.y*65536),19349663)^
      Math.imul(Math.floor(p.z*65536),83492791);
  }
  pin(p:Vector3,field:NativeCorticalMotion){
    const key=this.key(p),head=this.points.get(key);
    for(let q=head;q;q=q.next)if(q.equals(p)){q.pins++;return q;}
    const c=(this.spare.pop()??new Corner()).copy(p);
    c.cube=field.cube(Math.floor(p.x),Math.floor(p.y),Math.floor(p.z));
    c.pins=1;c.next=head;c.pass=0;c.clampDelta=undefined;
    if(this.columns)this.place(c);
    this.points.set(key,c);
    return c;
  }
  private release(p:Corner){
    if(--p.pins)return;
    const key=this.key(p);
    let prev:Corner|undefined;
    for(let q=this.points.get(key);q;q=q.next){
      if(q===p){
        if(prev)prev.next=q.next;
        else if(q.next)this.points.set(key,q.next);
        else this.points.delete(key);
        q.next=undefined;q.clampDelta=undefined;q.cube=undefined;
        if(this.columns){this.corners[q.slot]=undefined;this.vacant.push(q.slot);}
        if(this.spare.length<4096)this.spare.push(q);
        return;
      }
      prev=q;
    }
  }
  bind(parts:Wall[],edges:Sliver[],field:NativeCorticalMotion){
    const stamp=++this.stamp;
    for(const part of parts){
      const block=this.blocks.get(part.positions);
      if(block)block.stamp=stamp;
    }
    for(const [p,block] of this.blocks){
      if(block.stamp===stamp)continue;
      for(const {a,b,c} of block.list){this.release(a);this.release(b);this.release(c);}
      this.blocks.delete(p);
    }
    let n=0;
    for(const part of parts){
      let block=this.blocks.get(part.positions);
      if(!block){
        block={list:slivers(part,this,field),stamp};
        this.blocks.set(part.positions,block);
      }
      for(const edge of block.list)edges[n++]=edge;
    }
    edges.length=n;
    if(this.columns)this.gather(parts,n);
  }
}
/** A nearly collinear triangle can reverse under an arbitrarily small
 * curvature. Record the short altitude and its foot on the long edge. */
function slivers({positions:p,wall}:Wall,blocks?:GuardBlocks,field?:NativeCorticalMotion){
  const prior=!blocks&&constraints.get(p);
  if(prior)return prior;
  const list:Sliver[]=[],points=[new Vector3(),new Vector3(),new Vector3()];
  // Adjacent slivers often use the same corner. Intern by vertex within
  // this immutable tile so protect() samples its displacement just once.
  const corners=new Map<number,Corner>();
  const corner=(index:number,point:Vector3)=>{
    if(blocks)return blocks.pin(point,field!);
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
  if(!blocks)constraints.set(p,list);
  return list;
}

type Patch=MaterialBandResult['patch'];
const interiors=new WeakMap<Patch,{vertices:number[];positions:Float32Array}>();
/** The patch perimeter joins unsplit source faces by linear interpolation.
 * Only its interior may follow the curved extension independently. */
export function patchInterior(patch:Patch,rest:Float32Array,triangles:Uint32Array){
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

/** Bucket of a rest position. All three coordinates count: a wall's vertices lie on the scan's planes, so thousands
 * share one. Thirty bits, which V8 keeps unboxed. */
const pointKey=(x:number,y:number,z:number)=>
  (Math.imul(x*65536,0x9E3779B1)^Math.imul(y*65536,0x85EBCA6B)^Math.imul(z*65536,0xC2B2AE35))>>>2;

/** The cells in one of two ascending lists only, or nothing when a list is absent or out of order. A unit's removed cells
 * are the whole opening's; a cut changes a handful of them. */
export function changedCells(a?:readonly number[],b?:readonly number[]){
  if(!a||!b)return;
  const changed:number[]=[];
  let i=0,j=0,last=-1;
  while(i<a.length||j<b.length){
    const x=i<a.length?a[i]:Infinity,y=j<b.length?b[j]:Infinity,least=Math.min(x,y);
    if(!(least>last))return;
    last=least;
    if(x!==y)changed.push(least);
    if(x===least)i++;
    if(y===least)j++;
  }
  return changed;
}

/** The 26 directions out of a cell, with integer weights: 6 across a face, 3 across an edge, 2 across a corner. */
const steps:[number,number,number,number][]=[];
for(let x=-1;x<=1;x++)for(let y=-1;y<=1;y++)for(let z=-1;z<=1;z++)
  if(x||y||z)steps.push([x,y,z,6/(Math.abs(x)+Math.abs(y)+Math.abs(z))]);

/** The native cell-centre field, continued into the opening. A retained centre
 * has the engine's own displacement (a missing row is zero). Removed cells and
 * other layers cannot anchor a cut to rest: their centres continue the retained
 * cells beside them. Cache the field at integer centres so all tiles and the
 * weld interpolate exactly the same eight vectors. */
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
  private packed?:VectorRows;
  private readonly readRow:[number,number,number]=[0,0,0];
  // The former field: every centre, retained or not, was the tent average of the retained cells around it.
  private readonly tent:boolean;
  constructor(shape:readonly number[],affine:readonly (readonly number[])[],rows:Record<string,readonly number[]>,
    retained:(cell:number)=>boolean,fullReductions=useReference('native-full-reductions'),tent=useReference('native-cortical-tent')){
    this.tent=tent;
    if(!fullReductions)this.pages=new Int32Array((shape[0]*shape[1]*shape[2]>>>8)+1);
    this.shape=shape;this.rows=rows;this.packed=vectorRows(rows);this.retained=retained;
    const [a,b,c]=affine;
    this.inverse=new Matrix3().set(a[0],a[1],a[2],b[0],b[1],b[2],c[0],c[1],c[2]).invert();
  }
  // Membership and integer tent weights depend only on retained topology.
  // Refresh the live vectors in place so cubes and binding lists stay valid.
  // Up to 27 tent centres read the same displacement. Index each
  // present row once. A prior address may survive a dropped key, a
  // permutation or Reset. Match the current key before reading it.
  // Page of 256 cells to its block of `pageRows` (0: never moved). A sparse array of pages is a hash table in V8.
  private readonly pages?:Int32Array;
  private indexed=false;
  private pageRows=new Int32Array(256);
  private pageCount=0;
  private readonly stencils:Stencil[]=[];
  update(rows:Record<string,readonly number[]>){
    this.pass=++nextPass;
    const prior=this.packed;
    this.rows=rows;this.packed=vectorRows(rows);
    if(this.visits&&!this.packed?.sameLayout(prior))this.visits=undefined;
    if(this.packed&&this.pages){
      const {keys,values}=this.packed,pages=this.pages,limit=this.shape[0]*this.shape[1]*this.shape[2];
      // The constructor does not populate the pages. After the first update a shared
      // column index proves every page address is still valid, even if all values moved.
      const reindex=!this.indexed||!this.packed.sameLayout(prior);
      if(reindex)for(let row=0;row<keys.length;row++){
        const id=keys[row];
        if(id<0||id>=limit)continue;
        let page=pages[id>>>8];
        if(!page){
          page=pages[id>>>8]=++this.pageCount;
          if(256*(page+1)>this.pageRows.length){const grown=new Int32Array(512*(page+1));grown.set(this.pageRows);this.pageRows=grown;}
        }
        this.pageRows[256*page+(id&255)]=row;
      }
      this.indexed=true;
      const rowOf=this.pageRows;
      for(const {value,weights,total} of this.stencils){
        let x=0,y=0,z=0;
        // A cut replaces the entire stencil, so its first offset is
        // enough to tell whether all rows need binding.
        if(reindex||weights[2]===unbound){
          for(let i=0;i<weights.length;i+=3){
            const id=weights[i],page=pages[id>>>8];
            const row=page?rowOf[256*page+(id&255)]:-1;
            weights[i+2]=row>=0&&keys[row]===id?3*row:absent;
          }
        }
        for(let i=0;i<weights.length;i+=3){
          const k=weights[i+2];
          if(k===absent)continue;
          const w=weights[i+1];
          x+=w*values[k];y+=w*values[k+1];z+=w*values[k+2];
        }
        value.set(x,y,z);
        if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
      }
      return this;
    }
    for(const {value,weights,total} of this.stencils){
      value.set(0,0,0);
      for(let i=0;i<weights.length;i+=3){
        const d=this.packed?this.packed.read(weights[i],this.readRow):rows[weights[i]];
        if(d){
          const w=weights[i+1];
          value.x+=w*d[0];value.y+=w*d[1];value.z+=w*d[2];
        }
      }
      if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
    }
    return this;
  }
  private visits?:{token:object;seen:Uint8Array};
  /** Cells the engine has moved by more than a hundredth of a millimetre.
   * The atlas can supply a token while its bound bins only grow. Skip
   * already visited rows until the token or the ordered cell ids change.
   * Always retest rows that have yet to cross the threshold. */
  eachMoved(visit:(cell:number)=>void,token?:object){
    const far=(x:number,y:number,z:number)=>x*x+y*y+z*z>1e-4;
    if(this.packed){
      const {keys,values:v}=this.packed;
      let seen:Uint8Array|undefined;
      if(token){
        if(this.visits?.token!==token)this.visits={token,seen:new Uint8Array(keys.length)};
        seen=this.visits.seen;
      }
      for(let i=0;i<keys.length;i++){
        if(seen?.[i]||!far(v[3*i],v[3*i+1],v[3*i+2]))continue;
        visit(keys[i]);
        if(seen)seen[i]=1;
      }
    }else for(const key in this.rows){const [x,y,z]=this.rows[key];if(far(x,y,z))visit(+key);}
  }
  /** Tent and trilinear weights are nonnegative and sum to one or zero; a
   * continued centre averages 2a-b, at most three times the envelope. Bound
   * even as-yet uncached centres by the absolute inverse linear map of the
   * incoming vectors. Explicit clamp displacements can exceed that bound. */
  motionBound(values:Float64Array,clamped:number){
    let x=0,y=0,z=0;
    for(let i=0;i<values.length;i+=3){
      x=Math.max(x,Math.abs(values[i]));
      y=Math.max(y,Math.abs(values[i+1]));
      z=Math.max(z,Math.abs(values[i+2]));
    }
    const m=this.inverse.elements,reach=this.tent?1:3;
    let extent=clamped;
    for(let j=0;j<3;j++)extent=Math.max(extent,reach*(x*Math.abs(m[j])+y*Math.abs(m[3+j])+z*Math.abs(m[6+j])));
    return extent+32*2**-23*(extent+Math.max(...this.shape)+1);
  }
  private centre(x:number,y:number,z:number){
    const [,ny,nz]=this.shape,key=((x+1)*(ny+2)+y+1)*(nz+2)+z+1;
    const held=this.cache.get(key);
    if(held)return held;
    const stencil={value:new Vector3(),weights:[] as number[],total:0};
    this.weigh(stencil,x,y,z);
    this.stencils.push(stencil);
    this.stencilAt.set(key,stencil);
    this.cache.set(key,stencil.value);
    return stencil.value;
  }
  /** A retained centre reads its own row: an average with its neighbours missed the engine by up to 1.3 mm at
   * the edges of a cut, and a thin strap pushed by a tool was drawn inside the tool. Another centre continues in a straight
   * line every pair of retained cells that leads to it (2a-b, nearer directions weighing more), and without a pair it
   * is the normalized tent average of the retained cells around it. */
  private weigh(stencil:Stencil,x:number,y:number,z:number){
    const [nx,ny,nz]=this.shape,{value}=stencil,weights:number[]=[];
    value.set(0,0,0);
    let total=0;
    const add=(cell:number,w:number)=>{
      weights.push(cell,w,unbound);
      const d=this.packed?this.packed.read(cell,this.readRow):this.rows[cell];
      if(d){value.x+=w*d[0];value.y+=w*d[1];value.z+=w*d[2];}
    };
    const kept=(i:number,j:number,k:number)=>{
      if(i<0||i>=nx||j<0||j>=ny||k<0||k>=nz)return -1;
      const cell=(i*ny+j)*nz+k;
      return this.retained(cell)?cell:-1;
    };
    if(!this.tent){
      const own=kept(x,y,z);
      if(own>=0){add(own,1);total=1;}
      else for(const [i,j,k,w] of steps){
        const a=kept(x+i,y+j,z+k),b=a<0?-1:kept(x+2*i,y+2*j,z+2*k);
        if(b>=0){add(a,2*w);add(b,-w);total+=w;}
      }
    }
    if(!total)for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++){
      const cell=kept(i,j,k);
      if(cell<0)continue;
      const w=(i===x?2:1)*(j===y?2:1)*(k===z?2:1);
      total+=w;add(cell,w);
    }
    if(total)value.multiplyScalar(1/total).applyMatrix3(this.inverse);
    // Long sessions retain many one-cell stencils. Trim the spare
    // capacity left by push before keeping the weights with the field.
    stencil.weights=weights.slice();stencil.total=total;
  }
  /** A cut changed the retained cells: rebuild only the stencils within two cells of a changed cell, their support (A12). Every other
   * stencil has the same support and weights; values follow the next `update`. */
  retain(retained:(cell:number)=>boolean,changed:Iterable<number>){
    this.retained=retained;
    const [,ny,nz]=this.shape,seen=new Set<number>(),n=this.tent?1:2;
    for(const cell of changed){
      const x=Math.floor(cell/(ny*nz)),y=Math.floor(cell/nz)%ny,z=cell%nz;
      for(let i=x-n;i<=x+n;i++)for(let j=y-n;j<=y+n;j++)for(let k=z-n;k<=z+n;k++){
        const key=((i+1)*(ny+2)+j+1)*(nz+2)+k+1;
        if(seen.has(key))continue;
        seen.add(key);
        const stencil=this.stencilAt.get(key);
        if(stencil)this.weigh(stencil,i,j,k);
      }
    }
    return this;
  }
  private readonly point=new Float64Array(3);
  sample(x:number,y:number,z:number,offset:Vector3,J?:Matrix3){
    const point=this.point;
    point[0]=x;point[1]=y;point[2]=z;
    this.sampleIn(point,0,offset,J);
  }
  /** `sample` at the position a[at..at+2]. */
  private sampleIn(a:ArrayLike<number>,at:number,offset:Vector3,J?:Matrix3){
    const x=a[at],y=a[at+1],z=a[at+2];
    const i=Math.floor(x),j=Math.floor(y),k=Math.floor(z);
    const u=x-i,v=y-j,w=z-k;
    // Accumulate in locals and store once: the same sums as addScaledVector, without a boxed store per corner (A12).
    let ox=0,oy=0,oz=0;
    const m=J?.identity().elements,corners=this.cube(i,j,k);
    if(!m&&this.pages){
      sampleOffset(corners,u,v,w,offset);
      return;
    }
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++){
      const d=corners[a*4+b*2+c],p=a?u:1-u,q=b?v:1-v,r=c?w:1-w,s=p*q*r;
      ox+=d.x*s;oy+=d.y*s;oz+=d.z*s;
      if(!m)continue;
      const dx=(a?1:-1)*q*r,dy=p*(b?1:-1)*r,dz=p*q*(c?1:-1);
      m[0]+=dx*d.x;m[1]+=dx*d.y;m[2]+=dx*d.z;
      m[3]+=dy*d.x;m[4]+=dy*d.y;m[5]+=dy*d.z;
      m[6]+=dz*d.x;m[7]+=dz*d.y;m[8]+=dz*d.z;
    }
    offset.set(ox,oy,oz);
  }
  private pass=0;
  // One ordered active set. Earlier clamps may feed later edges. Keep the
  // last projection per corrected rest point for the vertex program.
  private readonly projections=new WeakMap<Vector3,Float64Array>();
  projection(d:Vector3){return this.projections.get(d);}
  private projectionRow(d:Vector3){
    let row=this.projections.get(d);
    if(!row)this.projections.set(d,row=new Float64Array(7));
    return row;
  }
  private readonly adjusted=new Map<number,{p:Vector3;d:Vector3;pass:number}[]>();
  private topology:Float32Array[]=[];
  private edges:Sliver[]=[];
  private retry:Sliver[]=[];
  correction(x:number,y:number,z:number){
    const point=this.point;
    point[0]=x;point[1]=y;point[2]=z;
    return this.correctionIn(point,0);
  }
  /** `correction` at the position a[at..at+2]. */
  private correctionIn(a:ArrayLike<number>,at:number){
    if(!this.adjusted.size)return;
    const x=a[at],y=a[at+1],z=a[at+2];
    const entries=this.adjusted.get(pointKey(x,y,z));
    if(entries)for(let i=0;i<entries.length;i++){
      const row=entries[i];
      if(row.pass===this.pass&&row.p.x===x&&row.p.y===y&&row.p.z===z)return row.d;
    }
  }
  /** Every correction of the current pass (one per rest position), for publishing only what protection changed. */
  /** `eachCorrection` passing the corrected point itself: three doubles per call to a closure
   * that is not inlined are boxed (R1). Same rows, same order. */
  eachCorrectionAt(visit:(p:Vector3,d:Vector3)=>void){
    if(!this.adjusted.size)return;
    for(const entries of this.adjusted.values())for(const row of entries)
      if(row.pass===this.pass)visit(row.p,row.d);
  }
  eachCorrection(visit:(x:number,y:number,z:number,d:Vector3)=>void){
    if(!this.adjusted.size)return;
    for(const entries of this.adjusted.values())for(const row of entries)
      if(row.pass===this.pass)visit(row.p.x,row.p.y,row.p.z,row.d);
  }
  private read(p:Corner){
    if(p.cube){
      if(p.pass!==this.pass){
        p.pass=this.pass;p.clampDelta=undefined;
        const x=p.x,y=p.y,z=p.z,corners=p.cube;
        const u=x-Math.floor(x),v=y-Math.floor(y),w=z-Math.floor(z);
        sampleOffset(corners,u,v,w,p.delta);
      }
      return p.clampDelta??p.delta;
    }
    const known=this.correctionIn(p.at,0);
    if(known)return known;
    if(p.pass!==this.pass){
      this.sampleIn(p.at,0,p.delta);
      p.pass=this.pass;
    }
    return p.delta;
  }
  private adjust(p:Corner){
    const key=pointKey(p.x,p.y,p.z);
    let entries=this.adjusted.get(key);
    if(!entries)this.adjusted.set(key,entries=[]);
    for(const row of entries)if(row.p.x===p.x&&row.p.y===p.y&&row.p.z===p.z){
      row.pass=this.pass;
      return row.d;
    }
    const d=new Vector3();
    entries.push({p:new Vector3().copy(p),d,pass:this.pass});
    return d;
  }
  /** Restore the ordered worker pass. Keep the three exact rest coordinates,
   * three CPU offset components, foot, bend and limit of the final clamp. */
  adopt(corrections:Float64Array,rest:Float32Array,triangles:Uint32Array){
    this.pass=++nextPass;
    this.source={rest,triangles};
    if(this.adjusted.size>1024+corrections.length)this.adjusted.clear();
    const point=new Corner();
    for(let i=0;i<corrections.length;i+=13){
      point.fromArray(corrections,i);
      const d=this.adjust(point).fromArray(corrections,i+3);
      const row=this.projectionRow(d);
      for(let j=0;j<7;j++)row[j]=corrections[i+6+j];
    }
  }
  /** Limit transverse motion relative to the long edge only on slivers.
   * Key by rest position, so copies on different tiles cannot separate. */
  private guardBlocks?:GuardBlocks;
  protect(parts:Wall[],project=false,persistent=false,columns=false){
    this.pass=++nextPass;
    if(persistent!==!!this.guardBlocks||this.topology.length!==parts.length||parts.some((p,i)=>p.positions!==this.topology[i])){
      this.topology=parts.map(p=>p.positions);
      if(persistent)(this.guardBlocks??=new GuardBlocks(columns)).bind(parts,this.edges,this);
      else{this.guardBlocks=undefined;this.edges=parts.flatMap(part=>slivers(part));}
      // Rows of an earlier pass are never read (`correction` matches the pass), so a new tile keeps the index (A12);
      // it is emptied only when stale rows outnumber the live slivers.
      if(this.adjusted.size>4*this.edges.length+1024)this.adjusted.clear();
      if(!persistent)this.retry=[];
      else this.retry.length=0;
    }
    if(persistent&&columns){this.protectColumns(this.guardBlocks!,project);return;}
    const {retry}=this;
    let edges=this.edges;
    // Scalar form of the Vector3 sequence (copy/lerp, subVectors, lengthSq, cross/dot, setLength, copy/add), in the
    // same operation order, so every correction is bit-identical without boxed stores into temporaries (A12).
    for(let pass=0;pass<12;pass++){
      let count=0;
      for(let i=0;i<edges.length;i++){
        const {a,b,c,t,limit,normal}=edges[i];
        const ra=this.read(a),rb=this.read(b);
        let fx=ra.x,fy=ra.y,fz=ra.z;
        fx+=(rb.x-fx)*t;fy+=(rb.y-fy)*t;fz+=(rb.z-fz)*t;
        const rc=this.read(c);
        let bx=rc.x-fx,by=rc.y-fy,bz=rc.z-fz;
        if(bx*bx+by*by+bz*bz<=limit*limit)continue;
        if(normal){
          let ex=b.x-a.x,ey=b.y-a.y,ez=b.z-a.z;
          ex+=rb.x;ey+=rb.y;ez+=rb.z;ex-=ra.x;ey-=ra.y;ez-=ra.z;
          let sx=c.x-a.x,sy=c.y-a.y,sz=c.z-a.z;
          sx+=rc.x;sy+=rc.y;sz+=rc.z;sx-=ra.x;sy-=ra.y;sz-=ra.z;
          const cx=ey*sz-ez*sy,cy=ez*sx-ex*sz,cz=ex*sy-ey*sx;
          if(cx*normal.x+cy*normal.y+cz*normal.z>0)continue;
        }
        const scale=1/(Math.sqrt(bx*bx+by*by+bz*bz)||1),length=limit*.95;
        const d=this.adjust(c);
        if(persistent)c.clampDelta=d;
        if(project){
          const row=this.projectionRow(d);
          row[0]=fx;row[1]=fy;row[2]=fz;row[3]=bx;row[4]=by;row[5]=bz;row[6]=length;
        }else this.projections.delete(d);
        bx*=scale;by*=scale;bz*=scale;bx*=length;by*=length;bz*=length;
        d.x=fx;d.y=fy;d.z=fz;d.x+=bx;d.y+=by;d.z+=bz;
        count++;
      }
      if(!count)break;
      if(pass===0){
        let n=0;
        for(const item of edges){
          const {a,b,c}=item;
          if(persistent?(a.clampDelta||b.clampDelta||c.clampDelta):
            (this.correctionIn(a.at,0)||this.correctionIn(b.at,0)||this.correctionIn(c.at,0)))retry[n++]=item;
        }
        retry.length=n;
        edges=retry;
      }
    }
  }
  /** The sweep of `protect` over columns: the same edges in the same order, and the same arithmetic in the same order.
   * A clamp replaces the point's displacement where the edges after it read it. */
  private protectColumns(blocks:GuardBlocks,project:boolean){
    blocks.sample();
    const {ids,terms,rest,drawn,clamped,retry,corners,count:all}=blocks;
    let listed=all;
    for(let pass=0;pass<12;pass++){
      let count=0;
      for(let k=0;k<listed;k++){
        const i=pass?retry[k]:k,a=3*ids[3*i],b=3*ids[3*i+1],c=3*ids[3*i+2],t=terms[5*i],limit=terms[5*i+1];
        const ax=drawn[a],ay=drawn[a+1],az=drawn[a+2];
        const fx=ax+(drawn[b]-ax)*t,fy=ay+(drawn[b+1]-ay)*t,fz=az+(drawn[b+2]-az)*t;
        let bx=drawn[c]-fx,by=drawn[c+1]-fy,bz=drawn[c+2]-fz;
        if(bx*bx+by*by+bz*bz<=limit*limit)continue;
        const nx=terms[5*i+2];
        if(nx===nx){
          const ex=rest[b]-rest[a]+drawn[b]-ax,ey=rest[b+1]-rest[a+1]+drawn[b+1]-ay,ez=rest[b+2]-rest[a+2]+drawn[b+2]-az;
          const sx=rest[c]-rest[a]+drawn[c]-ax,sy=rest[c+1]-rest[a+1]+drawn[c+1]-ay,sz=rest[c+2]-rest[a+2]+drawn[c+2]-az;
          if((ey*sz-ez*sy)*nx+(ez*sx-ex*sz)*terms[5*i+3]+(ex*sy-ey*sx)*terms[5*i+4]>0)continue;
        }
        const scale=1/(Math.sqrt(bx*bx+by*by+bz*bz)||1),length=limit*.95,slot=c/3;
        const d=this.adjust(corners[slot]!);
        clamped[slot]=1;
        if(project){
          const row=this.projectionRow(d);
          row[0]=fx;row[1]=fy;row[2]=fz;row[3]=bx;row[4]=by;row[5]=bz;row[6]=length;
        }else this.projections.delete(d);
        bx*=scale;by*=scale;bz*=scale;bx*=length;by*=length;bz*=length;
        d.x=drawn[c]=fx+bx;d.y=drawn[c+1]=fy+by;d.z=drawn[c+2]=fz+bz;
        count++;
      }
      if(!count)break;
      if(pass===0){
        listed=0;
        for(let i=0;i<all;i++)if(clamped[ids[3*i]]||clamped[ids[3*i+1]]||clamped[ids[3*i+2]])retry[listed++]=i;
      }
    }
  }
  private source?:{rest:Float32Array;triangles:Uint32Array};
  patch(patch:Patch,out:Float32Array){
    if(!this.source)return;
    const {vertices,positions:p}=patchInterior(patch,this.source.rest,this.source.triangles);
    const d=new Vector3();
    vertices.forEach((v,i)=>{
      this.sampleIn(p,3*i,d);
      for(let a=0;a<3;a++)out[3*v+a]=p[3*i+a]+d.getComponent(a);
    });
  }
  private sheetBinding?:{
    triangles:Uint32Array;hidden:Uint32Array;rings:Rings;
    packet:Uint32Array;indices:Uint32Array;source:Int32Array;weight:Float64Array;
  };
  /** Replace the packet in and around the opening, including vertices
   * with no packet row. Taper back to the original surface over six rings. */
  sheet(rest:Float32Array,triangles:Uint32Array,adjacency:VertexAdjacency,hidden:Uint32Array,
    packet?:{indices:Uint32Array;positions:Float32Array}|null){
    this.source={rest,triangles};
    let binding=this.sheetBinding;
    const ids=packet?.indices;
    // Wall edits may supply copies of the same faces, or reuse a buffer.
    // Keep private id snapshots. Packet changes alone leave the rings intact.
    const sameFaces=binding?.triangles===triangles&&sameIds(binding.hidden,hidden);
    if(!binding||!sameFaces||!sameIds(binding.packet,ids)){
      const rings=binding&&sameFaces?binding.rings:neighbours(hidden,triangles,adjacency);
      const packetIds=ids?.slice()??new Uint32Array();
      binding=this.sheetBinding={triangles,hidden:hidden.slice(),rings,packet:packetIds,...sheetRows(rings,packetIds)};
    }
    const {indices,source,weight}=binding,positions=new Float32Array(3*indices.length);
    const offset=new Vector3();
    for(let i=0;i<indices.length;i++){
      const id=indices[i],w=weight[i],j=source[i];
      if(w<0){
        for(let a=0;a<3;a++)positions[3*i+a]=packet!.positions[3*j+a];
        continue;
      }
      const at=3*id;
      this.sampleIn(rest,at,offset);
      for(let a=0;a<3;a++){
        const target=j<0?rest[at+a]:packet!.positions[3*j+a];
        positions[3*i+a]=(rest[at+a]+offset.getComponent(a))*(1-w)+target*w;
      }
    }
    return {indices,positions};
  }
  /** The wet floor uses immutable owner normals. Sample only its positions,
   * with the same guarded offset and float32 rounding as the full mirror. */
  offsets(p:Float32Array,motion:Float32Array){
    const d=new Vector3();
    for(let i=0,j=0;i<p.length;i+=3,j+=4){
      this.offsetAt(p,i,d);
      motion[j]=d.x;motion[j+1]=d.y;motion[j+2]=d.z;motion[j+3]=1;
    }
  }
  /** The drawn offset of the wall vertex at rest position p[at..at+2]. */
  offsetAt(p:Float32Array,at:number,out:Vector3){
    this.sampleIn(p,at,out);
    const moved=this.correctionIn(p,at);
    if(moved)out.copy(moved);
  }
  pose({positions:p,normals}:Pick<MaterialBandResult,'positions'|'normals'>,into?:MaterialWallPose):MaterialWallPose{
    const current=into?.current??new Float32Array(p.length),posedNormal=into?.posedNormal??normals.slice(),
      motion=into?.motion??new Float32Array(p.length/3*4);
    const d=new Vector3(),J=new Matrix3(),n=new Vector3();
    for(let i=0,j=0;i<p.length;i+=3,j+=4){
      this.sampleIn(p,i,d,J);
      const moved=this.correctionIn(p,i)??d;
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
