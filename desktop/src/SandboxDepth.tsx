import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createPortal,flushSync} from 'react-dom';
import {microscopeBasis,projectToPane} from './live-manipulation';
import {depthChipBox,depthChipPosition,depthCue,drawnTip,latchContact,shaftAxis} from './sandbox';
import type {ContactLatch,DepthCue} from './sandbox';
import {depthRayBackMm,surfaceAlong} from './sandbox-probe';
import type {SurgicalController} from './use-surgical';
import type {AcceptedPose,AcceptedSlotPose} from './surgical-state-stream';
import {wordedKey} from './sandbox-touch';
const fieldElement=()=>typeof document==='undefined'?null:document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');

/** The selected hand's depth cue, about seven times a second: the engine's per-hand contact flags (POSE) and the distance of the
 * accepted tip to the displayed operative surface along the shaft (viewer ray, read-only). Also where the tip is drawn in the pane.
 * A reading is of one episode, hand and `instrument`: none is returned until one of those has been taken. */
export function useDepthCue(c:SurgicalController,slot:string,running:boolean,instrument?:string){
  type Reading={cue:DepthCue;tip:[number,number]|null;material:string|null;engine?:{id:string;revision:number;inputSeq:number};
    of?:string;seen?:{aboveMm:number|null;trustInside:boolean}};
  const nativeId=c.view?.nativeWorldV1?c.view.episodeDisplay?.episodeId:undefined;
  const noReading:Reading={cue:depthCue({inserted:false,contact:false,aboveMm:null}),tip:null,material:null};
  const [state,setState]=useState<Reading>(noReading);
  const last=useRef('');
  const contactLatch=useRef<ContactLatch|null>(null),latchOf=useRef('');
  // What a reading is of: another hand, tool or episode never takes it.
  const of=`${nativeId??''}:${slot}:${instrument??''}`;
  const latest=useRef(c.sandbox);
  latest.current=c.sandbox;
  const ordinary=nativeId?undefined:c.sandbox;
  useEffect(()=>{
    if(!running){setState(noReading);last.current='';return;}
    const refresh=()=>{
      const hand=(ordinary??latest.current).handState(slot);
      let next:Reading=noReading;
      if(!hand?.inserted||latchOf.current!==of)contactLatch.current=null;
      latchOf.current=of;
      if(hand?.inserted){
        const axis=shaftAxis(hand),origin=hand.position.map((v,i)=>v-axis[i]*depthRayBackMm);
        const hit=surfaceAlong(origin,axis);
        // "Inside" needs a measured surface that belongs to a tissue region of the scene; otherwise only above and touching are said.
        const aboveMm=hit?hit.distance-depthRayBackMm:null;
        const flags=latchContact(contactLatch.current,{pos:hand.position,axis,contact:hand.contact,limited:!!hand.contactLimited},performance.now());
        contactLatch.current=flags.latch;
        next={cue:depthCue({inserted:true,contact:flags.contact,contactLimited:flags.limited,aboveMm,trustInside:!!hit?.material}),tip:null,material:hit?.material??null,
          of,seen:{aboveMm,trustInside:!!hit?.material}};
        if(nativeId&&hand.engine.id===nativeId)next.engine=hand.engine;
        const field=fieldElement();
        if(field?.dataset.steerProjection){
          const projection=JSON.parse(field.dataset.steerProjection),basis=microscopeBasis(projection),rect=field.getBoundingClientRect();
          const drawn=nativeId&&field.dataset.toolTips?JSON.parse(field.dataset.toolTips)[slot]:undefined;
          const at=drawnTip(drawn,basis&&projectToPane(basis,hand.position,projection.verticalFovDeg,rect.width,rect.height),rect.width,rect.height);
          if(at)next.tip=[rect.left+at[0],rect.top+at[1]];
        }
      }
      const key=JSON.stringify([next.of,next.cue.text,next.cue.state,next.seen&&[next.seen.aboveMm?.toFixed(1),next.seen.trustInside],next.tip?.map(Math.round)]);
      if(key!==last.current){last.current=key;setState(next);}
    };
    // An off-screen approach has only the depth cue. Sample its first
    // accepted motion promptly. Keep the periodic ray for changing tissue.
    let lastSeq=-1,outside=false;
    const frame=(event:Event)=>{
      const hand=(event as CustomEvent).detail.engineFrame?.slots?.[slot];
      outside=hand?.hidden==='tip off screen'&&hand.inView===false||hand?.hidden==='hidden mesh'&&!hand.inserted;
    };
    const accepted=(event:Event)=>{
      const {loopId,inputSeq}=(event as CustomEvent).detail;
      if(!outside||loopId!==nativeId||inputSeq===lastSeq)return;
      lastSeq=inputSeq;
      refresh();
    };
    refresh();
    const timer=setInterval(refresh,140);
    if(nativeId){
      document.addEventListener('anatomy-frame',frame);
      document.addEventListener('surgical-accepted-pose',accepted);
    }
    return ()=>{
      clearInterval(timer);
      document.removeEventListener('anatomy-frame',frame);
      document.removeEventListener('surgical-accepted-pose',accepted);
    };
  },[ordinary,slot,running,nativeId,instrument]);
  return state.of&&state.of!==of?noReading:state;
}

type DrawnTool={instrument?:string;visible?:boolean;inView?:boolean};
export interface DrawnHands {slots:Record<string,AcceptedSlotPose>;tools:Record<string,DrawnTool>}
const nothingDrawn:DrawnHands={slots:{},tools:{}};
/** A held pose waits for its tissue geometry, so the frame record can name one this far back. */
const posesKept=512;
/** What the card and the tag say a hand's tool meets and bears is the pose the viewer has drawn it at (the frame record's
 * `poseRevision`), not the newest accepted one, and changes in the same turn as the frame is submitted. Until the viewer
 * has drawn a pose of this episode the accepted pose is all there is. `redraw` is called only when the words change. */
export function useDrawnHands(nativeId:string|undefined,redraw:()=>void):DrawnHands{
  const held=useRef<{episode?:string;shown:DrawnHands;key:string}>({shown:nothingDrawn,key:''});
  useEffect(()=>{
    // A new episode has named nothing yet.
    held.current={episode:nativeId,shown:nothingDrawn,key:''};
    if(!nativeId)return;
    const poses=new Map<number,Record<string,AcceptedSlotPose>>();
    let framed=false;
    const show=(slots:DrawnHands['slots'],tools:DrawnHands['tools'])=>{
      const key=wordedKey(slots)+JSON.stringify(tools);
      if(key===held.current.key)return;
      held.current={episode:nativeId,shown:{slots,tools},key};
      // Outside the viewer's own call stack, and still before the browser paints the frame.
      queueMicrotask(()=>flushSync(redraw));
    };
    const accepted=(event:Event)=>{
      const pose=(event as CustomEvent<AcceptedPose>).detail;
      if(pose.loopId!==nativeId)return;
      poses.set(pose.quantum,pose.slots);
      if(poses.size>posesKept)poses.delete(poses.keys().next().value!);
      if(!framed)show(pose.slots,held.current.shown.tools);
    };
    const frame=(event:Event)=>{
      const drawn=(event as CustomEvent).detail.engineFrame;
      if(!drawn?.slots||!drawn.poseStateId?.startsWith('episode:'+nativeId+':'))return;
      const slots=poses.get(drawn.poseRevision);
      framed||=!!slots;
      show(slots??held.current.shown.slots,Object.fromEntries(Object.entries(drawn.slots as Record<string,DrawnTool>)
        .map(([slot,s])=>[slot,{instrument:s.instrument,visible:s.visible,inView:s.inView}])));
    };
    document.addEventListener('surgical-accepted-pose',accepted);
    document.addEventListener('anatomy-frame',frame);
    return ()=>{
      document.removeEventListener('surgical-accepted-pose',accepted);
      document.removeEventListener('anatomy-frame',frame);
    };
  },[nativeId]);
  return held.current.episode===nativeId?held.current.shown:nothingDrawn;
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
