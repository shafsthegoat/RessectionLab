'use strict';
const assert = require('node:assert/strict'), test = require('node:test'), fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const {EventEmitter} = require('node:events'), {spawnSync} = require('node:child_process');
const {startCompositorFilm, jpegDimensions} = require('./compositor-film.cjs');
const tool = name => spawnSync(name, ['-version']).status === 0;

test('a film keeps the time each frame was presented, not when it reached the encoder', {skip: !(tool('ffmpeg') && tool('ffprobe')) && 'ffmpeg is not installed'}, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'film-'));
  try {
    assert.equal(spawnSync('ffmpeg', ['-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=30', '-frames:v', '7', path.join(dir, '%d.jpg')]).status, 0);
    const jpeg = i => fs.readFileSync(path.join(dir, i + '.jpg'));
    assert.deepEqual(jpegDimensions(jpeg(1)), [320, 240]);
    const api = new EventEmitter(), sent = [];
    api.sendCommand = async (method, args) => { sent.push([method, args]); };
    const film = await startCompositorFilm(api, path.join(dir, 'film.mp4'), 320, 240), start = 1.8e9;
    // Presented at 0, 25, 50, 50 (the same moment again), 700 (a stall of the window), 690 (out of turn) and 725 ms, all delivered at once.
    [0, 25, 50, 50, 700, 690, 725].forEach((ms, i) => api.emit('message', {}, 'Page.screencastFrame', {data: jpeg(i + 1).toString('base64'), sessionId: i, metadata: {timestamp: start + ms / 1000}}));
    await film.finish();
    assert.equal(film.failures, 0, film.error);
    assert.deepEqual([film.messages, film.frames.length, film.repeated, film.missed], [7, 5, 2, 0]);
    assert.equal(sent.filter(([m]) => m === 'Page.screencastFrameAck').length, 7, 'every frame is answered');
    const pts = JSON.parse(spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'frame=pts_time', '-of', 'json', path.join(dir, 'film.mp4')], {encoding: 'utf8'}).stdout).frames.map(f => Math.round(f.pts_time * 1000));
    assert.deepEqual(pts, [0, 25, 50, 700, 725]);
    assert.deepEqual(film.frames.map(t => Math.round(t - film.frames[0])), pts);
  } finally { fs.rmSync(dir, {recursive: true, force: true}); }
});

test('a frame of another size is a failure of the film, not a silent change', async () => {
  const api = new EventEmitter(); api.sendCommand = async () => {};
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'film-'));
  try {
    const film = await startCompositorFilm(api, path.join(dir, 'film.mp4'), 320, 240);
    api.emit('message', {}, 'Page.screencastFrame', {data: Buffer.from('not a picture').toString('base64'), sessionId: 1, metadata: {timestamp: 1.8e9}});
    await film.finish();
    assert.ok(film.failures > 0); assert.match(film.error, /not JPEG/);
  } finally { fs.rmSync(dir, {recursive: true, force: true}); }
});
