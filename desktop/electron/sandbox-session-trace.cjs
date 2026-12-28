'use strict';
// The hidden native session is its own load. Keep evidence on disk between
// samples. Reassemble it only after the last process and footprint samples.
const fs = require('node:fs');
const path = require('node:path');
const {serialize, deserialize} = require('node:v8');

// Injected in the page. Only detach append-only histories. An unfinished
// frame, the live command objects and all decoder bases stay with their owner.
function takePage(harvest) {
  const h = window.__episodeHarness, s = window.__sandboxSession;
  const run = s.ending ?? globalThis.__resectionlabEpisode;
  const trace = {poses: s.poses.splice(0), fences: s.fences.splice(0), held: s.held.splice(0), drawn: s.drawn.splice(0),
    stale: s.stale.splice(0), reduced: s.reduced.splice(0), poseHolds: s.poseHolds.splice(0), longTasks: h.longTasks.splice(0),
    ...(s.handPoses && {handPoses: s.handPoses.splice(0), handFrames: s.handFrames.splice(0)})};
  const tasks = {work: s.work?.splice(0) ?? [], stages: h.fieldStages.splice(0),
    render: h.renderTasks.splice(0), bands: h.bandTasks.splice(0)};
  if (!run?.meter.native) return {trace, tasks};
  const {id, log, meter} = run;
  // Only the separate cut-revisit verifier looks up historical hand positions.
  h.rightPoses?.clear();
  // A credit has no hand or goal. Its count enters the report, its receipt
  // never participates in an input match. Keep live goal objects in place.
  let keep = 0;
  for (const entry of log.sent) if (entry.command !== 'episodeAck') log.sent[keep++] = entry;
  const credits = log.sent.length - keep;
  log.sent.length = keep;
  const history = meter.takeHistory();
  const records = {rates: log.rates.splice(0), fields: log.fields.splice(0), poses: log.poses.splice(0)};
  // END also snapshots any unpaged rates in case Reset releases the run
  // before our next visit. If we got here, this page owns those same rows.
  if (s.native) delete s.native[id];
  if (!harvest) return {trace, tasks, id, history, credits, records};
  s.ending = null;
  if (h.clock?.valid) meter.rendererEpochOffset = h.clock.offset;
  const checkpoint = {id, finished: run.finished, paused: run.paused,
    log: {startedAt: log.startedAt, refused: log.refused, sent: log.sent},
    state: meter.measurementState(), harvestedAt: performance.now(), label: harvest};
  return {trace, tasks, id, history, credits, records, checkpoint};
}

/** Before the record of a run is read (a Reset, leaving, the end): let the last input's answer arrive, so an input given just before
 * is not read as unanswered. Its first accepted tick must be drawn in a completed frame; at most half a second. */
async function answered() {
  const s = window.__sandboxSession, run = s?.ending ?? globalThis.__resectionlabEpisode, seq = run?.log.sent.findLast(e => e.slot && e.seq)?.seq;
  if (!run?.meter.native || !seq) return;
  const until = performance.now() + 500;
  for (let quantum = null; !run.finished && !run.paused && performance.now() < until;) {
    if (quantum === null && run.poses.newest?.inputSeq >= seq) quantum = run.poses.newest.quantum;
    const drawn = window.__episodeHarness.completedPose;
    if (quantum !== null && drawn?.episodeId === run.id && drawn.revision >= quantum) return;
    await new Promise(done => setTimeout(done, 5));
  }
}

function append(target, rows) {
  for (const [key, values] of Object.entries(rows)) {
    const list = target[key] ??= [];
    for (const value of values) list.push(value);
  }
}

// Keep the second through fourth cases from pinning all earlier frame and
// relay objects during harvest. We only write these JSON pages after the last
// active sample. The parent live session can still append its final tail.
class PagedRows {
  constructor(directory, series, chunk, start=0, end=0, count=0) {
    Object.assign(this,{directory,series,chunk,start,end,count});
    this.pending=[];
  }
  file(i) { return path.join(this.directory, 'trace-' + (this.series == null ? '' : this.series+'-') + i + '.json'); }
  flush() {
    if (!this.pending.length) return;
    fs.writeFileSync(this.file(this.end++), JSON.stringify(this.pending));
    this.pending=[];
  }
  push(row) {
    this.pending.push(row);
    this.count++;
    if (this.pending.length===this.chunk) this.flush();
  }
  concat(rows) { for (const row of rows) this.push(row); return this; }
  *[Symbol.iterator]() {
    let count=this.pending.length;
    for (let i=this.start; i<this.end; i++) {
      const page=JSON.parse(fs.readFileSync(this.file(i), 'utf8'));
      count+=page.length;
      yield* page;
    }
    if (count!==this.count) throw Error('Incomplete session trace');
    yield* this.pending;
  }
  toJSON() { this.flush(); return {tracePages:[this.start,this.end], count:this.count, series:this.series}; }
}

class SessionTrace {
  constructor(directory, js, relay) {
    this.directory = fs.mkdtempSync(path.join(directory, '.session-'));
    this.js = js;
    this.relay = relay;
    this.count = 0;
    this.checkpoints = new Map();
    this.pending = Promise.resolve();
  }

  write(label = null) {
    // In order, including a Reset that coincides with a sample. Fail the
    // session on a missing page, even if it was a background write.
    this.pending = this.pending.then(async () => {
      if (label) await this.js(`(${answered})()`);
      const page = await this.js(`(${takePage})(${JSON.stringify(label)})`);
      page.tasks.relay = this.relay.splice(0);
      if (page.checkpoint) this.checkpoints.set(page.id, this.count);
      // Not synchronously: this process also carries every pose and command of the app, and the drive can take hundreds of ms.
      await fs.promises.writeFile(path.join(this.directory, String(this.count++)), serialize(page));
    });
    return this.pending;
  }

  async read(Meter, summarize, latency) {
    await this.pending;
    const trace = {}, tasks = {}, runs = new Map(), episodes = new Map();
    let series = 0;
    const spool = name => new PagedRows(path.dirname(this.directory),series++,name==='native'?32:4096);
    const large = latency && this.count > 600; // >20 min of two-second samples
    // Read the checkpoint first so the meter has its original starting
    // hands and clock. A second checkpoint of the same id supersedes it.
    const read = index => deserialize(fs.readFileSync(path.join(this.directory, String(index))));
    for (let i = 0; i < this.count; i++) {
      const page = read(i);
      append(trace, page.trace);
      if (large) for (const name of Object.keys(page.tasks)) tasks[name] ??= spool(name);
      append(tasks, page.tasks);
      const index = this.checkpoints.get(page.id);
      if (index === undefined) continue;
      if (i > index) {
        // A final rate may arrive during the Reset confirmation.
        const tail = episodes.get(page.id).latency?.native;
        if (tail) for (const row of page.records.rates) if (row.nativeLatency) tail.push(row.nativeLatency);
        continue;
      }
      let run = runs.get(page.id);
      if (!run) {
        const {state, log} = read(index).checkpoint;
        run = {meter: Meter.fromMeasurement(state, log.sent), log: {}, credits: 0};
        runs.set(page.id, run);
      }
      run.meter.appendHistory(page.history);
      append(run.log, page.records);
      run.credits += page.credits;
      if (i === index) {
        const {id, finished, paused, log, harvestedAt, label} = page.checkpoint;
        Object.assign(run.log, log);
        const data = summarize({...run, id, finished, paused}, latency);
        if (large && data.latency) {
          for (const key of ['completed','native','fields','earlyCards'])
            if (data.latency[key]) data.latency[key] = spool(key).concat(data.latency[key]);
        }
        episodes.set(id, {...data, sent: data.sent + run.credits, harvestedAt, label});
        runs.delete(id);
      }
    }
    return {trace, tasks, episodes};
  }

  close() { fs.rmSync(this.directory, {recursive: true, force: true}); }
}

// A half-hour raw trace can exceed V8's maximum string length. Page the long
// arrays after harvest, preserving every row and the ordinary short receipt.
// Only session-trace.json references pages. They are plain JSON for offline use.
function writeSessionTrace(dir, trace) {
  let page = 0;
  const large = trace.fences?.length > 15000 || trace.poses?.length > 15000;
  const split = (key, rows) => {
    if (!Array.isArray(rows) || rows.length < (key === 'native' ? 32 : 2048)) return rows;
    const start = page, chunk = key === 'native' ? 32 : 4096;
    for (let i = 0; i < rows.length; i += chunk)
      fs.writeFileSync(path.join(dir, 'trace-' + page++ + '.json'), JSON.stringify(rows.slice(i, i + chunk)));
    return {tracePages: [start, page], count: rows.length};
  };
  fs.writeFileSync(path.join(dir, 'session-trace.json'), JSON.stringify(trace, large ? split : undefined));
}

function readSessionTrace(dir, lazy=false) {
  const file = path.join(dir, 'session-trace.json');
  if (!fs.existsSync(file)) return null;
  const json = fs.readFileSync(file, 'utf8');
  if (!json.includes('"tracePages"')) return JSON.parse(json);
  return JSON.parse(json, (key, value) => {
    if (!value?.tracePages) return value;
    const pages = new PagedRows(dir, value.series, 0, ...value.tracePages, value.count);
    if (lazy && ['completed','native','earlyCards','fields','stages','render','relay','work'].includes(key)) return pages;
    return Array.from(pages);
  });
}

module.exports = {SessionTrace, writeSessionTrace, readSessionTrace};
