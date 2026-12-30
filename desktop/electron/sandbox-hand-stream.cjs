'use strict';
const fs = require('node:fs');
const path = require('node:path');

// Runs in the page. Input clocks are acquisition times, independent of a late wakeup.
// The operator lease covers the whole file. A single device losing samples
// expires that hand's ownership in the live input handler.
async function play(rows, operator = true, generatedComparison = false) {
  if (window.__sandboxHandPlayer) throw Error('Another hand file is playing');
  if (!Array.isArray(rows) || !rows.length || rows.some((r,i)=>!r || !Number.isFinite(r.tMs) || r.tMs < (rows[i-1]?.tMs??0)))
    throw Error('Expected ordered hand samples');
  // The private free/contact trial keeps its historical comparisons. A
  // file, a device or an operator cannot opt in by naming a source or mode.
  const comparisonTakes = !operator && generatedComparison ? new WeakSet() : null;
  if (!comparisonTakes && rows.some(r=>r.mapping !== undefined && (r.kind !== 'take' || (r.mapping !== 'return' && r.mapping !== 'direct'))))
    throw Error('Hand file mapping must be return or direct on a take or omitted');
  window.__sandboxSession.recordHands();
  const receipts = [], dispatched = [], open = new Map(), control = new AbortController();
  const interrupted = new Set(), skipped = [];
  const origin = performance.now()+50;
  let cursor = 0, stopped = null, timer, lease, deadline, done = false, resolveDone;
  const finished = new Promise(resolve => { resolveDone = resolve; });
  const dispatch = (row,inputAt,automatic=false) => {
    const {source,slot,seq} = row;
    dispatched.push({source,slot,seq,inputAt,dispatchedAt:performance.now(),automatic});
    const detail = {...row,inputAt};
    if (row.kind==='take') comparisonTakes?.add(detail);
    window.dispatchEvent(new CustomEvent('sandbox-hand-sample',{detail}));
  };
  function stop(reason=null, receipt) {
    if (done) return;
    done = true;
    clearTimeout(timer);
    clearTimeout(lease);
    if (reason) stopped = {reason,at:performance.now(),receipt};
    for (const {source,slot,seq} of open.values()) {
      const at = performance.now();
      dispatch({v:1,kind:'end',source,slot,seq:seq+1,tMs:at-origin},at,true);
    }
    resolveDone();
  }
  const allowed = new Set(['stroke-pending','unchanged','steered','control','anchored','ended']);
  window.addEventListener('sandbox-hand-receipt', ({detail:r}) => {
    receipts.push({...r,at:performance.now()});
    if (done) return;
    if (r.status==='anchored') { open.set(r.slot,r); interrupted.delete(r.slot); }
    if (r.status==='ended' && open.get(r.slot)?.source===r.source) open.delete(r.slot);
    if (operator && (r.status==='watchdog'||r.status==='gap') && open.get(r.slot)?.source===r.source) {
      // The handler has already cancelled this source's motion and power.
      // An old sample (even an active one) cannot restart it.
      open.delete(r.slot);
      interrupted.add(r.slot);
      return;
    }
    if (operator && !allowed.has(r.status)) stop(r.status,r);
  }, {signal:control.signal});
  function beat() {
    if (done || !operator) return;
    if (deadline && performance.now()>=deadline) return stop('lease');
    deadline = performance.now()+1500;
    clearTimeout(lease);
    lease = setTimeout(()=>stop('lease'),1500);
  }
  function wake() {
    while (!done && cursor < rows.length && origin+rows[cursor].tMs <= performance.now()) {
      const row = rows[cursor++], inputAt = origin+row.tMs;
      if (operator && performance.now()>=deadline) return stop('lease');
      if (performance.now()-inputAt > 120) return stop('late');
      if (interrupted.has(row.slot) && row.kind!=='take') {
        skipped.push({slot:row.slot,source:row.source,seq:row.seq,inputAt,reason:'needs-take'});
        continue;
      }
      const current = open.get(row.slot);
      if (current?.source===row.source) open.set(row.slot,row);
      const count = receipts.length;
      dispatch(row,inputAt);
      if (receipts.length===count) return stop('no-receipt');
    }
    if (done) return;
    if (cursor === rows.length) stop();
    else timer = setTimeout(wake,Math.max(0,origin+rows[cursor].tMs-performance.now()));
  }
  window.__sandboxHandPlayer = {stop,beat,comparisonTakes};
  try {
    beat();
    wake();
    await finished;
    await new Promise(resolve=>setTimeout(resolve,100));
    // For measurement only. Nothing above uses the episode log to steer.
    const commands = (globalThis.__resectionlabEpisode?.log.sent??[]).filter(entry=>entry.inputAt>=origin).map(
      ({inputAt,at,slot,command,seq,goal,refused,refusalReason,disposition,transport})=>
        ({inputAt,at,slot,command,seq,goal,refused,refusalReason,disposition,transport}));
    return {origin,dispatched,receipts,commands,stopped,skipped};
  } finally {
    stop('cleanup');
    control.abort();
    delete window.__sandboxHandPlayer;
  }
}

async function runHands({js,bringAt,releaseAll,takeHand,holdKey,trayExchange,advanceToTouching,card}, {file,output,kind,seed}) {
  const {delay}=require('./live-session-tools.cjs');
  const {drawnHand}=require('./sandbox-opening.cjs');
  const input = file && fs.readFileSync(file,'utf8');
  let rows = input && input.trim().split(/\r?\n/).map(line=>JSON.parse(line));
  if (file && (!rows.length || rows.some((row,i)=>!Number.isFinite(row.tMs) || row.tMs < (rows[i-1]?.tMs??0)))) throw Error('Expected ordered hand samples');
  if (file && rows.some(r=>r.mapping !== undefined && (r.kind !== 'take' || (r.mapping !== 'return' && r.mapping !== 'direct'))))
    throw Error('Hand file mapping must be return or direct on a take or omitted');
  await releaseAll();
  await js('window.__sandboxSession.recordHands()');
  const preparation = {};
  if(kind==='loaded' || kind==='aperture') preparation.exchange=await trayExchange('left','tumor_forceps');
  for (const slot of ['left','right']) if (!file || rows.some(r=>r.slot===slot)) {
    const drawn = await drawnHand(js,slot);
    if (!drawn?.inserted) preparation[slot] = await bringAt(slot);
  }
  if(kind==='aperture') {
    for(const slot of ['left','right']) {
      await takeHand(slot);
      await holdKey('KeyS',1000);
    }
    await delay(450);
  }
  if(kind==='free' || kind==='contact' || kind==='loaded') {
    for(const slot of kind==='loaded'?['left']:['left','right']) {
      await takeHand(slot);
      if(kind==='free') await holdKey('KeyS',1000);
      else {
        preparation[slot+'Touch']=await advanceToTouching(slot,3500);
        if(kind==='loaded') {
          await holdKey('KeyG',100);
          await delay(1450);
          preparation.holding=await card('Left','holding');
        }
      }
    }
    await delay(400);
  }
  if (!file) {
    const left=await drawnHand(js,'left'),right=await drawnHand(js,'right');
    if(!left?.inserted || !right?.inserted) {
      fs.writeFileSync(path.join(output,'hand-preparation.json'),JSON.stringify({left,right,preparation}));
      throw Error('Both instruments must be in the picture');
    }
    rows = require('./hand-trials.cjs').trial(kind,seed,{left,right});
  }
  fs.writeFileSync(path.join(output,'hand-input.jsonl'),input || rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
  const comparison = !file && (kind==='free' || kind==='contact');
  const playing = js('('+play.toString()+')('+JSON.stringify(rows)+',false,'+comparison+')');
  if(kind==='loaded') {
    // A trusted key from an independent source, while the opposite stream keeps moving.
    await delay(2550);
    preparation.interrupt = {slot:'left',key:'KeyS',at:await js('performance.now()'),holding:await card('Left','holding')};
    await holdKey('KeyS',350);
    preparation.interrupt.until=await js('performance.now()');
  }
  const record = await playing;
  fs.writeFileSync(path.join(output,'hand-stream.json'),JSON.stringify({...record,preparation}));
  return {origin:record.origin,rows:rows.length,commands:record.commands.length,stopped:record.stopped,
    anchors:record.receipts.filter(r=>r.status==='anchored').length,watchdogs:record.receipts.filter(r=>r.status==='watchdog').length};
}
// Only the active Sandbox window may receive source samples or answer a
// receipt. No device or socket object is exposed to the page.
async function bindHandSources({directory, window, ipcMain, allowedUrl, automationHidden}) {
  const {openHandSources} = require('./sandbox-hand-sources.cjs');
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

module.exports = {play,runHands,bindHandSources};
