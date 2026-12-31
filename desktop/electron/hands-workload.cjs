'use strict';
// H1 is a v2 tracker file plus explicit operator actions. Keep the acquisitions
// fixed. Record when each reached the page, even when a control was refused.
const fs = require('node:fs');
const path = require('node:path');
const {setTimeout: delay} = require('node:timers/promises');
const {readHandFile} = require('./sandbox-hand-stream.cjs');

const {Quaternion}=require('three');
const azimuth = Math.PI/12;
// Start and draw at the same physical positions as the short freehand
// exercise. Reserve enough travel for the oblique loaded hold.
const reserveMm=11;
const air=36+3*reserveMm;
function penRotation(yaw,tilt=.28,roll=0) {
  const c=Math.cos(tilt),s=-Math.sin(tilt);
  return [c*Math.sin(roll-yaw/2),c*Math.cos(roll-yaw/2),
    s*Math.sin(roll+yaw/2),s*Math.cos(roll+yaw/2)];
}

function workload(fast) {
  // Terminal sub-mm desk displacements in the Dec 31 measurement (rounded).
  // There was no wire recording. Repeat these as noise, never infer an
  // unseen marker or an orientation from an accepted instrument command.
  const offsets=[[-.095,-.013,-.104],[-.284,-.084,-.081],[-.251,-.069,-.093],
    [-.181,-.034,-.443],[-.236,.038,-.305],[-.154,.029,-.224],[-.051,.04,-.231],[-.01,.019,-.103]];
  // The recorded native terminal command, expressed in the fixed view
  // and rounded. This reconstructs a load, not the missing device path.
  const resting=new Quaternion(-.7877,.4826,.262,-.2792).normalize();
  const grip=resting.toArray();
  const depth=1+3*reserveMm;
  const packets=[],phases=[];
  let t=0;
  const mark=(name)=>phases.push({name,seq:packets.length+1,t});
  const add=(kind,x,y,z,rotation=penRotation(azimuth))=>{
    packets.push({v:2,slot:'right',source:'tracker-right',kind,seq:packets.length+1,epochMs:1_800_000_000_000+t,
      ...kind==='take'&&{scale:3,frame:'desk',...(fast?{steeringRevision:2,speedMmPerSecond:60}:{speedMmPerSecond:15})},
      ...kind!=='end'&&{position:[x*Math.cos(azimuth)-y*Math.sin(azimuth),
        x*Math.sin(azimuth)+y*Math.cos(azimuth),z],quaternion:rotation,active:false,jawOpeningMm:null}});
    t+=40;
  };
  for (const pass of [1,2]) {
    const y=pass===1?0:9;
    mark('take'+pass);
    add('take',-15,y,air);
    mark('approach'+pass);
    for(let i=1;i<=40;i++)add('sample',-15,y,air+(depth-air)*i/40);
    mark('draw'+pass);
    for(let i=1;i<=72;i++)add('sample',-15+30*i/72,y+.24*Math.sin(i*.41),depth+.45*Math.cos(i*.55),
      penRotation(azimuth+.04*Math.sin(i*.32),.28+.035*Math.sin(i*.27),.055*Math.sin(i*.2)));
    if(pass===1){
      mark('press');
      const end=new Quaternion(...packets.at(-1).quaternion);
      // Turn under the 30 deg/s steering limit, then press onto the stop.
      for(let i=1;i<=140;i++)add('sample',15+4*i/140,-18*i/140,depth,
        end.clone().slerp(resting,i/140).toArray());
      for(let i=1;i<=40;i++)add('sample',19,-18,depth-3*reserveMm*i/40,grip);
      mark('hold');
      for(let i=0;i<500;i++){
        if(i===250)mark('still');
        const [dx,dy,dz]=i<250 ? offsets[i%offsets.length] : [0,0,0];
        add('sample',19+dx,-18+dy,1+dz,grip);
      }
      mark('gap');
      add('end');
      t+=130;
      mark('reacquire');
      add('take',19,-18,1,grip);
    }
    mark('lift'+pass);
    const from=pass===1?1:depth,n=pass===1?80:40;
    for(let i=1;i<=n;i++)add('sample',pass===1?19:15,pass===1?-18:y,
      from+(air-from)*i/n,pass===1?grip:penRotation(azimuth));
    mark('withdraw'+pass);
    add('end');
    t+=3500; // Operator actions occur between takes. Actual timestamps are retained separately.
  }
  return {packets,phases};
}

async function prepareH1(js,until,pose,wrist) {
  await until('document.querySelector(".hands-open-plane")?.disabled===false');
  await js('document.querySelector(".hands-setup").open=true');
  await js('document.querySelector(".hands-open-plane").click()');
  await until('!!document.getElementById("plane-depth")');
  await js(`(()=>{
    const el=document.getElementById('plane-depth');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${reserveMm});
    el.dispatchEvent(new Event('input',{bubbles:true}));
  })()`);
  await until('document.getElementById("plane-depth").valueAsNumber==='+reserveMm);
  pose.position[2]=air;
  for(const p of wrist)p[2]+=3*reserveMm;
  await js('document.querySelector(".hands-plane footer button:last-child").click()');
  await until('!!document.querySelector(".hands-setup")');
  await js('document.querySelector(".hands-setup").open=false');
}

// Observe the same accepted poses the real renderer receives. Store a
// row after the sidebar has had a chance to commit this submission.
function auditFeedback(){
  const poses=new Map(),rows=[];
  let prior;
  document.addEventListener('surgical-accepted-pose',({detail:p})=>{
    if(p.loopId!==window.__resectionlabEpisode.id || prior?.quantum===p.quantum)return;
    poses.set(p.quantum,{hand:p.slots.right,before:prior?.slots.right,lagS:p.lagS});
    prior=p;
    if(poses.size>512)poses.delete(poses.keys().next().value);
  });
  document.addEventListener('anatomy-frame',({detail:{serial,engineFrame:f}})=>{
    if(!f?.poseStateId?.startsWith('episode:'+window.__resectionlabEpisode.id+':'))return;
    const p=poses.get(f.poseRevision),h=p?.hand,b=p?.before;
    if(!h||!b||h.instrument!=='scalpel')return;
    const moving=h.position.some((x,i)=>Math.abs(x-b.position[i])>1e-6);
    queueMicrotask(()=>queueMicrotask(()=>{
      const card=document.querySelector('[aria-label="Pen A"]');
      rows.push({serial,revision:f.poseRevision,moving,lagS:p.lagS,inserted:h.inserted,
        state:card?.dataset.handState??null,refusal:card?.querySelector('.hands-refusal')?.textContent});
    }));
  });
  window.h1Feedback=rows;
}

async function exerciseH1({js,send,frame,pose,wrist,write,capture,fast,out}) {
  const {packets,phases}=workload(fast);
  const file=path.join(out,'h1.jsonl');
  fs.writeFileSync(file,packets.map(r=>JSON.stringify(r)).join('\n')+'\n');
  const {rows}=readHandFile(fs.readFileSync(file,'utf8'));
  fs.writeFileSync(path.join(out,'hand-input.jsonl'),rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
  const actions=[],replies=[];
  const now=()=>js('performance.now()');
  const state=()=>js(`(()=>{
    const r=window.__resectionlabEpisode,s=r.poses.newest;
    return {at:performance.now(),revision:s?.quantum,lagS:s?.lagS,paused:r.paused,
      hand:s?.slots.right,card:document.querySelector('.hands-operating')?.innerText,cut:window.penCut};
  })()`);
  const action=async(name,success=true)=>actions.push({name,success,...await state()});
  const wait=async(test,timeout=10000)=>{
    const limit=performance.now()+timeout;
    do { if(await js(test))return true;await delay(50); } while(performance.now()<limit);
    return false;
  };
  const click=async label=>js(`(()=>{const b=document.querySelector('[aria-label="${label}"]');
    if(!b||b.disabled)return false;b.click();return true;})()`);
  const pause=async wanted=>{
    await js('document.activeElement?.blur()');
    for(const type of ['keyDown','keyUp'])
      await send('Input.dispatchKeyEvent',{type,key:'k',code:'KeyK',windowsVirtualKeyCode:75});
    await action(wanted?'pause':'resume',await wait('window.__resectionlabEpisode.paused==='+wanted,3000));
  };
  const update=row=>{
    const previous=pose.position.slice();
    pose.position.splice(0,3,...row.position);
    pose.quaternion.splice(0,4,...row.quaternion);
    for(const p of wrist)for(let k=0;k<3;k++)p[k]+=pose.position[k]-previous[k];
    frame.pens={right:{pen:'A',...pose}};
  };
  await js(`window.h1Receipts=[];window.addEventListener('sandbox-hand-receipt',e=>
    window.h1Receipts.push({...e.detail,at:performance.now()}));true`);
  const audit=process.argv.includes('--audit-hands');
  if(audit)await js('('+auditFeedback+')()');
  const shots=[];
  const origin=await now();
  await delay(60);
  const start=performance.now();
  let shift=0;
  const mounted=`document.querySelector('[aria-label="Place Scalpel in pen A"]')?.innerText==='Reposition' &&
    window.__episodeHarness.lastDrawnFrame?.slots.right?.inserted`;
  for(const row of rows){
    const phase=phases.find(p=>p.seq===row.seq);
    if(phase?.name==='take2'){
      update(row);
      await delay(400);
      await action('reposition',await click('Place Scalpel in pen A'));
      // An inserted pose can precede the acknowledged placement. Pausing
      // before the marker owns it would cancel the second pickup.
      await action('reposition-result',await wait(mounted,6000));
      await pause(true);
      await delay(350);
      await pause(false);
      await wait(mounted+' && document.querySelector(".sandbox-controls")?.dataset.sandboxRun==="running"',3000);
      await delay(400);
      shift=Math.max(0,performance.now()-start-row.tMs);
    }
    const due=start+row.tMs+shift;
    await delay(Math.max(0,due-performance.now()));
    if(phase)phase.at=await now();
    if(row.kind!=='end')update(row);
    // The synthetic acquisition happens here. Keep scheduler lateness
    // separately. There is no camera or assumed inference delay.
    const acquired=Date.now(),lateMs=performance.now()-due;
    const receipt=await write(row.kind,null,0,acquired);
    replies.push({...receipt,acquired,lateMs,roundTripMs:Date.now()-acquired});
    // Do not deliver a burst of artificially simultaneous observations
    // after a late socket round trip.
    if(lateMs>15)shift+=lateMs;
    if(phase?.name==='gap')frame.pens={};
    if(audit && ['press','still','lift1'].includes(phase?.name)){
      // This is a diagnostic run. Never stall the pen on screenshot I/O.
      shots.push(capture('feedback-'+phase.name));
    }
    if(phase?.name.startsWith('withdraw')){
      await action(phase.name,await click('Withdraw scalpel for pen A'));
      const withdrawn=await wait('window.__resectionlabEpisode.poses.newest?.slots.right?.inserted===false');
      await action(phase.name+'-result',withdrawn);
      await capture(phase.name);
    }
  }
  await action('finish',await wait('window.__resectionlabEpisode.poses.newest?.lagS<.1',10000));
  if(audit){
    for(const save of await Promise.all(shots))save();
    const rows=await js('window.h1Feedback');
    const bad=rows.filter(r=>r.state==='Following'&&!r.moving);
    const late=rows.filter(r=>r.inserted && r.lagS>=.1-1e-6 && r.state && r.state!=='Delayed');
    const counts={};
    for(const {state} of rows)counts[state]=(counts[state]??0)+1;
    fs.writeFileSync(path.join(out,'h1-feedback.json'),JSON.stringify({counts,stationaryFollowing:bad.length,
      missedDelays:late.length,rows}));
    console.log('H1 states',counts,'false following',bad.length,'missed delays',late.length);
  }
  const record=await js(`({receipts:window.h1Receipts,commands:window.__resectionlabEpisode.log.sent
    .filter(c=>c.inputAt>=${origin} && !['episodeAck','requestView'].includes(c.command))})`);
  const dispatched=record.receipts.filter(r=>r.status!=='watchdog').map(r=>({
    source:'tracker-right',slot:r.slot,seq:r.seq,inputAt:r.inputAt,dispatchedAt:r.at,automatic:false}));
  // Device transport assigns a private peer name on each connection.
  for(const row of record.receipts)row.source='tracker-right';
  const skipped=rows.filter(row=>!dispatched.some(r=>r.seq===row.seq));
  const result={origin,actions,phases,replies,...record,dispatched,skipped,stopped:null};
  fs.writeFileSync(path.join(out,'hand-stream.json'),JSON.stringify(result,null,1));
  console.log('H1',actions.map(a=>[a.name,a.success,a.revision,a.lagS,a.cut.subSamples]));
}

module.exports={workload,prepareH1,exerciseH1,azimuth,penRotation};
