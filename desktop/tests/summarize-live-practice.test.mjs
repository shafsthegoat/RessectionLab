import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

const script = fileURLToPath(new URL('../scripts/summarize-live-practice.mjs', import.meta.url));
const position = z => [0, 0, z];
const tool = z => ({position: position(z), quaternion: [0, 0, 0, 1]});

test('rolling windows include bursts between fixed buckets, skip pauses and deduplicate native tails', t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-summary-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const sandboxSession = {startedAt: 0, end: {at: 45000}, excluded: [[21000, 34000], [20000, 31000]]};
  const batch = {epochMs: 1000, ticks: [1, 2, 18, 19, 25, 34, 44].map((endWall, i) =>
    ({revision: i + 1, tickMs: endWall === 25 ? 99 : i + 1, endWall}))};
  const latency = {clock: {valid: true, offset: 1000}, episodes: [{episodeId: 'first', native: [batch], tail: batch}]};
  const fences = Array.from({length: 450}, (_, i) => i * 100);
  fs.writeFileSync(path.join(dir, 'live.json'), JSON.stringify({sandboxSession}));
  const audit = () => {
    fs.writeFileSync(path.join(dir, 'session-trace.json'), JSON.stringify({latency, fences}));
    return JSON.parse(execFileSync(process.execPath, [script, dir], {encoding: 'utf8'}))[0].activeWindows;
  };
  const result = audit();
  assert.deepEqual(result.ticksPerSecond, {min: 0, max: .2});
  assert.deepEqual(result.completedFps, {min: 10, max: 10});
  assert.deepEqual(result.tickMs, {n: 6, median: 3, p95: 7, max: 7});
  assert.equal(result.coverage[0].ticks, 7);
  latency.clock.valid = false;
  assert.equal(audit().ticksPerSecond, null);
});

test('an untimed video reports functional checks without claiming performance', t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-summary-'));
  t.after(() => fs.rmSync(dir, {recursive:true, force:true}));
  const receipt = {manipulationChecks:{physicalCoverage:false}, episode:{
    recording:{untimed:true, frames:520, failures:0}, measured:{meter:{displayFps:48}}}};
  fs.writeFileSync(path.join(dir, 'live.json'), JSON.stringify(receipt));
  const [summary] = JSON.parse(execFileSync(process.execPath, [script, dir], {encoding:'utf8'}));
  assert.deepEqual(summary, {dir, kind:'episode', untimed:true, checks:receipt.manipulationChecks,
    frames:520, captureFailures:0});
});

function summarize(input, revisions, states, simulatedPerWallSecond) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-summary-'));
  try {
    const shown = states.map(({z, fenceAt}, quantum) => ({loopId: 'gesture', quantum, stateId: `state-${quantum}`, fenceAt, tool: tool(z)}));
    const quanta = states.map(({seq, start, status = 'accepted', operation = input.operation}, quantum) => ({
      quantum, inputSeq: seq, startEpochMs: start + 1000, operation, status,
    }));
    const receipt = {continuous: true, passed: true, clock: {offset: 1000}, loops: [{requestId: 'gesture', quanta}],
      manipulation: [{kind: 'cusa', slot: 'right', initial: {tools: {right: tool(0)}}, shown, loopIds: ['gesture'],
        revisions: revisions.map(({seq, at, target}) => ({loopId: 'gesture', seq, at,
          intent: {target: {position: position(target)}, apply: input.operation === 'apply'}})),
        commanded: [input], inputs: [input], focus: {focused: true}, finalStateShown: true,
        rendering: {gpuMs: [], frameIntervalsMs: []}, physics: {simulatedPerWallSecond},
        delivery: {sent: shown.length, fenced: shown.length}}]};
    fs.writeFileSync(path.join(dir, 'live.json'), JSON.stringify(receipt));
    return JSON.parse(execFileSync(process.execPath, [script, dir], {encoding: 'utf8'}))[0].manipulation.strokes[0];
  } finally {
    fs.rmSync(dir, {recursive: true, force: true});
  }
}

test('a reversal can be visible before the tool crosses its pre-input pose', () => {
  const result = summarize({name: 'reverse', operation: 'move', eventAt: 100, inputToVisibleMs: 50, fenceAt: 150}, [
    {seq: 1, at: 80, target: 2}, {seq: 2, at: 105, target: 1}, {seq: 3, at: 120, target: 0},
  ], [
    {seq: 1, start: 82, z: 1, fenceAt: 95},
    {seq: 1, start: 96, z: 1.45, fenceAt: 110},
    {seq: 2, start: 115, z: 1.25, fenceAt: 126},
    {seq: 3, start: 135, z: .85, fenceAt: 150},
  ]);
  assert.equal(result.inputToVisibleMs.p95, 50);
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 26);
  assert.equal(result.preInputPoseCrossingMs.p95, 50);
  assert.equal(result.inputToDispatchMs.p95, 5);
  assert.equal(result.inputToFirstSampleMs.p95, 15);
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-2');
  assert.equal(result.pairedInputs[0].preInputPoseCrossingStateId, 'state-3');
  assert.equal(result.gates.atLeastRealtimeSimulation, false);
});

test('the first accepted stationary apply is visible without a pose crossing', () => {
  const result = summarize({name: 'act', operation: 'apply', eventAt: 100, inputToVisibleMs: 45, fenceAt: 145}, [
    {seq: 1, at: 105, target: 0},
  ], [
    {seq: 1, start: 108, z: 0, fenceAt: 120, status: 'rejected'},
    {seq: 1, start: 130, z: 0, fenceAt: 145},
  ], 1);
  assert.equal(result.inputToFirstSampleMs.p95, 8);
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 45);
  assert.equal(result.preInputPoseCrossingMs.n, 0);
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-1');
  assert.equal(result.gates.atLeastRealtimeSimulation, true);
});

test('a numbered wheel withdrawal resolves the first accepted retreat from a stationary grip', () => {
  const result = summarize({name: 'grip-withdraw-2', operation: 'move', eventAt: 100}, [
    {seq: 1, at: 80, target: -.25}, {seq: 2, at: 106, target: -.5},
  ], [
    {seq: 1, start: 90, z: -.25, fenceAt: 95},
    {seq: 2, start: 110, z: -.25, fenceAt: 119},
    {seq: 2, start: 125, z: -.5, fenceAt: 136},
  ]);
  assert.equal(result.pairedInputs[0].name, 'grip-withdraw-2');
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-2');
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 36);
});

test('a scenario session prints the configuration at the end and a met or unmet line per gate', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-scenario-'));
  try {
    const stat = (median, p95) => ({n: 3, median, p95, max: p95});
    const window = (start, ticks, fps, p95) => ({start, seconds: 10, loopSeconds: 8, quanta: 10, worldTicks: ticks * 8, worldTicksPerWallSecond: ticks * .8,
      worldTicksPerLoopSecond: ticks, simulatedPerWall: .3, simulatedPerLoopSecond: ticks / 40, fps, fencedFrames: fps * 10, inputs: 4, unmatched: 0,
      inputToVisibleMs: stat(p95 / 2, p95), strictP95Ms: p95, staleGeometryMs: stat(0, 40), newtonIterations: stat(2, 3)});
    const metrics = {session: window(0, 30, 70, 400), windows: [window(0, 45, 70, 60), window(10000, 12, 70, 900)],
      inputToVisible: {byKind: {press: {inputs: 2, measured: 2, ms: stat(300, 400), strictP95Ms: 400}},
        unmatched: [{kind: 'stop', gesture: 'cut-a', at: 5, reason: 'the engine refused the quantum'}], rows: [{}, {}, {}]},
      staleGeometry: {frames: 3, ms: stat(0, 40), framesOver100Ms: 0}, memory: {sidecar: {startMiB: 400, endMiB: 420, peakMiB: 430, slopeMiBPerMinute: 2}},
      solver: {sampledStates: 2, iterations: stat(2, 3), relativeResidual: stat(1e-9, 1e-8), maxIterations: 3}, refusals: [{reason: 'contact limit', count: 2}]};
    const integrated = {status: {items: [{item: 'removalField2', state: 'active'}, {item: 'embeddedVessels', state: 'absent'}], complete: false},
      refusal: {item: 'embeddedVessels', reason: 'rejected: EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH'}};
    fs.writeFileSync(path.join(dir, 'live.json'), JSON.stringify({viewport: [1440, 900], stepping: 'r2-40', passed: true,
      scenario: {configuration: 'integrated', durationS: 60, metrics, completed: true, window: {wallSeconds: 90}, gestures: [{}], commits: [],
        segments: [{name: 'hold', skipped: 'no retract or grasp instrument in this case\'s catalogue'}], final: {integrated}}}));
    const text = execFileSync(process.execPath, [script, '--text', dir], {encoding: 'utf8'});
    assert.match(text, /refused embeddedVessels: rejected: EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH/);
    assert.match(text, /UNMET world ticks per wall second while a loop runs >= 40: session 30, worst window 12/);
    assert.match(text, /\n  MET +frames per second >= 30/);
    assert.match(text, /UNMET p95 input-to-visible/);
    assert.match(text, /1× the engine refused the quantum/);
    const json = JSON.parse(execFileSync(process.execPath, [script, dir], {encoding: 'utf8'}))[0];
    assert.equal(json.kind, 'scenario');
    assert.deepEqual(json.gates.map(g => g.met), [false, false, true, false]);
    assert.equal(json.session.segments[0].skipped, 'no retract or grasp instrument in this case\'s catalogue');
  } finally {
    fs.rmSync(dir, {recursive: true, force: true});
  }
});

test('session delivery follows the winning command, first covering FIELD and same-episode installed revision', t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-delivery-'));
  t.after(() => fs.rmSync(dir, {recursive:true, force:true}));
  const input = {seq:2, slot:'right', inputAt:10, ms:120, episode:'current', classification:'applied',
    firstVisibleClassification:'applied', firstVisibleMs:85, fieldOrCardClassification:'applied', fieldOrCardMs:52};
  const match = {...input, revision:4, effect:'removal', kind:'hold', timing:{fieldRevision:6,
    stamps:{field:{publishedEpochMs:1070, rendererAt:73}, frameStartedAt:107, submittedAt:110}, hops:{effectToFieldPublish:45, readyToFrameStart:32}}};
  const latency = {episodes:[{episodeId:'current', matches:[{...match, seq:1, ms:160}, match], commands:[],
    fieldOrCard:[{...match, ms:52, slot:'left'}, {...match, ms:52, seq:3}, {...match, ms:88}],
    firstVisible:[{...match, ms:85, slot:'left'}, {...match, ms:85, inputAt:11},
      {...match, ms:85, seq:1}, {...match, ms:99}],
    native:[{frames:[{revision:4, fields:{materialBoundaryV1:{revision:4}}, fieldPublishedEpochMs:1030},
      {revision:6, fieldMs:1, fieldPublishedEpochMs:1070}]}]}],
    stages:['prior','current'].flatMap((episodeId,i) => [{episodeId, revision:6, stage:'viewer-install', at:80, ms:i+2},
      {episodeId, revision:6, stage:'unit-install', at:73, ms:26+i}]),
    bands:[{stateId:'episode:current:6:9', kind:'band', outcome:'applied', doneAt:95, workerMs:7}]};
  fs.writeFileSync(path.join(dir,'live.json'), JSON.stringify({sandboxSession:{}}));
  fs.writeFileSync(path.join(dir,'session-trace.json'), JSON.stringify({inputs:[input], latency}));
  const [{delivery,firstDelivery,cardDelivery}] = JSON.parse(execFileSync(process.execPath,[script,dir],{encoding:'utf8'}));
  assert.deepEqual(cardDelivery.rows.map(r => [r.seq, r.ms.total]), [[3,52]]);
  assert.deepEqual(firstDelivery.rows.map(r => [r.seq, r.ms.total]), [[1,85]]);
  assert.equal(delivery.rows[0].seq,2);
  assert.equal(firstDelivery.rows[0].ms.readyToFrame,32);
  assert.equal(firstDelivery.rows[0].ms.installedToFrame,7);
  assert.equal(firstDelivery.rows[0].ms.preparedToFrame,24);
  const {total, publication, laterField, encode, install, worker} = delivery.classes.hold;
  assert.deepEqual([total.n,total.p95,publication.p95,laterField.p95,encode.p95,install.p95,worker.p95],[1,120,5,40,1,3,7]);
});

test('paged long receipts preserve all rows and refuse incomplete parts', async t => {
  const {writeSessionTrace,readSessionTrace} = await import('../electron/sandbox-session-trace.cjs');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'rslab-pages-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const trace={fences:Array.from({length:15001},(_,i)=>25*i),latency:{episodes:[{native:Array.from({length:50},(_,i)=>({tick:i}))}]}};
  writeSessionTrace(dir,trace);
  assert.deepEqual(readSessionTrace(dir),trace);
  fs.writeFileSync(path.join(dir,'trace-0.json'),'[]');
  assert.throws(()=>readSessionTrace(dir),/Incomplete session trace/);
});

test('long trace rows remain iterable at harvest and on disk without merging every case',async t=>{
  const {readSessionTrace}=await import('../electron/sandbox-session-trace.cjs');
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'rslab-series-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const parts={tracePages:[0,2],count:3,series:0};
  fs.writeFileSync(path.join(dir,'session-trace.json'),JSON.stringify({latency:{stages:parts}}));
  fs.writeFileSync(path.join(dir,'trace-0-0.json'),'[1,2]');
  fs.writeFileSync(path.join(dir,'trace-0-1.json'),'[3]');
  const trace=readSessionTrace(dir,true);
  assert.deepEqual([...trace.latency.stages],[1,2,3]);
  assert.deepEqual(readSessionTrace(dir).latency.stages,[1,2,3]);
  trace.latency.stages.concat([4]);
  fs.writeFileSync(path.join(dir,'session-trace.json'),JSON.stringify(trace));
  assert.deepEqual(readSessionTrace(dir).latency.stages,[1,2,3,4]);
});
