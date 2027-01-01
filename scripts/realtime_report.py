"""Read a fixed H1 or P1 receipt using the same clocks and active windows as Sandbox."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from scripts import native_session_budget as budget, realtime_arrivals as arrivals
from scripts.realtime_display import display_report
from scripts.realtime_workloads import H1_PACKAGE, P1_PACKAGE

FAMILIES = ('soft', 'contact', 'cutting', 'thermal', 'fluid', 'grasp', 'publish', 'hands', 'attach',
            'materialGrid', 'rigid', 'stay', 'readLateMs')


def scalp_budget(hz, p95, fps, debt):
    """Only the four scalp execution limits, independent of the two response clocks."""
    def bounded(value, lo, hi=math.inf):
        return lo <= value <= hi if budget.finite(value) else None

    low, high = (hz or {}).get('min'), (hz or {}).get('max')
    return dict(tickRate=39.6 <= low <= high <= 40.4 if budget.finite(low) and budget.finite(high) else None,
                tickP95=bounded(p95, 0, 25), completedFps=bounded((fps or {}).get('min'), 30),
                backlog=bounded(debt, 0, 4))


def prepared_operation(session):
    """Keep a timed attempt separate from a completed operation of five holds."""
    steps = session.get('steps', {})
    counts = {key: steps.get(key, {}).get('okCount') for key in 'abcr'}
    completed = (session.get('completed') is True and session.get('compared') is True
                 and session.get('retractor') == 'upright' and session.get('resting') == 5
                 and not session.get('error') and counts == dict(a=1, b=1, c=5, r=5)
                 and all(steps[key].get('ok') is True for key in counts)
                 and (not session.get('recut') or steps.get('k', {}).get('okCount') == 1))
    return dict(complete=completed, holds=counts['c'], releases=counts['r'],
                failures={key: row.get('reasons') for key, row in steps.items() if row.get('failCount')})


def costs(ticks):
    """Exclusive sums. The raw cutting clock includes the heat pass."""
    totals = dict.fromkeys(FAMILIES, 0.)
    ms = math.fsum(t['tickMs'] for t in ticks)
    for t in ticks:
        if 'admissionBlocked' not in t or 'behindTicks' not in t:
            raise ValueError('Missing tick-level admission trace. Rebuild the native extension.')
        row = {k: t.get(k, 0.) for k in FAMILIES}
        row['thermal'] = t.get('thermalMs', 0.)
        row['cutting'] -= row['thermal']
        if min(row.values()) < -1e-6 or not math.isclose(sum(row.values()), t['tickMs'], rel_tol=.05, abs_tol=1e-6):
            raise ValueError(f"Family clocks do not cover tick {t['revision']}")
        for key, value in row.items():
            totals[key] += value
    order = sorted(totals, key=totals.get, reverse=True)
    return dict(n=len(ticks), totalMs=ms, sharesPct={k: round(totals[k]*100/ms, 3) for k in order} if ms else {},
                meanMs={k: round(totals[k]/len(ticks), 4) for k in order} if ticks else {})


def soft_activity(ticks):
    """Counts in solver reports are sums across regions. Topology is already in soft time."""
    if not ticks:
        return {'n': 0}
    missing = set()
    required = {'softElements', 'softContacts', 'softRounds', 'softIterations', 'softRebuilds',
                'softSettleRejected', 'softTopologyMs', 'softColdRestarts', 'softFallbacks'}
    for tick in ticks:
        missing.update(required.difference(tick))
    if missing:
        return {'n': len(ticks), 'missing': sorted(missing)}

    def subset(rows):
        result = costs(rows)
        for label in ('softElements', 'softContacts', 'softRounds', 'softIterations'):
            values = [r[label] for r in rows]
            result[label] = dict(median=budget.rank(values, .5), p95=budget.rank(values, .95),
                                 maximum=max(values, default=None))
        for label in ('softRebuilds', 'softSettleRejected', 'softColdRestarts', 'softFallbacks'):
            result[label] = int(sum(r[label] for r in rows))
        result['softTopologyMeanMs'] = math.fsum(r['softTopologyMs'] for r in rows)/len(rows) if rows else None
        return result
    return dict(n=len(ticks), all=subset(ticks),
                topologyChanged=subset([t for t in ticks if t['softRebuilds']]),
                topologyUnchanged=subset([t for t in ticks if not t['softRebuilds']]))


def _expired_before_control(command, log):
    """An age limit at the same tick boundary as a sample can end it before
    any controlled step. Python mailbox and native sequence IDs can differ.
    Demand the original hand, target, boundary and unique native cancel.
    """
    outcome = command.get('outcome') or {}
    evidence = command.get('responseEvidence') or {}
    target = (evidence.get('motion') or {}).get('target')
    if (command.get('first') or not target or outcome.get('reason') != 'SAMPLE_COMPLETE'
            or type(outcome.get('revision')) is not int):
        return None
    boundary = outcome['revision'] - 1
    goals, expired = [], set()
    for tick, seq, entry in log:
        if tick != boundary:
            continue
        goal = entry.get('goal') or {}
        if (entry.get('command') == 'setGoal' and goal.get('slot') == command['slot']
                and goal.get('pose') == target and goal.get('parameters', {}).get('steeringRevision') == 2):
            goals.append(seq)
        if (entry.get('command') == 'cancelGoal' and entry.get('slot') == command['slot']
                and entry.get('reason') == 'POSE_SAMPLE_EXPIRED'):
            expired.add(entry.get('expiredInputSeq'))
    if len(goals) == 1 and goals[0] in expired:
        return dict(tick=boundary, nativeSeq=goals[0])
    return None


def input_counts(trace, native_logs=None):
    counts = Counter()
    refusals, unexplained = [], []
    missing = []
    for ep in trace['latency']['episodes']:
        for c in ep['commands']:
            effect, outcome = c.get('first') or {}, c.get('outcome') or {}
            evidence = c.get('classificationEvidence') or {}
            reason = effect.get('noEffectReason') or outcome.get('reason') or evidence.get('reason')
            status = effect.get('status') or outcome.get('status') or evidence.get('classification') or 'unknown'
            if 'POSE_SAMPLE_EXPIRED' in str(reason):
                status = 'expired'
            elif (status in ('refused', 'rejected') or evidence.get('classification') == 'refused'
                  or c.get('transport') in ('mailbox-refused', 'safety-blocked')):
                status = 'refused'
                refusals.append(dict(episode=ep['episodeId'], seq=c['seq'], slot=c['slot'], at=c['inputAt'],
                                     kind=c['kind'], reason=reason or c.get('transport') or 'UNKNOWN'))
            counts[status] += 1
            response = c.get('responseEvidence') or {}
            if response.get('classification') == 'unexplained':
                motion = response.get('motion') or {}
                first = (effect.get('acceptedHand') or {}).get('position')
                prior = (motion.get('before') or {}).get('position')
                target = (motion.get('target') or {}).get('position')
                # Keep the meter verdict. A no-cut reason explains material
                # loss only. It cannot prove a requested motion was drawn.
                missing.append(dict(episode=ep['episodeId'], seq=c['seq'], kind=c['kind'],
                    reason=response.get('reason'), firstEffect=effect.get('status'),
                    noRemoval=effect.get('noRemovalReason'), fenced=motion.get('fencedInWindow'),
                    firstGainMm=math.dist(prior, target)-math.dist(first, target) if prior and target and first else None,
                    expiredBeforeControl=_expired_before_control(c, (native_logs or {}).get(ep['episodeId'], []))))
            for field in ('classificationEvidence', 'responseEvidence'):
                result = c.get(field) or {}
                if result.get('classification') == 'unexplained':
                    unexplained.append(dict(episode=ep['episodeId'], seq=c['seq'], slot=c['slot'], at=c['inputAt'],
                                            kind=c['kind'], reason=result.get('reason') or 'UNKNOWN'))
                    break
    return dict(counts=dict(counts), refusals=refusals, rawUnexplained=unexplained, responseMisses=missing)


def linked_stages(summary, trace):
    """Use only timestamps of the winning response, including switches and placements.

    The detailed delivery clocks need the same effect and same frame. Never
    transfer a credit or relay measurement from another frame of the command.
    """
    by_key = {(c['episodeId'], row['seq']): row['kind'] for c in trace['latency']['episodes']
              for row in c['commands']}
    delivery = {(row['episode'], row['seq'], row['effectTick'], row['frameSerial']): row['ms']
                for row in summary['firstDelivery']['rows']}
    groups = {}
    for row in summary['responseLinks']:
        if not row['linked']:
            continue
        key = (row['episode'], row['seq'])
        kind = by_key.get(key)
        clock = row['kind']
        split = ('exchange or placement' if kind in ('place', 'exchange') else 'ordinary') if clock == 'tool' else row['effect']
        detail = delivery.get((*key, row['effectTick'], row['frameSerial']))
        stages = dict(beforeTick=row['tickStartAt']-row['inputAt'], tick=row['tickEndAt']-row['tickStartAt'],
                      travel=row['effectAt']-row['tickEndAt'], toFrame=row['frameStartedAt']-row['effectAt'],
                      submit=row['submittedAt']-row['frameStartedAt'], fence=row['fenceAt']-row['submittedAt'],
                      total=row['ms'])
        if detail:
            for name in ('intent', 'dispatch', 'ipc', 'mailbox', 'publication', 'priorCredit', 'afterCredit', 'pipe', 'relay', 'decode', 'readyToFrame', 'laterField',
                         'laterPose', 'preparedToFrame', 'install', 'worker', 'installedToFrame'):
                if budget.finite(detail.get(name)):
                    stages[name] = detail[name]
        for name in (clock, f'{clock}: {split}'):
            groups.setdefault(name, []).append(stages)
    results = {}
    for name, rows in groups.items():
        late = [s for s in rows if s['total'] >= 100]
        means = {}
        for stage in sorted({key for s in late for key in s}):
            values = [s[stage] for s in late if stage in s]
            means[stage] = dict(n=len(values), meanMs=round(math.fsum(values)/len(values), 3))
        results[name] = dict(n=len(rows), p95=budget.rank([s['total'] for s in rows], .95),
                             slow=len(late), slowStages=means)
    return results


def pen_phases(record, timed):
    """Measure the actual native load during the scripted hold, even if an input expired."""
    phases = record['phases']
    result = {}
    for phase, after in zip(phases, phases[1:] + [record['actions'][-1]]):
        ticks = [t for at, t in timed if phase['at'] <= at < after['at']]
        loaded = [t for t in ticks if t['rightReactionN'] > 0]
        run = longest = 0
        for tick in ticks:
            run = run + 1 if tick['rightReactionN'] > 0 else 0
            longest = max(run, longest)
        result[phase['name']] = dict(n=len(ticks), elapsedMs=after['at'] - phase['at'],
                                    loaded=len(loaded), loadedSimS=len(loaded)/40, consecutiveLoadedTicks=longest,
                                    loadedWorkMs=sum(t['tickMs'] for t in loaded),
                                    loadedP95Ms=budget.rank([t['tickMs'] for t in loaded], .95),
                                    peakN=max((t['rightReactionN'] for t in ticks), default=None),
                                    peakDebt=max((t['behindTicks'] for t in ticks), default=None),
                                    removedTicks=sum(t['rightRemoved'] > 0 for t in ticks))
    return result


def report(directory):
    root = directory / 'meter' if (directory / 'meter').is_dir() else directory
    summary = budget.recalculate(root, '--budget')
    trace = budget.read_trace(root, full_ticks=True)
    windows = summary['activeWindows']
    if not windows or not windows['complete']:
        raise ValueError(f"Missing or incomplete native clock: {windows and windows['coverage']}")
    active = budget.in_spans(windows['spans'])
    offsets = {e['episodeId']: e['clock']['offset'] for e in windows['coverage']}
    timed = []
    for ep in trace['latency']['episodes']:
        for batch in [*ep['native'], ep['tail']]:
            if not batch:
                continue
            start = batch['epochMs'] - offsets[ep['episodeId']]
            timed.extend((at, t) for t in batch['ticks'] if active(at := start + 1000*t['endWall']))
    ticks = [t for _, t in timed]
    if not ticks or len(ticks) != windows['tickMs']['n']:
        raise ValueError('Native timing rows and active window population differ')
    slow = [t for t in ticks if t['tickMs'] > 25]
    top = [t for t in ticks if t['tickMs'] >= windows['tickMs']['p95']]
    stages = budget.stages(root, summary, trace)
    clocks = stages['clocks']
    links = summary['responseLinks']
    names = ('tickMs', 'ticksPerSecond', 'completedFps', 'inputComplete', 'unlinkedResponses', 'staleFrames',
             'staleWall', 'wallsCompared', 'olderDeliveredWall', 'lostCommands', 'unexplainedCommands')
    result = {k: windows[k] for k in names}
    result['inputCoverage'] = {k: windows.get(k) for k in ('activeInputs', 'groupedCommands', 'untimedInputs')}
    # A winning candidate can fail the timestamp or frame join. Retain its
    # evidence for diagnosis without moving it into the linked population.
    result['responseGaps'] = [row for row in links if not row['linked']]
    logs = {}
    for path in (root / 'native').glob('*/recording.json'):
        recording = json.loads(path.read_text())
        if recording.get('episodeId') in offsets:
            logs[recording['episodeId']] = recording.get('log', [])
    result.update(machine=summary['machine'], behindTicks=max(t['behindTicks'] for t in ticks),
                  blockedTicks=sum(bool(t['admissionBlocked']) for t in ticks), slow=costs(slow), tail=costs(top),
                  all=costs(ticks), softOverruns=soft_activity(slow), **input_counts(trace, logs), tool=clocks['clock1ToolResponse'],
                  physical=clocks['clock2PhysicalEffect'], delivery=linked_stages(summary, trace),
                  staleClasses=stages['staleClasses'], admission=windows.get('inputAdmission'))
    if trace['asks']:
        # Its own row: the gate's motion clock still holds these responses.
        result['arrivals'] = arrivals.summary(arrivals.arrivals(trace))
    session = json.loads((root / 'live.json').read_text())['sandboxSession']
    workload = directory / 'workload.json'
    package = json.loads(workload.read_text()).get('package') if workload.is_file() else None
    intact = package == H1_PACKAGE
    result['display'] = display_report(summary, trace, session, intact_start=intact)
    if package == P1_PACKAGE:
        result['operation'] = prepared_operation(session)
        result['complete'] = result['operation']['complete']
    if (root / 'hand-stream.json').exists():
        record = json.loads((root / 'hand-stream.json').read_text())
        phases = record['phases']
        air = [p['at'] for p in phases if p['name'].startswith('approach')]
        free = [link['ms'] for link in links if link['kind']=='tool' and link['linked'] and
                any(start <= link['inputAt'] < start+800 for start in air)]
        result['freeSpace'] = dict(n=len(free), p95=budget.rank(free, .95))
        result['receipts'] = dict(Counter(r['status'] for r in record['receipts']))
        result['socket'] = dict(Counter(r['status'] for r in record['replies']))
        result['skipped'] = len(record['skipped'])
        result['rejectedPackets'] = [r for r in record['replies'] if r['status'] not in
                                     ('steered', 'unchanged', 'anchored', 'ended')]
        result['phases'] = pen_phases(record, timed)
        marks = {p['name']: p for p in phases}
        received = {r['seq']: r for r in record['replies']}
        for label, start, stop in [('gapMs', 'gap', 'reacquire'), ('holdMs', 'hold', 'gap')]:
            result[label] = received[marks[stop]['seq']]['acquired'] - received[marks[start]['seq']]['acquired']
        result['scheduleLatenessP95Ms'] = budget.rank([r['lateMs'] for r in record['replies']], .95)
        result['sustainedContact'] = all(result['phases'][p]['n'] > 0 and
                                         result['phases'][p]['n'] == result['phases'][p]['loaded']
                                         for p in ('hold', 'still'))
        result['actions'] = [{k: a.get(k) for k in ('name', 'success', 'revision', 'lagS')} for a in record['actions']]
        result['finalInserted'] = record['actions'][-1]['hand']['inserted']
        result['complete'] = (all(a['success'] for a in record['actions']) and result['finalInserted'] is False
                              and not result['skipped'] and not result['rejectedPackets']
                              and all(result['phases'][f'draw{i}']['removedTicks'] for i in (1, 2))
                              and result['sustainedContact'])
        result['scalpBudget'] = scalp_budget(result['ticksPerSecond'], result['tickMs']['p95'],
                                             result['completedFps'], result['behindTicks'])
        result['qualifiedH1'] = bool(result['complete'] and result['machine']['quiet']
                                     and all(result['scalpBudget'].values()))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.run), indent=2, allow_nan=False))
