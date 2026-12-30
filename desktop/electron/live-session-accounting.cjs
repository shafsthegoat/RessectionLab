'use strict';
// Pure accounting of a hidden session: input classes, coverage, bone, fluid and bleeding evidence.

const {shaft} = require('./live-scenario.cjs');
const {sub3, dot3, norm3} = require('./live-session-tools.cjs');

function episodeCoverage({measured,phases,outcomes}) {
  const episodeId=measured?.episodeId;
  const matches=(measured?.meter?.matches??[]).filter(row=>row.episodeId===episodeId&&Number.isSafeInteger(row.seq)&&row.seq>0);
  const performed=phases.filter(p=>/^(left|right)-\d+$/.test(p.name));
  const matchesPhase=(phase,effect)=>matches.some(row=>row.slot===phase.slot&&row.effect===effect&&row.inputAt>=phase.start&&row.inputAt<=phase.end);
  const required=['activate-0','deactivate-0','left-withdraw-0','withdraw-1','return-to-field'];
  for(const {phase} of outcomes)if(/^(park-active|activate|deactivate)-/.test(phase)&&!required.includes(phase))required.push(phase);
  const covered=Object.fromEntries(required.map(phase=>{
    const goal=outcomes.find(o=>o.phase===phase&&o.episodeId===episodeId&&o.outcomeClass==='accepted');
    return [phase,!!goal&&matches.some(row=>row.seq===goal.setSeq&&row.slot===goal.slot)];
  }));
  for(const phase of performed)covered[phase.name]=matchesPhase(phase,'move');
  for(const slot of ['left','right'])if(!performed.some(p=>p.slot===slot))covered[`${slot} steering`]=false;
  covered.carving=performed.some(phase=>phase.act&&matchesPhase(phase,'removal'));
  const missing=Object.keys(covered).filter(key=>!covered[key]);
  return {passed:!!episodeId&&(measured?.meter?.measured??0)>0&&matches.length>0&&!missing.length,passedCount:Object.keys(covered).length-missing.length,
    requiredCount:Object.keys(covered).length,covered,missing};
}

function cutRevisitCoverage({measured, phases, milestones, recording, outcomes}) {
  const removalTimes = name => {
    const phase = phases.find(phase => phase.name === name);
    return phase ? (measured?.meter.matches ?? []).filter(row => row.episodeId === measured?.episodeId &&
      row.slot === 'right' && row.effect === 'removal' && row.inputAt >= phase.start && row.inputAt <= phase.end)
      .map(row => row.inputAt) : [];
  };
  const first = removalTimes('right-0'), revisit = removalTimes('right-2');
  return first.length >= 2 && Math.max(...first) - Math.min(...first) >= 10000 && revisit.length > 0 &&
    milestones?.find(mark => mark.name === 'idle-end')?.idleSimSeconds >= 10 && recording?.failures === 0 &&
    outcomes?.some(o=>o.phase==='withdraw-after-revisit'&&o.episodeId===measured?.episodeId&&
      o.slot==='right'&&o.outcomeClass==='accepted'&&o.handCard?.matched) &&
    ['contact','mid-cut','withdrawn','idle-end','revisit','after-revisit'].every(name =>
      ['operative','oblique'].every(view => recording.milestoneStills.some(still => still.name === name && still.view === view)));
}

// A contact stop can consume an entire forward key press. Reversing for
// the full requested time then carries the working end back into air.
function reversePressMs(requested, start, displayed) {
  if(!start?.inserted||!displayed?.inserted)return requested;
  const advance=shaft(start.quaternion).reduce((d,v,i)=>d+v*(displayed.position[i]-start.position[i]),0);
  return advance<4 ? Math.min(200,requested) : requested;
}

const classes = ['applied', 'superseded', 'cancelled', 'refused', 'no-effect-by-law', 'outside-view', 'unexplained'];

const LOST_REASONS = /MAILBOX_REFUSED|no mailbox sequence/;
const LOST_TRANSPORT = new Set(['mailbox-refused', 'send-failed', 'unacknowledged']);
const OWN_TRANSPORT = new Set(['acknowledged', 'queue-cancelled', 'safety-blocked']);
/** A command the engine never took. The sender's own disposition says so; a record without one goes by the refusal's words. */
const isLost = row => LOST_TRANSPORT.has(row.transport) ||
  !OWN_TRANSPORT.has(row.transport) && row.classification === 'refused' && LOST_REASONS.test(String(row.evidence ?? ''));

/** Classify the same inputs used for latency and keep the evidence for every command sharing their timestamp. */
function classifyEpisodeInputs(evidence) {
  const inputs = new Map();
  const commands = evidence.map(row => {
    const {classification, reason: evidence} = row.classificationEvidence ??
      {classification: 'unexplained', reason: row.reason};
    const classified = {...row, classification, evidence};
    const key = row.slot + ':' + row.inputAt;
    const group = inputs.get(key) ?? [];
    group.push(classified);
    inputs.set(key, group);
    return classified;
  });
  const rows = [...inputs.values()].map(group => {
    const matched = group.filter(row => row.classification === 'applied').sort((a, b) => a.ms - b.ms)[0];
    const selected = matched ?? group.find(row => row.classification === 'unexplained') ?? group[0];
    const {seq, slot, kind, inputAt, classification, evidence} = selected;
    // The press is the unit of the response clocks; the command is the unit of accounting: a press with one command drawn can hold another that nothing explains.
    return {seq, slot, kind, inputAt, classification, evidence, commandSeqs: group.map(row => row.seq),
      unexplainedCommands: group.filter(row => row.classification === 'unexplained').length, lostCommands: group.filter(isLost).length,
      // Which of the press's commands were lost: an unnumbered one has no sequence, so also its place in the episode's command list.
      lost: group.filter(isLost).map(row => ({seq: row.seq, command: commands.indexOf(row), transport: row.transport, evidence: row.evidence}))};
  });
  const counts = list => Object.fromEntries(classes.map(key => [key, list.filter(row => row.classification === key).length]));
  return {counts: counts(rows), commandCounts: counts(commands), inputs: rows, commands,
    unexplained: rows.filter(row => row.classification === 'unexplained')};
}

/** The inputs of harvested episodes as one row each: the classification of the episode's own accounting and, for an applied input, the
 * shortest input-to-fence time of its commands. */
function sessionInputRows(episodes) {
  const rows = [];
  for (const episode of episodes) {
    const evidence = episode.meter?.commandEvidence ?? [];
    const {inputs} = classifyEpisodeInputs(evidence);
    const times = new Map(evidence.map(c => [c.seq, c]));
    const meters = ['firstVisible', 'fieldOrCard', 'response'].filter(key => evidence.some(c => c[key + 'Evidence']))
      .map(key => [key, classifyEpisodeInputs(evidence.map(c => ({...c, ms: c[key + 'Ms'] ?? null,
        classificationEvidence: c[key + 'Evidence'] ?? c.firstVisibleEvidence ?? c.classificationEvidence}))).inputs]);
    const elapsed = (input, key) => {
      if (input.classification !== 'applied') return null;
      const values = input.commandSeqs.map(seq => times.get(seq)?.[key]).filter(Number.isFinite);
      return values.length ? Math.min(...values) : null;
    };
    for (const [i, input] of inputs.entries()) {
      const row = {episode: episode.episodeId, seq: input.seq, slot: input.slot, kind: input.kind, inputAt: input.inputAt,
        classification: input.classification, evidence: input.evidence, ms: elapsed(input, 'ms'),
        commands: input.commandSeqs.length, unexplainedCommands: input.unexplainedCommands, lostCommands: input.lostCommands,
        lost: input.lost};
      for (const [key, readings] of meters) {
        row[key + 'Classification'] = readings[i].classification;
        row[key + 'Evidence'] = readings[i].evidence;
        row[key + 'Ms'] = elapsed(readings[i], key + 'Ms');
        row[key + 'UnexplainedCommands'] = readings[i].unexplainedCommands;
      }
      rows.push(row);
    }
  }
  return rows;
}
/** The input accounting of a session: every class, and the inputs the app dropped (refused by the mailbox) or could not explain. A lost or
 * unexplained command counts even when another command of the same press was applied; each hand's stream is also counted by itself. */
function sessionAccounting(rows) {
  const counts = Object.fromEntries(classes.map(key => [key, rows.filter(row => row.classification === key).length]));
  // A press is lost when any of its commands was, whatever the meter in use says of the press.
  const lost = rows.filter(row => row.lostCommands > 0 || isLost(row));
  const unexplained = rows.filter(row => row.classification === 'unexplained');
  const kinds = Object.entries(rows.reduce((a, row) => ({...a, [row.kind]: (a[row.kind] ?? 0) + 1}), {}));
  const total = (list, key) => list.reduce((sum, row) => sum + (row[key] ?? 0), 0);
  const hands = Object.fromEntries(['left', 'right'].map(slot => {
    const mine = rows.filter(row => row.slot === slot);
    return [slot, {n: mine.length, commands: total(mine, 'commands'), lost: mine.filter(row => lost.includes(row)).length, lostCommands: total(mine, 'lostCommands'),
      unexplained: mine.filter(row => row.classification === 'unexplained').length, unexplainedCommands: total(mine, 'unexplainedCommands')}];
  }));
  return {n: rows.length, counts, lost: lost.length, lostCommands: total(rows, 'lostCommands'), unexplained: unexplained.length,
    unexplainedCommands: total(rows, 'unexplainedCommands'), hands, kinds: Object.fromEntries(kinds),
    lostRows: lost.slice(0, 20), unexplainedRows: unexplained.slice(0, 40)};
}

const isBoneSurface = hit => hit?.material === 'bone' || /^source-surface:skull(?:Outer|Inner)$/.test(hit?.object ?? '');

function boneStop(aligned, effect, observedHand) {
  if (!isBoneSurface(aligned?.hit) || effect?.operation !== 'move' || effect.contactStop !== 'CONTACT_FORCE_LIMIT' ||
      !(effect.revision > aligned.revision)) return null;
  const hand = effect.acceptedHand ?? observedHand;
  if (!hand?.inserted || hand.active || hand.instrument !== 'cranial_drill') return null;
  const travel = sub3(hand.position, aligned.position);
  const travelMm = dot3(travel, aligned.ray);
  const distanceMm = norm3(sub3(travel, aligned.ray.map(x => x * aligned.hit.distance)));
  return travelMm >= .25 && distanceMm <= 4 ? {revision: effect.revision, position: hand.position, travelMm, distanceMm} : null;
}

function wetTarget(view, tip) {
  const dot = (a, b) => a.reduce((total, value, i) => total + value * b[i], 0);
  const {shape, affine} = view?.scene ?? {};
  const {bodies, upRasUnit: up, cellVerticalExtentMm: extent} = view?.fluidBodiesV2 ?? {};
  if (!shape || !affine || !bodies?.length || !up || !(extent > 0)) return null;
  const [, ny, nz] = shape;
  let best = null;
  for (const body of bodies) {
    for (const cell of body.cells) {
      const v = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
      const centre = affine.slice(0, 3).map(row => dot(v, row) + row[3]);
      const depth = body.levelMm - dot(centre, up);
      if (!(depth > -extent / 2) || !(view.fluid?.[cell] > 0)) continue;
      // A target within this wet cell, just below the drawn level. The native tool effect verifies aspiration.
      const offset = Math.max(-.49 * extent, Math.min(.49 * extent, depth - .25));
      const point = centre.map((x, i) => x + offset * up[i]);
      const distanceMm = Math.hypot(...point.map((x, i) => x - tip[i]));
      if (distanceMm <= 12 && (!best || distanceMm < best.distanceMm)) best = {cell, point, distanceMm, levelMm: body.levelMm};
    }
  }
  return best;
}

// A vessel can be beneath the displayed surface. Only use retained samples
// of the native wall. Negative keys are gap extensions without an owner.
function nearbyVesselSamples(view, centre) {
  const wall = view.materialBoundaryV1;
  if (!wall?.nativeCutFront || wall.subSamplesPerAxis !== 4) return [];
  const vessels = new Set(view.scene.regions.filter(r => r.material === 'vessel').map(r => r.id));
  const [, ny, nz] = wall.shape, nearby = [];
  for (const [cell, label, mask] of wall.rows) {
    if (cell < 0 || !vessels.has(label)) continue;
    const ijk = [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
    if (mask !== null) {
      let sub = -1, best = Infinity;
      for (let k = 0; k < 64; k++) if ((mask[k >>> 5] >>> (k & 31)) & 1) {
        const distance = ((k >> 4) - 1.5) ** 2 + (((k >> 2) & 3) - 1.5) ** 2 + ((k & 3) - 1.5) ** 2;
        if (distance < best) { best = distance; sub = k; }
      }
      if (sub < 0) continue;
      for (let i = 0; i < 3; i++) ijk[i] += (((sub >> (4 - 2 * i)) & 3) - 1.5) / 4;
    }
    const position = wall.affine.slice(0, 3).map(([a, b, c, d], i) =>
      a * ijk[0] + b * ijk[1] + c * ijk[2] + d + (view.deformation?.[cell]?.[i] ?? 0));
    const distance = Math.hypot(...position.map((v, i) => v - centre[i]));
    if (distance <= 18) nearby.push({cell, position, distance});
  }
  return nearby.sort((a, b) => a.distance - b.distance || a.cell - b.cell).slice(0, 16);
}

// Keep a single witness per episode for bleeding from any tool. The
// separate scissors check below must still match its own input window.
function observeBleeding(records, view, at) {
  const {episodeId, revision} = view.episodeDisplay ?? {};
  const ledger = view.fluidLedgerV1, wounds = view.woundsV1;
  if (!episodeId || ledger?.width !== 12 || !Number.isFinite(ledger.rows[2])) return;
  const bled = ledger.rows[2];
  const record = records[episodeId] ??= {baseline: bled, start: revision, peak: bled};
  record.peak = Math.max(record.peak, bled);
  if (record.flow || !(revision > record.start && bled > record.baseline) || wounds?.width !== 12) return;
  for (let i = 0; i < wounds.keys.length; i++) {
    const offset = i * 12, rate = wounds.rows[offset + 3];
    if (rate > 0 && wounds.rows[offset + 8] === 0) {
      record.flow = {at, revision, id: wounds.keys[i], rateMm3PerS: rate, bledMm3: bled - record.baseline};
      break;
    }
  }
}

function mixedSessionCoverage(attempt, episodes, fluidTrials = [], bleedTrials = []) {
  const effects = (episodeId, range) => {
    if (range?.end == null) return [];
    return (episodes.find(e => e.episodeId === episodeId)?.meter?.commandEvidence ?? [])
      .filter(c => c.slot === 'right' && c.inputAt >= range.start && c.inputAt <= range.end)
      .flatMap(c => (c.effects ?? []).map(effect => ({...effect, seq: c.seq})));
  };
  const result = (status, evidence) => ({status, ...evidence});
  const episode = episodes.find(e => e.episodeId === attempt?.episodeId);
  const stops = effects(attempt?.episodeId, attempt?.impact)
    .filter(e => e.operation === 'move' && e.contactStop === 'CONTACT_FORCE_LIMIT');
  const impact = attempt?.impact?.forceLimit;
  const matchedStop = impact && stops.find(e => {
    if (e.seq !== impact.seq || e.revision !== impact.revision) return false;
    return boneStop(attempt.aligned, e, impact.hand);
  });
  const hardImpact = result(matchedStop ? 'PASS' : episode && attempt?.impact?.end != null ? 'FAIL' : 'NOT MEASURED',
    {boneContact: impact?.boneContact ?? null, stopRows: stops.length, lastStop: stops.at(-1) ?? null, matchedStop: matchedStop ?? null});
  const powered = effects(attempt?.episodeId, attempt?.drill).filter(e => e.operation === 'apply' &&
    (!e.instrument || e.instrument === 'cranial_drill'));
  const rotary = powered.filter(e => e.removalLaw === 'rotaryCutter' && (e.removedSubSamples > 0 || e.removedCells > 0));
  const counts = rotary.reduce((a, e) => ({subSamples: a.subSamples + (e.removedSubSamples ?? 0), cells: a.cells + (e.removedCells ?? 0)}), {subSamples: 0, cells: 0});
  // The powered feed is judged on its own target: rotary removal after the unpowered bone contact, whether that contact is the matched
  // force-limit stop or the recorded touch of the probed bone (the impact row judges the force limit itself).
  const contactRevision = matchedStop?.revision ?? attempt?.impact?.touch?.revision ?? null;
  const drill = result(contactRevision !== null && rotary.some(e => e.revision > contactRevision) ? 'PASS' : episode && attempt?.drill?.end != null ? 'FAIL' : 'NOT MEASURED',
    {...counts, rotaryRows: rotary.length, firstRotary: rotary[0] ?? null, applyRows: powered.length, contactRevision,
      contactFrom: matchedStop ? 'force-limit stop' : attempt?.impact?.touch ? 'bone touch' : null,
      noRemovalReasons: [...new Set(powered.map(e => e.noRemovalReason ?? e.noEffectReason).filter(Boolean))],
      materialEvidence: 'The drill drove on a probed bone line. The rotary counts describe all material removed by the tool.'});
  const sum = (evidence, instrument, field) => evidence.filter(e => e.operation === 'apply' && (!e.instrument || e.instrument === instrument))
    .reduce((total, e) => total + (e[field] ?? 0), 0);
  const pairs = fluidTrials.filter(t => episodes.some(e => e.episodeId === t.episodeId)).map(t => ({
    cycle: t.cycle, episodeId: t.episodeId,
    irrigatedMm3: sum(effects(t.episodeId, t.irrigation), 'irrigation', 'irrigatedMm3'),
    aspiratedMm3: sum(effects(t.episodeId, t.suction), 'frazier_suction', 'aspiratedMm3'),
  }));
  const paired = pairs.find(p => p.irrigatedMm3 > 0 && p.aspiratedMm3 > 0);
  const liquid = result(paired ? 'PASS' : pairs.length ? 'FAIL' : 'NOT MEASURED', {paired: paired ?? null, pairs,
    irrigatedMm3: pairs.reduce((total, pair) => total + pair.irrigatedMm3, 0),
    aspiratedMm3: pairs.reduce((total, pair) => total + pair.aspiratedMm3, 0)});
  const wounds = bleedTrials.filter(t => episodes.some(e => e.episodeId === t.episodeId)).map(t => {
    const cut = effects(t.episodeId, t.closing).find(e => e.operation === 'apply' && (!e.instrument || e.instrument === 'micro_scissors') &&
      e.removalLaw === 'sharpEdge' && (e.removedSubSamples > 0 || e.removedCells > 0));
    const {before, after, target} = t;
    if (!cut || !before || !after || !target || before.episodeId !== t.episodeId || after.episodeId !== t.episodeId ||
        !(before.revision < cut.revision) ||
        !['injury', 'wounds', 'ledger'].every(field => (after.fieldRevisions?.[field] ?? 0) >= cut.revision)) return null;
    const injury = after.vesselCells.find(cell => !before.vesselCells.includes(cell));
    const wound = after.wounds.find(w => !before.wounds.some(prior => prior.id === w.id) && !w.sealed && w.flow > 0 &&
      norm3(sub3(w.position, target.position)) <= 8);
    const bledMm3 = after.bledMm3 - before.bledMm3;
    return injury !== undefined && wound && bledMm3 > 0 ? {episodeId: t.episodeId, cycle: t.cycle, cut, injury, wound, bledMm3,
      targetSource: target.scene ? 'scene' : 'display'} : null;
  });
  const bleeding = result(wounds.some(Boolean) ? 'PASS' : bleedTrials.some(t => t.closing?.end != null && t.after) ? 'FAIL' : 'NOT MEASURED',
    {evidence: wounds.find(Boolean) ?? null});
  const rows = {hardImpact, drill, liquid, bleeding};
  return {...rows, passed: Object.values(rows).every(row => row.status === 'PASS')};
}

/** What the engine took out for the commands given from `from` to `to` (page time, both ends in), from the effect rows archived with the
 * episodes: the page's own meter is emptied every few seconds of a session and says nothing of a gesture that has ended. `slot` keeps one
 * hand. No archived command in the range is null (not known), not zero. Labels are the engine's scene regions and are absent from an effect
 * that has none; `unlabelledSubSamples` is what the labels do not account for. */
function archivedRemoval(episodes, {from = -Infinity, to = Infinity, slot = null} = {}) {
  const commands = episodes.flatMap(e => e.meter?.commandEvidence ?? []).filter(c => (!slot || c.slot === slot) && c.inputAt >= from && c.inputAt <= to);
  if (!commands.length) return null;
  const out = {scope: 'archived command effects', commands: commands.length, effects: 0, commandsThatRemoved: 0, removedSubSamples: 0, removedCells: 0,
    removedByLabel: {}, unlabelledSubSamples: 0, laws: {}, reasons: {}};
  for (const command of commands) {
    let removed = 0;
    for (const e of command.effects ?? []) {
      const samples = e.removedSubSamples ?? 0, labels = Object.entries(e.removedByLabel ?? {});
      out.effects++; out.removedSubSamples += samples; out.removedCells += e.removedCells ?? 0; removed += samples + (e.removedCells ?? 0);
      for (const [label, n] of labels) out.removedByLabel[label] = (out.removedByLabel[label] ?? 0) + n;
      out.unlabelledSubSamples += samples - labels.reduce((a, [, n]) => a + n, 0);
      if (e.removalLaw && samples) out.laws[e.removalLaw] = (out.laws[e.removalLaw] ?? 0) + samples;
      const reason = e.noRemovalReason ?? e.noEffectReason ?? e.contactStop;
      if (reason) out.reasons[reason] = (out.reasons[reason] ?? 0) + 1;
    }
    if (removed) out.commandsThatRemoved++;
  }
  return out;
}

/** The runs of a session's steps with the removal each made, and the steps they add up to. The steps in `cutting` are there to cut with the
 * right hand and fail when it took nothing out; every other step reports what either hand took. */
function stepRemovals(stepRuns, episodes, cutting) {
  const steps = {};
  for (const run of stepRuns) {
    const window = {from: run.start, to: run.end}, cuts = cutting.has(run.id), all = run.start === null ? null : archivedRemoval(episodes, window);
    run.removal = all;
    run.removed = all && all.removedSubSamples + all.removedCells;
    const right = cuts && run.start !== null ? archivedRemoval(episodes, {...window, slot: 'right'}) : null;
    const none = cuts && run.start !== null && !(right?.commandsThatRemoved);
    const ok = run.ok && !none, reason = run.ok && none ? 'the engine reported no removal for its strokes' : run.reason;
    const row = steps[run.id] ??= {attempted: true, count: 0, okCount: 0, failCount: 0, ok: null, reasons: [], removed: null};
    row.count++;
    if (run.removed !== null) row.removed = (row.removed ?? 0) + run.removed;
    if (ok) row.okCount++; else { row.failCount++; if (reason && !row.reasons.includes(reason)) row.reasons.push(reason); }
    row.ok = row.failCount === 0;   // one step that did nothing or was blocked is a failed step, whatever another cycle did
  }
  return steps;
}

/** Every trusted key and pointer event the page heard from a live operator (`heard`: its own time, type and the operator command it came
 * from), timed to the first completed frame that drew the tool answering it and to the first that drew a physical effect of it. An event
 * is joined by exact page time and, for independently sampled hands, slot. One that started no engine command (a Shift or a menu) says
 * so; one whose command drew nothing says why, from the episode's own classification. Nothing is timed by guess. */
function operatorInputClocks(heard, episodes) {
  // A single key can control both hands. Two device samples from one clock
  // instead need separate command counts and first completed frames.
  const hands = new Set(heard.filter(e => e.type === 'hand sample').map(e => e.at));
  const keyFor = (time, slot) => hands.has(time) ? slot + '@' + time : time;
  const byInput = new Map();
  const entry = key => { if (!byInput.has(key)) byInput.set(key, {seqs: [], tool: null, physical: null, reasons: [], untimed: false}); return byInput.get(key); };
  for (const {latency} of episodes) {
    const slots = new Map();
    for (const c of latency?.commands ?? []) {
      if (c.seq != null) slots.set(c.seq,c.slot);
      const e = entry(keyFor(c.inputAt,c.slot)); e.seqs.push(c.seq); e.untimed ||= c.eventTimed !== true;
      const why = c.responseEvidence?.reason ?? c.classificationEvidence?.reason; if (why && !e.reasons.includes(why)) e.reasons.push(why);
    }
    for (const [key, rows] of [['tool', latency?.drawnTool], ['physical', latency?.firstVisible]])
      for (const m of rows ?? []) {
        const e = entry(keyFor(m.inputAt,m.slot ?? slots.get(m.seq)));
        if (!e[key] || m.ms < e[key].ms) e[key] = {ms: m.ms, frame: m.frameSerial, effect: m.effect, seq: m.seq};
      }
  }
  const rows = heard.map(event => {
    const e = byInput.get(keyFor(event.at,event.slot));
    return {...event, engineCommands: e?.seqs.length ?? 0, tool: e?.tool ?? null, physical: e?.physical ?? null,
      ...(e?.tool && e?.physical ? {} : {reason: !e ? 'no engine command came of it' : e.untimed ? 'its command has no event time' : e.reasons.join('; ') || 'no reason recorded'})};
  });
  const own = rows.filter(r => r.engineCommands), known = new Set(heard.map(e => keyFor(e.at,e.slot)));
  const spread = key => { const v = own.map(r => r[key]?.ms).filter(Number.isFinite).sort((a, b) => a - b), q = f => v.length ? +v[Math.min(v.length - 1, Math.ceil(f * v.length) - 1)].toFixed(1) : null;
    return {timed: v.length, p50: q(.5), p95: q(.95), max: q(1)}; };
  const reasons = {};
  for (const r of own) if (r.reason) reasons[r.reason] = (reasons[r.reason] ?? 0) + 1;
  return {rows, summary: {inputs: rows.length, withEngineCommand: own.length, drawnToolMs: spread('tool'), physicalEffectMs: spread('physical'), notTimed: reasons,
    commandsOfNoHeardInput: [...byInput].filter(([key]) => !known.has(key)).reduce((a, [, e]) => a + e.seqs.length, 0)}};
}

module.exports = {operatorInputClocks, archivedRemoval, stepRemovals, episodeCoverage, cutRevisitCoverage, reversePressMs, classes, classifyEpisodeInputs, sessionInputRows, LOST_REASONS, sessionAccounting, isBoneSurface, boneStop, wetTarget, nearbyVesselSamples, observeBleeding, mixedSessionCoverage};
