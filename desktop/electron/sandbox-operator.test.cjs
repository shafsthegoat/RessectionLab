'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {execFile} = require('node:child_process');
const zlib = require('node:zlib');
const {png, serve, compile, forbidden, interruption, contactOf, changedSince, expose, arrowLeg, along, installEyes, EXPOSED, Refused} = require('./sandbox-operator.cjs');

test('a timeline runs in order, overlaps on request and leaves down only what it says', () => {
  const plan = compile([{down: 'W'}, {key: 'tab'}, {key: 'left', ms: 900}, {up: 'W'}]);
  assert.deepEqual(plan.ops.map(o => [o.at, o.key, o.down]), [[0, 'w', true], [0, 'tab', true], [60, 'tab', false], [60, 'left', true], [960, 'left', false], [960, 'w', false]]);
  assert.deepEqual(plan.down, []);
  assert.deepEqual(compile([{t: 0, key: 'space', ms: 800}, {t: 100, key: 'KeyS', ms: 300}]).ops.map(o => o.at), [0, 100, 400, 800]);
  assert.deepEqual(compile([{down: 'space'}]).down, ['space']);
  assert.deepEqual(compile([{up: 'space'}], {held: ['space']}).down, []);
});
test('a timeline that is too long, too fast, doubled or unknown is refused whole', () => {
  for (const [events, words] of [[[{key: 'W', ms: 6000}], /limit is 5 s/], [[{down: 'W'}, {down: 'W'}], /already down/], [[{up: 'W'}], /not down/], [[{key: 'F5'}], /no key/], [[{key: 'meta'}], /no key/],
    [[{down: 'tab'}], /pressed once/], [[{key: 'X', ms: 900}], /not held/], [[{drag: [[0, 0], [900, 0]], ms: 100}], /faster than a hand/], [[{release: true}], /No pointer button/], [[{key: 'W', force: 3}], /has no "force"/],
    [[{wheel: .5, at: [1, 1]}], /whole number/], [[{key: 'W', click: 'x'}], /exactly one/], [[], /at least one/], [[{press: [5, 5]}, {click: 'CUSA'}], /button down/]])
    assert.throws(() => compile(events), error => error instanceof Refused && words.test(error.message), JSON.stringify(events));
  assert.throws(() => compile([{wait: 100}], {maxS: 16}), /maxS/);
  assert.equal(compile([{key: 'W', ms: 14000}], {maxS: 15}).lengthMs, 14000);
});
test('a take refuses what discards, pauses, saves or shows what tissue hides, and anything it does not know', () => {
  const sandbox = label => forbidden({label, region: 'sandbox', tag: 'button'});
  for (const label of ['Reset', 'Confirm reset', 'Pause', 'Retry', 'Leave Sandbox']) assert.ok(sandbox(label), label);
  for (const label of ['Resume', 'Keep working', 'CUSA / ultrasonic aspirator', 'Withdraw left hand', 'Bring right hand to the working point', 'Inspect cut', 'Navigate']) assert.equal(sandbox(label), null, label);
  assert.ok(forbidden({label: 'Intact head', region: 'world', tag: 'button'}));
  assert.ok(forbidden({label: 'Inspection cutaway', region: 'microscope', tag: 'button'}));
  assert.ok(forbidden({label: 'Operative surface material', region: 'microscope', tag: 'select'}));
  assert.ok(forbidden({label: 'Microscope focus R', region: 'microscope', tag: 'input', type: 'number'}));
  assert.equal(forbidden({label: 'Field / magnification', region: 'microscope', tag: 'input', type: 'range'}), null);
  assert.equal(forbidden({label: 'Jaw opening · mm', region: 'toolSettings', tag: 'input', type: 'number'}), null);
  for (const label of ['Cases', 'Open ⌘O', 'Layers', 'Export 3D PNG', 'Next Axial slice', 'something new']) assert.ok(forbidden({label, region: 'other', tag: 'button'}), label);
  assert.equal(forbidden(null), null);
  for (const region of ['other', 'sandbox', 'toolSettings', 'microscope']) for (const tag of ['label', 'input']) assert.match(forbidden({label: 'Assisted', region, tag, type: 'radio'}), /not changed in a take/);
});

const line = (kind, text, extra) => ({kind, text, ...extra});
test('a move ends on the words of the card', () => {
  const at = (text, ...more) => ({lines: [line('depth', text), ...more], tag: null});
  assert.equal(contactOf(at('Surface 4.0 mm ahead')), 0);
  assert.equal(contactOf(at('Touching estimated bone at the tip · no load')), 1);
  assert.equal(contactOf(at('0.8 mm past the drawn surface along the shaft')), 1);
  assert.equal(contactOf(at('Surface 0.4 mm ahead · tissue <0.001 N')), 1);
  assert.equal(contactOf(at('Stopped on estimated bone at the tip · 0.58 N')), 2);
  assert.equal(contactOf(at('Surface 4.0 mm ahead', line('effect', 'Stopped at contact · it was on bone.'))), 0, 'a last effect is history');
  const free = at('Surface 4.0 mm ahead'), touching = at('Touching · tissue 0.01 N'), stopped = at('Stopped on estimated vein at the tip · 0.85 N');
  assert.equal(interruption(free, free, {contact: true}), null);
  assert.match(interruption(free, touching, {contact: true}), /^contact/);
  assert.equal(interruption(free, touching), null);
  assert.match(interruption(touching, stopped), /^stopped on estimated vein/);
  assert.equal(interruption(stopped, at('Stopped on estimated vein at the tip · 0.90 N')), null, 'the stop it started on');
  assert.equal(interruption(free, at('Surface 3 mm ahead', line('effect', 'Simulation behind', {refused: true}))), 'simulation behind');
  assert.match(interruption(free, at('', line('reason', 'The left instrument does not fit on the way there'))), /^refused: The left/);
});
test('a decision is stale after an exchange, a refusal or a lost hold, not after a move', () => {
  const card = (tool, state, ...lines) => ({tool, state, lines}), then = {hands: {left: card('Brain retractor', 'Inserted · inactive', line('holding', 'Holding tissue · 0.80 N')), right: card('CUSA', 'Inserted · inactive')}};
  assert.deepEqual(changedSince(then, {hands: {left: card('Brain retractor', 'Inserted · inactive', line('holding', 'Holding tissue · 0.78 N')), right: card('CUSA', 'Inserted · active', line('depth', 'Touching'))}}), []);
  assert.equal(changedSince(then, {hands: {left: card('Brain retractor', 'Inserted · inactive'), right: card('Scalpel', 'Withdrawn', line('effect', 'Refused: no', {refused: true}))}}).length, 4);
});
test('only listed fields leave the bridge, and each has its reason', () => {
  assert.ok(EXPOSED.every(([name, why]) => name && why.length > 10));
  const raw = {app: 'a.png', accepted: {right: [1, 2, 3]}, t: {app: 3.2, engine: 9}, drawn: {left: null, right: {tip: [10, 20], position: [1, 2, 3], force: 2}},
    screen: {status: 'Running', stateId: 'x', hands: {right: {tool: 'CUSA', material: 4, lines: [{kind: 'depth', text: 'Touching', revision: 88}]}}, notices: ['Paused']}};
  assert.deepEqual(expose(raw), {app: 'a.png', t: {app: 3.2}, drawn: {left: null, right: {tip: [10, 20]}}, screen: {status: 'Running', hands: {right: {tool: 'CUSA', lines: [{kind: 'depth', text: 'Touching'}]}}, notices: ['Paused']}});
});
test('the page side names no engine source', () => {
  const source = installEyes.toString();
  for (const name of ['__resectionlabEpisode', 'lastView', 'fieldsView', 'acceptedTools', 'surgical-accepted', 'dataset.engine', 'commandEvidence', 'practicePerformance', 'removal', '.title']) assert.ok(!source.includes(name), name);
});
test('arrow legs and path points', () => {
  assert.deepEqual(arrowLeg(60, 0, 20, 4, 9000), [{key: 'right', ms: 2700}]);
  const both = arrowLeg(-30, 60, 20, 4, 9000);
  assert.deepEqual(both.map(l => l.key), ['left', 'down']);
  assert.ok(both[0].ms < both[1].ms);
  assert.deepEqual(arrowLeg(1, 1, 20, 4, 9000), []);
  assert.deepEqual(along([[0, 0], [10, 0], [10, 10]], 15), {at: [10, 5], length: 20});
});

/** A stand-in for the window: a tool that follows the arrow keys at one speed, a surface that W reaches, and the cards that say so. */
function fakeApp() {
  const began = performance.now(), down = new Set(), sent = [];
  const s = {display: 'unassisted', hands: {left: {tool: 'Brain retractor', x: 300, y: 300, depth: 6}, right: {tool: 'CUSA', x: 600, y: 300, depth: 6}}, selected: 'right', keyboard: {place: 'field', control: null}, refusal: null, sent, down, frames: 0};
  let last = began;
  const step = () => {
    const now = performance.now(), dt = (now - last) / 1000, h = s.hands[s.selected];
    last = now;
    h.x += 40 * dt * (down.has('ArrowRight') - down.has('ArrowLeft')); h.y += 40 * dt * (down.has('ArrowDown') - down.has('ArrowUp'));
    h.depth -= 5 * dt * (down.has('KeyW') - down.has('KeyS'));
  };
  const card = slot => ({tool: s.hands[slot].tool, state: 'Inserted · ' + (slot === s.selected && down.has('Space') ? 'active' : 'inactive'),
    lines: [...(slot === s.selected ? [line('depth', s.hands[slot].depth > .3 ? `Surface ${s.hands[slot].depth.toFixed(1)} mm ahead` : 'Touching · tissue 0.01 N')] : []), ...(s.refusal ? [line('effect', s.refusal, {refused: true})] : [])]});
  const drawn = slot => ({tip: [s.hands[slot].x, s.hands[slot].y]});
  const buttons = {'right hand': 'sandbox', 'left hand': 'sandbox', Reset: 'sandbox', Scalpel: 'sandbox', Cases: 'other'};
  const eyes = {
    look: slot => ({...card(slot), tag: null, selected: s.selected, mode: 'Operate', drawn: drawn(slot)}), cards: () => ({hands: {left: card('left'), right: card('right')}}),
    display: () => s.display, status: () => `Running · ${((performance.now() - began) / 1000).toFixed(1)} s simulated`, serial: () => ++s.frames, keyboard: () => s.keyboard,
    at: (x, y) => x > 200 && x < 800 ? {place: 'field', control: null} : x < 100 ? {place: 'other', control: {label: 'Cases', region: 'other', tag: 'button'}} : {place: 'panel', control: null},
    named: label => buttons[label] ? [{label, region: buttons[label], tag: 'button', type: '', at: [150, 200], seen: true}] : [],
    screen: () => ({t: {app: (performance.now() - began) / 1000}, frame: {before: s.frames}, controls: [], drawn: {left: drawn('left'), right: drawn('right')}, screen: {display: s.display, status: 'Running', selected: s.selected, hands: {left: card('left'), right: card('right')}, pane: [200, 0, 800, 600]}}),
  };
  const bits = Buffer.alloc(2000 * 1200 * 4, 90), image = {getSize: () => ({width: 2000, height: 1200}), toBitmap: () => bits};
  return {s, capture: async () => image, js: async code => { step(); const call = /^window\.__operatorEyes\.(.*)$/s.exec(code); return call ? structuredClone(new Function('e', 'return e.' + call[1])(eyes)) : true; },
    send: async (method, p) => { step(); sent.push({method, ...p});
      if (method === 'dispatchKeyEvent') { if (p.type === 'keyDown') { down.add(p.code); if (p.code === 'Tab') s.selected = s.selected === 'left' ? 'right' : 'left'; } else down.delete(p.code); } }};
}
async function withBridge(options, work) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'operator-')), app = fakeApp();
  let n = 0;
  const ask = (cmd, args = {}, extra = {}) => { const seq = ++n; const at = path.join(dir, 'in', seq + '.json'); fs.writeFileSync(at + '.part', JSON.stringify({cmd, args, on: seq - 1, ...extra})); fs.renameSync(at + '.part', at); return seq; };
  const answer = async seq => { const file = path.join(dir, 'out', seq + '.json'); for (let i = 0; i < 1500; i++) { if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, 'utf8')); await new Promise(r => setTimeout(r, 10)); } throw Error('no answer ' + seq); };
  const served = serve({js: app.js, send: app.send, capture: app.capture, size: [1000, 600], over: () => false}, {dir, idleS: 60, ...options});
  try { await work({app: app.s, dir, ask, answer, tell: async (...a) => answer(ask(...a))}); if (!options?.idleS) await answer(ask('end')); return await served; }
  finally { fs.rmSync(dir, {recursive: true, force: true}); }
}

test('the loop: look, move, feed, refuse, stale, keep and time out', async () => {
  const report = await withBridge({display: 'unassisted'}, async ({app, dir, ask, answer, tell}) => {
    const first = await tell('observe');
    assert.equal(first.observation.screen.display, 'unassisted');
    assert.deepEqual(first.observation.drawn.right.tip, [600, 300]);
    const moved = await tell('tipTo', {hand: 'right', x: 640, y: 330, maxS: 8}, {why: {cue: 'c', decision: 'd'}});
    assert.equal(moved.ended, 'reached');
    assert.ok(Math.hypot(app.hands.right.x - 640, app.hands.right.y - 330) < 6);
    const fed = await tell('feed', {hand: 'right', key: 'W', until: 'touch'});
    assert.match(fed.ended, /^contact/);
    assert.equal(app.down.size, 0);
    const before = app.sent.length;
    assert.match((await tell('act', {events: [{key: 'left', ms: 100}, {click: 'Reset'}]})).ended, /Reset/);
    assert.match((await tell('act', {events: [{click: [50, 50]}]})).ended, /Cases/);
    assert.equal((await tell('act', {events: [{click: [1500, 50]}]})).status, 'REFUSED');
    assert.equal((await tell('act', {events: [{key: 'K'}]})).status, 'REFUSED');
    assert.equal((await tell('tipTo', {hand: 'right', x: 210, y: 330})).status, 'REFUSED');
    assert.equal((await tell('act', {events: [{key: 'W'}]}, {on: 77})).status, 'REFUSED');
    assert.match((await tell('feed', {hand: 'right', depthMm: 3})).ended, /has no "depthMm"/);
    app.display = 'assisted';
    assert.match((await tell('act', {events: [{key: 'W', ms: 100}]})).ended, /This take is unassisted/);
    app.display = 'unassisted';
    assert.equal(app.sent.length, before, 'a refused command sends nothing');
    app.hands.right.tool = 'Scalpel';
    const stale = await tell('act', {events: [{key: 'W', ms: 100}]});
    assert.equal(stale.status, 'STALE'); assert.match(stale.ended, /Scalpel/); assert.equal(app.sent.length, before);
    app.hands.right.tool = 'CUSA';
    assert.equal((await tell('act', {events: [{key: 'S', ms: 100}], ifStale: 'run'})).status, 'done');
    const kept = await tell('act', {events: [{down: 'space'}], keep: ['space'], keepMs: 400});
    assert.deepEqual(kept.down, ['space']); assert.ok(app.down.has('Space'));
    await new Promise(r => setTimeout(r, 700));
    assert.ok(!app.down.has('Space'), 'power is off without a further command');
    assert.match((await tell('observe')).notice, /space released/);
    // The two hands at once, the other hand's key going on through Tab, and a hold that nothing but the operator ends.
    await tell('act', {events: [{down: 'G'}]});
    assert.ok(app.down.has('KeyG'));
    const running = ask('act', {events: [{key: 'space', ms: 4000}]});
    await new Promise(r => setTimeout(r, 400));
    const cancel = ask('cancel');
    assert.equal((await answer(running)).status, 'cancelled');
    await answer(cancel);
    assert.deepEqual([...app.down], ['KeyG'], 'a cancel lets go of power and keeps the hold');
    const rows = fs.readFileSync(path.join(dir, 'operator-log.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l)), move = rows.find(r => r.cmd === 'tipTo');
    assert.deepEqual(move.why, {cue: 'c', decision: 'd'});
    assert.ok(move.events.length >= 4 && move.decisionS >= 0 && move.observed.length === 2 && move.appFinished > move.appStarted);
    assert.ok(rows.some(r => r.auto === 'keep timeout' && r.released.includes('space')));
  });
  assert.equal(report.ended, 'the operator ended it');
  assert.deepEqual(report.display.seen.map(d => d.display), ['unassisted', 'assisted', 'unassisted']);
});
test('a refusal on the card ends a move, and a drag stroke keeps to its line', async () => {
  await withBridge({}, async ({app, ask, answer, tell}) => {
    await tell('observe');
    const move = ask('hold', {hand: 'right', keys: ['space'], ms: 3000});
    setTimeout(() => { app.refusal = 'Refused: outside the workspace'; }, 300);
    assert.match((await answer(move)).ended, /^refused/);
    assert.equal(app.down.size, 0);
    app.refusal = null;
    // Nothing follows the pointer in this stand-in: the stroke must not run on ahead of the tool.
    const stroke = await tell('stroke', {hand: 'right', path: [[680, 300]], apply: true}, {});
    assert.equal(stroke.ended, 'no progress');
    const xs = app.sent.filter(e => e.type === 'mouseMoved' && e.buttons === 1).map(e => e.x);
    assert.ok(Math.max(...xs) - 600 <= 20, String(Math.max(...xs)));
    assert.equal(app.sent.filter(e => e.type === 'mouseReleased').length, 1);
  });
});
test('a quiet operator ends the session, and the client speaks the same files', async () => {
  assert.equal((await withBridge({idleS: 1}, async ({dir}) => {
    const client = (...args) => new Promise((resolve, reject) => execFile(process.execPath, [path.join(__dirname, '../scripts/sandbox-operator-client.mjs'), '--dir', dir, ...args], (error, out, err) => error ? reject(Error(err)) : resolve(out)));
    assert.equal(JSON.parse(await client('observe')).observation.drawn.right.tip[0], 600);
    assert.equal(JSON.parse(await client('act', '{"events":[{"key":"W","ms":100}],"why":{"cue":"clear field"}}')).status, 'done');
    assert.match(await client('history'), /act .*clear field/);
  })).ended, 'no command for 1 s');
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
