import {HandsGrip,gripSource} from './hands-grip.ts';
import {adjustDesk,pickupPose,registerDesk,restingPen,type PlaneOffsets,type WorkArea} from './hands-position.ts';
import {emptyStation,publishStation,toolsParked,type Pen,type Carrier,type Mounted} from './hands-routing.ts';
import {trayHit} from './viewer/handsTray.ts';
import type {HandSlot,HandsFrame} from './hands-protocol';
import type {SurgicalController} from './use-surgical';
import type {Point3} from './viewer/coordinates';

const sides=['left','right'] as const;
export const markers=['A','B'] as const;
export const penSlot=(frame:HandsFrame,pen:Pen)=>sides.find(slot=>frame.pens[slot]?.pen===pen);
export function usable(frame:HandsFrame|null):frame is HandsFrame{
  if(!frame||frame.error||frame.replaying||!frame.calibration.center||
      frame.calibration.step!=='check'||frame.calibration.state!=='passed')return false;
  const age=Date.now()-frame.epochMs;
  return age>=-1&&age<=120;
}
export function operating(c:SurgicalController){
  const s=c.sandbox;
  return !!c.view && s.native && s.status.run==='running' && !s.pausing && !s.ending && !s.resetting &&
    s.mode==='operate' && !c.pending && !c.preview;
}

type OwnerMap=Partial<Record<HandSlot,Mounted>>;
// Switching to Sandbox and back must not move the paper. Retain only the
// committed mapping for this window's last episode, never tool ownership.
const registrations=new WeakMap<Window,{episode:string;camera:HandsFrame['camera'];date?:string;area:WorkArea}>();
type Port={
  win:Window; controller:()=>SurgicalController; latest:()=>HandsFrame|null;
  assign:(pen:Pen,id:string)=>void; changed:()=>void;
};

/** Lives for one opened, calibrated episode. A marker assignment can wait
 * for a wrist. Only a completed native placement grants that marker input. */
export class HandsOperation {
  private port:Port;
  private abort=new AbortController();
  private grip:HandsGrip;
  private residents:OwnerMap={};
  frozen=false;
  planeParked=false;
  private seen:Partial<Record<Pen,number>>={};
  private keyIndex=-1;
  private disposed=false;
  private place:typeof pickupPose;
  private beforeEdit?:WorkArea;
  private readonly episode?:string;
  private readonly camera?:HandsFrame['camera'];
  private readonly calibrationDate?:string;
  readonly state=emptyStation();
  readonly pending:OwnerMap={};
  readonly cutAt:Partial<Record<HandSlot,number>>={};
  readonly movingAt:Partial<Record<HandSlot,number>>={};
  // Display only. Never use this grace period for placement or steering.
  readonly visibleAt:Partial<Record<HandSlot,number>>={};
  readonly waiting:Partial<Record<Pen,string>>={};
  readonly failed:Partial<Record<Carrier,HandSlot>>={};
  target:Pen='A';
  private notice='';
  private noticeUntil=Infinity;
  get message(){return performance.now()<this.noticeUntil?this.notice:'';}
  private set message(value:string){this.notice=value;this.noticeUntil=Infinity;}

  private retained(pen:Pen,reason:string){
    this.message='Pen '+pen+' stays connected. '+reason;
    this.noticeUntil=performance.now()+3000;
    this.emit();
  }

  constructor(port:Port,place=pickupPose){
    this.port=port;this.place=place;
    const {win}=port,options={signal:this.abort.signal};
    this.grip=new HandsGrip({
      hover:(_,id)=>{if(this.state.tray && this.keyIndex<0){this.state.hover=id;this.emit();}},
      grip:(slot,id,point)=>{
        if(!id){
          if(this.pending[slot]?.carrier===gripSource)this.cancelJob(slot);
          if(this.state.mounts[slot]?.carrier===gripSource)this.release(slot);
          this.emit();return;
        }
        const frame=port.latest();
        if(!point||!this.state.tray||!usable(frame)||!operating(port.controller()))return this.grip.cancel(slot);
        this.state.tray=false;this.state.hover=undefined;
        void this.equip(slot,{carrier:gripSource,instrument:id},frame,point);
      },
      sample:detail=>win.dispatchEvent(new CustomEvent('sandbox-hand-sample',{detail})),
    });
    win.addEventListener('sandbox-hand-receipt',e=>{
      const detail=(e as CustomEvent).detail;
      this.grip.receipt(detail);
      const slot=detail.slot as HandSlot;
      if(detail.status==='steered' && this.state.mounts[slot])this.movingAt[slot]=performance.now();
    },options);
    win.document.addEventListener('surgical-episode-removal',event=>{
      const {episodeId,removed}=(event as CustomEvent).detail;
      if(episodeId!==port.controller().episode?.episodeId)return;
      for(const {slot,cells,subSamples} of removed){
        const side=slot as HandSlot;
        if(this.state.mounts[side]?.instrument==='scalpel' && (cells>0||subSamples>0)){
          this.cutAt[side]=performance.now();
        }
      }
    },options);
    win.addEventListener('sandbox-hands',e=>this.frame((e as CustomEvent).detail),options);
    win.addEventListener('hands-tray-hover',e=>{
      if(!this.state.tray)return;
      this.keyIndex=-1;
      this.state.hover=(e as CustomEvent<string|undefined>).detail;
      this.emit();
    },options);
    win.addEventListener('hands-tray-pick',e=>{
      if(this.state.tray)this.choose(this.target,(e as CustomEvent<string>).detail);
    },options);
    win.addEventListener('hands-frozen',e=>{
      this.frozen=(e as CustomEvent<boolean>).detail;
      if(this.frozen)this.interrupt();else this.emit();
    },options);
    win.addEventListener('blur',()=>this.interrupt(),options);
    win.addEventListener('keydown',e=>{
      if(!this.state.tray||e.ctrlKey||e.metaKey||e.altKey||
         (e.target as Element|null)?.closest?.('input,select,textarea,[contenteditable=true]'))return;
      if(e.key==='Escape'){this.tray(false);return;}
      const catalog=port.controller().view?.catalog;
      if(!catalog?.length||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter'].includes(e.key))return;
      if(e.key==='Enter'&&this.keyIndex<0)return;
      e.preventDefault();
      if(e.key==='Enter'){if(catalog[this.keyIndex])this.choose(this.target,catalog[this.keyIndex].id);return;}
      const delta=e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:1;
      this.keyIndex=this.keyIndex<0?0:(this.keyIndex+delta+catalog.length)%catalog.length;
      this.state.hover=catalog[this.keyIndex].id;
      this.emit();
    },options);
    const initial=port.latest(),saved=registrations.get(win);
    this.episode=port.controller().episode?.episodeId;
    this.camera=initial?.camera;
    this.calibrationDate=initial?.calibration.date;
    if(initial)this.state.area=registerDesk(initial,saved && saved.episode===this.episode &&
      saved.camera===this.camera && saved.date===this.calibrationDate?saved.area:undefined);
    publishStation(win,this.state);
  }
  private emit(){
    if(this.disposed)return;
    publishStation(this.port.win,this.state);
    this.port.changed();
  }
  private cancelJob(slot:HandSlot){
    if(!this.pending[slot])return;
    delete this.pending[slot];
    this.port.controller().sandbox.cancelBring(slot,performance.now(),'Pickup interrupted');
  }
  private release(slot:HandSlot){
    delete this.state.mounts[slot];
    delete this.cutAt[slot];
    this.stopInput(slot);
  }
  private stopInput(slot:HandSlot){
    delete this.movingAt[slot];
    delete this.visibleAt[slot];
    this.port.win.document.dispatchEvent(new CustomEvent('hands-park',{detail:{slot}}));
  }
  interrupt(){
    this.grip.cancel();
    for(const slot of sides)this.cancelJob(slot);
    for(const pen of markers)delete this.waiting[pen];
    this.state.tray=false;this.state.hover=undefined;
    this.emit();
  }
  dispose(){
    this.disposed=true;
    const area=this.beforeEdit??this.state.area;
    if(area && this.episode && this.camera)registrations.set(this.port.win,
      {area,episode:this.episode,camera:this.camera,date:this.calibrationDate});
    this.abort.abort();this.interrupt();
    for(const slot of sides)if(this.state.mounts[slot])this.release(slot);
    publishStation(this.port.win);
  }
  showTracking(enabled:boolean){
    this.state.showTracking=enabled;
    this.emit();
  }
  tray(open:boolean,pen=this.target){
    if(this.state.editingPlane)return;
    this.target=pen;
    this.state.tray=open;
    this.keyIndex=-1;
    this.state.hover=undefined;
    this.message='';
    if(open){
      this.grip.cancel();
      for(const slot of sides)this.cancelJob(slot);
      this.port.win.document.dispatchEvent(new CustomEvent('hands-park'));
    }
    this.emit();
  }
  editPlane(){
    const frame=this.port.latest(),s=this.port.controller().sandbox;
    if(!this.state.area || this.state.editingPlane || this.state.tray || !frame || frame.error ||
        frame.recording || frame.replaying || frame.calibration.state!=='passed')return;
    for(const slot of sides){
      const hand=s.handState(slot);
      if(hand?.grip || hand?.held || this.pending[slot] || s.handBusy(slot)){
        this.message=hand?.grip || hand?.held?'Release the hold before moving the plane.':
          'Wait for the tool change to finish.';
        this.emit();return;
      }
    }
    // Stop every input source before publishing a different pose. Keep the
    // actual instruments still, even if the pens move while using the panel.
    this.beforeEdit=this.state.area;
    this.state.editingPlane=true;
    this.message='';
    for(const slot of sides)this.release(slot);
    this.interrupt();
  }
  previewPlane(offsets:PlaneOffsets){
    if(!this.beforeEdit || !this.state.area)return;
    this.state.area=adjustDesk(this.state.area,offsets);
    this.emit();
  }
  finishPlane(apply:boolean){
    if(!this.beforeEdit)return;
    if(!apply)this.state.area=this.beforeEdit;
    this.beforeEdit=undefined;
    this.state.editingPlane=false;
    this.planeParked=markers.some(pen=>this.resting(pen));
    this.emit();
  }
  resting(pen:Pen){
    return !!this.state.resting[pen] || sides.some(slot=>this.residents[slot]?.carrier===pen &&
      !this.state.mounts[slot] && this.port.controller().sandbox.handState(slot)?.inserted);
  }
  bladeSlot(pen:Pen){
    const slot=sides.find(side=>this.residents[side]?.carrier===pen && this.residents[side]?.instrument==='scalpel');
    if(!slot || this.pending[slot])return;
    const hand=this.port.controller().sandbox.handState(slot);
    if(hand?.inserted && hand.instrument==='scalpel')return slot;
  }
  withdraw(pen:Pen){
    // A missing marker must not strand a blade under load. Only the actual
    // resident tool can withdraw, never a visual copy or a pending pickup.
    const c=this.port.controller(),slot=this.bladeSlot(pen);
    if(!slot||this.frozen||toolsParked(this.state)||!operating(c)||c.sandbox.handBusy(slot))return;
    const hand=c.sandbox.handState(slot);
    if(!hand||hand.grip||hand.held)return;
    this.park(pen);
    c.runEpisodeControl({kind:'withdraw',slot},performance.now());
  }
  park(pen:Pen){
    const slot=sides.find(side=>this.state.mounts[side]?.carrier===pen);
    const hand=slot&&this.port.controller().sandbox.handState(slot);
    if(hand?.grip||hand?.held){
      this.message='Release the hold before setting down the pen.';
      this.emit();return;
    }
    delete this.waiting[pen];
    delete this.failed[pen];
    for(const slot of sides){
      if(this.pending[slot]?.carrier===pen)this.cancelJob(slot);
      if(this.state.mounts[slot]?.carrier===pen)this.release(slot);
    }
    this.message='';this.emit();
  }
  choose(pen:Pen,id:string){
    const c=this.port.controller();
    if(this.frozen||this.state.editingPlane||!c.view||!c.view.catalog.some(t=>t.id===id)||!operating(c))return;
    const slot=sides.find(slot=>this.residents[slot]?.carrier===pen);
    const hand=slot&&c.sandbox.handState(slot);
    if(hand?.grip||hand?.held){
      this.message='Release the hold before changing tools.';
      this.emit();return;
    }
    // Reposition is an immediate request. Never drop a working pen to queue
    // placement at some later pose after a missed marker or a wrist switch.
    const mounted=slot&&this.state.mounts[slot];
    if(slot&&mounted?.carrier===pen&&mounted.instrument===id&&hand?.inserted&&hand.instrument===id){
      this.state.tray=false;this.state.hover=undefined;
      const frame=this.port.latest(),pose=frame?.pens[slot];
      if(!usable(frame)||pose?.pen!==pen||restingPen(pose,frame.calibration.center!)||!this.port.win.document.hasFocus()){
        this.stopInput(slot);
        return this.retained(pen,'Show the pen in your '+slot+' hand and lift clear to reposition.');
      }
      this.seen[pen]=frame.epochMs;
      void this.equip(slot,mounted,frame,pose.position,pose.quaternion);
      return;
    }
    this.park(pen);
    this.target=pen;
    this.state.tray=false;this.state.hover=undefined;
    this.port.assign(pen,id);
    this.waiting[pen]=id;
    this.tryPen(pen,this.port.latest());
    this.emit();
  }
  private tryPen(pen:Pen,frame:HandsFrame|null){
    const id=this.waiting[pen];
    if(!id||!usable(frame)||this.frozen||this.state.tray||!this.port.win.document.hasFocus())return;
    const slot=penSlot(frame,pen),pose=slot&&frame.pens[slot];
    if(!slot||!pose||restingPen(pose,frame.calibration.center!))return;
    if(!operating(this.port.controller()))return;
    delete this.waiting[pen];
    this.seen[pen]=frame.epochMs;
    const job:Mounted={carrier:pen,instrument:id};
    void this.equip(slot,job,frame,pose.position,pose.quaternion);
  }
  private async equip(slot:HandSlot,job:Mounted,frame:HandsFrame,point:Point3,rotation?:[number,number,number,number]){
    const c=this.port.controller(),s=c.sandbox;
    const {carrier,instrument}=job;
    const fail=(message:string)=>{
      this.message=message;
      if(carrier===gripSource)this.grip.cancel(slot);
      this.emit();
    };
    delete this.failed[carrier];
    if(this.pending[slot]||s.handBusy(slot))return fail('Wait for the current tool change to finish.');
    const previous=this.residents[slot],hand=s.handState(slot);
    const other=slot==='left'?'right':'left';
    if(carrier!==gripSource && this.residents[other]?.carrier===carrier && s.handState(other)?.inserted)
      return fail('Lift pen '+carrier+' with your '+other+' hand to pick up its tool.');
    if(carrier!==gripSource && this.grip.held(slot))this.grip.cancel(slot);
    if(hand?.grip||hand?.held)return fail('Release the hold before changing tools.');
    this.state.area??=registerDesk(frame);
    const destination=this.place(frame,point,rotation,this.state.area);
    if(!destination)return fail('Keep the tip in view and try placing again.');
    const copy=hand?.inserted && previous && previous.instrument===hand.instrument &&
      previous.carrier!==gripSource && previous.carrier!==carrier?
      {pen:previous.carrier,pose:{instrument:hand.instrument,position:hand.position,quaternion:hand.quaternion}}:null;
    this.planeParked=false;
    this.pending[slot]=job;
    this.message='';
    const reposition=this.state.mounts[slot]===job;
    this.release(slot);
    c.selectSlot(slot);
    this.emit();
    let ok=false,unchanged='';
    try{ok=await s.equipHandsTool(slot,instrument,destination,performance.now(),reason=>{unchanged=reason;});}
    catch(error){this.message=error instanceof Error?error.message:'Tool placement failed.';}
    if(this.disposed||this.pending[slot]!==job)return;
    delete this.pending[slot];
    const current=this.port.controller(),actual=current.sandbox.handState(slot);
    if(copy && (!actual?.inserted||actual.instrument!==copy.pose.instrument||ok))this.state.resting[copy.pen]=copy.pose;
    if(!ok||!actual?.inserted||actual.instrument!==instrument){
      // Keep only an existing mount after a proven no-change refusal. Input
      // was cancelled for the entire attempt and needs a new neutral take.
      const latest=this.port.latest(),pose=latest?.pens[slot];
      if(unchanged&&reposition&&carrier!==gripSource&&actual?.inserted&&actual.instrument===instrument&&
          !actual.active&&!actual.held&&!actual.grip&&operating(current)&&this.port.win.document.hasFocus()&&
          usable(latest)&&pose?.pen===carrier&&!restingPen(pose,latest.calibration.center!)){
        this.state.mounts[slot]=job;
        return this.retained(carrier,unchanged);
      }
      this.failed[carrier]=slot;
      return fail(this.message);
    }
    this.residents[slot]=job;
    this.state.mounts[slot]=job;
    if(carrier===gripSource)this.grip.startReady(slot);
    else delete this.state.resting[carrier];
    this.emit();
  }
  private frame(frame:HandsFrame|null){
    if(this.state.editingPlane){
      if(frame && !frame.error && !frame.replaying && !frame.recording && frame.calibration.state==='passed' &&
          this.state.area?.scale===frame.scale)return;
      this.finishPlane(false);
    }
    if(!frame||frame.error||frame.replaying||frame.calibration.state!=='passed'){
      if(this.state.tray||Object.keys(this.waiting).length||sides.some(slot=>this.pending[slot]||this.grip.held(slot)))
        this.interrupt();
      return;
    }
    const c=this.port.controller();
    if(this.frozen||!this.port.win.document.hasFocus()||!operating(c)){
      this.grip.cancel();return;
    }
    if(!this.state.area || this.state.area.scale!==frame.scale){
      const previous=this.state.area;
      this.state.area=registerDesk(frame,previous);
      if(previous){
        // A scale edit must never sweep an attached blade to a new depth.
        for(const slot of sides){this.cancelJob(slot);this.release(slot);}
        this.grip.cancel();
        this.message='Scale changed. Lift the pen and equip its tool again.';
      }
      if(this.state.area!==previous)this.emit();
    }
    for(const slot of sides){
      const pen=frame.pens[slot];
      if(pen && frame.calibration.center && this.state.mounts[slot]?.carrier===pen.pen &&
          !restingPen(pen,frame.calibration.center))this.visibleAt[slot]=performance.now();
      const job=this.pending[slot];
      if(!job||job.carrier===gripSource)continue;
      const pose=frame.pens[slot];
      if(pose?.pen===job.carrier&&frame.calibration.center&&!restingPen(pose,frame.calibration.center)){
        this.seen[job.carrier]=frame.epochMs;
      }else if(pose||frame.epochMs-(this.seen[job.carrier]??0)>120){
        this.cancelJob(slot);
        this.message='Pickup stopped. Show the pen and place it again.';
        this.emit();
      }
    }
    for(const pen of markers)this.tryPen(pen,frame);
    const center=frame.calibration.center;
    const catalog=this.state.tray&&c.view&&c.view.catalog;
    if(frame.recording){this.grip.cancel();return;}
    this.grip.process(frame,center&&catalog?(p=>trayHit(catalog,center,p)):undefined);
  }
}
