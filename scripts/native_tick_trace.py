#!/usr/bin/env python3
"""The Native gate's instrument: Python executed inside the complete physics tick, by call tracing.

  native_tick_trace.py PACKAGE --out OUT.json [--scenario idle|cut] [--ticks 80] [--top 40]
  native_tick_trace.py PACKAGE --out OUT.json --native [--seconds 6]

The gate (docs/current-status.md, Sandbox): zero Python calls and callbacks inside the complete physics tick on
every participating thread; a Python caller waiting on one native call is allowed. Sampling is not evidence, so
this counts events: ``sys.setprofile`` on the tick thread and ``threading.setprofile_all_threads`` on every other
thread, for the whole of each tick boundary.

Boundary. One ``EpisodeLoop.step`` with publication switched off: the sampled goal's physical command handling,
the tick itself (``tick_uncommitted``) and every commit it makes. Counted per tick:

* ``pythonCalls``: Python frames entered below the boundary frame on the tick thread (a ``call`` event);
* ``otherThreadPythonCalls``: Python frames entered on any other thread while a boundary is open;
* ``cCalls``: calls from Python into compiled code below the boundary (crossings; zero or one when native).

A tick passes when ``pythonCalls`` and ``otherThreadPythonCalls`` are zero. The report lists calls per tick by
tick kind (median, maximum), the modules and functions that made them, and the share of ticks that pass. Tracing
slows the tick several-fold: it reports no timing. Measure speed with ``scripts/live_tick_profile.py``.

``--native`` is the same gate on the resident native world in the real process (``physics_episode.py``): a
``NativeEpisodeRunner`` runs the package for ``--seconds`` with goals on both hands, a pause and a resume, counting
Python call events per thread. It reports the tick thread's OS id, whether any Python thread has that id, the Python
calls counted on it, the publisher's and the mailbox threads' counts (I/O, reported separately) and the runner's
``pythonEntries``; it exits 0 only when the tick thread's count is zero. It reports no timing beyond the tick
percentiles of the traced run.

Scenarios run on a fork of the package's saved state, as ``tests/test_surgical_episode_tool_matrix.py`` opens it:
``idle`` advances with empty hands; ``cut`` (a prepared start with ``registered-site.json`` beside it) activates
the CUSA at its stand-off, cuts 2 mm into the registered site at 1 mm/s, deactivates and idles.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TickTrace:
    """Counts Python and compiled calls made inside ``boundary`` (a code object) on every thread."""

    def __init__(self, boundary):
        self.boundary = boundary
        self.thread = threading.get_ident()
        self.depth = 0          # > 0 while the tick thread is below the boundary frame
        self.open = False
        self.ticks = []         # one dict per boundary
        self.functions = Counter()
        self.c_functions = Counter()
        self.current = None

    def _observe(self, frame, event, arg):
        if threading.get_ident() != self.thread:
            if self.open and event == 'call':
                self.current['otherThreadPythonCalls'] += 1
                code = frame.f_code
                self.functions[(code.co_filename, code.co_name)] += 1
            return
        if event == 'call':
            if frame.f_code is self.boundary and not self.open:
                self.open, self.depth = True, 0
                self.current = {'pythonCalls': 0, 'otherThreadPythonCalls': 0, 'cCalls': 0}
                return
            if self.open:
                self.depth += 1
                self.current['pythonCalls'] += 1
                code = frame.f_code
                self.functions[(code.co_filename, code.co_name)] += 1
        elif event == 'return':
            if self.open:
                if self.depth == 0 and frame.f_code is self.boundary:
                    self.open = False
                    self.ticks.append(self.current)
                else:
                    self.depth -= 1
        elif event == 'c_call' and self.open:
            self.current['cCalls'] += 1
            self.c_functions[getattr(arg, '__module__', None) or '?', getattr(arg, '__qualname__', repr(arg))] += 1

    def __enter__(self):
        threading.setprofile_all_threads(self._observe)
        sys.setprofile(self._observe)
        return self

    def __exit__(self, *exc):
        sys.setprofile(None)
        threading.setprofile_all_threads(None)


def open_fork(package):
    from resectionlab.desktop_bridge import BridgeSession, _Request
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        ident = session.execute('loadCase', {'path': str(Path(package).resolve())}, _Request('trace'), lambda *a, **k: None)['caseHash']
        session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState',
                                              'practiceHistory': 'selected'}, _Request('trace'), lambda *a, **k: None)
        return session.surgical_sessions[ident][1].fork()
    finally:
        session.close()


def _goals(scenario, engine, package):
    """(label, goal or None, ticks) phases; a goal runs until the hand has none, at most ``ticks``."""
    if scenario == 'idle':
        return [('idle', None, None)]
    import numpy as np
    from scipy.spatial.transform import Rotation
    site = json.loads((Path(package).parent / 'registered-site.json').read_text())
    slot = engine.state['slots']['right']
    quat = list(slot['quaternion'])
    axis = Rotation.from_quat(quat).apply([0., 0., 1.])
    cut = {'amplitude': 1., 'aspiration': .5}
    deep = (np.asarray(site['posedPiaRasMm'], float) + 2. * axis).tolist()
    return [('activate', {'kind': 'activate', 'slot': 'right', 'parameters': cut}, 4),
            ('cut', {'kind': 'move', 'slot': 'right', 'apply': True, 'parameters': cut, 'speedMmPerSecond': 1.,
                     'pose': {'position': deep, 'quaternion': quat}}, 400),
            ('deactivate', {'kind': 'deactivate', 'slot': 'right'}, 4),
            ('idle', None, None)]


def run(package, scenario, ticks, top):
    from resectionlab.surgical_episode_loop import EpisodeLoop
    engine = open_fork(package)
    loop = EpisodeLoop(engine)
    phases, labels = _goals(scenario, engine, package), []
    trace = TickTrace(EpisodeLoop.step.__code__)
    with trace:
        for label, goal, limit in phases:
            if goal is None:
                for _ in range(ticks):
                    loop.step(); labels.append((label, loop.rows[-1]['kind']))
                continue
            loop.set_goal(goal)
            for _ in range(limit):
                if not loop.goals and not loop.pending_slots():
                    break
                loop.step(); labels.append((label, loop.rows[-1]['kind']))
    loop.close()
    assert len(labels) == len(trace.ticks), (len(labels), len(trace.ticks))
    by = {}
    for (label, kind), tick in zip(labels, trace.ticks):
        by.setdefault(f'{label}/{kind}', []).append(tick)
    summary = {}
    for name, rows in by.items():
        calls = [r['pythonCalls'] + r['otherThreadPythonCalls'] for r in rows]
        summary[name] = {'ticks': len(rows), 'passing': sum(1 for c in calls if c == 0),
                         'pythonCallsMedian': statistics.median(calls), 'pythonCallsMax': max(calls),
                         'otherThreadPythonCalls': sum(r['otherThreadPythonCalls'] for r in rows),
                         'cCallsMedian': statistics.median(r['cCalls'] for r in rows)}
    modules = Counter()
    for (filename, _), count in trace.functions.items():
        path = Path(filename)
        modules[path.name if 'resectionlab' in path.parts else path.parts[-2] + '/' + path.name
                if len(path.parts) > 1 else filename] += count
    total = sum(trace.functions.values())
    n = len(trace.ticks)
    return {'schema': 'resectionlab.native-tick-trace.v1', 'package': str(package), 'scenario': scenario,
            'boundary': 'EpisodeLoop.step, publication off', 'ticks': n,
            'passingTicks': sum(1 for t in trace.ticks if not t['pythonCalls'] + t['otherThreadPythonCalls']),
            'gate': 'PASS' if n and total == 0 else 'FAIL',
            'pythonCallsPerTick': total / n if n else None,
            'cCallsPerTick': sum(t['cCalls'] for t in trace.ticks) / n if n else None,
            'byPhase': summary,
            'modules': [{'module': m, 'callsPerTick': round(c / n, 2)} for m, c in modules.most_common(top)],
            'functions': [{'file': Path(f).name, 'function': fn, 'callsPerTick': round(c / n, 2)}
                          for (f, fn), c in trace.functions.most_common(top)],
            'compiled': [{'module': m, 'function': fn, 'callsPerTick': round(c / n, 2)}
                         for (m, fn), c in trace.c_functions.most_common(top)]}


def run_native(package, seconds):
    """The Native gate in the real process: a ``NativeEpisodeRunner`` on the package for ``seconds`` with goals on both
    hands, tracing every Python call event per thread (``RESECTIONLAB_NATIVE_TICK_TRACE=1``). The tick thread is a C++
    thread with no Python thread state: its OS id is reported with whether any Python thread has it and the Python calls
    counted on it, beside the publisher's and the mailbox threads' counts and the runner's own ``pythonEntries``."""
    import os
    import time
    os.environ['RESECTIONLAB_NATIVE_TICK_TRACE'] = '1'
    from resectionlab import physics_world
    from resectionlab.desktop_bridge import BridgeSession, _Request
    from resectionlab.physics_episode import NativeEpisodeRunner
    if not physics_world.available():
        raise SystemExit('the native physics world is not available: ' + str(physics_world.unavailable_reason()))
    session = BridgeSession(Path(tempfile.mkdtemp()))
    request = lambda op, **a: session.execute(op, a, _Request('native-trace'), lambda *x, **k: None)  # noqa: E731
    try:
        ident = request('loadCase', path=str(Path(package).resolve()))['caseHash']
        reply = request('surgicalRehearsal', caseHash=ident, command='resumeSavedState', practiceHistory='selected')
        before = session.surgical_sessions[ident][1].state_id
        engine = session.surgical_sessions[ident][1]
        quat = list(engine.state['slots']['right']['quaternion'])
        left, right = (engine.state['slots'][name]['position'] for name in ('left', 'right'))
        runner = NativeEpisodeRunner('native-trace', real_time=True)
        events, out = [], {}
        args = {'caseHash': ident, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': reply['view']['stateId']}
        import threading
        thread = threading.Thread(target=lambda: out.update(summary=runner.run(
            session, args, events.append, lambda kind, data: None)), name='native-trace-publisher')
        thread.start()
        while not any(e['kind'] == 'started' for e in events) and thread.is_alive():
            time.sleep(.02)
        goal = lambda **g: runner.post('setGoal', goal=g)  # noqa: E731
        step = [right[0] + 3., right[1] + 3., right[2] - 3.]
        goal(kind='activate', slot='right', parameters={'amplitude': 1., 'aspiration': .5})
        goal(kind='move', slot='right', pose={'position': step, 'quaternion': quat}, speedMmPerSecond=5.)
        goal(kind='steer', slot='left', velocityMmPerSecond=[0., 0., 2.])
        time.sleep(seconds / 2.)
        goal(kind='deactivate', slot='right')
        runner.post('pauseEpisode')
        time.sleep(.25)
        runner.post('resumeEpisode')
        time.sleep(seconds / 2.)
        runner.post('stopEpisode', reason='Trace complete.')
        thread.join(120)
        summary = out.get('summary')
        if summary is None or 'nativeGate' not in summary:
            raise SystemExit('the native episode returned no gate evidence')
        gate = summary['nativeGate']
        return {'schema': 'resectionlab.native-tick-trace.v2', 'package': str(package), 'mode': 'native',
                'seconds': seconds, 'ticks': summary['ticks'], 'tickMs': summary['tickMs'],
                'committedPracticeEndpointUnchanged': session.surgical_sessions[ident][1].state_id == before,
                'gate': 'PASS' if gate['passes'] and not gate['tickThreadPythonCalls'] else 'FAIL', **gate}
    finally:
        session.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--scenario', choices=('idle', 'cut'), default='idle')
    parser.add_argument('--ticks', type=int, default=80, help='idle ticks (each idle phase)')
    parser.add_argument('--top', type=int, default=40)
    parser.add_argument('--native', action='store_true',
                        help='trace a native-world episode in this process (the Native gate on the resident world)')
    parser.add_argument('--seconds', type=float, default=6., help='--native: how long the episode runs')
    args = parser.parse_args(argv)
    if args.native:
        report = run_native(args.package, args.seconds)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1))
        print(json.dumps({k: report[k] for k in ('gate', 'ticks', 'tickThreadId', 'tickThreadIsPythonThread',
                                                 'tickThreadPythonCalls', 'pythonEntries', 'publisherPythonCalls',
                                                 'mailboxPythonCalls', 'committedPracticeEndpointUnchanged')}, indent=1))
        return 0 if report['gate'] == 'PASS' else 1
    report = run(args.package, args.scenario, args.ticks, args.top)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: report[k] for k in ('gate', 'ticks', 'passingTicks', 'pythonCallsPerTick', 'cCallsPerTick',
                                             'byPhase')}, indent=1))
    return 0 if report['gate'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
