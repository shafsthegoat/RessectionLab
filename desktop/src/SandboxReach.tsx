import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {ArrowLeft,ChevronLeft,ChevronRight} from 'lucide-react';
import {shaftAxis} from './sandbox';
import {changesAt, evidenceAt, flipAt, groupAt, nearestSite, rankingText, sameReachStart, stopAt, turnBetween, variantName,
  type ReachInspection,type ReachMap,type ReachRequest} from './sandbox-reach';
import type {SurgicalController} from './use-surgical';
import './sandbox-reach.css';

const xyz=(point:number[],digits=1)=>point.map(n=>n.toFixed(digits)).join(', ');
const groupNames={both:'Both directions',current:'A only',saved:'B only',neither:'Neither',unknown:'UNKNOWN'};

function Evidence({map}:{map:ReachMap}) {
  const opening=map.directions[0].apertureMm;
  return <details className="reach-evidence" onToggle={event=>{
    if(event.currentTarget.open)event.currentTarget.querySelector('summary')?.scrollIntoView({block:'start'});
  }}>
    <summary>Directions and model details</summary>
    <p>Inward axes in RAS+ · {turnBetween(map.directions[0].axis,map.directions[1].axis).toFixed(1)}° apart</p>
    {map.directions.map((d,i)=><p key={i}>{i?'B':'A'} · {xyz(d.axis,3)}</p>)}
    <p>One tool{opening>0?' with jaws open '+opening.toFixed(1)+' mm':''}. First rigid contact from outside, with all flaps fixed.</p>
    <p>{map.targets.ras.length.toLocaleString()} {Object.values(map.targets.provenance).join(' / ')} rim points at least {map.targets.spacingMm} mm apart.
      {' '}{map.targets.retainedSamples.filter(n=>!n).length} have no retained target samples.</p>
    <p>{map.variants.length>1?'Estimated vessels vary separately and together by ±1 and ±2 mm. Shrinking can erase a thin label.':
      'No supported vessel estimate to vary. Sensitivity UNKNOWN.'}</p>
    <ul>{map.structures.map(s=><li key={s.id}>{evidenceAt(map,s)}</li>)}</ul>
    <table aria-label="Places reached only by one direction under each vessel change">
      <thead><tr><th>Vessel change</th><th>A only</th><th>B only</th></tr></thead>
      <tbody>{map.comparison.byVariant.map((v,i)=><tr key={i}><td>{variantName(map,i)}</td><td>{v.aOnly}</td><td>{v.bOnly}</td></tr>)}</tbody>
    </table>
  </details>;
}

function ReachInspector({inspection,tool}:{inspection:ReachInspection;tool:string}) {
  const {map,index,select,close}=inspection;
  const first=useRef<HTMLButtonElement>(null);
  const c=map.comparison, n=c.byVariant[0], length=map.targets.ras.length;
  useLayoutEffect(()=>{
    const owner=first.current?.closest('.case-panel');
    if(owner)owner.scrollTop=0;
    first.current?.focus({preventScroll:true});
    const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'){event.preventDefault();close();}};
    window.addEventListener('keydown',escape);
    return ()=>window.removeEventListener('keydown',escape);
  },[map]);
  const advance=(step:number,sensitive=false)=>{
    for(let i=1;i<=length;i++){
      const next=(index+step*i+length)%length;
      if(!sensitive||changesAt(map,next)){select(next);return;}
    }
  };
  return <section className="reach-inspector" aria-label="Reach comparison">
    <button type="button" className="reach-back" ref={first} onClick={close}><ArrowLeft size={14} aria-hidden="true"/>Back to paused field</button>
    <h3>Compare reach</h3>
    <p className={'reach-headline'+(c.reverses?' is-reversal':'')} role="status">{rankingText(map)}</p>
    <p>{tool} · prepared start</p>
    <p>Rigid access only. Soft tissue yields. No shift, retraction or removal.</p>
    <p className="reach-unknown">Vessel coverage and tracts UNKNOWN</p>
    <div className="reach-totals">
      <div><strong>A</strong> Current <span>{n.aOnly} only · {c.alwaysAOnly.length} in all variants</span></div>
      <div><strong>B</strong> Saved <span>{n.bOnly} only · {c.alwaysBOnly.length} in all variants</span></div>
    </div>
    <div className="reach-stepper">
      <button type="button" aria-label="Previous place" onClick={()=>advance(-1)}><ChevronLeft size={15}/></button>
      <span>Place {index+1} of {length}</span>
      <button type="button" aria-label="Next place" onClick={()=>advance(1)}><ChevronRight size={15}/></button>
    </div>
    <div aria-live="polite" className="reach-site" data-reach-site={index}>
      <strong>{groupNames[groupAt(map,index)]}{changesAt(map,index)?' · Sensitive':''}</strong>
      <p>RAS+ {xyz(map.targets.ras[index])} mm</p>
      {map.targets.retainedSamples[index]===0&&<p className="reach-unknown">Label only · no retained tumour sample here</p>}
      {([0,1] as const).map(d=><div key={d} className="reach-stop">
        <p><b>{d?'B':'A'} </b>{stopAt(map,d,index)}</p>
        <p className={map.directions[d].firstFlip[index]?'reach-changes':''}>{flipAt(map,d,index)}</p>
      </div>)}
    </div>
    {c.sensitive>0&&<button type="button" onClick={()=>advance(1,true)}>Next sensitive place</button>}
    <Evidence map={map}/>
  </section>;
}

/** Save is local to this episode. Pause first and read the engine's own accepted orientation for A. */
export function SandboxReach({c,episodeId,disabled,focusPad}:{
  c:SurgicalController;episodeId:string;disabled:boolean;focusPad:()=>void;
}) {
  const {sandbox}=c, inspection=sandbox.reach, slot=c.slot;
  const [saved,setSaved]=useState<number[]|null>(null);
  const [pending,setPending]=useState<ReachRequest|null>(null);
  const [error,setError]=useState('');
  const compare=useRef<HTMLButtonElement>(null);
  const started=useRef<ReachRequest|null>(null),live=useRef(true);
  const active=sandbox.handState(slot), paused=!!c.episode?.paused;
  const ready=active?.engine.id===episodeId&&active.inserted&&!active.active&&!!active.instrument&&!disabled;
  const tool=c.view?.catalog.find(t=>t.id===(inspection?.map.instrument??active?.instrument))?.name??'Instrument';
  const {askReach,reachCase,setReach}=sandbox;
  const close=()=>{
    started.current=null;setPending(null);setReach(null);
    requestAnimationFrame(()=>{
      const button=compare.current;
      const panel=button?.closest('.case-panel');
      // The hand cards stick to the top. A focus scroll from the bottom
      // of the variant table can put the launch button behind them.
      if(panel)panel.scrollTop=0;
      button?.focus({preventScroll:true});
    });
  };
  useEffect(()=>{live.current=true;return ()=>{live.current=false;};},[]);
  useEffect(()=>{
    if(!pending||!paused||!askReach||started.current===pending)return;
    started.current=pending;
    const valid=()=>live.current&&started.current===pending;
    askReach(pending).then(reply=>{
      if(!valid())return;
      if(reply.status!=='map'){setError(reply.reason);return;}
      if(reply.map.schema!=='sandbox-reach-v1'||!sameReachStart(reply.map,episodeId,reachCase)||
          reply.map.start.slot!==pending.slot||reply.map.instrument!==pending.instrument){
        setError('This result belongs to another tool or session. Compare again.');return;
      }
      const tip=sandbox.handState(pending.slot)?.position;
      setReach({map:reply.map,index:tip?nearestSite(reply.map,tip):0});
    }).catch((e:unknown)=>{if(valid())setError(e instanceof Error?e.message:'Comparison unavailable. Try again.');})
      .finally(()=>{if(valid())setPending(null);});
  },[pending,paused,askReach,episodeId,reachCase]);
  useEffect(()=>{
    if(!pending)return;
    const timeout=setTimeout(()=>{started.current=null;setPending(null);setError('Comparison timed out. Pause and try again.');},60000);
    return ()=>clearTimeout(timeout);
  },[pending]);
  function save() {
    const hand=sandbox.handState(slot);
    if(!hand?.inserted||hand.active||hand.engine.id!==episodeId)return;
    setSaved([...hand.quaternion]);setError('');
    if(!paused)focusPad();
  }
  function run(inputAt:number) {
    const hand=sandbox.handState(slot);
    if(!saved||!hand?.inserted||!hand.instrument||hand.active||!reachCase||hand.engine.id!==episodeId)return;
    setError('');
    if(!paused&&!sandbox.pause(inputAt)){setError('No active episode to pause.');return;}
    setPending({savedQuaternion:saved,slot,instrument:hand.instrument,caseHash:reachCase,episodeId});
  }
  return <>
    {inspection&&<ReachInspector inspection={{...inspection,close}} tool={tool}/>}
    <details className="reach-launch">
      <summary>Compare reach</summary>
      <p>{!ready?'Insert an inactive tool in the selected hand.':
        !saved?'Save the current direction, then tilt the tool.':
        paused?'Compare this direction with B or resume to tilt the tool.':'Tilt with Shift and the arrow keys, then compare with B.'}</p>
      {saved&&<p className="reach-saved" role="status">B saved · RAS+ {xyz(shaftAxis({quaternion:saved}),2)}</p>}
      <div className="sandbox-actions">
        <button type="button" disabled={!ready||!!pending} onClick={save}>{saved?'Replace B':'Save direction'}</button>
        <button type="button" ref={compare} disabled={!saved||!ready||!!pending} onClick={event=>run(event.timeStamp)}>
          {paused?'Compare':'Pause & compare'}</button>
      </div>
      {pending&&<div className="reach-busy"><span role="status">{paused?'Checking vessel outlines…':'Pausing…'}</span>
        <button type="button" onClick={close}>Cancel</button></div>}
      {error&&<p role="alert">{error}</p>}
    </details>
  </>;
}
