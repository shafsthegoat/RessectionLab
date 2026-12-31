"""Compare the pose and surface in each completed frame of a hidden native run.

Retain the original response links, poll schedule and clocks. All differences
below are on the page's monotonic clock, including the failed fence polls.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math

from scripts.native_session_budget import finite, rank


def _revision(x):
    return type(x) is int and x >= 0


def pose_delivery(trace, episode_id, expected):
    """Compare every accepted pose with the native tick sequence, including
    both ends. A full UNIT can bridge a missing pose without an overflow.
    """
    loops = trace.get('loops') or []
    if not _revision(expected) or not expected or loops.count(episode_id) != 1 or 'poses' not in trace:
        return None
    loop = loops.index(episode_id)
    revisions = [p[2] for p in trace['poses'] if p[1] == loop]
    if not all(_revision(q) and 0 < q <= expected for q in revisions):
        raise ValueError('Invalid accepted pose revision')
    missing = expected-len(set(revisions))
    jumps = [(a, b) for a, b in zip([0, *revisions], [*revisions, expected+1]) if b != a+1]
    return dict(expected=expected, received=len(revisions), missing=missing,
                discontinuities=len(jumps), first=jumps[0] if jumps else None, complete=not jumps)


def agreement(episodes, *, intact_start=False):
    """A waiting pair can be coherent. An independent pose can lack a sampled unit.

    In the latter case prove that the installed field covers the dependency
    on the wire, and compare its wall against the publisher at that field.
    """
    counts = Counter(dict(completed=0, paired=0, independent=0, beforeFirstCut=0,
                          declared=0, poseAheadOfField=0,
                          olderWall=0, newerWall=0, olderGeometry=0, unknown=0, mismatched=0))
    examples = {}
    for episode in episodes:
        batches = [b for b in [*episode['native'], episode.get('tail')] if b]
        walls = {r['revision']: r['wallRevision'] for batch in batches for r in batch['frames']
                 if not r.get('control') and _revision(r.get('wallRevision'))}
        # Only a contiguous, removal-free prefix with no wall drawn yet can
        # explain an absent wall on an initially intact head.
        intact = 0
        for batch in batches:
            for tick in batch['ticks']:
                if (tick['revision'] == intact + 1 and tick.get('rightRemoved') == 0
                        and tick.get('leftRemoved') == 0):
                    intact += 1
        seen_wall = False
        for frame in episode['completed']:
            counts['completed'] += 1
            pose, wall, required = (frame.get(k) for k in ('poseRevision', 'wallRevision', 'requiredGeometry'))
            field = frame.get('contentRevision')
            if not _revision(field):
                field = frame.get('fieldRevision')
            if _revision(required) and required > 0:
                counts['declared'] += 1
            if _revision(pose) and _revision(field) and pose > field:
                counts['poseAheadOfField'] += 1
            expected = walls.get(pose)
            independent = expected is None and _revision(pose) and _revision(field) and _revision(required)
            if independent and 0 < required <= field <= pose:
                expected = walls.get(field)
            seen_wall |= _revision(wall)
            problems = []
            if _revision(required) and _revision(field) and required > field:
                problems.append('olderGeometry')
            if _revision(wall) and _revision(expected) and wall != expected:
                problems.append('olderWall' if wall < expected else 'newerWall')
            if _revision(wall) and _revision(pose) and wall > pose and 'newerWall' not in problems:
                problems.append('newerWall')
            if problems:
                counts['mismatched'] += 1
                counts.update(problems)
            elif intact_start and not seen_wall and wall is None and _revision(pose) and 0 < pose <= intact:
                counts['beforeFirstCut'] += 1
            elif not _revision(wall) or expected is None or (_revision(required) and not _revision(field)):
                counts['unknown'] += 1
                problems.append('unknown')
            else:
                counts['paired'] += 1
                counts['independent'] += int(independent)
            for reason in problems:
                examples.setdefault(reason, dict(episode=episode['episodeId'], serial=frame['serial'],
                    pose=pose, field=field, requiredGeometry=required, wall=wall, expectedWall=expected))
    return {**counts, 'examples': examples}


def fence_bounds(frame, timing):
    """Last failed check to completion is an upper bound, never a poll correction."""
    sent, flushed, done = frame.get('at'), timing.get('fenceSubmittedAt'), frame.get('fenceAt')
    checks = timing.get('checks') or {}
    first, last = checks.get('firstAt'), checks.get('lastTimeoutAt')
    if (timing.get('serial') != frame.get('serial') or timing.get('completionAt') != done
            or not all(map(finite, (sent, flushed, first, done))) or not sent <= flushed <= first <= done
            or type(checks.get('count')) is not int or checks['count'] < 1
            or (checks['count'] == 1 and last is not None)
            or (checks['count'] > 1 and (not finite(last) or not first <= last <= done))):
        return {}
    split = flushed if last is None else last
    return dict(beforeFlush=flushed-sent, flushToPoll=done-flushed, firstCheck=first-flushed,
                unsignalled=split-flushed, pollUpper=done-split)


def _stats(rows):
    result = {}
    for name in sorted({k for row in rows for k in row}):
        values = [r[name] for r in rows if finite(r.get(name))]
        if values:
            result[name] = dict(n=len(values), mean=round(math.fsum(values)/len(values), 3),
                                p95=round(rank(values, .95), 3), maximum=round(max(values), 3))
    return result


def delivery_times(link, stamps, offset):
    """Split the actual winning link, through the publication it drew.

    This includes any wait for a later visible pose or field. A negative
    pipe interval can arise from clock alignment. Retain the signed value.
    """
    if not stamps or not finite(offset):
        return {}
    if any(stamps.get(k) != link.get(k) or not finite(stamps.get(k))
           for k in ('inputAt', 'frameStartedAt', 'submittedAt', 'fenceAt')):
        return {}
    field = link['effect'] in ('removal', 'liquid', 'heat')
    source = stamps.get('field' if field else 'drawnPose') or {}
    ready = stamps.get('fieldAppliedAt' if field else 'poseAdmittedAt')
    sent, main, page = (source.get(k) for k in ('publishedEpochMs', 'mainReceivedEpochMs', 'rendererAt'))
    if not all(map(finite, (sent, main, page, ready, link.get('effectAt')))):
        return {}
    return dict(effectToDrawnPublication=sent-offset-link['effectAt'], pipe=main-sent,
                relay=page-(main-offset), pageToReady=ready-page,
                readyToStart=link['frameStartedAt']-ready)


def display_report(summary, trace, session, *, intact_start=False):
    latency = trace['latency']
    timing = {(row['serial'], row['completionAt']): row for row in latency.get('frameTiming', [])
              if 'completionAt' in row}
    elapsed = defaultdict(list)
    for row in latency.get('frameTiming', []):
        if finite(row.get('gpuMs')):
            elapsed[row['serial']].append(row['gpuMs'])
    probes, ready, installs, workers = {}, {}, defaultdict(list), defaultdict(list)
    for stage in latency['stages']:
        key = (stage.get('episodeId'), stage.get('revision'))
        if stage['stage'] == 'depth-ray':
            probes[key[0], stage.get('serial')] = stage
        elif stage['stage'] == 'native-content-ready':
            ready[key] = stage
        elif stage['stage'] == 'viewer-install':
            installs[key].append(stage)
        elif stage['stage'] == 'native-pose-ready':
            workers[key].append(stage)
    ends = {e['episodeId']: e.get('summary') or {} for e in session['ends']}
    coverage, measurements, triggers, fields, by_frame = [], {}, Counter(), {}, {}
    commands, counts, answers, readings = {}, Counter(), {}, Counter()
    offsets = {e['episodeId']: e['clock']['offset']
               for e in summary.get('activeWindows', {}).get('coverage', []) if e['clock'].get('valid')}
    for ep in latency['episodes']:
        eid = ep['episodeId']
        end = ends.get(eid, {})
        coverage.append({k: end.get(k) for k in ('poseLaneVersion', 'poseRows', 'poseOverflows',
                         'poseResyncs', 'unitWindow', 'unitRateHz', 'extraRemovalCredits', 'wallRefusals')})
        if end.get('poseLaneVersion') == 1:
            coverage[-1]['delivery'] = pose_delivery(trace, eid, end.get('ticks'))
        commands.update({(eid, c['seq']): c['kind'] for c in ep['commands']})
        for kind, source in (('tool', 'drawnTool'), ('physical', 'firstVisible')):
            for r in ep.get(source, []):
                key = (eid, kind, r['seq'], r['effect'], r['revision'], r['frameSerial'])
                answers[key] = (r.get('timing') or {}).get('stamps')
        for frame in ep['completed']:
            serial = frame['serial']
            key = (eid, serial)
            row = timing.get((serial, frame.get('fenceAt')), {})
            ms = fence_bounds(frame, row)
            if ms:
                counts['pollDuringInstall' if row.get('duringInstall') else 'scheduledPoll'] += 1
                if row['checks']['count'] == 1:
                    counts['firstHit'] += 1
            if frame.get('gpuTimingSupported') is True:
                counts['timerSupported'] += 1
                if len(elapsed[serial]) == 1:
                    ms['gpuElapsed'] = elapsed[serial][0]
            probe = probes.get(key)
            if probe and probe.get('revision') == frame.get('poseRevision'):
                readings[probe.get('family') or 'unlabelled'] += 1
                ms['depth'] = probe['ms']
                if finite(row.get('fenceSubmittedAt')):
                    ms['depthBeforeFlush'] = max(0, min(probe['at']+probe['ms'], row['fenceSubmittedAt'])
                                                   - max(probe['at'], frame['at']))
            else:
                readings['unmatched'] += 1
            measurements[key] = ms
            triggers[frame.get('trigger') or 'unknown'] += 1
            by_frame[key] = frame
            field = frame.get('contentRevision')
            if not _revision(field):
                field = frame.get('fieldRevision')
            fields[key] = (eid, field)
    details = {(r['episode'], r['seq'], r['effectTick'], r['frameSerial']): r
               for r in summary['firstDelivery']['rows']}
    slow, scheduling = defaultdict(list), defaultdict(Counter)
    for link in summary['responseLinks']:
        if not link['linked'] or link['ms'] < 100:
            continue
        eid, serial = link['episode'], link['frameSerial']
        key = (eid, serial)
        frame = by_frame.get(key)
        if frame is None or frame.get('fenceAt') != link['fenceAt']:
            continue
        ms = measurements[key].copy()
        answer = (eid, link['kind'], link['seq'], link['effect'], link['effectTick'], serial)
        ms.update(delivery_times(link, answers.get(answer), offsets.get(eid)))
        detail = details.get((eid, link['seq'], link['effectTick'], serial))
        if detail:
            ms['offScreenFrames'] = detail.get('offScreenFrames')
        stamp = ready.get(fields[key])
        start = frame['frameStartedAt']
        if stamp:
            ms['contentToFrame'] = max(0, start-stamp['at'])
            if stamp.get('gpuBusy'):
                prior = by_frame.get((eid, stamp.get('serial')))
                if prior and stamp['at'] <= prior['fenceAt'] <= start:
                    ms['priorFenceWhenReady'] = prior['fenceAt'] - stamp['at']
                    ms['priorFenceToDraw'] = start - prior['fenceAt']
        applied = (detail or {}).get('ms', {}).get('readyToFrame')
        # Only FIELD responses measure from application. For a POSE the
        # anchor is admission of the hand, unrelated to the field install.
        if link['effect'] in ('removal', 'heat', 'liquid') and finite(applied):
            at = start-applied
            install = next((s for s in installs[fields[key]] if at <= s['at'] <= frame['at']), None)
            if install:
                before = min(install['at'], start)
                after = min(install['at']+install['ms'], start)
                ms.update(applyToInstall=before-at, installBeforeDraw=after-before, preparedToDraw=start-after)
                # Worker clocks nest in application-to-draw. An asynchronous
                # reply can arrive late even when the work itself was short.
                worker = next((s for s in workers[fields[key]]
                               if at <= s['at'] <= s['at']+s['ms'] <= frame['at']), None)
                if worker:
                    ms.update(poseReady=worker['ms'], poseWork=worker.get('workerMs'))
        kind = link['kind']
        split = ('exchange or placement' if commands.get((eid, link['seq'])) in ('place', 'exchange')
                 else 'ordinary') if kind == 'tool' else link['effect']
        for group in (kind, f'{kind}: {split}'):
            slow[group].append(ms)
            schedule = scheduling[group]
            schedule[frame.get('trigger') or 'unknown'] += 1
            if stamp:
                if stamp.get('gpuBusy'):
                    schedule['busyWhenReady'] += 1
                if stamp['at'] >= start:
                    schedule['readyDuringDraw'] += 1
    return dict(episodes=coverage, agreement=agreement(latency['episodes'], intact_start=intact_start),
                checks=dict(counts), depthReadouts=dict(readings),
                triggers=dict(triggers), allFrames=_stats(measurements.values()),
                slow={k: dict(n=len(rows), schedule=dict(scheduling[k]), times=_stats(rows))
                      for k, rows in slow.items()})
