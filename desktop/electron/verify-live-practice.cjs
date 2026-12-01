'use strict';
// Hidden real-time practice measurement on a saved late state (docs/rehearsal-performance.md, "Live practice").
//
//   RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 RESSECTIONLAB_SOURCE_SURFACE_DIRS=ASSET_FOLDER \
//   electron desktop/electron/verify-live-practice.cjs PACKAGE OUTPUT --stepping legacy|r2-20|r2-40 --size 1440x900 [--removal-field] [--stills] [--allow-fallback]
//     [--loop] [--hold-ms 2000] [--cusa-settings] [--fluid-law] [--cavity-camera] [--tip-camera 12] [--frames] [--cpu-profile]
//
// --loop: each held control runs as a live simulation loop (surgical_live_loop; the 'Live simulation loop' option of
// the hold controls) instead of one request per 0.1 s tick. --hold-ms: every hold is a timed press and release
// (both paths), so the two paths receive the same scripted input sequence. --cusa-settings: the CUSA holds use the
// recorded run 8 settings and the descent ends with the tunnel apply, so the held strokes remove tissue.
//
// The app opens PACKAGE; the warm-only open refuses the hour-long cold replay with CACHE_MISS, and the production
// "Resume saved state for practice" control starts a new episode from the package's embedded checkpoint state
// (labelled not replay-verified) under the chosen stepping law. The same scripted trusted inputs (CDP mouse events
// on the production controls) then run a suction pass with a held aspiration, a CUSA placement, descent, held
// advance and held application, a withdrawal and a re-entry. Three quantities are written separately:
//   inputToVisible: trusted input (or, for held ticks after the first, the tick's request) to the completed GPU
//                   fence of the frame that published the matching accepted state, per action kind;
//   rendering:      submitted frames per second and GPU timer ms per frame while a held action is stepping and the
//                   microscope viewing angle changes every animation frame;
//   physics:        per request, engine / view+encode / transport ms (sidecar timing), engine substeps and world
//                   ticks, simulated seconds per wall second; reply bytes, whether it was a live view delta, and
//                   (viewDeltaEvents) the renderer's IPC receipt, delta merge and hand-over to the view.
// The window is never shown; show(), showInactive() and focus() throw.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {app, BrowserWindow, dialog, ipcMain} = require('electron');
const {alignRendererClock, findCompletion, installPerformanceEvidence, observeSidecar} = require('./practice-performance-evidence.cjs');

const wall = () => performance.timeOrigin + performance.now();
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const root = path.resolve(__dirname, '../..');
const argv = process.argv.slice(2);
const option = name => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
const source = fs.realpathSync(argv[0]);
const output = path.resolve(argv[1]);
const stepping = option('--stepping') ?? 'legacy';
const [width, height] = (option('--size') ?? '1440x900').split('x').map(Number);
const stills = argv.includes('--stills');
const heldTicks = Number(option('--held-ticks') ?? 8);
// --removal-field: the episode also declares the sub-cell removal field (revision 2 only), through the same control group.
const removalField = argv.includes('--removal-field');
// The measurement is of the production source-surface scene; the 1 mm cell fallback is measured only when asked.
const allowFallback = argv.includes('--allow-fallback');
// --cpu-profile: a renderer CPU profile (Chrome DevTools protocol) of each held sequence, OUTPUT/profile-<kind>.cpuprofile.
const cpuProfile = argv.includes('--cpu-profile');
const loopMode = argv.includes('--loop');
const holdMs = option('--hold-ms') === undefined ? null : Number(option('--hold-ms'));
const cusaSettings = argv.includes('--cusa-settings');
// --fluid-law: the episode also declares the hydrostatic fluid law (revision 2), through the same control group.
const fluidLaw = argv.includes('--fluid-law');
// --cavity-camera: the microscope is focused on the resection cavity (production focus controls) before the holds,
// so stills and frames show the cavity, not the dural edge.
const cavityCamera = argv.includes('--cavity-camera');
// --tip-camera FIELD_MM: before the held CUSA strokes the microscope is focused on the CUSA tip (its accepted slot
// position) with a FIELD_MM field, tilted 30 degrees (azimuth 75) so the wall in front of the tip is seen; after the
// strokes a wide still (34 mm field, same focus) gives the context. Frames and hold summaries carry the recorded
// removal (removal-field sub-samples, removed cells) and the law-2 liquid levels of the state shown.
const tipCamera = option('--tip-camera') === undefined ? null : Number(option('--tip-camera'));
// --frames: a still of the operative pane about every 200 ms during the CUSA holds (and 600 ms after release),
// OUTPUT/frames/<kind>-<n>.png; capture costs renderer time, so measure without it.
const frames = argv.includes('--frames');
assert(!loopMode || stepping !== 'legacy', 'The live loop needs stepping revision 2');
assert(holdMs === null || (Number.isFinite(holdMs) && holdMs >= 200 && holdMs <= 7500), 'Use --hold-ms between 200 and 7500');
assert(['legacy', 'r2-20', 'r2-40'].includes(stepping), 'Choose --stepping legacy, r2-20 or r2-40');
assert(!removalField || stepping !== 'legacy', 'The removal field needs stepping revision 2');
assert(!fluidLaw || stepping !== 'legacy', 'Fluid law 2 needs stepping revision 2');
assert(Number.isInteger(width) && Number.isInteger(height), 'Use --size WIDTHxHEIGHT');
assert(output.startsWith(path.join(root, 'testcases', 'outputs') + path.sep), 'Use an ignored test output');
assert(process.env.RESSECTIONLAB_REQUIRE_WARM_OPEN === '1', 'A warm-only open refuses the cold replay of a late state');
assert(process.env.RESSECTIONLAB_REHEARSAL_TIMING === '1', 'Enable the hidden sidecar timing monitor');
fs.mkdirSync(output, {recursive: true});
const paper = path.join(output, 'live.json');
assert(!fs.existsSync(paper), 'Choose a fresh output directory');
const main = path.join(__dirname, 'main.cjs');
const sidecar = observeSidecar(main);
const hashFile = file => createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const report = {schema: 'resectionlab.live-practice-measurement.v1', stepping, removalField, fluidLaw, cavityCamera, tipCamera, loop: loopMode, holdMs, cusaSettings, viewport: [width, height], source,
  sourceSha256: hashFile(source), windowShown: false, provenance: 'Resumed from a saved state, not replay-verified',
  machine: {model: os.cpus()[0].model, totalGiB: os.totalmem() / 2 ** 30, os: os.release()},
  rendererAssets: Object.fromEntries(fs.readdirSync(path.join(root, 'desktop/dist/assets')).filter(n => n.endsWith('.js'))
    .map(n => [n, hashFile(path.join(root, 'desktop/dist/assets', n)).slice(0, 12)])),
  actions: [], holds: [], rendering: null, ipc: [], loops: [], stills: [], errors: []};
const persist = () => fs.writeFileSync(paper, JSON.stringify(report, null, 1) + '\n');
for (const method of ['show', 'showInactive', 'focus']) BrowserWindow.prototype[method] = function () {
  report.windowShown = true; throw Error('Hidden verifier refused BrowserWindow.' + method);
};
// Every surgical request and response, timed in the main process; the held-tick observer reads these.
let receipts = [];
const handle = ipcMain.handle.bind(ipcMain);
ipcMain.handle = (channel, handler) => handle(channel, async (...args) => {
  const request = args[1], started = wall();
  const result = await handler(...args);
  if (channel === 'research:operativeSourceSurfaces')
    report.sourceSurfaces = {status: result?.status, code: result?.code ?? null, reason: result?.reason ?? null,
      assetName: result?.assetName ?? null, assetFolder: result?.assetFolder ?? null, ms: wall() - started};
  if (channel === 'research:surgicalRehearsal') {
    const row = {requestId: request?.requestId ?? null, command: request?.command, expectedStateId: request?.expectedStateId,
      operation: request?.action?.operation, slot: request?.action?.slot, started, received: wall(),
      stateId: result?.view?.stateId, position: result?.position, caseHash: result?.caseHash,
      status: result?.outcome?.status ?? null, reason: result?.outcome?.reason ?? null,
      elapsedSeconds: result?.view?.metrics?.elapsedSeconds ?? result?.viewDelta?.patches?.metrics?.find(op => op[0].length === 1 && op[0][0] === 'elapsedSeconds')?.[1], worldTicks: result?.view?.steppingModelV1?.worldTicks ?? null,
      stepping: result?.view?.steppingModelV1?.label ?? null, viewDelta: !!result?.viewDelta,
      removalModel: result?.view?.removalModelV1?.label ?? null, removalFieldRows: result?.viewDelta?.removalFieldV1Changed?.length ?? null,
      patchedFields: result?.viewDelta?.patches ? Object.keys(result.viewDelta.patches) : null,
      viewFieldsSent: result?.view ? Object.keys(result.view).length : null};
    report.ipc.push(row); receipts.push(row);
  }
  if (channel === 'research:surgicalLiveLoop')
    report.loops.push({requestId: request?.requestId, started, received: wall(), intent: request?.intent, reason: result?.reason ?? null,
      stateId: result?.stateId ?? null, outcome: result?.outcome ?? null, quantumSeconds: result?.quantumSeconds, wallSeconds: result?.wallSeconds,
      simulatedSeconds: result?.simulatedSeconds, worldTicks: result?.worldTicks, quanta: result?.quanta ?? [], shown: result?.shown ?? []});
  return result;
});
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-live-'));
app.setPath('userData', path.join(scratch, 'profile'));
if (process.platform === 'darwin') app.setActivationPolicy('accessory');
process.argv.push('--case', source, '--automation-hidden');
delete process.env.RESSECTIONLAB_DEV_URL;
dialog.showMessageBox = async (...args) => { throw Error('Unexpected dialog ' + args.at(-1)?.title); };

app.on('browser-window-created', (_, win) => {
  win.on('show', () => { win.hide(); report.windowShown = true; });
  win.webContents.once('did-finish-load', async () => {
    const wc = win.webContents, js = code => wc.executeJavaScript(code, true), q = JSON.stringify;
    const wait = async (check, label, limit = 120000) => {
      const begun = performance.now();
      while (!(await check())) {
        if (performance.now() - begun > limit) throw Error('Timed out waiting for ' + label);
        await delay(20);
      }
    };
    const until = (expr, limit) => wait(() => js(expr), expr, limit);
    const byName = name => `[...document.querySelectorAll('button,summary,input,select')].find(e=>
      e.getAttribute('aria-label')===${q(name)}||(e.matches('button,summary')&&(e.textContent.trim()===${q(name)}
      ||e.querySelector('strong')?.textContent.trim()===${q(name)})))`;
    const send = (method, payload) => wc.debugger.sendCommand('Input.' + method, payload);
    const point = async expr => {
      await until(`!!(${expr}) && !(${expr}).matches(':disabled')`, 180000);
      for (;;) {
        const p = await js(`(()=>{const e=${expr};let s=null;for(let p=e.parentElement;p;p=p.parentElement)
          if(p.tagName==='DETAILS'&&!p.open&&p.querySelector(':scope > summary')!==e)s=p.querySelector(':scope > summary');
          const t=s??e;t.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});const r=t.getBoundingClientRect();
          const x=Math.round(r.x+r.width/2),y=Math.round(r.y+r.height/2);return {x,y,expand:!!s,visible:t.contains(document.elementFromPoint(x,y))};})()`);
        assert(p.visible, 'Control is obscured: ' + expr);
        if (!p.expand) return p;
        await click(p);
        await delay(60);
      }
    };
    const click = async ({x, y}) => {
      await send('dispatchMouseEvent', {type: 'mouseMoved', x, y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x, y});
      await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x, y});
    };
    const key = async (name, code, vk) => {
      for (const type of ['keyDown', 'keyUp']) await send('dispatchKeyEvent', {type, key: name, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk});
    };
    const press = async label => click(await point(byName(label)));
    const number = async (label, value) => {
      const expr = byName(label);
      await click(await point(expr));
      await js(`(${expr}).select()`);
      await send('insertText', {text: String(value)});
      await key('Tab', 'Tab', 9);
      assert(Math.abs(Number(await js(`(${expr}).value`)) - value) < 1e-6, label);
    };
    const choose = async (label, value) => js(`(()=>{const e=${byName(label)};const set=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set;
      set.call(e,${q(value)});e.dispatchEvent(new Event('change',{bubbles:true}));return e.value})()`);
    const accepted = () => js(`(()=>{const p=document.querySelector('.surgical-panel');return p&&{stateId:p.dataset.stateId,position:Number(p.dataset.recordedPosition)}})()`);
    const ready = id => until(`document.querySelector('.surgical-panel')?.dataset.stateId===${q(id)}
      && document.querySelector('[data-accepted-tools]')?.dataset.surgicalStateId===${q(id)}
      && document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && !document.querySelector('.viewer-loading')
      && document.querySelector('[data-accepted-tools]')?.dataset.deferredPending!=='1'`, 180000);
    let clock = null;
    const toRenderer = epoch => epoch - clock.offset;
    const completion = async (input, stateId, caseHash, limit = 30000) => {
      let found = null;
      await wait(async () => (found = await js(`(${findCompletion.toString()})(window.practicePerformance,${q(input)},${q(caseHash)},${q(stateId)})`)), 'GPU fence for ' + stateId, limit);
      return found;
    };
    // One trusted click on a production control that commits one engine action.
    const act = async (kind, label, prepare) => {
      if (prepare) await prepare();
      const before = await accepted();
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'click',label:${q(label)}};null`);
      const mark = receipts.length;
      await click(p);
      await wait(() => receipts.slice(mark).some(r => r.command === 'step'), label + ' response', 300000);
      const receipt = receipts.slice(mark).find(r => r.command === 'step');
      const input = await js('window.practicePerformance.input?.trusted');
      const row = {kind, label, status: receipt.status, reason: receipt.reason, before: before.stateId, stateId: receipt.stateId,
        bridgeMs: receipt.received - receipt.started, inputToResponseMs: input ? toRenderer(receipt.received) - input.at : null,
        requestId: receipt.requestId};
      if (receipt.status !== 'rejected' && input) {
        const done = await completion(input, receipt.stateId, receipt.caseHash);
        Object.assign(row, {inputToVisibleMs: done.fence.at - input.at, responseToVisibleMs: done.fence.at - toRenderer(receipt.received),
          frameCpuMs: done.frame.cpuMs, serial: done.frame.serial});
        await ready(receipt.stateId);
      }
      report.actions.push(row); persist();
      console.log(stepping, kind, label, row.status, Math.round(row.inputToVisibleMs ?? -1), 'ms');
      return row;
    };
    // A held control: trusted pointer press, N accepted ticks, release. Each tick's accepted state must reach a GPU fence.
    // Live loop mode: the 'Live simulation loop' option, ticked each time the hold controls are shown.
    const holdControls = async () => {
      await press('Hold controls');
      if (!loopMode) return;
      const box = byName('Live simulation loop');
      await until(`!!(${box})`, 30000);
      if (!await js(`(${box}).checked`)) { await click(await point(box)); await until(`(${box}).checked`, 10000); }
      await until("document.querySelector('[data-live-loop]')?.dataset.liveLoop==='on'", 10000);
    };
    const liveEvents = () => js('window.liveLoopEvents');
    // A held control as a live loop (or, with --hold-ms, a timed hold of either path): trusted press, a fixed hold,
    // trusted release. Measured separately: the simulation (sidecar quanta), the display (shown states, each to its
    // GPU fence) and the input (press to the first shown state; release to the final state's fence).
    const timedHold = async (kind, label, {orbit = false} = {}) => {
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'pointerdown',label:${q(label)}};window.liveLoopEvents=[];null`);
      const mark = receipts.length, loopMark = report.loops.length;
      let orbitRun = null, frameRun = null, framesStop = false;
      if (cpuProfile) { await wc.debugger.sendCommand('Profiler.enable'); await wc.debugger.sendCommand('Profiler.setSamplingInterval', {interval: 500}); await wc.debugger.sendCommand('Profiler.start'); }
      if (orbit) orbitRun = js(orbitScript(360));
      if (frames && /cusa/.test(kind)) frameRun = (async () => {
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
        const dir = path.join(output, 'frames'); fs.mkdirSync(dir, {recursive: true});
        const rows = [];
        for (let i = 0; !framesStop && i < 80; i++) {
          const at = await js('performance.now()'), stateId = await js(`document.querySelector('[data-accepted-tools]')?.dataset.surgicalStateId`);
          const image = await wc.capturePage(crop, {stayHidden: true, stayAwake: true});
          const file = `${kind}-${String(i).padStart(2, '0')}.png`;
          fs.writeFileSync(path.join(dir, file), image.toPNG());
          rows.push({file, at, stateId, deferredPending: await js(`document.querySelector('[data-accepted-tools]')?.dataset.deferredPending??null`),
            recorded: await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.recordedRemoval??'null')`)});
          await delay(200);
        }
        return rows;
      })();
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x: p.x, y: p.y});
      await wait(() => js('!!window.practicePerformance.input?.trusted'), label + ' press', 10000);
      const pressed = await js('window.practicePerformance.input.trusted');
      await js('window.lastTrustedPointerUp=null');
      const recordedBefore = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.recordedRemoval??'null')`);
      const until_ = performance.now() + (holdMs ?? 2000);
      while (performance.now() < until_ && await js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold!=='idle'")) await delay(20);
      await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x: p.x, y: p.y});
      await wait(() => js('window.lastTrustedPointerUp!==null'), label + ' release', 10000);
      const released = {at: await js('window.lastTrustedPointerUp')};
      await wait(() => js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold==='idle'"), label + ' idle', 120000);
      if (loopMode) await wait(async () => report.loops.length > loopMark, label + ' loop result', 120000);
      await delay(400);
      if (frameRun) { await delay(200); framesStop = true; (report.frames ??= {})[kind] = await frameRun; }
      const rendering = orbitRun ? await orbitRun : null;
      if (cpuProfile) fs.writeFileSync(path.join(output, `profile-${kind}.cpuprofile`), JSON.stringify((await wc.debugger.sendCommand('Profiler.stop')).profile));
      const summary = {kind, label, orbit, loop: loopMode, pressedAt: pressed.at, releasedAt: released?.at ?? null, rendering, rows: [], shown: [], recordedBefore,
        recordedAfter: await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.recordedRemoval??'null')`)};
      if (loopMode) {
        const run = report.loops[loopMark], events = await liveEvents();
        const shown = events.filter(e => e.type === 'state' && e.loopId === run.requestId);
        for (const e of shown) {
          const done = await completion({at: pressed.at}, e.stateId, receipts.at(-1)?.caseHash ?? report.caseHash, 15000).catch(() => null);
          summary.shown.push({stateId: e.stateId, quantum: e.quantum, inputSeq: e.inputSeq, skippedBefore: e.skippedBefore, buildMs: e.buildMs,
            lagS: e.lagS, receivedAt: e.receivedAt, mergeMs: e.mergeMs, fenceAt: done?.fence.at ?? null,
            sampleToVisibleMs: done ? done.fence.at - toRenderer(e.startEpochMs) : null,
            receivedToVisibleMs: done ? done.fence.at - e.receivedAt : null,
            // The renderer's synchronous admission of this state (setSurgical) and, when the viewer reports it, the
            // deferred tier (wall, liquid, films) that finished after the state was first visible.
            admissionMs: done?.frame.surgicalAppearance?.stateId === e.stateId ? done.frame.surgicalAppearance.ms : null,
            deferred: await js(`(window.deferredEvents??[]).flatMap(d=>d.states).find(s=>s.stateId===${q(e.stateId)})??null`)});
        }
        Object.assign(summary, {requestId: run.requestId, reason: run.reason, quanta: run.quanta, wallSeconds: run.wallSeconds,
          simulatedSeconds: run.simulatedSeconds, worldTicks: run.worldTicks, finalStateId: run.stateId,
          inputs: events.filter(e => e.type === 'input' && e.loopId === run.requestId), acks: events.filter(e => e.type === 'ack' && e.loopId === run.requestId).length});
        const first = summary.shown.find(r => r.fenceAt !== null);
        summary.pressToVisibleMs = first ? first.fenceAt - pressed.at : null;
        const last = summary.shown.find(r => r.stateId === run.stateId && r.fenceAt !== null);
        summary.stopLatencyMs = last && released ? last.fenceAt - released.at : null;
        summary.droppedShownStates = summary.shown.filter(r => r.fenceAt === null).length;
      } else {
        const steps = receipts.slice(mark).filter(r => r.command === 'step');
        for (const [i, r] of steps.entries()) {
          const row = {tick: i + 1, status: r.status, reason: r.reason, stateId: r.stateId, requestId: r.requestId, started: r.started, received: r.received};
          if (r.status !== 'rejected') {
            const done = await completion(i === 0 ? pressed : {at: toRenderer(r.started)}, r.stateId, r.caseHash, 15000).catch(() => null);
            Object.assign(row, {fenceAt: done?.fence.at ?? null, sampleToVisibleMs: done ? done.fence.at - toRenderer(r.started) : null});
          }
          summary.rows.push(row);
        }
        const accepted = summary.rows.filter(r => r.status !== 'rejected');
        summary.pressToVisibleMs = accepted[0]?.fenceAt != null ? accepted[0].fenceAt - pressed.at : null;
        const last = accepted.at(-1);
        summary.stopLatencyMs = last?.fenceAt != null && released ? last.fenceAt - released.at : null;
        summary.firstRequest = steps[0]?.started ?? null; summary.lastResponse = steps.at(-1)?.received ?? null;
      }
      report.holds.push(summary); persist();
      console.log(stepping, loopMode ? 'loop' : 'request', kind, 'press', Math.round(summary.pressToVisibleMs ?? -1), 'stop', Math.round(summary.stopLatencyMs ?? -1),
        loopMode ? `quanta ${summary.quanta.length} shown ${summary.shown.length} sim ${summary.simulatedSeconds?.toFixed(2)}s / ${summary.wallSeconds?.toFixed(2)}s` : `ticks ${summary.rows.length}`);
      const finalId = loopMode ? summary.finalStateId : summary.rows.findLast(r => r.status !== 'rejected')?.stateId;
      if (finalId) await ready(finalId);
      return summary;
    };
    const hold = async (kind, label, ticks, {orbit = false} = {}) => {
      if (loopMode || holdMs !== null) return timedHold(kind, label, {orbit});
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'pointerdown',label:${q(label)}};null`);
      const mark = receipts.length;
      if (cpuProfile) { await wc.debugger.sendCommand('Profiler.enable'); await wc.debugger.sendCommand('Profiler.setSamplingInterval', {interval: 500}); await wc.debugger.sendCommand('Profiler.start'); }
      let orbitRun = null;
      if (orbit) orbitRun = js(orbitScript(360));
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x: p.x, y: p.y});
      const steps = () => receipts.slice(mark).filter(r => r.command === 'step');
      try {
        // The control itself stops at 20 steps, eight seconds, a refusal or an engine limit.
        await wait(async () => steps().length >= ticks || steps().some(r => r.status !== 'accepted') ||
          (steps().length > 0 && await js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold==='idle'")),
          label + ' ticks', 300000);
      } finally {
        await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x: p.x, y: p.y});
      }
      await wait(() => js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold!=='active'"), label + ' release', 300000).catch(() => {});
      await delay(400);
      const rendering = orbitRun ? await orbitRun : null;
      if (cpuProfile) fs.writeFileSync(path.join(output, `profile-${kind}.cpuprofile`), JSON.stringify((await wc.debugger.sendCommand('Profiler.stop')).profile));
      const input = await js('window.practicePerformance.input?.trusted');
      const rows = [];
      let skipped = 0;
      for (const [i, r] of steps().entries()) {
        const row = {kind, label, tick: i + 1, status: r.status, reason: r.reason, stateId: r.stateId, bridgeMs: r.received - r.started,
          requestToResponseMs: r.received - r.started, requestId: r.requestId};
        if (r.status !== 'rejected') {
          const start = i === 0 && input ? input : {at: toRenderer(r.started)};
          const done = await completion(start, r.stateId, r.caseHash, 15000).catch(() => null);
          if (!done) skipped++;
          else Object.assign(row, {inputToVisibleMs: done.fence.at - start.at, fromTrustedInput: i === 0 && !!input,
            responseToVisibleMs: done.fence.at - toRenderer(r.received)});
        }
        rows.push(row);
      }
      const accepted = rows.filter(r => r.status === 'accepted').length;
      const summary = {kind, label, orbit, ticks: rows.length, accepted, skippedAcceptedStates: skipped, rows, rendering};
      report.holds.push(summary); persist();
      console.log(stepping, kind, label, 'ticks', rows.length, 'skipped', skipped, rows.map(r => Math.round(r.inputToVisibleMs ?? -1)).join(','));
      const last = rows.findLast(r => r.status !== 'rejected');
      if (last) await ready(last.stateId);
      return summary;
    };
    const orbitScript = n => `(async()=>{
      const setv=(name,v)=>{const el=document.querySelector('[aria-label="'+name+'"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,String(v));el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));};
      const raf=()=>new Promise(r=>requestAnimationFrame(r));
      const frames=[],timers=[];
      const onF=e=>{const d=e.detail;frames.push({serial:d.serial,at:d.at,cpuMs:d.cpuMs,stateId:d.surgicalStateId});};
      const onT=e=>{const d=e.detail;timers.push({serial:d.serial,completed:d.completed,ms:d.milliseconds});};
      document.addEventListener('anatomy-frame',onF);document.addEventListener('anatomy-gpu-time',onT);
      const start=Number(document.querySelector('[aria-label="Viewing angle"]').value);
      const t0=performance.now();
      for(let i=0;i<${n};i++){const k=i%90;setv('Viewing angle',k<=45?k:90-k);await raf();}
      const t1=performance.now();
      await new Promise(r=>setTimeout(r,500));
      document.removeEventListener('anatomy-frame',onF);document.removeEventListener('anatomy-gpu-time',onT);
      setv('Viewing angle',start);
      const inLoop=frames.filter(f=>f.at>=t0&&f.at<=t1),serials=new Set(inLoop.map(f=>f.serial));
      const gpu=timers.filter(t=>serials.has(t.serial)&&t.completed&&t.ms!==undefined).map(t=>t.ms);
      const intervals=inLoop.slice(1).map((f,i)=>f.at-inLoop[i].at);
      return {wallMs:t1-t0,renderedFrames:inLoop.length,renderedFps:1000*inLoop.length/(t1-t0),intervalsMs:intervals,
        gpuMs:gpu,cpuSubmitMs:inLoop.map(f=>f.cpuMs),acceptedStatesDrawn:new Set(inLoop.map(f=>f.stateId)).size,
        viewport:[innerWidth,innerHeight],devicePixelRatio};
    })()`;
    const still = async name => {
      const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: 5, y: height - 5});
      await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      await delay(300);
      const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
      const image = await wc.capturePage(crop, {stayHidden: true, stayAwake: true});
      const file = `${name}-${stepping}-${width}x${height}.png`;
      fs.writeFileSync(path.join(output, file), image.toPNG());
      report.stills.push({name, file, stateId: (await accepted()).stateId, crop, camera: await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`)});
    };
    try {
      wc.setBackgroundThrottling(false); wc.debugger.attach('1.3');
      await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled', {enabled: true});
      if (await js('window.devicePixelRatio') !== 1) {
        await wc.debugger.sendCommand('Emulation.setDeviceMetricsOverride', {width: 0, height: 0, mobile: false, deviceScaleFactor: 1});
        await until('window.devicePixelRatio===1');
      }
      win.setContentSize(width, height); await until(`innerWidth===${width} && innerHeight===${height}`);
      assert(!win.isVisible());
      await js(`(${installPerformanceEvidence.toString()})()`);
      await js('window.practicePerformance.active=true');
      // Renderer side of each reply that took part in the live view delta: IPC receipt, merge, hand-over to the view.
      await js("window.viewDeltaEvents=[];document.addEventListener('surgical-view-delta',e=>window.viewDeltaEvents.push(e.detail));null");
      // The renderer's deferred admission tier: per drain, each covered state's pending window (VolumeRenderer).
      await js("window.deferredEvents=[];document.addEventListener('anatomy-deferred',e=>{window.deferredEvents.push(e.detail);if(window.deferredEvents.length>4000)window.deferredEvents.shift();});null");
      // Live loop events (use-surgical.ts): shown states, inputs and acknowledgements, renderer clock.
      await js(`window.liveLoopEvents=[];
        document.addEventListener('surgical-view-delta',e=>{if(e.detail.command==='liveLoop')window.liveLoopEvents.push({type:'state',...e.detail});});
        document.addEventListener('surgical-live-input',e=>window.liveLoopEvents.push({type:'input',...e.detail}));
        document.addEventListener('surgical-live-ack',e=>window.liveLoopEvents.push({type:'ack',...e.detail}));
        document.addEventListener('surgical-live-end',e=>window.liveLoopEvents.push({type:'end',...e.detail}));
        // The trusted release of a timed hold (both paths); the evidence module records presses only.
        document.addEventListener('pointerup',e=>{if(e.isTrusted)window.lastTrustedPointerUp=performance.now();},true);null`);
      clock = await alignRendererClock(js);
      assert(clock.valid, 'Renderer clock alignment failed');
      report.clock = {offset: clock.offset, maxErrorMs: clock.maxErrorMs};
      report.gpu = app.getGPUFeatureStatus();
      await until("!!document.querySelector('.rl-viewer canvas') && !document.querySelector('.viewer-loading')", 300000);
      await press('Rehearse');
      // The warm-only open refuses the cold replay; the production control resumes the saved state instead.
      await until(`!!(${byName('Resume saved state for practice')})`, 300000);
      await choose('Practice stepping law', stepping);
      if (removalField) { await press('Practice removal field'); await until(`(${byName('Practice removal field')}).checked`); }
      if (fluidLaw) { await press('Practice fluid law 2'); await until(`(${byName('Practice fluid law 2')}).checked`); }
      const resumeAt = wall();
      await press('Resume saved state for practice');
      await wait(() => report.ipc.some(r => r.command === 'resumeSavedState' && r.stateId), 'resumed episode', 300000);
      const resumed = report.ipc.find(r => r.command === 'resumeSavedState');
      report.resume = {bridgeMs: resumed.received - resumed.started, clickToResponseMs: resumed.received - resumeAt,
        position: resumed.position, stateId: resumed.stateId, stepping: resumed.stepping};
      await ready(resumed.stateId);
      report.resume.clickToVisibleMs = wall() - resumeAt;
      report.labels = await js(`({stepping:document.querySelector('[aria-label="Stepping law"]')?.textContent,
        removal:document.querySelector('[aria-label="Removal model"]')?.textContent,
        fluidLaw:document.querySelector('[aria-label="Fluid law"]')?.textContent,
        resumed:document.querySelector('[aria-label="Saved state resume"]')?.textContent})`);
      const surgeon = "document.querySelector('[aria-label=\"Surgeon microscope view\"]')?.dataset.operativeView==='surgeon'";
      if (!await js(surgeon)) await press('Surgeon / Microscope');
      await until(surgeon, 60000);
      await ready((await accepted()).stateId);
      await wait(() => report.sourceSurfaces?.status, 'source-surface reply', 180000);
      report.scene = report.sourceSurfaces.status === 'available' ? 'source surfaces' : '1 mm engine-cell fallback';
      assert(allowFallback || report.sourceSurfaces.status === 'available',
        'Source surfaces unavailable (' + report.sourceSurfaces.code + '); set RESSECTIONLAB_SOURCE_SURFACE_DIRS or pass --allow-fallback');
      if (report.sourceSurfaces.status !== 'available')
        await until("!!document.querySelector('[data-source-surfaces=unavailable]')", 30000);
      await ready((await accepted()).stateId);
      await delay(1500);
      // The warm-only refusal leaves an app error notice over the field; dismiss it with its own control.
      if (await js(`!!(${byName('Dismiss error')})`)) await press('Dismiss error');
      if (cavityCamera) {
        // The cavity of the late real-head state, seen down the exterior direction (the frozen-studio top look).
        const setv = (name, value) => js(`(()=>{const el=document.querySelector(${q('[aria-label="' + name + '"]')});if(!el)throw Error('Missing '+${q(name)});
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${q(String(value))});
          el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
        const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', 34);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, [30.14, 37.41, 27.8][i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        // Tilted 35 degrees (azimuth 75), as the frozen-studio tilt look: the CUSA enters near the exterior
        // direction, so straight down the axis its handpiece fills the field.
        await setv('Angle direction', 75); await paint();
        for (let a = 1; a <= 35; a++) { await setv('Viewing angle', a); await paint(); }
        await paint(); await delay(500);
        report.camera = await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`);
      }
      if (stills) {
        const image = await wc.capturePage(undefined, {stayHidden: true, stayAwake: true});
        fs.writeFileSync(path.join(output, `app-${stepping}-${width}x${height}.png`), image.toPNG());
        await still('before');
      }
      // Suction pass over the pool (recorded actions 1,515-1,522 of the run 8 continuation, through the controls).
      await press('left hand');
      await act('place', 'Place tool');
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 75.23927588198563); await number('Tool position A', 52.19992469047051); await number('Tool position S', 52.42181710920346);
        await number('Action duration', .7);
      });
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 33.1); await number('Tool position A', 37.3); await number('Tool position S', 32.2);
        await number('Action duration', .6);
      });
      await holdControls();
      await hold('held-suction', 'Hold to apply', heldTicks);
      await hold('held-suction-rendering', 'Hold to apply', heldTicks, {orbit: true});
      if (stills) await still('after-suction');
      await press('Jog and commit');
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 41.51637192506813); await number('Tool position A', 40.26145292928199); await number('Tool position S', 36.27247840076648);
        await number('Action duration', .4);
      });
      await act('withdraw', 'Withdraw tool', async () => { await number('Action duration', 1); });
      // CUSA: placement on the planned line, descent, held advance and application, withdrawal and re-entry.
      await press('right hand');
      // CUSA amplitude, vacuum, irrigation and duty through the production parameter controls (run 8 settings: 1, 0.5, 2, 1).
      const cusa = async (amplitude, aspiration, irrigation, duty) => {
        await number('CUSA amplitude fraction', amplitude); await number('CUSA vacuum fraction', aspiration);
        await number('CUSA irrigation · mL/min', irrigation); await number('CUSA duty fraction', duty);
      };
      const line = async () => {
        if (cusaSettings) await cusa(1, .5, 2, 1);
        await number('Tool position R', 106.00735883126542); await number('Tool position A', 59.37948895392761); await number('Tool position S', 65.49962000621674);
        await number('Action duration', .1);
      };
      await act('place', 'Place tool', line);
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 42.857462249521795); await number('Tool position A', 37.02336985972744); await number('Tool position S', 35.258183189143665);
        await number('Action duration', 2.94);
      });
      if (cusaSettings) {
        // The recorded run 8 CUSA settings and the tunnel apply (live2/field-probe.log), so the held strokes cut.
        await act('apply', 'Apply tool', async () => {
          await cusa(0, 1, 0, 1);
          await number('Tool position R', 25.7); await number('Tool position A', 30.9); await number('Tool position S', 27.0);
          await number('Action duration', 1.33);
        });
        await cusa(1, .5, 2, 1);
      } else if (removalField) {
        // Into the tumour along the line (recorded run 8 continuation tunnel point), so the held strokes cut.
        await act('move', 'Move tool', async () => {
          await number('Tool position R', 25.7); await number('Tool position A', 30.9); await number('Tool position S', 27.0);
          await number('Action duration', 1.33);
        });
      }
      await act('activate', 'Activate tool', async () => { await number('Action duration', .1); });
      const focusOn = async (focus, fieldMm, angle) => {
        const setv = (name, value) => js(`(()=>{const el=document.querySelector(${q('[aria-label="' + name + '"]')});if(!el)throw Error('Missing '+${q(name)});
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${q(String(value))});
          el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
        const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', fieldMm);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, focus[i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        await setv('Angle direction', 75); await paint();
        for (let a = 1; a <= angle; a++) { await setv('Viewing angle', a); await paint(); }
        await paint(); await delay(500);
      };
      let tipFocus = null;
      if (tipCamera) {
        const tools = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'{}')`);
        tipFocus = tools.right?.position ?? null;
        assert(Array.isArray(tipFocus) && tipFocus.length === 3, 'No accepted CUSA tip position');
        report.tipFocus = tipFocus;
        await focusOn(tipFocus, tipCamera, 30);
        report.camera = await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`);
      }
      await holdControls();
      await hold('held-cusa-advance', 'Hold to advance', heldTicks);
      await hold('held-cusa-apply', 'Hold to apply', heldTicks);
      if (tipCamera) {
        // The wide context still at the same focus.
        await focusOn(tipFocus, 34, 30);
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const image = await wc.capturePage({x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)}, {stayHidden: true, stayAwake: true});
        fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
        fs.writeFileSync(path.join(output, 'frames', 'wide-after.png'), image.toPNG());
      }
      await press('Jog and commit');
      await act('deactivate', 'Deactivate tool', async () => { await number('Action duration', .1); });
      await act('withdraw', 'Withdraw tool', async () => { await number('Action duration', 1); });
      await act('place', 'Place tool', line);
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 42.857462249521795); await number('Tool position A', 37.02336985972744); await number('Tool position S', 35.258183189143665);
        await number('Action duration', 2.94);
      });
      if (stills) await still('after-sequence');
      report.final = await accepted();
      report.viewDeltaEvents = await js('window.viewDeltaEvents');
      report.stages = sidecar.stages;
      report.sidecarLifecycle = sidecar.lifecycle;
      await sidecar.stop();
      assert(!win.isVisible() && !report.windowShown);
      report.passed = true; persist(); console.log(paper); app.exit(0);
    } catch (error) {
      report.error = String(error.stack ?? error);
      report.body = await js('document.body.innerText.slice(0,6000)').catch(() => null);
      report.stages = sidecar.stages;
      try { fs.writeFileSync(path.join(output, 'failure.png'), (await wc.capturePage(undefined, {stayHidden: true, stayAwake: true})).toPNG()); } catch {}
      console.error(error);
      await sidecar.stop().catch(() => {});
      persist(); app.exit(1);
    }
  });
});
app.on('quit', () => fs.rmSync(scratch, {recursive: true, force: true}));
require(main);
