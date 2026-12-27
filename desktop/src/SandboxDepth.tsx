import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {microscopeBasis,projectToPane} from './live-manipulation';
import {depthChipBox,depthChipPosition,depthCue,drawnTip,latchContact,shaftAxis} from './sandbox';
import type {ContactLatch,DepthCue} from './sandbox';
import {depthRayBackMm,surfaceAlong} from './sandbox-probe';
import type {SurgicalController} from './use-surgical';
const fieldElement=()=>typeof document==='undefined'?null:document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');

/** The selected hand's depth cue, about seven times a second: the engine's per-hand contact flags (POSE) and the distance of the
 * accepted tip to the displayed operative surface along the shaft (viewer ray, read-only). Also where the tip is drawn in the pane. */
export function useDepthCue(c:SurgicalController,slot:string,running:boolean){
  type Reading={cue:DepthCue;tip:[number,number]|null;material:string|null;engine?:{id:string;revision:number;inputSeq:number}};
  const nativeId=c.view?.nativeWorldV1?c.view.episodeDisplay?.episodeId:undefined;
  const noReading:Reading={cue:depthCue({inserted:false,contact:false,aboveMm:null}),tip:null,material:null};
  const [state,setState]=useState<Reading>(noReading);
  const last=useRef('');
  const contactLatch=useRef<ContactLatch|null>(null);
  const latest=useRef(c.sandbox);
  latest.current=c.sandbox;
  const ordinary=nativeId?undefined:c.sandbox;
  useEffect(()=>{
    if(!running){setState(noReading);last.current='';return;}
    const refresh=()=>{
      const hand=(ordinary??latest.current).handState(slot);
      let next:Reading=noReading;
      if(!hand?.inserted)contactLatch.current=null;
      if(hand?.inserted){
        const axis=shaftAxis(hand),origin=hand.position.map((v,i)=>v-axis[i]*depthRayBackMm);
        const hit=surfaceAlong(origin,axis);
        // "Inside" needs a measured surface that belongs to a tissue region of the scene; otherwise only above and touching are said.
        const aboveMm=hit?hit.distance-depthRayBackMm:null;
        const flags=latchContact(contactLatch.current,{pos:hand.position,axis,contact:hand.contact,limited:!!hand.contactLimited},performance.now());
        contactLatch.current=flags.latch;
        next={cue:depthCue({inserted:true,contact:flags.contact,contactLimited:flags.limited,aboveMm,trustInside:!!hit?.material}),tip:null,material:hit?.material??null};
        if(nativeId&&hand.engine.id===nativeId)next.engine=hand.engine;
        const field=fieldElement();
        if(field?.dataset.steerProjection){
          const projection=JSON.parse(field.dataset.steerProjection),basis=microscopeBasis(projection),rect=field.getBoundingClientRect();
          const drawn=nativeId&&field.dataset.toolTips?JSON.parse(field.dataset.toolTips)[slot]:undefined;
          const at=drawnTip(drawn,basis&&projectToPane(basis,hand.position,projection.verticalFovDeg,rect.width,rect.height),rect.width,rect.height);
          if(at)next.tip=[rect.left+at[0],rect.top+at[1]];
        }
      }
      const key=JSON.stringify([next.cue.text,next.cue.state,next.tip?.map(Math.round)]);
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
  },[ordinary,slot,running,nativeId]);
  return state;
}

type DrawnTool={instrument?:string;visible?:boolean;inView?:boolean};
/** What each hand is drawn with in the last frame of this episode (the viewer's own record; redrawn only when it changes). */
export function useDrawnTools(nativeId:string|undefined){
  const [tools,setTools]=useState<Record<string,DrawnTool>>({});
  useEffect(()=>{
    setTools({});
    if(!nativeId)return;
    let held='';
    const frame=(event:Event)=>{
      const drawn=(event as CustomEvent).detail.engineFrame;
      if(!drawn?.slots||!drawn.poseStateId?.startsWith('episode:'+nativeId+':'))return;
      const next=Object.fromEntries(Object.entries(drawn.slots as Record<string,DrawnTool>).map(([slot,s])=>[slot,{instrument:s.instrument,visible:s.visible,inView:s.inView}]));
      const key=JSON.stringify(next);
      if(key!==held){held=key;setTools(next);}
    };
    document.addEventListener('anatomy-frame',frame);
    return ()=>document.removeEventListener('anatomy-frame',frame);
  },[nativeId]);
  return tools;
}

/** A small label beside the selected tip, offset away from the working point (down and to the right, or to the left of a tip near the field's right edge). */
export function DepthChip({cue,tip}:{cue:DepthCue;tip:[number,number]|null}) {
  const field=fieldElement(),box=useRef<HTMLDivElement>(null);
  const at=cue.text&&tip&&field?depthChipPosition(field.getBoundingClientRect(),tip):null;
  // A long sentence wraps past the height the position allows for: lift the tag so that its end stays inside the field.
  useLayoutEffect(()=>{
    if(at&&field&&box.current)box.current.style.top=Math.min(at.y,field.getBoundingClientRect().bottom-box.current.offsetHeight)+'px';
  });
  if(!at)return null;
  const {x,y,before}=at;
  return createPortal(<div ref={box} className="sandbox-depth-chip" role="status" aria-label="Tip depth" data-depth-state={cue.state}
    style={{left:x,top:y,maxWidth:depthChipBox.width,...(before?{transform:'translateX(-100%)'}:{})}}>{cue.text}</div>,document.body);
}
