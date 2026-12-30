import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createPortal,flushSync} from 'react-dom';
import {microscopeBasis,projectToPane} from './live-manipulation';
import {bladeMotion,depthChipBox,depthChipPosition,depthCue,drawnTip,forceWords,latchContact,shaftAxis} from './sandbox';
import type {ContactLatch,DepthCue} from './sandbox';
import {depthRayBackMm,surfaceAlong,surfaceUnder,uncutBoneAlong} from './sandbox-probe';
import {BoreDepths,boreReading} from './bore-depth';
import type {SurgicalController} from './use-surgical';
import type {AcceptedPose,AcceptedSlotPose} from './surgical-state-stream';
/** How far behind a burr the ray to the uncut bone starts (mm): outside the head from the bottom of any bore. */
const boreRayBackMm=40;
import type {NativeAssembly} from './viewer/releasedInstruments';
import {lastStop,lastStopText,wordedKey} from './sandbox-touch';
import type {LastStop} from './sandbox-touch';
const fieldElement=()=>typeof document==='undefined'?null:document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');

type Reading={cue:DepthCue;tip:[number,number]|null;engine?:{id:string;revision:number;inputSeq:number};of?:string};
const noReading:Reading={cue:depthCue({inserted:false,contact:false,aboveMm:null}),tip:null};

/** Probe only the displayed field. A surface in front of the tip in the camera view makes a positive
 * shaft distance ambiguous. Neither the number nor a marker pointing through tissue is shown then. */
function readDepth(slot:string,hand:Pick<AcceptedSlotPose,'position'|'quaternion'|'contact'|'contactLimited'|'stiffForceN'>,native:boolean,assembly?:NativeAssembly,burrFace=0):Reading{
  const axis=shaftAxis(hand),origin=hand.position.map((v,i)=>v-axis[i]*depthRayBackMm);
  const hit=surfaceAlong(origin,axis);
  // Keep the same visible-surface ray, but measure along it from a closed
  // cutter's distal face. The pose can be at the middle of the cutter.
  const tube=assembly?.flatTube;
  const face=tube&&!tube.openBore&&tube.end[0]===0&&tube.end[1]===0&&tube.end[2]>=tube.start[2]?tube.end[2]:burrFace;
  let aboveMm=hit?hit.distance-depthRayBackMm-face:null;
  let tip:Reading['tip']=null;
  const field=fieldElement();
  if(field?.dataset.steerProjection){
    const projection=JSON.parse(field.dataset.steerProjection),basis=microscopeBasis(projection),rect=field.getBoundingClientRect();
    const drawn=native&&field.dataset.toolTips?JSON.parse(field.dataset.toolTips)[slot]:undefined;
    const at=drawnTip(drawn,basis&&projectToPane(basis,hand.position,projection.verticalFovDeg,rect.width,rect.height),rect.width,rect.height);
    if(at){
      tip=[rect.left+at[0],rect.top+at[1]];
      const front=native&&surfaceUnder(...tip);
      const away=(p:readonly number[])=>Math.hypot(...p.map((v,i)=>v-projection.position[i]));
      if(front&&away(front)<away(hand.position)-1){
        tip=null;
        aboveMm=null;
      }
    }
  }
  return {tip,cue:depthCue({inserted:true,contact:hand.contact,contactLimited:hand.contactLimited,aboveMm,
    trustInside:!!hit?.material,exact:hand.stiffForceN!==undefined})};
}

/** Legacy non-native episodes have no frame join. Retain their sampled contact latch. */
export function useDepthCue(c:SurgicalController,slot:string,running:boolean,instrument?:string):Reading{
  const [state,setState]=useState<Reading>(noReading);
  const of=slot+':'+instrument;
  const latest=useRef(c.sandbox);
  latest.current=c.sandbox;
  useEffect(()=>{
    if(!running){setState(noReading);return;}
    let latch:ContactLatch|null=null;
    const refresh=()=>{
      const hand=latest.current.handState(slot);
      if(!hand?.inserted){latch=null;setState(noReading);return;}
      const flags=latchContact(latch,{pos:hand.position,axis:shaftAxis(hand),contact:hand.contact,limited:!!hand.contactLimited},performance.now());
      latch=flags.latch;
      const next=readDepth(slot,{...hand,contact:flags.contact,contactLimited:flags.limited},false);
      setState(old=>old.of===of&&old.cue.text===next.cue.text&&String(old.tip)===String(next.tip)?old:{...next,of});
    };
    refresh();
    const timer=setInterval(refresh,140);
    return ()=>clearInterval(timer);
  },[of,slot,running]);
  return state.of===of?state:noReading;
}

type DrawnTool={instrument?:string;visible?:boolean;inView?:boolean;stayForceN?:number;lineLoad?:string};
export interface DrawnHands {slots:Record<string,AcceptedSlotPose>;tools:Record<string,DrawnTool>;depth:Reading;blade?:string|null;revision?:number;bores?:Record<string,string>;
  /** What stopped each hand's tip last (`lastStop`). */ stops:Record<string,LastStop|undefined>}
const nothingDrawn:DrawnHands={slots:{},tools:{},depth:noReading,stops:{}};
const posesKept=512;
/** Resolve all current physical readings against the same submitted frame. An unmatched revision clears the
 * readings, including any grip. Accepted poses alone can update control availability but cannot move a marker. */
export function useDrawnHands(nativeId:string|undefined,slot:string,redraw:()=>void,assemblies?:readonly NativeAssembly[],catalog?:readonly {id:string; geometry?:string; radiusMm:number}[]):DrawnHands{
  const held=useRef<{episode?:string;shown:DrawnHands;key:string}>({shown:nothingDrawn,key:''});
  const selected=useRef(slot);
  selected.current=slot;
  const shapes=useRef(assemblies);
  shapes.current=assemblies;
  const toolsById=useRef(catalog);
  toolsById.current=catalog;
  useEffect(()=>{
    held.current={episode:nativeId,shown:nothingDrawn,key:''};
    if(!nativeId)return;
    const poses=new Map<number,AcceptedPose>(),depths=new BoreDepths();
    const accepted=(event:Event)=>{
      const pose=(event as CustomEvent<AcceptedPose>).detail;
      if(pose.loopId!==nativeId)return;
      poses.set(pose.quantum,pose);
      if(poses.size>posesKept)poses.delete(poses.keys().next().value!);
    };
    const frame=(event:Event)=>{
      const drawn=(event as CustomEvent).detail.engineFrame;
      if(!drawn?.poseStateId?.startsWith('episode:'+nativeId+':'))return;
      const pose=poses.get(drawn.poseRevision),slots:DrawnHands['slots']={},tools:DrawnHands['tools']={};
      for(const [name,tool] of Object.entries((drawn.slots??{}) as Record<string,DrawnTool>)){
        tools[name]={instrument:tool.instrument,visible:tool.visible,inView:tool.inView};
        const hand=pose?.slots[name];
        if(hand&&hand.instrument===tool.instrument){
          slots[name]=hand;
          if(hand.inserted&&!hand.held&&!hand.grip&&tool.stayForceN!==undefined)
            tools[name].lineLoad=tool.stayForceN===0?'no load':forceWords(tool.stayForceN);
        }
      }
      const name=selected.current,hand=slots[name],previous=held.current.shown;
      const burrFace=(instrument:string)=>{
        const tool=toolsById.current?.find(t=>t.id===instrument);
        return tool?.geometry==='burr'?tool.radiusMm:0;
      };
      const depth:Reading=pose&&hand?.inserted?{...readDepth(name,hand,true,shapes.current?.find(a=>a.instrument===hand.instrument),burrFace(hand.instrument)),of:name,
        engine:{id:nativeId,revision:pose.quantum,inputSeq:pose.inputSeq}}:noReading;
      if(tools[name]?.visible===false&&depth!==noReading)depth.tip=null;
      const blade=pose&&hand?.inserted&&hand.instrument==='scalpel'?
        previous.revision===pose.quantum&&previous.depth.of===name?previous.blade:bladeMotion(previous.slots[name],hand):null;
      const bores:Record<string,string>={};
      // A step back in the world's own count is another start: what was bored before it is gone.
      if(pose&&pose.quantum<(previous.revision??0))depths.clear();
      for(const [side,{instrument,inserted,position,quaternion}] of Object.entries(pose?.slots??{})){
        const faceMm=burrFace(instrument),axis=shaftAxis({quaternion});
        const crossing=faceMm&&inserted&&slots[side]?uncutBoneAlong(position.map((v,i)=>v-axis[i]*boreRayBackMm),axis):null;
        const said=depths.take(side,instrument,boreReading(position,axis,faceMm,boreRayBackMm,crossing));
        if(said)bores[side]=said;
      }
      const stops=previous.revision===pose?.quantum||!pose?previous.stops:
        Object.fromEntries([...new Set([...Object.keys(previous.stops),...Object.keys(slots)])].map(hand=>[hand,lastStop(previous.stops[hand],slots[hand])]));
      const key=wordedKey(slots)+JSON.stringify([bores,Object.values(stops).map(stop=>lastStopText(stop)),tools,depth.of,depth.cue.text,depth.cue.state,depth.tip?.map(Math.round),blade]);
      const changed=key!==held.current.key;
      held.current={episode:nativeId,shown:{slots,tools,depth,blade,stops,bores,revision:pose?.quantum??previous.revision},key};
      if(changed)queueMicrotask(()=>flushSync(redraw));
    };
    document.addEventListener('surgical-accepted-pose',accepted);
    document.addEventListener('anatomy-frame',frame);
    return ()=>{
      document.removeEventListener('surgical-accepted-pose',accepted);
      document.removeEventListener('anatomy-frame',frame);
    };
  },[nativeId]);
  const shown=held.current.episode===nativeId?held.current.shown:nothingDrawn;
  return shown.depth.of===slot?shown:{...shown,depth:noReading,blade:null};
}

/** The top of a tag placed at `y`: its end stays inside the field, and it goes above the field's own readout (time and residual) where it would cover it. */
export function chipTop(y:number,chip:{left:number;right:number;height:number},fieldBottom:number,readout?:{left:number;right:number;top:number}){
  const top=Math.min(y,fieldBottom-chip.height);
  return readout&&chip.left<readout.right&&chip.right>readout.left&&top+chip.height>readout.top-4?readout.top-4-chip.height:top;
}

/** A small label beside the selected tip, offset away from the working point (down and to the right, or to the left of a tip near the field's right edge). */
export function DepthChip({cue,tip}:{cue:DepthCue;tip:[number,number]|null}) {
  const field=fieldElement(),box=useRef<HTMLDivElement>(null);
  const at=cue.text&&tip&&field?depthChipPosition(field.getBoundingClientRect(),tip):null;
  // A long sentence wraps past the height the position allows for: lift the tag so that its end stays inside the field and off the readout.
  useLayoutEffect(()=>{
    if(!at||!field||!box.current)return;
    const {left,right}=box.current.getBoundingClientRect(),readout=document.querySelector('.practice-hud')?.getBoundingClientRect();
    box.current.style.top=chipTop(at.y,{left,right,height:box.current.offsetHeight},field.getBoundingClientRect().bottom,readout)+'px';
  });
  if(!at)return null;
  const {x,y,before}=at;
  return createPortal(<div ref={box} className="sandbox-depth-chip" role="status" aria-label="Tip depth" data-depth-state={cue.state}
    style={{left:x,top:y,maxWidth:depthChipBox.width,...(before?{transform:'translateX(-100%)'}:{})}}>{cue.text}</div>,document.body);
}
