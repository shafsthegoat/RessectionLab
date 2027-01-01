import * as THREE from 'three';
import type {MaterialWallPose} from './materialBoundaryDisplay.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import {patchInterior,type NativeCorticalMotion} from './nativeCorticalMotion.ts';
import {NativeWallFilms} from './cavityWallFinish.ts';
import {useReference} from './referencePaths.ts';
import {nativeRayBlocks,runSize} from './nativeRayBlocks.ts';
import {bindProbeBounds,localReach,rayMeetsBox,rayTriangles} from './sourcePickingBvh.ts';

// Coordinates in this texture are integer texel numbers. Consecutive eight-texel
// blocks are the filtered corners of a voxel in xyz order (z varies fastest).
// A second index points at an optional sliver correction. Negative indices
// identify the registered sheet's packet residual and indexed normal pair.
const width=1024;
const shader=`
uniform highp sampler2D nativeField;
attribute vec3 nativeLookup;
vec4 nativeRead(int i){
  return texelFetch(nativeField,ivec2(i%1024,i/1024),0);
}
// A clipped patch stores its three source vertex addresses and barycentric
// weights once. The perimeter uses sheet displacement. Welded and inner
// vertices use the same cube as the wall. All inherit the sheet's normals.
vec3 nativePatch(int row,int channel){
  ivec3 ids=ivec3(nativeRead(row).xyz)+ivec3(channel);
  vec3 w=nativeRead(row+1).xyz;
  return nativeRead(ids.x).xyz*w.x+nativeRead(ids.y).xyz*w.y+nativeRead(ids.z).xyz*w.z;
}
vec3 nativeOffset(vec3 p,out mat3 J){
  J=mat3(1.);
  int base=int(nativeLookup.x);
  if(base<0)return nativeLookup.z<0.?nativePatch(-base,0):nativeRead(-base).xyz;
  if(base==0)return vec3(0.); // a follower's vertex that nothing near has moved
  vec3 f=fract(p),d=vec3(0.);
  for(int i=0;i<8;i++){
    vec3 side=vec3(float(i>>2),float((i>>1)&1),float(i&1));
    vec3 w=mix(1.-f,f,side),s=side*2.-1.;
    vec3 c=nativeRead(base+i).xyz;
    d+=c*(w.x*w.y*w.z);
    J[0]+=c*(s.x*w.y*w.z);
    J[1]+=c*(w.x*s.y*w.z);
    J[2]+=c*(w.x*w.y*s.z);
  }
  vec4 fixup=nativeRead(int(nativeLookup.y));
  // A negative lane selects the last active sliver constraint. Its foot
  // already includes every earlier edge correction in the same sweep.
  if(fixup.w<0.){
    vec3 bend=nativeRead(int(nativeLookup.y)+1).xyz;
    return fixup.xyz+normalize(bend)*(-fixup.w);
  }
  return fixup.w>0.?fixup.xyz:d;
}
`;

// One chain per (tile, cube) points into the immutable rest attributes.
// A position shared by two tiles has one entry in each. The same local
// index reads both its rest point and its reserved correction texel.
type CubeRun={head:number;next:Int32Array;rest:ArrayLike<number>;lookup:Float32Array};
type Cube={at:number;x:number;y:number;z:number;refs:number;runs:CubeRun[];field?:NativeCorticalMotion;corners?:readonly Point[]};
type Binding={cubes:Map<number,Cube>;lookup:Float32Array;geometry:THREE.BufferGeometry};
// Only the picker, inspection and liquid floor need CPU coordinates of
// interior tiles. Resolve each at most once for the current publication.
const readers=new WeakMap<THREE.BufferGeometry,(offsetsOnly:boolean)=>number>();
const tileAtlases=new WeakMap<THREE.BufferGeometry,NativeDisplacement>();
// Three deletes only attributes still attached when the geometry is disposed.
// Keep one dormant buffer on each persistent source sheet between bindings.
// An inactive sheet must not have "nativeLookup" (also a CPU pose flag).
function sourceLookup(g:THREE.BufferGeometry,count:number) {
  const spare=g.getAttribute('nativeSpareLookup');
  if(spare)g.deleteAttribute('nativeSpareLookup');
  if(spare instanceof THREE.BufferAttribute&&spare.count===count){
    spare.array.fill(0);
    spare.clearUpdateRanges();
    // A moving follower may append a narrower edit before the first draw.
    spare.addUpdateRange(0,spare.array.length);
    spare.needsUpdate=true;
    return spare;
  }
  return new THREE.BufferAttribute(new Float32Array(3*count),3);
}
function releaseLookup(g:THREE.BufferGeometry) {
  const lookup=g.getAttribute('nativeLookup');
  if(lookup&&!useReference('native-reset-lookups'))g.setAttribute('nativeSpareLookup',lookup);
  g.deleteAttribute('nativeLookup');
}
export function nativeTileAtlas(g:THREE.BufferGeometry){return tileAtlases.get(g);}
let nextReadStamp=0;
export function syncNativeTile(g:THREE.BufferGeometry,offsetsOnly=false){return readers.get(g)?.(offsetsOnly);}
// A sheet inside the tissue (white matter, arachnoid, tumour outline) that takes the walls' own displacement.
const followBlock=4;
type Follower=Cast&{lookup:THREE.BufferAttribute;cubes:Map<number,Cube>;
  head:Int32Array;next:Int32Array;lo:number;hi:number;release:()=>void};
// What a ray needs of a mesh whose triangles are placed only near rays: `place` gives a vertex as it is drawn.
type Cast={mesh:THREE.Mesh;rest:THREE.BufferAttribute;place:(i:number,out:THREE.Vector3)=>void;stamp:number;revision:number;
  boxes?:Float32Array;drawn?:Float32Array;posed?:THREE.BufferGeometry;seen?:Uint32Array;placed?:Uint32Array};
type Point=THREE.Vector3;
const zero=new THREE.Vector3();

/** Resident cortical field. Binding lifetimes follow topology, not publications.
 * The CPU mirrors remain available for ray hits and wet-floor construction. */
export class NativeDisplacement {
  readonly films=useReference('native-display-cpu')?undefined:new NativeWallFilms();
  readonly uniform:{value:THREE.DataTexture};
  private pixels:Float32Array;
  private next:number;
  private readonly sheetEnd:number;
  private readonly initialSize:number;
  readonly lazyRim:boolean;
  private free:number[]=[];
  private slots:number[]=[];
  private cubes=new Map<number,Cube>();
  private bindings=new Map<THREE.BufferGeometry,Binding>();
  private materials=new Map<THREE.Material,()=>void>();
  private dirty=new Map<number,{start:number;count:number}>();
  private first=true;
  private depth?:THREE.MeshDepthMaterial;
  // The native front ends on its weld. Every indexed triangle is retained.
  // Share one posed depth program across the wall tiles and their replacements.
  private readonly wallDepth=new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking,side:THREE.DoubleSide});
  private sheet:THREE.Mesh;
  private shape:readonly number[];
  constructor(sheet:THREE.Mesh,shape:readonly number[],lazyRim=false){
    this.lazyRim=lazyRim;
    this.sheet=sheet;
    this.shape=shape;
    const g=sheet.geometry,n=g.getAttribute('position').count;
    this.sheetEnd=this.next=1+2*n;
    this.pixels=new Float32Array(4*width*Math.ceil((this.next+65536)/width));
    this.initialSize=this.pixels.length;
    this.uniform={value:this.texture()};
    const attribute=sourceLookup(g,n),lookup=attribute.array;
    for(let i=0;i<n;i++){lookup[3*i]=-(1+2*i);lookup[3*i+2]=2+2*i;}
    g.setAttribute('nativeLookup',attribute);
    g.setAttribute('nativeBase',g.getAttribute('sourcePialVoxel'));
    this.install(sheet.material as THREE.Material,true);
    if(!sheet.customDepthMaterial){
      this.depth=new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking});
      sheet.customDepthMaterial=this.depth;
    }
    this.install(sheet.customDepthMaterial,true);
    this.sheetRows(g);
  }
  private texture(){
    const tex=new THREE.DataTexture(this.pixels,width,this.pixels.length/(4*width),THREE.RGBAFormat,THREE.FloatType);
    // Several publications may be admitted before the first draw. Preserve
    // a full upload until WebGL has actually populated the texture.
    tex.onUpdate=()=>{this.first=false;};
    tex.needsUpdate=true;
    return tex;
  }
  // The opposite end of the same texture holds accepted C1 residuals.
  // Growth moves only that contiguous slab. Wall and sheet addresses
  // remain stable, even when a topology update and new motion coincide.
  private acceptedSize=0;
  get acceptedBase(){return this.pixels.length/4-this.acceptedSize;}
  private resize(length:number,accepted=this.acceptedSize){
    const before=this.pixels;
    const storage=new Float32Array(length);
    storage.set(before.subarray(0,4*this.next));
    if(this.acceptedSize)storage.set(before.subarray(4*this.acceptedBase),length-4*accepted);
    this.acceptedSize=accepted;
    this.pixels=storage;
    this.uniform.value.dispose();
    this.uniform.value=this.texture();
    this.dirty.clear();
    this.first=true;
  }
  accepted(count:number,emit:(write:(slot:number,r:readonly number[])=>void)=>void){
    if(count>this.acceptedSize){
      const size=Math.ceil(count/width)*width;
      let length=this.pixels.length;
      while(4*(this.next+size)>length)length*=2;
      if(length===this.pixels.length)this.acceptedSize=size;
      else this.resize(length,size);
    }
    const base=this.acceptedBase;
    emit((slot,r)=>this.write(base+slot,r[0],r[1],r[2],1));
    this.flush();
  }
  private allocate(size:number){
    const prior=(size===8?this.free:this.slots).pop();
    if(prior!==undefined)return prior;
    const at=this.next;
    if(this.next+size>this.acceptedBase)this.resize(this.pixels.length*2);
    this.next+=size;
    return at;
  }
  private write(at:number,x:number,y:number,z:number,w:number){
    const a=this.pixels,i=4*at;
    x=Math.fround(x);y=Math.fround(y);z=Math.fround(z);
    if(a[i]===x&&a[i+1]===y&&a[i+2]===z&&a[i+3]===w)return;
    a[i]=x;a[i+1]=y;a[i+2]=z;a[i+3]=w;
    if(!this.first)this.markDirty(i,4);
  }
  // R1: span records return here at each flush instead of being dropped (`native-temporary-buffers`: drop).
  private readonly spans:{start:number;count:number}[]=[];
  private readonly reuseSpans=!useReference('native-temporary-buffers');
  private markDirty(start:number,count:number){
    const row=Math.floor(start/(4*width)),range=this.dirty.get(row);
    if(!range){
      const span=this.reuseSpans?this.spans.pop():undefined;
      if(span){span.start=start;span.count=count;this.dirty.set(row,span);}
      else this.dirty.set(row,{start,count});
    }
    else{
      const end=Math.max(start+count,range.start+range.count);
      range.start=Math.min(range.start,start);
      range.count=end-range.start;
    }
  }
  private install(material:THREE.Material,sheet:boolean){
    if(this.materials.has(material))return;
    const prior=material.onBeforeCompile,key=material.customProgramCacheKey,base=key.call(material);
    material.onBeforeCompile=(program,renderer)=>{
      prior.call(material,program,renderer);
      program.uniforms.nativeField=this.uniform;
      if(!sheet&&this.films&&material!==this.wallDepth){
        Object.assign(program.uniforms,this.films.uniforms);
        program.vertexShader=this.films.shader+program.vertexShader.replace('vBlood=bloodFilm;vClot=clotFilm;',
          'vec2 films=nativeFilms(position,vec2(bloodFilm,clotFilm));vBlood=films.x;vClot=films.y;');
      }
      const setup=sheet?'vec3 nativePoint=nativeBase;':'vec3 nativePoint=position;';
      program.vertexShader=shader+(sheet?'attribute vec3 nativeBase;\n':'')+program.vertexShader
        .replace('void main() {',`void main() {
          ${setup}
          mat3 nativeJ;
          vec3 nativeDelta=nativeOffset(nativePoint,nativeJ);`)
        .replace('#include <beginnormal_vertex>',`#include <beginnormal_vertex>
          ${sheet?'objectNormal=nativeLookup.z<0.?normalize(nativePatch(-int(nativeLookup.z),1)):nativeRead(int(nativeLookup.z)).xyz;':
          'if(determinant(nativeJ)>1.e-8)objectNormal=normalize(transpose(inverse(nativeJ))*objectNormal);'}`)
        .replace(sheet?'#include <begin_vertex>':'#include <project_vertex>',sheet?
          '#include <begin_vertex>\ntransformed=nativePoint+nativeDelta;':
          'transformed+=nativeDelta;\n#include <project_vertex>');
    };
    material.customProgramCacheKey=()=>base+'/native-displacement-v3/'+sheet+'/'+!!this.films;
    material.needsUpdate=true;
    this.materials.set(material,()=>{
      material.onBeforeCompile=prior;material.customProgramCacheKey=key;material.needsUpdate=true;
      // Three caches uniforms by material and program key. The next band
      // can bind this same material before a single unbound draw. Release
      // the old binding so it cannot address a retired displacement texture.
      material.dispose();
    });
  }
  /** The wet face shares the wall stencil and guard. Its optical ripple
   * follows the displaced position, lifted 0.12 cell along the coat normal. */
  private readonly coat={
    coatDown:{value:new THREE.Vector3()},coatLevels:{value:new THREE.Vector2()},
    coatClear:{value:new THREE.Color()},coatAbsorption:{value:new THREE.Vector3()},
  };
  releaseMaterial(material:THREE.Material){
    this.materials.get(material)?.();
    this.materials.delete(material);
  }
  bindCoat(material:THREE.Material,down:readonly number[]|null,low:number,high:number,
    clear:THREE.Color,absorption:readonly number[],depthFraction:number){
    const uniforms=this.coat;
    if(down)uniforms.coatDown.value.fromArray(down);
    uniforms.coatLevels.value.set(high>low?low:0,high>low?1/(high-low):0);
    uniforms.coatClear.value.copy(clear);
    uniforms.coatAbsorption.value.fromArray(absorption).multiplyScalar(depthFraction);
    if(this.materials.has(material))return;
    const prior=material.onBeforeCompile,key=material.customProgramCacheKey,base=key.call(material);
    material.onBeforeCompile=(program,renderer)=>{
      prior.call(material,program,renderer);
      program.uniforms.nativeField=this.uniform;
      Object.assign(program.uniforms,uniforms);
      program.vertexShader=shader+`
        uniform vec3 coatDown,coatClear,coatAbsorption;
        uniform vec2 coatLevels;
      `+program.vertexShader.replace('vCoatRest=position;',`
        mat3 coatGradient;
        vec3 face=position+nativeOffset(position,coatGradient);
        transformed=face+.12*normal;
        vCoatRest=transformed;
        // Shared fill is topological. Pool height and tint follow motion.
        float level=color.g>=0.?color.g:clamp((dot(face,coatDown)-coatLevels.x)*coatLevels.y,0.,1.);
        float fill=color.r;
        float shade=1.-.25*fill-.2*level;
        vColor=vec4(coatClear*exp(-coatAbsorption*(fill*(1.+2.5*level)))*shade,.05+.17*fill+.12*level);`);
    };
    material.customProgramCacheKey=()=>base+'/native-coat-v1';
    material.needsUpdate=true;
    this.materials.set(material,()=>{
      material.onBeforeCompile=prior;material.customProgramCacheKey=key;material.needsUpdate=true;
      material.dispose();
    });
  }
  // Bound every residual ever written to the registered sheet in this atlas.
  sheetMargin=0;
  sheetRows(g:THREE.BufferGeometry,changed?:ArrayLike<number>){
    const p=g.getAttribute('position'),n=g.getAttribute('normal'),rest=g.getAttribute('nativeBase'),lookup=g.getAttribute('nativeLookup');
    let margin=this.sheetMargin;
    const a=this.pixels;
    for(let j=0;j<(changed?.length??p.count);j++){
      const i=changed?changed[j]:j,at=lookup.getZ(i)-1;
      const x=p.getX(i)-rest.getX(i),y=p.getY(i)-rest.getY(i),z=p.getZ(i)-rest.getZ(i);
      margin=Math.max(margin,Math.abs(x),Math.abs(y),Math.abs(z));
      const nx=n.getX(i),ny=n.getY(i),nz=n.getZ(i);
      if(!this.reuseSpans){
        this.write(at,x,y,z,1);
        this.write(at+1,nx,ny,nz,1);
        continue;
      }
      // Adjacent texels encode a sheet vertex and its normal. Compare each
      // in storage precision, and mark one span unless the pair straddles a row.
      const k=4*at,dx=Math.fround(x),dy=Math.fround(y),dz=Math.fround(z);
      const u=Math.fround(nx),v=Math.fround(ny),w=Math.fround(nz);
      const moved=a[k]!==dx||a[k+1]!==dy||a[k+2]!==dz||a[k+3]!==1;
      const turned=a[k+4]!==u||a[k+5]!==v||a[k+6]!==w||a[k+7]!==1;
      if(moved){a[k]=dx;a[k+1]=dy;a[k+2]=dz;a[k+3]=1;}
      if(turned){a[k+4]=u;a[k+5]=v;a[k+6]=w;a[k+7]=1;}
      if(this.first)continue;
      if(moved&&turned&&at%width!==width-1)this.markDirty(k,8);
      else{
        if(moved)this.markDirty(k,4);
        if(turned)this.markDirty(k+4,4);
      }
    }
    this.sheetMargin=margin;
  }
  private cubeKey(x:number,y:number,z:number){
    return ((x+1)*(this.shape[1]+2)+y+1)*(this.shape[2]+2)+z+1;
  }
  private followers=new Map<THREE.Mesh,Follower>();
  // Two-cell bins whose moved cells have already bound the followers' vertices around them.
  private movedBins=new Uint8Array(0);
  private visitToken={};
  private resetMovedBins(){
    this.movedBins.fill(0);
    this.visitToken={};
  }
  private blocks?:number[];
  private get blockShape(){return this.blocks??=this.shape.map(n=>Math.ceil(n/followBlock)+2);}
  private blockOf(x:number,y:number,z:number){
    const [,ny,nz]=this.blockShape;
    return ((Math.floor(x/followBlock)+1)*ny+Math.floor(y/followBlock)+1)*nz+Math.floor(z/followBlock)+1;
  }
  /** Draw and pick `mesh` where the engine has moved the tissue it lies in. Its geometry stays at rest: a vertex
   * reads the same eight filtered corners as a wall vertex at that point, so a sheet and the wall that hides it
   * move together. Vertices bind to those corners only where tissue has moved. */
  follow(mesh:THREE.Mesh){
    const held=this.followers.get(mesh),g=mesh.geometry;
    if(held?.rest===g.getAttribute('position')){
      if(mesh.customDepthMaterial)this.install(mesh.customDepthMaterial,false);
      return;
    }
    held?.release();
    const rest=g.getAttribute('position') as THREE.BufferAttribute,[bx,by,bz]=this.blockShape;
    const lookup=sourceLookup(g,rest.count);
    g.setAttribute('nativeLookup',lookup);
    const material=mesh.material as THREE.Material,raycast=mesh.raycast,culled=mesh.frustumCulled;
    this.install(material,false);
    if(mesh.customDepthMaterial)this.install(mesh.customDepthMaterial,false);
    mesh.frustumCulled=false;
    mesh.userData.nativeFollow=true;
    const own:THREE.Mesh['raycast']=(caster,hits)=>this.castRuns(f,raycast,caster,hits,Object.keys(g.attributes));
    const f:Follower={mesh,rest,place:(i,out)=>this.followed(f,i,out),lookup,cubes:new Map(),head:new Int32Array(bx*by*bz),next:new Int32Array(rest.count),lo:Infinity,hi:-1,stamp:0,revision:-1,release:()=>{
      if(!this.followers.delete(mesh))return;
      this.releaseCubes(f.cubes);
      releaseLookup(g);g.removeEventListener('dispose',f.release);
      this.releaseMaterial(material);
      if(mesh.customDepthMaterial)this.releaseMaterial(mesh.customDepthMaterial);
      if(mesh.raycast===own)mesh.raycast=raycast;
      mesh.frustumCulled=culled;delete mesh.userData.nativeFollow;
      f.posed?.dispose();
    }};
    mesh.raycast=own;
    g.addEventListener('dispose',f.release);
    this.followers.set(mesh,f);
    this.listFollower(f);
    this.resetMovedBins();
    if(this.field)this.publish(this.field);
  }
  /** Vertices not bound yet, by block. */
  private listFollower({rest,head,next}:Follower){
    head.fill(-1);
    for(let i=0;i<rest.count;i++){
      const b=this.blockOf(rest.getX(i),rest.getY(i),rest.getZ(i));
      if(b>=0&&b<head.length){next[i]=head[b];head[b]=i;}
    }
  }
  unfollow(mesh:THREE.Mesh){this.followers.get(mesh)?.release();}
  private bindFollowers(field?:NativeCorticalMotion){
    if(!this.followers.size)return;
    if(!field){
      for(const f of this.followers.values())if(f.cubes.size){
        this.releaseCubes(f.cubes);f.cubes.clear();
        (f.lookup.array as Float32Array).fill(0);f.lookup.clearUpdateRanges();f.lookup.needsUpdate=true;
        this.listFollower(f);
      }
      this.resetMovedBins();
      return;
    }
    const [nx,ny,nz]=this.shape,mx=(nx>>1)+1,my=(ny>>1)+1,mz=(nz>>1)+1;
    if(this.movedBins.length!==mx*my*mz)this.movedBins=new Uint8Array(mx*my*mz);
    const blocks=new Set<number>();
    field.eachMoved(cell=>{
      const x=Math.floor(cell/(ny*nz)),y=Math.floor(cell/nz)%ny,z=cell%nz;
      const bin=((x>>1)*my+(y>>1))*mz+(z>>1);
      if(this.movedBins[bin])return;
      this.movedBins[bin]=1;
      // A corner is filtered over its neighbours and a vertex reads the corners of its own cell: two cells of reach
      // from any cell of the bin.
      const a=x&~1,b=y&~1,c=z&~1;
      for(const i of [a-2,a+3])for(const j of [b-2,b+3])for(const k of [c-2,c+3])blocks.add(this.blockOf(i,j,k));
    },this.reuseSpans?this.visitToken:undefined);
    if(!blocks.size)return;
    for(const f of this.followers.values()){
      const p=f.rest,a=f.lookup.array as Float32Array;
      for(const b of blocks){
        if(b<0||b>=f.head.length)continue;
        for(let i=f.head[b];i>=0;i=f.next[i]){
          a[3*i]=this.bindCube(Math.floor(p.getX(i)),Math.floor(p.getY(i)),Math.floor(p.getZ(i)),f.cubes).at;
          f.lo=Math.min(f.lo,i);f.hi=Math.max(f.hi,i);
        }
        f.head[b]=-1;
      }
      if(f.hi>=0){f.lookup.addUpdateRange(3*f.lo,3*(f.hi-f.lo+1));f.lookup.needsUpdate=true;f.lo=Infinity;f.hi=-1;}
    }
  }
  /** Displayed offset of a follower's vertex, from the same texels and weights as the vertex stage. */
  private followed(f:Follower,i:number,out:THREE.Vector3){
    const base=(f.lookup.array as Float32Array)[3*i],p=f.rest,x=p.getX(i),y=p.getY(i),z=p.getZ(i);
    out.set(x,y,z);
    if(!base)return out;
    const u=x-Math.floor(x),v=y-Math.floor(y),w=z-Math.floor(z),a=this.pixels;
    for(let k=0;k<8;k++){
      const weight=(k&4?u:1-u)*(k&2?v:1-v)*(k&1?w:1-w),at=4*(base+k);
      out.x+=weight*a[at];out.y+=weight*a[at+1];out.z+=weight*a[at+2];
    }
    return out;
  }
  private offsetBoxes=new Float32Array(0);
  private offsetRevision=-1;
  /** The offsets drawn in each block, as boxes that hold zero: one retracted fold does not widen a ray's search
   * elsewhere. */
  private blockOffsets(){
    if(this.offsetRevision===this.revision)return this.offsetBoxes;
    this.offsetRevision=this.revision;
    const [bx,by,bz]=this.blockShape,o=this.offsetBoxes.length?this.offsetBoxes.fill(0):this.offsetBoxes=new Float32Array(6*bx*by*bz);
    const include=(b:number,{x,y,z}:Point)=>{
      if(x<o[b])o[b]=x;else if(x>o[b+3])o[b+3]=x;
      if(y<o[b+1])o[b+1]=y;else if(y>o[b+4])o[b+4]=y;
      if(z<o[b+2])o[b+2]=z;else if(z>o[b+5])o[b+5]=z;
    };
    for(const cube of this.cubes.values()){
      const corners=cube.corners??this.field?.cube(cube.x,cube.y,cube.z);
      if(corners)for(let k=0,b=6*this.blockOf(cube.x,cube.y,cube.z);k<8;k++)include(b,corners[k]);
    }
    this.field?.eachCorrectionAt((p,d)=>include(6*this.blockOf(p.x,p.y,p.z),d));
    return o;
  }
  private readonly swept=new Float32Array(6);
  /** The resting box at boxes[b] swept through the offsets of the blocks it lies in. */
  private sweep(boxes:Float32Array,b:number){
    const offsets=this.blockOffsets(),{swept}=this,size=followBlock;
    let lx=0,ly=0,lz=0,hx=0,hy=0,hz=0;
    const at=(k:number)=>size*Math.floor(boxes[b+k]/size);
    for(let x=at(0);x<=boxes[b+3];x+=size)for(let y=at(1);y<=boxes[b+4];y+=size)for(let z=at(2);z<=boxes[b+5];z+=size){
      const o=6*this.blockOf(x,y,z);
      if(!(o>=0&&o<offsets.length))continue;
      lx=Math.min(lx,offsets[o]);ly=Math.min(ly,offsets[o+1]);lz=Math.min(lz,offsets[o+2]);
      hx=Math.max(hx,offsets[o+3]);hy=Math.max(hy,offsets[o+4]);hz=Math.max(hz,offsets[o+5]);
    }
    swept[0]=boxes[b]+lx;swept[1]=boxes[b+1]+ly;swept[2]=boxes[b+2]+lz;
    swept[3]=boxes[b+3]+hx;swept[4]=boxes[b+4]+hy;swept[5]=boxes[b+5]+hz;
    return swept;
  }
  /** Pick the displayed triangles. A run of faces whose resting box, swept through the offsets of its blocks, meets the
   * ray is posed once per publication and then judged by the box it is drawn in. */
  private castRuns(f:Cast,raycast:THREE.Mesh['raycast'],caster:THREE.Raycaster,hits:THREE.Intersection[],attributes:string[]=[]){
    const {mesh}=f,source=mesh.geometry;
    if(source.getAttribute('position')!==f.rest||mesh.matrixWorld.determinant()===0){raycast.call(mesh,caster,hits);return;}
    const index=source.index,ids=index?.array as Uint32Array|undefined;
    if(!f.posed){
      f.boxes=nativeRayBlocks(f.rest.array as Float32Array,ids??null);
      f.drawn=new Float32Array(f.boxes.length);
      f.seen=new Uint32Array(f.boxes.length/6);
      f.placed=new Uint32Array(f.rest.count);
      f.posed=new THREE.BufferGeometry();
      for(const name of attributes)if(name!=='position')f.posed.setAttribute(name,source.getAttribute(name));
      f.posed.setIndex(index);
      f.posed.setAttribute('position',f.rest.clone());
      f.posed.boundingSphere=new THREE.Sphere(new THREE.Vector3(),Infinity);
    }
    const {posed,boxes,drawn,seen,placed}=f as Required<Cast>,to=posed.getAttribute('position') as THREE.BufferAttribute;
    if(f.revision!==this.revision){f.revision=this.revision;f.stamp++;bindProbeBounds(posed,boxes,this.margin);}
    const ray=new THREE.Ray().copy(caster.ray).applyMatrix4(new THREE.Matrix4().copy(mesh.matrixWorld).invert());
    const {start,count}=source.drawRange,total=ids?.length??f.rest.count,end=Math.min(start+count,total),slack=32*2**-23*(Math.max(...this.shape)+1)+1e-5,point=new THREE.Vector3(),box=new THREE.Box3();
    const whole=useReference('native-ray-runs'),most=whole?Infinity:localReach(caster,mesh,ray);
    const meets=(b:number,i:number)=>{
      if(!rayMeetsBox(ray,boxes,b,this.margin+1e-5,most))return false;
      const run=b/6;
      if(seen[run]!==f.stamp){
        if(this.margin<Infinity&&!rayMeetsBox(ray,this.sweep(boxes,b),0,this.margin*32*2**-23+slack))return false;
        seen[run]=f.stamp;
        box.makeEmpty();
        for(let k=i,last=Math.min(i+runSize,total);k<last;k++){
          const v=ids?ids[k]:k;
          // About six faces share a vertex.
          if(placed[v]!==f.stamp){placed[v]=f.stamp;f.place(v,point);to.setXYZ(v,point.x,point.y,point.z);}
          box.expandByPoint(point.fromBufferAttribute(to,v));
        }
        box.min.toArray(drawn,b);box.max.toArray(drawn,b+3);
      }
      return rayMeetsBox(ray,drawn,b);
    };
    mesh.geometry=posed;
    try{
      let first=-1;
      for(let b=0,i=0;b<=boxes.length;b+=6,i+=runSize){
        if(b<boxes.length&&meets(b,i)){if(first<0)first=i;continue;}
        if(first<0)continue;
        const lo=Math.max(first,start),hi=Math.min(i,end);
        first=-1;
        if(lo>=hi)continue;
        const cast=(from:number,size:number)=>{posed.setDrawRange(from,size);raycast.call(mesh,caster,hits);};
        if(whole||lo%3)cast(lo,hi-lo);
        else rayTriangles(ray,to.array,ids,lo,hi,cast);
      }
    }finally{mesh.geometry=source;}
  }
  private readonly wallCasts=new WeakMap<THREE.BufferGeometry,{cast:Cast;positions:ArrayLike<number>;index:ArrayLike<number>|undefined}>();
  /** The same for a wall tile. Its positions and faces change only with its topology. */
  castWall(mesh:THREE.Mesh,raycast:THREE.Mesh['raycast'],caster:THREE.Raycaster,hits:THREE.Intersection[]){
    const g=mesh.geometry,rest=g.getAttribute('position') as THREE.BufferAttribute,positions=rest.array as Float32Array,index=g.index?.array;
    let held=this.wallCasts.get(g);
    if(held?.positions!==positions||held.index!==index||held.cast.rest!==rest||held.cast.mesh!==mesh){
      const d=new THREE.Vector3();
      this.wallCasts.set(g,held={positions,index,cast:{mesh,rest,stamp:0,revision:-1,place:(i,out)=>{
        const k=3*i;
        d.set(0,0,0);
        this.field?.offsetAt(positions,k,d);
        out.set(positions[k]+Math.fround(d.x),positions[k+1]+Math.fround(d.y),positions[k+2]+Math.fround(d.z));
      }}});
    }
    this.castRuns(held.cast,raycast,caster,hits);
  }
  private bindCube(x:number,y:number,z:number,held:Map<number,Cube>){
    const k=this.cubeKey(x,y,z);
    let cube=this.cubes.get(k);
    if(!cube){this.cubes.set(k,cube={x,y,z,refs:0,at:this.allocate(8),runs:[]});this.offsetRevision=-1;}
    if(!held.has(k)){held.set(k,cube);cube.refs++;}
    return cube;
  }
  private releaseCubes(cubes:Map<number,Cube>){
    for(const [key,cube] of cubes)if(!--cube.refs){this.free.push(cube.at);this.cubes.delete(key);}
  }
  bindPatch(g:THREE.BufferGeometry,wall:THREE.BufferGeometry,patch:MaterialBandResult['patch'],triangles:Uint32Array){
    if(g.hasAttribute('nativeLookup'))return;
    const rest=g.getAttribute('sourcePialVoxel').clone(),lookup=new Float32Array(3*rest.count);
    const binding=wall.getAttribute('nativeLookup'),p=wall.getAttribute('position'),cubes=new Map<number,Cube>();
    const {vertices,positions}=patchInterior(patch,this.sheet.geometry.getAttribute('nativeBase').array as Float32Array,triangles);
    for(let i=0;i<rest.count;i++){
      const row=this.allocate(2),v=patch.wallVertex?.[i]??-1,f=3*patch.face[i];
      this.write(row,1+2*triangles[f],1+2*triangles[f+1],1+2*triangles[f+2],0);
      this.write(row+1,patch.bary[3*i],patch.bary[3*i+1],patch.bary[3*i+2],0);
      lookup[3*i+2]=-row;
      if(v<0)lookup[3*i]=-row;
      else{
        rest.setXYZ(i,p.getX(v),p.getY(v),p.getZ(v));
        lookup[3*i]=binding.getX(v);
        lookup[3*i+1]=binding.getY(v);
      }
    }
    vertices.forEach((v,i)=>{
      const x=positions[3*i],y=positions[3*i+1],z=positions[3*i+2];
      rest.setXYZ(v,x,y,z);
      lookup[3*v]=this.bindCube(Math.floor(x),Math.floor(y),Math.floor(z),cubes).at;
    });
    g.setAttribute('nativeLookup',new THREE.BufferAttribute(lookup,3));
    g.setAttribute('nativeBase',rest);
    g.addEventListener('dispose',()=>{
      for(let i=0;i<rest.count;i++)this.slots.push(-lookup[3*i+2]);
      this.releaseCubes(cubes);
    });
  }
  patch(g:THREE.BufferGeometry,wall:THREE.BufferGeometry,vertices?:Int32Array){
    if(!g.hasAttribute('nativeLookup')){
      const rest=g.getAttribute('sourcePialVoxel').clone(),lookup=new Float32Array(3*rest.count);
      const binding=wall.getAttribute('nativeLookup'),p=wall.getAttribute('position');
      for(let i=0;i<rest.count;i++){
        const row=this.allocate(2),v=vertices?.[i]??-1;
        lookup[3*i+2]=row+1;
        if(v<0)lookup[3*i]=-row;
        else{
          // Identical rest point, cube, and protected offset on both sides.
          rest.setXYZ(i,p.getX(v),p.getY(v),p.getZ(v));
          lookup[3*i]=binding.getX(v);
          lookup[3*i+1]=binding.getY(v);
        }
      }
      g.setAttribute('nativeLookup',new THREE.BufferAttribute(lookup,3));
      g.setAttribute('nativeBase',rest);
      g.addEventListener('dispose',()=>{for(let i=0;i<rest.count;i++)this.slots.push(lookup[3*i+2]-1);});
    }
    this.sheetRows(g);
  }
  private mirrors=new WeakMap<THREE.BufferGeometry,MaterialWallPose>();
  mirror(g:THREE.BufferGeometry,result:MaterialBandResult,field?:NativeCorticalMotion){
    let pose=this.mirrors.get(g);
    if(!pose){
      pose={current:new Float32Array(result.positions.length),motion:g.getAttribute('cutWallMotion').array as Float32Array<ArrayBuffer>,
        posedNormal:g.getAttribute('cutWallNormal').array as Float32Array<ArrayBuffer>,bound:result.positions.length/3,boundNodes:0};
      this.mirrors.set(g,pose);
    }
    if(field)field.pose(result,pose);
    else{pose.current.set(result.positions);pose.motion.fill(0);pose.posedNormal.set(result.normals);}
    g.userData.nativePoseVersion=(g.userData.nativePoseVersion??0)+1;
    return {...pose,changed:pose.bound};
  }
  private field?:NativeCorticalMotion;
  private patchRevision=new WeakMap<THREE.BufferGeometry,number>();
  readPatch(g:THREE.BufferGeometry,wall:THREE.BufferGeometry,apply:(current:Float32Array,field?:NativeCorticalMotion)=>void){
    if(this.patchRevision.get(g)===this.revision)return;
    syncNativeTile(wall);
    const pose=this.mirrors.get(wall);
    if(!pose)return;
    apply(pose.current,this.field);
    this.patchRevision.set(g,this.revision);
  }
  private revision=0;
  // A12: override texels by exact rest position, and the texels holding a correction now. A publication writes the
  // corrections of the current protection pass and clears the ones it no longer has, instead of asking every vertex.
  private written=new Set<number>();
  // R1: the texels holding a correction, as a stamped list instead of a new set per publication
  // (`native-temporary-buffers` selects the set). `member` drops a texel whose binding was released.
  private readonly stampedCorrections=!useReference('native-temporary-buffers');
  private correctionMark=new Uint32Array(0);
  private correctionMember=new Uint8Array(0);
  private correctionList=new Int32Array(0);
  private correctionPrior=new Int32Array(0);
  private correctionCount=0;
  private correctionPass=0;
  private ensureCorrection(at:number){
    if(at<this.correctionMark.length)return;
    const size=Math.max(at+1,2*this.correctionMark.length,1024);
    const mark=new Uint32Array(size),member=new Uint8Array(size);
    mark.set(this.correctionMark);member.set(this.correctionMember);
    this.correctionMark=mark;this.correctionMember=member;
  }
  private readonly perVertexOverrides=useReference('native-override-per-vertex');
  // The correction texels of the vertices at a clamped point. The field keeps the point from one unit to the next, and
  // its vertices change only when a tile is bound or released.
  private readonly searchCorrections=useReference('native-correction-search');
  private readonly correctionTexels=new WeakMap<object,{tiles:number;at:number[]}>();
  private tileRevision=0;
  private texelsAt(point:Point):readonly number[]{
    const held=this.correctionTexels.get(point);
    if(held?.tiles===this.tileRevision&&!this.searchCorrections)return held.at;
    const {x,y,z}=point,at:number[]=[];
    const cube=this.cubes.get(this.cubeKey(Math.floor(x),Math.floor(y),Math.floor(z)));
    if(cube)for(const {head,next,rest,lookup} of cube.runs)
      for(let i=head;i>=0;i=next[i])
        if(rest[3*i]===x&&rest[3*i+1]===y&&rest[3*i+2]===z)at.push(lookup[3*i+1]);
    if(!this.searchCorrections)this.correctionTexels.set(point,{tiles:this.tileRevision,at});
    return at;
  }
  wall(mesh:THREE.Mesh,tile?:MaterialBandResult){
    const g=mesh.geometry;
    if(this.bindings.has(g))return;
    this.install(mesh.material as THREE.Material,false);
    if(mesh.userData.materialBoundary){
      this.install(this.wallDepth,false);
      mesh.customDepthMaterial=this.wallDepth;
      mesh.castShadow=true;
    }
    this.tileRevision++;
    const p=g.getAttribute('position'),lookup=new Float32Array(3*p.count);
    const cubes=new Map<number,Cube>(),next=new Int32Array(p.count);
    for(let i=0;i<p.count;i++){
      const x=Math.floor(p.getX(i)),y=Math.floor(p.getY(i)),z=Math.floor(p.getZ(i));
      const cube=this.bindCube(x,y,z,cubes);
      lookup[3*i]=cube.at;
      let run=cube.runs[cube.runs.length-1];
      if(run?.next!==next){
        run={head:-1,next,rest:p.array,lookup};
        cube.runs.push(run);
      }
      next[i]=run.head;run.head=i;
      const at=this.allocate(2);
      lookup[3*i+1]=at;
      // A reused slot may still hold an old correction.
      this.write(at,0,0,0,0);
    }
    g.setAttribute('nativeLookup',new THREE.BufferAttribute(lookup,3));
    this.bindings.set(g,{geometry:g,cubes,lookup});
    if(tile){
      if(this.lazyRim)tileAtlases.set(g,this);
      let full=-1,offsets=-1,read=-1,stamp=0;
      readers.set(g,offsetsOnly=>{
        if(read!==this.revision){
          read=this.revision;
          stamp=++nextReadStamp;
        }
        if(full===this.revision)return stamp;
        if(offsetsOnly&&this.field){
          if(offsets!==this.revision){
            this.field.offsets(tile.positions,g.getAttribute('cutWallMotion').array as Float32Array);
            offsets=this.revision;
          }
        }else{
          this.mirror(g,tile,this.field);
          full=this.revision;
        }
        return stamp;
      });
    }
    const release=()=>{
      g.removeEventListener('dispose',release);
      this.tileRevision++;
      this.releaseCubes(cubes);
      for(const cube of cubes.values()){
        const runs=cube.runs;
        for(let i=0;i<runs.length;i++)if(runs[i].next===next){
          runs[i]=runs[runs.length-1];runs.pop();break;
        }
      }
      for(let i=1;i<lookup.length;i+=3){
        const at=lookup[i];this.slots.push(at);this.written.delete(at);
        if(at<this.correctionMember.length)this.correctionMember[at]=0;
      }
      readers.delete(g);tileAtlases.delete(g);
      this.bindings.delete(g);
    };
    g.addEventListener('dispose',release);
  }
  // Trilinear coefficients are non-negative and sum to one. Include
  // every override too. Bound in voxel axes, with round-off for float32
  // interpolation, storage and the final addition to the rest position.
  margin=0;
  publish(field?:NativeCorticalMotion){
    this.field=field;
    this.revision++;
    this.bindFollowers(field);
    // A complete clear may leave the registered sheet installed. Reclaim
    // the grown atlas only after every cube, override and patch lookup has
    // returned its slot. No surviving address is renumbered.
    if(this.next!==this.sheetEnd&&!this.cubes.size&&
       this.next-this.sheetEnd===8*this.free.length+2*this.slots.length){
      this.free=[];this.slots=[];this.next=this.sheetEnd;
      let length=this.initialSize;
      while(4*(this.next+this.acceptedSize)>length)length*=2;
      if(this.pixels.length>length)this.resize(length);
    }
    // A number that a closure writes is boxed at every write, so the sweep over the cubes keeps its own.
    let widest=0;
    const a=this.pixels;
    for(const cube of this.cubes.values()){
      // A field keeps its corner vectors and only their values move.
      if(cube.field!==field||!cube.corners){cube.field=field;cube.corners=field?.cube(cube.x,cube.y,cube.z);}
      const {corners}=cube,start=4*cube.at;
      let lo=-1,hi=-1;
      for(let k=0,i=start;k<8;k++,i+=4){
        const c=corners?corners[k]:zero,x=Math.fround(c.x),y=Math.fround(c.y),z=Math.fround(c.z);
        widest=Math.max(widest,Math.abs(c.x),Math.abs(c.y),Math.abs(c.z));
        if(a[i]===x&&a[i+1]===y&&a[i+2]===z&&a[i+3]===1)continue;
        a[i]=x;a[i+1]=y;a[i+2]=z;a[i+3]=1;
        if(lo<0)lo=i;
        hi=i;
      }
      // One mark per cube, or two where its eight texels run over the end of a row.
      if(lo<0||this.first)continue;
      const row=4*width*Math.floor(hi/(4*width));
      if(lo<row){this.markDirty(lo,row-lo);this.markDirty(row,hi+4-row);}
      else this.markDirty(lo,hi+4-lo);
    }
    let extent=widest;
    if(this.perVertexOverrides){
      for(const {geometry,lookup} of this.bindings.values()){
        const p=geometry.getAttribute('position').array;
        for(let i=0;i<lookup.length/3;i++){
          const d:Point|undefined=field?.correction(p[3*i],p[3*i+1],p[3*i+2]);
          this.write(lookup[3*i+1],d?.x??0,d?.y??0,d?.z??0,d?1:0);
        }
      }
    }else if(this.stampedCorrections){
      const pass=++this.correctionPass;
      let count=0;
      field?.eachCorrectionAt((point,d)=>{
        extent=Math.max(extent,Math.abs(d.x),Math.abs(d.y),Math.abs(d.z));
        const texels=this.texelsAt(point);
        if(!texels.length)return;
        const q=field.projection(d);
        for(const at of texels){
          if(q&&q[6]>0&&q[3]*q[3]+q[4]*q[4]+q[5]*q[5]>1e-30){
            this.write(at,q[0],q[1],q[2],-q[6]);
            this.write(at+1,q[3],q[4],q[5],0);
          }else this.write(at,d.x,d.y,d.z,1);
          this.ensureCorrection(at);
          if(this.correctionMark[at]!==pass){
            this.correctionMark[at]=pass;
            if(count===this.correctionList.length){
              const grown=new Int32Array(Math.max(1024,2*count));grown.set(this.correctionList);this.correctionList=grown;
            }
            this.correctionList[count++]=at;
          }
        }
      });
      const prior=this.correctionPrior,mark=this.correctionMark,member=this.correctionMember;
      for(let k=0;k<this.correctionCount;k++){
        const at=prior[k];
        if(member[at]&&mark[at]!==pass){this.write(at,0,0,0,0);member[at]=0;}
      }
      for(let k=0;k<count;k++)member[this.correctionList[k]]=1;
      this.correctionPrior=this.correctionList;this.correctionList=prior;this.correctionCount=count;
    }else{
      const now=new Set<number>();
      field?.eachCorrection((x,y,z,d)=>{
        extent=Math.max(extent,Math.abs(d.x),Math.abs(d.y),Math.abs(d.z));
        const cube=this.cubes.get(this.cubeKey(Math.floor(x),Math.floor(y),Math.floor(z)));
        if(!cube)return;
        for(const {head,next,rest,lookup} of cube.runs)
          for(let i=head;i>=0;i=next[i]){
            if(rest[3*i]!==x||rest[3*i+1]!==y||rest[3*i+2]!==z)continue;
            const at=lookup[3*i+1];
            const q=field.projection(d);
            if(q&&q[6]>0&&q[3]*q[3]+q[4]*q[4]+q[5]*q[5]>1e-30){
              this.write(at,q[0],q[1],q[2],-q[6]);
              this.write(at+1,q[3],q[4],q[5],0);
            }else this.write(at,d.x,d.y,d.z,1);
            now.add(at);
          }
      });
      for(const at of this.written)if(!now.has(at))this.write(at,0,0,0,0);
      this.written=now;
    }
    this.margin=this.perVertexOverrides?Infinity:extent+32*2**-23*(extent+Math.max(...this.shape)+1);
    return this.flush();
  }
  private flush(){
    const tex=this.uniform.value;
    let bytes=0;
    if(this.first)bytes=this.pixels.byteLength;
    else if(this.dirty.size){
      // Count this publication once. Three clears the queue only on upload,
      // so fold any undrawn edits into the same per-row spans.
      for(const range of this.dirty.values())bytes+=4*range.count;
      for(const range of tex.updateRanges)this.markDirty(range.start,range.count);
      tex.clearUpdateRanges();
      for(const range of this.dirty.values())tex.addUpdateRange(range.start,range.count);
      tex.needsUpdate=true;
    }
    if(this.reuseSpans)for(const range of this.dirty.values())this.spans.push(range);
    this.dirty.clear();
    return bytes;
  }
  dispose(){
    for(const f of [...this.followers.values()])f.release();
    for(const restore of this.materials.values())restore();
    this.uniform.value.dispose();
    if(this.depth){this.depth.dispose();this.sheet.customDepthMaterial=undefined;}
    const g=this.sheet.geometry;
    releaseLookup(g);g.deleteAttribute('nativeBase');
    for(const name of ['position','normal'])g.getAttribute(name).needsUpdate=true;
  }
}
