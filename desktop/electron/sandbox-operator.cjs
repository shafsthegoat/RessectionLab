'use strict';
// The local loop between a live operator (a separate agent with a shell and an image reader) and the hidden Sandbox session:
// fresh frames out, chosen ordinary inputs in, everything logged. `verify-live-practice.cjs START OUT --sandbox --session --steps p --operator DIR`;
// the operator's side is desktop/scripts/sandbox-operator-client.mjs. It holds no plan, target or knowledge of an operation: it reads what the
// window prints (EXPOSED) and sends the inputs it is told to: Electron's own mouse input, and trusted key and wheel events.
//
// DIR/in/NAME.json -> DIR/out/NAME.json (each written beside and renamed; taken in the order of their names, a cancel at once), DIR/obs/ID-app.png
// and ID-field.png, DIR/operator-log.jsonl. What an operator has no business reading (frame counts, costs, faults) goes to RECORD/operator-log.jsonl.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const {createHash, randomInt} = require('node:crypto');
const {Worker, isMainThread, parentPort, workerData} = require('node:worker_threads');
const {cardStop} = require('./live-card-stop.cjs');

/** Every field an observation carries, and why a person at the screen has it. `expose` drops whatever is not listed here. Printed text is only the
 * words in sight at that moment ("…" where some are not): nothing scrolled out, collapsed, covered, in a tooltip or in an accessibility label. */
const EXPOSED = [
  ['id', 'the name of this observation, for the command decided on it'],
  ['app', 'the whole app window as drawn, one image pixel per window pixel'],
  ['field', 'the operative field pane of the same capture, at the resolution of the display'],
  ['fieldScale', 'field image pixels per window pixel: how the two pictures belong together'],
  ['samePicture', 'the field picture is pixel for pixel the one given before it'],
  ['pictureAgeMs', 'how long the window had drawn no newer moment of the world when the picture was taken'],
  ['withheld', 'why there is no picture: the window shows another display of tissue labels than this take, or the start has no prepared brain surface to show without them'],
  ['fault', 'why there is no picture: a fixed sentence'],
  ['t.app', 'the clock as the 3D view prints it'],
  ['t.wall', 'the clock on the wall'],
  ['screen.display', 'which tissue-label display is up, Unassisted or Assisted: fixed for a take, and recorded with every picture'],
  ['screen.status', 'the words of the status line in sight'],
  ['screen.notices.[]', "the panel's other printed notices and warnings in sight"],
  ['screen.mode', 'which of Operate and Navigate is lit, when they are in sight'],
  ['screen.selected', 'which hand card is lit, when it is in sight'],
  ['screen.hands.*.tool', 'the tool printed on the hand card'],
  ['screen.hands.*.state', 'the state printed on the hand card'],
  ['screen.hands.*.lines.[].text', 'the other lines of the hand card in sight: holding, touching, progress, refusals, last effect, inspection, depth, bore depth, and how far the simulation is behind while it is'],
  ['screen.hands.*.lines.[].kind', 'which of those lines it is (its place and colour on the card)'],
  ['screen.hands.*.lines.[].refused', 'the line is printed in the colour of a refusal'],
  ['screen.tag', 'the label printed beside the tip of the selected tool'],
  ['screen.keys', 'the printed key hints of the selected tool, when in sight'],
  ['screen.tray.title', 'the heading of the tool tray, when in sight'],
  ['screen.tray.tools.[].label', 'the word printed on a tray entry in sight'],
  ['screen.tray.tools.[].does', 'what the entry prints under its name'],
  ['screen.tray.tools.[].at.[]', 'where that entry is'],
  ['screen.tray.tools.[].current', 'the entry is lit'],
  ['screen.tray.tools.[].off', 'the entry is greyed out'],
  ['screen.buttons.[].label', 'the word printed on a button in sight that a take allows, with the hand whose card it is on'],
  ['screen.buttons.[].at.[]', 'where it is'],
  ['screen.buttons.[].pressed', 'the button is lit'],
  ['screen.buttons.[].off', 'the button is greyed out'],
  ['screen.settings.[].label', 'the word printed beside a tool or microscope setting in sight'],
  ['screen.settings.[].value', 'the number printed in it'],
  ['screen.settings.[].at.[]', 'where it is'],
  ['screen.scan.ras', 'the position of the crosshair of the scan panes, as the bottom line of the window prints it'],
  ['screen.scan.panes.*.slice', 'the slice printed at the head of that scan pane, and how many there are'],
  ['screen.scan.panes.*.at.[]', 'the edges of its image on the screen (left, top, right, bottom)'],
  ['screen.scan.panes.*.bar', 'the length printed under its scale bar'],
  ['screen.scan.panes.*.barPx', 'how many pixels that bar is long'],
  ['screen.scan.panes.*.measured', 'only while "Measure Axial" (Coronal, Sagittal) is on: the pane is magnified around the crosshair, a click in it sets an end of a line, and this is what it prints'],
  ['screen.pane.[]', 'the edges of the operative field on the screen (left, top, right, bottom)'],
  ['drawn.*.tip.[]', 'a visible pixel on the working end, preferring the projected tip. At a gap between jaws or an open bore it can be the visible end of a jaw or the rim. No pixel if tissue, another tool or a label hides the end, or the readings around capture disagree'],
];

/** Nothing was sent. */
class Refused extends Error {}
/** The command ended before its end. */
class Stopped extends Error {}

// ---- keys -------------------------------------------------------------------------------------------------------------------
const KEYS = {left: ['ArrowLeft', 'ArrowLeft', 37], right: ['ArrowRight', 'ArrowRight', 39], up: ['ArrowUp', 'ArrowUp', 38], down: ['ArrowDown', 'ArrowDown', 40],
  w: ['KeyW', 'w', 87], s: ['KeyS', 's', 83], q: ['KeyQ', 'q', 81], e: ['KeyE', 'e', 69], shift: ['ShiftLeft', 'Shift', 16], alt: ['AltLeft', 'Alt', 18],
  space: ['Space', ' ', 32], enter: ['Enter', 'Enter', 13], tab: ['Tab', 'Tab', 9], g: ['KeyG', 'g', 71], x: ['KeyX', 'x', 88], f: ['KeyF', 'f', 70],
  l: ['KeyL', 'l', 76], m: ['KeyM', 'm', 77], k: ['KeyK', 'k', 75], i: ['KeyI', 'i', 73], p: ['KeyP', 'p', 80], escape: ['Escape', 'Escape', 27],
  '[': ['BracketLeft', '[', 219], ']': ['BracketRight', ']', 221]};
/** The keys a hand can stay on. Every one is let go at the end of a command unless `keep` names it. A hold taken with G is a latch of the app and
 * needs no key; only a suction's traction lives while G is down, and that ends with the key like any power. */
const HOLDS = new Set(['left', 'right', 'up', 'down', 'w', 's', 'q', 'e', 'shift', 'alt', 'space', 'enter', 'g']);
/** What the tools that change tissue without power do to it (`effect` in src/resectionlab/surgical_tools.py): a blade cuts by being drawn, an elevator or a
 * dissector separates by being pushed, a forceps tears what it holds by being pulled. */
const BY_HAND = new Set(['incise', 'transect', 'sheet_cut', 'dissect', 'elevate', 'grasp']);
/** The card credits a press with what its last ticks did for 1.5 s after it ends (HandNotes.tailMs in desktop/src/sandbox.ts); the rest is for drawing and reading it.
 * Until then a change said on the card of that hand cannot be told from the press's own. */
const POWER_TAIL_MS = 1750, MOVED_TAIL_MS = 1750;   // the second as in the page (installEyes, MOVED_MS)
const POWER = ['space', 'enter'], STEERS = new Set([...HOLDS, 'x', 'p', 'escape']);
/** The keys that change which tool is where: the operator looks before anything follows them. */
const CHANGES = new Set(['f', 'l', '[', ']']);
const keyName = name => {
  const n = String(name).toLowerCase().replace(/^arrow/, '').replace(/^key(?=.$)/, '');
  if (!Object.hasOwn(KEYS, n)) throw new Refused(`There is no such key. Keys: ${Object.keys(KEYS).join(' ')}`);
  return n;
};
const SETTLE_MS = 4000;
/** A Withdraw carries the tool out at its own pace, some 4 s on S4's session 36: the command that asks for one lasts at least this long. */
const WITHDRAW_MS = 10000;
const LIMITS = {actS: 5, hardS: 15, handsS: 60, moveS: 4, maxPx: 250, hardPx: 600, feedMm: 15, hardMm: 40, keepMs: 3000, hardKeepMs: 10000, staleS: 30, hardStaleS: 120, pointerPxPerS: 1500, strokePxPerS: 25,
  steerMmPerS: 5,   // the app's own steering speed (docs/desktop-workflow.md)
  driveS: 30,   // how long a file of the take may wait for the drive
  sinceLook: .03};   // the part of the field that may look different from the picture a command was decided on: a tool that has moved, a view, blood

const number = (value, name, min, max) => {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max) throw new Refused(`${name} must be a number from ${min} to ${max}`);
  return value;
};
const yes = (value, name) => { if (value !== undefined && typeof value !== 'boolean') throw new Refused(`${name} is true or false`); return !!value; };
const pointOf = (value, name = 'a point') => {
  if (!Array.isArray(value) || value.length !== 2 || !value.every(Number.isFinite)) throw new Refused(`${name} is [x, y] in window pixels`);
  return value.map(Math.round);
};
const FIELDS = {key: ['ms', 'shift'], down: [], up: [], move: ['ms'], press: ['button'], release: [], drag: ['button', 'ms', 'shift'], wheel: ['at'], click: [], set: ['value'], wait: []};
const LAST = 'nothing but a wait or letting go follows it in the same command: look at what it did first';

/** A timeline of events as the moments of its inputs. An event begins when the one before it is over, or at its own `t` (ms from the start), so
 * two keys can be down at once. The moments are the least there can be: a pointer that has far to go takes longer, and what follows it waits (`run`). `held`: the keys already down. Throws `Refused` before anything is sent. */
function compile(events, {maxS = LIMITS.actS, held = []} = {}) {
  if (!Array.isArray(events) || !events.length) throw new Refused('act needs events: a list with at least one');
  number(maxS, 'maxS', .1, LIMITS.hardS);
  const ops = [];
  let cursor = 0, length = 0;
  for (const [index, event] of events.entries()) {
    const kinds = event && typeof event === 'object' ? Object.keys(FIELDS).filter(kind => kind in event) : [];
    if (kinds.length !== 1) throw new Refused(`Event ${index + 1} needs exactly one of: ${Object.keys(FIELDS).join(', ')}`);
    const [kind] = kinds, extra = Object.keys(event).filter(name => name !== kind && name !== 't' && !FIELDS[kind].includes(name)), shift = yes(event.shift, 'shift');
    if (extra.length) throw new Refused(`Event ${index + 1} (${kind}) has no "${extra[0]}"`);
    const at = event.t === undefined ? cursor : number(event.t, 't', 0, LIMITS.hardS * 1000);
    let end = at;
    const add = (offset, op) => ops.push({at: at + offset, event: index, own: event.t !== undefined, ...op});
    if (kind === 'key') {
      const key = keyName(event.key), ms = number(event.ms ?? 60, 'ms', 20, LIMITS.hardS * 1000);
      if (!HOLDS.has(key) && ms > 500) throw new Refused(`${key} is pressed once, not held`);
      if (shift) add(0, {op: 'key', key: 'shift', down: true});
      add(0, {op: 'key', key, down: true}); add(ms, {op: 'key', key, down: false});
      if (shift) add(ms, {op: 'key', key: 'shift', down: false});
      end += ms;
    } else if (kind === 'down' || kind === 'up') {
      const key = keyName(event[kind]);
      if (!HOLDS.has(key)) throw new Refused(`${key} is pressed once: use {"key":"${key}"}`);
      add(0, {op: 'key', key, down: kind === 'down'});
    } else if (kind === 'move') { const ms = number(event.ms ?? 150, 'ms', 0, 5000); add(0, {op: 'glide', to: pointOf(event.move), ms}); end += ms; }
    else if (kind === 'press' || kind === 'drag') {
      const button = event.button ?? 'left';
      if (!['left', 'right'].includes(button)) throw new Refused('button is left or right');
      if (kind === 'press') { add(0, {op: 'press', to: pointOf(event.press), button}); end += 60; }
      else {
        if (!Array.isArray(event.drag) || event.drag.length < 2 || event.drag.length > 8) throw new Refused('drag is a list of 2 to 8 points');
        const points = event.drag.map(p => pointOf(p)), px = along(points, 0).length;
        const ms = number(event.ms ?? Math.max(200, px / .3), 'ms', 60, LIMITS.hardS * 1000);
        if (px / ms * 1000 > LIMITS.pointerPxPerS) throw new Refused(`That drag is faster than a hand (${Math.round(px / ms * 1000)} px/s, at most ${LIMITS.pointerPxPerS})`);
        add(0, {op: 'glide', to: points[0], ms: 0});
        if (shift) add(0, {op: 'key', key: 'shift', down: true, after: true});
        add(0, {op: 'press', to: points[0], button}); add(60, {op: 'path', points, ms}); add(60 + ms, {op: 'release'});
        if (shift) add(100 + ms, {op: 'key', key: 'shift', down: false});
        end += (shift ? 100 : 60) + ms;
      }
    } else if (kind === 'release') add(0, {op: 'release'});
    else if (kind === 'wheel') {
      const notches = number(event.wheel, 'wheel', -20, 20);
      if (!Number.isInteger(notches) || !notches) throw new Refused('wheel is a whole number of notches, positive away from you');
      for (let i = 0; i < Math.abs(notches); i++) add(i * 70, {op: 'wheel', to: pointOf(event.at, 'at'), notch: Math.sign(notches)});
      end += Math.abs(notches) * 70;
    } else if (kind === 'click') {
      const target = typeof event.click === 'string' ? event.click : pointOf(event.click, 'click (a label or a point)');
      add(0, {op: 'click', target}); end += 250;
    } else if (kind === 'set') { add(0, {op: 'set', label: String(event.set), value: number(event.value, 'value', -1e6, 1e6)}); end += 800; }
    else end += number(event.wait, 'wait', 0, LIMITS.hardS * 1000);
    cursor = end; length = Math.max(length, end);
  }
  if (length > maxS * 1000) throw new Refused(`That timeline lasts ${(length / 1000).toFixed(1)} s; the limit is ${maxS} s (maxS, at most ${LIMITS.hardS})`);
  // Released before pressed at one moment; otherwise as written.
  ops.sort((a, b) => a.at - b.at || (a.op === 'key' && !a.down ? 0 : 1) - (b.op === 'key' && !b.down ? 0 : 1));
  const down = new Map([...held].map(key => [key, null]));   // what is down, and the op that pressed it
  let button = false, changed = null;
  for (const op of ops) {
    if (changed && !(op.op === 'key' && !op.down) && op.op !== 'release') throw new Refused(`${changed} changes a tool: ${LAST}`);
    if (op.op === 'key') {
      if (op.down === down.has(op.key)) throw new Refused(op.down ? `${op.key} is already down: one key is held by one hand only` : `${op.key} is not down`);
      if (op.down) { down.set(op.key, op); if (CHANGES.has(op.key)) changed = op.key.toUpperCase(); }
      else { const by = down.get(op.key); if (by) { by.ms = op.at - by.at; op.timed = op.own || by.event === op.event; by.slack = op.timed ? 0 : 1500; } down.delete(op.key); }
    } else if (op.op === 'press') { if (button) throw new Refused('A pointer button is already down'); button = true; }
    else if (op.op === 'release') { if (!button) throw new Refused('No pointer button is down'); button = false; }
    else if (button && op.op !== 'glide' && op.op !== 'path') throw new Refused('The pointer has a button down: release it before a click, a setting or the wheel');
  }
  if (button) throw new Refused('A press needs its release in the same command');
  return {ops, lengthMs: length, down: [...down.keys()]};
}

// ---- which controls a take allows ----------------------------------------------------------------------------------------------
const PANEL = /^(resume|keep working|inspect cut|operate|navigate|some views show the starting field)$/i, CARD = /^(let go|withdraw|bring|measure working space|again)( (left|right) hand)?$|^(left|right) hand$/i;
/** Why a take does not press this control, or null. `control` is what the page says is there (`installEyes` describe). Anything not known is refused. */
function forbidden(control) {
  if (!control) return null;
  const {label = '', region, tag, type} = control;
  if (type === 'radio' && region !== 'other' || /^(assisted|unassisted|tissue labels)$/i.test(label)) return 'The display of tissue labels is not changed in a take.';
  if (region === 'world') return 'The World switch discards this session: not in a take.';
  if (region === 'tray' || region === 'card' && CARD.test(label)) return null;
  if (region === 'scan') return tag === 'button' ? null : 'Step a scan pane with its arrows ("Next Axial slice", "Previous Axial slice") or the wheel over it.';
  if (region === 'sandbox') {
    if (/^(reset|confirm reset)$/i.test(label)) return 'Reset discards everything done: not in a take.';
    if (/^pause$/i.test(label)) return 'The world keeps running at 1x during a take: no Pause.';
    if (/^(retry|leave sandbox)$/i.test(label)) return `${label} ends this session: not in a take.`;
    if (PANEL.test(label)) return null;
  }
  if (region === 'toolSettings' && (tag === 'summary' || tag === 'input' && type === 'number')) return null;
  if (region === 'microscope') return tag !== 'input' && /^(surgeon \/ microscope|external scalp overview|microscope settings and inspection)$/i.test(label) || tag === 'input' && type === 'range' ? null
    : 'That control shows what the tissue in front hides, or aims by scan coordinates: not in a take.';
  return 'That control is outside the operation (saving, other tabs, display layers and the layout of the panes are not used in a take).';
}
/** What a control changes that the operator has to look at before anything else: an exchange, a Bring, a Withdraw, a Let go. */
const changesTool = control => control?.region === 'tray' ? 'A tool of the tray' : control?.region === 'card' ? /^(bring|withdraw|let go)/i.exec(control.label)?.[0] ?? null : null;

// ---- reading the printed words ---------------------------------------------------------------------------------------------------
const live = words => [...(words?.lines ?? []).filter(l => ['depth', 'touching'].includes(l.kind)).map(l => l.text), words?.tag ?? ''];
/** What the card and the tag beside the tip say of contact now (the last effect is history): 0 nothing, 1 touching, 2 stopped. */
function contactOf(words) {
  const said = live(words);
  if (said.some(text => cardStop(text).kind !== 'none' || /held at the contact limit/i.test(text))) return 2;
  return said.some(text => /\btouching\b|past the drawn surface|\bin contact with\b|\btissue <?[\d.]+ N\b/i.test(text)) ? 1 : 0;
}
const stopWords = words => live(words).map(text => /stopped (?:on|at) [^·]*|held at the contact limit/i.exec(text)?.[0].trim().toLowerCase()).filter(Boolean);
const linesOf = (hand, ...kinds) => (hand?.lines ?? []).filter(l => kinds.includes(l.kind)).map(l => l.text);
const refusals = hand => (hand?.lines ?? []).filter(l => l.refused || l.kind === 'reason').map(l => l.text);
/** The engine started no motion because it is too far behind. While it only warns (a line of kind `delay`) it carries out what it is told, late. */
const NOT_STARTED = /^simulation behind\b.*not started/i, OVERLOAD = 'refused, simulation behind';
const holds = hand => linesOf(hand, 'holding').some(text => !/nothing|requested|^jaws gripping/i.test(text));
/** What a hand holds has come away from the rest of the tissue. */
const cameFree = (old, hand) => linesOf(old, 'holding').some(text => /^attached tissue/i.test(text)) && linesOf(hand, 'holding').some(text => /^free piece/i.test(text));
/** What a hand's "last effect" line says it did to tissue, or null. The row and its tone come first (`installEyes`): an inspection is another element, and why
 * nothing was cut has the tone of nothing done, whatever words are in it. In the row of an effect a stop or a hold stands as well as a removal, so its head is
 * read, the only place where the card says one (HandNotes.takeEffect, appliedWords in desktop/src/sandbox.ts); what follows it is not what was done. */
const REMOVAL = /^(?:Last effect · )?(?:Delivered [^·]+ · )?(Removed (?:tissue|(?:under |about )?[\d.]+ mm³)|Cut (?:along [\d.]+ mm|tissue|membrane|bone)\b|Took a bite)/, TORN = 'Hold ended · the held tissue tore';
const tookOf = line => line.kind !== 'effect' ? null : line.tone === 'effect' ? REMOVAL.exec(line.text)?.[1] ?? null : line.tone === 'none' && line.text.startsWith(TORN) ? TORN : null;
const took = hand => (hand?.lines ?? []).filter(tookOf);
/** Whether a line was on the card before. The end of a long one goes out of sight and comes back as the card fills up ("…"): that is no new line. */
const among = (lines, text) => lines.some(old => { const [a, b] = [old, text].map(t => t.replace(/\s*…$/, '')); return old === text || (a !== old && text.startsWith(a)) || (b !== text && old.startsWith(b)); });
/** The line that says a hand has just taken tissue, or undefined. */
const newlyTook = (old, hand) => took(hand).find(line => !took(old).some(then => tookOf(then) === tookOf(line)) && !among(linesOf(old, 'effect'), line.text));
const newInjury = (old, hand) => linesOf(hand, 'injury').find(text => !among(linesOf(old, 'injury'), text));
/** What has gone wrong between two readings of the cards, for any command: a refusal, a hold lost, a tool that is no longer the one
 * in the hand, held tissue that came free, an injury, tissue changed by a hand that was not to change any. `ours`: what this command itself does (`tool`, `hold`,
 * `stop`), and `power`, the hands that have or just had it. A hand that is being moved or just was (`moved`) with a tool that works by being moved (`works`,
 * BY_HAND) changes tissue by design. The other hand, one that is not moved, one the app carries (a Bring) and any other tool do not. Null while nothing has. */
function trouble(before, now, ours = {}) {
  for (const [slot, hand] of Object.entries(now?.hands ?? {})) {
    const old = before?.hands?.[slot];
    if (!old) continue;
    const fresh = refusals(hand).find(text => !among(refusals(old), text) && !(ours.stop && /^bring cancelled by input/i.test(text)));
    // One motion after another that is not started says the same words: the card's own time of them (`said`) tells the second.
    const again = refusals(hand).some(text => NOT_STARTED.test(text)) && now.said?.[slot] > (before.said?.[slot] ?? Infinity);
    if (again || NOT_STARTED.test(fresh ?? '')) return `${OVERLOAD} (${slot} hand)`;
    if (fresh) return `refused (${slot} hand): ${fresh}`;
    if (!ours.tool && old.tool && hand.tool && old.tool !== hand.tool) return `the ${slot} hand now has ${hand.tool}`;
    if (!ours.hold && holds(old) && hand.state && !holds(hand)) return `the ${slot} hand no longer holds`;
    if (cameFree(old, hand)) return `what the ${slot} hand holds has come free`;
    const hurt = newInjury(old, hand);
    if (hurt) return `${slot} hand: ${hurt}`;
    const change = !ours.power?.includes(slot) && !(now.moved?.includes(slot) && BY_HAND.has(now.works?.[slot])) && newlyTook(old, hand);
    if (change) return `tissue was changed with no power on (${slot} hand): ${change.text}`;
  }
  return null;
}
/** Contact that was not there at the start, in words, or null. What has cut has touched: the first bite of a blade can come before any word of touching. */
const touched = (before, now, wanted = contactOf(before) + 1) => contactOf(now) >= wanted ? 'contact: ' + (stopWords(now)[0] ?? 'touching')
  : wanted === 1 && newlyTook(before, now) ? 'contact: ' + newlyTook(before, now).text : null;
/** What an operator is told when the engine, far behind, started a motion of the command no more: how far it got (`went`), and how to go on. The tool may still
 * be on its way then, so where it is comes from the next picture. */
function fellBehind(why, {travelledPx, ofPx, heldS, ofS, event, events, key} = {}) {
  const far = travelledPx !== undefined ? `after ${travelledPx}${ofPx === undefined ? '' : ` of ${ofPx}`} px` : heldS === undefined ? null : `${heldS} s into ${ofS} s${event ? `, in event ${event} of ${events}${key ? ` (${key.name} held ${key.heldS} of ${key.ofS} s)` : ''}` : ''}`;
  return `${why}: the engine is too far behind to start this motion, and the command was cut short${far ? ' ' + far : ''}. Everything is let go; the rest was not sent. Withdraw, and drawing back from what the tool leans on, still go through. Observe until the card no longer says "Simulation behind", then go on from where the tool is.`;
}
/** Why a bounded move of one hand ends now, from its words at the start and now, or null. */
function interruption(before, now, {contact = false, stop = true} = {}) {
  const met = contact && touched(before, now);
  if (met) return met;
  return stop && stopWords(now).find(text => !stopWords(before).includes(text)) || null;
}
/** How far, in window pixels at most, the camera has carried the picture between two of the viewer's own camera records. An orbit that is dying out
 * changes their last digits for seconds and moves nothing. */
function viewShift(then, now) {
  if (then === now) return 0;
  if (!then || !now) return Infinity;
  const a = JSON.parse(then), b = JSON.parse(now), between = (p, q) => Math.hypot(...p.map((v, i) => v - q[i])), half = v => Math.tan(v.verticalFovDeg * Math.PI / 360);
  const moved = Math.max(between(a.position, b.position), between(a.target, b.target)) / between(b.position, b.target);
  return b.heightPx / 2 * (moved / half(b) + between(a.up, b.up) + Math.abs(half(b) / half(a) - 1)) + Math.abs(a.heightPx - b.heightPx);
}
/** What is different on the screen from what the operator was shown, that a decision made then cannot know. Only what was in sight both times is compared. */
function changedSince(then, now) {
  const changes = [];
  if (!then || !now) return changes;
  for (const [slot, hand] of Object.entries(now.hands ?? {})) {
    const old = then.hands?.[slot];
    if (!old) continue;
    if (old.tool && hand.tool && old.tool !== hand.tool) changes.push(`${slot} hand now has ${hand.tool}`);
    if (old.state && hand.state && old.state !== hand.state) changes.push(`${slot} hand: ${hand.state}`);
    for (const text of [...refusals(hand), ...linesOf(hand, 'injury', 'progress')]) if (![...refusals(old), ...linesOf(old, 'injury', 'progress')].includes(text)) changes.push(`${slot} hand: ${text}`);
    if (linesOf(old, 'progress').length && hand.state && !linesOf(hand, 'progress').length) changes.push(`${slot} hand: its card no longer says "${linesOf(old, 'progress')[0]}"`);
    if (holds(old) && hand.state && !holds(hand)) changes.push(`${slot} hand no longer holds`);
    if (cameFree(old, hand)) changes.push(`what the ${slot} hand holds has come free`);
  }
  if (then.selected && now.selected && then.selected !== now.selected) changes.push(`the ${now.selected} hand is selected`);
  if (then.mode && now.mode && then.mode !== now.mode) changes.push(`${now.mode} is on`);
  if (then.tag && now.tag && contactOf(now) !== contactOf(then)) changes.push(`beside the tip: ${now.tag}`);
  if (viewShift(then.view, now.view) > 3) changes.push('the view has moved');
  if (then.scan && now.scan && then.scan !== now.scan) changes.push('the scan panes show another place');
  for (const [slot, tip] of Object.entries(now.tips ?? {})) { const old = then.tips?.[slot]; if (tip && old && Math.hypot(tip[0] - old[0], tip[1] - old[1]) > 6) changes.push(`the ${slot} tool has moved`); }
  return changes;
}
/** The operative pane as 40 x 40 cells of colour, and the part of the cells that differ between two of them. */
function cells(bits, stride, [left, top, right, bottom], n = 40) {
  const out = new Float32Array(n * n * 3);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) for (let k = 0; k < 16; k++) {
    const x = left + Math.floor((i + (k % 4 + .5) / 4) * (right - left) / n), y = top + Math.floor((j + ((k >> 2) + .5) / 4) * (bottom - top) / n), at = (y * stride + x) * 4;
    for (let c = 0; c < 3; c++) out[(j * n + i) * 3 + c] += bits[at + c] / 16;
  }
  return out;
}
const unlike = (a, b) => { let n = 0; for (let i = 0; i < a.length; i += 3) if (Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2])) > 24) n++; return n / (a.length / 3); };

/** Only what EXPOSED lists leaves the bridge. */
function expose(value, allowed = EXPOSED.map(([name]) => name.split('.'))) {
  if (value === null || typeof value !== 'object') return allowed.some(p => !p.length) ? value : undefined;
  const under = name => allowed.filter(p => p.length && (p[0] === name || p[0] === '*')).map(p => p.slice(1));
  if (Array.isArray(value)) { const inner = allowed.filter(p => p[0] === '[]').map(p => p.slice(1)); return inner.length ? value.map(v => expose(v, inner)).filter(v => v !== undefined) : undefined; }
  const out = {};
  for (const [name, inner] of Object.entries(value)) {
    const rest = under(name);
    if (!rest.length) continue;
    const kept = inner === null ? null : expose(inner, rest);
    if (kept !== undefined) out[name] = kept;
  }
  return out;
}

// ---- the arrow keys as a hand uses them ------------------------------------------------------------------------------------------
/** The arrow keys, and how long each, that carry the drawn tip by (dx, dy) window pixels at `pxPerS`: both down for the shorter part (the app
 * moves at one speed in every direction), then the longer one alone. Short of the way on purpose: the tip is looked at again. */
function arrowLeg(dx, dy, pxPerS, tolPx, longestMs) {
  const legs = [[dx > 0 ? 'right' : 'left', Math.abs(dx)], [dy > 0 ? 'down' : 'up', Math.abs(dy)]].filter(([, px]) => px > tolPx * .6).sort((a, b) => a[1] - b[1]);
  if (!legs.length) return [];
  const speed = pxPerS / 1000, short = legs.length === 2 ? legs[0][1] : 0, both = short * Math.SQRT2 / speed;
  const long = both + (legs.at(-1)[1] - short) / speed;
  const reach = px => px < 12 ? 1 : .9;
  return (legs.length === 2 ? [[legs[0][0], both * reach(short)], [legs[1][0], long * reach(legs[1][1])]] : [[legs[0][0], long * reach(legs[0][1])]])
    .map(([key, ms]) => ({key, ms: Math.round(Math.min(longestMs, Math.max(25, ms)))}));
}
/** The point `s` pixels along a polyline, and its length. */
function along(points, s) {
  let left = s, length = 0, at = null;
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [points[i - 1], points[i]], d = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (!at && left <= d) at = d ? [a[0] + (b[0] - a[0]) * left / d, a[1] + (b[1] - a[1]) * left / d] : a;
    left -= d; length += d;
  }
  return {at: at ?? points.at(-1), length};
}

// ---- the page side: what the window shows --------------------------------------------------------------------------------------------
/** Installed once in the renderer. It reads the words in sight, the places of controls and the tips of the tools as the last frame drew them. */
function installEyes() {
  if (window.__operatorEyes) return true;
  const root = () => document.querySelector('[aria-label="Sandbox controls"]'), pane = () => document.querySelector('[data-accepted-tools]');
  const EPS_MM = .05;   // the arithmetic of the pick, not an allowance
  const flat = text => text.replace(/\s+/g, ' ').trim();
  const ids = new WeakMap();
  let count = 0;
  const idOf = node => { if (!ids.has(node)) ids.set(node, ++count); return ids.get(node); };
  const over = (a, b) => ({left: Math.max(a.left, b.left), top: Math.max(a.top, b.top), right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom)});
  /** What is left of the window at a node once every ancestor that clips has clipped it. */
  const opening = node => {
    let box = {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
    for (let p = node; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p); if (s.overflowX !== 'visible' || s.overflowY !== 'visible') box = over(box, p.getBoundingClientRect()); }
    return box;
  };
  /** Whether nothing is drawn over a pixel of a node. A label the pointer goes through is asked for its place in the field. */
  const onTop = (node, x, y) => {
    const top = document.elementFromPoint(x, y);
    return !!top && (node.contains(top) || top.contains(node) || getComputedStyle(node).pointerEvents === 'none' && !!pane()?.contains(top));
  };
  const shown = (node, r, box) => {
    const c = over(r, box), w = c.right - c.left, h = c.bottom - c.top;
    return r.width > 0 && r.height > 0 && w >= r.width - 2 && h >= r.height * .7 && onTop(node, (c.left + c.right) / 2, (c.top + c.bottom) / 2);
  };
  /** The words of a node that can be read on the screen now; "…" stands for those that cannot, if any can. */
  const printed = node => {
    if (!node?.isConnected) return '';
    const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), out = [], range = document.createRange();
    let any = false, of = null;
    for (let t = walk.nextNode(); t; t = walk.nextNode()) {
      const parent = t.parentElement;
      if (!t.data.trim() || parent.closest('kbd,script,style,option') || of && of !== parent) out.push(' ');   // two elements side by side are two words
      of = parent;
      if (!t.data.trim() || parent.closest('kbd,script,style,option')) continue;
      const box = parent.checkVisibility({visibilityProperty: true, opacityProperty: true, contentVisibilityAuto: true}) && opening(parent);
      if (!box) continue;
      range.selectNodeContents(t);
      if ([...range.getClientRects()].every(r => shown(parent, r, box))) { out.push(t.data); any = true; continue; }
      for (const m of t.data.matchAll(/\S+|\s+/g)) {
        if (!m[0].trim()) { out.push(' '); continue; }
        range.setStart(t, m.index); range.setEnd(t, m.index + m[0].length);
        const seen = shown(parent, range.getBoundingClientRect(), box);
        out.push(seen ? m[0] : '…'); any ||= seen;
      }
    }
    return any ? flat(out.join('')).replace(/…(?: ?…)+/g, '…') : '';
  };
  const middle = node => { const r = node.getBoundingClientRect(); return [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)]; };
  const inSight = node => !!node?.checkVisibility({visibilityProperty: true, opacityProperty: true, contentVisibilityAuto: true}) && shown(node, node.getBoundingClientRect(), opening(node.parentElement));
  /** The words of a control as it prints them when it is in sight, without its key hint. */
  const words = node => { const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), out = []; for (let t = walk.nextNode(); t; t = walk.nextNode()) if (!t.parentElement.closest('kbd')) out.push(t.data); return flat(out.join(' ')); };
  /** A tool of the tray by its name; what it is for is printed under it. */
  const nameOf = node => node.matches('.sandbox-tool') ? node.querySelector('span') ?? node : node;
  const caption = input => flat([...input.labels ?? []].map(l => { const copy = l.cloneNode(true); copy.querySelectorAll('input,select,output').forEach(k => k.remove()); return copy.textContent; }).join(' '));
  const region = node => {
    if (node.closest('[aria-label="World"],.sandbox-world')) return 'world';
    if (node.closest('.sandbox-hand')) return 'card';
    if (node.matches('.sandbox-tool')) return 'tray';
    if (root()?.contains(node)) return 'sandbox';
    if (node.closest('.rl-slice-scrubber, .rl-pane-ruler')) return 'scan';
    if (node.closest('details.sandbox-tool-settings')) return 'toolSettings';
    return node.closest('.surgeon-view') ? 'microscope' : 'other';
  };
  /** The control at a node. A label stands for the control it works. */
  const controlAt = node => { const c = node?.closest?.('button,summary,input,select,textarea,a,label,[role="button"]'); return c?.tagName === 'LABEL' && c.control ? c.control : c; };
  const describe = control => {
    if (!control) return null;
    const slot = control.closest('.sandbox-hand')?.dataset.hand, input = control.matches('input,select,textarea');
    const label = control.matches('.sandbox-hand-pick') ? slot + ' hand' : (input ? caption(control) || control.getAttribute('aria-label') : words(nameOf(control)) || control.getAttribute('aria-label')) || '';
    return {id: idOf(control), label: slot && !control.matches('.sandbox-hand-pick') ? `${label} ${slot} hand` : label, tag: control.tagName.toLowerCase(), type: control.getAttribute('type') ?? '', region: region(control), off: control.matches(':disabled')};
  };
  const cards = () => [...root()?.querySelectorAll('.sandbox-hand') ?? []], lit = list => list.find(b => b.getAttribute('aria-pressed') === 'true');
  const kinds = {'sandbox-holding': 'holding', 'sandbox-touching': 'touching', 'sandbox-progress': 'progress', 'sandbox-injury': 'injury', 'sandbox-reason': 'reason', 'sandbox-line': 'line',
    'sandbox-depth': 'depth', 'sandbox-bore': 'bore', 'sandbox-navigation': 'navigation', 'sandbox-space': 'space', 'sandbox-delay': 'delay', 'sandbox-effect': 'effect'};
  const card = node => {
    const lines = [...node.querySelectorAll('small')].flatMap(line => {
      const text = printed(line), tone = ['effect', 'none', 'refused'].find(name => line.classList.contains('is-' + name));
      // What a hand did last carries its tone. The line of an inspection has the same look and none: it says what is seen.
      let kind = Object.entries(kinds).find(([name]) => line.classList.contains(name))?.[1];
      if (kind === 'effect' && !tone) kind = 'inspection';
      return kind && text ? [{kind, text, ...(kind === 'effect' ? {tone} : {}), ...(line.classList.contains('is-refused') ? {refused: true} : {})}] : [];
    });
    const row = {tool: printed(node.querySelector('.sandbox-hand-pick span')) || null, state: printed(node.querySelector('.sandbox-hand-state')) || null, lines};
    return row.tool || row.state || lines.length ? row : null;
  };
  const hands = () => Object.fromEntries(cards().map(node => [node.dataset.hand, card(node)]).filter(([, row]) => row));
  /** When each card last said the refusal that stands on it, by the page's own clock. */
  const said = () => Object.fromEntries(cards().flatMap(node => { const at = Number(node.querySelector('.sandbox-effect.is-refused')?.dataset.said); return at ? [[node.dataset.hand, at]] : []; }));
  const litIn = list => { const b = lit([...list ?? []]); return b && printed(b) ? b : null; };
  /** The scan panes as they print themselves: where the crosshair is and which slices are up. No name of a pane's image is read (its accessible name says more than it prints). */
  const scan = () => {
    const panes = Object.fromEntries(['axial', 'coronal', 'sagittal'].flatMap(plane => {
      const node = document.querySelector('.rl-viewer-' + plane), image = node?.querySelector('.rl-viewer-slice-image'), slice = printed(node?.querySelector('.rl-viewer-slice-position')).replace(/\s/g, '');
      if (!slice || !inSight(image)) return [];
      const b = image.getBoundingClientRect(), bar = node.querySelector('.rl-viewer-scale'), measured = node.querySelector('.rl-pane-measure');
      return [[plane, {slice, at: [b.left, b.top, b.right, b.bottom].map(Math.round), ...(inSight(bar) && {bar: printed(bar), barPx: Math.round(bar.getBoundingClientRect().width)}), ...(measured && {measured: printed(measured)})}]];
    }));
    const ras = /RAS\s+(-?[\d.]+(?:\s*\/\s*-?[\d.]+){2}) mm/.exec(printed(document.querySelector('.status-frame')))?.[1].replace(/\s+/g, ' ') ?? null;
    return Object.keys(panes).length || ras ? {ras, panes} : null;
  };
  const tag = () => printed(document.querySelector('.sandbox-depth-chip')) || null;
  const display = () => document.querySelector('.rl-viewer')?.dataset.fieldDisplay ?? null;
  const status = () => flat(root()?.querySelector('.sandbox-status')?.textContent ?? '');
  const clock = () => /\b\d+:\d\d\b/.exec(printed(document.querySelector('.practice-hud summary')))?.[0] ?? null;

  // --- the tips of the drawn tools ---
  const sub = (a, b) => a.map((v, i) => v - b[i]), dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0), unit = a => { const l = Math.hypot(...a); return a.map(v => v / l); };
  const eye = () => {
    const el = pane();
    if (!el?.dataset.steerProjection) return null;
    const c = JSON.parse(el.dataset.steerProjection), r = el.getBoundingClientRect(), f = unit(sub(c.target, c.position)), u = unit(sub(c.up, f.map(v => v * dot(c.up, f))));
    const right = [f[1] * u[2] - f[2] * u[1], f[2] * u[0] - f[0] * u[2], f[0] * u[1] - f[1] * u[0]], scale = r.height / 2 / Math.tan(c.verticalFovDeg * Math.PI / 360);
    return {from: c.position, of: point => {
      const rel = sub(point, c.position), depth = dot(rel, f);
      if (!(depth > 0)) return null;
      const x = r.left + r.width / 2 + dot(rel, right) * scale / depth, y = r.top + r.height / 2 - dot(rel, u) * scale / depth;
      return {x, y, away: Math.hypot(...rel), perMm: scale / depth, inside: x > r.left + 1 && x < r.right - 1 && y > r.top + 1 && y < r.bottom - 1};
    }};
  };
  /** Whether anything printed or drawn over the field (a label, a button, the clock, the axes) covers a pixel of it. */
  const papered = (x, y) => [...document.querySelectorAll('.sandbox-depth-chip,.rl-viewer *')].some(node => {
    if (node.tagName === 'CANVAS' || node.contains(pane()) || node === pane()) return false;
    const r = node.getBoundingClientRect();
    if (!(x >= r.left - 1 && x <= r.right + 1 && y >= r.top - 1 && y <= r.bottom + 1) || !node.checkVisibility({visibilityProperty: true, opacityProperty: true})) return false;
    const s = getComputedStyle(node);
    return node instanceof SVGElement || node.tagName === 'IMG' || !/^rgba\(.*, 0\)$|^transparent$/.test(s.backgroundColor) || s.backgroundImage !== 'none' || [...node.childNodes].some(c => c.nodeType === 3 && c.data.trim());
  });
  /** The body an instrument is drawn from, as capsules in its own frame (tip at the origin, [a, b, radius]): the solid its form is carved out of
   * (viewer/instrumentForms.ts; no drawn point lies outside it), or, where the page has none, a shaft and a hand part from 80 mm on, taken generously. */
  const bodyOf = slot => {
    const {assembly} = (window.__episodeHarness?.lastView?.catalog ?? []).find(t => t.id === slot.instrument) ?? {}, x = slot.jawOpeningMm ?? slot.parameters?.jawOpeningMm ?? 2, tube = assembly?.flatTube ?? assembly?.suctionMouth;
    if (!assembly?.parts?.length) return [[[0, 0, -5], [0, 0, -40], 1.5], [[0, 0, -40], [0, 0, -80], 2.5], [[0, 0, -80], [0, 0, -190], 9], ...(/retractor|spatula/i.test(slot.instrument ?? '') ? [[[0, 0, 0], [0, 0, -40], 9]] : [])];
    return [...assembly.parts.map(p => [p.a0.map((v, i) => v + x * p.a1[i]), p.b0.map((v, i) => v + x * p.b1[i]), p.radius]), ...(tube ? [[tube.start, tube.end, tube.outerRadius]] : [])];
  };
  /** A point of a tool's own frame where the tool is drawn. */
  const placed = ({position, quaternion: [x, y, z, w]}, [a, b, c]) => { const t = [2 * (y * c - z * b), 2 * (z * a - x * c), 2 * (x * b - y * a)]; return [a + w * t[0] + y * t[2] - z * t[1], b + w * t[1] + z * t[0] - x * t[2], c + w * t[2] + x * t[1] - y * t[0]].map((v, i) => v + position[i]); };
  /** Whether a drawn instrument stands before a point as the eye sees it. A tool's own slender end (the parts that begin less than 40 mm from the tip)
   * does not hide its tip: from behind, the end of the rod that is seen is the tip. Its shank and handle further back do. */
  const bodyBefore = (point, from, slot, own) => {
    const ray = sub(from, point), length = Math.hypot(...ray), to = unit(ray);
    return bodyOf(slot).some(([a, b, radius]) => {
      if (own && Math.max(a[2], b[2]) > -39.9) return false;
      a = placed(slot, a); b = placed(slot, b);
      const line = sub(b, a), long = dot(line, line), mid = a.map((v, i) => (v + b[i]) / 2), near = dot(sub(mid, point), to), reach = Math.sqrt(long) / 2 + radius;
      if (Math.hypot(...sub(sub(mid, point), to.map(v => v * near))) > reach) return false;   // the sight line passes it by
      for (let s = Math.max(0, near - reach); s <= Math.min(length, near + reach); s += .1) {
        const q = point.map((v, i) => v + to[i] * s), t = long ? Math.max(0, Math.min(1, dot(sub(q, a), line) / long)) : 0;
        if (Math.hypot(...q.map((v, i) => v - a[i] - t * line[i])) <= radius) return true;
      }
      return false;
    });
  };
  /** The pixel of a tool's tip in the drawn frame, or null: not drawn, out of the pane, or with anything in front of it. What is in front is asked of the
   * picture, not of the engine: the viewer's own pick at that pixel (the first drawn surface), the bodies of the drawn tools, and what is printed over the
   * field. No distance is allowed for: a tip at or under the surface drawn there is not in sight, and nothing else is said of it. */
  const why = {};   // for the record only: what kept a tip back
  const ahead = (x, y, from, away) => { let hit = null; document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'under', x, y, reply: point => { hit = point; }}})); return hit ? away - Math.hypot(...sub(hit, from)) : -Infinity; };
  /** Older pages without a triangle probe use the capsule check. The tip of a tool with jaws is the point between their ends, so what the jaws hold covers it while they are in plain sight. It is in sight with the
   * end of a jaw: the side of it towards the eye is drawn and uncovered. A grasped piece bulges between the jaws as far as it likes; jaws that hold nothing (a
   * bipolar's, scissors') are in tissue when what covers the tip (`cover`, mm) is nearer to the eye than that end, and then the tip is not in sight. */
  const jawInSight = (slot, slots, view, away, cover) => {
    const p = slots[slot], {assembly, effect} = (window.__episodeHarness?.lastView?.catalog ?? []).find(t => t.id === p.instrument) ?? {}, parts = assembly?.parts ?? [], open = p.jawOpeningMm ?? p.parameters?.jawOpeningMm ?? 2;
    const ends = parts.flatMap(q => [[q.a0, q.a1], [q.b0, q.b1]].filter(([at, by]) => by.some(Boolean) && Math.abs(at[2]) < .5).map(([at, by]) => [at.map((v, i) => v + open * by[i]), q.radius]));
    return ends.some(([end, radius]) => {
      const at = placed(p, end), near = at.map((v, i) => v + unit(sub(view.from, at))[i] * radius), seen = view.of(near);
      return seen?.inside && (effect === 'grasp' || away - seen.away >= cover) && ahead(seen.x, seen.y, view.from, seen.away) <= EPS_MM && !papered(seen.x, seen.y)
        && !Object.entries(slots).some(([name, other]) => other?.position && other.hidden !== 'hidden mesh' && (other.inserted || other.visible) && bodyBefore(near, view.from, other, name === slot));
    });
  };
  const tip = (slot, view, slots) => {
    const not = reason => { why[slot] = reason; return null; };
    delete why[slot];
    const p = slots?.[slot], mesh = JSON.parse(pane()?.dataset.toolTips ?? 'null')?.[slot];
    if (!p || p.hidden || mesh?.drawn === false || !p.inserted && !p.visible) return not('not drawn');
    const at = view.of(p.position);
    if (!at?.inside) return not('out of the pane');
    // Compare the tissue with the first triangle at the actual integer pixel.
    // A tracked point can be on the far side of a rounded end, or in thin air
    // between two working parts. The catalogue locates candidates only.
    const page = window.__episodeHarness?.lastView;
    const assembly = page?.nativeWorldV1?.assembliesV1?.find(t => t.instrument === p.instrument)
      ?? page?.catalog?.find(t => t.id === p.instrument)?.assembly;
    if (assembly?.parts?.length) {
      const open = p.jawOpeningMm ?? p.parameters?.jawOpeningMm ?? 2;
      const ends = [], caps = [];
      for (const q of assembly.parts) if (q.role === 'working') {
        const [end, base] = [[q.a0, q.a1], [q.b0, q.b1]].map(([a, b]) => a.map((v, i) => v + open * b[i])).sort((a, b) => b[2] - a[2]);
        if (end[2] + q.radius < -EPS_MM) continue;
        const point = placed(p, end);
        ends.push([point, q.radius]);
        // From the handle side the ray to a jaw centre can strike the arm.
        // Also try the distal cap. Only a first, uncovered terminal triangle
        // at that very pixel can qualify below.
        if (q.a1.some(Boolean) || q.b1.some(Boolean)) {
          const u = view.of(point), v = view.of(placed(p, base));
          if (!u || !v) continue;
          const dx = u.x - v.x, dy = u.y - v.y, length = Math.hypot(dx, dy);
          if (length > 0) {
            const scale = .67 * q.radius * u.perMm / length;
            caps.push(view.of(placed(p, end.map((x, i) => x + (x - base[i]) * scale))));
          }
        }
      }
      const tube = assembly.flatTube ?? assembly.suctionMouth, candidates = [at, ...ends.map(([end]) => view.of(end))];
      if (tube) {
        const r = (tube.innerRadius + tube.outerRadius) / 2;
        for (const [x, y] of [[r, 0], [-r, 0], [0, r], [0, -r]]) {
          const point = placed(p, [tube.end[0] + x, tube.end[1] + y, tube.end[2]]);
          ends.push([point, tube.outerRadius]);
          candidates.push(view.of(point));
        }
      }
      candidates.push(...caps);
      const tried = new Set();
      let reason = null;
      for (const candidate of candidates) {
        if (!candidate?.inside) continue;
        const x = Math.round(candidate.x), y = Math.round(candidate.y), key = x + ',' + y;
        if (tried.has(key)) continue;
        tried.add(key);
        let hit;
        document.dispatchEvent(new CustomEvent('operative-instrument-probe', {detail: {x, y, reply: value => { hit = value; }}}));
        if (hit === undefined) break;
        if (!hit) { reason ??= 'not drawn'; continue; }
        if (hit.slot !== slot || !ends.some(([centre, radius]) => Math.hypot(...sub(hit.point, centre)) <= radius + EPS_MM)) {
          reason ??= hit.slot + ' tool in front';
          continue;
        }
        const cover = ahead(x, y, view.from, hit.distance);
        if (cover > EPS_MM) { reason ??= 'surface ' + cover.toFixed(2) + ' mm in front'; continue; }
        if (!pane().contains(document.elementFromPoint(x, y)) || papered(x, y)) { reason ??= 'something printed over it'; continue; }
        return [x, y];
      }
      if (reason) return not(reason);
    }
    const cover = ahead(at.x, at.y, view.from, at.away);
    if (cover > EPS_MM && !jawInSight(slot, slots, view, at.away, cover)) return not(`surface ${cover.toFixed(2)} mm in front`);
    for (const [name, other] of Object.entries(slots))
      if (other?.position && other.hidden !== 'hidden mesh' && (other.inserted || other.visible) && bodyBefore(p.position, view.from, other, name === slot)) return not(`${name} tool in front`);
    return pane().contains(document.elementFromPoint(at.x, at.y)) && !papered(at.x, at.y) ? [Math.round(at.x), Math.round(at.y)] : not('something printed over it');
  };
  /** What the tool drawn in each hand does to tissue, from the app's own catalogue. For the bridge's rule only: no operator is told. */
  const works = () => Object.fromEntries(Object.entries(window.__episodeHarness?.lastDrawnFrame?.slots ?? {}).map(([slot, p]) => [slot, (window.__episodeHarness?.lastView?.catalog ?? []).find(t => t.id === p?.instrument)?.effect ?? null]));
  const tips = () => { const slots = window.__episodeHarness?.lastDrawnFrame?.slots, view = slots && eye(); return Object.fromEntries(cards().map(node => [node.dataset.hand, view ? tip(node.dataset.hand, view, slots) : null])); };

  // When the window last drew another moment of the world. A frame drawn again of the same one, for a pointer or a view that moves, does not count.
  const fresh = {at: null, of: null};
  document.addEventListener('anatomy-frame', e => { const of = e.detail?.engineFrame?.poseRevision ?? null; if (of !== fresh.of) { fresh.of = of; fresh.at = performance.now(); } });

  // --- what the page itself has heard of the inputs, to confirm that what was let go is up ---
  const heard = {keys: new Set(), buttons: 0, log: []}, note = e => { if (heard.log.length < 4000) heard.log.push({at: e.timeStamp, type: e.type, ...(e.code ? {code: e.code} : {button: e.button, x: e.clientX, y: e.clientY})}); };
  for (const type of ['keydown', 'keyup']) window.addEventListener(type, e => { if (e.isTrusted) { heard.keys[type === 'keydown' ? 'add' : 'delete'](e.code); note(e); } }, true);
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']) window.addEventListener(type, e => { if (e.isTrusted) { heard.buttons = e.buttons; heard.at = [e.clientX, e.clientY]; if (type !== 'pointermove' || e.buttons) note(e); } }, true);
  window.addEventListener('wheel', e => { if (e.isTrusted) note(e); }, {capture: true, passive: true});

  // --- which hand the inputs move. A key or drag is of the hand that is selected as it goes down, until it is let go (docs/desktop-workflow.md, Both hands
  // at once), so it is noted here, at the event itself. A change can be of a move for MOVED_MS after it: the engine answers behind the hand, and the card is
  // drawn after that. ---
  const MOVED_MS = 1750, moving = new Map(), last = {left: -Infinity, right: -Infinity};
  const chosen = () => /^navigate$/i.test(flat(lit([...root()?.querySelectorAll('[aria-label="Input mode"] button') ?? []])?.textContent ?? '')) ? null : lit([...root()?.querySelectorAll('.sandbox-hand-pick') ?? []])?.closest('.sandbox-hand').dataset.hand ?? null;
  const onField = e => e.isTrusted && e.target instanceof Node && !!pane()?.contains(e.target);
  const rest = what => { const hand = moving.get(what)?.hand; if (moving.get(what)?.goes) last[hand] = performance.now(); moving.delete(what); };
  window.addEventListener('keydown', e => { if (e.isTrusted && !e.repeat && /^(Arrow(Left|Right|Up|Down)|Key[WSQE])$/.test(e.code) && chosen()) moving.set(e.code, {hand: chosen(), goes: true}); }, true);
  window.addEventListener('keyup', e => { if (e.isTrusted) rest(e.code); }, true);
  window.addEventListener('pointerdown', e => { if (onField(e) && e.button === 0 && chosen()) moving.set('drag', {hand: chosen(), goes: false}); }, true);
  window.addEventListener('pointermove', e => { if (e.isTrusted && moving.has('drag')) moving.get('drag').goes = true; }, true);
  for (const type of ['pointerup', 'pointercancel']) window.addEventListener(type, e => { if (e.isTrusted && e.button <= 0) rest('drag'); }, true);
  window.addEventListener('wheel', e => { if (onField(e) && chosen()) last[chosen()] = performance.now(); }, {capture: true, passive: true});
  window.addEventListener('blur', () => { for (const what of [...moving.keys()]) rest(what); });
  const moved = () => { for (const {hand, goes} of moving.values()) if (goes) last[hand] = performance.now(); return Object.keys(last).filter(hand => performance.now() - last[hand] < MOVED_MS); };

  // --- a lease on what is held: while a key or button is down the bridge says so several times a second (beat). When it has not for LEASE_MS, it is
  // dead or hung and will let nothing go, so the window loses its focus as it would for a person who leaves it: the app's own rule then ends held input. ---
  const LEASE_MS = 1500;
  let beaten = 0, late = false, lapsed = 0;
  for (const type of ['keydown', 'pointerdown']) window.addEventListener(type, e => { if (e.isTrusted && !e.repeat) beaten = Math.max(beaten, performance.now()); }, true);
  setInterval(() => {
    if (!heard.keys.size && !heard.buttons || beaten === Infinity || performance.now() - beaten < LEASE_MS) { late = false; return; }
    if (!late) { late = true; return; }   // one more turn: a beat may be waiting behind the page's own long task
    late = false; beaten = Infinity; lapsed++;
    heard.log.push({at: performance.now(), type: 'lease ended'});
    window.dispatchEvent(new Event('blur'));
  }, 200);
  const beat = () => { const n = lapsed; lapsed = 0; beaten = performance.now(); return n; };

  // --- bringing something into sight with the wheel ---
  const lists = node => { const chain = []; for (let p = node.parentElement; p; p = p.parentElement) if (p.scrollHeight > p.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(p).overflowY)) chain.unshift(p); return chain; };
  /** A pixel of a list, in the panel, where the wheel turns that list and nothing inside it. */
  const spotIn = (list, by) => {
    const r = over(list.getBoundingClientRect(), opening(list));
    for (const fy of [.5, .3, .7, .1, .9]) for (const fx of [.02, .5, .98]) {
      const x = Math.round(r.left + 3 + (r.right - r.left - 6) * fx), y = Math.round(r.top + (r.bottom - r.top) * fy), el = document.elementFromPoint(x, y);
      if (!el || !list.contains(el) || el.closest('input,select')) continue;
      let turns = el;
      for (; turns && turns !== list; turns = turns.parentElement) if (/auto|scroll/.test(getComputedStyle(turns).overflowY) && turns.scrollHeight > turns.clientHeight + 1) break;
      if (turns === list) return [x, y];
    }
    return null;
  };
  /** The next turn of the wheel that brings a node towards sight, outermost list first; null when none does. */
  const turn = node => {
    const chain = lists(node);
    for (const [i, list] of chain.entries()) {
      const goal = chain[i + 1] ?? node, g = goal.getBoundingClientRect(), r = over(list.getBoundingClientRect(), opening(list)), room = r.bottom - r.top;
      const to = g.height > room * .8 ? r.top + room * .15 - g.top : r.top + room * .55 - (g.top + g.height / 2);
      const by = -Math.round(to), more = by > 0 ? list.scrollHeight - list.clientHeight - list.scrollTop : list.scrollTop;
      if (Math.abs(by) < 24 || more < 2) continue;
      const at = spotIn(list, by);
      if (at) return {at, by: Math.sign(by) * Math.max(20, Math.min(100, Math.abs(by)))};
    }
    return null;
  };
  const find = label => {
    const wanted = flat(label).toLowerCase(), said = n => wanted.endsWith('…') ? n.startsWith(wanted.slice(0, -1).trim()) : n === wanted, hand = / (left|right) hand$/.exec(wanted)?.[1];
    const names = e => { const d = describe(e), short = e.closest('.sandbox-hand') ? words(e) : ''; return [d.label, short, e.getAttribute('aria-label') ?? '', flat(e.querySelector('strong')?.textContent ?? ''), words(e)].filter(Boolean).map(n => n.toLowerCase()); };
    let rows = [...document.querySelectorAll('button,summary,input')].filter(e => e.checkVisibility() && e.getBoundingClientRect().width > 0 && names(e).some(said));
    if (rows.some(e => region(e) !== 'other')) rows = rows.filter(e => region(e) !== 'other');   // the panel's own before one of the same name elsewhere in the window
    return hand ? rows.filter(e => (e.closest('.sandbox-hand')?.dataset.hand ?? hand) === hand) : rows;
  };
  const place = node => { const seen = inSight(node); return {...describe(node), at: middle(node), seen, turn: seen ? null : turn(node), ...(node.matches('input') ? {value: node.value} : {})}; };

  window.__operatorEyes = {
    /** What a running command goes by: the cards in sight, the label beside the tip, and the tips in sight. */
    look: () => ({hands: hands(), tag: tag(), mode: printed(litIn(root()?.querySelectorAll('[aria-label="Input mode"] button'))) || null,
      selected: litIn(root()?.querySelectorAll('.sandbox-hand-pick'))?.closest('.sandbox-hand').dataset.hand ?? null, tips: tips(), view: pane()?.dataset.steerProjection ?? null, works: works(), moved: moved(), said: said(), scan: (s => s && [s.ras, ...Object.values(s.panes).map(p => p.slice + ('measured' in p ? ' magnified' : ''))].join())(scan()), where: Object.fromEntries(Object.entries(window.__episodeHarness?.lastDrawnFrame?.slots ?? {}).map(([slot, p]) => [slot, p?.position ?? []]))}),
    display, tips, serial: () => window.__episodeHarness?.lastDrawnFrame?.serial ?? null,
    sinceNew: () => fresh.at === null ? null : performance.now() - fresh.at,
    /** For the record only: the clock of the status line, in sight or not. */
    seconds: () => { const m = /([\d.,]+) s simulated/.exec(status()); return m ? Number(m[1].replaceAll(',', '')) : null; },
    paused: () => /^paused/i.test(status()),
    /** For the record only: the moments at which the page had each input, by which its latency trace names them (`inputAt`). */
    heard: () => heard.log.splice(0),
    held: () => ({keys: [...heard.keys], buttons: heard.buttons}),
    beat,
    why: () => ({...why}),
    /** For the record only: the camera and the drawn tools of the picture, by which a held-back tip can be worked out again. */
    drawnFrom: () => ({view: JSON.parse(pane()?.dataset.steerProjection ?? 'null'), tools: Object.fromEntries(Object.entries(window.__episodeHarness?.lastDrawnFrame?.slots ?? {}).map(([slot, p]) => [slot, p && {instrument: p.instrument, position: p.position, quaternion: p.quaternion}]))}),
    pointer: () => heard.at ?? null,
    hand: () => lit([...root()?.querySelectorAll('.sandbox-hand-pick') ?? []])?.closest('.sandbox-hand').dataset.hand ?? null,
    screen: () => {
      const panel = root(), box = pane()?.getBoundingClientRect(), tray = panel?.querySelector('.sandbox-tray'), look = window.__operatorEyes.look();
      const mark = b => ({at: middle(b), ...(b.getAttribute('aria-pressed') === 'true' ? {pressed: true} : {}), ...(b.matches(':disabled') ? {off: true} : {})});
      const read = [...document.querySelectorAll('.sandbox-controls button,.sandbox-controls summary,details.sandbox-tool-settings summary,.surgeon-view :is(button,summary)')].map(b => ({b, d: describe(b), label: printed(nameOf(b)), does: b.matches('.sandbox-tool') ? printed(b.querySelector('small')) : ''})).filter(row => row.label && inSight(row.b));
      return {t: {app: clock()}, look, controls: read.filter(row => row.d.region !== 'tray').map(({b, d, label}) => ({...d, label: b.closest('.sandbox-hand') ? (printed(b.closest('.sandbox-hand').querySelector('strong')) ? d.label : label) : label, judged: d, ...mark(b)})),
        screen: {display: display(), status: printed(panel?.querySelector('.sandbox-status')), mode: look.mode, selected: look.selected, hands: look.hands, tag: look.tag,
          notices: [...panel?.querySelectorAll('[role="alert"],[role="status"],.surgical-note') ?? []].filter(n => !n.closest('.sandbox-hand,.sandbox-status,.live-manipulation') && !n.parentElement.closest('[role="alert"],[role="status"],.surgical-note')).map(printed).filter(Boolean),
          keys: printed(document.querySelector('[aria-label="Keys of the selected tool"]')) || null,
          tray: {title: printed(tray?.querySelector('.sandbox-tray-head strong')) || null, tools: read.filter(row => row.d.region === 'tray').map(({b, label, does}) => { const {pressed, ...m} = mark(b); return {label, ...(does ? {does} : {}), ...m, ...(pressed ? {current: true} : {})}; })},
          settings: [...document.querySelectorAll('details.sandbox-tool-settings input[type="number"],.surgeon-view input[type="range"]')].filter(inSight)
            .map(n => ({n, label: [...n.labels ?? []].map(printed).join(' ')})).filter(row => row.label).map(({n, label}) => ({label, ...(n.type === 'number' ? {value: n.value} : {}), at: middle(n)})),
          ...(s => s ? {scan: s} : {})(scan()),
          pane: box ? [box.left, box.top, box.right, box.bottom].map(Math.round) : null}};
    },
    /** What is under a window pixel. */
    at: (x, y) => { const el = document.elementFromPoint(x, y); return {place: !el ? 'outside' : pane()?.contains(el) ? 'field' : el.closest('.rl-viewer-slice-image') ? 'scan' : el.closest('.surgical-panel') || el.querySelector?.('.surgical-panel') ? 'panel' : 'other', control: describe(controlAt(el))}; },
    /** Where the keyboard is. */
    keyboard: () => { const el = document.activeElement; return {place: !el || el === document.body ? 'nowhere' : el === pane() || el.getAttribute('role') === 'application' ? 'field' : 'control', control: describe(controlAt(el))}; },
    /** The controls that print a label, where they are, and the next turn of the wheel that brings one that is out of sight into it. */
    named: label => find(label).map(place),
    /** The same for the card of a hand: its heading and its lines. */
    cardOf: slot => { const node = cards().find(c => c.dataset.hand === slot); if (!node) return null; const line = node.querySelector('.sandbox-hand-state'), seen = inSight(node.querySelector('.sandbox-hand-pick')) && inSight(line); return {seen, turn: seen ? null : turn(line)}; },   // its first lines, not its middle: a tall card in the middle of the panel has them under the header
    /** Where the lists of the panel stand: the wheel's last turn is over when this no longer changes. */
    scrolled: () => [...document.querySelectorAll('.surgical-panel, .surgical-panel *')].concat(lists(root() ?? document.body)).filter(n => n.scrollTop).map(n => n.scrollTop.toFixed(1)).join(),
  };
  return true;
}

// ---- pictures, written by a worker: encoding one in the main process held the app up for some 280 ms --------------------------------
/** A PNG of the box [left, top, right, bottom) of a BGRA capture, `shrink` capture pixels averaged into one. */
function png(bits, stride, [left, top, right, bottom], shrink = 1) {
  const width = Math.round((right - left) / shrink), height = Math.round((bottom - top) / shrink), row = 1 + width * 3, raw = Buffer.alloc(row * height);
  for (let y = 0, line = Buffer.alloc(width * 3), above = Buffer.alloc(width * 3); y < height; y++, [line, above] = [above, line]) {
    const y0 = top + Math.floor(y * shrink), y1 = Math.max(y0 + 1, Math.min(bottom, top + Math.floor((y + 1) * shrink))), out = y * row + 1;
    raw[out - 1] = 2;   // each line as its difference from the one above
    for (let x = 0; x < width; x++) {
      const x0 = left + Math.floor(x * shrink), x1 = Math.max(x0 + 1, Math.min(right, left + Math.floor((x + 1) * shrink))), n = (y1 - y0) * (x1 - x0);
      let red = 0, green = 0, blue = 0;
      for (let v = y0; v < y1; v++) for (let u = x0, i = (v * stride + x0) * 4; u < x1; u++, i += 4) { blue += bits[i]; green += bits[i + 1]; red += bits[i + 2]; }
      const o = x * 3;
      line[o] = (red / n + .5) | 0; line[o + 1] = (green / n + .5) | 0; line[o + 2] = (blue / n + .5) | 0;
      raw[out + o] = line[o] - above[o]; raw[out + o + 1] = line[o + 1] - above[o + 1]; raw[out + o + 2] = line[o + 2] - above[o + 2];
    }
  }
  const chunk = (type, body) => { const c = Buffer.alloc(12 + body.length); c.writeUInt32BE(body.length); c.write(type, 4, 'latin1'); body.copy(c, 8); c.writeUInt32BE(zlib.crc32(c.subarray(4, 8 + body.length)), 8 + body.length); return c; };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(width); head.writeUInt32BE(height, 4); head[8] = 8; head[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head), chunk('IDAT', zlib.deflateSync(raw, {level: 3})), chunk('IEND', Buffer.alloc(0))]);
}
if (!isMainThread && workerData?.pictures) parentPort.on('message', ({id, bits, stride, files}) => {
  try {
    const t0 = performance.now(), made = files.map(f => [f.name, png(bits, stride, f.box, f.shrink)]), t1 = performance.now();
    for (const [name, body] of made) fs.writeFileSync(name, body);
    parentPort.postMessage({id, encodeMs: t1 - t0, writeMs: performance.now() - t1, sha256: made.map(([, body]) => createHash('sha256').update(body).digest('hex'))});
  } catch (error) { parentPort.postMessage({id, error: String(error.message ?? error)}); }
});

// ---- two hands from a file ---------------------------------------------------------------------------------------------------------
const HAND_FIELDS = {end: ['v', 'source', 'slot', 'seq', 'tMs', 'kind']};
HAND_FIELDS.sample = [...HAND_FIELDS.end, 'position', 'quaternion', 'jawOpeningMm', 'active', 'action'];
HAND_FIELDS.take = [...HAND_FIELDS.end, 'position', 'quaternion', 'jawOpeningMm', 'active', 'mapping', 'speedMmPerSecond', 'jawMotionRevision', 'poseSampleRevision', 'returnPathRevision'];
/** The rows of a two-hands file (v1, sandbox-hand-stream.cjs), or a refusal: whatever is not in that contract does not get to the page, so a file cannot
 * place a hand, change a tool or press anything else. `used`: the last seq of each source and hand, which the page does not take twice. */
function handRows(rows, used = new Map()) {
  if (!Array.isArray(rows) || !rows.length || rows.length > 20000) throw new Refused('hands wants the rows of a two-hands file, 1 to 20000 of them');
  const direct = new Set(), last = new Map(), wrong = (i, text) => { throw new Refused(`Row ${i + 1} of the hands file: ${text}`); }, list = (a, n) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
  let before = 0;
  rows.forEach((r, i) => {
    if (!r || typeof r !== 'object' || !Object.hasOwn(HAND_FIELDS, r.kind ?? '')) wrong(i, 'kind is take, sample or end');
    const other = Object.keys(r).find(key => !HAND_FIELDS[r.kind].includes(key));
    if (other) wrong(i, `${r.kind} has no ${JSON.stringify(other).slice(0, 40)}; it has ${HAND_FIELDS[r.kind].join(', ')}`);
    if (r.v !== 1 || !['left', 'right'].includes(r.slot) || typeof r.source !== 'string' || !r.source || r.source.length > 40) wrong(i, 'v is 1, slot is left or right, source is a name');
    if (!Number.isFinite(r.tMs) || r.tMs < before) wrong(i, 'tMs is in ms and never goes back');
    before = r.tMs;
    const key = r.source + ' ' + r.slot, above = last.get(key) ?? used.get(key) ?? 0;
    if (!Number.isSafeInteger(r.seq) || r.seq <= above) wrong(i, `seq of ${key} goes on from ${above}`);
    if (!last.has(key) && r.kind !== 'take') wrong(i, `${key} begins with a take`);
    last.set(key, r.seq);
    if (r.kind === 'end') return;
    if (r.kind === 'take') {
      if (r.mapping === 'direct') {
        if (!r.position || !r.quaternion || r.returnPathRevision !== undefined ||
            (r.poseSampleRevision !== undefined && r.poseSampleRevision !== 2) ||
            (r.jawMotionRevision !== undefined && r.jawMotionRevision !== 2))
          wrong(i, 'direct takes require a pose, single-tick motion, swept jaws and no return revision');
        direct.add(key);
      } else {
        if (r.mapping !== undefined && r.mapping !== 'return') wrong(i, 'mapping must be return, direct or omitted');
        direct.delete(key);
      }
    }
    if (direct.has(key) && r.action !== undefined) wrong(i, 'direct samples carry pose, power and jaw only');
    if (r.jawMotionRevision !== undefined && ![1, 2].includes(r.jawMotionRevision)) wrong(i, 'jawMotionRevision is 1 or 2');
    if (r.poseSampleRevision !== undefined && ![1, 2].includes(r.poseSampleRevision)) wrong(i, 'poseSampleRevision is 1 or 2');
    if (r.returnPathRevision !== undefined && ![1, 2].includes(r.returnPathRevision)) wrong(i, 'returnPathRevision is 1 or 2');
    if (r.kind === 'take' ? r.active !== false || r.jawOpeningMm !== null : typeof r.active !== 'boolean' || !(r.jawOpeningMm === null || (Number.isFinite(r.jawOpeningMm) && r.jawOpeningMm >= 0))) wrong(i, r.kind === 'take' ? 'a take is neutral: active false, jawOpeningMm null' : 'active is true or false, jawOpeningMm a number or null');
    if (!(r.kind === 'take' && r.position === undefined && r.quaternion === undefined) && !(list(r.position, 3) && list(r.quaternion, 4) && Math.abs(Math.hypot(...r.quaternion) - 1) < .001)) wrong(i, 'position is [x, y, z] in mm, quaternion a unit [x, y, z, w]');
    if (r.action !== undefined && (r.active || !['take', 'release', 'extract'].includes(r.action))) wrong(i, 'action is take, release or extract, with active false');
  });
  return rows;
}
/** What the operator is told of a stream, with nothing left out: each hand's receipts in order, equal ones together as [first seq, last seq]; a pose only where a hand was taken. */
function handReceipts(receipts) {
  const out = [], open = {};
  for (const {source, slot, seq, status, position, quaternion} of receipts) {
    const run = open[slot];
    if (run && run.source === source && run.status === status && status !== 'anchored') { run.seq[1] = seq; run.count++; continue; }
    out.push(open[slot] = {source, slot, seq: [seq, seq], count: 1, status, ...(status === 'anchored' ? {position, quaternion} : {})});
  }
  return out;
}

// ---- the bridge ------------------------------------------------------------------------------------------------------------------
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
/** The commands and what each may be told; `ALWAYS` goes with any that acts. */
const COMMANDS = {observe: ['pointer'], act: ['events', 'maxS'], tipTo: ['hand', 'x', 'y', 'tolPx', 'maxS', 'maxPx'], feed: ['hand', 'key', 'until', 'maxS', 'maxMm'],
  stroke: ['hand', 'path', 'apply', 'feed', 'through', 'pxPerS', 'tolPx', 'maxS', 'maxPx'], hold: ['hand', 'keys', 'ms', 'through'], hands: ['rows', 'maxS'], cancel: [], end: []};
const ALWAYS = ['keep', 'keepMs', 'staleS'];
/** What an operator is told of a fault of this bridge. The fault itself is in the record. */
const FAULTS = {json: 'That command is not JSON.', window: 'The window did not answer (code window). What was held has been let go; look again.', picture: 'No picture could be taken (code picture). Look again.'};
/** How a bounded move may end and still have done what it was asked. Anything else is a stop, and the next step is decided on what is seen then. */
const REACHED = /^(done|reached|contact: |already )/;

/** Serve one operator until `end`, the session's time or `idleS` without a command. `h`: {js, send, mouse, capture, size: [w, h], over: () => boolean}:
 * `send` a trusted key or wheel event, `mouse` one of Electron's own mouse events, which keep the field's pointer capture as a hand's do. */
async function serve(h, {dir, record = dir + '-record', idleS = 900, display = null, play = null, driveS = LIMITS.driveS}) {
  const {js, send, mouse, capture, size: [width, height], over} = h, q = JSON.stringify, now = () => performance.now();
  for (const name of ['in', 'out', 'obs']) fs.mkdirSync(path.join(dir, name), {recursive: true});
  fs.mkdirSync(record, {recursive: true});
  // This process also carries every pose and command of the app, and the drive can take hundreds of ms: files are written beside it, one after the other in the order asked.
  // Little waits in memory, since a command is over only when its answer is written. A take whose files are lost, or that the drive leaves waiting, ends and says so.
  let writing = Promise.resolve(), broken; const lost = new Promise(resolve => { broken = resolve; });
  const unwritten = (why, error) => {
    if (report.unwritten) return;
    report.faults.push({fault: 'write', error: String(error?.stack ?? error).slice(0, 1200)});
    report.unwritten = report.ended = why; report.finished = false; halt(why); broken();
  };
  const later = job => {
    const slow = setTimeout(() => unwritten(`The drive left a file of this take waiting for ${driveS} s`, 'no answer from the drive'), driveS * 1000);
    const done = writing.then(job).finally(() => clearTimeout(slow));
    writing = done.catch(error => unwritten('A file of this take could not be written', error));
    return Promise.race([writing, lost]);
  };
  const file = (...parts) => path.join(dir, ...parts), put = (target, value) => { const body = JSON.stringify(value) + '\n'; return later(async () => { await fs.promises.writeFile(target + '.part', body); await fs.promises.rename(target + '.part', target); }); };
  const append = (target, row) => { const body = JSON.stringify(row) + '\n'; void later(() => fs.promises.appendFile(target, body)); };
  const note = row => append(path.join(record, 'operator-log.jsonl'), row);   // everything, for a reviewer
  const tell = row => append(file('operator-log.jsonl'), row);                // what the operator did and was shown
  /** An answer, or an error when none comes: a window that hangs must not hold a command, and with it a key, for ever. */
  const answered = (promise, ms, what) => { let timer; return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(Error(`no answer in ${ms} ms: ${what}`)), ms); })]).finally(() => clearTimeout(timer)); };
  const eyes = call => answered(js(`window.__operatorEyes.${call}`), 5000, call), picture = () => answered(capture(), 8000, 'capture'), clockNow = () => eyes('seconds()').catch(() => null);
  await js(`(${installEyes})()`);
  const report = {dir, record, idleS, display: {asked: display, seen: []}, startedAt: new Date().toISOString(), commands: {}, inputs: [], ended: null, finished: false, released: [], faults: []};
  const fault = (code, error, seq) => { const row = {fault: code, seq, at: new Date().toISOString(), error: String(error?.stack ?? error).slice(0, 1200)}; report.faults.push(row); note(row); return FAULTS[code]; };

  // --- the end of the command in hand: whatever ends it lets go at once, and nothing of it is sent after that ---
  let halted = null, deadline = Infinity, inHand = false, letting = null, streaming = false;
  const handSeq = new Map();   // the last seq the page has had of each source and hand
  const halt = reason => { if (halted === null) { halted = reason; far = went?.(); letting = letGo(); } };
  const check = () => {
    if (halted === null && over()) halt('the session time is over');
    if (halted === null && now() >= deadline) halt('time is up (maxS)');
    if (halted !== null) throw new Stopped(halted);
  };
  const pause = async until => { for (;;) { check(); const left = until - now(); if (left <= 0) return; await delay(Math.min(10, left)); } };

  // --- keys: each carries the moment it is let go, from the moment it goes down ---
  const down = new Map();   // name -> {timer, up}
  let pointer = {x: Math.round(width / 2), y: height - 5}, button = null, events = [], began = 0, notice = null;
  const powered = {left: -Infinity, right: -Infinity};   // when each hand last had power, from a key or a row of a hands file
  const carried = {left: -Infinity, right: -Infinity};   // when a row of a hands file last moved or closed each hand; what keys and the pointer move, the page knows
  const modifiers = less => (down.has('alt') && less !== 'alt' ? 1 : 0) + (down.has('shift') && less !== 'shift' ? 8 : 0);
  const dispatch = async (method, payload, row) => { const entry = {ms: Math.round(now() - began), ...row}; events.push(entry); await answered(send(method, payload), 1000, row.up ?? row.down ?? method); entry.ackMs = Math.round(now() - began); };
  const keyEvent = (name, isDown) => {
    const [code, value, vk] = KEYS[name];
    return dispatch('dispatchKeyEvent', {type: isDown ? 'keyDown' : 'keyUp', code, key: down.has('shift') && value.length === 1 ? value.toUpperCase() : value, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk,
      modifiers: modifiers(isDown ? undefined : name)}, {[isDown ? 'down' : 'up']: name});
  };
  /** Let a key go. It counts as down until the window has answered; an unanswered release is sent again, and a window that never answers ends the session. */
  const keyUp = name => {
    const entry = down.get(name);
    if (!entry) return Promise.resolve();
    clearTimeout(entry.timer);
    return entry.up ??= (async () => {
      for (let i = 0; i < 4; i++) {
        try { await keyEvent(name, false); if (POWER.includes(name)) for (const slot of entry.hands) powered[slot] = now(); down.delete(name); return; }
        catch (error) { fault('window', error); await delay(40); }
      }
      down.delete(name); report.ended ??= 'the window did not answer';
    })();
  };
  /** The moment a key is let go whatever else goes on: a command that waits, a picture being taken, an operator gone quiet. */
  const lease = (name, until, quiet) => {
    const entry = down.get(name);
    if (!entry || entry.up) return;
    clearTimeout(entry.timer);
    entry.timer = setTimeout(() => {
      const row = {auto: quiet ? 'keep timeout' : 'time of the key', at: new Date().toISOString(), released: [name]};
      void keyUp(name).then(async () => {
        if (!quiet) return;
        notice = [...notice ?? [], name]; report.released.push(row); tell(row); note({...row, app: await clockNow()});
      });
    }, Math.max(0, until - now()));
  };
  /** Renews the page's lease on what is down (installEyes, LEASE_MS). A lease that ran out ended the app's held input: the command stops there. */
  let beating = false;
  const beats = setInterval(async () => {
    if (beating || !down.size && !button) return;
    beating = true;
    try { if (await eyes('beat()')) { fault('window', Error('the lease on held input ran out')); halt('The window went without word from here and let go of everything'); } }
    catch { /* the page does not answer: its own lease ends what is held */ }
    finally { beating = false; }
  }, 250);
  const keyDown = async (name, until) => {
    check();
    // Power and a suction's hold belong to the hand that is selected as the key goes down. Not known: either.
    const hand = POWER.includes(name) || name === 'g' ? await eyes('hand()').catch(() => null) : null;
    check();
    down.set(name, {timer: null, up: null, hands: hand ? [hand] : ['left', 'right']});
    lease(name, until ?? deadline, false);
    await keyEvent(name, true);
    if (halted !== null) { await keyUp(name); check(); }
  };
  const tap = async name => { await keyDown(name, now() + 60); while (down.has(name)) await delay(5); };

  // --- the pointer ---
  const point = (type, x, y, extra = {}) => {
    pointer = {x, y};
    events.push({ms: Math.round(now() - began), mouse: {mouseMove: 'moved', mouseDown: 'pressed', mouseUp: 'released'}[type], x, y, ...(extra.button ? extra : {})});
    mouse({type, x, y, ...extra, modifiers: [...(down.has('shift') ? ['shift'] : []), ...(down.has('alt') ? ['alt'] : []), ...(button ? [button + 'ButtonDown'] : [])]});
  };
  const followPath = async (points, ms) => {
    const {length} = along(points, 0), from = now();
    for (;;) {
      check();
      const f = ms > 0 ? Math.min(1, (now() - from) / ms) : 1, [x, y] = along(points, f * length).at.map(Math.round);
      if (x !== pointer.x || y !== pointer.y) point('mouseMove', x, y);
      if (f >= 1) return;
      await delay(12);
    }
  };
  /** Over only when the page itself has the pointer on that very pixel, not on the one before it: what comes next (F, a press) goes by where the page has it. */
  const glide = async (to, ms = 150) => {
    await followPath([[pointer.x, pointer.y], to], Math.max(ms, Math.hypot(to[0] - pointer.x, to[1] - pointer.y) / LIMITS.pointerPxPerS * 1000));
    for (let from = now(), asked = from; ;) {
      const seen = await eyes('pointer()');
      check();
      if (seen && Math.abs(seen[0] - to[0]) < 1 && Math.abs(seen[1] - to[1]) < 1) return;
      if (now() - from > 1000) throw new Refused('The pointer did not arrive: the window has not seen it there');
      if (now() - asked > 100 || !seen && asked === from) { asked = now(); point('mouseMove', to[0], to[1]); }
      await delay(8);
    }
  };
  /** The button goes down only on what was meant: asked of the page at the pixel, right before. */
  const press = async (which, meant, clickCount = 1) => {
    const under = await eyes(`at(${pointer.x},${pointer.y})`);
    check();
    if (!meant(under)) throw new Refused('What was to be pressed is no longer under the pointer: nothing was pressed');
    button = which;
    point('mouseDown', pointer.x, pointer.y, {button: which, clickCount});
  };
  const release = (clickCount = 1) => { const which = button; button = null; if (which) point('mouseUp', pointer.x, pointer.y, {button: which, clickCount}); };
  const wheel = async ([x, y], deltaY) => { check(); pointer = {x, y}; await dispatch('dispatchMouseEvent', {type: 'mouseWheel', x, y, button: 'none', buttons: 0, modifiers: modifiers(), deltaX: 0, deltaY}, {mouse: 'wheel', x, y, deltaY}); };
  /** Power first, then motion and traction, a tilt or free-steering key last. A hold taken with G is the app's and stays; a suction's traction ends with its key. */
  const letGo = async (keep = []) => {
    const rank = name => POWER.includes(name) ? 0 : ['shift', 'alt'].includes(name) ? 2 : 1, list = [...down.keys()].filter(name => !keep.includes(name)).sort((a, b) => rank(a) - rank(b));
    release();
    if (streaming) await js(`window.__sandboxHandPlayer?.stop(${q(halted ?? 'let go')})`).catch(error => fault('window', error));   // both hands of a stream end where they are
    for (const name of list) await keyUp(name);
    return list;
  };
  /** Asks the page whether what was let go is up, and lets go again of what it still has down. */
  const confirm = async () => {
    for (let i = 0; i < 3; i++) {
      const held = await eyes('held()').catch(() => null);
      if (!held) return;
      const stuck = Object.keys(KEYS).filter(name => held.keys.includes(KEYS[name][0]) && !down.has(name));
      if (!stuck.length && (!held.buttons || button)) return;
      note({again: stuck, buttons: held.buttons, at: new Date().toISOString()});
      for (const name of stuck) await keyEvent(name, false).catch(error => fault('window', error));
      if (held.buttons && !button) point('mouseUp', pointer.x, pointer.y, {button: held.buttons === 2 ? 'right' : 'left', clickCount: 1});
      await delay(60);
    }
  };

  // --- what may be touched ---
  const within = ([x, y]) => { if (x < 0 || y < 0 || x >= width || y >= height) throw new Refused(`[${x}, ${y}] is outside the app window (${width} x ${height})`); };
  const judge = control => { const no = forbidden(control); if (no) throw new Refused(no); if (control?.off) throw new Refused('That control is greyed out'); };
  const judgePoint = async ([x, y]) => {
    within([x, y]);
    const {place, control} = await eyes(`at(${x},${y})`);
    judge(control);
    if (!control && !['field', 'panel', 'scan'].includes(place)) throw new Refused(`[${x}, ${y}] is neither the operative field, a scan pane nor the Sandbox panel`);
    return {place, control};
  };
  /** A drag that starts on the field stays on it, all the way. */
  const judgePath = async points => {
    const {length} = along(points, 0);
    for (let s = 0; ; s = Math.min(length, s + 30)) {
      const [x, y] = along(points, s).at.map(Math.round), {place, control} = await eyes(`at(${x},${y})`);
      if (place !== 'field' || control) throw new Refused(`[${x}, ${y}] is off the operative field: a drag of a tool or the view stays on it`);
      if (s >= length) return;
    }
  };
  const named = async (label, later = false) => {
    const rows = await eyes(`named(${q(label)})`);
    if (!rows.length) { if (later) return null; throw new Refused(`"${label}" is not on the screen, and the panel holds no such control`); }
    for (const row of rows) { const no = forbidden(row); if (no) throw new Refused(no); }
    if (rows.length > 1) throw new Refused(rows.every(row => row.region === 'card') ? `"${label}" is on both hand cards: say "${label} right hand" or "${label} left hand"` : `More than one control is labelled "${label}": click its place instead`);
    judge(rows[0]);
    return rows[0];
  };
  /** Turn the wheel over the panel until `where` finds its thing in sight, as a person looks for it. */
  const seek = async (where, label) => {
    let row = await where();
    for (let i = 0; !row.seen; i++) {
      if (down.size) throw new Refused(`"${label}" is out of sight, and ${[...down.keys()].join(', ')} is held: let go first`);
      if (!row.turn || i >= 60) throw new Refused(`"${label}" is not on the screen, and turning the wheel over the panel did not bring it up`);
      await glide(row.turn.at, 60);
      await wheel(row.turn.at, row.turn.by);
      // The list glides for a moment after a turn: look again when it stands.
      for (let last = null, same = 0, until = now() + 700; same < 2 && now() < until;) { await delay(30); check(); const at = await eyes('scrolled()'); same = at === last ? same + 1 : 0; last = at; }
      row = await where();
    }
    return row;
  };
  const reach = label => seek(() => named(label), label);
  const judgeNumber = row => { if (row && (row.tag !== 'input' || row.type !== 'number')) throw new Refused('That is not a number to set'); };
  const clickAt = async (at, meant, count = 1) => { await glide(at, 120); await press('left', meant, count); try { await pause(now() + 50); } finally { release(count); } };
  const clickLabel = async label => { const row = await reach(label); await clickAt(row.at, under => under.control?.id === row.id); return row; };
  /** The card of a hand in sight before the hand acts: a refusal that is out of sight cannot stop it. */
  const showCard = async slot => {
    const row = await eyes(`cardOf(${q(slot)})`);
    if (!row || row.seen) return;
    const back = [pointer.x, pointer.y];
    await seek(() => eyes(`cardOf(${q(slot)})`), slot + ' hand');
    await glide(back, 80);
  };
  /** The keys that steer go to the field only while the keyboard is on it. */
  const judgeKey = async name => {
    const {place, control} = await eyes('keyboard()');
    if (place === 'control') {
      if (['space', 'enter'].includes(name)) judge(control);
      if (control?.tag !== 'button') throw new Refused('The keyboard is in a setting: click a hand card or the field first');
    }
    if (place !== 'field' && STEERS.has(name)) throw new Refused('The keyboard is not on the field: click a hand card first');
    if (name === 'k' && !await eyes('paused()')) throw new Refused('The world keeps running at 1x during a take: no Pause.');
    if (name === 'tab' && down.has('shift')) throw new Refused('Shift+Tab leaves the field: click the other hand card instead');
  };

  // --- watching the words while anything goes on ---
  let words = null, ours = {}, went = null, far;   // `went`: how far the command in hand has got; `far`: what it said as it was cut short
  const tenths = ms => Math.round(ms / 100) / 10;
  const look = async () => {
    const seen = await eyes('look()'), on = [...POWER, 'g'].flatMap(name => down.get(name)?.hands ?? []);
    const moved = [...seen.moved ?? [], ...['left', 'right'].filter(slot => now() - carried[slot] < MOVED_TAIL_MS)];
    const why = trouble(words, {...seen, moved}, {...ours, power: ['left', 'right'].filter(slot => on.includes(slot) || now() - powered[slot] < POWER_TAIL_MS)});
    // A line that is out of sight for a moment is not a new one when it is back.
    words = {...seen, hands: {...words?.hands, ...seen.hands}};
    if (why) halt(why);
    check();
    return seen;
  };
  /** A grasp or an extraction goes on after the key or the last row that began it. The picture is of its outcome, unless that takes longer than SETTLE_MS: then
   * the card still names the stroke. Nothing is sent meanwhile, and whatever ends a command ends this. */
  const grasped = async () => {
    const from = now(), until = from + SETTLE_MS;
    if (!down.size) deadline = Math.max(deadline, until + 500);
    for (let quiet = 0; (quiet < 3 || now() - from < 400) && now() < Math.min(until, deadline - 200);) { await delay(60); quiet = Object.values((await look()).hands).some(hand => linesOf(hand, 'progress').length) ? 0 : quiet + 1; }
  };
  const run = async ({events: list, maxS, keep}) => {
    const plan = compile(list, {maxS, held: down.keys()}), stray = keep.filter(name => !plan.down.includes(name));
    if (stray.length) throw new Refused(`keep names ${stray.join(', ')}, which this timeline does not leave down`);
    // Everything that can be judged now is judged before the first input.
    let onField = false, opened = false, changed = false;   // `opened`: a click may bring the control of a later event into being (a settings list opened)
    for (const op of plan.ops) {
      if (changed && !(op.op === 'key' && !op.down)) throw new Refused(`${changed} changes a tool: ${LAST}`);
      if (op.to) within(op.to);
      for (const p of op.points ?? []) within(p);
      let control = null;
      if (op.op === 'click' && Array.isArray(op.target) || op.op === 'press' || op.op === 'wheel') { const spot = await judgePoint(op.target ?? op.to); if (op.op === 'press') { onField = spot.place === 'field'; if (spot.place === 'scan') throw new Refused('A scan pane takes a click for its crosshair, and the wheel: no drag'); } if (op.op === 'click') control = spot.control; }
      if (op.op === 'path' && onField) await judgePath(op.points);
      if (op.op === 'click' && typeof op.target === 'string') control = await named(op.target, opened);
      if (op.op === 'set') judgeNumber(await named(op.label, opened));
      changed ||= changesTool(control);
      opened ||= op.op === 'click';
    }
    const acts = plan.ops.some(op => op.op === 'key' && op.down || op.op === 'path');
    if (acts) await showCard(await eyes('hand()'));
    await look();
    const from = now(), reached = {event: 0, key: null};
    went = () => {
      const {event, key} = reached, at = now();
      return {heldS: tenths(at - from), ofS: tenths(plan.lengthMs), event: event + 1, events: list.length, ...(key ? {key: {name: key.name, heldS: tenths(Math.min(key.ms, at - key.from)), ofS: tenths(key.ms)}} : {})};
    };
    let late = 0, lane = Promise.resolve(), clicked = null, settle = false, bring = null, withdraw = null;   // `late`: a click that had to scroll moves what follows it by as much
    const watching = {on: true}, watcher = (async () => { while (watching.on && halted === null) { await look().catch(error => { if (!(error instanceof Stopped)) { fault('window', error); halt(FAULTS.window); } }); await delay(45); } })();
    // The pointer hand works beside the keys: its events follow one another, and a key goes down or up on time meanwhile.
    let failed = null;
    const pointing = step => { lane = lane.then(async () => { check(); await step(); }).catch(error => { failed ??= error; halt(error instanceof Refused ? error.message : error instanceof Stopped ? halted : FAULTS.window); }); };
    const consequence = control => {   // a click on a control, once it is known which
      const what = changesTool(control);
      if (what) { ours.tool = ours.hold = true; settle = true; [bring, withdraw] = ['bring', 'withdraw'].map(word => new RegExp(`^${word} (left|right)`, 'i').exec(control.label)?.[1].toLowerCase() ?? null); }
    };
    try {
      for (const op of plan.ops) {
        if (op.op === 'key' && !op.down && op.timed) continue;   // its time runs from its own press
        await pause(from + op.at + late);
        // What follows the pointer waits until it has arrived, been seen there and done its part; a key with its own `t` goes beside a movement, but F goes by the pointer.
        if (clicked && ['key', 'click', 'set'].includes(op.op) || op.op === 'key' && (!op.own || op.after || op.key === 'f')) { await lane; clicked = null; await pause(from + op.at + late); }
        if (op.event !== reached.event) { reached.event = op.event; reached.key = null; }
        if (op.op === 'key' && !op.down) await keyUp(op.key);
        else if (op.op === 'key') {
          await judgeKey(op.key);
          if (op.key === 'escape') ours.stop = true;
          if (['g', 'x', 'l'].includes(op.key)) ours.hold = true;
          if (CHANGES.has(op.key)) { ours.tool = ours.hold = true; settle = true; if (op.key === 'f') bring = await eyes('hand()'); }
          if (op.ms > 100) reached.key = {name: op.key, ms: op.ms, from: now()};
          await keyDown(op.key, op.ms === undefined ? undefined : now() + op.ms + op.slack);
        } else if (op.op === 'glide') pointing(async () => { await glide(op.to, op.ms); late = Math.max(late, now() - from - op.at - op.ms); });
        else if (op.op === 'path') pointing(async () => { await followPath(op.points, op.ms); late = Math.max(late, now() - from - op.at - op.ms); });
        else if (op.op === 'press') pointing(async () => { await glide(op.to, 40); const {place, control} = await judgePoint(op.to); await press(op.button, under => under.place === place && under.control?.id === control?.id); });
        else if (op.op === 'release') pointing(async () => release());
        else if (op.op === 'wheel') pointing(async () => { await glide(op.to, 0); await judgePoint(op.to); await wheel(op.to, -100 * op.notch); });
        else {
          pointing(async () => {
            if (op.op === 'set') { await setNumber(op); late = Math.max(late, now() - from - op.at - 800); return; }
            let row;
            if (typeof op.target === 'string') row = await reach(op.target);
            else { await glide(op.target, 120); const {place, control} = await judgePoint(op.target); row = {...control, at: op.target, place}; }
            consequence(row);
            await clickAt(row.at, under => under.control?.id === row.id && (!row.place || under.place === row.place));
            late = Math.max(late, now() - from - op.at - 250);
          });
          clicked = lane;
        }
      }
      await lane;
      if (failed) throw failed;
      await pause(from + plan.lengthMs + late);
      for (const name of [...down.keys()]) if (!plan.down.includes(name)) while (down.has(name)) await pause(now() + 5);
      // A change of tool is over when its card says so and the tool has come to rest: a Withdraw carries it for seconds with no word of progress.
      if (settle) {
        // The card of a hand that is not selected has no depth words, so the tools as they are drawn are watched as well, and a Withdraw is waited for by its state.
        if (withdraw && !down.size) deadline = Math.max(deadline, now() + WITHDRAW_MS);
        for (let quiet = 0, since = now(), then = null; quiet < 3 || now() - since < 500 || withdraw && !/^withdrawn/i.test(words.hands[withdraw]?.state ?? 'withdrawn');) {
          await pause(now() + 80);
          const {hands, where = {}} = await look(), rest = Object.entries(hands).map(([slot, hand]) => [hand.state, ...where[slot] ?? [], ...linesOf(hand, 'depth').map(text => parseFloat(/[\d.]+(?= mm)/.exec(text)?.[0]))]);
          const moved = !then || rest.some((row, i) => row.length !== then[i]?.length || row.some((v, k) => typeof v === 'number' ? Math.abs(v - then[i][k]) > .25 : v !== then[i][k]));
          then = rest;
          quiet = moved || Object.values(hands).some(hand => linesOf(hand, 'progress').length) ? 0 : quiet + 1;
        }
        // The same refusal once more is no new line on the card. A Bring that went through would have taken its place.
        const again = bring && words.hands[bring]?.lines.find(l => l.refused && l.kind === 'effect');
        if (again) { halt(`refused (${bring} hand): ${again.text}`); check(); }
      }
      if (!settle && plan.ops.some(op => op.op === 'key' && op.down && ['g', 'x'].includes(op.key))) await grasped();
      return {ended: 'done'};
    } catch (error) { halt(error instanceof Refused || error instanceof Stopped ? error.message : FAULTS.window); throw failed ?? error; }
    finally {
      await lane;
      watching.on = false;
      if (halted !== null) {
        await letting;
        // Bring is a finite move. Unlike steering, it survives key-up and mouse-up.
        // Cancel through the same control the operator uses, before taking the next picture.
        if (bring && events.some(e => e.down === 'f' || e.mouse === 'pressed')) {
          down.set('escape', {timer: null, up: null, hands: []});
          try { await keyEvent('escape', true); }
          finally { await keyUp('escape'); }
        }
      }
      await watcher;
    }
  };
  /** Type a number where a person would: the setting clicked three times, the digits, and read back. */
  const setNumber = async ({label, value}) => {
    const row = await reach(label), text = String(value);
    judgeNumber(row);
    await glide(row.at, 80);
    for (const count of [1, 2, 3]) { await press('left', under => under.control?.id === row.id, count); release(count); await delay(15); }
    for (const c of text) {
      if ((await eyes('keyboard()')).control?.id !== row.id) throw new Refused(`The keyboard did not go to "${label}": the number was not typed`);
      check();
      await dispatch('dispatchKeyEvent', {type: 'keyDown', key: c, text: c}, {type: c}); await dispatch('dispatchKeyEvent', {type: 'keyUp', key: c}, {typed: c});
    }
    await delay(60);
    const got = (await named(label)).value;
    if (Number(got) !== value) throw new Refused(`"${label}" did not take ${text}: it reads ${got}`);
    await clickLabel(await eyes('hand()') + ' hand');   // the keyboard back to the field
  };

  // --- bounded moves: each goes by the words in sight and the tip in sight, nothing else ---
  const takeHand = async (slot, sight) => {
    if (!['left', 'right'].includes(slot)) throw new Refused('hand is left or right');
    await showCard(slot);
    let row = await look();
    if (row.mode && !/^operate$/i.test(row.mode)) throw new Refused('Navigate is on: press M or click Operate first');
    if (await eyes('hand()') !== slot || (await eyes('keyboard()')).place !== 'field') {
      if (await eyes('hand()') !== slot && (await eyes('keyboard()')).place === 'field' && !down.has('shift')) await tap('tab');
      else await clickLabel(slot + ' hand');
      for (const until = now() + 1500; (await eyes('hand()') !== slot || (await eyes('keyboard()')).place !== 'field') && now() < until;) await delay(40);
      if (await eyes('hand()') !== slot || (await eyes('keyboard()')).place !== 'field') throw new Refused(`The ${slot} hand could not be taken`);
      row = await look();
    }
    if (!row.hands[slot]) throw new Refused(`The card of the ${slot} hand is not in sight, so a refusal could not be seen`);
    if (sight && !row.tips[slot]) throw new Refused(`The tip of the ${slot} tool is not in sight: ${sight}`);
    return {...row, ...row.hands[slot]};
  };
  const free = keys => { const taken = keys.filter(name => down.has(name)); if (taken.length) throw new Refused(`${taken.join(', ')} is already down: one key is held by one hand only`); };
  /** Watch a move until `step` or the words end it. `step(row, p)` answers why it is over, or null. */
  const watch = async (slot, start, until, step, {sight = true, ...options} = {}) => {
    for (;;) {
      if (now() >= until) return 'timed out';
      const seen = await look(), row = {...seen, ...seen.hands[slot], lines: seen.hands[slot]?.lines ?? []}, p = seen.tips[slot], why = interruption(start, row, options);
      if (why) return why;
      if (!seen.hands[slot]) return 'the card of the hand went out of sight';
      if (sight && !p) return 'the tip went out of sight';
      const ended = await step(row, p);
      if (ended) return ended;
      await delay(35);
    }
  };
  const px = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const moves = {
    /** Two hands from a file, played in the page on the page's own clock. The operator does not look meanwhile; the bridge does, as during any other command. */
    async hands({rows, maxS = LIMITS.hardS, keep}, row) {
      handRows(rows, handSeq);
      const seconds = rows.at(-1).tMs / 1000;
      if (seconds > maxS) throw new Refused(`The file lasts ${seconds.toFixed(1)} s and maxS is ${maxS} (at most ${LIMITS.handsS})`);
      if (down.size || keep.length) throw new Refused('No key is held or kept while a hands file plays');
      for (const slot of new Set(rows.map(r => r.slot))) if (!/^inserted/i.test(words.hands[slot]?.state ?? '')) throw new Refused(`The ${slot} hand is not in the field: Bring it first`);
      const player = (play ?? (() => { try { return require('./sandbox-hand-stream.cjs').play; } catch { throw new Refused('This build plays no hands files'); } })()).toString();
      const from = now(), acted = rows.filter(r => r.action), near = list => { const t = now() - from; return list.some(r => r.tMs < t + 200 && t - r.tMs < 3000); };
      const pose = r => q([r.position, r.quaternion, r.jawOpeningMm]), before = {}, moving = rows.filter(r => { const last = before[r.slot], is = r.position && pose(r); if (is) before[r.slot] = is; return is && last && is !== last; });
      const mark = (list, when) => { const t = now() - from; for (const r of list) if (r.tMs < t + 200) when[r.slot] = Math.max(when[r.slot], Math.min(now(), from + r.tMs)); };
      const active = rows.filter(r => r.active);
      went = () => ({heldS: tenths(now() - from), ofS: tenths(rows.at(-1).tMs)});
      let record = null, lost = null;
      events.push({ms: Math.round(from - began), stream: rows.length}); streaming = true;
      const played = js(`(${player})(${q(rows)})`).then(value => { record = value; }, error => { lost = error; });
      const beat = setInterval(() => { js('window.__sandboxHandPlayer?.beat()').catch(() => {}); }, 250);
      try {
        while (!record && !lost) { ours.hold = near(acted); mark(active, powered); mark(moving, carried); await look(); await Promise.race([played, delay(45)]); }
      } finally {
        // However it ends, both hands have ended before anything else is done, and what was played is on record.
        if (!record && !lost) { await letting; await answered(played, 3000, 'the end of a hands file').catch(error => fault('window', error)); }
        clearInterval(beat); streaming = false;
        const sent = record?.dispatched ?? [], looked = (now() - from) / 1000;
        for (const d of sent) { const key = d.source + ' ' + d.slot; handSeq.set(key, Math.max(handSeq.get(key) ?? 0, d.seq)); report.inputs.push({command: seq, at: d.inputAt, type: 'hand sample', slot: d.slot, source: d.source, seq: d.seq, automatic: !!d.automatic}); }
        if (!record) for (const r of rows) { const key = r.source + ' ' + r.slot; handSeq.set(key, Math.max(handSeq.get(key) ?? 0, r.seq + 1)); }   // not known how far it came
        row.played = {rows: rows.length, sent: sent.filter(d => !d.automatic).length, seconds: +looked.toFixed(1), operatorLooked: false, note: 'played from a file: the operator saw nothing between the picture it was decided on and the one after it'};
        row.receipts = handReceipts(record?.receipts ?? []);
        if (record?.skipped?.length) row.played.skippedUntilTake = record.skipped.length;
        note({hands: seq, record, ...(lost ? {error: String(lost?.stack ?? lost)} : {})});
      }
      if (lost) throw lost;
      const {stopped} = record, r = stopped?.receipt;
      if (!stopped && acted.length) await grasped();
      return {ended: stopped ? `the page ended it: ${stopped.reason}${r ? ` (${r.slot} hand, seq ${r.seq})` : ''}` : 'done'};
    },
    async tipTo({hand, x, y, tolPx = 4, maxS = LIMITS.moveS, maxPx = LIMITS.maxPx}) {
      const goal = pointOf([x, y], 'x, y'); within(goal); number(tolPx, 'tolPx', 2, 60); number(maxS, 'maxS', .2, LIMITS.hardS); number(maxPx, 'maxPx', 5, LIMITS.hardPx);
      free(['left', 'right', 'up', 'down']);
      const start = await takeHand(hand, 'steer it with act, or change the view'), until = now() + maxS * 1000, first = start.tips[hand];
      if (px(first, goal) > maxPx) throw new Refused(`That is ${Math.round(px(first, goal))} px away; the travel limit is ${maxPx} px (maxPx, at most ${LIMITS.hardPx})`);
      let p = first, travelled = 0, speed = 20, idle = 0, ended = null, legs = 0;
      went = () => ({offPx: Math.round(px(p, goal)), travelledPx: Math.round(travelled)});
      while (!ended) {
        const leg = arrowLeg(goal[0] - p[0], goal[1] - p[1], speed, tolPx, legs ? 2500 : 250);
        if (px(p, goal) <= tolPx || !leg.length) { ended = px(p, goal) <= tolPx * 1.5 ? 'reached' : 'as near as the arrow keys bring it'; break; }
        if (idle >= 3) { ended = 'no progress'; break; }
        const from = now(), begin = p, longest = Math.max(...leg.map(l => l.ms));
        for (const l of leg) await keyDown(l.key, now() + l.ms);
        // Down for their times, then until the drawn tip stands still.
        let still = 0;
        ended = await watch(hand, start, until, async (_, at) => {
          travelled += px(at, p);
          still = px(at, p) < 1 ? still + 1 : 0;
          p = at;
          if (travelled > maxPx * 1.5) return 'travel limit';
          return now() - from > longest + 90 && still >= 3 ? 'still' : null;
        }, {contact: true});
        await letGo();
        if (ended === 'still') ended = null;
        const moved = px(p, begin);
        if (moved > 1) { idle = 0; speed = Math.max(3, Math.min(400, moved / longest * 1000)); } else idle++;
        legs++;
      }
      return {ended, offPx: Math.round(px(p, goal)), travelledPx: Math.round(travelled), presses: legs};
    },
    async feed({hand, key: name = 'W', until: goal = 'touch', maxS = LIMITS.moveS, maxMm = LIMITS.feedMm}) {
      const which = keyName(name);
      if (!['w', 's'].includes(which)) throw new Refused('feed holds W or S');
      if (!['touch', 'stop', 'none'].includes(goal)) throw new Refused('until is touch, stop or none');
      number(maxS, 'maxS', .1, LIMITS.hardS); number(maxMm, 'maxMm', .2, LIMITS.hardMm);
      free([which]);
      const start = await takeHand(hand, which === 'w' ? 'feeding it in would be blind; act does it if you mean to' : ''), wanted = {touch: 1, stop: 2, none: 9}[goal];
      if (contactOf(start) >= wanted) return {ended: 'already ' + (stopWords(start)[0] ?? 'touching')};
      if (goal !== 'none' && !live(start).join('')) throw new Refused('No depth words are in sight to say when it touches');
      const from = now(), limitS = Math.min(maxS, maxMm / LIMITS.steerMmPerS);
      let said = '', saidAt = from, p0 = null;
      went = () => ({heldS: tenths(now() - from), ofS: tenths(limitS * 1000)});
      await keyDown(which, from + limitS * 1000);
      const ended = await watch(hand, start, from + limitS * 1000, async (row, p) => {
        const met = touched(start, row, wanted);
        if (met) return met;
        // Neither the depth words nor the drawn tip changing for a while: nothing is being fed.
        const now_ = JSON.stringify(live(row));
        if (now_ !== said || p && p0 && px(p, p0) > 1.5 || !p0) { said = now_; p0 = p ?? [0, 0]; saidAt = now(); }
        return now() - saidAt > 2500 ? 'no progress' : null;
      }, {sight: false});
      await keyUp(which);
      return {ended: ended === 'timed out' && goal === 'none' ? 'done' : ended === 'timed out' && limitS < maxS ? 'travel limit' : ended, heldS: Math.round((now() - from) / 100) / 10};
    },
    async stroke({hand, path: points, apply, feed, through, pxPerS = LIMITS.strokePxPerS, tolPx = 6, maxS = LIMITS.actS, maxPx = LIMITS.maxPx}) {
      apply = yes(apply, 'apply'); feed = yes(feed, 'feed'); through = yes(through, 'through');
      if (!Array.isArray(points) || !points.length || points.length > 8) throw new Refused('path is 1 to 8 points');
      points = points.map(p => pointOf(p, 'a point of path')); points.forEach(within);
      number(pxPerS, 'pxPerS', 2, 120); number(tolPx, 'tolPx', 2, 60); number(maxS, 'maxS', .2, LIMITS.hardS); number(maxPx, 'maxPx', 5, LIMITS.hardPx);
      free([...(apply ? ['space'] : []), ...(feed ? ['w'] : [])]);
      const start = await takeHand(hand, 'carry it with a drag of act instead'), first = start.tips[hand];
      const way = [first, ...points], {length} = along(way, 0), until = now() + maxS * 1000;
      if (length > maxPx) throw new Refused(`That path is ${Math.round(length)} px long; the travel limit is ${maxPx} px (maxPx, at most ${LIMITS.hardPx})`);
      await judgePath(way);
      await glide(first, 120);
      await press('left', under => under.place === 'field' && !under.control);
      if (feed) await keyDown('w', until);
      if (apply) await keyDown('space', until);
      // The pointer goes on along the path only while the drawn tip keeps up with it: a tool that is held up is not pulled ahead of.
      let s = 0, last = now(), movedAt = last, p = first, travelled = 0;
      went = () => ({offPx: Math.round(px(p, way.at(-1))), travelledPx: Math.round(travelled), ofPx: Math.round(length)});
      const ended = await watch(hand, start, until, async (_, at) => {
        const t = now(), goal = along(way, s).at;
        travelled += px(at, p);
        if (px(at, p) >= 1) movedAt = t;
        p = at;
        if (travelled > maxPx * 1.5) return 'travel limit';
        if (s >= length && px(at, way.at(-1)) <= tolPx) return 'reached';
        if (t - movedAt > 1200) return s >= length ? 'stopped short of the end' : 'no progress';
        if (px(at, goal) < 14 && s < length) {
          s = Math.min(length, s + pxPerS * Math.min(.2, (t - last) / 1000));
          const [gx, gy] = along(way, s).at.map(Math.round);
          if (gx !== pointer.x || gy !== pointer.y) point('mouseMove', gx, gy);
        }
        last = t;
        return null;
      }, {contact: !through, stop: !through});
      await letGo();
      return {ended, offPx: Math.round(px(p, way.at(-1))), travelledPx: Math.round(travelled), ofPx: Math.round(length)};
    },
    async hold({hand, keys, ms, through, keep}) {
      through = yes(through, 'through');
      if (!Array.isArray(keys) || !keys.length || keys.length > 4) throw new Refused('keys is a list of 1 to 4 keys');
      const names = keys.map(keyName), power = names.some(name => POWER.includes(name));
      if (names.some(name => !HOLDS.has(name))) throw new Refused(`Only ${[...HOLDS].join(' ')} can be held`);
      number(ms, 'ms', 50, LIMITS.hardS * 1000); free(names);
      const start = await takeHand(hand, power ? 'power on it would be blind; act does it if you mean to' : ''), from = now();
      if (names.includes('g')) ours.hold = true;
      went = () => ({heldS: tenths(now() - from), ofS: tenths(ms)});
      for (const name of names) await keyDown(name, keep.includes(name) ? undefined : from + ms);
      const ended = await watch(hand, start, from + ms, async () => null, {sight: power, contact: !through, stop: !through});
      for (const name of names) if (!keep.includes(name)) await keyUp(name);
      return {ended: ended === 'timed out' ? 'done' : ended, heldS: Math.round((now() - from) / 100) / 10};
    },
  };

  // --- observations ---
  const painter = new Worker(__filename, {workerData: {pictures: true}}), painting = new Map();
  painter.on('message', ({id, ...done}) => { const {resolve, reject} = painting.get(id); painting.delete(id); if (done.error) reject(new Error(done.error)); else resolve(done); });
  painter.on('error', error => { for (const {reject} of painting.values()) reject(error); painting.clear(); });
  const given = new Set(), seen = new Map(), costs = [];
  let newest = null, paints = 0, lastField = null;
  const paneBox = (pane, w, tall) => { const [l, t, r, b] = pane ?? [0, 0, width, height], scale = w / width; return [Math.max(0, l * scale), Math.max(0, t * scale), Math.min(w, r * scale), Math.min(tall, b * scale)].map(Math.round); };
  const observe = async seq => {
    const id = seq + Array.from({length: 2}, () => 'bcdfghjkmnpqrstvwxz'[randomInt(19)]).join(''), wall = Date.now(), t = {wall: new Date(wall).toISOString()}, t0 = now();
    const raw = await eyes('screen()'), before = await eyes('serial()'), ageBefore = await eyes('sinceNew()'), t1 = now();
    const mark = shown => { if (report.display.seen.at(-1)?.display !== shown) report.display.seen.push({display: shown ?? null, from: seq, at: t.wall}); };
    const other = shown => display && shown !== display && {id, t, withheld: shown === 'withheld' ?
      'This start has no prepared brain surface, so the window covers its field: no picture. It takes a start with a prepared brain surface' :
      `This take is ${display}, and the window shows another display of tissue labels: no picture until it is back`};
    mark(raw.screen.display);
    if (other(raw.screen.display)) return {shown: other(raw.screen.display), hidden: {}};
    const image = await picture(), t2 = now(), ageAfter = await eyes('sinceNew()'), t2b = now(), after = await eyes('serial()'), tips = await eyes('tips()'), shownAfter = await eyes('display()');
    mark(shownAfter);
    if (other(shownAfter)) return {shown: other(shownAfter), hidden: {}};
    const {width: w, height: tall} = image.getSize(), names = {app: file('obs', id + '-app.png'), field: file('obs', id + '-field.png')};
    if (!w || !tall) throw Error('an empty capture');
    const box = paneBox(raw.screen.pane, w, tall), bits = image.toBitmap(), key = ++paints, grid = cells(bits, w, box);
    const done = new Promise((resolve, reject) => painting.set(key, {resolve, reject}));
    painter.postMessage({id: key, bits, stride: w, files: [{name: names.app, box: [0, 0, w, tall], shrink: w / width}, {name: names.field, box}]});
    const t3 = now(), {encodeMs, writeMs, sha256} = await answered(done, driveS * 1000, 'the picture files');
    // A tip is given only where the frame before the picture and the one after it agree.
    const drawn = Object.fromEntries(Object.entries(raw.look.tips).map(([slot, at]) => [slot, at && tips[slot] && px(at, tips[slot]) <= 3 ? {tip: at} : null]));
    const buttons = raw.controls.filter(c => !forbidden(c.judged)).map(({label, at, pressed, off}) => ({label, at, ...(pressed ? {pressed} : {}), ...(off ? {off} : {})}));
    const cost = Object.fromEntries(Object.entries({readMs: t1 - t0, captureMs: t2 - t1, copyMs: t3 - t2, encodeMs, writeMs, wall}).map(([name, value]) => [name, Math.round(value)]));
    costs.push(cost);
    // A newer moment drawn while the picture was taken may be on it or not: then the age is the most it can be.
    const age = ageBefore === null || ageAfter === null ? null : ageAfter < ageBefore ? ageBefore + t2 - t1 : ageAfter - (t2b - t2);
    const same = sha256[1] === lastField; lastField = sha256[1];
    const shown = expose({id, ...names, samePicture: same, ...(age === null ? {} : {pictureAgeMs: Math.max(0, Math.round(age))}), fieldScale: w / width, t: {...raw.t, ...t}, screen: {...raw.screen, buttons}, drawn});
    newest = id;
    given.add(id);
    seen.set(id, {wall, look: raw.look, grid, pane: raw.screen.pane});
    if (seen.size > 20) seen.delete(seen.keys().next().value);
    return {shown, hidden: {frame: {before, after}, cost, sha256}};
  };
  /** Why a command decided on observation `on` is not sent now, or null: another picture since, too old, or a field that no longer looks like it. */
  const stale = async (on, received, staleS) => {
    const base = seen.get(on);
    if (!base && given.has(on)) return 'that picture is long past. Nothing was sent; decide on the new picture.';
    if (!base) throw new Refused('Say which observation this was decided on (--on, the "id" of the last one you looked at)');
    const reasons = [], age = (received - base.wall) / 1000;
    if (on !== newest) reasons.push('there is a newer picture');
    if (age > staleS) reasons.push(`that picture is ${age.toFixed(0)} s old (staleS ${staleS})`);
    const look_ = await eyes('look()');
    reasons.push(...changedSince(base.look, look_));
    if (!reasons.length) {
      const image = await picture(), {width: w, height: tall} = image.getSize(), part = unlike(base.grid, cells(image.toBitmap(), w, paneBox(base.pane, w, tall)));
      if (part >= LIMITS.sinceLook) reasons.push(`the field looks different (${Math.round(part * 100)} % of it)`);
    }
    words = look_;
    return reasons.length ? reasons.join('; ') + '. Nothing was sent; decide on the new picture.' : null;
  };

  // --- the spool: commands in the order of their names, a cancel at once, whatever is in front of it ---
  const queue = [], taken = new Set();
  let serving = true;
  const spool = (async () => {
    while (serving) {
      const names = (await fs.promises.readdir(file('in')).catch(() => [])).filter(name => /^[^.].*\.json$/.test(name) && !taken.has(name)).sort((a, b) => a.localeCompare(b, 'en', {numeric: true}));
      for (const name of names) {
        taken.add(name);
        let command;
        try { command = JSON.parse(await fs.promises.readFile(file('in', name), 'utf8')); } catch (error) { command = {cmd: null, bad: fault('json', error)}; }
        if (command?.cmd === 'cancel') { for (const row of queue) row.cancelled = true; if (inHand) halt('cancelled'); else letting = letGo(); }
        queue.push({name, command: command ?? {}, received: Date.now()});
      }
      await delay(30);
    }
  })();

  // --- the loop ---
  let seq = 0, lastAt = Date.now(), finishedAt = null;
  await put(file('ready.json'), {at: new Date().toISOString(), window: [width, height], idleS});
  try {
    while (!report.ended) {
      if (over()) { report.ended = 'the session time is over'; break; }
      if (Date.now() - lastAt > idleS * 1000) { report.ended = `no command for ${idleS} s`; break; }
      const next = queue.shift();
      if (!next) { await delay(15); continue; }
      const {name, command, received} = next, {cmd} = command, args = command.args ?? {};
      seq++; lastAt = Date.now();
      events = []; began = now(); halted = null; letting = null; deadline = Infinity; ours = {}; went = null; far = undefined;
      const base = seen.get(command.on), row = {seq, cmd: cmd ?? null, on: command.on ?? null, observed: base ? [`obs/${command.on}-app.png`, `obs/${command.on}-field.png`] : null, observationAgeS: base ? (received - base.wall) / 1000 : null,
        why: command.why ?? null, command: args, received: new Date(received).toISOString()};
      const hidden = {file: name, sent: command.sent ?? null, decisionS: finishedAt === null ? null : (received - finishedAt) / 1000, appReceived: await clockNow(), appStarted: null, appFinished: null};
      let result, keep = [];
      inHand = true;
      try {
        if (!Object.hasOwn(COMMANDS, cmd ?? '')) throw new Refused(command.bad ?? `There is no such command. Commands: ${Object.keys(COMMANDS).join(' ')}`);
        const unknown = Object.keys(args).find(key => !COMMANDS[cmd].includes(key) && !(ALWAYS.includes(key) && cmd in moves || ALWAYS.includes(key) && cmd === 'act'));
        if (unknown) throw new Refused(`${cmd} has no such setting; it has ${COMMANDS[cmd].join(', ') || 'none'}`);
        if (next.cancelled && cmd !== 'cancel') result = {status: 'cancelled', ended: 'a cancel came after it: nothing was sent'};
        else if (cmd === 'cancel') { await letting; await letGo(); result = {status: 'done', ended: 'everything held by hand is let go'}; }
        else if (cmd === 'end') { report.ended = 'the operator ended it'; report.finished = true; result = {status: 'done', ended: report.ended}; }
        else if (cmd === 'observe') {
          // Only a look: it neither presses nor renews anything. What is kept down still goes at its own time.
          if (args.pointer) { const to = pointOf(args.pointer, 'pointer'); within(to); await glide(to); }
          keep = [...down.keys()];
          result = {status: 'done', ended: 'done'};
        } else {
          if (display && await eyes('display()') !== display) throw new Refused(`This take is ${display}, and the window shows another display of tissue labels: nothing is sent until it is back`);
          keep = (Array.isArray(args.keep ?? []) ? args.keep ?? [] : [args.keep]).map(keyName);
          if (keep.some(key => !HOLDS.has(key))) throw new Refused(`Only ${[...HOLDS].join(' ')} can be kept down`);
          number(args.keepMs ?? LIMITS.keepMs, 'keepMs', 100, LIMITS.hardKeepMs);
          // Escape by itself is a stop, as a cancel is: it does not wait for a picture of what is still moving.
          const stop = cmd === 'act' && Array.isArray(args.events) && args.events.length === 1 && Object.keys(args.events[0] ?? {}).join() === 'key' && String(args.events[0].key).toLowerCase() === 'escape';
          if (stop) words = await eyes('look()');
          const old = stop ? null : await stale(command.on, received, number(args.staleS ?? LIMITS.staleS, 'staleS', 1, LIMITS.hardStaleS));
          if (old) result = {status: 'STALE', ended: old};
          else {
            row.started = new Date().toISOString(); hidden.appStarted = await clockNow();
            const most = number(args.maxS ?? (cmd === 'hands' ? LIMITS.hardS : cmd === 'act' || cmd === 'stroke' ? LIMITS.actS : cmd === 'hold' ? number(args.ms, 'ms', 50, LIMITS.hardS * 1000) / 1000 + 1.5 : LIMITS.moveS), 'maxS', .1, cmd === 'hands' ? LIMITS.handsS : LIMITS.hardS + 1.5);
            deadline = now() + (most + 1) * 1000;   // the second is for bringing the card into sight and taking the hand
            for (const key of keep) lease(key, deadline, false);
            const done = cmd === 'act' ? await run({events: args.events, maxS: most, keep}) : await moves[cmd]({...args, keep}, row);
            check();
            result = {status: REACHED.test(done.ended) ? 'done' : 'stopped', ...done};
          }
        }
      } catch (error) {
        const sent = events.length > 0; if (!sent) far = undefined;
        if (halted === 'cancelled') result = {status: 'cancelled', ended: 'cancelled'};
        else if (error instanceof Refused || error instanceof Stopped) result = {status: sent ? 'stopped' : 'REFUSED', ended: halted?.startsWith(OVERLOAD) && sent ? fellBehind(halted, far) : (halted ?? error.message) + (sent && error instanceof Refused ? '. What came before it was sent; the rest was not.' : ''), ...far};
        else result = {status: 'error', ended: fault('window', error, seq)};
      }
      // Let go before anything else: before the picture is taken, encoded or stored.
      if (result.status !== 'done') keep = [];
      if (letting) await letting;
      if (row.played) Object.assign(result, {played: row.played, receipts: row.receipts});
      await letGo(keep);
      const keepMs = Math.min(LIMITS.hardKeepMs, args.keepMs ?? LIMITS.keepMs);
      if (cmd !== 'observe') for (const key of keep) lease(key, now() + keepMs, true);
      inHand = false; deadline = Infinity;
      // A short input can finish before its effect reaches a card. Watch any keys still down
      // during the settling interval, and check the actual observation even for a released tap.
      const checkInjury = async screen => {
        if (!row.started || result.status !== 'done') return;
        for (const [slot, card] of Object.entries(screen?.hands ?? {})) {
          const old = words?.hands?.[slot], hurt = old && newInjury(old, card);
          if (!hurt) continue;
          result.status = 'stopped';
          result.ended = `${slot} hand: ${hurt} (reported after the last input)`;
          if (down.size) { await letGo(); await confirm(); }
          break;
        }
      };
      if (cmd !== 'observe') {
        await confirm();
        const until = now() + 200;
        while (row.started && down.size && result.status === 'done' && now() + 45 < until) {
          await delay(45);
          await checkInjury(await eyes('look()').catch(() => null));
        }
        if (now() < until) await delay(until - now());
      }
      const looked = report.ended ? {shown: null, hidden: {}} : await observe(seq).catch(error => ({shown: {fault: fault('picture', error, seq)}, hidden: {}}));
      await checkInjury(looked.shown?.screen);
      if (notice) { result.notice = `${notice.join(', ')} let go: no command renewed it in time`; notice = null; }
      if (down.size) result.down = [...down.keys()];
      Object.assign(row, {result, events: events.map(({ackMs, ...e}) => e), observation: looked.shown?.app ? [`obs/${looked.shown.id}-app.png`, `obs/${looked.shown.id}-field.png`] : null, observationText: looked.shown, finished: new Date().toISOString()});
      tell(row);
      const heard = await eyes('heard()').catch(() => null), tipsHeldBack = await eyes('why()').catch(() => null), drawnFrom = await eyes('drawnFrom()').catch(() => null);
      for (const e of heard ?? []) report.inputs.push({command: seq, ...e});
      note({...row, ...hidden, events, heard, tipsHeldBack, drawnFrom, appFinished: await clockNow(), ...looked.hidden});
      await put(file('out', name), {seq, cmd: cmd ?? null, ...result, observation: looked.shown});
      finishedAt = Date.now();
      report.commands[cmd] = (report.commands[cmd] ?? 0) + 1;
    }
  } finally {
    serving = false;
    clearInterval(beats);
    await letGo().catch(error => fault('window', error));
    await confirm().catch(() => {});
    for (const e of await eyes('heard()').catch(() => null) ?? []) report.inputs.push({command: null, ...e});   // what was let go at the end
    await spool;
    await painter.terminate();
    report.costs = costs;
    report.endedAt = new Date().toISOString();
    const last = {ended: report.ended ?? 'an error in the session', at: report.endedAt};
    tell(last); note(last); await put(file('ended.json'), last);
  }
  return report;
}

module.exports = {png, serve, handRows, handReceipts, compile, forbidden, changesTool, trouble, interruption, contactOf, viewShift, changedSince, cells, unlike, expose, arrowLeg, along, installEyes, EXPOSED, LIMITS, KEYS, Refused};
