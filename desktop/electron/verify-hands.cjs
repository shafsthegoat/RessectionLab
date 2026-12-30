'use strict';
// Real, hidden app. Use a prepared start with a visible, inserted right tool.
const {app, BrowserWindow} = require('electron');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const {createInterface} = require('node:readline');
const {setTimeout: delay} = require('node:timers/promises');
const {Vector3} = require('three');
const {drawnHand} = require('./sandbox-opening.cjs');
const [pkg, out] = process.argv.slice(2);
const temp = fs.mkdtempSync('/tmp/rl-hands-');
const directory = path.join(temp,'sockets');
app.setPath('userData',path.join(temp,'profile'));
process.on('uncaughtException', fail);
function fail(e) { console.error(e); app.exit(1); }
for (const method of ['show','showInactive','focus']) BrowserWindow.prototype[method] = () => {
  throw Error('Verifier must stay hidden');
};
delete process.env.RESSECTIONLAB_DEV_URL;
process.env.RESSECTIONLAB_REQUIRE_WARM_OPEN = '1';
process.argv.push('--case',fs.realpathSync(pkg),'--sandbox','--automation-hidden','--hand-sources',directory);
fs.mkdirSync(out);
async function exercise(win) {
  const wc = win.webContents, js = code => wc.executeJavaScript(code);
  const until = async expr => {
    for (let i=0;i<1500;i++) {
      if (await js(expr)) return;
      await delay(100);
    }
    throw Error('Timed out waiting for '+expr+'\n'+await js('document.body.innerText.slice(-1400)'));
  };
  const capture = async name => fs.writeFileSync(path.join(out,name+'.png'),(await wc.capturePage()).toPNG());
  wc.setBackgroundThrottling(false);
  wc.debugger.attach('1.3');
  const send = (command,data) => wc.debugger.sendCommand(command,data);
  await send('Emulation.setFocusEmulationEnabled',{enabled:true});
  await send('Emulation.setDeviceMetricsOverride',{width:0,height:0,mobile:false,deviceScaleFactor:1});
  await js(require('./live-episode-session.cjs').installScript);
  await until(`document.querySelector('[data-sandbox-run="running"]') &&
    document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && window.__episodeHarness.frames>5`);
  assert.equal(await js('window.__resectionlabEpisode.log.started.engine'),'native');
  for (const [w,h] of [[1050,720],[1440,900]]) {
    win.setContentSize(w,h);
    await until(`innerWidth===${w} && innerHeight===${h}`);
    await delay(900);
    await capture('sandbox-'+w);
  }
  if (process.argv.includes('--layout-only')) return;
  // Retract to free space. Contact would invalidate a pure frame/scale measurement.
  const key = type => send('Input.dispatchKeyEvent',{type,code:'KeyS',key:'s',windowsVirtualKeyCode:83,nativeVirtualKeyCode:83});
  await key('keyDown'); await delay(1300); await key('keyUp'); await delay(400);
  const before = await drawnHand(js,'right');
  assert(before?.inserted && before.visible, 'Need a visible, inserted right instrument');
  const socket = net.connect(path.join(directory,'right.sock'));
  socket.setTimeout(3000,()=>socket.destroy(Error('No reply')));
  const lines = createInterface({input:socket})[Symbol.asyncIterator]();
  const rows = [], replies = [];
  const write = async (kind, x) => {
    const row = {v:2,kind,seq:rows.length+1,epochMs:Date.now(),
      ...kind==='take'&&{frame:'desk',scale:3,speedMmPerSecond:15},
      ...kind!=='end'&&{position:[x,0,0],quaternion:[0,0,0,1],active:false,jawOpeningMm:null}};
    rows.push(row);
    socket.write(JSON.stringify(row)+'\n');
    const reply = JSON.parse((await lines.next()).value);
    replies.push(reply);
    assert.equal(reply.seq,row.seq);
    assert.equal(reply.status,{take:'anchored',sample:'steered',end:'ended'}[kind]);
    return reply;
  };
  const {anchor,view} = await write('take',0);
  const start = performance.now();
  for (let i=1;i<=100;i++) {
    await delay(Math.max(0,start+i*20-performance.now()));
    await write('sample',30*i/100);
  }
  await delay(50);
  await write('end');
  socket.end();
  await delay(350);
  const after = await drawnHand(js,'right');
  assert(after?.visible && after.serial>before.serial);
  const vec = a => new Vector3(...a);
  const right = vec(view.target).sub(vec(view.position)).cross(vec(view.up)).normalize();
  const delta = vec(after.position).sub(vec(anchor.position));
  const errorMm = delta.distanceTo(right.clone().multiplyScalar(10));
  const result = {screenRightMm:delta.dot(right),errorMm,hz:100000/(rows[100].epochMs-rows[0].epochMs)};
  fs.writeFileSync(path.join(out,'motion.json'),JSON.stringify({result,before,after,rows,replies},null,2));
  await capture('moved');
  console.log(result);
  assert(errorMm<=.5 && Math.abs(result.hz-50)<2);
}
app.once('browser-window-created',(_,win)=>win.webContents.once('did-finish-load',()=>
  exercise(win).then(()=>app.exit(0),fail)));
require('./main.cjs');
