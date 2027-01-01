import * as THREE from 'three';
import {tipGapMm} from '../hands-feedback.ts';
import {deskMapping} from '../desk-mapping.mjs';
import {registerDesk,restingPen,type WorkArea} from '../hands-position.ts';
import {skeleton} from './handSkeleton.ts';
import type {HandSlot,HandsFrame} from '../hands-protocol';
import type {SurgicalPose,SurgicalView} from '../surgical-types';
import {markedScalpel,stationState,trackingVisible,type StationState,type Pen} from '../hands-routing.ts';
import {HandsTray,floatingInstrument} from './handsTray.ts';
import type {Point3} from './coordinates';

const up = new THREE.Vector3(0,1,0);
const axis = new THREE.Vector3();
const projected = new THREE.Vector3();
const scratch = new THREE.Object3D();
type Registration = {slot:HandSlot; desk?:ReturnType<typeof deskMapping>; target?:SurgicalPose};
type Drawn = Map<string,{group:THREE.Group;instrument?:string}>;
const sides = ['left','right'] as const;
const fadeMs=230;
const remaining=(elapsed:number)=>THREE.MathUtils.clamp((fadeMs-elapsed)/(fadeMs-120),0,1);

// A 50 mm grid and two marks in paper coordinates. The dark border keeps
// the pivot and the far edge readable over bright tissue and the white rim.
function planeGuides(){
  const common={transparent:true,depthTest:false,depthWrite:false,toneMapped:false};
  const lines:number[]=[];
  for(const x of [-.25,0,.25])lines.push(x,-.5,0,x,.5,0);
  for(const y of [-1/6,1/6])lines.push(-.5,y,0,.5,y,0);
  const grid=new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position',
    new THREE.Float32BufferAttribute(lines,3)),new THREE.LineBasicMaterial({...common,color:0xffffff,opacity:.38}));
  grid.renderOrder=59.1;
  function marks(border:number,color:number,order:number){
    const pivot=new THREE.Shape();
    pivot.absarc(0,0,4+border,0,2*Math.PI);
    const top=new THREE.Shape();
    const width=9+border;
    top.moveTo(-width,69);
    top.lineTo(0,75+border);
    top.lineTo(width,69);
    top.lineTo(width,65-border);
    top.lineTo(0,71-border);
    top.lineTo(-width,65-border);
    const geometry=new THREE.ShapeGeometry([pivot,top]).scale(1/200,1/150,1);
    const mesh=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({...common,color,side:THREE.DoubleSide,opacity:.98}));
    mesh.material.forceSinglePass=true;
    mesh.renderOrder=order;
    return mesh;
  }
  return [grid,marks(1.5,0x172026,59.2),marks(0,0x7cdcbc,59.3)];
}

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
  behind.material.opacity=.08;
  const rim=new THREE.LineSegments(edges,new THREE.LineBasicMaterial({...common,color:0xffffff,opacity:.8}));
  const hidden=new THREE.LineSegments(edges,new THREE.LineDashedMaterial({...common,color:0xe5ebef,
    depthFunc:THREE.GreaterDepth,opacity:.78,dashSize:.035,gapSize:.025}));
  hidden.computeLineDistances();
  const guides=planeGuides();
  const parts=[fill,behind,rim,hidden,...guides];
  fill.renderOrder=behind.renderOrder=58;
  rim.renderOrder=hidden.renderOrder=59;
  for(const part of parts){
    part.raycast=()=>{};
    group.add(part);
  }
  for(const part of guides)part.visible=false;
  const origin=new THREE.Vector3(),x=new THREE.Vector3(),y=new THREE.Vector3(),normal=new THREE.Vector3();
  function place(desk:ReturnType<typeof deskMapping>,[cx,cy]:Point3,editing=false,scalpel=false){
    fill.visible=behind.visible=editing||!scalpel;
    if(guides[0].visible!==editing){
      for(const part of guides)part.visible=editing;
      fill.material.opacity=editing ? .22 : .15;
      behind.material.opacity=editing ? .22 : .08;
    }
    origin.set(...desk.point([cx,cy,0]));
    x.set(...desk.point([cx+100,cy,0])).sub(origin).multiplyScalar(2);
    y.set(...desk.point([cx,cy+75,0])).sub(origin).multiplyScalar(2);
    normal.crossVectors(x,y).normalize();
    group.matrix.makeBasis(x,y,normal).setPosition(origin);
    group.matrixWorldNeedsUpdate=true;
    group.visible=true;
  }
  function dispose(){
    for(const part of parts)part.material.dispose();
    sheet.dispose();edges.dispose();
    for(const part of guides)part.geometry.dispose();
  }
  return {group,guides,place,dispose};
}

// Display bands in simulator newtons. No ring for an unknown reading.
export function loadColour(n?:number) {
  return n==null || !Number.isFinite(n) || n<0 ? null : n<.005 ? 0x80c8ef : n<.1 ? 0xf9c462 : 0xff695f;
}

/** Physical desk positions only. A landmark never changes the realized instrument. */
export class HandOverlay {
  readonly group = new THREE.Group();
  readonly board=workArea();
  readonly tray=new HandsTray();
  station?:StationState;
  private resting=new Map<Pen,ReturnType<typeof floatingInstrument>&{id:string}>();
  /** Whether any of it is drawn. Hands, pens and traces fade on the clock, without a new sample. */
  get drawn(){
    let any=false;
    this.group.traverseVisible(o=>{any||=(o as THREE.Mesh).isMesh||(o as THREE.Line).isLine||(o as THREE.Points).isPoints||(o as THREE.Sprite).isSprite;});
    return any;
  }
  private recent:Partial<Record<HandSlot,{at:number;opacity:number;wrist:Point3}>>={};
  private sightings:Partial<Record<HandSlot,{at:number;pen:Pen;desk:WorkArea['desk']}>>={};
  private preview?:WorkArea;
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
    this.group.add(this.board.group,this.tray.group);
    for(const side of sides)this.group.add(...this.hands[side].parts);
  }

  bind(win:Window, invalidate:()=>void, pane?:()=>HTMLElement|undefined) {
    const options={signal:this.events.signal};
    const mode=()=>{
      const state=win.document.documentElement.dataset.handsMode;
      this.enabled=!!state;
      this.hideAtTip=state!=='show';
      if(!state) { this.frame=null; this.registers={}; this.resetDisplay(); this.group.visible=false; }
      invalidate();
    };
    mode();
    win.addEventListener('sandbox-hands-mode',mode,options);
    const update=()=>{
      this.station=stationState(win);
      if(!this.station){this.resetDisplay();}
      invalidate();
    };
    update();
    win.addEventListener('hands-station',update,options);
    // Inspect the actual submitted guides and live cursor. A faded trace
    // is never a current tip, even if the last registration survives.
    win.addEventListener('hands-preview-probe',event=>{
      const {slot,reply}=(event as CustomEvent).detail;
      if(!this.group.visible||!this.board.group.visible||!sides.includes(slot))return;
      const cursor=this.hands[slot as HandSlot].cursor;
      reply({paper:new THREE.Vector3().setFromMatrixPosition(this.board.group.matrix).toArray(),
        tip:cursor.visible?cursor.position.toArray():null});
    },options);
    const pointAtTray=(event:PointerEvent)=>{
      const click=event.type==='pointerdown';
      const field=pane?.();
      if(!this.enabled||!this.station?.tray||!this.tray.group.visible||!field||
        (click&&event.button!==0)||!field.contains(event.target as Node))return;
      if(click){event.stopImmediatePropagation();event.preventDefault();}
      if(!this.lastCamera)return;
      const r=field.getBoundingClientRect(),ray=new THREE.Raycaster();
      ray.setFromCamera(new THREE.Vector2(2*(event.clientX-r.left)/r.width-1,1-2*(event.clientY-r.top)/r.height),this.lastCamera);
      const id=this.tray.pick(ray);
      if(click){
        if(id)win.dispatchEvent(new CustomEvent('hands-tray-pick',{detail:id}));
      }else if(id!==this.station.hover)win.dispatchEvent(new CustomEvent('hands-tray-hover',{detail:id}));
    };
    win.addEventListener('pointerdown',pointAtTray,{...options,capture:true});
    win.addEventListener('pointermove',pointAtTray,{...options,passive:true});
    win.addEventListener('sandbox-hands',event=>{
      if(!this.enabled)return;
      const next=(event as CustomEvent<HandsFrame|null>).detail;
      if(!next||next.error||next.camera!==this.frame?.camera||next.scale!==this.frame?.scale||
          next.calibration.date!==this.frame?.calibration.date||next.calibration.state!=='passed'){
        this.registers={};this.resetDisplay();
      }
      this.frame=next;
      invalidate();
    },options);
    win.addEventListener('sandbox-hand-registration',event=>{
      if(!this.enabled)return;
      const detail=(event as CustomEvent<Registration>).detail;
      if(!detail.desk){
        delete this.registers[detail.slot];
      }
      else this.registers[detail.slot]=detail;
      invalidate();
    },options);
  }

  private lastCamera?:THREE.PerspectiveCamera;
  private resetDisplay(){
    this.preview=undefined;this.recent={};this.sightings={};
    for(const hand of Object.values(this.hands))hand.hide();
    this.tray.group.visible=this.board.group.visible=false;
    for(const item of this.resting.values())item.dispose();
    this.resting.clear();
  }

  private showResting(view?:SurgicalView){
    for(const pen of ['A','B'] as const){
      const saved=this.station?.resting[pen];
      let item=this.resting.get(pen);
      if(item && (!saved||saved.instrument!==item.id)){
        item.dispose();this.resting.delete(pen);item=undefined;
      }
      if(!saved||!view)continue;
      if(!item){
        const tool=view.catalog.find(t=>t.id===saved.instrument);
        if(!tool)continue;
        const assembly=view.nativeWorldV1?.assembliesV1?.find(row=>row.instrument===tool.id);
        item={id:tool.id,...floatingInstrument(assembly?{...tool,assembly}:tool)};
        this.resting.set(pen,item);
        this.group.add(item.group);
      }
      item.group.position.set(...saved.position);
      item.group.quaternion.set(...saved.quaternion);
    }
  }

  private drawCursors(camera:THREE.PerspectiveCamera,frame:HandsFrame,desk:WorkArea['desk'],neutral:Point3,now:number,drawn:Drawn){
    const fresh=now-frame.epochMs<=120;
    for(const side of sides){
      // The mounted hand already has one gap marker on its request.
      if(this.station?.mounts?.[side] && drawn.get(side)?.group.visible){delete this.sightings[side];continue;}
      const marker=fresh && frame.pens[side];
      const {cursor,trace,fadeTrace}=this.hands[side];
      const last=this.sightings[side];
      if(marker){
        if(restingPen(marker,neutral)){delete this.sightings[side];continue;}
        cursor.position.set(...desk.point(marker.position));
        this.sightings[side]={at:frame.epochMs,pen:marker.pen,desk};
      }else{
        // No extrapolation. Never retain a pen that changed wrists, or
        // project a previous sighting through a different registration.
        const other=side==='left'?'right':'left';
        if(!last || last.desk!==desk || now-last.at>=fadeMs || frame.pens[other]?.pen===last.pen){
          delete this.sightings[side];continue;
        }
        trace.position.copy(cursor.position);
        fadeTrace(.8*Math.min(1,(fadeMs-(now-last.at))/(fadeMs-60)));
      }
      const mark=marker?cursor:trace;
      const depth=-projected.copy(mark.position).applyMatrix4(camera.matrixWorldInverse).z;
      if(depth<=0)continue;
      mark.visible=true;
      mark.quaternion.copy(camera.quaternion);
      mark.scale.setScalar(depth*Math.tan(camera.fov*Math.PI/360)*.021);
    }
  }

  draw(camera:THREE.PerspectiveCamera, target:THREE.Vector3, drawn:Drawn, active:boolean,
       loads?:Record<string,{reactionN?:number}>, _selected?:string, view?:SurgicalView) {
    this.bothHandsEpochMs=null;
    this.board.group.visible=false;
    this.tray.group.visible=false;
    this.lastCamera=camera;
    const frame=this.frame;
    this.group.visible=this.enabled && active;
    if(!this.group.visible)return;
    camera.updateMatrixWorld();
    const now=Date.now();
    const age=frame?now-frame.epochMs:Infinity;
    const trayOpen=this.station?.tray && !!view;
    const scalpel=!trayOpen && markedScalpel(this.station);
    if(this.resting.size || this.station?.resting.A || this.station?.resting.B)this.showResting(view);
    const tips:THREE.Vector3[]=[];
    for(const side of sides){
      const {joints,bones,cursor,trace,material}=this.hands[side];
      cursor.visible=trace.visible=false;
      // Fade a briefly missed mesh at its last position. Display only, never
      // fed back into input, grip confidence or completed-frame measurements.
      const last=this.recent[side];
      const elapsed=last?now-last.at:Infinity;
      // A new single-hand observation on top of the previous wrist can
      // change handedness. Do not draw a second, stale skeleton over it.
      const sole=frame?.hands.length===1 && age<=120 ? frame.hands[0]:undefined;
      const swapped=last && sole && sole.slot!==side &&
        Math.hypot(sole.landmarks[0][0]-last.wrist[0],sole.landmarks[0][1]-last.wrist[1])<30;
      if(frame && last && !swapped && elapsed<fadeMs && frame.calibration.state==='passed'){
        material.opacity=last.opacity*remaining(elapsed);
      }else joints.visible=bones.visible=false;
      const tip=drawn.get(side)?.group;
      const ring=this.hands[side].ring;
      ring.visible=false;
      if(tip?.visible&&!tip.userData.parked){
        const depth=-projected.copy(tip.position).applyMatrix4(camera.matrixWorldInverse).z;
        if(depth<=0)continue;
        if(this.hideAtTip&&!trayOpen)tips.push(tip.position.clone().project(camera));
        const mount=this.station?.mounts?.[side],pen=frame?.pens?.[side];
        const target=this.registers[side]?.target;
        if(target && frame && !frame.error && age>=-1 && age<=120 && !trayOpen &&
            (!mount || mount.carrier==='bare-hand'||pen?.pen===mount.carrier) &&
            tip.position.distanceToSquared(projected.set(...target.position))>tipGapMm**2){
          const requestDepth=-projected.applyMatrix4(camera.matrixWorldInverse).z;
          if(requestDepth>0){
            cursor.position.set(...target.position);
            cursor.quaternion.copy(camera.quaternion);
            cursor.scale.setScalar(requestDepth*Math.tan(camera.fov*Math.PI/360)*.014);
            cursor.visible=true;
          }
        }
        const colour=loadColour(loads?.[side]?.reactionN);
        if(colour!==null){
          ring.visible=true;
          ring.material.color.setHex(colour);
          ring.position.copy(tip.position);ring.quaternion.copy(camera.quaternion);
          ring.scale.setScalar(depth*Math.tan(camera.fov*Math.PI/360)*.032);
        }
      }
    }
    // Load and the requested tip remain visible with the skeleton hidden.
    // An explicit display choice wins, except when handling the tray or plane.
    if(!trackingVisible(frame,this.station)){
      this.recent={};this.sightings={};
      for(const hand of Object.values(this.hands))hand.bones.visible=hand.joints.visible=false;
      return;
    }
    for(const side of sides)this.hands[side].setTips(tips);
    if(!frame || frame.error || age< -1 || age>1200){
      this.sightings={};
      this.group.visible=sides.some(side=>this.hands[side].ring.visible);
      return;
    }
    // The tray alone follows the camera. Neither wrist owns the desk.
    const neutral=frame.calibration.center;
    const unit:[number,number,number,number]=[0,0,0,1];
    const current={position:camera.position.toArray(),target:target.toArray(),up:camera.up.toArray()};
    // A preview may draw before the calibrated controls mount. Freeze it too.
    if(!this.station?.area && neutral && !frame.error && this.preview?.scale!==frame.scale){
      this.preview=registerDesk(frame,this.preview,{camera:current});
    }
    const desk=this.station?.area?.desk??this.preview?.desk;
    const height=2*camera.position.distanceTo(target)*Math.tan(camera.fov*Math.PI/360);
    const trayDesk=trayOpen && neutral && height>0 ? deskMapping(
      {position:neutral,quaternion:unit,scale:Math.max(200/camera.aspect,150)/(.92*height)},
      {position:target.toArray(),quaternion:unit},current):undefined;
    if(neutral && desk && !frame.error && frame.calibration.state==='passed' &&
        (frame.calibration.step==='volume'||frame.calibration.step==='check')){
      if(trayOpen && trayDesk){
        const catalog=view.catalog.map(tool=>{
          const assembly=view.nativeWorldV1?.assembliesV1?.find(row=>row.instrument===tool.id);
          return assembly?{...tool,assembly}:tool;
        });
        this.tray.draw(catalog,trayDesk,neutral,this.station?.hover);
      }else this.board.place(desk,neutral,this.station?.editingPlane||!!this.station?.area?.original?.site,scalpel);
    }
    if(desk && neutral && this.board.group.visible)this.drawCursors(camera,frame,desk,neutral,now,drawn);
    else this.sightings={};
    if(age>120){
      this.group.visible=this.board.group.visible||this.tray.group.visible||!!this.resting.size||
        sides.some(side=>this.hands[side].ring.visible||this.hands[side].joints.visible);
      return;
    }
    for(const {slot,landmarks,confidence} of frame.hands){
      const transform=trayDesk??desk;
      if(!transform)continue;
      const {joints,bones,points,material}=this.hands[slot];
      const opacity=(.62+.34*confidence)*(scalpel && this.hideAtTip ? .55 : 1),previous=this.recent[slot];
      // Restore contrast over a few observations. One isolated detection
      // after a dropout cannot flash a full-brightness hand onto the field.
      const dt=previous && frame.epochMs>=previous.at ? frame.epochMs-previous.at : Infinity;
      const start=(previous?.opacity??0)*remaining(dt);
      material.opacity=opacity+(start-opacity)*Math.exp(-Math.min(dt,33)/65);
      this.recent[slot]={at:frame.epochMs,opacity:material.opacity,wrist:landmarks[0]};
      let count=0,links=0;
      const clear=(p:THREE.Vector3,q?:THREE.Vector3)=>{
        if(!tips.length)return true;
        const a=projected.copy(p).project(camera), b=q?axis.copy(q).project(camera):a;
        // Omit only geometry entirely inside a tip's blank center. Longer
        // segments crossing the boundary are feathered per pixel.
        return tips.every(t=>Math.hypot((t.x-a.x)*camera.aspect,t.y-a.y)>.045 ||
          Math.hypot((t.x-b.x)*camera.aspect,t.y-b.y)>.045);
      };
      for(let i=0;i<21;i++){
        const [x,y,z]=landmarks[i];
        const p=points[i].set(...transform.point([x,y,trayOpen?0:z]));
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
        scratch.scale.set(1,length,1);
        scratch.updateMatrix();bones.setMatrixAt(links++,scratch.matrix);
      }
      joints.count=count;bones.count=links;
      joints.visible=count>0;bones.visible=links>0;
      joints.instanceMatrix.needsUpdate=bones.instanceMatrix.needsUpdate=true;
    }
    if(sides.every(side=>this.hands[side].joints.visible&&frame.hands.some(h=>h.slot===side)))this.bothHandsEpochMs=frame.epochMs;
  }
  dispose(){
    this.events.abort();this.group.removeFromParent();
    this.resetDisplay();this.tray.dispose();this.board.dispose();
    for(const hand of Object.values(this.hands))hand.dispose();
  }
}
