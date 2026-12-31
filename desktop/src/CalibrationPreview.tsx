import {useEffect,useState} from 'react';
import {createPortal} from 'react-dom';
import type {CalibrationStep,HandsFrame} from './hands-protocol';
import './CalibrationPreview.css';

type Preview = {
  epochMs:number; step:CalibrationStep; jpeg:string;
  pen?:'A'|'B'; index?:number; faces?:number; ambiguous?:boolean;
  delta?:[number,number,number];
};

const signed=(v:number,minus:string,plus:string)=>Math.abs(v)<.05?'0 mm':
  `${Math.abs(v).toFixed(1)} mm ${v>0?plus:minus}`;

// Only show a completed verification that missed. The camera never
// projects a provisional pen shaft, tip or suggested correction.
export function TipDifference({delta}:{delta?:Preview['delta']}) {
  if(!delta)return null;
  const [x,y,z]=delta;
  const extent=Math.max(5,...delta.map(Math.abs));
  return <div className="tip-difference" aria-label="Last check in desk coordinates">
    <b>Last check</b>
    {([['Left','Right',x],['Near','Far',y],['Below','Above',z]] as const).map(([minus,plus,value])=>
      <div key={plus}>
        <span>{signed(value,minus.toLowerCase(),plus.toLowerCase())}</span>
        <svg viewBox="-52 -6 104 12" aria-hidden="true">
          <path d="M-50 0H50 M0 -5V5" stroke="#879fa4" strokeWidth="0.8"/>
          <circle cx={48*value/extent} r="2.5" fill="#e0f5fb"/>
        </svg>
      </div>)}
  </div>;
}

export function CalibrationPreview({frame}:{frame:HandsFrame}) {
  const [latest,setLatest]=useState<Preview|null>(null);
  const [stalled,setStalled]=useState(false);
  const [visible,setVisible]=useState(true);
  useEffect(()=>{
    let timer:number|undefined;
    const receive=(event:Event)=>{
      const p=(event as CustomEvent<Preview|null>).detail;
      window.clearTimeout(timer);
      setLatest(p);
      setStalled(false);
      if(p)timer=window.setTimeout(()=>setStalled(true),750);
    };
    window.addEventListener('sandbox-hands-preview',receive);
    return ()=>{
      window.removeEventListener('sandbox-hands-preview',receive);
      window.clearTimeout(timer);
    };
  },[]);
  const c=frame.calibration,t=c.touch;
  const target=typeof document==='undefined'?null:document.querySelector('.viewer-shell .rl-viewer');
  // Camera and status updates arrive independently. Keep the same image
  // element mounted across target transitions. Never reuse a previous error.
  const live=!!latest && !stalled;
  const sample=live && frame.fps>0 && latest.step===c.step && latest.pen===t?.pen && latest.index===t?.index?latest:null;
  if(!target)return null;
  if(!visible)return <button type="button" onClick={()=>setVisible(true)}>Show camera preview</button>;
  const label=t?.cached?'Check saved fit':t?.index?'Right corner · 2 of 2':'Left corner · 1 of 2';
  const cue={missing:'Show cube',faces:'Show two faces',angle:'Adjust angle',place:'Touch corner',
    pivot:'Rock side to side',hold:'Hold still',settle:'Keep tip planted',retry:'Check position'};
  const difference=t?.phase==='retry' && sample?.index===1 && !sample.ambiguous ? sample.delta : undefined;
  const guide=!live?'Waiting for camera frames':c.message;
  return createPortal(<section className="calibration-camera" aria-label="Calibration camera preview">
    <header><strong>{t?`Pen ${t.pen} · ${label}`:'Camera alignment'}</strong>
      <span>{live?'Live · primary camera':'Waiting for camera'}</span>
      <button type="button" onClick={()=>setVisible(false)}>Hide preview</button>
    </header>
    <div className="camera-image">
      {latest && <img alt="Live calibration view of the desk" src={'data:image/jpeg;base64,'+latest.jpeg}/>}
      {!live && <span>Waiting for live video</span>}
    </div>
    {t ? <div className="camera-feedback">
      <div className="camera-key">
        <span className="target-key">Tip here</span>
        <span className="face-key">{sample?.faces??'–'} cube {sample?.faces===1?'face':'faces'}</span>
        <strong>{live?cue[t.phase]:'Connecting'}</strong>
      </div>
      <p role="status">{guide}</p>
      {difference ? <TipDifference delta={difference}/> :
        <progress aria-label="Corner progress" value={live?t.progress:0} max="1"/>}
    </div>:<p className="preview-tip">{c.message}</p>}
  </section>,target);
}
