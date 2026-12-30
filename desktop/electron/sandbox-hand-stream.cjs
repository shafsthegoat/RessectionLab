'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {validRow,resolveSteering} = require('./sandbox-hand-sources.cjs');

// Validate device files before moving either hand. Both sockets share a replay
// origin, even when their first acquisitions were at different times.
function readHandFile(input) {
  const rows = input.trim().split(/\r?\n/).map(line=>JSON.parse(line));
  const epoch = rows[0]?.v === 2 && rows[0].epochMs !== undefined;
  const origin = rows[0]?.epochMs;
  let normalized = epoch;
  const last = new Map();
  for (const [i,row] of rows.entries()) {
    if (row?.v !== undefined && ![1,2].includes(row.v))
      throw Error(`Unsupported hand version at row ${i+1}`);
    if (row?.v !== 2 && (row?.steeringRevision !== undefined || row?.speedMmPerSecond === 60))
      throw Error(`Steering revision requires a v2 hand take at row ${i+1}`);
    if (row?.v === 2) {
      if (!validRow(row,true) || !['left','right'].includes(row.slot) ||
          typeof row.source !== 'string' || !row.source ||
          (epoch ? row.tMs !== undefined || !Number.isFinite(row.epochMs) : row.epochMs !== undefined))
        throw Error(`Invalid v2 hand row ${i+1}`);
      if (resolveSteering(row)) normalized = true;
      if (epoch) {
        row.tMs = row.epochMs - origin;
        delete row.epochMs;
      }
    }
    if (!row || !Number.isFinite(row.tMs) || row.tMs < (rows[i-1]?.tMs??0))
      throw Error('Expected ordered hand samples');
    if (row.mapping !== undefined && (row.kind !== 'take' || (row.mapping !== 'return' && row.mapping !== 'direct')))
      throw Error('Hand file mapping must be return or direct on a take or omitted');
    const key = JSON.stringify([row.slot,row.source]), prior = last.get(key);
    if (row.v === 2 && (row.seq <= (prior?.seq ?? 0) || (row.kind !== 'take' && prior?.v !== 2)))
      throw Error(`Invalid v2 hand sequence at row ${i+1}`);
    if (prior?.v === 2 && row.v !== 2 && row.kind !== 'take')
      throw Error(`Hand version changed without a take at row ${i+1}`);
    last.set(key,row);
  }
  return {rows, epoch, normalized};
}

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
    if (row.v === 2 && row.kind === 'take') detail.mapping = 'direct';
    if (row.kind==='take') comparisonTakes?.add(detail);
    window.dispatchEvent(new CustomEvent('sandbox-hand-sample',{detail}));
  };
  function stop(reason=null, receipt) {
    if (done) return;
    done = true;
    clearTimeout(timer);
    clearTimeout(lease);
    if (reason) stopped = {reason,at:performance.now(),receipt};
    for (const {source,slot,seq,v} of open.values()) {
      const at = performance.now();
      dispatch({v:v??1,kind:'end',source,slot,seq:seq+1,tMs:at-origin},at,true);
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
      if (current?.source===row.source) open.set(row.slot,{...current,seq:row.seq});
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
  const recording = file && readHandFile(input);
  let rows = recording?.rows;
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
  fs.writeFileSync(path.join(output,'hand-input.jsonl'),recording && !recording.normalized ? input :
    rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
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

module.exports = {play,runHands,readHandFile};
