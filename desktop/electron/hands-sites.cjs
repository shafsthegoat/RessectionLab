'use strict';
// Hidden, synthetic checks of the real saved-fit controls, submitted guide
// transforms, the displayed surface and native feedback on an intact head.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const net=require('node:net');
const path=require('node:path');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {setTimeout:delay}=require('node:timers/promises');
const {Vector3}=require('three');
const {azimuth,penRotation}=require('./hands-workload.cjs');
const {drawnHand}=require('./sandbox-opening.cjs');
const vec=a=>new Vector3(...a);
const field='document.querySelector("[data-accepted-tools][data-steer-projection]")';
const panel='document.querySelector(".hands-panel")';
const ready=`document.querySelector('[data-sandbox-run="running"]') &&
  document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && window.__episodeHarness.frames>5`;

async function checkSites({win,js,send,capture,until,directory,out,penWriter,sizes}){
  const option=process.argv.indexOf('--place-sites');
  const frames=JSON.parse(fs.readFileSync(process.argv[option+1],'utf8'));
  assert(frames[2].touch.cached&&frames.at(-1).step==='check'&&frames.at(-1).state==='passed');
  const [cx,cy]=frames.at(-1).center;
  const pose={position:[cx,cy,12],quaternion:penRotation(azimuth)};
  const frame={v:1,cameras:['Synthetic camera'],camera:'Synthetic camera',fps:30,inferenceMs:9,scale:3,
    hands:[],pens:{},recording:false,replaying:false,calibration:frames[0]};
  const tracker=net.connect(path.join(directory,'hands.sock'));
  await once(tracker,'connect');
  const commands=[];
  createInterface({input:tracker}).on('line',line=>commands.push(JSON.parse(line)));
  const timer=setInterval(()=>tracker.write(JSON.stringify({...frame,epochMs:Date.now()})+'\n'),33);
  const {write,close}=penWriter(pose);
  const results={calibration:frames,points:[],commands};
  const save=()=>fs.writeFileSync(path.join(out,'sites.json'),JSON.stringify(results,null,2));
  const time=()=>js('performance.now()');
  const press=async button=>{
    await until(button+'?.disabled===false');
    await js(button+'.click()');
    await delay(95);
  };
  const loadFit=async()=>{
    const start=await time();
    frame.calibration=frames[0];frame.pens={};
    const controls=async (label,step)=>{
      const n=commands.length;
      await press(`[...document.querySelectorAll('.hands-panel button')].find(b=>b.textContent===${JSON.stringify(label)})`);
      assert(commands.slice(n).some(c=>c.kind==='calibrate'&&c.step===step));
    };
    await controls('Next · Desk frame','desk');
    frame.calibration=frames[1];
    await controls('Next · Pen tips','tips');
    frame.calibration=frames[2];
    await until(panel+'?.textContent.includes("Check saved fit")');
    for(const f of frames.slice(3)){await delay(50);frame.calibration=f;}
    frame.pens={right:{pen:'A',...pose}};
    return start;
  };
  const probe=(name,data)=>js(`(()=>{let hit=null;
    ${name==='operative-surface-probe'?'document':'window'}.dispatchEvent(new CustomEvent('${name}',{
      detail:{...${JSON.stringify(data)},reply:v=>{hit=v;}}}));
    return hit;})()`);
  const sample=()=>js(`(()=>{const p=__resectionlabEpisode.poses.newest,h=p.slots.right,
    f=__episodeHarness.lastDrawnFrame;
    return {contact:h.contact,limited:h.contactLimited,soft:h.softReactionN,stiff:h.stiffForceN,
      position:h.position,removed:window.__siteRemoved,revision:p.quantum,lagS:p.lagS,
      drawn:f.slots.right.position,wall:f.wallRevision};})()`);
  const button=label=>'document.querySelector('+JSON.stringify('[aria-label="'+label+'"]')+')';
  const clickPoint=async(x,y)=>{
    await press('document.querySelector(".hands-pick")');
    await until('document.querySelector(".hands-pick").getAttribute("aria-pressed")==="true"');
    for(const type of ['mousePressed','mouseReleased'])
      await send('Input.dispatchMouseEvent',{type,x,y,button:'left',buttons:type==='mouseReleased'?0:1,clickCount:1});
    await delay(380);
    assert(await js('document.querySelector(".hands-pick")?.getAttribute("aria-pressed")==="false"'),await js(panel+'.innerText'));
  };
  try{
    win.setContentSize(...sizes[0]);
    results.launchFitAt=await loadFit();
    const preview='document.querySelector(".hands-preview g")';
    await until(preview+'?.style.visibility==="visible"');
    assert(!await js('!!('+ready+')'));
    results.previewAt=await time();
    for(const [w,h] of sizes){
      win.setContentSize(w,h);
      pose.position[0]=cx+(w===1050?-30:40);
      await until(preview+'?.getAttribute("transform")==="translate('+(pose.position[0]-cx)+',0)"');
      await delay(250);
      await capture('preview-'+w);
    }
    console.log('Free-space preview at',results.previewAt);
    save();
    await until(ready);
    assert.equal(await js('window.__resectionlabEpisode.log.started.engine'),'native');
    results.headAt=await time();
    results.nativeStart=await js(`(()=>{const {preparationMs,keptStart,startTimings}=__resectionlabEpisode.log.started;
      return {preparationMs,keptStart,startTimings};})()`);
    console.log('Head ready at',results.headAt);
    await js(`window.__siteRemoved=0;document.addEventListener('surgical-episode-removal',e=>{
      for(const row of e.detail.removed)if(row.slot==='right')window.__siteRemoved+=row.subSamples;
    });true`);
    for(const [w,h] of sizes){
      win.setContentSize(w,h);
      await until(`innerWidth===${w}&&innerHeight===${h}`);
      await delay(300);
      pose.position[0]=cx;
      // Repeat the saved fit with the head available so case opening time
      // and the full interactive calibration time are separately observable.
      const setupAt=await loadFit();
      await until('!!document.querySelector(".hands-pick")');
      assert(!await js('!!document.querySelector(\'[aria-label="Pen B"]\')'));
      for(const [index,dx] of [0,-.115,.115].entries()){
        const dy=w===1050?-.04:.04;
        const {x,y,camera}=await js(`(()=>{const field=${field},r=field.getBoundingClientRect();
          return {x:Math.round(r.left+r.width/2+${dx}*r.height),y:Math.round(r.top+r.height*(.5+${dy})),
            camera:JSON.parse(field.dataset.steerProjection)};})()`);
        const site=await probe('operative-surface-probe',{kind:'site',x,y});
        const pt={w,h,index,x,y,site};
        results.points.push(pt);
        assert(site,'No surface at '+x+', '+y);
        const n=vec(site.normal),p=vec(site.point);
        pt.slopeDeg=n.angleTo(vec(camera.position).sub(p))*180/Math.PI;
        pose.position.splice(0,3,cx,cy,0);
        await clickPoint(x,y);
        const shown=pt.preview=await probe('hands-preview-probe',{slot:'right'});
        assert(shown?.paper&&shown.tip,'No submitted paper or current tip');
        pt.tipErrorMm=vec(shown.tip).distanceTo(vec(shown.paper));
        pt.gapMm=vec(shown.paper).sub(p).dot(n);
        pt.normalProbe=await probe('operative-surface-probe',{kind:'along',
          origin:vec(shown.tip).addScaledVector(n,12).toArray(),direction:n.clone().negate().toArray()});
        pt.probeGapMm=pt.normalProbe?.distance-12;
        save();
        console.log('Place',w,index,'RAS',site.point,'gap',pt.gapMm,pt.probeGapMm,'slope',pt.slopeDeg);
        await capture('paper-'+w+'-'+index);
        assert(pt.gapMm>0&&pt.probeGapMm>0,'STOP. Paper inside the displayed surface. See sites.json');
        assert.equal(pt.normalProbe.object,'source-surface:skin');
        assert(pt.tipErrorMm<.01&&Math.abs(pt.gapMm-pt.probeGapMm)<.01&&Math.abs(pt.gapMm-.25)<.01);
        assert(!await js('window.__episodeHarness.lastDrawnFrame.slots.right.inserted'));
        pose.position[2]=12;
        await delay(300);
        const removed=await js('window.__siteRemoved');
        await press(button('Place Scalpel in pen A'));
        await until('!!'+button('Withdraw scalpel for pen A'));
        await until('!!window.__episodeHarness.lastDrawnFrame.slots.right.visible');
        const air=pt.air=await drawnHand(js,'right');
        pt.mountedAt=await time();
        if(!index)pt.savedToMountMs=pt.mountedAt-setupAt;
        assert(air.inserted&&air.visible&&air.instrument==='scalpel');
        pt.airMm=vec(air.position).sub(p).dot(n);
        const idle=pt.idle=await sample();
        assert(Math.abs(pt.airMm-4.25)<.02&&idle.removed===removed&&!idle.contact&&!idle.limited);
        await capture('mount-'+w+'-'+index);
        await delay(150);
        let previous=performance.now();
        await write('take','anchored');
        const observations=pt.motion=[];
        // Report straight-down contact independently. Voxel material may
        // recede at a point on the displayed skin. Follow with one short
        // stroke along the edge, on the paper, with no new registration.
        const end=20+18;
        for(let i=1;i<=end+12;i++){
          await delay(40);
          const alongMm=Math.min(3,Math.max(0,i-20)/6);
          pose.position[0]=cx+3*alongMm*Math.cos(azimuth);
          pose.position[1]=cy+3*alongMm*Math.sin(azimuth);
          pose.position[2]=i<12?12-i:i>end?i-end:0;
          const sent=performance.now();
          const reply=await write('sample');
          const input={...reply,intervalMs:sent-previous,roundTripMs:performance.now()-sent};
          previous=sent;
          // Keep the failed sample with the preceding poses. A gap ends
          // this trial. A new take would establish a different mapping.
          observations.push({alongMm,z:pose.position[2],input,...await sample()});
          assert(['steered','unchanged'].includes(reply.status),JSON.stringify(input));
        }
        await write('end','ended');
        await delay(220);
        const contact=r=>r.contact||r.limited||r.soft>0||r.stiff>0||r.removed>removed;
        pt.verticalContact=observations.slice(0,20).some(contact);
        pt.firstContactFlagMm=observations.find(o=>o.contact)?.alongMm??null;
        pt.removed=observations.at(-1).removed-removed;
        pt.firstContact=observations.slice(0,end).find(contact)??null;
        const paper=observations[18];
        pt.drawnGapMm=vec(paper.drawn).sub(p).dot(n);
        console.log('Mounted',pt.airMm,'at paper',pt.drawnGapMm,'contact at',pt.firstContact?.alongMm??'none','mm',...(!index?['setup',pt.savedToMountMs]:[]));
        save();
        assert(!await js('!!document.querySelector(".hands-plane")'));
        await press(button('Withdraw scalpel for pen A'));
        await until('window.__episodeHarness.lastDrawnFrame.slots.right.inserted===false');
        await delay(260);
      }
    }
    await js("window.__resectionlabEndSession('Site verification complete')");
    for(const [w] of sizes){
      const points=results.points.filter(p=>p.w===w);
      assert(points[0].savedToMountMs<30000&&points.some(p=>p.slopeDeg>=15));
      assert(points.every(p=>p.drawnGapMm>=0&&p.drawnGapMm<=5&&p.firstContact&&p.removed>0),'Missing contact or drawn clearance');
    }
  }finally{
    clearInterval(timer);close();tracker.end();save();
  }
}
module.exports={checkSites};
