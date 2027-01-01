"""Measure the renderer main thread of a hidden P1 --trace-page receipt.

One scheduler timeline, on the page's monotonic clock. Include the time in
unlabelled Chromium tasks. Never count a worker round trip as page work,
or sum nested callbacks. This diagnostic does not adjust the latency meter.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import groupby
import json
import math
from pathlib import Path
from statistics import fmean

from scripts import native_session_budget as budget

# Highest priority first. A successful poll can enter another render. A
# checkpoint can also be inside install, nested in synchronous preparation.
NAMES = {'depth-ray': 'depth', 'page-draw': 'draw', 'page-after-flush': 'afterFlush',
         'page-fence': 'fence', 'viewer-install': 'install', 'page-prepare': 'prepare',
         'page-apply': 'apply', 'page-handler': 'handler'}
ORDER = [*NAMES.values(), 'other']
TICK = 25.


def trace_events(path):
    """Stream the export, even if a producer emits many events per line."""
    decode = json.JSONDecoder().raw_decode
    with path.open(encoding='utf-8') as f:
        buf = f.read(1 << 20)
        if '"traceEvents"' not in buf:
            raise ValueError('Missing Chromium traceEvents')
        buf = buf[buf.index('[', buf.index('"traceEvents"'))+1:]
        while True:
            i = 0
            while i < len(buf):
                if buf[i] in ' \t\n\r,':
                    i += 1
                    continue
                if buf[i] == ']':
                    return
                try:
                    event, i = decode(buf, i)
                except json.JSONDecodeError:
                    break
                yield event
            block = f.read(1 << 20)
            if not block or len(buf)-i > (16 << 20):
                raise ValueError('Incomplete Chromium trace')
            buf = buf[i:] + block


def scheduler(root):
    """Use marks in the target process and thread. Missing end marks fail closed."""
    clock = json.loads((root/'page-clock.json').read_text())
    marks = {clock[k]['name']: clock[k]['at'] for k in ('start', 'end')}
    stamps, tasks, names = {}, defaultdict(list), {}
    for e in trace_events(root/'page-trace.json'):
        if e['pid'] != clock['pid']:
            continue
        tid, name = e['tid'], e['name']
        if name == 'thread_name':
            names[tid] = e['args']['name']
        if name in marks:
            stamps[name] = (tid, e['ts']/1000)
        if name in ('RunTask', 'ThreadControllerImpl::RunTask') and e['ph'] == 'X' and e['dur'] > 0:
            tasks[tid].append((e['ts']/1000, (e['ts']+e['dur'])/1000))
    if stamps.keys() != marks.keys() or len({v[0] for v in stamps.values()}) != 1:
        raise ValueError('Missing or mismatched page clock anchors. Check trace buffer usage')
    thread = next(iter(stamps.values()))[0]
    shifts = [stamp-marks[k] for k, (_, stamp) in stamps.items()]
    error = max(shifts)-min(shifts)
    if names.get(thread) != 'CrRendererMain' or not tasks[thread] or error > 1:
        raise ValueError(f'Invalid page scheduler clock or thread ({names.get(thread)}, {len(tasks[thread])}, {error})')
    shift = fmean(shifts)
    return ([(a-shift, b-shift, 'other') for a, b in tasks[thread]],
            dict(clock, tid=thread, name=names[thread], tasks=len(tasks[thread]), anchorDifferenceMs=error))


class Timeline:
    """Disjoint intervals. Half-open bounds make back-to-back events unambiguous."""
    def __init__(self, spans):
        edges = []
        for a, b, name in spans:
            if b < a or not all(map(math.isfinite, (a, b))):
                raise ValueError(f'Invalid {name} span')
            if b > a:
                edges.append((a, name, 1))
                edges.append((b, name, -1))
        self.starts, self.tasks = [], []
        active = Counter()
        for at, changes in groupby(sorted(edges), key=lambda row: row[0]):
            for _, name, delta in changes:
                active[name] += delta
            key = next((key for key in ORDER if active[key]), 'idle')
            if not self.tasks or self.tasks[-1] != key:
                self.tasks.append(key)
                self.starts.append(at)

    def task(self, at):
        index = bisect_right(self.starts, at)-1
        return self.tasks[index] if index >= 0 else 'idle'

    def parts(self, a, b):
        i = bisect_right(self.starts, a)
        while a < b:
            end = min(b, self.starts[i]) if i < len(self.starts) else b
            yield a, end, self.tasks[i-1] if i else 'idle'
            a = end
            i += 1

    def times(self, a, b):
        total = Counter()
        for start, end, name in self.parts(a, b):
            total[name] += end-start
        return total

    def busy(self, at):
        return TICK - self.times(at, at + TICK)['idle']


def mean(values):
    rows = [v for v in values if v is not None]
    return round(fmean(rows), 4) if rows else None


def times_summary(rows, key):
    totals = Counter()
    for r in rows:
        totals.update(r[key])
    return {name: round(v/len(rows), 4) for name, v in totals.most_common()}


def stats(rows):
    n = len(rows)
    if not n:
        return {'n': 0}
    return dict(n=n, byTask=dict(Counter(r['atPost'] for r in rows)),
                ambiguous=sum(r['uncertain'] for r in rows),
                meanBusyMs=mean(r['busy'] for r in rows),
                busyShare=round(fmean(r['busy'] for r in rows)/TICK, 5),
                meanRelayMs=mean(r['handler']-r['post'] for r in rows),
                meanMainQueueMs=mean(r['queue'] for r in rows),
                meanSendMs=mean(r['send'] for r in rows),
                meanWorkDuringRelayMs=times_summary(rows, 'relay'))


def probe_summary(samples):
    groups = defaultdict(list)
    for s in samples:
        if s['stage'] == 'page-probe':
            groups[s['family'], s['probePath']].append(s)
    return sorted([dict(mesh=mesh, path=path, n=len(rows), ms=round(math.fsum(v['ms'] for v in rows), 3),
                        meanTriangles=mean(v['candidates'] for v in rows), hits=sum(v['rows'] for v in rows))
                   for (mesh, path), rows in groups.items()], key=lambda r: -r['ms'])


def messages(latency, clocks, timeline):
    """Join by episode, transport kind and sequence. Poses in a unit are not extra messages."""
    handlers = {(s['episodeId'], s['family'], s['revision']): s for s in latency['stages']
                if s['stage'] == 'page-handler'}
    joined, unmatched = {}, Counter()
    for row in latency['relay']:
        kind, eid, revision = row['kind'], row['episodeId'], row['revision']
        key = (eid, kind, revision)
        s = handlers.pop(key, None)
        if not s or eid not in clocks:
            unmatched[kind] += 1
            continue
        post = row['at']-clocks[eid]['offset']
        enter = s['at']
        uncertainty = clocks[eid]['maxErrorMs']
        # Tiny negative differences at this boundary are preserved.
        if enter < post-uncertainty-.2:
            raise ValueError(f'Handler before post outside clock bounds {key} ({enter-post})')
        parts = list(timeline.parts(post, enter))
        joined[key] = dict(episode=eid, revision=revision, kind=kind, post=post,
                           send=row['sendMs'], queue=row['queueMs'], receivedEpochMs=row['at']-row['queueMs'],
                           handler=enter, end=enter+s['ms'], atPost=timeline.task(post),
                           uncertain=len(list(timeline.parts(post-uncertainty, post+uncertainty))) > 1,
                           busy=timeline.busy(post), relay=timeline.times(post, enter), work=parts)
    return joined, dict(mainOnly=dict(unmatched), pageOnly=dict(Counter(k[1] for k in handlers)))


def frame_checks(latency, timeline):
    checks = {}
    for r in latency['frameTiming']:
        stamps = r.get('checks') or {}
        if not stamps.get('count') or not stamps.get('firstAt'):
            continue
        start, end = r['fenceSubmittedAt'], stamps['firstAt']
        checks[r['serial'], r['completionAt']] = dict(
            serial=r['serial'], flush=start, first=end, complete=r['completionAt'],
            blocking=timeline.times(start, end), work=list(timeline.parts(start, end)),
            atFour=timeline.task(start+4) if end >= start+4 else 'alreadyPolled')
    return checks


def fence_summary(rows):
    if not rows:
        return {'n': 0}
    return dict(n=len(rows), meanFirstCheckMs=mean(r['first']-r['flush'] for r in rows),
                meanCompletionMs=mean(r['complete']-r['flush'] for r in rows),
                atFour=dict(Counter(r['atFour'] for r in rows)),
                meanUntilFirstCheckMs=times_summary(rows, 'blocking'))


def linked_responses(summary, latency, units, checks, timeline):
    """Use the publication of the measured answer. A later pose may share the same drawn frame."""
    answers, commands = {}, {}
    for e in latency['episodes']:
        eid = e['episodeId']
        commands.update({(eid, c['seq']): c['kind'] for c in e['commands']})
        for kind, name in (('tool', 'drawnTool'), ('physical', 'firstVisible')):
            for row in e[name]:
                answers[eid, kind, row['seq'], row['effect'], row['revision'], row['frameSerial']] = row.get('timing')
    result = defaultdict(list)
    unjoined = Counter()
    for r in summary['responseLinks']:
        if not r['linked']:
            continue
        eid, seq, serial = r['episode'], r['seq'], r['frameSerial']
        label = r['kind']
        if label == 'tool':
            label = 'exchange or placement' if commands.get((eid, seq)) in ('place', 'exchange') else 'ordinary'
        group = label + (' slow' if r['ms'] >= 100 else ' fast')
        timing = answers.get((eid, r['kind'], seq, r['effect'], r['effectTick'], serial)) or {}
        stamps = timing.get('stamps') or {}
        is_field = r['effect'] in ('removal', 'liquid', 'heat')
        source = stamps.get('field' if is_field else 'drawnPose') or {}
        revision = timing.get('fieldRevision' if is_field else 'poseRevision')
        match = [m for kind in ('unit', 'field' if is_field else 'pose')
                 if (m := units.get((eid, kind, revision))) and source.get('mainReceivedEpochMs') == m['receivedEpochMs']]
        if len(match) != 1 or any(stamps.get(k) != r[k] for k in ('inputAt', 'frameStartedAt', 'submittedAt', 'fenceAt')):
            unjoined[group] += 1
            continue
        frame = checks.get((serial, r['fenceAt']))
        duty = timeline.busy(r['tickStartAt'])
        result[group].append((match[0], frame, duty, seq, r['effect'], r['ms']))
    groups = {}
    for name, rows in result.items():
        group = stats([m for m, *_ in rows])
        group['fromTickStartMs'] = mean(row[2] for row in rows)
        group['fence'] = fence_summary([r[1] for r in rows if r[1]])
        group['links'] = [dict(episode=m['episode'], seq=seq, effect=effect, ms=ms, kind=m['kind'], revision=m['revision'],
                               serial=f['serial'] if f else None, busyFromTickMs=duty) for m, f, duty, seq, effect, ms in rows]
        groups[name] = group
    return groups, dict(unjoined)


def report(root):
    task_spans, info = scheduler(root)
    summary = budget.recalculate(root, '--budget')
    windows = summary['activeWindows']
    clocks = {e['episodeId']: e['clock'] for e in windows['coverage'] if e['clock'].get('valid')}
    latency = budget.read_trace(root, full_ticks=True, page_work=True)['latency']
    named = [(s['at'], s['at']+s['ms'], NAMES[s['stage']]) for s in latency['stages'] if s['stage'] in NAMES]
    if not named or not clocks:
        raise ValueError('Page spans and aligned main/page clocks are required')
    timeline = Timeline(task_spans+named)
    units, missing = messages(latency, clocks, timeline)
    if not units:
        raise ValueError('No measured page messages')
    checks = frame_checks(latency, timeline)
    groups, unlinked = linked_responses(summary, latency, units, checks, timeline)
    active = budget.in_spans(windows['spans'])
    measured = [u for u in units.values() if active(u['post']) and u['kind'] == 'unit']
    if not measured:
        raise ValueError('No active unit deliveries')
    first = info['start']['at']
    final = info['end']['at']
    if any(not first <= r['post'] <= r['handler'] + clocks[r['episode']]['maxErrorMs'] + .2 <= final for r in measured):
        raise ValueError('Active posts outside traced interval')
    ticks = []
    for a, b in windows['spans']:
        for n in range(math.floor((b-a)/TICK)):
            at = a + n*TICK
            ticks.append(timeline.times(at, at + TICK))
    costs = times_summary([dict(slice=t) for t in ticks], 'slice')
    return dict(page=info, machine=summary.get('machine'), activeTicks=len(ticks),
                meanTickMs=costs, activeBusyShare=round(1-costs.get('idle', 0)/TICK, 5),
                units=stats(measured), missing=missing, responses=groups, unjoined=unlinked,
                fences=fence_summary([r for r in checks.values() if active(r['flush'])]),
                rays=probe_summary(latency['stages']), messages=list(units.values()), frames=list(checks.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.directory), allow_nan=False, separators=(',', ':')))
