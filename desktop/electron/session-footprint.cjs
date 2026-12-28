'use strict';
// The physical footprint of every process of a hidden session (the owner's gate: app plus engine): the kernel's own count, read for all of them by one short
// helper (native_session_budget.py --footprints, proc_pid_rusage). /usr/bin/footprint prints the same count and is not called: it inspects the task, and on
// December 28 every such inspection hung on the whole machine, and with it the end of a session.
const {execFile} = require('node:child_process'), path = require('node:path');
const ROOT = path.join(__dirname, '../..'), HELPER = [path.join(ROOT, '.venv/bin/python'), '-S', path.join(ROOT, 'scripts/native_session_budget.py'), '--footprints'];
const round = v => Math.round(v * 10) / 10;

/** `{mib, peakBytes}` of each pid (what it holds, and the most it ever held), null for one that is gone or cannot be read. Without an answer in time it is null for all of them. */
const readFootprints = (pids, {limitMs = 2000, helper = HELPER} = {}) => new Promise(resolve => {
  const none = () => resolve(pids.map(() => null));
  if (!pids.length) { none(); return; }
  execFile(helper[0], [...helper.slice(1), ...pids.map(String)], {encoding: 'utf8', timeout: limitMs, killSignal: 'SIGKILL'}, (error, text) => {
    if (error) { none(); return; }
    try { const said = JSON.parse(text); resolve(pids.map(pid => said[pid]?.bytes > 0 ? {mib: said[pid].bytes / 2 ** 20, peakBytes: said[pid].peakBytes} : null)); } catch { none(); }
  });
});

const KIND = {Tab: 'renderer', GPU: 'gpu', Browser: 'main'};
/** One row: each process, each kind of process, and all together. What one missing process belongs to is missing too, never a sum without it. */
async function footprintRow({app = [], sidecar = []}, read = readFootprints) {
  const list = [...app.map(p => ({pid: p.pid, kind: KIND[p.type] ?? p.type.toLowerCase()})), ...sidecar.map(pid => ({pid, kind: 'sidecar'}))];
  const counts = await read(list.map(p => p.pid)), values = counts.map(c => c?.mib ?? null), kinds = {};
  list.forEach(({kind}, i) => { kinds[kind] = values[i] === null || kinds[kind] === null ? null : (kinds[kind] ?? 0) + values[i]; });
  const sum = list.length && !values.includes(null) ? round(values.reduce((a, v) => a + v, 0)) : null;
  return {...Object.fromEntries(Object.entries(kinds).map(([kind, v]) => [kind, v === null ? null : round(v)])), sumMiB: sum,
    processes: Object.fromEntries(list.map(({pid, kind}, i) => [`${kind}/${pid}`, values[i] === null ? null : round(values[i])])),
    peakBytes: Object.fromEntries(list.map(({pid, kind}, i) => [`${kind}/${pid}`, counts[i]?.peakBytes ?? null]))};
}

/** Every process of a run, from the rows that were read: `firstAt` and `lastAt` it was there, `goneAt` the first row without it, and its lifetime peak as last
 * read (`peakAt`), because the kernel answers for no process that has ended. `note` takes a row in and gives it back without the peaks. */
function processLedger() {
  const seen = {};
  return {seen, note(at, {peakBytes = {}, ...row}) {
    for (const key of Object.keys(row.processes)) {
      const p = seen[key] ??= {firstAt: at, lastAt: at, goneAt: null, peakBytes: null, peakAt: null};
      p.firstAt = Math.min(p.firstAt, at); p.lastAt = Math.max(p.lastAt, at);
      if (p.goneAt !== null && p.goneAt <= p.lastAt) p.goneAt = null;   // it was missed, not gone: the row without it stays incomplete
      if (peakBytes[key] > 0) { p.peakBytes = Math.max(p.peakBytes ?? 0, peakBytes[key]); p.peakAt = Math.max(p.peakAt ?? 0, at); }
    }
    for (const [key, p] of Object.entries(seen)) if (!(key in row.processes) && at > p.lastAt) p.goneAt = Math.min(p.goneAt ?? Infinity, at);
    return row;
  }};
}

/** Rounds that never queue: one that falls due while the last is still out is left out and counted. */
function footprintRounds(measure, now = Date.now) {
  const out = {rows: [], skipped: 0, running: null};
  out.sample = () => {
    if (out.running) { out.skipped++; return out.running; }
    const at = now();
    return out.running = measure(at).then(row => { out.rows.push({at, ...row}); }, () => { out.rows.push({at, sumMiB: null, processes: {}}); }).finally(() => { out.running = null; });
  };
  return out;
}

module.exports = {readFootprints, footprintRow, footprintRounds, processLedger};
