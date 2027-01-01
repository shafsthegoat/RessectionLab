import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createPortal,flushSync} from 'react-dom';
import {microscopeBasis,projectToPane} from './live-manipulation';
import {bladeMotion,depthChipBox,depthChipPosition,depthCue,drawnTip,forceWords,latchContact,shaftAxis} from './sandbox';
import type {ContactLatch,DepthCue} from './sandbox';
import {depthRayBackMm,instrumentDepthAt,submittedSurface,surfaceAlong,surfaceUnder,uncutBoneAlong} from './sandbox-probe';
import {hasStop,stopMarks,type StopMark} from './sandbox-contact-visibility';
import {useReference} from './viewer/referencePaths';
import {episodeFieldTimingEnabled,measureEpisodeField} from './viewer/episodeFieldTiming';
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

type DrawnTool={marks?:StopMark[];hidden?:string;instrument?:string;visible?:boolean;inView?:boolean;stayForceN?:number;lineLoad?:string};
export interface DrawnHands {slots:Record<string,AcceptedSlotPose>;tools:Record<string,DrawnTool>;depth:Reading;blade?:string|null;revision?:number;bores?:Record<string,string>;
  /** The most recent tip or shaft stop on a drawn frame. */ stops:Record<string,LastStop|undefined>}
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
    const synchronous=useReference('native-depth-sync');
    const markCache=new Map<string,{key:string;marks:StopMark[]}>();
    let latest=0,cache:{key:string;reading:Reading}|undefined;
    const frame=(event:Event)=>{
      const {engineFrame:drawn,serial}=(event as CustomEvent).detail;
      const ticket=++latest;
      if(!drawn?.poseStateId?.startsWith('episode:'+nativeId+':')){
        cache=undefined;
        markCache.clear();
        if(held.current.shown!==nothingDrawn){
          held.current={episode:nativeId,shown:nothingDrawn,key:''};
          queueMicrotask(()=>{if(latest===ticket)flushSync(redraw);});
        }
        return;
      }
      const pose=poses.get(drawn.poseRevision),slots:DrawnHands['slots']={},tools:DrawnHands['tools']={};
      for(const [name,tool] of Object.entries((drawn.slots??{}) as Record<string,DrawnTool>)){
        tools[name]={instrument:tool.instrument,visible:tool.visible,hidden:tool.hidden,inView:tool.inView};
        const hand=pose?.slots[name];
        if(hand&&hand.instrument===tool.instrument){
          slots[name]=hand;
          if(hand.inserted&&!hand.held&&!hand.grip&&tool.stayForceN!==undefined)
            tools[name].lineLoad=tool.stayForceN===0?'no load':forceWords(tool.stayForceN);
        }
      }
      const name=selected.current;
      // The default runs after the renderer has fenced and flushed the draw.
      // A microtask finishes before paint. A superseding frame or unmount
      // retires this job, including any changes it could make to bore history.
      const update=()=>{
        if(ticket!==latest)return;
        const hand=slots[name],previous=held.current.shown;
        const burrFace=(instrument:string)=>{
          const tool=toolsById.current?.find(t=>t.id===instrument);
          return tool?.geometry==='burr'?tool.radiusMm:0;
        };
        const probeStart=episodeFieldTimingEnabled()?performance.now():undefined;
        const scene=synchronous?'synchronous':name===selected.current?submittedSurface(serial,nativeId):null;
        let depth=noReading,reused=false;
        if(pose&&hand?.inserted){
          const engine={id:nativeId,revision:pose.quantum,inputSeq:pose.inputSeq};
          // Contact and the limit are POSE facts. The distance and visibility
          // are properties of this particular displayed surface and camera.
          if(scene===null){
            depth={engine,of:name,tip:null,cue:depthCue({...hand,aboveMm:null,exact:true})};
            cache=undefined;
          }else{
            const assembly=shapes.current?.find(a=>a.instrument===hand.instrument),face=burrFace(hand.instrument);
            let key:string|undefined;
            if(scene.startsWith('microscope:')&&!useReference('native-depth-ray-every-call')){
              const field=fieldElement(),box=field?.getBoundingClientRect();
              key=JSON.stringify([scene,name,hand.instrument,hand.position,hand.quaternion,hand.contact,hand.contactLimited,
                hand.stiffForceN!==undefined,assembly?.flatTube,face,field?.dataset.steerProjection,field?.dataset.toolTips,
                box?.left,box?.top,box?.width,box?.height]);
            }
            const known=key&&cache?.key===key?cache.reading:undefined;
            const reading=known??readDepth(name,hand,true,assembly,face);
            reused=!!known;
            cache=key?{key,reading}:undefined;
            depth={...reading,engine,of:name,tip:tools[name]?.visible===false?null:reading.tip};
          }
        }else cache=undefined;
        // Resolve both ends, even when the tip alone is outside the pane.
        // The same RAS point can disappear behind a flap after a camera turn.
        for(const [side,current] of Object.entries(slots)){
          if(scene===null||!hasStop(current)||(tools[side].visible===false&&tools[side].hidden!=='tip off screen')){markCache.delete(side);continue;}
          const field=fieldElement(),rect=field?.getBoundingClientRect()??null,camera=field?.dataset.steerProjection;
          const key=scene.startsWith('microscope:')&&!useReference('native-depth-ray-every-call')?
            JSON.stringify([scene,camera,rect?.left,rect?.top,rect?.width,rect?.height,drawn.slots,current.stopPoints,
              current.stopTip,current.stopShaft,current.instrumentTip,current.instrumentShaft]):undefined;
          const old=markCache.get(side);
          const marks=key&&old?.key===key?old.marks:stopMarks(current,camera?JSON.parse(camera):null,rect,surfaceAlong,instrumentDepthAt);
          tools[side].marks=marks;
          if(key)markCache.set(side,{key,marks});
          else markCache.delete(side);
        }
        const blade=pose&&hand?.inserted&&hand.instrument==='scalpel'?
          previous.revision===pose.quantum&&previous.depth.of===name?previous.blade:bladeMotion(previous.slots[name],hand):null;
        const bores:Record<string,string>={};
        // A step back in the world's own count is another start: what was bored before it is gone.
        if(pose&&pose.quantum<(previous.revision??0))depths.clear();
        if(scene!==null)for(const [side,{instrument,inserted,position,quaternion}] of Object.entries(pose?.slots??{})){
          if(inserted&&!slots[side])continue;
          const faceMm=burrFace(instrument),axis=shaftAxis({quaternion});
          const crossing=faceMm&&inserted?uncutBoneAlong(position.map((v,i)=>v-axis[i]*boreRayBackMm),axis):null;
          const said=depths.take(side,instrument,boreReading(position,axis,faceMm,boreRayBackMm,crossing));
          if(said)bores[side]=said;
        }
        if(probeStart!==undefined)measureEpisodeField('depth-ray',probeStart,{episodeId:nativeId,revision:pose?.quantum,serial,
          family:scene===null?'unavailable':!hand?.inserted?'inactive':reused?'reused':synchronous?'synchronous':'submitted'});
        const stops=previous.revision===pose?.quantum||!pose?previous.stops:
          Object.fromEntries([...new Set([...Object.keys(previous.stops),...Object.keys(slots)])].map(hand=>[hand,lastStop(previous.stops[hand],slots[hand])]));
        const key=wordedKey(slots)+JSON.stringify([bores,Object.values(stops).map(stop=>lastStopText(stop)),tools,depth.of,depth.cue.text,depth.cue.state,depth.tip?.map(Math.round),blade]);
        const changed=key!==held.current.key;
        held.current={episode:nativeId,shown:{slots,tools,depth,blade,stops,bores,revision:pose?.quantum??previous.revision},key};
        if(!changed)return;
        if(synchronous)queueMicrotask(()=>flushSync(redraw));
        else flushSync(redraw);
      };
      if(synchronous)update();
      else queueMicrotask(update);
    };
    document.addEventListener('surgical-accepted-pose',accepted);
    document.addEventListener('anatomy-frame',frame);
    return ()=>{
      latest++;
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

/** Contact is a mark on the instrument. A dashed outline locates a projected
 * stop without painting any hidden tissue through its cover. */
export function StopMarkers({drawn}:{drawn:DrawnHands}){
  const marks=Object.entries(drawn.tools).flatMap(([side,tool])=>
    (tool.marks??[]).flatMap(mark=>mark.at?[{side,mark,at:mark.at}]:[]));
  if(!marks.length)return null;
  const pane=fieldElement()?.getBoundingClientRect();
  if(!pane)return null;
  const {left,top,width,height}=pane;
  return createPortal(<div className="sandbox-stop-marks" style={{left,top,width,height}} aria-hidden="true"
    data-drawn-revision={drawn.revision}>
    {marks.map(({side,mark,at})=><i key={side+'-'+mark.key} data-hand-stop={side}
      data-end={mark.shaft?'shaft':'tip'} data-visibility={mark.visibility}
      style={{left:at[0]-left,top:at[1]-top}}/>)}
  </div>,document.body);
}

/** Where each arriving tool will stop, from the engine's own answer: a ring in the picture, never an instrument. It goes when the change ends. */
export function ArrivalMarkers({changes}:{changes:SurgicalController['sandbox']['toolChanges']}){
  const box=useRef<HTMLDivElement>(null);
  const marks=Object.entries(changes).flatMap(([slot,change])=>change.stage&&change.arriving?[{slot,at:change.arriving}]:[]);
  const key=JSON.stringify(marks);
  useLayoutEffect(()=>{
    if(!marks.length)return;
    const place=()=>{
      const field=fieldElement(),root=box.current;
      if(!root||!field?.dataset.steerProjection)return;
      const camera=JSON.parse(field.dataset.steerProjection),basis=microscopeBasis(camera),pane=field.getBoundingClientRect();
      Object.assign(root.style,{left:pane.left+'px',top:pane.top+'px',width:pane.width+'px',height:pane.height+'px'});
      marks.forEach(({at},i)=>{
        const mark=root.children[i] as HTMLElement,pixel=basis&&projectToPane(basis,at,camera.verticalFovDeg,pane.width,pane.height);
        mark.hidden=!pixel;
        if(pixel)Object.assign(mark.style,{left:pixel[0]+'px',top:pixel[1]+'px'});
      });
    };
    place();
    document.addEventListener('anatomy-frame',place);
    return ()=>document.removeEventListener('anatomy-frame',place);
  },[key]);
  return marks.length?createPortal(<div ref={box} className="sandbox-stop-marks" aria-hidden="true">
    {marks.map(({slot})=><b key={slot} data-arriving={slot}/>)}</div>,document.body):null;
}
