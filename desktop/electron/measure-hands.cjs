'use strict';
// Development launcher and offline report. Same BrowserWindow, engine and sockets as ordinary Hands.
// The renderer reports only frame metadata. No pixels, page controls or new IPC privileges.
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {footprintRow, footprintRounds} = require('./session-footprint.cjs');
const {install, installSessionRecorder, summarizeEpisode} = require('./live-session-page.cjs');
const {SessionTrace, writeSessionTrace} = require('./sandbox-session-trace.cjs');
const {sessionInputRows} = require('./live-session-accounting.cjs');
const {alignRendererClock} = require('./practice-performance-evidence.cjs');
const {loadavg} = require('node:os');
const {execFileSync} = require('node:child_process');

function environment() {
  const row={loadAverage:loadavg(),swap:null};
  try {
    const text=execFileSync('/usr/sbin/sysctl',['-n','vm.swapusage'],{encoding:'utf8',timeout:2000});
    const match=/used = ([\d.]+)M/.exec(text);
    if(match)row.swap={usedMiB:Number(match[1])};
  } catch { /* No qualifying machine measurement without a swap reading. */ }
  return row;
}

function installMeter() {
  const pending = new Map(), rows = [], observations = [];
  window.addEventListener('sandbox-hands', ({detail:d}) => {
    if (Number.isFinite(d?.epochMs) && !d.error) observations.push(d.epochMs);
  });
  document.addEventListener('anatomy-frame', ({detail:d}) => {
    const id = /^episode:([^:]+):/.exec(d.engineFrame?.poseStateId ?? '')?.[1];
    if (id) {
      const slots = Object.entries(d.engineFrame.slots ?? {}).filter(([,s])=>s.visible)
        .map(([slot,s])=>[slot,s.instrument,s.position,s.quaternion,s.jawOpeningMm]);
      pending.set(d.serial, [id, d.engineFrame.poseRevision, d.bothHandsEpochMs, slots.length ? JSON.stringify(slots) : null]);
    }
    if (pending.size > 512) pending.delete(pending.keys().next().value);
  });
  // The words on the pen cards as the operator sees them beside this completed frame.
  const shown = () => {
    const states = {};
    for (const card of document.querySelectorAll('.hands-marker[data-hand-state]'))
      states[card.dataset.handSlot] = card.dataset.handState;
    return Object.keys(states).length ? states : null;
  };
  document.addEventListener('anatomy-gpu', ({detail:d}) => {
    const frame = pending.get(d.serial);
    pending.delete(d.serial);
    if (frame && d.completed !== false)
      rows.push([frame[0],frame[1],frame[2],performance.timeOrigin + d.completionAt,frame[3],shown()]);
  });
  window.__handsCompletedFrames = () => rows.splice(0);
  window.__handsObservations = () => observations.splice(0);
}

function monitor(app, directory, sidecarPids) {
  const trace = path.join(directory, 'display.jsonl');
  // The chosen recording drive can take longer than a sample lifetime.
  // Never synchronously append from the process relaying the pen.
  let writes=Promise.resolve();
  const append = row => {
    const data=JSON.stringify(row)+'\n';
    writes=writes.then(()=>fs.promises.appendFile(trace,data));
    writes.catch(()=>{}); // Propagate errors at final drain.
  };
  const memory = footprintRounds(async at => {
    const sidecar = sidecarPids();
    const sample = sidecar.length ? await footprintRow({app:app.getAppMetrics(),sidecar}) : {};
    append({at, sumMiB:sample.sumMiB ?? null});
    return {sumMiB:sample.sumMiB};
  });
  let pages, clock, timer, pending = Promise.resolve(), finished = false;
  const environmentStart=environment();
  // Reuse the Sandbox harness's paged history. Never summarize the entire
  // recording on the renderer thread while the operator is moving a tool.
  async function drain(contents, final = true) {
    if (finished || !pages || contents.isDestroyed()) return;
    if (final) { finished = true; clearInterval(timer); }
    pending = pending.then(async () => {
      const {frames,observations,ended} = await contents.executeJavaScript(
        '({frames:__handsCompletedFrames(),observations:__handsObservations(),ended:!!__sandboxSession.ending})');
      if (frames.length || observations.length) append({frames,observations});
      await pages.write(final || ended ? 'Hands' : null);
      if (!final) return;
      const {EpisodeResponseMeter} = await import('../src/surgical-episode.ts');
      const {episodes,trace:history,tasks} = await pages.read(EpisodeResponseMeter,summarizeEpisode,true);
      const {loops,ends} = await contents.executeJavaScript('({loops:__sandboxSession.loops,ends:__episodeHarness.ends})');
      const runs = [...episodes.values()];
      const inputs = sessionInputRows(runs);
      const latency = {...tasks,clock,episodes:runs.map(e=>({episodeId:e.episodeId,...e.latency,
        tail:ends.find(end=>end.episodeId===e.episodeId)?.summary?.nativeLatency}))};
      writeSessionTrace(directory,{...history,loops,inputs,latency});
      if (process.argv.includes('--h1')) {
        const {origin,actions,phases}=JSON.parse(fs.readFileSync(path.join(directory,'hand-stream.json'),'utf8'));
        const at=name=>actions.find(a=>a.name===name&&a.success)?.at;
        const end=at('finish'),pause=at('pause'),resume=at('resume');
        const environmentEnd=environment();
        const sandboxSession={startedAt:origin,end:{at:end,wallS:(end-origin)/1000},ends,
          excluded:pause&&resume?[[pause,resume]]:[],nativeRecording:true,record:false,
          phases:phases.map((p,i)=>({phase:p.name,start:p.at,end:phases[i+1]?.at??end})),
          trace:{fences:history.fences.length,inputs:inputs.length},gates:[],
          completed:actions.every(a=>a.success),environmentStart,environmentEnd,
          indicative:[environmentStart,environmentEnd].some(e=>e.loadAverage[0]>4||!e.swap||e.swap.usedMiB>2048)};
        fs.writeFileSync(path.join(directory,'live.json'),JSON.stringify({sandboxSession,windowShown:false}));
      }
      for (const e of runs) append({episodeId:e.episodeId,responseMs:e.meter.responseMs,measured:e.meter.measured});
      await memory.running;
      await writes;
      pages.close();
    });
    return pending;
  }
  app.once('browser-window-created', (_,win) => {
    const wc = win.webContents;
    wc.once('dom-ready', async () => {
      const js = script=>wc.executeJavaScript(script);
      await js(install);
      await js('('+installSessionRecorder+')(true,'+summarizeEpisode+')');
      await js('('+installMeter+')()');
      await js(`document.addEventListener('surgical-episode-end',()=>{
        window.__sandboxSession.ending=globalThis.__resectionlabEpisode;
      })`);
      if (process.argv.includes('--h1')) await js('window.__sandboxSession.recordHands()');
      clock = await alignRendererClock(js);
      await js('window.__episodeHarness.clock='+JSON.stringify(clock));
      pages = new SessionTrace(directory,js,[]);
      timer = setInterval(() => {
        void drain(wc,false).catch(e => console.error('Frame measurement stopped', e));
        void memory.sample();
      }, 1000);
      wc.once('destroyed', () => clearInterval(timer));
    });
  });
  return drain;
}

function summarize(meta, tickLog, samples, baseline, revision, families) {
  const frames = [], memory = [], observations = [];
  let response;
  for (const row of samples) {
    if (row.episodeId === meta.episodeId && row.responseMs) response = row;
    if (row.observations) observations.push(...row.observations);
    if (row.frames) {
      for (const [id, tick, epoch, at, pose] of row.frames) {
        if (id === meta.episodeId && Number.isFinite(at)) frames.push({tick, epoch, at, pose});
      }
    } else if (Number.isFinite(row.sumMiB)) memory.push(row.sumMiB);
  }
  const ticks = tickLog.tickMs;
  if (meta.episodeId !== tickLog.episodeId || tickLog.ticks !== meta.stats.ticks ||
      ticks && (ticks.length !== tickLog.ticks || !ticks.every(t=>Number.isFinite(t) && t>=0)))
    throw Error('Tick trace does not match native recording');
  const versions = new Set(meta.log.flatMap(([, , c]) => {
    const p = c.goal?.parameters;
    return p?.poseSampleRevision === 2 ? [p.steeringRevision ?? 1] : [];
  }));
  if (versions.size && (versions.size > 1 || !versions.has(revision))) throw Error('Unexpected steering revision in take');
  const sorted = ticks?.slice().sort((a,b)=>a-b);
  const f = sorted?.length ? .95*(sorted.length-1) : null;
  const tickP95Ms = f === null ? null : sorted[Math.floor(f)]*(1-f%1) + sorted[Math.ceil(f)]*(f%1);
  frames.sort((a,b)=>a.at-b.at);
  const viewS = frames.length > 1 ? (frames.at(-1).at - frames[0].at)/1000 : 0;
  const timed = families?.ticks;
  if (families && (families.episodeId !== meta.episodeId || timed.length !== meta.stats.ticks ||
      !timed.every((t,i)=>t.revision===i+1 && Number.isFinite(t.activeWall) &&
        (!i || t.activeWall>timed[i-1].activeWall) && (!ticks || ticks[i]===t.tickMs))))
    throw Error('Family trace does not match native recording');
  const activeS = timed?.length>1 ? timed.at(-1).activeWall-timed[0].activeWall : null;
  const changes = frames.filter((r,i)=>r.pose && r.pose!==frames[i-1]?.pose).length;
  const seen = new Set(observations.filter(t=>t>=frames[0]?.at && t<=frames.at(-1)?.at));
  const epochs = [...new Set(frames.map(r=>r.epoch).filter(Number.isFinite))];
  const continuous = !meta.stats.pausedWallSeconds && !meta.stats.resets &&
    !meta.log.some(([, , c])=>['pause','reset'].includes(c.command));
  // Include tracking gaps. Never count repeated renders of a single observation as new hands.
  return {schema:'resectionlab.hands-run.v2',episodeId:meta.episodeId,
    caseId:createHash('sha256').update(meta.sceneDigest).update(baseline).digest('hex'),
    steeringRevision:revision, sampledCommands:versions.size>0, continuous,
    durationS:continuous ? Math.min(viewS,meta.stats.wallSeconds) : null,
    tickP95Ms, tickCount:meta.stats.ticks, physicsHz:activeS ? (timed.length-1)/activeS : null,
    completedFps:viewS>0?(frames.length-1)/viewS:null,
    drawnPoseHz:viewS>0 && frames[0].pose!==undefined ? changes/viewS : null,
    trackerHz:viewS>0 && seen.size ? seen.size/viewS : null,
    distinctPoses:changes,trackerObservations:seen.size,
    overlayHz:viewS>0 && epochs.length ? epochs.length/viewS : null,
    completedFrames:frames.length, bothHandsFrames:epochs.length, displaySeconds:viewS,
    firstFenceMs:frames[0]?.at??null,lastFenceMs:frames.at(-1)?.at??null,
    peakMiB:memory.length?Math.max(...memory):null, inputToDrawP95Ms:response?.responseMs.p95??null,
    inputToDrawSamples:response?.measured??0};
}

function reports(directory) {
  const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
  const revision = read(path.join(directory,'meter.json')).steeringRevision;
  const samples = fs.readFileSync(path.join(directory,'display.jsonl'),'utf8').split('\n').filter(Boolean).map(JSON.parse);
  const native = path.join(directory,'native');
  let count = 0;
  for (const item of fs.readdirSync(native,{withFileTypes:true})) {
    if (!item.isDirectory()) continue;
    const dir = path.join(native,item.name);
    if (!fs.existsSync(path.join(dir,'recording.json'))) continue;
    const report = summarize(read(path.join(dir,'recording.json')),read(path.join(dir,'hands-ticks.json')),
      samples,fs.readFileSync(path.join(dir,'baseline.bin')),revision,
      fs.existsSync(path.join(dir,'hands-families.json')) ? read(path.join(dir,'hands-families.json')) : null);
    const output = path.join(dir,'run.json');
    fs.writeFileSync(output,JSON.stringify(report,null,2)+'\n');
    console.log(output);
    count++;
  }
  if (!count) throw Error('No completed native recording');
}

function configure(directory, revision) {
  fs.mkdirSync(directory,{mode:0o700});
  fs.writeFileSync(path.join(directory,'meter.json'),JSON.stringify({steeringRevision:revision}));
  process.env.RESECTIONLAB_NATIVE_RECORD_DIR = path.join(directory,'native');
  process.env.RESECTIONLAB_HANDS_TIMING = '1';
  process.env.RESSECTIONLAB_EPISODE_LATENCY = '1';
}

module.exports = {installMeter,monitor,configure,summarize,reports,environment};
if (require.main === module || process.versions.electron && process.argv[1] && path.resolve(process.argv[1])===__filename) {
  if (process.argv[2] === '--report') reports(process.argv[3]);
  else {
    const {app} = require('electron');
    const index = process.argv.indexOf('--measure-dir');
    if (index < 0 || !path.isAbsolute(process.argv[index+1]) || !process.argv.includes('--hands') ||
        !process.argv.includes('--case')) throw Error('Expected --hands --case START --measure-dir NEW_ABSOLUTE_DIR');
    const directory = process.argv[index+1];
    configure(directory,require('./sandbox-hand-sources.cjs').handsSteering());
    const drain = monitor(app,directory,()=>main.sidecarPids());
    const main = require('./main.cjs');
    main.finishHandsMeter = drain;
  }
}
