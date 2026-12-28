'use strict';
// The film of a hidden session: the whole window as its compositor presented it, each frame with the compositor's own time.
const {spawn} = require('node:child_process');
const wall = () => performance.timeOrigin + performance.now();

// Stream JPEG frames with their own timestamps. image2pipe timestamps are
// assigned when ffmpeg receives bytes, so a stalled pipe changes film time.
function cdpJpegMux(width, height) {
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
    header: Buffer.concat([
      group('1a45dfa3', n('4286', 1), n('42f7', 1), n('42f2', 4), n('42f3', 8),
        element('4282', Buffer.from('matroska')), n('4287', 4), n('4285', 2)),
      Buffer.from('1853806701ffffffffffffff', 'hex'), // Segment of unknown size.
      group('1549a966', n('2ad7b1', 1000000), element('4d80', Buffer.from('RessectionLab')),
        element('5741', Buffer.from('RessectionLab'))),
      group('1654ae6b', group('ae', n('d7', 1), n('73c5', 1), n('83', 1),
        element('86', Buffer.from('V_MJPEG')), group('e0', n('b0', width), n('ba', height)))),
    ]),
    packet: (jpeg, pts, duration) => {
      const timestamp = n('e7', pts);
      const blockDuration = n('9b', duration);
      const block = Buffer.from([0x81, 0, 0, 0]); // Track 1 at the cluster timestamp.
      const blockBytes = block.length + jpeg.length;
      const blockHeader = Buffer.concat([Buffer.from([0xa1]), vint(blockBytes), block]);
      const groupBytes = blockHeader.length + jpeg.length + blockDuration.length;
      const groupHeader = Buffer.concat([Buffer.from([0xa0]), vint(groupBytes)]);
      const clusterBytes = timestamp.length + groupHeader.length + groupBytes;
      return [Buffer.concat([Buffer.from('1f43b675', 'hex'), vint(clusterBytes), timestamp, groupHeader, blockHeader]),
        jpeg, blockDuration];
    },
  };
}

function jpegDimensions(jpeg) {
  if (jpeg.readUInt16BE(0) !== 0xffd8) throw Error('CDP screencast frame is not JPEG');
  for (let at = 2; at + 8 < jpeg.length;) {
    const marker = jpeg.readUInt16BE(at);
    const size = jpeg.readUInt16BE(at + 2);
    if (marker === 0xffc0 || marker === 0xffc2) return [jpeg.readUInt16BE(at + 7), jpeg.readUInt16BE(at + 5)];
    if (size < 2 || marker === 0xffda) break;
    at += 2 + size;
  }
  throw Error('CDP screencast JPEG is missing image dimensions');
}

/** Film every frame the window's compositor presents, at the time it was presented, until `finish()`. A frame the pipe has no room for is
 * dropped and counted (`missed`); so is one that comes late or twice (`repeated`). The frame before it then lasts until the next one, so film time stays the window's time. */
async function startCompositorFilm(debuggerApi, filename, width, height) {
  const mux = cdpJpegMux(width, height);
  const encoder = process.platform === 'darwin'
    ? ['-c:v', 'h264_videotoolbox', '-allow_sw', '0', '-realtime', '1', '-q:v', '65', '-g', '120']
    : ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '19'];
  const ffmpeg = spawn('ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-n',
    '-threads', '2', '-f', 'matroska', '-i', 'pipe:0', '-vf', 'format=yuv420p',
    '-fps_mode', 'passthrough', '-enc_time_base', '1/1000', '-bf', '0', '-threads', '2', ...encoder,
    '-movflags', '+faststart', filename], {stdio: ['pipe', 'ignore', 'inherit']});
  const encoded = new Promise(resolve => {
    ffmpeg.once('error', () => resolve(1));
    ffmpeg.once('close', code => resolve(code ?? 1));
  });
  const video = {frames: [], deliveriesMs: [], missed: 0, repeated: 0, failures: 0, messages: 0, intervalMs: null, size: [width, height],
    source: 'CDP compositor screencast', timestampBasis: 'CDP frame metadata epoch', visibleEvents: []};
  let previous = null, closed = false, origin = null, highWaterBytes = 0;
  ffmpeg.stdin.on('error', () => { video.failures++; closed = true; });
  ffmpeg.stdin.write(mux.header);
  const write = (frame, duration) => {
    ffmpeg.stdin.cork();
    for (const part of mux.packet(frame.jpeg, frame.pts, duration)) ffmpeg.stdin.write(part);
    ffmpeg.stdin.uncork();
    video.frames.push(frame.epochMs);
    video.deliveriesMs.push(frame.deliveryMs);
    highWaterBytes = Math.max(highWaterBytes, ffmpeg.stdin.writableLength);
  };
  const onMessage = (_event, method, params) => {
    if (method === 'Page.screencastVisibilityChanged') {
      video.visibleEvents.push({visible: params.visible, epochMs: wall()});
      return;
    }
    if (method !== 'Page.screencastFrame') return;
    video.messages++;
    // Answered before the frame is handled: the compositor waits for the answer, not for the encoder.
    void debuggerApi.sendCommand('Page.screencastFrameAck', {sessionId: params.sessionId}).catch(error => {
      if (!closed) { video.failures++; video.error ??= String(error); }
    });
    try {
      if (closed) return;
      const epochMs = 1000 * params.metadata.timestamp;
      if (!Number.isFinite(epochMs)) throw Error('CDP did not supply the frame timestamp');
      origin ??= epochMs;
      const pts = Math.round(epochMs - origin);
      if (previous && pts <= previous.pts) { video.repeated++; return; }   // the same moment again, or a frame that comes after a later one
      if (ffmpeg.stdin.writableLength > 32 * 1024 * 1024) { video.missed++; return; }
      const jpeg = Buffer.from(params.data, 'base64');
      const [actualW, actualH] = jpegDimensions(jpeg);
      if (actualW !== width || actualH !== height) throw Error(`Expected ${width}x${height}, got ${actualW}x${actualH}`);
      if (previous) write(previous, pts - previous.pts);
      previous = {jpeg, pts, epochMs, deliveryMs: wall() - epochMs};
    } catch (error) {
      video.failures++;
      if (!video.error) video.error = String(error);
    }
  };
  debuggerApi.on('message', onMessage);
  video.finish = async () => {
    const stopRequestedAtMs = wall();
    try { await debuggerApi.sendCommand('Page.stopScreencast'); }
    catch (error) { video.failures++; video.error ??= String(error); }
    debuggerApi.off('message', onMessage);
    if (previous && !closed) write(previous, Math.max(1, Math.round(stopRequestedAtMs - previous.epochMs)));   // the window looked like this to the end
    closed = true;
    ffmpeg.stdin.end();
    if (await encoded !== 0 || !video.frames.length) video.failures++;
    Object.assign(video, {stopRequestedAtMs, highWaterBytes});
  };
  try {
    await debuggerApi.sendCommand('Page.startScreencast', {
      format: 'jpeg', quality: 90, maxWidth: width, maxHeight: height, everyNthFrame: 1,
    });
  } catch (error) {
    await video.finish();
    throw error;
  }
  return video;
}

module.exports = {startCompositorFilm, jpegDimensions};
