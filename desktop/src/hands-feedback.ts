import type {HandSlot} from './hands-protocol';
import type {AcceptedPose,AcceptedSlotPose} from './surgical-state-stream';
import type {Point3} from './viewer/coordinates';

export const tipGapMm=1;
const cutTicks=8;
const warningSeconds=4/40; // Native InputAdmission::warnTicks at the Hands rate.
const words={
  'Waiting':'Waiting for a drawn tool pose.',
  'Withdrawn':'The tool is outside the field.',
  'Tracking lost':'Show the pen again or withdraw the tool.',
  'Delayed':'Simulation is behind. Lift the pen to recover.',
  'Cutting':'The blade is removing simulated tissue.',
  'Held by tissue':'Tissue is holding the tool back. Lift to ease the load.',
  'Blocked by tool':'Move the other instrument clear.',
  'Following':'The tip is moving with the pen.',
  'Still':'The tip is still.',
  'Moving':'The tip is moving.',
  'Apart':'The pen and tool tip are apart.',
} as const;
export type HandState=keyof typeof words;
export type Reading={state:HandState;sentence:string;revision?:number;gapMm?:number};
const distance=(a:Point3,b:Point3)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);

export function handReading(hand:AcceptedSlotPose|undefined,previous:AcceptedSlotPose|undefined,
    target:Point3|undefined,fresh:boolean,revision:number,lagS:number,cuts:readonly number[]=[]):Reading{
  const gapMm=target&&hand?distance(target,hand.position):undefined;
  const say=(state:HandState):Reading=>({state,sentence:words[state],revision,gapMm});
  if(!hand)return say('Waiting');
  if(!hand.inserted)return say('Withdrawn');
  if(lagS>=warningSeconds-1e-6)return say('Delayed');
  if(!fresh)return say('Tracking lost');
  if(cuts.some(cut=>revision>=cut && revision-cut<cutTicks))return say('Cutting');
  const prior=previous?.inserted && previous.instrument===hand.instrument ? previous.position : undefined;
  const moved=prior && distance(prior,hand.position)>1e-5;
  if(gapMm!==undefined && gapMm>tipGapMm){
    if(hand.instrumentTip||hand.instrumentShaft)return say('Blocked by tool');
    // A loaded spring can hold a stationary blade even on ticks that
    // did not clip a new increment. Only call it held with contact evidence.
    if(hand.contactLimited || (hand.contact && (hand.reactionN??0)>0))return say('Held by tissue');
    return say('Apart');
  }
  if(!prior)return say('Waiting');
  if(!moved)return say('Still');
  if(target && gapMm!==undefined && distance(prior,target)>gapMm)return say('Following');
  return say('Moving');
}

type Drawn={poseStateId?:string;poseRevision:number;slots?:Record<string,{instrument:string;visible:boolean}>};
type Sample={pose:AcceptedPose;previous?:AcceptedPose};
type PerHand<T>=Partial<Record<HandSlot,T>>;

/** Buffer accepted poses by revision. A receipt can only update a request.
 * A frame carrying the same episode, tool and revision owns the reading. */
export class DrawnHandFeedback{
  private poses=new Map<number,Sample>();
  private previous?:AcceptedPose;
  readonly targets:PerHand<Point3>={};
  /** The ticks in which the engine removed material, newest last. The engine runs ahead of the picture: a card that kept only the
   * newest one would lose sight of the cuts the drawn tick belongs to. */
  private cuts:PerHand<number[]>={};
  readonly readings:PerHand<Reading>={};
  clear(side:HandSlot){
    delete this.targets[side];delete this.cuts[side];delete this.readings[side];
  }
  cut(side:HandSlot,revision:number){
    const cuts=this.cuts[side]??=[];
    if(!cuts.includes(revision))cuts.push(revision);
    if(cuts.length>256)cuts.shift();
  }
  accept(pose:AcceptedPose){
    if(this.previous && (this.previous.loopId!==pose.loopId || this.previous.quantum>pose.quantum)){
      this.poses.clear();this.previous=undefined;
      for(const side of ['left','right'] as const)this.clear(side);
    }
    if(this.previous?.quantum===pose.quantum)return;
    this.poses.set(pose.quantum,{pose,previous:this.previous});
    this.previous=pose;
    if(this.poses.size>256)this.poses.delete(this.poses.keys().next().value!);
  }
  draw(frame:Drawn,side:HandSlot,instrument:string,fresh:boolean){
    const sample=this.poses.get(frame.poseRevision),tool=frame.slots?.[side];
    const exact=sample && frame.poseStateId?.startsWith('episode:'+sample.pose.loopId+':') &&
      tool?.instrument===instrument && sample.pose.slots[side]?.instrument===instrument;
    const hand=exact ? sample.pose.slots[side] : undefined;
    const reading=handReading(hand && (tool?.visible||!hand.inserted)?hand:undefined,
      sample?.previous?.slots[side],this.targets[side],fresh,frame.poseRevision,sample?.pose.lagS??0,this.cuts[side]);
    const changed=reading.state!==this.readings[side]?.state;
    this.readings[side]=reading;
    return changed;
  }
}
