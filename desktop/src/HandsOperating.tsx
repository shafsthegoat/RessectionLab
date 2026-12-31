import {useLayoutEffect,useReducer,useRef} from 'react';
import {ChevronDown,Grid2X2} from 'lucide-react';
import type {PenTools} from './HandsPanel';
import type {HandsFrame} from './hands-protocol';
import {HandsOperation,markers,operating,penSlot} from './hands-operation';
import {restingPen} from './hands-position';
import {toolGroups} from './sandbox';
import './HandsOperating.css';

type Props=PenTools & {frame:HandsFrame;latest:()=>HandsFrame|null};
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
  return <OperatingControls {...props} op={operation.current}/>;
}

export function OperatingControls({c,assignments,frame,op}:Pick<Props,'c'|'assignments'|'frame'> & {op:HandsOperation|null}){
  const {sandbox:s}=c;
  const ready=!!op && !op.frozen && operating(c) && !frame.replaying && !frame.error && !!frame.calibration.center;
  const tools=toolGroups(c.view?.catalog??[]).flatMap(group=>group.tools);
  const name=(id?:string)=>tools.find(t=>t.id===id)?.short;
  const scalpel=tools.find(t=>t.id==='scalpel');
  const open=op?.state.tray;
  const bare=slots.find(slot=>op?.state.mounts[slot]?.carrier==='bare-hand');
  const failure=op && Object.values(op.failed).map(slot=>s.toolChanges[slot]?.message).find(Boolean);
  const warning=op?.message || failure;
  const blade=slots.find(slot=>op?.state.mounts[slot]?.instrument==='scalpel' &&
    op.state.mounts[slot]?.carrier!=='bare-hand');
  const lastCut=slots.filter(slot=>performance.now()-(op?.cutAt?.[slot]??-Infinity)<4000)
    .map(slot=>op?.state.mounts[slot]?.carrier).filter(pen=>pen&&pen!=='bare-hand').join(' + ');
  const hint=frame.replaying?'Replay in progress. Stop replay to pick up a tool.':
    !frame.calibration.center?'Repeat work volume calibration.':
    s.status.run==='paused'?'Resume to pick up tools.':s.mode!=='operate'?'Switch to Operate to pick up tools.':
    op?.frozen?'Tools paused. Release the clutch or press and release C to resume.':
    open?frame.recording?'Click a tool for pen '+op.target+'. Stop recording to use a bare hand.':
      'Click a tool for pen '+op.target+' or open your fingers over a tool and pinch to pick it up.':
    lastCut?'Pen '+lastCut+' cut simulated tissue. Lift clear before moving to another spot. Hold C to pause.':
    blade?'The scalpel follows the pen. Draw along the blade edge on the simulated scalp to cut, even with Space released. Hold C to pause.':
    bare?name(op?.state.mounts[bare]?.instrument)+' in '+bare+' hand. Open your fingers to set it down.':
      'Lift the pen above the paper and equip a tool. Lay the pen flat to stop.';
  return <div className="hands-operating">
    <header><h2>Instruments</h2><span>{frame.scale}:1</span></header>
    {markers.map(pen=>{
      const pending=slots.find(slot=>op?.pending[slot]?.carrier===pen);
      const mounted=slots.find(slot=>op?.state.mounts[slot]?.carrier===pen);
      const slot=penSlot(frame,pen),pose=slot&&frame.pens[slot];
      const tracking=pose&&frame.calibration.center&&!restingPen(pose,frame.calibration.center);
      const waiting=op?.waiting[pen];
      const tool=tools.find(t=>t.id===assignments[pen]);
      const selected=open&&op.target===pen;
      const following=mounted && !op?.frozen && !open && performance.now()-(op?.movingAt?.[mounted]??-Infinity)<350;
      const state=pending?'Placing…':waiting?'Lift pen into view':mounted?
        (tracking&&slot===mounted?(following?'Following · '+slot:slot+' hand'):
        slot&&slot!==mounted?'Use '+mounted+' hand':pose?'Resting':'Show wrist + pen'):
        op?.failed[pen]?'Not placed':op?.resting(pen)?'Set down':tracking?slot+' hand':'Not in view';
      const suggested=tool??scalpel;
      const selectedHand=mounted&&c.slot===mounted;
      return <div className="hands-marker" key={pen} role="group" aria-label={'Pen '+pen}>
        <div><strong>Pen {pen}</strong>{mounted?
          <button type="button" className="hands-select" aria-label={'Select pen '+pen+' for pedals'}
            aria-pressed={!!selectedHand} onClick={()=>c.selectSlot(mounted)}>
            {selectedHand&&!following?'Selected · ':''}{state}</button>:<span>{state}</span>}</div>
        <button type="button" className="hands-picker" disabled={!ready||!!pending||!tools.length}
          aria-label={'Change instrument for pen '+pen} aria-expanded={!!selected}
          onClick={()=>op?.tray(!selected,pen)}>
          <span>{tool?.short??'Choose a tool'}</span><ChevronDown size={15} aria-hidden="true"/>
        </button>
        <div className="hands-place">
          {suggested&&<button type="button" disabled={!ready||!!pending||!!waiting}
            aria-label={'Place '+suggested.short+' in pen '+pen} onClick={()=>op?.choose(pen,suggested.id)}>
            {mounted?'Reposition':tool?'Place here':'Equip '+suggested.short}</button>}
          {waiting||pending||mounted
            ?<button type="button" onClick={()=>op?.park(pen)}>{mounted?'Set down':'Cancel'}</button>
            :tool&&scalpel&&tool.id!==scalpel.id&&<button type="button" disabled={!ready}
                onClick={()=>op?.choose(pen,scalpel.id)}>Scalpel</button>}
        </div>
      </div>;
    })}
    <div className="hands-legend"><span>Left</span><span>Right</span>Rings show pen tips</div>
    <button type="button" className="hands-open-tray" disabled={!open&&(!ready||!tools.length)} aria-pressed={!!open}
      onClick={()=>op?.tray(!open)}>
      <Grid2X2 size={15} aria-hidden="true"/>{open?'Close tray':'3D tool tray'}
    </button>
    <p className={warning?'surgical-warning':'surgical-note'} role="status">{warning||hint}</p>
  </div>;
}
