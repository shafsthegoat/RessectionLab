'use strict';
// Hidden renderer replay of a recorded native Sandbox unit stream (R1, docs/rehearsal-performance.md,
// "Renderer on the combined build (R1, December 21)"). Harness only: nothing here is loaded by the app.
//
// Record the first native episode of any hidden Sandbox run (the stream the renderer received, byte for byte):
//   electron desktop/electron/replay-unit-stream.cjs record STREAM SECONDS -- PACKAGE OUT --sandbox [verify-live-practice args]
// Replay it into a fresh hidden app on the same prepared start, with no engine episode, and measure the renderer:
//   electron desktop/electron/replay-unit-stream.cjs replay STREAM FROM_S TO_S [--cpu-profile] [--heap] [--snapshots S1,S2] [--band-record] [--end-views VIEWS.json] [--inspect-check] [--draw-rates F1,F2 --draw-seconds S] -- PACKAGE OUT --sandbox --stills-plan WAIT.json --size WxH
//
// Recording wraps SurgicalEpisodeIpc (the main-process owner of the episode lanes) before verify-live-practice.cjs
// requires main.cjs: each event and frame of the first episode is appended with its main-process receipt time.
// Replay answers the renderer's own surgicalEpisode request from the file: events and frames go through the same
// SurgicalEpisodeIpc.event/frame delivery, with the recorded episode id rewritten to the new request id. A UNIT is
// sent no earlier than its recorded offset and only while the renderer holds fewer uncredited units than the
// recorded unitWindow (its episodeAck credits, as the publisher would). Before FROM_S (and before the engine's `started`,
// its preparation) the stream is fed as fast as credits allow; FROM_S..TO_S is paced at the recorded times and measured: completed frames (GPU fences), the hidden
// harness's episode-field stages, anatomy-frame CPU time, process working sets every 10 s, and optionally a CPU profile and a sampling heap profile
// (512 KiB sampling interval, collected objects included). The field is then captured once the last unit is drawn, and the app exits.
// --draw-rates 20,40,60: after the last unit, the still view is asked for that many times a second, for --draw-seconds (60) each and with
// 12 s without a frame before each rate. Nothing else runs, so a change of GPU time is the card's own (scripts/gpu_states.m logs its clock).
// Set RESECTIONLAB_REFERENCE_PATHS=native-full-redraw, or an unchanged picture is put back and not drawn.
// The engine still opens the case (the sidecar loads the study); no engine episode is started.
const fs = require('node:fs');
const path = require('node:path');
const {app} = require('electron');
const {SurgicalEpisodeIpc} = require('./surgical-episode-ipc.cjs');

const args = process.argv.slice(2);
const split = args.indexOf('--');
if (split < 0) throw Error('usage: replay-unit-stream.cjs record|replay ... -- PACKAGE OUT [verify-live-practice args]');
const [mode, streamFile, ...rest] = args.slice(0, split);
const harnessArgs = args.slice(split + 1);
const output = path.resolve(harnessArgs[1]);
const wall = () => performance.timeOrigin + performance.now();
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

// --- file format: 'RLUS1\n', then records [u8 type][f64 msFromStart][u32 jsonBytes][u32 dataBytes][json][data] ---
const EVENT = 1, FRAME = 2, INPUT = 3, RUN = 4;
function writer(file) {
  const fd = fs.openSync(file, 'wx');
  fs.writeSync(fd, 'RLUS1\n');
  const head = Buffer.alloc(17);
  return {fd, write(type, ms, json, data) {
    const text = Buffer.from(JSON.stringify(json));
    head.writeUInt8(type, 0); head.writeDoubleLE(ms, 1); head.writeUInt32LE(text.length, 9); head.writeUInt32LE(data?.byteLength ?? 0, 13);
    fs.writeSync(fd, head); fs.writeSync(fd, text);
    if (data) fs.writeSync(fd, data);
  }, close() { fs.closeSync(fd); }};
}
function* records(file) {
  const fd = fs.openSync(file, 'r'), magic = Buffer.alloc(6), head = Buffer.alloc(17);
  fs.readSync(fd, magic, 0, 6, 0);
  if (magic.toString() !== 'RLUS1\n') throw Error('Not a unit stream recording');
  let at = 6;
  for (;;) {
    if (fs.readSync(fd, head, 0, 17, at) < 17) break;
    const type = head.readUInt8(0), ms = head.readDoubleLE(1), n = head.readUInt32LE(9), m = head.readUInt32LE(13);
    const body = Buffer.allocUnsafe(n + m);
    if (fs.readSync(fd, body, 0, n + m, at + 17) < n + m) break;
    at += 17 + n + m;
    yield {type, ms, json: JSON.parse(body.subarray(0, n).toString()), data: m ? body.subarray(n) : null};
  }
  fs.closeSync(fd);
}
const replaceAll = (bytes, from, to) => {
  for (let i = bytes.indexOf(from); i >= 0; i = bytes.indexOf(from, i + to.length)) to.copy(bytes, i);
  return bytes;
};

if (mode === 'record') {
  const seconds = Number(rest[0]);
  if (!(seconds > 0)) throw Error('record STREAM SECONDS');
  const out = writer(path.resolve(streamFile));
  let episode = null, t0 = 0, closed = false;
  const close = why => { if (!closed && episode) { closed = true; out.write(RUN, performance.now() - t0, {closed: why}); out.close(); console.log('unit stream recorded:', why); } };
  const live = () => episode && !closed && (performance.now() - t0 <= seconds * 1000 || (close('duration'), false));
  const {run, event, frame, input} = SurgicalEpisodeIpc.prototype;
  SurgicalEpisodeIpc.prototype.run = function (owner, runArgs) {
    if (!episode) { episode = runArgs.requestId; t0 = performance.now(); out.write(RUN, 0, {args: runArgs, epochMs: wall()}); }
    const done = run.call(this, owner, runArgs);
    if (runArgs.requestId === episode) done.then(result => { if (live()) out.write(RUN, performance.now() - t0, {result}); close('end'); },
      error => { if (live()) out.write(RUN, performance.now() - t0, {error: String(error)}); close('error'); });
    return done;
  };
  SurgicalEpisodeIpc.prototype.event = function (payload) {
    if (payload?.op === 'surgicalEpisode' && payload.id === episode && live()) out.write(EVENT, performance.now() - t0, payload);
    return event.call(this, payload);
  };
  SurgicalEpisodeIpc.prototype.frame = function (f, copied) {
    if (f.loopId === episode && live()) {
      const {bytes, ...meta} = f;
      out.write(FRAME, performance.now() - t0, meta, bytes);   // synchronous: a reused receive buffer is copied before delivery
    }
    return frame.call(this, f, copied);
  };
  SurgicalEpisodeIpc.prototype.input = function (owner, inputArgs) {
    if (inputArgs?.episodeId === episode && live()) out.write(INPUT, performance.now() - t0, {command: inputArgs.command, revision: inputArgs.revision ?? null});
    return input.call(this, owner, inputArgs);
  };
  app.on('will-quit', () => close('quit'));
} else if (mode === 'replay') {
  const fromS = Number(rest[0]), toS = Number(rest[1]);
  if (!(toS > fromS && fromS >= 0)) throw Error('replay STREAM FROM_S TO_S');
  const cpuProfile = rest.includes('--cpu-profile'), heap = rest.includes('--heap'), bandRecord = rest.includes('--band-record');
  const inspectCheck = rest.includes('--inspect-check');
  const endViews = rest.includes('--end-views') ? JSON.parse(fs.readFileSync(rest[rest.indexOf('--end-views') + 1], 'utf8')) : [];
  const drawRates = rest.includes('--draw-rates') ? rest[rest.indexOf('--draw-rates') + 1].split(',').map(Number) : [];
  const drawSeconds = rest.includes('--draw-seconds') ? Number(rest[rest.indexOf('--draw-seconds') + 1]) : 60;
  if (!drawRates.every(rate => rate > 0) || !(drawSeconds > 0)) throw Error('--draw-rates F1,F2 --draw-seconds S');
  // --snapshots S1,S2: a page heap snapshot when the recorded stream reaches each time (retained storage by owner, not allocation).
  const snapshotAt = (rest[rest.indexOf('--snapshots') + 1] ?? '').split(',').map(Number).filter(v => rest.includes('--snapshots') && Number.isFinite(v));
  const report = {stream: path.resolve(streamFile), fromS, toS, cpuProfile, heap, referencePaths: process.env.RESECTIONLAB_REFERENCE_PATHS ?? '',
    units: 0, creditWaits: 0, creditWaitMs: 0, lateUnits: 0, lateMs: 0, timeouts: 0, events: 0};
  let page = null;
  app.on('browser-window-created', (_, win) => { page ??= win.webContents; });
  const {run, input} = SurgicalEpisodeIpc.prototype;
  let replaying = null;
  SurgicalEpisodeIpc.prototype.input = function (owner, inputArgs) {
    if (!replaying || inputArgs?.episodeId !== replaying.id) return input.call(this, owner, inputArgs);
    if (inputArgs.command === 'episodeAck') replaying.credit(inputArgs.revision);
    return Promise.resolve({episodeId: inputArgs.episodeId, accepted: true, inputSeq: ++replaying.inputSeq});
  };
  SurgicalEpisodeIpc.prototype.run = function (owner, runArgs) {
    if (replaying) throw Error('The replay plays one episode');
    const ipc = this, request = this.request;
    replaying = {id: runArgs.requestId, inputSeq: 1e6, outstanding: new Set(), waiters: []};
    replaying.credit = revision => { replaying.outstanding.delete(revision); for (const w of replaying.waiters.splice(0)) w(); };
    this.request = (op, a, ms) => op === 'surgicalEpisode' && a.requestId === replaying.id ? play(ipc, a) : request(op, a, ms);
    try { return run.call(this, owner, runArgs); } finally { this.request = request; }
  };
  const js = code => page.executeJavaScript(code, true);
  async function play(ipc, runArgs) {
    const all = records(path.resolve(streamFile));
    const first = all.next().value;
    if (first?.type !== RUN || !first.json.args) throw Error('The recording does not start with its episode');
    const oldId = Buffer.from(first.json.args.requestId), newId = Buffer.from(runArgs.requestId);
    if (oldId.length !== newId.length) throw Error('Episode ids differ in length');
    const recordedEpoch = first.json.epochMs, oldText = first.json.args.requestId;
    let window = 1, begun = performance.now(), measuring = null;
    const offset = () => performance.now() - begun;
    const startMeasure = async () => {
      const at = await js(`(()=>{const m=window.__r1={frames:[],fences:[],gpu:[]};
        document.addEventListener('anatomy-frame',e=>{const d=e.detail;m.frames.push([d.at,d.cpuMs??null,d.engineFrame?.poseRevision??null,d.renderStages??null,d.serial,d.episodeContent?.revision??null,d.submittedAt]);});
        document.addEventListener('anatomy-gpu-time',e=>{if(e.detail.completed!==false)m.gpu.push([e.detail.serial,e.detail.milliseconds]);});
        document.addEventListener('anatomy-gpu',e=>{if(e.detail.completed!==false)m.fences.push([e.detail.completionAt,e.detail.serial]);});
        return performance.now();})()`);
      if (cpuProfile) {
        await page.debugger.sendCommand('Profiler.enable');
        await page.debugger.sendCommand('Profiler.setSamplingInterval', {interval: 1000});
        await page.debugger.sendCommand('Profiler.start');
      }
      if (heap) {
        await page.debugger.sendCommand('HeapProfiler.enable');
        await page.debugger.sendCommand('HeapProfiler.startSampling', {samplingInterval: 524288, includeObjectsCollectedByMajorGC: true, includeObjectsCollectedByMinorGC: true});
      }
      measuring = {startedRenderer: at, startedWall: wall(), startedOffsetMs: offset(), load: require('node:os').loadavg(), memory: []};
      // Working sets (MiB) of the page, GPU and main processes, and the page's live V8 heap, every 10 s.
      const sample = async () => {
        const metrics = app.getAppMetrics(), mib = type => metrics.filter(m => m.type === type).reduce((a, m) => a + (m.memory?.workingSetSize ?? 0), 0) / 1024;
        const heap = await page.debugger.sendCommand('Runtime.getHeapUsage').catch(() => null);
        measuring.memory.push({s: (wall() - measuring.startedWall) / 1000, renderer: mib('Tab'), gpu: mib('GPU'), main: mib('Browser'),
          v8: heap ? heap.usedSize / 1048576 : null});
      };
      void sample(); memoryTimer = setInterval(() => void sample(), 10000);
      console.log('replay measuring from', fromS, 's at replay offset', (offset() / 1000).toFixed(1), 's');
    };
    const sent = [];   // [revision, epoch ms] of each measured UNIT, for its time to a completed frame
    let pacing = false, started = false, memoryTimer = null;
    for (const rec of all) {
      const recordedS = rec.ms / 1000;
      if (recordedS >= toS) break;
      // Nothing is active before the engine's `started` (its preparation): the measured stretch begins after it.
      if (!measuring && started && recordedS >= fromS) {
        await startMeasure();
        // The measured stretch keeps the recorded spacing from here on.
        begun = performance.now() - rec.ms; pacing = true;
      }
      while (snapshotAt.length && recordedS >= snapshotAt[0]) {
        const at = snapshotAt.shift(), file = path.join(output, `snap-${at}.heapsnapshot`), began = performance.now();
        await page.takeHeapSnapshot(file);
        (report.snapshots ??= []).push({recordedS: at, file: path.basename(file), ms: performance.now() - began});
        if (pacing) begun += performance.now() - began;   // the snapshot's pause does not count as lateness
      }
      if (pacing) {
        const late = offset() - rec.ms;
        if (late < 0) await delay(-late); else if (rec.type === FRAME && late > 2) { report.lateUnits++; report.lateMs += late; }
      }
      if (rec.type === EVENT) {
        const payload = JSON.parse(JSON.stringify(rec.json).split(oldText).join(runArgs.requestId));
        if (payload.live?.kind === 'started') { started = true; if (payload.live.unitWindow) window = Number(payload.live.unitWindow); }
        ipc.event(payload); report.events++;
      } else if (rec.type === FRAME) {
        if (rec.json.kind === 'unit') {
          const waited = performance.now();
          let waitedOnce = false;
          while (replaying.outstanding.size >= window) {
            waitedOnce = true;
            const ok = await Promise.race([new Promise(resolve => replaying.waiters.push(() => resolve(true))), delay(10000).then(() => false)]);
            if (!ok) { report.timeouts++; replaying.outstanding.clear(); }
          }
          if (waitedOnce && measuring) { report.creditWaits++; report.creditWaitMs += performance.now() - waited; }
          replaying.outstanding.add(rec.json.seq);
        }
        if (rec.json.kind === 'unit' && measuring) sent.push([rec.json.seq, wall()]);
        const bytes = replaceAll(Buffer.from(rec.data), oldId, newId);
        const shift = wall() - (recordedEpoch + rec.ms);
        const baseHeader = (32 + bytes.readUInt16LE(20) + 7) & ~7;
        if (bytes.readUInt16LE(6) === baseHeader + 8) bytes.writeDoubleLE(bytes.readDoubleLE(baseHeader) + shift, baseHeader);
        const frame = {...rec.json, loopId: runArgs.requestId, bytes: new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.length),
          ...(rec.json.publishedEpochMs !== undefined ? {publishedEpochMs: rec.json.publishedEpochMs + shift} : {}), mainReceivedEpochMs: wall()};
        if (rec.json.kind === 'unit' && measuring) report.units++;
        ipc.frame(frame);
      }
    }
    if (!measuring) throw Error('The recording ended before FROM_S');
    clearInterval(memoryTimer);
    const stoppedRenderer = await js('performance.now()');
    Object.assign(measuring, {stoppedRenderer, stoppedWall: wall(), load2: require('node:os').loadavg()});
    if (cpuProfile) {
      const {profile} = await page.debugger.sendCommand('Profiler.stop');
      fs.writeFileSync(path.join(output, 'replay.cpuprofile'), JSON.stringify(profile));
    }
    if (heap) {
      const {profile} = await page.debugger.sendCommand('HeapProfiler.stopSampling');
      fs.writeFileSync(path.join(output, 'replay.heapprofile'), JSON.stringify(profile));
    }
    const t0 = measuring.startedRenderer, t1 = stoppedRenderer;
    report.measured = measuring;
    report.page = await js(`(()=>{const m=window.__r1,h=window.__episodeHarness,t0=${t0},t1=${t1};
      const stages={};for(const s of h.fieldStages)if(s.at>=t0&&s.at<t1){const r=stages[s.stage]??={n:0,ms:0,all:[]};r.n++;r.ms+=s.ms;r.all.push(s.ms);if(Number.isFinite(s.workerMs))r.workerMs=(r.workerMs??0)+s.workerMs;}
      for(const r of Object.values(stages)){r.all.sort((a,b)=>a-b);r.p50=r.all[Math.floor(r.all.length*.5)];r.p95=r.all[Math.min(r.all.length-1,Math.ceil(r.all.length*.95)-1)];delete r.all;}
      const fences=m.fences.filter(f=>f[0]>=t0&&f[0]<t1),frames=m.frames.filter(f=>f[0]>=t0&&f[0]<t1);
      const cpu=frames.map(f=>f[1]).filter(Number.isFinite);
      const windows=[];for(let a=t0;a+10000<=t1+1;a+=10000)windows.push(fences.filter(f=>f[0]>=a&&f[0]<a+10000).length/10);
      const poses=new Set(frames.map(f=>f[2]).filter(v=>v!==null));
      return {seconds:(t1-t0)/1000,completed:fences.length,fps:fences.length/((t1-t0)/1000),windows,submitted:frames.length,distinctPoses:poses.size,
        frameCpuMsPerS:cpu.reduce((a,b)=>a+b,0)/((t1-t0)/1000),stages,longTasks:h.longTasks.filter(t=>t.at>=t0&&t.at<t1).reduce((a,t)=>a+t.ms,0)/((t1-t0)/1000)};})()`);
    // Each UNIT's time from its delivery to the first completed frame that draws its poses, and its field content.
    Object.assign(report.page, await js(`(()=>{const m=window.__r1,sent=${JSON.stringify(sent)},done=new Map(m.fences.map(([at,serial])=>[serial,at]));
      const rows=m.frames.map(f=>({pose:f[2],content:f[5],start:f[0],submit:f[6],done:done.get(f[4])})).filter(f=>f.done!==undefined);
      const stat=a=>{a=a.filter(Number.isFinite).sort((x,y)=>x-y);const q=p=>a[Math.min(a.length-1,Math.floor(a.length*p))];return {n:a.length,p50:q(.5),p95:q(.95),p99:q(.99),max:a.at(-1)};};
      const to=key=>stat(sent.map(([seq,at])=>{const f=rows.find(r=>r[key]!==null&&r[key]>=seq);return f?f.done+performance.timeOrigin-at:NaN;}));
      return {unitToDrawnPose:to('pose'),unitToDrawnContent:to('content'),submitToFence:stat(rows.map(r=>r.done-r.submit)),
        gpuMs:stat(m.gpu.map(g=>g[1])),fenceToNextFrame:stat(rows.slice(1).map((r,i)=>r.start-rows[i].done))};})()`));
    report.unitsPerS = report.units / report.page.seconds;
    // Least-squares MiB/min after the first 60 s of the measured stretch (warm-up), per series.
    const slope = key => { const rows = measuring.memory.filter(r => r.s >= 60 && Number.isFinite(r[key])); if (rows.length < 3) return null;
      const n = rows.length, mx = rows.reduce((a, r) => a + r.s, 0) / n, my = rows.reduce((a, r) => a + r[key], 0) / n;
      const b = rows.reduce((a, r) => a + (r.s - mx) * (r[key] - my), 0) / rows.reduce((a, r) => a + (r.s - mx) ** 2, 0); return b * 60; };
    report.memorySlopes = {renderer: slope('renderer'), gpu: slope('gpu'), main: slope('main'), v8: slope('v8')};
    // The still: the last replayed unit, drawn and settled.
    const settleBegun = performance.now();
    while (replaying.outstanding.size && performance.now() - settleBegun < 20000) await delay(50);
    await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))'); await delay(1500);
    await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
    const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
    const image = await page.capturePage({x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)}, {stayHidden: true, stayAwake: true});
    fs.writeFileSync(path.join(output, 'replay-end-field.png'), image.toPNG());
    report.lastUnit = await js('window.__episodeHarness.lastDrawnFrame?.poseRevision??null');
    report.endInspecting = await js(`document.querySelector('button[aria-label="Inspect cut"]')?.getAttribute('aria-pressed')??null`);
    report.endSlots = await js('window.__episodeHarness.lastDrawnFrame?.slots??null');
    report.draws = [];
    for (const rate of drawRates) {
      await delay(12000);
      const from = wall(), begun = await js('performance.now()');
      await js(`new Promise(done=>{const end=performance.now()+${drawSeconds * 1000},step=${1000 / rate};let next=performance.now();
        const turn=()=>{const now=performance.now();if(now>=end)return done();if(now>=next){next=Math.max(next+step,now);rlFrozenRenderer.requestRender(false);}setTimeout(turn,Math.max(0,next-performance.now()));};turn();})`);
      await delay(200);
      report.draws.push({rate, from, to: wall(), frames: await js(`(()=>{const m=window.__r1,ms=new Map(m.gpu);
        return m.fences.filter(([at])=>at>=${begun}).map(([at,serial])=>[at+performance.timeOrigin,ms.get(serial)??null]);})()`)});
    }
    // --inspect-check (R2): a cut inspection (the one the stream's withdrawal started on its own, else entered with the button) hides the
    // instruments; a steer (W, as a real key event) must end it on its own and draw the tool again. Records the renderer's own slot record
    // (visible, hidden, the tip's projection) before and after, and counts tool pixels (grey, unlike tissue) around the projected tip.
    if (inspectCheck) {
      const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      // The renderer's own per-frame record of each tool tip (normalised device coordinates of its pane) and whether its mesh is drawn.
      const state = () => js(`(()=>{const pane=document.querySelector('[data-tool-tips]'),field=document.querySelector('[data-accepted-tools]');
        const p=pane?.getBoundingClientRect(),f=field?.getBoundingClientRect();
        return {inspecting:document.querySelector('button[aria-label="Inspect cut"]')?.getAttribute('aria-pressed')==='true',
          right:pane?JSON.parse(pane.dataset.toolTips).right??null:null,pane:p&&f?{x:p.x-f.x,y:p.y-f.y,width:p.width,height:p.height,fieldWidth:f.width}:null};})()`);
      const field = async file => {
        await paint(); await delay(300); await paint();
        const box = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const image = await page.capturePage({x: Math.ceil(box.x), y: Math.ceil(box.y), width: Math.floor(box.width), height: Math.floor(box.height)}, {stayHidden: true, stayAwake: true});
        fs.writeFileSync(path.join(output, file), image.toPNG());
        return image;
      };
      // Grey pixels (instrument metal) within 10 px of the projected tip; tissue, skin and blood are strongly red.
      const toolPixels = (image, ndc, pane) => {
        if (!ndc || !pane) return null;
        const {width, height} = image.getSize(), bgra = image.toBitmap(), scale = width / Math.floor(pane.fieldWidth);
        const cx = Math.round((pane.x + (ndc[0] + 1) / 2 * pane.width) * scale), cy = Math.round((pane.y + (1 - ndc[1]) / 2 * pane.height) * scale);
        let grey = 0, seen = 0;
        for (let y = cy - 10; y <= cy + 10; y++) for (let x = cx - 10; x <= cx + 10; x++) {
          if (x < 0 || y < 0 || x >= width || y >= height) continue;
          const i = 4 * (y * width + x), b = bgra[i], g = bgra[i + 1], r = bgra[i + 2];
          seen++; if (Math.max(r, g, b) - Math.min(r, g, b) < 28 && Math.max(r, g, b) > 45) grey++;
        }
        return {at: [cx, cy], grey, seen};
      };
      const key = async (type, code, key, vk) => page.debugger.sendCommand('Input.dispatchKeyEvent', {type, code, key, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk});
      if (!page.debugger.isAttached()) page.debugger.attach('1.3');
      const check = report.inspectCheck = {auto: null};
      let before = await state();
      check.auto = before.inspecting;
      if (!before.inspecting) { await js(`document.querySelector('button[aria-label="Inspect cut"]')?.click()`); await delay(2500); before = await state(); }
      const hiddenImage = await field('inspect-before.png');
      check.before = {...before, pixels: toolPixels(hiddenImage, before.right?.ndc, before.pane)};
      await key('keyDown', 'KeyW', 'w', 87); await delay(300); await key('keyUp', 'KeyW', 'w', 87);
      await delay(1500);
      const after = await state(), shownImage = await field('inspect-after.png');
      check.after = {...after, pixels: toolPixels(shownImage, after.right?.ndc, after.pane)};
      check.pass = check.before.inspecting && before.right?.drawn === false && !after.inspecting && after.right?.drawn === true && (check.after.pixels?.grey ?? 0) >= 12;
      console.log('inspect check', JSON.stringify(check));
    }
    // --end-views FILE: after the end still, aim the microscope (focus at a hand's tip, 'right' or 'left', or an RAS point)
    // and photograph each view, with the liquid bodies, wounds and drawn liquid the renderer holds at that moment.
    if (endViews.length) {
      const setv = (name, value) => js(`(()=>{const el=document.querySelector('[aria-label=${JSON.stringify(name)}]');if(!el)throw Error('Missing '+${JSON.stringify(name)});
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,String(${JSON.stringify(value)}));el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
      const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      const settings = await js(`(()=>{const d=[...document.querySelectorAll('summary')].find(e=>e.textContent.includes('Microscope settings'))?.parentElement;if(d&&!d.open){d.open=true;return true;}return false;})()`);
      report.endViews = [];
      for (const view of endViews) {
        // The Sandbox's Inspect cut state (the camera at the cut floor, instruments hidden): `return: true` leaves it first, as I does.
        const inspecting = () => js(`document.querySelector('button[aria-label="Inspect cut"]')?.getAttribute('aria-pressed')==='true'`);
        const wasInspecting = await inspecting();
        if (view.return && wasInspecting) { await js(`document.querySelector('button[aria-label="Inspect cut"]').click()`); await delay(1200); await paint(); }
        const tools = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'{}')`);
        const focus = Array.isArray(view.focus) ? view.focus : tools[view.focus ?? 'right']?.position;
        if (!focus) { report.endViews.push({name: view.name, error: 'no focus'}); continue; }
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', view.fieldMm ?? 40);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, focus[i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        await setv('Angle direction', view.azimuth ?? 75); await paint();
        const angle = view.angle ?? 30;
        for (let a = 1; a <= Math.abs(angle); a++) { await setv('Viewing angle', a * Math.sign(angle)); await paint(); }
        await paint(); await delay(1500); await paint();
        const box = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const shot = await page.capturePage({x: Math.ceil(box.x), y: Math.ceil(box.y), width: Math.floor(box.width), height: Math.floor(box.height)}, {stayHidden: true, stayAwake: true});
        fs.writeFileSync(path.join(output, `view-${view.name}.png`), shot.toPNG());
        report.endViews.push({name: view.name, focus, tools, wasInspecting, inspecting: await inspecting(), file: `view-${view.name}.png`, field: await js(`(()=>{const r=globalThis.__resectionlabEpisode,f=r?.fieldsView??{};
          const body=f.fluidBodiesV2,w=f.vesselBleedingV1;
          return {revision:r?.consumer?.revision??null,liquid:body?.bodies?.map(b=>({cells:b.cells.length,mm3:b.volumeMm3,level:b.levelMm,blood:b.bloodShare,settled:b.settled}))??null,
            wounds:w?Object.values(w.wounds).map(x=>({id:x.id,rate:x.rateMm3PerSecond,sealed:x.sealFraction>=1,at:x.positionRas})):null,
            drawnLiquid:window.__episodeHarness?.lastDrawnFrame?.liquid??null,drawnSlots:window.__episodeHarness?.lastDrawnFrame?.slots??null,
            renderedToolSlots:document.querySelector('[data-rendered-tool-slots]')?.dataset.renderedToolSlots??null};})()`)});
      }
      if (settings) await js(`(()=>{const d=[...document.querySelectorAll('summary')].find(e=>e.textContent.includes('Microscope settings'))?.parentElement;if(d)d.open=false;})()`);
    }
    // --band-record (with the harness's --record-band): the material band worker's inputs, every request's full rows
    // as set/drop against the previous one, with the native-front flags, for offline rebuilds of the same walls.
    if (bandRecord) {
      const text = await js(`(()=>{const all=window.__rlMaterialBandRecords??(window.__rlMaterialBandRecord?[window.__rlMaterialBandRecord]:[]);if(!all.length)return null;
        const b64=a=>{const u=new Uint8Array(a.buffer,a.byteOffset,a.byteLength);let s='';for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s);};
        return JSON.stringify(all.map(r=>{
        const i=r.init;let held=new Map();
        const requests=r.requests.map(q=>{const next=new Map(q.rows.map(row=>[row[0],JSON.stringify(row)]));
          const set=q.rows.filter(row=>held.get(row[0])!==next.get(row[0])),drop=[...held.keys()].filter(c=>!next.has(c));held=next;
          return {digest:q.digest,quantumMm:q.quantumMm,uncutQuantumMm:q.uncutQuantumMm,law:q.law,nativeFront:q.nativeFront,nativeGapRows:q.nativeGapRows,stateId:q.stateId,at:q.at,rows:q.rows.length,set,drop};});
        return {schema:'resectionlab.material-band-record.v2',init:{...i,labels:b64(i.labels),
          pial:i.pial&&{positions:b64(i.pial.positions),normals:b64(i.pial.normals),triangles:b64(i.pial.triangles)}},requests};}));})()`);
      if (text) fs.writeFileSync(path.join(output, 'band-record.json'), text);
      report.bandRecord = text ? {bytes: text.length} : {missing: true};
    }
    fs.writeFileSync(path.join(output, 'replay.json'), JSON.stringify(report, null, 1));
    console.log('replay done', JSON.stringify({fps: report.page.fps, units: report.units, timeouts: report.timeouts}));
    app.exit(0);
    return new Promise(() => {});
  }
} else throw Error('mode must be record or replay');

process.argv = [process.argv[0], path.join(__dirname, 'verify-live-practice.cjs'), ...harnessArgs];
require('./verify-live-practice.cjs');
