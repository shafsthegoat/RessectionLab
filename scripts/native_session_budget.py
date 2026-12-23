#!/usr/bin/env python3
"""Roll up hidden native Sandbox session receipts, one result per directory."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path

WINDOW_MS = 10_000
PROCESSES = ('renderer', 'gpu', 'main', 'sidecar')
PASS, FAIL, NOT_MEASURED = 'PASS', 'FAIL', 'NOT MEASURED'


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def nonnegative(value):
    return finite(value) and value >= 0


def p95(values):
    if values:
        return sorted(values)[math.ceil(.95 * len(values)) - 1]
    return None


def active_spans(start, end, excluded):
    """Subtract the harness's declared intervals, including pause and Reset."""
    if not finite(start) or not finite(end) or end <= start or not isinstance(excluded, list):
        return []
    if any(not isinstance(pair, list) or len(pair) != 2 or not all(map(finite, pair))
           or pair[1] < pair[0] for pair in excluded):
        return []
    spans = []
    cursor = start
    for a, b in sorted(excluded):
        a, b = max(start, a), min(end, b)
        if a >= b:
            continue
        if a > cursor:
            spans.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < end:
        spans.append((cursor, end))
    return spans


def worst_window_rate(events, spans):
    """Sweep every count change in half-open windows entirely inside an active span."""
    times = sorted(events)
    enters = [at - WINDOW_MS for at in times]
    worst = None
    for start, end in spans:
        last_start = end - WINDOW_MS
        if last_start < start:
            continue
        left, right = bisect_left(times, start), bisect_left(enters, start)
        while True:
            count = right - left
            worst = count if worst is None else min(worst, count)
            leave = times[left] if left < len(times) else math.inf
            enter = enters[right] if right < len(enters) else math.inf
            crossing = min(leave, enter)
            if crossing >= last_start:
                break
            # At the crossing itself the left event is still counted and the
            # right event is excluded. Advance both sides of a tie together.
            left = bisect_right(times, crossing, left)
            right = bisect_right(enters, crossing, right)
    return None if worst is None else worst / (WINDOW_MS / 1000)


def episode_ticks(episode, summary, offset):
    expected = summary.get('ticks')
    native = summary.get('engine') == 'native' and summary.get('rateHz') == 40
    rows, conflicts, invalid = {}, 0, 0
    for batch in [*(episode.get('native') or []), episode.get('tail')]:
        if not batch:
            continue
        epoch = batch.get('epochMs')
        for row in batch.get('ticks', []):
            revision, wall, ms = (row.get(key) for key in ('revision', 'endWall', 'tickMs'))
            if type(revision) is not int or revision <= 0 or not all(map(nonnegative, (wall, ms))) or not finite(epoch):
                invalid += 1
                continue
            sample = epoch, wall, ms
            if revision in rows and rows[revision] != sample:
                conflicts += 1
            rows[revision] = sample

    first, last = min(rows, default=None), max(rows, default=None)
    complete = (native and type(expected) is int and expected > 0
                and len(rows) == expected and first == 1 and last == expected
                and not conflicts and not invalid)
    times = [(epoch - offset + wall * 1000, ms) for epoch, wall, ms in
             (rows[rev] for rev in sorted(rows))] if offset is not None else []
    if any(after[0] <= before[0] for before, after in zip(times, times[1:])):
        complete = False
    return times, {
        'episodeId': episode.get('episodeId'), 'native40Hz': native, 'expected': expected,
        'captured': len(rows), 'firstRevision': first, 'lastRevision': last,
        'conflictingRows': conflicts, 'invalidRows': invalid, 'complete': complete,
    }


def tick_evidence(session, trace, spans):
    latency = trace.get('latency') or {}
    clock = latency.get('clock') or {}
    aligned = (clock.get('valid') is True and finite(clock.get('offset'))
               and nonnegative(clock.get('maxErrorMs')))
    ends = session.get('ends') or []
    summaries = {row.get('episodeId'): row.get('summary') or {} for row in ends}
    episodes = latency.get('episodes') or []
    episode_ids = [row.get('episodeId') for row in episodes]
    same_episodes = (None not in summaries and len(episode_ids) == len(set(episode_ids)) == len(ends)
                     and set(summaries) == set(episode_ids))
    times, coverage = [], []
    for episode in episodes:
        rows, evidence = episode_ticks(episode, summaries.get(episode.get('episodeId'), {}),
                                       clock['offset'] if aligned else None)
        times.extend(rows)
        coverage.append(evidence)

    def active(at):
        return any(a <= at < b for a, b in spans)

    complete = aligned and same_episodes and bool(coverage) and all(row['complete'] for row in coverage)
    return {
        'clockValid': aligned, 'clockMaxErrorMs': clock.get('maxErrorMs'),
        'traceMatchesTerminalEpisodes': same_episodes, 'complete': complete,
        'episodes': coverage,
    }, [(at, ms) for at, ms in times if active(at)]


def evidence_gate(ready, within, qualified):
    if not ready:
        return NOT_MEASURED
    if not within:
        return FAIL
    return PASS if qualified else NOT_MEASURED


def summarize(root):
    with (root / 'live.json').open(encoding='utf-8') as stream:
        run = json.load(stream)
    trace_path = root / 'session-trace.json'
    trace = {}
    if trace_path.is_file():
        with trace_path.open(encoding='utf-8') as stream:
            trace = json.load(stream)
    session = run['sandboxSession']
    start, end = session.get('startedAt'), (session.get('end') or {}).get('at')
    spans = active_spans(start, end, session.get('excluded'))
    active_s = math.fsum(b - a for a, b in spans) / 1000
    evidence, active_ticks = tick_evidence(session, trace, spans)
    tick_times, tick_durations = zip(*active_ticks) if active_ticks else ((), ())
    tick_p95 = p95(tick_durations) if evidence['complete'] else None
    tick_hz = len(tick_times) / active_s if evidence['complete'] and active_s else None
    worst_tick_hz = worst_window_rate(tick_times, spans) if evidence['complete'] and active_s else None

    fences = trace.get('fences')
    trace_counts = session.get('trace') or {}
    fence_coverage = (isinstance(fences, list) and trace_counts.get('fences') == len(fences)
                      and all(map(nonnegative, fences)))
    active_fences = [at for at in fences if any(a <= at < b for a, b in spans)] if fence_coverage else []
    fps = len(active_fences) / active_s if fence_coverage and active_s else None
    worst_fps = worst_window_rate(active_fences, spans) if fps is not None else None

    # The receipt already distinguishes A4 from tip, cards and engine response
    # and records its mailbox accounting. Use raw A4 samples for the percentile.
    accounting = session.get('firstVisibleAccounting') or {}
    inputs = trace.get('inputs') or []
    a4 = [row.get('firstVisibleMs') for row in inputs
          if row.get('firstVisibleClassification') == 'applied'
          and nonnegative(row.get('firstVisibleMs')) and finite(row.get('inputAt'))
          and finite(start) and finite(end) and start <= row['inputAt'] < end]
    total = session.get('total') or {}
    meter = (total.get('inputs') or {}).get('firstVisible') or {}
    a4_complete = (accounting.get('n') == trace_counts.get('inputs') == len(inputs)
                   and all(isinstance(row.get('firstVisibleClassification'), str) for row in inputs)
                   and meter.get('matched') == len(a4))
    input_p95 = p95(a4) if a4_complete else None
    lost, unexplained = accounting.get('lost'), accounting.get('unexplained')
    stale, stale_of = total.get('staleFrames'), total.get('staleOf')

    memory = session.get('memory') or {}
    slopes = {name: (memory.get(name) or {}).get('slopeMiBPerMin') for name in PROCESSES}
    samples = session.get('memorySamples') or []
    # The harness reports the combined Chromium utilities alongside its four
    # fitted process series. Include them in each simultaneous RSS sample.
    app = (*PROCESSES, 'utility')
    rss = [math.fsum(row[name] for name in app) for row in samples
           if all(nonnegative(row.get(name)) for name in app)]
    peak = max(rss, default=None)
    backlog = session.get('backlog') or {}
    growing = backlog.get('growing')

    shown = run.get('windowShown')
    record = session.get('record')
    recording_present = session.get('recording') is not None
    invalid_mode = shown is True or record is True or recording_present
    valid_mode = shown is False and record is False and not recording_present
    programme = next((row.get('status') for row in session.get('gates', []) if row.get('id') == 'programme'), None)
    qualified = valid_mode and evidence['complete'] and session.get('completed') is True and programme == PASS

    def gate(ready, within):
        return evidence_gate(ready, within, qualified)

    memory_outside = any(finite(value) and value > 10 for value in slopes.values())
    memory_span = memory.get('spanS')
    memory_ready = all(map(finite, slopes.values())) and nonnegative(memory_span) and memory_span >= 120
    gates = {
        'hiddenRecordingOff': evidence_gate(valid_mode or invalid_mode, valid_mode, True),
        'tickP95': gate(tick_p95 is not None, tick_p95 is not None and tick_p95 <= 25),
        'tickRate': gate(worst_tick_hz is not None, worst_tick_hz is not None and
                         39.6 <= tick_hz <= 40.4 and worst_tick_hz >= 39.6),
        'backlog': gate(type(growing) is bool and bool(backlog.get('windows')), growing is False),
        'completedFps': gate(worst_fps is not None, worst_fps is not None and min(fps, worst_fps) >= 30),
        'a4Latency': gate(input_p95 is not None and len(a4) >= 20, input_p95 is not None and input_p95 < 100),
        'a4Accounting': gate(a4_complete and bool(inputs) and all(map(nonnegative, (lost, unexplained))),
                             lost == 0 and unexplained == 0),
        'staleGeometry': gate(nonnegative(stale) and nonnegative(stale_of) and 0 <= stale <= stale_of and stale_of > 0,
                              stale == 0),
        'memorySlopes': gate(memory_ready or memory_outside, not memory_outside),
        'sampledAppRss': gate(peak is not None, peak is not None and peak <= 8 * 1024),
    }
    if FAIL in gates.values() or programme == FAIL:
        status = FAIL
    elif qualified and all(value == PASS for value in gates.values()) and peak is not None:
        status = PASS
    else:
        status = NOT_MEASURED
    return {
        'directory': str(root), 'viewport': run.get('viewport'), 'requestedS': session.get('requestedS'),
        'completed': session.get('completed'), 'indicative': session.get('indicative'), 'programme': programme,
        'wallSeconds': (end - start) / 1000 if finite(start) and finite(end) and end >= start else None,
        'activeSeconds': active_s, 'status': status, 'gates': gates,
        'windowShown': shown, 'record': record, 'recordingArtifactReported': recording_present,
        'tickEvidence': evidence, 'activeTickCount': len(active_ticks), 'tickP95Ms': tick_p95,
        'tickHz': tick_hz, 'worstActive10sTickHz': worst_tick_hz,
        'fenceCoverage': fence_coverage, 'activeCompletedFrames': len(active_fences) if fence_coverage else None,
        'completedFps': fps, 'worstActive10sCompletedFps': worst_fps,
        'a4': {'complete': a4_complete, 'matched': len(a4), 'inputs': accounting.get('n'),
               'p95Ms': input_p95, 'lost': lost, 'unexplained': unexplained},
        'stale': {'frames': stale, 'of': stale_of}, 'backlog': backlog,
        'memory': {'slopeSpanSeconds': memory_span, 'slopesMiBPerMin': slopes,
                   'completeRssSamples': len(rss), 'summedSampledRssPeakMiB': peak},
    }


# Input classes of the A11 stage table. The class comes from the command and the
# engine's first result row at the tick that applied it, never from its latency.
FLUID_INSTRUMENTS = frozenset({'irrigation', 'frazier_suction'})
GRIP_KINDS = frozenset({'grasp', 'release', 'hold', 'extract'})
STAGES = (
    ('queue: input to tick start', ('intent', 'dispatch', 'ipc', 'mailbox')),
    ('applying tick', ('tick',)),
    ('physics: applied tick to effect tick', ('effect',)),
    ('effect tick end to unit sent', ('publication',)),
    ('of which credit wait', ('priorCredit',)),
    ('later unit drawn', ('laterPose', 'laterField')),
    ('IPC', ('pipe', 'relay')),
    ('decode', ('decode',)),
    ('worker', ('worker',)),
    ('first surface', ('firstSurface',)),
    ('first pose', ('firstPose',)),
    ('install', ('install',)),
    ('prepared geometry to frame start', ('preparedToFrame',)),
    ('apply to frame start', ('readyToFrame',)),
    ('frame CPU to submit', ('submit',)),
    ('GPU fence', ('fence',)),
    ('engine effect to fence', ('effectToFence',)),
    ('total (A4)', ('total',)),
)


DWELL = 'dwell after a feed'  # the feed key let go with Space held: asks for no tool motion, only removal can answer it


def input_class(row, command):
    """bone, grip, fluid, activation toggle, dwell (the feed key let go with the device still on), cut or tool motion."""
    first = (command or {}).get('first') or {}
    instrument = (first.get('acceptedHand') or {}).get('instrument')
    kind = (command or {}).get('kind', row.get('kind'))
    if instrument == 'cranial_drill':
        return 'bone'
    if kind in GRIP_KINDS:
        return 'grip'
    if instrument in FLUID_INSTRUMENTS or row.get('kind') == 'irrigate':
        return 'fluid'
    if kind == 'apply':
        return DWELL if instrument == 'cusa' else 'activation toggle'
    contact = ((first.get('removedSubSamples') or 0) > 0 or (first.get('removedCells') or 0) > 0
               or bool(first.get('contactStop')) or 'contact' in str(first.get('outcomeClass') or ''))
    if row.get('kind') in ('cut', 'hold'):
        return 'cut, already in contact' if contact else 'cut, approaching'
    if (row.get('offScreenFrames') or 0) > 0:
        return 'tool motion, entering the view'
    return 'tool motion, in contact' if contact else 'tool motion, in view'


def rank(values, fraction):
    values = sorted(v for v in values if finite(v))
    return values[min(len(values) - 1, math.ceil(fraction * len(values)) - 1)] if values else None


def stage_table(rows, commands):
    """p50/p95/p99 of every delivery stage by input class (rows: the summarizer's firstDelivery rows)."""
    def value(ms, keys):
        present = [ms[key] for key in keys if finite(ms.get(key))]
        if not present:
            return None
        return sum(present) if keys[0] != 'laterPose' else present[0]
    groups = {}
    for row in rows:
        cls = input_class(row, commands.get((row.get('episode'), row.get('seq'))))
        for name in (cls, 'all'):
            groups.setdefault(name, []).append(row)
    return {cls: {'n': len(group), 'stages': {
        name: {'p50': rank(v, .5), 'p95': rank(v, .95), 'p99': rank(v, .99)}
        for name, keys in STAGES for v in [[value(r['ms'], keys) for r in group]]}}
        for cls, group in groups.items()}


def stale_classes(trace):
    """What each metered stale frame drew, beside the meter (A11). The publisher's wall at the drawn POSE is the
    wall the engine had for that tick: a frame whose drawn wall equals it drew a coherent older pair while a newer
    decoded unit was building; an older drawn wall is a disagreement; a missing reading is named as such."""
    out = {'coherentOlderPair': 0, 'drawnWallOlderThanPose': 0, 'noWallEvidence': 0}
    for episode in trace.get('latency', {}).get('episodes', []):
        batches = [b for b in (episode.get('native') or []) + [episode.get('tail')] if b]
        walls = {f['revision']: f.get('wallRevision') for b in batches for f in b.get('frames', []) if not f.get('control')}
        for frame in episode.get('completed') or []:
            if not frame.get('geometryStale'):
                continue
            wanted, drawn = walls.get(frame.get('poseRevision')), frame.get('wallRevision')
            key = ('noWallEvidence' if wanted is None or drawn is None else
                   'drawnWallOlderThanPose' if wanted > drawn else 'coherentOlderPair')
            out[key] += 1
    return out


def content_staleness(trace):
    """Compare completed content with what was ready strictly before this frame started.

    Use renderer times throughout. A later decode, or an upload while the GPU
    was working, cannot make the frame stale retroactively. Older traces lack
    these stamps. Keep their absence explicit and leave the A4 gate alone.
    """
    ready = {}
    latency = trace.get('latency', {})
    for row in latency.get('stages', []):
        if (row.get('stage') == 'native-content-ready' and finite(row.get('at'))
                and type(row.get('revision')) is int):
            ready.setdefault(row.get('episodeId'), []).append((row['at'], row['revision']))
    counts = dict(completed=0, eligible=0, current=0, stale=0, unknown=0, beforeFirst=0, ties=0,
                  olderPose=0, olderField=0, olderWall=0, liquidPending=0, wallAheadOfPose=0)
    examples = {}
    for episode in latency.get('episodes', []):
        eid = episode.get('episodeId')
        order = sorted(ready.get(eid, []))
        times, revisions = [], []
        for at, revision in order:
            times.append(at)
            revisions.append(max(revisions[-1], revision) if revisions else revision)
        batches = [b for b in (episode.get('native') or []) + [episode.get('tail')] if b]
        walls = {f['revision']: f['wallRevision'] for b in batches for f in b.get('frames', [])
                 if not f.get('control') and type(f.get('wallRevision')) is int}
        for frame in episode.get('completed') or []:
            counts['completed'] += 1
            start = frame.get('frameStartedAt')
            if not times or not finite(start):
                counts['unknown'] += 1
                continue
            idx = bisect_left(times, start)
            if idx < len(times) and times[idx] == start:
                counts['ties'] += 1
            if not idx:
                counts['beforeFirst'] += 1
                continue
            counts['eligible'] += 1
            target = revisions[idx - 1]
            pose, field = frame.get('poseRevision'), frame.get('contentRevision')
            wall, required = frame.get('wallRevision'), walls.get(target)
            missing = any(type(n) is not int or n < 0 for n in (pose, field, wall, required))
            reasons = []
            for name, drawn, needed in (('olderPose', pose, target), ('olderField', field, target),
                                         ('olderWall', wall, required)):
                if type(drawn) is int and drawn >= 0 and needed is not None and drawn < needed:
                    reasons.append(name)
            if frame.get('contentLiquidPending'):
                reasons.append('liquidPending')
            if type(wall) is int and pose in walls and wall > walls[pose]:
                counts['wallAheadOfPose'] += 1
                missing = True  # inconsistent, never attest this pair as current
            counts['stale' if reasons else 'unknown' if missing else 'current'] += 1
            for key in reasons:
                counts[key] += 1
                examples.setdefault(key, dict(episode=eid, serial=frame.get('serial'), target=target,
                                              pose=pose, content=field, wall=wall, requiredWall=required))
    return {**counts, 'examples': examples}


def unmatched_inputs(inputs, commands):
    """Reasons and a reproducible example from each meter, without changing its verdict."""
    groups = {}
    for meter, prefix in (('a4', 'firstVisible'), ('response', 'response')):
        classes = {}
        for row in inputs:
            if row.get(prefix + 'Classification') != 'unexplained':
                continue
            reason = row.get(prefix + 'Evidence') or 'no evidence'
            key = (reason, row.get('kind'))
            if key not in classes:
                eid, seq = row.get('episode'), row.get('seq')
                cmd = commands.get((eid, seq)) or {}
                first, last = cmd.get('first') or {}, cmd.get('last') or {}
                fields = ('status', 'movedMm', 'removedSubSamples', 'electricalJ', 'contactStop',
                          'noRemovalReason', 'noEffectReason', 'revision')
                classes[key] = dict(kind=key[1], reason=reason, n=0, episode=eid, seq=seq, slot=row.get('slot'),
                                    tool=(first.get('acceptedHand') or {}).get('instrument'),
                                    first={k: first[k] for k in fields if k in first},
                                    last={k: last[k] for k in fields if k in last})
            classes[key]['n'] += 1
        groups[meter] = list(classes.values())
    return groups


PHYSICAL_EFFECTS = frozenset({'removal', 'liquid', 'heat'})  # 'heat': a delivered bipolar dose drawn without travel (465e4d01)
PHYSICAL_CLASSES = frozenset({'tool motion, in contact', 'grip'})


def physical_effect_ms(row, cls):
    """Clock (2), the owner's definition of December 20: a physical change drawn. From the input when the
    tool was already in contact (the change came in the tick that applied it), otherwise from the tick in
    which the engine first produced the change; the approach before that is its own stage. None when the
    input had no physical effect."""
    ms = row.get('ms') or {}
    if row.get('effect') not in PHYSICAL_EFFECTS and cls not in PHYSICAL_CLASSES:
        return None
    approach = ms.get('effect')
    return ms.get('effectToFence') if finite(approach) and approach > 0 else ms.get('total')


def clock_report(response_rows, delivery_rows, commands, inputs):
    """The two latency clocks by activity (input_class), what neither is charged with, and every input's outcome.

    Clock 1: input to the completed frame that draws the tool's response. Clock 2: physical_effect_ms. Beside them:
    approach travel (applying tick to the first effect tick), acknowledgement (input to the end of the tick that applied
    the command) and effect tick to the completed frame. A dwell after a feed has no tool response to draw: clock 2 only."""
    def spread(values):
        values = [v for v in values if finite(v)]
        return {'n': len(values), 'p50': rank(values, .5), 'p95': rank(values, .95), 'p99': rank(values, .99),
                'over100': sum(v >= 100 for v in values)}

    def grouped(pairs):
        groups = {}
        for name, value in pairs:
            for key in (name, 'all'):
                groups.setdefault(key, []).append(value)
        return {key: spread(groups[key]) for key in sorted(groups, key=lambda k: (k != 'all', k))}

    def classed(rows):
        return [(input_class(r, commands.get((r['episode'], r['seq']))), r) for r in rows]

    def acknowledged(ms):
        parts = [ms.get(key) for key in ('intent', 'dispatch', 'ipc', 'mailbox', 'tick')]
        return sum(parts) if all(map(finite, parts)) else None

    response, delivery = classed(response_rows), classed(delivery_rows)
    physical = [(cls, r, v) for cls, r in delivery for v in [physical_effect_ms(r, cls)] if v is not None]
    travelled = [(cls, r, v) for cls, r, v in physical if (r['ms'].get('effect') or 0) > 0]
    outcomes = {}
    for row in inputs:
        cls = row.get('responseClassification') or row.get('classification')
        reason = None if cls == 'applied' else str(row.get('responseEvidence') or row.get('evidence') or 'no evidence')
        group = outcomes.setdefault((cls, row.get('kind'), reason), {'n': 0, 'episode': row.get('episode'), 'seq': row.get('seq')})
        group['n'] += 1
    return {
        'clock1ToolResponse': grouped((cls, r['ms'].get('total')) for cls, r in response if cls != DWELL),
        'clock1Dwells': sum(cls == DWELL for cls, _ in response),
        'clock2PhysicalEffect': grouped((cls, v) for cls, _, v in physical),
        'clock2FirstContact': spread([v for _, _, v in travelled]),
        'clock2InContact': spread([v for _, r, v in physical if not (r['ms'].get('effect') or 0) > 0]),
        'approachTravel': spread([r['ms']['effect'] for _, r, _ in travelled]),
        'acknowledgement': spread([acknowledged(r['ms']) for _, r in response]),
        'effectTickToDraw': spread([r['ms'].get('effectToFence') for _, r, _ in physical]),
        'outcomes': [{'outcome': cls, 'kind': kind, 'reason': reason, **group} for (cls, kind, reason), group in
                     sorted(outcomes.items(), key=lambda item: (item[0][0] != 'applied', str(item[0])))],
    }


def clock_text(directory, report):
    """The clock report as the lines a gate run is read from."""
    def line(name, row):
        value = ' '.join(f'{key} {row[key]:.1f}' if finite(row[key]) else f'{key} n/a' for key in ('p50', 'p95', 'p99'))
        return f"    {name:<34} n {row['n']:>4}  {value} ms  ({row['over100']} at 100 ms or more)"

    lines = [str(directory)]
    for title, key in (('clock 1: input to the drawn tool response', 'clock1ToolResponse'),
                       ('clock 2: input (in contact) or effect tick (first contact) to the drawn physical change', 'clock2PhysicalEffect')):
        lines += ['  ' + title, *(line(name, row) for name, row in report[key].items())]
        if key == 'clock1ToolResponse' and report['clock1Dwells']:
            lines.append(f"    {DWELL}: n {report['clock1Dwells']}, no tool response to draw, charged to clock 2")
        if key == 'clock2PhysicalEffect':
            lines += [line('first contact', report['clock2FirstContact']), line('already in contact', report['clock2InContact'])]
    lines += ['  charged to neither clock', line('approach travel', report['approachTravel']),
              line('acknowledgement (applying tick end)', report['acknowledgement']), line('effect tick to draw', report['effectTickToDraw']),
              '  outcome of every input']
    for row in report['outcomes']:
        lines.append(f"    {row['n']:>4} {row['kind']} {row['outcome']}" +
                     ('' if row['reason'] is None else f": {row['reason']} (seq {row['seq']}, {str(row['episode'])[-8:]})"))
    return '\n'.join(lines)


def stages(root, summarizer):
    """The A11 stage table of one run, from the summarizer's A4 delivery rows."""
    import subprocess
    out = subprocess.run(['node', str(summarizer), str(root)], capture_output=True, text=True, check=True).stdout
    summary = json.loads(out)[0]
    delivery = summary.get('firstDelivery') or {'rows': []}
    trace = json.loads((root / 'session-trace.json').read_text())
    commands = {(e['episodeId'], c['seq']): c for e in trace['latency']['episodes'] for c in e.get('commands', [])}
    table = stage_table(delivery['rows'], commands)
    at_tissue = [r['ms']['total'] for r in delivery['rows']
                 if input_class(r, commands.get((r['episode'], r['seq']))) in ('cut, already in contact', 'tool motion, in contact')]
    latency = {name: [i.get(key) for i in trace['inputs'] if i.get(cls) == 'applied'] for name, cls, key in (
        ('a4AllInputs', 'firstVisibleClassification', 'firstVisibleMs'), ('toolMotionDrawn', 'classification', 'ms'),
        ('fieldOrCard', 'fieldOrCardClassification', 'fieldOrCardMs'), ('engineResponse', 'responseClassification', 'responseMs'))}
    latency['a4AtTissue'] = at_tissue
    return {'classes': table, 'content': content_staleness(trace), 'staleClasses': stale_classes(trace),
            'unmatched': unmatched_inputs(trace['inputs'], commands),
            # The two clocks of the owner's December 20 decision, each gated at p95 below 100 ms.
            'clocks': clock_report((summary.get('responseDelivery') or {'rows': []})['rows'], delivery['rows'], commands, trace['inputs']),
            'latency': {k: {'n': len(v), 'p50': rank(v, .5), 'p95': rank(v, .95), 'p99': rank(v, .99)}
                                          for k, v in latency.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', type=Path, nargs='+', metavar='RUN_DIR')
    parser.add_argument('--stages', action='store_true', help='add the A11 delivery stage table by input class')
    parser.add_argument('--clocks', action='store_true',
                        help='print the two latency clocks by activity and the outcome of every input as text')
    args = parser.parse_args()
    summarizer = Path(__file__).resolve().parents[1] / 'desktop/scripts/summarize-live-practice.mjs'
    try:
        if args.clocks:
            for path in args.directories:
                print(clock_text(path, stages(path, summarizer)['clocks']))
            return
        results = [summarize(path) for path in args.directories]
        if args.stages:
            for result, path in zip(results, args.directories):
                result['stages'] = stages(path, summarizer)
        print(json.dumps(results, indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
