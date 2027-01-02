"""The two response clocks of stored P1 or H1 runs, split by the graphics card's clock state and by what the engine's tick did.

macOS moves the card between its highest and its lowest clock state during a run, and the same frame then takes about
2.7 times as long. Each response is given the state at the frame that answered it. It also
says whether its tick rebuilt the fine region, whether the tick removed material, and whether a hand tracker ran (``tracker.json``
in the run's folder, written by whatever put the tracker's load on the machine). The clocks of a replayed run start with the tick
(scripts/realtime_compare.py), so they are shorter than those of an ordinary run.

With ``--states LOG`` (written by ``scripts/gpu_states.m``) the state is the measured one. Without it, the state is read
from the run's own GPU time per frame: the median over half a second, against the run's quick frames. That needs a run with
some quick frames in it; a run that is slow throughout would read as fast. Both agreed on 99 % of the frames of two replayed
runs, see docs/rehearsal-performance/35-realtime-rehearsal.md.
"""
from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path

import numpy as np

from scripts import native_session_budget as budget

FAST, SLOW = 1.35, 1.6           # times what a frame usually takes at the fast clock; between the two: neither
STATES = ('fast', 'between', 'slow', 'unknown')
TAGS = {'rebuild': ('fine region rebuilt', 'kept'), 'removal': ('material removed', 'none removed'), 'tracker': ('tracker running', 'no tracker')}


def frame_times(latency):
    """(fence time, GPU ms) of every frame that drew something, in order."""
    done = {r['serial']: r['completionAt'] for r in latency['frameTiming'] if 'completionAt' in r}
    return np.array(sorted((done[r['serial']], r['gpuMs']) for r in latency['frameTiming']
                           if budget.finite(r.get('gpuMs')) and r['gpuMs'] > 2.5 and r['serial'] in done)).reshape(-1, 2)


def read_states(frames):
    """A function of page time that gives the clock state, from GPU time alone."""
    if len(frames) < 100:
        return lambda at: 'unknown'
    quick, quarter = np.percentile(frames[:, 1], (5, 25))
    usual = min(quarter, 1.13 * quick)      # 1.13 is the ratio of the two in runs that are fast nearly all the time

    def state(at):
        low, high = np.searchsorted(frames[:, 0], (at - 250, at + 250))
        if high - low < 3:
            return 'unknown'
        ratio = np.median(frames[low:high, 1]) / usual
        return 'fast' if ratio < FAST else 'slow' if ratio > SLOW else 'between'
    return state


def measured_states(path, offset):
    """The same from a log of state residencies (epoch ms, then NAME:share). Pn with the largest n is the fastest."""
    rows = []
    for line in Path(path).read_text().splitlines():
        at, *shares = line.split()
        shares = {k: float(v) for k, v in (s.split(':') for s in shares)}
        rows.append((float(at) - offset, {int(k[1:]): v for k, v in shares.items() if k != 'OFF'}))
    top = max((n for _, s in rows for n in s), default=0)
    times = [at for at, _ in rows]

    def state(at):
        i = bisect.bisect_left(times, at)
        if i == len(rows) or not rows[i][1]:
            return 'unknown'
        shares = rows[i][1]
        busy = sum(shares.values())
        # Half the states count as high and the two lowest as low: the card spends nearly all its time at the two ends.
        high = sum(v for n, v in shares.items() if n > top / 2) / busy
        low = sum(v for n, v in shares.items() if n <= 2) / busy
        return 'fast' if high > .8 else 'slow' if low > .8 else 'between'
    return state


def summary(values):
    return dict(n=len(values), p50=budget.rank(values, .5), p95=budget.rank(values, .95),
                over100=sum(v >= 100 for v in values))


def split(directory, states=None):
    root = directory / 'meter' if (directory / 'meter').is_dir() else directory
    found, trace = budget.recalculate(root, '--budget'), budget.read_trace(root, full_ticks=True)
    latency = trace['latency']
    frames = frame_times(latency)
    state = measured_states(states, latency['clock']['offset']) if states else read_states(frames)
    kinds = {(c['episodeId'], row['seq']): row['kind'] for c in latency['episodes'] for row in c['commands']}
    ticks = {(c['episodeId'], t['revision']): t for c in latency['episodes'] for batch in c['native'] for t in batch['ticks']}
    tracker = (directory / 'tracker.json').is_file()
    clocks = {name: {s: [] for s in STATES} for name in ('ordinary', 'physical')}
    tagged = {name: {tag: [[], []] for tag in TAGS} for name in clocks}
    replayed = bool(json.loads((root / 'live.json').read_text())['sandboxSession'].get('replay'))
    if replayed:        # no commands of the page's own, so its clocks start with the tick
        from scripts.realtime_compare import load
        for name, rows in load(directory)['rows'].items():
            for row in rows:
                clocks[name][state(row['end'])].append(row['ms'])
                for tag in TAGS:
                    tagged[name][tag][0 if (tracker if tag == 'tracker' else row[tag]) else 1].append(row['ms'])
    for link in [] if replayed else found['responseLinks']:
        if not link['linked']:
            continue
        if link['kind'] == 'tool' and kinds.get((link['episode'], link['seq'])) in ('place', 'exchange'):
            continue
        name = 'ordinary' if link['kind'] == 'tool' else 'physical'
        clocks[name][state(link['fenceAt'])].append(link['ms'])
        tick = ticks.get((link['episode'], link['effectTick']), {})
        for tag, yes in (('rebuild', tick.get('softRebuilds')), ('removal', tick.get('rightRemoved', 0) + tick.get('leftRemoved', 0) > 0),
                         ('tracker', tracker)):
            tagged[name][tag][0 if yes else 1].append(link['ms'])
    active = budget.in_spans(found['activeWindows']['spans'])
    spent = [(state(at), ms) for at, ms in frames if active(at)]
    workload = directory / 'workload.json'
    return dict(run=directory.name, source='measured' if states else 'frame times',
                workload=json.loads(workload.read_text()).get('workload') if workload.is_file() else None,
                quiet=found['machine']['quiet'],
                frames={s: dict(n=len(v), share=round(len(v) / max(1, len(spent)), 3),
                                gpuMs=budget.rank(v, .5) if v else None)
                        for s in STATES if (v := [ms for k, ms in spent if k == s])},
                clocks={name: {s: summary(v) for s, v in rows.items() if v} | {'all': summary(sum(rows.values(), []))}
                        for name, rows in clocks.items()},
                responses=clocks, tagged=tagged)


def table(rows):
    text = lambda c: f"{c['n']}: {c['p50']:.0f} / {c['p95']:.0f}" if c else '–'
    lines = ['| Run | Slow frames | Ordinary, fast | Ordinary, slow | Physical, fast | Physical, slow |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        share = row['frames'].get('slow', {}).get('share', 0) if row['frames'] else None
        lines.append(f"| {row['run']} | {'–' if share is None else f'{100 * share:.0f}%'} | " + ' | '.join(
            text(row['clocks'][k].get(s)) for k in ('ordinary', 'physical') for s in ('fast', 'slow')) + ' |')
    return '\n'.join(lines)


def tag_table(rows):
    """Every run's responses together, by what their ticks did."""
    lines = ['| Responses | Ordinary | Physical |', '| --- | ---: | ---: |']
    for tag, names in TAGS.items():
        for i, name in enumerate(names):
            cells = [sum((r['tagged'][clock][tag][i] for r in rows), []) for clock in ('ordinary', 'physical')]
            lines.append(f'| {name} | ' + ' | '.join(f'{len(v)}: {budget.rank(v, .5):.0f} / {budget.rank(v, .95):.0f}' if v else '–' for v in cells) + ' |')
    return '\n'.join(lines)


def pooled(rows, name='together'):
    joined = {k: {s: sum((r['responses'][k][s] for r in rows), []) for s in STATES} for k in ('ordinary', 'physical')}
    slow = sum(r['frames'].get('slow', {}).get('n', 0) for r in rows)
    total = sum(f['n'] for r in rows for f in r['frames'].values())
    return dict(run=name, frames={'slow': dict(share=slow / max(1, total))},
                clocks={k: {s: summary(v) for s, v in found.items() if v} for k, found in joined.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('runs', nargs='+', type=Path)
    parser.add_argument('--states', type=Path, help='measured clock states; one run only')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    if args.states and len(args.runs) > 1:
        parser.error('--states belongs to one run')
    rows = [split(run, args.states) for run in args.runs]
    if args.json:
        args.json.write_text(json.dumps(rows))
    print('Responses as n: p50 / p95 ms')
    print(table(rows + ([pooled(rows)] if len(rows) > 1 else [])))
    print(tag_table(rows))
