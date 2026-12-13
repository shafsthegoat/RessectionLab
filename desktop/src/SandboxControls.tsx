import {useEffect,useState} from 'react';
import {MousePointer2,Move3d,Pause,Play,RotateCcw} from 'lucide-react';
import {LiveManipulation} from './LiveManipulation';
import {exchangeBlock,sandboxHotkey} from './sandbox';
import type {SurgicalController} from './use-surgical';
import {episodeStaleFields} from './surgical-episode';

const handName=(slot:string)=>slot==='left'?'Left hand':slot==='right'?'Right hand':slot;

/** The Sandbox's own controls: status, Pause/Resume and Reset, Operate/Navigate, the two hands and the steering pad.
 * Everything else the panel shows (exposure label, tool settings, view controls) is the Rehearse panel's own. */
export function SandboxControls({c,blocked,params}:{c:SurgicalController;blocked:boolean;params:Record<string,number>}) {
  const sandbox=c.sandbox,view=c.view,status=sandbox.status;
  const [confirming,setConfirming]=useState(false);
  const paused=status.run==='paused',running=status.run==='running';
  const working=sandbox.resetting||sandbox.ending;
  const operate=sandbox.mode==='operate';
  const toggleMode=()=>sandbox.setMode(operate?'navigate':'operate');
  const togglePause=()=>{if(working)return;if(paused)sandbox.resume();else if(running||status.run==='starting')sandbox.pause();};
  useEffect(()=>{
    const listener=(event:KeyboardEvent)=>{
      const action=sandboxHotkey(event);
      if(!action)return;
      event.preventDefault();
      if(action==='mode')toggleMode();else togglePause();
    };
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  });
  useEffect(()=>{
    if(!confirming)return;
    const listener=(event:KeyboardEvent)=>{if(event.code==='Escape')setConfirming(false);};
    window.addEventListener('keydown',listener);
    return ()=>window.removeEventListener('keydown',listener);
  },[confirming]);
  if(!view)return null;
  const slots=Object.keys(view.slots);
  const steering=operate&&running&&!working;
  const unavailable=!c.episodeAvailable
    ?'Live manipulation needs the binary state stream, which this build does not provide.'
    :view.steppingModelV1?.revision!==3?'This prepared start does not declare the persistent episode, so the Sandbox cannot run it.':null;
  const stale=view.episodeDisplay?.stale??[];
  const pendingSlots=view.episodeDisplay?.slotGeometryPending??[];
  return <section className="sandbox-controls" aria-label="Sandbox controls" data-sandbox-run={status.run} data-sandbox-mode={sandbox.mode}
    data-sandbox-baseline={sandbox.baselineRetained?'retained':'missing'} data-sim-seconds={c.episode?.simulatedS??undefined}
    data-episode-id={c.episode?.episodeId}>
    <header className="rehearsal-heading"><h2>Sandbox</h2><span className="surgical-note">Research model · uncalibrated</span></header>
    <p role="status" className="sandbox-status"><strong>{status.text}</strong>{status.clock&&<> · {status.clock}</>}
      {c.episode?.message&&<> · {c.episode.message}</>}</p>
    {unavailable&&<p role="alert" className="surgical-warning">{unavailable}</p>}
    <div className="sandbox-actions">
      <button type="button" onClick={togglePause} disabled={working||!!unavailable||status.run==='pausing'||(!paused&&!running&&status.run!=='starting')}
        aria-label={paused?'Resume':'Pause'} title={(paused?'Resume':'Pause')+' (K)'}>
        {paused?<Play size={14} aria-hidden="true"/>:<Pause size={14} aria-hidden="true"/>}<span>{paused?'Resume':'Pause'}</span><kbd>K</kbd>
      </button>
      <button type="button" onClick={()=>setConfirming(true)} disabled={working||!!unavailable||!sandbox.baselineRetained} aria-label="Reset"
        title={sandbox.baselineRetained?'Return to the prepared start':'This session retained no prepared start'}>
        <RotateCcw size={14} aria-hidden="true"/><span>Reset</span>
      </button>
    </div>
    {confirming&&<p role="alert" className="sandbox-confirm"><span>Reset discards everything done in this Sandbox session.</span>
      <button type="button" aria-label="Confirm reset" onClick={()=>{setConfirming(false);void sandbox.reset();}}>Reset</button>
      <button type="button" onClick={()=>setConfirming(false)}>Keep working</button></p>}
    <div role="group" aria-label="Input mode" className="practice-mode sandbox-mode">
      <button type="button" aria-pressed={operate} onClick={()=>sandbox.setMode('operate')} title="Steer the selected instrument (M toggles)">
        <MousePointer2 size={13} aria-hidden="true"/> Operate</button>
      <button type="button" aria-pressed={!operate} onClick={()=>sandbox.setMode('navigate')} title="Drag moves the camera; no tool input is sent (M toggles)">
        <Move3d size={13} aria-hidden="true"/> Navigate</button>
    </div>
    <div className="surgical-slots sandbox-hands">{slots.map(slot=>{
      const hand=view.slots[slot],tool=view.catalog.find(t=>t.id===hand.instrument),live=view.episodeDisplay?.hands[slot];
      const held=live?live.grip||live.held:hand.grip.length>0||!!view.holds?.[slot];
      const block=paused||sandbox.pausing?'Paused.':exchangeBlock(hand,{grip:!!live?.grip,held:!!live?.held},held);
      return <div key={slot} className={'sandbox-hand'+(c.slot===slot?' is-selected':'')} aria-label={handName(slot)}>
        <button type="button" aria-pressed={c.slot===slot} disabled={c.pending||working} onClick={()=>c.selectSlot(slot)}>
          <strong>{handName(slot)}</strong><span>{tool?.name??hand.instrument}</span>
          <small>{hand.inserted?'Inserted':'Withdrawn'}{hand.active?' · active':hand.inserted?' · inactive':''}{held?' · holding tissue':''}</small>
        </button>
        <label className="sandbox-select">Instrument<select aria-label={`${handName(slot)} instrument`} value={hand.instrument}
          disabled={!!block||working||!!unavailable||!running}
          onChange={e=>{if(e.target.value!==hand.instrument)sandbox.exchange(slot as 'left'|'right',e.target.value);}}>
          {view.catalog.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        {block&&<small className="sandbox-reason" aria-label={`${handName(slot)} exchange blocked`}>{block}</small>}
        <button type="button" aria-label={`Withdraw ${handName(slot).toLowerCase()}`} disabled={!hand.inserted||!running||working||sandbox.pausing}
          title={hand.inserted?'Retract along the shaft and withdraw':'Already withdrawn'}
          onClick={()=>c.runEpisodeControl({kind:'withdraw',slot:slot as 'left'|'right'})}>Withdraw</button>
      </div>;
    })}</div>
    {sandbox.mode==='navigate'&&<p className="surgical-note">Navigate: drag orbits the camera. Press M or choose Operate to steer.</p>}
    <LiveManipulation key={c.slot+':'+(view.slots[c.slot]?.instrument??'')} c={c} blocked={blocked} params={params} armed={steering}/>
    {!!stale.length&&<details className="surgical-note" aria-label="Stale episode fields">
      <summary>Some views show the starting field</summary><p>{stale.map(field=>episodeStaleFields[field]).join(' · ')}</p></details>}
    {!!pendingSlots.length&&<p className="surgical-note" role="status">Instrument view is catching up · {pendingSlots.map(slot=>`${slot} hand`).join(', ')}</p>}
  </section>;
}
