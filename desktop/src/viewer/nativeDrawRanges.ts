import * as THREE from 'three';
import {nativeRayBlocks,runSize} from './nativeRayBlocks.ts';
import type {NativeDisplacement} from './nativeDisplacement.ts';
import {useReference} from './referencePaths.ts';
import {hiddenIn,isBoneCover,type BoneCover,type View} from './boneCover.ts';

// A block rejected by both the eye and the lamp cannot contribute to a
// visible sample or to a shadow. Keep touching boxes and the original order.
function retainedIndices(boxes:Float32Array, index:Uint32Array|Uint16Array, frusta:THREE.Frustum[], margin:number) {
  const box=new THREE.Box3(), runs:number[]=[];
  let count=0;
  for(let i=0,b=0;i<index.length;i+=runSize,b+=6){
    box.min.fromArray(boxes,b);box.max.fromArray(boxes,b+3);
    box.expandByScalar(margin);
    if(!frusta.some(f=>f.intersectsBox(box)))continue;
    const end=Math.min(index.length,i+runSize);
    if(runs[runs.length-1]===i)runs[runs.length-1]=end;
    else runs.push(i,end);
    count+=end-i;
  }
  if(count===index.length)return index;
  const result=new Uint32Array(count);
  for(let i=0,j=0;i<runs.length;i+=2){
    result.set(index.subarray(runs[i],runs[i+1]),j);
    j+=runs[i+1]-runs[i];
  }
  return result;
}

/** One index with the eye's blocks, then the lamp's: those in its frustum and not behind the bone. */
type Seen={revision:number; cast:boolean; margin:number; geometry:THREE.BufferGeometry; eye:number; lamp:number};
function seenIndices(boxes:Float32Array,index:Uint32Array|Uint16Array,frusta:THREE.Frustum[],views:(View|undefined)[],world:THREE.Matrix4,margin:number){
  const box=new THREE.Box3(),places=views.map(v=>v&&new THREE.Matrix4().multiplyMatrices(v.matrix,world));
  const kept=frusta.map((frustum,n)=>{
    const view=views[n],runs:number[]=[];
    for(let i=0,b=0;i<index.length;i+=runSize,b+=6){
      box.min.fromArray(boxes,b);box.max.fromArray(boxes,b+3);
      box.expandByScalar(margin);
      if(!frustum.intersectsBox(box)||view&&hiddenIn(view,places[n]!,boxes,b,margin))continue;
      runs.push(i,Math.min(index.length,i+runSize));
    }
    return runs;
  });
  const counts=kept.map(runs=>{let n=0;for(let i=0;i<runs.length;i+=2)n+=runs[i+1]-runs[i];return n;});
  const result=new Uint32Array(counts.reduce((a,b)=>a+b,0));
  let at=0;
  for(const runs of kept)for(let i=0;i<runs.length;i+=2){result.set(index.subarray(runs[i],runs[i+1]),at);at+=runs[i+1]-runs[i];}
  return {result,counts};
}

/** The bone flap is drawn first, so that what it covers fails the depth test before it is shaded.
 * Order decides the picture where two surfaces share a depth. Skin, scalp walls, dura and the
 * fixed bone do share theirs with their neighbours and keep their turn; the flap's bone does not. */
export const drawnFirst=(mesh:THREE.Mesh)=>/^source-retained-flap:skull/.test(mesh.name)&&
  mesh.renderOrder===0&&![mesh.material].flat().some(m=>m.transparent);

type Sheet={
  index:THREE.BufferAttribute; version:number; rest:THREE.BufferAttribute; pose:number;
  since:number; views:THREE.Frustum[]; margin:number; boxes?:Float32Array; extent:number;
  draw?:THREE.BufferGeometry|null; seen?:Seen;
};
const fixed=new Set(['skin','skullOuter','skullInner'].flatMap(name=>['source-fixed:'+name,'source-surface:'+name]));
// Orbit controls still change the low bits of a stationary camera. Compare
// normalized planes to the ones used to pack the index, never to the last
// frame. A point inside [-R,R]^3 can change its signed distance by at most
// |delta d| + R * ||delta n||_1. Keep 3/4 of the extra voxel as slack.
function withinPadding(sheet:Sheet,views:THREE.Frustum[]){
  const r=sheet.extent+sheet.margin;
  return views.length===sheet.views.length&&views.every((view,i)=>view.planes.every((p,j)=>{
    const q=sheet.views[i].planes[j],a=p.normal,b=q.normal;
    return Math.abs(p.constant-q.constant)+r*(Math.abs(a.x-b.x)+Math.abs(a.y-b.y)+Math.abs(a.z-b.z))<.25;
  }));
}
function release(sheet:Sheet){
  // The source owns the vertex buffers. Only the compact index is ours.
  if(sheet.draw){sheet.draw.attributes={};sheet.draw.dispose();}
  sheet.draw=undefined;
  releaseSeen(sheet);
}
function releaseSeen(sheet:Sheet){
  if(sheet.seen){sheet.seen.geometry.attributes={};sheet.seen.geometry.dispose();}
  sheet.seen=undefined;
}

/** Draw-only indices. The scene keeps the original geometry for editing,
 * probes, face ids and picking. No changed camera ever waits on a repack. */
export class NativeDrawRanges {
  private readonly sheets=new WeakMap<THREE.BufferGeometry,Sheet>();
  private next=0;
  private select(mesh:THREE.Mesh,views:THREE.Matrix4[],atlas:NativeDisplacement|undefined,now:number,cover?:BoneCover):THREE.BufferGeometry|Seen|null|undefined{
    const source=mesh.geometry,index=source.index;
    if(!index||index.count<150000||source.drawRange.start||source.drawRange.count<index.count||source.groups.length||
       !(index.array instanceof Uint32Array||index.array instanceof Uint16Array))return;
    const pial=mesh.name==='source-surface:pial',follows=mesh.name==='source-surface:white'||mesh.userData.retainedCortex===true;
    if(!fixed.has(mesh.name)&&mesh.name!=='source-vessels:unknown'&&!follows&&!pial&&!mesh.userData.retainedFaces)return;
    if(source.hasAttribute('nativeLookup')&&(!atlas||!follows&&!pial))return;
    const margin=pial?atlas?.sheetMargin:follows?atlas?.margin:mesh.userData.headMargin?.()??0;
    if(margin===undefined||!Number.isFinite(margin))return;
    const rest=source.getAttribute(pial?'nativeBase':'position');
    if(!(rest instanceof THREE.BufferAttribute)||!(rest.array instanceof Float32Array)||rest.itemSize!==3)return;
    const projections=views.map(m=>new THREE.Frustum().setFromProjectionMatrix(m.clone().multiply(mesh.matrixWorld)));
    let sheet=this.sheets.get(source);
    if(!sheet){
      sheet={index,version:index.version,rest,pose:rest.version,since:now,views:projections,margin:Math.ceil(margin),extent:1};
      this.sheets.set(source,sheet);
      const dispose=()=>{
        release(sheet!);
        this.sheets.delete(source);
        source.removeEventListener('dispose',dispose);
      };
      source.addEventListener('dispose',dispose);
    }
    const edited=sheet.index!==index||sheet.version!==index.version||sheet.rest!==rest||sheet.pose!==rest.version;
    if(edited||sheet.margin<margin||!withinPadding(sheet,projections)){
      release(sheet);
      if(edited)sheet.boxes=undefined;
      Object.assign(sheet,{index,version:index.version,rest,pose:rest.version,since:now,views:projections,margin:Math.ceil(margin)});
    }
    if(sheet.draw===undefined&&now-sheet.since>=250&&now>=this.next){
      this.next=now+30;
      if(!sheet.boxes){
        sheet.boxes=nativeRayBlocks(rest.array,index.array);
        sheet.extent=0;
        for(const x of sheet.boxes)sheet.extent=Math.max(sheet.extent,Math.abs(x));
      }
      sheet.views=projections;
      // One extra voxel for projection and texture arithmetic.
      const kept=retainedIndices(sheet.boxes,index.array,projections,sheet.margin+1);
      sheet.draw=kept===index.array?null:new THREE.BufferGeometry().setIndex(new THREE.BufferAttribute(kept,1));
    }
    if(cover?.revision&&sheet.boxes){
      const cast=mesh.castShadow&&views.length>1;
      // A sheet that has moved farther than its boxes allow is drawn in full at once.
      if(sheet.seen&&(sheet.seen.revision!==cover.revision||sheet.seen.cast!==cast||sheet.seen.margin<margin))releaseSeen(sheet);
      if(!sheet.seen&&sheet.draw!==undefined&&now>=this.next){
        this.next=now+30;
        const reach=Math.ceil(margin);   // as far as it stands now: less than the draw list's once it has settled
        const both=cast?projections:projections.slice(0,1);
        const {result,counts}=seenIndices(sheet.boxes,index.array,both,[cover.eye,cast?cover.lamp:undefined],mesh.matrixWorld,reach+1);
        sheet.seen={revision:cover.revision,cast,margin:reach,eye:counts[0],lamp:counts[1]??0,
          geometry:new THREE.BufferGeometry().setIndex(new THREE.BufferAttribute(result,1))};
      }
      if(sheet.seen){
        sheet.seen.geometry.attributes=source.attributes;
        sheet.seen.geometry.boundingSphere=source.boundingSphere;
        sheet.seen.geometry.boundingBox=source.boundingBox;
        return sheet.seen;
      }
    }else if(sheet.seen&&!cover?.revision)releaseSeen(sheet);
    const draw=sheet.draw;
    if(draw){
      draw.attributes=source.attributes;
      draw.boundingSphere=source.boundingSphere;
      draw.boundingBox=source.boundingBox;
    }
    return draw;
  }

  /** `cover`: what the bone hides; `probe` draws it alone once the view has been still, before the frame. */
  render(scene:THREE.Scene,camera:THREE.Camera,atlas:NativeDisplacement|undefined,draw:()=>void,cover?:BoneCover,size?:[number,number],probe?:()=>void){
    const now=performance.now(),restore:(()=>void)[]=[],near:THREE.Object3D[]=[],bones:THREE.Mesh[]=[];
    const ordered=!useReference('native-draw-order');
    let lamp:THREE.DirectionalLight|undefined;
    const project=(c:THREE.Camera)=>new THREE.Matrix4().multiplyMatrices(c.projectionMatrix,c.matrixWorldInverse);
    camera.updateWorldMatrix(true,false);
    const views=[project(camera)], meshes:THREE.Mesh[]=[];
    let supported=true;
    scene.traverseVisible(object=>{
      if(object instanceof THREE.Light&&object.castShadow){
        if(!(object instanceof THREE.DirectionalLight)){supported=false;return;}
        object.updateWorldMatrix(true,false);
        object.target.updateWorldMatrix(true,false);
        object.shadow.updateMatrices(object);
        views.push(project(object.shadow.camera));
        lamp=object;
      }
      if(object instanceof THREE.Mesh&&object.userData.sourceSurface&&object.geometry.index?.count>=150000)meshes.push(object);
      if(ordered&&object instanceof THREE.Mesh&&drawnFirst(object))near.push(object);
      if(cover&&object instanceof THREE.Mesh&&isBoneCover(object)){object.updateWorldMatrix(true,false);bones.push(object);}
    });
    scene.userData.boneCover=supported&&views.length<3?cover:undefined;
    if(!supported)return draw();
    if(scene.userData.boneCover){
      cover!.begin(bones,views,lamp,size![0],size![1],now);
      if(cover!.wants(now))probe!();
    }
    try{
      for(const object of near){restore.push(()=>{object.renderOrder=0;});object.renderOrder=-1;}
      for(const mesh of meshes){
        mesh.updateWorldMatrix(true,false);
        const drawn=this.select(mesh,views,atlas,now,scene.userData.boneCover);
        if(!drawn)continue;
        const {geometry,castShadow,onBeforeRender,onBeforeShadow,visible}=mesh;
        restore.push(()=>{Object.assign(mesh,{geometry,castShadow,visible,onBeforeRender,onBeforeShadow});});
        if(drawn instanceof THREE.BufferGeometry){mesh.geometry=drawn;continue;}
        const seen=drawn;
        mesh.geometry=seen.geometry;
        if(!seen.lamp)mesh.castShadow=false;
        if(!seen.eye&&!seen.lamp&&!mesh.children.length){mesh.visible=false;continue;}
        mesh.onBeforeRender=function(...a){onBeforeRender.apply(this,a);seen.geometry.setDrawRange(0,seen.eye);};
        mesh.onBeforeShadow=function(...a){onBeforeShadow.apply(this,a);seen.geometry.setDrawRange(seen.eye,seen.lamp);};
      }
      draw();
    }finally{
      for(const undo of restore)undo();
    }
  }
}
