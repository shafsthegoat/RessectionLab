import * as THREE from 'three';
import type {deskMapping} from '../desk-mapping.mjs';
import {toolGroups} from '../sandbox.ts';
import type {SurgicalTool} from '../surgical-types';
import type {Point3} from './coordinates';
import {surgicalToolMesh} from './surgicalGeometry.ts';

/** A display copy, never a slot, shadow caster, or input to a tissue pick.
 * The caller places the tip. Local +Z is the working direction, as in POSE. */
export function floatingInstrument(tool:SurgicalTool){
  const assembly=tool.assembly;
  const jaw=assembly && 'defaultAperture' in assembly && typeof assembly.defaultAperture==='number'
    ?assembly.defaultAperture:tool.parameters?.jawOpeningMm?.default;
  const group=surgicalToolMesh(tool,{instrument:tool.id,position:[0,0,0],quaternion:[0,0,0,1],
    inserted:false,active:false,grip:[],parameters:{},jawOpeningMm:jaw});
  const materials=new Set<THREE.Material>(),geometries=new Set<THREE.BufferGeometry>();
  group.traverse(child=>{
    if(!(child instanceof THREE.Mesh))return;
    child.raycast=()=>{};
    child.castShadow=child.receiveShadow=false;
    materials.add(child.material);
    // operativeInstrument caches all static buffers by form across both
    // hands, the tray and the field. Only moving jaws belong to this copy.
    if(!group.userData.physicsContactGeometry || child.name==='instrument:jaws')geometries.add(child.geometry);
  });
  function dispose(){
    group.removeFromParent();
    for(const m of materials)m.dispose();
    for(const g of geometries)g.dispose();
    materials.clear();geometries.clear();
    group.clear();
  }
  return {group,dispose};
}

// Inset from the four printed crosses. Keep a short final row centred.
const width=192,height=144;
type Cells=readonly {x:number;y:number;w:number;h:number}[];
let lastLayout:Cells=[];
function layout(count:number):Cells{
  if(!count)return [];
  if(lastLayout.length===count)return lastLayout;
  const cols=Math.ceil(Math.sqrt(count/3)),rows=Math.ceil(count/cols),w=width/cols,h=height/rows;
  lastLayout=Array.from({length:count},(_,i)=>{
    const row=Math.floor(i/cols),across=Math.min(cols,count-row*cols);
    return {x:(i%cols-(across-1)/2)*w,y:((rows-1)/2-row)*h,w,h};
  });
  return lastLayout;
}
function at(catalog:readonly Pick<SurgicalTool,'id'>[],x:number,y:number):string|undefined{
  const index=layout(catalog.length).findIndex(c=>Math.abs(x-c.x)<c.w/2 && Math.abs(y-c.y)<c.h/2);
  return catalog[index]?.id;
}

/** Desk millimetres, including before the first draw. Pinch height is free. */
export function trayHit(catalog:readonly Pick<SurgicalTool,'id'>[],center:Point3,point:Point3){
  return at(catalog,point[0]-center[0],point[1]-center[1]);
}

/** The same short labels as the Sandbox tray, all on one texture. Hover
 * moves a separate rim so even very fast hand samples never repaint text. */
function labels(catalog:readonly SurgicalTool[],cells:Cells){
  if(typeof document==='undefined')return null;
  const canvas=document.createElement('canvas'),density=10;
  canvas.width=width*density;canvas.height=height*density;
  const ctx=canvas.getContext('2d');
  if(!ctx)return null;
  const names=new Map(toolGroups(catalog).flatMap(g=>g.tools.map(t=>[t.id,t.short] as const)));
  ctx.scale(density,density);ctx.translate(width/2,height/2);
  ctx.fillStyle='#0f1213';ctx.fillRect(-width/2,-height/2,width,height);
  ctx.textAlign='center';ctx.textBaseline='middle';
  cells.forEach(({x,y,w,h},i)=>{
    ctx.fillStyle='#465052';
    ctx.fillRect(x-w/2,-y-h/2,w,h);
    ctx.fillStyle='#151b1e';
    ctx.fillRect(x-w/2+.2,-y-h/2+.2,w-.4,h-.4);
    ctx.font='500 '+Math.min(4.2,.24*h)+'px system-ui, sans-serif';
    ctx.fillStyle='#eef3f3';
    ctx.fillText(names.get(catalog[i].id)??catalog[i].name,x,-y+.295*h,w*.92);
  });
  const texture=new THREE.CanvasTexture(canvas);
  texture.colorSpace=THREE.SRGBColorSpace;
  return texture;
}

function hoverRim(){
  const rim=new THREE.Shape();
  rim.moveTo(-.5,-.5);rim.lineTo(.5,-.5);rim.lineTo(.5,.5);rim.lineTo(-.5,.5);rim.closePath();
  const hole=new THREE.Path();
  hole.moveTo(-.487,-.46);hole.lineTo(-.487,.46);hole.lineTo(.487,.46);hole.lineTo(.487,-.46);hole.closePath();
  rim.holes.push(hole);
  return new THREE.Mesh(new THREE.ShapeGeometry(rim),new THREE.MeshBasicMaterial({
    color:0x7cdcbc,transparent:true,depthTest:false,depthWrite:false,toneMapped:false}));
}

/** The board rim draws at 59 and the fingers at 60. Replace depth only
 * inside the tray so the metal occludes itself even above nearer anatomy. */
export class HandsTray {
  readonly group=new THREE.Group();
  private face=new THREE.Mesh(new THREE.PlaneGeometry(width,height),new THREE.MeshBasicMaterial({
    transparent:true,depthFunc:THREE.AlwaysDepth,toneMapped:false,side:THREE.DoubleSide}));
  private rim=hoverRim();
  private catalog:readonly SurgicalTool[]=[];
  private cells:Cells=[];
  private models:ReturnType<typeof floatingInstrument>[]=[];
  private origin=new THREE.Vector3();
  private x=new THREE.Vector3();
  private y=new THREE.Vector3();
  private z=new THREE.Vector3();

  constructor(){
    this.group.name='Hands instrument tray';
    this.group.matrixAutoUpdate=this.group.visible=false;
    this.face.name='Instrument names';this.rim.name='Hovered instrument';
    this.face.material.forceSinglePass=true;
    this.face.renderOrder=59.1;this.rim.renderOrder=59.9;
    this.face.raycast=this.rim.raycast=()=>{};
    this.group.add(this.face,this.rim);
  }

  private install(catalog:readonly SurgicalTool[]){
    for(const model of this.models)model.dispose();
    this.catalog=catalog;
    this.cells=layout(catalog.length);
    this.face.material.map?.dispose();
    this.face.material.map=catalog.length?labels(catalog,this.cells):null;
    this.face.material.needsUpdate=true;
    this.models=catalog.map((tool,i)=>{
      const model=floatingInstrument(tool),{group}=model,{x,y,w,h}=this.cells[i];
      // Handle on the left, jaws across the short axis. Fit the entire
      // instrument without changing its proportions, leaving room below for text.
      group.quaternion.set(.5,.5,.5,.5);
      group.rotateZ(.24);
      group.traverse(child=>{
        if(!(child instanceof THREE.Mesh))return;
        child.material.transparent=true;
        child.renderOrder=59.5;
      });
      const bounds=new THREE.Box3().setFromObject(group),size=bounds.getSize(new THREE.Vector3());
      if(!bounds.isEmpty()){
        const middle=bounds.getCenter(new THREE.Vector3()),s=Math.min(.86*w/size.x,.49*h/size.y);
        group.scale.setScalar(s);
        group.position.set(x-s*middle.x,y+.16*h-s*middle.y,.2-s*bounds.min.z);
      }
      this.group.add(group);
      return model;
    });
  }

  draw(catalog:readonly SurgicalTool[],desk:ReturnType<typeof deskMapping>,center:Point3,hoverId?:string){
    if(this.catalog.length!==catalog.length||catalog.some((tool,i)=>{
      const old=this.catalog[i];
      return tool.id!==old.id||tool.assembly!==old.assembly||tool.name!==old.name;
    }))this.install(catalog);
    this.group.visible=!!catalog.length;
    if(!this.group.visible)return;
    const [cx,cy]=center,{origin,x,y,z}=this;
    origin.set(...desk.point([cx,cy,0]));
    x.set(...desk.point([cx+1,cy,0])).sub(origin);
    y.set(...desk.point([cx,cy+1,0])).sub(origin);
    z.set(...desk.point([cx,cy,1])).sub(origin);
    this.group.matrix.makeBasis(x,y,z).setPosition(origin);
    this.group.matrixWorldNeedsUpdate=true;
    const cell=this.cells[catalog.findIndex(tool=>tool.id===hoverId)];
    this.rim.visible=!!cell;
    if(cell){
      this.rim.position.set(cell.x,cell.y,0);
      this.rim.scale.set(cell.w,cell.h,1);
    }
  }

  readonly hit=trayHit;

  pick(raycaster:THREE.Raycaster){
    for(let node:THREE.Object3D|null=this.group;node;node=node.parent)if(!node.visible)return;
    this.group.updateWorldMatrix(true,false);
    const plane=new THREE.Plane(new THREE.Vector3(0,0,1)).applyMatrix4(this.group.matrixWorld);
    const point=raycaster.ray.intersectPlane(plane,new THREE.Vector3());
    if(!point)return;
    const distance=point.distanceTo(raycaster.ray.origin);
    if(distance<raycaster.near||distance>raycaster.far)return;
    const local=this.group.worldToLocal(point);
    return at(this.catalog,local.x,local.y);
  }

  dispose(){
    this.group.removeFromParent();
    this.group.visible=false;
    this.install([]);
    for(const mesh of [this.face,this.rim]){mesh.geometry.dispose();mesh.material.dispose();}
    this.group.clear();
  }
}
