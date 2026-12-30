'use strict';
const assert = require('node:assert/strict'), test = require('node:test'), fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const {spawnSync} = require('node:child_process');
const has = name => spawnSync(name, ['-version']).status === 0, electron = path.join(__dirname, '../node_modules/.bin/electron');

/** Runs in Electron: a page that draws its frame's number in black and white squares, filmed while hidden. */
function filmChecks() {
  const {app, BrowserWindow, session} = require('electron'), {startCompositorFilm, paceCapture} = require('./compositor-film.cjs'), dir = process.env.FILM_DIR, wait = ms => new Promise(r => setTimeout(r, ms));
  app.setPath('userData', path.join(dir, 'profile'));
  if (process.platform === 'darwin') app.setActivationPolicy('accessory');
  app.whenReady().then(async () => {
    session.defaultSession.setPermissionRequestHandler((_c, _p, done) => done(false)); session.defaultSession.setPermissionCheckHandler(() => false);   // as in the app
    const win = new BrowserWindow({show: false, width: 640, height: 400, useContentSize: true, webPreferences: {backgroundThrottling: false}});
    fs.writeFileSync(path.join(dir, 'page.html'), `<body style="margin:0;background:#334"><canvas id="c" width="640" height="400"></canvas><script>const g = c.getContext('2d'); let n = 0, still = false; window.log = [];
      const draw = () => { if (!still) { n++; g.fillStyle = '#334'; g.fillRect(0, 0, 640, 400); g.fillStyle = '#fff'; for (let b = 0; b < 12; b++) if (n >> b & 1) g.fillRect(40 + b * 40, 40, 32, 32); log.push([n, performance.now()]); document.dispatchEvent(new CustomEvent('anatomy-frame')); } requestAnimationFrame(draw); }; draw();</script>`);
    await win.loadFile(path.join(dir, 'page.html'));
    const [width, height] = [2, 2].map((k, i) => k * [320, 200][i]);
    // Not yet steady: a frame now and then, as while a scene is prepared.
    await win.webContents.executeJavaScript('still = true; for (const t of [300, 700, 1300]) setTimeout(() => { still = false; setTimeout(() => { still = true; }, 40); }, t); setTimeout(() => { still = false; }, 1800); 0');
    const film = await startCompositorFilm(win.webContents, path.join(dir, 'film.mp4'), width, height);
    const asks = await win.webContents.executeJavaScript(`Promise.all([navigator.mediaDevices.getUserMedia({audio: true}).then(() => 'granted', e => e.name), Notification.requestPermission()])`, true);
    await wait(1200); await win.webContents.executeJavaScript('still = true'); await wait(700); await win.webContents.executeJavaScript('still = false'); await wait(1200);
    await film.finish();
    // A field that is repainted steadily for longer than Chromium needs to take it for a video, and then words beside it that change with it, as on a hand's card.
    await win.webContents.executeJavaScript(`c.width = 560; c.style.cssText = 'display:block;width:560px'; document.body.insertAdjacentHTML('beforeend', '<b id="t" style="position:absolute;left:580px;top:300px;color:#fff">0</b>'); window.busy = false;
      (function words() { if (busy) t.textContent = n; requestAnimationFrame(words); })(); 0`);
    const beside = await startCompositorFilm(win.webContents, path.join(dir, 'beside.mp4'), width, height), changed = [];
    for (let i = 0; i < 3; i++) { await wait(1800); changed.push(performance.timeOrigin + performance.now()); await win.webContents.executeJavaScript('busy = true'); await wait(700); await win.webContents.executeJavaScript('busy = false'); }
    if (process.env.RESECTIONLAB_RECOVERABLE_FILM === '1') {
      fs.copyFileSync(path.join(dir, 'beside.mp4'), path.join(dir, 'interrupted.mp4'));
    }
    await beside.finish();
    // The bridge's picture of the window with the pacing pixels in each of their states, over dark, middle and bright, and without them. The last is a control: a pixel that does show.
    const same = [], shot = async () => { await win.webContents.executeJavaScript('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))'); return (await win.webContents.capturePage(undefined, {stayHidden: true, stayAwake: true})).toPNG(); };
    await win.webContents.executeJavaScript('still = true; t.remove(); 0');
    for (const ground of ['#000', '#0a0d0c', 'linear-gradient(90deg, #010203, #7f8081 50%, #fefdfc)', 'repeating-linear-gradient(90deg, #808080 0 1px, #7f7f7f 1px 2px, #ffffff 2px 3px, #010101 3px 4px)', '#fff']) {
      await win.webContents.executeJavaScript(`document.body.style.background = ${JSON.stringify(ground)}; 0`);
      const without = await shot(), at = await win.webContents.executeJavaScript(`(${paceCapture})('paced')`), row = {ground, at, equal: 0, states: 0};
      for (let i = 0; i < 9; i++) { row.states++; if (without.equals(await shot())) row.equal++; await win.webContents.executeJavaScript(`document.dispatchEvent(new Event('paced')); 0`); }
      await win.webContents.executeJavaScript(`document.querySelector('[data-film]').style.cssText += ';opacity:1;background:#f0f'; 0`); row.control = !without.equals(await shot());
      await win.webContents.executeJavaScript('window.__endFilmPacing(); 0'); row.after = without.equals(await shot()); same.push(row);
    }
    fs.writeFileSync(path.join(dir, 'film.json'), JSON.stringify({...film, beside: {frames: beside.frames, failures: beside.failures, missed: beside.missed, changed, pacing: beside.pacing}, same, marks: await win.webContents.executeJavaScript(`document.querySelectorAll('[data-film]').length`), asks, log: await win.webContents.executeJavaScript('log'), shown: win.isVisible(), windows: BrowserWindow.getAllWindows().length}));
    app.exit(0);
  }).catch(error => { console.error(error); app.exit(1); });
}

if (process.versions.electron) filmChecks();
else test('nothing of the app asks for a capture: while the film opens, its one grant could answer such a request', () => {
  // Every script and page the app is made of. The recorder's own page is the one place that asks.
  const root = path.join(__dirname, '..'), files = ['src', 'electron'].flatMap(dir => fs.readdirSync(path.join(root, dir), {recursive: true}).map(name => path.join(dir, String(name))))
    .concat('index.html').filter(name => /\.(?:[cm]?[jt]sx?|html)$/.test(name) && !/\.test\.[cm]?[jt]sx?$/.test(name));
  const asks = files.filter(name => /getUserMedia|getDisplayMedia|mediaDevices|desktopCapturer|webkitGetUserMedia/.test(fs.readFileSync(path.join(root, name), 'utf8')));
  assert.ok(files.length > 100, `${files.length} files read`);
  assert.deepEqual(asks, [path.join('electron', 'compositor-film.html')]);
});
if (!process.versions.electron) test('a hidden window is filmed whole: every frame it presented, once, with the time it was presented', {skip: !(has('ffmpeg') && has('ffprobe') && fs.existsSync(electron)) && 'ffmpeg or Electron is not installed', timeout: 90000}, () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'film-'));
  try {
    const run = spawnSync(electron, [__filename], {encoding: 'utf8', env: {...process.env, FILM_DIR: dir}, timeout: 80000});
    assert.equal(run.status, 0, run.stderr);
    const film = JSON.parse(fs.readFileSync(path.join(dir, 'film.json'), 'utf8')), file = path.join(dir, 'film.mp4');
    assert.deepEqual([film.failures, film.missed, film.repeated, film.shown, film.windows], [0, 0, 0, false, 1], film.error);
    assert.deepEqual(film.asks, ['NotAllowedError', 'denied'], 'the app refuses every permission again while it is filmed');
    assert.equal(film.messages, film.frames.length);
    assert.ok(film.before.steady && film.before.longestMs > 200 && film.before.waitedMs > 500, 'the film waited for steady frames: ' + JSON.stringify(film.before));
    assert.ok(film.frames.slice(1, 40).every((t, i) => t - film.frames[i] <= 60), 'and begins with them');
    const pts = JSON.parse(spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'frame=pts_time', '-of', 'json', file], {encoding: 'utf8'}).stdout).frames.map(f => Math.round(f.pts_time * 1000));
    assert.equal(pts.length, film.frames.length);
    if (process.env.RESECTIONLAB_RECOVERABLE_FILM === '1') {
      const partial = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'frame=pts_time', '-of', 'json', path.join(dir, 'interrupted.mp4')], {encoding: 'utf8'});
      assert.equal(partial.status, 0, partial.stderr);
      const frames = JSON.parse(partial.stdout).frames;
      assert.ok(frames.length > 1 && frames.length < film.beside.frames.length);
      assert.ok(frames.every((f, i) => Math.abs(f.pts_time * 1000 - (film.beside.frames[i] - film.beside.frames[0])) <= 1));
    }
    assert.ok(film.frames.every((t, i) => Math.abs(t - film.frames[0] - pts[i]) <= 1), 'film time is the time of the compositor');
    const {stdout} = spawnSync('ffmpeg', ['-v', 'error', '-i', file, '-vf', 'crop=480:32:40:40,scale=12:1:flags=area,format=gray', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], {maxBuffer: 1 << 26});
    const numbers = pts.map((_, i) => [...stdout.subarray(i * 12, i * 12 + 12)].reduce((sum, v, b) => sum + (v > 120 ? 2 ** b : 0), 0)), drawn = new Map(film.log);
    const steps = numbers.slice(1).map((n, i) => n - numbers[i]);
    assert.ok(steps.filter(s => s !== 1).length <= 1, `each frame follows the one before it: ${steps}`);
    const lag = numbers.map((n, i) => film.frames[i] + film.pageOffsetMs - drawn.get(n)).slice(2).sort((a, b) => a - b), middle = lag[lag.length >> 1];
    assert.ok(middle > -1 && middle < 40, `presented ${middle} ms after it was drawn, by the page's own clock`);
    assert.ok(lag[Math.floor(.05 * lag.length)] > middle - 17 && lag[Math.floor(.95 * lag.length)] < middle + 17, `one clock: ${lag[0]} to ${lag.at(-1)}`);
    assert.ok(Math.max(...film.frames.slice(1).map((t, i) => t - film.frames[i])) > 600, 'a still window gives no frames, and the film keeps its time');
    const gaps = film.beside.frames.slice(1).map((t, i) => Math.round(t - film.beside.frames[i]));
    assert.deepEqual([film.beside.failures, film.beside.missed], [0, 0]);
    assert.ok(Math.max(...gaps) < 120, `what changes beside the field is on the film at once: gaps over 60 ms ${gaps.filter(ms => ms > 60)}, words changed at ${film.beside.changed.map(t => Math.round(t - film.beside.frames[0]))}`);
    for (const row of film.same) assert.deepEqual([row.equal, row.control, row.after], [row.states, true, true], 'the pacing pixels change no byte of a picture of the window: ' + JSON.stringify(row));
    assert.deepEqual(film.beside.pacing.pixels, [639, 638, 637, 636].map(x => [x, 0]), 'they lie outside all that the field repaints');
    assert.match(spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format_tags=comment', '-of', 'csv=p=0', path.join(dir, 'beside.mp4')], {encoding: 'utf8'}).stdout, /capture pacing pixels on/, 'and the film says so');
    assert.equal(film.marks, 0, 'nothing of the film stays in the window');
  } finally { fs.rmSync(dir, {recursive: true, force: true}); }
});

// Not in Electron, which runs this file to film: they put another ffmpeg in the way.
if (!process.versions.electron) for (const [ended, trap] of [['SIGTERM', ''], ['SIGKILL', "trap '' TERM; "]]) test(`an ffmpeg that does not close the file is ended by ${ended} at the limit, and the partial film says so`, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'film-held-')), held = process.env.PATH, pidFile = path.join(dir, 'pid');
  // It writes 5 bytes to its last argument, the film, and then stays.
  fs.writeFileSync(path.join(dir, 'ffmpeg'), `#!/bin/sh\n${trap}for file; do :; done\nprintf 12345 > "$file"\necho $$ > '${pidFile}'\nexec sleep 60\n`, {mode: 0o755});
  try {
    process.env.PATH = dir + path.delimiter + held;
    const film = require('./compositor-film.cjs').filmFile(path.join(dir, 'film.mp4'), 64, 48, 0, null, 1000);
    film.add({data: Buffer.from([1, 2, 3]), key: true, at: 1000, got: 1001, config: Buffer.from([1])});
    const asked = performance.now();
    await film.close(1040);
    const took = performance.now() - asked, pid = Number(fs.readFileSync(pidFile, 'utf8')), {bytesGiven, ...said} = film.unfinished;
    assert.ok(took >= 990 && took < 6000, `answered after ${took} ms`);
    assert.deepEqual(said, {reason: 'ffmpeg had not closed the file after 1 s', frames: 1, file: 'film.partial.mp4', bytesOnDisk: 5, ffmpeg: {pid, ended}});
    assert.ok(bytesGiven > 0); assert.equal(film.failures, 1); assert.equal(film.stopRequestedAtMs, 1040);
    assert.throws(() => process.kill(pid, 0), {code: 'ESRCH'}, 'nothing goes on writing');
    assert.deepEqual(fs.readdirSync(dir).filter(name => name.endsWith('.mp4') && !name.startsWith('._')), ['film.partial.mp4']);
  } finally {
    process.env.PATH = held;
    if (fs.existsSync(pidFile)) try { process.kill(Number(fs.readFileSync(pidFile, 'utf8')), 'SIGKILL'); } catch {}
    fs.rmSync(dir, {recursive: true, force: true});
  }
});
