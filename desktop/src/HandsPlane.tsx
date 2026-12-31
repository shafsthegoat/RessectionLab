import {useLayoutEffect,useRef} from 'react';
import {ArrowDown,ArrowLeft,ArrowRight,ArrowUp,RotateCcw,RotateCw,Undo2} from 'lucide-react';
import {neutralPlane,planeLimits,type PlaneOffsets} from './hands-position';
import type {HandsOperation} from './hands-operation';
import './HandsPlane.css';

type Axis=keyof PlaneOffsets;
const rows=[
  {axis:'depth',label:'Depth',less:'Shallower',more:'Deeper'},
  {axis:'x',label:'Side to side',less:'Left',more:'Right',back:ArrowLeft,next:ArrowRight},
  {axis:'y',label:'Back / forward',less:'Back',more:'Forward',back:ArrowDown,next:ArrowUp},
  {axis:'tilt',label:'Tilt far edge',less:'Down',more:'Up',back:ArrowDown,next:ArrowUp},
  {axis:'roll',label:'Tilt right edge',less:'Down',more:'Up',back:ArrowDown,next:ArrowUp},
  {axis:'turn',label:'Turn',less:'Counterclockwise',more:'Clockwise',back:RotateCcw,next:RotateCw},
] as const;

export function HandsPlane({op,offsets}:{op:HandsOperation;offsets:PlaneOffsets}){
  const first=useRef<HTMLInputElement>(null);
  useLayoutEffect(()=>{first.current?.focus();},[]);
  const change=(axis:Axis,value:number)=>op.previewPlane({...offsets,[axis]:value});
  return <section className="hands-plane" aria-label="Work plane">
    <header>
      <h2>Work plane</h2>
      <button type="button" aria-label="Reset work plane" disabled={!Object.values(offsets).some(Boolean)}
        onClick={()=>op.previewPlane(neutralPlane)}><Undo2 size={14} aria-hidden="true"/>Reset plane</button>
    </header>
    {rows.map(row=>{
      const {axis,label,less,more}=row;
      const value=offsets[axis],limit=planeLimits[axis];
      const unit=axis==='depth'||axis==='x'||axis==='y'?' mm':'°';
      const direction=value===0?'':' '+(value>0?more:less).toLowerCase();
      const reading=Math.abs(value)+unit+direction;
      const nudge=(step:-1|1)=>{
        const text=step<0?less:more;
        const Icon='back' in row?(step<0?row.back:row.next):null;
        const name=label+' · '+text+' 1'+unit;
        return <button type="button" title={name} aria-label={name} disabled={value===step*limit}
          onClick={()=>change(axis,value+step)}>{Icon?<Icon size={15} aria-hidden="true"/>:text}</button>;
      };
      return <div key={axis} className="hands-axis" data-axis={axis} data-shifted={value!==0}>
        <div><label htmlFor={'plane-'+axis}>{label}</label><span>{reading}</span></div>
        <div>{nudge(-1)}
          <input type="range" id={'plane-'+axis} ref={axis==='depth'?first:undefined}
            min={-limit} max={limit} step={1} value={value} aria-valuetext={reading}
            onChange={e=>change(axis,e.currentTarget.valueAsNumber)}/>
          {nudge(1)}</div>
      </div>;
    })}
    <p className="surgical-note">Drag the 3D view to check depth. Tools stay put until you click Place here.</p>
    <footer>
      <button type="button" onClick={()=>op.finishPlane(false)}>Cancel</button>
      <button type="button" onClick={()=>op.finishPlane(true)}>Done</button>
    </footer>
  </section>;
}
