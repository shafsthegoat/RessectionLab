import {Matrix4,Quaternion,Vector3} from 'three';
import {restingPen} from './hands-position.ts';
import type {HandSample} from './hand-stream';
import type {HandSlot,HandsFrame} from './hands-protocol';
import type {SurgicalPose} from './surgical-types';
import type {Point3} from './viewer/coordinates';

export const gripSource='bare-hand';
const slots=['left','right'] as const;
const lossMs=100, closeMs=80, drawWaitMs=250;
type Callbacks={
  hover(slot:HandSlot,tool:string|undefined):void;
  grip(slot:HandSlot,tool:string|undefined,point?:Point3):void;
  sample(row:HandSample):void;
};
type Hand={
  tile?:string;
  opened?:boolean;
  closingAt?:number;
  tool?:string;
  readyAt?:number;
  measured?:SurgicalPose;
  sent?:HandSample;
};

function observe(points:Point3[]){
  if(points.length!==21 || !points.every(p=>p.every(Number.isFinite)))return;
  const at=(i:number)=>new Vector3(...points[i]);
  // Palm axes use the knuckles, so bending a fingertip can't roll the tool.
  const y=at(9).sub(at(0)), palm=y.length();
  const x=at(5).sub(at(17)).projectOnPlane(y);
  if(!palm || x.length()<.1*palm)return;
  x.normalize(); y.normalize();
  const basis=new Matrix4().makeBasis(x,y,x.clone().cross(y));
  const pose:SurgicalPose={
    position:at(4).lerp(at(8),.5).toArray(),
    quaternion:new Quaternion().setFromRotationMatrix(basis).normalize().toArray(),
  };
  return {pose,ratio:at(4).distanceTo(at(8))/palm};
}

// Bound each measured increment inside the direct stream's 4 mm / 20° guard.
// Discard excess travel so a still hand never unwinds a backlog of movement.
function advance(sent:HandSample,previous:SurgicalPose,current:SurgicalPose):SurgicalPose|undefined {
  const move=new Vector3(...current.position).sub(new Vector3(...previous.position));
  const turn=new Quaternion(...current.quaternion).multiply(new Quaternion(...previous.quaternion).invert());
  const angle=turn.angleTo(new Quaternion());
  if(move.length()>35 || angle>Math.PI/3)return; // Discontinuous tracking.
  return {
    position:new Vector3(...sent.position).add(move.clampLength(0,3)).toArray(),
    quaternion:new Quaternion().rotateTowards(turn,Math.PI/12).multiply(new Quaternion(...sent.quaternion)).normalize().toArray(),
  };
}

export class HandsGrip {
  private callbacks:Callbacks;
  private hands:Record<HandSlot,Hand>={left:{},right:{}};
  private at=-Infinity;
  private scale?:number;
  private camera?:string|null;
  private timer?:ReturnType<typeof setTimeout>;
  private seq=0;

  constructor(callbacks:Callbacks){this.callbacks=callbacks;}
  held(slot:HandSlot){return this.hands[slot].tool;}

  startReady(slot:HandSlot){
    const hand=this.hands[slot];
    if(hand.tool)hand.readyAt??=performance.now();
  }

  receipt({source,slot,seq,status}:Pick<HandSample,'source'|'slot'|'seq'>&{status:string}){
    const hand=this.hands[slot];
    if(source!==gripSource || !hand?.sent || hand.sent.seq!==seq)return;
    if(['anchored','steered','unchanged','stroke-pending'].includes(status))return;
    // Insertion can finish one render before the page sees the new tool.
    if(status==='not-visible' && hand.sent.kind==='take' &&
       hand.readyAt!==undefined && performance.now()-hand.readyAt<drawWaitMs){
      hand.sent=undefined;
      return;
    }
    this.cancel(slot);
  }

  cancel(slot?:HandSlot){
    const now=Math.max(this.at,performance.now());
    if(slot)return this.release(slot,now);
    clearTimeout(this.timer);
    for(const side of slots)this.release(side,now);
  }

  private release(slot:HandSlot,inputAt:number){
    const hand=this.hands[slot];
    if(!hand.tile && !hand.tool)return;
    this.hands[slot]={};
    // Reset before dispatch because receipts are synchronous.
    if(hand.sent)this.send(slot,'end',hand.sent,inputAt);
    if(hand.tile)this.callbacks.hover(slot,undefined);
    if(hand.tool)this.callbacks.grip(slot,undefined);
  }

  private send(slot:HandSlot,kind:HandSample['kind'],pose:SurgicalPose,inputAt=this.at){
    const row:HandSample={
      v:2,kind,slot,seq:++this.seq,source:gripSource,inputAt,tMs:Math.max(0,inputAt),
      position:pose.position,quaternion:pose.quaternion,active:false,jawOpeningMm:null,
      ...(kind==='take'?{frame:'desk',scale:this.scale,mapping:'direct',speedMmPerSecond:15}:{}),
    };
    if(kind!=='end')this.hands[slot].sent=row;
    this.callbacks.sample(row);
  }

  process(frame:HandsFrame|null,hit?:(point:Point3)=>string|undefined){
    if(!frame || frame.error || frame.replaying ||
        frame.calibration.step!=='check' || frame.calibration.state!=='passed')return this.cancel();
    // Same acquisition epoch as the socket bridge, independent of delivery jitter.
    const at=frame.acquisitionAt??(frame.epochMs-performance.timeOrigin), age=performance.now()-at;
    if(!Number.isFinite(at) || age < -1 || age>lossMs || at<=this.at)return this.cancel();
    if(at-this.at>lossMs || frame.scale!==this.scale || frame.camera!==this.camera)this.cancel();
    this.at=at;
    this.camera=frame.camera;
    this.scale=frame.scale;
    clearTimeout(this.timer);
    for(const slot of slots){
      const hand=this.hands[slot];
      const found=frame.hands.find(h=>h.slot===slot && h.confidence>=.5);
      const pen=frame.pens[slot],center=frame.calibration.center;
      const reading=found && (!pen||center&&restingPen(pen,center)) && observe(found.landmarks);
      if(!reading){this.release(slot,at);continue;}
      const {pose,ratio}=reading;
      if(hand.tool){
        if(ratio>.40){this.release(slot,at);continue;}
        if(hand.readyAt===undefined)continue;
        // Neutral is the first observed pose after insertion, never a queued reach.
        const next=hand.sent ? advance(hand.sent,hand.measured!,pose) : pose;
        if(!next){this.release(slot,at);continue;}
        hand.measured=pose;
        this.send(slot,hand.sent?'sample':'take',next);
        continue;
      }
      const tile=hit?.(pose.position);
      if(tile!==hand.tile){
        hand.tile=tile;
        hand.opened=false;
        hand.closingAt=undefined;
        this.callbacks.hover(slot,tile);
      }
      if(!tile)continue;
      // Use the tracker's pinch hysteresis but require a fresh open on this tile.
      if(ratio>.40)hand.opened=true;
      if(!hand.opened || ratio>=.25){hand.closingAt=undefined;continue;}
      hand.closingAt??=at;
      if(at-hand.closingAt<closeMs)continue;
      hand.tool=tile;
      hand.tile=undefined;
      this.callbacks.hover(slot,undefined);
      this.callbacks.grip(slot,tile,pose.position);
    }
    if(slots.some(slot=>this.hands[slot].tool || this.hands[slot].tile))
      this.timer=setTimeout(()=>this.cancel(),Math.max(0,at+lossMs-performance.now()));
  }
}
