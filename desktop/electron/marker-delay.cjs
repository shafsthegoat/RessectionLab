'use strict';
// A printed-size pen marker on a known timed path, for resectionlab_tracker.delay. Opened on request only.
// Reads "1" or "0" per line (camera sees all three markers) and prints each drawn position with its time.
const fs = require('node:fs');
const path = require('node:path');

const seconds = 20;
// Sharp starts and stops at uneven moments and speeds, so that one delay alone fits.
function route(t) {
  const legs = [[.55,.9,1],[.35,.5,.25],[.7,.7,.8],[.45,.4,.1],[.6,1.1,.95],[.4,.6,.4],[.5,.45,.75],[.65,.8,0]];
  const round = legs.reduce((sum,[rest,move]) => sum + rest + move, 0);
  let at = t % round, from = 0;
  for (const [rest,move,to] of legs) {
    if (at < rest) return from;
    at -= rest;
    if (at < move) return from + (to - from) * at / move;
    at -= move; from = to;
  }
  return from;
}

const html = images => `<!doctype html><style>
  body{margin:0;background:#fff;font:20px system-ui;color:#333;cursor:none;overflow:hidden}
  img{position:absolute;top:calc(50vh - 78px);width:156px;height:156px} p{position:absolute;bottom:8vh;width:100vw;text-align:center}
</style><img id="a" style="left:3vw" src="${images[1]}"><img id="b" style="right:3vw" src="${images[2]}">
<img id="m" style="left:calc(3vw + 180px);will-change:transform" src="${images[0]}"><p id="t">Point the tracking camera at this screen</p>
<script>
  const route=${route}, rows=[]; let trial=null, started=0, seen=0, rest=0;
  window.saw=ok=>{seen=ok?seen+1:0};
  window.take=()=>({trial,rows:rows.splice(0),done:trial===3});
  const room=innerWidth*.94-156-360;
  function frame(now){
    if(trial===null?seen>=10:trial<3&&now>=rest&&!started){trial??=0;started=now;document.querySelector('#t').textContent='Measuring '+(trial+1)+' of 3. Leave the camera still.'}
    if(started){
      const s=(now-started)/1000,x=route(s);
      document.querySelector('#m').style.transform='translateX('+x*room+'px)';
      rows.push([now,x,Date.now(),trial]);
      if(s>=${seconds}){started=0;trial++;rest=now+1000}
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
</script>`;

module.exports = {route};
if (process.versions.electron && process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  const {app,BrowserWindow} = require('electron');
  const [out] = process.argv.slice(2), hidden = process.argv.includes('--hidden');
  app.setPath('userData', path.join(out,'page'));
  app.whenReady().then(async () => {
    const win = new BrowserWindow({show:!hidden,fullscreen:!hidden,width:1440,height:900,
      webPreferences:{backgroundThrottling:false,offscreen:false}});
    const images = [0,10,13].map(n => 'data:image/png;base64,' + fs.readFileSync(path.join(out,n+'.png')).toString('base64'));
    const file = path.join(out,'page.html');
    fs.writeFileSync(file, html(images));
    await win.loadFile(file);
    const js = code => win.webContents.executeJavaScript(code);
    let text = '';
    process.stdin.on('data', data => {
      const lines = (text + data).split('\n'); text = lines.pop();
      for (const line of lines) void js('saw(' + (line === '1') + ')').catch(() => {});
    });
    let clock;
    const timer = setInterval(async () => {
      const {trial,rows,done} = await js('take()');
      // The page's clock has sub-ms steps. Date.now() is cut to whole ms, so the middle of it lies half a ms later.
      if (rows.length) clock ??= rows.map(([now,,wall]) => wall + .5 - now).sort((a,b) => a-b)[rows.length >> 1];
      for (const n of new Set(rows.map(r => r[3])))
        process.stdout.write(JSON.stringify({trial:n,path:rows.filter(r => r[3] === n).map(([now,x]) => [now+clock,x])}) + '\n');
      if (!rows.length && trial !== null) process.stdout.write(JSON.stringify({trial:trial < 3 ? trial : 2}) + '\n');
      if (done) { clearInterval(timer); setTimeout(() => app.exit(0), 600); }
    }, 200);
    win.webContents.on('before-input-event', (_, e) => { if (e.key === 'Escape') app.exit(1); });
  });
}
