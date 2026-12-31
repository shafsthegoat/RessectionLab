import {useLayoutEffect,useMemo,useRef,useState} from 'react';
import {Minus,Plus,RotateCcw} from 'lucide-react';
import {type ReachInspection,type ReachPoint} from '../sandbox-reach';
import {handleRay,openingView,pickDot,projectOutline,reachColours,type ReachCamera,type ReachDot} from './reachProjection';

function point(ctx:CanvasRenderingContext2D,dot:ReachDot) {
  const {x,y,radius:r,group}=dot;
  ctx.beginPath();
  if(group==='both')ctx.arc(x,y,r,0,Math.PI*2);
  else if(group==='neither'||group==='unknown')ctx.rect(x-.78*r,y-.78*r,1.56*r,1.56*r);
  else{
    const s=group==='current'?1:-1;
    ctx.moveTo(x,y-1.15*r*s);ctx.lineTo(x+r,y+.82*r*s);ctx.lineTo(x-r,y+.82*r*s);ctx.closePath();
  }
  ctx.lineWidth=1;ctx.strokeStyle='#0b1015';ctx.fillStyle=reachColours[group];ctx.fill();ctx.stroke();
  if(group==='unknown'){
    ctx.beginPath();ctx.moveTo(x-r,y+r);ctx.lineTo(x+r,y-r);ctx.stroke();
  }
  if(dot.changes){
    ctx.beginPath();ctx.arc(x,y,r+1.1,0,Math.PI*2);
    ctx.lineWidth=2.5;ctx.strokeStyle='#101519';ctx.stroke();
    ctx.lineWidth=1.3;ctx.strokeStyle='#ffffff';ctx.stroke();
  }
}

function paint(ctx:CanvasRenderingContext2D,width:number,height:number,view:ReturnType<typeof projectOutline>,
               inspection:ReachInspection) {
  const {map,index}=inspection,selected=view.sites[index];
  ctx.clearRect(0,0,width,height);
  for(const dot of view.ordered){
    if(dot.x< -20||dot.x>width+20||dot.y< -20||dot.y>height+20)continue;
    ctx.globalAlpha=.48+.52*(dot.depth-view.back)/Math.max(.001,view.near-view.back);
    point(ctx,dot);
  }
  ctx.globalAlpha=1;
  ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 11px system-ui';
  const {x,y,radius}=selected;
  if(view.ordered.includes(selected)&&x>=0&&x<width&&y>=0&&y<height){
    let previous:{x:number;y:number}|null=null;
    const notes:string[]=[];
    for(const [i,dir] of map.directions.entries()){
      const ray=handleRay(selected,view.vector(dir.axis),width,height),label=i?'B':'A';
      if(ray.kind==='axial'){
        notes.push(label+' · end-on, pointing '+(ray.toward?'toward you':'away from you'));
        continue;
      }
      if(ray.kind==='short'){
        notes.push(label+' · rotate to see the shaft');
        continue;
      }
      const hx=ray.x,hy=ray.y;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(hx,hy);
      ctx.strokeStyle='#11171a';ctx.lineWidth=3.4;ctx.stroke();
      ctx.setLineDash(i?[4,3]:[]);ctx.strokeStyle='#f1f5f5';ctx.lineWidth=1.3;ctx.stroke();ctx.setLineDash([]);
      if(previous&&Math.hypot(hx-previous.x,hy-previous.y)<23){
        notes.push('A and B overlap in this view');
        continue;
      }
      previous=ray;
      ctx.beginPath();ctx.arc(hx,hy,10,0,Math.PI*2);ctx.fillStyle='#12191b';ctx.fill();ctx.stroke();
      ctx.fillStyle='#eff8fa';ctx.fillText(label,hx,hy);
    }
    if(notes.length){
      ctx.textAlign='left';ctx.font='11px system-ui';
      notes.forEach((line,i)=>{
        const top=8+18*i;
        ctx.fillStyle='rgba(10,14,16,.9)';ctx.fillRect(8,top,ctx.measureText(line).width+10,18);
        ctx.fillStyle='#cadbd9';ctx.fillText(line,13,top+9);
      });
      ctx.textAlign='center';
    }
    point(ctx,selected);
    ctx.beginPath();ctx.arc(x,y,radius+5,0,Math.PI*2);
    ctx.strokeStyle='#07110e';ctx.lineWidth=5;ctx.stroke();
    ctx.strokeStyle='#82efd0';ctx.lineWidth=2.5;ctx.stroke();
  }
  // Physical scale and positive RAS+ axes rotate with the model.
  ctx.font='11px system-ui';ctx.lineWidth=1;ctx.strokeStyle='#c8d6d5';ctx.fillStyle='#d1ddda';
  const mm=view.perMm*10>width*.35?2:10, bx=width-14-mm*view.perMm,by=height-17;
  ctx.beginPath();ctx.moveTo(bx,by-4);ctx.lineTo(bx,by);ctx.lineTo(width-14,by);ctx.lineTo(width-14,by-4);ctx.stroke();
  ctx.fillText(mm+' mm',(width-14+bx)/2,by-13);
  const axes:ReachPoint[]=[[1,0,0],[0,1,0],[0,0,1]];
  for(const [i,axis] of axes.entries()){
    const p=view.vector(axis),cx=41,cy=height-41;
    ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(cx+p.x*24,cy+p.y*24);ctx.stroke();
    ctx.fillText('RAS'[i],cx+p.x*32,cy+p.y*32);
  }
}

const zoom=(camera:ReachCamera,factor:number)=>({...camera,scale:Math.min(5,Math.max(.65,camera.scale*factor))});

export function ReachOutline({inspection}:{inspection:ReachInspection}) {
  const {map,index,select}=inspection;
  const [size,setSize]=useState({width:1,height:1});
  const [camera,setCamera]=useState<ReachCamera>(openingView);
  const canvas=useRef<HTMLCanvasElement>(null);
  const pointer=useRef<{x:number;y:number;start:ReachCamera;pan:boolean;moved:boolean}|null>(null);
  const {width,height}=size;
  const view=useMemo(()=>projectOutline(map,camera,width,height),[map,camera,width,height]);
  const count=map.comparison.byVariant[0];
  const active=view.sites[index],hidden=!view.ordered.includes(active);
  const outside=active.x<0||active.x>=width||active.y<0||active.y>=height;
  useLayoutEffect(()=>{
    const el=canvas.current!;
    const resize=()=>setSize({width:Math.max(1,el.clientWidth),height:Math.max(1,el.clientHeight)});
    const wheel=(e:WheelEvent)=>{e.preventDefault();e.stopPropagation();setCamera(c=>zoom(c,Math.exp(-e.deltaY*.002)));};
    const observer=new ResizeObserver(resize);
    observer.observe(el);resize();
    el.addEventListener('wheel',wheel,{passive:false});
    return ()=>{observer.disconnect();el.removeEventListener('wheel',wheel);};
  },[]);
  useLayoutEffect(()=>{
    const el=canvas.current!,dpr=window.devicePixelRatio||1;
    el.width=Math.round(width*dpr);el.height=Math.round(height*dpr);
    const ctx=el.getContext('2d')!;
    ctx.scale(dpr,dpr);paint(ctx,width,height,view,inspection);
  },[view,index]);
  // A point chosen with the keyboard can be behind a cut or outside the zoomed area.
  useLayoutEffect(()=>{
    const p=view.sites[index];
    if(width>1&&height>1&&(hidden||p.x<18||p.x>width-18||p.y<18||p.y>height-18)){
      setCamera(c=>({...c,cut:0,panX:c.panX+width/2-p.x,panY:c.panY+height/2-p.y}));
    }
  },[index]);
  return <section className="reach-outline" aria-label="3D tumour outline" data-reach-rendered={width>1?map.targets.ras.length:undefined}
    onDoubleClick={e=>e.stopPropagation()}>
    <div className="reach-bar">
      <strong>3D · Tumour outline</strong>
      <button type="button" aria-label="Zoom out on outline" onClick={()=>setCamera(c=>zoom(c,.8))}><Minus size={14}/></button>
      <button type="button" aria-label="Zoom in on outline" onClick={()=>setCamera(c=>zoom(c,1.25))}><Plus size={14}/></button>
      <button type="button" onClick={()=>setCamera(openingView)}><RotateCcw size={13}/>Opening view</button>
    </div>
    <div className="reach-legend" aria-label="Original outline legend">
      <span><i className="is-both"/>Both {count.both}</span>
      <span><i className="is-a"/>A only {count.aOnly}</span>
      <span><i className="is-b"/>B only {count.bOnly}</span>
      <span><i className="is-neither"/>Neither {count.neither}</span>
      {count.unknown>0&&<span><i className="is-unknown"/>UNKNOWN {count.unknown}</span>}
      <span><i className="is-sensitive"/>Sensitive {map.comparison.sensitive}</span>
    </div>
    <canvas ref={canvas} tabIndex={0} aria-label="Rotate the outline with arrow keys. Select a place to link its source slices."
      data-reach-selection={index}
      onKeyDown={e=>{
        if(!['ArrowRight','ArrowLeft','ArrowUp','ArrowDown','Home'].includes(e.key))return;
        e.preventDefault();e.stopPropagation();
        setCamera(c=>e.key==='Home'?openingView:{...c,yaw:c.yaw+(e.key==='ArrowLeft'?1:e.key==='ArrowRight'?-1:0)*.14,
          pitch:c.pitch+(e.key==='ArrowUp'?1:e.key==='ArrowDown'?-1:0)*.14});
      }}
      onPointerDown={e=>{
        if(e.button!==0)return;
        e.currentTarget.setPointerCapture(e.pointerId);
        pointer.current={x:e.clientX,y:e.clientY,start:camera,pan:e.shiftKey,moved:false};
      }}
      onPointerMove={e=>{
        const p=pointer.current;
        if(!p||!e.currentTarget.hasPointerCapture(e.pointerId))return;
        const dx=e.clientX-p.x,dy=e.clientY-p.y;
        if(!p.moved&&Math.hypot(dx,dy)<3)return;
        p.moved=true;
        const a=p.start;
        setCamera(p.pan?{...a,panX:a.panX+dx,panY:a.panY+dy}:{...a,yaw:a.yaw-.009*dx,pitch:a.pitch-.009*dy});
      }}
      onPointerCancel={()=>{pointer.current=null;}}
      onPointerUp={e=>{
        const p=pointer.current;pointer.current=null;
        if(!p||p.moved)return;
        const r=e.currentTarget.getBoundingClientRect();
        const hit=pickDot(view.ordered,e.clientX-r.left,e.clientY-r.top);
        if(hit!==undefined)select(hit);
      }}/>
    <div className="reach-orbit">
      <label>Hide front <input type="range" min={0} max={95} step={1} value={Math.round(camera.cut*100)}
        onChange={e=>{const cut=e.currentTarget.valueAsNumber/100;setCamera(c=>({...c,cut}));}}/>
        <output>{Math.round(camera.cut*100)}%</output></label>
      <span>{hidden?'Selected point behind cut':outside?'Selected point outside view · Reset with Opening view':
        'Drag to rotate · Shift-drag to pan · Click a point to see it on MRI'}</span>
    </div>
  </section>;
}
