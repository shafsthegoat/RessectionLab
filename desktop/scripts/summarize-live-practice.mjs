// node desktop/scripts/summarize-live-practice.mjs [--text] RUN_DIR [RUN_DIR ...]
// Reads each verify-live-practice.cjs receipt (RUN_DIR/live.json) and prints the three separate measurements:
// rendering while stepping, physics throughput with the bridge split, and input-to-visible latency per action kind.
// Percentiles use the nearest rank (the p95 of fewer than 20 samples is the maximum).
// A --scenario receipt (verify-live-practice.cjs --scenario) is summarized per session and per 10 s window with a
// met/unmet line for each gate (electron/live-scenario.cjs); --text prints those lines instead of JSON.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';

const scenarioLib = createRequire(import.meta.url)('../electron/live-scenario.cjs');

const rank = (values, p) => {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b);
  return v.length ? v[Math.min(v.length - 1, Math.ceil(p * v.length) - 1)] : null;
};
const stat = values => ({n: values.filter(Number.isFinite).length, median: rank(values, .5), p95: rank(values, .95)});
const ms = ns => ns / 1e6;
const vectorDifference = (after, before) => after.map((value, index) => value - before[index]);
const dot = (a, b) => a.reduce((sum, value, index) => sum + value * b[index], 0);

// Both endpoints are derived from the same admitted poses and sampled revisions. A tool may first reverse
// from a pose reached after the input event, then pass the earlier pose a few quanta later.
function pairTrustedInputEffects(run, stroke) {
  const initial = stroke.initial.tools[stroke.slot];
  const [x, y, z, w] = initial.quaternion;
  const shaft = [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)];
  const quanta = run.loops.filter(loop => stroke.loopIds.includes(loop.requestId))
    .flatMap(loop => loop.quanta.map(q => ({...q, loopId: loop.requestId})));
  const quantumByKey = new Map(quanta.map(q => [`${q.loopId}:${q.quantum}`, q]));
  const shown = stroke.shown.filter(row => Number.isFinite(row.fenceAt)).sort((a, b) => a.fenceAt - b.fenceAt);
  return stroke.inputs.flatMap((event, index, inputs) => {
    if (!event.operation) return [];
    const began = event.eventAt, ended = inputs[index + 1]?.eventAt ?? Infinity;
    const candidates = stroke.revisions.filter(r => r.at >= began && r.at < ended && r.intent &&
      !!r.intent.apply === (event.operation === 'apply'));
    const bySeq = new Map(candidates.map(r => [`${r.loopId}:${r.seq}`, r]));
    const sampledAt = q => q.startEpochMs - run.clock.offset;
    const isMatching = q => q && bySeq.has(`${q.loopId}:${q.inputSeq}`) && q.operation === event.operation && sampledAt(q) >= began;
    const firstSample = quanta.find(isMatching);
    const preInput = shown.findLast(row => row.fenceAt < began && row.tool)?.tool ?? initial;
    const previousTarget = stroke.revisions.findLast(r => r.at < began)?.intent?.target?.position ?? preInput.position;
    const requested = q => {
      if (event.name === 'advance') return shaft;
      if (event.name === 'reverse' || event.name.startsWith('grip-withdraw-')) return shaft.map(value => -value);
      return vectorDifference(bySeq.get(`${q.loopId}:${q.inputSeq}`).intent.target.position, previousTarget);
    };
    const reflectsInput = (row, before) => {
      const quantum = quantumByKey.get(`${row.loopId}:${row.quantum}`);
      return row.fenceAt >= began && row.tool && isMatching(quantum) && quantum.status !== 'rejected' &&
        (event.operation !== 'move' || dot(vectorDifference(row.tool.position, before.position), requested(quantum)) > 1e-5);
    };
    const direction = shown.find((row, i) => reflectsInput(row, shown[i - 1]?.tool ?? initial));
    const crossing = shown.find(row => reflectsInput(row, preInput));
    return [{name: event.name, operation: event.operation,
      dispatchMs: candidates[0] ? candidates[0].at - began : null,
      firstSampleMs: firstSample ? sampledAt(firstSample) - began : null,
      firstDirectionalFenceMs: direction ? direction.fenceAt - began : null, firstDirectionalStateId: direction?.stateId ?? null,
      firstDirectionalInputSeq: direction?.inputSeq ?? null,
      preInputPoseCrossingFenceMs: event.operation === 'move' && crossing ? crossing.fenceAt - began : null,
      preInputPoseCrossingStateId: event.operation === 'move' ? crossing?.stateId ?? null : null}];
  });
}

function summarizeManipulation(run) {
  const measurements = run.manipulation.filter(row => row.inputs);
  return {
    checks: run.manipulationChecks ?? null,
    captureDuringMeasurement: measurements.some(row => row.captureDuringMeasurement),
    strokes: measurements.map(row => {
      const matched = row.inputs.filter(input => Number.isFinite(input.inputToVisibleMs));
      const input = stat(matched.map(input => input.inputToVisibleMs));
      const unmeasuredEffects = row.inputs.filter(input => input.operation && input.fenceAt === null).map(input => input.name);
      const paired = pairTrustedInputEffects(run, row);
      const directional = stat(paired.map(input => input.firstDirectionalFenceMs));
      return {kind: row.kind, captureDuringMeasurement: row.captureDuringMeasurement,
        trustedInputs: row.inputs.length, scheduledInputs: row.commanded.length,
        missingTrusted: row.missingTrusted,
        takeFocusedPad: row.focus.focused, finalStateShown: row.finalStateShown,
        inputToVisibleMs: input,
        firstDirectionalInputToVisibleMs: directional,
        preInputPoseCrossingMs: stat(paired.map(input => input.preInputPoseCrossingFenceMs)),
        inputToDispatchMs: stat(paired.map(input => input.dispatchMs)),
        inputToFirstSampleMs: stat(paired.map(input => input.firstSampleMs)),
        unmeasuredEffects,
        byInput: matched.map(input => ({name: input.name, inputToVisibleMs: input.inputToVisibleMs, stateId: input.stateId, inputSeq: input.inputSeq})),
        pairedInputs: paired,
        rendering: {fps: row.rendering.fps, submittedFrames: row.rendering.frames,
          actHeldFps: row.rendering.actHeldFps, actHeldFrames: row.rendering.actHeldFrames, actHeldSeconds: row.rendering.actHeldSeconds,
          gpuMs: stat(row.rendering.gpuMs), frameIntervalMs: stat(row.rendering.frameIntervalsMs)},
        physics: row.physics, motion: row.motion, delivery: row.delivery, effect: row.effect,
        ...(row.grip ? {grip: row.grip} : {}),
        ...(row.withdrawal ? {withdrawal: row.withdrawal} : {}),
        ...(row.endpointRecoveries?.length ? {endpointRecoveries: row.endpointRecoveries} : {}),
        terminal: row.terminal, endedBeforeRelease: row.endedBeforeRelease,
        timingMs: row.timing && Object.fromEntries(Object.entries(row.timing).map(([stage, durations]) => [stage, stat(durations)])),
        gates: {matchedInputP95Under100Ms: input.n > 0 && !unmeasuredEffects.length && row.inputs.length === row.commanded.length && input.p95 < 100,
          firstDirectionalInputP95Under100Ms: directional.n > 0 && directional.n === paired.length &&
            row.inputs.length === row.commanded.length && directional.p95 < 100,
          renderedAtLeast30Fps: row.rendering.fps >= 30,
          atLeast30WorldTicksPerWallSecond: row.physics.worldTicksPerWallSecond >= 30,
          atLeastRealtimeSimulation: Number.isFinite(row.physics.simulatedPerWallSecond) && row.physics.simulatedPerWallSecond >= 1,
          allSentStatesFenced: row.delivery.sent > 0 && row.delivery.sent === row.delivery.fenced},
      };
    }),
  };
}

function summarizeScenario(dir, run) {
  const sc = run.scenario, m = sc.metrics, gates = scenarioLib.evaluateGates(m);
  const integrated = sc.final?.integrated;
  return {dir, kind: 'scenario', viewport: run.viewport, stepping: run.stepping, source: run.source, sourceSha256: run.sourceSha256,
    scene: run.scene, passed: run.passed ?? false, error: run.error ?? sc.error ?? null, rendererAssets: run.rendererAssets,
    configuration: {requested: sc.configuration, activeAtEnd: integrated?.status ?? null, refusal: integrated?.refusal ?? sc.setup?.after?.refusal ?? null,
      labels: sc.final?.labels ?? null},
    session: {liveManipulationSeconds: sc.durationS, wallSeconds: sc.window?.wallSeconds ?? null, completed: sc.completed === true,
      gestures: sc.gestures.length, commits: sc.commits.length,
      segments: sc.segments.map(s => ({name: s.name, ...(s.skipped ? {skipped: s.skipped} : {}), ...(s.result ? {result: s.result} : {}),
        ...(s.approach ? {approach: s.approach} : {}), ...(s.held !== undefined ? {held: s.held} : {})}))},
    required: sc.required ?? scenarioLib.requiredSegments({segments: sc.segments ?? [], gestures: sc.gestures ?? []}),
    metrics: {session: m.session, windows: m.windows, inputToVisible: {byKind: m.inputToVisible.byKind, unmatched: m.inputToVisible.unmatched},
      staleGeometry: m.staleGeometry, memory: m.memory, solver: m.solver, refusals: m.refusals, clock: m.clock ?? null,
      loopChaining: m.loopChaining ?? null, memoryBreakdown: m.memoryBreakdown ?? null},
    gates, gateLines: scenarioLib.gateText(gates)};
}

function scenarioText(row) {
  const s = row.metrics.session, lines = [`${row.dir} · ${row.viewport?.join('x')} · ${row.configuration.requested} configuration · ${row.session.completed ? 'completed' : 'NOT completed'}`];
  lines.push(`  configuration at end: ${row.configuration.activeAtEnd ? row.configuration.activeAtEnd.items.map(i => `${i.item}=${i.state}`).join(', ') : 'UNKNOWN'}` +
    (row.configuration.refusal ? ` · refused ${row.configuration.refusal.item}: ${row.configuration.refusal.reason}` : ''));
  lines.push(`  session: ${s.seconds} s wall, loops ${s.loopSeconds} s, ${s.worldTicks} world ticks, ${s.worldTicksPerLoopSecond} ticks/loop s, sim/loop ${s.simulatedPerLoopSecond}, fps ${s.fps}`);
  lines.push(`  input-to-visible ms: ${Object.entries(row.metrics.inputToVisible.byKind).map(([k, v]) => `${k} ${v.measured}/${v.inputs} median ${v.ms.median} p95 ${v.ms.p95} strict ${v.strictP95Ms}`).join('; ')}`);
  lines.push(`  unmatched inputs: ${row.metrics.inputToVisible.unmatched.length}${row.metrics.inputToVisible.unmatched.length ? ' · ' + Object.entries(row.metrics.inputToVisible.unmatched.reduce((a, u) => ({...a, [u.reason]: (a[u.reason] ?? 0) + 1}), {})).map(([r, n]) => `${n}× ${r}`).join('; ') : ''}`);
  lines.push(`  stale geometry ms: median ${row.metrics.staleGeometry.ms.median} p95 ${row.metrics.staleGeometry.ms.p95} max ${row.metrics.staleGeometry.ms.max}`);
  lines.push(`  solver: ${row.metrics.solver.sampledStates} sampled states, iterations median ${row.metrics.solver.iterations.median} max ${row.metrics.solver.iterations.max}`);
  lines.push(`  memory MiB/min: ${Object.entries(row.metrics.memory).map(([k, v]) => `${k} ${v?.slopeMiBPerMinute} (${v?.startMiB}->${v?.endMiB})`).join('; ')}`);
  lines.push(`  refusals: ${row.metrics.refusals.map(r => `${r.count}× ${r.reason}`).join('; ') || 'none'}`);
  const c = row.metrics.clock;
  if (c) {
    lines.push(`  clock: ${c.simulatedSeconds} simulated s in ${c.wallSeconds} wall s (${c.simulatedPerWall}); live loops ${c.liveLoopSimulatedSeconds} s, committed actions ${c.committedActionSimulatedSeconds} s`);
    lines.push(`  wall fraction in which the clock can advance: ${c.wallFractionClockCanAdvance} (loop running ${c.wallFractionWithLoopRunning}, committed action ${c.wallFractionWithCommittedAction})`);
    if (c.idleProbe) lines.push(`  idle probe (${c.idleProbe.wallSeconds?.toFixed?.(1)} s, nothing held): clock advanced ${c.idleProbe.advancedS} s, state changed ${c.idleProbe.stateChanged}, liquid ${c.idleProbe.fluidHeldMm3?.join(' -> ')} mm³, open wounds ${c.idleProbe.openWounds?.join(' -> ')}, engine requests ${c.idleProbe.engineRequests}`);
  }
  if (row.metrics.loopChaining) lines.push(`  loop gaps inside gestures ms: n ${row.metrics.loopChaining.gapsMs.n} median ${row.metrics.loopChaining.gapsMs.median} p95 ${row.metrics.loopChaining.gapsMs.p95} max ${row.metrics.loopChaining.gapsMs.max}`);
  const mb = row.metrics.memoryBreakdown;
  if (mb?.footprintAgainst) lines.push(`  sidecar footprint against: ${Object.entries(mb.footprintAgainst).map(([k, v]) => `${k} ${v ? `${v.MiBPerUnit} MiB/unit r ${v.r}` : 'n/a'}`).join('; ')}`);
  if (mb) lines.push(`  sidecar RSS against: ${Object.entries(mb.against).map(([k, v]) => `${k} ${v ? `${v.MiBPerUnit} MiB/unit r ${v.r}` : 'n/a'}`).join('; ')}`);
  lines.push(...row.metrics.windows.map((w, i) => {
    const m = mb?.windows?.[i];
    return `  window @${Math.round(w.start)}${w.capture ? ' (capture)' : ''}: ${w.worldTicksPerLoopSecond ?? '-'} ticks/loop s, fps ${w.fps}, inputs ${w.inputs} (${w.unmatched} unmatched), p95 ${w.inputToVisibleMs.p95} strict ${w.strictP95Ms}, stale p95 ${w.staleGeometryMs.p95}` +
      (m ? `; sidecar RSS ${m.sidecarMiB} MiB (${m.sidecarDeltaMiB >= 0 ? '+' : ''}${m.sidecarDeltaMiB}), footprint ${m.sidecarFootprintMiB ?? 'n/a'} MiB (${m.sidecarFootprintDeltaMiB ?? 'n/a'}), +${m.quantaDelta} quanta, +${m.positionDelta} positions, +${m.historyLengthDelta} history, +${m.shownStatesDelta} shown states, +${m.commitsDelta} commits` : '');
  }));
  lines.push(...row.required.map(r => `  ${r.exercised ? 'EXERCISED    ' : 'NOT EXERCISED'} ${r.id}: ${r.evidence ?? r.reason}`));
  lines.push(...row.gateLines.map(l => '  ' + l));
  return lines.join('\n');
}

function summarize(dir) {
  const run = JSON.parse(fs.readFileSync(path.join(dir, 'live.json'), 'utf8'));
  if(run.episode){
    if (run.episode.recording?.untimed || run.episode.captureEnvironment?.timed === false) {
      return {dir, kind:'episode', untimed:true, checks:run.manipulationChecks, errors:run.errors,
        frames:run.episode.recording?.frames, captureFailures:run.episode.recording?.failures};
    }
    const {episode:e}=run,end=e.ends?.at(-1)?.summary,m=e.measured?.meter,trace=e.measured?.harness;
    const timing = values => ({...stat(values),max:rank(values,1)});
    const active = (e.memory??[]).filter(row=>row.fields?.buffers>0);
    const mean = (rows, read) => {
      const values = rows.map(read).filter(Number.isFinite);
      return values.length?values.reduce((total,value)=>total+value,0)/values.length:null;
    };
    const growth = read => {
      const first=mean(active.slice(0,2),read),last=mean(active.slice(-2),read);
      return {first,last,growth:first===null||last===null?null:last-first};
    };
    const stages = new Map();
    const fieldStages = e.measured?.fieldStages??[];
    const firstInstallMs = [];
    let unpairedFlushes = 0;
    for(const row of fieldStages){
      const key = [row.family,row.stage].filter(value=>value!==undefined).join(' / ');
      const samples = stages.get(key)??[];
      samples.push(row.ms);
      stages.set(key,samples);
      if(row.stage!=='field-flush')continue;
      const install = fieldStages.find(candidate=>candidate.stage==='viewer-install'&&
        candidate.episodeId===row.episodeId&&candidate.revision===row.revision&&candidate.at>=row.at);
      if(!install)unpairedFlushes++;
      // A synchronous install would already be included in the flush interval.
      else firstInstallMs.push(row.ms+Math.max(0,install.at+install.ms-Math.max(install.at,row.at+row.ms)));
    }
    return {kind:'episode',dir,viewport:run.viewport,passed:!!run.passed,checks:run.manipulationChecks??null,
      error:run.error??e.error??end?.failure?.message??null,recording:e.recording?{seconds:e.recording.seconds,frames:e.recording.frames,
        intervalMs:e.recording.intervalMs,missed:e.recording.missed,failures:e.recording.failures}:null,
      simulation:end?{ticks:end.ticks,ticksPerSecond:end.ticksPerSecond,simulatedOverWall:end.simulatedOverWall,
        wallSeconds:end.wallSeconds,backlogEnd:end.behindTicksEnd,tickMs:end.tickMs,publishMs:end.publishMs,wallFields:end.wall??null}:null,
      displayFps:m?.displayFps??null,responseMs:m?.responseMs??null,responseConditionalOnMatches:true,
      cutToVisibleMs:m?.cutToVisibleMs??null,cutDisplay:m?.cutDisplay??null,
      matched:m?.measured??null,inputs:m?.inputs??null,gestureCoverage:e.coverage??null,
      latencyBudget:m?.latencyBudget??null,latencyClock:e.latencyClock??run.clock??null,load:{start:e.loadStart??null,end:e.loadEnd??null},
      unmatched:m?.unmatched??[],staleGeometry:m?.staleGeometry??null,
      inputAccounting:e.inputAccounting?{counts:e.inputAccounting.counts,commandCounts:e.inputAccounting.commandCounts,
        unexplained:e.inputAccounting.unexplained,
        unexplainedCommands:e.inputAccounting.commands?.filter(command=>command.classification==='unexplained')??[]}:null,
      fromStart:trace?Object.fromEntries(Object.entries(trace.stale).map(([name,row])=>[name,{seconds:(row.last-row.from)/1000,frames:row.frames}])):null,
      fieldApplyMs:e.measured?.fieldApplyMs?timing(e.measured.fieldApplyMs):null,
      fieldStages:Object.fromEntries([...stages].map(([key,values])=>[key,timing(values)])),
      fieldFlushAndFirstViewerInstallMs:{...timing(firstInstallMs),unpairedFlushes},
      longTasks:trace?.longTasks?timing(trace.longTasks.map(t=>t.ms)):null,memoryGrowth:e.memoryGrowth??null,
      activeMemory:active.length>=4?{samples:active.length,rendererMiB:growth(row=>row.renderer),
        v8HeapMiB:growth(row=>row.v8?.usedSize/2**20),v8BackingMiB:growth(row=>row.v8?.backingStorageSize/2**20),
        retainedFieldPeakMiB:Math.max(...active.map(row=>Object.values(row.fields.bytes).reduce((sum,value)=>sum+value,0)))/2**20,
        firstGpuResources:active[0].resources?.gpu??null,lastGpuResources:active.at(-1).resources?.gpu??null}:null,
      wall:trace?.wall??null,
      source:run.source,sourceSha256:run.sourceSha256,endpoint:end?.stateId??null};
  }
  if (run.scenario?.metrics) return summarizeScenario(dir, run);
  if (run.continuous) return {dir, viewport: run.viewport, stepping: run.stepping, source: run.source, sourceSha256: run.sourceSha256,
    scene: run.scene, resume: run.resume, passed: run.passed ?? false, error: run.error ?? null,
    manipulation: summarizeManipulation(run)};
  // A run whose only failure is a live loop's final state not reaching the display (run.finalStateDropped) is still measured.
  if (!run.passed && !(run.finalStateDropped && !run.error)) throw Error(`${dir}: run did not pass (${run.error?.split('\n')[0]})`);
  const python = new Map((run.stages ?? []).filter(row => row.process === 'python').map(row => [row.requestId, row]));
  const electron = new Map((run.stages ?? []).filter(row => row.process === 'electron').map(row => [row.requestId, row]));
  const stageFor = ipc => python.get(ipc.requestId) ?? null;
  // Renderer side (verify-live-practice viewDeltaEvents, renderer clock): main handler end -> renderer receipt,
  // and receipt -> merged view handed to the viewer (delta merge and response checks).
  const offset = run.clock?.offset ?? 0, rendererEvents = new Map((run.viewDeltaEvents ?? []).map(e => [e.stateId, e]));
  const renderer = ipc => { const e = rendererEvents.get(ipc.stateId);
    return e ? {mainToRendererMs: e.receivedAt - (ipc.received - offset), parseMergeMs: e.handedAt - e.receivedAt, delta: e.delta} : null; };
  const ipcSteps = run.ipc.filter(row => row.command === 'step');
  const split = new Map(ipcSteps.map(ipc => {
    const t = stageFor(ipc);
    if (!t) return [ipc.requestId, null];
    const d = t.durationsNs, python = (d.queue ?? 0) + (d.dispatch ?? 0) + (d.serialize ?? 0) + (d.writeFlush ?? 0);
    return [ipc.requestId, {engineMs: ms(d.simulationStep ?? 0), viewEncodeMs: ms((d.dispatch ?? 0) - (d.simulationStep ?? 0) + (d.serialize ?? 0) + (d.writeFlush ?? 0)),
      transportMs: (ipc.received - ipc.started) - ms(python), bridgeMs: ipc.received - ipc.started, responseBytes: t.responseBytes,
      substeps: t.calls?.engineSubstep ?? 0, worldTicks: t.calls?.worldTick ?? 0, serializeMs: ms(d.serialize ?? 0), viewMs: ms(d.view ?? 0),
      snapshotMs: ms(d.snapshot ?? 0), stateIdentityMs: ms(d.stateIdentity ?? 0),
      electronParseExposeForwardMs: ms(['responseParse', 'exposeAssets', 'forwardEvent'].reduce((sum, k) => sum + (electron.get(ipc.requestId)?.durationsNs?.[k] ?? 0), 0)),
      viewDelta: ipc.viewDelta ?? null, mainToRendererMs: renderer(ipc)?.mainToRendererMs ?? null,
      parseMergeMs: renderer(ipc)?.parseMergeMs ?? null}];
  }));
  // Held sequences: wall time from the first tick's request to the last tick's response (main-process clock).
  const heldIpc = [], physics = {wallMs: 0, simulatedS: 0, substeps: 0, worldTicks: 0, engineMs: 0, ticks: 0};
  for (const hold of run.holds) {
    const rows = hold.rows.filter(r => r.status !== 'rejected');
    const ipcRows = rows.map(r => run.ipc.find(i => i.requestId === r.requestId)).filter(Boolean);
    if (!ipcRows.length) continue;
    const first = run.ipc.indexOf(ipcRows[0]);
    const before = run.ipc.slice(0, first).findLast(i => Number.isFinite(i.elapsedSeconds));
    physics.wallMs += ipcRows.at(-1).received - ipcRows[0].started;
    physics.simulatedS += ipcRows.at(-1).elapsedSeconds - (before?.elapsedSeconds ?? ipcRows[0].elapsedSeconds);
    for (const i of ipcRows) {
      const s = split.get(i.requestId);
      heldIpc.push(i);
      physics.ticks++;
      if (s) { physics.substeps += s.substeps; physics.worldTicks += s.worldTicks; physics.engineMs += s.engineMs; }
    }
  }
  const heldSplit = heldIpc.map(i => split.get(i.requestId)).filter(Boolean);
  // Renderer admission: response to GPU fence less main -> renderer IPC and the delta merge (installing the accepted
  // state, rebuilding changed layers, submitting and drawing the frame).
  const heldRows = new Map(run.holds.filter(h => !h.orbit).flatMap(h => h.rows).map(r => [r.requestId, r]));
  const admission = heldIpc.map(i => { const s = split.get(i.requestId), r = heldRows.get(i.requestId);
    return s && r && Number.isFinite(r.responseToVisibleMs) ? r.responseToVisibleMs - (s.mainToRendererMs ?? NaN) - (s.parseMergeMs ?? NaN) : NaN; });
  const rendering = run.holds.filter(h => h.rendering).map(h => h.rendering);
  const latency = {};
  const add = (kind, value) => { if (Number.isFinite(value)) (latency[kind] ??= []).push(value); };
  for (const a of run.actions) if (a.status !== 'rejected') add('click:' + a.kind, a.inputToVisibleMs);
  let dropped = 0, heldAccepted = 0;
  // The rendering hold changes the camera every frame; it measures rendering, not latency.
  for (const h of run.holds.filter(hold => !hold.orbit)) {
    dropped += h.skippedAcceptedStates; heldAccepted += h.rows.filter(r => r.status !== 'rejected').length;
    for (const r of h.rows) if (r.status !== 'rejected')
      add((r.fromTrustedInput ? 'press:' : 'tick:') + h.kind.replace('-rendering', ''), r.inputToVisibleMs);
  }
  // Timed holds (--hold-ms, both paths; --loop for the live simulation loop): the same scripted press and release.
  // Simulation, display and input are measured separately (docs/rehearsal-performance.md, "Live simulation loop").
  const timed = run.holds.filter(h => h.pressedAt !== undefined);
  let comparison = null;
  if (timed.length) {
    const held = timed.filter(h => !h.orbit), sim = {wallS: 0, simulatedS: 0, worldTicks: 0, quanta: 0};
    const lag = [], sample = [], press = [], stop = [], recvToVisible = [], build = [];
    let shownCount = 0, skipped = 0, displayWallMs = 0, dropped = 0;
    for (const h of held) {
      if (h.loop) {
        sim.wallS += h.wallSeconds; sim.simulatedS += h.simulatedSeconds; sim.worldTicks += h.worldTicks; sim.quanta += h.quanta.length;
        lag.push(...h.quanta.map(q => q.lagS * 1000));
        const fenced = h.shown.filter(r => r.fenceAt !== null);
        shownCount += fenced.length; skipped += h.shown.reduce((n, r) => n + r.skippedBefore, 0); dropped += h.droppedShownStates;
        sample.push(...fenced.map(r => r.sampleToVisibleMs)); recvToVisible.push(...fenced.map(r => r.receivedToVisibleMs));
        build.push(...h.shown.map(r => r.buildMs));
        if (fenced.length) displayWallMs += fenced.at(-1).fenceAt - h.pressedAt;
      } else {
        const rows = h.rows.filter(r => r.status !== 'rejected');
        if (!rows.length) continue;
        const ipcRows = rows.map(r => run.ipc.find(i => i.requestId === r.requestId)).filter(Boolean);
        const first = run.ipc.indexOf(ipcRows[0]), before = run.ipc.slice(0, first).findLast(i => Number.isFinite(i.elapsedSeconds));
        sim.wallS += (ipcRows.at(-1).received - ipcRows[0].started) / 1000;
        sim.simulatedS += ipcRows.at(-1).elapsedSeconds - (before?.elapsedSeconds ?? ipcRows[0].elapsedSeconds);
        sim.worldTicks += ipcRows.reduce((n, i) => n + (split.get(i.requestId)?.worldTicks ?? 0), 0); sim.quanta += rows.length;
        const fenced = rows.filter(r => r.fenceAt !== null && r.fenceAt !== undefined);
        shownCount += fenced.length; dropped += rows.length - fenced.length;
        sample.push(...fenced.map(r => r.sampleToVisibleMs));
        if (fenced.length) displayWallMs += fenced.at(-1).fenceAt - h.pressedAt;
      }
      press.push(h.pressToVisibleMs); stop.push(h.stopLatencyMs);
    }
    comparison = {path: run.loop ? 'loop' : 'request/response', holds: held.length,
      simulation: {quantaPerWallS: sim.quanta / sim.wallS, worldTicksPerWallS: sim.worldTicks / sim.wallS, simulatedSPerWallS: sim.simulatedS / sim.wallS,
        simulatedS: sim.simulatedS, wallS: sim.wallS, lagMs: run.loop ? {...stat(lag), max: Math.max(...lag)} : null},
      display: {statesAdmittedPerS: shownCount / (displayWallMs / 1000), statesAdmitted: shownCount, statesSkipped: skipped, notAdmitted: dropped,
        receivedToVisibleMs: run.loop ? stat(recvToVisible) : null, buildMs: run.loop ? stat(build) : null},
      input: {pressToVisibleMs: stat(press), stopLatencyMs: stat(stop), sampleToVisibleMs: stat(sample),
        byHold: held.map(h => ({kind: h.kind, pressToVisibleMs: h.pressToVisibleMs, stopLatencyMs: h.stopLatencyMs}))}};
  }
  const trusted = Object.entries(latency).filter(([k]) => !k.startsWith('tick:')).flatMap(([, v]) => v);
  const ticks = Object.entries(latency).filter(([k]) => k.startsWith('tick:')).flatMap(([, v]) => v);
  return {dir, stepping: run.stepping, removalField: !!run.removalField, loop: !!run.loop, holdMs: run.holdMs ?? null, comparison,
    viewport: run.viewport, resume: run.resume, labels: run.labels,
    rendering: {holds: rendering.length, fps: stat(rendering.map(r => r.renderedFps)), gpuMs: stat(rendering.flatMap(r => r.gpuMs)),
      cpuSubmitMs: stat(rendering.flatMap(r => r.cpuSubmitMs)), frameIntervalMs: stat(rendering.flatMap(r => r.intervalsMs)),
      acceptedStatesDrawn: rendering.map(r => r.acceptedStatesDrawn)},
    physics: {heldTicks: physics.ticks, substepsPerWallS: physics.substeps / (physics.wallMs / 1000),
      worldTicksPerWallS: physics.worldTicks / (physics.wallMs / 1000), simulatedSPerWallS: physics.simulatedS / (physics.wallMs / 1000),
      engineOnly: {substepsPerEngineS: physics.substeps / (physics.engineMs / 1000), worldTicksPerEngineS: physics.worldTicks / (physics.engineMs / 1000),
        simulatedSPerEngineS: physics.simulatedS / (physics.engineMs / 1000)},
      heldEngineMs: stat(heldSplit.map(s => s.engineMs)), heldViewEncodeMs: stat(heldSplit.map(s => s.viewEncodeMs)),
      heldTransportMs: stat(heldSplit.map(s => s.transportMs)), heldBridgeMs: stat(heldSplit.map(s => s.bridgeMs)),
      heldResponseBytes: stat(heldSplit.map(s => s.responseBytes)), heldSerializeMs: stat(heldSplit.map(s => s.serializeMs)),
      heldViewMs: stat(heldSplit.map(s => s.viewMs)), heldElectronParseExposeForwardMs: stat(heldSplit.map(s => s.electronParseExposeForwardMs)),
      heldDeltaReplies: heldSplit.filter(s => s.viewDelta).length, heldMainToRendererMs: stat(heldSplit.map(s => s.mainToRendererMs)),
      heldParseMergeMs: stat(heldSplit.map(s => s.parseMergeMs)), heldAdmissionMs: stat(admission),
      heldResponseToVisibleMs: stat([...heldRows.values()].map(r => r.responseToVisibleMs)),
      heldRemovalFieldRows: stat(heldIpc.map(i => i.removalFieldRows ?? NaN)),
      // Beyond the engine's own step: view + encode, transport, main -> renderer IPC, renderer merge.
      heldBeyondEngineMs: stat(heldSplit.map(s => s.viewEncodeMs + s.transportMs + (s.mainToRendererMs ?? NaN) + (s.parseMergeMs ?? NaN))),
      clickEngineMs: Object.fromEntries(run.actions.map(a => [a.kind + ':' + a.label, split.get(a.requestId)?.engineMs ?? null]))},
    inputToVisible: {byKind: Object.fromEntries(Object.entries(latency).map(([k, v]) => [k, stat(v)])),
      trustedInputs: stat(trusted), heldTicks: stat(ticks), droppedAcceptedStates: dropped, heldAcceptedStates: heldAccepted,
      responseToVisibleMs: stat([...run.actions.map(a => a.responseToVisibleMs), ...run.holds.flatMap(h => h.rows.map(r => r.responseToVisibleMs))]),
      rejected: [...run.actions, ...run.holds.flatMap(h => h.rows)].filter(r => r.status === 'rejected').map(r => `${r.kind}: ${r.reason}`)}};
}

const args = process.argv.slice(2), text = args.includes('--text');
const rows = args.filter(arg => arg !== '--text').map(summarize);
if (text) console.log(rows.map(row => row.kind === 'scenario' ? scenarioText(row) : JSON.stringify(row)).join('\n'));
else console.log(JSON.stringify(rows, (key, value) => typeof value === 'number' && Number.isFinite(value) ? +value.toFixed(2) : value, 1));
