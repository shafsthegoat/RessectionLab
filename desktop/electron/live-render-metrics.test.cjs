'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {classifyInputs, measureInputAdmission, summarizeLiveRender, trialSchedule, stats, summarizeMemory} = require('./live-render-metrics.cjs');

test('revision 6 includes priority lifts in admission counts and preserves unknown counters', () => {
  const end = (revision, inputAdmission) => ({episodeId:'run',summary:{inputAdmissionRevision:revision,inputAdmission}});
  const counts = {acceptedBehind:1,acceptedBehindByCommand:{withdraw:1},refusedBehind:0};
  const session = {runKind:'timed',ends:[end(6,counts)],gates:[{id:'input-latency',status:'PASS'}]};
  const admission = measureInputAdmission(session);
  assert.equal(admission.complete,true);
  assert.equal(admission.acceptedBehind,1);
  assert.deepEqual(admission.episodes[0].acceptedBehindByCommand,{withdraw:1});
  assert.equal(session.gates[0].status,'FAIL');
  assert.equal(measureInputAdmission({ends:[end(6,{acceptedBehind:0})]}),undefined);
  assert.equal(measureInputAdmission({ends:[end(99,counts)]}),undefined);
});

test('admission counts span episodes, expose missing episodes and fail a timed latency gate even without a match', () => {
  const end = (episodeId, acceptedBehind, refusedBehind) => ({episodeId, summary: {inputAdmissionRevision: 2,
    inputAdmission: {warnTicks: 4, refuseTicks: 40, acceptedBehind, refusedBehind}}});
  const session = {runKind: 'timed', ends: [end('first', 3, 2), end('second', 5, 0)],
    gates: [{id:'input-latency',status:'PASS'}, {id:'frames',status:'PASS'}],
    gatesWithoutProbe: [{id:'input-latency',status:'NOT MEASURED'}]};
  session.ends[1].summary.inputAdmissionRevision = 5;
  measureInputAdmission(session);
  measureInputAdmission(session);
  assert.equal(session.inputAdmission.acceptedBehind, 8);
  assert.equal(session.inputAdmission.refusedBehind, 2);
  assert.deepEqual(session.gates.map(g=>g.status), ['FAIL', 'PASS']);
  assert.equal(session.gatesWithoutProbe[0].status, 'FAIL');
  const partial = {ends: [end('first', 0, 0), {episodeId:'legacy'}], gates:[{id:'input-latency',status:'PASS'}]};
  measureInputAdmission(partial);
  assert.equal(partial.inputAdmission.complete, false);
  assert.equal(partial.gates[0].status, 'NOT MEASURED');
  const film = {runKind:'film', ends: session.ends, gates:[{id:'input-latency',status:'NOT MEASURED'}]};
  measureInputAdmission(film);
  assert.equal(film.gates[0].status, 'NOT MEASURED');
});

const key = (type, code, at) => ({type, code, at});
const slot = (z, active = false) => ({position: [0, 0, z], quaternion: [0, 0, 0, 1], active, inserted: true});

test('input changes are classified as press, reversal, stop, activation and release', () => {
  const rows = classifyInputs([key('keydown', 'Space', 0), key('keydown', 'KeyW', 10), key('keydown', 'KeyS', 300),
    key('keyup', 'KeyW', 301), key('keyup', 'KeyS', 500), key('keyup', 'Space', 600),
    {type: 'wheel', deltaY: -120, at: 1000}, {type: 'wheel', deltaY: -120, at: 1010}, {type: 'wheel', deltaY: 120, at: 1300}]);
  assert.deepEqual(rows.map(r => [r.kind, r.direction ?? null]), [['activation', null], ['press', 1], ['reversal', -1],
    ['stop', -1], ['release', null], ['press', 1], ['reversal', -1]]);
});

test('the summary separates render rate, delivery, visible change and input latency', () => {
  // Frames every 16 ms; the engine pose moves forward from frame 3 and the activation shows at frame 2.
  const frames = [], fences = [], gpu = [];
  for (let i = 0; i < 20; i++) {
    const z = i < 3 ? 0 : Math.min(1, (i - 2) * .1);
    const changed = i >= 3 && i <= 12 ? ['pose'] : i === 2 ? ['pose'] : [];
    frames.push({serial: i, at: 100 + 16 * i, cpuMs: 2, preview: false, stateId: 's' + Math.min(i, 12),
      engine: {changed, poseStateId: 's' + Math.min(i, 12), settledStateId: 's' + Math.min(i, 12), slots: {right: slot(z, i >= 2)}, removal: null}});
    fences.push({serial: i, at: 100 + 16 * i + 10, completed: true});
    gpu.push({serial: i, ms: i === 5 ? 20 : 5, completed: true});
  }
  const states = Array.from({length: 13}, (_, i) => ({stateId: 's' + i, quantum: i, receivedAt: 100 + 16 * i - 5, loopId: 'L', inputSeq: i >= 3 ? 2 : i >= 2 ? 1 : 0, status: 'accepted', operation: 'apply',
    startEpochMs: 60 + 16 * i, committedEpochMs: 90 + 16 * i, skippedBefore: 0, lagS: .1, changedFields: i === 6 ? ['cusaV4'] : []}));
  const loopInputs = [101.5, 140.5, 400.5].map((at, i) => ({loopId: 'L', seq: i + 1, at}));
  const trace = {frames, fences, gpu, publications: [], states, loopInputs, acks: [], ends: [], deferred: [],
    inputs: [key('keydown', 'Space', 101), key('keydown', 'KeyW', 140), key('keyup', 'KeyW', 400)], stalls: [{at: 200, ms: 12}], loaf: []};
  const summary = summarizeLiveRender(trace, {start: 90, end: 420, toRenderer: e => e});
  assert.equal(summary.continuousRender.frames, 20);
  assert.equal(summary.continuousRender.gpuMs.over16_7, 1);
  assert.equal(summary.continuousRender.mainThreadStalls.over8, 1);
  assert.equal(summary.stateDelivery.received, 13);
  assert.equal(summary.stateDelivery.shown, 13);
  assert(summary.visibleChange.byKind.pose > 0 && summary.visibleChange.byKind.geometry === 0);
  assert.equal(summary.visibleChange.geometrySettle.states, 1);
  const {byKind} = summary.inputToVisible;
  assert.equal(byKind.activation.measured, 1);
  assert.equal(byKind.activation.poseMs.median, 100 + 32 + 10 - 101);
  assert.equal(byKind.press.measured, 1);
  assert(byKind.press.poseMs.median > 0);
});

test('trial schedules are reproducible, phase randomised and independent of feedback', () => {
  const cycle = [['a', 'Space', true, [100, 200]], ['b', 'KeyW', true, [10, 20]]];
  const one = trialSchedule(3, cycle, 7), two = trialSchedule(3, cycle, 7), three = trialSchedule(3, cycle, 8);
  assert.deepEqual(one, two);
  assert.notDeepEqual(one, three);
  assert.equal(one.length, 6);
  assert(one.every((s, i) => i % 2 ? s.waitMs >= 10 && s.waitMs <= 20 : s.waitMs >= 100 && s.waitMs <= 200));
});

test('statistics and memory summaries', () => {
  assert.deepEqual(stats([5, 1, 3, 2, 4]), {n: 5, median: 3, p95: 5, max: 5});
  assert.deepEqual(summarizeMemory([{at: 0, renderer: 10, sidecar: 5}, {at: 1, renderer: 12, sidecar: 4}]),
    {rendererMiB: {start: 10, peak: 12, end: 12}, sidecarMiB: {start: 5, peak: 5, end: 4}});
});

// ---- Free Sandbox session aggregation ----
const m = require('./live-render-metrics.cjs');
const poseRows = (episode, from, count, hz = 40, lag = 0, start = 0) => Array.from({length: count}, (_, i) => ({at: from + i * 1000 / hz, episode, quantum: start + i + 1, simulatedS: (start + i) / hz, lagS: lag}));

test('ranges subtract and merge', () => {
  assert.deepEqual(m.mergeRanges([[5, 9], [0, 3], [2, 4]]), [[0, 4], [5, 9]]);
  assert.deepEqual(m.subtractRanges([[0, 10]], [[2, 3], [5, 7]]), [[0, 2], [3, 5], [7, 10]]);
  assert.deepEqual(m.subtractRanges([[0, 10]], [[-5, 20]]), []);
  assert.equal(m.rangesLength([[0, 2], [5, 6]]), 3);
});

test('a window counts ticks over the whole interval, completed frames and active inputs', () => {
  const poses = poseRows('a', 0, 400);              // 10 s at 40 Hz
  const fences = Array.from({length: 300}, (_, i) => i * 1000 / 30);
  const inputs = [{inputAt: 100, classification: 'applied', ms: 40}, {inputAt: 200, classification: 'applied', ms: 80}, {inputAt: 300, classification: 'unexplained', ms: null},
    {inputAt: 20000, classification: 'applied', ms: 999}];
  const row = m.sessionRangeMetrics({poses, fences, inputs, stale: [50, 60]}, [[0, 10000]]);
  assert.equal(row.ticksPerSecond, 40);
  assert.equal(row.simulatedOverWall, 1);
  assert.equal(row.fps, 30);
  assert.equal(row.staleFrames, 2);
  assert.equal(row.inputs.n, 3);
  assert.equal(row.inputs.counts.unexplained, 1);
  assert.equal(row.inputs.matched, 2);
  assert.equal(row.inputs.responseMs.p95, 80);
});

test('an excluded interval is not simulation time and an episode boundary is not a tick', () => {
  const poses = [...poseRows('a', 0, 200), ...poseRows('b', 8000, 200)];   // a runs 0-5 s, b starts at 8 s
  const row = m.sessionRangeMetrics({poses}, [[0, 14000]], [[5000, 8000]]);
  assert.equal(row.seconds, 11);
  assert.equal(row.ticksPerSecond, 400/11);
  const slow = m.sessionRangeMetrics({poses: poseRows('a', 0, 100, 20, 0.25)}, [[0, 5000]]);
  assert.equal(slow.ticksPerSecond, 20);
  assert.equal(slow.owedTicks.mean, 10);
  assert.equal(slow.owedTicks.max, 10);
});

test('a percentile of percentiles is never a tick percentile', () => {
  const rates = [{at: 500, tickMs: {p50: 5, p95: 9, max: 12}, behindTicks: 0}, {at: 1500, tickMs: {p50: 6, p95: 20, max: 40}, behindTicks: 3}, {at: 12000, tickMs: {p50: 99, p95: 99, max: 99}, behindTicks: 9}];
  assert.equal(m.sessionRangeMetrics({rates}, [[0, 2000]]).tickMs, null);
  const rawTicks = Array.from({length: 40}, (_,i)=>({at:i*25, tickMs:i<37?5:40}));
  const row = m.sessionRangeMetrics({rates, rawTicks}, [[0, 2000]]);
  assert.equal(row.tickMs.p95, 40);
  assert.equal(row.tickMs.p50, 5);
  assert.equal(row.tickMs.max, 40);
  assert.equal(row.behindTicksMax, 3);
});

test('windows, phases and thirds partition the same records', () => {
  const data = {poses: poseRows('a', 0, 1200), fences: Array.from({length: 900}, (_, i) => i * 1000 / 30)};
  const windows = m.sessionWindows(data, 0, 30000, [], ([a]) => a < 5000 ? 'cut' : 'idle');
  assert.equal(windows.length, 3);
  assert.deepEqual(windows.map(w => w.phase), ['cut', 'idle', 'idle']);
  assert(windows.every(w => w.ticksPerSecond === 40 && w.fps === 30 && !w.partial));
  const partial = m.sessionWindows(data, 0, 24000, []);
  assert.equal(partial.at(-1).partial, true);
  const phases = m.sessionPhaseMetrics(data, [{phase: 'cut', start: 0, end: 5000}, {phase: 'cut', start: 10000, end: 15000}, {phase: 'idle', start: 20000, end: 25000}]);
  assert.equal(phases.cut.intervals, 2);
  assert.equal(phases.cut.seconds, 10);
  assert.equal(phases.idle.ticksPerSecond, 40);
  const thirds = m.sessionThirds(data, 0, 30000);
  assert.deepEqual(thirds.map(t => t.name), ['early', 'middle', 'late']);
  assert(thirds.every(t => t.seconds === 10 && t.ticksPerSecond === 40));
});

test('backlog grows only when the least-squares slope and the rise from the first to the last third are both large', () => {
  const window = (i, mean) => ({start: i * 10000, end: (i + 1) * 10000, partial: false, owedTicks: {n: 400, mean}});
  const flat = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, .3 + (i % 2) * .1)));
  assert.equal(flat.growing, false);
  const rising = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, i * 2)));
  assert.equal(rising.growing, true);
  assert(rising.slopeTicksPerMin > 1);
  const bounded = m.backlogTrend(Array.from({length: 12}, (_, i) => window(i, i < 6 ? 0 : 1.5)));   // a small step is not growth
  assert.equal(bounded.growing, false);
  assert.equal(m.backlogTrend([window(0, 1), window(1, 2)]).growing, null);
});

test('memory slope is the least-squares MiB per minute after the first 30 s', () => {
  const samples = Array.from({length: 40}, (_, i) => ({at: 1000 + i * 5000, renderer: 800 - (i < 6 ? 200 : 0) + (i >= 6 ? i * 5000 / 60000 * 10 : 0), gpu: 300, main: 100, sidecar: i < 2 ? 50 : 1000}));
  const slopes = m.memorySlopes(samples, 1000);
  assert.equal(slopes.gpu.slopeMiBPerMin, 0);
  assert(Math.abs(slopes.renderer.slopeMiBPerMin - 10) < .1, JSON.stringify(slopes.renderer));
  assert.equal(slopes.sidecar.slopeMiBPerMin, 0);                       // the early rise is left out
  assert(slopes.spanS > 150);
  assert.equal(m.memorySlopes(samples.slice(0, 3), 1000).renderer, null);
  assert.equal(m.leastSquares([[0, 1], [1, 3]]), null);
});

test('the low points of a collected heap show what it retains, not the climb between collections', () => {
  const at = i => 1000 + i * 5000;
  const saw = retained => Array.from({length: 54}, (_, i) => ({at: at(i), renderer: 1700 + (i % 5) * 60 + (i > 45 ? (i % 5) * 60 : 0) + retained * i * 5 / 60}));
  const slope = (rows, options) => m.memorySlopes(rows, 1000, options).renderer.slopeMiBPerMin;
  assert(slope(saw(0)) > 5);
  assert.equal(slope(saw(0), {lowPointMs: 30000}), 0);
  assert(Math.abs(slope(saw(25), {lowPointMs: 30000}) - 25) < 3);         // real retention still shows
  const climbing = {at: at(54), renderer: 2500};                         // the run ended just after a new window began
  assert.equal(slope([...saw(0), climbing], {lowPointMs: 30000}), 0);
});

test('frames at the reduced resolution of a moving view are counted apart from the working picture', () => {
  const fences = Array.from({length: 100}, (_, i) => i * 20), reduced = fences.slice(50, 80);
  const all = m.sessionRangeMetrics({fences, reduced}, [[0, 2000]]);
  assert.deepEqual([all.fps, all.reducedFrames, all.fullResolutionFps], [50, 30, 35]);
  assert.equal(m.sessionRangeMetrics({fences, reduced}, [[0, 1000]]).reducedFrames, 0);
  const unrecorded = m.sessionRangeMetrics({fences}, [[0, 2000]]);
  assert.deepEqual([unrecorded.reducedFrames, unrecorded.fullResolutionFps], [null, null], 'not recorded is not zero');
});

test('sliding rates include interior slow and fast windows, half-open ties, pauses and empty spans', () => {
  const {slidingRates} = require('./live-render-metrics.cjs');
  const normal = Array.from({length: 801}, (_, i) => i * 25);
  const spans = [[0, 20000]];
  const exact = slidingRates(normal, spans);
  assert.deepEqual([exact.min, exact.max], [40, 40]);
  // Two 400-tick buckets, a 405-tick window across their boundary.
  const burst = [...normal.slice(5), ...Array(5).fill(9500)];
  const r = slidingRates(burst, spans);
  assert.deepEqual([r.min, r.max], [40, 40.5]);
  assert.equal(burst.filter(t => t >= r.maxAt && t < r.maxAt + 10000).length, 405);
  assert.equal(slidingRates([], [[100, 10100]]).min, 0);
  assert.equal(slidingRates([], [[0, 9999], [10000, 19999]]), null);
  assert.equal(slidingRates([0, 10000], [[0, 10000]]).max, .1);
  assert.equal(slidingRates([0, 10000.1], [[0, 10000.1]]).min, 0);
});

test('separate same-hand tool and physical fences keep queue and approach, ignore card, count only active frames', () => {
  const {activeWindows} = require('./live-render-metrics.cjs');
  const id = 'A', inputAt = 10, slot = 'right', seq = 1;
  const command = {slot, seq, inputAt, eventTimed: true, kind: 'steer'};
  const hit = (revision, effect) => ({...command, revision, frameSerial: revision, effect, ms: 25 * revision,
    timing: {consumedRevision: 3, stamps: {inputAt, intentAt: 60, dispatchAt: 65, fenceAt: inputAt + 25 * revision,
      input: {tickStartEpochMs: 1070}}}});
  const ticks = Array.from({length: 800}, (_, i) => ({revision: i + 1, tickMs: 10, endWall: (i + 1) / 40, softFallbacks: 0}));
  const completed = [3,4,8,500].map(n => ({serial: n, at: n*25+3, frameStartedAt: n*25+1, fenceAt: n*25+10, poseRevision: n,
    contentRevision: n === 8 ? n : n-1, wallRevision: n, geometryStale: n === 8}));
  const episode = {episodeId: id, commands: [command], native: [{epochMs: 1000, ticks}], completed,
    drawnTool: [hit(4,'move'),hit(3,'move')], engineResponse: [hit(2,'card')], firstVisible: [hit(8,'removal')]};
  const s = {startedAt: 0, end: {at: 20000}, excluded: [[10000,13000]], trace:{inputs:1,fences:4}, phases: [{phase:'cut',start:0,end:250}],
    ends:[{episodeId:id,summary:{engine:'native',rateHz:40,ticks:800,softFallbacks:0}}],completed:true,gates:[{id:'programme',status:'PASS'}]};
  const trace = {latency:{clock:{valid:true,offset:1000,maxErrorMs:.2},episodes:[episode]},inputs:[command],fences:completed.map(f => f.fenceAt)};
  const links = [], a = activeWindows(s, trace, links);
  assert.equal(a.gates.physicalMs,'FAIL');
  assert.equal(a.gates.toolMs,'PASS');
  assert.equal(a.gates.inputAdmission, 'NOT MEASURED');
  assert.equal(a.gates.inputWindowCoverage, 'PASS');
  const gap = activeWindows({...s, excluded: [], ends: [{episodeId:id, summary: {...s.ends[0].summary,
    inputAdmissionRevision: 2, inputAdmission: {acceptedBehind: 1, refusedBehind: 0}}}]}, trace);
  assert.equal(gap.gates.inputAdmission, 'FAIL');
  assert.equal(gap.gates.inputWindowCoverage, 'NOT MEASURED');
  assert.equal(gap.inputWindows.toolMs.minSamples, 0);
  assert.ok(gap.inputWindows.toolMs.at > inputAt);
  assert.equal(gap.worstP95.physicalMs.p95, 200);
  assert.equal(a.byActivity.cut.physicalMs.p95,200);
  assert.equal(a.byActivity.cut.toolMs.p99,75);
  assert.equal(a.byActivity.all.fieldAgeMs.p95,35);
  assert.equal(a.staleFrames,1);
  assert.equal(a.activeFrames,3);
  assert.deepEqual(links.map(x=>[x.kind,x.inputAt,x.tick,x.tickEndAt,x.frameSerial,x.fenceAt]),[['tool',10,3,75,3,85],['physical',10,3,75,8,210]]);
  assert.equal(a.presentation,'NOT MEASURED');
  // A slow interval inside a much faster case is still an active-window failure.
  for(let i=160;i<181;i++) ticks[i].tickMs=26;
  const slow=activeWindows(s,trace);
  assert.equal(slow.tickMs.p95,10);
  assert.equal(slow.worstP95.tickMs.p95,26);
  assert.equal(slow.gates.tickP95,'FAIL');
  episode.tail={epochMs:1000,ticks:[{...ticks[0],tickMs:999}]};
  assert.equal(activeWindows(s,trace).gates.tickRate,'NOT MEASURED');
  episode.tail=null;
  command.eventTimed=false;
  assert.equal(activeWindows(s,trace).gates.physicalMs,'NOT MEASURED');
});

test('retained footprint uses each process separately after warm-up, resets never pooled', () => {
  const {sessionFootprint} = require('./live-render-metrics.cjs');
  const footprints = Array.from({length: 55},(_,i)=>({at:i*10000,sumMiB:4000,processes:{'renderer/1':10,'gpu/2':10,'main/3':10,'sidecar/4':10+(i%28)*2}}));
  const session={footprints,warmUpMs:60000,startEpochMs:0,startedAt:0};
  assert.equal(sessionFootprint(session,[[0,50000]]).ready,false);
  const metrics = sessionFootprint(session, [[0,260000],[280000,540000]]);
  assert.equal(metrics.ready,true);
  assert.equal(metrics.cases.length,2);
  assert.equal(metrics.within,false);
  assert.ok(Math.abs(metrics.cases[0]['sidecar/4'].slopeMiBPerMin-12)<1e-8);
  assert.equal(sessionFootprint(session,[[0,170000]]).ready,false);
  footprints[4].processes['gpu/2']=null;
  assert.equal(sessionFootprint(session,[[0,200000]]).complete,false);
});

test('steady short and slow long backlog growth cannot disappear into thresholds', () => {
  for(const [count, speed] of [[12,1.4],[180,.9]]){
    const windows=Array.from({length:count},(_,i)=>({start:i*10000,end:(i+1)*10000,owedTicks:{mean:speed*i/6,n:400}}));
    assert.equal(m.backlogTrend(windows).growing,true);
  }
  const partial=m.sessionRangeMetrics({poses:poseRows('a',0,80),inputs:[{inputAt:0},{inputAt:5000}]},[[0,12000]],[[4000,6000]]);
  assert.equal(partial.ticksPerSecond,8);
  assert.equal(partial.inputs.n,1);
});

test('footprint slope uses unrounded chronological points and the raw peak', () => {
  const samples=Array.from({length:40},(_,i)=>({at:i*10000,renderer:100+i*10.004/6}));
  const slope=m.memorySlopes(samples.reverse(),0,{lowPointMs:30000});
  assert.ok(slope.renderer.slopeMiBPerMin>10 && slope.renderer.slopeMiBPerMin<10.01);
  assert.equal(slope.renderer.peakMiB,samples[0].renderer);
  assert.equal(slope.renderer.fitSpanS,330);
});

test('a 12 MiB/min increase cannot pass on the low points of an incomplete collection cycle', () => {
  // The independent J10 and J10b cases, copied as parameters rather than expected rounded slopes.
  for (const [duration,period,phase,amplitude] of [[180,100,65,150],[210,180,10,200]]) {
    const footprints = [];
    for(let t=0;t<=duration;t+=10){
      const renderer = 1000 + 12*t/60 + amplitude*((t+phase)%period)/period;
      footprints.push({at: t*1000, processes:{'renderer/1':renderer,'gpu/2':500,'main/3':200,'sidecar/4':700},
        sumMiB: renderer+1400});
    }
    const f = m.sessionFootprint({startedAt:0,startEpochMs:0,warmUpMs:30000,footprints}, [[0,duration*1000]]);
    const fit = f.cases[0]['renderer/1'];
    assert.equal(f.ready, false);
    assert.equal(f.within, false);
    if(period===180){
      assert.ok(fit.oppositeSigns && fit.slopeMiBPerMin<0 && fit.rawSlopeMiBPerMin>0);
      assert.ok(fit.endpointMiBPerMin>10);
    }else assert.ok(fit.fitSpanS < 120);
  }
});

test('ten timed Resets use fixed warm-up, per-PID simultaneous totals, every baseline and every time', () => {
  const rest = i => ({'gpu/1':200,'sidecar/2':800,'main/3':100,'renderer/4':100+i});
  const footprints = [{at:0,sumMiB:1200,processes:rest(0)}];
  const resetCycles=Array.from({length:11},(_,i)=>({warmUp:i===0,afterReset:{baselineDigest:'same'},baselineDrawn:true,
    resetToVisibleMs:2000,restSamples:Array.from({length:6},(_,k)=>({at:i*60+k,processes:rest(i*10)}))}));
  const read=()=>m.sessionFootprint({footprints,resetCycles},[]).resets;
  assert.equal(read().growthMiB,100);
  assert.equal(read().within,true);
  resetCycles[8].resetToVisibleMs=2000.001;
  assert.equal(read().within,false);
  resetCycles[8].resetToVisibleMs=1900;
  resetCycles[10].restSamples=Array(6).fill({at:0,processes:rest(101)});
  assert.equal(read().within,false);
  delete resetCycles[9].restSamples[0].processes['gpu/1'];
  assert.equal(read().ready,false);
});

test('more than one warm-up counts only as declared, and growth in it is not growth after it', () => {
  const rest = i => ({'gpu/1':200,'sidecar/2':800,'main/3':100,'renderer/4':100+i});
  const cycles=Array.from({length:13},(_,i)=>({warmUp:i<3,afterReset:{baselineDigest:'same'},baselineDrawn:true,resetToVisibleMs:900,
    restSamples:Array.from({length:6},(_,k)=>({at:i*60+k,processes:rest(i<3?i*200:400+i)}))}));
  const read=declared=>m.sessionFootprint({footprints:[{at:0,sumMiB:1200,processes:rest(0)}],resetCycles:cycles,...declared},[]).resets;
  assert.deepEqual([read({resetWarmUps:3}).ready,read({resetWarmUps:3}).growthMiB,read({resetWarmUps:3}).within],[true,12,true]);
  assert.equal(read({}).ready,false);
  assert.equal(read({resetWarmUps:2}).ready,false);
  cycles.pop();
  assert.equal(read({resetWarmUps:3}).ready,false);
});

test('a process that ends within a case is fitted only if it lived long enough, one that stays has to be', () => {
  const at=i=>i*10000, row=(i,more)=>({at:at(i),processes:{'renderer/1':10,'gpu/2':10,'main/3':10,'sidecar/4':10,...more}});
  const footprints=Array.from({length:30},(_,i)=>row(i,i<8?{'utility/5':10+i*90}:{}));
  const seen={'utility/5':{firstAt:0,lastAt:at(7),goneAt:at(8),peakBytes:1}};
  const read=()=>m.sessionFootprint({footprints,warmUpMs:60000,startEpochMs:0,startedAt:0,processesSeen:seen},[[0,290000]]);
  assert.deepEqual([read().ready,read().within,read().notJudged],[true,true,[['utility/5']]]);
  for(let i=25;i<30;i++) footprints[i].processes['utility/6']=5;
  seen['utility/6']={firstAt:at(25),lastAt:at(29),goneAt:null,peakBytes:1};
  assert.equal(read().complete,true);
  assert.equal(read().ready,false);
  for(let i=8;i<27;i++) footprints[i].processes['utility/5']=10+i*90;
  for(let i=25;i<30;i++) delete footprints[i].processes['utility/6'];
  delete seen['utility/6']; Object.assign(seen['utility/5'],{lastAt:at(26),goneAt:at(27)});
  assert.deepEqual([read().ready,read().within],[true,false]);
});

test('complete sliding p95 windows include interior peaks and never join adjacent cases', () => {
  const events = Array.from({length: 80}, (_,i)=>[i*250, Math.abs(i-40)<=1 ? 120 : 5]);
  const worst=m.worstP95(events,[[0,20000]]);
  assert.equal(worst.p95,120);
  assert.equal(worst.n,40);
  assert.equal(m.worstP95(events,[[0,10000],[10000,20000]]).p95,5);
  assert.equal(m.worstP95(events,[[0,9000],[12000,17000]]),null);
});

test('case spans group disjoint inputs without stitching decisions, reset gaps or rounding', () => {
  const s={startedAt:0,end:{at:40200},caseSpans:[{start:10,end:15010},{start:20200,end:40199.9}],
    active:[[10,4010],[5010,15010],[20200,40199.9]],decision:[[4010,5010]],excluded:[[4010,5010],[15010,20200]],
    trace:{fences:1}};
  s.stepRuns=[{id:'c',start:10,end:200,ok:true},{id:'d',start:205,end:3700,ok:true,removed:50},
    {id:'g',start:22000,end:30000,ok:true,removed:10}];
  s.exchanges=[{at:3600,instrument:'cusa'}];
  const r=m.activeWindows(s,{fences:[4500]});
  assert.deepEqual(r.perCase.map(c=>c.programme),[
    {opening:false,loadedCuts:true,exchanges:true,revisit:false},
    {opening:false,loadedCuts:false,exchanges:false,revisit:true},
  ]);
  assert.deepEqual(r.endurance.durationS,[14,(40199.9-20200)/1000]);
  assert.equal(r.perCase[0].completedFps.max,0);
  assert.equal(r.perCase[0].runningFps.max,.1);
  assert.equal(r.endurance.fourCases,'NOT MEASURED');
});

test('four separate case starts exclude warm-up in each PID fit and never turn a short pass into endurance', () => {
  const offset=100000, spans=Array.from({length:4},(_,i)=>[i*260000,i*260000+240000]);
  const footprints=spans.flatMap(([a],i)=>Array.from({length:25},(_,k)=>{
    const processes={'main/1':80,'renderer/2':k<6?800:100+(i+1)*(k-6),'sidecar/3':900,'gpu/4':700};
    return {at:a+offset+k*10000,processes,sumMiB:Object.values(processes).reduce((a,b)=>a+b)};
  }));
  const s={startedAt:0,startEpochMs:offset,end:{at:spans.at(-1)[1]},excluded:[],warmUpMs:60000,footprints,caseSpans:spans};
  const r=m.activeWindows(s,{fences:[]});
  assert.deepEqual(r.endurance.durationS,[240,240,240,240]);
  assert.deepEqual(r.footprint.cases.map(c=>c['renderer/2'].slopeMiBPerMin),[6,12,18,24]);
  assert.equal(r.footprint.within,false);
  s.caseSpans=spans.map(([a])=>[a,a+60000]);
  const short=m.activeWindows(s,{fences:[]});
  assert.deepEqual(short.footprint.cases.map(c=>c.samples),[1,1,1,1]);
  assert.equal(short.gates.retainedGrowth,'NOT MEASURED');
  assert.equal(short.endurance.fourCases,'NOT MEASURED');
});

test('one rejected send fails the input gate even beside a delivered sibling and a safety cancellation', () => {
  const cmd = {slot:'left',inputAt:123,kind:'withdraw',eventTimed:true};
  const s = {startedAt:0,end:{at:11000},excluded:[]};
  const commands = [
    {...cmd,seq:1,classificationEvidence:{classification:'applied'}},
    {...cmd,seq:null,classificationEvidence:{classification:'refused',reason:'Error: channel closed'}},
    {...cmd,seq:null,classificationEvidence:{classification:'cancelled',reason:'RENDERER_SAFETY_QUEUE'}},
    {...cmd,seq:2,classificationEvidence:{classification:'refused',reason:'CONTACT_FORCE_LIMIT'}},
    {...cmd,seq:null},
    {...cmd,seq:null,transport:'safety-blocked'},
    {...cmd,seq:null,transport:'queue-cancelled'},
    {...cmd,seq:null,transport:'queued'},
    {...cmd,seq:null,transport:'send-failed'},
    {...cmd,seq:null,transport:'unacknowledged'},
    {...cmd,seq:null,transport:'mailbox-refused'},
  ];
  const report = m.activeWindows(s,{fences:[],latency:{episodes:[{episodeId:'e',commands}]}});
  assert.equal(report.gates.inputs,'FAIL');
  assert.equal(report.lostCommands,5);
  assert.equal(report.unexplainedCommands,1);
  assert.deepEqual(report.lostCommandRows.slice(2).map(c => c.transport),['send-failed','unacknowledged','mailbox-refused']);
  assert.deepEqual(report.lostCommandRows.slice(0,2).map(c => [c.episodeId,c.ordinal,c.reason]),
    [['e',2,'Error: channel closed'],['e',5,'no mailbox sequence']]);
  assert.deepEqual(classifyInputs([key('keydown','Enter',0),key('keyup','Enter',1)]).map(c=>c.kind),['activation','release']);
});

test('the page preserves both input clocks, refusals and missing event times', () => {
  const {summarizeEpisode} = require('./live-session-page.cjs');
  const drawnTool = [{seq: 1, frameSerial: 4}], firstVisible = [{seq: 1, frameSerial: 6}];
  const commandEvidence = [
    {seq: 1, eventTimed: true, transport: 'delivered', responseEvidence: {classification: 'applied'}},
    {seq: 2, eventTimed: false, transport: 'mailbox-refused', responseEvidence: {classification: 'refused'}},
  ];
  const run = {log: {sent: [], rates: [], poses: []}, meter: {
    summary: () => ({commandEvidence, drawnTool, firstVisible}), latencyTrace: () => ({}), native: true,
  }};
  assert.equal(summarizeEpisode(run, false).latency, undefined);
  const read = JSON.parse(JSON.stringify(summarizeEpisode(run, true))).latency;
  assert.deepEqual(read.drawnTool, drawnTool);
  assert.deepEqual(read.firstVisible, firstVisible);
  assert.deepEqual(read.commands, commandEvidence);
});
