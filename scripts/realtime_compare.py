"""Two viewer paths on the same engine work: how much sooner does one answer, and how sure is that?

``scripts/realtime_workloads.py P1 ... --replay RECORDING`` gives the live engine the hand commands of one recording, each at
its tick. Every run then does the same engine work (its state at the end has one digest), and a tick of one run can be
compared with the same tick of another.

- ``--a RUN... --b RUN...`` compares runs made with one path each.
- ``--switched RUN...`` takes runs made with ``--switch``, where the page changed the path every few seconds. Two runs of
  opposite ``--switch-phase`` show every tick once under each path. Ticks beside a change are left out in every run, and so is
  a response that spans one.

A response starts when its tick starts, and ends at the GPU fence of the first picture that shows the tick's POSE (ordinary:
ticks that took a hand command) or its settled tissue (physical: ticks that removed material). What comes before the tick is the
same in both by design, so these clocks are shorter than those of ``scripts/realtime_report.py`` and only their differences count.

The interval is a bootstrap over stretches of ``--block`` ticks, drawn together for both paths, because neighbouring responses
are not independent. "Resolved" means that the 95 % interval leaves out zero. Anything else is "not resolved", never "no effect".
"""
from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path

import numpy as np

from scripts import native_session_budget as budget
from scripts.realtime_clock import read_states, frame_times

CLOCKS = ('ordinary', 'physical')
TAIL = .1
GUARD = 12              # ticks on both sides of a change that are left out in every run: what is slow must not be what is missing
DRAWS = 4000


def first_answers(starts, frames, field):
    """For (revision, start) pairs: the fence time of the first finished picture that shows that revision or a later one."""
    frames = sorted((f for f in frames if f.get(field) is not None and budget.finite(f.get('fenceAt'))), key=lambda f: f['fenceAt'])
    seen, newest = [], -1
    for f in frames:
        if f[field] > newest:
            newest = f[field]
            seen.append((newest, f['fenceAt']))
    revisions = [r for r, _ in seen]
    out = []
    for revision, start in starts:
        i = bisect.bisect_left(revisions, revision)
        out.append((revision, start, seen[i][1] if i < len(seen) and seen[i][1] >= start else None))
    return out


def load(run):
    """One replayed run: its responses, what its ticks were, and the proof that its engine did the recorded work."""
    root = run / 'meter' if (run / 'meter').is_dir() else run
    session = json.loads((root / 'live.json').read_text())['sandboxSession']
    replay = session.get('replay')
    if not replay:
        raise ValueError(f'{run}: not a replayed run')
    latency = budget.read_trace(root, full_ticks=True)['latency']
    episode = latency['episodes'][-1]
    offset = latency['clock']['offset']
    ticks, start = {}, {}
    for batch in episode['native']:
        for t in batch['ticks']:
            ticks[t['revision']] = t
            start[t['revision']] = batch['epochMs'] - offset + 1000 * t['endWall'] - t['tickMs']
    recording = Path(json.loads((run / 'workload.json').read_text())['flags']['RESECTIONLAB_NATIVE_REPLAY_INPUTS'])
    log = json.loads((recording / 'recording.json').read_text())['log']
    # The command taken at revision r is the work of tick r + 1. A placement or an exchange is no motion.
    commanded = {r + 1 for r, _, c in log if c['command'] == 'setGoal' and c['goal']['kind'] not in ('place', 'exchange')}
    removed = {r for r, t in ticks.items() if t.get('rightRemoved', 0) + t.get('leftRemoved', 0) > 0}
    state = read_states(frame_times(latency))
    rows = {}
    for clock, revisions, field in (('ordinary', commanded, 'poseRevision'), ('physical', removed, 'contentRevision')):
        pairs = [(r, start[r]) for r in sorted(revisions) if r in start and r > replay['viewAt']]
        rows[clock] = [dict(revision=r, start=s, ms=end - s, state=state(end), rebuild=bool(ticks[r].get('softRebuilds')))
                       for r, s, end in first_answers(pairs, episode['completed'], field) if end is not None]
    return dict(run=run.name, replay=replay, rows=rows, environment=session.get('environmentStart'))


def arms(row, replay, at):
    """Which path answered: False for the current one, True for the switched one, None when it changed on the way."""
    changes = replay['switches']
    i = bisect.bisect_right([c[0] for c in changes], at) - 1
    j = bisect.bisect_right([c[0] for c in changes], at + row['ms']) - 1
    return changes[i][2] if i == j and i >= 0 else None


def pretend(runs, ticks=200):
    """Runs of one path as if the page had switched in them, the phase taking turns: what the method finds where nothing is to be found."""
    for phase, run in enumerate(runs):
        rows = sorted((row['revision'], row['start']) for clock in CLOCKS for row in run['rows'][clock])
        first = {}
        for revision, start in rows:
            first.setdefault(revision // ticks, start)
        run['replay'] = {**run['replay'], 'switchTicks': ticks, 'switches': [[start, k * ticks, (k + phase) % 2 == 1] for k, start in first.items()]}
    return runs


def gather(a, b, switched, block):
    """{clock: (blocks of path A, blocks of path B)}: the response times by stretch of ticks."""
    out = {}
    for clock in CLOCKS:
        sides = ({}, {})
        for side, runs in ((0, a), (1, b)):
            for run in runs:
                for row in run['rows'][clock]:
                    sides[side].setdefault(row['revision'] // block, []).append(row['ms'])
        for run in switched:
            every = run['replay']['switchTicks']
            for row in run['rows'][clock]:
                if not GUARD <= row['revision'] % every < every - GUARD:
                    continue
                side = arms(row, run['replay'], row['start'])
                if side is not None:
                    sides[int(side)].setdefault(row['revision'] // block, []).append(row['ms'])
        out[clock] = sides
    return out


def statistics(values):
    values = np.sort(values)
    tail = values[-max(1, round(TAIL * len(values))):]
    return dict(p50=np.percentile(values, 50), p95=np.percentile(values, 95), mean=values.mean(), slowest=tail.mean())


def compare(sides, draws=DRAWS, seed=0):
    """B minus A, with a 95 % interval from stretches drawn together for both. Only stretches that hold both paths count."""
    shared = sorted(set(sides[0]) & set(sides[1]))
    if len(shared) < 8:
        raise ValueError('fewer than 8 stretches hold responses of both paths')
    pools = [[np.asarray(side[k], float) for k in shared] for side in sides]
    found = [statistics(np.concatenate(p)) for p in pools]
    rng = np.random.default_rng(seed)
    drawn = {k: np.empty(draws) for k in found[0]}
    for i in range(draws):
        pick = rng.integers(len(shared), size=len(shared))
        a, b = (statistics(np.concatenate([p[j] for j in pick])) for p in pools)
        for k in drawn:
            drawn[k][i] = b[k] - a[k]
    result = {}
    for k, values in drawn.items():
        low, high = np.percentile(values, (2.5, 97.5))
        result[k] = dict(a=found[0][k], b=found[1][k], difference=found[1][k] - found[0][k], low=low, high=high,
                         resolved=bool(low > 0 or high < 0))
    return dict(n=[sum(map(len, p)) for p in pools], stretches=len(shared), statistics=result)


def same_work(runs):
    """The one digest all runs ended with, or an error that names the run that did other work."""
    digests = {r['run']: r['replay'].get('digest') for r in runs}
    if None in digests.values() or len(set(digests.values())) != 1:
        raise ValueError(f'The engine did not do the same work: {digests}')
    return next(iter(digests.values()))


def table(results):
    names = dict(p50='p50', p95='p95', mean='mean', slowest='mean of the slowest tenth')
    lines = ['| Clock | n (A, B) | Statistic | A ms | B ms | B − A, 95 % interval | |', '| --- | --- | --- | ---: | ---: | --- | --- |']
    for clock, found in results.items():
        for k, r in found['statistics'].items():
            lines.append(f"| {clock} | {found['n'][0]}, {found['n'][1]} | {names[k]} | {r['a']:.1f} | {r['b']:.1f} | "
                         f"{r['difference']:+.1f} ({r['low']:+.1f} to {r['high']:+.1f}) | {'resolved' if r['resolved'] else 'not resolved'} |")
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--a', nargs='+', type=Path, default=[])
    parser.add_argument('--b', nargs='+', type=Path, default=[])
    parser.add_argument('--switched', nargs='+', type=Path, default=[])
    parser.add_argument('--null', nargs='+', type=Path, default=[], help='runs of one path, compared as if they had been switched')
    parser.add_argument('--block', type=int, default=200, help='ticks in one stretch (40 a second)')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    if bool(args.a) != bool(args.b) or sum(map(bool, (args.a, args.switched, args.null))) != 1:
        parser.error('give --a and --b, or --switched, or --null')
    groups = [[load(r) for r in runs] for runs in (args.a, args.b, args.switched or args.null)]
    if args.null:
        pretend(groups[2], args.block)
    everything = sum(groups, [])
    digest = same_work(everything)
    print(f'{len(everything)} runs, the same engine work: {digest}'
          + ('' if digest == everything[0]['replay']['recordedDigest'] else ' (not the state the recording ended with)'))
    results = {clock: compare(sides) for clock, sides in gather(*groups, args.block).items()}
    print(table(results))
    if args.json:
        args.json.write_text(json.dumps(results, indent=1))
