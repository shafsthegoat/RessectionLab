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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', type=Path, nargs='+', metavar='RUN_DIR')
    args = parser.parse_args()
    try:
        print(json.dumps([summarize(path) for path in args.directories], indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
