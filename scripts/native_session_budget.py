#!/usr/bin/env python3
"""Roll up hidden native Sandbox session receipts, one result per directory."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
import json
import math
import subprocess
import sys
from pathlib import Path

WINDOW_MS = 10_000
PROCESSES = ('renderer', 'gpu', 'main', 'sidecar')
PASS, FAIL, NOT_MEASURED = 'PASS', 'FAIL', 'NOT MEASURED'


def footprints(pids):
    """Darwin sys/resource.h rusage_info_v4. Keep bytes until after summing.
    Independent PID high-water marks give an upper bound on the joint peak.
    """
    import ctypes as c
    if sys.platform != 'darwin':
        return {}

    class Usage(c.Structure):
        _fields_ = [('uuid', c.c_ubyte * 16), ('through_resident', c.c_uint64 * 7),
                    ('footprint', c.c_uint64), ('start', c.c_uint64),
                    ('through_logical_writes', c.c_uint64 * 19),
                    ('lifetime_peak', c.c_uint64), ('tail', c.c_uint64 * 6)]

    read = c.CDLL('/usr/lib/libproc.dylib').proc_pid_rusage
    read.argtypes = (c.c_int, c.c_int, c.POINTER(Usage))
    result = {}
    for pid in pids:
        usage = Usage()
        if pid > 0 and read(pid, 4, c.byref(usage)) == 0 and usage.lifetime_peak >= usage.footprint > 0:
            result[pid] = dict(bytes=usage.footprint, peakBytes=usage.lifetime_peak, start=str(usage.start))
    return result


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


def sliding_rates(events, spans):
    """Sweep every count change in half-open windows entirely inside an active span."""
    times = sorted(events)
    enters = [at - WINDOW_MS for at in times]
    slow = fast = None
    for start, end in spans:
        last_start = end - WINDOW_MS
        if last_start < start:
            continue
        left, right = bisect_left(times, start), bisect_left(enters, start)
        at = start
        while True:
            count = right - left
            if slow is None or count < slow[0]:
                slow = count, at
            if fast is None or count > fast[0]:
                fast = count, at
            leave = times[left] if left < len(times) else math.inf
            enter = enters[right] if right < len(enters) else math.inf
            crossing = min(leave, enter)
            if crossing >= last_start:
                break
            # At the crossing itself the left event is still counted and the
            # right event is excluded. Advance both sides of a tie together.
            left = bisect_right(times, crossing, left)
            right = bisect_right(enters, crossing, right)
            following = min(last_start, times[left] if left < len(times) else math.inf,
                            enters[right] if right < len(enters) else math.inf)
            at = (crossing + following) / 2
    return None if slow is None else {'min': slow[0] / 10, 'minAt': slow[1], 'max': fast[0] / 10, 'maxAt': fast[1]}


def worst_window_rate(events, spans):
    return (sliding_rates(events, spans) or {}).get('min')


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


def in_spans(spans):
    edges = [t for span in spans for t in span]
    return lambda at: bisect_right(edges, at) % 2 == 1


def tick_evidence(session, trace, spans, coverage_js=()):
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
    offsets = {c['episodeId']: c['clock']['offset'] for c in coverage_js if c.get('clock', {}).get('valid')}
    for episode in episodes:
        rows, evidence = episode_ticks(episode, summaries.get(episode.get('episodeId'), {}),
                                       offsets.get(episode['episodeId'], clock['offset']) if aligned else None)
        times.extend(rows)
        coverage.append(evidence)

    active = in_spans(spans)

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


SUMMARIZER = Path(__file__).resolve().parents[1] / 'desktop/scripts/summarize-live-practice.mjs'


def recalculate(root, mode):
    """Always refit both clocks from raw receipts, including when the embedded gates are old."""
    out = subprocess.run(['node', str(SUMMARIZER), mode, str(root)], capture_output=True, text=True)
    if out.returncode:
        raise ValueError(out.stderr[:800])
    return json.loads(out.stdout)[0]


def read_trace(root, *, full_ticks=False, page_work=False):
    """Retain only rows consumed below. A long trace also pages poses, render work and credit histories."""
    path = root / 'session-trace.json'
    if not path.is_file():
        return {}

    def rows(value):
        if not isinstance(value, dict) or 'tracePages' not in value:
            yield from value or []
            return
        count = 0
        series = str(value['series']) + '-' if 'series' in value else ''
        for i in range(*value['tracePages']):
            with (root / f'trace-{series}{i}.json').open(encoding='utf-8') as stream:
                page = json.load(stream)
            count += len(page)
            yield from page
        if count != value['count']:
            raise ValueError('Incomplete session trace')

    with path.open(encoding='utf-8') as stream:
        data = json.load(stream)
    latency = data.get('latency') or {}
    episodes = []
    completed_keys = ('serial', 'geometryStale', 'frameStartedAt', 'poseRevision', 'wallRevision',
                      'contentRevision', 'contentLiquidPending')
    stages = {'native-content-ready'}
    if full_ticks:
        completed_keys += ('at', 'fenceAt', 'fieldRevision', 'wallFieldRevision', 'requiredGeometry',
                           'trigger', 'gpuTimingSupported')
        stages.update(('depth-ray', 'viewer-install', 'native-pose-ready'))
    for ep in rows(latency.get('episodes')):
        def native(batch):
            if not batch:
                return None
            return {'epochMs': batch.get('epochMs'),
                    'ticks': [t if full_ticks else {key: t.get(key) for key in ('revision', 'tickMs', 'endWall')}
                              for t in rows(batch.get('ticks'))],
                    'frames': [{key: f.get(key) for key in ('control', 'revision', 'wallRevision')}
                               for f in rows(batch.get('frames'))]}

        completed = [{key: f.get(key) for key in completed_keys} for f in rows(ep.get('completed'))]
        episodes.append({'episodeId': ep.get('episodeId'), 'completed': completed, 'commands': list(rows(ep.get('commands'))),
                         'native': [native(batch) for batch in rows(ep.get('native'))], 'tail': native(ep.get('tail'))})
        if full_ticks:
            # A tool movement and material change on the same command can
            # have different delivery paths, even in the same frame.
            for name in ('drawnTool', 'firstVisible'):
                episodes[-1][name] = list(rows(ep.get(name)))
    return {**({'fences': list(rows(data['fences']))} if 'fences' in data else {}),
            **({'loops': list(rows(data.get('loops'))), 'poses': list(rows(data.get('poses'))),
                'asks': list(rows(data.get('asks'))), 'answers': list(rows(data.get('answers')))} if full_ticks else {}),
            'inputs': list(rows(data.get('inputs'))), 'latency': {'clock': latency.get('clock'), 'episodes': episodes,
            **({'frameTiming': list(rows(latency.get('frameTiming')))} if full_ticks else {}),
            **({'relay': list(rows(latency.get('relay')))} if page_work else {}),
            'stages': [s for s in rows(latency.get('stages')) if s.get('stage') in stages
                       or (page_work and s.get('stage', '').startswith('page-'))]}}


def summarize(root, active=None, trace=None):
    with (root / 'live.json').open(encoding='utf-8') as stream:
        run = json.load(stream)
    if active is None:
        active = recalculate(root, '--windows').get('activeWindows') or {}
    if trace is None:
        trace = read_trace(root)
    session = run['sandboxSession']
    start, end = session.get('startedAt'), (session.get('end') or {}).get('at')
    spans = active_spans(start, end, session.get('excluded'))
    if 'caseSpans' in session:
        spans = active.get('spans', [])
    active_s = math.fsum(b - a for a, b in spans) / 1000
    evidence, active_ticks = tick_evidence(session, trace, spans, active.get('coverage', []))
    tick_times, tick_durations = zip(*active_ticks) if active_ticks else ((), ())
    tick_p95 = p95(tick_durations) if evidence['complete'] else None
    tick_hz = len(tick_times) / active_s if evidence['complete'] and active_s else None
    ticks = sliding_rates(tick_times, spans) if evidence['complete'] and active_s else None
    worst_tick_hz = (ticks or {}).get('min')

    fences = trace.get('fences')
    trace_counts = session.get('trace') or {}
    fence_coverage = (isinstance(fences, list) and trace_counts.get('fences') == len(fences)
                      and all(map(nonnegative, fences)))
    is_active = in_spans(spans)
    active_fences = [at for at in fences if is_active(at)] if fence_coverage else []
    fps = len(active_fences) / active_s if fence_coverage and active_s else None
    gpu = sliding_rates(active_fences, spans) if fps is not None else None
    worst_fps = (gpu or {}).get('min')

    # The receipt already distinguishes A4 from tip, cards and engine response
    # and records its mailbox accounting. Use raw A4 samples for the percentile.
    accounting = session.get('firstVisibleAccounting') or {}
    inputs = trace.get('inputs') or []
    a4 = [row.get('firstVisibleMs') for row in inputs
          if row.get('firstVisibleClassification') == 'applied'
          and nonnegative(row.get('firstVisibleMs')) and finite(row.get('inputAt'))
          and is_active(row['inputAt'])]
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
    # Even a partial row may already establish a breach. Missing components
    # cannot establish the opposite.
    lower_bound = max((math.fsum(row[name] for name in app if nonnegative(row.get(name)))
                       for row in samples), default=None)
    ends = session.get('ends') or []
    fallbacks = [e.get('summary', {}).get('softFallbackTicks') for e in ends]
    content = content_staleness(trace)
    resets = session.get('resets') or []
    visible = [r.get('visibleMs') for r in resets]
    # The one rule for growth over ten Resets is in live-render-metrics.cjs.
    reset_memory = (active.get('footprint') or {}).get('resets') or {}
    reset_growth = reset_memory.get('growthMiB')
    response = session.get('responseAccounting') or {}
    unexplained_commands = max(accounting.get('unexplainedCommands') or 0, response.get('unexplainedCommands') or 0)
    lost_commands = max(accounting.get('lostCommands') or 0, response.get('lostCommands') or 0)
    receipts = trace.get('latency', {}).get('episodes', [])
    for episode in receipts:
        for row in episode.get('commands') or []:
            for k in ('responseEvidence', 'classificationEvidence'):
                detail = row.get(k) or {}
                if detail.get('classification') == 'refused' and any(reason in str(detail.get('reason')) for reason in
                                                                       ('MAILBOX_REFUSED', 'no mailbox sequence')):
                    lost_commands = max(1, lost_commands)

    backlog = session.get('backlog') or {}
    growing = backlog.get('growing')

    shown = run.get('windowShown')
    record = session.get('record')
    recording_present = session.get('recording') is not None or bool(session.get('nativeRecording'))
    invalid_mode = shown is True or record is True or recording_present
    valid_mode = shown is False and record is False and not recording_present
    programme = next((row.get('status') for row in session.get('gates', []) if row.get('id') == 'programme'), None)
    qualified = (valid_mode and evidence['complete'] and session.get('completed') is True and programme == PASS
                 and not session.get('indicative') and not session.get('heapDiagnostics') and not session.get('referencePaths')
                 and session.get('runKind', 'timed') == 'timed')

    def gate(ready, within):
        return evidence_gate(ready, within, qualified)

    memory_outside = any(finite(value) and value > 10 for value in slopes.values())
    memory_span = memory.get('spanS')
    memory_ready = all(map(finite, slopes.values())) and nonnegative(memory_span) and memory_span >= 120
    gates = {
        'softFallbackTicks': gate(bool(fallbacks) and all(map(nonnegative, fallbacks)), not any(fallbacks)),
        'commandAccounting': gate(bool(lost_commands or unexplained_commands) or
                                  all(key in response for key in ('lostCommands', 'unexplainedCommands')),
                                  not lost_commands and not unexplained_commands),
        'wallRevision': gate(content['olderWall'] or content['eligible'] and not content['unknown'],
                             not content['olderWall'] and not content['wallAheadOfPose']),
        'resetVisible': gate(bool(visible) and all(map(nonnegative, visible)), all(v <= 2000 for v in visible if finite(v))),
        'resetGrowth': gate(reset_memory.get('ready') is True and finite(reset_growth), finite(reset_growth) and reset_growth <= 100),
        'hiddenRecordingOff': evidence_gate(valid_mode or invalid_mode, valid_mode, True),
        'tickP95': gate(tick_p95 is not None, tick_p95 is not None and tick_p95 <= 25),
        'tickRate': gate(worst_tick_hz is not None, worst_tick_hz is not None and
                         worst_tick_hz >= 39.6 and ticks['max'] <= 40.4),
        'backlog': gate(type(growing) is bool and bool(backlog.get('windows')), growing is False),
        'completedFps': gate(worst_fps is not None, worst_fps is not None and worst_fps >= 30),
        'a4Latency': gate(input_p95 is not None and len(a4) >= 20, input_p95 is not None and input_p95 < 100),
        'a4Accounting': gate(a4_complete and bool(inputs) and all(map(nonnegative, (lost, unexplained))),
                             lost == 0 and unexplained == 0 and accounting.get('unexplainedCommands', 0) == 0),
        'staleGeometry': gate(nonnegative(stale) and nonnegative(stale_of) and 0 <= stale <= stale_of and stale_of > 0,
                              stale == 0),
        'memorySlopes': gate(memory_ready or memory_outside, not memory_outside),
        'sampledAppRss': gate(lower_bound is not None and (lower_bound > 8192 or len(rss) == len(samples)),
                              lower_bound is not None and lower_bound <= 8192),
    }
    # A4, the RSS cross-check and the historical timing rows are diagnostics.
    # Only the two linked event-to-fence clocks can establish an endurance pass.
    diagnostics, gates = gates, active.get('gates', {})
    if not gates:
        gates = {name: NOT_MEASURED for name in ('tickRate', 'tickP95', 'completedFps', 'toolMs', 'physicalMs')}
    endurance = active.get('endurance') or {}
    status = FAIL if FAIL in gates.values() or programme == FAIL or invalid_mode else NOT_MEASURED
    if qualified and PASS in (endurance.get('single'), endurance.get('fourCases')) and status != FAIL:
        status = PASS
    return {
        'directory': str(root), 'viewport': run.get('viewport'), 'requestedS': session.get('requestedS'),
        'completed': session.get('completed'), 'indicative': session.get('indicative'), 'programme': programme,
        'wallSeconds': (end - start) / 1000 if finite(start) and finite(end) and end >= start else None,
        'activeSeconds': active_s, 'status': status, 'gates': gates, 'diagnostics': diagnostics,
        'endurance': endurance or
                     {'single': NOT_MEASURED, 'fourCases': NOT_MEASURED, 'tenResets': NOT_MEASURED},
        'windowShown': shown, 'record': record, 'recordingArtifactReported': recording_present,
        'tickEvidence': evidence, 'activeTickCount': len(active_ticks), 'tickP95Ms': tick_p95,
        'tickHz': tick_hz, 'worstActive10sTickHz': worst_tick_hz,
        'fastestActive10sTickHz': (ticks or {}).get('max'), 'sliding10s': {'ticks': ticks, 'gpu': gpu},
        'tickOver25Ms': sum(v > 25 for v in tick_durations) if evidence['complete'] else None,
        'activeWindows': active, 'presentation': NOT_MEASURED, 'worstDisplayGapMs': NOT_MEASURED,
        'machine': {'start': session.get('environmentStart'), 'end': session.get('environmentEnd')},
        'recordingOverhead': NOT_MEASURED,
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
    """From the input even when approaching. Effect-to-fence is a diagnostic stage only."""
    ms = row.get('ms') or {}
    if not row.get('linked') and row.get('effect') not in PHYSICAL_EFFECTS and cls not in PHYSICAL_CLASSES:
        return None
    return ms.get('total')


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
        'clock1ToolResponse': grouped((cls, r['ms'].get('total')) for cls, r in response if cls != DWELL and r.get('via') not in ('depth', 'card') and r.get('effect') not in PHYSICAL_EFFECTS),
        'clock1Dwells': sum(cls == DWELL for cls, _ in response),
        'clock2PhysicalEffect': grouped((cls, v) for cls, _, v in physical),
        'clock2FirstContact': spread([v for _, _, v in travelled]),
        'clock2InContact': spread([v for _, r, v in physical if not (r['ms'].get('effect') or 0) > 0]),
        'approachTravel': spread([r['ms']['effect'] for _, r, _ in travelled]),
        'acknowledgement': spread([r['tickEndAt'] - r['inputAt'] if r.get('linked') else acknowledged(r['ms'])
                                   for _, r in response]),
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
                       ('clock 2: input to drawn physical change (approach included)', 'clock2PhysicalEffect')):
        lines += ['  ' + title, *(line(name, row) for name, row in report[key].items())]
        if key == 'clock1ToolResponse' and report['clock1Dwells']:
            lines.append(f"    {DWELL}: n {report['clock1Dwells']}, no tool response to draw, charged to clock 2")
        if key == 'clock2PhysicalEffect':
            lines += [line('first contact', report['clock2FirstContact']), line('already in contact', report['clock2InContact'])]
    lines += ['  included stages, measured separately', line('approach travel', report['approachTravel']),
              line('acknowledgement (applying tick end)', report['acknowledgement']), line('effect tick to draw', report['effectTickToDraw']),
              '  outcome of every input']
    for row in report['outcomes']:
        lines.append(f"    {row['n']:>4} {row['kind']} {row['outcome']}" +
                     ('' if row['reason'] is None else f": {row['reason']} (seq {row['seq']}, {str(row['episode'])[-8:]})"))
    return '\n'.join(lines)


def active_text(active):
    """The same full-precision values as --stages, in readable groups."""
    if not active:
        return '  active windows NOT MEASURED'
    lines = []
    for title, keys in (
        ('sliding 10 s', ('activeSeconds', 'ticksPerSecond', 'completedFps', 'worst', 'worstP95', 'inputWindows')),
        ('admission', ('inputAdmission',)),
        ('missed deadlines', ('tickOver25Ms', 'gpuGapsOverOneFrame', 'toolAtLeast100Ms', 'physicalAtLeast100Ms')),
        ('completed frames', ('activeFrames', 'staleFrames', 'staleWall', 'wallsCompared', 'olderDeliveredWall',
                              'deliveredCompared', 'unknownFieldAge', 'reducedFrames')),
        ('input evidence', ('activeInputs', 'groupedCommands', 'untimedInputs', 'commands', 'lostCommands',
                            'unexplainedCommands', 'unlinkedResponses', 'inputComplete')),
        ('coverage', ('coverage', 'complete', 'fencesComplete', 'softFallbacks', 'engineWalls', 'wallBuilds', 'localWalls', 'fallbacks')),
        ('qualification', ('gates', 'breaches', 'endurance', 'indicative')),
    ):
        lines.append('  ' + title + ' ' + json.dumps({k: active.get(k) for k in keys}))
    for name, values in active['byActivity'].items():
        lines.append(f'  activity {name} (ms) ' + json.dumps(values))
    for i, case in enumerate(active['perCase'], 1):
        lines.append(f'  case {i} ' + json.dumps({k: v for k, v in case.items() if k != 'thirds'}))
        for part, row in zip(('early', 'middle', 'late'), case.get('thirds', [])):
            lines.append(f'    {part} ' + json.dumps(row))
    lines.append('  physical footprint ' + json.dumps(active['footprint']))
    return '\n'.join(lines)


def stages(root, summary, trace):
    """Delivery stages and two linked clocks by activity."""
    delivery = summary.get('firstDelivery') or {'rows': []}
    commands = {(e['episodeId'], c['seq']): c for e in trace.get('latency', {}).get('episodes', []) for c in e['commands']}
    inputs = trace.get('inputs', [])
    table = stage_table(delivery['rows'], commands)
    at_tissue = [r['ms']['total'] for r in delivery['rows']
                 if input_class(r, commands.get((r['episode'], r['seq']))) in ('cut, already in contact', 'tool motion, in contact')]
    latency = {name: [i.get(key) for i in inputs if i.get(cls) == 'applied'] for name, cls, key in (
        ('a4AllInputs', 'firstVisibleClassification', 'firstVisibleMs'), ('toolMotionDrawn', 'classification', 'ms'),
        ('fieldOrCard', 'fieldOrCardClassification', 'fieldOrCardMs'), ('engineResponse', 'responseClassification', 'responseMs'))}
    latency['a4AtTissue'] = at_tissue
    # Each clock chooses its own first fenced response to one event on one hand.
    links = summary.get('responseLinks', [])
    winners = {'tool': [], 'physical': []}
    by_command = {(r['episode'], r['seq']): r for r in delivery['rows']}
    for link in links:
        if not link.get('linked'):
            continue
        row = by_command.get((link['episode'], link['seq']), {})
        effect = link.get('effect')
        kind = 'cut' if effect == 'removal' else row.get('kind', 'move')
        winners[link['kind']].append(dict(link, kind=kind, ms={**row.get('ms', {}), 'total': link['ms'],
            'effect': link['effectAt'] - link['tickEndAt'], 'effectToFence': link['fenceAt'] - link['effectAt']}))
    return {'classes': table, 'content': content_staleness(trace), 'staleClasses': stale_classes(trace),
            'activeWindows': summary.get('activeWindows'), 'responseLinks': links, 'machine': summary.get('machine'),
            'unmatched': unmatched_inputs(inputs, commands),
            'clocks': clock_report(winners['tool'], winners['physical'], commands, inputs),
            'latency': {k: {'n': len(v), 'p50': rank(v, .5), 'p95': rank(v, .95), 'p99': rank(v, .99)}
                                          for k, v in latency.items()}}


def recording_overhead(root, recorded):
    """Compare two receipts only when recording is the declared change to the same programme."""
    def read(path):
        with (path / 'live.json').open(encoding='utf-8') as stream:
            return json.load(stream)['sandboxSession']

    unrecorded, recording = read(root), read(recorded)
    identity = ('size', 'requestedS', 'seed', 'operation', 'placesFrom', 'mixed', 'referencePaths', 'nativeRecording',
                'retractor', 'target', 'cross', 'resting')
    capture = recording.get('recording') or {}
    if (unrecorded.get('record') is not False or not recording.get('record')
            or unrecorded.get('recording') or capture.get('failures') != 0
            or not finite(capture.get('frames')) or capture['frames'] < 2
            or not finite(capture.get('seconds')) or capture['seconds'] <= 0
            or (unrecorded.get('programme') or {}).get('requestedSteps') != (recording.get('programme') or {}).get('requestedSteps')
            or len(unrecorded.get('caseSpans', [])) != len(recording.get('caseSpans', []))
            or not all(s.get('completed') for s in (unrecorded, recording))
            or any(unrecorded.get(k) != recording.get(k) for k in identity)):
        return NOT_MEASURED
    result = {'capture': capture}
    for label, path, session in [('off', root, unrecorded), ('on', recorded, recording)]:
        a = recalculate(path, '--windows').get('activeWindows') or {}
        metrics = (a.get('byActivity') or {}).get('all', {})
        if not a.get('complete') or not a.get('fencesComplete'):
            return NOT_MEASURED
        result[label] = {'directory': str(path), 'loadAndSwap': [session.get('environmentStart'), session.get('environmentEnd')],
                         'activeSeconds': a.get('activeSeconds'), 'samples': {k: v.get('n') for k, v in metrics.items()},
                         'values': {'minFps': (a.get('completedFps') or {}).get('min'),
                                    'minHz': (a.get('ticksPerSecond') or {}).get('min'),
                                    'peakMiB': (a.get('footprint') or {}).get('peakMiB'),
                                    **{k: (metrics.get(k) or {}).get('p95') for k in ('tickMs', 'toolMs', 'physicalMs')}}}
    result['onMinusOff'] = {k: v - off if finite(v) and finite(off) else None
                            for k, v in result['on']['values'].items() for off in [result['off']['values'][k]]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', type=Path, nargs='*', metavar='RUN_DIR')
    parser.add_argument('--footprints', type=int, nargs='+', metavar='PID', help='sample macOS physical footprint and peak')
    parser.add_argument('--stages', action='store_true', help='add the A11 delivery stage table by input class')
    parser.add_argument('--clocks', action='store_true',
                        help='print the two latency clocks by activity and the outcome of every input as text')
    parser.add_argument('--recorded', type=Path, help='paired recording-on run to contrast with one recording-off directory')
    args = parser.parse_args()
    if args.footprints:
        print(json.dumps(footprints(args.footprints)))
        return
    if not args.directories:
        parser.error('specify one or more run directories')
    if args.recorded and len(args.directories) != 1:
        parser.error('--recorded requires one recording-off directory')
    try:
        results = []
        for path in args.directories:
            if not args.stages and not args.clocks:
                results.append(summarize(path))
                continue
            summary = recalculate(path, '--budget')
            trace = read_trace(path)
            report = stages(path, summary, trace)
            if args.clocks:
                print(clock_text(path, report['clocks']))
                print(active_text(report['activeWindows']))
                print('  load and swap', json.dumps(report['machine']))
                print('  presentation and worst display gap: NOT MEASURED')
            else:
                result = summarize(path, report.pop('activeWindows') or {}, trace)
                results.append(dict(result, stages=report))
            del trace
        overhead = recording_overhead(args.directories[0], args.recorded) if args.recorded else NOT_MEASURED
        if args.clocks:
            print('  recording overhead', json.dumps(overhead))
        else:
            if args.recorded:
                results[0]['recordingOverhead'] = overhead
            print(json.dumps(results, indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
