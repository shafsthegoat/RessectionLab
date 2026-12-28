'use strict';
// The local loop between a live operator (a separate agent with a shell and an image reader) and the hidden Sandbox session:
// fresh frames out, chosen ordinary inputs in, everything logged. `verify-live-practice.cjs START OUT --sandbox --session --steps p --operator DIR`;
// the operator's side is desktop/scripts/sandbox-operator-client.mjs. It holds no plan, target or knowledge of an operation: it reads what the
// window shows (EXPOSED) and sends the inputs it is told to, through the trusted path the other hidden drivers use.
//
// DIR/in/N.json -> DIR/out/N.json (each written beside and renamed), DIR/obs/N-app.png and N-field.png, DIR/operator-log.jsonl.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const {Worker, isMainThread, parentPort, workerData} = require('node:worker_threads');
const {cardStop} = require('./live-card-stop.cjs');

/** Every field an observation carries, and why a person at the screen has it. `expose` drops whatever is not listed here. */
const EXPOSED = [
  ['app', 'the whole app window as drawn, one image pixel per window pixel'],
  ['field', 'the operative field pane of the same capture, at the resolution of the display'],
  ['fieldScale', 'field image pixels per window pixel: how the two pictures belong together'],
  ['frame.before', 'which drawn frame was on screen when the capture was asked for (bookkeeping: a count, says nothing of the scene)'],
  ['frame.after', 'which drawn frame was on screen when the capture was back (bookkeeping)'],
  ['t.app', "the Sandbox clock as the status line prints it"],
  ['t.wall', 'the clock on the wall'],
  ['screen.display', 'which tissue-label display is up, Unassisted or Assisted: the choice printed in the panel (null on a build without it)'],
  ['screen.status', 'the status line, as text'],
  ['screen.notices.[]', "the panel's other printed notices and warnings"],
  ['screen.mode', 'which of Operate and Navigate is lit'],
  ['screen.selected', 'which hand card is lit'],
  ['screen.hands.*.tool', 'the tool named on the hand card'],
  ['screen.hands.*.state', 'the state line of the hand card'],
  ['screen.hands.*.lines.[].text', 'the other printed lines of the hand card: holding, touching, progress, refusals, last effect, depth'],
  ['screen.hands.*.lines.[].kind', 'which of those lines it is (its place and colour on the card)'],
  ['screen.hands.*.lines.[].refused', 'the line is printed in the colour of a refusal'],
  ['screen.hands.*.lines.[].scroll', 'the line is below the edge of the card and is read by scrolling it'],
  ['screen.tag', 'the label printed beside the tip of the selected tool'],
  ['screen.keys', 'the printed key hints of the selected tool'],
  ['screen.tray.title', 'the heading of the tool tray'],
  ['screen.tray.tools.[].label', 'a tray entry that is in sight'],
  ['screen.tray.tools.[].at.[]', 'where that entry is'],
  ['screen.tray.tools.[].current', 'the entry is lit'],
  ['screen.tray.tools.[].off', 'the entry is greyed out'],
  ['screen.tray.scroll.[]', 'entries that come into sight by scrolling the tray'],
  ['screen.buttons.[].label', 'a button in sight that a take allows'],
  ['screen.buttons.[].at.[]', 'where it is'],
  ['screen.buttons.[].pressed', 'the button is lit'],
  ['screen.buttons.[].off', 'the button is greyed out'],
  ['screen.settings.[].label', 'a tool or microscope setting in sight'],
  ['screen.settings.[].value', 'the number printed in it'],
  ['screen.settings.[].at.[]', 'where it is'],
  ['screen.pane.[]', 'the edges of the operative field on the screen (left, top, right, bottom)'],
  ['drawn.*.tip.[]', 'where the tip of the tool is in the picture; null when tissue drawn in front of it hides it'],
  ['drawn.*.enters.[]', 'the lowest point of the shaft still in sight, when the tip is hidden'],
  ['drawn.*.shaft.[]', 'a second point along the drawn shaft'],
];

class Refused extends Error {}

// ---- keys -------------------------------------------------------------------------------------------------------------------
const KEYS = {left: ['ArrowLeft', 'ArrowLeft', 37], right: ['ArrowRight', 'ArrowRight', 39], up: ['ArrowUp', 'ArrowUp', 38], down: ['ArrowDown', 'ArrowDown', 40],
  w: ['KeyW', 'w', 87], s: ['KeyS', 's', 83], q: ['KeyQ', 'q', 81], e: ['KeyE', 'e', 69], shift: ['ShiftLeft', 'Shift', 16], alt: ['AltLeft', 'Alt', 18],
  space: ['Space', ' ', 32], enter: ['Enter', 'Enter', 13], tab: ['Tab', 'Tab', 9], g: ['KeyG', 'g', 71], x: ['KeyX', 'x', 88], f: ['KeyF', 'f', 70],
  l: ['KeyL', 'l', 76], m: ['KeyM', 'm', 77], k: ['KeyK', 'k', 75], i: ['KeyI', 'i', 73], p: ['KeyP', 'p', 80], escape: ['Escape', 'Escape', 27],
  '[': ['BracketLeft', '[', 219], ']': ['BracketRight', ']', 221]};
/** Held only while the operator holds them: let go at the end of a command, or when no further command comes. G is a hold and stays. */
const MOMENTARY = new Set(['left', 'right', 'up', 'down', 'w', 's', 'q', 'e', 'shift', 'alt', 'space', 'enter']);
const STEERS = new Set([...MOMENTARY, 'g', 'x', 'p', 'escape']), HOLDS = new Set([...MOMENTARY, 'g']);
const keyName = name => {
  const n = String(name).toLowerCase().replace(/^arrow/, '').replace(/^key(?=.$)/, '');
  if (!Object.hasOwn(KEYS, n)) throw new Refused(`There is no key "${name}". Keys: ${Object.keys(KEYS).join(' ')}`);
  return n;
};
const LIMITS = {actS: 5, hardS: 15, moveS: 4, maxPx: 250, hardPx: 600, feedMm: 15, hardMm: 40, keepMs: 3000, hardKeepMs: 10000, staleS: 30, pointerPxPerS: 1500, strokePxPerS: 25,
  steerMmPerS: 5};   // the app's own steering speed (docs/desktop-workflow.md)

const number = (value, name, min, max) => {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max) throw new Refused(`${name} must be a number from ${min} to ${max}`);
  return value;
};
const pointOf = (value, name = 'a point') => {
  if (!Array.isArray(value) || value.length !== 2 || !value.every(Number.isFinite)) throw new Refused(`${name} is [x, y] in window pixels`);
  return value;
};
const FIELDS = {key: ['ms', 'shift'], down: [], up: [], move: ['ms'], press: ['button'], release: [], drag: ['button', 'ms', 'shift'], wheel: ['at'], click: [], set: ['value'], wait: []};

/** A timeline of events as the moments of its inputs. An event begins when the one before it ends, or at its own `t` (ms from the start), so
 * two keys can be down at once. `held`: the keys already down. Throws `Refused` before anything is sent. */
function compile(events, {maxS = LIMITS.actS, held = []} = {}) {
  if (!Array.isArray(events) || !events.length) throw new Refused('act needs events: a list with at least one');
  number(maxS, 'maxS', .1, LIMITS.hardS);
  const ops = [];
  let cursor = 0, length = 0;
  for (const [index, event] of events.entries()) {
    const kinds = event && typeof event === 'object' ? Object.keys(FIELDS).filter(kind => kind in event) : [];
    if (kinds.length !== 1) throw new Refused(`Event ${index + 1} needs exactly one of: ${Object.keys(FIELDS).join(', ')}`);
    const [kind] = kinds, extra = Object.keys(event).filter(name => name !== kind && name !== 't' && !FIELDS[kind].includes(name));
    if (extra.length) throw new Refused(`Event ${index + 1} (${kind}) has no "${extra[0]}"`);
    const at = event.t === undefined ? cursor : number(event.t, 't', 0, LIMITS.hardS * 1000);
    let end = at;
    const add = (offset, op) => ops.push({at: at + offset, ...op});
    if (kind === 'key') {
      const key = keyName(event.key), ms = number(event.ms ?? 60, 'ms', 20, LIMITS.hardS * 1000);
      if (!HOLDS.has(key) && ms > 500) throw new Refused(`${event.key} is pressed once, not held`);
      if (event.shift) add(0, {op: 'key', key: 'shift', down: true});
      add(0, {op: 'key', key, down: true}); add(ms, {op: 'key', key, down: false});
      if (event.shift) add(ms, {op: 'key', key: 'shift', down: false});
      end += ms;
    } else if (kind === 'down' || kind === 'up') {
      const key = keyName(event[kind]);
      if (!HOLDS.has(key)) throw new Refused(`${event[kind]} is pressed once: use {"key":"${event[kind]}"}`);
      add(0, {op: 'key', key, down: kind === 'down'});
    } else if (kind === 'move') { const ms = number(event.ms ?? 150, 'ms', 0, 5000); add(0, {op: 'glide', to: pointOf(event.move), ms}); end += ms; }
    else if (kind === 'press' || kind === 'drag') {
      const button = event.button ?? 'left';
      if (!['left', 'right'].includes(button)) throw new Refused('button is left or right');
      if (kind === 'press') { add(0, {op: 'press', to: pointOf(event.press), button}); end += 60; }
      else {
        if (!Array.isArray(event.drag) || event.drag.length < 2 || event.drag.length > 8) throw new Refused('drag is a list of 2 to 8 points');
        const points = event.drag.map(p => pointOf(p)), px = points.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - points[i][0], p[1] - points[i][1]), 0);
        const ms = number(event.ms ?? Math.max(200, px / .3), 'ms', 60, LIMITS.hardS * 1000);
        if (px / ms * 1000 > LIMITS.pointerPxPerS) throw new Refused(`That drag is faster than a hand (${Math.round(px / ms * 1000)} px/s, at most ${LIMITS.pointerPxPerS})`);
        if (event.shift) add(0, {op: 'key', key: 'shift', down: true});
        add(0, {op: 'press', to: points[0], button}); add(60, {op: 'path', points, ms}); add(60 + ms, {op: 'release'});
        if (event.shift) add(60 + ms, {op: 'key', key: 'shift', down: false});
        end += 60 + ms;
      }
    } else if (kind === 'release') add(0, {op: 'release'});
    else if (kind === 'wheel') {
      const notches = number(event.wheel, 'wheel', -20, 20);
      if (!Number.isInteger(notches) || !notches) throw new Refused('wheel is a whole number of notches, positive away from you');
      for (let i = 0; i < Math.abs(notches); i++) add(i * 70, {op: 'wheel', to: pointOf(event.at, 'at'), notch: Math.sign(notches)});
      end += Math.abs(notches) * 70;
    } else if (kind === 'click') {
      if (typeof event.click !== 'string') pointOf(event.click, 'click (a label or a point)');
      add(0, {op: 'click', target: event.click}); end += 250;
    } else if (kind === 'set') { add(0, {op: 'set', label: String(event.set), value: number(event.value, 'value', -1e6, 1e6)}); end += 800; }
    else end += number(event.wait, 'wait', 0, LIMITS.hardS * 1000);
    cursor = end; length = Math.max(length, end);
  }
  if (length > maxS * 1000) throw new Refused(`That timeline lasts ${(length / 1000).toFixed(1)} s; the limit is ${maxS} s (maxS, at most ${LIMITS.hardS})`);
  // Released before pressed at one moment; otherwise as written.
  ops.sort((a, b) => a.at - b.at || (a.op === 'key' && !a.down ? 0 : 1) - (b.op === 'key' && !b.down ? 0 : 1));
  const down = new Set(held);
  let button = false;
  for (const op of ops) {
    if (op.op === 'key') {
      if (op.down === down.has(op.key)) throw new Refused(op.down ? `${op.key} is already down: one key is held by one hand only` : `${op.key} is not down`);
      if (op.down) down.add(op.key); else down.delete(op.key);
    } else if (op.op === 'press') { if (button) throw new Refused('A pointer button is already down'); button = true; }
    else if (op.op === 'release') { if (!button) throw new Refused('No pointer button is down'); button = false; }
    else if (button && op.op !== 'glide' && op.op !== 'path') throw new Refused('The pointer has a button down: release it before a click, a setting or the wheel');
  }
  return {ops, lengthMs: length, down: [...down]};
}

// ---- which controls a take allows ----------------------------------------------------------------------------------------------
/** Why a take does not press this control, or null. `control` is what the page says is there (`installEyes` describe). Anything not known is refused. */
function forbidden(control) {
  if (!control) return null;
  const {label = '', region, tag, type} = control;
  if (/^(assisted|unassisted|tissue labels)$/i.test(label)) return 'The display of tissue labels is not changed in a take.';
  if (region === 'world') return 'The World switch discards this session: not in a take.';
  if (region === 'sandbox') {
    if (/^(reset|confirm reset)$/i.test(label)) return 'Reset discards everything done: not in a take.';
    if (/^pause$/i.test(label)) return 'The world keeps running at 1x during a take: no Pause.';
    if (/^(retry|leave sandbox)$/i.test(label)) return `${label} ends this session: not in a take.`;
    return null;
  }
  if (region === 'toolSettings') return tag === 'summary' || tag === 'label' || (tag === 'input' && type === 'number') ? null : `"${label}" is not a tool setting.`;
  if (region === 'microscope') return /^(surgeon \/ microscope|external scalp overview|microscope settings and inspection)$/i.test(label) || (tag === 'input' && type === 'range') || tag === 'label' ? null
    : `"${label}" shows what the tissue in front hides, or aims by scan coordinates: not in a take.`;
  return `"${label}" is outside the operation (saving, other tabs, display layers and scan panes are not used in a take).`;
}

// ---- reading the printed words ---------------------------------------------------------------------------------------------------
/** What the card and the tag beside the tip say of contact: 0 nothing, 1 touching, 2 stopped. */
function contactOf(words) {
  const said = [...(words?.lines ?? []).filter(l => ['depth', 'touching'].includes(l.kind)).map(l => l.text), words?.tag ?? ''];
  if (said.some(text => cardStop(text).kind !== 'none' || /held at the contact limit/i.test(text))) return 2;
  return said.some(text => /\btouching\b|past the drawn surface|\bin contact with\b|\btissue <?[\d.]+ N\b/i.test(text)) ? 1 : 0;
}
const stopWords = words => [...(words?.lines ?? []).map(l => l.text), words?.tag ?? ''].map(text => /stopped (?:on|at) [^·]*|held at the contact limit/i.exec(text)?.[0].trim().toLowerCase()).filter(Boolean);
const refusals = words => (words?.lines ?? []).filter(l => l.refused || l.kind === 'reason').map(l => l.text);
/** Why a bounded move ends now, from the words at its start and the words now, or null. */
function interruption(before, now, {contact = false, stop = true} = {}) {
  const fresh = refusals(now).find(text => !refusals(before).includes(text));
  if (fresh) return /^simulation behind/i.test(fresh) ? 'simulation behind' : 'refused: ' + fresh;
  if (contact && contactOf(now) > contactOf(before)) return 'contact: ' + (stopWords(now)[0] ?? 'touching');
  const stopped = stop && stopWords(now).find(text => !stopWords(before).includes(text));
  return stopped ? stopped : null;
}
/** What changed on the cards since the operator looked that a decision made then cannot know: a tool exchanged, brought or withdrawn, a refusal, a hold lost. */
function changedSince(then, now) {
  const changes = [];
  if (!then || !now) return changes;
  for (const [slot, hand] of Object.entries(now.hands ?? {})) {
    const old = then.hands?.[slot];
    if (!old) continue;
    if (old.tool !== hand.tool) changes.push(`${slot} hand now has ${hand.tool}`);
    const place = state => /^withdrawn/i.test(state ?? '');
    if (place(old.state) !== place(hand.state)) changes.push(`${slot} hand: ${hand.state}`);
    for (const text of refusals(hand)) if (!refusals(old).includes(text)) changes.push(`${slot} hand: ${text}`);
    const holding = h => !!h.lines?.some(l => l.kind === 'holding');
    if (holding(old) && !holding(hand)) changes.push(`${slot} hand no longer holds`);
  }
  return changes;
}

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

/** Runs in the page. Pointer capture set during a drag is not kept for the debugger's mouse events (`Input.dispatchMouseEvent`), which the hidden drivers send: it
 * is gone at the first move, and the field ends the drag with it, so no drag moved a tool. A person's mouse, and Electron's own input events, keep it (seen on a
 * plain page in the same hidden window, Electron 44.5.1). The field pane's capture is kept here as they would keep it; a drag from the field must stay on it. */
function keepFieldCapture() {
  if (window.__fieldCaptureKept) return true;
  window.__fieldCaptureKept = true;
  const pane = () => document.querySelector('[data-accepted-tools]');
  const native = Object.fromEntries(['setPointerCapture', 'hasPointerCapture', 'releasePointerCapture'].map(name => [name, Element.prototype[name]]));
  let held = null;
  Element.prototype.setPointerCapture = function(id) { if (this === pane()) held = id; else native.setPointerCapture.call(this, id); };
  Element.prototype.hasPointerCapture = function(id) { return this === pane() ? held === id : native.hasPointerCapture.call(this, id); };
  Element.prototype.releasePointerCapture = function(id) { if (this !== pane()) native.releasePointerCapture.call(this, id); else if (held === id) held = null; };
  for (const type of ['pointerup', 'pointercancel']) window.addEventListener(type, () => setTimeout(() => { held = null; }));
  return true;
}

// ---- the page side: what the window shows --------------------------------------------------------------------------------------------
/** Installed once in the renderer. It reads printed text, the places of controls and the tools as the last frame drew them; the drawn surfaces are
 * asked for one thing only: whether they hide a tool from the eye, so that a hidden tip is not reported. */
function installEyes() {
  if (window.__operatorEyes) return true;
  const root = () => document.querySelector('[aria-label="Sandbox controls"]'), pane = () => document.querySelector('[data-accepted-tools]');
  const text = node => (node?.textContent ?? '').replace(/\s+/g, ' ').trim();
  const words = node => { const copy = node.cloneNode(true); copy.querySelectorAll('kbd').forEach(k => k.remove()); return text(copy); };
  const scrolls = node => { const list = []; for (let p = node.parentElement; p; p = p.parentElement) if (/auto|scroll|hidden|clip/.test(getComputedStyle(p).overflowY)) list.push(p); return list; };
  const middle = node => { const r = node.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)] : null; };
  const inside = ([x, y], node) => { const r = node.getBoundingClientRect(); return x >= r.left && x < r.right && y >= r.top && y < r.bottom; };
  /** 'seen', 'scroll' (rendered, but clipped by a scrolled list or under a pinned band) or null. */
  const sight = node => {
    if (!node?.checkVisibility({visibilityProperty: true, opacityProperty: true})) return null;
    const at = middle(node);
    if (!at) return null;
    if (at[0] < 0 || at[1] < 0 || at[0] >= innerWidth || at[1] >= innerHeight || scrolls(node).some(p => !inside(at, p))) return 'scroll';
    const top = document.elementFromPoint(...at);
    return top && (node.contains(top) || top.contains(node)) ? 'seen' : 'scroll';
  };
  const region = node => {
    if (node.closest('[aria-label="World"],.sandbox-world')) return 'world';
    if (root()?.contains(node)) return 'sandbox';
    if (node.closest('details.sandbox-tool-settings')) return 'toolSettings';
    return node.closest('.surgeon-view') ? 'microscope' : 'other';
  };
  const describe = node => {
    const control = node?.closest?.('button,summary,input,select,textarea,a,label,[role="button"]');
    if (!control) return null;
    return {label: control.getAttribute('aria-label') || words(control), tag: control.tagName.toLowerCase(), type: control.getAttribute('type') ?? '', region: region(control), off: control.matches(':disabled')};
  };
  const handCard = slot => root()?.querySelector(`.sandbox-hand[data-hand="${slot}"]`);
  const kinds = {'sandbox-holding': 'holding', 'sandbox-touching': 'touching', 'sandbox-progress': 'progress', 'sandbox-injury': 'injury', 'sandbox-reason': 'reason', 'sandbox-line': 'line',
    'sandbox-depth': 'depth', 'sandbox-space': 'space', 'sandbox-effect': 'effect'};
  const lines = card => [...card.querySelectorAll('small')].flatMap(node => {
    const kind = Object.entries(kinds).find(([name]) => node.classList.contains(name))?.[1], seen = kind && sight(node);
    return seen ? [{kind, text: kind === 'space' ? text(node.querySelector('span')) : text(node), ...(node.classList.contains('is-refused') ? {refused: true} : {}), ...(seen === 'scroll' ? {scroll: true} : {})}] : [];
  });
  const hand = slot => { const card = handCard(slot); return card ? {tool: text(card.querySelector('.sandbox-hand-pick span')), state: text(card.querySelector('.sandbox-hand-state')), lines: lines(card)} : null; };
  const slots = () => [...root()?.querySelectorAll('.sandbox-hand') ?? []].map(card => card.dataset.hand);
  const lit = list => list.find(b => b.getAttribute('aria-pressed') === 'true');
  const selected = () => lit([...root()?.querySelectorAll('.sandbox-hand-pick') ?? []])?.closest('.sandbox-hand').dataset.hand ?? null;
  const mode = () => text(lit([...root()?.querySelectorAll('[aria-label="Input mode"] button') ?? []])) || null;
  const tag = () => { const chip = document.querySelector('.sandbox-depth-chip'); return chip && sight(chip) ? text(chip) : null; };
  const display = () => document.querySelector('.rl-viewer')?.dataset.fieldDisplay ?? null;
  const status = () => text(root()?.querySelector('.sandbox-status'));
  const clock = () => { const m = /([\d.,]+) s simulated/.exec(status()); return m ? Number(m[1].replaceAll(',', '')) : null; };

  // --- the drawn tools ---
  const sub = (a, b) => a.map((v, i) => v - b[i]), dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0), unit = a => { const l = Math.hypot(...a); return a.map(v => v / l); };
  const eye = () => {
    const el = pane();
    if (!el?.dataset.steerProjection) return null;
    const c = JSON.parse(el.dataset.steerProjection), r = el.getBoundingClientRect(), f = unit(sub(c.target, c.position)), u = unit(sub(c.up, f.map(v => v * dot(c.up, f))));
    const right = [f[1] * u[2] - f[2] * u[1], f[2] * u[0] - f[0] * u[2], f[0] * u[1] - f[1] * u[0]], scale = r.height / 2 / Math.tan(c.verticalFovDeg * Math.PI / 360);
    return {rect: r, of: point => {
      const rel = sub(point, c.position), depth = dot(rel, f);
      if (!(depth > 0)) return null;
      const x = r.left + r.width / 2 + dot(rel, right) * scale / depth, y = r.top + r.height / 2 - dot(rel, u) * scale / depth;
      return x > r.left && x < r.right && y > r.top && y < r.bottom ? {x, y, away: Math.hypot(...rel)} : null;
    }, from: c.position};
  };
  /** Whether drawn tissue stands in front of a point of a tool by more than a millimetre. */
  const covered = (view, point) => {
    const at = view.of(point);
    if (!at) return true;
    let hit = null;
    document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {kind: 'under', x: at.x, y: at.y, reply: p => { hit = p; }}}));
    return !!hit && Math.hypot(...sub(hit, view.from)) < at.away - 1;
  };
  const drawn = (slot, whole) => {
    const frame = window.__episodeHarness?.lastDrawnFrame, p = frame?.slots?.[slot], view = p && eye();
    const mesh = JSON.parse(pane()?.dataset.toolTips ?? 'null')?.[slot];
    if (!view || p.hidden === 'hidden mesh' || p.hidden === 'no main pass' || mesh?.drawn === false && !p.inView || !p.inserted && !p.visible) return null;
    const [x, y, z, w] = p.quaternion, axis = [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)];
    const back = s => p.position.map((v, i) => v - s * axis[i]), px = s => { const at = view.of(back(s)); return at && [+at.x.toFixed(1), +at.y.toFixed(1)]; };
    const first = [0, 1, 2, 3, 5, 8, 12, 18, 26, 38, 55, 80].find(s => view.of(back(s)) && !covered(view, back(s)));
    if (first === undefined) return null;
    const row = first === 0 ? {tip: px(0)} : {tip: null, enters: px(first)}, from = px(first);
    if (whole) for (let s = first + 5; s <= 180; s += 5) { const at = px(s); if (!at) break; row.shaft = at; if (Math.hypot(at[0] - from[0], at[1] - from[1]) >= 60) break; }
    return row;
  };

  window.__operatorEyes = {
    /** The cards and the drawn tool of one hand: what a bounded move reads while it runs. */
    look: slot => ({...hand(slot), tag: selected() === slot ? tag() : null, selected: selected(), mode: mode(), drawn: drawn(slot, false)}),
    cards: () => ({status: status(), hands: Object.fromEntries(slots().map(slot => [slot, hand(slot)]))}),
    display, status, serial: () => window.__episodeHarness?.lastDrawnFrame?.serial ?? null,
    screen: () => {
      const panel = root(), box = pane()?.getBoundingClientRect(), tray = panel?.querySelector('.sandbox-tray');
      const tools = [...tray?.querySelectorAll('.sandbox-tool') ?? []].map(b => ({b, seen: sight(b)}));
      const seen = [...document.querySelectorAll('button,summary')].filter(b => !b.matches('.sandbox-tool') && sight(b) === 'seen').map(b => ({b, d: describe(b)}));
      return {t: {app: clock()}, frame: {before: window.__episodeHarness?.lastDrawnFrame?.serial ?? null}, drawn: Object.fromEntries(slots().map(slot => [slot, drawn(slot, true)])),
        controls: seen.map(({b, d}) => ({...d, at: middle(b), ...(b.getAttribute('aria-pressed') === 'true' ? {pressed: true} : {})})),
        screen: {display: display(), status: status(), mode: mode(), selected: selected(), hands: Object.fromEntries(slots().map(slot => [slot, hand(slot)])), tag: tag(),
          notices: [...panel?.querySelectorAll('[role="alert"],[role="status"],.surgical-note') ?? []].filter(n => !n.closest('.sandbox-hand,.sandbox-status,.live-manipulation') && sight(n) === 'seen').map(text),
          keys: (n => n && sight(n) === 'seen' ? text(n) : null)(document.querySelector('[aria-label="Keys of the selected tool"]')),
          tray: {title: text(tray?.querySelector('.sandbox-tray-head strong')), tools: tools.filter(t => t.seen === 'seen').map(({b}) => ({label: b.getAttribute('aria-label'), at: middle(b),
            ...(b.getAttribute('aria-pressed') === 'true' ? {current: true} : {}), ...(b.matches(':disabled') ? {off: true} : {})})), scroll: tools.filter(t => t.seen === 'scroll').map(({b}) => b.getAttribute('aria-label'))},
          settings: [...document.querySelectorAll('details.sandbox-tool-settings input[type="number"],.surgeon-view input[type="range"]')].filter(n => sight(n) === 'seen')
            .map(n => ({label: n.getAttribute('aria-label'), value: n.value, at: middle(n)})),
          pane: box ? [box.left, box.top, box.right, box.bottom].map(Math.round) : null}};
    },
    /** What is under a window pixel. */
    at: (x, y) => { const el = document.elementFromPoint(x, y); return {place: !el ? 'outside' : pane()?.contains(el) ? 'field' : el.closest('.surgical-panel') || el.querySelector?.('.surgical-panel') ? 'panel' : 'other', control: describe(el)}; },
    /** Where the keyboard is. */
    keyboard: () => { const el = document.activeElement; return {place: !el || el === document.body ? 'nowhere' : el === pane() || el.getAttribute('role') === 'application' ? 'field' : 'control', control: describe(el)}; },
    /** The controls that carry a label, and how to bring one that is out of sight into it: the list to scroll, where, and how far. */
    named: label => {
      const wanted = label.trim().toLowerCase(), names = e => [e.getAttribute('aria-label'), words(e), text(e.querySelector('strong'))].filter(Boolean).map(n => n.toLowerCase());
      return [...document.querySelectorAll('button,summary,input')].filter(e => e.checkVisibility() && middle(e) && names(e).includes(wanted)).map(e => {
        const seen = sight(e), row = {...describe(e), at: middle(e), seen: seen === 'seen'};
        if (row.seen) return row;
        const chain = scrolls(e).filter(p => p.scrollHeight > p.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(p).overflowY)).reverse();
        for (const [i, list] of chain.entries()) {
          const goal = chain[i + 1] ?? e, at = middle(goal), r = list.getBoundingClientRect();
          if (at && inside(at, list) && (goal !== e || document.elementFromPoint(...at)?.contains(e))) continue;
          const by = at[1] - (r.top + r.height * .7);
          return {...row, scroll: {at: [Math.round(r.left + 5), Math.round((Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2)], by}};
        }
        return {...row, scroll: chain.length ? {at: [Math.round(chain[0].getBoundingClientRect().left + 5), Math.round(innerHeight / 2)], by: -60} : null};
      });
    },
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
    parentPort.postMessage({id, encodeMs: t1 - t0, writeMs: performance.now() - t1});
  } catch (error) { parentPort.postMessage({id, error: String(error.message ?? error)}); }
});

// ---- the bridge ------------------------------------------------------------------------------------------------------------------
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
/** The commands and what each may be told; `ALWAYS` goes with any that acts. */
const COMMANDS = {observe: ['pointer'], act: ['events', 'maxS'], tipTo: ['hand', 'x', 'y', 'tolPx', 'maxS', 'maxPx'], feed: ['hand', 'key', 'until', 'maxS', 'maxMm'],
  stroke: ['hand', 'path', 'apply', 'feed', 'pxPerS', 'tolPx', 'maxS', 'maxPx'], hold: ['hand', 'keys', 'ms'], cancel: [], end: []};
const ALWAYS = ['keep', 'keepMs', 'staleS', 'ifStale'];

/** Serve one operator until `end`, the session's time or `idleS` without a command. `h`: {js, send, capture, size: [w, h], over: () => boolean}. */
async function serve(h, {dir, idleS = 900, display = null}) {
  const {js, send, capture, size: [width, height], over} = h, q = JSON.stringify;
  for (const name of ['in', 'out', 'obs']) fs.mkdirSync(path.join(dir, name), {recursive: true});
  const file = (...parts) => path.join(dir, ...parts), put = (target, value) => { fs.writeFileSync(target + '.part', JSON.stringify(value) + '\n'); fs.renameSync(target + '.part', target); };
  const logRow = row => fs.appendFileSync(file('operator-log.jsonl'), JSON.stringify(row) + '\n');
  const eyes = call => js(`window.__operatorEyes.${call}`);
  await js(`(${keepFieldCapture})()`);
  await js(`(${installEyes})()`);

  // --- inputs ---
  const down = new Set();
  let pointer = {x: Math.round(width / 2), y: height - 5}, button = null, events = [], began = 0;
  const modifiers = () => (down.has('alt') ? 1 : 0) + (down.has('shift') ? 8 : 0);
  const dispatch = async (method, payload, row) => { events.push({ms: Math.round(performance.now() - began), ...row}); await send(method, payload); };
  const key = async (name, isDown) => {
    const [code, value, vk] = KEYS[name];
    if (isDown) down.add(name); else down.delete(name);
    await dispatch('dispatchKeyEvent', {type: isDown ? 'keyDown' : 'keyUp', code, key: down.has('shift') && value.length === 1 ? value.toUpperCase() : value, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk,
      modifiers: modifiers()}, {[isDown ? 'down' : 'up']: name});
  };
  const mouse = (type, x, y, extra = {}) => {
    pointer = {x, y};
    const bits = button === 'left' ? 1 : button === 'right' ? 2 : 0;
    return dispatch('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' || type === 'mouseWheel' ? 'none' : extra.button, buttons: bits, clickCount: 0, modifiers: modifiers(), ...extra},
      {mouse: type.slice(5).toLowerCase(), x, y, ...(extra.button ? {button: extra.button} : {}), ...(extra.deltaY ? {deltaY: extra.deltaY} : {})});
  };
  const pressButton = async (which, clickCount = 1) => { button = which; await mouse('mousePressed', pointer.x, pointer.y, {button: which, clickCount}); };
  const releaseButton = async (clickCount = 1) => { const which = button; button = null; if (which) await mouse('mouseReleased', pointer.x, pointer.y, {button: which, clickCount}); };
  const followPath = async (points, ms) => {
    const {length} = along(points, 0), from = performance.now();
    for (;;) {
      const f = ms > 0 ? Math.min(1, (performance.now() - from) / ms) : 1, [x, y] = along(points, f * length).at;
      if (Math.round(x) !== pointer.x || Math.round(y) !== pointer.y) await mouse('mouseMoved', Math.round(x), Math.round(y));
      if (f >= 1 || aborted) return;
      await delay(12);
    }
  };
  const glide = (to, ms = 150) => followPath([[pointer.x, pointer.y], to], Math.max(ms, Math.hypot(to[0] - pointer.x, to[1] - pointer.y) / LIMITS.pointerPxPerS * 1000));
  /** Power and motion go first, a tilt or free-steering key last; what is in `keep` and a G hold stay. */
  const letGo = async (keep = []) => {
    const list = [...down].filter(name => MOMENTARY.has(name) && !keep.includes(name)).sort((a, b) => ['space', 'enter'].includes(b) - ['space', 'enter'].includes(a));
    for (const name of list) await key(name, false);
    if (button) await releaseButton();
    return list;
  };

  // --- what may be touched ---
  const within = ([x, y]) => { if (x < 0 || y < 0 || x >= width || y >= height) throw new Refused(`[${x}, ${y}] is outside the app window (${width} x ${height})`); };
  const judgePoint = async ([x, y], what) => {
    within([x, y]);
    const {place, control} = await eyes(`at(${x},${y})`), no = forbidden(control);
    if (no) throw new Refused(no);
    if (!control && place !== 'field' && place !== 'panel') throw new Refused(`[${x}, ${y}] is neither the operative field nor the Sandbox panel: a take does not ${what} there.`);
    if (control?.off) throw new Refused(`"${control.label}" is greyed out`);
    return {place, control};
  };
  /** A drag that starts on the field stays on it. */
  const judgePath = async points => { for (const [x, y] of points) if ((await eyes(`at(${x},${y})`)).place !== 'field') throw new Refused(`[${x}, ${y}] is off the operative field: a drag of a tool or the view stays on it`); };
  const named = async (label, later = false) => {
    let rows = await eyes(`named(${q(label)})`);
    if (later && !rows.length) return null;
    // The panel's own control before one of the same name elsewhere in the window.
    if (rows.some(row => row.region !== 'other')) rows = rows.filter(row => row.region !== 'other');
    if (!rows.length) throw new Refused(`Nothing on the screen is labelled "${label}"`);
    const no = rows.map(forbidden).find(Boolean);
    if (no) throw new Refused(no);
    if (rows.length > 1) throw new Refused(`More than one control is labelled "${label}": ${rows.map(row => row.label).join(' | ')}`);
    return rows[0];
  };
  /** The control with its label under the pointer: scrolled to with the wheel when it is out of sight, as a person does. */
  const reach = async label => {
    let row = await named(label);
    for (let i = 0; !row.seen; i++) {
      if (down.size || i >= 25 || !row.scroll) throw new Refused(down.size && row.scroll ? `"${label}" is out of sight, and ${[...down].join(', ')} is held: release first, then click` : `"${label}" could not be brought into sight`);
      await glide(row.scroll.at, 60);
      await mouse('mouseWheel', ...row.scroll.at, {deltaX: 0, deltaY: Math.sign(row.scroll.by) * Math.max(20, Math.min(100, Math.abs(row.scroll.by)))});
      await delay(130);
      row = await named(label);
    }
    if (row.off) throw new Refused(`"${row.label}" is greyed out`);
    return row;
  };
  const judgeNumber = (row, label) => { if (row && (row.tag !== 'input' || row.type !== 'number')) throw new Refused(`"${label}" is not a number to set`); };
  const clickLabel = async label => { const row = await reach(label); await glide(row.at, 120); await pressButton('left'); await delay(50); await releaseButton(); return row; };
  /** The keys that steer go to the field only while the keyboard is on it. */
  const judgeKey = async name => {
    const {place, control} = await eyes('keyboard()');
    if (place === 'control') {
      const no = ['space', 'enter'].includes(name) && forbidden(control);
      if (no) throw new Refused(no);
      if (control?.tag !== 'button') throw new Refused(`The keyboard is in "${control?.label}": click a hand card or the field first`);
    }
    if (place !== 'field' && STEERS.has(name)) throw new Refused('The keyboard is not on the field: click a hand card first');
    if (name === 'k' && !/^paused/i.test(await eyes('status()'))) throw new Refused('The world keeps running at 1x during a take: no Pause.');
    if (name === 'tab' && down.has('shift')) throw new Refused('Shift+Tab leaves the field: click the other hand card instead');
  };

  // --- commands ---
  let aborted = null;   // why the command in hand must stop: a cancel that arrived, or the end of the session
  const pause = async until => { while (!aborted && performance.now() < until) { if (over()) aborted = 'the session ended'; else await delay(Math.max(0, Math.min(10, until - performance.now()))); } };
  const run = async ({events: list, maxS, keep}) => {
    const plan = compile(list, {maxS, held: down}), stray = keep.filter(name => !plan.down.includes(name));
    if (stray.length) throw new Refused(`keep names ${stray.join(', ')}, which this timeline does not leave down`);
    // Everything that can be judged now is judged before the first input.
    let onField = button !== null, opened = false;   // `onField`: a button is down that was pressed on the field; a click may bring the control of a later event into being (a settings list opened)
    for (const op of plan.ops) {
      if (op.to) within(op.to);
      for (const p of op.points ?? []) within(p);
      if (op.op === 'click' && Array.isArray(op.target) || op.op === 'press' || op.op === 'wheel') { const {place} = await judgePoint(op.target ?? op.to, op.op); if (op.op === 'press') onField = place === 'field'; }
      if (op.op === 'path' && onField || op.op === 'glide' && onField) await judgePath(op.points ?? [op.to]);
      if (op.op === 'release') onField = false;
      if (op.op === 'click' && typeof op.target === 'string') await named(op.target, opened);
      if (op.op === 'set') judgeNumber(await named(op.label, opened), op.label);
      opened ||= op.op === 'click';
    }
    const from = performance.now();
    let late = 0, failed = null;   // `late`: a click that had to scroll moves what follows it by as much
    // The pointer hand works beside the keys: its events follow one another, and a key goes down or up on time meanwhile.
    let hand = Promise.resolve();
    const pointing = step => { hand = hand.then(() => aborted || failed ? null : step()).catch(error => { failed ??= error; }); };
    for (const op of plan.ops) {
      await pause(from + op.at + late);
      if (op.op === 'click' || op.op === 'set') await hand;
      if (aborted || failed) break;
      if (op.op === 'key') { if (op.down) await judgeKey(op.key); await key(op.key, op.down); }
      else if (op.op === 'glide') pointing(() => glide(op.to, op.ms));
      else if (op.op === 'path') pointing(() => followPath(op.points, op.ms));
      else if (op.op === 'press') pointing(async () => { await glide(op.to, 40); await judgePoint(op.to, 'press'); await pressButton(op.button); });
      else if (op.op === 'release') pointing(() => releaseButton());
      else if (op.op === 'wheel') pointing(async () => { await glide(op.to, 0); await judgePoint(op.to, 'scroll'); await mouse('mouseWheel', ...op.to, {deltaX: 0, deltaY: -100 * op.notch}); });
      else if (op.op === 'click') {
        if (typeof op.target === 'string') await clickLabel(op.target);
        else { await glide(op.target, 120); await judgePoint(op.target, 'click'); await pressButton('left'); await delay(50); await releaseButton(); }
        late = Math.max(late, performance.now() - from - op.at - 250);
      } else {
        const row = await reach(op.label);
        judgeNumber(row, op.label);
        await glide(row.at, 80);
        for (const count of [1, 2, 3]) { await pressButton('left', count); await releaseButton(count); }   // a triple click takes the whole number
        await dispatch('insertText', {text: String(op.value)}, {type: String(op.value)});
        await delay(60);
        await clickLabel((await eyes('look("right")')).selected + ' hand');   // the keyboard back to the field
        late = Math.max(late, performance.now() - from - op.at - 800);
      }
    }
    await hand;
    if (failed) throw failed;
    if (!aborted) await pause(from + plan.lengthMs + late);
    return {ended: aborted ?? 'done'};
  };

  // --- bounded moves: each reads the cards and the drawn tip, nothing else ---
  const look = slot => eyes(`look(${q(slot)})`);
  const spot = row => row.drawn?.tip ?? row.drawn?.enters ?? null;
  const takeHand = async slot => {
    if (!['left', 'right'].includes(slot)) throw new Refused('hand is left or right');
    let row = await look(slot);
    if (!/^operate$/i.test(row.mode ?? '')) throw new Refused('Navigate is on: press M or click Operate first');
    if (row.selected !== slot || (await eyes('keyboard()')).place !== 'field') {
      if (row.selected !== slot && (await eyes('keyboard()')).place === 'field' && !down.has('shift')) { await key('tab', true); await delay(40); await key('tab', false); }
      else await clickLabel(slot + ' hand');
      for (const until = performance.now() + 1500; row.selected !== slot && performance.now() < until;) { await delay(40); row = await look(slot); }
      if (row.selected !== slot) throw new Refused(`The ${slot} hand could not be taken`);
    }
    return row;
  };
  const free = keys => { const taken = keys.filter(name => down.has(name)); if (taken.length) throw new Refused(`${taken.join(', ')} is already down: one key is held by one hand only`); };
  /** Watch a move until `step` or the words end it. `step(row, p)` answers why it is over, or null. */
  const watch = async (slot, start, until, step, options) => {
    for (;;) {
      if (aborted) return aborted;
      if (over()) return aborted = 'the session ended';
      if (performance.now() >= until) return 'timed out';
      const row = await look(slot), p = spot(row), why = interruption(start, row, options);
      if (why) return why;
      if (spot(start) && !p) return 'the tool left the view';
      const ended = await step(row, p);
      if (ended) return ended;
      await delay(35);
    }
  };
  const px = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const moves = {
    async tipTo({hand, x, y, tolPx = 4, maxS = LIMITS.moveS, maxPx = LIMITS.maxPx}) {
      pointOf([x, y], 'x, y'); within([x, y]); number(tolPx, 'tolPx', 2, 60); number(maxS, 'maxS', .2, LIMITS.hardS); number(maxPx, 'maxPx', 5, LIMITS.hardPx);
      free(['left', 'right', 'up', 'down']);
      const start = await takeHand(hand), until = performance.now() + maxS * 1000, first = spot(start);
      if (!first) throw new Refused(`The ${hand} tool is not in the picture`);
      if (px(first, [x, y]) > maxPx) throw new Refused(`That is ${Math.round(px(first, [x, y]))} px away; the travel limit is ${maxPx} px (maxPx, at most ${LIMITS.hardPx})`);
      let p = first, travelled = 0, speed = 20, idle = 0, ended = null, legs = 0;
      while (!ended) {
        const leg = arrowLeg(x - p[0], y - p[1], speed, tolPx, legs ? 2500 : 250);
        if (px(p, [x, y]) <= tolPx || !leg.length) { ended = px(p, [x, y]) <= tolPx * 1.5 ? 'reached' : 'as near as the arrow keys bring it'; break; }
        if (idle >= 3) { ended = 'no progress'; break; }
        const from = performance.now(), begin = p, longest = Math.max(...leg.map(l => l.ms));
        for (const l of leg) await key(l.key, true);
        // Down for their times, then until the drawn tip stands still.
        let still = 0;
        ended = await watch(hand, start, until, async (_, at) => {
          const ms = performance.now() - from;
          for (const l of leg) if (down.has(l.key) && ms >= l.ms) await key(l.key, false);
          travelled += px(at, p);
          still = px(at, p) < .6 ? still + 1 : 0;
          p = at;
          if (travelled > maxPx * 1.5) return 'travel limit';
          return ms > longest + 90 && still >= 3 ? 'still' : null;
        }, {contact: true});
        for (const l of leg) if (down.has(l.key)) await key(l.key, false);
        if (ended === 'still') ended = null;
        const moved = px(p, begin);
        if (moved > 1) { idle = 0; speed = Math.max(3, Math.min(400, moved / longest * 1000)); } else idle++;
        legs++;
      }
      return {ended, tip: p, offPx: Math.round(px(p, [x, y]) * 10) / 10, travelledPx: Math.round(travelled), presses: legs};
    },
    async feed({hand, key: name = 'W', until: goal = 'touch', maxS = LIMITS.moveS, maxMm = LIMITS.feedMm}) {
      const which = keyName(name);
      if (!['w', 's'].includes(which)) throw new Refused('feed holds W or S');
      if (!['touch', 'stop', 'none'].includes(goal)) throw new Refused('until is touch, stop or none');
      number(maxS, 'maxS', .1, LIMITS.hardS); number(maxMm, 'maxMm', .2, LIMITS.hardMm);
      free([which]);
      const start = await takeHand(hand), wanted = {touch: 1, stop: 2, none: 9}[goal];
      if (contactOf(start) >= wanted) return {ended: 'already ' + (stopWords(start)[0] ?? 'touching')};
      const from = performance.now(), limitS = Math.min(maxS, maxMm / LIMITS.steerMmPerS);
      let said = '', saidAt = from, p0 = null;
      await key(which, true);
      const ended = await watch(hand, start, from + limitS * 1000, async (row, p) => {
        if (contactOf(row) >= wanted) return 'contact: ' + (stopWords(row)[0] ?? 'touching');
        // Neither the depth words nor the drawn tip changing for a while: nothing is being fed.
        const now = JSON.stringify([row.lines.filter(l => l.kind === 'depth').map(l => l.text), row.tag]);
        if (now !== said || p && p0 && px(p, p0) > 1.5 || !p0) { said = now; p0 = p ?? [0, 0]; saidAt = performance.now(); }
        return performance.now() - saidAt > 2500 ? 'no progress' : null;
      }, {stop: goal !== 'none'});
      await key(which, false);
      return {ended: ended === 'timed out' && limitS < maxS ? 'travel limit' : ended, heldS: Math.round((performance.now() - from) / 100) / 10};
    },
    async stroke({hand, path: points, apply = false, feed = false, pxPerS = LIMITS.strokePxPerS, tolPx = 6, maxS = LIMITS.actS, maxPx = LIMITS.maxPx}) {
      if (!Array.isArray(points) || !points.length || points.length > 8) throw new Refused('path is 1 to 8 points');
      points.forEach(p => { pointOf(p, 'a point of path'); within(p); });
      number(pxPerS, 'pxPerS', 2, 120); number(tolPx, 'tolPx', 2, 60); number(maxS, 'maxS', .2, LIMITS.hardS); number(maxPx, 'maxPx', 5, LIMITS.hardPx);
      if (button) throw new Refused('A pointer button is already down');
      free([...(apply ? ['space'] : []), ...(feed ? ['w'] : [])]);
      const start = await takeHand(hand), first = spot(start);
      if (!first) throw new Refused(`The ${hand} tool is not in the picture`);
      const way = [first, ...points], {length} = along(way, 0), until = performance.now() + maxS * 1000;
      if (length > maxPx) throw new Refused(`That path is ${Math.round(length)} px long; the travel limit is ${maxPx} px (maxPx, at most ${LIMITS.hardPx})`);
      const grab = first.map(Math.round);
      await judgePath(points);
      await glide(grab, 120);
      const {place, control} = await judgePoint(grab, 'press');
      if (place !== 'field' || control) throw new Refused('Something printed on the field covers the tip: move the tool or the view first');
      await pressButton('left');
      if (feed) await key('w', true);
      if (apply) await key('space', true);
      // The pointer goes on along the path only while the drawn tip keeps up with it: a tool that is held up is not pulled ahead of.
      let s = 0, last = performance.now(), movedAt = last, p = first, travelled = 0;
      const ended = await watch(hand, start, until, async (_, at) => {
        const now = performance.now(), goal = along(way, s).at;
        travelled += px(at, p);
        if (px(at, p) > .8) movedAt = now;
        p = at;
        if (travelled > maxPx * 1.5) return 'travel limit';
        if (s >= length && px(at, way.at(-1)) <= tolPx) return 'reached';
        if (now - movedAt > 1200) return s >= length ? 'stopped short of the end' : 'no progress';
        if (px(at, goal) < 14 && s < length) {
          s = Math.min(length, s + pxPerS * Math.min(.2, (now - last) / 1000));
          const [gx, gy] = along(way, s).at, to = [Math.round(grab[0] + gx - first[0]), Math.round(grab[1] + gy - first[1])];
          if (to[0] !== pointer.x || to[1] !== pointer.y) await mouse('mouseMoved', ...to);
        }
        last = now;
        return null;
      });
      if (apply && down.has('space')) await key('space', false);
      if (feed && down.has('w')) await key('w', false);
      await releaseButton();
      return {ended, tip: p, offPx: Math.round(px(p, way.at(-1)) * 10) / 10, travelledPx: Math.round(travelled), ofPx: Math.round(length)};
    },
    async hold({hand, keys, ms, keep}) {
      if (!Array.isArray(keys) || !keys.length || keys.length > 4) throw new Refused('keys is a list of 1 to 4 keys');
      const names = keys.map(keyName);
      if (names.some(name => !HOLDS.has(name))) throw new Refused(`Only ${[...HOLDS].join(' ')} can be held`);
      number(ms, 'ms', 50, LIMITS.hardS * 1000); free(names);
      const start = await takeHand(hand), from = performance.now();
      for (const name of names) await key(name, true);
      const ended = await watch(hand, start, from + ms, async () => null, {stop: false});
      for (const name of names) if (down.has(name) && !keep.includes(name)) await key(name, false);
      return {ended: ended === 'timed out' ? 'done' : ended, heldS: Math.round((performance.now() - from) / 100) / 10};
    },
  };

  // --- observations ---
  const painter = new Worker(__filename, {workerData: {pictures: true}}), painting = new Map();
  painter.on('message', ({id, ...done}) => { const {resolve, reject} = painting.get(id); painting.delete(id); if (done.error) reject(new Error(done.error)); else resolve(done); });
  painter.on('error', error => { for (const {reject} of painting.values()) reject(error); painting.clear(); });
  const seen = new Map(), costs = [];
  const observe = async seq => {
    const t0 = performance.now(), raw = await eyes('screen()'), t1 = performance.now(), wall = Date.now();
    const image = await capture(), t2 = performance.now(), after = await eyes('serial()');
    const {width: w, height: tall} = image.getSize(), scale = w / width, [l, t, r, b] = raw.screen.pane ?? [0, 0, width, height], names = {app: file('obs', seq + '-app.png'), field: file('obs', seq + '-field.png')};
    const box = [Math.max(0, l * scale), Math.max(0, t * scale), Math.min(w, r * scale), Math.min(tall, b * scale)].map(Math.round), bits = image.toBitmap();
    const done = new Promise((resolve, reject) => painting.set(seq, {resolve, reject}));
    painter.postMessage({id: seq, bits, stride: w, files: [{name: names.app, box: [0, 0, w, tall], shrink: scale}, {name: names.field, box}]});
    const t3 = performance.now(), {encodeMs, writeMs} = await done;
    const buttons = raw.controls.filter(c => c.region !== 'other' && !forbidden(c)).map(({label, at, pressed, off}) => ({label, at, ...(pressed ? {pressed} : {}), ...(off ? {off} : {})}));
    const cost = {readMs: t1 - t0, captureMs: t2 - t1, copyMs: t3 - t2, encodeMs, writeMs, wall};
    costs.push(Object.fromEntries(Object.entries(cost).map(([name, value]) => [name, Math.round(value)])));
    const row = expose({...names, fieldScale: scale, frame: {before: raw.frame.before, after}, t: {app: raw.t.app, wall: new Date(wall).toISOString()}, screen: {...raw.screen, buttons}, drawn: raw.drawn});
    if (report.display.seen.at(-1)?.display !== row.screen.display) report.display.seen.push({display: row.screen.display ?? null, from: seq, at: row.t.wall});
    seen.set(seq, {wall, hands: row.screen.hands});
    if (seen.size > 400) seen.delete(seen.keys().next().value);
    return row;
  };

  // --- the loop ---
  const report = {dir, idleS, display: {asked: display, seen: []}, startedAt: new Date().toISOString(), commands: {}, ended: null, released: []};
  let next = 1, lastAt = Date.now(), finishedAt = null, keepTimer = null, notice = null;
  const read = async seq => { try { return JSON.parse(await fs.promises.readFile(file('in', seq + '.json'), 'utf8')); } catch (error) { if (error.code === 'ENOENT') return null; return {cmd: null, bad: String(error.message)}; } };
  put(file('ready.json'), {at: new Date().toISOString(), window: [width, height], idleS});
  try {
    while (!report.ended) {
      if (over()) { report.ended = 'the session time is over'; break; }
      if (Date.now() - lastAt > idleS * 1000) { report.ended = `no command for ${idleS} s`; break; }
      let command = await read(next);
      if (!command) {
        // A client that died between taking a number and writing its command does not stop the ones after it.
        if (await read(next + 1)) next++;
        else await delay(40);
        continue;
      }
      const seq = next++, received = Date.now(), {cmd} = command;
      lastAt = received;
      clearTimeout(keepTimer); keepTimer = null;
      events = []; began = performance.now(); aborted = null;
      const row = {seq, cmd, on: command.on ?? null, observed: seen.has(command.on) ? [`obs/${command.on}-app.png`, `obs/${command.on}-field.png`] : null, observationAgeS: seen.has(command.on) ? (received - seen.get(command.on).wall) / 1000 : null,
        why: command.why ?? null, command: command.args ?? null, received: new Date(received).toISOString(), decisionS: finishedAt === null ? null : (received - finishedAt) / 1000, appReceived: null, appStarted: null, appFinished: null};
      const clockNow = async () => { const m = /([\d.,]+) s simulated/.exec(await eyes('status()').catch(() => '')); return m ? Number(m[1].replaceAll(',', '')) : null; };
      row.appReceived = await clockNow();
      let result, keep = [];
      // A cancel that arrives while a command runs stops it at the next step.
      let watching = true;
      const watcher = (async () => { while (watching) { if ((await read(next))?.cmd === 'cancel') { aborted ??= 'cancelled'; return; } await delay(60); } })();
      try {
        if (!Object.hasOwn(COMMANDS, cmd ?? '')) throw new Refused(command.bad ? 'That command file is not JSON: ' + command.bad : `There is no command "${cmd}". Commands: ${Object.keys(COMMANDS).join(' ')}`);
        const args = command.args ?? {}, unknown = Object.keys(args).find(name => !COMMANDS[cmd].includes(name) && !ALWAYS.includes(name));
        if (unknown) throw new Refused(`${cmd} has no "${unknown}"; it has ${COMMANDS[cmd].join(', ') || 'no settings'}`);
        if (cmd === 'cancel') { result = {status: 'done', ended: 'released ' + ((await letGo()).join(', ') || 'nothing: nothing momentary was down')}; }
        else if (cmd === 'end') { report.ended = 'the operator ended it'; result = {status: 'done', ended: report.ended}; }
        else if (cmd === 'observe') {
          if (args.pointer) { within(pointOf(args.pointer, 'pointer')); await glide(args.pointer); }
          keep = [...down];
          result = {status: 'done'};
        } else {
          const shown = await eyes('display()');
          if (display && shown !== display) throw new Refused(`This take is ${display}, and the window shows the ${shown ?? 'labelled'} display: nothing is sent until it is back`);
          keep = (args.keep ?? []).map(keyName);
          if (keep.some(name => !MOMENTARY.has(name))) throw new Refused('keep is for keys held by hand; a G hold stays by itself');
          number(args.keepMs ?? LIMITS.keepMs, 'keepMs', 100, LIMITS.hardKeepMs);
          const base = seen.get(command.on);
          if (!base) throw new Refused('Say which observation this was decided on ("on": its number)');
          const age = (received - base.wall) / 1000, changes = changedSince(base, await eyes('cards()')), staleS = number(args.staleS ?? LIMITS.staleS, 'staleS', 1, 600);
          if (args.ifStale !== 'run' && (age > staleS || changes.length)) result = {status: 'STALE', ended: [age > staleS ? `observation ${command.on} is ${age.toFixed(0)} s old (staleS ${staleS})` : '', ...changes].filter(Boolean).join('; ') + '. Nothing was sent; look again.'};
          else {
            row.started = new Date().toISOString(); row.appStarted = await clockNow();
            const done = cmd === 'act' ? await run({events: args.events, maxS: args.maxS ?? LIMITS.actS, keep}) : await moves[cmd]({...args, keep});
            result = {status: aborted ? 'cancelled' : 'done', ...done};
          }
        }
      } catch (error) {
        if (error instanceof Refused) result = {status: 'REFUSED', ended: error.message};
        else { result = {status: 'error', ended: String(error.message ?? error).split('\n')[0].slice(0, 200)}; report.errors = (report.errors ?? []).concat({seq, error: String(error.stack ?? error).slice(0, 600)}); }
        keep = [];
      } finally { watching = false; await watcher; }
      if (aborted || result.status !== 'done') keep = [];
      await letGo(keep);
      const held = [...down].filter(name => MOMENTARY.has(name)), keepMs = Math.min(LIMITS.hardKeepMs, command.args?.keepMs ?? LIMITS.keepMs);
      await delay(cmd === 'observe' ? 0 : 150);   // the last input's answer is on screen before the picture is taken
      const observation = report.ended ? null : await observe(seq).catch(error => ({error: String(error.message ?? error).slice(0, 200)}));
      if (notice) { result.notice = notice; notice = null; }
      if (down.size) result.down = [...down];
      if (held.length) result.keepsForMs = keepMs;
      Object.assign(row, {result, events, appFinished: observation?.t?.app ?? null, observation: observation && !observation.error ? [`obs/${seq}-app.png`, `obs/${seq}-field.png`] : null, observationText: observation, cost: costs.at(-1), finished: new Date().toISOString()});
      logRow(row);
      put(file('out', seq + '.json'), {seq, cmd, ...result, observation});
      finishedAt = Date.now();
      report.commands[cmd] = (report.commands[cmd] ?? 0) + 1;
      // Motion and power do not outlive an operator who has gone quiet.
      if (held.length) keepTimer = setTimeout(() => {
        const sent = events = [];
        began = performance.now();
        void letGo().then(async released => {
          notice = `${released.join(', ')} released: no command came for ${keepMs} ms`;
          const entry = {auto: 'keep timeout', after: seq, at: new Date().toISOString(), app: await clockNow(), released, events: sent};
          report.released.push(entry); logRow(entry);
        }).catch(error => logRow({auto: 'keep timeout', after: seq, error: String(error.message ?? error)}));
      }, keepMs);
    }
  } finally {
    clearTimeout(keepTimer);
    await painter.terminate();
    for (const name of [...down]) await key(name, false).catch(() => {});
    if (button) await releaseButton().catch(() => {});
    report.costs = costs;
    report.endedAt = new Date().toISOString();
    logRow({ended: report.ended ?? 'an error in the session', at: report.endedAt});
    put(file('ended.json'), {ended: report.ended ?? 'an error in the session', at: report.endedAt});
  }
  return report;
}

module.exports = {png, keepFieldCapture, serve, compile, forbidden, interruption, contactOf, changedSince, expose, arrowLeg, along, installEyes, EXPOSED, LIMITS, KEYS, MOMENTARY, Refused};
