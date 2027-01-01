import * as THREE from 'three';
import {nativeRayBlocks,runSize} from './nativeRayBlocks.ts';
import type {NativeDisplacement} from './nativeDisplacement.ts';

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

type Sheet={
  index:THREE.BufferAttribute; version:number; rest:THREE.BufferAttribute; pose:number;
  since:number; views:THREE.Frustum[]; margin:number; boxes?:Float32Array; extent:number;
  draw?:THREE.BufferGeometry|null;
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
}

/** Draw-only indices. The scene keeps the original geometry for editing,
 * probes, face ids and picking. No changed camera ever waits on a repack. */
export class NativeDrawRanges {
  private readonly sheets=new WeakMap<THREE.BufferGeometry,Sheet>();
  private next=0;
  private select(mesh:THREE.Mesh,views:THREE.Matrix4[],atlas:NativeDisplacement|undefined,now:number){
    const source=mesh.geometry,index=source.index;
    if(!index||index.count<150000||source.drawRange.start||source.drawRange.count<index.count||source.groups.length||
       !(index.array instanceof Uint32Array||index.array instanceof Uint16Array))return;
    const pial=mesh.name==='source-surface:pial',follows=mesh.name==='source-surface:white'||mesh.userData.retainedCortex===true;
    if(!fixed.has(mesh.name)&&!follows&&!pial&&!mesh.userData.retainedFaces)return;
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
    const draw=sheet.draw;
    if(draw){
      draw.attributes=source.attributes;
      draw.boundingSphere=source.boundingSphere;
      draw.boundingBox=source.boundingBox;
    }
    return draw;
  }

  render(scene:THREE.Scene,camera:THREE.Camera,atlas:NativeDisplacement|undefined,draw:()=>void){
    const now=performance.now(),restore:[THREE.Mesh,THREE.BufferGeometry][]=[];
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
      }
      if(object instanceof THREE.Mesh&&object.userData.sourceSurface&&object.geometry.index?.count>=150000)meshes.push(object);
    });
    if(!supported)return draw();
    try{
      for(const mesh of meshes){
        mesh.updateWorldMatrix(true,false);
        const geometry=this.select(mesh,views,atlas,now);
        if(geometry){restore.push([mesh,mesh.geometry]);mesh.geometry=geometry;}
      }
      draw();
    }finally{
      for(const [mesh,source] of restore)mesh.geometry=source;
    }
  }
}
