import {useLayoutEffect,useRef} from 'react';
import type {HandsFrame} from './hands-protocol';
import {usable} from './hands-operation';
import {singlePen} from './hands-routing';
import type {WorkArea} from './hands-position';

export function HandsSetup({frame,area}:{frame:HandsFrame;area?:WorkArea}){
  const c=frame.calibration;
  const camera=(c.step==='intrinsics'&&c.state==='passed')||['desk','tips','volume','check'].includes(c.step);
  const checked=c.step==='check'&&c.state==='passed';
  const site=area?.original?.site;
  const adjusted=area&&Object.values(area.offsets).some(Boolean);
  const pen=checked&&!singlePen(frame)&&c.tipMm?.B!=null?'Pens A & B':'Pen A';
  return <dl className="hands-progress" aria-label="Hands setup">
    <div><dt>Camera</dt><dd data-ready={camera}>{camera?'Calibrated':'Set up'}</dd></div>
    <div><dt>{pen}</dt><dd data-ready={checked}>{checked?'Verified':c.touch?'Checking':'Pending'}</dd></div>
    <div><dt>Patient</dt><dd data-ready={!!site||!!adjusted}>{adjusted?'Adjusted':site?'Selected':'Not set'}</dd></div>
  </dl>;
}

/** Desk millimetres only. This view has no patient, world or tool input.
 * The slower settings refresh must not delay the live marker or its expiry. */
export function HandsPreview(){
  const dot=useRef<SVGGElement>(null),reading=useRef<HTMLOutputElement>(null);
  useLayoutEffect(()=>{
    const pen=dot.current!,label=reading.current!;
    let timer:number|undefined;
    const hide=(message='Show Pen A and your wrist')=>{
      pen.style.visibility='hidden';
      label.textContent=message;
    };
    function track(e:Event){
      const frame=(e as CustomEvent<HandsFrame|null>).detail;
      window.clearTimeout(timer);
      if(!usable(frame))return hide();
      const tip=Object.values(frame.pens).find(p=>p?.pen==='A');
      if(!tip)return hide();
      const [cx,cy]=frame.calibration.center!;
      const [x,y,z]=tip.position;
      timer=window.setTimeout(hide,Math.max(1,frame.epochMs+120-Date.now()));
      if(Math.abs(x-cx)>100||Math.abs(y-cy)>75)return hide('Move Pen A over the paper');
      pen.setAttribute('transform',`translate(${x-cx},${cy-y})`);
      pen.style.visibility='visible';
      label.textContent='Pen A · '+Math.abs(z).toFixed(1)+' mm '+(z<0?'below':'above')+' paper';
    }
    window.addEventListener('sandbox-hands',track);
    return ()=>{window.removeEventListener('sandbox-hands',track);window.clearTimeout(timer);};
  },[]);
  return <figure className="hands-preview">
    <figcaption>Tracking check</figcaption>
    <svg viewBox="-106 -81 212 162" role="img" aria-label="Pen A over the desk, near edge below">
      <rect x="-100" y="-75" width="200" height="150" rx="2"/>
      <path d="M-100 0H100 M0 -75V75" strokeDasharray="2 4"/>
      <path d="M-10 0H10 M0 -10V10"/>
      <g ref={dot} style={{visibility:'hidden'}}>
        <circle r="7"/><circle r="2"/>
      </g>
    </svg>
    <output ref={reading} aria-live="off">Show Pen A and your wrist</output>
    <p className="surgical-note">Move the pen over the paper while the head opens. Tools stay off.</p>
  </figure>;
}
