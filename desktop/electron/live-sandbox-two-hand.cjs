'use strict';
// Both hands at once in a --sandbox --session (--two-hand, and the two-hand rounds of --cases): rounds of work in which each hand holds its own keys,
// drag and tool while the other is steered. The driver decides only from the hand cards, the tools as drawn and the camera. The record beside it holds,
// per engine tick the page received, each hand's command in effect, pose, contact and load; it is read for scoring, never to steer.

const fs = require('node:fs');
const path = require('node:path');

const HANDS = ['left', 'right'];
const LOAD_N = .005;
// Where the blade may go, mm right of and below the registered site as drawn: a grid across the opening, mostly above the site (run 12: a vein lies to its
// left and dura to its right), clear of the cutter's places (round 2 mm right of the site), nearest first, then left and upper first.
const CUTTER_AT = 2;
const BLADE_PLACES = [-10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10].flatMap(right => [-14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8].map(down => [right, down]))
  .filter(([right, down]) => Math.hypot(right - CUTTER_AT, down) >= 3)
  .sort(([a, b], [c, d]) => Math.hypot(a - CUTTER_AT, b) - Math.hypot(c - CUTTER_AT, d) || a - c || b - d);
const OPPOSITE = {ArrowLeft: 'ArrowRight', ArrowRight: 'ArrowLeft', ArrowUp: 'ArrowDown', ArrowDown: 'ArrowUp', KeyQ: 'KeyE', KeyE: 'KeyQ', KeyW: 'KeyS', KeyS: 'KeyW'};

/** Page side: every accepted pose (both hands) and every key and pointer event with the hand selected when it arrived. */
const install = `(()=>{if(window.__twoHand)return;const t=window.__twoHand={ticks:[],inputs:[]};
  const r=v=>Array.isArray(v)?v.map(x=>Math.round(x*1e3)/1e3):v;
  const picked=()=>[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim().split(' ')[0].toLowerCase()??null;
  document.addEventListener('surgical-accepted-pose',e=>{const d=e.detail,row={loop:d.loopId,rev:d.quantum,seq:d.inputSeq,at:d.receivedAt,sim:d.simulatedS};
    for(const s of ['left','right']){const p=d.slots[s];if(p)row[s]={tool:p.instrument,position:r(p.position),quaternion:r(p.quaternion),active:p.active,inserted:p.inserted,held:p.held,grip:p.grip,
      contact:p.contact,limited:p.contactLimited,softN:p.softReactionN,stopN:p.stopForceN,placedN:p.placedReactionN,stiffN:p.stiffForceN,stopTip:p.stopTip,stopShaft:p.stopShaft,instrumentTip:p.instrumentTip,instrumentShaft:p.instrumentShaft};}
    t.ticks.push(row);});
  for(const type of ['keydown','keyup','pointerdown','pointerup'])window.addEventListener(type,e=>{if(!e.repeat)t.inputs.push({at:e.timeStamp,type,code:e.code??'button'+e.button,picked:picked(),trusted:e.isTrusted});},true);
  // The app's own sequences (a bring, a tool change) move a tool with no key down: a hand card says their progress.
  let busy=false;setInterval(()=>{const on=!!document.querySelector('[aria-label$=" hand progress"]');if(on!==busy){busy=on;t.inputs.push({at:performance.now(),type:on?'busy-start':'busy-end'});}},100);
})()`;

/** Page side: what the record holds since the last read. A command without its mailbox number is left for the next read (3 s at most). */
const take = `(()=>{const t=window.__twoHand,run=globalThis.__resectionlabEpisode,now=performance.now(),commands=[];
  const r=v=>v?.map(x=>Math.round(x*1e3)/1e3);
  for(const e of run?.log.sent??[]){if(e.__twoHand||e.command==='episodeAck'||(e.seq===null&&!e.refused&&now-e.at<3000))continue;e.__twoHand=true;const g=e.goal;
    commands.push({loop:run.id,seq:e.seq,at:e.at,inputAt:e.inputAt,dispatchedAt:e.dispatchedAt,command:e.command,slot:e.slot??g?.slot??null,kind:g?.kind??null,apply:g?.apply,stroke:g?.stroke,
      velocity:r(g?.velocityMmPerSecond),target:g?.pose&&{position:r(g.pose.position),quaternion:r(g.pose.quaternion)},refused:e.refused||undefined,disposition:e.disposition});}
  return {ticks:t.ticks.splice(0),inputs:t.inputs.splice(0),commands};})()`;

/** Appends to the run's two JSON-lines files and keeps the running summary. The counts compare only consecutive ticks on which a hand holds the same
 * instrument, inserted: a tick the page did not receive says nothing. `apply` is power the hand's newest consumed command asks for, which a goal that ended
 * by itself still shows; what the engine applied and removed is read from the native recording, not from here. The load is the whole tool's soft reaction. */
function twoHandRecord(directory) {
  const files = {ticks: 'two-hand-ticks.jsonl', inputs: 'two-hand-inputs.jsonl'};
  const state = {inEffect: {}, previous: null, down: new Set(), activeFrom: null, active: [], waiting: [], pending: [], events: new Set(), answered: new Set()};
  const summary = {files, ticks: 0, missingTicks: 0, bothLastCommandsAct: 0, bothMoved: 0, powerAskedWhileOtherMoved: 0, retractorMovedLoadedWhilePowerAsked: 0, holdTicks: 0,
    jumpMm: 2, jumps: [], maxStepMm: {left: 0, right: 0}, commands: {left: 0, right: 0}, inputs: {left: 0, right: 0}};
  // Command posted to the first pose that consumed it, and the operator's own key or button event to that pose (its first command only: a held key is
  // sent again with the same event time, and an app sequence such as F is not one input's answer).
  const postedMs = {left: [], right: []}, inputMs = {left: [], right: []};
  const write = (file, rows) => { if (rows.length) fs.appendFileSync(path.join(directory, file), rows.map(row => JSON.stringify(row)).join('\n') + '\n'); };
  const short = c => c && c.command === 'setGoal' ? {seq: c.seq, inputAt: c.inputAt, kind: c.kind, apply: c.apply, stroke: c.stroke, velocity: c.velocity, target: c.target} : null;
  const moved = (a, b) => !!a && !!b && (Math.hypot(...a.position.map((v, i) => v - b.position[i])) > .02 || a.quaternion.some((v, i) => Math.abs(v - b.quaternion[i]) > .001));
  function add({ticks, inputs, commands}) {
    state.pending.push(...commands.filter(c => c.seq !== null && c.slot));
    state.pending.sort((a, b) => a.seq - b.seq);
    for (const c of commands) if (c.slot) summary.commands[c.slot]++;
    for (const event of inputs) if (/^(key|pointer)/.test(event.type) && event.code !== 'KeyF') state.events.add(event.at);
    for (const c of commands) if (c.slot && c.seq !== null) state.waiting.push(c);
    const rows = [];
    for (const tick of ticks) {
      const previous = state.previous?.loop === tick.loop ? state.previous : null;
      if (!previous) state.inEffect = {};
      else summary.missingTicks += Math.max(0, tick.rev - previous.rev - 1);
      // A hand's command in effect at a tick: the newest one the engine had consumed by then.
      while (state.pending.length && state.pending[0].loop === tick.loop && state.pending[0].seq <= tick.seq) { const c = state.pending.shift(); state.inEffect[c.slot] = c; }
      while (state.pending.length && state.pending[0].loop !== tick.loop && previous === null) state.pending.shift();
      state.waiting = state.waiting.filter(c => {
        if (c.loop !== tick.loop || c.seq > tick.seq) return c.loop === tick.loop;
        postedMs[c.slot].push(tick.at - c.at);
        const own = c.slot + ' ' + c.inputAt;
        if (state.events.has(c.inputAt) && !state.answered.has(own)) { state.answered.add(own); inputMs[c.slot].push(tick.at - c.inputAt); }
        return false;
      });
      const row = {loop: tick.loop, rev: tick.rev, at: tick.at, sim: tick.sim, inputSeq: tick.seq};
      for (const slot of HANDS) row[slot] = tick[slot] && {command: short(state.inEffect[slot]), ...tick[slot]};
      rows.push(row);
      summary.ticks++;
      const commanded = slot => !!row[slot]?.command && ['move', 'steer', 'apply'].includes(row[slot].command.kind);
      if (commanded('left') && commanded('right')) summary.bothLastCommandsAct++;
      const step = {};
      for (const slot of HANDS) {
        const a = previous?.[slot], b = tick[slot];
        step[slot] = a && b && a.tool === b.tool && a.inserted && b.inserted && tick.rev === previous.rev + 1 ? Math.hypot(...b.position.map((v, i) => v - a.position[i])) : null;
        if (step[slot] !== null) {
          summary.maxStepMm[slot] = Math.max(summary.maxStepMm[slot], step[slot]);
          if (step[slot] > summary.jumpMm && summary.jumps.length < 50) summary.jumps.push({rev: tick.rev, slot, mm: step[slot]});
        }
      }
      const movedIn = slot => step[slot] !== null && moved(previous[slot], tick[slot]);
      if (movedIn('left') && movedIn('right')) summary.bothMoved++;
      const pairs = [['left', 'right'], ['right', 'left']].filter(([mover, other]) => movedIn(mover) && row[other]?.command?.apply);
      if (pairs.length) summary.powerAskedWhileOtherMoved++;
      // A loaded retractor being repositioned while power is asked of the other tool: loaded on both sides of the step.
      if (pairs.some(([mover]) => tick[mover].tool === 'brain_retractor' && previous[mover].softN >= LOAD_N && tick[mover].softN >= LOAD_N)) summary.retractorMovedLoadedWhilePowerAsked++;
      if (tick.left?.held || tick.left?.grip || tick.right?.held || tick.right?.grip) summary.holdTicks++;
      state.previous = tick;
    }
    write(files.ticks, rows);
    write(files.inputs, inputs.concat(commands.map(c => ({at: c.inputAt, type: 'command', ...c}))).sort((a, b) => a.at - b.at));
    // Active stretches: a key or button held, or an app sequence running. The rest is the automation reading and choosing. Gaps under 0.5 s are one stretch.
    for (const event of inputs) {
      if (event.picked && summary.inputs[event.picked] !== undefined && /down$/.test(event.type)) summary.inputs[event.picked]++;
      const id = event.type.startsWith('key') ? event.code : event.type.startsWith('busy') ? 'busy' : 'pointer';
      if (event.type === 'keydown' || event.type === 'pointerdown' || event.type === 'busy-start') {
        if (!state.down.size) state.activeFrom = event.at;
        state.down.add(id);
      } else if (state.down.delete(id) && !state.down.size) span(state.activeFrom, event.at);
    }
  }
  function span(from, to) {
    const last = state.active.at(-1);
    if (last && from - last[1] < 500) last[1] = Math.max(last[1], to);
    else state.active.push([from, to]);
  }
  const activeMs = (from = -Infinity) => state.active.reduce((a, [x, y]) => a + Math.max(0, y - Math.max(x, from)), 0);
  function result() {
    const q = (list, p) => { if (!list.length) return null; const v = [...list].sort((a, b) => a - b); return Math.round(v[Math.min(v.length - 1, Math.ceil(p * v.length) - 1)]); };
    const of = lists => Object.fromEntries(HANDS.map(slot => [slot, {n: lists[slot].length, p50: q(lists[slot], .5), p95: q(lists[slot], .95), max: q(lists[slot], 1)}]));
    return {...summary, postedToPoseMs: of(postedMs), inputToPoseMs: of(inputMs), activeMs: activeMs(), active: state.active};
  }
  return {add, span, activeMs, result};
}

/** The left hand's blade at the first of `BLADE_PLACES` where the picture shows tissue and, brought there and pressed in, the card reads tissue yielding
 * under it (six places shown at most). Every place looked at is recorded; if none can be brought to, the blade is still stood beside the site. */
async function placeBlade({clearHand, camera, target, pixelOf, pxPerMm, tissueAt, bringAt, pressToLoad, pose}) {
  const pointAt = async (right, down) => { const cam = await camera(), at = pixelOf(cam, target()), mm = pxPerMm(cam); return {x: at.x + right * mm, y: at.y + down * mm}; };
  const places = [];
  let load = null;
  for (const [right, down] of BLADE_PLACES) {
    if (places.filter(place => place.shows).length >= 6) break;
    const point = await pointAt(right, down), place = {right, down, ...await tissueAt(point, 1.5)};
    places.push(place);
    if (!place.shows) continue;
    await clearHand('left');
    const result = await bringAt('left', point);
    if (!result.ok) { place.stopped = result.stopped; continue; }
    load = place.press = await pressToLoad('left');
    if (load.state === 'loaded') break;
  }
  if (!(await pose('left'))?.inserted) await bringAt('left', await pointAt(-8, 0));
  return {state: 'no tissue place pressed', ...load, places};
}

/** One round of two-hand work. `p` are the session's own primitives (trusted input, card and drawn-tool reads); `n` chooses the left hand's tool. */
async function twoHandRound(p, n) {
  const {js, key, delay_, guard, send, field, card, pose, note, takeHand, selectedHand, wait, trayExchange, bringAt, clearHand, pressToLoad, tissueAt, camera, pixelOf, pxPerMm, target, now, mouse, holdKey, wheel, press, enabled} = p;
  const left = ['brain_retractor', 'frazier_suction', 'tumor_forceps'][n % 3];
  const round = {n, left, right: p.cutter, startedAt: await now(), phases: [], retraction: [], corrections: [], observations: []};
  const sleep = async ms => { for (const end = Date.now() + ms; Date.now() < end;) { guard(); await delay_(Math.min(100, end - Date.now())); } };
  const stopN = text => Number(/stopped on [^·]*· ([\d.]+) N/.exec(text ?? '')?.[1] ?? 0);
  const cards = async () => Object.fromEntries(await Promise.all(HANDS.map(async slot => {
    const hand = slot === 'left' ? 'Left' : 'Right', drawn = await pose(slot);
    return [slot, {tool: drawn?.instrument, position: drawn?.position?.map(v => Math.round(v * 10) / 10), depth: await card(hand, 'depth'), holding: await card(hand, 'holding'), effect: await card(hand, 'last effect')}];
  })));
  const observe = async name => round.observations.push({name, at: await now(), ...await cards()});
  /** Tab to the other hand with whatever is held staying held: the point of the round. */
  const tab = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await key('Tab', true); await key('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 4000);
  };
  /** Hold a steering key of the picked hand. Stopped on something stiff, or newly told that tissue is loaded past what it bears (its card), it is let go
   * and backed off: an operator's correction. */
  const steer = async (slot, code, ms, {shift = false} = {}) => {
    await tab(slot);
    const began = Date.now();
    let stopped = null;
    const name = slot === 'left' ? 'Left' : 'Right', hurt = await card(name, 'injury');
    if (shift) await key('ShiftLeft', true);
    await key(code, true);
    try {
      while (Date.now() - began < ms) {
        await sleep(100);
        const text = await card(name, 'depth'), injury = await card(name, 'injury');
        if (stopN(text) >= .1 || injury && injury !== hurt) { stopped = injury && injury !== hurt ? injury : text; break; }
      }
    } finally { await key(code, false); if (shift) await key('ShiftLeft', false); }
    if (stopped) {
      const back = OPPOSITE[code], held = Math.min(400, Date.now() - began);
      await holdKey(back, held);
      round.corrections.push({slot, at: await now(), code, stopped, back, ms: held});
    }
  };
  const phase = async (name, fn) => {
    const start = await now();
    try { await fn(); }
    catch (error) {
      if (error?.name === 'SessionOver') throw error;
      round.observations.push({name: name + ' failed', at: await now(), error: String(error.message ?? error).split('\n')[0]});
    } finally {
      await p.releaseAll();
      round.phases.push({name, start, end: await now()});
      await observe(name);
      await p.drain();
    }
  };
  // The field of the round: the wanted tool in each hand, brought afresh to a place read from the view, and the left one pressed until its card reads a
  // load. A blade is pointed only where the picture shows tissue, and tried elsewhere until the card says it bears on tissue that yields. A tool left where the last round ended is withdrawn first: a new tool is not taken from there, and a cutter can rest against a vessel. Where the
  // card says the cutter has no way or cannot cut there, it is pointed beside, as the card asks. The places move a little from round to round.
  const PLACES = [[1, 0], [2.5, 0], [2.5, 1.5], [4, 0], [-.5, -1.5], [4, -2]];   // mm right of and below the registered site, as drawn
  const ready = async slot => {
    const want = slot === 'left' ? left : p.cutter, name = slot === 'left' ? 'Left' : 'Right';
    await takeHand(slot);
    if (/^Holding/.test(await card(name, 'holding') ?? '')) await holdKey('KeyG', 120);   // a hold left over from the last round
    await clearHand(slot);
    if ((await pose(slot))?.instrument !== want) {
      // The tray change also brings the new tool to the old one's last place; it can be taken and that place refused.
      try { await trayExchange(slot, want); }
      catch (error) { if ((await pose(slot))?.instrument !== want) throw error; }
    }
    if (slot === 'left' && left === 'brain_retractor') return;   // placed by pressing, below
    for (let k = 0; k < (slot === 'left' ? 1 : PLACES.length); k++) {
      const [right, down] = slot === 'left' ? [-8, 0] : PLACES[(n + k) % PLACES.length];
      if (!(await pose(slot))?.inserted) {
        const cam = await camera(), at = pixelOf(cam, target()), mm = pxPerMm(cam);
        const result = await bringAt(slot, {x: at.x + right * mm, y: at.y + down * mm});
        if (!result.ok) round.observations.push({name: 'bring ' + slot, at: await now(), stopped: result.stopped});
      }
      if (slot === 'left') return;
      let words = null;
      if ((await pose(slot))?.inserted) {
        await key('Space', true); await sleep(900);
        words = await card(name, 'tool change stopped');
        await key('Space', false); await sleep(200);
        if (!/^Cannot cut/.test(words ?? '')) return;
      }
      round.corrections.push({slot, at: await now(), stopped: words ?? 'the cutter did not reach the place pointed at', back: 'pointed beside'});
      await clearHand(slot);
    }
  };
  await p.releaseAll();
  await ready('right'); await ready('left');
  await takeHand('left');
  round.load = left === 'brain_retractor' ? await placeBlade(p) : await pressToLoad('left');

  // First, while the blade still bears where it was pressed: the retraction is varied as the other tool works. No G hold is taken: the engine ends it as soon
  // as its hand moves the blade (the card: "moving this hand takes it back"), so what has to be kept is the load, which the card says after each step.
  await phase('vary retraction while the other tool cuts', async () => {
    const said = async (code, ms, options) => {
      await steer('left', code, ms, options);
      round.retraction.push({code, shift: !!options?.shift, at: await now(), card: await card('Left', 'depth'), cutter: await card('Right', 'last effect')});
    };
    await takeHand('right');
    await key('KeyW', true); await key('Space', true);
    await sleep(600);
    await said('ArrowLeft', 700); await said('ArrowRight', 700);
    await said('ArrowUp', 500, {shift: true}); await said('ArrowDown', 500, {shift: true});
    await said('KeyQ', 600); await said('KeyE', 600);
    await wheel(-120); await wheel(120);
    await key('KeyW', false);   // released with the left hand selected: it is the right hand's key
    if (left === 'brain_retractor') { await said('KeyW', 400); await said('KeyS', 250); }   // pressed further and eased, the cutter still on
    // The left hand by the pointer while the right one is still on.
    await tab('left');
    const at = await field();
    await mouse('mouseMoved', at.x, at.y); await mouse('mousePressed', at.x, at.y, 1);
    for (const dx of [10, 20, 30, 20, 10, 0]) { await mouse('mouseMoved', at.x - dx, at.y, 1); await sleep(150); }
    await mouse('mouseReleased', at.x, at.y, 0);
    await key('Space', false);
  });

  // A powered press is decided on the sidecar's command reader, which reads nothing else until then (physics_episode._press): a release of the other
  // hand sent just after it shows what that hand loses. The stroke answers carry how long the reader was held (clearance.mailboxMs).
  await phase('one hand released as the other presses', async () => {
    for (let k = 0; k < 4; k++) {
      await takeHand('left');
      const code = k % 2 ? 'ArrowRight' : 'ArrowLeft';
      await key(code, true); await sleep(600);
      await tab('right');
      await key('KeyW', true);
      await key('Space', true); await key(code, false);   // the left key comes up right after the right hand's press
      await sleep(900);
      await key('Space', false); await key('KeyW', false); await sleep(300);
      await holdKey('KeyS', 300);
    }
  });

  await phase('both tools activated, each steered', async () => {
    await takeHand('right');
    await key('Space', true); await sleep(300);
    await tab('left');
    await key('Enter', true); await sleep(300);
    await steer('left', 'ArrowDown', 500); await steer('left', 'ArrowUp', 500);
    await tab('right');
    await steer('right', 'ArrowLeft', 500); await steer('right', 'ArrowRight', 500);
    await key('Enter', false); await sleep(400);
    await key('Space', false);
  });

  await phase('one input interrupted, then the other', async () => {
    await takeHand('right');
    await key('Space', true);
    await tab('left');
    await key('ArrowLeft', true); await sleep(600);
    await key('ArrowLeft', false); await sleep(500);   // the left stops, the right goes on
    await observe('left let go while the right applies');
    await key('ArrowRight', true); await sleep(300);
    await key('Space', false); await sleep(400);   // the right stops, the left goes on
    await observe('right let go while the left moves');
    await key('ArrowRight', false);
  });

  await phase('both interrupted by Escape and recovered', async () => {
    await takeHand('right');
    await key('Space', true);
    await tab('left');
    await key('ArrowUp', true); await sleep(500);
    await key('Escape', true); await key('Escape', false);
    await sleep(500);
    await observe('after Escape, keys still down');
    await key('ArrowUp', false); await key('Space', false);
    await takeHand('right');
    await key('Space', true);
    await tab('left');
    await key('ArrowDown', true); await sleep(600);
    await key('ArrowDown', false); await key('Space', false);
  });

  // The grip: G takes and lets go of the retractor's hold or the forceps' grasp; the suction's grip is G held.
  await phase('grip, release and regrip while the other tool works', async () => {
    await takeHand('right');
    await key('Space', true);
    await tab('left');
    const g = async () => {
      if (left === 'frazier_suction') { await key('KeyG', true); await sleep(1200); await key('KeyG', false); await sleep(400); return; }
      await holdKey('KeyG', 120); await sleep(1500);
    };
    await g(); await observe('gripped');
    await steer('right', 'ArrowRight', 400); await steer('right', 'ArrowLeft', 400);
    await tab('left');
    await g(); await observe('released');
    if (left === 'brain_retractor') await pressToLoad('left');   // a released blade is pressed on again before it is asked to hold
    await g(); await observe('gripped again');
    if (left === 'tumor_forceps' && /Holding|gripping/i.test(await card('Left', 'holding') ?? '')) { await steer('left', 'KeyS', 500); await observe('drawn back holding'); await holdKey('KeyG', 120); await sleep(800); }
    else if (left === 'brain_retractor' && /Holding/.test(await card('Left', 'holding') ?? '')) { await holdKey('KeyG', 120); await sleep(800); }
    await key('Space', false);
  });

  await phase('view changed with both inputs held', async () => {
    await takeHand('right');
    await key('Space', true);
    await tab('left');
    const at = await field();
    const right = (type, x, y, buttons, modifiers = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' && !buttons ? 'none' : 'right', buttons, modifiers, clickCount: type === 'mouseMoved' ? 0 : 1});
    // Right drag pans, with Shift it orbits; each is dragged back. The left key is reversed between the two, so the hand is not pushed into one side.
    for (const [modifiers, code] of [[0, 'ArrowLeft'], [8, 'ArrowRight']]) {
      await key(code, true);
      await right('mouseMoved', at.x, at.y, 0, modifiers); await right('mousePressed', at.x, at.y, 2, modifiers);
      for (const dx of [15, 30, 40]) { await right('mouseMoved', at.x + dx, at.y, 2, modifiers); await sleep(100); }
      await observe(modifiers ? 'orbited' : 'panned');
      for (const dx of [30, 15, 0]) { await right('mouseMoved', at.x + dx, at.y, 2, modifiers); await sleep(100); }
      await right('mouseReleased', at.x, at.y, 0, modifiers);
      await key(code, false);
    }
    await key('Space', false);
  });

  // The right hand exchanges by the tray while the left one is steered; then back to the cutter the same way.
  await phase('one hand exchanges while the other is steered', async () => {
    for (const instrument of ['bipolar_forceps', p.cutter]) {
      await takeHand('right');
      const name = p.toolName(instrument);
      await wait(() => enabled(name), name + ' enabled in the tray', 20000);
      await press(name);
      await tab('left');
      for (let k = 0; k < 40 && await card('Right', 'progress'); k++) await steer('left', k % 2 ? 'ArrowRight' : 'ArrowLeft', 500);
      await wait(async () => !(await card('Right', 'progress')), 'the right tool change finished', 60000);
      await observe('exchanged to ' + instrument);
    }
  });

  await phase('both reversed and withdrawn from the tissue', async () => {
    await takeHand('right');
    await key('KeyS', true);
    await tab('left');
    await key('ArrowDown', true); await sleep(700);
    await key('ArrowDown', false); await key('KeyS', false);
  });
  if (left !== 'brain_retractor') await clearHand('left');
  round.endedAt = await now();
  round.strokes = await js(`window.__episodeHarness.strokes.filter(e=>e.at>=${round.startedAt}).map(e=>({at:e.at,slot:e.slot,status:e.answer?.status,reason:e.answer?.reason,mailboxMs:e.answer?.clearance?.mailboxMs}))`);
  note('two-hand round ' + n, 'left ' + left, round.corrections.length + ' corrections', round.observations.filter(o => o.error).map(o => o.name + ': ' + o.error).join('; ') || 'no failed phase');
  return round;
}

module.exports = {install, take, placeBlade, twoHandRecord, twoHandRound};
