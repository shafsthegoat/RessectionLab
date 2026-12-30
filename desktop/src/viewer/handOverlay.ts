import * as THREE from 'three';
import {deskMapping} from '../desk-mapping.mjs';
import type {HandSlot,HandsFrame} from '../hands-protocol';
import type {SurgicalPose} from '../surgical-types';
import type {Point3} from './coordinates';

const up = new THREE.Vector3(0,1,0);
const axis = new THREE.Vector3();
const projected = new THREE.Vector3();
const scratch = new THREE.Object3D();
type Registration = {slot:HandSlot; desk?:ReturnType<typeof deskMapping>; target?:SurgicalPose};
type Drawn = Map<string,{group:THREE.Group;instrument?:string}>;
const sides = ['left','right'] as const;

/** The four white crosses on the paper, in desk millimetres. Keep the paper
 * at z=0 even if the mean of the four tip measurements is slightly above it. */
function workArea(){
  const group=new THREE.Group();
  group.name='Printed work area (200 × 150 mm)';
  group.matrixAutoUpdate=false;
  group.visible=false;
  const sheet=new THREE.PlaneGeometry(1,1);
  const edges=new THREE.EdgesGeometry(sheet);
  const common={transparent:true,depthWrite:false,toneMapped:false};
  // Keep the outline legible where the desk passes behind opaque anatomy.
  // The nearer part is a little brighter and has a continuous edge.
  const fill=new THREE.Mesh(sheet,new THREE.MeshBasicMaterial({...common,color:0xf0f4f6,
    side:THREE.DoubleSide,opacity:.15}));
  fill.material.forceSinglePass=true;
  const behind=new THREE.Mesh(sheet,fill.material.clone());
  behind.material.depthFunc=THREE.GreaterDepth;
  behind.material.opacity=.045;
  const rim=new THREE.LineSegments(edges,new THREE.LineBasicMaterial({...common,color:0xffffff,opacity:.8}));
  const hidden=new THREE.LineSegments(edges,new THREE.LineDashedMaterial({...common,color:0xe5ebef,
    depthFunc:THREE.GreaterDepth,opacity:.48,dashSize:.035,gapSize:.025}));
  hidden.computeLineDistances();
  const parts=[fill,behind,rim,hidden];
  for(const part of parts){
    part.renderOrder=part.geometry===sheet?58:59;
    part.raycast=()=>{};
    group.add(part);
  }
  const origin=new THREE.Vector3(),x=new THREE.Vector3(),y=new THREE.Vector3(),normal=new THREE.Vector3();
  function place(desk:ReturnType<typeof deskMapping>,[cx,cy]:Point3){
    origin.set(...desk.point([cx,cy,0]));
    x.set(...desk.point([cx+100,cy,0])).sub(origin).multiplyScalar(2);
    y.set(...desk.point([cx,cy+75,0])).sub(origin).multiplyScalar(2);
    normal.crossVectors(x,y).normalize();
    group.matrix.makeBasis(x,y,normal).setPosition(origin);
    group.matrixWorldNeedsUpdate=true;
    group.visible=true;
  }
  function dispose(){
    sheet.dispose();edges.dispose();
    for(const part of parts)part.material.dispose();
  }
  return {group,place,dispose};
}

// Display bands in simulator newtons. No ring for an unknown reading.
export function loadColour(n?:number) {
  return n==null || !Number.isFinite(n) || n<0 ? null : n<.005 ? 0x80c8ef : n<.1 ? 0xf9c462 : 0xff695f;
}

function skeleton(side:HandSlot) {
  const material=new THREE.MeshBasicMaterial({color:side==='left'?0x86cde1:0xead3a9,
    transparent:true,opacity:.36,depthWrite:false,depthTest:false,toneMapped:false});
  const joints=new THREE.InstancedMesh(new THREE.SphereGeometry(1.25,10,7),material,21);
  const bones=new THREE.InstancedMesh(new THREE.CapsuleGeometry(.75,1,4,8),material,20);
  for(const mesh of [joints,bones]){
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.frustumCulled=false;
    mesh.renderOrder=60;
    mesh.visible=false;
  }
  const points=Array.from({length:21},()=>new THREE.Vector3());
  const ring=new THREE.Mesh(new THREE.RingGeometry(.81,1,40),
    new THREE.MeshBasicMaterial({depthWrite:false,depthTest:false,transparent:true,opacity:.88,toneMapped:false}));
  ring.renderOrder=61;
  ring.visible=false;
  return {joints,bones,points,material,ring};
}

/** Physical desk positions only. A landmark never changes the realized instrument. */
export class HandOverlay {
  readonly group = new THREE.Group();
  readonly board=workArea();
  readonly hands={left:skeleton('left'),right:skeleton('right')};
  frame:HandsFrame|null=null;
  // Timestamp only if both skeletons contributed geometry to this submission.
  bothHandsEpochMs:number|null=null;
  enabled=false;
  hideAtTip=true;
  registers:Partial<Record<HandSlot,Registration>>={};
  private events=new AbortController();

  constructor(){
    this.group.name='Tracked hands';
    this.group.visible=false;
    this.group.add(this.board.group);
    for(const side of sides)this.group.add(this.hands[side].bones,this.hands[side].joints,this.hands[side].ring);
  }

  bind(win:Window, invalidate:()=>void) {
    const options={signal:this.events.signal};
    const mode=()=>{
      const state=win.document.documentElement.dataset.handsMode;
      this.enabled=!!state;
      this.hideAtTip=state!=='show';
      if(!state) { this.frame=null; this.registers={}; this.group.visible=this.board.group.visible=false; }
      invalidate();
    };
    mode();
    win.addEventListener('sandbox-hands-mode',mode,options);
    win.addEventListener('sandbox-hands',event=>{
      if(!this.enabled)return;
      this.frame=(event as CustomEvent<HandsFrame|null>).detail;
      if(!this.frame){this.registers={};this.board.group.visible=false;}
      invalidate();
    },options);
    win.addEventListener('sandbox-hand-registration',event=>{
      if(!this.enabled)return;
      const detail=(event as CustomEvent<Registration>).detail;
      if(!detail.desk)delete this.registers[detail.slot];
      else this.registers[detail.slot]=detail;
      invalidate();
    },options);
  }

  ghost(slot:string, drawn:Drawn) {
    const request=this.registers[slot as HandSlot]?.target;
    const tip=drawn.get(slot)?.group;
    return this.enabled && request && tip?.visible && !tip.userData.parked &&
      tip.position.distanceToSquared(projected.set(...request.position))>1 ? request : null;
  }

  draw(camera:THREE.PerspectiveCamera, target:THREE.Vector3, drawn:Drawn, active:boolean,
       loads?:Record<string,{reactionN?:number}>, selected?:string) {
    this.bothHandsEpochMs=null;
    this.board.group.visible=false;
    const frame=this.frame;
    this.group.visible=this.enabled && active;
    if(!this.group.visible)return;
    camera.updateMatrixWorld();
    const tips:THREE.Vector3[]=[];
    for(const side of sides){
      const {joints,bones}=this.hands[side];
      joints.visible=bones.visible=false;
      const tip=drawn.get(side)?.group;
      const ring=this.hands[side].ring;
      ring.visible=false;
      if(tip?.visible&&!tip.userData.parked){
        tips.push(tip.position.clone().project(camera));
        const colour=loadColour(loads?.[side]?.reactionN);
        if(colour!==null){
          ring.visible=true;
          ring.material.color.setHex(colour);
          ring.position.copy(tip.position);ring.quaternion.copy(camera.quaternion);
          const depth=-projected.copy(tip.position).applyMatrix4(camera.matrixWorldInverse).z;
          ring.scale.setScalar(Math.max(.3,depth*Math.tan(camera.fov*Math.PI/360)*.032));
        }
      }
    }
    const age=frame?Date.now()-frame.epochMs:Infinity;
    if(!frame || age< -1 || age>120){
      this.group.visible=sides.some(side=>this.hands[side].ring.visible);
      return;
    }
    // Without a pen, register the measured work area around the microscope focus.
    const neutral=frame.calibration.center;
    const unit:[number,number,number,number]=[0,0,0,1];
    const fallback=neutral && deskMapping({position:neutral,quaternion:unit,scale:frame.scale},
      {position:target.toArray(),quaternion:unit},
      {position:camera.position.toArray(),target:target.toArray(),up:camera.up.toArray()});
    if(neutral && fallback && !frame.error && frame.calibration.state==='passed' &&
        (frame.calibration.step==='volume'||frame.calibration.step==='check')){
      // Takes can be independently clutched. Show one physical pen's exact
      // transform, never an average of two takes or a bare wrist's pinch.
      const preferred=selected==='left'?'left':'right';
      const pen=(slot:HandSlot)=>frame.pens[slot] && this.registers[slot]?.desk;
      this.board.place(pen(preferred)??pen(preferred==='left'?'right':'left')??fallback,neutral);
    }
    for(const {slot,landmarks,confidence} of frame.hands){
      const transform=this.registers[slot]?.desk??fallback;
      if(!transform)continue;
      const {joints,bones,points,material}=this.hands[slot];
      material.opacity=.12+.27*confidence;
      let count=0,links=0;
      const clear=(p:THREE.Vector3,q?:THREE.Vector3)=>{
        if(!this.hideAtTip)return true;
        const a=projected.copy(p).project(camera), b=q?axis.copy(q).project(camera):a;
        const dx=(b.x-a.x)*camera.aspect,dy=b.y-a.y;
        return tips.every(t=>{
          const x=(t.x-a.x)*camera.aspect,y=t.y-a.y;
          const u=Math.min(1,Math.max(0,(x*dx+y*dy)/(dx*dx+dy*dy||1)));
          return Math.hypot(x-u*dx,y-u*dy)>.09;
        });
      };
      for(let i=0;i<21;i++){
        const p=points[i].set(...transform.point(landmarks[i] as Point3));
        if(clear(p)){
          scratch.position.copy(p);scratch.scale.setScalar(1);scratch.quaternion.identity();
          scratch.updateMatrix();joints.setMatrixAt(count++,scratch.matrix);
        }
        if(i===0)continue;
        const parent=points[i%4===1?0:i-1];
        if(!clear(p,parent))continue;
        scratch.position.lerpVectors(p,parent,.5);
        const length=axis.subVectors(p,parent).length();
        if(length<1e-5)continue;
        scratch.quaternion.setFromUnitVectors(up,axis.normalize());
        scratch.scale.set(1,length/2.5,1);
        scratch.updateMatrix();bones.setMatrixAt(links++,scratch.matrix);
      }
      joints.count=count;bones.count=links;
      joints.visible=count>0;bones.visible=links>0;
      joints.instanceMatrix.needsUpdate=bones.instanceMatrix.needsUpdate=true;
    }
    if(sides.every(side=>this.hands[side].joints.visible))this.bothHandsEpochMs=frame.epochMs;
  }
  dispose(){
    this.events.abort();this.group.removeFromParent();
    this.board.dispose();
    for(const {bones,joints,material,ring} of Object.values(this.hands)){
      ring.geometry.dispose();ring.material.dispose();
      for(const mesh of [bones,joints]){mesh.dispose();mesh.geometry.dispose();}
      material.dispose();
    }
  }
}
