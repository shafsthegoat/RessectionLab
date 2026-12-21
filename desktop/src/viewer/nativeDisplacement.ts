import * as THREE from 'three';
import type {MaterialWallPose} from './materialBoundaryDisplay.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import {patchInterior,type NativeCorticalMotion} from './nativeCorticalMotion.ts';
import {NativeWallFilms} from './cavityWallFinish.ts';
import {useReference} from './referencePaths.ts';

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
type Cube={at:number;x:number;y:number;z:number;refs:number;runs:CubeRun[]};
type Binding={cubes:Map<number,Cube>;lookup:Float32Array;geometry:THREE.BufferGeometry};
// Only the picker, inspection and liquid floor need CPU coordinates of
// interior tiles. Resolve each at most once for the current publication.
const readers=new WeakMap<THREE.BufferGeometry,(offsetsOnly:boolean)=>number>();
const tileAtlases=new WeakMap<THREE.BufferGeometry,NativeDisplacement>();
export function nativeTileAtlas(g:THREE.BufferGeometry){return tileAtlases.get(g);}
let nextReadStamp=0;
export function syncNativeTile(g:THREE.BufferGeometry,offsetsOnly=false){return readers.get(g)?.(offsetsOnly);}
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
    const lookup=new Float32Array(n*3);
    for(let i=0;i<n;i++){lookup[3*i]=-(1+2*i);lookup[3*i+2]=2+2*i;}
    g.setAttribute('nativeLookup',new THREE.BufferAttribute(lookup,3));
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
      if(!sheet&&this.films){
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
    material.customProgramCacheKey=()=>base+'/native-displacement-v2/'+sheet+'/'+!!this.films;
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
  releaseCoat(material:THREE.Material){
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
  sheetRows(g:THREE.BufferGeometry,changed?:ArrayLike<number>){
    const p=g.getAttribute('position'),n=g.getAttribute('normal'),rest=g.getAttribute('nativeBase'),lookup=g.getAttribute('nativeLookup');
    for(let j=0;j<(changed?.length??p.count);j++){
      const i=changed?changed[j]:j,at=lookup.getZ(i)-1;
      this.write(at,p.getX(i)-rest.getX(i),p.getY(i)-rest.getY(i),p.getZ(i)-rest.getZ(i),1);
      this.write(at+1,n.getX(i),n.getY(i),n.getZ(i),1);
    }
  }
  private cubeKey(x:number,y:number,z:number){
    return ((x+1)*(this.shape[1]+2)+y+1)*(this.shape[2]+2)+z+1;
  }
  private bindCube(x:number,y:number,z:number,held:Map<number,Cube>){
    const k=this.cubeKey(x,y,z);
    let cube=this.cubes.get(k);
    if(!cube)this.cubes.set(k,cube={x,y,z,refs:0,at:this.allocate(8),runs:[]});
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
  wall(mesh:THREE.Mesh,tile?:MaterialBandResult){
    const g=mesh.geometry;
    if(this.bindings.has(g))return;
    this.install(mesh.material as THREE.Material,false);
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
    let extent=0;
    for(const {at,x,y,z} of this.cubes.values()){
      const corners=field?.cube(x,y,z);
      for(let i=0;i<8;i++){
        const c=corners?.[i]??zero;
        extent=Math.max(extent,Math.abs(c.x),Math.abs(c.y),Math.abs(c.z));
        this.write(at+i,c.x,c.y,c.z,1);
      }
    }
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
        const x=point.x,y=point.y,z=point.z;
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
    for(const restore of this.materials.values())restore();
    this.uniform.value.dispose();
    if(this.depth){this.depth.dispose();this.sheet.customDepthMaterial=undefined;}
    const g=this.sheet.geometry;
    g.deleteAttribute('nativeLookup');g.deleteAttribute('nativeBase');
    for(const name of ['position','normal'])g.getAttribute(name).needsUpdate=true;
  }
}
