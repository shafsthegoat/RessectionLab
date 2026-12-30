import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import type {Dispatch,SetStateAction} from 'react';
import type {CalibrationStep,HandsControl,HandsFrame} from './hands-protocol';
import type {SurgicalController} from './use-surgical';
import {toolGroups,toolChangeText} from './sandbox';
import {pressCapture,pressStamp} from './press-stamp';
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
type PenTools = {
  c: SurgicalController;
  assignments: PenAssignments;
  onAssign: Dispatch<SetStateAction<PenAssignments>>;
};

const penSlot=(frame:HandsFrame,pen:Pen)=>(['left','right'] as const).find(slot=>frame.pens[slot]?.pen===pen);
type InstrumentControls = PenTools & {
  latest:()=>HandsFrame|null;
  report:(message:string)=>void;
};

function penControls(pen:Pen,frame:HandsFrame,{c,assignments,onAssign,latest,report}:InstrumentControls) {
  const slot=penSlot(frame,pen);
  const {sandbox}=c;
  const catalog=c.view?.catalog??[];
  const assigned=assignments[pen]??'';
  const tool=catalog.find(tool=>tool.id===assigned);
  const hand=slot && sandbox.handState(slot);
  const change=slot && sandbox.toolChanges[slot];
  const mounted=hand && catalog.find(tool=>tool.id===hand.instrument);
  const running=sandbox.status.run==='running' && !sandbox.pausing && !sandbox.ending && !sandbox.resetting;
  const blocked=!running || sandbox.mode!=='operate' || c.pending || !!c.preview || frame.replaying ||
    !slot || !hand || sandbox.handBusy(slot) || !!change?.stage;
  const same=!!tool && tool.id===hand?.instrument;
  const canBring=same && !hand?.held && !hand?.grip;
  const execute=(action:'choose'|'bring',inputAt:number)=>{
    // The inspector refreshes at 4 Hz. Never redirect a click to a different
    // hand if the pen changed wrists or disappeared before the press ended.
    const now=latest();
    const age=now && Date.now()-now.epochMs;
    if(!now || !slot || penSlot(now,pen)!==slot || now.replaying ||
       now.calibration.step!=='check' || now.calibration.state!=='passed' || age===null || age< -1 || age>120){
      report(`Pen ${pen} tracking changed. Check the hand and try again.`);
      return;
    }
    if(blocked || !tool || sandbox.handBusy(slot))return;
    const actual=sandbox.handState(slot);
    if(!actual || (action==='choose' && actual.instrument===tool.id) ||
       (action==='bring' && (actual.instrument!==tool.id || actual.held || actual.grip)))return;
    report('');
    c.selectSlot(slot);
    if(action==='choose')void sandbox.chooseTool(slot,tool.id,inputAt);
    else void sandbox.bring(slot,null,inputAt);
    if(typeof document!=='undefined')document.querySelector<HTMLElement>('[aria-label="Manipulation pad"]')?.focus({preventScroll:true});
  };
  return <div className="hands-pen-tools" role="group" aria-label={`Pen ${pen} controls`} {...pressCapture}>
    <select aria-label={`Instrument for pen ${pen}`} value={tool?.id??''} disabled={!catalog.length || frame.replaying}
      onChange={event=>{
        const id=event.currentTarget.value;
        onAssign(previous=>({...previous,[pen]:id}));
        report('');
      }}>
      <option value="">Choose an instrument</option>
      {toolGroups(catalog).map(group=><optgroup label={group.category} key={group.category}>
        {group.tools.map(tool=><option key={tool.id} value={tool.id}>{tool.name}</option>)}
      </optgroup>)}
    </select>
    <div className="surgical-actions">
      <button type="button" aria-label={`Choose instrument for pen ${pen}`} disabled={blocked || !tool || same}
        onClick={event=>execute('choose',pressStamp(event))}>Choose</button>
      <button type="button" aria-label={`Bring pen ${pen} to the working point`} disabled={blocked || !canBring}
        onClick={event=>execute('bring',pressStamp(event))}>Bring</button>
    </div>
    {slot && <p className="surgical-note">
      {change?.stage?toolChangeText[change.stage]:change?.message??(mounted?`Mounted · ${mounted.name}`:'Empty hand')}
      {same && (hand?.held || hand?.grip) && ' · Release before bringing'}
    </p>}
  </div>;
}

type Settings = {
  frame: HandsFrame;
  onControl: (command:HandsControl)=>void;
  hideAtTip: boolean;
  onHideAtTip: (hide:boolean)=>void;
  instruments?: InstrumentControls;
};

export function HandsSettings({frame,onControl,hideAtTip,onHideAtTip,instruments}:Settings) {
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
      {checked && instruments && <p className="surgical-note">Choose equips the tracked hand. Bring moves its instrument to the working point.</p>}
      {(['A','B'] as const).map(pen=>{
        const residual = c.tipMm?.[pen];
        const slot = penSlot(frame,pen);
        return <div key={pen}>
          <p>Pen {pen} · IDs {pen==='A'?'0–4':'10–14'} · {residual===undefined?'Uncalibrated':`RMS ${residual.toFixed(2)} mm`}
            {checked && (slot ? ` · ${slot} hand` : ' · Untracked')}</p>
          {checked && instruments && penControls(pen,frame,instruments)}
        </div>;
      })}
      {checked && instruments && instruments.c.sandbox.status.run!=='running' && <p className="surgical-note">Resume Sandbox to change tools.</p>}
      {checked && instruments && instruments.c.sandbox.mode!=='operate' && <p className="surgical-note">Select Operate to use pen controls.</p>}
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
    {checked && <details className="hands-keys">
      <summary>Keys, pedals and load</summary>
      <p className="surgical-note">Left pedal · Hold <kbd>C</kbd> to clutch both hands.<br/>
        Middle pedal · <kbd>G</kbd> take or release.<br/>
        Right pedal · Hold <kbd>Space</kbd> to apply.<br/>
        <kbd>X</kbd> extract · <kbd>Tab</kbd> switch selected hand.</p>
      <p className="surgical-note">Hold <kbd>C</kbd> + <kbd>Space</kbd> and move the pen in your right hand to orbit. Push or pull to zoom.</p>
      <p className="surgical-note">The pale rectangle shows the 200 × 150 mm desk area. It previews at focus until a pen anchors it. With two pens, Tab selects the anchor. Dashed edges sit behind anatomy.</p>
      <p className="surgical-note">Park a pen on the far tray with the tip on the desk beyond the far crosses. Pinch with your bare left thumb and index finger to close forceps. Spread them to open.</p>
      <p className="surgical-note">Simulator tip load · display bands<br/>
        <span style={{color:'#80c8ef'}}>Blue</span> · Below 0.005 N<br/>
        <span style={{color:'#f9c462'}}>Amber</span> · 0.005 N to below 0.1 N<br/>
        <span style={{color:'#ff695f'}}>Red</span> · 0.1 N or more<br/>
        No ring · Unknown</p>
    </details>}
  </>;
}

export function HandsPanel({available,onControl,...tools}:PenTools & {available:boolean;onControl?:Settings['onControl']}) {
  const [frame,setFrame] = useState<HandsFrame|null>(null);
  const current = useRef<HandsFrame|null>(null);
  const [problem,setProblem] = useState('');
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
  return <section className="surgical-panel hands-panel" aria-label="Hand tracking">
    {!available || !onControl
      ? <p role="status">Restart the desktop with <code>--hands --hand-sources DIR</code> and connect the tracker to the same directory.</p>
      : !frame
      ? <p role="status">Tracker disconnected. Start the tracker with <code>--sockets DIR</code> using the desktop’s hand sources directory.</p>
      : <HandsSettings frame={frame} onControl={onControl} hideAtTip={hideAtTip} onHideAtTip={setHideAtTip}
          instruments={{...tools,latest:()=>current.current,report:setProblem}}/>}
    {frame && problem && <p role="status" className="surgical-warning">{problem}</p>}
  </section>;
}
