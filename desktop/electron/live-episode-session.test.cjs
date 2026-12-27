'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {episodeCoverage,cutRevisitCoverage,reversePressMs,mixedSessionCoverage,wetTarget,nearbyVesselSamples,observeBleeding} = require('./live-episode-session.cjs');

test('native bleeding needs both positive blood production and an open flowing wound in the same episode', () => {
  const records = Object.create(null);
  const frame = (episodeId, revision, bled, rate, sealed) => observeBleeding(records, {
    episodeDisplay: {episodeId, revision}, fluidLedgerV1: {width: 12, rows: [0, 52, bled]},
    woundsV1: {width: 12, keys: [4], rows: [0, 0, 0, rate, 0, 0, 0, 0, sealed]},
  }, 100 + revision);
  frame('a', 1, 0, 0, 0);
  frame('a', 2, 0, 5, 0);
  frame('a', 3, 1, 5, 1);
  frame('b', 1, 4, 3, 0);
  assert.equal(records.a.flow, undefined);
  assert.equal(records.b.flow, undefined);
  frame('a', 4, 1.5, 2, 0);
  frame('a', 5, 2, 4, 0);
  assert.deepEqual(records.a.flow, {at:104, revision:4, id:4, rateMm3PerS:2, bledMm3:1.5});
  assert.equal(records.a.peak, 2);
});

test('an episode is visible at the fence of its first frame drawn whole, not when it runs', () => {
  const {installSessionRecorder} = require('./live-session-page.cjs');
  const page = new EventTarget(), saved = {window: globalThis.window, document: globalThis.document};
  Object.assign(globalThis, {window: {}, document: page});
  try {
    installSessionRecorder();
    const send = (type, detail) => page.dispatchEvent(Object.assign(new Event(type), {detail}));
    const frame = (serial, episodeId, more = {}) => send('anatomy-frame', {serial, episodeContent: {episodeId, revision: serial}, engineFrame: {removal: {cells: 600}}, ...more});
    frame(1, 'b', {episodeContent: null});
    frame(2, 'b', {episodeGeometryStale: true});
    frame(3, 'b', {fieldOptics: {liquidPending: true}});
    frame(4, 'b');
    frame(5, 'b');
    for (const serial of [1, 2, 3]) send('anatomy-gpu', {serial, completionAt: 100 + serial});
    send('anatomy-gpu', {serial: 4, completionAt: 104, completed: false});
    assert.deepEqual(window.__sandboxSession.firstComplete, {});
    send('anatomy-gpu', {serial: 5, completionAt: 105});
    frame(6, 'b');
    send('anatomy-gpu', {serial: 6, completionAt: 106});
    assert.deepEqual(window.__sandboxSession.firstComplete, {b: {episodeId: 'b', revision: 5, removal: {cells: 600}, at: 105}});
  } finally { Object.assign(globalThis, saved); }
});

test('vessel steering follows retained native samples with their current displacement', () => {
  const view = {scene: {regions: [{id: 8, material: 'vessel'}]}, deformation: {7: [1, -2, 3]},
    materialBoundaryV1: {nativeCutFront: 1, subSamplesPerAxis: 4, shape: [3, 2, 2],
      affine: [[2, 0, 0, 1], [0, 1, 0, 2], [0, 0, -1, 3]],
      rows: [[-1, 8, null], [0, 8, [0, 0]], [1, 5, null], [7, 8, [0, 0x80000000]], [10, 8, null]]}};
  const choices = nearbyVesselSamples(view, [5, 1, 5]);
  assert.deepEqual(choices.map(x => x.cell), [7, 10]);
  assert.deepEqual(choices[0].position, [4.75, 1.375, 4.625]);
  assert.deepEqual(choices[1].position, [5, 3, 3]);
  assert.deepEqual(nearbyVesselSamples(view, [50, 1, 5]), []);
});

test('the episode gate requires matches for each mandatory gesture in the same episode',()=>{
  const episodeId='test-episode';
  const phases=[{name:'right-0',slot:'right',start:10,end:20,act:true},{name:'left-0',slot:'left',start:21,end:30}];
  const outcomes=['activate-0','deactivate-0','left-withdraw-0','withdraw-1','return-to-field'].map((phase,i)=>({
    phase,episodeId,setSeq:30+i,outcomeClass:'accepted',slot:phase.startsWith('left')?'left':'right',
  }));
  const matches=[{episodeId,slot:'right',inputAt:15,seq:2,effect:'move'},{episodeId,slot:'right',inputAt:17,seq:3,effect:'removal'},
    {episodeId,slot:'left',inputAt:23,seq:4,effect:'move'},...outcomes.map(o=>({episodeId,slot:o.slot,seq:o.setSeq,effect:'instrument'}))];
  const coverage=(rows,measured=rows.length)=>episodeCoverage({phases,outcomes,measured:{episodeId,meter:{matches:rows,measured}}});
  assert(coverage(matches).passed);
  assert.equal(coverage([]).passed,false);
  assert.equal(coverage(matches,0).passed,false);
  const substituted=matches.map(m=>m.seq===4?{...m,episodeId:'other-episode'}:m);
  assert.equal(coverage(substituted).passed,false);
  const noCarve=matches.filter(m=>m.effect!=='removal');
  assert.equal(coverage(noCarve).passed,false);
});

test('mixed coverage binds the unpowered native stop to the powered drill on the same bone approach', () => {
  const hand = {instrument: 'cranial_drill', inserted: true, active: false, position: [0, 0, 8]};
  const trial = {episodeId: 'active', aligned: {position: [0, 0, 0], ray: [0, 0, 1], revision: 70, hit: {material: 'bone', distance: 10}},
    impact: {start: 30, end: 40, forceLimit: {seq: 2, revision: 80, hand, boneContact: {revision: 80, distanceMm: 2}}},
    drill: {start: 41, end: 50}};
  const stop = {revision: 80, operation: 'move', contactStop: 'CONTACT_FORCE_LIMIT', acceptedHand: hand};
  const rotary = {revision: 82, operation: 'apply', removalLaw: 'rotaryCutter', removedSubSamples: 16};
  const coverage = (exercise = trial, steer = stop, drill = rotary, seq = 2, episodeId = 'active') => mixedSessionCoverage(exercise, [
    {episodeId, meter: {commandEvidence: [
      {slot: 'right', inputAt: 31, seq, effects: [steer]}, {slot: 'right', inputAt: 42, seq: 3, effects: [drill]},
    ]}},
  ]);
  assert.equal(coverage().drill.status, 'PASS');
  assert.equal(coverage().drill.subSamples, 16);
  assert.equal(coverage(trial, {...stop, contactStop: 'TOOL_CONTACT'}).hardImpact.status, 'FAIL');
  assert.equal(coverage(trial, stop, rotary, 8).hardImpact.status, 'FAIL');
  assert.equal(coverage(trial, stop, rotary, 2, 'other').hardImpact.status, 'NOT MEASURED');
  assert.equal(coverage(trial, {...stop, acceptedHand: {...hand, active: true}}).hardImpact.status, 'FAIL');
  assert.equal(coverage(trial, {...stop, acceptedHand: {...hand, position: [0, 0, 4]}}).hardImpact.status, 'FAIL');
  assert.equal(coverage(trial, stop, {...rotary, revision: 79}).drill.status, 'FAIL');
  assert.equal(coverage(trial, stop, {...rotary, removalLaw: undefined}).drill.status, 'FAIL');
});

test('mixed powered feed is judged after the unpowered bone contact even when its stop row is not the matched force limit (B1)', () => {
  const hand = {instrument: 'cranial_drill', inserted: true, active: false, position: [0, 0, 8]};
  const touch = {revision: 80, position: [0, 0, 8], distanceMm: 2, travelMm: 8};
  const trial = {episodeId: 'active', aligned: {position: [0, 0, 0], ray: [0, 0, 1], revision: 70, hit: {material: 'bone', distance: 10}},
    impact: {start: 30, end: 40, touch, stopError: 'Timed out waiting for the unpowered drill force limit on the probed bone approach'}, drill: {start: 41, end: 50}};
  // The engine's stop row put the hand far from the bone (the impact row fails on it); the feed after the touch still removed bone.
  const stop = {revision: 81, operation: 'move', contactStop: 'CONTACT_FORCE_LIMIT', acceptedHand: {...hand, position: [-14, 2, 128]}};
  const rotary = {revision: 82, operation: 'apply', removalLaw: 'rotaryCutter', removedSubSamples: 16};
  const coverage = (exercise, drill = rotary) => mixedSessionCoverage(exercise, [{episodeId: 'active', meter: {commandEvidence: [
    {slot: 'right', inputAt: 31, seq: 2, effects: [stop]}, {slot: 'right', inputAt: 42, seq: 3, effects: [drill]}]}}]);
  const rows = coverage(trial);
  assert.equal(rows.hardImpact.status, 'FAIL');
  assert.equal(rows.drill.status, 'PASS');
  assert.equal(rows.drill.contactFrom, 'bone touch');
  assert.equal(coverage(trial, {...rotary, revision: 79}).drill.status, 'FAIL');   // removal before the contact does not count
  assert.equal(coverage({...trial, impact: {start: 30, end: 40}}).drill.status, 'FAIL');   // no contact at all
});

test('mixed liquid needs irrigation and Frazier aspiration in one paired tool exercise', () => {
  const trial = {episodeId: 'active', cycle: 1, irrigation: {start: 10, end: 20}, suction: {start: 30, end: 40}};
  const irrigate = {slot: 'right', inputAt: 14, seq: 1, effects: [{operation: 'apply', instrument: 'irrigation', irrigatedMm3: 1.5}]};
  const suction = {slot: 'right', inputAt: 33, seq: 2, effects: [{operation: 'apply', instrument: 'frazier_suction', aspiratedMm3: .25}]};
  const run = (episodeId, commandEvidence) => ({episodeId, meter: {commandEvidence}});
  const metrics = (trials = [trial], runs = [run('active', [irrigate, suction])]) => mixedSessionCoverage(null, runs, trials).liquid;
  assert.deepEqual(metrics().paired, {episodeId: 'active', cycle: 1, irrigatedMm3: 1.5, aspiratedMm3: .25});
  assert.equal(metrics([trial], [run('active', [irrigate, {...suction, inputAt: 41}])]).status, 'FAIL');
  assert.equal(metrics([trial], [run('active', [irrigate, {...suction, effects: [{operation: 'apply', instrument: 'cusa', aspiratedMm3: .25}]}])]).status, 'FAIL');
  assert.equal(metrics([trial, {...trial, episodeId: 'reset', cycle: 2}], [run('active', [irrigate]), run('reset', [suction])]).status, 'FAIL');
});

test('mixed bleeding requires new vessel injury, an open wound and blood after the matched scissors cut', () => {
  const cut = {slot: 'right', inputAt: 22, seq: 4, effects: [
    {revision: 65, operation: 'apply', instrument: 'micro_scissors', removalLaw: 'sharpEdge', removedSubSamples: 2},
  ]};
  const before = {episodeId: 'active', revision: 60, vesselCells: [1], wounds: [], bledMm3: 1};
  const after = {episodeId: 'active', revision: 67, fieldRevisions: {ledger: 67, wounds: 65, injury: 65},
    vesselCells: [1, 2], wounds: [{id: 1, position: [1, 0, 0], flow: .25, sealed: false}], bledMm3: 1.25};
  const trial = {episodeId: 'active', cycle: 0, closing: {start: 20, end: 30}, target: {position: [0, 0, 0]}, before, after};
  const verdict = (sample = trial, commands = [cut]) =>
    mixedSessionCoverage(null, [{episodeId: 'active', meter: {commandEvidence: commands}}], [], [sample]).bleeding;
  assert.equal(verdict().evidence?.bledMm3, .25);
  assert.equal(verdict(trial, []).status, 'FAIL');
  assert.equal(verdict({...trial, after: {...after, bledMm3: 1}}).status, 'FAIL');
  assert.equal(verdict({...trial, after: {...after, vesselCells: [1]}}).status, 'FAIL');
  assert.equal(verdict({...trial, after: {...after, fieldRevisions: {...after.fieldRevisions, wounds: 64}}}).status, 'FAIL');
  assert.equal(verdict({...trial, before: {...before, wounds: after.wounds}}).status, 'FAIL');
  assert.equal(verdict({...trial, closing: null, after: null}).status, 'NOT MEASURED');
});

test('wet target uses the scene affine, retained liquid and the gravity-relative level', () => {
  const scene = {shape: [10, 2, 2], affine: [[0, 2, 0, 10], [1, 0, 0, 20], [0, 0, 2, 30], [0, 0, 0, 1]]};
  const fluidBodiesV2 = {upRasUnit: [1, 0, 0], cellVerticalExtentMm: 2, bodies: [{cells: [0, 2, 3, 38], levelMm: 12.75}]};
  const view = {scene, fluidBodiesV2, fluid: {0: 1, 2: 1, 38: 3}};
  const selected = wetTarget(view, [12, 20, 32]);
  assert.equal(selected.cell, 2);
  assert.deepEqual(selected.point, [12.5, 20, 30]);
  assert.equal(wetTarget(view, [12, 200, 32]), null);
  assert.equal(wetTarget({...view, fluid: {}}, [12, 20, 32]), null);
  assert.equal(wetTarget({...view, fluidBodiesV2: {...fluidBodiesV2, bodies: [{cells: [2], levelMm: 10}]}}, [12, 20, 30]), null);
});

test('short reverse strokes until the drawn hand has advanced along its shaft',()=>{
  const start={position:[3,4,5],quaternion:[0,0,0,1],inserted:true};
  assert.equal(reversePressMs(800,start,{...start,position:[10,4,6]}),200);
  assert.equal(reversePressMs(150,start,start),150);
  assert.equal(reversePressMs(800,start,{...start,position:[3,4,9]}),800);
  assert.equal(reversePressMs(800,start,null),800);
});

test('cut and revisit coverage requires cuts in both passes, idle simulation time, final withdrawal and paired stills',()=>{
  const milestoneStills=['contact','mid-cut','withdrawn','idle-end','revisit','after-revisit'].flatMap(name=>
    ['operative','oblique'].map(view=>({name,view})));
  const match=inputAt=>({episodeId:'cut',slot:'right',effect:'removal',inputAt});
  const episode={measured:{episodeId:'cut',meter:{matches:[match(1000),match(11000),match(27000)]}},
    outcomes:[{phase:'withdraw-after-revisit',episodeId:'cut',slot:'right',outcomeClass:'accepted',handCard:{matched:true}}],
    phases:[{name:'right-0',start:500,end:15000},{name:'right-2',start:26500,end:29000}],
    milestones:[{name:'idle-end',idleSimSeconds:10}],recording:{milestoneStills,failures:0}};
  assert.equal(cutRevisitCoverage(episode),true);
  assert.equal(cutRevisitCoverage({...episode,outcomes:[]}),false);
  const shorter=structuredClone(episode);shorter.measured.meter.matches[1].inputAt=10999;
  assert.equal(cutRevisitCoverage(shorter),false);
  const noRevisit=structuredClone(episode);noRevisit.measured.meter.matches.pop();
  assert.equal(cutRevisitCoverage(noRevisit),false);
  const shortIdle=structuredClone(episode);shortIdle.milestones[0].idleSimSeconds=9;
  assert.equal(cutRevisitCoverage(shortIdle),false);
  const missingStill=structuredClone(episode);missingStill.recording.milestoneStills.pop();
  assert.equal(cutRevisitCoverage(missingStill),false);
});

test('the --sandbox session is exported with the episode record it needs in the page before the episode starts',()=>{
  const session=require('./live-episode-session.cjs');
  assert.equal(typeof session.sandbox,'function');
  assert.match(session.installScript,/__episodeHarness/);
  assert.match(session.installScript,/episodeHarness=''|dataset\.episodeHarness/);
});

test('session inputs: an applied input takes its shortest time, and every class is counted with the lost ones named', () => {
  const {sessionInputRows, sessionAccounting, arrowSolve, arrowFor} = require('./live-episode-session.cjs');
  const row = (seq, slot, kind, inputAt, ms, classification, reason) => ({seq, slot, kind, inputAt, ms, classificationEvidence: {classification, reason}});
  const episodes = [{episodeId: 'e1', meter: {commandEvidence: [row(1, 'right', 'steer', 100, 60, 'applied', 'ok'), row(2, 'right', 'steer', 100, 45, 'applied', 'ok'),
    row(3, 'right', 'activate', 200, null, 'refused', 'MAILBOX_REFUSED'), row(4, 'left', 'move', 300, null, 'unexplained', 'no frame'),
    row(5, 'left', 'hold', 400, null, 'no-effect-by-law', 'NO_COMPATIBLE_STRUCTURE'), row(6, 'right', 'apply', 500, null, 'refused', 'TOOL_COLLISION')]}}];
  const rows = sessionInputRows(episodes);
  assert.equal(rows.length, 5);
  assert.equal(rows.find(r => r.seq === 2).ms, 45);
  const accounting = sessionAccounting(rows);
  assert.equal(accounting.n, 5);
  assert.equal(accounting.counts.applied, 1);
  assert.equal(accounting.counts.refused, 2);
  assert.equal(accounting.lost, 1);
  assert.equal(accounting.unexplained, 1);
  assert.equal(accounting.counts['no-effect-by-law'], 1);
  assert.equal(accounting.unexplainedRows[0].seq, 4);
  assert.equal(accounting.unexplainedCommands, 1);
  // A command nothing explains is counted although another command of its press was drawn.
  const held = sessionInputRows([{episodeId: 'e2', meter: {commandEvidence: [row(1, 'right', 'move', 100, 60, 'applied', 'ok'),
    row(2, 'right', 'move', 100, null, 'superseded', 'REPLACED_BEFORE_DRAWN'), row(3, 'right', 'move', 100, null, 'unexplained', 'no frame')]}}]);
  assert.deepEqual([held[0].classification, held[0].commands, held[0].unexplainedCommands], ['applied', 3, 1]);
  assert.deepEqual([sessionAccounting(held).unexplained, sessionAccounting(held).unexplainedCommands], [0, 1]);
  assert.equal(sessionAccounting([]).n, 0);
  // arrow keys: solve the key times that move the tip by a lateral vector
  const solved = arrowSolve([2, 0, 0], [0, 3, 0], [4, -6, 0]);
  assert(Math.abs(solved.right - 2) < 1e-9 && Math.abs(solved.up + 2) < 1e-9);
  assert.equal(arrowSolve([1, 0, 0], [2, 0, 0], [1, 1, 0]), null);
  assert.deepEqual([0, 90, 180, 270, 350, 44, 135].map(arrowFor), ['ArrowRight', 'ArrowUp', 'ArrowLeft', 'ArrowDown', 'ArrowRight', 'ArrowRight', 'ArrowLeft']);
});

test('three measured key velocities give the key times that reach a 3D target, or nothing when they do not span space', () => {
  const {solve3} = require('./live-episode-session.cjs');
  const t = solve3([[2, 0, 0], [0, 3, 0], [0, 0, -5]], [4, -6, 10]);
  assert(Math.abs(t[0] - 2) < 1e-9 && Math.abs(t[1] + 2) < 1e-9 && Math.abs(t[2] + 2) < 1e-9);
  assert.equal(solve3([[1, 0, 0], [2, 0, 0], [0, 0, 1]], [1, 1, 1]), null);
  const skew = solve3([[1, 0, 0], [1, 1, 0], [1, 1, 1]], [3, 2, 1]);
  assert.deepEqual(skew.map(v => Math.round(v * 1e9) / 1e9), [1, 1, 1]);
});

test('the opening driver uses displayed pixels and rejects absent or off-field strokes before moving', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const picks = [], h = {out: {}, camera: async () => ({forward: [0, 0, -1], rect: [10, 10, 70, 50]}),
    surfaceAt: async (x, y) => { picks.push([x, y]); return null; }};
  await assert.rejects(opening(h, {incisionPixels: [[14, 16]]}), /at least two/);
  await assert.rejects(opening(h, {incisionPixels: [[70, 20], [20, 20]]}), /outside/);
  await assert.rejects(opening(h, {arcFromDeg: 0, arcToDeg: 1, arcStepDeg: 0}), /positive/);
  await assert.rejects(opening(h, {startAt: 'dura'}), /two displayed points/);
  await assert.rejects(opening(h, {startAt: 'dura', duraPixels: [[13.6, 19], [16, 21]]}), /leaves the displayed surface/);
  assert.deepEqual(picks, [[14, 19], [16, 21]]);
  assert.match(h.out.opening.start, /development window/);
  assert.deepEqual(h.out.opening.steps, []);
});

test('an interrupted dural draw releases both the axial key and the active tool', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const keys = [], nothing = async () => null;
  const pose = async () => ({position: [15, 20, 0], inserted: true, quaternion: [0, 0, 0, 1]});
  const h = {out: {}, takeHand: nothing, mouse: nothing, now: () => 0, trayExchange: nothing,
    bringAt: async () => ({ok: true}), camera: async () => ({right: [1, 0, 0], up: [0, 1, 0],
      forward: [0, 0, -1], rect: [10, 10, 70, 50]}), pixelOf: () => ({x: 15, y: 20}),
    surfaceAt: async (x, y) => [x, y, 0], shaft: () => [0, 0, -1], pose, freshPose: pose,
    phase: (_name, _step, run) => run(), card: nothing, note: nothing, js: nothing, sleep: nothing, releaseAll: nothing,
    key: async (code, down) => keys.push([code, down]),
    holdKey: async code => { if (code === 'ArrowRight') throw Error('interruption'); }};
  const r = await opening(h, {startAt: 'dura', duraPixels: [[15, 20], [35, 20]], duraDepthMm: 0, duraDrawFeed: true});
  assert.equal(r.steps[0].error, 'interruption');
  assert.deepEqual(keys, [['Space', true], ['KeyW', true], ['KeyW', false], ['KeyW', true], ['KeyW', false], ['Space', false]]);
});

test('the bone route picks places only with the hand withdrawn and powers nothing after a refusal', async t => {
  t.mock.timers.enable({apis: ['setTimeout', 'Date']});
  const pump = setInterval(() => t.mock.timers.tick(100), 0), wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  try {
    const {opening} = require('./sandbox-opening.cjs'), none = async () => null, order = [];
    let at = null, refused = null;
    const pose = async slot => ({instrument: 'cranial_drill', inserted: slot === 'right' && !!at, position: at ?? [0, 0, 0], quaternion: [0, 0, 0, 1]});
    const h = {out: {}, takeHand: none, mouse: none, releaseAll: none, press: none, trayExchange: none, note: none, holdKey: none, now: Date.now, sleep: wait, q: JSON.stringify, shaft: () => [0, 0, -1],
      camera: async () => ({right: [1, 0, 0], up: [0, 1, 0], forward: [0, 0, -1], position: [0, 0, 200], rect: [0, 0, 99, 99]}), pixelOf: (_cam, p) => ({x: p[0], y: p[1]}),
      surfaceAt: async (x, y) => { assert.equal(at, null, 'a place was picked with a tool in the picture'); return [x, y, 0]; }, pose, freshPose: pose,
      clearHand: async slot => { if (slot === 'right') at = null; return {ok: true}; }, phase: (_name, _step, run) => run(),
      bringAt: async (_slot, px) => { at = [px.x, px.y, 4]; refused = null; order.push('F'); return {ok: true}; },
      card: async (_hand, line) => line === 'depth' ? 'Touching' : line === 'tool change stopped' ? refused : null,
      js: async code => /poseRevision/.test(code) ? {now: 0, drawn: 99} : null,
      key: async (code, down) => { if (down) order.push(code); if (code === 'Space' && down) refused = 'Cannot cut here.'; }};
    const r = await opening(h, {place: {rightMm: 0, frontMm: 0, elseCentreRasMm: [50, 50, 0]}, hingeDeg: 0, scalpInradiusMm: 5, boneHolesMm: [[-8, -8], [8, -8], [0, 8]],
      only: ['burr'], stopAfter: 'burr', drillLimitMm: 18, drillLimitMs: 60000});
    for (const k of [0, 1, 2]) assert.match(r.steps[k].error, /did not run through: refused: Cannot cut here/);
    assert.equal(order.filter(code => code === 'Space').length, 3);   // one press a hole: the one that was refused
  } finally { clearInterval(pump); }
});

test('a point nick has no lateral draw and a lost grip stops the second hand', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const none = async () => null, exchanges = [], presses = [];
  let tool = 'scalpel', z = 0, held = false;
  const pose = async () => ({instrument: tool, position: [15, 20, z], inserted: true, held, quaternion: [0, 0, 0, 1]});
  const h = {out: {}, takeHand: none, mouse: none, now: () => 0, bringAt: async () => ({ok: true}),
    trayExchange: async (slot, name) => { exchanges.push([slot, name]); tool = name; },
    camera: async () => ({forward: [0, 0, -1], rect: [10, 10, 70, 50]}), pixelOf: () => ({x: 15, y: 20}),
    surfaceAt: async (x, y) => [x, y, 0], shaft: () => [0, 0, -1], pose, freshPose: pose, sleep: async () => { z -= 5; },
    phase: (_name, _step, run) => run(), card: none, note: none, js: none, releaseAll: none,
    key: async (code, down) => { if (down) presses.push(code); },
    holdKey: async code => { presses.push(code); if (code === 'KeyG') held = true; if (code === 'KeyS') held = false; }};
  const spec = {startAt: 'dura', duraPixels: [[15, 20], [35, 20], [35, 25]], tentMm: 2};
  await assert.rejects(opening(h, spec), /a grip/);
  const r = await opening(h, {...spec, duraGripPixel: [25, 24]});
  assert.equal(r.steps[1].error, 'the membrane forceps lost their grip');
  assert.deepEqual(presses, ['KeyE', 'Space', 'KeyW', 'KeyW', 'KeyG', 'KeyS']);
  assert.deepEqual(exchanges, [['right', 'scalpel'], ['right', 'membrane_forceps']]);
});
