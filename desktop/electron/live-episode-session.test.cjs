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

test('both hands are recorded when asked for: every engine pose, and the pose each completed frame showed', () => {
  const {installSessionRecorder} = require('./live-session-page.cjs');
  const page = new EventTarget(), saved = {window: globalThis.window, document: globalThis.document};
  Object.assign(globalThis, {window: {}, document: page});
  try {
    installSessionRecorder();
    const s = window.__sandboxSession, send = (type, detail) => page.dispatchEvent(Object.assign(new Event(type), {detail}));
    const hand = (x, more) => ({instrument: 'scalpel', position: [x, 0, 0], quaternion: [0, 0, 0, 1], active: false, inserted: true, ...more});
    const pose = (quantum, slots) => send('surgical-accepted-pose', {loopId: 'a', quantum, simulatedS: quantum / 40, receivedAt: 1000 + quantum, inputSeq: 7, lagS: 0, slots});
    const frame = (serial, revision, slots) => send('anatomy-frame', {serial, at: serial, submittedAt: serial + .5, engineFrame: {poseStateId: 'episode:a:' + revision, poseRevision: revision, slots}});
    pose(1, {left: hand(1), right: hand(2)}); frame(1, 1, {left: hand(1), right: hand(2)});
    assert.equal(s.handPoses, undefined, 'nothing is kept unless it is asked for');
    s.recordHands(); s.recordHands();
    const moving = hand(3, {active: true, jawOpeningMm: 4, visible: true, grip: true, held: true, reactionN: .4, softReactionN: 0, contactLimited: true});
    pose(2, {left: hand(1), right: moving}); pose(3, {left: hand(1), right: hand(5, {contactLimited: false})});
    frame(2, 2, {left: hand(1), right: moving}); frame(3, 3, {left: hand(1), right: hand(5)}); frame(4, null, null);
    moving.position[0] = 99;   // the page goes on to use its own objects
    send('anatomy-gpu', {serial: 2, completionAt: 12}); send('anatomy-gpu', {serial: 3, completionAt: 13, completed: false});
    assert.deepEqual(s.handPoses.map(r => [r.at, r.loop, r.revision, r.simulatedS, r.inputSeq, r.slots.left.position[0], r.slots.right.position[0], r.slots.right.jawOpeningMm, r.slots.right.active]), [[1002, 0, 2, .05, 7, 1, 3, 4, true], [1003, 0, 3, .075, 7, 1, 5, null, false]]);
    assert.deepEqual(s.handPoses.map(r => [r.slots.left.contactLimited, r.slots.right.contactLimited]), [[null, true], [null, false]]);
    const forces = h => [h.grip, h.held, h.softReactionN, h.stopForceN, h.reactionN];
    assert.deepEqual([forces(s.handPoses[0].slots.right), forces(s.handPoses[0].slots.left)], [[true, true, 0, null, .4], [null, null, null, null, null]], 'no force is not a force of zero');
    assert.deepEqual(s.handFrames, [{serial: 2, startedAt: 2, submittedAt: 2.5, completedAt: 12, loop: 0, revision: 2, slots: {
      left: {instrument: 'scalpel', position: [1, 0, 0], quaternion: [0, 0, 0, 1], active: false, inserted: true, visible: false, jawOpeningMm: null},
      right: {instrument: 'scalpel', position: [3, 0, 0], quaternion: [0, 0, 0, 1], active: true, inserted: true, visible: true, jawOpeningMm: 4}}}]);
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

test('Sandbox retains the drawn frame without collecting every accepted pose; cut revisit can opt into history', () => {
  const session = require('./live-episode-session.cjs');
  assert.equal(typeof session.sandbox, 'function');
  const page = Object.assign(new EventTarget(), {documentElement: {dataset: {}}, querySelector: () => null});
  const window = {}, run = {id: 'a', meter: {frame() {}}};
  require('node:vm').runInNewContext(session.installScript, {
    document: page, window, __resectionlabEpisode: run, PerformanceObserver: class { observe() {} }, MutationObserver: class { observe() {} },
  });
  assert.equal(page.documentElement.dataset.episodeHarness, '');
  const h = window.__episodeHarness;
  const send = (name, detail) => page.dispatchEvent(Object.assign(new Event(name), {detail}));
  const accepted = (quantum, position) => send('surgical-accepted-pose', {loopId: run.id, quantum, slots: {right: {inserted: true, position}}});
  const slots = {right: {inserted: true, position: [1, 2, 3]}};
  send('anatomy-frame', {serial: 9, engineFrame: {poseStateId: 'episode:a:5', poseRevision: 5, slots, removal: {cells: 4}}});
  accepted(6, [4, 5, 6]);
  assert.equal(h.rightPoses, undefined);
  assert.equal(h.lastDrawnFrame.serial, 9);
  assert.equal(h.lastDrawnFrame.slots, slots);
  assert.equal(h.lastDrawnFrame.removal.cells, 4);

  h.rightPoses = new Map();
  accepted(7, [7, 8, 9]);
  accepted(8, [3, 2, 1]);
  assert.deepEqual(h.rightPoses.get(7), [7, 8, 9]);
  run.id = 'b';
  accepted(1, [0, 0, 0]);
  assert.deepEqual([...h.rightPoses.keys()], [1]);
});

test('the hidden session joins geometry by loop and pose, and keeps GPU timings separate', () => {
  const page = Object.assign(new EventTarget(), {documentElement: {dataset: {}}, querySelector: () => null,
    querySelectorAll: () => []});
  const frames = new Map(), fences = [], window = {};
  const run = {id: 'a', meter: {native: true, frame: (s, f) => frames.set(s, f), fence: (...args) => fences.push(args)}};
  require('node:vm').runInNewContext(require('./live-episode-session.cjs').installScript, {
    document: page, window, __resectionlabEpisode: run, PerformanceObserver: class { observe() {} }, MutationObserver: class { observe() {} },
  });
  const send = (name, detail) => page.dispatchEvent(Object.assign(new Event(name), {detail}));
  const pose = (quantum, geometryRevision) => send('surgical-accepted-pose', {loopId: run.id, quantum, geometryRevision, slots: {}});
  const draw = (serial, poseRevision) => send('anatomy-frame', {serial, trigger: 'fence', gpuTimingSupported: true,
    engineFrame: {poseStateId: 'episode:' + run.id + ':pose:' + poseRevision, poseRevision, slots: {}},
    episodeWall: {episodeId: run.id, wallRevision: 7, fieldRevision: 8}});
  pose(9, 8);
  pose(10, 10);
  draw(27, 9);
  assert.equal(frames.get(27).requiredGeometry, 8);
  assert.equal(frames.get(27).wallFieldRevision, 8);
  assert.equal(frames.get(27).trigger, 'fence');
  send('anatomy-gpu', {serial: 27, completed: true, completionAt: 120, fenceSubmittedAt: 105,
    checks: {count: 2, firstAt: 112, lastTimeoutAt: 112}});
  send('anatomy-gpu', {serial: 28, completed: false, completionAt: 145, checks: {}});
  send('anatomy-gpu-time', {serial: 27, milliseconds: 11});
  send('anatomy-gpu-time', {serial: 28, reason: 'disjoint'});
  assert.deepEqual(fences, [[27, 120]]);
  const timings = window.__episodeHarness.frameTiming;
  assert.equal(timings.length, 2);
  assert.equal(timings[0].checks.lastTimeoutAt, 112);
  assert.equal(timings[1].gpuMs, 11);
  run.id = 'b';
  pose(1, 1);
  draw(29, 9);
  assert.equal(frames.get(29).requiredGeometry, undefined);
  for (let q = 2; q <= 513; q++) pose(q, q);
  draw(30, 1);
  assert.equal(frames.get(30).requiredGeometry, undefined);
});

test('the wide operation reprojects a compact-window ray in RAS and refuses a clipped site', () => {
  const {workingPixel} = require('./live-session-tools.cjs');
  const camera = {position:[10, 20, 30], forward:[0, 0, -1], right:[1, 0, 0], up:[0, 1, 0], fov:90,
    rect:[100, 50, 500, 250]};
  const larger = {...camera, rect:[200, 80, 900, 480]};
  const site = {x:350, y:125}, anchor = [1, 2, -70];
  const result = workingPixel(camera, larger, anchor, site);
  assert.deepEqual(result.chosen, {x:650, y:230});
  assert.deepEqual(result.pointRasMm.map(Math.round), [60, 45, -70]);
  assert.deepEqual(workingPixel(larger, camera, anchor, result.chosen).chosen, site);
  assert.deepEqual(workingPixel(camera, {...larger, position:[20, 20, 30]}, anchor, site).chosen, {x:630, y:230});
  assert.throws(() => workingPixel(camera, {...larger, rect:[200, 80, 300, 480]}, anchor, site), /outside/);
  assert.throws(() => workingPixel(camera, larger, anchor, {x:110, y:300}), /outside/);
});

test('Sandbox probes select the requested hand once and send printable text only on key down', async () => {
  const {probeControls} = require('./live-session-tools.cjs');
  let selected = 'right';
  const sent = [], left = {position: [2, 3, 4]};
  const context = {
    __resectionlabEpisode: {poses: {newest: {slots: {left}}}},
    document: {querySelectorAll: () => [{getAttribute: () => 'true', querySelector: () => ({textContent: selected + ' hand'})}]},
  };
  const controls = probeControls({
    js: code => require('node:vm').runInNewContext(code, context),
    send(method, data) {
      assert.equal(method, 'dispatchKeyEvent');
      sent.push([data.code, data.type, data.text]);
      if (data.code === 'Tab' && data.type === 'keyUp') selected = 'left';
    },
    wait: async ready => assert.ok(await ready()),
  });
  await controls.selectHand('left');
  await controls.selectHand('left');
  assert.equal(await controls.pose('left'), left);
  await controls.holdKey('KeyF', 0);
  assert.deepEqual(sent, [
    ['Tab', 'keyDown', undefined], ['Tab', 'keyUp', undefined],
    ['KeyF', 'keyDown', 'f'], ['KeyF', 'keyUp', undefined],
  ]);
});

test('the Sandbox probes share the drawn camera and leave off-pane points unclamped', () => {
  const {fieldCamera, pixelOf, centreClearance} = require('./live-session-tools.cjs');
  const projection = {position: [0, 0, 10], target: [0, 0, 0], up: [0, 1, 0], verticalFovDeg: 90};
  const pane = {dataset: {steerProjection: JSON.stringify(projection)},
    getBoundingClientRect: () => ({left: 20, top: 30, right: 420, bottom: 230})};
  const js = code => require('node:vm').runInNewContext(code, {document: {querySelector: () => pane}});
  const camera = fieldCamera(js);
  assert.deepEqual([...fieldCamera(js, true).target], projection.target, 'access census retains its target');
  assert.deepEqual(pixelOf(camera, projection.target), {x: 220, y: 130});
  const p = pixelOf(camera, [30, 5, 0]);
  assert.ok(Math.abs(p.x - 520) < 1e-9 && Math.abs(p.y - 80) < 1e-9);
  assert.equal(centreClearance(camera, projection.target, projection.target, [0, 0, -1]).radiusPx, 40);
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
  // So is a command the mailbox dropped beside an applied one of the same press, and each hand's stream is counted by itself.
  const dropped = sessionAccounting(sessionInputRows([{episodeId: 'e3', meter: {commandEvidence: [row(1, 'right', 'move', 100, 60, 'applied', 'ok'),
    row(2, 'right', 'move', 100, null, 'refused', 'MAILBOX_REFUSED'), row(3, 'left', 'move', 100, 40, 'applied', 'ok')]}}]));
  assert.deepEqual([dropped.lost, dropped.lostCommands], [1, 1]);
  assert.deepEqual(dropped.lostRows.flatMap(row => row.lost.map(command => [row.slot, command.seq])), [['right', 2]]);
  assert.deepEqual([dropped.hands.right.commands, dropped.hands.right.lostCommands, dropped.hands.left.commands, dropped.hands.left.lostCommands], [2, 1, 1, 0]);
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

const parkedHand = async () => ({serial: 1, inserted: false, visible: false});

test('opening feedback uses the last drawn instrument and the holding card, with no pose fallback', () => {
  const {drawnHand} = require('./sandbox-opening.cjs');
  const harness = {}, js = code => require('node:vm').runInNewContext(code, {
    window: {__episodeHarness: harness}, document: {querySelector: selector => {
      assert.equal(selector, '[aria-label="Right hand holding"]');
      return {textContent: 'Holding scalp'};
    }}});
  assert.equal(drawnHand(js, 'right'), null);
  const right = {instrument: 'scalpel', inserted: true, visible: false, position: [1, 2, 3], quaternion: [0, 0, 0, 1]};
  harness.lastDrawnFrame = {serial: 19, slots: {right}};
  assert.equal(drawnHand(js, 'right'), null);
  right.visible = true;
  assert.deepEqual({...drawnHand(js, 'right')}, {...right, serial: 19, held: true});
  right.inserted = right.visible = false;
  assert.equal(drawnHand(js, 'right').position, undefined);
});

test('the opening driver withdraws before a pick and repeats the check after the tray brings a tool in', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  let inserted = true, blocked = true;
  const order = [], none = async () => null;
  const h = {out: {}, now: none, takeHand: none, mouse: none, releaseAll: none, card: none, js: none, note: none,
    camera: async () => ({forward: [0, 0, -1], rect: [0, 0, 50, 50]}), pixelOf: () => ({x: 15, y: 20}),
    phase: (_name, _step, run) => run(), pose: slot => slot === 'left' && blocked || slot === 'right' && inserted
      ? {inserted: true, visible: true} : parkedHand(),
    clearHand: async () => { order.push('withdraw'); inserted = false; return {ok: true}; },
    surfaceAt: async (x, y) => { assert.ok(!inserted && !blocked); order.push('pick'); return [x, y, 0]; },
    trayExchange: async () => { order.push('exchange'); inserted = true; },
    bringAt: async () => { order.push('F'); return {ok: false, stopped: 'blocked'}; }};
  const spec = {startAt: 'dura', duraPixels: [[15, 20], [21, 20]]};
  await assert.rejects(opening(h, spec), /unobstructed/);
  assert.deepEqual(order, ['withdraw']);
  blocked = false;
  const result = await opening(h, spec);
  assert.match(result.steps[0].error, /Bring stopped/);
  assert.deepEqual(order, ['withdraw', 'pick', 'pick', 'exchange', 'withdraw', 'pick', 'F']);
});

test('the opening driver uses displayed pixels and rejects absent or off-field strokes before moving', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const picks = [], h = {out: {}, pose: parkedHand, camera: async () => ({forward: [0, 0, -1], rect: [10, 10, 70, 50]}),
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

test('sectioned scalp strokes pick the whole path before pressing and share the return endpoint', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const none = async () => null, inputs = [];
  const h = {out: {}, now: none, camera: async () => ({forward: [0, 0, -1], rect: [0, 0, 100, 100]}),
    surfaceAt: async (x, y) => [x, y, 0], takeHand: async () => { throw Error('before pressing'); },
    phase: (_phase, _step, run) => run(), key: async k => inputs.push(k), releaseAll: none, card: none, js: none, pose: parkedHand, note: none};
  const spec = {incisionPixels: [[5, 8], [29, 8], [41, 20]], reenter: true, stopAfter: 'incision'};
  await assert.rejects(opening(h, {...spec, incisionSectionMm: 0}), /positive section/);
  const r = await opening(h, {...spec, incisionSectionMm: 12});
  assert.equal(r.steps[0].error, 'before pressing');
  assert.deepEqual(r.sections.map(s => s.side), [1, 1, 2, 2]);
  for (let i = 1; i < r.sections.length; i++) assert.deepEqual(r.sections[i - 1].path.at(-1), r.sections[i].path[0]);
  assert.deepEqual(r.sections[0].path.at(-1).pixel, [17, 8]);
  assert.deepEqual(inputs, []);
});

test('the opening driver judges a Reset by what it left, and sends no keys for a step that was not asked for', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const start = {replyStateId: 's', baselineStateId: 's', visible: {baseline: true}}, clean = {episode: 'b', owned: 0, bodies: [], drawn: []};
  const run = async (reset, after) => {
    const none = async () => null, inputs = [], states = [{episode: 'a', owned: 9, bodies: [{id: 1}], drawn: [{id: 1}]}, after];
    const h = {out: {}, now: none, camera: async () => ({forward: [0, 0, -1], rect: [0, 0, 100, 100]}), surfaceAt: async (x, y) => [x, y, 0], reset: async () => reset,
      phase: (_phase, _step, act) => act(), key: async k => inputs.push(k), holdKey: async k => inputs.push(k), releaseAll: none, card: none, pose: async () => ({inserted: false, visible: false, serial: 1}), note: none,
      js: async text => text.includes('detachedCells') ? states.shift() ?? after : null};
    const report = await opening(h, {incisionPixels: [[5, 8], [29, 8]], scalpCentreRasMm: [0, 0, 0], duraPixels: [[13, 19], [16, 21]], holes: [], only: ['reset']});
    assert.deepEqual([inputs, report.steps.map(s => s.name)], [[], ['reset']]);
    return report.steps[0];
  };
  const good = await run(start, clean);
  assert.deepEqual([good.ok, good.faults, good.error], [true, [], undefined]);
  for (const [reset, after] of [[start, {...clean, episode: 'a'}], [{...start, replyStateId: 't'}, clean], [{...start, visible: {baseline: false}}, clean],
    [start, {...clean, bodies: [{id: 2}]}], [start, {...clean, owned: 3}], [start, {...clean, drawn: [{id: 1}]}], [start, null]])
    assert.ok(!(await run(reset, after)).ok);
});

test('the opening driver reads the stop load separately from the soft load', () => {
  const {stoppedLoad} = require('./sandbox-opening.cjs');
  assert.equal(stoppedLoad('Touching · stopped on Skull cortical bone at the tip and Scalp skin against the shaft · 10.0 N · tissue 0.23 N'), 10);
  assert.equal(stoppedLoad('Touching · stopped on something stiff · 3.1 N · tissue 1.3 N'), 3.1);
  assert.equal(stoppedLoad('Touching · tissue 9.0 N'), null);
  assert.equal(stoppedLoad('Stopped on forceps · 4.0 N'), null);
  assert.equal(stoppedLoad(null), null);
});

test('a stopped stroke eases off before drawing and releases the keys when interrupted', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  const inputs = [], none = async () => null;
  let brought = false;
  const pose = async slot => slot !== 'right' || !brought ? parkedHand() : ({position: [15, 20, -4], inserted: true, quaternion: [0, 0, 0, 1]});
  let load = 10, count = 0;
  const h = {out: {}, takeHand: none, mouse: none, now: () => 0, trayExchange: none,
    bringAt: async () => { brought = true; return {ok: true}; }, camera: async () => ({right: [1, 0, 0], up: [0, 1, 0],
      forward: [0, 0, -1], rect: [10, 10, 70, 50]}), pixelOf: () => ({x: 15, y: 20}),
    surfaceAt: async (x, y) => [x, y, 0], shaft: () => [0, 0, -1], pose, freshPose: pose,
    phase: (_name, _step, run) => run(),
    card: async () => count === 2 ? 'Held at the contact limit · in contact with Skull cortical bone at the tip · tissue 9.5 N'
      : 'Stopped on Skull at the tip · ' + load + ' N',
    note: none, js: none, sleep: async () => { if (++count > 3) throw Error('interrupt'); }, releaseAll: none,
    key: async (code, down) => { inputs.push([code, down]); if (down && code === 'KeyS') load = 2; }, holdKey: none};
  const spec = {incisionPixels: [[15, 20], [35, 20]], incisionPasses: 1, reenter: true, scalpLoadN: 4, scalpDepthMm: 12, stopAfter: 'incision'};
  await assert.rejects(opening(h, {...spec, drawFeed: true}), /without held feed/);
  const r = await opening(h, spec);
  assert.equal(r.steps[0].error, 'interrupt');
  assert.deepEqual(inputs, [['Space', true], ['KeyW', true], ['KeyW', false], ['KeyS', true],
    ['KeyS', false], ['ArrowRight', true], ['Space', false], ['ArrowRight', false]]);
});

test('a load-guided draw returns to the pass loop and goes on to the next side', async () => {
  const {opening} = require('./sandbox-opening.cjs');
  let x = 15, z = 4;
  const pressed = new Set(), none = async () => null;
  let brought = false;
  const pose = async slot => slot !== 'right' || !brought ? parkedHand() : ({position: [x, 20, z], inserted: true, quaternion: [0, 0, 0, 1]});
  const h = {out: {}, takeHand: none, now: () => 0, bringAt: async () => { brought = true; return {ok: true}; },
    camera: async () => ({right: [1, 0, 0], up: [0, 1, 0], forward: [0, 0, -1], rect: [10, 10, 70, 50]}),
    pixelOf: () => ({x: 15, y: 20}), surfaceAt: async (u, v) => [u, v, 0],
    shaft: () => [0, 0, -1], pose, freshPose: pose, phase: (_name, _step, run) => run(),
    card: async () => 'Stopped on Skull at the tip · 2 N', note: none, js: none, releaseAll: none,
    key: async (code, down) => down ? pressed.add(code) : pressed.delete(code),
    holdKey: async (code, ms) => {
      if (code === 'KeyS') z = 4;
      if (code === 'ArrowRight') x += ms / 200;
    },
    sleep: async () => {
      if (pressed.has('KeyW')) z = -3.5;
      if (pressed.has('ArrowRight')) x += 5;
      if (pressed.has('ArrowLeft')) x -= 5;
    }};
  const r = await opening(h, {incisionPixels: [[15, 20], [25, 20], [35, 20]], incisionPasses: 2,
    incisionSectionMm: 11, reenter: true, scalpLoadN: 4, scalpDepthMm: 12, stopAfter: 'incision'});
  assert.equal(r.steps[0].error, undefined);
  assert.deepEqual(r.sections.map(s => [s.from, s.to]), [[0, 2], [2, 4]]);
  assert.deepEqual(r.steps[0].track.map(t => [t.pass, t.start[0], t.end[0], t.errMm]),
    [[0, 15, 25, 0], [1, 25, 15, 0], [0, 25, 35, 0], [1, 35, 25, 0]]);
  assert.equal(r.steps[0].through, 'NOT MEASURED');
  assert.equal(pressed.size, 0);
});
