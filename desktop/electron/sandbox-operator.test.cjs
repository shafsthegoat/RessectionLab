'use strict';
if (process.versions.electron && process.type === 'browser') return windowChecks();   // started by the test of the real window below
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {execFile, spawn} = require('node:child_process');
const zlib = require('node:zlib');
const {play} = require('./sandbox-hand-stream.cjs');
const {png, serve, handRows, handReceipts, compile, forbidden, trouble, interruption, contactOf, viewShift, changedSince, cells, unlike, expose, arrowLeg, along, EXPOSED, Refused} = require('./sandbox-operator.cjs');
const wait = ms => new Promise(r => setTimeout(r, ms));

test('a timeline runs in order, overlaps on request and leaves down only what it says', () => {
  const plan = compile([{down: 'W'}, {key: 'tab'}, {key: 'left', ms: 900}, {up: 'W'}]);
  assert.deepEqual(plan.ops.map(o => [o.at, o.key, o.down]), [[0, 'w', true], [0, 'tab', true], [60, 'tab', false], [60, 'left', true], [960, 'left', false], [960, 'w', false]]);
  assert.equal(plan.ops[0].ms, 960, 'a key knows how long it is down');
  assert.deepEqual(plan.down, []);
  assert.deepEqual(compile([{t: 0, key: 'space', ms: 800}, {t: 100, key: 'KeyS', ms: 300}]).ops.map(o => o.at), [0, 100, 400, 800]);
  assert.deepEqual(compile([{down: 'space'}]).down, ['space']);
  assert.deepEqual(compile([{up: 'space'}], {held: ['space']}).down, []);
});
test('a timeline that is too long, too fast, doubled or unknown is refused whole', () => {
  for (const [events, words] of [[[{key: 'W', ms: 6000}], /limit is 5 s/], [[{down: 'W'}, {down: 'W'}], /already down/], [[{up: 'W'}], /not down/], [[{key: 'F5'}], /no such key/], [[{key: 'meta'}], /no such key/],
    [[{down: 'tab'}], /pressed once/], [[{key: 'X', ms: 900}], /not held/], [[{drag: [[0, 0], [900, 0]], ms: 100}], /faster than a hand/], [[{release: true}], /No pointer button/], [[{key: 'W', force: 3}], /has no "force"/],
    [[{wheel: .5, at: [1, 1]}], /whole number/], [[{key: 'W', click: 'x'}], /exactly one/], [[], /at least one/], [[{press: [5, 5]}, {click: 'CUSA'}], /button down/], [[{press: [5, 5]}], /needs its release/], [[{key: 'left', shift: 'no'}], /true or false/]])
    assert.throws(() => compile(events), error => error instanceof Refused && words.test(error.message), JSON.stringify(events));
  assert.throws(() => compile([{wait: 100}], {maxS: 16}), /maxS/);
  assert.equal(compile([{key: 'W', ms: 14000}], {maxS: 15}).lengthMs, 14000);
});
test('nothing follows a change of tool or a Bring in one timeline', () => {
  for (const key of ['F', 'L', '[', ']']) {
    for (const after of [{key: 'W', ms: 200}, {down: 'space'}, {move: [300, 300]}, {key: 'F'}, {click: 'CUSA'}, {wheel: 1, at: [300, 300]}]) assert.throws(() => compile([{key}, {wait: 1000}, after]), /look at what it did first/, key + JSON.stringify(after));
    assert.equal(compile([{down: 'W'}, {key}, {wait: 1000}, {up: 'W'}]).lengthMs, 1060);
  }
});
test('a take refuses what discards, pauses, saves or shows what tissue hides, and anything it does not know', () => {
  const at = (region, label, tag = 'button', type = '') => forbidden({label, region, tag, type});
  for (const label of ['Reset', 'Confirm reset', 'Pause', 'Retry', 'Leave Sandbox', 'something new']) assert.ok(at('sandbox', label), label);
  for (const label of ['Resume', 'Keep working', 'Inspect cut', 'Navigate']) assert.equal(at('sandbox', label), null, label);
  for (const label of ['Withdraw left hand', 'Bring right hand', 'Let go right hand', 'left hand']) assert.equal(at('card', label), null, label);
  assert.ok(at('card', 'something new right hand'));
  assert.equal(at('tray', 'CUSA'), null);
  assert.ok(at('world', 'Intact head'));
  assert.ok(at('microscope', 'Inspection cutaway')); assert.ok(at('microscope', 'Operative surface material', 'select')); assert.ok(at('microscope', 'Microscope focus R', 'input', 'number'));
  assert.ok(at('microscope', 'Show hidden vessels', 'input', 'checkbox')); assert.ok(at('microscope', 'any words', 'label'), 'a label is judged as what it works');
  assert.equal(at('microscope', 'Field / magnification', 'input', 'range'), null);
  assert.equal(at('toolSettings', 'Jaw opening · mm', 'input', 'number'), null);
  assert.ok(at('toolSettings', 'x', 'label'));
  assert.equal(at('scan', 'Measure Axial'), null);
  for (const label of ['Cases', 'Open ⌘O', 'Layers', 'Export 3D PNG', 'Expand Axial T1', 'something new']) assert.ok(at('other', label), label);
  assert.equal(at('scan', 'Next Axial slice'), null); assert.match(at('scan', 'Axial slice position', 'input', 'range'), /arrows/);
  assert.equal(forbidden(null), null);
  for (const region of ['other', 'sandbox', 'toolSettings', 'microscope']) assert.match(at(region, 'Assisted', 'input', 'radio'), /not changed in a take/);
});

const line = (kind, text, extra) => ({kind, text, ...extra});
test('a move ends on the words of the card as they are now', () => {
  const at = (text, ...more) => ({lines: [line('depth', text), ...more], tag: null});
  assert.equal(contactOf(at('Surface 4.0 mm ahead')), 0);
  assert.equal(contactOf(at('Touching estimated bone at the tip · no load')), 1);
  assert.equal(contactOf(at('0.8 mm past the drawn surface along the shaft')), 1);
  assert.equal(contactOf(at('Surface 0.4 mm ahead · tissue <0.001 N')), 1);
  assert.equal(contactOf(at('Stopped on estimated bone at the tip · 0.58 N')), 2);
  assert.equal(contactOf(at('Surface 4.0 mm ahead', line('effect', 'Stopped at contact · it was on bone.'))), 0, 'a last effect is history');
  const free = at('Surface 4.0 mm ahead'), touching = at('Touching · tissue 0.01 N'), stopped = at('Stopped on estimated vein at the tip · 0.85 N');
  assert.equal(interruption(free, free, {contact: true}), null);
  assert.equal(interruption(free, at('Surface 4.0 mm ahead', line('effect', 'Stopped at contact · it was on bone.'))), null, 'nor does it end a move');
  assert.match(interruption(free, touching, {contact: true}), /^contact/);
  assert.equal(interruption(free, touching), null);
  assert.match(interruption(touching, stopped), /^stopped on estimated vein/);
  assert.equal(interruption(stopped, at('Stopped on estimated vein at the tip · 0.90 N')), null, 'the stop it started on');
});
const card = (tool, state, ...lines) => ({tool, state, lines});
test('what goes wrong with either hand ends any command', () => {
  const held = line('holding', 'Holding tissue · 0.80 N'), was = {hands: {left: card('Brain retractor', 'Inserted · inactive', held), right: card('Scalpel', 'Inserted · inactive')}};
  const now = (left, right) => ({hands: {left: left ?? was.hands.left, right: right ?? was.hands.right}});
  assert.equal(trouble(was, now()), null);
  assert.equal(trouble(was, now(null, card('Scalpel', 'Inserted · inactive', line('delay', 'Simulation behind · 0.3 s')))), null, 'a warning ends nothing');
  const late = now(null, card('Scalpel', 'Inserted · inactive', line('delay', 'Simulation behind · 1.1 s'), line('effect', 'Simulation behind. Motion not started. Release and retry.', {refused: true})));
  assert.equal(trouble(was, late), 'refused, simulation behind (right hand)');
  assert.equal(trouble({...late, said: {right: 5}}, {...late, said: {right: 5}}), null); assert.equal(trouble({...late, said: {right: 5}}, {...late, said: {right: 9}}), 'refused, simulation behind (right hand)', 'the same words said again');
  assert.match(trouble(was, now(null, card('Scalpel', 'Inserted · inactive', line('reason', 'The right instrument cannot be withdrawn')))), /^refused \(right hand\)/);
  assert.match(trouble(was, now(null, card('Bipolar', 'Inserted · inactive'))), /now has Bipolar/);
  assert.equal(trouble(was, now(null, card('Bipolar', 'Inserted · inactive')), {tool: true}), null);
  for (const lost of [[], [line('holding', 'Suction on · nothing gripped')]]) assert.match(trouble(was, now(card('Brain retractor', 'Inserted · inactive', ...lost))), /no longer holds/);
  assert.equal(trouble(was, now(card('Brain retractor', 'Inserted · inactive')), {hold: true}), null);
  // Held tissue that comes free is an ending under power and during a grasp as well; a free piece taken hold of, and a new force, are not.
  const holding = text => ({hands: {...was.hands, left: card('Tumor forceps', 'Inserted · inactive', line('holding', text))}}), attached = holding('Attached tissue · 0.009 N'), piece = holding('Free piece · <0.001 N');
  for (const ours of [{}, {power: ['left', 'right']}, {hold: true}]) assert.equal(trouble(attached, piece, ours), 'what the left hand holds has come free');
  assert.ok(changedSince(attached, piece).includes('what the left hand holds has come free'));
  for (const [then, next] of [[piece, piece], [attached, holding('Attached tissue · 0.004 N')], [holding('Nothing held'), piece]]) assert.equal(trouble(then, next), null);
  assert.match(trouble(was, now(null, card('Scalpel', 'Inserted · inactive', line('injury', 'Simulated tissue overload')))), /overload/);
  assert.match(trouble(was, now(null, card('Scalpel', 'Inserted · inactive', line('effect', 'Removed about 0.4 mm³', {tone: 'effect'})))), /no power on/);
  assert.equal(trouble(was, now(null, card('Scalpel', 'Inserted · active', line('effect', 'Removed about 0.4 mm³', {tone: 'effect'}))), {power: ['right']}), null);
  assert.match(trouble(was, now(null, card('Scalpel', 'Inserted · inactive', line('effect', 'Removed about 0.4 mm³', {tone: 'effect'}))), {power: ['left']}), /no power on \(right hand\)/, 'the power of the other hand is no excuse');
});
test('a tool that works by being moved changes tissue by design: in the hand that is moved, and nothing else is excused', () => {
  const idle = 'Inserted · inactive', took = line('effect', 'Removed tissue.', {tone: 'effect'}), was = {hands: {left: card('Scalpel', idle), right: card('Scalpel', idle)}};
  const now = (works, moved, ...lines) => ({hands: {...was.hands, right: card('Scalpel', idle, ...lines)}, works: {left: works, right: works}, moved});
  const catalogue = Object.fromEntries([...fs.readFileSync(path.join(__dirname, '../../src/resectionlab/surgical_tools.py'), 'utf8').matchAll(/_tool\('([^']+)', '[^']+', '[^']+', \[[^\]]*\], '(\w+)'/g)].map(m => [m[1], m[2]]));
  const by = ['Scalpel', 'Periosteal elevator', 'Dural scissors', 'Microsurgical dissector', 'Micro scissors', 'Tumor forceps', 'Bone flap holder', 'Membrane forceps'];
  assert.ok(by.every(tool => catalogue[tool]) && Object.keys(catalogue).length > 18);
  for (const [tool, effect] of Object.entries(catalogue)) {
    assert.equal(trouble(was, now(effect, ['right'], took)), by.includes(tool) ? null : 'tissue was changed with no power on (right hand): Removed tissue.', tool);
    for (const moved of [[], ['left'], undefined]) assert.match(trouble(was, now(effect, moved, took)), /no power on \(right hand/, `${tool}, not moved`);
  }
  assert.match(trouble(was, now(null, ['right'], took)), /no power on/, 'a tool the page does not know');
  // What still ends a stroke of a blade.
  for (const [ends, ...lines] of [[/overload/, took, line('injury', 'Simulated tissue overload')], [/^refused/, took, line('effect', 'Refused: outside the exposed region.', {refused: true})], [/^refused, simulation behind/, took, line('effect', 'Simulation behind. Motion not started. Release and retry.', {refused: true})]])
    assert.match(trouble(was, now('incise', ['right'], ...lines)), ends);
});
test('the first bite of a blade is a touch, also before any word of touching', () => {
  const at = (text, ...more) => ({lines: [line('depth', text), ...more], tag: null}), bite = line('effect', 'Removed tissue.', {tone: 'effect'});
  assert.equal(interruption(at('Surface 3.8 mm ahead'), at('Surface 0.0 mm ahead', bite), {contact: true}), 'contact: Removed tissue.');
  assert.equal(interruption(at('Surface 3.8 mm ahead'), at('Surface 0.0 mm ahead', bite)), null);
  assert.equal(interruption(at('Touching · tissue 4.4 N'), at('Touching · tissue 4.1 N', bite), {contact: true}), null, 'it was touching at the start');
  assert.equal(interruption(at('Surface 3.8 mm ahead', bite), at('Surface 3.0 mm ahead', bite), {contact: true}), null, 'the bite before is history');
});
test('a line that was cut off and is whole again is no new refusal, and a stop that was asked for is none', () => {
  const hands = (text, slot = 'right') => ({hands: {[slot]: card('Dissector', 'Inserted · inactive', line('effect', text, {refused: true}))}}), whole = 'Bring cancelled by input. Last reported right tip position: 6.5 mm from the pointed place.', cut = 'Bring cancelled by input. Last reported right …';
  assert.equal(trouble(hands(cut), hands(whole)), null); assert.equal(trouble(hands(whole), hands(cut)), null);
  assert.match(trouble(hands(cut), hands('Refused: outside the workspace')), /outside the workspace/);
  assert.match(trouble(hands('Refused'), hands('Refused: outside the workspace')), /outside the workspace/, 'a shorter line that was whole is another line');
  const none = {hands: {right: card('Dissector', 'Inserted · inactive')}};
  assert.match(trouble(none, hands(whole)), /cancelled by input/); assert.equal(trouble(none, hands(whole), {stop: true}), null); assert.match(trouble(none, hands('Refused: outside the workspace'), {stop: true}), /outside/);
});

test('a view that is only settling is the same view', () => {
  const view = more => JSON.stringify({position: [0, 0, 200], target: [0, 0, 0], up: [0, 1, 0], verticalFovDeg: 30, heightPx: 598, ...more}), from = view();
  assert.equal(viewShift(from, from), 0);
  for (const more of [{position: [.2, 0, 200]}, {target: [0, .3, 0]}, {up: [.004, 1, 0]}]) assert.ok(viewShift(from, view(more)) < 3, JSON.stringify(more));
  for (const more of [{position: [5, 0, 200]}, {target: [0, 1.2, 0]}, {up: [.05, 1, 0]}, {verticalFovDeg: 28}, {heightPx: 500}, {position: [0, 0, 190]}]) assert.ok(viewShift(from, view(more)) > 3, JSON.stringify(more));
  assert.equal(viewShift(from, null), Infinity);
});
test('a decision is stale when what was shown is no longer so', () => {
  const camera = x => JSON.stringify({position: [x, 0, 200], target: [0, 0, 0], up: [0, 1, 0], verticalFovDeg: 30, heightPx: 598});
  const then = {hands: {left: card('Brain retractor', 'Inserted · inactive', line('holding', 'Holding tissue · 0.80 N')), right: card('CUSA', 'Inserted · inactive', line('depth', 'Surface 2 mm ahead'))}, tag: 'Surface 2 mm ahead', selected: 'right', mode: 'Operate', view: camera(0), tips: {right: [500, 400]}};
  const now = more => ({...structuredClone(then), ...more});
  assert.deepEqual(changedSince(then, now()), []);
  assert.deepEqual(changedSince({...then, scan: '1 / 2 / 3,101/219'}, {...now(), scan: '1 / 2 / 4,102/219'}), ['the scan panes show another place']);
  assert.deepEqual(changedSince(then, now({tag: 'Surface 1.9 mm ahead', tips: {right: [502, 401]}})), []);
  for (const [more, words] of [[{tag: 'Touching · no load'}, /beside the tip/], [{selected: 'left'}, /left hand is selected/], [{mode: 'Navigate'}, /Navigate/], [{view: camera(5)}, /view/], [{tips: {right: [520, 400]}}, /tool has moved/],
    [{hands: {...then.hands, right: card('Scalpel', 'Inserted · inactive')}}, /Scalpel/], [{hands: {...then.hands, right: card('CUSA', 'Withdrawn')}}, /Withdrawn/], [{hands: {...then.hands, right: card('CUSA', 'Inserted · active')}}, /active/],
    [{hands: {...then.hands, right: card('CUSA', 'Inserted · inactive', line('effect', 'Refused: no', {refused: true}))}}, /Refused: no/], [{hands: {...then.hands, right: card('CUSA', 'Inserted · inactive', line('progress', 'Bringing it to the working point…'))}}, /Bringing/],
    [{hands: {...then.hands, left: card('Brain retractor', 'Inserted · inactive', line('holding', 'Suction on · nothing gripped'))}}, /no longer holds/]])
    assert.match(changedSince(then, now(more)).join(), words);
  // An answer that came while a tool was still being exchanged (O3, session 10, seq 105): the card had only stopped saying so, and nothing was over.
  const exchange = now({hands: {...then.hands, right: card('Scalpel', 'Withdrawn', line('progress', 'Changing the tool…'))}});
  assert.deepEqual(changedSince(exchange, {...structuredClone(exchange), hands: {...then.hands, right: card('Scalpel', 'Withdrawn')}}), ['right hand: its card no longer says "Changing the tool…"']);
  const a = Buffer.alloc(200 * 200 * 4, 90), b = Buffer.from(a);
  for (let y = 0; y < 60; y++) b.fill(200, y * 800, y * 800 + 240);
  assert.equal(unlike(cells(a, 200, [0, 0, 200, 200]), cells(a, 200, [0, 0, 200, 200])), 0);
  assert.ok(Math.abs(unlike(cells(a, 200, [0, 0, 200, 200]), cells(b, 200, [0, 0, 200, 200])) - .09) < .01);
});
test('only listed fields leave the bridge, and each has its reason', () => {
  assert.ok(EXPOSED.every(([name, why]) => name && why.length > 10));
  const raw = {app: 'a.png', accepted: {right: [1, 2, 3]}, frame: {before: 9}, t: {app: '3:20', engine: 9}, drawn: {left: null, right: {tip: [10, 20], enters: [1, 2], position: [1, 2, 3], force: 2}},
    screen: {status: 'Running', stateId: 'x', hands: {right: {tool: 'CUSA', material: 4, lines: [{kind: 'depth', text: 'Touching', revision: 88}]}}, notices: ['Paused']}};
  assert.deepEqual(expose(raw), {app: 'a.png', t: {app: '3:20'}, drawn: {left: null, right: {tip: [10, 20]}}, screen: {status: 'Running', hands: {right: {tool: 'CUSA', lines: [{kind: 'depth', text: 'Touching'}]}}, notices: ['Paused']}});
});
test('arrow legs and path points', () => {
  assert.deepEqual(arrowLeg(60, 0, 20, 4, 9000), [{key: 'right', ms: 2700}]);
  const both = arrowLeg(-30, 60, 20, 4, 9000);
  assert.deepEqual(both.map(l => l.key), ['left', 'down']);
  assert.ok(both[0].ms < both[1].ms);
  assert.deepEqual(arrowLeg(1, 1, 20, 4, 9000), []);
  assert.deepEqual(along([[0, 0], [10, 0], [10, 10]], 15), {at: [10, 5], length: 20});
});

const BEHIND = 'Simulation behind. Motion not started. Release and retry.';
/** A stand-in for the window: a tool that follows the arrow keys at one speed, a surface that W reaches, and the cards that say so. It answers the questions of
 * this bridge and of the one before it, so that a test can be run on both. */
function fakeApp() {
  const began = performance.now(), down = new Set(), sent = [];
  const s = {display: 'unassisted', hands: {left: {tool: 'Brain retractor', x: 300, y: 300, depth: 6}, right: {tool: 'CUSA', x: 600, y: 300, depth: 6}}, selected: 'right', keyboard: {place: 'field', control: null}, refusal: null, holding: null, sent, down, buttons: 0, frames: 0,
    grey: 90, hidden: false, works: {left: 'retract', right: 'remove'}, effects: {}, moves: {}, movedAt: {}, scrollable: true, onKey: null, slowCapture: 0, failCapture: null, loseUps: 0, setting: '4', focus: null, moveLabel: null, newAt: null, at: () => performance.now() - began};
  let last = began;
  const step = () => {
    const now = performance.now(), dt = (now - last) / 1000, h = s.hands[s.selected];
    last = now;
    h.x += 40 * dt * (down.has('ArrowRight') - down.has('ArrowLeft')); h.y += 40 * dt * (down.has('ArrowDown') - down.has('ArrowUp'));
    h.depth -= 5 * dt * (down.has('KeyW') - down.has('KeyS'));
  };
  const cardOf = slot => ({tool: s.hands[slot].tool, state: s.hands[slot].out ? 'Withdrawn' : 'Inserted · ' + (slot === s.selected && down.has('Space') ? 'active' : 'inactive'),
    lines: [...(slot === s.selected ? [line('depth', s.hands[slot].depth > .3 ? `Surface ${s.hands[slot].depth.toFixed(1)} mm ahead` : 'Touching · tissue 0.01 N')] : []), ...(s.delay ? [line('delay', s.delay)] : []), ...(slot === 'left' && s.holding ? [line('holding', s.holding)] : []), ...(slot === 'left' && s.progress ? [line('progress', s.progress)] : []), ...(s.effects?.[slot] ? [line('effect', s.effects[slot], {tone: 'effect'})] : []), ...(slot === 'right' && s.refusal ? [line('effect', s.refusal, {refused: true})] : [])]});
  const drawn = slot => s.hidden ? {tip: null, enters: [s.hands[slot].x + 9, s.hands[slot].y]} : {tip: [Math.round(s.hands[slot].x), Math.round(s.hands[slot].y)]}, tips = () => Object.fromEntries(['left', 'right'].map(slot => [slot, drawn(slot).tip]));
  const controls = {'right hand': ['card', [150, 200]], 'left hand': ['card', [150, 240]], 'Withdraw right hand': ['card', [150, 270]], Reset: ['sandbox', [150, 20]], Scalpel: ['tray', [150, 300]], Far: ['tray', [150, 350]], Cases: ['other', [50, 50]], 'Jaw opening · mm': ['toolSettings', [150, 400]]};
  const described = label => { const region = controls[label][0]; return {id: Object.keys(controls).indexOf(label) + 1, label, region, tag: region === 'toolSettings' ? 'input' : 'button', type: region === 'toolSettings' ? 'number' : '', off: false}; };
  const where = label => label === s.moveLabel?.label && s.at() > s.moveLabel.after ? [150, 500] : controls[label][1];
  const hands = () => {
    const cards = {left: cardOf('left'), right: cardOf('right')};
    if (s.injury) cards[s.injury.slot].lines.push(line('injury', s.injury.text));
    return cards;
  }, look = () => ({hands: hands(), tag: cardOf(s.selected).lines[0].text, mode: 'Operate', selected: s.selected, tips: tips(), view: 'v', works: s.works, said: s.said, moved: ['left', 'right'].filter(slot => Object.values(s.moves).includes(slot) || performance.now() - s.movedAt[slot] < 1750)});
  const eyes = {
    look: slot => slot ? {...cardOf(slot), tag: null, selected: s.selected, mode: 'Operate', drawn: drawn(slot)} : look(), cards: () => ({hands: hands()}), tips, hand: () => s.selected, cardOf: () => ({seen: true}), scrolled: () => '0',
    heard: () => [], seconds: () => +(s.at() / 1000).toFixed(1), paused: () => false, held: () => ({keys: [...down], buttons: s.buttons}),
    pointer: () => s.pointer ?? null,
    why: () => ({}), drawnFrom: () => null, beat: () => { s.beats = (s.beats ?? 0) + 1; const n = s.lapsed ?? 0; s.lapsed = 0; return n; },
    display: () => s.display, status: () => `Running · ${(s.at() / 1000).toFixed(1)} s simulated`, serial: () => ++s.frames, sinceNew: () => s.newAt === null ? null : s.at() - s.newAt, keyboard: () => s.focus ? {place: 'control', control: described(s.focus)} : s.keyboard,
    at: (x, y) => { const label = Object.keys(controls).find(l => Math.hypot(where(l)[0] - x, where(l)[1] - y) < 15); return {place: label ? 'panel' : x > 200 && x < 800 ? 'field' : 'panel', control: label ? described(label) : null}; },
    named: label => controls[label] ? [{...described(label), at: where(label), seen: label !== 'Far', ...(label === 'Far' ? {turn: s.scrollable ? {at: [120, 120], by: 100} : null, scroll: {at: [120, 120], by: 100}} : {}), value: s.setting}] : [],
    screen: () => ({t: {app: '0:01'}, look: look(), frame: {before: s.frames}, controls: [], drawn: {left: drawn('left'), right: drawn('right')}, screen: {display: s.display, status: 'Running', selected: s.selected, hands: hands(), pane: [200, 0, 800, 600]}}),
  };
  const mouse = p => { step(); sent.push({method: 'mouse', at: s.at(), ...p}); setTimeout(() => { s.pointer = [p.x, p.y]; }, s.pointerLag ?? 0);
    if (p.type === 'mouseDown') { s.buttons = p.button === 'left' ? 1 : 2; const hit = eyes.at(p.x, p.y).control; if (hit?.region === 'toolSettings') s.focus = hit.label; else if (hit?.region === 'card') { s.focus = null; if (/^(left|right) hand$/.test(hit.label)) s.selected = hit.label.split(' ')[0]; else s.onClick?.(hit.label); } }
    if (p.type === 'mouseUp') s.buttons = 0; };
  const capture = async () => {
    if (s.slowCapture) await wait(s.slowCapture);
    if (s.failCapture) throw Error(s.failCapture);
    const bits = Buffer.alloc(2000 * 1200 * 4, s.grey);
    return {getSize: () => ({width: 2000, height: 1200}), toBitmap: () => bits};
  };
  // The page of a hands file: the player itself, against a page that takes, steers and refuses as it is told to.
  const page = s.page = Object.assign(new EventTarget(), {__sandboxSession: {recordHands: () => { s.recorded = true; }}}); s.rows = [];
  page.addEventListener('sandbox-hand-sample', ({detail: r}) => { s.rows.push(r); const status = s.answer?.(r) ?? {take: 'anchored', sample: 'steered', end: 'ended'}[r.kind];
    page.dispatchEvent(new CustomEvent('sandbox-hand-receipt', {detail: {source: r.source, slot: r.slot, seq: r.seq, inputAt: r.inputAt, status, target: 'SECRET', goal: 'SECRET', ...(status === 'anchored' ? {position: [1, 2, 3], quaternion: [0, 0, 0, 1]} : {})}})); });
  return {s, mouse, capture, js: async code => { step(); if (/__sandboxHandPlayer/.test(code)) return new Function('window', 'return ' + code)(page); const call = /^window\.__operatorEyes\.(.*)$/s.exec(code); return call ? structuredClone(new Function('e', 'return e.' + call[1])(eyes)) : true; },
    send: async (method, p) => {
      step();
      if (method === 'dispatchMouseEvent' && p.type !== 'mouseWheel') return mouse({...p, type: {mouseMoved: 'mouseMove', mousePressed: 'mouseDown', mouseReleased: 'mouseUp'}[p.type]});
      sent.push({method, at: s.at(), ...p});
      if (method === 'insertText') s.setting = p.text;
      if (method !== 'dispatchKeyEvent') return;
      if (p.type === 'keyDown') { if (p.text && s.focus) s.setting = sent.at(-2)?.typed ? s.setting + p.text : p.text; sent.at(-1).typed = !!p.text; if (p.code) down.add(p.code); if (/^Arrow|^Key[WSQE]$/.test(p.code)) s.moves[p.code] = s.selected; if (p.code === 'Tab') s.selected = s.selected === 'left' ? 'right' : 'left'; s.onKey?.(p.code); }
      else if (s.loseUps-- > 0) throw Error('no answer');
      else { if (sent.at(-2)?.typed) sent.at(-1).typed = true; if (s.moves[p.code]) s.movedAt[s.moves[p.code]] = performance.now(); delete s.moves[p.code]; down.delete(p.code); }
    }};
}
async function withBridge(options, work) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'operator-')), app = fakeApp();
  let n = 0, last = null;
  const ask = (cmd, args = {}, extra = {}) => { const seq = ++n, at = path.join(dir, 'in', seq + '.json'); fs.writeFileSync(at + '.part', JSON.stringify({cmd, args, on: last?.observation?.id ?? last?.seq ?? null, ...extra})); fs.renameSync(at + '.part', at); return seq; };
  const answer = async seq => { const file = path.join(dir, 'out', seq + '.json'); for (let i = 0; i < 1500; i++) { if (fs.existsSync(file)) return last = JSON.parse(fs.readFileSync(file, 'utf8')); await wait(10); } throw Error('no answer ' + seq); };
  const served = serve({js: app.js, send: app.send, mouse: app.mouse, capture: app.capture, size: [1000, 600], over: () => false}, {dir, record: path.join(dir, 'record'), idleS: 60, play, ...options});
  try { await work({app: app.s, dir, ask, answer, tell: async (...a) => answer(ask(...a))}); if (!options?.idleS) await answer(ask('end')); return await served; }
  finally { await Promise.race([served.catch(() => {}), wait(options?.idleS ? 3000 : 10)]); fs.rmSync(dir, {recursive: true, force: true}); }
}
const pressed = (app, code) => app.sent.filter(e => e.type === 'keyDown' && (!code || e.code === code)), clicks = app => app.sent.filter(e => e.type === 'mouseDown');

test('the loop: look, move, feed, refuse, keep and time out', async () => {
  const report = await withBridge({display: 'unassisted'}, async ({app, dir, tell}) => {
    const first = await tell('observe');
    assert.equal(first.observation.screen.display, 'unassisted');
    assert.deepEqual(first.observation.drawn.right.tip, [600, 300]);
    const moved = await tell('tipTo', {hand: 'right', x: 640, y: 330, maxS: 8}, {why: {cue: 'c', decision: 'd'}});
    assert.equal(moved.ended, 'reached'); assert.equal(moved.status, 'done');
    assert.ok(Math.hypot(app.hands.right.x - 640, app.hands.right.y - 330) < 6);
    assert.match((await tell('feed', {hand: 'right', key: 'W', until: 'touch'})).ended, /^contact/);
    assert.equal(app.down.size, 0);
    const before = app.sent.length;
    assert.match((await tell('act', {events: [{key: 'left', ms: 100}, {click: 'Reset'}]})).ended, /Reset/);
    for (const click of [[50, 50], [1500, 50]]) assert.equal((await tell('act', {events: [{click}]})).status, 'REFUSED');
    assert.equal((await tell('act', {events: [{key: 'K'}]})).status, 'REFUSED');
    assert.equal((await tell('tipTo', {hand: 'right', x: 210, y: 330})).status, 'REFUSED');
    assert.equal((await tell('feed', {hand: 'right', depthMm: 3})).status, 'REFUSED');
    app.display = 'assisted';
    const other = await tell('observe');
    assert.match(other.observation.withheld, /unassisted/); assert.ok(!other.observation.app && !other.observation.screen, 'no picture and no word of another display');
    app.display = 'withheld';
    const covered = await tell('observe');
    assert.match(covered.observation.withheld, /no prepared brain surface/); assert.ok(!covered.observation.app && !covered.observation.screen, 'a covered field is said, not shown as an empty picture');
    app.display = 'unassisted';
    assert.equal(app.sent.length, before, 'a refused command sends nothing');
    await tell('observe');
    const kept = await tell('act', {events: [{down: 'space'}], keep: ['space'], keepMs: 900});
    assert.deepEqual(kept.down, ['space']); assert.ok(app.down.has('Space'));
    await wait(1100);
    assert.ok(!app.down.has('Space'), 'power is off without a further command');
    assert.match((await tell('observe')).notice, /space let go/);
    const rows = fs.readFileSync(path.join(dir, 'operator-log.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l)), hidden = fs.readFileSync(path.join(dir, 'record', 'operator-log.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l)), move = hidden.find(r => r.cmd === 'tipTo');
    assert.deepEqual(move.why, {cue: 'c', decision: 'd'});
    assert.ok(move.events.length >= 4 && move.events.every(e => e.mouse || e.ackMs >= e.ms) && move.decisionS >= 0 && move.observed.length === 2 && move.appFinished > move.appStarted && move.sha256.length === 2 && move.frame);
    assert.ok(rows.every(r => !r.cost && !r.frame && !('appReceived' in r) && !r.sha256), 'the operator\'s own log has no counts, costs or hidden clocks');
    assert.ok(rows.some(r => r.auto === 'keep timeout' && r.released.includes('space')));
  });
  assert.equal(report.ended, 'the operator ended it'); assert.equal(report.finished, true);
  assert.deepEqual(report.display.seen.map(d => d.display), ['unassisted', 'assisted', 'withheld', 'unassisted']);
});

// ---- the independent review of December 27 (RV2), part A: each of these failed on the bridge it read -------------------------------------
test('an answer says when its picture is the one before and how long nothing newer has been drawn', async () => {
  await withBridge({}, async ({app, tell}) => {
    const told = async () => { const {samePicture, pictureAgeMs} = (await tell('observe')).observation; return [samePicture, pictureAgeMs]; };
    assert.deepEqual(await told(), [false, undefined], 'the first picture is no repeat, and an age that is not known is not given');
    app.newAt = app.at(); await wait(400);
    const [same, age] = await told(); assert.equal(same, true); assert.ok(age >= 390 && age < 1000, String(age));
    const [, older] = await told(); assert.ok(older > age);
    app.grey = 120; app.newAt = app.at();
    const [next, young] = await told(); assert.equal(next, false); assert.ok(young < 390, String(young));
    // A newer moment is drawn while the picture is taken: whether it is on it is not known, so the age is the most it can be.
    app.newAt = app.at() - 2000; app.slowCapture = 300; setTimeout(() => { app.newAt = app.at(); }, 150);
    const [, most] = await told(); assert.ok(most >= 2290 && most < 3000, String(most));
  });
});
test('T1: after a failed exchange nothing of the command follows, and nothing follows it unseen', async () => {
  await withBridge({}, async ({app, tell}) => {
    const first = await tell('observe');
    app.scrollable = false;
    const tray = await tell('act', {events: [{key: 'S', ms: 100}, {click: 'Far'}, {wait: 200}], maxS: 10});
    assert.equal(tray.status, 'stopped', 'a partial result says so');
    // The chain goes on with what it had decided before: the picture it names is not the newest.
    const sent = app.sent.length;
    const late = await tell('act', {events: [{move: [527, 350]}, {key: 'F'}]}, {on: first.observation.id ?? first.seq});
    assert.equal(late.status, 'STALE'); assert.equal(app.sent.length, sent); assert.equal(pressed(app, 'KeyF').length, 0);
    // A refusal on the card in the middle of a timeline.
    app.onKey = code => { if (code === 'KeyS') setTimeout(() => { app.refusal = BEHIND; }, 60); };
    const refused = await tell('act', {events: [{key: 'S', ms: 400}, {wait: 300}, {key: 'right', ms: 300}, {key: 'space', ms: 300}, {key: 'F'}]});
    assert.equal(refused.status, 'stopped'); assert.match(refused.ended, /^refused, simulation behind \(right hand\)/);
    assert.equal(pressed(app, 'ArrowRight').length + pressed(app, 'Space').length + pressed(app, 'KeyF').length, 0);
    assert.equal(app.down.size, 0);
  });
});
test('a simulation that is behind: the warning leaves a command to its end, and only a motion that is not started ends one', async () => {
  // As the engine has it (docs/episode-stream-contract.md, native input admission): behind it carries out what it is told; far behind it starts nothing but what unloads the hand.
  const far = app => { app.delay = 'Simulation behind · 1.2 s'; app.onKey = code => { if (code !== 'KeyS') { app.refusal = BEHIND; app.said = {right: app.at()}; } }; };
  await withBridge({}, async ({app, tell}) => {
    const first = await tell('observe'); setTimeout(() => { app.delay = 'Simulation behind · 0.3 s'; }, 200);
    let o = await tell('act', {events: [{key: 'W', ms: 400}, {key: 'space', ms: 300}, {key: 'right', ms: 800}]});
    assert.equal(o.status, 'done', o.ended); assert.equal(pressed(app, 'Space').length, 1); assert.equal(pressed(app, 'ArrowRight').length, 1);
    const held = app.sent.findLast(e => e.type === 'keyUp' && e.code === 'ArrowRight').at - app.sent.findLast(e => e.type === 'keyDown' && e.code === 'ArrowRight').at; assert.ok(held > 780, `the stroke runs its time: ${held}`);
    assert.deepEqual(o.observation.screen.hands.right.lines.filter(l => l.kind === 'delay').map(l => l.text), ['Simulation behind · 0.3 s'], 'the operator reads how far behind it is');
    // Decided on a picture without the warning, begun under it: sent, with power, a grasp or a Bring as well.
    app.delay = null; await tell('observe'); app.delay = 'Simulation behind · 0.5 s'; o = await tell('act', {events: [{key: 'space', ms: 200}]}); assert.equal(o.status, 'done', o.ended);
    for (const key of ['G', 'F']) { o = await tell('act', {events: [{key}]}); assert.equal(o.status, 'done', key + ': ' + o.ended); }
    app.hands.right.depth = 6; o = await tell('feed', {hand: 'right', key: 'W', until: 'none', maxS: 1}); assert.equal(o.ended, 'done', JSON.stringify(first.status));
  });
  await withBridge({}, async ({app, tell}) => {
    await tell('observe'); far(app);
    let o = await tell('act', {events: [{key: 'W', ms: 1500}, {key: 'right', ms: 300}]});
    assert.equal(o.status, 'stopped'); assert.match(o.ended, /^refused, simulation behind \(right hand\): the engine is too far behind to start this motion.* cut short/); assert.equal(app.down.size, 0); assert.equal(pressed(app, 'ArrowRight').length, 0);
    // The refusal still stands on the card. Drawing back unloads the hand and goes through; one more motion is refused again, in the same words.
    o = await tell('act', {events: [{key: 'S', ms: 600}]}); assert.equal(o.status, 'done', o.ended);
    o = await tell('act', {events: [{key: 'W', ms: 1500}]}); assert.equal(o.status, 'stopped'); assert.match(o.ended, /^refused, simulation behind/); assert.ok(o.heldS < 1);
  });
});
test('an injury first visible after the last key stops the reply and releases kept power without dropping a passive hold', async () => {
  for (const slot of ['left', 'right']) await withBridge({}, async ({app, tell}) => {
    app.holding = 'Holding tissue · 0.80 N';
    await tell('observe');
    app.onKey = code => {
      if (code === 'KeyW') setTimeout(() => { app.injury = {slot, text: 'New simulated overload · pressure or strain exceeded the model limit.'}; }, 150);
    };
    const keep = slot === 'left' ? ['space'] : [];
    const act = await tell('act', {events: [...keep.map(down => ({down})), {key: 'w', ms: 60}], keep});
    assert.equal(act.status, 'stopped', act.ended);
    assert.match(act.ended, new RegExp(slot + ' hand: New simulated overload'));
    assert.equal(app.down.size, 0);
    assert.equal(pressed(app, 'KeyG').length, 0);
    assert.equal((await tell('observe')).status, 'done');
    const back = await tell('act', {events: [{key: 's', ms: 60}]});
    assert.equal(back.status, 'done', back.ended);
  });
});
test('an interrupted Bring sends Escape even after F came up, leaving passive support alone', async () => {
  for (const delay of [100, 275]) await withBridge({}, async ({app, tell}) => {
    app.holding = 'Holding tissue · 0.80 N';
    await tell('observe');
    let travelling = false;
    app.onKey = code => {
      if (code === 'KeyF') {
        travelling = true;
        setTimeout(() => { app.injury = {slot: 'right', text: 'Scalp overloaded under the tool'}; }, delay);
      }
      if (code === 'Escape') travelling = false;
    };
    const act = await tell('act', {events: [{key: 'F'}]});
    assert.equal(act.status, 'stopped', act.ended);
    assert.match(act.ended, /overloaded/);
    assert.equal(travelling, false, 'releasing F alone does not retire the running Bring');
    assert.equal(pressed(app, 'Escape').length, 1);
    assert.equal(pressed(app, 'KeyG').length, 0);
    assert.equal(app.down.size, 0);
  });
});
test('T1: a lost hold, another tool in the hand or tissue changed without power ends a command', async () => {
  for (const [change, words] of [[app => { app.holding = 'Suction on · nothing gripped'; }, /no longer holds/], [app => { app.hands.left.tool = 'Scalpel'; }, /now has Scalpel/]]) await withBridge({}, async ({app, tell}) => {
    app.holding = 'Holding tissue · 0.80 N';
    await tell('observe');
    setTimeout(() => change(app), 250);
    const act = await tell('act', {events: [{key: 'space', ms: 1500}, {key: 'W', ms: 500}]});
    assert.equal(act.status, 'stopped'); assert.match(act.ended, words); assert.equal(app.down.size, 0); assert.equal(pressed(app, 'KeyW').length, 0);
  });
});
test('a blade goes on cutting while its hand is moved: the stroke runs to its end, a feed ends on the bite, and the other hand, a rest and a Bring are no strokes', async () => {
  // [tool's effect, whose card, when, what is sent, how it ends]
  const stroke = {events: [{key: 'W', ms: 300}, {key: 'right', ms: 1500}]}, held = app => app.sent.findLast(e => e.type === 'keyUp' && e.code === 'ArrowRight').at - app.sent.findLast(e => e.type === 'keyDown' && e.code === 'ArrowRight').at;
  for (const [effect, slot, after, cmd, args, ended] of [['incise', 'right', 200, 'act', stroke, /^done$/], ['dissect', 'right', 900, 'act', stroke, /^done$/], ['elevate', 'right', 900, 'act', stroke, /^done$/], ['grasp', 'right', 900, 'act', stroke, /^done$/],
    ['incise', 'left', 900, 'act', stroke, /no power on \(left hand/], ['remove', 'right', 900, 'act', stroke, /no power on \(right hand/], ['incise', 'right', 300, 'act', {events: [{key: 'I'}, {wait: 1000}]}, /no power on \(right hand/], ['incise', 'right', 300, 'act', {events: [{key: 'F'}]}, /no power on \(right hand/],
    ['incise', 'right', 300, 'feed', {hand: 'right', key: 'W', until: 'touch', maxS: 5}, /^contact: Removed tissue/], ['incise', 'right', 300, 'feed', {hand: 'right', key: 'W', until: 'none', maxS: 1}, /^done$/]])
    await withBridge({}, async ({app, tell}) => {
      app.works = {left: effect, right: effect};
      await tell('observe'); setTimeout(() => { app.effects = {[slot]: 'Removed tissue.'}; }, after);
      const o = await tell(cmd, args), what = `${effect}, ${slot} card, ${cmd} ${JSON.stringify(args)}: ${o.ended}`;
      assert.match(o.ended, ended, what); assert.equal(o.status, /done|contact/.test(ended.source) ? 'done' : 'stopped', what); assert.equal(app.down.size, 0);
      if (args === stroke) assert.equal(held(app) > 1400, o.status === 'done', what);
      if (cmd === 'feed' && args.until === 'touch') assert.ok(app.hands.right.depth > 3, 'it stops at the bite, not at the end of its travel');
    });
});
test('a command cut short because a motion was not started says so, how far it got and how to go on', async () => {
  const late = async (app, tell, cmd, args) => { app.refusal = null; await tell('observe'); setTimeout(() => { app.refusal = BEHIND; }, 1100); return tell(cmd, args); };
  await withBridge({}, async ({app, tell}) => {
    let o = await late(app, tell, 'act', {events: [{key: 'W', ms: 300}, {key: 'right', ms: 4000}], maxS: 5});
    assert.equal(o.status, 'stopped'); assert.match(o.ended, /^refused, simulation behind \(right hand\): .* cut short [\d.]+ s into 4\.3 s, in event 2 of 2 \(right held [\d.]+ of 4 s\)\. .*Observe until/);
    assert.ok(o.heldS > .8 && o.heldS < 2.5 && o.key.heldS < o.heldS && o.key.ofS === 4, JSON.stringify(o.key)); assert.equal(app.down.size, 0);
    o = await late(app, tell, 'feed', {hand: 'right', key: 'S', until: 'none', maxS: 3});
    assert.match(o.ended, /^refused, simulation behind \(right hand\): .* cut short [\d.]+ s into 3 s\./); assert.ok(o.heldS < 2.5);
    app.hands.right.depth = 6;
    o = await late(app, tell, 'stroke', {hand: 'right', path: [[app.hands.right.x + 150, app.hands.right.y]], maxS: 10});
    assert.match(o.ended, /^refused, simulation behind \(right hand\): .* cut short after \d+ of 150 px\./); assert.equal(o.ofPx, 150);
  });
});
test('T1: power excuses a change on the card of its own hand only, and only for as long as the app still reports the press', async () => {
  const change = 'Removed about 0.4 mm³.', steady = Array.from({length: 150}, (_, i) => ['left', 'right'].map(slot => sample(slot, i + 2, {active: slot === 'right' && i < 40}))).flat();
  // [which card, when (ms)], and whether it ends: the right hand has power until 800 ms.
  for (const [slot, at, ends] of [['right', 400, false], ['right', 1500, false], ['left', 400, true], ['right', 2700, true]]) {
    await withBridge({}, async ({app, tell}) => {
      await tell('observe'); setTimeout(() => { app.effects = {[slot]: change}; }, at);
      const o = await tell('hands', {rows: [take('left'), take('right'), ...steady]});
      assert.equal(o.status, ends ? 'stopped' : 'done', `hands, ${slot} at ${at}: ${o.ended}`); if (ends) assert.match(o.ended, new RegExp(`no power on \\(${slot} hand`));
    });
    await withBridge({}, async ({app, tell}) => {
      await tell('observe'); setTimeout(() => { app.effects = {[slot]: change}; }, at);
      const o = await tell('act', {events: [{key: 'space', ms: 800}, {key: 'W', ms: 2700}], maxS: 5});
      assert.equal(o.status, ends ? 'stopped' : 'done', `act, ${slot} at ${at}: ${o.ended}`); assert.equal(app.down.size, 0);
    });
  }
});
test('hands: a blade that its rows move cuts by design, one that they hold still does not, and a file cut short says how far it got', async () => {
  const rows = [take('left'), take('right'), ...Array.from({length: 100}, (_, i) => [sample('left', i + 2, {position: [0, 0, 0]}), sample('right', i + 2)]).flat()];
  for (const [slot, effect, ends] of [['right', 'incise', false], ['left', 'incise', true], ['right', 'remove', true]])
    await withBridge({}, async ({app, tell}) => {
      app.works = {left: effect, right: effect}; await tell('observe'); setTimeout(() => { app.effects = {[slot]: 'Removed tissue.'}; }, 900);
      const o = await tell('hands', {rows}); assert.equal(o.status, ends ? 'stopped' : 'done', `${slot} ${effect}: ${o.ended}`); if (ends) assert.match(o.ended, new RegExp(`no power on \\(${slot} hand`));
    });
  await withBridge({}, async ({app, tell}) => {
    await tell('observe'); setTimeout(() => { app.refusal = BEHIND; }, 700);
    const o = await tell('hands', {rows}); assert.match(o.ended, /^refused, simulation behind \(right hand\): .* cut short [\d.]+ s into 2 s\./); assert.ok(o.heldS < 1.9, String(o.heldS));
  });
});
test('A1: a cancel lets go of a G that is down, and a refusal of what a hold was to keep', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    await tell('observe');
    const running = ask('act', {events: [{down: 'G'}, {key: 'space', ms: 4000}], keep: ['g']});
    await wait(400);
    assert.ok(app.down.has('KeyG'));
    const cancel = ask('cancel');
    assert.equal((await answer(running)).status, 'cancelled');
    await answer(cancel);
    assert.deepEqual([...app.down], []);
    await tell('act', {events: [{down: 'G'}]});
    assert.deepEqual([...app.down], [], 'a key is not left down unless asked');
    const hold = ask('hold', {hand: 'right', keys: ['space'], ms: 3000, keep: ['space']});
    setTimeout(() => { app.refusal = 'Refused: outside the workspace'; }, 300);
    const refused = await answer(hold);
    assert.match(refused.ended, /^refused/); assert.equal(refused.status, 'stopped'); assert.equal(app.down.size, 0); assert.equal(refused.down, undefined);
  });
});
test('A1: a kept key goes at its time whatever else goes on: a picture that hangs, a look, a wait', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    await tell('observe');
    app.onKey = code => { if (code === 'Space') { app.slowCapture = 1500; app.on = app.at(); } };
    const kept = ask('act', {events: [{down: 'space'}], keep: ['space'], keepMs: 300});
    await answer(kept);
    const up = app.sent.find(e => e.type === 'keyUp' && e.code === 'Space');
    assert.ok(up && up.at - app.on < 900, `let go after ${Math.round(up?.at - app.on)} ms`);
    app.slowCapture = 0; app.onKey = null;
    await tell('observe');
    await tell('act', {events: [{down: 'space'}], keep: ['space'], keepMs: 700});
    const from = app.at();
    for (let i = 0; i < 4; i++) { await tell('observe'); await wait(200); }   // looking is not a reason to stay on
    const off = app.sent.filter(e => e.type === 'keyUp' && e.code === 'Space').at(-1).at;
    assert.ok(off > from - 900 && off - from < 800, `let go after ${Math.round(off - from)} ms of looking`);
  });
});
test('what follows a move waits until the page has the pointer there', async () => {
  await withBridge({}, async ({app, tell}) => {
    app.pointerLag = 80;
    await tell('observe');
    await tell('act', {events: [{move: [790, 590]}]});
    const of = (code, type = 'keyDown') => app.sent.findLast(e => e.type === type && e.code === code), arrived = (x, y) => app.sent.find(e => e.type === 'mouseMove' && e.x === x && e.y === y);
    // A key held about the move is held to its end; a key with its own time goes beside it.
    assert.equal((await tell('act', {events: [{down: 'W'}, {move: [210, 20]}, {up: 'W'}, {t: 30, key: 'left', ms: 60}]})).status, 'done');
    assert.ok(of('KeyW', 'keyUp').at >= arrived(210, 20).at + 80); assert.ok(of('ArrowLeft', 'keyUp').at < arrived(210, 20).at);
    // The shift of an orbit is down before the button and up after it, from however far the pointer comes.
    await tell('act', {events: [{drag: [[780, 580], [700, 560]], shift: true, button: 'right', ms: 200}]});
    const button = type => app.sent.findLast(e => e.type === type);
    assert.ok(of('ShiftLeft').at < button('mouseDown').at && of('ShiftLeft', 'keyUp').at > button('mouseUp').at);
    const f = await tell('act', {events: [{move: [230, 40]}, {key: 'F'}]});
    assert.equal(f.status, 'done'); assert.ok(of('KeyF').at >= arrived(230, 40).at + 80, 'F goes when the page has seen the pointer there');
    // So slow that the page has long had the pixel beside it when the last step goes out: that is not there yet.
    await tell('observe');
    const slow = await tell('act', {events: [{move: [233, 40], ms: 300}, {key: 'I'}]});
    assert.equal(slow.status, 'done'); assert.ok(of('KeyI').at >= arrived(233, 40).at + 80, 'nor one pixel short of it');
    await tell('observe');
    app.pointerLag = 5000;
    const lost = await tell('act', {events: [{move: [600, 500]}, {t: 10, key: 'F'}], maxS: 10}), presses = app.sent.filter(e => e.type === 'keyDown' && e.code === 'KeyF').length;
    assert.equal(lost.status, 'stopped'); assert.match(lost.ended, /did not arrive/); assert.equal(presses, 1, 'no F for a pointer the page has not seen arrive');
  });
});
test('a change of tool is over when the tool has come to rest, and the same refusal twice is refused twice', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    const right = app.hands.right;
    app.onKey = code => { if (code === 'KeyF') { const t0 = Date.now(), away = setInterval(() => { right.depth = 6 + (Date.now() - t0) / 100; if (Date.now() - t0 > 1500) clearInterval(away); }, 20); } };
    assert.equal((await tell('act', {events: [{key: 'F'}], maxS: 8})).ended, 'done');
    assert.ok(right.depth > 20.5, `still on its way at ${right.depth.toFixed(1)} mm`);
    app.onKey = code => { if (code === 'KeyF') app.refusal = 'There is no clear way to the working point'; };
    for (let i = 0; i < 2; i++) { const o = await tell('act', {events: [{key: 'F'}], maxS: 8}); assert.deepEqual([o.status, o.ended], ['stopped', 'refused (right hand): There is no clear way to the working point'], `time ${i + 1}`); }
  });
});

test('a Withdraw answers when the card says Withdrawn, also for the hand that is not selected, whose card says nothing on the way', async () => {
  await withBridge({}, async ({app, tell}) => {
    app.selected = 'left'; await tell('observe');
    app.onClick = () => setTimeout(() => { app.hands.right.out = true; }, 3000);
    let o = await tell('act', {events: [{click: 'Withdraw right hand'}], maxS: 2});
    assert.equal(o.ended, 'done'); assert.equal(o.observation.screen.hands.right.state, 'Withdrawn');
    app.hands.right.out = false; await tell('observe');
    app.onClick = () => setTimeout(() => { app.refusal = 'The right instrument cannot be withdrawn'; }, 1000);
    o = await tell('act', {events: [{click: 'Withdraw right hand'}]}); assert.equal(o.status, 'stopped'); assert.match(o.ended, /cannot be withdrawn/);
  });
});
test('escape by itself is a stop: sent on an old picture and with none, while anything with it is not', async () => {
  await withBridge({}, async ({app, tell, ask, answer}) => {
    await tell('observe');
    app.hands.right.x += 60;
    assert.equal((await answer(ask('act', {events: [{key: 'escape'}, {key: 'W'}]}, {on: '1zz'}))).status, 'REFUSED');
    app.hands.right.x += 60;
    for (const on of ['1zz', null]) { const o = await answer(ask('act', {events: [{key: 'escape'}]}, {on})); assert.deepEqual([o.status, o.ended], ['done', 'done']); }
    assert.equal(app.sent.filter(e => e.type === 'keyDown' && e.code === 'Escape').length, 2);
    assert.ok(!app.sent.some(e => e.code === 'KeyW'));
  });
});

const take = (slot, seq = 1, more = {}) => ({v: 1, source: 'A', slot, seq, tMs: 0, kind: 'take', jawOpeningMm: null, active: false, ...more});
const sample = (slot, seq, more = {}) => ({v: 1, source: 'A', slot, seq, tMs: 20 * seq, kind: 'sample', position: [0, 0, seq / 100], quaternion: [0, 0, 0, 1], jawOpeningMm: null, active: false, ...more});
const stream = (n, more) => [take('left'), take('right'), ...Array.from({length: n}, (_, i) => ['left', 'right'].map(slot => sample(slot, i + 2, more?.(slot, i + 2)))).flat()];
test('hands: only what the two-hands contract has gets to the page', () => {
  assert.equal(handRows(stream(5)).length, 12);
  assert.equal(handRows([take('left', 1, {position: [0, 0, 0], quaternion: [0, 0, 0, 1], mapping: 'return', speedMmPerSecond: 5}), {v: 1, source: 'A', slot: 'left', seq: 2, tMs: 9, kind: 'end'}]).length, 2);
  for (const [rows, words] of [[[], /1 to 20000/], [[{...take('left'), instrument: 'scalpel'}], /no "instrument"/], [[take('left'), sample('left', 2, {place: true})], /no "place"/], [[take('left'), {...sample('left', 2), kind: 'exchange'}], /kind is/], [[sample('left', 1)], /begins with a take/],
    [[take('left'), sample('left', 1)], /goes on from 1/], [[take('left'), sample('left', 3), sample('left', 4, {tMs: 10})], /never goes back/], [[take('left', 1, {active: true})], /neutral/], [[take('left'), sample('left', 2, {action: 'take', active: true})], /active false/],
    [[take('left'), sample('left', 2, {quaternion: [0, 0, 0, 2]})], /unit/], [[take('middle')], /slot is/]]) assert.throws(() => handRows(rows), words);
  assert.throws(() => handRows([take('left', 7)], new Map([['A left', 7]])), /goes on from 7/, 'a second file goes on where the page is');
  assert.deepEqual(handReceipts([{source: 'A', slot: 'left', seq: 1, status: 'anchored', position: [1], quaternion: [2], goal: 9}, {source: 'A', slot: 'right', seq: 1, status: 'steered', target: 9}, {source: 'A', slot: 'left', seq: 2, status: 'steered'}, {source: 'A', slot: 'left', seq: 3, status: 'steered'}]),
    [{source: 'A', slot: 'left', seq: [1, 1], count: 1, status: 'anchored', position: [1], quaternion: [2]}, {source: 'A', slot: 'right', seq: [1, 1], count: 1, status: 'steered'}, {source: 'A', slot: 'left', seq: [2, 3], count: 2, status: 'steered'}]);
});

test('hands: only a take can select jaw motion and malformed files fail before playback', () => {
  for (const jawMotionRevision of [1, 2])
    assert.equal(handRows([take('left', 1, {jawMotionRevision})])[0].jawMotionRevision, jawMotionRevision);
  for (const jawMotionRevision of [null, true, '2', 0, 1.5, 3])
    assert.throws(() => handRows([take('right'), take('left', 1, {jawMotionRevision})]), /Row 2.*jawMotionRevision/);
  assert.throws(() => handRows([take('right'), sample('right', 2, {jawMotionRevision: 1})]), /Row 2.*no "jawMotionRevision"/);
});

test('hands accepts a bounded pose stream only on the neutral take', () => {
  for (const poseSampleRevision of [1, 2])
    assert.equal(handRows([take('left', 1, {poseSampleRevision})])[0].poseSampleRevision, poseSampleRevision);
  for (const poseSampleRevision of [null, true, '2', 0, 1.5, 3])
    assert.throws(() => handRows([take('right'), take('left', 1, {poseSampleRevision})]), /Row 2.*poseSampleRevision/);
  assert.throws(() => handRows([take('right'), sample('right', 2, {poseSampleRevision: 2})]), /Row 2.*no "poseSampleRevision"/);
});

test('hands: a file is played on the page clock, and its end, a refusal, a halt and a cancel all end both hands', async () => {
  await withBridge({}, async ({app, dir, tell, ask, answer}) => {
    const ends = () => app.rows.filter(r => r.kind === 'end').map(r => r.slot).sort();
    await tell('observe');
    let o = await tell('hands', {rows: stream(20)});
    assert.deepEqual([o.status, o.ended, o.played.rows, o.played.sent, o.played.operatorLooked], ['done', 'done', 42, 42, false]);
    assert.deepEqual(o.receipts.filter(r => r.slot === 'left').map(r => [r.status, ...r.seq]), [['anchored', 1, 1], ['steered', 2, 21], ['ended', 22, 22]]);
    assert.ok(!JSON.stringify(o).includes('SECRET')); assert.ok(app.recorded);
    assert.deepEqual(ends(), ['left', 'right'], 'a hand the file leaves open is ended');
    const steps = app.rows.filter(r => r.slot === 'left' && r.kind !== 'end').map(r => r.inputAt); assert.ok(steps.slice(1).every((t, i) => Math.abs(t - steps[i] - 20) < 21));
    assert.equal((await tell('hands', {rows: stream(3)})).status, 'REFUSED', 'the page has had these seq');
    const next = (n, more) => { const top = Math.max(...app.rows.map(r => r.seq)); return stream(n, more).map(r => ({...r, seq: r.seq + top})); };
    app.rows.length = 1; app.rows[0] = {seq: 30};
    app.answer = r => r.kind === 'sample' && r.slot === 'right' && r.tMs >= 200 ? 'jump' : null;
    o = await tell('hands', {rows: next(100)});
    assert.equal(o.status, 'stopped'); assert.match(o.ended, /jump \(right hand, seq/); assert.ok(ends().includes('left')); assert.ok(app.rows.length < 60);
    app.answer = null; const count = app.rows.length;
    setTimeout(() => { app.refusal = BEHIND; }, 300);
    o = await tell('hands', {rows: next(150)});
    assert.equal(o.status, 'stopped'); assert.match(o.ended, /^refused, simulation behind /); assert.ok(o.played.seconds < 1.5); const after = app.rows.length; assert.ok(after - count < 120); await wait(150); assert.equal(app.rows.length, after, 'nothing is sent after it ended');
    app.refusal = null; await tell('observe');
    const asked = ask('hands', {rows: next(150)}); await wait(500); const stop = ask('cancel');
    o = await answer(asked); assert.equal(o.status, 'cancelled'); assert.ok(o.played.sent > 5 && o.played.sent < 150); assert.equal(app.rows.at(-1).kind, 'end'); await answer(stop);
    await tell('observe');
    assert.match((await tell('hands', {rows: next(900)})).ended, /lasts 18.0 s and maxS is 15/);
    assert.equal((await tell('hands', {rows: next(2), maxS: 90})).status, 'REFUSED');
    const log = fs.readFileSync(path.join(dir, 'record', 'operator-log.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l)), full = log.filter(r => r.hands);
    assert.ok(full.length >= 4 && full[0].record.dispatched.every(d => Number.isFinite(d.inputAt) && Number.isFinite(d.dispatchedAt)) && full[0].record.receipts[0].goal, 'the private record has every row');
  });
});

test('a command that begins a grasp answers when the jaws have stopped, and held tissue that comes free ends one', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    const close = later => { app.progress = 'Closing…'; setTimeout(() => { app.progress = null; app.holding = 'Attached tissue · 0.004 N'; }, later); };
    app.answer = r => { if (r.action === 'take') close(900); return null; };
    let from = performance.now(), o = await tell('hands', {rows: [take('left'), sample('left', 2), sample('left', 3, {action: 'take'})]});
    const lines = o => o.observation.screen.hands.left.lines.map(l => l.text);
    assert.equal(o.status, 'done'); assert.ok(performance.now() - from > 900); assert.ok(lines(o).includes('Attached tissue · 0.004 N') && !lines(o).includes('Closing…'));
    // The next command is not STALE for a stroke that ended after the picture.
    app.answer = r => { if (r.seq === 40) app.holding = 'Free piece · <0.001 N'; return null; };
    o = await tell('hands', {rows: stream(150).filter(r => r.slot === 'left').map(r => ({...r, seq: r.seq + 10}))});
    assert.deepEqual([o.status, o.ended], ['stopped', 'what the left hand holds has come free']); assert.ok(o.played.sent < 60); assert.equal(app.rows.at(-1).kind, 'end');
    // The same with the key. A stroke that goes on for longer is answered with its word still on the card.
    app.holding = null; app.answer = null; await tell('observe');
    app.onKey = code => { if (code === 'KeyG') close(700); };
    o = await tell('act', {events: [{key: 'G'}]}); assert.equal(o.status, 'done'); assert.ok(lines(o).includes('Attached tissue · 0.004 N'));
    app.holding = null; await tell('observe'); app.onKey = code => { if (code === 'KeyG') close(6000); };
    from = performance.now(); o = await tell('act', {events: [{key: 'G'}]});
    assert.equal(o.status, 'done'); assert.ok(lines(o).includes('Closing…')); assert.ok(performance.now() - from < 5500);
  });
});

test('hands: a page that loses its bridge ends both hands by itself', async () => {
  const page = Object.assign(new EventTarget(), {__sandboxSession: {recordHands() {}}}), rows = [];
  page.addEventListener('sandbox-hand-sample', ({detail: r}) => { rows.push(r); page.dispatchEvent(new CustomEvent('sandbox-hand-receipt', {detail: {...r, status: {take: 'anchored', sample: 'steered', end: 'ended'}[r.kind]}})); });
  const record = await new Function('window', `return (${play})`)(page)(stream(200));
  assert.equal(record.stopped.reason, 'lease'); assert.ok(rows.length < 180); assert.deepEqual(rows.slice(-2).map(r => r.kind), ['end', 'end']);
});

test('A1: a click does not hold up the release of a key', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    await tell('act', {events: [{t: 0, key: 'W', ms: 110}, {t: 0, click: 'left hand'}, {t: 0, wait: 700}]});
    const [on, off] = ['keyDown', 'keyUp'].map(type => app.sent.find(e => e.type === type && e.code === 'KeyW').at);
    assert.ok(off - on < 200, `${Math.round(off - on)} ms`);
  });
});
test('A1: a cancel is not queued behind other commands, and those are not sent', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    const seen = await tell('observe'), on = seen.observation.id ?? seen.seq;
    const running = ask('act', {events: [{key: 'space', ms: 3000}]}), look = ask('observe'), more = ask('act', {events: [{key: 'W', ms: 300}]}, {on}), cancel = ask('cancel');
    const from = performance.now();
    assert.equal((await answer(running)).status, 'cancelled');
    assert.ok(performance.now() - from < 2000);
    await answer(look); assert.notEqual((await answer(more)).status, 'done'); await answer(cancel);
    assert.equal(pressed(app, 'KeyW').length, 0);
  });
});
test('A1: a cancel in the middle of a glide presses nothing', async () => {
  for (const events of [[{down: 'space'}, {click: 'left hand'}, {wait: 1500}], [{drag: [[700, 500], [400, 300]], ms: 900}]]) await withBridge({}, async ({app, ask, answer, tell}) => {
    await tell('act', {events: [{move: [790, 20]}, {wait: 100}]}, {on: (await tell('observe')).observation.id ?? 1});
    await tell('observe');
    const before = app.sent.length, running = ask('act', {events}), first = () => app.sent.slice(before).find(e => e.type === 'mouseMove');
    for (let i = 0; !first(); i++) { assert.ok(i < 1000, 'the glide did not start'); await wait(2); }
    const cancel = ask('cancel');
    assert.equal((await answer(running)).status, 'cancelled');
    await answer(cancel);
    const after = clicks(app).filter(e => e.at > first().at && !(events[0].drag && e.x === 700));
    assert.equal(after.length, 0, JSON.stringify(after)); assert.equal(app.down.size, 0); assert.equal(app.buttons, 0);
  });
});
test('A1, A5: a control that has moved away from under the pointer is not pressed, and a number goes only where it was meant', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    app.moveLabel = {label: 'Scalpel', after: app.at() + 160};
    const moved = await tell('act', {events: [{click: 'Scalpel'}]});
    assert.notEqual(moved.status, 'done'); assert.equal(clicks(app).length, 0);
    app.moveLabel = null;
    assert.equal((await tell('act', {events: [{set: 'Jaw opening · mm', value: 5}]})).status, 'done');
    assert.equal(app.setting, '5');
    assert.deepEqual(clicks(app).slice(0, 3).map(e => e.clickCount), [1, 2, 3]);
    assert.equal(app.sent.filter(e => e.method === 'insertText').length, 0, 'typed as keys');
  });
});
test('A1: a release the window does not answer is sent again', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    app.onKey = code => { if (code === 'Space') app.loseUps = 2; };
    await tell('act', {events: [{key: 'space', ms: 200}]});
    assert.equal(app.down.size, 0);
    assert.equal(app.sent.filter(e => e.type === 'keyUp' && e.code === 'Space').length, 3);
  });
});
test('A1, A2: no bounded move goes by a tip that is not in sight, and one that goes out of sight ends it', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    app.hidden = true;
    const look = await tell('observe');
    assert.equal(look.observation.drawn.right, null, 'nothing is said of a hidden tip');
    for (const [cmd, args] of [['tipTo', {x: 640, y: 300}], ['stroke', {path: [[640, 300]], apply: true}], ['hold', {keys: ['space'], ms: 600}], ['feed', {key: 'W'}]]) assert.match((await tell(cmd, {hand: 'right', ...args})).ended, /not in sight/, cmd);
    assert.equal(app.sent.length, 0);
    app.hidden = false;
    await tell('observe');
    const hold = ask('hold', {hand: 'right', keys: ['space'], ms: 3000});
    setTimeout(() => { app.hidden = true; }, 300);
    const ended = await answer(hold);
    assert.match(ended.ended, /out of sight/); assert.equal(ended.status, 'stopped'); assert.equal(app.down.size, 0); assert.ok(!JSON.stringify(ended).includes('enters'));
  });
});
test('A1: a stroke ends on touching, and does not run ahead of the tool', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    await tell('observe');
    const touch = ask('stroke', {hand: 'right', path: [[640, 300]], pxPerS: 5});
    setTimeout(() => { app.hands.right.depth = 0; }, 400);
    assert.match((await answer(touch)).ended, /^contact/);
    app.hands.right.depth = 6;
    await tell('observe');
    const from = app.sent.length, stroke = await tell('stroke', {hand: 'right', path: [[680, 300]], apply: true});
    assert.equal(stroke.ended, 'no progress'); assert.equal(stroke.status, 'stopped');
    const xs = app.sent.slice(from).filter(e => e.type === 'mouseMove').map(e => e.x);
    assert.ok(Math.max(...xs) - 600 <= 20, String(Math.max(...xs)));
  });
});
test('A3: a command names the newest picture, and the field and both hands still look like it', async () => {
  await withBridge({}, async ({app, tell}) => {
    const first = await tell('observe');
    const act = {events: [{key: 'space', ms: 100}]};
    assert.equal((await tell('act', act, {on: null})).status, 'REFUSED');
    assert.equal((await tell('act', act, {on: first.observation.id ?? 1})).status, 'STALE', 'a newer picture');
    app.hands.left.tool = 'Scalpel';
    const swapped = await tell('act', {...act, ifStale: 'run'});
    assert.notEqual(swapped.status, 'done', 'there is no way round it');
    await tell('observe');
    app.hands.left.tool = 'Scalpel';
    app.hands.right.x += 60;
    assert.equal((await tell('act', act)).status, 'STALE', 'a tool that has moved');
    app.grey = 180;
    assert.equal((await tell('act', act)).status, 'STALE', 'a field that looks different');
    assert.equal((await tell('act', {...act, staleS: 600})).status, 'REFUSED');
    assert.equal(app.sent.length, 0);
    assert.equal((await tell('act', act)).status, 'done');
  });
});
test('A4: a fault tells the operator a fixed sentence and the record the rest', async () => {
  await withBridge({}, async ({app, dir, tell}) => {
    app.failCapture = 'ENOENT /private/secret/path.ts:12';
    const look = await tell('observe');
    app.failCapture = null;
    assert.match(look.observation.fault, /No picture/);
    fs.writeFileSync(path.join(dir, 'in', '77.json'), '{"cmd": "act", /private/secret');
    for (let i = 0; i < 200 && !fs.existsSync(path.join(dir, 'out', '77.json')); i++) await wait(10);
    for (const name of ['out/1.json', 'out/77.json', 'operator-log.jsonl']) assert.ok(!fs.readFileSync(path.join(dir, name), 'utf8').includes('secret'), name);
    assert.ok(fs.readFileSync(path.join(dir, 'record', 'operator-log.jsonl'), 'utf8').includes('secret/path.ts'));
  });
});
test('A5: a switch is true or false, not a word', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    assert.equal((await tell('stroke', {hand: 'right', path: [[640, 300]], apply: 'false'})).status, 'REFUSED');
    assert.equal(pressed(app).length, 0);
  });
});
test('a tool of the tray is clicked by its word, and nothing follows it in the command', async () => {
  await withBridge({}, async ({app, tell}) => {
    await tell('observe');
    assert.match((await tell('act', {events: [{click: 'Scalpel'}, {key: 'W', ms: 200}]})).ended, /look at what it did first/);
    assert.equal(app.sent.length, 0);
    assert.equal((await tell('act', {events: [{click: 'Scalpel'}]})).status, 'done');
    assert.equal(clicks(app).length, 1);
  });
});

test('the client: exit codes, the picture it names, a session not open yet, and an asker that is stopped', async () => {
  const file = path.join(__dirname, '../scripts/sandbox-operator-client.mjs');
  const run = (dir, ...args) => new Promise(resolve => execFile(process.execPath, [file, '--dir', dir, ...args], (error, out, err) => resolve({code: error?.code ?? 0, out, err})));
  const empty = fs.mkdtempSync(path.join(os.tmpdir(), 'operator-'));
  const early = await run(empty, 'observe', '--timeout', '1');
  assert.equal(early.code, 75); assert.match(early.err, /not opened yet.*Ask again/);
  fs.rmSync(empty, {recursive: true});
  const report = await withBridge({idleS: 1}, async ({app, dir}) => {
    const look = JSON.parse((await run(dir, 'observe')).out);
    assert.equal(look.observation.drawn.right.tip[0], 600);
    const blind = await run(dir, 'act', '{"events":[{"key":"W","ms":100}]}');
    assert.equal(blind.code, 2); assert.match(blind.err, /--on/);
    const stop = await run(dir, 'act', '{"events":[{"key":"escape"}]}');
    assert.equal(stop.code, 0, stop.err); assert.ok(app.sent.some(e => e.code === 'Escape'), 'a stop needs no picture');
    assert.equal((await run(dir, 'act', '{"events":[{"key":"escape"},{"key":"W"}]}')).code, 2);
    look.observation.id = JSON.parse((await run(dir, 'observe')).out).observation.id;
    const act = await run(dir, 'act', '{"events":[{"key":"W","ms":100}],"why":{"cue":"clear field"}}', '--on', look.observation.id);
    assert.equal(act.code, 0); assert.equal(JSON.parse(act.out).status, 'done');
    assert.equal((await run(dir, 'act', '{"events":[{"key":"W","ms":100}]}', '--on', look.observation.id)).code, 4);
    const id = JSON.parse((await run(dir, 'observe')).out).observation.id;
    assert.equal((await run(dir, 'act', '{"events":[{"click":"Reset"}]}', '--on', id)).code, 3);
    assert.match((await run(dir, 'history')).out, /act .*clear field/);
    const now = JSON.parse((await run(dir, 'observe')).out).observation.id;
    const asker = spawn(process.execPath, [file, '--dir', dir, 'act', '{"events":[{"key":"space","ms":4500}]}', '--on', now]);
    for (let i = 0; !app.down.has('Space'); i++) { assert.ok(i < 500, 'nothing was sent'); await wait(10); }
    asker.kill('SIGTERM');
    for (let i = 0; i < 100 && app.down.has('Space'); i++) await wait(10);
    assert.equal(app.down.size, 0, 'power does not outlive its asker');
  });
  assert.equal(report.ended, 'no command for 1 s'); assert.equal(report.finished, false, 'a session nobody ended is not a finished one');
});

// ---- a real hidden window: what is in sight, whose pointer capture a drag keeps, and what the wheel brings up ------------------------------
/** Runs in Electron: this file as the main process of a small page that is laid out by the panel's own style sheet. It prints what the bridge saw. */
function windowChecks() {
  const {app, BrowserWindow} = require('electron'), fs = require('node:fs'), path = require('node:path'), os = require('node:os');
  const {serve} = require('./sandbox-operator.cjs'), css = fs.readFileSync(process.env.PANEL_CSS, 'utf8');
  const hand = (slot, tool, more = '') => `<div class="sandbox-hand" data-hand="${slot}" title="SECRET"><button class="sandbox-hand-pick" aria-pressed="${slot === 'right'}" aria-label="SECRET"><strong>${slot} hand</strong><span>${tool}</span></button>
    <div class="sandbox-hand-row"><small class="sandbox-hand-state">Inserted · inactive</small><div class="sandbox-hand-actions"><button>Withdraw</button><button>Bring<kbd>F</kbd></button></div></div>${more}</div>`;
  const page = `<!doctype html><meta charset="utf-8"><style>${css} body{margin:0;background:#000;color:#ddd;font:12px sans-serif} .side{position:fixed;left:58px;top:94px;width:260px;height:596px;overflow-y:auto}
    .rl-viewer{position:fixed;left:323px;top:91px;width:479px;height:598px;background:#853} .pane{position:absolute;inset:0} .over{position:absolute;left:200px;top:120px;width:60px;height:20px;background:#fff}
    .practice-hud{position:absolute;right:10px;bottom:10px;background:#111}</style>
    <div class="side"><h2 style="height:46px;margin:0">Sandbox</h2><section class="surgical-panel sandbox-panel"><section class="sandbox-controls" aria-label="Sandbox controls">
      <div class="sandbox-top"><p class="sandbox-status" role="status">Running <span style="display:none">SECRET</span></p><div class="sandbox-actions"><button>Pause</button><button>Reset</button></div></div>
      <div class="sandbox-hands">${hand('left', 'Frazier suction', '<small class="sandbox-effect is-effect" title="SECRET">Hold taken.</small>')}${hand('right', 'A tool with a name far longer than the card is wide SECRET', '<small class="sandbox-depth">Surface 2.0 mm ahead</small><div class="tall"></div><div style="height:20px;overflow:auto"><div style="height:40px"></div><small class="sandbox-injury">SECRET</small></div>')}</div>
      <div aria-label="Input mode" class="practice-mode sandbox-mode"><button aria-pressed="true">Operate</button><button>Navigate</button></div>
      <div class="sandbox-tray"><p class="sandbox-tray-head"><strong>Right hand tools</strong></p><div class="sandbox-tray-scroll">${['Bone', 'Cut', 'Hold', 'Close'].map((g, i) => `<div class="sandbox-tray-group"><span class="sandbox-tray-label">${g}</span><span class="sandbox-tray-tools">${
        [0, 1, 2, 3, 4, 5].map(k => `<button class="sandbox-tool" aria-label="Long name ${i}${k} SECRET" title="SECRET"><span>Tool ${i}${k}</span><small>does ${k}</small></button>`).join('')}</span></div>`).join('')}</div></div>
      <div class="live-manipulation"><div class="live-manipulation-pad" role="application" aria-label="Manipulation pad" tabindex="0">Keys</div></div>
      <details class="surgical-note" aria-label="SECRET"><summary>Some views show the starting field</summary><p>SECRET</p></details></section>
      <details class="sandbox-tool-settings" open><summary>Tool settings</summary><label>Jaw opening · mm <input type="number" value="4"></label></details><div style="height:900px"></div><p class="surgical-note">SECRET</p></section></div>
    <div class="rl-viewer" data-field-display="unassisted"><div class="pane" data-accepted-tools="{}"><canvas width="479" height="598"></canvas></div><div class="over" style="display:none">12</div>
      <details class="practice-hud"><summary>16:57</summary><div>SECRET</div></details>
      <div class="rl-viewer-axial" style="position:absolute;left:497px;top:0;width:220px;height:240px"><output class="rl-viewer-slice-position" aria-label="SECRET" title="SECRET"><b>101</b><span>/219</span></output><button class="rl-pane-ruler" aria-label="Measure Axial" title="SECRET">r</button><button aria-label="Expand Axial T1">+</button>
        <div class="rl-viewer-slice-image" tabindex="0" aria-label="SECRET region" style="height:200px;background:#333"><svg style="position:absolute;pointer-events:none"><title>SECRET</title></svg><span class="rl-viewer-scale" style="display:block;width:47px"><i></i>10 mm</span></div>
        <div class="rl-slice-scrubber"><button aria-label="Next Axial slice">^</button><input type="range" aria-label="Axial slice position" title="SECRET"></div></div></div>
    <span class="status-frame" title="SECRET" style="position:fixed;right:4px;bottom:2px">Local research RAS  12.3  /  -7.1  /  81.5 mm</span>
    <script>
      const pane = document.querySelector('.pane'), log = window.heardByPage = [], q = s => document.querySelector(s);
      pane.dataset.steerProjection = JSON.stringify({position: [0, 0, -300], target: [0, 0, 0], up: [0, -1, 0], verticalFovDeg: 30});
      const shaft = [0, Math.SQRT1_2 * -1, 0, Math.SQRT1_2];   // the tools lie across the view
      const tool = (x, more) => ({instrument: 'x', position: [x, 0, 0], quaternion: shaft, inserted: true, visible: true, ...more});
      window.__episodeHarness = {lastDrawnFrame: {serial: 1, slots: {right: tool(20), left: tool(60)}}};
      window.cover = null;   // how far in front of the tip the tissue is drawn
      document.addEventListener('operative-surface-probe', e => e.detail.reply(window.cover === null ? null : [20 * (1 - window.cover / 300), 0, -window.cover]));
      let held = false;
      pane.addEventListener('pointerdown', e => { pane.setPointerCapture(e.pointerId); held = true; setTimeout(() => q('.live-manipulation-pad').focus({preventScroll: true})); log.push(['down', e.isTrusted, e.buttons, e.clientX, e.clientY]); });
      for (const t of ['gotpointercapture', 'lostpointercapture', 'pointercancel']) pane.addEventListener(t, () => { log.push([t]); if (t !== 'gotpointercapture') held = false; });
      pane.addEventListener('pointermove', e => { if (e.buttons) log.push([held && pane.hasPointerCapture(e.pointerId) ? 'moved' : 'lost', e.isTrusted, e.buttons, e.clientX, e.clientY]); });
      pane.addEventListener('pointerup', e => log.push(['up', e.isTrusted, e.buttons, e.clientX, e.clientY]));
      window.clicked = []; q('.rl-viewer-axial').addEventListener('mousedown', e => e.preventDefault());
      const step = n => { const b = q('.rl-viewer-slice-position b'); b.textContent = +b.textContent + n; };
      q('.rl-viewer-slice-image').addEventListener('pointerdown', e => { q('.status-frame').textContent = 'RAS  1.0  /  2.0  /  ' + e.offsetX.toFixed(1) + ' mm'; }); q('.rl-viewer-slice-image').addEventListener('wheel', e => step(-Math.sign(e.deltaY)));
      q('.rl-slice-scrubber button').addEventListener('click', () => step(1));
      for (const b of document.querySelectorAll('button')) b.addEventListener('click', e => { clicked.push((b.closest('[data-hand]')?.dataset.hand ?? '') + b.textContent); if (b.textContent === 'Withdraw') setTimeout(() => { b.closest('[data-hand]').querySelector('.sandbox-hand-state').textContent = 'Withdrawn'; }, 900); if (b.closest('.sandbox-controls')) q('.live-manipulation-pad').focus({preventScroll: true}); });
      q('.live-manipulation-pad').focus({preventScroll: true});
    </script>`;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  app.dock?.hide();
  app.whenReady().then(async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'operator-window-')), out = {};
    fs.writeFileSync(path.join(dir, 'page.html'), page);
    const win = new BrowserWindow({show: false, focusable: false, width: 1050, height: 720, useContentSize: true, webPreferences: {backgroundThrottling: false}}), wc = win.webContents;
    await wc.loadFile(path.join(dir, 'page.html'));
    wc.debugger.attach('1.3');
    const js = code => wc.executeJavaScript(code);
    const served = serve({js, send: (method, payload) => wc.debugger.sendCommand('Input.' + method, payload), mouse: e => wc.sendInputEvent(e), capture: () => wc.capturePage(undefined, {stayHidden: true, stayAwake: true}), size: [1050, 720], over: () => false}, {dir, record: dir + '/record', idleS: 60});
    let n = 0, last = null;
    const ask = (cmd, args = {}) => { const name = ++n + '.json'; fs.writeFileSync(dir + '/in/.' + name, JSON.stringify({cmd, args, on: last?.observation?.id ?? last?.seq})); fs.renameSync(dir + '/in/.' + name, dir + '/in/' + name); return name; };
    const answer = async name => { for (let i = 0; i < 2000; i++) { if (fs.existsSync(dir + '/out/' + name)) return last = JSON.parse(fs.readFileSync(dir + '/out/' + name, 'utf8')); await wait(10); } throw Error('no answer ' + name); }, tell = (...a) => answer(ask(...a));
    const said = o => { const {app, field, id, t, ...rest} = o.observation; return {...rest, clock: t.app}; };
    out.first = said(await tell('observe'));
    // The viewer's own event for a drawn frame: another moment of the world, then the same one drawn again and again, as for a view that moves.
    await js(`window.drawn = poseRevision => document.dispatchEvent(new CustomEvent('anatomy-frame', {detail: {engineFrame: {poseRevision}}})); drawn(1); window.again = setInterval(() => drawn(1), 50)`);
    await wait(700); out.old = said(await tell('observe')); await js(`clearInterval(again); q('canvas').style.background = '#a33'; drawn(2)`); out.young = said(await tell('observe'));
    // The page's own markup of an inspection (SandboxControls.tsx) and of a removal, each put on the card while a command runs.
    out.lines = [];
    for (const [name, html] of [['inspection', '<small role="status" class="sandbox-effect">At inspection · Cut bone visible</small>'], ['too soft', '<small class="sandbox-effect is-none">Nothing happened: the tool did not press hard enough to cut this tissue.</small>'],
      ['cut', '<small role="status" class="sandbox-effect">At inspection · Cut bone visible</small><small class="sandbox-effect is-effect">Cut tissue.</small>']]) {
      await js(`setTimeout(() => { q('.sandbox-hand[data-hand=left] .sandbox-effect').outerHTML = '<span class="put">${html}</span>'; }, 200)`);
      const {status, ended, observation} = await tell('act', {events: [{key: 'q'}, {wait: 700}]});
      out.lines.push([name, status, ended, observation.screen.hands.left.lines]);
      await js(`q('.put').outerHTML = '<small class="sandbox-effect is-effect" title="SECRET">Hold taken.</small>'`); await tell('observe');
    }
    // Which hand the inputs move, by the page's own events, and a blade's cut on either card meanwhile.
    out.blade = [];
    await js(`window.__episodeHarness.lastView = {catalog: [{id: 'x', effect: 'incise'}, {id: 'y', effect: 'retract'}]};
      window.addEventListener('keydown', e => { if (e.code === 'Tab') { e.preventDefault(); for (const b of document.querySelectorAll('.sandbox-hand-pick')) b.setAttribute('aria-pressed', String(b.getAttribute('aria-pressed') !== 'true')); } })`);
    const roll = [{key: 'q', ms: 500}, {wait: 400}], tabbed = [{down: 'w'}, {key: 'tab'}, {wait: 700}, {up: 'w'}, {key: 'tab'}];
    for (const [what, slot, events, tool = 'x'] of [['moved', 'right', roll], ['the other hand', 'left', roll], ['at rest', 'right', [{wait: 900}]], ['dragged', 'right', [{drag: [[500, 400], [560, 420]], ms: 700}]], ['the view dragged', 'right', [{drag: [[500, 400], [560, 420]], ms: 700, button: 'right'}]],
      ['held through Tab', 'right', tabbed], ['selected only', 'left', tabbed], ['wheel', 'right', [{wheel: 2, at: [500, 400]}, {wait: 700}]], ['a retractor', 'right', roll, 'y']]) {
      await wait(1800); await js(`for (const p of Object.values(window.__episodeHarness.lastDrawnFrame.slots)) p.instrument = '${tool}'`); await tell('observe');
      await js(`setTimeout(() => q('.sandbox-hand[data-hand=${slot}] .sandbox-hand-row').insertAdjacentHTML('afterend', '<small class="sandbox-effect is-effect bite">Removed tissue.</small>'), 450)`);
      const o = await tell('act', {events}); out.blade.push([what, o.ended, 'works' in o.observation.screen || 'moved' in o.observation.screen]);
      await js(`q('.bite')?.remove(); for (const b of document.querySelectorAll('.sandbox-hand-pick')) b.setAttribute('aria-pressed', String(b.closest('[data-hand]').dataset.hand === 'right'))`);
    }
    await js(`delete window.__episodeHarness.lastView; for (const p of Object.values(window.__episodeHarness.lastDrawnFrame.slots)) p.instrument = 'x'`); await tell('observe');
    out.tips = {};
    for (const cover of [.2, .8, 1.1, 5]) { await js(`cover = ${cover}`); out.tips[cover] = (await tell('observe')).observation.drawn; }
    await js('cover = null');
    const slots = 'window.__episodeHarness.lastDrawnFrame.slots';
    for (const [name, on, off] of [['tool in front', `${slots}.left = tool(5, {position: [5, 0, -20]})`, `${slots}.left = tool(60)`], ['label over it', `q('.over').style.display = ''; q('.over').style.left = '290px'; q('.over').style.top = '290px'`, `q('.over').style.display = 'none'`],
      ['out of the pane', `${slots}.right = tool(200)`, `${slots}.right = tool(20)`]]) { await js(on); out.tips[name] = (await tell('observe')).observation.drawn.right; await js(off); }
    // A scalpel seen from 11 degrees off its shaft: its handle stands beside the line of sight, not on it; from 2 degrees it is in the way.
    await js(`window.__episodeHarness.lastView = {catalog: [{id: 'scalpel', assembly: {parts: [[[0, 0, -22], [-.55, 0, -9.1], .48], [[-.55, 0, -9.1], [0, 0, 0], .42], [[0, 0, -43], [0, 0, -22], 1.2], [[0, 0, -143], [0, 0, -43], 4.2]]
      .map(([a0, b0, radius]) => ({a0, b0, a1: [0, 0, 0], b1: [0, 0, 0], radius}))}}]}`);
    for (const degrees of [11, 7, -7, 2]) { await js(`${slots}.right = tool(0, {instrument: 'scalpel', quaternion: [0, Math.sin(${degrees} * Math.PI / 360), 0, Math.cos(${degrees} * Math.PI / 360)]})`); out.tips['scalpel ' + degrees] = (await tell('observe')).observation.drawn.right; }
    // Jaws 2 mm apart, one end before the other as the eye sees them: 1.35 mm in front of the tip between them.
    await js(`window.__episodeHarness.lastView = {catalog: [{id: 'forceps', assembly: {parts: [-1, 1].map(side => ({a0: [side * .8, 0, -3], a1: [side * .25, 0, 0], b0: [0, 0, 0], b1: [side * .5, 0, 0], radius: .35}))}}]}; ${slots}.right = tool(20, {instrument: 'forceps', jawOpeningMm: 2})`);
    for (const cover of [.3, 1.2, 1.5, 5]) { await js(`cover = ${cover}`); out.tips['held ' + cover] = (await tell('observe')).observation.drawn.right; }
    await js(`cover = .3; ${slots}.left = tool(5, {position: [5, 0, -20]})`); out.tips['held, tool in front'] = (await tell('observe')).observation.drawn.right;
    await js(`cover = null; ${slots}.left = tool(60)`);
    // The jaws beside each other as the eye sees them, and a piece that bulges 1.5 mm between them and covers neither end (S4, session 36: 0.8 to 1.5 mm).
    await js(`window.bulge = null; document.addEventListener('operative-surface-probe', e => { if (bulge) e.detail.reply(Math.abs(e.detail.x - bulge[0]) <= 2 ? [20 * (1 - 1.5 / 300), 0, -1.5] : null); })`);
    for (const effect of ['grasp', 'coagulate']) {
      await js(`window.__episodeHarness.lastView.catalog[0].effect = '${effect}'; ${slots}.right = tool(20, {instrument: 'forceps', jawOpeningMm: 2, quaternion: [Math.SQRT1_2, 0, 0, Math.SQRT1_2]}); bulge = null`);
      const clear = (await tell('observe')).observation.drawn.right; await js(`bulge = [${clear.tip[0]}]`); out.tips['bulge ' + effect] = [clear, (await tell('observe')).observation.drawn.right];
    }
    await js('bulge = null');
    // A terminal surface at the tracked pixel. Cover is measured along the
    // camera ray from the first triangle, including at an oblique angle.
    await js(`window.__episodeHarness.lastView.catalog = [{id: 'ball', assembly: {parts: [
      {role: 'working', a0: [0,0,0], a1: [0,0,0], b0: [0,0,0], b1: [0,0,0], radius: 1.25}
    ]}}]; ${slots}.right = tool(20, {instrument: 'ball'});
    window.first = 'right';
    window.triangle = e => {
      const length = Math.hypot(20,300);
      e.detail.reply({slot: first, distance: length - 1.25, point: [20 - 25/length, 0, -375/length]});
    };
    document.addEventListener('operative-instrument-probe', triangle)`);
    for (const depth of [-.63, .5, 2]) {
      await js(`cover = (1.25 + ${depth}) * 300 / Math.hypot(20, 300)`);
      out.tips['ball ' + depth] = [(await tell('observe')).observation.drawn.right, await js('window.__operatorEyes.why().right')];
    }
    await js("cover = null; first = 'left'");
    out.tips.obstructed = [(await tell('observe')).observation.drawn.right, await js('window.__operatorEyes.why().right')];
    await js("document.removeEventListener('operative-instrument-probe', triangle)");
    // Two visible jaws with tissue between. Only the triangle beneath the
    // returned pixel matters, even on a tool without a grasp effect.
    await js(`window.__episodeHarness.lastView.catalog = [{id: 'pair', effect: 'coagulate', assembly: {parts: [-1,1].map(side => ({
      role: 'working', a0: [0,0,-2], a1: [side,0,0], b0: [0,0,0], b1: [side,0,0], radius: .35
    }))}}]; ${slots}.right = tool(20, {instrument: 'pair', jawOpeningMm: 2, quaternion: [Math.SQRT1_2, 0, 0, Math.SQRT1_2]});
    window.bulge = [${out.tips['ball -0.63'][0].tip[0]}];
    window.split = e => e.detail.reply(Math.abs(e.detail.x - bulge[0]) <= 2 ? null : {
      slot: 'right', distance: Math.hypot(18,300) - .3, point: [18, 0, -.3]
    });
    document.addEventListener('operative-instrument-probe', split)`);
    out.tips.split = (await tell('observe')).observation.drawn.right;
    await js("document.removeEventListener('operative-instrument-probe', split); bulge = null");
    // The ray through a jaw centre sees the near arm. One pixel towards
    // the end sees the cap. A different tool or tissue can still cover it.
    await js(`window.capY = ${out.tips.split.tip[1]};
    window.cap = e => {
      const {x, y, reply} = e.detail;
      if (x >= ${out.tips['ball -0.63'][0].tip[0]} - 2) return reply(null);
      const point = y < capY ? [18, -.24, -.18] : [18, .65, -.35];
      reply({slot: first, point, distance: Math.hypot(point[0], point[1], 300 + point[2])});
    };
    first = 'right';
    document.addEventListener('operative-instrument-probe', cap)`);
    out.tips.cap = (await tell('observe')).observation.drawn.right;
    await js("cover = 1");
    out.tips.buriedCap = (await tell('observe')).observation.drawn.right;
    await js("cover = null; first = 'left'");
    out.tips.blockedCap = (await tell('observe')).observation.drawn.right;
    await js("document.removeEventListener('operative-instrument-probe', cap)");
    await js(`${slots}.right = tool(20)`);
    out.clear = (await tell('observe')).observation.drawn.right;
    await js('heardByPage.length = 0');
    out.drag = {status: (await tell('act', {events: [{drag: [[500, 400], [600, 430]], ms: 500}]})).status, log: await js('heardByPage')};
    await js('heardByPage.length = 0');
    const drag = ask('act', {events: [{down: 'space'}, {drag: [[500, 400], [700, 400]], ms: 2000}]});
    await wait(900); const cancel = ask('cancel');
    out.cancelled = {status: (await answer(drag)).status, log: await js('heardByPage'), held: await js('window.__operatorEyes.held?.()')};
    await answer(cancel);
    await js('clicked.length = 0');
    out.tray = {ended: (await tell('act', {events: [{click: 'Tool 34'}], maxS: 10})).ended, clicked: await js('clicked'), screen: said(last).screen.tray};
    out.card = {ended: (await tell('act', {events: [{click: 'Withdraw left hand'}], maxS: 10})).ended, clicked: await js('clicked'), twice: (await tell('act', {events: [{click: 'Withdraw'}]})).ended};
    await js(`q('.side').scrollTop = 0`); await tell('observe');
    out.inputs = fs.readFileSync(dir + '/record/operator-log.jsonl', 'utf8').trim().split('\n').map(l => JSON.parse(l)).filter(r => r.cmd === 'act' && r.result.status === 'done').map(r => [r.events.filter(e => e.down || e.up || ['pressed', 'released', 'wheel'].includes(e.mouse)).length, r.heard.filter(e => e.type !== 'pointermove').length]);
    // The scan panes: stepped, wheeled and pointed into while a key is held; changed by themselves since the picture; a drag in one.
    const [ix, iy] = await js(`(r => [r.left + 60, r.top + 80])(q('.rl-viewer-slice-image').getBoundingClientRect())`), pad = () => js(`document.activeElement === q('.live-manipulation-pad')`), card = html => js(`q('.sandbox-depth').outerHTML = ${JSON.stringify(html)}`);
    await card('<small class="sandbox-depth">Surface 2.0 mm ahead</small><small class="sandbox-navigation" title="SECRET">Navigation · RAS 1.0 / 2.0 / 3.0 mm</small>');
    out.scan = {first: (await tell('observe')).observation.screen.scan, line: last.observation.screen.hands.right.lines};
    out.scan.step = [(await tell('act', {events: [{down: 'e'}, {click: 'Next Axial slice'}, {wheel: 2, at: [ix, iy]}, {click: [ix, iy]}, {up: 'e'}]})).ended, last.observation?.screen.scan, await pad()];
    await js('step(1)'); out.scan.stale = [(await tell('act', {events: [{key: 'e'}]})).status, last.ended];
    out.scan.no = []; for (const e of [{drag: [[ix, iy], [ix + 20, iy]]}, {click: 'Axial slice position'}, {click: 'Expand Axial T1'}]) { await tell('observe'); out.scan.no.push((await tell('act', {events: [e]})).status); }
    // Measure: the button, then two clicks. A click chosen on a picture from before the pane was magnified is not sent.
    await js(`{const image = q('.rl-viewer-slice-image'), say = text => { (q('.rl-pane-measure') ?? image.appendChild(Object.assign(document.createElement('output'), {className: 'rl-pane-measure'}))).textContent = text; }; let n = 0;
      q('.rl-pane-ruler').addEventListener('click', () => say('Click both edges.')); image.addEventListener('click', () => { if (++n === 2) say('6.8 mm in this plane, scan sampled at 1.0 mm'); });}`);
    await tell('observe'); const ruler = await tell('act', {events: [{click: 'Measure Axial'}]}), on = last.observation?.screen.scan.panes.axial.measured;
    await js(`q('.rl-pane-measure').remove()`); await tell('observe'); await js(`q('.rl-viewer-slice-image').appendChild(Object.assign(document.createElement('output'), {className: 'rl-pane-measure', textContent: 'Click both edges.'}))`);
    const old = (await tell('act', {events: [{click: [ix, iy]}]})).status; await tell('observe');
    const two = await tell('act', {events: [{click: [ix, iy]}, {click: [ix + 32, iy]}]}); out.scan.ruler = [ruler.ended, on, old, two.ended, last.observation?.screen.scan.panes.axial.measured, await pad()];
    // A warning that the simulation is behind, and a refusal of it that is said a second time in the same words (`data-said`, the card's own time of it).
    await js(`q('.sandbox-hand[data-hand=left] .sandbox-hand-row').insertAdjacentHTML('afterend', '<small class="sandbox-delay" role="status">Simulation behind · 0.3 s</small>')`);
    const warned = await tell('act', {events: [{key: 'q', ms: 300}]}); out.behind = [warned.ended, last.observation?.screen.hands.left.lines.filter(l => /behind/.test(l.text))];
    await js(`q('.sandbox-delay').outerHTML = '<small class="sandbox-effect is-refused late" data-said="5.5">Simulation behind. Motion not started. Release and retry.</small>'`); await tell('observe');
    out.behind.push((await tell('act', {events: [{key: 'q', ms: 300}]})).ended); await js(`setTimeout(() => { q('.late').dataset.said = '9.5'; }, 300)`);
    out.behind.push((await tell('act', {events: [{key: 'q', ms: 1500}]})).ended); await js(`q('.late').remove()`); await tell('observe');
    out.set = {...await tell('act', {events: [{set: 'Jaw opening · mm', value: 12.5}], maxS: 10}), observation: null, value: await js(`q('input').value`)};
    // The lease on held input: this process alive for 2.6 s of a held key, then hung for 2.6 s of another.
    await js(`window.pointed = null; window.addEventListener('pointermove', e => { pointed = [e.clientX, e.clientY]; }, true); window.fAt = []; window.addEventListener('keydown', e => { if (e.code === 'KeyF') fAt.push(pointed); }); window.blurs = []; window.addEventListener('blur', e => blurs.push(performance.now()))`);
    await tell('act', {events: [{move: [790, 680]}]});
    await js(`q('.tall').style.height = '400px'; q('.side').scrollTop = 1e4`);   // a card taller than most of the panel, whose first lines the header can cover
    out.bring = {ended: (await tell('act', {events: [{move: [330, 100]}, {key: 'F'}]})).ended, at: await js('fAt')};
    await js(`q('.tall').style.height = ''`);
    out.alive = {ended: (await tell('act', {events: [{key: 'space', ms: 2600}]})).ended, blurs: await js('blurs.length')};
    await js(`window.spaceAt = null; window.addEventListener('keydown', e => { spaceAt ??= performance.now(); })`);
    const held = ask('act', {events: [{key: 'space', ms: 4500}]});
    while (!await js('spaceAt')) await wait(20);
    for (const until = Date.now() + 2600; Date.now() < until;);
    const {status, ended} = await answer(held);
    out.hung = {status, ended, after: await js('blurs.map(at => at - spaceAt)'), down: await js('window.__operatorEyes.held().keys')};
    await tell('end');
    await served;
    fs.rmSync(dir, {recursive: true, force: true});
    console.log('RESULT ' + JSON.stringify(out));
    app.exit(0);
  }).catch(error => { console.log('FAILED ' + (error.stack ?? error)); app.exit(1); });
  setTimeout(() => app.exit(3), 90000);
}

const electron = path.join(__dirname, '../node_modules/.bin/electron');
test('in a real hidden window: only words in sight, only tips in sight, a drag that keeps the field, tools found with the wheel', {skip: !fs.existsSync(electron) && 'Electron is not installed', timeout: 100000}, async () => {
  const {ELECTRON_RUN_AS_NODE, ...env} = process.env, css = path.join(__dirname, '../src/SurgicalPanel.css');
  const printed = await new Promise((resolve, reject) => execFile(electron, [__filename], {env: {...env, PANEL_CSS: css}, maxBuffer: 1 << 26}, (error, out, err) => error ? reject(Error(out + err)) : resolve(out)));
  const out = JSON.parse(/^RESULT (.*)$/m.exec(printed)[1]);
  assert.ok(!JSON.stringify(out).includes('SECRET'), 'nothing hidden, collapsed, cut off, scrolled out, in a title or in an accessibility label');
  const {screen, clock, drawn} = out.first;
  assert.ok(!out.first.samePicture && !('pictureAgeMs' in out.first)); assert.ok(out.old.samePicture && out.old.pictureAgeMs >= 690, 'drawn again, not newer');
  assert.ok(!out.young.samePicture && out.young.pictureAgeMs < 690, JSON.stringify([out.young.samePicture, out.young.pictureAgeMs]));
  assert.equal(clock, '16:57'); assert.match(screen.hands.right.tool, /^A tool .*…$/); assert.deepEqual(screen.hands.left.lines, [{kind: 'effect', text: 'Hold taken.'}]);
  const [inspection, soft, cut] = out.lines;
  assert.deepEqual(inspection, ['inspection', 'done', 'done', [{kind: 'inspection', text: 'At inspection · Cut bone visible'}]]); assert.deepEqual(soft.slice(0, 3), ['too soft', 'done', 'done']);
  assert.equal(cut[1], 'stopped'); assert.match(cut[2], /no power on \(left hand\): Cut tissue/);
  const unasked = slot => `tissue was changed with no power on (${slot} hand): Removed tissue.`;
  assert.deepEqual(out.blade, [['moved', 'done'], ['the other hand', unasked('left')], ['at rest', unasked('right')], ['dragged', 'done'], ['the view dragged', unasked('right')], ['held through Tab', 'done'], ['selected only', unasked('left')], ['wheel', 'done'], ['a retractor', unasked('right')]].map(row => [...row, false]));
  assert.equal(screen.selected, 'right'); assert.equal(screen.status, 'Running');
  assert.ok(screen.buttons.some(b => b.label === 'Withdraw left hand') && !screen.buttons.some(b => /pause|reset/i.test(b.label)));
  assert.ok(screen.tray.tools.length > 3 && screen.tray.tools.every(t => /^Tool \d\d$/.test(t.label) && /^does \d$/.test(t.does)));
  const tip = drawn.right.tip;
  assert.ok(Math.abs(tip[0] - 562.5 - 20 / 300 * 299 / Math.tan(Math.PI / 12)) <= 1 && tip[1] === 390, String(tip));
  for (const cover of [.2, .8, 1.1, 5]) assert.equal(out.tips[cover].right, null, `${cover} mm of tissue in front`);
  for (const name of ['tool in front', 'label over it', 'out of the pane']) assert.equal(out.tips[name], null, name);
  assert.deepEqual([11, 7, -7].map(degrees => out.tips['scalpel ' + degrees]), Array(3).fill({tip: [563, 390]}), 'a tip that is seen past its own handle, also along its blade');
  assert.equal(out.tips['scalpel 2'], null, 'a tip behind its own handle');
  for (const cover of [.3, 1.2]) assert.deepEqual(out.tips['held ' + cover], drawn.right, `a piece between the jaws, ${cover} mm in front of the tip`);
  assert.ok(out.tips['bulge grasp'][0]); assert.deepEqual(out.tips['bulge grasp'][1], out.tips['bulge grasp'][0], 'the piece the jaws hold does not hide them');
  assert.ok(out.tips['bulge coagulate'][0]); assert.equal(out.tips['bulge coagulate'][1], null, 'jaws that hold nothing are in the tissue');
  assert.deepEqual(out.tips['ball -0.63'][0], drawn.right, 'a visible end gives the original projected pixel');
  for (const depth of [.5, 2])
    assert.deepEqual(out.tips['ball ' + depth], [null, 'surface ' + depth.toFixed(2) + ' mm in front']);
  assert.deepEqual(out.tips.obstructed, [null, 'left tool in front']);
  assert.ok(Math.abs(out.tips.split.tip[0] - drawn.right.tip[0]) > 2, 'reported a visible jaw pixel outside the covered gap');
  assert.ok(out.tips.cap?.tip[1] < out.tips.split.tip[1], 'visible cap beyond the jaw centre');
  assert.equal(out.tips.buriedCap, null);
  assert.equal(out.tips.blockedCap, null);
  for (const name of ['held 1.5', 'held 5', 'held, tool in front']) assert.equal(out.tips[name], null, 'the jaws themselves are covered: ' + name);
  assert.deepEqual(out.clear, drawn.right);
  // The order a person's mouse gives, with the page's own capture: got at the first move, lost once, after the button is up.
  const kinds = out.drag.log.map(e => e[0]), moves = out.drag.log.filter(e => e[0] === 'moved');
  assert.equal(out.drag.status, 'done'); assert.ok(!kinds.includes('lost') && !kinds.includes('pointercancel'));
  assert.deepEqual([kinds[0], kinds.filter(k => k === 'gotpointercapture').length, ...kinds.slice(-2)], ['down', 1, 'up', 'lostpointercapture']);
  assert.ok(moves.length > 10 && moves.every(e => e[1] === true && e[2] === 1)); assert.deepEqual(moves.at(-1).slice(3), [600, 430]);
  const stopped = out.cancelled.log.filter(e => e[0] === 'moved').at(-1);
  assert.equal(out.cancelled.status, 'cancelled'); assert.ok(stopped[3] < 660); assert.equal(out.cancelled.log.at(-1)[0], 'lostpointercapture');
  assert.deepEqual(out.cancelled.held, {keys: [], buttons: 0});
  assert.equal(out.tray.ended, 'done'); assert.deepEqual(out.tray.clicked, ['Tool 34does 4']); assert.ok(out.tray.screen.tools.some(t => t.label === 'Tool 34'));
  assert.equal(out.card.ended, 'done'); assert.deepEqual(out.card.clicked, ['Tool 34does 4', 'leftWithdraw']); assert.match(out.card.twice, /on both hand cards/);
  assert.ok(out.inputs.length >= 3 && out.inputs.every(([sent, had]) => sent === had && sent > 0), 'the record has the page\'s own moment of every input: ' + JSON.stringify(out.inputs));
  assert.deepEqual(out.scan.first, {ras: '12.3 / -7.1 / 81.5', panes: {axial: {slice: '101/219', at: out.scan.first.panes.axial.at, bar: '10 mm', barPx: 47}}}); assert.ok(out.scan.line.some(l => l.kind === 'navigation' && l.text === 'Navigation · RAS 1.0 / 2.0 / 3.0 mm'));
  assert.deepEqual([out.scan.step[0], out.scan.step[1].ras, out.scan.step[1].panes.axial.slice, out.scan.step[2]], ['done', '1.0 / 2.0 / 60.0', '104/219', true], 'and the keyboard stays with the hands');
  assert.equal(out.scan.stale[0], 'STALE'); assert.match(out.scan.stale[1], /scan panes show another place/); assert.deepEqual(out.scan.no, ['REFUSED', 'REFUSED', 'REFUSED']);
  assert.deepEqual(out.scan.ruler, ['done', 'Click both edges.', 'STALE', 'done', '6.8 mm in this plane, scan sampled at 1.0 mm', true], 'measured in a pane, on the picture that shows it magnified, with the keyboard left to the hands');
  assert.deepEqual(out.behind.slice(0, 3), ['done', [{kind: 'delay', text: 'Simulation behind · 0.3 s'}], 'done']); assert.match(out.behind[3], /^refused, simulation behind \(left hand\)/);
  assert.equal(out.set.status, 'done'); assert.equal(out.set.value, '12.5');
  assert.deepEqual(out.bring, {ended: 'done', at: [[330, 100]]}, 'F finds the pointer where the command put it');
  // A bridge that hangs with a key down: the window loses its focus within its lease, which ends held input in the app; a live one never does that.
  assert.deepEqual(out.alive, {ended: 'done', blurs: 0});
  assert.equal(out.hung.after.length, 1); assert.ok(out.hung.after[0] > 1400 && out.hung.after[0] < 2600, String(out.hung.after));
  assert.equal(out.hung.status, 'stopped'); assert.match(out.hung.ended, /let go of everything/); assert.deepEqual(out.hung.down, []);
});

test('files wait beside the app: a slow drive holds no key, and one that fails or falls behind ends the take and says so', async () => {
  const {appendFile} = fs.promises;
  try {
    fs.promises.appendFile = async (...a) => { await wait(500); return appendFile(...a); };
    await withBridge({}, async ({app, dir, tell}) => {
      await tell('observe'); await tell('act', {events: [{key: 'left', ms: 200}]});
      const [on, off] = ['keyDown', 'keyUp'].map(type => app.sent.find(e => e.type === type && e.code === 'ArrowLeft').at);
      assert.ok(Math.abs(off - on - 200) < 80, String(off - on));
      const rows = fs.readFileSync(path.join(dir, 'operator-log.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l).seq);
      assert.deepEqual(rows, [1, 2], 'the rows of a command are on the drive before its answer is');
    });
    fs.promises.appendFile = async () => { throw Error('ENOSPC'); };
    const full = await withBridge({idleS: 5}, async ({ask}) => { ask('observe'); await wait(1500); });
    assert.match(full.ended, /could not be written/); assert.equal(full.finished, false); assert.match(full.faults[0].error, /ENOSPC/);
    fs.promises.appendFile = () => new Promise(() => {});
    const from = Date.now(), stuck = await withBridge({idleS: 20, driveS: 1}, async ({ask}) => { ask('observe'); await wait(1500); });
    assert.match(stuck.ended, /waiting for 1 s/); assert.equal(stuck.finished, false); assert.ok(Date.now() - from < 5000, 'and it does not hang with it');
  } finally { fs.promises.appendFile = appendFile; }
});

test('a picture keeps its colours, cropped and at one pixel per window pixel', () => {
  // 4 x 4 BGRA, each 2 x 2 block one colour.
  const colours = [[10, 20, 30], [200, 0, 5], [0, 255, 0], [7, 7, 7]], bits = Buffer.alloc(64);
  for (let i = 0; i < 16; i++) { const [red, green, blue] = colours[(i >> 3) * 2 + ((i & 3) >> 1)]; bits.set([blue, green, red, 255], i * 4); }
  const read = body => {
    const width = body.readUInt32BE(16), height = body.readUInt32BE(20), size = body.readUInt32BE(33), raw = zlib.inflateSync(body.subarray(41, 41 + size)), out = [];
    for (let y = 0; y < height; y++) for (let x = 0; x < width * 3; x++) out.push(raw[y * (width * 3 + 1) + 1 + x] + (y ? out[(y - 1) * width * 3 + x] : 0) & 255);
    return {width, height, out};
  };
  assert.deepEqual(read(png(bits, 4, [0, 0, 4, 4], 2)), {width: 2, height: 2, out: colours.flat()});
  assert.deepEqual(read(png(bits, 4, [1, 1, 3, 3])), {width: 2, height: 2, out: colours.flat()});
});

test('hands: calibrated direct samples exclude return corrections, pose writes and action macros', () => {
  const anchor = {mapping:'direct',position:[-7,0,0],quaternion:[0,0,0,1]};
  assert.equal(handRows([take('left',1,anchor),sample('left',2,{active:true,jawOpeningMm:.5})]).length,2);
  for (const invalid of [{returnPathRevision:1},{poseSampleRevision:1},{jawMotionRevision:1},{position:undefined}])
    assert.throws(()=>handRows([take('left',1,{...anchor,...invalid})]),/direct/);
  assert.throws(()=>handRows([take('left',1,anchor),sample('left',2,{action:'take'})]),/direct/);
  assert.throws(()=>handRows([take('left',1,anchor),sample('left',2,{jawOpeningMm:'3'})]),/jaw/);
});

test('hands: return remains the default and the comparison mappings stay private', () => {
  for (const mapping of ['absolute','incremental','other',null])
    assert.throws(() => handRows([take('left', 1, {mapping})]), /Row 1.*mapping.*return/);
  for (const mapping of [undefined,'return'])
    assert.equal(handRows([take('left', 1, {mapping})]).length,1);
});

test('hands: choose the return path only at take', () => {
  for (const returnPathRevision of [1, 2])
    assert.equal(handRows([take('left', 1, {returnPathRevision})])[0].returnPathRevision, returnPathRevision);
  for (const returnPathRevision of [null, true, '2', 0, 1.5, 3])
    assert.throws(() => handRows([take('left', 1, {returnPathRevision})]), /Row 1.*returnPathRevision/);
  assert.throws(() => handRows([take('right'), sample('right', 2, {returnPathRevision: 2})]), /Row 2.*no "returnPathRevision"/);
});
