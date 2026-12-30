'use strict';
// The film of a hidden session: the whole window as its compositor presented it, each frame with the compositor's own time.
// A second hidden window (compositor-film.html) takes the frames as video and hands them to the hardware encoder; nothing is compressed to a
// picture on the way, and only the encoded film passes through the main process, which carries the app's own traffic.
const {spawn} = require('node:child_process'), fs = require('node:fs'), path = require('node:path');
const wall = () => performance.timeOrigin + performance.now();
/** What `promise` gives, or an error that names `what` once `ms` have passed. The end of a film never holds the end of its session. */
const within = (promise, ms, what) => {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(reject, ms, Error(`${what} after ${Math.round(ms / 100) / 10} s`)); })]).finally(() => clearTimeout(timer));
};
/** End a film that will not be whole. Its ffmpeg is stopped (TERM, KILL 2 s later), because the drive belongs to the next job once the session is over. What is on
 * the drive stays under a name that says partial. Answers what `recording.unfinished` keeps; `ended` is null when ffmpeg outlived even KILL. */
async function endPartialFilm(ffmpeg, written, filename, reason, given = {}) {
  let ended = ffmpeg.exitCode !== null ? 'by itself' : null;
  for (const [signal, ms] of [['SIGTERM', 2000], ['SIGKILL', 1000]]) {
    if (ended) break;
    ffmpeg.kill(signal);
    if (await within(written.then(() => true), ms, signal).catch(() => false)) ended = signal;
  }
  const {dir, name, ext} = path.parse(filename), partial = path.join(dir, `${name}.partial${ext}`);
  const kept = await within(fs.promises.rename(filename, partial).then(() => fs.promises.stat(partial)), 2000, 'The drive had not answered').catch(error => ({error: String(error.message ?? error)}));
  return {reason, ...given, file: kept.error ? null : path.basename(partial), bytesOnDisk: kept.size ?? null, ...(kept.error && {fileError: kept.error}), ffmpeg: {pid: ffmpeg.pid ?? null, ended}};
}

// Matroska with the frames' own timestamps. A raw stream would be given times when ffmpeg receives bytes, so a stalled pipe would change film time.
function filmMux(width, height) {
  const uint = number => {
    const bytes = [];
    do { bytes.unshift(number % 256); number = Math.floor(number / 256); } while (number);
    return Buffer.from(bytes);
  };
  const vint = number => {
    let bytes = 1;
    while (number >= 2 ** (7 * bytes) - 1) bytes++;
    return uint(number + 2 ** (7 * bytes));
  };
  const element = (id, payload) => Buffer.concat([Buffer.from(id, 'hex'), vint(payload.length), payload]);
  const n = (id, value) => element(id, uint(value));
  const group = (id, ...children) => element(id, Buffer.concat(children));
  return {
    header: avcC => Buffer.concat([
      group('1a45dfa3', n('4286', 1), n('42f7', 1), n('42f2', 4), n('42f3', 8),
        element('4282', Buffer.from('matroska')), n('4287', 4), n('4285', 2)),
      Buffer.from('1853806701ffffffffffffff', 'hex'), // Segment of unknown size.
      group('1549a966', n('2ad7b1', 1000000), element('4d80', Buffer.from('RessectionLab')),
        element('5741', Buffer.from('RessectionLab'))),
      group('1654ae6b', group('ae', n('d7', 1), n('73c5', 1), n('83', 1),
        element('86', Buffer.from('V_MPEG4/ISO/AVC')), element('63a2', avcC), group('e0', n('b0', width), n('ba', height)))),
    ]),
    // Track 1 at the cluster timestamp; a frame that needs the one before it says so (ReferenceBlock).
    packet: ({data, key, pts}, duration) => group('1f43b675', n('e7', pts), group('a0', element('a1', Buffer.concat([Buffer.from([0x81, 0, 0, 0]), data])), n('9b', duration),
      ...(key ? [] : [element('fb', Buffer.from([0xff]))]))),
  };
}

/** The film file: encoded frames in, each written once the next one says how long it lasted. `at` is the compositor's time of a frame in ms of the
 * machine's monotonic clock, `offset` takes that to the wall clock of this process, and `pageOffsetMs` takes the wall time of a frame to `performance.now()` of the filmed page. */
function filmFile(filename, width, height, offset, note = null, closeLimitMs = 30000) {
  const mux = filmMux(width, height);
  // Keep complete fragments readable if the recorder is killed before it can write a trailer.
  // Hybrid mode writes an ordinary MP4 on a clean close. Older FFmpeg builds can use faststart.
  const layout = process.env.RESECTIONLAB_RECOVERABLE_FILM === '1'
    ? ['-movflags', '+hybrid_fragmented', '-frag_duration', '1000000', '-flush_packets', '1']
    : ['-movflags', '+faststart'];
  const ffmpeg = spawn('ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-n', '-f', 'matroska', '-i', 'pipe:0', '-c', 'copy', ...(note ? ['-metadata', 'comment=' + note] : []), ...layout, filename], {stdio: ['pipe', 'ignore', 'inherit']});
  const written = new Promise(resolve => {
    ffmpeg.once('error', () => resolve(1));
    ffmpeg.once('close', code => resolve(code ?? 1));
  });
  const video = {frames: [], deliveriesMs: [], missed: 0, repeated: 0, failures: 0, messages: 0, received: 0, intervalMs: null, size: [width, height],
    source: 'compositor tab capture', unfinished: null, timestampBasis: 'capture time of the compositor frame (monotonic), taken to this process\'s wall clock', highWaterBytes: 0};
  let previous = null, closed = false, origin = null, open = false, bytes = 0;
  const fail = error => { video.failures++; video.error ??= String(error); };
  ffmpeg.stdin.on('error', error => { fail(error); closed = true; });
  const write = (frame, duration) => {
    const packet = mux.packet(frame, duration);
    ffmpeg.stdin.write(packet); bytes += packet.length;
    video.frames.push(frame.epochMs);
    video.deliveriesMs.push(frame.deliveryMs);
    video.highWaterBytes = Math.max(video.highWaterBytes, ffmpeg.stdin.writableLength);
  };
  video.add = ({error, data, key, at, got, config}) => {
    if (error) { fail(error); return; }
    video.received++;
    if (closed) return;
    if (config && !open) { open = true; ffmpeg.stdin.write(mux.header(Buffer.from(config))); }
    if (!open || !Number.isFinite(at)) { fail('A frame came without its description or its time'); return; }
    const epochMs = at + offset;
    origin ??= epochMs;
    let pts = Math.round(epochMs - origin);
    // An encoded frame is needed by the ones after it, so one that is not later than the last is written 1 ms on and counted.
    if (previous && pts <= previous.pts) { video.repeated++; pts = previous.pts + 1; }
    if (previous) write(previous, pts - previous.pts);
    previous = {data: Buffer.from(data), key, pts, epochMs, deliveryMs: got - epochMs};
  };
  /** `reason`: why the film is already known to lack its end. */
  video.close = async (stopRequestedAtMs, reason = null) => {
    if (previous && !closed) write(previous, Math.max(1, Math.round(stopRequestedAtMs - previous.epochMs)));   // the window looked like this to the end
    closed = true;
    ffmpeg.stdin.end();
    // To close the file ffmpeg reads and writes all of it once more (faststart), so a long film gets a second more for every 20 MiB. An ffmpeg that takes
    // longer is ended.
    const code = await within(written, closeLimitMs + bytes / (20 * 2 ** 20) * 1000, 'ffmpeg had not closed the file').catch(error => { reason = reason ? `${reason}; ${error.message}` : error.message; fail(error); return null; });
    if (code !== null && (code !== 0 || !video.frames.length)) video.failures++;
    if (reason) video.unfinished = await endPartialFilm(ffmpeg, written, filename, reason, {frames: video.frames.length, bytesGiven: bytes});
    video.stopRequestedAtMs = stopRequestedAtMs;
  };
  return video;
}

// What the pacing pixels are, for the film's own data and the report of the session.
const PACING = 'capture pacing pixels on';
/** Runs in the filmed page. Chromium's capture takes a region that is repainted steadily for a second, as the field is, for a video, and until that has
 * rested for 250 ms it passes on no frame in which anything else changes too (media/capture/content/animated_content_sampler.cc): whenever a card's words
 * changed with the field, the film stood still for a quarter of a second. It does so only while one rectangle has two thirds of all that is repainted. So
 * with every frame the viewer draws (`frameEvent`) one of four single pixels in the window's top right corner changes, each making
 * another rectangle of it: they must lie outside all that the viewer's canvas repaints, and that reaches under the scan panes too. They are
 * black at an alpha of .0010 or .0015, less than half of one of 255 levels, so no pixel of the window is another for them; they take no pointer, make no
 * frame of their own, and go with the film. Answers where they are, in window pixels. */
function paceCapture(frameEvent) {
  const faint = '0.001', fainter = '0.0015', marks = [0, 1, 2, 3].map(i => {
    const mark = document.documentElement.appendChild(document.createElement('i'));
    mark.dataset.film = i; mark.ariaHidden = 'true';
    mark.style.cssText = `position:fixed;width:1px;height:1px;background:#000;opacity:${faint};pointer-events:none;z-index:2147483647;will-change:opacity`;
    return mark;
  });
  const place = () => marks.map((mark, i) => { const at = [innerWidth - 1 - i, 0]; [mark.style.left, mark.style.top] = at.map(v => v + 'px'); return at; });
  let n = 0;
  const next = () => { const mark = marks[n++ % 4]; mark.style.opacity = mark.style.opacity === faint ? fainter : faint; };
  document.addEventListener(frameEvent, next); window.addEventListener('resize', place);
  window.__endFilmPacing = () => { document.removeEventListener(frameEvent, next); window.removeEventListener('resize', place); for (const mark of marks) mark.remove(); delete window.__endFilmPacing; };
  return place();
}

/** Film every frame the window's compositor presents, at the time it was presented, until `finish()`. The film begins, and this answers, once the frames come
 * steadily (compositor-film.html, STEADY); `before` is what came until then. A frame the encoder has no room for is
 * dropped and counted (`missed`). The frame before it then lasts until the next one, so film time stays the window's time. */
async function startCompositorFilm(contents, filename, width, height, {frameEvent = 'anatomy-frame', pacing = true} = {}) {
  const {BrowserWindow, ipcMain} = require('electron');
  const recorder = new BrowserWindow({show: false, width: 200, height: 100, webPreferences: {partition: 'film', nodeIntegration: true, contextIsolation: false, backgroundThrottling: false}});
  await recorder.loadFile(path.join(__dirname, 'compositor-film.html'));
  const page = recorder.webContents;
  // The frames carry Chromium's monotonic clock. It is read between two readings of this process's wall clock, and the closest pair is taken.
  page.debugger.attach('1.3'); await page.debugger.sendCommand('Performance.enable');
  let offset = 0, clockErrorMs = Infinity;
  for (let i = 0; i < 30; i++) {
    const before = wall(), {metrics} = await page.debugger.sendCommand('Performance.getMetrics'), after = wall();
    if ((after - before) / 2 < clockErrorMs) { clockErrorMs = (after - before) / 2; offset = (before + after) / 2 - 1000 * metrics.find(m => m.name === 'Timestamp').value; }
  }
  page.debugger.detach();
  // The same clock, from the start of the filmed page: `performance.now()` there. Inputs, poses and fences of the page are stamped with it.
  const held = contents.debugger.isAttached();
  if (!held) contents.debugger.attach('1.3');
  await contents.debugger.sendCommand('Performance.enable');
  const pageStartMs = 1000 * (await contents.debugger.sendCommand('Performance.getMetrics')).metrics.find(m => m.name === 'NavigationStart').value;
  await contents.debugger.sendCommand('Performance.disable');
  if (!held) contents.debugger.detach();
  const video = Object.assign(filmFile(filename, width, height, offset, pacing ? PACING : null), {clockErrorMs, pageOffsetMs: -(offset + pageStartMs)});
  const onFrame = (event, frame) => { if (event.sender === page) video.add(frame); };
  ipcMain.on('film', onFrame);
  page.on('render-process-gone', (_event, {reason}) => video.add({error: 'The filming window is gone: ' + reason}));
  let finished = null;
  video.finish = () => finished ??= (async () => {
    const stopRequestedAtMs = wall();
    let reason = null;
    try {
      const said = await within(page.executeJavaScript('stop()'), 10000, 'The filming window had not ended its film');
      Object.assign(video, {messages: said.messages, missed: said.missed, track: said.track});
      for (let i = 0; i < 500 && video.received < said.sent; i++) await new Promise(resolve => setTimeout(resolve, 10));
      if (video.received !== said.sent) video.add({error: reason = `${said.sent - video.received} encoded frames did not arrive`});
    } catch (error) { reason = String(error.message ?? error); video.add({error}); }
    ipcMain.off('film', onFrame);
    await video.close(stopRequestedAtMs, reason);
    if (!recorder.isDestroyed()) recorder.destroy();
    await within(contents.executeJavaScript('window.__endFilmPacing?.()'), 2000, 'The page had not answered').catch(() => {});
  })();
  // The app refuses every permission, and Electron asks the filmed window whether it may be filmed: a "media" request without a camera or a microphone. The
  // first such request of this very window is granted, once, while the capture opens; then everything is refused again, as main.cjs has it.
  // The handler is told who asks and for what kind, not for which source: a capture asked for by the app's own page in that instant would look the same. No
  // source of the app holds such a request (compositor-film.test.cjs), and the grant is spent by the first, so the film would then fail and not go unnoticed.
  const refuse = (_contents, _permission, answer) => answer(false), asked = contents.session, run = code => page.executeJavaScript(`${code}.catch(error => { throw Error(String(error)); })`, true);
  let grants = 1;
  try {
    asked.setPermissionRequestHandler((who, permission, answer, details) => answer(who === contents && permission === 'media' && !details.mediaTypes?.length && grants-- > 0));
    try { await run(`open(${JSON.stringify(contents.getMediaSourceId(page))}, ${width}, ${height})`); }
    finally { asked.setPermissionRequestHandler(refuse); }
    if (pacing) video.pacing = {note: PACING, alpha: [.001, .0015], pixels: await contents.executeJavaScript(`(${paceCapture})(${JSON.stringify(frameEvent)})`)};
    video.before = await run(`start(${width}, ${height}, ${Math.round(8 * width * height)})`);
  } catch (error) {
    video.add({error});
    ipcMain.off('film', onFrame); await video.close(wall()); if (!recorder.isDestroyed()) recorder.destroy();
    throw error;
  }
  return video;
}

module.exports = {startCompositorFilm, filmFile, within, endPartialFilm, paceCapture, PACING};
