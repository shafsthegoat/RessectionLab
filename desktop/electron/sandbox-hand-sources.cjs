'use strict';
// An opt-in local input only. A writer supplies no hand name, channel, instrument,
// calibration target, IPC method or return address. Replies contain status only.
const net = require('node:net');
const fs = require('node:fs/promises');
const path = require('node:path');
const {randomUUID} = require('node:crypto');

const fields = ['v', 'kind', 'seq', 'epochMs'];
const motion = [...fields, 'active', 'jawOpeningMm', 'position', 'quaternion'];
const tuple = (a, n) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
// Writers supply the local Unix clock. Electron's process time origin can
// differ from that epoch by several ms, even on this machine.
const now = () => Date.now();
const receipts = new Set(['anchored', 'steered', 'unchanged', 'ended', 'not-armed', 'not-visible',
  'invalid', 'out-of-order', 'not-owner', 'gap', 'jump', 'unavailable', 'not-focused', 'stroke-pending']);

function decode(line, peer) {
  const r = JSON.parse(line);
  if (!r || r.v !== 1 || !['take', 'sample', 'end'].includes(r.kind) ||
      !Number.isSafeInteger(r.seq) || r.seq <= peer.seq || r.seq >= Number.MAX_SAFE_INTEGER ||
      !Number.isFinite(r.epochMs) || r.epochMs < peer.at ||
      Object.keys(r).some(k => !(r.kind === 'end' ? fields : motion).includes(k)))
    throw Error('Invalid hand row');
  if (r.kind !== 'end' && (!tuple(r.position, 3) || !tuple(r.quaternion, 4) ||
      Math.abs(Math.hypot(...r.quaternion) - 1) >= .001 || typeof r.active !== 'boolean' ||
      !(r.jawOpeningMm === null || (Number.isFinite(r.jawOpeningMm) && r.jawOpeningMm >= 0)) ||
      (r.kind === 'take' && (r.active || r.jawOpeningMm !== null))))
    throw Error('Invalid hand control');
  peer.seq = r.seq;
  peer.at = r.epochMs;
  peer.origin ??= r.epochMs;
  return {...r, slot:peer.slot, source:peer.source, tMs:r.epochMs - peer.origin,
    ...(r.kind === 'take' ? {mapping:'direct'} : {})};
}

// One ordered lane per hand. Advance on a synchronous page receipt passed back
// by the preload. Never dispatch a backlog after disconnect or a source transfer.
function lane(slot, deliver) {
  const clients = new Set();
  let owner, chain = Promise.resolve(), depth = 0;
  function schedule(job) {
    depth++;
    chain = chain.then(job).catch(() => interrupt()).finally(() => { depth--; });
  }
  function end(peer, seq=peer.seq+1) {
    // Only an internally generated stop uses receipt time. It must not
    // precede the last accepted sample if that source was 1 ms ahead.
    const epochMs = Math.max(now(),peer.sentAt ?? 0);
    return deliver({v:1, slot, source:peer.source, kind:'end', seq, epochMs,
      tMs:Math.max(0, epochMs - (peer.origin ?? epochMs))});
  }
  function drop(peer) {
    if (!clients.delete(peer)) return;
    peer.socket.destroy();
    if (owner === peer) {
      owner = undefined;
      schedule(() => end(peer));
    }
  }
  function interrupt() { for (const p of clients) drop(p); }
  async function send(peer, row) {
    if (!clients.has(peer)) return;
    let status;
    const age = now() - row.epochMs;
    if (row.kind !== 'take' && owner !== peer) status = 'not-owner';
    else if (age > 120 || age < -1) {
      status = 'gap';
      if (owner === peer) {
        owner = undefined;
        // A bad timestamp revokes the lease. Never forward the old
        // controls or let a future end time prevent cancellation.
        const stopped = await end(peer,row.seq);
        if (row.kind === 'end' && stopped === 'ended') status = 'ended';
      }
    } else {
      peer.sentAt = row.epochMs;
      status = await deliver(row);
      if (!receipts.has(status)) {
        drop(peer);
        if (row.kind === 'take') await end(peer);
        return;
      }
      if (row.kind === 'take' && status === 'anchored') {
        const previous = owner;
        owner = peer;
        if (previous && previous !== peer) drop(previous);
        // The cable can disappear while the page is answering.
        if (!clients.has(peer)) { owner = undefined; await end(peer); }
      } else if (owner === peer && (row.kind === 'end' || ['not-owner','jump','gap','not-armed','unavailable','not-focused'].includes(status))) {
        owner = undefined;
      }
    }
    if (clients.has(peer) && !peer.socket.write(JSON.stringify({seq:row.seq,status})+'\n')) drop(peer);
  }
  const server = net.createServer(socket => {
    // The second client may offer a neutral replacement. No third live writer.
    if (clients.size >= 2 || depth >= 12) { socket.destroy(); return; }
    const peer = {slot, socket, source:randomUUID(), seq:0, at:0};
    clients.add(peer);
    let pending = '';
    socket.setEncoding('utf8');
    for (const event of ['end','error','close']) socket.on(event, () => drop(peer));
    socket.on('data', chunk => {
      pending += chunk;
      let i;
      while ((i=pending.indexOf('\n')) >= 0) {
        if (i > 1024 || Buffer.byteLength(pending.slice(0,i)) > 1024 || depth >= 12) return drop(peer);
        let row;
        try { row = decode(pending.slice(0,i),peer); } catch { return drop(peer); }
        pending = pending.slice(i+1);
        schedule(() => send(peer,row));
      }
      if (Buffer.byteLength(pending) > 1024) drop(peer);
    });
  });
  return {server,interrupt};
}

async function openHandSources(directory, deliver) {
  if (typeof directory !== 'string' || !path.isAbsolute(directory) ||
      Buffer.byteLength(path.join(directory,'right.sock')) > 100 || process.platform === 'win32')
    throw Error('Choose a short unused absolute directory for the two local hand sockets');
  // Exclusive creation. Never unlink or reuse somebody else's socket or directory.
  await fs.mkdir(directory,{mode:0o700});
  const lanes = [];
  const interrupt = () => { for (const item of lanes) item.interrupt(); };
  let closing;
  const close = () => closing ??= (async () => {
    interrupt();
    await Promise.all(lanes.map(({server}) => new Promise(resolve => server.close(resolve))));
    await fs.rmdir(directory).catch(() => {}); // only if still empty
  })();
  try {
    for (const slot of ['left','right']) {
      const item = lane(slot, deliver);
      lanes.push(item);
      await new Promise((resolve,reject) => {
        item.server.once('error',reject);
        item.server.listen(path.join(directory,slot+'.sock'), () => {
          item.server.off('error',reject);
          item.server.on('error',close);
          resolve();
        });
      });
    }
  } catch (error) { await close(); throw error; }
  return {interrupt,close};
}
// Only the active Sandbox window may receive source samples or answer a
// receipt. No device or socket object is exposed to the page.
async function bindHandSources({directory, window, ipcMain, allowedUrl, automationHidden}) {
  const {assertSender} = require('./security.cjs');
  const pending = new Map(), contents = window.webContents;
  let next = 0, closed = false;
  function ack(event, id, status) {
    try { assertSender(event,window,allowedUrl); } catch { return; }
    if (typeof status === 'string') pending.get(id)?.(status);
  }
  const deliver = row => {
    if (closed || contents.isDestroyed() || contents.getURL() !== allowedUrl) return 'unavailable';
    if (!automationHidden && !window.isFocused() && row.kind !== 'end') return 'not-focused';
    return new Promise(resolve => {
      const id = ++next;
      const timer = setTimeout(() => finish('no-receipt'), 300);
      function finish(status) { clearTimeout(timer); pending.delete(id); resolve(status); }
      pending.set(id,finish);
      try { contents.send('research:hand-sample',id,row); } catch { finish('no-receipt'); }
    });
  };
  ipcMain.on('research:hand-receipt',ack);
  let sources;
  try { sources = await openHandSources(directory, deliver); }
  catch (error) { ipcMain.off('research:hand-receipt',ack); throw error; }
  function close() {
    if (closed) return;
    closed = true;
    ipcMain.off('research:hand-receipt',ack);
    for (const finish of pending.values()) finish('unavailable');
    void sources.close();
  }
  if (contents.isDestroyed()) { close(); return; }
  window.on('blur',sources.interrupt);
  contents.on('did-start-loading',sources.interrupt);
  contents.on('render-process-gone',sources.interrupt);
  contents.once('destroyed',close);
  return close;
}

module.exports = {openHandSources,bindHandSources};
