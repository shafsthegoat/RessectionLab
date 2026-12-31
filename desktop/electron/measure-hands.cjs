'use strict';
// Development launcher and offline report. Same BrowserWindow, engine and sockets as ordinary Hands.
// The renderer reports only frame metadata. No pixels, page controls or new IPC privileges.
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {footprintRow, footprintRounds} = require('./session-footprint.cjs');

function installMeter() {
  const pending = new Map(), rows = [];
  document.addEventListener('anatomy-frame', ({detail:d}) => {
    const id = /^episode:([^:]+):/.exec(d.engineFrame?.poseStateId ?? '')?.[1];
    if (id) pending.set(d.serial, [id, d.engineFrame.poseRevision, d.bothHandsEpochMs]);
    if (pending.size > 512) pending.delete(pending.keys().next().value);
  });
  document.addEventListener('anatomy-gpu', ({detail:d}) => {
    const frame = pending.get(d.serial);
    pending.delete(d.serial);
    if (frame && d.completed !== false) rows.push([...frame, performance.timeOrigin + d.completionAt]);
  });
  window.__handsCompletedFrames = () => rows.splice(0);
}

function monitor(app, directory, sidecarPids) {
  const trace = path.join(directory, 'display.jsonl');
  const append = row => fs.appendFileSync(trace, JSON.stringify(row)+'\n');
  const memory = footprintRounds(async at => {
    const sidecar = sidecarPids();
    const sample = sidecar.length ? await footprintRow({app:app.getAppMetrics(),sidecar}) : {};
    append({at, sumMiB:sample.sumMiB ?? null});
    return {sumMiB:sample.sumMiB};
  });
  let busy = false;
  async function drain(contents) {
    if (busy || contents.isDestroyed()) return;
    busy = true;
    try {
      const frames = await contents.executeJavaScript('window.__handsCompletedFrames?.()');
      if (frames?.length) append({frames});
    } finally { busy = false; }
  }
  app.once('browser-window-created', (_,win) => {
    const wc = win.webContents;
    wc.once('dom-ready', async () => {
      await wc.executeJavaScript('('+installMeter+')()');
      const timer = setInterval(() => {
        void drain(wc).catch(e => console.error('Frame measurement stopped', e));
        void memory.sample();
      }, 1000);
      wc.once('destroyed', () => clearInterval(timer));
    });
  });
  return drain;
}

function summarize(meta, tickLog, samples, baseline, revision) {
  const frames = [], memory = [];
  for (const row of samples) {
    if (row.frames) {
      for (const [id, tick, epoch, at] of row.frames) {
        if (id === meta.episodeId && Number.isFinite(at)) frames.push({tick, epoch, at});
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
  const viewS = frames.length > 1 ? (frames.at(-1).at - frames[0].at)/1000 : 0;
  const epochs = [...new Set(frames.map(r=>r.epoch).filter(Number.isFinite))];
  const continuous = !meta.stats.pausedWallSeconds && !meta.stats.resets &&
    !meta.log.some(([, , c])=>['pause','reset'].includes(c.command));
  // Include tracking gaps. Never count repeated renders of a single observation as new hands.
  return {schema:'resectionlab.hands-run.v1',episodeId:meta.episodeId,
    caseId:createHash('sha256').update(meta.sceneDigest).update(baseline).digest('hex'),
    steeringRevision:revision, sampledCommands:versions.size>0, continuous,
    durationS:continuous ? Math.min(viewS,meta.stats.wallSeconds) : null,
    tickP95Ms, tickCount:meta.stats.ticks, engineHz:viewS>0?(frames.length-1)/viewS:null,
    overlayHz:viewS>0 && epochs.length ? epochs.length/viewS : null,
    completedFrames:frames.length, bothHandsFrames:epochs.length, displaySeconds:viewS,
    firstFenceMs:frames[0]?.at??null,lastFenceMs:frames.at(-1)?.at??null,
    peakMiB:memory.length?Math.max(...memory):null, inputToDrawP95Ms:null};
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
      samples,fs.readFileSync(path.join(dir,'baseline.bin')),revision);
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
}

module.exports = {installMeter,monitor,configure,summarize,reports};
if (require.main === module || process.versions.electron && process.argv[1] && path.resolve(process.argv[1])===__filename) {
  if (process.argv[2] === '--report') reports(process.argv[3]);
  else {
    const {app} = require('electron');
    const index = process.argv.indexOf('--measure-dir');
    if (index < 0 || !path.isAbsolute(process.argv[index+1]) || !process.argv.includes('--hands') ||
        !process.argv.includes('--case')) throw Error('Expected --hands --case START --measure-dir NEW_ABSOLUTE_DIR');
    const directory = process.argv[index+1];
    configure(directory,process.argv.includes('--steering-2')?2:1);
    monitor(app,directory,()=>main.sidecarPids());
    const main = require('./main.cjs');
  }
}
