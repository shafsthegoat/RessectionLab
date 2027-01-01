'use strict';
// Ten disjoint 10 mm pen strokes, 2 mm apart. Fixed desk registration and camera.
// Twenty: the second ten return half-way between them and leave ribs of about 1 mm.
// The only tissue evidence used while driving is a lift before crossing.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {setTimeout:delay}=require('node:timers/promises');
const {azimuth,penRotation}=require('./hands-workload.cjs');

async function prepareIncisions({win,js,send,until}){
  // Use the visible centre of the scalp once. Do not fit the plane to
  // individual cuts, or change the plane after mounting the blade.
  win.setContentSize(1440,900);
  await until('innerWidth===1440&&innerHeight===900&&document.querySelector(".hands-pick")?.disabled===false');
  await delay(400);
  const point=await js(`(()=>{
    const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();
    const x=Math.round(r.left+r.width/2),y=Math.round(r.top+r.height/2);
    let site=null;
    document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'site',x,y,reply:s=>site=s}}));
    return {x,y,site};
  })()`);
  assert(point.site?.point&&point.site?.normal,'No visible centre surface');
  await js('document.querySelector(".hands-pick").click()');
  await until('document.querySelector(".hands-pick").getAttribute("aria-pressed")==="true"');
  for(const type of ['mousePressed','mouseReleased'])
    await send('Input.dispatchMouseEvent',{type,x:point.x,y:point.y,button:'left',buttons:type==='mousePressed'?1:0,clickCount:1});
  await until('document.querySelector(".hands-pick").getAttribute("aria-pressed")==="false"');
  await delay(300);
  point.paper=await js(`(()=>{let p=null;
    window.dispatchEvent(new CustomEvent('hands-preview-probe',{detail:{slot:'right',reply:v=>p=v.paper}}));return p;})()`);
  point.gap=point.paper.reduce((d,x,i)=>d+(x-point.site.point[i])*point.site.normal[i],0);
  assert(Math.abs(point.gap-.25)<.01,'STOP. Bad surface registration before adjusting depth');
  // The synthetic 35 mm descent ends 1 mm above the physical desk.
  // Reserve a fixed cutting depth before that descent, at 3:1 scale.
  await js('document.querySelector(".hands-setup").open=true');
  await until('document.querySelector(".hands-open-plane")?.disabled===false');
  await js('document.querySelector(".hands-open-plane").click()');
  await until('!!document.getElementById("plane-depth")');
  point.depthMm=3;
  for(let j=0;j<point.depthMm;j++){
    await js('document.querySelector(\'[aria-label="Depth · Deeper 1 mm"]\').click()');
    await until('document.getElementById("plane-depth").valueAsNumber==='+ (j+1));
  }
  await js('document.querySelector(".hands-plane footer button:last-child").click()');
  await until('!!document.querySelector(".hands-setup")');
  await js('document.querySelector(".hands-setup").open=false');
  return point;
}

/** Desk millimetres across the strokes, at the 3:1 scale of the pen. */
const lineOf=stroke=>stroke<10?(stroke-4.5)*6:(14.5-stroke)*6-3;

function pattern(count=10){
  const points=[];
  const c=Math.cos(azimuth),s=Math.sin(azimuth);
  const air=36,depth=1;
  let x=-15,y=0,z=air;
  function sample(stroke,phase,u,v,height,quaternion=penRotation(azimuth)){
    x=u;y=v;z=height;
    points.push({stroke,phase,position:[c*x-s*y,s*x+c*y,z],quaternion});
  }
  function transit(stroke,phase,u,v,height,count){
    const a=x,b=y,d=z;
    for(let j=1;j<=count;j++)sample(stroke,phase,a+(u-a)*j/count,b+(v-b)*j/count,d+(height-d)*j/count);
  }
  for(let stroke=0;stroke<count;stroke++){
    const line=lineOf(stroke);
    transit(stroke,'cross',-15,line,air,18);
    transit(stroke,'approach',-15,line,depth,40);
    for(let i=0;i<72;i++)sample(stroke,'draw',-15+30*(i+1)/72,line+.24*Math.sin(i*.41),
      depth+.45*Math.cos(i*.55),penRotation(azimuth+.04*Math.sin(i*.32),.28+.035*Math.sin(i*.27),.055*Math.sin(i*.2)));
    transit(stroke,'lift',15,line,air,40);
    transit(stroke,'air',15,line,air,6);
  }
  return points;
}

async function checkIncisions({win,js,send,capture,write,pose,wrist,before,Vector3,out,placement,frame,environmentStart}){
  const at=process.argv.indexOf('--size');
  const size=at<0?'1440x900':process.argv[at+1];
  assert(['1050x720','1440x900'].includes(size),'Expected --size 1050x720 or 1440x900');
  const [w,h]=size.split('x').map(Number);
  win.setContentSize(w,h);
  await delay(450);
  assert(await js('innerWidth==='+w+'&&innerHeight==='+h));
  const camera=await js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();
    return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  for(let i=0;i<16;i++){
    await send('Input.dispatchMouseEvent',{type:'mouseWheel',...camera,deltaY:-100,deltaX:0});
    await delay(30);
  }
  await delay(350);
  const state=()=>js(`(()=>{const p=window.__resectionlabEpisode.poses.newest,h=p.slots.right,
    f=window.__episodeHarness.lastDrawnFrame;
    return {at:performance.now(),tick:p.quantum,lagS:p.lagS,inserted:h.inserted,contact:h.contact,
      reactionN:h.reactionN,position:h.position,drawn:f.slots.right.position,wall:f.wallRevision,
      removed:window.penCut.subSamples,last:window.penCut.last};
  })()`);
  await js(`window.__strokeFences=[];
    document.addEventListener('anatomy-gpu',({detail:d})=>{
      if(d.completed!==false&&d.completionAt>0)window.__strokeFences.push(d.completionAt);
    });true`);
  const strokes=[],input=[];
  const plan=pattern(process.argv.includes('--twenty-cuts')?20:10);
  // Acquire only when the camera and instrumentation are ready. This
  // neutral take defines the same clock and basis as the first motion.
  const takeAt=Date.now(),{view}=await write('take','anchored',0,takeAt);
  const inward=new Vector3(...view.target).sub(new Vector3(...view.position)).normalize();
  const right=inward.clone().cross(new Vector3(...view.up)).normalize().applyAxisAngle(inward,-azimuth);
  const top=right.clone().cross(inward);
  const start=await state();
  assert(start.inserted&&!start.removed&&pose.position[2]===36);
  const record={size,placement,before,start,takeAt,along:right.toArray(),top:top.toArray(),strokes,input};
  let next=performance.now();
  for(let i=0;i<plan.length;i++){
    const point=plan[i],{phase,stroke,position,quaternion}=point;
    const first=plan[i-1]?.phase!==phase;
    if(first&&phase==='cross'){
      const origin=new Vector3(...before.position).addScaledVector(top,lineOf(stroke)/3).toArray();
      strokes.push({stroke,origin,phases:{}});
    }
    const row=strokes.at(-1);
    // The preceding air check is already the exact starting boundary
    // of this crossover. A second renderer round trip here can turn a
    // single lift check into a spurious tracking timeout.
    if(first){
      if(phase==='cross')row.phases.cross=strokes[stroke-1]?.end??start;
      else row.phases[phase]=await state();
    }
    next+=40;
    await delay(Math.max(0,next-performance.now()));
    for(const p of wrist)for(let k=0;k<3;k++)p[k]+=position[k]-pose.position[k];
    pose.position.splice(0,3,...position);
    pose.quaternion.splice(0,4,...quaternion);
    const at=Date.now(),lateMs=performance.now()-next;
    const reply=await write('sample',null,0,at);
    input.push({...point,at,lateMs,reply});
    if(lateMs>15)next+=lateMs;
    if(reply.status==='gap'||reply.status==='not-owner'){
      await delay(33);
      await write('take','anchored');
      next=performance.now();
    }else assert(['steered','unchanged'].includes(reply.status),JSON.stringify(reply));
    if(phase==='air'&&plan[i+1]?.phase!=='air'){
      const end=row.end=await state();
      const expected=new Vector3(...row.origin).addScaledVector(right,10);
      row.errorMm=new Vector3(...end.drawn).distanceTo(expected);
      row.lifted=!!end.inserted&&!end.contact&&end.reactionN===0&&row.errorMm<1;
      console.log('Stroke',stroke+1,'tick',end.tick,'cut',end.removed-row.phases.approach.removed,
        'lift',row.lifted,'endpoint mm',row.errorMm);
      if(!row.lifted)break; // Do not carry a loaded blade over the next site.
    }
  }
  record.end=await write('end','ended');
  record.fences=await js('window.__strokeFences');
  await delay(800);
  record.settled=await state();
  record.machine={start:environmentStart,end:require('./measure-hands.cjs').environment()};
  fs.writeFileSync(path.join(out,'incisions.json'),JSON.stringify(record));
  await js('document.querySelector(\'[aria-label="Withdraw scalpel for pen A"]\').click()');
  for(let i=0;i<150&&(await state()).inserted;i++)await delay(60);
  assert(!(await state()).inserted,'Could not withdraw');
  frame.hands=[];
  frame.pens={};
  // Inspect the actual cut without the centre marker on top of it.
  await js(`(()=>{const toggle=document.querySelector('.hands-legend input');if(toggle.checked)toggle.click()})()`);
  await delay(450);
  for(const [w,h] of [[1050,720],[1440,900]]){
    win.setContentSize(w,h);
    await delay(450);
    await capture('incisions-'+w);
  }
  console.log('Strokes',strokes.length,'lifted',strokes.filter(s=>s.lifted).length);
}
module.exports={lineOf,pattern,prepareIncisions,checkIncisions};
