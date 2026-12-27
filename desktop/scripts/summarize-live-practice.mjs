// node desktop/scripts/summarize-live-practice.mjs [--text] RUN_DIR [RUN_DIR ...]
// Reads each verify-live-practice.cjs receipt (RUN_DIR/live.json) and prints the three separate measurements:
// rendering while stepping, physics throughput with the bridge split, and input-to-visible latency per action kind.
// Percentiles use the nearest rank (the p95 of fewer than 20 samples is the maximum).
// A --sandbox --session receipt (verify-live-practice.cjs --sandbox --session) is summarized as the owner's gate block, per 10 s window,
// per phase, per third of the session, the persistence rows and the programme; --text prints those tables.
// A --scenario receipt (verify-live-practice.cjs --scenario) is summarized per session and per 10 s window with a
// met/unmet line for each gate (electron/live-scenario.cjs); --text prints those lines instead of JSON.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';

const scenarioLib = createRequire(import.meta.url)('../electron/live-scenario.cjs');
const {measureInputAdmission} = createRequire(import.meta.url)('../electron/live-render-metrics.cjs');

const rank = (values, p) => {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b);
  return v.length ? v[Math.min(v.length - 1, Math.ceil(p * v.length) - 1)] : null;
};
const stat = values => ({n: values.filter(Number.isFinite).length, median: rank(values, .5), p95: rank(values, .95), max: rank(values, 1)});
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


// Join the actual winning command and fence, never a later frame or another
// episode with the same revision. Worker and install spans may overlap.
function deliveryStages(trace, meter = 'matches') {
  if (!trace?.latency?.episodes?.some(e => e[meter])) return;
  const {latency, inputs} = trace;
  const key = name => meter === 'matches' ? name : (meter === 'engineResponse' ? 'response' : meter) +
    name[0].toUpperCase() + name.slice(1);
  const rows = [], wallLag = [];
  let additional = 0, compared = 0;
  for (const e of latency.episodes) {
    const publications = [...(e.native ?? []), e.tail].flatMap(batch => batch?.frames ?? []);
    // A coalesced tick has no POSE packet. Its original committed timestamp still
    // exists in the native trace. Attribute only missing spans, never a new match.
    const tickEnd = new Map();
    for (const batch of [...(e.native ?? []), e.tail]) for (const tick of batch?.ticks ?? [])
      tickEnd.set(tick.revision, batch.epochMs + tick.endWall * 1000);
    const units = publications.filter(f => f.unitBytes);
    const creditAt = new Map([...(e.native ?? []), e.tail].flatMap(b => b?.credits ?? []).map(([r, at]) => [r, at]));
    const precedingCredit = new Map(units.map((u, i) => [u.revision, creditAt.get(units[i - 1]?.revision)]));
    const frames = new Map(publications.filter(f => !f.control).map(f => [f.revision, f]));
    // A busy reader may not have received the next edit yet. Compare with
    // the publisher at the drawn POSE as well as the ordinary stale flag.
    for (const f of e.completed ?? []) {
      const wanted = frames.get(f.poseRevision)?.wallRevision;
      if (wanted == null || f.wallRevision == null) continue;
      compared++;
      if (wanted > f.wallRevision) {
        wallLag.push(wanted - f.wallRevision);
        if (!f.geometryStale) additional++;
      }
    }
    const installs = latency.stages.filter(s => s.stage === 'viewer-install' && s.episodeId === e.episodeId);
    const directPoses = latency.stages.filter(s => s.stage === 'native-pose-ready' && s.family === 'direct' && s.episodeId === e.episodeId);
    const installed = new Map(latency.stages.filter(s => s.stage === 'unit-install' && s.episodeId === e.episodeId)
      .map(s => [s.revision, s.at + s.ms]));
    for (const input of inputs.filter(i => i.episode === e.episodeId && i[key('classification')] === 'applied')) {
      // Several commands can share an input. Each meter chooses its own winner.
      const match = e[meter]?.find(m => m.slot === input.slot && m.inputAt === input.inputAt &&
        m.ms === input[key('ms')] && (meter !== 'matches' || m.seq === input.seq));
      if (!match) continue;
      const {hops: h, stamps: s, fieldRevision, poseRevision} = match.timing;
      const field = match.effect === 'removal' || match.effect === 'liquid';
      // readyToFrame starts at decoder apply for a FIELD. The install credit
      // follows both worker preparation and admission. A credit issued in
      // render() itself has no intervening wait for that same frame.
      const credited = installed.get(field ? fieldRevision : poseRevision);
      const installedToFrame = credited <= s.submittedAt && s.frameStartedAt != null
        ? Math.max(0, s.frameStartedAt - credited) : null;
      const publication = frames.get(field ? fieldRevision : poseRevision);
      const install = field && installs.find(i => i.revision === fieldRevision && i.at >= s.field?.rendererAt && i.at <= s.submittedAt);
      // Draw credit can follow submission. Measure readiness independently
      // of it. A view installed inside this frame has no intervening wait.
      const preparedToFrame = install && s.frameStartedAt != null && install.at + install.ms <= s.submittedAt
        ? Math.max(0, s.frameStartedAt - install.at - install.ms) : null;
      const band = field && latency.bands.find(b => b.kind === 'band' && b.outcome === 'applied' &&
        b.stateId?.startsWith(`episode:${e.episodeId}:${fieldRevision}:`) && b.doneAt <= s.submittedAt);
      const command = e.commands.find(c => c.seq === match.seq);
      const family = match.effect === 'removal' ? 'materialBoundaryV1' : 'fluid';
      const first = field && publications.find(f => f.fields?.[family]?.revision >= match.revision);
      const laterField = first && s.field?.publishedEpochMs != null ? s.field.publishedEpochMs - first.fieldPublishedEpochMs : null;
      const effectEnd = units.length ? tickEnd.get(match.revision) : null;
      const coverage = field ? first : units.find(u => u.revision >= match.revision);
      const waitForUnit = coverage && effectEnd != null ? coverage.fieldPublishedEpochMs - effectEnd : null;
      const credit = precedingCredit.get(coverage?.revision);
      const blocked = credit != null && effectEnd != null && credit <= coverage.fieldPublishedEpochMs
        ? Math.max(0, credit - effectEnd) : null;
      const laterUnit = coverage && !field && s.drawnPose?.publishedEpochMs != null
        ? s.drawnPose.publishedEpochMs - coverage.fieldPublishedEpochMs : null;
      const hidden = !field && e.completed?.filter(f => f.poseRevision >= match.revision && f.at >= command?.sentAt &&
        f.serial < match.frameSerial && f.slots?.[input.slot]?.hidden === 'tip off screen').length;
      // Hold can itself remove material. Keep its approach in the same
      // class as A4 even when an earlier motion wins on A8.
      const kind = match.kind === 'hold' ? 'hold'
        : match.effect === 'removal' || meter === 'engineResponse' && e.firstVisible?.some(m => m.seq === match.seq && m.effect === 'removal') ? 'cut'
        : match.effect === 'liquid' && command?.first?.acceptedHand?.instrument === 'irrigation'
        ? 'irrigate' : match.kind === 'steer' ? 'move' : match.kind;
      rows.push({kind, episode: e.episodeId, seq: match.seq, via: match.via, effect: match.effect, offScreenFrames: hidden || 0, ms: {
        intent: h.inputToIntent, dispatch: h.intentToSend, ipc: h.sendToMailbox, mailbox: h.mailboxToTick, tick: h.tick,
        effect: h.consumedToEffect ?? (effectEnd != null && s.input?.tickEndEpochMs != null ? effectEnd - s.input.tickEndEpochMs : null),
        publication: field ? (laterField == null || h.effectToFieldPublish == null ? waitForUnit : h.effectToFieldPublish - laterField)
          : h.effectToPosePublish ?? waitForUnit,
        priorCredit: blocked, afterCredit: blocked != null ? waitForUnit - blocked : null, laterField,
        laterPose: field ? null : h.effectToDrawnPosePublish ?? laterUnit, encode: field ? publication?.fieldMs : publication?.poseMs,
        pipe: h.publishToMain, relay: h.mainToRenderer, decode: field ? h.fieldToApply : h.poseToAdmission,
        worker: band?.workerMs, firstSurface: band?.firstSurfaceMs,
        firstPose: directPoses.find(i => i.revision === (field ? fieldRevision : poseRevision) && i.at <= s.submittedAt)?.ms,
        install: install?.ms, readyToFrame: h.readyToFrameStart, installedToFrame, preparedToFrame,
        submit: h.frameCpu, fence: h.submitToFence,
        effectToFence: effectEnd != null && latency.clock?.valid && s.fenceAt != null
          ? s.fenceAt + latency.clock.offset - effectEnd : null, total: match.ms,
      }});
    }
  }
  const groups = Object.groupBy(rows, row => row.kind);
  const classes = Object.fromEntries(Object.entries({...groups, all: rows}).map(([kind, group]) =>
    [kind, Object.fromEntries(Object.keys(rows[0]?.ms ?? {}).map(key => [key, stat(group.map(r => r.ms[key]))]))]));
  return {classes, rows, wallAtPose: {compared, older: wallLag.length, withoutStaleFlag: additional, lagTicks: stat(wallLag)}};
}

// Evaluate every fully active half-open 10 s window. A count changes only
// immediately after an event crosses either endpoint. Advance both pointers
// on a tie, so a regular 40 Hz stream always has exactly 400 completions.
function rollingRates(times, spans) {
  if (!times?.length) return null;
  const sorted = times.slice().sort((a, b) => a - b);
  let left = 0, right = 0, min = Infinity, max = 0;
  for (const [start, end] of spans) {
    if (end - start < 10000) continue;
    while (sorted[left] < start) left++;
    while (sorted[right] < start + 10000) right++;
    for (;;) {
      min = Math.min(min, right - left);
      max = Math.max(max, right - left);
      const next = Math.min(sorted[left] ?? Infinity, (sorted[right] ?? Infinity) - 10000);
      if (next >= end - 10000) break;
      while (sorted[left] === next) left++;
      while (sorted[right] - 10000 === next) right++;
    }
  }
  return Number.isFinite(min) ? {min: min / 10, max: max / 10} : null;
}

function activeWindows(session, trace) {
  if (!trace || !Number.isFinite(session.startedAt) || !Number.isFinite(session.end?.at)) return null;
  const spans = [];
  let start = session.startedAt;
  for (const [a, b] of [...(session.excluded ?? [])].sort(([a], [b]) => a - b)) {
    if (a > start) spans.push([start, Math.min(a, session.end.at)]);
    start = Math.max(start, b);
  }
  spans.push([start, session.end.at]);
  const {clock, episodes} = trace.latency ?? {};
  const times = [], durations = [], coverage = [];
  for (const e of episodes ?? []) {
    const ticks = new Map();
    for (const batch of [...(e.native ?? []), e.tail]) for (const t of batch?.ticks ?? []) {
      ticks.set(t.revision, {at: batch.epochMs - clock?.offset + 1000 * t.endWall, ms: t.tickMs});
    }
    const expected = session.ends?.find(row => row.episodeId === e.episodeId)?.summary?.ticks;
    coverage.push({episodeId: e.episodeId, ticks: ticks.size, expected: expected ?? null});
    for (const {at, ms} of ticks.values()) {
      if (!clock?.valid || !spans.some(([a, b]) => a <= at && at < b)) continue;
      times.push(at);
      durations.push(ms);
    }
  }
  return {ticksPerSecond: rollingRates(times, spans), completedFps: rollingRates(trace.fences, spans),
    tickMs: stat(durations), coverage};
}

function summarizeSession(dir, run) {
  const s = run.sandboxSession;
  measureInputAdmission(s);
  const gates = s.gates ?? scenarioLib.evaluateSessionGates({completed: false, error: 'no gate block in the receipt', programme: {steps: {}}});
  const env = [s.environmentStart, s.environmentEnd];
  const quiet = !s.indicative;
  const units = (s.ends ?? []).flatMap(({summary: e}) => e?.unitWindow ? [{
    window: e.unitWindow, units: e.poses, hz: e.unitRateHz,
    ticksPerUnit: e.poses ? e.ticks / e.poses : null, occupancy: e.unitOccupancy,
  }] : []);
  const file = path.join(dir, 'session-trace.json');
  const trace = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
  return {dir, units, activeWindows: activeWindows(s, trace), mixedCoverage: s.mixedCoverage, inputAdmission: s.inputAdmission ?? null,
    delivery: deliveryStages(trace), firstDelivery: deliveryStages(trace, 'firstVisible'),
    cardDelivery: deliveryStages(trace, 'fieldOrCard'), responseDelivery: deliveryStages(trace, 'engineResponse'),
    responseAccounting: s.responseAccounting, firstVisibleAccounting: s.firstVisibleAccounting ?? null, kind: 'sandboxSession', viewport: run.viewport, seed: s.seed, requestedS: s.requestedS, wallS: s.end?.wallS ?? null, completed: s.completed === true,
    passed: !!run.passed && !(s.inputAdmission && gates.some(g => g.id === 'input-latency' && g.status === 'FAIL')),
    error: run.error ?? s.error ?? null, record: !!s.record, recording: s.recording ?? null,
    machine: {quiet, label: quiet ? 'quiet' : 'indicative (machine not quiet)', start: env[0] ?? null, end: env[1] ?? null},
    timings: {launchToRunningS: s.timings?.launchToRunningS ?? run.launchToRunningS ?? null, resets: (s.resets ?? []).map(r => ({name: r.name, clickToRunningMs: r.runningMs, clickToVisibleMs: r.visibleMs ?? null, clickToSettledMs: r.settledMs}))},
    bringOutcomes: s.bringOutcomes ?? [], programme: s.programme ?? null, holdKind: s.holdKind ?? null, holds: s.holds ?? [], steps: s.steps ?? {}, cycles: s.cycles?.length ?? 0,
    sites: s.sites ?? [], exchanges: (s.exchanges ?? []).map(e => ({slot: e.slot, instrument: e.instrument, ms: e.ms})),
    total: s.total ?? null, windows: s.windows ?? [], phases: s.phaseMetrics ?? {}, thirds: s.thirds ?? [], backlog: s.backlog ?? null,
    resolutionMeasured: Array.isArray(trace?.reduced), resetVerdict: s.resetVerdict ?? null, resetGrowthMiB: s.resetGrowthMiB ?? null,
    memory: s.memory ?? null, workingSet: s.workingSet ?? null, footprintPeakMiB: s.footprints?.length ? Math.max(...s.footprints.map(row => row.sumMiB)) : null, accounting: s.accounting ?? null, persistence: s.persistence ?? [], persistenceViews: s.persistenceViews ?? [],
    gates, gateLines: scenarioLib.sessionGateText(gates), gatesWithoutProbe: s.gatesWithoutProbe ?? null, probeWindows: s.probeWindows ?? null,
    gateTable: scenarioLib.sessionGateTable(gates, s.windows ?? [], {size: (run.viewport ?? []).join(' × '), withoutProbe: s.gatesWithoutProbe ?? null}),
    pace: {wallS: s.end?.wallS ?? null, cycles: (s.cycles ?? []).map(c => ({index: c.index, seconds: c.endedAt ? Math.round((c.endedAt - c.startedAt) / 100) / 10 : null})),
      deepStrokes: s.deepStrokes ?? [], wheelGestures: s.wheelGestures ?? 0, pauseKeys: s.pauseKeys ?? 0, graspExtracts: s.graspExtracts ?? [], stop: s.stop ?? null,
      controlTraces: s.controlTraceFiles ?? [], brings: (s.brings ?? []).map(b => ({slot: b.slot, ok: b.ok, ms: b.ms}))}};
}

function sessionText(row) {
  const f = (v, d = 1) => v === null || v === undefined || !Number.isFinite(v) ? '-' : String(Math.round(v * 10 ** d) / 10 ** d);
  const lines = [`${row.dir} · ${row.viewport?.join('x')} · seed ${row.seed} · ${row.requestedS} s requested, ${f(row.wallS)} s run · ${row.completed ? 'completed' : 'NOT completed'}`
    + ` · ${row.record ? 'RECORDED run: timings are not qualifying' : 'unrecorded'} · machine ${row.machine.label}`];
  if (row.error) lines.push('  ERROR: ' + String(row.error).split('\n')[0]);
  const admission = row.inputAdmission;
  lines.push('  INPUT ADMISSION ' + (admission ?
    `${admission.acceptedBehind} accepted while behind, ${admission.refusedBehind} SIMULATION_BEHIND refusals${admission.complete ? '' : ' (partial counts)'}` :
    'NOT MEASURED'));
  lines.push(`  load average start ${row.machine.start?.loadAverage?.map(v => f(v, 2)).join('/') ?? '-'}, swap ${row.machine.start?.swap?.usedMiB ?? '-'} MiB; end ${row.machine.end?.loadAverage?.map(v => f(v, 2)).join('/') ?? '-'}, swap ${row.machine.end?.swap?.usedMiB ?? '-'} MiB`);
  lines.push(`  launch to a running field ${f(row.timings.launchToRunningS)} s; resets to a running field: ${row.timings.resets.map(r => `${r.name} ${f(r.clickToRunningMs / 1000)} s (visible ${r.clickToVisibleMs === null ? 'NOT MEASURED' : f(r.clickToVisibleMs / 1000) + ' s'}, settled ${f(r.clickToSettledMs / 1000)} s)`).join(', ') || 'none'}`);
  if (row.recording) lines.push(`  recording ${row.recording.file}: ${row.recording.frames} frames over ${f(row.recording.seconds)} s, ${row.recording.missed} missed, ${row.recording.failures} failures`);
  lines.push('  GATE TABLE (paste into the status page)', ...row.gateTable.split('\n').map(l => '    ' + l));
  lines.push(`  persistence views fall in ${row.probeWindows ?? '-'} of the 10 s windows; the last column shows each gate without those windows`);
  lines.push('  GATES');
  lines.push(...row.gateLines.map(l => '    ' + l));
  lines.push(`  PACE: cycles ${row.pace.cycles.map(c => `#${c.index} ${c.seconds ?? 'unfinished'} s`).join(', ') || '-'} (budget 150 s each); wheel gestures ${row.pace.wheelGestures}, K pauses ${row.pace.pauseKeys}; session end ${row.pace.stop ? (row.pace.stop.clean ? 'stopped cleanly' : 'NOT clean: ' + (row.pace.stop.error ?? 'failed')) : '-'}; control traces ${row.pace.controlTraces.map(t => `${t.file} (${t.ticks} ticks, ${t.status})`).join(', ') || 'none'}`);
  for (const d of row.pace.deepStrokes) lines.push(`    ${d.label}: touching ${d.reach?.state ?? 'not reached'} in ${f(d.reach?.ms, 0)} ms, +${d.deepenMm} mm, removal ${d.subSamples} sub-samples / ${d.cells} cells`);
  for (const g of row.pace.graspExtracts) lines.push(`    grasp/extract, cycle ${g.cycle}: ${g.held ? `held, extract sent ${g.extractSent}` : `not applicable: ${g.reason}`}`);
  lines.push(`  programme: ${row.cycles} cycles; steps ${Object.entries(row.steps).map(([id, v]) => `${id} ${v.okCount}/${v.count}`).join(' ')}; hold: ${row.holdKind ?? 'none formed'}`);
  if (row.bringOutcomes.length) {
    const refused = row.bringOutcomes.filter(b => b.status === 'refused');
    const held = row.bringOutcomes.filter(b => b.status === 'short and held');
    const reached = row.bringOutcomes.filter(b => b.status === 'reached').length;
    const recovered = rows => rows.filter(b => b.recovery?.status.startsWith('recovered')).length;
    lines.push(`    Bring: ${reached}/${row.bringOutcomes.length} reached, ${held.length} short and held (${recovered(held)} recovered), ${refused.length} refused (${recovered(refused)} recovered)`);
    for (const b of row.bringOutcomes) {
      const where = b.pointer ? `pixel ${b.pointer.join(',')}` : 'unpointed';
      const target = b.target ? `, RAS [${b.target.map(v => f(v, 2)).join(', ')}]` : '';
      const short = b.shortMm === null ? '' : `, met tissue or stopped ${f(b.shortMm)} mm short`;
      const recovery = b.recovery ? `, ${b.recovery.status}` : '';
      lines.push(`      ${b.step} cycle ${b.cycle} ${b.tool ?? ''} ${b.action} (${where}${target}): ${b.status}${short}${recovery}${b.card ? ` · ${b.card}` : ''}`);
      for (const [label, result] of [['pointing', b.recovery?.pointed], ['steering', b.recovery?.steering]]) {
        if (result) lines.push(`        ${label}: ${f(result.lateralMm, 2)} mm lateral, ${f(result.axialMm, 2)} mm axial from A${result.card ? ` · ${result.card}` : ''}`);
      }
      if (b.recovery?.error) lines.push(`        ${b.recovery.error}`);
    }
  }
  for (const h of row.holds) lines.push(`    hold attempt, cycle ${h.cycle}: ${h.retainedFromEarlier ? 'retained from earlier' : (h.tried ?? []).map(t => `${t.tool} contact=${t.reach?.contact} held=${t.held} "${t.holding ?? t.effect ?? ''}"`).join('; ')}`);
  for (const [id, v] of Object.entries(row.steps)) if (v.reasons?.length) lines.push(`    step ${id}: ${v.reasons.join('; ')}`);
  const metric = m => m ? `${f(m.seconds)} s · ${f(m.ticksPerSecond)} ticks/s · ${f(m.simulatedOverWall, 3)}x · owed ${f(m.owedTicks?.mean, 2)}/${f(m.owedTicks?.max, 2)} · tick ms p50 ${f(m.tickMs?.p50, 2)} p95 ${f(m.tickMs?.p95, 2)} max ${f(m.tickMs?.max, 2)} · ${f(m.fps)} fps${m.reducedFrames ? ` (${m.reducedFrames} of ${m.fenced} frames at a moving view's reduced resolution, ${f(m.fullResolutionFps)} fps at full)` : ''} · inputs ${m.inputs?.n} (${m.inputs?.matched} matched) p50 ${f(m.inputs?.responseMs?.p50)} p95 ${f(m.inputs?.responseMs?.p95)} max ${f(m.inputs?.responseMs?.max)} ms [${Object.entries(m.inputs?.counts ?? {}).filter(([, n]) => n).map(([k, n]) => `${k} ${n}`).join(', ')}] · stale ${m.staleFrames} · long tasks ${m.longTasks?.n} (max ${f(m.longTasks?.maxMs)} ms)` : '-';
  // Receipts from before the driver passed the rows on carry a zero nobody measured: only the trace's own rows count.
  if (!row.resolutionMeasured) lines.push('  RESOLUTION NOT MEASURED (the run did not record which frames a moving view drew at reduced resolution)');
  else lines.push(`  RESOLUTION ${row.total.reducedFrames} of ${row.total.fenced} completed frames at a moving view's reduced resolution (${
    Object.entries(row.phases).filter(([, m]) => m.reducedFrames).map(([name, m]) => `${name} ${m.reducedFrames}`).join(', ') || 'no step'}); full-resolution ${f(row.total.fullResolutionFps)} fps, worst 10 s window ${
    f(Math.min(...row.windows.filter(w => !w.partial).map(w => w.fullResolutionFps)))}`);
  lines.push('  THIRDS', ...row.thirds.map(t => `    ${t.name}: ${metric(t)}`));
  lines.push('  PHASES', ...Object.entries(row.phases).map(([name, m]) => `    ${name} (${m.intervals}): ${metric(m)}`));
  lines.push('  WINDOWS (10 s)', ...row.windows.map(w => `    @${f(w.start / 1000, 0)}${w.partial ? ' (partial)' : ''} ${w.phase ?? '-'}: ${metric(w)}`));
  if (row.activeWindows) lines.push('  ACTIVE ROLLING WINDOWS (10 s) ' + JSON.stringify(row.activeWindows));
  if (row.backlog) lines.push(`  backlog: ${JSON.stringify(row.backlog)}`);
  const growth = memory => memory ? JSON.stringify(Object.fromEntries(Object.entries(memory).map(([k, v]) => [k, v && typeof v === 'object' ? {slope: v.slopeMiBPerMin, from: v.startMiB, to: v.endMiB} : v]))) : '-';
  // Receipts before the footprint trend carry the working set as `memory`.
  lines.push(`  memory${row.workingSet ? ' (footprint, low points)' : ' (working set)'}: ${growth(row.memory)}`);
  if (row.workingSet) lines.push(`  working set: ${growth(row.workingSet)}`);
  if (row.footprintPeakMiB) lines.push(`  highest physical footprint, app and engine together: ${f(row.footprintPeakMiB, 0)} MiB`);
  if (row.resetGrowthMiB) lines.push(`  reset memory ${row.resetVerdict}, growth over ten warmed Resets, MiB: ${JSON.stringify(row.resetGrowthMiB.all)}`);
  lines.push(`  accounting: ${JSON.stringify(row.accounting?.counts)} lost ${row.accounting?.lost}, unexplained ${row.accounting?.unexplained} (commands ${row.accounting?.unexplainedCommands ?? 'not counted'}); by kind ${JSON.stringify(row.accounting?.kinds)}`);
  for (const u of row.accounting?.unexplainedRows ?? []) lines.push(`    unexplained: ${u.slot} ${u.kind} @${f(u.inputAt, 0)}: ${u.evidence}`);
  if (row.firstVisibleAccounting) {
    lines.push(`  accounting by first visible response: ${JSON.stringify(row.firstVisibleAccounting.counts)} lost ${row.firstVisibleAccounting.lost}, unexplained ${row.firstVisibleAccounting.unexplained}`);
    for (const u of row.firstVisibleAccounting.unexplainedRows ?? []) lines.push(`    unexplained: ${u.slot} ${u.kind} @${f(u.inputAt, 0)}: ${u.evidence}`);
  }
  if (row.responseAccounting) {
    const a = row.responseAccounting;
    lines.push('  accounting by first engine response: ' + JSON.stringify(a.counts) + ', lost ' + a.lost + ', unexplained ' + a.unexplained);
    for (const u of a.unexplainedRows ?? []) lines.push(`    unexplained: ${u.slot} ${u.kind} @${f(u.inputAt, 0)}: ${u.evidence}`);
  }
  for (const u of row.units) lines.push(`  UNIT window ${u.window} · ${u.units} sends · ${f(u.hz, 2)}/s · ${f(u.ticksPerUnit, 3)} ticks/unit · occupied before send decision (0 through full) ${u.occupancy.join('/')}`);
  if (row.total?.drawnPose) lines.push('  DRAWN TICKS ' + JSON.stringify(Object.fromEntries(Object.entries(row.total.drawnPose).map(([k, {long, ...v}]) => [k, v]))));
  if (row.total?.poseHold) lines.push('  PRESENTATION HOLD ' + JSON.stringify(row.total.poseHold));
  if (row.delivery) {
    lines.push('  WALL AT DRAWN POSE ' + JSON.stringify(row.delivery.wallAtPose));
    lines.push('  MATCHED INPUTS (median/p95 ms, overlapping spans)');
    for (const [kind, stages] of Object.entries(row.delivery.classes))
      lines.push(`    ${kind} (${stages.total?.n ?? 0}) ` + Object.entries(stages).filter(([, v]) => v.n)
        .map(([key, v]) => `${key} ${f(v.median)}/${f(v.p95)}`).join(' '));
  }
  if (row.firstDelivery) {
    lines.push('  FIRST VISIBLE RESPONSE BY CLASS (median/p95/max ms, overlapping spans)');
    for (const [kind, stages] of Object.entries(row.firstDelivery.classes))
      lines.push(`    ${kind} (${stages.total?.n ?? 0}) ` + Object.entries(stages).filter(([, v]) => v.n)
        .map(([key, v]) => `${key} ${f(v.median)}/${f(v.p95)}/${f(v.max)}`).join(' '));
  }
  if (row.responseDelivery) {
    const cut = row.firstDelivery?.classes.cut?.total;
    if (cut?.n) lines.push(`  INPUT TO REMOVAL (A4 cut, n ${cut.n}, median/p95 ms) ${f(cut.median)}/${f(cut.p95)}`);
  }
  if (row.cardDelivery) {
    const methods = [row.delivery, row.firstDelivery, row.cardDelivery];
    if (row.responseDelivery) methods.push(row.responseDelivery);
    lines.push('  FIRST VISIBLE RESPONSE (n, median/p95 ms) | tip in view | field | field or card' +
      (row.responseDelivery ? ' | first engine response (A8)' : ''));
    for (const kind of new Set(methods.flatMap(method => Object.keys(method.classes)))) {
      const results = methods.map(method => method.classes[kind]?.total);
      lines.push('    ' + kind + ' | ' + results.map(v => v?.n ? v.n + ', ' + f(v.median) + '/' + f(v.p95) : '—').join(' | '));
    }
  }
  lines.push('  PERSISTENCE VIEWS', ...row.persistenceViews.map(v => `    ${v.label}: ${v.error ?? `${v.removedCells} cells, ${v.removedSubSamples} sub-samples, holds ${JSON.stringify(v.holds)}, liquid ${f(v.fluidMm3, 3)} mm³, state ${v.stateId}, ${f(v.ms, 0)} ms`}`));
  return lines.join('\n');
}

function summarize(dir) {
  const run = JSON.parse(fs.readFileSync(path.join(dir, 'live.json'), 'utf8'));
  if (run.sandboxSession) return summarizeSession(dir, run);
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
        wallSeconds:end.wallSeconds,backlogEnd:end.behindTicksEnd,inputAdmission:end.inputAdmission??null,
        tickMs:end.tickMs,publishMs:end.publishMs,wallFields:end.wall??null}:null,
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
  if (run.sandboxSession) return summarizeSession(dir, run);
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
if (text) console.log(rows.map(row => row.kind === 'scenario' ? scenarioText(row) : row.kind === 'sandboxSession' ? sessionText(row) : JSON.stringify(row)).join('\n'));
else console.log(JSON.stringify(rows, (key, value) => typeof value === 'number' && Number.isFinite(value) ? +value.toFixed(2) : value, 1));
