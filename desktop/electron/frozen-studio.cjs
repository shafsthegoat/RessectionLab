'use strict';
// Persistent hidden visual-development session (never shown; captures with stayHidden).
//
//   electron electron/frozen-studio.cjs PLAN.json
//
// One hidden window and its GPU resources stay alive across iterations. The state is either a frozen
// recorded display state (plan.frozenState: main's --frozen-state, no engine and no replay) or a live case
// opened through a known warm route (plan.case + plan.cacheRoot; a cold replay needs plan.allowColdReplay).
// Commands arrive as JSON lines on a Unix socket (desktop/scripts/frozen-studio-client.mjs):
//   {"cmd":"status"}                                   phase, timings, misses
//   {"cmd":"looks","define":[{...}]}                    add or replace named looks
//   {"cmd":"capture","set":"name","looks":[...]}       stills of the named looks into OUTPUT/<set>/
//   {"cmd":"reload"}                                   reload the renderer and reopen (dev server: current source; else vite build, then dist)
//   {"cmd":"baseline","name":"x"} / {"cmd":"compare","name":"x"}   matched look set, side-by-side and difference images
//   {"cmd":"freeze","dir":"..."}                       live + plan.record only: write a frozen bundle of the current state
//   {"cmd":"quit"}
// Every wait has a hard timeout; a failed open exits with the reason in OUTPUT/report.json.
const {app, dialog, nativeImage} = require('electron');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const {LABEL} = require('./frozen-state.cjs');
const {BridgeTrace, freezeTrace, checkLook, compareBitmaps, sideBySide} = require('./frozen-studio-lib.cjs');

const repo = path.resolve(__dirname, '../..'), desktop = path.resolve(__dirname, '..');
const planFile = path.resolve(process.argv.at(-1));
const plan = JSON.parse(fs.readFileSync(planFile, 'utf8'));
const output = path.resolve(path.dirname(planFile), plan.output);
fs.mkdirSync(output, {recursive: true});
const frozen = plan.frozenState ? path.resolve(path.dirname(planFile), plan.frozenState) : null;
const looks = new Map((plan.looks ?? []).map(look => [look.name, checkLook(look)]));
const [width, height] = plan.size ?? [1440, 900];
// Unix socket paths are limited to about 100 bytes: a short name in /tmp, recorded in OUTPUT/socket.txt.
const socketPath = plan.socket ?? `/tmp/rl-studio-${crypto.createHash('sha256').update(output).digest('hex').slice(0, 10)}.sock`;
const report = {plan: planFile, mode: frozen ? 'frozen' : 'live', label: frozen ? LABEL : null, neverShown: true,
  started: new Date().toISOString(), opens: [], captures: [], log: []};
const save = () => fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify(report, null, 2) + '\n');
const log = (...a) => { const line = new Date().toISOString().slice(11, 19) + ' ' + a.join(' '); console.log(line); report.log.push(line); save(); };
const studioSidecars = new Set();
let closing = false;
let exitCode = 0;
async function closeStudio(code) {
  exitCode = Math.max(exitCode, code);
  if (closing) return;
  closing = true;
  try {
    // app.exit bypasses main's before-quit hook. Each sidecar owns a temporary
    // transfer directory containing restored copies of the frozen source arrays.
    const results = await Promise.allSettled([...studioSidecars].map(sidecar => sidecar.stop()));
    for (const result of results) {
      if (result.status === 'rejected') {
        console.error('Studio sidecar shutdown failed', result.reason);
        exitCode ||= 1;
      }
    }
  } finally {
    try { fs.rmSync(socketPath, {force: true}); }
    catch (error) { console.error('Studio socket cleanup failed', error); exitCode ||= 1; }
    app.exit(exitCode);
  }
}
const fail = error => {
  report.failure = error?.stack ?? String(error);
  console.error(report.failure);
  try { save(); } catch (writeError) { console.error('Studio report write failed', writeError); }
  void closeStudio(1);
};
process.on('uncaughtException', fail); process.on('unhandledRejection', fail);
process.once('SIGTERM', () => { void closeStudio(143); });
dialog.showErrorBox = (title, body) => fail(Error(title + ' ' + body));
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');

// Live opens must have a warm route: a verified cache root with a published entry (a cold replay of a long
// case is refused unless the plan says so explicitly).
let trace = null;
if (!frozen) {
  if (!plan.case) throw Error('Plan needs frozenState or case');
  const cache = plan.cacheRoot ? path.resolve(path.dirname(planFile), plan.cacheRoot) : null;
  const warm = cache && fs.existsSync(path.join(cache, 'verified')) && fs.readdirSync(path.join(cache, 'verified')).some(n => n.startsWith('entry-'));
  if (!warm && !plan.allowColdReplay) throw Error('No warm route for this case (no verified cache entry in plan.cacheRoot); set allowColdReplay to replay it');
  report.warmRoute = !!warm;
}
const openTimeoutMs = plan.openTimeoutMs ?? (frozen ? 120000 : report.warmRoute ? 900000 : 3 * 3600000);
const commandTimeoutMs = plan.commandTimeoutMs ?? 600000;
const idleExitMs = plan.idleExitMs ?? 3600000;

if (process.platform === 'darwin') app.setActivationPolicy('accessory');
app.commandLine.appendSwitch('force-device-scale-factor', '1');
// plan.profile: a profile shared between studio runs keeps the persistent surface cache warm across states.
app.setPath('userData', plan.profile ? path.resolve(path.dirname(planFile), plan.profile) : path.join(output, 'hidden-profile'));
process.argv.push('--automation-hidden');
if (frozen) process.argv.push('--frozen-state', frozen);
else process.argv.push('--case', fs.realpathSync(path.resolve(path.dirname(planFile), plan.case)));
if (plan.devServer) process.env.RESSECTIONLAB_DEV_URL = 'http://127.0.0.1:5173/'; else delete process.env.RESSECTIONLAB_DEV_URL;

// plan.profileIpc: time every renderer IPC handler (name, start, duration, reply bytes) into report.ipc.
if (plan.profileIpc) {
  const {ipcMain} = require('electron'), handle = ipcMain.handle.bind(ipcMain);
  ipcMain.handle = (name, fn) => handle(name, async (...args) => {
    const started = Date.now(), result = await fn(...args);
    const bytes = result?.byteLength ?? (typeof result === 'object' && result ? JSON.stringify(result).length : 0);
    (report.ipc ??= []).push({name, at: started, ms: Date.now() - started, bytes});
    return result;
  });
}
const req = createRequire(path.join(desktop, 'package.json'));
const sidecarModule = req('./electron/sidecar.cjs'), StockSidecar = sidecarModule.Sidecar;
sidecarModule.Sidecar = class extends StockSidecar {
  constructor(config) {
    if (!frozen) {
      // Live: an explicit runtime snapshot and, with a cache root, the verified-cache wrapper.
      const runtime = plan.runtime ? fs.realpathSync(path.resolve(path.dirname(planFile), plan.runtime)) : repo;
      if (plan.cacheRoot) {
        const root = path.resolve(path.dirname(planFile), plan.cacheRoot);
        process.env.RL_DISPLAY_CACHE_ROOT = root;
        process.env.RESSECTIONLAB_VERIFIED_CACHE_MAX_DISK_BYTES ??= String(6 * 1024 ** 3);
      }
      // A known warm route fails fast on a cache miss (CACHE_MISS) instead of replaying; a cold replay is explicit.
      if (plan.allowColdReplay) process.env.RESSECTIONLAB_ALLOW_COLD_REPLAY = '1'; else process.env.RESSECTIONLAB_REQUIRE_WARM_OPEN = '1';
      for (const [key, value] of Object.entries(plan.bridgeEnv ?? {})) process.env[key] = String(value);
      config = {...config, python: plan.cacheRoot ? path.join(__dirname, 'frozen-studio-warm-python.sh') : path.join(repo, '.venv/bin/python'),
        cwd: runtime, sourcePath: path.join(runtime, 'src'), observedSourceRoot: runtime};
      report.runtime = runtime;
    }
    super(config);
    studioSidecars.add(this);
    if (plan.record && !frozen) {
      trace = new BridgeTrace(path.resolve(path.dirname(planFile), plan.record));
      const write = this.child.stdin.write.bind(this.child.stdin);
      this.child.stdin.write = (chunk, ...rest) => {
        for (const line of String(chunk).split('\n')) if (line.trim()) try { trace.request(JSON.parse(line)); } catch {}
        return write(chunk, ...rest);
      };
    }
    this.on('diagnostic', line => { if (/frozen state:/.test(line)) (report.misses ??= []).push(line.trim()); });
  }
  async handle(message, transport) { trace?.event(message); return super.handle(message, transport); }
};

let win = null, phase = 'starting', opened = null, lastCommand = Date.now();
const timed = async (label, promise, ms) => {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(Error(`Timed out after ${ms} ms: ${label}`)), ms); })]); }
  finally { clearTimeout(timer); }
};
const js = async code => {
  const value = await win.webContents.executeJavaScript(`(async()=>{try{return {okay:true,data:await (${code})};}catch(e){return {okay:false,error:e.stack||String(e)};}})()`, true);
  if (!value.okay) throw Error(value.error);
  return value.data;
};
const wait = async (code, label, ms) => {
  const until = Date.now() + ms;
  do { const result = await js(code); if (result) return result; await pause(100); } while (Date.now() < until);
  throw Error(`Timed out after ${ms} ms on ${label}\n` + String(await js('document.body.innerText')).slice(-1500));
};
const click = (name, optional = false) => js(`(()=>{const wanted=${JSON.stringify(name)};
  const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()===wanted||el.getAttribute('aria-label')===wanted);
  if(!b||b.disabled){if(${optional})return false;throw Error('Missing '+wanted);}b.click();return true;})()`);
const set = (name, value) => js(`(()=>{const el=document.querySelector(${JSON.stringify('[aria-label="' + name + '"]')});
  if(!el)throw Error('Missing '+${JSON.stringify(name)});
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${JSON.stringify(String(value))});
  el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
const paint = () => js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');
const cameraMath = import(path.join(__dirname, 'walkthrough-camera.mjs'));

/** Open the state in the (re)loaded renderer: rehearsal, timeline, surgeon field. */
async function openState(reason) {
  phase = 'opening';
  const started = Date.now();
  win.setContentSize(width, height);
  await win.webContents.executeJavaScript(`window.rlCapture={frames:new Map(),drawn:null,gpu:[],work:[],t0:performance.now()};
    document.addEventListener('anatomy-work',({detail})=>window.rlCapture.work.push({at:Math.round(performance.now()),...detail}));
    document.addEventListener('anatomy-frame',({detail})=>{const rows=window.rlCapture.frames;rows.set(detail.serial,detail);if(rows.size>24)rows.delete(rows.keys().next().value);});
    document.addEventListener('anatomy-gpu',({detail})=>{const frame=window.rlCapture.frames.get(detail.serial);
      window.rlCapture.gpu.push({serial:detail.serial,ms:detail.milliseconds,completed:detail.completed,state:detail.surgicalStateId});
      if(window.rlCapture.gpu.length>400)window.rlCapture.gpu.shift();
      if(detail.completed&&frame&&!frame.preview&&frame.surgicalStateId===detail.surgicalStateId)window.rlCapture.drawn=frame;});0`, true);
  await wait('document.querySelector(".rl-viewer")?.dataset.rendererReady==="true"', 'case canvas', Math.min(openTimeoutMs, 300000));
  const canvas = Date.now();
  if (plan.profileWork) report.work = await js('window.rlCapture.work.map(w=>({at:w.at,kind:w.kind,scope:w.scope,name:w.name,ms:Math.round(w.requestToResultMs??w.ms??0)}))');
  await click('Rehearse');
  await wait('!!document.querySelector("[aria-label=\\"Surgical timeline\\"]")', 'surgical timeline', openTimeoutMs);
  const timeline = Date.now();
  await click('Verify saved replay', true); await click('Verify replay for planning', true); await click('Rehearse/edit stage', true);
  await click('Surgeon / Microscope', true); await click('Expand operative field', true);
  await wait(`document.querySelector('[data-accepted-tools]')?.dataset.operativeView==='surgeon'`, 'surgeon field', 120000);
  opened = {reason, canvasMs: canvas - started, timelineMs: timeline - canvas, totalMs: Date.now() - started,
    stateId: await js(`document.querySelector('[data-accepted-tools]')?.dataset.surgicalStateId`),
    position: Number(await js(`document.querySelector('[aria-label="Surgical timeline"]')?.value`))};
  report.opens.push(opened); save();
  log('opened', reason, JSON.stringify(opened));
  phase = 'ready';
}

// The state each action index must show: the live package's receipt (<case>.json) or the frozen manifest.
const receiptFile = !frozen && plan.case ? path.resolve(path.dirname(planFile), plan.case).replace(/\.ressectionlab$/, '.json') : null;
const receipt = receiptFile && fs.existsSync(receiptFile) ? JSON.parse(fs.readFileSync(receiptFile, 'utf8')) : null;
const frozenManifest = frozen ? JSON.parse(fs.readFileSync(path.join(frozen, 'manifest.json'), 'utf8')) : null;
// Every state a frozen bundle can show: the recorded surgical replies' positions and state ids.
const frozenStates = new Map(frozenManifest ? frozenManifest.replies.filter(r => r.op === 'surgicalRehearsal')
  .map(r => r.events.at(-1)?.result).filter(x => Number.isSafeInteger(x?.position) && x?.view?.stateId).map(x => [x.position, x.view.stateId]) : []);
const expectedState = action => frozenManifest ? (frozenStates.get(action) ?? null)
  : receipt?.actions ? (action === 0 ? receipt.initialId ?? receipt.actions[0]?.stateBefore : receipt.actions[action - 1]?.stateAfter) ?? null : null;
const stateIdAt = async action => js(`(()=>{const t=document.querySelector('[aria-label="Surgical timeline"]');return t?{max:Number(t.max),value:Number(t.value)}:null})()`);
const settled = (stateMatch, camera, stateId = null) => `(()=>{const p=document.querySelector('[data-accepted-tools]'),d=window.rlCapture.drawn;
  if(!p||d?.surgicalStateId!==p.dataset.surgicalStateId||p.closest('.rl-viewer')?.dataset.surfacesPending!=='0')return false;
  // Stills wait for the deferred admission tier (wall worker, liquid bodies) to drain: the exact picture.
  if(p.dataset.deferredPending==='1')return false;
  if(${JSON.stringify(stateId)}!==null&&p.dataset.surgicalStateId!==${JSON.stringify(stateId)})return false;
  if(innerWidth!==${width}||innerHeight!==${height})return false;
  if(${JSON.stringify(stateMatch)}!==null&&Number(document.querySelector('[aria-label="Surgical timeline"]')?.value)!==${JSON.stringify(stateMatch)})return false;
  const q=${JSON.stringify(camera)};
  if(q&&!['position','target','up'].every(k=>d.cameraState[k].every((a,i)=>Math.abs(a-q[k][i])<1e-4)))return false;
  return {camera:d.cameraState,serial:d.serial,stateId:p.dataset.surgicalStateId};})()`;

async function captureLook(look, dir) {
  const started = Date.now();
  const timeline = await stateIdAt();
  if (timeline?.value !== look.action) { await set('Surgical timeline', look.action); }
  const want = expectedState(look.action);
  if (want === null && frozen) throw Error(`The frozen state holds actions ${[...frozenStates.keys()].join(', ')}, not ${look.action}`);
  await wait(settled(look.action, null, want), `state ${look.action}`, frozen ? 60000 : commandTimeoutMs);
  const seeked = Date.now();
  await set('Viewing angle', 0); await set('Angle direction', 45);
  await set('Working distance', look.workingDistanceMm ?? 160); await set('Field / magnification', look.fieldMm);
  for (const [i, axis] of ['R', 'A', 'S'].entries()) { await set('Microscope focus ' + axis, look.focus[i]); await paint(); }
  await click('Apply microscope focus');
  if (look.azimuthDeg !== 45) await set('Angle direction', look.azimuthDeg);
  await paint();
  for (let a = 1; a <= look.angleDeg; a++) { await set('Viewing angle', a); await paint(); }
  const {microscopeSweepCamera} = await cameraMath;
  const expected = look.exterior ? microscopeSweepCamera(look.focus, look.exterior, look.angleDeg, look.azimuthDeg) : null;
  const draw = await wait(settled(look.action, expected, want), 'camera ' + look.name, 120000);
  await paint(); await pause(300); await paint();
  let image = await win.webContents.capturePage(undefined, {stayHidden: true, stayAwake: true});
  if (image.getSize().width !== width) image = image.resize({width, height, quality: 'best'});
  const png = image.toPNG();
  fs.mkdirSync(dir, {recursive: true});
  fs.writeFileSync(path.join(dir, look.name + '.png'), png);
  let gpu = null;
  if (look.gpuSamples) {
    await js('window.rlCapture.gpu.length=0');
    for (let i = 0; i < look.gpuSamples; i++) { await set('Viewing angle', look.angleDeg > 0 ? look.angleDeg - (i % 2) : i % 2); await paint(); }
    await set('Viewing angle', look.angleDeg); await paint(); await pause(300);
    const samples = await js(`window.rlCapture.gpu.filter(r=>r.completed&&r.state===${JSON.stringify(draw.stateId)}).map(r=>r.ms)`);
    gpu = samples.length ? [...samples].sort((a, b) => a - b)[samples.length >> 1] : null;
  }
  const row = {look: look.name, file: path.relative(output, path.join(dir, look.name + '.png')), sha256: digest(png), stateId: draw.stateId,
    action: look.action, seekMs: seeked - started, totalMs: Date.now() - started, gpuMedianMs: gpu, label: frozen ? LABEL : 'live replay-verified app state'};
  report.captures.push(row); save();
  return row;
}

async function captureSet(set, names) {
  const chosen = (names ?? [...looks.keys()]).map(name => { const look = looks.get(name); if (!look) throw Error('Unknown look ' + name); return look; });
  const started = Date.now(), rows = [];
  for (const look of chosen) rows.push(await captureLook(look, path.join(output, set)));
  // A frozen set always carries its label (it cannot validate changed physics).
  fs.writeFileSync(path.join(output, set, 'set.json'), JSON.stringify({set, mode: report.mode, label: report.label ?? null,
    frozenState: frozen, opened, rows}, null, 2) + '\n');
  return {set, ms: Date.now() - started, rows};
}

function compareSets(baseline, current, into = current) {
  const rows = {};
  const base = path.resolve(output, baseline), cur = path.resolve(output, current), out = path.resolve(output, into);
  fs.mkdirSync(out, {recursive: true});
  for (const name of fs.readdirSync(cur).filter(n => n.endsWith('.png') && !/-(diff|side)\.png$/.test(n))) {
    const a = nativeImage.createFromPath(path.join(base, name)), b = nativeImage.createFromPath(path.join(cur, name));
    if (a.isEmpty()) { rows[name] = {missingBaseline: true}; continue; }
    const {width: w, height: h} = a.getSize();
    const result = compareBitmaps(a.toBitmap(), b.toBitmap(), w, h);
    const side = sideBySide([a.toBitmap(), b.toBitmap(), result.diff], w, h);
    fs.writeFileSync(path.join(out, name.replace(/\.png$/, '-diff.png')), nativeImage.createFromBitmap(result.diff, {width: w, height: h}).toPNG());
    fs.writeFileSync(path.join(out, name.replace(/\.png$/, '-side.png')), nativeImage.createFromBitmap(side.bitmap, {width: side.width, height: side.height}).toPNG());
    rows[name] = {changedPixels: result.changed, changedFraction: +result.fraction.toFixed(6), maxChannelDelta: result.maxDelta};
  }
  fs.writeFileSync(path.join(out, 'compare.json'), JSON.stringify({baseline: base, current: cur, label: report.label ?? null, rows}, null, 2) + '\n');
  return rows;
}

let queue = Promise.resolve();
async function command(request) {
  lastCommand = Date.now();
  const started = Date.now();
  switch (request.cmd) {
    case 'status': return {phase, opened, mode: report.mode, misses: report.misses ?? [], captures: report.captures.length};
    case 'looks': for (const look of request.define ?? []) looks.set(look.name, checkLook(look)); return {looks: [...looks.keys()]};
    case 'capture': return captureSet(request.set ?? 'stills', request.looks);
    case 'baseline': return captureSet('baseline-' + request.name, request.looks);
    case 'compare': {
      const set = `compare-${request.name}-${new Date().toISOString().replace(/[:.]/g, '-')}`;
      const captured = await captureSet(set, request.looks);
      return {...captured, compare: compareSets('baseline-' + request.name, set), ms: Date.now() - started};
    }
    case 'reload': {
      phase = 'reloading';
      // Without the dev server the renderer is the production bundle: rebuild it first (vite, about 1 s).
      if (request.build ?? !plan.devServer) {
        const built = Date.now();
        require('node:child_process').execFileSync(path.join(desktop, 'node_modules/.bin/vite'), ['build', '--logLevel', 'error'], {cwd: desktop, stdio: 'pipe'});
        log('renderer built', Date.now() - built, 'ms');
      }
      await timed('renderer reload', new Promise(resolve => { win.webContents.once('did-finish-load', resolve); win.webContents.reloadIgnoringCache(); }), 120000);
      await openState('reload');
      return {reloadMs: Date.now() - started, opened};
    }
    case 'profileReload': {
      // Renderer CPU profile of one reload and reopen (Chrome DevTools protocol), summarised by self time.
      const dbg = win.webContents.debugger;
      if (!dbg.isAttached()) dbg.attach('1.3');
      await dbg.sendCommand('Profiler.enable'); await dbg.sendCommand('Profiler.setSamplingInterval', {interval: 1000});
      const reloaded = new Promise(resolve => win.webContents.once('did-finish-load', resolve));
      win.webContents.reloadIgnoringCache();
      await reloaded;
      await dbg.sendCommand('Profiler.start');
      await openState('profile');
      const {profile} = await dbg.sendCommand('Profiler.stop');
      dbg.detach();
      fs.writeFileSync(path.join(output, 'reload.cpuprofile'), JSON.stringify(profile));
      const self = new Map(), byId = new Map(profile.nodes.map(n => [n.id, n]));
      const dt = profile.timeDeltas, counts = new Map();
      profile.samples.forEach((id, i) => counts.set(id, (counts.get(id) ?? 0) + (dt[i] ?? 0)));
      for (const [id, us] of counts) { const f = byId.get(id).callFrame, key = `${f.functionName || '(anon)'} ${path.basename(f.url)}:${f.lineNumber + 1}`; self.set(key, (self.get(key) ?? 0) + us); }
      return {opened, top: [...self].sort((a, b) => b[1] - a[1]).slice(0, request.top ?? 25).map(([k, us]) => [k, Math.round(us / 1000)])};
    }
    case 'freeze': {
      if (!trace) throw Error('freeze needs a live session with plan.record');
      const loaded = trace.latest('loadCase'), panel = await js(`(()=>{const p=document.querySelector('[data-accepted-tools]');return {stateId:p?.dataset.surgicalStateId}})()`);
      const position = Number(await js(`document.querySelector('[aria-label="Surgical timeline"]')?.value`));
      const manifest = freezeTrace(trace, path.resolve(request.dir), {caseHash: loaded?.caseHash, stateId: panel.stateId, position,
        sceneId: trace.latest('surgicalRehearsal')?.view?.scene?.sceneId ?? null, implementation: null,
        provenance: `recorded from live app bridge traffic: ${plan.case} (runtime ${report.runtime}) on ${new Date().toISOString()}`});
      return {bundle: path.resolve(request.dir), replies: manifest.replies.length, position, stateId: panel.stateId};
    }
    // Any two still directories (e.g. a live set against a frozen set of the same looks).
    case 'compareDirs': return {compare: compareSets(path.resolve(request.a), path.resolve(request.b), path.resolve(request.out))};
    // Development diagnostics: evaluate an expression in the renderer (read-only use).
    case 'eval': return js(request.code);
    case 'quit': setTimeout(() => { void closeStudio(0); }, 50); return {bye: true};
    default: throw Error('Unknown command ' + request.cmd);
  }
}

function serve() {
  fs.rmSync(socketPath, {force: true});
  const server = net.createServer(socket => {
    let buffer = '';
    socket.on('data', chunk => {
      buffer += chunk;
      let newline;
      while ((newline = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, newline); buffer = buffer.slice(newline + 1);
        if (!line.trim()) continue;
        let request;
        try { request = JSON.parse(line); } catch { socket.write(JSON.stringify({ok: false, error: 'Malformed command'}) + '\n'); continue; }
        queue = queue.then(() => timed(request.cmd, command(request), request.cmd === 'reload' ? openTimeoutMs + 120000 : commandTimeoutMs))
          .then(result => socket.write(JSON.stringify({ok: true, result}) + '\n'), error => { log('command failed', request.cmd, error.message); socket.write(JSON.stringify({ok: false, error: error.message}) + '\n'); });
      }
    });
  });
  server.listen(socketPath, () => { fs.writeFileSync(path.join(output, 'socket.txt'), socketPath + '\n'); log('listening', socketPath); });
  setInterval(() => { if (Date.now() - lastCommand > idleExitMs) { log('idle exit'); void closeStudio(0); } }, 30000).unref();
}

let launched = false;
app.on('browser-window-created', (_event, created) => {
  win = created;
  created.on('show', () => { report.neverShown = false; created.hide(); });
  created.webContents.setBackgroundThrottling(false);
  for (const name of ['did-start-loading', 'did-finish-load']) created.webContents.on(name, () => (report.pageEvents ??= []).push({name, at: Date.now()}));
  created.webContents.on('console-message', (event) => { if (['error', 'warning'].includes(event.level)) (report.console ??= []).push(String(event.message).slice(0, 500)); });
  created.webContents.on('did-fail-load', (_e, code, description, url) => log('load failed', code, description, url));
  created.webContents.once('did-finish-load', () => {
    if (launched) return;
    launched = true;
    timed('first open', openState('launch'), openTimeoutMs + 60000).then(serve, fail);
  });
});

(async () => {
  if (plan.devServer) {
    // Renderer from source (no HMR: a reload command decides when edits are picked up).
    const {createServer} = await import(path.join(desktop, 'node_modules/vite/dist/node/index.js'));
    const server = await createServer({root: desktop, configFile: path.join(desktop, 'vite.config.ts'), server: {hmr: false, host: '127.0.0.1', port: 5173, strictPort: true}, logLevel: 'error'});
    await server.listen();
    log('dev server', server.resolvedUrls?.local?.[0] ?? 'http://127.0.0.1:5173/');
  }
  req('./electron/main.cjs');
})().catch(fail);
