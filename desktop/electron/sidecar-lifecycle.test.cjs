'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {Sidecar} = require('./sidecar.cjs');

test('the sidecar leaves blade balance to the profile and forwards an explicit reference choice', () => {
  class Probe extends Sidecar { start() {} }
  const initial = process.argv;
  const saved = process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE;
  const launch = (...flags) => {
    process.argv = [process.execPath, 'main.cjs', ...flags];
    return new Probe({transferDir:os.tmpdir()}).launch.env.RESECTIONLAB_NATIVE_EDGE_BALANCE;
  };
  try {
    delete process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE;
    assert.equal(launch('--sandbox'), undefined);
    assert.equal(launch('--hands','--steering-2'), undefined);
    assert.equal(launch('--hands'), undefined);
    assert.equal(launch('--hands','--profile=research'), undefined);
    assert.equal(process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE, undefined);
    process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE = '1';
    assert.equal(launch('--hands'), '1');
    assert.equal(launch('--sandbox','--profile=rehearse'), '1');
  } finally {
    process.argv = initial;
    if (saved === undefined) delete process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE;
    else process.env.RESECTIONLAB_NATIVE_EDGE_BALANCE = saved;
  }
});

test('stop waits for actual child exit even when shutdown and SIGTERM are ignored', async () => {
  const transferDir = await fs.mkdtemp(path.join(os.tmpdir(), 'sidecar-exit-test-'));
  const child = spawn(process.execPath, ['-e',
    "process.on('SIGTERM',()=>{});process.stdin.resume();setInterval(()=>{},1000);process.stdout.write('ready');"],
    {stdio:['pipe','pipe','pipe']});
  const engine = Object.assign(Object.create(Sidecar.prototype), {child,transferDir,closed:false,stopping:false});
  try {
    await once(child.stdout, 'data');
    const began = performance.now();
    const stopping = engine.stop();
    assert.equal(engine.stopping, true);
    await assert.rejects(engine.request('ping'), /not running/);
    await Promise.all([stopping,engine.stop()]);
    // Windows cannot ask a process to stop: the SIGTERM at 1.5 s already ends it, whatever it ignores.
    const [signal, waited] = process.platform === 'win32' ? ['SIGTERM', 1400] : ['SIGKILL', 2900];
    assert.equal(child.signalCode, signal);
    assert.ok(performance.now()-began >= waited);
    await assert.rejects(fs.stat(transferDir), {code:'ENOENT'});
  } finally {
    if (child.exitCode === null && child.signalCode === null) {child.kill('SIGKILL');await once(child,'exit');}
    await fs.rm(transferDir,{recursive:true,force:true});
  }
});

test('stop cleans transfer files after a child that never spawned without waiting for an impossible exit event', async () => {
  const transferDir = await fs.mkdtemp(path.join(os.tmpdir(), 'sidecar-exit-test-'));
  const engine = Object.assign(Object.create(Sidecar.prototype), {child:{pid:undefined},transferDir,closed:true});
  await engine.stop();
  await assert.rejects(fs.stat(transferDir), {code:'ENOENT'});
});

const { python, sourcePath } = require('./python.cjs');

test('the sidecar advertises route inspection and refuses retired operations without starting a run',
  { skip: !require('node:fs').existsSync(python), timeout: 30000 }, async () => {
    const transferDir = await fs.mkdtemp(path.join(os.tmpdir(), 'sidecar-capabilities-'));
    const runDir = path.join(transferDir, 'runs');
    const engine = new Sidecar({ python, sourcePath, transferDir, runDir, cwd: os.tmpdir() });
    try {
      const { operations } = await engine.request('ping');
      for (const operation of ['inspectRefinement', 'listRuns', 'loadCase', 'surgicalEpisode'])
        assert.ok(operations.includes(operation), operation);
      for (const operation of ['replayTraining', 'evaluateCandidate', 'exportCandidate'])
        assert.ok(!operations.includes(operation), operation);
      const before = await fs.readdir(runDir);
      for (const [operation, code] of [
        ['trainPatient', /RECORDED_EXPERIENCE_REQUIRED/],
        ['nativeTraining', /RECORDED_EXPERIENCE_REQUIRED/],
        ['createSyntheticCase', /SYNTHETIC_CASE_DISABLED/],
        ['importStructuralEvidence', /SYNTHETIC_MODEL_INELIGIBLE/],
      ]) {
        assert.ok(!operations.includes(operation), operation);
        await assert.rejects(engine.request(operation), code);
      }
      assert.deepEqual(await fs.readdir(runDir), before);
    } finally {
      await engine.stop();
    }
  });
