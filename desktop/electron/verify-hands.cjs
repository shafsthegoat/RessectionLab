'use strict';
// Real, hidden app. --pen-follow starts intact, other motion checks need an inserted right tool.
const {app, BrowserWindow} = require('electron');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const {createInterface} = require('node:readline');
const {setTimeout: delay} = require('node:timers/promises');
const {once} = require('node:events');
const {drawnHand} = require('./sandbox-opening.cjs');
const [pkg, out] = process.argv.slice(2);
const fast = require('./sandbox-hand-sources.cjs').handsSteering()===2;
const h1 = process.argv.includes('--h1');
const series=process.argv.includes('--ten-cuts')||process.argv.includes('--twenty-cuts');
const seriesStart=series?require('./measure-hands.cjs').environment():undefined;
if(series){
  assert(!h1&&process.argv.includes('--freehand-cut')&&fast);
  process.env.RESECTIONLAB_HANDS_TIMING='1';
}
const {prepareH1,exerciseH1,azimuth,penRotation} = require('./hands-workload.cjs');
const sizes = h1 ? [process.argv[process.argv.indexOf('--size')+1].split('x').map(Number)] : [[1050,720],[1440,900]];
const temp = fs.mkdtempSync('/tmp/rl-hands-');
const cleanup = () => fs.rmSync(temp,{recursive:true,force:true});
const directory = path.join(temp,'sockets');
app.setPath('userData',path.join(temp,'profile'));
process.on('uncaughtException', fail);
function fail(e) { console.error(e); cleanup(); app.exit(1); }
for (const method of ['show','showInactive','focus']) BrowserWindow.prototype[method] = () => {
  throw Error('Verifier must stay hidden');
};
delete process.env.RESSECTIONLAB_DEV_URL;
process.env.RESSECTIONLAB_REQUIRE_WARM_OPEN = '1';
process.env.RESSECTIONLAB_REHEARSAL_TIMING = '1';
process.argv.push('--case',fs.realpathSync(pkg),'--sandbox','--automation-hidden','--hand-sources',directory);
fs.mkdirSync(out);
const steady = process.argv.includes('--steady');
const meter = (steady || process.argv.includes('--measure')) && require('./measure-hands.cjs');
const measurement = path.join(out,'meter');
if (meter) meter.configure(measurement,fast?2:1);
const drain = meter && meter.monitor(app,measurement,()=>main.sidecarPids());
/** Adjust the desk while a marked scalpel is in air. Exercise live control
 * routing and the drawn native result, independent of the mapping helper. */
async function checkPlane({win,js,send,capture,write,pose,wrist,view,after,Vector3}){
  const click=async selector=>{
    assert(await js(`(()=>{const button=document.querySelector(${JSON.stringify(selector)});
      if(!button||button.disabled)return false;button.click();return true})()`),selector);
    await delay(70);
  };
  const open=async()=>{
    if(!await js('document.querySelector(".hands-setup").open'))await js('document.querySelector(".hands-setup > summary").click()');
    await click('.hands-open-plane');
  };
  const done=()=>click('.hands-plane footer button:last-child');
  const set=async values=>js(`(()=>{
    for(const [id,value] of Object.entries(${JSON.stringify(values)})){
      const el=document.getElementById('plane-'+id);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,String(value));
      el.dispatchEvent(new Event('input',{bubbles:true}));
    }
    return true;
  })()`);
  const equip=async()=>{
    await write('take','not-armed');
    await click('[aria-label="Place Scalpel in pen A"]');
    await delay(900);
    const tool=await drawnHand(js,'right');
    assert(tool?.inserted&&tool.visible&&tool.instrument==='scalpel',await js('document.querySelector(".hands-panel").innerText'));
    return tool;
  };
  const pos=hand=>new Vector3(...hand.position);
  await open();
  await write('take','not-armed');
  assert(await js('document.activeElement.id==="plane-depth"'));
  for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',
    {type,key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});
  assert.equal(await js('document.querySelector("#plane-depth").valueAsNumber'),1);
  await click('[data-axis="depth"] button:last-child');
  assert.equal(await js('document.querySelector("#plane-depth").valueAsNumber'),2);
  await set({x:18,y:12,depth:15,tilt:30,roll:-12,turn:20});
  assert.deepEqual(await js('Array.from(document.querySelectorAll(".hands-plane input"),e=>e.valueAsNumber)'),[15,18,12,30,-12,20]);
  for(const [w,h] of [[1050,720],[1440,900]]){
    win.setContentSize(w,h);
    await delay(450);
    assert(await js(`(()=>{const e=document.querySelector('.hands-plane'),r=e.getBoundingClientRect();
      return innerWidth===${w}&&innerHeight===${h}&&e.scrollWidth<=e.clientWidth&&r.top>0&&r.bottom<=innerHeight})()`));
    await capture('work-plane-'+w);
  }
  // Look at depth obliquely. The camera must not redefine either the
  // original registration or the work plane while the user inspects it.
  const field='document.querySelector("[data-accepted-tools][data-steer-projection]")';
  const projection=()=>js(field+'.dataset.steerProjection');
  const initial=await projection();
  const {x,y}=await js(`(()=>{const r=${field}.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  const mouse=(type,dx)=>send('Input.dispatchMouseEvent',{type,x:x+dx,y,button:'left',buttons:type==='mouseReleased'?0:1,clickCount:1});
  await mouse('mousePressed',0);
  for(let dx=10;dx<=90;dx+=10){await mouse('mouseMoved',dx);await delay(20);}
  await mouse('mouseReleased',90);
  await delay(350);
  assert.notEqual(await projection(),initial,'Drag should let the operator inspect depth');
  await capture('work-plane-orbit');
  assert(pos(await drawnHand(js,'right')).distanceTo(pos(after))<.01,'Preview moved the engine tool');
  await click('.hands-plane footer button:first-child');
  assert(await js('document.activeElement.matches(".hands-open-plane")'));
  await open();
  const neutral='Array.from(document.querySelectorAll(".hands-plane input")).every(e=>e.valueAsNumber===0)';
  assert(await js(neutral),'Cancel must restore the previous plane');
  await set({x:3,y:2,depth:2,turn:90});
  await done();
  const shifted=await equip();
  const inward=new Vector3(...view.target).sub(pos(view)).normalize();
  const right=inward.clone().cross(new Vector3(...view.up)).normalize();
  const up=right.clone().cross(inward);
  // The pen is at (-5,0,12) in the original patient-mm basis.
  // A clockwise quarter turn then (3,2,-2) maps it to (3,7,10).
  const expected=pos(after).addScaledVector(right,8).addScaledVector(up,7).addScaledVector(inward,2);
  assert(pos(shifted).distanceTo(expected)<.05,'Pickup did not use the adjusted work plane');
  const {anchor}=await write('take','anchored');
  assert(pos(anchor).distanceTo(expected)<.05);
  for(let i=0;i<9;i++){
    await delay(33);
    pose.position[0]++;
    await write('sample','steered');
  }
  await delay(40);
  await write('end','ended');
  await delay(200);
  const moved=await drawnHand(js,'right');
  const errorMm=pos(moved).distanceTo(expected.addScaledVector(up,-3));
  console.log({planeMotionErrorMm:errorMm});
  assert(errorMm<.5,'Motion did not follow the turned plane');
  await open();
  pose.position[0]-=9;
  await click('[aria-label="Reset work plane"]');
  assert(await js(neutral));
  await done();
  assert(pos(await equip()).distanceTo(pos(after))<.05,'Reset must recover the initial pose');
  if(process.argv.includes('--pen-cut')){
    // 5 mm deeper at 3:1 lets the same cut happen with the real tip 15 mm
    // farther above the desk. Keep the whole original stroke unchanged.
    await open();
    await set({depth:5});
    pose.position[2]+=15;
    for(const p of wrist)p[2]+=15;
    await done();
    assert(pos(await equip()).distanceTo(pos(after))<.05,'Lower plane did not extend reach');
  }
}

// The native "removed" field counts only emptied cells. A shallow cut can
// span many partially opened cells. Require both the right hand's native
// effects and a drawn wall covering the last effect's revision.
const readCut = js => js(`(()=>{
  const f=window.__episodeHarness.lastDrawnFrame;
  return {...window.penCut,cells:f.removal.cells,wall:f.wallRevision};
})()`);
const drawnCut = cut => cut.subSamples>0 && cut.last>0 && cut.wall>=cut.last;

// Synthetic input for the normal Equip Scalpel action. A shallow diagonal
// with hand wobble and changing yaw, pitch and roll, then a vertical lift.
// test_hands_scalpel.py checks the native material along the entire draw.
async function checkSlice({win,js,send,capture,write,pose,view,wrist,before,Vector3}){
  const field='document.querySelector("[data-accepted-tools][data-steer-projection]")';
  const projection=()=>js(field+'.dataset.steerProjection');
  const first=await projection();
  const {x,y}=await js(`(()=>{const r=${field}.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  for(let i=0;i<16;i++){
    await send('Input.dispatchMouseEvent',{type:'mouseWheel',x,y,deltaY:-100,deltaX:0});
    await delay(30);
  }
  await delay(400);
  const pos=hand=>new Vector3(...hand.position);
  const ready=await drawnHand(js,'right');
  assert.notEqual(first,await projection(),'Zoom did not change the view');
  assert(pos(before).distanceTo(pos(ready))<.01,'Zoom moved the scalpel');
  const inward=new Vector3(...view.target).sub(pos(view)).normalize();
  const right=inward.clone().cross(new Vector3(...view.up)).normalize().applyAxisAngle(inward,-azimuth);
  const top=right.clone().cross(inward);
  const removal=()=>readCut(js);
  const feedback=()=>js('document.querySelector(".hands-operating").innerText.includes("Pen A cut simulated tissue")');
  const air=await removal();
  assert(air&&!air.cells&&!air.subSamples&&!await feedback());
  await write('take','anchored');
  let restarts=0;
  const rows=[];
  async function move(axis,step,i){
    await delay(40);
    const previous=pose.position.slice();
    if(axis===0){
      const along=-15+(i+1)*step,side=.24*Math.sin(i*.41);
      pose.position[0]=along*Math.cos(azimuth)-side*Math.sin(azimuth);
      pose.position[1]=along*Math.sin(azimuth)+side*Math.cos(azimuth);
      pose.position[2]=1+.45*Math.cos(i*.55);
      // The telemetry frame and the motion socket share both arrays.
      pose.quaternion.splice(0,4,...penRotation(azimuth+.04*Math.sin(i*.32),.28+.035*Math.sin(i*.27),.055*Math.sin(i*.2)));
    }else pose.position[axis]+=step;
    for(const p of wrist)for(let k=0;k<3;k++)p[k]+=pose.position[k]-previous[k];
    const {status}=await write('sample');
    if(status==='gap'||status==='not-owner'){
      restarts++;
      await delay(33);
      await write('take','anchored');
    }else assert(['steered','unchanged'].includes(status),status);
    const hand=await drawnHand(js,'right');
    const d=pos(hand).sub(pos(before));
    const dot=hand.quaternion.reduce((sum,v,j)=>sum+v*before.quaternion[j],0);
    rows.push({axis,i,status,mm:d.dot(right),drift:d.dot(top),rotationDeg:2*Math.acos(Math.min(1,Math.abs(dot)))*180/Math.PI,removal:await removal()});
  }
  for(let i=0;i<35;i++)await move(2,-1,i);
  // A deliberate 30 mm pass over about three seconds at either steering speed.
  const steps=72;
  for(let i=0;i<steps;i++){
    if(i===steps/2)await delay(170); // one expired take during the draw
    await move(0,30/steps,i);
  }
  const confirmed=await feedback();
  for(let i=0;i<33;i++)await move(2,1,i);
  await write('end','ended');
  await delay(1100);
  const final=await drawnHand(js,'right'),cut=await removal();
  const delta=pos(final).sub(pos(before));
  // Compare against the current desk target at each socket receipt, before
  // allowing the blade to settle. This is spatial error, not optical latency.
  const errors=rows.filter(r=>r.axis===0).map(r=>Math.abs((r.i+1)*10/steps-r.mm)).sort((a,b)=>a-b);
  const alongErrorP95Mm=errors[Math.ceil(.95*errors.length)-1];
  const result={air,cut,restarts,confirmed,across:delta.dot(right),rotationDeg:Math.max(...rows.map(r=>r.rotationDeg)),maxCrossTrack:Math.max(...rows.map(r=>Math.abs(r.drift))),
    alongErrorP95Mm,lift:pos(final).distanceTo(pos(before).addScaledVector(right,10))};
  console.log(result);
  fs.writeFileSync(path.join(out,'slice.json'),JSON.stringify({result,rows,before,final,right:right.toArray()},null,2));
  for(const [w,h] of [[1440,900],[1050,720]]){
    win.setContentSize(w,h);
    await delay(450);
    await capture('slice-'+w);
  }
  assert(confirmed && drawnCut(cut),'Missing native removal or drawn wall');
  assert(result.rotationDeg>2,'Freehand rotation was lost');
  const balance=await js('window.__resectionlabEpisode.log.started.nativeWorld.simulationProfile.values.RESECTIONLAB_NATIVE_EDGE_BALANCE');
  assert(['1','2'].includes(balance),'Missing recorded blade balance');
  if(fast && balance==='2')
    assert(alongErrorP95Mm<1,'Blade fell behind during the stroke');
  assert(Math.abs(result.across-10)<.7 && result.maxCrossTrack<.6 && result.lift<4,'Check slice travel and lift');
}

function penWriter(pose){
  let socket,lines;
  let seq=0;
  // The single-stroke exercise simulates 70 ms of camera delay. The
  // series timestamps acquisitions at the socket, including every take.
  const write=async (kind,expected,attempt=0,epochMs=Date.now()-(series?0:70))=>{
    const row={v:2,kind,seq:++seq,epochMs,
      ...kind==='take'&&{frame:'desk',pen:'A',scale:3,...(fast?{steeringRevision:2,speedMmPerSecond:60}:{speedMmPerSecond:15})},
      ...kind!=='end'&&{...pose,active:false,jawOpeningMm:null}};
    if(!socket){
      socket=net.connect(path.join(directory,'right.sock'));
      lines=createInterface({input:socket})[Symbol.asyncIterator]();
      socket.once('timeout',()=>socket.destroy(Error('No reply')));
    }
    socket.setTimeout(3000);
    socket.write(JSON.stringify(row)+'\n');
    const next=await lines.next();
    socket.setTimeout(0); // Captures and withdrawal can take seconds with no pending request.
    // Like the tracker, abandon this sample on a closed connection.
    // Only a fresh neutral take on a new connection can resume.
    if(next.done){
      socket.destroy();socket=null;
      console.log('Lost hand socket at',kind,seq);
    }
    const reply=next.done?{seq,status:'gap'}:JSON.parse(next.value);
    assert.equal(reply.seq,seq);
    if(kind==='take' && expected==='anchored' && reply.status==='gap' && attempt<3){
      await delay(33);
      return write(kind,expected,attempt+1);
    }
    if(expected)assert.equal(reply.status,expected,JSON.stringify(reply));
    return reply;
  };
  return {write,close:()=>socket?.end()};
}

// Check what the running episode reported, including where the operator can see overrides.
// The extra interaction stays out of timed takes.
async function checkProfile(js,capture,width) {
  const state=await js(`(()=>{
    const {simulationProfile:profile,profiledSceneDigest}=window.__resectionlabEpisode.log.started.nativeWorld;
    const title=document.querySelector('.inspector-title .sandbox-profile');
    const box=title?.getBoundingClientRect();
    const list=document.querySelector('.sandbox-overrides');
    return {profile,profiledSceneDigest,text:title?.innerText,visible:box?.width>0&&box.top>=0&&box.bottom<=innerHeight,
      overrides:list?[...list.querySelectorAll('dt')].map(el=>[el.title,el.nextElementSibling.textContent]):[]};
  })()`);
  const expected=require('./simulation-profile.cjs').launchProfile().name;
  assert.equal(state.profile.name,expected);
  assert.equal(state.text,expected==='rehearse'?'Rehearse profile':'Research profile');
  assert(state.visible&&state.profiledSceneDigest,'Missing profile evidence');
  assert.deepEqual(Object.fromEntries(state.overrides),state.profile.overrides);
  fs.writeFileSync(path.join(out,'profile-'+width+'.json'),JSON.stringify(state,null,2));
  if(!state.overrides.length)return;
  await js(`{const list=document.querySelector('.sandbox-overrides');list.closest('details').open=true;
    list.scrollIntoView({block:'center'});}`);
  await delay(300);
  await capture('profile-'+width);
  await js(`{document.querySelector('.sandbox-overrides').closest('details').open=false;
    document.querySelector('#case-evidence-panel').scrollTop=0;}`);
}

async function exercise(win) {
  const {Vector3} = await import('three');
  const wc = win.webContents, js = code => wc.executeJavaScript(code);
  const until = async expr => {
    for (let i=0;i<1500;i++) {
      if (await js(expr)) return;
      await delay(100);
    }
    throw Error('Timed out waiting for '+expr+'\n'+await js('document.body.innerText.slice(-1400)'));
  };
  const capture = async name => {
    const shot=await wc.capturePage();
    const width=win.getContentSize()[0];
    const save=()=>{
      fs.writeFileSync(path.join(out,name+'.png'),shot.toPNG());
      fs.writeFileSync(path.join(out,name+'-preview.png'),shot.resize({width}).toPNG());
    };
    // Keep PNG encoding and drive writes outside a live tracker stream.
    if(name.startsWith('feedback-'))return save;
    save();
  };
  wc.setBackgroundThrottling(false);
  wc.debugger.attach('1.3');
  const send = (command,data) => wc.debugger.sendCommand(command,data);
  await send('Emulation.setFocusEmulationEnabled',{enabled:true});
  await send('Emulation.setDeviceMetricsOverride',{width:0,height:0,mobile:false,deviceScaleFactor:process.argv.includes('--pixel-ratio')?+process.argv[process.argv.indexOf('--pixel-ratio')+1]:1});
  await js(require('./live-episode-session.cjs').installScript);
  if(process.argv.includes('--place-sites'))
    return require('./hands-sites.cjs').checkSites({win,js,send,capture,until,directory,out,penWriter,sizes});
  await until(`document.querySelector('[data-sandbox-run="running"]') &&
    document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && window.__episodeHarness.frames>5`);
  assert.equal(await js('window.__resectionlabEpisode.log.started.engine'),'native');
  const hands=process.argv.includes('--hands');
  let tracker, frames, orbit, showTouches;
  if (steady) {
    win.setContentSize(1440,900);
    await until('innerWidth===1440 && innerHeight===900');
    if (!hands) { await delay(30000); return; }
  }
  if (hands) {
    await until(`!!document.querySelector('[aria-label="Hand tracking"]')`);
    if (!steady) await capture('disconnected');
    tracker=net.connect(path.join(directory,'hands.sock'));
    await once(tracker,'connect');
    const controls=[];
    createInterface({input:tracker}).on('line',line=>controls.push(JSON.parse(line)));
    const frame={v:1,cameras:['Synthetic camera'],camera:'Synthetic camera',fps:30,inferenceMs:9,scale:3,
      recording:false,replaying:false,calibration:{step:'check',state:'passed',message:'Synthetic fixture',
        date:new Date().toISOString(),views:34,rmsPx:.28,tipMm:{A:.9,B:.8},checkMm:1.3,center:[0,0,0]},pens:{
          left:{pen:'B',position:[-43,0,20],quaternion:[0,0,0,1]},
          right:{pen:'A',position:[43,0,20],quaternion:[0,0,0,1]}},

      hands:['left','right'].map((slot,i)=>({slot,confidence:.85,landmarks:Array.from({length:21},(_,j)=>{
        const finger=Math.floor((j-1)/4), joint=j?(j-1)%4+1:0;
        return [(i?1:-1)*(43+(j?(finger-2)*(4+joint):0)),joint*13-30,3];
      })}))};
    const began=performance.now();
    frames=setInterval(()=>{
      const offset=steady?15*Math.sin((performance.now()-began)/500):0;
      const hands=frame.hands.map(h=>({...h,landmarks:h.landmarks.map(([x,y,z])=>[x+offset,y,z])}));
      tracker.write(JSON.stringify({...frame,hands,epochMs:Date.now()})+'\n');
    },33);
    if (steady) {
      await delay(30000);
      clearInterval(frames);
      tracker.end();
      return;
    }
    await until('document.querySelector(".hands-panel")?.textContent.includes("30.0 fps")');
    if(process.argv.includes('--pen-follow')){
      const freehand=process.argv.includes('--freehand-cut');
      assert(freehand||fast,'Use --steering-2 for the registration exercise');
      await js(`window.penCut={subSamples:0,last:0};document.addEventListener('surgical-episode-removal',e=>{
        for(const row of e.detail.removed)if(row.slot==='right'){
          window.penCut.subSamples+=row.subSamples;
          window.penCut.last=Math.max(window.penCut.last,row.revision);
        }
      });true`);
      if(freehand){
        const saved=frame.calibration;
        frame.calibration={step:'tips',state:'busy',message:'Check Pen B.',
          touch:{pen:'B',index:1,phase:'place',progress:0,cached:true}};
        const single='[...document.querySelectorAll(".hands-panel button")].find(b=>b.textContent==="Use Pen A only")';
        await until('!!'+single);
        await js(single+'.click()');
        await delay(300);
        assert(controls.some(c=>c.kind==='singlePen'));
        frame.calibration={...saved,tipMm:{A:.9}};
      }
      const pose={position:freehand?[-15*Math.cos(azimuth),-15*Math.sin(azimuth),36]:[-45,0,36],
        quaternion:penRotation(freehand?azimuth:0)};
      frame.pens={right:{pen:'A',...pose}};
      // A curled right hand holding the pen. Coordinates are desk mm.
      frame.hands=[frame.hands[1]];
      const wrist=frame.hands[0].landmarks=[
        [45,-68,60], [6,-47,54], [-23,-35,55], [-33,-22,57], [-30,-7,58],
        [1,10,90], [-19,19,84], [-31,13,70], [-31,5,60],
        [20,10,86], [6,19,68], [-12,15,53], [-22,3,50],
        [36,5,80], [27,13,64], [15,8,48], [3,-3,44],
        [50,-4,69], [49,1,56], [39,-3,44], [29,-14,40],
      ];
      if(h1)await prepareH1(js,until,pose,wrist);
      const placement=series?await require('./hands-incisions.cjs').prepareIncisions({win,js,send,until}):null;
      await delay(500);
      const equip='document.querySelector(\'[aria-label="Place Scalpel in pen A"]\')';
      if(freehand){
        for(const [w,h] of sizes){
          win.setContentSize(w,h);
          await delay(450);
          await capture('ready-'+w);
        }
        const start=equip;
        await until(start+'?.disabled===false');
        assert.equal(await js('document.querySelector(".hands-legend input").checked'),true);
        assert(!await js('document.querySelector(\'[aria-label="Pen B"]\')!==null'));
        await js(start+'.focus()');
        assert(await js('document.activeElement==='+start));
        await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',text:'\r',windowsVirtualKeyCode:13});
        await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
        await until('!!document.querySelector(\'[aria-label="Withdraw scalpel for pen A"]\')');
        assert.equal(await js('document.querySelector(".hands-legend input").checked'),false);
        assert.equal(await js('document.querySelector(".hands-setup").open'),false);
      }else{
        await until(equip+'?.disabled===false');
        await js(equip+'.click()');
      }
      await delay(1200);
      const before=await drawnHand(js,'right');
      assert(before?.visible&&before.inserted&&before.instrument==='scalpel',
        await js('document.querySelector(".hands-operating").innerText'));
      for(const [w,h] of sizes){
        win.setContentSize(w,h);
        await until(`innerWidth===${w} && innerHeight===${h}`);
        await delay(450);
        await capture('equipped-'+w);
      }
      const {write,close}=penWriter(pose);
      if(h1){
        await exerciseH1({js,send,frame,pose,wrist,write,capture,fast,out:measurement});
        close();clearInterval(frames);tracker.end();
        return;
      }
      if(series){
        await require('./hands-incisions.cjs').checkIncisions({win,js,send,capture,write,pose,wrist,before,Vector3,out,
          placement,frame,environmentStart:seriesStart});
        close();clearInterval(frames);tracker.end();
        return;
      }
      const {anchor,view}=await write('take','anchored');
      if(freehand){
        await checkSlice({win,js,send,capture,write,pose,view,wrist,before,Vector3});
        frame.pens={};
        await until('document.querySelector(".hands-operating").innerText.includes("Tracking lost")');
        await js('document.querySelector(\'[aria-label="Withdraw scalpel for pen A"]\').click()');
        await until('window.__episodeHarness.lastDrawnFrame.slots.right.inserted===false');
        await write('take','not-armed');
        close();clearInterval(frames);tracker.end();
        return;
      }
      for(let i=0;i<36;i++){
        if(i===15){
          await delay(200);
          const stale=await write('sample');
          assert(['gap','not-owner'].includes(stale.status),'Motion stream survived a tracking gap');
          const resumed=await write('take','anchored');
          assert.deepEqual(resumed.view,view);
          assert.equal((await drawnHand(js,'right')).instrument,'scalpel');
        }
        await delay(33);
        if(i<30){pose.position[0]++;for(const p of wrist)p[0]++;}
        await write('sample',i<30?'steered':'unchanged');
      }
      await write('end','ended');
      await capture('following');
      const after=await drawnHand(js,'right');
      assert(after?.visible&&after.serial>before.serial);
      const vec=a=>new Vector3(...a);
      const right=vec(view.target).sub(vec(view.position)).cross(vec(view.up)).normalize();
      const delta=vec(after.position).sub(vec(before.position));
      const errorMm=delta.distanceTo(right.multiplyScalar(10));
      console.log({before,after,anchor,errorMm});
      assert(errorMm<=.5,'30 mm of desk travel must move the drawn scalpel by 10 mm');
      if(process.argv.includes('--work-plane'))
        await checkPlane({win,js,send,capture,write,pose,wrist,view,after,Vector3});
      if(process.argv.includes('--pen-cut')){
        const removal=()=>readCut(js);
        const air=await removal();
        assert(air && !air.cells && !air.subSamples,'Free motion must leave the intact tissue untouched');
        const feedback='document.querySelector(".hands-operating").innerText.includes("Pen A cut simulated tissue")';
        assert(!await js(feedback));
        await write('take','anchored');
        let restarts=0;
        for(let i=0;i<64;i++){
          await delay(33);
          const axis=i<34?2:0,step=i<34?-1:1;
          pose.position[axis]+=step;
          for(const p of wrist)p[axis]+=step;
          const {status}=await write('sample');
          // Surface reconstruction can stall the page past the delivery
          // deadline. The tracker resumes with a neutral take, never PLACE.
          if(status==='gap'||status==='not-owner'){
            assert(++restarts<=3,'Repeated tracking gaps during contact');
            await delay(33);
            await write('take','anchored');
          }else assert.equal(status,'steered');
        }
        await write('end','ended');
        // Feedback is emitted at contact. The new wall can take longer
        // than the next few pose frames to reach the display.
        let cut,confirmed=false;
        for(let i=0;i<100;i++){
          confirmed ||= await js(feedback);
          cut=await removal();
          if(confirmed && drawnCut(cut))break;
          await delay(50);
        }
        await capture('cut');
        console.log({air,cut,restarts,confirmed,deskHeightMm:pose.position[2],drawn:await drawnHand(js,'right')});
        assert(drawnCut(cut),'Missing native removal or drawn wall');
        assert(confirmed,'Missing confirmation for the mounted scalpel');
      }
      close();
      clearInterval(frames);tracker.end();
      return;
    }
    const ready = frame.calibration;
    showTouches = async w=>{
      frame.calibration={step:'tips',state:'busy',message:'Pen A · Keep the tip planted. Rock the cube gently left and right.',
        touch:{pen:'A',index:0,phase:'pivot',progress:.6,cached:false}};
      await until('!!document.querySelector(".pen-board")');
      await js(`document.querySelector('.hands-panel details button').focus()`);
      await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',modifiers:8,windowsVirtualKeyCode:9});
      await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
      await until('document.activeElement.matches(".hands-panel summary:focus-visible")');
      assert(await js(`(()=>{const el=document.querySelector('.pen-board');
        const r=el.getBoundingClientRect();return el.scrollWidth<=el.clientWidth && r.top>0 &&
          document.querySelector('.hands-panel details button').getBoundingClientRect().bottom<=innerHeight;})()`));
      await capture('middle-square-'+w);
      const view=net.connect(path.join(directory,'view.sock'));
      await once(view,'connect');
      const [jpeg,lost,recovered]=await js(`(()=>{
        const canvas=document.createElement('canvas');canvas.width=768;canvas.height=432;
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='#655647';ctx.fillRect(0,0,768,432);
        for(let i=0;i<35;i++){
          ctx.fillStyle=i%2?'white':'#171717';ctx.fillRect(139+(i%7)*70,41+Math.floor(i/7)*70,70,70);
        }
        ctx.fillStyle='white';ctx.font='16px system-ui';ctx.fillText('Synthetic camera fixture',15,24);
        const board=ctx.getImageData(0,0,768,432);
        return [349,349,419].map(targetX=>{
          ctx.putImageData(board,0,0);
          ctx.lineWidth=1;
          for(const [radius,color] of [[13,'#0f1416'],[12,'#51e6c2']]){
            ctx.strokeStyle=color;ctx.beginPath();ctx.arc(targetX,251,radius,0,7);ctx.stroke();
          }
          return canvas.toDataURL('image/jpeg').split(',')[1];
        });
      })()`);
      const projection={step:'tips',pen:'A',index:0,faces:2,ambiguous:false,jpeg};
      assert(require('./hands-preview.cjs').validPreview({...projection,epochMs:Date.now()}),'Invalid synthetic JPEG');
      for(const invalid of [{delta:[1,1,1]},{index:1,delta:[1,1]},{index:1,ambiguous:true,delta:[1,1,1]}]){
        assert(!require('./hands-preview.cjs').validPreview({...projection,...invalid,epochMs:Date.now()}));
      }
      await js(`window.__previewCount=0;window.addEventListener('sandbox-hands-preview',window.__previewCounter=()=>window.__previewCount++)`);
      const publish=setInterval(()=>view.write(JSON.stringify({...projection,epochMs:Date.now()})+'\n'),1000/60);
      await until(`document.querySelector('.camera-image img')?.naturalWidth===768`);
      await delay(300);
      const count=await js(`window.removeEventListener('sandbox-hands-preview',window.__previewCounter); window.__previewCount`);
      assert(count>=9,'Preview still throttled: '+count);
      await capture('preview-'+w);
      const bounds=await js(`(()=>{const el=document.querySelector('.calibration-camera');
        return [el.scrollWidth-el.clientWidth,el.scrollHeight-el.clientHeight,!!el.querySelector('progress') && !el.querySelector('.tip-difference') && !/Shaft|Estimated tip/.test(el.innerText)];})()`);
      assert.deepEqual(bounds,[0,0,true],'Camera preview overflow or misleading tip estimate: '+JSON.stringify(bounds));
      // Reproduce a disappearing pose, then status arriving before the new
      // target's camera image. The image must never unmount or change bounds.
      await js(`(()=>{
        const img=document.querySelector('.camera-image img');
        const box=()=>JSON.stringify(img.getBoundingClientRect());
        const initial=box();
        window.__previewStable=true;
        const check=()=>{
          if(!img.isConnected || !img.naturalWidth || initial!==box())window.__previewStable=false;
          window.__previewRaf=requestAnimationFrame(check);
        };check();
      })()`);
      frame.calibration.touch.phase='angle';
      frame.calibration.touch.progress=0;
      frame.calibration.message='Pen A · Roll the pen slightly so the camera sees two broad faces.';
      projection.faces=3;
      projection.jpeg=lost;
      await until(`document.querySelector('.camera-key strong').innerText==='Adjust angle'`);
      await delay(300);
      await capture('missing-angle-'+w);
      frame.calibration.touch.phase='faces';
      frame.calibration.message='Pen A · Keep the tip down. Tilt the pen until two blue outlines appear.';
      projection.faces=1;
      projection.ambiguous=true;
      await until(`document.querySelector('.camera-key strong').innerText==='Show two faces'`);
      await delay(300);
      await capture('single-face-'+w);
      projection.ambiguous=false;
      projection.faces=2;
      frame.calibration={step:'tips',state:'busy',message:'Pen A · Slide to the next ring. Keep the same grip and tilt.',
        touch:{pen:'A',index:1,phase:'place',progress:0,cached:false}};
      await until(`document.querySelector('.calibration-camera header')?.innerText.includes('Right corner · 2 of 2')`);
      await delay(200);
      projection.index=1;
      projection.jpeg=recovered;
      await delay(300);
      assert(await js(`!document.querySelector('.tip-difference')`));
      await capture('right-corner-'+w);
      frame.calibration.touch.phase='retry';
      frame.calibration.message='Pen A · 3.7 mm off. Lift the tip 1 cm. Set it back in the center of the right ring.';
      projection.delta=[2,-1,3];
      await until(`document.querySelector('.tip-difference')?.innerText.includes('3.0 mm above')`);
      await delay(300);
      await capture('verify-tip-'+w);
      assert(await js('cancelAnimationFrame(window.__previewRaf);window.__previewStable'),'Calibration preview flashed');
      await js(`document.querySelector('.calibration-camera button').click()`);
      await until('!document.querySelector(".calibration-camera")');
      clearInterval(publish);
      view.end();
      frame.calibration=ready;
      await until('!!document.querySelector(".hands-keys")');
    };
    await send('Input.dispatchKeyEvent',{type:'keyDown',code:'KeyC',key:'c',windowsVirtualKeyCode:67});
    await delay(150);
    await send('Input.dispatchKeyEvent',{type:'keyUp',code:'KeyC',key:'c',windowsVirtualKeyCode:67});
    await delay(150);
    const clutches = () => controls.filter(c=>c.kind==='clutch').map(c=>c.enabled);
    assert.deepEqual(clutches().slice(-3),[false,true,false]);
    orbit=async()=>{
      const press=(type,code)=>send('Input.dispatchKeyEvent',{type,code,key:code==='Space'?' ':'c',windowsVirtualKeyCode:code==='Space'?32:67});
      const camera=()=>js(`document.querySelector('[data-steer-projection]')?.dataset.steerProjection`);
      const start=await camera();
      await press('keyDown','KeyC');
      await press('keyDown','Space');
      await delay(300);
      for(let i=0;i<6;i++){
        frame.pens.right.position[0]+=2;frame.pens.right.position[2]+=1;
        await delay(66);
      }
      await press('keyUp','Space');
      await press('keyUp','KeyC');
      await delay(900);
      const end=await camera();
      fs.writeFileSync(path.join(out,'orbit.json'),JSON.stringify({start,end,controls}));
      assert(start && end && start!==end,'Clutched pen must change the projection');
      assert(new Vector3(...JSON.parse(start).up).dot(new Vector3(...JSON.parse(end).up))>.9,'camera flipped');
      assert.deepEqual(clutches().slice(-2),[true,false]);
      assert(!controls.some(c=>c.kind==='apply'||c.kind==='action'));
      await capture('orbit');
    };
  }
  for (const [w,h] of [[1050,720],[1440,900]]) {
    win.setContentSize(w,h);
    await until(`innerWidth===${w} && innerHeight===${h}`);
    await delay(900);
    await capture((hands?'hands-':'sandbox-')+w);
    if(process.argv.includes('--layout-only'))await checkProfile(js,capture,w);
    if(hands){
      if(process.argv.includes('--layout-only')) await showTouches(w);
      await js(`{const el=document.querySelector('.hands-keys');el.closest('.hands-setup').open=true;el.open=true;el.scrollIntoView({block:'end'});}`);
      await delay(300);
      await capture('keys-'+w);
      await js(`{document.querySelector('.hands-keys').open=false;document.querySelector('.hands-setup').open=false;document.querySelector('#case-evidence-panel').scrollTo(0,0);}`);
    }
  }
  if (tracker && meter) await delay(5000);
  if (tracker) { await orbit(); clearInterval(frames); tracker.end(); }
  if (process.argv.includes('--layout-only')) return;
  // Retract to free space. Contact would invalidate a pure frame/scale measurement.
  const key = type => send('Input.dispatchKeyEvent',{type,code:'KeyS',key:'s',windowsVirtualKeyCode:83,nativeVirtualKeyCode:83});
  await key('keyDown'); await delay(1300); await key('keyUp'); await delay(400);
  if (fast) {
    const {installSessionRecorder,summarizeEpisode} = require('./live-session-page.cjs');
    await js(`(${installSessionRecorder})(true,${summarizeEpisode});window.__sandboxSession.recordHands();true`);
    await delay(150);
  }
  const before = await drawnHand(js,'right');
  assert(before?.inserted && before.visible, 'Need a visible, inserted right instrument');
  const socket = net.connect(path.join(directory,'right.sock'));
  socket.setTimeout(3000,()=>socket.destroy(Error('No reply')));
  const lines = createInterface({input:socket})[Symbol.asyncIterator]();
  const rows = [], replies = [];
  const write = async (kind, x, epochMs=Date.now()) => {
    const row = {v:2,kind,seq:rows.length+1,epochMs,
      ...kind==='take'&&{frame:'desk',...fast?{steeringRevision:2,scale:1,speedMmPerSecond:60}:{scale:3,speedMmPerSecond:15}},
      ...kind!=='end'&&{position:[x,0,0],quaternion:[0,0,0,1],active:false,jawOpeningMm:null}};
    rows.push(row);
    socket.write(JSON.stringify(row)+'\n');
    const reply = JSON.parse((await lines.next()).value);
    replies.push(reply);
    assert.equal(reply.seq,row.seq);
    assert.equal(reply.status,{take:'anchored',sample:'steered',end:'ended'}[kind]);
    return reply;
  };
  const start = performance.now();
  const {anchor,view} = await write('take',0);
  const count = fast ? 10 : 100;
  for (let i=1;i<=count;i++) {
    await delay(Math.max(0,start+i*20-performance.now()));
    // Timed synthetic acquisitions. A late wake-up cannot move the endpoint.
    const at=rows[0].epochMs+i*20;
    if(fast && at>Date.now())await delay(at-Date.now()+1);
    await write('sample',fast?2*i:30*i/100,fast?at:undefined);
  }
  await delay(fast?90:50);
  await write('end');
  socket.end();
  await delay(350);
  const after = await drawnHand(js,'right');
  assert(after?.visible && after.serial>before.serial);
  const vec = a => new Vector3(...a);
  const right = vec(view.target).sub(vec(view.position)).cross(vec(view.up)).normalize();
  const delta = vec(after.position).sub(vec(anchor.position));
  if (fast) {
    const frames = await js('window.__sandboxSession.handFrames.map(f=>({...f,epochMs:performance.timeOrigin+f.completedAt}))');
    const sampled = rows.slice(0,-1).map(r=>{
      const f=frames.findLast(f=>f.epochMs<=r.epochMs);
      const h=f?.slots.right;
      const mm=h?.visible ? vec(h.position).sub(vec(anchor.position)).dot(right) : null;
      return {seq:r.seq,epochMs:r.epochMs,requestMm:r.position[0],frame:f?.serial,mm,
        lagMm:mm==null?null:r.position[0]-mm};
    });
    const endpoint=sampled.at(-1);
    const result={speedMmPerSecond:100,durationMs:200,scale:1,endpoint,settledMm:delta.dot(right)};
    fs.writeFileSync(path.join(out,'motion.json'),JSON.stringify({result,before,after,rows,replies,frames,sampled},null,2));
    await capture('moved');
    console.log(result);
    assert(Number.isFinite(endpoint.lagMm) && Math.abs(endpoint.lagMm)<=10,'Drawn endpoint lag exceeds 10 mm');
    return;
  }
  const errorMm = delta.distanceTo(right.clone().multiplyScalar(10));
  const result = {screenRightMm:delta.dot(right),errorMm,hz:100000/(rows[100].epochMs-rows[0].epochMs)};
  fs.writeFileSync(path.join(out,'motion.json'),JSON.stringify({result,before,after,rows,replies},null,2));
  await capture('moved');
  console.log(result);
  assert(errorMm<=.5 && Math.abs(result.hz-50)<2);
}
app.once('browser-window-created',(_,win)=>win.webContents.once('did-finish-load',()=>
  exercise(win).then(async ()=>{
    if (meter || process.argv.includes('--layout-only') || (process.argv.includes('--pen-follow')&&!process.argv.includes('--place-sites')))
      await win.webContents.executeJavaScript("window.__resectionlabEndSession('Hands verification complete')");
    if (meter) {
      await drain(win.webContents);
      meter.reports(measurement);
    }
    cleanup();app.exit(0);
  }).catch(fail)));
const main = require('./main.cjs');
