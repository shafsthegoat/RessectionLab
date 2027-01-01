import {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {MousePointer2,Move3d,Pause,Play,RotateCcw,ScanSearch} from 'lucide-react';
import {LiveManipulation} from './LiveManipulation';
import type {SandboxStartInfo,SandboxWorldId,SandboxWorldOption} from './sandbox';
import {incisionProgress,lineCaptured,lineCardText,lineSteering} from './sandbox-line.ts';
import {adjacentTool,handCardModel,handKeys,heldWhat,holdingText,noteForBodyHold,placedHoldText,handForceText,depthTag,depthWords,depthCue,sandboxHotkey,changeText,toolGroups} from './sandbox';
import {visibilityWords} from './sandbox-contact-visibility';
import {ArrivalMarkers,DepthChip,StopMarkers,useDepthCue,useDrawnHands} from './SandboxDepth';
import {HAND_INPUT_EVENT} from './viewer/inspectionExit';
import {SandboxReach} from './SandboxReach';
import {surfaceUnder} from './sandbox-probe';
import {useUnassisted} from './field-display';
import {cutLineText} from './viewer/cutInspection';
import {holdsTissue} from './viewer/hostSceneDisplay';
import type {CutLine} from './viewer/cutInspection';
import {feltBy,jawHoldText,lastStopText,stillDrawn,touchDepthText,touchingLine,touchTag} from './sandbox-touch';
import {pressCapture,pressStamp} from './press-stamp';
import {pointerText} from './pointer-reading';
import type {SurgicalController} from './use-surgical';
import type {AcceptedPose} from './surgical-state-stream';
import type {EpisodeSlot} from './surgical-episode';
import {episodeStaleFields} from './surgical-episode';
import {suctionGripAvailable} from './cusa-research';

const handName=(slot:string)=>slot==='left'?'Left hand':slot==='right'?'Right hand':slot;
/** The keyboard goes back to the pad in the click itself, so a key in the same frame is not left with what had it before (a
 * number box of Tool settings), and again after the next frame, for a panel the click renews. */
const focusPad=()=>{
  if(typeof document==='undefined')return;
  const focus=()=>document.querySelector<HTMLElement>('[aria-label="Manipulation pad"]')?.focus({preventScroll:true});
  focus();requestAnimationFrame(focus);
};

/** The tool tray of the selected hand: the episode's own catalogue grouped by its categories. One click is the whole change:
 * switch off and withdraw if needed, then exchange; the card says each step and every stop. */
export function ToolTray({c,slot,disabled,reason,mounted}:{c:SurgicalController;slot:string;mounted?:string;disabled:boolean;reason:string|null}) {
  const catalog=c.view?.catalog,current=mounted??c.view?.slots[slot]?.instrument,change=c.sandbox.toolChanges[slot];
  // Native poses update the card frequently. Leave unchanged tray buttons
  // alone and dispatch a click through the latest committed controller.
  const latest=useRef(c.sandbox.chooseTool);
  useLayoutEffect(()=>{latest.current=c.sandbox.chooseTool;},[c.sandbox.chooseTool]);
  const direct=c.sandbox.native?null:c.sandbox.chooseTool;
  const buttons=useMemo(()=>catalog&&(
    <div className="sandbox-tray-scroll">{toolGroups(catalog).map(group=><div key={group.category} className="sandbox-tray-group" role="group" aria-label={group.category}>
      {group.tools.map(tool=><button key={tool.id} type="button" className={'sandbox-tool'+(tool.id===current?' is-current':'')}
        aria-pressed={tool.id===current} aria-label={tool.name} title={tool.name+' · '+tool.action+(reason?` · ${reason}`:'')} disabled={disabled&&tool.id!==current}
        onClick={e=>{if(tool.id!==current)void (direct??latest.current)(slot as EpisodeSlot,tool.id,pressStamp(e));focusPad();}}><span>{tool.short}</span><small>{tool.action}</small></button>)}
    </div>)}</div>
  ),[catalog,slot,current,reason,disabled,direct]);
  if(!c.view)return null;
  return <div className="sandbox-tray" role="group" aria-label={`${handName(slot)} tools`}>
    <p className="sandbox-tray-head"><strong>{handName(slot)} tools</strong><span> · [ ] steps through them</span></p>
    {buttons}
    {change&&(change.stage?<p role="status" className="sandbox-change" aria-label={`${handName(slot)} tool change`}>{changeText({...change,stage:change.stage},catalog?.find(t=>t.id===(change.to||current))?.name??'Instrument')}</p>:null)}
  </div>;
}

/** The World switch of the Sandbox panel: the current start and its sibling for the same patient and plan. */
export interface SandboxWorldControl {options:SandboxWorldOption[];start:SandboxStartInfo|null;opening:SandboxWorldId|null;error:string|null;onSwitch:(id:SandboxWorldId)=>void}
function WorldSwitch({world,working,asking,setAsking}:{world:SandboxWorldControl;working:boolean;asking:SandboxWorldId|null;setAsking:(id:SandboxWorldId|null)=>void}) {
  useEffect(()=>{
    if(!asking)return;
    const listener=(event:KeyboardEvent)=>{if(event.code==='Escape')setAsking(null);};
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  },[asking]);
  const label=world.start?.kind==='intact'||world.start?.declared?<p className="surgical-note sandbox-start" aria-label="Start">{world.start.label}{world.start.declared&&<> · {world.start.planLine}</>}</p>:null;
  if(world.options.length<2)return label;
  const target=world.options.find(option=>option.id===asking);
  return <div className="sandbox-world">
    <div role="group" aria-label="World" className="practice-mode sandbox-world-switch"><span className="sandbox-world-name">World</span>
      {world.options.map(option=><button key={option.id} type="button" aria-pressed={option.current} disabled={working||!!world.opening}
        title={option.current?'The world of this session':'Switch to this world · this session is discarded'} onClick={()=>{if(!option.current)setAsking(option.id);}}>{option.label}</button>)}</div>
    {target&&<p role="alert" className="sandbox-confirm"><span>Switch world · this Sandbox session is discarded</span>
      <button type="button" aria-label={`Switch to ${target.label}`} onClick={()=>{setAsking(null);world.onSwitch(target.id);}}>Switch</button>
      <button type="button" autoFocus onClick={()=>setAsking(null)}>Keep working</button></p>}
    {label}
    {world.opening&&<p role="status" className="surgical-note">Opening the {world.opening==='intact'?'intact head':'prepared exposure'}…</p>}
    {world.error&&<p role="alert" className="surgical-warning">{world.error}</p>}
  </div>;
}

/** What stopped the session, in plain words, with the way on: Retry the step that failed, or leave the Sandbox. */
export function SandboxFault({c,onLeave,onRestartEngine}:{c:SurgicalController;onLeave?:()=>void;onRestartEngine?:()=>void}) {
  const fault=c.sandbox.fault;
  if(!fault)return null;
  return <section className="sandbox-fault" role="alert" aria-label="Sandbox problem">
    <p><strong>{fault.message}</strong></p>
    {c.error&&c.error!==fault.message&&<p className="surgical-note">{c.error}</p>}
    <div className="sandbox-actions">
      <button type="button" onClick={()=>void (fault.kind==='engine'&&onRestartEngine?onRestartEngine():c.sandbox.retry())}>Retry</button>
      {onLeave&&<button type="button" onClick={onLeave}>Leave Sandbox</button>}
    </div>
  </section>;
}

/** The Sandbox's own controls: status, Pause/Resume and Reset, Operate/Navigate, the two hands with their tool tray and the
 * steering pad. Everything else the panel shows (exposure label, tool settings, view controls) is the Rehearse panel's own. */
export function SandboxControls({c,blocked,params,handsOnly=false,onLeave,onRestartEngine,world=null}:{handsOnly?:boolean;world?:SandboxWorldControl|null;c:SurgicalController;blocked:boolean;params:Record<string,number>;onLeave?:()=>void;onRestartEngine?:()=>void}) {
  const sandbox=c.sandbox,view=c.view,status=sandbox.status;
  const [confirming,setConfirming]=useState(false);
  // The inspector is shared with the other tabs. Open at the hands and tray even after a long settings panel.
  const controls=useRef<HTMLElement>(null);
  useLayoutEffect(()=>{
    const panel=controls.current?.closest('.case-panel');
    if(panel)panel.scrollTop=0;
  },[!!view]);
  const [,setTick]=useState(0);
  // The pointer over the 3D field (F takes the operative surface under it as the working point).
  const pointer=useRef<{x:number;y:number;inside:boolean}>({x:0,y:0,inside:false});
  const paused=status.run==='paused',running=status.run==='running';
  const working=sandbox.resetting||sandbox.ending;
  const operate=sandbox.mode==='operate';
  const toggleMode=(inputAt:number)=>sandbox.setMode(operate?'navigate':'operate',inputAt);
  const togglePause=(inputAt:number)=>{
    if(working)return;
    if(paused){
      const comparing=document.activeElement?.closest('.reach-launch');
      sandbox.resume();
      if(comparing)focusPad();
    }else if(running||status.run==='starting')sandbox.pause(inputAt);
  };
  const slots=view?Object.keys(view.slots):[];
  // The mounted tool and insertion/activation text can follow an accepted
  // native pose immediately. Keep controls, notes and tool-change progress
  // on their existing paths. A tray selection alone cannot change this text.
  const [cardPose,setCardPose]=useState<AcceptedPose|null>(null);
  // The first native unit can wait for the baseline wall after Reset.
  // Bind to the running episode and seed from its own accepted POSE.
  const nativeId=sandbox.native?c.episode?.episodeId:view?.nativeWorldV1?view.episodeDisplay?.episodeId:undefined;
  useEffect(()=>{
    if(!nativeId)return;
    let last:AcceptedPose|undefined;
    const take=(event:Event)=>{
      const pose=(event as CustomEvent<AcceptedPose>).detail;
      if(pose.loopId!==nativeId)return;
      if(last&&Object.entries(pose.slots).every(([name,h])=>{
        const prev=last?.slots[name];
        return prev?.instrument===h.instrument&&prev.inserted===h.inserted&&prev.active===h.active&&prev.grip===h.grip&&prev.held===h.held;
      }))return;
      last=pose;
      setCardPose(pose);
    };
    document.addEventListener('surgical-accepted-pose',take);
    return ()=>document.removeEventListener('surgical-accepted-pose',take);
  },[nativeId]);
  // Inspect cut: the viewer flies to the near-axis view of the latest cut that sees its floor (the same request again returns).
  // Only the user asks for it: the view never leaves the work on its own.
  const inspectCut=()=>document.dispatchEvent(new CustomEvent('operative-inspect-cut',{detail:{action:'toggle'}}));
  const bringTo=(slot:string,inputAt:number)=>{
    const field=document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
    const over=pointer.current.inside&&!!field&&document.elementFromPoint(pointer.current.x,pointer.current.y)!==null&&field.contains(document.elementFromPoint(pointer.current.x,pointer.current.y));
    void sandbox.bring(slot as EpisodeSlot,over?surfaceUnder(pointer.current.x,pointer.current.y):null,inputAt);
    focusPad();
  };
  const mounted=(cardPose?.loopId===nativeId?cardPose?.slots[c.slot]?.instrument:undefined)??view?.slots[c.slot]?.instrument;
  const stage=sandbox.toolChanges[c.slot]?.stage,changing=!!stage;
  const exchanging=stage==='deactivating'||stage==='withdrawing'||stage==='exchanging';
  const trayBlock=paused||sandbox.pausing?'Resume to change tools.':!running?'Not running.':exchanging?'A tool change is in progress.':null;
  const hotkey=useRef<(event:KeyboardEvent)=>void>(()=>{});
  useEffect(()=>{
    const listener=(event:KeyboardEvent)=>{
      const action=sandboxHotkey(event);
      // A question waits for its own answer: no key moves, changes or releases a tool behind it.
      if(!action||asking||sandbox.reach)return;
      if(handsOnly && ['inspect','bring','toolNext','toolPrevious'].includes(action))return;
      if(action==='stay'){event.preventDefault();return;}
      if(action==='hand'){
        if(!view||working||slots.length<2)return;
        event.preventDefault();
        c.selectSlot(slots[(slots.indexOf(c.slot)+1)%slots.length]);
        return;
      }
      if(action==='letGo'){
        if(!sandbox.native||!running||working||sandbox.pausing||changing||!operate||!sandbox.handState(c.slot)?.instrument)return;
        event.preventDefault();
        c.runEpisodeControl({kind:'letGo',slot:c.slot as EpisodeSlot},event.timeStamp);
        return;
      }
      if(action==='bring'){
        if(!view||!mounted||working||!running||sandbox.pausing||changing||!operate)return;
        event.preventDefault();
        bringTo(c.slot,event.timeStamp);
        return;
      }
      if(action==='inspect'){
        if(!view||working||!(running||paused))return;
        event.preventDefault();
        inspectCut();
        return;
      }
      if(action==='toolNext'||action==='toolPrevious'){
        const current=mounted;
        if(!view||current==null||trayBlock||working)return;
        event.preventDefault();
        const next=adjacentTool(toolGroups(view.catalog),current,action==='toolNext'?1:-1);
        if(next&&next!==current)void sandbox.chooseTool(c.slot as EpisodeSlot,next,event.timeStamp);
        return;
      }
      event.preventDefault();
      if(action==='mode')toggleMode(event.timeStamp);else togglePause(event.timeStamp);
    };
    hotkey.current=listener;
    if(nativeId)return;
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  });
  useEffect(()=>{
    if(!nativeId)return;
    const listener=(event:KeyboardEvent)=>hotkey.current(event);
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  },[nativeId]);
  useEffect(()=>{
    const move=(event:PointerEvent)=>{
      const field=document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
      pointer.current={x:event.clientX,y:event.clientY,inside:!!field&&event.target instanceof Node&&field.contains(event.target)};
    };
    document.addEventListener('pointermove',move,{capture:true,passive:true});
    return ()=>document.removeEventListener('pointermove',move,{capture:true});
  },[]);
  // The notes of the hands fade after a few seconds: render again when the next one does.
  useEffect(()=>{
    const ms=sandbox.nextNoteFadeMs();
    if(ms===null)return;
    const timer=setTimeout(()=>setTick(n=>n+1),ms+40);
    return ()=>clearTimeout(timer);
  });
  useEffect(()=>{
    if(!confirming)return;
    const listener=(event:KeyboardEvent)=>{if(event.code==='Escape')setConfirming(false);};
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  },[confirming]);
  const legacyDepth=useDepthCue(c,c.slot,!nativeId&&running&&!working,mounted);
  // Forces and contact names are those of the pose the viewer has drawn (POSE revision 2 and on).
  const onScreen=useDrawnHands(nativeId,c.slot,()=>setTick(t=>t+1),view?.nativeWorldV1?.assembliesV1,view?.catalog);
  const depth=nativeId?onScreen.depth:legacyDepth;
  const drawnHand=(slot:string,instrument:string|null|undefined)=>{const hand=onScreen.slots[slot];return hand&&(instrument==null||hand.instrument===instrument)?hand:undefined;};
  const [boreView,setBoreView]=useState<string|null>(null),[cutLine,setCutLine]=useState<CutLine|null>(null),labelled=!useUnassisted();
  const [inspecting,setInspecting]=useState(false),[inspectHidden,setInspectHidden]=useState<'hidden'|'none'|null>(null);
  const [askingWorld,setAskingWorld]=useState<SandboxWorldId|null>(null);
  const asking=confirming||askingWorld!==null;
  useEffect(()=>{
    const listener=(event:Event)=>{
      const {state,bed,line}=(event as CustomEvent).detail??{};
      if(state==='bone-view'){setBoreView(bed);return;}
      setBoreView(null);
      setCutLine(line??null);
      setInspecting(state==='inspecting');
      setInspectHidden(state==='hidden'||state==='none'?state:null);
    };
    document.addEventListener('operative-inspect-state',listener);
    return ()=>document.removeEventListener('operative-inspect-state',listener);
  },[]);
  useEffect(()=>{
    if(!inspectHidden)return;
    // A failed inspection has no camera flight to return from. Its old
    // visibility result expires when either hand resumes work.
    const clear=()=>setInspectHidden(null);
    document.addEventListener(HAND_INPUT_EVENT,clear);
    return ()=>document.removeEventListener(HAND_INPUT_EVENT,clear);
  },[inspectHidden]);
  if(!view)return null;
  // Both hands stay armed; LiveManipulation gives no input to an empty hand or one changing its tool. While Reset or a World
  // switch is asked, both are put down: the question takes the keyboard, and a tool is steered again only by a fresh key or drag.
  const steering=operate&&running&&!working&&!asking;
  const unavailable=!c.episodeAvailable
    ?'Live manipulation needs the binary state stream, which this build does not provide.'
    :view.steppingModelV1?.revision!==3?'This prepared start does not declare the persistent episode, so the Sandbox cannot run it.':null;
  const freeContact=view.nativeWorldV1?.bodySoftRevision;
  const releaseNote=freeContact===1?'Released tools do not load tissue.':freeContact===2||freeContact===3?'Experimental tissue loading.':null;
  // The selected hand's depth words, corrected by the engine's forces; the tag beside the tip names a stop as the card does.
  const pushedBack=drawnHand(c.slot,mounted),felt=feltBy(pushedBack,sandbox.stoppedOn(c.slot),sandbox.layers);
  // From POSE revision 4 the words of contact and of the limit are the drawn tick's own; the ray gives only the distance.
  const cue=nativeId&&!pushedBack?depthCue({inserted:false,contact:false,aboveMm:null}):depth.cue;
  const words=depthWords(cue,pushedBack,felt.stiff,felt.stopped);
  const tagForces=words.limited?pushedBack:pushedBack&&{...pushedBack,contactLimited:false};
  const tag=felt.said===undefined?depthTag(cue,words.text,tagForces,felt.on):touchTag(cue,words,felt,tagForces?handForceText(tagForces,null,felt.said):null);
  const stale=view.episodeDisplay?.stale??[];
  const pendingSlots=view.episodeDisplay?.slotGeometryPending??[];
  return <section ref={controls} className="sandbox-controls" aria-label={handsOnly?'Hands controls':'Sandbox controls'} data-sandbox-run={status.run} data-sandbox-mode={sandbox.mode}
    data-reach-open={sandbox.reach?'true':undefined}
    data-sandbox-baseline={sandbox.baselineRetained?'retained':'missing'} data-sim-seconds={sandbox.clockS??undefined}
    // A button pressed with the mouse does not take the keyboard from the field: what either hand holds stays held.
    onMouseDown={event=>{if((event.target as Element).closest?.('button'))event.preventDefault();}} {...pressCapture}
    data-episode-id={c.episode?.episodeId}>
    <div className="sandbox-top">
    <p role="status" className="sandbox-status"><strong>{status.text}</strong>{!handsOnly&&status.clock&&<> · {status.clock}</>}
      <span className="surgical-note sandbox-model"> · {handsOnly?'Tissue response is a research model':'Research model · uncalibrated'}{!handsOnly&&view.nativeWorldV1?.scalpModulusMpa&&` · Scalp stiffness ${view.nativeWorldV1.scalpModulusMpa} MPa, an assumed generic value`}</span>
      {!handsOnly&&sandbox.native&&releaseNote&&<> · {releaseNote}</>}</p>
    {unavailable&&<p role="alert" className="surgical-warning">{unavailable}</p>}
    <SandboxFault c={c} onLeave={onLeave} onRestartEngine={onRestartEngine}/>
    <div className="sandbox-actions">
      <button type="button" onClick={e=>togglePause(pressStamp(e))} disabled={working||!!unavailable||status.run==='pausing'||(!paused&&!running&&status.run!=='starting')}
        aria-label={paused?'Resume':'Pause'} title={(paused?'Resume':'Pause')+' (K)'}>
        {paused?<Play size={14} aria-hidden="true"/>:<Pause size={14} aria-hidden="true"/>}<span>{paused?'Resume':'Pause'}</span><kbd>K</kbd>
      </button>
      <button type="button" onClick={()=>setConfirming(true)} disabled={working||!!unavailable||!sandbox.baselineRetained} aria-label="Reset"
        title={sandbox.baselineRetained?'Return to this world\'s start':'This session retained no prepared start'}>
        <RotateCcw size={14} aria-hidden="true"/><span>Reset</span>
      </button>
      {!handsOnly&&<button type="button" className="sandbox-inspect" aria-pressed={inspecting} aria-label="Inspect cut" disabled={working||!(running||paused)} onClick={()=>inspectCut()}
      title={inspecting?'Return to the working view (I)':'Move the view to the latest cut so its floor shows (I); again to return'}>
      <ScanSearch size={14} aria-hidden="true"/><span>Inspect cut</span><kbd>I</kbd></button>}
    </div>
    {confirming&&<p role="alert" className="sandbox-confirm"><span>{handsOnly?'Reset discards everything done in this Hands session.':'Reset discards everything done in this Sandbox session.'}</span>
      <button type="button" aria-label="Confirm reset" onClick={()=>{setConfirming(false);void sandbox.reset();}}>Reset</button>
      <button type="button" autoFocus onClick={()=>setConfirming(false)}>Keep working</button></p>}
    {handsOnly&&!inspecting&&slots.map(slot=>{
      const marks=onScreen.tools[slot]?.marks;
      if(!marks?.length)return null;
      const said=feltBy(onScreen.slots[slot],null,sandbox.layers).said;
      return <small className="sandbox-stop-note" role="status" key={slot}>
        {[handName(slot),said,visibilityWords(marks)].filter(Boolean).join(' · ')}
      </small>;
    })}
    {!handsOnly&&<div className="surgical-slots sandbox-hands">
    {inspecting&&cutLine&&<p role="status" className="surgical-note sandbox-cut-line" aria-label="Cut in view">{cutLineText(cutLine,labelled)}</p>}
    {inspectHidden&&<p role="status" className="surgical-note" aria-label="Inspect cut">{inspectHidden==='none'?'No cut to inspect yet.':'The cut\'s floor is hidden by the narrow opening from every near-axis view. Look from another side.'}</p>}
    {slots.map(slot=>{
      const hand=view.slots[slot],tool=view.catalog.find(t=>t.id===hand.instrument),drawn=view.episodeDisplay?.hands[slot];
      const accepted=cardPose?.loopId===nativeId?cardPose:null;
      const seed=!accepted&&sandbox.native&&nativeId?sandbox.handState(slot):null;
      const initial=seed?.engine.id===nativeId?seed:null;
      const card=accepted?.slots[slot]??initial;
      const forces=drawnHand(slot,card?.instrument),live=nativeId?forces:drawn;
      const keys=handKeys(view.catalog.find(t=>t.id===(forces?.instrument??hand.instrument)),suctionGripAvailable(view,slot));
      const what=nativeId?null:heldWhat(view,slot);
      // A placed hold (a retractor held by G, or left in the field) says what the engine has: its load, or no load and what
      // it rests on (POSE revision 3 placedReactionN; the touching answer, from the hand's note or kept while the hand stays there).
      const placedN=forces?.placedReactionN,space=sandbox.workingSpaceAt(slot);
      const placedOwn=!!live?.held&&!live.grip&&keys.take?.type!=='grasp'&&!keys.take?.momentary&&(!what||what==='tissue');
      // What this tool touches, as the engine's tick names it (the late query's answer only on a build without those fields).
      const own=feltBy(forces,sandbox.stoppedOn(slot),sandbox.layers),touched=own.on;
      const holdingOwn=nativeId&&!forces?null:live?.grip&&keys.take?.type==='grasp'&&!what?jawHoldText(forces):placedOwn&&placedN!==undefined?placedHoldText(tool?.name??'Instrument',placedN,false,touched):holdingText(tool?.name,keys,live?live:{grip:hand.grip.length>0||!!view.holds?.[slot],held:false},what,!!(forces?.active??hand.active));
      // An instrument this hand left in the field (native world): it stays a hold; choosing it in the tray takes it back.
      const leftName=c.sandbox.placedInstrument?.(slot),leftTool=view.catalog.find(t=>t.id===leftName)?.name??null;
      const holding=live?.placed?[holdingOwn,`${placedHoldText(leftTool??'A placed instrument',placedOwn?undefined:placedN,true)}${leftTool?' · choose it in the tray to take it back':''}`].filter(Boolean).join(' · '):holdingOwn;
      const bodyHeld=what,note=noteForBodyHold(sandbox.handNote(slot),bodyHeld&&bodyHeld!=='tissue'?bodyHeld:null),change=sandbox.toolChanges[slot];
      // The planned incision under a selected scalpel: where the tip is and how much of the line the engine says is cut (its own cut-edge count).
      const line=sandbox.incisionLine,body=view.operativeExposureV1?.bodies?.scalp,scalp=body?{cut:body.cutCount,edges:body.edgeCount}:null;
      const onLine=!!line&&tool?.id==='scalpel'&&hand.inserted&&!!lineCaptured(line,(c.episodeHand(slot)??hand).position,lineSteering.free);
      const lineText=line&&tool?.id==='scalpel'?lineCardText(onLine,incisionProgress(line,scalp?.cut,scalp?.edges)):null;
      const shown=card??hand;
      const name=card?view.catalog.find(t=>t.id===card.instrument)?.name:tool?.name;
      const unknown=!!nativeId&&!forces&&shown.inserted;
      const forceText=forces?handForceText(forces,touched,own.said):null;
      const visibility=forces&&!inspecting?visibilityWords(onScreen.tools[slot]?.marks):'';
      const limited=forces?.contactLimited&&own.said&&!own.stopped&&!own.said.includes('contact limit');
      const touching=unknown?'Contact and hold unknown':touchingLine([forceText,limited?'held at the contact limit':null].filter(Boolean).join(' · ')||null);
      const depthText=unknown?'Depth, contact and hold unknown':touchDepthText(words,own,forceText);
      const model=handCardModel({slot,touching,line:c.slot===slot?lineText:null,tool:name??shown.instrument,inserted:shown.inserted,active:!!shown.active||sandbox.applying(slot),holding,progress:change?.stage?changeText({...change,stage:change.stage},name??shown.instrument):sandbox.strokeProgress?.(slot as EpisodeSlot)??null,
        stopped:!change?.stage&&change?.message?change.message:null,depth:c.slot===slot?depthText:null,bore:onScreen.bores?.[slot]??null,felt:nativeId?lastStopText(onScreen.stops[slot],sandbox.layers):null,
        space:space?.text??null,
        // Asked for by the user only, of a tool at rest with nothing being changed or brought and nothing switched on.
        spaceAsk:sandbox.spaceAskable(slot)&&!shown.active&&!Object.values(sandbox.toolChanges).some(t=>t.stage),
        rotaryInjury:sandbox.handNote('rotary-'+slot)?.text,
        directInjury:sandbox.handNote('injury-'+slot)?.text,
        injury:c.slot===slot?sandbox.handNote('injury')?.text??null:null,effect:note,selected:c.slot===slot,
        navigation:sandbox.pointerReading?.slot===slot&&view.catalog.find(t=>t.id===(card?.instrument??hand.instrument))?.effect==='navigate'?pointerText(sandbox.pointerReading):null});
      const old=stillDrawn(onScreen.tools[slot],card?.instrument),oldName=old&&(view.catalog.find(t=>t.id===old)?.name??old);
      return <div key={slot} data-hand={slot} data-engine={card?nativeId:undefined} data-instrument={card?.instrument}
        data-drawn-revision={forces?onScreen.revision:undefined} data-revision={card?accepted?.quantum??initial?.engine.revision:undefined} data-sequence={card?accepted?.inputSeq??initial?.engine.inputSeq:undefined} className={'sandbox-hand'+(c.slot===slot?' is-selected':'')} aria-label={handName(slot)}>
        <button type="button" className="sandbox-hand-pick" aria-pressed={c.slot===slot} disabled={c.pending||working} onClick={()=>{c.selectSlot(slot);focusPad();}}
          title={(c.slot===slot?'Selected · Tab takes the other hand':'Take this hand (Tab)')+' · '+model.tool}>
          <strong>{slot} hand</strong><span>{model.tool}</span>
        </button>
        {inspecting&&boreView&&c.slot===slot&&<small role="status" className="sandbox-effect">At inspection · {boreView}</small>}
        <div className="sandbox-hand-row">
          <small className="sandbox-hand-state">{model.state}{oldName&&` · ${oldName} still drawn`}{inspecting&&shown.inserted&&!holdsTissue(drawn)&&' · not drawn here'}</small>
          <div className="sandbox-hand-actions">
            {sandbox.native&&<button type="button" aria-label={`Let go with ${handName(slot).toLowerCase()}`}
              disabled={!shown.instrument||!running||working||sandbox.pausing||!!change?.stage||!operate}
              title={['Let go of the instrument. Press L while moving to throw it.',releaseNote].filter(Boolean).join(' ')}
              onClick={e=>{c.runEpisodeControl({kind:'letGo',slot:slot as EpisodeSlot},pressStamp(e));focusPad();}}>Let go<kbd>L</kbd></button>}
            <button type="button" aria-label={`Withdraw ${handName(slot).toLowerCase()}`} disabled={!shown.inserted||!running||working||sandbox.pausing||!!change?.stage}
              title={!hand.inserted?'Already withdrawn':live?.held&&!live.grip?'Take the instrument off what it holds and withdraw it. Choose another tool to leave it in place.':'Retract along the shaft and withdraw'}
              onClick={e=>{c.runEpisodeControl({kind:'withdraw',slot:slot as 'left'|'right'},pressStamp(e));focusPad();}}>Withdraw</button>
            <button type="button" aria-label={`Bring ${handName(slot).toLowerCase()} to the working point`} disabled={!shown.instrument||!running||working||sandbox.pausing||!!change?.stage||card?.grip||card?.held||live?.grip||live?.held}
              title="Bring the tool to a stand-off just clear of the tissue at the working point (F; point at the field first to choose it)"
              onClick={e=>bringTo(slot,pressStamp(e))}><span>Bring</span><kbd>F</kbd></button>
          </div>
        </div>
        {running&&c.episode?.inputBehind&&
          <small className="sandbox-delay" role="status" aria-label={`${handName(slot)} simulation delay`}>{c.episode.inputBehind}</small>}
        {c.slot===slot&&forces&&onScreen.blade&&<small className="sandbox-line" aria-label={`${handName(slot)} blade`}>{onScreen.blade}</small>}
        {visibility&&<small role="status" className="sandbox-stop-note" aria-label={handName(slot)+' stop visibility'}>{visibility}</small>}
        {forces&&onScreen.tools[slot]?.lineLoad&&<small className="sandbox-line" aria-label={`${handName(slot)} line load`}>
          Line in hand · {onScreen.tools[slot].lineLoad} · G parks it
        </small>}
        {model.lines.map(line=>line.kind==='holding'?<small key="holding" className="sandbox-holding" aria-label={`${handName(slot)} holding`}>{line.text}</small>
          :line.kind==='touching'?<small key="touching" className="sandbox-touching" role="status" aria-label={`${handName(slot)} touching`}>{line.text}</small>
          :line.kind==='progress'?<small key="progress" className="sandbox-progress" aria-label={`${handName(slot)} progress`}>{line.text}</small>
          :line.kind==='stopped'?<small key="stopped" className="sandbox-reason" role="alert" aria-label={`${handName(slot)} tool change stopped`} title={line.text}>{line.text}</small>
          :line.kind==='line'?<small key="line" className="sandbox-line" role="status" aria-label={`${handName(slot)} planned incision`} data-on-line={onLine?'on':'off'}>{line.text}</small>
          :line.kind==='depth'?<small key="depth" className="sandbox-depth" data-engine={depth.engine?.id}
            data-revision={depth.engine?.revision} data-sequence={depth.engine?.inputSeq} role="status" aria-label={`${handName(slot)} depth`} data-depth-state={felt.said?'touching':cue.state}>{line.text}</small>
          :line.kind==='bore'?<small key="bore" className="sandbox-bore" role="status" aria-label={`${handName(slot)} bore depth`}>{line.text}</small>
          :line.kind==='felt'?<small key="felt" className="sandbox-felt" role="status" aria-label={`${handName(slot)} last stop`}>{line.text}</small>
          :line.kind==='spaceAsk'?<button key="spaceAsk" type="button" className="sandbox-space-ask" aria-label={`${handName(slot)} measure working space`}
            title="How far this tool can be angled about its tip here; takes about a second" onClick={()=>{void sandbox.measureSpace(slot);focusPad();}}>{line.text}</button>
          :line.kind==='space'?<small key="space" className="sandbox-space"><span role="status" aria-label={`${handName(slot)} working space`} title={line.text}>{line.text}</span>
            {line.again&&<> <button type="button" className="sandbox-space-ask" aria-label={`${handName(slot)} measure working space`} title="Measure it again"
              onClick={()=>{void sandbox.measureSpace(slot);focusPad();}}>Again</button></>}</small>
          :line.kind==='navigation'?<small key="navigation" className="sandbox-navigation" role="status" aria-label={`${handName(slot)} navigation`}>{line.text}</small>
          :line.kind==='injury'?<small key={line.text} className="sandbox-reason sandbox-injury" role="status" aria-label={`${handName(slot)} injury`}>{line.text}</small>
          :<small key="effect" className={'sandbox-effect is-'+line.tone} data-said={sandbox.handNote(slot)?.at} role="status" aria-label={`${handName(slot)} last effect`} title={/mm³: /.test(line.text)?`${line.text} Region names are the model's labels of the tissue.`:line.text}>{line.text}</small>)}
      </div>;
    })}</div>}
    </div>
    {!handsOnly&&labelled&&nativeId&&sandbox.askReach&&world?.start?.kind==='prepared'&&
      <SandboxReach key={nativeId} episodeId={nativeId} c={c} focusPad={focusPad} disabled={working||asking||changing||(!running&&!paused)}/>}
    {!handsOnly&&<ToolTray c={c} slot={c.slot} mounted={mounted} disabled={!!trayBlock||working||!!unavailable} reason={trayBlock}/>}
    <div role="group" aria-label="Input mode" className="practice-mode sandbox-mode">
      <button type="button" aria-pressed={operate} onClick={e=>sandbox.setMode('operate',pressStamp(e))} title="Steer the selected instrument (M toggles)">
        <MousePointer2 size={13} aria-hidden="true"/> Operate</button>
      <button type="button" aria-pressed={!operate} onClick={e=>sandbox.setMode('navigate',pressStamp(e))} title="Drag moves the camera; no tool input is sent (M toggles)">
        <Move3d size={13} aria-hidden="true"/> Navigate</button>
    </div>
    {!handsOnly&&world&&<WorldSwitch world={world} working={working} asking={askingWorld} setAsking={setAskingWorld}/>}
    {sandbox.mode==='navigate'&&<p className="surgical-note">Navigate: drag orbits the camera. Press M or choose Operate to steer.</p>}
    {nativeId&&!inspecting&&!sandbox.reach&&<StopMarkers drawn={onScreen}/>}
    {nativeId&&!inspecting&&!sandbox.reach&&<ArrivalMarkers changes={sandbox.toolChanges}/>}
    {mounted?!inspecting&&!sandbox.reach&&<DepthChip cue={tag} tip={nativeId&&!pushedBack?null:depth.tip}/>/* the inspection hides the instruments, and the tag is the tool's */
      :!handsOnly&&<p className="surgical-note">Choose an instrument from the tray for the empty {c.slot} hand.</p>}
    {/* One input layer for both hands, never remounted on Tab or a tool change: the other hand keeps what it holds. */}
    <div hidden={handsOnly} style={handsOnly?undefined:{display:'contents'}}>
      <LiveManipulation c={c} blocked={blocked} params={params} armed={steering}/>
    </div>
    {!!stale.length&&<details className="surgical-note" aria-label="Stale episode fields">
      <summary>Some views show the starting field</summary><p>{stale.map(field=>episodeStaleFields[field]).join(' · ')}</p></details>}
    {!!pendingSlots.length&&<p className="surgical-note" role="status">Instrument view is catching up · {pendingSlots.map(slot=>`${slot} hand`).join(', ')}</p>}
  </section>;
}
