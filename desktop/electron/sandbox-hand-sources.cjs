'use strict';
// An opt-in local input only. A writer supplies no hand name, channel, instrument,
// calibration target, IPC method or return address. Only a v2 anchor includes geometry.
const net = require('node:net');
const fs = require('node:fs/promises');
const path = require('node:path');
const {randomUUID} = require('node:crypto');

const fields = ['v', 'kind', 'seq', 'epochMs'];
const motion = [...fields, 'active', 'jawOpeningMm', 'position', 'quaternion'];
const tuple = (a, n) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
const unit = q => tuple(q, 4) && Math.abs(Math.hypot(...q) - 1) < .001;
// Writers supply the local Unix clock. Electron's process time origin can
// differ from that epoch by several ms, even on this machine.
const now = () => Date.now();
const receipts = new Set(['anchored', 'steered', 'unchanged', 'ended', 'not-armed', 'not-visible',
  'invalid', 'out-of-order', 'not-owner', 'gap', 'jump', 'unavailable', 'not-focused', 'stroke-pending']);

// A replay adds the hand and source and can use a relative clock. Neither
// envelope lets the writer select a mapping or a native revision.
function validRow(r, replay = false) {
  if (!r || ![1,2].includes(r.v) || !['take', 'sample', 'end'].includes(r.kind) ||
      !Number.isSafeInteger(r.seq) || r.seq < 1 || r.seq >= Number.MAX_SAFE_INTEGER) return false;
  const keys = r.kind === 'end' ? fields : motion;
  const allowed = replay ? [...keys, 'slot', 'source', 'tMs'] : [...keys];
  if (r.v === 2 && r.kind === 'take') {
    allowed.push('speedMmPerSecond', 'frame', 'scale', 'steeringRevision');
    if (!replay && r.frame === 'desk' && (r.pen === 'A' || r.pen === 'B')) allowed.push('pen');
    if ((r.steeringRevision !== undefined && r.steeringRevision !== 2) ||
        (r.speedMmPerSecond !== undefined && ![5,15].includes(r.speedMmPerSecond) &&
          !(r.steeringRevision === 2 && r.speedMmPerSecond === 60)) ||
        (r.frame !== undefined && !['ras','desk'].includes(r.frame)) ||
        (r.scale !== undefined && (r.frame !== 'desk' || !Number.isFinite(r.scale) || r.scale < 1 || r.scale > 5)))
      return false;
  }
  if (r.v === 2 && r.kind === 'sample') {
    allowed.push('action');
    if (r.action !== undefined && (r.active || !['take','release','extract'].includes(r.action))) return false;
  }
  if (Object.keys(r).some(k => !allowed.includes(k))) return false;
  return r.kind === 'end' || (tuple(r.position, 3) && unit(r.quaternion) && typeof r.active === 'boolean' &&
    (r.jawOpeningMm === null || (Number.isFinite(r.jawOpeningMm) && r.jawOpeningMm >= 0)) &&
    (r.kind !== 'take' || (!r.active && r.jawOpeningMm === null)));
}

const {launchProfile}=require('./simulation-profile.cjs');

function steeringChoice(args=process.argv, paths=process.env.RESECTIONLAB_REFERENCE_PATHS??'', env=process.env) {
  const {name,steering}=launchProfile(args,env);
  if (paths.split(',').some(name=>name.trim()==='native-steering-1')) return 1;
  if (steering) return Number(steering);
  // Ordinary Sandbox sockets accept the take's own declaration, whether
  // Research is named at launch or selected by default.
  if (name==='research' && !args.includes('--hands')) return null;
  return name==='rehearse'?2:1;
}

// For generated takes and the meter only. A real device or replay must
// itself declare revision 2. Never promote a slower or undeclared take.
function handsSteering(args, paths, env) {
  return steeringChoice(args,paths,env)??1;
}

function resolveSteering(row, args, paths, env) {
  if (row.steeringRevision !== 2) return false;
  if (steeringChoice(args,paths,env)===1) {
    delete row.steeringRevision;
    if (row.speedMmPerSecond === undefined || row.speedMmPerSecond === 60) row.speedMmPerSecond = 15;
    return true;
  }
  if (row.speedMmPerSecond !== undefined) return false;
  row.speedMmPerSecond = 60;
  return true;
}

function decode(line, peer) {
  const r = JSON.parse(line);
  if (!validRow(r) ||
      r.seq <= peer.seq || !Number.isFinite(r.epochMs) || r.epochMs < peer.at)
    throw Error('Invalid hand row');
  resolveSteering(r);
  peer.seq = r.seq;
  peer.at = r.epochMs;
  peer.origin ??= r.epochMs;
  return {...r, slot:peer.slot, source:peer.source, tMs:r.epochMs - peer.origin,
    ...(r.kind === 'take' ? {mapping:'direct'} : {})};
}

function geometry({anchor, view}) {
  if (!tuple(anchor?.position, 3) || !unit(anchor.quaternion) ||
      !tuple(view?.position, 3) || !tuple(view.target, 3) || !tuple(view.up, 3)) return null;
  return {anchor:{position:anchor.position, quaternion:anchor.quaternion},
    view:{position:view.position, target:view.target, up:view.up}};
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
  function end(peer, seq=peer.seq+1, version=peer.version) {
    // Only an internally generated stop uses receipt time. It must not
    // precede the last accepted sample if that source was 1 ms ahead.
    const epochMs = Math.max(now(),peer.sentAt ?? 0);
    return deliver({v:version, slot, source:peer.source, kind:'end', seq, epochMs,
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
    let status, pose;
    const age = now() - row.epochMs;
    if (row.kind !== 'take' && owner !== peer) status = 'not-owner';
    else if (row.kind !== 'take' && row.v !== peer.version) return drop(peer);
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
      const receipt = await deliver(row);
      status = typeof receipt === 'string' ? receipt : receipt?.status;
      const actionReply = row.v === 2 && row.action && ['control','ineligible'].includes(status);
      if (!receipts.has(status) && !actionReply) {
        drop(peer);
        if (row.kind === 'take') await end(peer,peer.seq+1,row.v);
        return;
      }
      if (row.kind === 'take' && status === 'anchored') {
        const previous = owner;
        owner = peer;
        peer.version = row.v;
        if (previous && previous !== peer) drop(previous);
        // The cable can disappear while the page is answering.
        if (!clients.has(peer)) { owner = undefined; await end(peer); }
        else if (row.v === 2) {
          pose = geometry(receipt);
          if (!pose) return drop(peer);
        }
      } else if (owner === peer && (row.kind === 'end' || ['not-owner','jump','gap','not-armed','unavailable','not-focused'].includes(status))) {
        owner = undefined;
      }
    }
    if (clients.has(peer) && !peer.socket.write(JSON.stringify({seq:row.seq,status,...pose})+'\n')) drop(peer);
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

async function openHandSources(directory, deliver, frame, preview) {
  if (typeof directory !== 'string' || !path.isAbsolute(directory) ||
      Buffer.byteLength(path.join(directory,'right.sock')) > 100 || process.platform === 'win32')
    throw Error('Choose a short unused absolute directory for the two local hand sockets');
  // Exclusive creation. Never unlink or reuse somebody else's socket or directory.
  await fs.mkdir(directory,{mode:0o700});
  const lanes = [];
  const stopTools = () => {
    for (const item of lanes) if(item!==tracker && item!==view) item.interrupt();
  };
  const view = preview && require('./hands-preview.cjs').previewChannel(preview);
  const tracker = frame && require('./hands-telemetry.cjs').telemetry(frame,stopTools);
  // A focus change stops both tools. Keep the camera and calibration session
  // alive until the page is closed, reloaded or the tracker disconnects.
  const blur = () => {
    tracker?.control({kind:'clutch',enabled:true});
    stopTools();
  };
  const interrupt = () => { for (const item of lanes) item.interrupt(); };
  let closing;
  const close = () => closing ??= (async () => {
    interrupt();
    await Promise.all(lanes.map(({server}) => new Promise(resolve => server.close(resolve))));
    await fs.rmdir(directory).catch(() => {}); // only if still empty
  })();
  try {
    for (const slot of ['left','right',...(tracker?['hands']:[]),...(view?['view']:[])]) {
      const item = slot==='hands' ? tracker : slot==='view' ? view : lane(slot, deliver);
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
  return {interrupt,blur,close,control:tracker?.control};
}
// Only the active Sandbox window may receive source samples or answer a
// receipt. No device or socket object is exposed to the page.
async function bindHandSources({directory, window, ipcMain, allowedUrl, automationHidden}) {
  const {assertSender} = require('./security.cjs');
  const pending = new Map(), contents = window.webContents;
  let next = 0, closed = false;
  function ack(event, id, receipt) {
    try { assertSender(event,window,allowedUrl); } catch { return; }
    if (typeof receipt === 'string' || typeof receipt?.status === 'string') pending.get(id)?.(receipt);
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
  let previewing = false;
  const frame = row => {
    previewing = !!row?.camera && !row.recording && !row.replaying &&
      !(row.calibration.step==='check' && row.calibration.state==='passed');
    if (!closed && !contents.isDestroyed() && contents.getURL()===allowedUrl)
      contents.send('research:hands-frame',row);
  };
  const preview = row => {
    if ((!row || previewing) && !closed && !contents.isDestroyed() && contents.getURL()===allowedUrl)
      contents.send('research:hands-preview',row);
  };
  function control(event,command) {
    try { assertSender(event,window,allowedUrl); } catch { return; }
    if (automationHidden || window.isFocused()) sources.control(command);
  }
  try { sources = await openHandSources(directory, deliver, frame, preview); }
  catch (error) { ipcMain.off('research:hand-receipt',ack); throw error; }
  ipcMain.on('research:hands-control',control);
  function close() {
    if (closed) return;
    closed = true;
    ipcMain.off('research:hands-control',control);
    ipcMain.off('research:hand-receipt',ack);
    for (const finish of pending.values()) finish('unavailable');
    void sources.close();
  }
  if (contents.isDestroyed()) { close(); return; }
  window.on('blur',sources.blur);
  contents.on('did-start-loading',sources.interrupt);
  contents.on('render-process-gone',sources.interrupt);
  contents.once('destroyed',close);
  return close;
}

module.exports = {openHandSources,bindHandSources,validRow,resolveSteering,handsSteering};
