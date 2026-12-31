import {useLayoutEffect,useReducer,useRef,type ReactNode,type Ref} from 'react';
import {ChevronDown,Grid2X2,Layers} from 'lucide-react';
import type {PenTools} from './HandsPanel';
import type {HandsFrame} from './hands-protocol';
import {HandsOperation,markers,operating,penSlot} from './hands-operation';
import {singlePen,trackingVisible} from './hands-routing';
import {restingPen} from './hands-position';
import {toolGroups} from './sandbox';
import {HandsPlane} from './HandsPlane';
import './HandsOperating.css';

type Props=PenTools & {frame:HandsFrame;latest:()=>HandsFrame|null;settings:ReactNode};
const slots=['left','right'] as const;

export function HandsOperating(props:Props){
  const latest=useRef(props),operation=useRef<HandsOperation|null>(null);
  const [,refresh]=useReducer(n=>n+1,0);
  useLayoutEffect(()=>{latest.current=props;});
  const episode=props.c.episode?.episodeId;
  useLayoutEffect(()=>{
    const op=new HandsOperation({
      win:window,controller:()=>latest.current.c,latest:()=>latest.current.latest(),
      assign:(pen,id)=>latest.current.onAssign(prev=>({...prev,[pen]:id})),changed:refresh,
    });
    operation.current=op;
    refresh();
    return ()=>{operation.current=null;op.dispose();};
  },[episode]);
  const planeButton=useRef<HTMLButtonElement>(null),wasEditing=useRef(false);
  const editing=!!operation.current?.state.editingPlane;
  useLayoutEffect(()=>{
    if(!editing && wasEditing.current && planeButton.current){
      const menu=planeButton.current.closest('details');
      if(menu)menu.open=true;
      planeButton.current.focus();
    }
    wasEditing.current=editing;
  },[editing]);
  return <OperatingControls {...props} op={operation.current} planeButton={planeButton}/>;
}

export function OperatingControls({c,assignments,frame,op,planeButton,settings}:Pick<Props,'c'|'assignments'|'frame'|'settings'> & {op:HandsOperation|null;planeButton?:Ref<HTMLButtonElement>}){
  const {sandbox:s}=c;
  const area=op?.state.area;
  if(op?.state.editingPlane && area)return <HandsPlane op={op} offsets={area.offsets}/>;
  const single=singlePen(frame);
  const depth=area?.offsets.depth??0;
  const adjusted=area && Object.values(area.offsets).some(Boolean);
  const ready=!!op && !op.frozen && operating(c) && !frame.replaying && !frame.error && !!frame.calibration.center;
  const tools=toolGroups(c.view?.catalog??[]).flatMap(group=>group.tools);
  const name=(id?:string)=>tools.find(t=>t.id===id)?.short;
  const scalpel=tools.find(t=>t.id==='scalpel');
  const open=op?.state.tray;
  const bare=slots.find(slot=>op?.state.mounts[slot]?.carrier==='bare-hand');
  const failure=op && Object.values(op.failed).map(slot=>s.toolChanges[slot]?.message).find(Boolean);
  const delay=s.status.run==='running' && c.episode?.inputBehind;
  const warning=op?.message || failure || (delay && delay+'. Stop drawing. Lift straight up or withdraw the blade. Wait for real time before continuing.');
  const blade=slots.find(slot=>op?.state.mounts[slot]?.instrument==='scalpel' &&
    op.state.mounts[slot]?.carrier!=='bare-hand');
  const lastCut=slots.filter(slot=>performance.now()-(op?.cutAt?.[slot]??-Infinity)<4000)
    .map(slot=>op?.state.mounts[slot]?.carrier).filter(pen=>pen&&pen!=='bare-hand').join(' + ');
  const showTracking=trackingVisible(frame,op?.state);
  const hint=frame.replaying?'Replay in progress. Stop replay to pick up a tool.':
    !frame.calibration.center?'Repeat work volume calibration.':
    s.status.run==='paused'?'Resume to pick up tools.':s.mode!=='operate'?'Switch to Operate to pick up tools.':
    op?.frozen?'Tools paused. Release the clutch or press and release C to resume.':
    open?frame.recording?'Click a tool for pen '+op.target+'. Stop recording to use a bare hand.':
      'Click a tool for pen '+op.target+' or open your fingers over a tool and pinch to pick it up.':
    op?.planeParked?'Lift the pen clear of tissue, then click Place here to reconnect.':
    lastCut?'Pen '+lastCut+' cut simulated tissue. Lift clear before moving to another spot. Hold C to pause.':
    blade?'Draw along the blade edge, then lift. Contact cuts even with Space released.':
    bare?name(op?.state.mounts[bare]?.instrument)+' in '+bare+' hand. Open your fingers to set it down.':
      'Hold the pen 3–5 cm above the paper. Keep the cube and wrist in view.';
  return <div className="hands-operating">
    <header><h2>{single&&assignments.A==='scalpel'?'Scalpel':'Instruments'}</h2><span>
      {adjusted && (depth?Math.abs(depth)+' mm '+(depth>0?'deeper':'shallower')+' · ':'Plane adjusted · ')}
      {frame.scale}:1
    </span></header>
    {markers.map(pen=>{
      if(single && pen==='B')return null;
      const pending=slots.find(slot=>op?.pending[slot]?.carrier===pen);
      const mounted=slots.find(slot=>op?.state.mounts[slot]?.carrier===pen);
      const slot=penSlot(frame,pen),pose=slot&&frame.pens[slot];
      const tracking=pose&&frame.calibration.center&&!restingPen(pose,frame.calibration.center);
      const waiting=op?.waiting[pen];
      const tool=tools.find(t=>t.id===assignments[pen]);
      const selected=open&&op.target===pen;
      const recent=mounted && !slot && performance.now()-(op?.visibleAt?.[mounted]??-Infinity)<230;
      const following=mounted && ready && !open && performance.now()-(op?.movingAt?.[mounted]??-Infinity)<230;
      const state=pending?'Placing…':waiting?'Lift pen into view':mounted?
        (!ready||open?'Paused':recent||tracking&&slot===mounted?
          (following?'Following · '+mounted:mounted+' hand'):
        slot&&slot!==mounted?'Use '+mounted+' hand':pose?'Resting':'Show wrist + pen'):
        op?.failed[pen]?'Not placed':op?.resting(pen)?'Set down':tracking?slot+' hand':'Not in view';
      const suggested=tool??scalpel;
      const selectedHand=mounted&&c.slot===mounted;
      const resident=op?.bladeSlot(pen);
      return <div className="hands-marker" key={pen} role="group" aria-label={'Pen '+pen}>
        <div><strong>Pen {pen}</strong>{mounted&&(!single||!selectedHand)?
          <button type="button" className="hands-select" aria-label={'Select pen '+pen+' for pedals'}
            aria-pressed={!!selectedHand} onClick={()=>c.selectSlot(mounted)}>
            {selectedHand&&!following?'Selected · ':''}{state}</button>:<span>{state}</span>}</div>
        {(!single||tool&&tool.id!==scalpel?.id)&&<button type="button" className="hands-picker" disabled={!ready||!!pending||!tools.length}
          aria-label={'Change instrument for pen '+pen} aria-expanded={!!selected}
          onClick={()=>op?.tray(!selected,pen)}>
          <span>{tool?.short??'Choose a tool'}</span><ChevronDown size={15} aria-hidden="true"/>
        </button>}
        <div className="hands-place">
          {suggested&&<button type="button" disabled={!ready||!!pending||!!waiting}
            aria-label={'Place '+suggested.short+' in pen '+pen} onClick={()=>op?.choose(pen,suggested.id)}>
            {mounted?'Reposition':tool?'Place here':'Equip '+suggested.short}</button>}
          {waiting||pending||mounted
            ?<button type="button" key="park" onClick={()=>op?.park(pen)}>{mounted?'Set down':'Cancel'}</button>
            :tool&&scalpel&&tool.id!==scalpel.id&&<button type="button" disabled={!ready}
                onClick={()=>op?.choose(pen,scalpel.id)}>Scalpel</button>}
          {resident&&!waiting&&!pending&&<button type="button" disabled={!ready||!!open||s.handBusy(resident)}
              aria-label={'Withdraw scalpel for pen '+pen}
              title="Disconnect the pen and retract the blade along its shaft. Contact can cut during withdrawal."
              onClick={()=>op?.withdraw(pen)}>Withdraw</button>}
        </div>
      </div>;
    })}
    <p className={warning?'surgical-warning':'surgical-note'} role="status">{warning||hint}</p>
    <details className="hands-setup" open={open||frame.recording||frame.replaying||!!frame.error||undefined}>
      <summary>Tools &amp; settings</summary>
      <div className="hands-legend">
        <label><input type="checkbox" checked={showTracking}
          disabled={!op||!!open} onChange={e=>op?.showTracking(e.currentTarget.checked)}/>Show tracking</label>
        {showTracking&&<><span>Left</span><span>Right</span></>}
      </div>
      <div className="hands-options">
        <button type="button" className="hands-open-tray" disabled={!open&&(!ready||!tools.length)} aria-pressed={!!open}
          onClick={()=>op?.tray(!open)}>
          <Grid2X2 size={15} aria-hidden="true"/>{open?'Close tray':'3D tool tray'}
        </button>
        <button type="button" className="hands-open-plane" ref={planeButton} disabled={!area||!!open||frame.recording||frame.replaying||!!frame.error}
          title={frame.recording||frame.replaying?'Stop recording or replay to adjust the plane.':
            open?'Close the tray to adjust the plane.':'Park tools and adjust the work plane'}
          onClick={()=>op?.editPlane()}>
          <Layers size={15} aria-hidden="true"/>Work plane
        </button>
      </div>
      {settings}
    </details>
  </div>;
}
