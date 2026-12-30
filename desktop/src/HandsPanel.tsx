import {useEffect,useLayoutEffect,useState} from 'react';
import type {CalibrationStep,HandsControl,HandsFrame} from './hands-protocol';
import './HandsPanel.css';

const steps: CalibrationStep[] = ['camera','intrinsics','desk','tips','volume','check'];
const labels = {
  camera: 'Camera',
  intrinsics: 'Camera intrinsics',
  desk: 'Desk frame',
  tips: 'Pen tips',
  volume: 'Work volume',
  check: 'Tip check',
};
const status = {ready:'Ready',busy:'In progress',passed:'Passed',failed:'Failed'};

// The overlay receives every frame. Only the inspector needs a slower refresh,
// and a disconnect must clear both the visible readings and any buffered frame.
export function subscribeHands(target:Window, update:(frame:HandsFrame|null)=>void) {
  let latest: HandsFrame | undefined;
  let timer: number | undefined;
  function flush() {
    timer = undefined;
    if(latest) {
      update(latest);
      latest = undefined;
      timer = target.setTimeout(flush,250);
    }
  }
  function receive(event: Event) {
    const frame = (event as CustomEvent<HandsFrame|null>).detail;
    if(!frame) {
      latest = undefined;
      target.clearTimeout(timer);
      timer = undefined;
      update(null);
      return;
    }
    latest = frame;
    if(timer === undefined) flush();
  }
  target.addEventListener('sandbox-hands',receive);
  return ()=>{
    target.removeEventListener('sandbox-hands',receive);
    target.clearTimeout(timer);
  };
}

function calibrationAge(date: string) {
  const minutes = Math.floor((Date.now()-Date.parse(date))/60000);
  if(!Number.isFinite(minutes) || minutes<0) return null;
  if(minutes<1) return 'Just saved';
  if(minutes<60) return `Saved ${minutes} min ago`;
  if(minutes<1440) return `Saved ${Math.floor(minutes/60)} h ago`;
  return `Saved ${Math.floor(minutes/1440)} d ago`;
}

type Settings = {
  frame: HandsFrame;
  onControl: (command:HandsControl)=>void;
  hideAtTip: boolean;
  onHideAtTip: (hide:boolean)=>void;
};

export function HandsSettings({frame,onControl,hideAtTip,onHideAtTip}:Settings) {
  const {calibration:c, camera, cameras, recording, replaying} = frame;
  const step = c.step;
  const index = steps.indexOf(step);
  const passed = c.state==='passed';
  const checked = passed && step==='check';
  const busy = c.state==='busy';
  const playing = recording || replaying;
  const locked = busy || playing;
  const next = passed ? steps[index+1] : step;
  const age = c.date && calibrationAge(c.date);
  const check = c.checkMm===undefined ? null : `Tip error ${c.checkMm.toFixed(2)} mm`;
  const saved = [age,checked && check].filter(Boolean).join(' · ');
  const cameraNames = camera && !cameras.includes(camera) ? [camera,...cameras] : cameras;
  return <>
    <label>Camera
      <select value={camera??''} disabled={locked || !cameraNames.length}
        onChange={event=>onControl({kind:'camera',name:event.currentTarget.value})}>
        <option disabled value="">{cameraNames.length ? 'Choose a camera' : 'No cameras found'}</option>
        {cameraNames.map(name=><option key={name} value={name}>{name}</option>)}
      </select>
    </label>
    {frame.error && frame.error!==c.message && <p className="surgical-warning" role="alert">{frame.error}</p>}
    {!cameraNames.length && <p className="surgical-note">Connect the camera and restart the tracker.</p>}
    {camera && <p className="hands-readings">
      {frame.fps>0 ? `${frame.fps.toFixed(1)} fps · ${frame.inferenceMs.toFixed(1)} ms inference` : 'Waiting for camera frames'}
    </p>}
    <details key={checked?'checked':'setup'} open={!checked}>
      <summary>Calibration · {index+1} of {steps.length} · {labels[step]} · {status[c.state]}</summary>
      <p role="status" className={c.state==='failed'?'surgical-warning':'surgical-note'}>{c.message}</p>
      {c.views!==undefined && <p className="hands-readings">
        {c.views} board views{c.rmsPx!==undefined && ` · RMS ${c.rmsPx.toFixed(2)} px`}
      </p>}
      {!checked && check && <p className="hands-readings">{check}</p>}
      {camera && <div className="surgical-actions">
        {next && next!=='camera' && <button type="button" disabled={playing}
          onClick={()=>onControl({kind:'calibrate',step:next})}>
          {busy?'Restart step':`${passed?'Next':c.state==='failed'?'Retry':'Start'} · ${labels[next]}`}
        </button>}
        {passed && step!=='camera' && <button type="button" disabled={locked}
          onClick={()=>onControl({kind:'calibrate',step})}>
          Repeat {labels[step].toLowerCase()}
        </button>}
        {checked && <button type="button" disabled={locked}
          onClick={()=>onControl({kind:'calibrate',step:'intrinsics'})}>Recalibrate</button>}
      </div>}
    </details>
    {saved && <p className="surgical-note">{saved}</p>}
    {camera && <div className="hands-readings">
      {(['A','B'] as const).map(pen=>{
        const residual = c.tipMm?.[pen];
        const slot = (['left','right'] as const).find(side=>frame.pens[side]?.pen===pen);
        return <p key={pen}>Pen {pen} · {residual===undefined?'Uncalibrated':`RMS ${residual.toFixed(2)} mm`}
          {checked && (slot ? ` · ${slot} hand` : ' · Untracked')}</p>;
      })}
    </div>}
    <label>Motion scale
      <select disabled={!checked || locked} value={frame.scale}
        onChange={event=>onControl({kind:'scale',scale:Number(event.currentTarget.value)})}>
        {[1,2,3,4,5].map(scale=><option key={scale} value={scale}>{scale}:1</option>)}
      </select>
    </label>
    <label><input type="checkbox" checked={hideAtTip} onChange={event=>onHideAtTip(event.currentTarget.checked)}/>
      Hide hands over tool tips</label>
    <div className="surgical-actions">
      <button type="button" disabled={!recording && (!checked || replaying)} aria-pressed={recording}
        onClick={()=>onControl({kind:'record',enabled:!recording})}>{recording?'Stop recording':'Record'}</button>
      <button type="button" disabled={!replaying && (busy || recording)} aria-pressed={replaying}
        onClick={()=>onControl({kind:'replay',enabled:!replaying})}>{replaying?'Stop replay':'Replay'}</button>
    </div>
    {checked && <p className="surgical-note">Selected hand · <kbd>Space</kbd> hold to apply · <kbd>G</kbd> take or release · <kbd>X</kbd> extract<br/>
      Both hands · Hold <kbd>C</kbd> to clutch</p>}
  </>;
}

export function HandsPanel({available,onControl}:{available:boolean;onControl?:Settings['onControl']}) {
  const [frame,setFrame] = useState<HandsFrame|null>(null);
  const [hideAtTip,setHideAtTip] = useState(true);
  useEffect(()=>subscribeHands(window,setFrame),[]);
  useLayoutEffect(()=>()=>{
    delete document.documentElement.dataset.handsMode;
    window.dispatchEvent(new CustomEvent('sandbox-hands-mode',{detail:{enabled:false,hideAtTip:true}}));
  },[]);
  useLayoutEffect(()=>{
    document.documentElement.dataset.handsMode = hideAtTip ? 'hide' : 'show';
    window.dispatchEvent(new CustomEvent('sandbox-hands-mode',{detail:{enabled:true,hideAtTip}}));
  },[hideAtTip]);
  return <section className="surgical-panel hands-panel" aria-label="Hand tracking">
    {!available || !onControl
      ? <p role="status">Restart the desktop with <code>--hands --hand-sources DIR</code> and connect the tracker to the same directory.</p>
      : !frame
      ? <p role="status">Tracker disconnected. Start the tracker with <code>--sockets DIR</code> using the desktop’s hand sources directory.</p>
      : <HandsSettings frame={frame} onControl={onControl} hideAtTip={hideAtTip} onHideAtTip={setHideAtTip}/>}
  </section>;
}
