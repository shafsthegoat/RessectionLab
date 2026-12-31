import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import type {Dispatch,SetStateAction} from 'react';
import type {CalibrationStep,HandsControl,HandsFrame} from './hands-protocol';
import type {SurgicalController} from './use-surgical';
import {HandsOperating} from './HandsOperating';
import {hasHandLoad,penSlot} from './hands-operation';
import {HandsPreview,HandsSetup} from './HandsSetup';
import {CalibrationPreview} from './CalibrationPreview';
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
export function subscribeHands(target:Window, update:(frame:HandsFrame|null)=>void, current?:{current:HandsFrame|null}) {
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
    if(current)current.current=frame;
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

type Pen = 'A'|'B';
export type PenAssignments = Partial<Record<Pen,string>>;
export type PenTools = {
  c: SurgicalController;
  assignments: PenAssignments;
  onAssign: Dispatch<SetStateAction<PenAssignments>>;
};

type Settings = {
  frame: HandsFrame;
  onControl: (command:HandsControl)=>void;
  loaded?:boolean;
  previewOnly?:boolean;
  hideAtTip: boolean;
  onHideAtTip: (hide:boolean)=>void;
};

// Paper coordinates in mm, viewed with NEAR at the bottom.
const marks = [[105,105],[140,105]];
function PenBoard({touch:t}:{touch:NonNullable<HandsFrame['calibration']['touch']>}) {
  const title = `Pen ${t.pen} · ${t.cached?'Check saved fit':t.index?'Check tip':'Pivot on corner'}`;
  return <div className="pen-board">
    <div><strong>{title}</strong><span>{t.cached?'One touch':`${t.index+1} of 2`}</span></div>
    <svg viewBox="-4 -26 253 227" role="img" aria-label={`${title}, target ${t.index+1}. NEAR faces you.`}>
      <text x="122.5" y="-10">FAR</text>
      <text x="122.5" y="195">NEAR</text>
      <rect width="245" height="175" fill="#1a242b" stroke="#798990"/>
      {Array.from({length:35},(_,i)=>i%2===1 &&
        <g key={i} transform={`translate(${i%7*35} ${Math.floor(i/7)*35})`}>
          <rect width="35" height="35" fill="#c1cacf"/>
          <rect x="6" y="6" width="23" height="23" fill="#53616a"/>
        </g>)}
      <rect x="105" y="70" width="35" height="35" fill="none" stroke="var(--teal)" strokeWidth="1"/>
      {marks.map(([x,y],i)=>{
        const done=i<t.index && !t.cached, active=t.index===i;
        return <g key={i} transform={`translate(${x} ${y})`}>
          <circle r={active?10:7} fill="none" stroke="#11232b" strokeWidth="2"/>
          <circle r={active?10:7} fill="none" stroke={active?'var(--teal)':done?'#61cf93':'#d2dfe4'} strokeWidth="1"/>
          <text x={i?21:-21} y="5" stroke="#11232b" strokeWidth="2" paintOrder="stroke"
            fill={active?'var(--teal)':'white'}>{done?'✓':i+1}</text>
        </g>;
      })}
    </svg>
    <progress aria-label="Calibration progress" value={t.progress} max="1"/>
  </div>;
}

export function HandsSettings({frame,onControl,hideAtTip,onHideAtTip,previewOnly,loaded}:Settings) {
  const {calibration:c, camera, cameras, recording, replaying} = frame;
  const step = c.step;
  const index = steps.indexOf(step);
  const passed = c.state==='passed';
  const checked = passed && step==='check';
  const busy = c.state==='busy';
  const playing = recording || replaying;
  const locked = busy || playing || loaded;
  const next = passed ? steps[index+1] : step;
  const age = c.date && calibrationAge(c.date);
  const check = c.checkMm===undefined ? null : `Tip error ${c.checkMm.toFixed(2)} mm`;
  const saved = [age,checked && check].filter(Boolean).join(' · ');
  const cameraNames = camera && !cameras.includes(camera) ? [camera,...cameras] : cameras;
  return <>
    {loaded&&<p className="surgical-note">Lift clear before changing the camera, calibration or scale.</p>}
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
    {camera && !playing && !checked && <CalibrationPreview key={camera} frame={frame}/>}
    <details key={checked?'checked':'setup'} open={!checked}>
      <summary>{c.touch?'Checkerboard calibration':`Calibration · ${index+1} of ${steps.length} · ${labels[step]} · ${status[c.state]}`}</summary>
      {c.touch && <PenBoard touch={c.touch}/>}
      <p role="status" className={c.state==='failed'?'surgical-warning':'surgical-note'}>{c.message}</p>
      {!c.touch && c.views!==undefined && <p className="hands-readings">
        {c.views} board views{c.rmsPx!==undefined && ` · RMS ${c.rmsPx.toFixed(2)} px`}
      </p>}
      {!checked && check && <p className="hands-readings">{check}</p>}
      {camera && <div className="surgical-actions">
        {busy && c.touch?.pen==='B' && <button type="button" disabled={playing}
          onClick={()=>onControl({kind:'singlePen'})}>Use Pen A only</button>}
        {c.touch && <button type="button" disabled={playing}
          onClick={()=>onControl({kind:'calibrate',step:'tips'})}>Redo pen {c.touch.pen}</button>}
        {c.touch && !frame.fps && <button type="button" disabled={playing}
          onClick={()=>onControl({kind:'camera',name:camera})}>Reconnect camera</button>}
        {!c.touch && next && next!=='camera' && <button type="button" disabled={playing}
          onClick={()=>onControl({kind:'calibrate',step:next})}>
          {busy?'Restart step':`${passed?'Next':c.state==='failed'?'Retry':'Start'} · ${labels[next]}`}
        </button>}
        {passed && step!=='camera' && <button type="button" disabled={locked}
          onClick={()=>onControl({kind:'calibrate',step})}>
          Repeat {labels[step].toLowerCase()}
        </button>}
        {checked && c.tipMm?.A!=null && c.tipMm.B==null && <button type="button" disabled={locked}
          onClick={()=>onControl({kind:'addPen'})}>Add Pen B</button>}
        {checked && <button type="button" disabled={locked}
          onClick={()=>onControl({kind:'calibrate',step:'intrinsics'})}>Recalibrate</button>}
      </div>}
    </details>
    {saved && !c.touch && <p className="surgical-note">{saved}</p>}
    {camera && !c.touch && <div className="hands-readings">
      {(['A','B'] as const).map(pen=>{
        const residual = c.tipMm?.[pen];
        if(checked&&pen==='B'&&residual==null)return null;
        const slot = penSlot(frame,pen);
        return <div key={pen}>
          <p>Pen {pen} · IDs {pen==='A'?'0–4':'10–14'} · {residual===undefined?'Uncalibrated':`RMS ${residual.toFixed(2)} mm`}
            {checked && (slot ? ` · ${slot} hand` : ' · Untracked')}</p>
        </div>;
      })}
    </div>}
    {!previewOnly && (!c.touch || playing) && <>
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
    </>}
    {checked && !previewOnly && <details className="hands-keys">
      <summary>Keys, pedals and load</summary>
      <p className="surgical-note">Left pedal · Hold <kbd>C</kbd> to clutch both hands.<br/>
        Middle pedal · <kbd>G</kbd> take or release.<br/>
        Right pedal · Hold <kbd>Space</kbd> to apply.<br/>
        <kbd>X</kbd> extract · <kbd>Tab</kbd> switch selected hand.</p>
      <p className="surgical-note">Hold <kbd>C</kbd> + <kbd>Space</kbd> and move the pen in your right hand to orbit. Push or pull to zoom.</p>
      <p className="surgical-note">The pale rectangle shows the 200 × 150 mm desk area. It stays fixed to the patient until you change its depth, position or angle in Work plane. Tab selects the hand for pedals. Dashed edges sit behind anatomy.</p>
      <p className="surgical-note">Lay a pen flat or rest its tip on the far tray beyond the far crosses to stop moving the tool. Pinch with your bare left thumb and index finger to close forceps. Spread them to open.</p>
      <p className="surgical-note">Simulator tip load · display bands<br/>
        <span style={{color:'#80c8ef'}}>Blue</span> · Below 0.005 N<br/>
        <span style={{color:'#f9c462'}}>Amber</span> · 0.005 N to below 0.1 N<br/>
        <span style={{color:'#ff695f'}}>Red</span> · 0.1 N or more<br/>
        No ring · Unknown</p>
    </details>}
  </>;
}

export function HandsPanel({available,onControl,startup,...tools}:PenTools & {available:boolean;startup?:boolean;onControl?:Settings['onControl']}) {
  const [frame,setFrame] = useState<HandsFrame|null>(null);
  const current = useRef<HandsFrame|null>(null);
  const [hideAtTip,setHideAtTip] = useState(true);
  useEffect(()=>subscribeHands(window,setFrame,current),[]);
  useLayoutEffect(()=>()=>{
    delete document.documentElement.dataset.handsMode;
    window.dispatchEvent(new CustomEvent('sandbox-hands-mode',{detail:{enabled:false,hideAtTip:true}}));
  },[]);
  useLayoutEffect(()=>{
    document.documentElement.dataset.handsMode = hideAtTip ? 'hide' : 'show';
    window.dispatchEvent(new CustomEvent('sandbox-hands-mode',{detail:{enabled:true,hideAtTip}}));
  },[hideAtTip]);
  const checked=frame?.calibration.step==='check' && frame.calibration.state==='passed';
  const previewOnly=startup||tools.c?.sandbox.status.run==='starting';
  const settings=frame && onControl && <HandsSettings frame={frame} onControl={onControl} previewOnly={previewOnly}
    loaded={checked&&!startup&&hasHandLoad(tools.c.sandbox)}
    hideAtTip={hideAtTip} onHideAtTip={setHideAtTip}/>;
  return <section className="surgical-panel hands-panel" aria-label="Hand tracking">
    {!available || !onControl
      ? <p role="status">Restart the desktop with <code>--hands --hand-sources DIR</code> and connect the tracker to the same directory.</p>
      : !frame
      ? <p role="status">Tracker disconnected. Start the tracker with <code>--sockets DIR</code> using the desktop’s hand sources directory.</p>
      : !checked||previewOnly ? <>
        <HandsSetup frame={frame}/>
        {checked&&<HandsPreview/>}
        {settings}
      </>
      : <HandsOperating {...tools} frame={frame} settings={settings} latest={()=>current.current}/>}
  </section>;
}
