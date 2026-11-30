'use strict';
// Pure helpers of the frozen-state studio (frozen-studio.cjs): bridge traffic recording, plan checks and
// matched image comparison. No Electron imports, so they are unit-tested under plain Node.
const fs = require('node:fs');
const path = require('node:path');
const {freezeValue, storeAsset, writeBundle, requestKey} = require('./frozen-state.cjs');

/** Records the bridge protocol as the sidecar sees it: each request line written to the bridge and each
 * message read back, with transfer arrays copied into `bundle`'s asset store when they arrive (the bridge
 * prunes its transfer files later). */
class BridgeTrace {
  constructor(bundle) { this.bundle = bundle; this.requests = new Map(); this.order = []; fs.mkdirSync(bundle, {recursive: true}); }
  request(message) {
    if (!message || typeof message.id !== 'string' || message.op === 'cancel' || message.op === 'shutdown') return;
    this.requests.set(message.id, {op: message.op, args: message.args ?? {}, events: [], done: false, at: Date.now()});
    this.order.push(message.id);
  }
  event(message) {
    const row = this.requests.get(message?.id);
    if (!row) return;
    row.events.push(freezeValue(structuredClone(message), file => storeAsset(this.bundle, file)));
    if (['result', 'error', 'cancelled'].includes(message.event)) {
      row.done = true;
      // Persist each finished exchange so a bundle can still be written if the session dies.
      fs.appendFileSync(path.join(this.bundle, 'replies.jsonl'), JSON.stringify({id: message.id, at: row.at, op: row.op, args: row.args, events: row.events}) + '\n');
    }
  }
  /** A trace rebuilt from its replies.jsonl (requests in issue order). */
  static load(bundle) {
    const trace = new BridgeTrace(bundle);
    for (const line of fs.readFileSync(path.join(bundle, 'replies.jsonl'), 'utf8').split('\n').filter(Boolean)) {
      const row = JSON.parse(line);
      trace.requests.set(row.id, {op: row.op, args: row.args, events: row.events, done: true, at: row.at});
      trace.order.push(row.id);
    }
    return trace;
  }
  /** Completed requests in issue order (errors and cancellations are not part of a displayed state). */
  replies() {
    return this.order.map(id => this.requests.get(id)).filter(r => r.done && r.events.at(-1)?.event === 'result')
      .map(r => ({op: r.op, args: r.args, events: r.events}));
  }
  /** The latest successful result of an operation (e.g. 'loadCase'), or undefined. */
  latest(op, command) {
    return this.replies().filter(r => r.op === op && (command === undefined || (r.args.command ?? 'inspect') === command)).at(-1)?.events.at(-1)?.result;
  }
}

/** Write a frozen bundle from the traffic so far. Events already hold frozen asset references. */
function freezeTrace(trace, bundle, identity) {
  const passthrough = file => { throw new Error('Trace events must already be frozen: ' + file); };
  const replies = trace.replies().map(r => ({...r, events: r.events.map(e => freezeValue(e, passthrough))}));
  const manifest = writeBundle(bundle, identity, replies);
  // Carry the referenced arrays over from the trace's store (hard links where possible).
  const used = new Set();
  JSON.stringify(manifest.replies, (key, value) => { if (key === '$frozenAsset') used.add(value); return value; });
  if (path.resolve(bundle) !== path.resolve(trace.bundle)) for (const sha of used) {
    const from = path.join(trace.bundle, 'assets', sha), to = path.join(bundle, 'assets', sha);
    if (fs.existsSync(to)) continue;
    fs.mkdirSync(path.dirname(to), {recursive: true});
    try { fs.linkSync(from, to); } catch { fs.copyFileSync(from, to); }
  }
  return manifest;
}

const LOOK_KEYS = new Set(['name', 'action', 'focus', 'exterior', 'angleDeg', 'azimuthDeg', 'fieldMm', 'workingDistanceMm', 'gpuSamples']);
/** Validate a named look (one camera on one recorded state). */
function checkLook(look) {
  for (const key of Object.keys(look)) if (!LOOK_KEYS.has(key)) throw new Error(`Unknown look field ${key}`);
  if (!/^[a-z0-9][a-z0-9._-]{0,63}$/i.test(look.name ?? '')) throw new Error('A look needs a short file-safe name');
  if (!Number.isSafeInteger(look.action) || look.action < 0) throw new Error(`Look ${look.name} needs an action index`);
  if (!Array.isArray(look.focus) || look.focus.length !== 3 || !look.focus.every(Number.isFinite)) throw new Error(`Look ${look.name} needs a focus point`);
  for (const key of ['angleDeg', 'azimuthDeg', 'fieldMm']) if (!Number.isFinite(look[key])) throw new Error(`Look ${look.name} needs ${key}`);
  return look;
}

/** Changed-pixel comparison of two same-size BGRA bitmaps. Returns the counts and a diff bitmap: changed
 * pixels red with brightness by difference, unchanged pixels a dim grey copy of the baseline. */
function compareBitmaps(before, after, width, height, threshold = 2) {
  if (before.length !== width * height * 4 || after.length !== before.length) throw new Error('Compared images differ in size');
  const diff = Buffer.alloc(before.length);
  let changed = 0, maxDelta = 0;
  for (let i = 0; i < before.length; i += 4) {
    const delta = Math.max(Math.abs(before[i] - after[i]), Math.abs(before[i + 1] - after[i + 1]), Math.abs(before[i + 2] - after[i + 2]));
    maxDelta = Math.max(maxDelta, delta);
    if (delta > threshold) {
      changed++;
      diff[i] = 0; diff[i + 1] = 0; diff[i + 2] = Math.min(255, 96 + 2 * delta); diff[i + 3] = 255;
    } else {
      const grey = (before[i] + before[i + 1] + before[i + 2]) / 9;
      diff[i] = diff[i + 1] = diff[i + 2] = grey; diff[i + 3] = 255;
    }
  }
  return {changed, fraction: changed / (width * height), maxDelta, diff};
}

/** Three equal bitmaps side by side (baseline | new | diff) with a 6 px white gutter. */
function sideBySide(bitmaps, width, height) {
  const gutter = 6, total = bitmaps.length * width + (bitmaps.length - 1) * gutter, out = Buffer.alloc(total * height * 4, 255);
  bitmaps.forEach((bitmap, k) => {
    for (let y = 0; y < height; y++) bitmap.copy(out, (y * total + k * (width + gutter)) * 4, y * width * 4, (y + 1) * width * 4);
  });
  return {bitmap: out, width: total, height};
}

module.exports = {BridgeTrace, freezeTrace, checkLook, compareBitmaps, sideBySide, requestKey};
