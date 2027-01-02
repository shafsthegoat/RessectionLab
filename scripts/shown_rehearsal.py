"""The P1 operation in a visible, frontmost window, for a person at the machine. It answers one question: does macOS slow the
graphics card down in a window that is really shown, as it does in the hidden test window?

    .venv/bin/python -m scripts.shown_rehearsal P1_START PLACES NEW_FOLDER

About ten minutes on mains power. The window opens in front; leave mouse and keyboard alone until it closes. Automation must not
run this: it refuses to start without a terminal. The report says how long the card spent at each clock state, what a frame cost,
both response clocks, and how the drawn frames compare with the display's own refresh rate.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from scripts import dev_job, native_session_budget as budget
from scripts import realtime_clock as clock

ROOT = Path(__file__).resolve().parents[1]


def clock_shares(log, start=None, end=None):
    """{state: share of the time the card was working}, and the share it was idle, from a log of gpu_states."""
    total, idle, n = {}, 0., 0
    for line in Path(log).read_text().splitlines():
        at, *shares = line.split()
        if start is not None and not start <= float(at) <= end:
            continue
        n += 1
        for name, share in (s.split(':') for s in shares):
            if name == 'OFF':
                idle += float(share)
            else:
                total[name] = total.get(name, 0.) + float(share)
    busy = sum(total.values())
    return {k: total[k] / busy for k in sorted(total, key=lambda k: int(k[1:]))} if busy else {}, idle / max(1, n)


def report(folder, states):
    live = json.loads((folder / 'live.json').read_text())
    shown, session = live.get('shown') or live['sandboxSession'].get('shown') or {}, live['sandboxSession']
    row = clock.split(folder, states)
    trace = budget.read_trace(folder, full_ticks=True)
    begin = session['startEpochMs']
    shares, idle = clock_shares(states, begin, begin + session['end']['wallS'] * 1000)
    frames = clock.frame_times(trace['latency'])
    seconds = session['end']['wallS']
    lines = [f"Window {'x'.join(map(str, session['size']))}, pixel ratio {shown.get('pixelRatio', '1, hidden')}, {seconds:.0f} s, "
             + ('completed' if session.get('completed') else 'NOT completed') + (', quiet machine' if row['quiet'] else ', machine NOT quiet')]
    if shown:
        seen = shown['rows']
        front = sum(1 for _, visible, focused, small in seen if visible and focused and not small)
        refresh = ' and '.join(f'{1000 / ms:.0f}' for ms in shown['refreshMs'])
        lines += [f"Visible and in front {100 * front / max(1, len(seen)):.0f} % of the time",
                  f"Display {shown['displayHz']:.0f} Hz; the window was given {refresh} refreshes a second before and after the session. "
                  f"The app drew {len(frames) / seconds:.0f} frames a second"]
    lines += [f"Graphics card idle {100 * idle:.0f} %. Of its working time: " + ', '.join(f'{k} {100 * v:.0f} %' for k, v in shares.items()),
              'GPU time per frame: ' + ("p50 {:.1f}, p95 {:.1f} ms".format(*np.percentile(frames[:, 1], (50, 95))) if len(frames) else 'not measured'),
              'Frames: ' + ', '.join(f"{100 * v['share']:.0f} % {k} ({v['gpuMs']:.1f} ms)" for k, v in row['frames'].items()),
              '', 'Responses as n: p50 / p95 ms, by the clock state at the answering frame', clock.table([row]),
              'All frames: ' + '; '.join(f"{k} {c['all']['n']}: {c['all']['p50']:.0f} / {c['all']['p95']:.0f} ms" for k, c in row['clocks'].items())]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('start', type=Path)
    parser.add_argument('places', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--size', choices=['1050x720', '1440x900'], default='1050x720')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error('This puts a window on the main display. Start it yourself, from a terminal')
    if args.output.exists():
        parser.error(f'Use a new folder: {args.output}')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    reader, states = args.output.with_suffix('.gpu_states'), args.output.with_suffix('.states.log')
    subprocess.run(['clang', '-fobjc-arc', '-framework', 'Foundation', '-lIOReport', '-o', reader, ROOT / 'scripts/gpu_states.m'], check=True)
    print('Waiting until no other test runs on this machine ...', flush=True)
    with dev_job.acquire('shown-rehearsal', wait=True), states.open('w') as log:
        print('Starting. Leave mouse and keyboard alone until the window closes.', flush=True)
        sampler = subprocess.Popen([reader, '3600'], stdout=log)
        try:
            code = subprocess.run([sys.executable, ROOT / 'scripts/realtime_workloads.py', 'P1', args.start, args.output, '--places', args.places,
                                   '--recut', '--size', args.size, '--shown'], cwd=ROOT).returncode
        finally:
            sampler.terminate()
            sampler.wait()
            reader.unlink()
    if not (args.output / 'live.json').is_file():
        raise SystemExit(code or 1)
    text = report(args.output, states)
    (args.output / 'shown.txt').write_text(text + '\n')
    print('\n' + text)
    raise SystemExit(code)


if __name__ == '__main__':
    main()
