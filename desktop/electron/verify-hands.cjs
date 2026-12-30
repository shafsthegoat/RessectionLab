'use strict';
// Real, hidden app. Use a prepared start with a visible, inserted right tool.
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
const fast = process.argv.includes('--steering-2');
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
    fs.writeFileSync(path.join(out,name+'.png'),shot.toPNG());
    fs.writeFileSync(path.join(out,name+'-preview.png'),shot.resize({width:win.getContentSize()[0]}).toPNG());
  };
  wc.setBackgroundThrottling(false);
  wc.debugger.attach('1.3');
  const send = (command,data) => wc.debugger.sendCommand(command,data);
  await send('Emulation.setFocusEmulationEnabled',{enabled:true});
  await send('Emulation.setDeviceMetricsOverride',{width:0,height:0,mobile:false,deviceScaleFactor:1});
  await js(require('./live-episode-session.cjs').installScript);
  await until(`document.querySelector('[data-sandbox-run="running"]') &&
    document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && window.__episodeHarness.frames>5`);
  assert.equal(await js('window.__resectionlabEpisode.log.started.engine'),'native');
  const hands=process.argv.includes('--hands');
  let tracker, frames, orbit;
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
    await until('document.querySelector(".hands-panel")?.innerText.includes("30.0 fps")');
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
    if(hands){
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
    if (meter) {
      await win.webContents.executeJavaScript("window.__resectionlabEndSession('Hands verification complete')");
      await drain(win.webContents);
      meter.reports(measurement);
    }
    cleanup();app.exit(0);
  }).catch(fail)));
const main = require('./main.cjs');
