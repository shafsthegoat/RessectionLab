'use strict';
const assert = require('node:assert/strict'), {spawn} = require('node:child_process'), fs = require('node:fs'), os = require('node:os'), path = require('node:path'), {test} = require('node:test');
const {readFootprints, footprintRow, footprintRounds} = require('./session-footprint.cjs'), {sessionFootprint} = require('./live-render-metrics.cjs');
const python = fs.existsSync(path.join(__dirname, '../../.venv/bin/python')) && process.platform === 'darwin';
const app = [{pid: 1, type: 'Browser'}, {pid: 2, type: 'GPU'}, {pid: 3, type: 'Tab'}, {pid: 4, type: 'Utility'}], processes = {app, sidecar: [5]};
const reads = missing => async pids => pids.map(pid => pid === missing ? null : pid * 100);

test('the kernel\'s count of living processes, and nothing for one that is gone', {skip: !python && 'no macOS environment'}, async () => {
  const gone = spawn('/usr/bin/true'); await new Promise(resolve => gone.once('close', resolve));
  const [own, missing] = await readFootprints([process.pid, gone.pid], {limitMs: 20000});
  assert.ok(own > 5 && own < 4096, String(own)); assert.equal(missing, null);
});

test('a helper that hangs, fails or talks nonsense gives missing values, in its time', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'footprint-'));
  try {
    for (const [name, body] of [['hangs', "trap '' TERM\nwhile :; do :; done"], ['fails', 'exit 1'], ['nonsense', 'echo no']]) {
      const file = path.join(dir, name), began = Date.now(); fs.writeFileSync(file, '#!/bin/sh\n' + body + '\n', {mode: 0o755});
      assert.deepEqual(await readFootprints([1, 2], {limitMs: 300, helper: [file]}), [null, null], name); assert.ok(Date.now() - began < 5000, name);
    }
    assert.deepEqual(await readFootprints([1, 2], {helper: [path.join(dir, 'absent')]}), [null, null]);
  } finally { fs.rmSync(dir, {recursive: true}); }
});

test('a missing process is null, and so is every sum it belongs to', async () => {
  assert.deepEqual(await footprintRow(processes, reads()), {main: 100, gpu: 200, renderer: 300, utility: 400, sidecar: 500, sumMiB: 1500,
    processes: {'main/1': 100, 'gpu/2': 200, 'renderer/3': 300, 'utility/4': 400, 'sidecar/5': 500}});
  const row = await footprintRow({app: [...app, {pid: 6, type: 'Tab'}], sidecar: [5]}, reads(3));
  assert.deepEqual([row.renderer, row.sumMiB, row.main, row.processes['renderer/3'], row.processes['renderer/6']], [null, null, 100, null, 600]);
});

test('rounds do not queue: one that falls due while the last is out is counted', async () => {
  let answer; const f = footprintRounds(() => new Promise(resolve => { answer = resolve; }), () => 7), first = f.sample();
  for (let i = 0; i < 5; i++) f.sample();
  assert.equal(f.skipped, 5); answer({sumMiB: 1}); await first;
  assert.deepEqual([f.rows, f.running], [[{at: 7, sumMiB: 1}], null]);
  const again = f.sample(); answer({sumMiB: 2}); await again; assert.equal(f.rows.length, 2);
});

test('the memory gate reads the rows, and does not pass over a missing sample', async () => {
  const rows = [], highWater = Object.fromEntries([1, 2, 3, 4, 5].map(pid => [pid, {peakBytes: pid * 100 * 2 ** 20}]));
  for (let i = 0; i < 4; i++) rows.push({at: i * 10000, ...await footprintRow(processes, reads())});
  const session = {footprints: rows, highWater, startEpochMs: 0, startedAt: 0};
  assert.deepEqual((({complete, peakMiB, peakBoundMiB}) => [complete, peakMiB, peakBoundMiB])(sessionFootprint(session, [])), [true, 1500, 1500]);
  rows[2] = {at: 20000, ...await footprintRow(processes, reads(5))};
  assert.deepEqual((({complete, peakBoundMiB}) => [complete, peakBoundMiB])(sessionFootprint(session, [])), [false, null]);
});
