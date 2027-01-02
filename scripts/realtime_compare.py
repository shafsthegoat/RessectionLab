"""Two viewer paths on the same engine work: how much sooner does one answer, and how sure is that?

``scripts/realtime_workloads.py P1 ... --replay RECORDING`` gives the live engine the hand commands of one recording, each at
its tick. Every run then does the same engine work (its state at the end has one digest), and a tick of one run can be
compared with the same tick of another.

- ``--a RUN... --b RUN...`` compares runs made with one path each. Whole runs of one path differ by a few ms, so this needs at
  least three runs of each and cannot resolve less. Use it only for a path that cannot change while the app runs.
- ``--switched RUN...`` takes runs made with ``--switch``, where the page changed the path every few seconds. Two runs of
  opposite ``--switch-phase`` show every tick once under each path. Ticks beside a change are left out in every run, and so is
  a response that spans one.

A response starts when its tick starts, and ends at the GPU fence of the first picture that shows the tick's POSE (ordinary:
ticks that took a hand command) or its settled tissue (physical: ticks that removed material). What comes before the tick is the
same in both by design, so these clocks are shorter than those of ``scripts/realtime_report.py`` and only their differences count.
The engine and the page keep their own clocks, and macOS can step the system's between the two readings that tie them (50 ms in
one of six runs). So they are tied by the quickest arrivals of a pose at the page, which are steady to 0.3 ms from run to run.

Four differences are given: p50, p95, the mean, and the mean over the tenth of the ticks that were slowest for both paths
together. The last is the sharpest view of slow responses. The owner's gate stays on p95.

The interval is a bootstrap over stretches of ``--block`` ticks, drawn together for both paths, because neighbouring responses
are not independent. With ``--a`` and ``--b`` the runs themselves are drawn as well. "Resolved" means that the 95 % interval leaves out zero. Anything else is "not resolved", never "no effect".
"""
from __future__ import annotations

import argparse
import bisect
import json
import warnings
from pathlib import Path

import numpy as np

from scripts import native_session_budget as budget
from scripts.realtime_clock import read_states, frame_times

CLOCKS = ('ordinary', 'physical')
TAIL = .1
GUARD = 12              # ticks on both sides of a change that are left out in every run: what is slow must not be what is missing
DRAWS = 4000
QUICK_MS = 1.           # from the end of a tick to its pose being ready on the page, when nothing is in the way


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


def clock_step(episode, stages, offset):
    """How many ms the engine's clock is early, against the page's."""
    ends = {t['revision']: batch['epochMs'] - offset + 1000 * t['endWall'] for batch in episode['native'] for t in batch['ticks']}
    arrivals = [s['at'] - ends[s['revision']] for s in stages if s.get('stage') == 'native-pose-ready' and s.get('revision') in ends]
    if len(arrivals) < 200:
        raise ValueError('too few poses reached the page to tie its clock to the engine')
    return float(np.percentile(arrivals, 5)) - QUICK_MS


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
    step = clock_step(episode, latency['stages'], offset)
    offset -= step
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
        rows[clock] = [dict(revision=r, start=s, ms=end - s, end=end, rebuild=bool(ticks[r].get('softRebuilds')), removal=r in removed, state=state(end))
                       for r, s, end in first_answers(pairs, episode['completed'], field) if end is not None]
    return dict(run=run.name, clockStepMs=step, replay=replay, rows=rows, environment=session.get('environmentStart'))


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


def gather(a, b, switched):
    """{clock: (path A, path B)}. A path is a list of runs, and a run its response time by tick. Switched runs hold both paths,
    so together they count as one run of each."""
    out = {}
    for clock in CLOCKS:
        sides = tuple([{row['revision']: [row['ms']] for row in run['rows'][clock]} for run in runs] for runs in (a, b))
        if switched:
            sides = ({},), ({},)
        for run in switched:
            every = run['replay']['switchTicks']
            for row in run['rows'][clock]:
                if GUARD <= row['revision'] % every < every - GUARD and (side := arms(row, run['replay'], row['start'])) is not None:
                    sides[int(side)][0].setdefault(row['revision'], []).append(row['ms'])
        out[clock] = [[{r: float(np.mean(v)) for r, v in run.items()} for run in side] for side in sides]
    return out


def statistics(a, b):
    """{name: (A, B)} of responses to the same ticks. The slow ticks are chosen by both paths together: each path's own slowest
    would be different ticks, and their means differ by chance alone."""
    slow = np.argsort(a + b)[-max(1, round(TAIL * len(a))):]
    return dict(p50=(np.percentile(a, 50), np.percentile(b, 50)), p95=(np.percentile(a, 95), np.percentile(b, 95)),
                mean=(a.mean(), b.mean()), slow=(a[slow].mean(), b[slow].mean()))


def compare(sides, block=200, draws=DRAWS, seed=0):
    """B minus A on the ticks answered under both, with a 95 % interval from stretches of ticks, and from runs where a path has several."""
    shared = np.array(sorted(set().union(*sides[0]) & set().union(*sides[1])))
    stretches = [np.flatnonzero(shared // block == k) for k in np.unique(shared // block)]
    if len(stretches) < 8:
        raise ValueError('fewer than 8 stretches hold responses of both paths')
    times = [np.array([[run.get(int(r), np.nan) for r in shared] for run in side]) for side in sides]

    def paths(rng=None):
        drawn = []
        for side in times:
            runs = side if rng is None or len(side) == 1 else side[rng.integers(len(side), size=len(side))]
            drawn.append(runs[0] if len(runs) == 1 else np.nanmean(runs, 0))
        return drawn
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)     # a tick that none of the drawn runs answered
        found = statistics(*paths())
        rng = np.random.default_rng(seed)
        drawn = {k: np.empty(draws) for k in found}
        for i in range(draws):
            pick = np.concatenate([stretches[j] for j in rng.integers(len(stretches), size=len(stretches))])
            a, b = (side[pick] for side in paths(rng))
            both = np.isfinite(a) & np.isfinite(b)
            for k, (x, y) in statistics(a[both], b[both]).items():
                drawn[k][i] = y - x
    result = {}
    for k, values in drawn.items():
        low, high = np.percentile(values, (2.5, 97.5))
        result[k] = dict(a=found[k][0], b=found[k][1], difference=found[k][1] - found[k][0], low=low, high=high,
                         resolved=bool(low > 0 or high < 0))
    return dict(ticks=len(shared), stretches=len(stretches), statistics=result)


def same_work(runs):
    """The one digest all runs ended with, or an error that names the run that did other work."""
    digests = {r['run']: r['replay'].get('digest') for r in runs}
    if None in digests.values() or len(set(digests.values())) != 1:
        raise ValueError(f'The engine did not do the same work: {digests}')
    return next(iter(digests.values()))


def table(results):
    names = dict(p50='p50', p95='p95', mean='mean', slow='mean of the slow tenth')
    lines = ['| Clock | Ticks | Statistic | A ms | B ms | B − A, 95 % interval | |', '| --- | --- | --- | ---: | ---: | --- | --- |']
    for clock, found in results.items():
        for k, r in found['statistics'].items():
            lines.append(f"| {clock} | {found['ticks']} | {names[k]} | {r['a']:.1f} | {r['b']:.1f} | "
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
    if args.a and min(len(args.a), len(args.b)) < 3:
        print('Fewer than three runs of a path: the intervals leave out how much whole runs differ, and "resolved" proves nothing')
    groups = [[load(r) for r in runs] for runs in (args.a, args.b, args.switched or args.null)]
    if args.null:
        pretend(groups[2], args.block)
    everything = sum(groups, [])
    digest = same_work(everything)
    print(f'{len(everything)} runs, the same engine work: {digest}'
          + ('' if digest == everything[0]['replay']['recordedDigest'] else ' (not the state the recording ended with)'))
    results = {clock: compare(sides, args.block) for clock, sides in gather(*groups).items()}
    print(table(results))
    if args.json:
        args.json.write_text(json.dumps(results, indent=1))
