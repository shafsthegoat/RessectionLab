'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { publishBundle } = require('./publish.cjs');
const { createLogger } = require('./logging.cjs');

async function workspace(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ressectionlab-lifecycle-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const current = path.join(root, 'current'); const staged = path.join(root, 'staged');
  await fs.mkdir(current); await fs.mkdir(staged);
  await fs.writeFile(path.join(current, 'marker'), 'prior working app');
  await fs.writeFile(path.join(staged, 'marker'), 'verified replacement');
  return { root, current, staged };
}

test('failed publication restores the previous app at its stable path', async t => {
  const { current, staged } = await workspace(t);
  const injected = { ...fs, rename: async (from, to) => {
    if (from === staged) throw Object.assign(new Error('injected publication failure'), { code: 'EACCES' });
    return fs.rename(from, to);
  } };
  await assert.rejects(publishBundle(staged, current, injected), /injected publication failure/);
  assert.equal(await fs.readFile(path.join(current, 'marker'), 'utf8'), 'prior working app');
  assert.equal(await fs.readFile(path.join(staged, 'marker'), 'utf8'), 'verified replacement');
});

test('successful publication retains the prior app and installs the verified replacement', async t => {
  const { current, staged } = await workspace(t);
  const { previousDirectory } = await publishBundle(staged, current);
  assert.equal(await fs.readFile(path.join(previousDirectory, 'marker'), 'utf8'), 'prior working app');
  assert.equal(await fs.readFile(path.join(current, 'marker'), 'utf8'), 'verified replacement');
});

test('diagnostics rotate during a long-running app session', async t => {
  const { root } = await workspace(t);
  const directory = path.join(root, 'logs');
  const log = createLogger(directory, { maxBytes: 120, stderr: { write() {} } });
  log('first record'); log('second record'); log('third record'); log('fourth record');
  const active = await fs.readFile(path.join(directory, 'desktop.log'), 'utf8');
  const previous = await fs.readFile(path.join(directory, 'desktop.previous.log'), 'utf8');
  assert.ok(Buffer.byteLength(active) <= 120);
  assert.ok(Buffer.byteLength(previous) <= 120);
  assert.match(active, /fourth record/);
  assert.match(previous, /first record|second record|third record/);
});

test('Sandbox work never marks the workspace unsaved; Rehearse still does', async () => {
  const { RehearsalUnsaved } = require('./rehearsal-unsaved.cjs');
  let asked = 0;
  const unsaved = new RehearsalUnsaved(async () => { asked++; return true; });
  const commit = {changed: true, outcome: {status: 'accepted'}};
  unsaved.suspended = true;                                   // the Sandbox is on
  unsaved.changed({command: 'step'}, commit);
  unsaved.changed({command: 'resumeSavedState'}, commit);
  assert.equal(unsaved.dirty, false);
  assert.equal(await unsaved.allowNavigation(), true);
  assert.equal(asked, 0, 'no "Unsaved rehearsal" prompt');
  unsaved.suspended = false;                                  // back to Rehearse
  unsaved.changed({command: 'step'}, commit);
  assert.equal(unsaved.dirty, true);
  assert.equal(await unsaved.allowNavigation(), true);
  assert.equal(asked, 1, 'an ordinary rehearsal edit still asks');
  unsaved.installed();
  assert.equal(unsaved.dirty, false);
});

test('the automatic resume of a prepared field is not unsaved work; Rehearse steps are, and Sandbox work after an engine restart is not', async () => {
  const { RehearsalUnsaved } = require('./rehearsal-unsaved.cjs');
  let asked = 0;
  const unsaved = new RehearsalUnsaved(async () => { asked++; return false; });   // "Keep working" would cancel silently
  const resumed = {changed: true, outcome: {status: 'accepted'}, practiceEpisode: {episodeId: 'e1'}};
  unsaved.changed({command: 'resumeSavedState'}, resumed);
  assert.equal(unsaved.dirty, false, 'rule 1: resuming is not a change');
  assert.equal(await unsaved.allowNavigation(), true, 'rule 2: Sandbox opens with no dialog');
  assert.equal(asked, 0);
  unsaved.suspended = true;                                    // Sandbox on, then the engine restarts and reopens the field
  unsaved.changed({command: 'resumeSavedState', retainBaseline: true}, resumed);
  unsaved.changed({command: 'step'}, resumed);
  assert.equal(unsaved.dirty, false, 'rule 4: Sandbox work, also after a restart, never marks anything');
  unsaved.suspended = false;                                   // Leave, then Rehearse resumes by itself again
  unsaved.changed({command: 'resumeSavedState'}, resumed);
  assert.equal(await unsaved.allowNavigation(), true);
  unsaved.changed({command: 'step'}, resumed);                 // a real step of the user's own
  assert.equal(unsaved.dirty, true, 'rule 3: an accepted rehearsal step is unsaved work');
  assert.equal(await unsaved.allowNavigation(), false);
  assert.equal(asked, 1);
});

// The engine is a child process that can die. A fake engine answers `ping` with its process id and exits on `die`.
async function engineFixture(t, options = {}) {
  const { Sidecar } = require('./sidecar.cjs');
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ressectionlab-respawn-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const script = path.join(root, 'fake-engine.js');
  await fs.writeFile(script, `#!/usr/bin/env node
let buffer='';process.stdin.setEncoding('utf8');
process.stdin.on('data',chunk=>{buffer+=chunk;let i;while((i=buffer.indexOf('\\n'))>=0){const m=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);
  if(m.op==='loadCase'){process.kill(process.pid,'SIGKILL');}
  else process.stdout.write(JSON.stringify({id:m.id,event:'result',result:{pid:process.pid,operations:['ping']}})+'\\n');}});
`, { mode: 0o755 });
  const transferDir = path.join(root, 'transfers'); await fs.mkdir(transferDir);
  const sidecar = new Sidecar({ executable: script, cwd: root, transferDir, ...options });
  const events = []; sidecar.on('event', event => events.push(event.event));
  t.after(() => sidecar.stop());
  return { sidecar, events };
}

test('the engine restarts on the next request after it exits; the request in flight fails with a clear error', async t => {
  const { sidecar, events } = await engineFixture(t);
  const first = (await sidecar.request('ping')).pid;
  await assert.rejects(sidecar.request('loadCase', { path: '/x' }), /local research engine stopped \(SIGKILL\)/);
  assert.deepEqual(events.filter(event => event === 'engineStopped'), ['engineStopped']);
  assert.equal(sidecar.closed, true);
  const second = (await sidecar.request('ping')).pid;
  assert.notEqual(second, first);
  assert.equal(sidecar.closed, false);
  assert.equal((await sidecar.request('ping')).pid, second, 'one new process, not one per request');
});

test('an engine stopped on purpose says so; one that crashed does not', async t => {
  const said = [];
  for (const end of [sidecar => sidecar.stop(), sidecar => sidecar.request('loadCase', { path: '/x' }).catch(() => {})]) {
    const { sidecar } = await engineFixture(t); await sidecar.request('ping');
    sidecar.on('event', event => { if (event.event === 'engineStopped') said.push(event.requested); });
    await end(sidecar);
  }
  assert.deepEqual(said, [true, false]);
});

test('a crash loop is bounded: after the restarts allowed in the window the error says to restart the app', async t => {
  const { sidecar } = await engineFixture(t, { restartLimit: 2, restartWindowMs: 60000 });
  await sidecar.request('ping');
  for (let i = 0; i < 2; i++) {
    await assert.rejects(sidecar.request('loadCase', { path: '/x' }), /stopped \(SIGKILL\)/);
    await sidecar.request('ping');                         // restart number i + 1
  }
  await assert.rejects(sidecar.request('loadCase', { path: '/x' }), /stopped \(SIGKILL\)/);
  await assert.rejects(sidecar.request('ping'), /keeps stopping \(2 restarts within 60 seconds\); restart RessectionLab to retry/);
});

test('the restart budget renews once the window has passed, and a stopped sidecar is not restarted', async t => {
  const { sidecar } = await engineFixture(t, { restartLimit: 1, restartWindowMs: 150 });
  await sidecar.request('ping');
  await assert.rejects(sidecar.request('loadCase', { path: '/x' }), /stopped/);
  await sidecar.request('ping');
  await assert.rejects(sidecar.request('loadCase', { path: '/x' }), /stopped/);
  await assert.rejects(sidecar.request('ping'), /keeps stopping/);
  await new Promise(resolve => setTimeout(resolve, 200));
  assert.ok((await sidecar.request('ping')).pid);
  await sidecar.stop();
  await assert.rejects(sidecar.request('ping'), /not running/);
});
