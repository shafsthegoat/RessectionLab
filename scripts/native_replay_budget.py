#!/usr/bin/env python3
"""Attribute the 25 ms tick budget and compare exact native replay receipts."""

from __future__ import annotations

import argparse
import gzip
import json
import math
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

SCHEMA = 'resectionlab.native-replay.v1'
BUDGET_MS = 25.0
WINDOW_MS = 10_000.0
SOFT_STAGES = ('topology', 'setup', 'project', 'cg')
SITUATIONS = {
    f'{hold}/{activity}'
    for hold in ('hold', 'none')
    for activity in ('cut', 'indent', 'irrigate', 'free', 'still')
}
AUDIT_FIELDS = {'softPenetrationMm', 'stiffPenetrationMm', 'warmCells', 'temperaturePublicationMs'}


def amount(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f'expected a finite nonnegative number, got {value!r}')
    return value


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError(f'expected a nonnegative count, got {value!r}')
    return value


def flag(value):
    if type(value) is not bool:
        raise ValueError(f'expected a boolean, got {value!r}')
    return value


def p95(samples):
    """Linear interpolation, as in the S9 replay analysis."""
    ordered = sorted(samples)
    position = .95 * (len(ordered) - 1)
    lower, upper = math.floor(position), math.ceil(position)
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def paced_completions(samples):
    ends = []
    for index, ms in enumerate(samples):
        previous = ends[-1] if ends else 0.0
        ends.append(max(index * BUDGET_MS, previous) + ms)
    return ends


def worst_paced_rate(samples):
    """S9 completion-aligned windows (open left and closed right), with backlog."""
    ends = paced_completions(samples)

    left, worst = 0, None
    for right, end in enumerate(ends):
        if end < WINDOW_MS:
            continue
        while ends[left] <= end - WINDOW_MS:
            left += 1
        completions = right - left + 1
        worst = completions if worst is None else min(worst, completions)
    return None if worst is None else worst / (WINDOW_MS / 1000)


def worst_sliding_rate(samples):
    """Include stalls between completions. A minimum occurs initially or as a tick leaves the window."""
    return minimum_rate(paced_completions(samples))


def minimum_rate(ends):
    if not ends or ends[-1] < WINDOW_MS:
        return None
    worst = bisect_right(ends, WINDOW_MS)
    for index, start in enumerate(ends):
        if start + WINDOW_MS > ends[-1]:
            break
        worst = min(worst, bisect_right(ends, start + WINDOW_MS) - (index + 1))
    return worst / (WINDOW_MS / 1000)


def maximum_rate(ends):
    """Include catch-up after a stall, including one on the very first tick."""
    # A maximum occurs as a tick enters the window, or at the first window.
    if not ends or ends[-1] < WINDOW_MS:
        return None
    best = bisect_right(ends, WINDOW_MS)
    for i, end in enumerate(ends):
        if end >= WINDOW_MS:
            best = max(best, i + 1 - bisect_right(ends, end - WINDOW_MS))
    return best / (WINDOW_MS / 1000)


def observed_windows(rows):
    """Extrema over all complete (start, start + 10 s] windows in the wall clock trace."""
    ends = [amount(r['completedMs']) for r in rows]
    for i, end in enumerate(ends):
        if end < i * BUDGET_MS or (i and end <= ends[i - 1]):
            raise ValueError('completion times must increase and respect tick release times')
    return {'elapsedMs': ends[-1], 'minHz': minimum_rate(ends), 'maxHz': maximum_rate(ends)}


def meets_40hz(summary):
    """The native tick target needs observed windows and an entire recording's tick times."""
    observed = summary.get('observedFullReplay10s')
    if not observed or observed['minHz'] is None or observed['maxHz'] is None:
        raise ValueError('--require-40hz needs paired --pace runs with at least ten seconds of observations')
    return (summary['p95Ms'] <= BUDGET_MS and observed['minHz'] >= 39.6 and observed['maxHz'] <= 40.4)


def remainder(parent, children):
    rest = parent - math.fsum(children)
    if rest < -1e-9:
        raise ValueError('child timers exceed their enclosing wall time')
    return max(0.0, rest)


def tick_measurements(row):
    if AUDIT_FIELDS.intersection(row):
        raise ValueError('penetration audit rows cannot be used for speed attribution')
    situation = row['situation']
    if situation not in SITUATIONS:
        raise ValueError(f'unknown tick situation {situation!r}')
    soft = row['soft']
    installed = any(flag(region['installed']) for region in soft)
    edited = any(flag(region['topologyChanged']) for region in soft)
    if installed:
        category = 'install'
    elif situation.endswith('/cut'):
        category = situation + (' edit' if edited else ' stable')
    else:
        category = situation

    families = {key: amount(value) for key, value in row['ms'].items()}
    tick_ms = families.pop('tickMs')
    if tick_ms <= 0:
        raise ValueError('tickMs must be positive')
    # The family timers cover disjoint wall time. Each soft child below is
    # inside the family timer and disjoint from the other selected children.
    # The inclusive step, settle, preparation and fringe timers overlap.
    unattributed = remainder(tick_ms, families.values())
    if 'heatMs' in row.get('cutting', {}):
        heat = amount(row['cutting']['heatMs'])
        families['cutting/other'] = remainder(families.pop('cutting'), [heat])
        families['cutting/heat'] = heat
    soft_parts = {
        f'soft/{stage}': math.fsum(amount(region['ms'][stage]) for region in soft)
        for stage in SOFT_STAGES
    }
    soft_parts['soft/other'] = remainder(families.pop('soft'), soft_parts.values())
    stages = {**families, **soft_parts, 'other': unattributed}
    work = {
        'contactRounds': sum(count(region['rounds']) for region in soft),
        'cgIterations': sum(count(region['iterations']) for region in soft),
        'trialCgIterations': sum(count(region['trialIterations']) for region in soft),
    }
    return tick_ms, category, stages, work


def receipt(path):
    op = gzip.open if path.suffix == '.gz' else open
    with op(path, 'rt', encoding='utf-8') as stream:
        report = json.load(stream)

    if report['schema'] != SCHEMA or count(report['repeat']) != 1:
        raise ValueError('expected a native replay v1 report with one timed run')
    if any(key in report for key in ('lawOverride', 'rebaselined')) or report['restoreAt'] is not None:
        raise ValueError('law overrides, rebaselines and restores are outside the replay comparison')
    if count(report.get('solverRevision', 1)) != 1:
        raise ValueError('expected solver revision 1')
    if report.get('rateHz', 40) != 40:
        raise ValueError('expected a 40 Hz recording')
    identity = report['expectedDigest']
    if report['expectedSource'] != 'recorded' or report['recordedDigest'] != identity:
        raise ValueError('expected original recorded digest')
    if (not isinstance(identity, str) or not identity or report['digests'] != [identity]
            or report['matches'] is not True or report['exactDigest'] is not True
            or report['differingSections'] != [] or report['extraSections'] != []):
        raise ValueError('expected exact digest and section agreement')
    recording, build = report['recording'], report['build']
    if not all(isinstance(value, str) and value.strip() for value in (recording, build)):
        raise ValueError('recording and native build identifiers are required')
    workers, permute = count(report['workers']), flag(report['permute'])
    if workers < 1:
        raise ValueError('worker count must be positive')
    rows = report['perTick']
    if not isinstance(rows, list) or not rows:
        raise ValueError('expected nonempty perTick rows')
    audit = report.get('auditStates')
    if 'auditStates' in report and (report.get('paced') or not isinstance(audit, list) or len(audit) != 2
                                    or not 1 <= count(audit[0]) <= count(audit[1]) <= len(rows)):
        raise ValueError('invalid state audit interval or pacing')
    for index, row in enumerate(rows, 1):
        if count(row['tick']) != index:
            raise ValueError(f'expected contiguous perTick rows starting at 1, found {row["tick"]} at row {index}')
        if audit and audit[0] <= index <= audit[1]:
            hashes = row.get('stateAudit', {})
            for key in ('archive', 'reactions'):
                digest = hashes.get(key)
                if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise ValueError(f'tick {index}: missing or invalid {key} digest')
        elif 'stateAudit' in row:
            raise ValueError(f'tick {index}: unexpected state audit')
    return report, (build, workers, permute)


def compare(before, after, ticks=None):
    """Check the whole replay before timing a one-based, inclusive interval.

    Independent regions run concurrently. Their CG timers can overlap, so
    use the enclosing soft wall clock for a paired comparison.
    """
    baseline, (_, workers, permute) = receipt(before)
    candidate, (_, other_workers, other_permute) = receipt(after)
    if (workers, permute) != (other_workers, other_permute):
        raise ValueError('different workers or task orders')
    if flag(baseline.get('paced', False)) != flag(candidate.get('paced', False)):
        raise ValueError('different pacing')
    for key in ('recording', 'expectedDigest', 'failureRevision', 'sheetRevision', 'couplingRevision', 'auditStates'):
        if baseline.get(key) != candidate.get(key):
            raise ValueError(f'different {key}')
    n = len(baseline['perTick'])
    if len(candidate['perTick']) != n:
        raise ValueError('different tick counts')
    first, last = ticks if ticks is not None else (1, n)
    if not 1 <= first <= last <= n:
        raise ValueError(f'expected an inclusive interval within ticks 1 through {n}')

    def decisions(row):
        if AUDIT_FIELDS.intersection(row) or 'gaussAudit' in row:
            raise ValueError('audit timings cannot be compared')
        regions = []
        for s in row['soft']:
            if 'contactTrace' in s:
                raise ValueError('contact tracing changes the timed solve')
            regions.append(tuple(s[k] for k in (
                'region', 'solved', 'converged', 'fallback', 'topologyChanged', 'nodes', 'rounds',
                'iterations', 'trialIterations', 'roundIterations', 'initialResidual', 'residual',
                'activeContacts', 'contactRows', 'anatomyActive', 'anatomyRows', 'maxDisplacementMm',
                'anatomyPenetrationMm', 'installed', 'historyUsed', 'elements', 'levels', 'attempts',
                'settlePasses', 'materialLaw', 'trialRounds', 'invalidTrials', 'backtracks')))
        return row['situation'], row['removed'], row['hands'], regions

    for a, b in zip(baseline['perTick'], candidate['perTick']):
        if decisions(a) != decisions(b):
            raise ValueError(f'tick {a["tick"]}: removal, contact or solve history differs')
        if 'stateAudit' in a:
            for key in ('archive', 'reactions'):
                if a['stateAudit'][key] != b['stateAudit'][key]:
                    raise ValueError(f'tick {a["tick"]}: {key} digest differs')

    if 'auditStates' in baseline:
        if ticks is not None:
            raise ValueError('state audits cannot be used for --ticks timing')
        first, last = baseline['auditStates']
        return {
            'schema': 'resectionlab.native-state-comparison.v1',
            'recording': baseline['recording'], 'digest': baseline['expectedDigest'],
            'workers': workers, 'permute': permute, 'checkedTicks': n,
            'firstTick': first, 'lastTick': last, 'auditedTicks': last - first + 1,
            'baselineBuild': baseline['build'], 'candidateBuild': candidate['build'],
        }

    def times(report):
        rows = report['perTick'][first - 1:last]
        elapsed = [amount(r['ms']['tickMs']) for r in rows]
        if min(elapsed) <= 0.:
            raise ValueError('tickMs must be positive')
        ends = paced_completions(elapsed)
        return {
            'build': report['build'], 'loadAverage': report.get('loadAverage'),
            **({'observedFullReplay10s': observed_windows(report['perTick'])} if report.get('paced') else {}),
            'meanMs': math.fsum(elapsed) / len(rows),
            'p95Ms': p95(elapsed), 'maxMs': max(elapsed),
            'overBudgetTicks': sum(t > BUDGET_MS for t in elapsed),
            'modeledWorstAny10sTicksPerSecond': minimum_rate(ends),
            'modeledFastestAny10sTicksPerSecond': maximum_rate(ends),
            'familyMeanMs': {key: math.fsum(amount(r['ms'][key]) for r in rows) / len(rows)
                             for key in ('contact', 'soft')},
        }

    previous, current = times(baseline), times(candidate)
    return {
        'schema': 'resectionlab.native-replay-comparison.v1',
        'recording': baseline['recording'], 'digest': baseline['expectedDigest'],
        'workers': workers, 'permute': permute, 'checkedTicks': n, 'firstTick': first, 'lastTick': last,
        'baseline': previous, 'candidate': current, 'speedup': previous['meanMs'] / current['meanMs'],
    }


class Budget:
    def __init__(self):
        self.samples = []
        self.excess = []
        self.stages = Counter()
        self.slow_stages = Counter()
        self.work = Counter()
        self.slow_work = Counter()

    def add(self, ms, stages, work):
        self.samples.append(ms)
        self.stages.update(stages)
        self.work.update(work)
        if ms > BUDGET_MS:
            self.excess.append(ms - BUDGET_MS)
            self.slow_stages.update(stages)
            self.slow_work.update(work)

    def summarize(self):
        total_ms = math.fsum(self.samples)
        slow_ms = math.fsum(self.excess) + len(self.excess) * BUDGET_MS
        return {
            'ticks': len(self.samples),
            'tickMs': total_ms,
            'timedTicksPerSecond': 1000 * len(self.samples) / total_ms,
            'tickP95Ms': p95(self.samples),
            'tickMaxMs': max(self.samples),
            'overBudgetTicks': len(self.excess),
            'excessMs': math.fsum(self.excess),
            'overBudgetTickMs': slow_ms,
            'work': {
                key: {
                    'total': value,
                    'meanPerTick': value / len(self.samples),
                    'overBudgetTotal': self.slow_work[key],
                    'overBudgetMeanPerTick': self.slow_work[key] / len(self.excess) if self.excess else None,
                }
                for key, value in self.work.items()
            },
            'stages': {
                stage: {
                    'allTicks': stage_share(ms, total_ms),
                    'overBudgetTicks': stage_share(self.slow_stages[stage], slow_ms),
                }
                for stage, ms in sorted(self.stages.items())
            },
        }


def stage_share(ms, total_ms):
    if total_ms == 0:
        return None
    # Only roundoff can put a validated single stage above the tick total.
    remaining = max(0.0, total_ms - ms)
    return {'ms': ms, 'share': min(1.0, ms / total_ms),
            'amdahlSpeedupLimit': total_ms / remaining if remaining else None}


def analyze(paths):
    settings, recordings = None, set()
    has_heat = None
    all_ticks = Budget()
    classes = defaultdict(Budget)
    episodes = []
    for path in paths:
        try:
            report, configuration = receipt(path)
            if 'auditStates' in report:
                raise ValueError('use --against for state audits')
            if report.get('paced'):
                raise ValueError('use --against for paced receipts')
            if settings is not None and configuration != settings:
                raise ValueError('mixed native builds, worker counts or task order')
            settings = configuration
            recording = report['recording']
            identifier = Path(recording).resolve()
            if identifier in recordings:
                raise ValueError(f'duplicate recording {recording!r}')
            recordings.add(identifier)
            episode = Budget()
            for row in report['perTick']:
                try:
                    ms, category, stages, work = tick_measurements(row)
                    if has_heat is None:
                        has_heat = 'cutting/heat' in stages
                    if has_heat != ('cutting/heat' in stages):
                        raise ValueError('mixed availability of heat timing')
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    raise ValueError(f'tick {row["tick"]}: {exc}') from exc
                for budget in (episode, all_ticks, classes[category]):
                    budget.add(ms, stages, work)
            total = episode.summarize()
            episodes.append({
                'receipt': str(path), 'recording': recording, 'digest': report['expectedDigest'],
                'recordedRateHz': report.get('rateHz'), 'solverRevision': report.get('solverRevision'),
                'loadAverage': report.get('loadAverage'), **total,
                'modeledWorstRolling10sTicksPerSecond': worst_paced_rate(episode.samples),
                'modeledWorstAny10sTicksPerSecond': worst_sliding_rate(episode.samples),
            })
        except (OSError, EOFError, KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f'{path}: {exc}') from exc

    if settings is None:
        raise ValueError('at least one replay receipt is required')
    build, workers, permute = settings
    return {
        'schema': 'resectionlab.native-replay-budget.v1',
        'build': build,
        'workers': workers,
        'permute': permute,
        'modeledReleaseHz': 40,
        'budgetMs': BUDGET_MS,
        'notes': [
            'Native timed throughput includes publication into the replay buffer and excludes command handling, '
            'publication consumption and report collection. The paced model uses a serial 25 ms release clock '
            'with backlog and measured tick costs. Rolling10s reproduces S9 completion-aligned windows. '
            'Any10s checks every full window, including intervals ending during a stall.',
            'Install takes precedence. Held and unheld cuts are then split by soft topology change. '
            'Other ticks retain the native hold/activity classification.',
            'Soft setup includes assembly. Exclusive stage timings omit inclusive soft step, settle, '
            'preparation and fringe counters. Each Amdahl limit assumes one stage becomes free, using the '
            'same observed tick subset. Null means no ticks in the subset or an unbounded speedup.',
            'Legacy replay v1 receipts can lack rate and solver metadata. Nulls mean 40 Hz and solver 1 are assumed.',
        ],
        'isolatedHeatMs': all_ticks.stages['cutting/heat'] if has_heat else None,
        'heatMeasurement': ('Thermal advance, excluding publication.' if has_heat else
                            'No isolated heat timer. See cutting and publish for inclusive costs.'),
        'episodes': episodes,
        'total': all_ticks.summarize(),
        'classes': {name: budget.summarize() for name, budget in sorted(classes.items())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipts', metavar='REPORT', type=Path, nargs='+',
                        help='single-run native_tick_trace.py --replay JSON or JSON.gz receipt')
    parser.add_argument('--against', type=Path, metavar='BASELINE',
                        help='compare one candidate with an exact replay of the same recording')
    parser.add_argument('--ticks', type=int, nargs=2, metavar=('FIRST', 'LAST'),
                        help='with --against, time these ticks (one-based, inclusive) after checking the entire run')
    parser.add_argument('--require-40hz', action='store_true',
                        help='exit 1 if the complete paced candidate misses the tick p95 or sliding 10 s target')
    args = parser.parse_args()
    if args.require_40hz and (not args.against or args.ticks):
        parser.error('--require-40hz requires --against and the full run without --ticks')
    if args.ticks and not args.against:
        parser.error('--ticks requires --against')
    if args.against and len(args.receipts) != 1:
        parser.error('--against requires one candidate receipt')
    try:
        report = compare(args.against, args.receipts[0], args.ticks) if args.against else analyze(args.receipts)
        if args.require_40hz:
            report['native40Hz'] = {key: meets_40hz(report.get(key, {})) for key in ('baseline', 'candidate')}
    except (OSError, EOFError, KeyError, ValueError, TypeError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))
    return 1 if args.require_40hz and not report['native40Hz']['candidate'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
