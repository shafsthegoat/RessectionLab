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
    for(const side of sides)this.group.add(this.hands[side].bones,this.hands[side].joints,this.hands[side].ring);
  }

  bind(win:Window, invalidate:()=>void) {
    const options={signal:this.events.signal};
    const mode=()=>{
      const state=win.document.documentElement.dataset.handsMode;
      this.enabled=!!state;
      this.hideAtTip=state!=='show';
      if(!state) { this.frame=null; this.registers={}; this.group.visible=false; }
      invalidate();
    };
    mode();
    win.addEventListener('sandbox-hands-mode',mode,options);
    win.addEventListener('sandbox-hands',event=>{
      if(!this.enabled)return;
      this.frame=(event as CustomEvent<HandsFrame|null>).detail;
      if(!this.frame)this.registers={};
      invalidate();
    },options);
    win.addEventListener('sandbox-hand-registration',event=>{
      if(!this.enabled)return;
      const detail=(event as CustomEvent<Registration>).detail;
      if(!detail.desk)delete this.registers[detail.slot];
      else this.registers[detail.slot]=detail;
    },options);
  }

  ghost(slot:string, drawn:Drawn) {
    const request=this.registers[slot as HandSlot]?.target;
    const tip=drawn.get(slot)?.group;
    return this.enabled && request && tip?.visible && !tip.userData.parked &&
      tip.position.distanceToSquared(projected.set(...request.position))>1 ? request : null;
  }

  draw(camera:THREE.PerspectiveCamera, target:THREE.Vector3, drawn:Drawn, active:boolean, loads?:Record<string,{reactionN?:number}>) {
    this.bothHandsEpochMs=null;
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
    if(!frame || Date.now()-frame.epochMs>120){
      this.group.visible=sides.some(side=>this.hands[side].ring.visible);
      return;
    }
    // Without a pen, register the measured work area around the microscope focus.
    const neutral=frame.calibration.center;
    const unit:[number,number,number,number]=[0,0,0,1];
    const fallback=neutral && deskMapping({position:neutral,quaternion:unit,scale:frame.scale},
      {position:target.toArray(),quaternion:unit},
      {position:camera.position.toArray(),target:target.toArray(),up:camera.up.toArray()});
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
    for(const {bones,joints,material,ring} of Object.values(this.hands)){
      ring.geometry.dispose();ring.material.dispose();
      for(const mesh of [bones,joints]){mesh.dispose();mesh.geometry.dispose();}
      material.dispose();
    }
  }
}
