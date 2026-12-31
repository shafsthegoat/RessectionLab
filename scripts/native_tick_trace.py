#!/usr/bin/env python3
"""The Native gate's instrument: Python executed inside the complete physics tick, by call tracing.

  native_tick_trace.py PACKAGE --out OUT.json [--scenario idle|cut] [--ticks 80] [--top 40]
  native_tick_trace.py PACKAGE --out OUT.json --native [--seconds 6] [--release]
  native_tick_trace.py RECORDING --out OUT.json --replay [--pace] [--workers 4] [--permute] [--restore-at T] [--repeat 5]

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

``--replay`` is not a gate: it replays a native episode recorded in the app (``RESECTIONLAB_NATIVE_RECORD_DIR`` names a
directory; ``physics_episode.py`` writes the scene's inputs, the baseline snapshot, the command log with the revision
each command was applied at and the final digest) unpaced on this thread, tick by tick, timing each family as the
runner does, and reports per tick and in aggregate (by phase: ``cut`` while a hand's goal drives an active tool,
``idle`` otherwise; and by situation, S5: ``hold/`` or ``none/`` for a placed or holding instrument in the field, then
``still``, ``free``, ``indent``, ``cut`` or ``irrigate`` for what the other tools did) the family split and the soft family's per-region, per-stage report (topology, setup, projection,
CG, rounds, iterations, elements, pieces, nodes, active contacts, whether the region solved or was at rest). It exits
1 unless the replay ends on the recorded final digest. ``--workers``/``--permute`` set the solver's execution options
(never state); ``--restore-at T`` snapshots the world after tick T and continues the log in a fresh world restored
from that snapshot; ``--repeat N`` replays N times and reports the per-statistic medians.
``--pace`` releases recorded commands and ticks at the recording's clock rate and measures wall time
through publication. Overruns carry forward. This includes replay bookkeeping and excludes the UI.
``--audit-states FIRST LAST`` hashes each archive and its contact reactions in a separate accuracy run.
``--contact-history FIRST LAST`` includes every contact round and CG residual for that inclusive tick range.
The trace includes the active rows after each round, changes in sample occupancy per tick, and PCG coefficients
by component (alpha and incoming beta) for estimating extremal Ritz values. Use a separate run for timings.

On zero-tick starts, ``--law-override ogden-elastic-1`` keeps the recorded soft stepping and failure policies.
For Q4 zero-tick baselines, ``--law-override rotation|ogden-1|ogden-1-layers`` selects soft revision 2, revision 2
with Ogden brain, or revision 4 with Ogden brain, respectively; ``solver-2`` (S8) declares the soft family's solver
revision 2 (contact rounds decided by inexact solves) on the recorded baseline. ``contact-4`` (S10) integrates
pressure over the nodes supporting the recorded surface (1 or 3), including resumed starts.
``solver-3`` (S11) preserves resumed starts and declares factor-preconditioned contact.
``solver-4`` factors small contact systems synchronously. Both report factor work per pass.
``atomic-4`` to ``atomic-9`` declare the corresponding failure policy on the recorded start (any tick);
``coupling-2`` (S16) the brain-dura coupling with failure policy 3.
Use coupling-{1,2,3}-atomic-5 for each interface under failure policy 5.
Each override also runs with a different worker count,
opposite task order and mid-session restore. Only these runs consult or write expected-LAW.json. All other archives
and expectations are left alone.

Scenarios run on a fork of the package's saved state, as ``tests/test_surgical_episode_tool_matrix.py`` opens it:
``idle`` advances with empty hands; ``cut`` (a prepared start with ``registered-site.json`` beside it) activates
the CUSA at its stand-off, cuts 2 mm into the registered site at 1 mm/s, deactivates and idles.
"""
from __future__ import annotations

import argparse
import itertools
from functools import lru_cache
import math
import json
import statistics
import sys
import tempfile
import threading
import time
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


def run_native(package, seconds, release=False):
    """The Native gate in the real process: a ``NativeEpisodeRunner`` on the package for ``seconds`` with goals on both
    hands, tracing every Python call event per thread (``RESECTIONLAB_NATIVE_TICK_TRACE=1``). The tick thread is a C++
    thread with no Python thread state: its OS id is reported with whether any Python thread has it and the Python calls
    counted on it, beside the publisher's and the mailbox threads' counts and the runner's own ``pythonEntries``."""
    import os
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
        if release:
            goal(kind='letGo', slot='right')
        time.sleep(seconds / 2.)
        runner.post('stopEpisode', reason='Trace complete.')
        thread.join(120)
        summary = out.get('summary')
        if summary is None or 'nativeGate' not in summary:
            raise SystemExit('the native episode returned no gate evidence')
        gate = summary['nativeGate']
        released = [e['revision'] for e in events if e['kind'] == 'goal' and e.get('goal') == 'letGo'
                    and e.get('status') in ('done', 'accepted') and e.get('slot') == 'right']
        observed = not release or bool(released and released[0] < summary['ticks'])
        return {'schema': 'resectionlab.native-tick-trace.v2', 'package': str(package), 'mode': 'native',
                'seconds': seconds, 'ticks': summary['ticks'], 'tickMs': summary['tickMs'],
                'committedPracticeEndpointUnchanged': session.surgical_sessions[ident][1].state_id == before,
                **({'releaseRevisions': released} if release else {}),
                'gate': 'PASS' if observed and gate['passes'] and not gate['tickThreadPythonCalls'] else 'FAIL', **gate}
    finally:
        session.close()


SOFT_STAGES = ('topology', 'setup', 'project', 'cg', 'step', 'fringe', 'prepare', 'wait')


def _percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q / 100. * (len(ordered) - 1)))))]


def _stats(values):
    return {'n': len(values), 'p50': _percentile(values, 50), 'p95': _percentile(values, 95),
            'max': max(values) if values else None, 'mean': sum(values) / len(values) if values else None}


def archive_sections(data, *, versions=None):
    """The sections of a physics world archive (world.hpp): {name: sha256 of the section's bytes}, families by name.

    Lets a replay compare family by family, so a family the recording did not have (an optional family still in its
    registration state is left out of an archive) is reported apart from the families it had."""
    import hashlib
    import struct
    pos = 8 + 4   # magic, archive format

    def u64(at):
        return struct.unpack_from('<Q', data, at)[0]

    def section(at):
        n = u64(at)
        tag = data[at + 8:at + 8 + n].decode()
        at += 8 + n + 4
        length = u64(at)
        return tag, at + 8, at + 8 + length

    out = {}
    for _ in range(3):   # world, clock, hands
        tag, body, end = section(pos)
        out[tag] = hashlib.sha256(data[body:end]).hexdigest()
        pos = end
    tag, body, end = section(pos)
    if tag != 'families':
        raise ValueError('not a physics world archive: ' + tag)
    count, at = u64(body), body + 8
    for _ in range(count):
        name, start, stop = section(at)
        if versions is not None:
            versions[name] = struct.unpack_from('<I', data, start - 12)[0]
        out['family:' + name] = hashlib.sha256(data[start:stop]).hexdigest()
        at = stop
    return out


def expectation_path(recording, override):
    return Path(recording) / (f'expected-{override}.json' if override else 'expected.json')


def expected_final(recording, override=None):
    """The digest and sections a replay of ``recording`` must end on: the last rebaseline (``expected.json``, written by
    ``--rebaseline`` when a declared change of the physics changes the session) or else the recorded final state."""
    recording = Path(recording)
    meta = json.loads((recording / 'recording.json').read_text())
    expected = expectation_path(recording, override)
    if expected.exists():
        entry = json.loads(expected.read_text())['baselines'][-1]
        return entry['digest'], entry['sections'], 'rebaseline ' + entry['commit']
    if override:
        return None, {}, 'no expectation yet for ' + override
    return meta['finalDigest'], archive_sections((recording / 'final.bin').read_bytes()), 'recorded'


def compare_sections(expected, got):
    """(matches, differing, extra): every expected section equal; ``extra`` are families the expectation lacks."""
    differing = sorted(k for k in expected if got.get(k) != expected[k])
    extra = sorted(k for k in got if k not in expected)
    return not differing, differing, extra


def situation(world, removed):
    """What the tick was doing, for the per-situation split of a replay (S5): ``hold`` when a placed instrument or a
    holding grasp is in the field, then what the other tools did: ``cut`` (sub-samples removed), ``irrigate``
    (liquid irrigated or aspirated), ``indent`` (a moving tool with soft rows), ``free`` (a tool moved without soft
    rows), ``still`` (nothing moved); e.g. ``hold/still``, ``none/cut``. Also returns the per-hand facts it used."""
    hold = bool(world.grasp is not None and (world.grasp.placed() or any(
        world.grasp.hand(s)['holding'] for s in ('left', 'right'))))
    hands, moving, indent, wet = [], False, False, False
    for slot in ('left', 'right'):
        c = world.contact.hand(slot) if world.contact is not None else {}
        g = world.grasp.hand(slot) if world.grasp is not None else {}
        f = world.fluid.hand(slot) if getattr(world, 'fluid', None) is not None else {}
        holding = bool(g.get('holding'))
        moved = float(c.get('movedMm') or 0.)
        rows = int(c.get('rows') or 0)
        liquid = float(f.get('irrigatedMm3') or 0.) + float(f.get('aspiratedMm3') or 0.)
        hands.append({'instrument': c.get('instrument', ''), 'holding': g.get('kind', '') if holding else '',
                      'movedMm': moved, 'rows': rows, 'candidates': int(c.get('softCandidates') or 0),
                      'mergedRows': int(c.get('mergedRows') or 0), 'budgetHit': bool(c.get('budgetHit')),
                      'liquidMm3': liquid})
        if holding and g.get('kind') == 'placed':
            continue   # the hand that carries a placed hold is the hold, not a second tool
        moving |= moved > 1e-9
        indent |= moved > 1e-9 and rows > 0
        wet |= liquid > 0.
    other = ('cut' if removed else 'irrigate' if wet else 'indent' if indent else 'free' if moving else 'still')
    return ('hold/' if hold else 'none/') + other, hands


def override_start(original, inputs, meta, override):
    """Switch contact on the recorded start or rebuild a zero-tick constitutive baseline.

    Carry forward the recorded grid (including owners), hands and other families.
    Re-prime iff the recording already had active elements. A linear-law history
    cannot be read as Gauss-point stresses. Never modify a recording in place.
    """
    if override in ('coupling-1-atomic-5', 'coupling-2-atomic-5', 'coupling-3-atomic-5'):
        original.soft.set_parameters({'failureRevision': 5, 'couplingRevision': int(override.split('-')[1])})
        return None, original.snapshot()
    if override in ('atomic-4', 'atomic-5', 'atomic-6', 'atomic-7', 'atomic-8', 'atomic-9', 'coupling-2'):
        # Preserve the recorded start, including a resumed state. Coupling 2 requires failure policy 3.
        original.soft.set_parameters({'failureRevision': int(override[-1])} if override != 'coupling-2' else
                                     {'failureRevision': 3, 'couplingRevision': 2})
        return None, original.snapshot()
    import struct
    from resectionlab import physics_world
    native = physics_world.module()
    if not override.startswith('stiffness-') and override not in ('rotation', 'ogden-1', 'ogden-1-layers', 'ogden-elastic-1', 'solver-2', 'solver-3', 'solver-4', 'atomic-2', 'atomic-3', 'sheet-2', 'contact-4', 'projection-2', 'projection-3', 'aperture-2', 'contact-10-11'):
        raise ValueError('unknown law override')
    if override in ('atomic-2', 'atomic-3', 'sheet-2'):
        params = {'failureRevision': 2 if override == 'atomic-2' else 3}
        if override == 'sheet-2':
            params['sheetRevision'] = 2
        original.soft.set_parameters(params)
        return None, original.snapshot()
    if override in ('solver-3', 'solver-4'):
        original.set_solver_revision(int(override[-1]))
        return None, original.snapshot()
    if override == 'contact-4':
        # A resumed episode can start on a nonzero clock. Retain its material,
        # constitutive history and sampling surface. Only future contact changes.
        params = original.contact.parameters()
        original.set_contact_revision(4, params.get('surfaceRevision', params['lawRevision']))
        return None, original.snapshot()
    if override in ('projection-2', 'projection-3'):
        # Contact 11 (O1) bounds the motion driven by the previous tissue or body reaction before the sweep; Contact 12 is
        # a new world's law. A world parameter; the recorded start keeps everything else.
        original.contact.set_parameters({**original.contact.parameters(), 'projectionRevision': int(override[-1])})
        return None, original.snapshot()
    if original.ticks:
        raise ValueError('law override requires a zero-tick recording')
    if override in ('aperture-2', 'contact-10-11'):
        # Contact 10 (O1): paired electrodes and blunt jaws sweep tissue while closing. A declaration of the instrument
        # entries (physics_world._instrument_input under RESECTIONLAB_NATIVE_APERTURE=2), so the scene is rebuilt and only
        # the contact family of the fresh world replaces the recorded one; every other family keeps the recorded start.
        blunt = {'electrode', 'serrated-jaw', 'gripping-cup', 'fine-jaw', 'clip-seat', 'dressing-jaw', 'needle-jaw'}
        for entry in inputs[3]:
            shape = entry.get('toolShape') or {}
            if shape.get('maxAperture', 0) > 0 and sum(part['form'] in blunt for part in shape['parts']) == 2:
                entry.setdefault('gripForceCapN', 1.)
                entry.setdefault('gripStiffnessNPerMm', .1)
                entry['apertureRevision'] = 2
        scene = native.Scene(*inputs)
        world = native.World(scene, meta['hands'], float(meta['rateHz']))
        if override == 'contact-10-11':
            world.contact.set_parameters({**world.contact.parameters(), 'projectionRevision': 2})
        keep = 'contact'
    else:
        keep = 'soft'
    if keep == 'contact':
        pass
    elif override == 'solver-2':
        original.soft.set_parameters({'solverRevision': 2})
        return None, original.snapshot()
    if override == 'rotation':
        original.soft.set_parameters({'lawRevision': 2})
        return None, original.snapshot()
    primed = any(len(original.soft.nodes(name)['u']) for name in original.soft.regions)
    if keep == 'contact':
        regions = None
    else:
        regions = inputs[5]['regions']
    if keep == 'soft':
        index = next(i for i, r in enumerate(regions) if r['name'] == 'brain')
        elastic = override == physics_world.OGDEN_ELASTIC
        if override.startswith('stiffness-'):
            scale = float(override.split('-', 1)[1])
            if not math.isfinite(scale) or scale <= 0:
                raise ValueError('a stiffness factor is a finite number above zero')
            regions[index] = {**regions[index], 'youngPa': [scale * value for value in regions[index]['youngPa']]}
        else:
            regions[index] = physics_world.ogden_brain(regions[index], inputs[2],
                                                        brain_law=override if elastic else 'ogden-1')
        params = original.soft.parameters
        if params['failureRevision'] == 1:
            # Historical policy 1 can only be selected at construction.
            # A new world otherwise takes today's failure policy.
            inputs[5]['failureRevision'] = 1
        scene = native.Scene(*inputs)
        world = native.World(scene, meta['hands'], float(meta['rateHz']))
        if not elastic and not override.startswith('stiffness-'):  # preserve the two historical Q4 overrides
            params['lawRevision'] = 4 if override == 'ogden-1-layers' else 2
        world.soft.set_parameters(params)

    # Parse only the tagged envelope (world.cpp). The binding validates
    # original before this operation and validates the new archive on restore.
    def split(data):
        def section(at):
            n, = struct.unpack_from('<Q', data, at)
            tag = data[at+8:at+8+n].decode()
            size, = struct.unpack_from('<Q', data, at+12+n)
            return tag, at+20+n, at+20+n+size

        _, _, header = section(12)
        _, _, clock = section(header)
        _, _, hands = section(clock)
        tag, body, end = section(hands)
        if tag != 'families' or end != len(data):
            raise ValueError('unexpected native archive')
        blocks = {}
        at = body + 8
        while at < end:
            name, _, stop = section(at)
            blocks[name] = data[at:stop]
            at = stop
        return data[:header], data[header:body-8], data[body:body+8], blocks

    prefix, _, _, new = split(world.snapshot())
    _, middle, count, old = split(original.snapshot())
    if keep not in old:
        raise ValueError(f'recording has no {keep} family')
    old[keep] = new[keep]
    body = count + b''.join(old.values())
    world.restore(prefix + middle + struct.pack('<Q', len(body)) + body)
    if primed:
        world.prime()
    return scene, world.snapshot()


@lru_cache(maxsize=32)
def _gauss_gradients(edges):
    import numpy as np
    corners = np.array(list(itertools.product((-1., 1.), repeat=3)))
    xi = corners / np.sqrt(3.)
    terms = 1. + xi[:, None, :] * corners[None, :, :]
    gradients = corners[None, :, :] / 4. * terms.prod(axis=2)[:, :, None] / terms
    return gradients @ np.linalg.inv(np.asarray(edges).reshape(3, 3))


def gauss_audit(soft, region):
    """Report measure and location in rest RAS. Each retained piece has its own eight points."""
    import numpy as np
    pieces = soft.pieces(region)
    idx = pieces['nodes']
    if not len(idx):
        return dict(points=0, nonpositive=0, nonfinite=0, minJ=None)
    nodes = soft.nodes(region)
    ref = nodes['rest'][idx[0]]
    # Hex8 c = 4i + 2j + k, one edge matrix for the region's regular lattice.
    edges = (ref[[4, 2, 1]] - ref[0]).T
    g = _gauss_gradients(tuple(edges.ravel()))
    u = nodes['u'][idx]
    f = u.transpose(0, 2, 1)[:, None] @ g
    f[..., range(3), range(3)] += 1.
    a, b, c = f[..., 0, :], f[..., 1, :], f[..., 2, :]
    det = (a[..., 0] * (b[..., 1]*c[..., 2] - b[..., 2]*c[..., 1])
           - a[..., 1] * (b[..., 0]*c[..., 2] - b[..., 2]*c[..., 0])
           + a[..., 2] * (b[..., 0]*c[..., 1] - b[..., 1]*c[..., 0]))
    finite = np.isfinite(det)
    i, j = np.unravel_index(np.where(finite, det, -np.inf).argmin(), det.shape)
    origin = nodes['rest'][idx[i, 0]]
    xi = (2*np.array([j >> 2, (j >> 1) & 1, j & 1])-1.) / np.sqrt(3.)
    return dict(points=det.size, nonpositive=int((det <= 0.).sum()), nonfinite=int((~finite).sum()),
                minJ=float(det[i, j]) if finite[i, j] else None, gid=int(pieces['gid'][i]),
                anchor=int(pieces['anchor'][i]), gauss=int(j), restRasMm=(origin + edges @ ((1. + xi)/2.)).tolist())


def wait_for_tick(origin, revision, rate):
    """Release tick one immediately. A late tick never shifts the next deadline."""
    delay = revision / rate - (time.perf_counter() - origin)
    if delay > 0:
        time.sleep(delay)


def state_audit(world, regions):
    """Cover the archive and the reported reactions that are transient between ticks."""
    import hashlib
    import struct

    reactions = hashlib.sha256()
    if world.contact is not None:
        for slot in ('left', 'right'):
            hand = world.contact.hand(slot)
            for key in ('forceN', 'torqueNmm', 'softForceN', 'softTorqueNmm'):
                reactions.update(struct.pack('<3d', *hand[key]))
    for name in regions:
        report = world.soft.report(name)
        forces = report['contactForces']
        reactions.update(struct.pack('<ddQ', report['anatomyForceN'], report['layerForceN'], len(forces)))
        reactions.update(struct.pack(f'<{len(forces)}d', *forces))
    return {'archive': hashlib.sha256(world.snapshot()).hexdigest(), 'reactions': reactions.hexdigest()}


def replay_once(recording, workers=4, permute=False, restore_at=None, detail=True, override=None, audit=False,
                metadata=None, contact_history=None, audit_inversions=False, pace=False, audit_states=None,
                start=None, observe=None):
    """Return the tick rows, replayed digest, recorded digest and final archive.

    Offline scoring may resume from (tick, snapshot). The observer receives
    the starting world and then each completed tick. True ends the segment.
    """
    import pickle
    from resectionlab import physics_world, simulation_profile
    native = physics_world.module()
    if native is None:
        raise SystemExit('the native physics world is not available: ' + str(physics_world.unavailable_reason()))
    recording = Path(recording)
    meta = json.loads((recording / 'recording.json').read_text())
    with open(recording / 'scene.pkl', 'rb') as stream:
        inputs = pickle.load(stream)
    scene = simulation_profile.replay_scene(native, inputs, meta)
    if metadata is not None and 'simulationProfile' in meta:
        metadata.update(simulationProfile=meta['simulationProfile'], profiledSceneDigest=scene.profile_digest)
    baseline = (recording / 'baseline.bin').read_bytes()
    rate = float(meta['rateHz'])
    # Before empty Rigid was explicit, Contact 6 accompanied three
    # different laws. The final section can disambiguate a recorded start.
    versions = {}
    archive_sections((recording / 'final.bin').read_bytes(), versions=versions)
    omitted_rigid = versions.get('rigid', 0)
    if omitted_rigid not in (4, 5, 6, 7):
        omitted_rigid = 0

    def fresh(snapshot):
        world = native.World(scene, meta['hands'], rate)
        world.restore(snapshot, omitted_rigid=omitted_rigid)
        if world.soft is not None:
            world.soft.set_parameters({'workers': int(workers), 'permuteTasks': bool(permute)})
        return world

    world = fresh(baseline)
    if override:
        changed_scene, baseline = override_start(world, simulation_profile.replay_inputs(inputs, meta), meta, override)
        if changed_scene is not None:
            scene = changed_scene
        world = fresh(baseline)
    if metadata is not None:
        if pace:
            metadata['paced'] = True
        if audit_states:
            metadata['auditStates'] = list(audit_states)
        metadata['rateHz'] = rate
        metadata['solverRevision'] = world.soft.parameters['solverRevision'] if world.soft is not None else None
        metadata['failureRevision'] = world.soft.parameters.get('failureRevision', 1) if world.soft is not None else None
        metadata['couplingRevision'] = world.soft.parameters.get('couplingRevision', 1) if world.soft is not None else None
        metadata['sheetRevision'] = world.soft.parameters.get('sheetRevision', 1) if world.soft is not None else None
    by_revision = {}
    for revision, seq, command in meta['log']:
        by_revision.setdefault(int(revision), []).append((int(seq), command))
    publication = native.Publication()
    regions = list(world.soft.regions) if world.soft is not None else []
    ticks, stopped, full, last_goal = [], False, True, None
    first = 0
    if start is not None:
        first = int(start[0])
        if not 0 <= first <= int(meta['revision']):
            raise ValueError('resume tick outside the recording')
        world = fresh(start[1])
        last_goal = max((r for r, given in by_revision.items() if r < first and
                         any(c['command'] == 'setGoal' for _, c in given)), default=None)
    if observe is not None and observe(world, first, None):
        return ticks, world.digest(), meta['finalDigest'], world.snapshot()
    origin = time.perf_counter() if pace else None
    for revision in range(first, int(meta['revision']) + 1):
        if pace and revision < int(meta['revision']):
            wait_for_tick(origin, revision, rate)
        for seq, command in by_revision.get(revision, ()):
            name = command['command']
            if name == 'setGoal':
                world.set_goal(command['goal'], seq)
            elif name == 'cancelGoal':
                world.cancel_goal(command['slot'], seq, command.get('reason', ''))
            elif name == 'reset':
                world.restore(baseline, omitted_rigid=omitted_rigid)
                full = True
            elif name == 'stop':
                stopped = True
                break
        if stopped or revision == int(meta['revision']):
            break
        if restore_at is not None and revision == int(restore_at):
            snapshot = world.snapshot()
            world = fresh(snapshot)
            if override and world.snapshot() != snapshot:
                raise SystemExit(f'law override restore changed state at tick {revision}')
            full = True
        trace = contact_history and contact_history[0] <= revision + 1 <= contact_history[1]
        if contact_history and world.soft is not None:
            if trace and (revision + 1 == contact_history[0] or full):
                world.soft.trace_contacts(True)
            elif revision == contact_history[1]:
                world.soft.trace_contacts(False)
        if trace and world.grid is not None:
            previous_masks = dict(zip(*world.grid.edited()))
        result, ms = world.tick_timed(publication, revision + 1, full)
        publication.take()
        if pace:
            completed = (time.perf_counter() - origin) * 1000.
        full = False
        # The phase: ``cut`` while the session drives a tool (a goal applied within the last second), else ``idle``.
        if any(command['command'] == 'setGoal' for _, command in by_revision.get(revision, ())):
            last_goal = revision
        cutting = last_goal is not None and revision - last_goal < rate
        row = {'tick': revision + 1, 'phase': 'cut' if cutting else 'idle', 'ms': ms,
               'removed': sum(int(o.get('removedSubSamples') or 0) for o in result.get('outcomes', ()))}
        if pace:
            row['completedMs'] = completed
        if audit_states and audit_states[0] <= revision + 1 <= audit_states[1]:
            row['stateAudit'] = state_audit(world, regions)
        if trace and world.grid is not None:
            # A cut on this tick can expose new contact samples for the next.
            cells, masks = world.grid.edited()
            row['removedBits'] = [[int(c), lost] for c, rest, m in zip(cells, world.grid.rest_mask(cells), masks)
                                  if (lost := int(previous_masks.get(c, rest)) & ~int(m))]
        if audit_inversions and world.soft is not None:
            row['gaussAudit'] = {name: gauss_audit(world.soft, name) for name in regions}
        if audit and world.soft is not None:
            row['softPenetrationMm'] = world.soft_penetration_mm()
            if world.cutting is not None:
                row['warmCells'], row['temperaturePublicationMs'] = world.time_temperature_publication()
            row['stiffPenetrationMm'] = max(world.contact.hand(s)['deepestStiffMm'] for s in ('left', 'right'))
        if detail:
            row['situation'], row['hands'] = situation(world, row['removed'])
            if world.cutting is not None:
                row['cutting'] = world.cutting.timing()
        if detail and world.soft is not None:
            soft = []
            for name in regions:
                rep = world.soft.report(name)
                soft.append({'region': name, 'solved': rep['solved'], 'atRest': rep['rounds'] == 0,
                             'converged': rep['converged'], 'rounds': rep['rounds'],
                             'fallback': rep.get('fallback', False), 'fallbackTicks': rep.get('fallbackTicks', 0),
                             'anatomyPenetrationMm': rep['anatomyPenetrationMm'],
                             'rejectedSettles': rep.get('rejectedSettles', 0),
                             'materialLaw': rep['materialLaw'], 'corrections': rep['rotationIterations'],
                             'invalidTrials': rep['invalidTrials'], 'backtracks': rep['backtracks'],
                             'newtonImbalanceN': (rep['newtonResiduals'][-1] if rep['newtonResiduals']
                                                  and math.isfinite(rep['newtonResiduals'][-1]) else None),
                             'layerRows': rep['layerRows'],
                             'residual': rep['residual'] if math.isfinite(rep['residual']) else None,
                             'trialRounds': rep['trialRounds'], 'trialIterations': rep['trialIterations'],
                             'iterations': rep['totalIterations'], 'roundIterations': rep['roundIterations'],
                             'factorWaitMs': rep.get('factorWaitMs', 0.), 'factorWaits': rep.get('factorWaits', 0),
                             **{k: rep.get(k, 0) for k in ('workingRows', 'constraintSolves', 'pgsSweeps',
                                                           'freeIterations', 'complianceMs', 'trueResidual', 'complementarityMm',
                                                           'coldRestarts', 'settleRejected', 'awakeAfterRejectedSettle',
                                                           'settleStallAccepted')},
                             'factorDiscarded': rep.get('factorDiscarded', 0),
                             'factorLaunches': rep.get('factorLaunches', 0),
                             'factorMs': rep.get('factorMs', 0.), 'factorBytes': rep.get('factorBytes', 0),
                             'levels': rep['levels'], 'historyUsed': rep['historyUsed'],
                             'initialResidual': rep['initialResidual'], 'elements': rep['elements'],
                             'pressureNodes': rep.get('pressureNodes', 0),
                             'pieces': rep['pieces'], 'nodes': rep['nodes'], 'activeContacts': rep['activeContacts'],
                             'contactRows': len(rep['contactForces']), 'anatomyRows': rep['anatomyRows'],
                             'anatomyActive': rep['anatomyActive'], 'topologyChanged': rep['topologyChanged'],
                             'installed': rep['installed'], 'settlePasses': rep['settlePasses'],
                             'settleMs': rep['settleMs'], 'maxDisplacementMm': rep['maxDisplacementMm'],
                             'anatomyMs': rep['anatomyMs'], 'attempts': rep.get('attempts', 1), 'ms': {k: rep['ms'][k] for k in SOFT_STAGES}})
                if trace:
                    contact = world.soft.contact_trace(name)
                    if world.contact is not None:
                        contact['origins'] = world.contact.row_origins(len(soft) - 1)
                    soft[-1]['contactTrace'] = contact
            row['soft'] = soft
            if world.contact is not None:
                row['contact'] = world.contact.timing()
            if world.attach is not None:
                rep = world.attach.report()
                row['attach'] = {k: rep[k] for k in ('freed', 'entering', 'adopted', 'shared', 'adoptMs', 'ms') if k in rep}
                bodies = []
                for d in world.attach.detachments():
                    try:
                        state = world.rigid.state(d['body'])
                    except Exception:
                        continue
                    bodies.append({'body': d['body'], 'entered': d.get('entered', False), 'asleep': state['asleep'],
                                   'position': state['position'], 'speed': sum(v * v for v in state['velocity']) ** .5})
                if bodies:
                    row['bodies'] = bodies
                    row['rigidStalls'] = world.rigid.contacts()['stalls']
        ticks.append(row)
        if observe is not None and observe(world, revision + 1, result):
            break
    if audit_states and audit_states[1] > len(ticks):
        raise SystemExit(f'--audit-states ends after the last tick ({len(ticks)})')
    return ticks, world.digest(), meta['finalDigest'], world.snapshot()


def summarize_replay(ticks):
    phases = {}
    for row in ticks:
        keys = (row['phase'], 'all') + ((row['situation'],) if row.get('situation') else ())
        for phase in keys:
            phases.setdefault(phase, []).append(row)
    families = sorted({key for row in ticks for key in row['ms']} - {'tickMs'})
    out = {}
    for phase, rows in phases.items():
        entry = {'ticks': len(rows), 'tickMs': _stats([r['ms']['tickMs'] for r in rows]),
                 'families': {f: _stats([r['ms'].get(f, 0.) for r in rows]) for f in families},
                 'over25ms': sum(1 for r in rows if r['ms']['tickMs'] > 25.)}
        entry['iterationsPerTick'] = {key: _stats([sum(x[key] for x in r.get('soft', ())) for r in rows])
                                      for key in ('rounds', 'iterations', 'corrections', 'backtracks', 'invalidTrials',
                                                  'trialRounds', 'trialIterations')}
        # Layer predictors contribute to corrections already. Their CG work
        # is separate in the native report to preserve the Q2 counters.
        entry['iterationsPerTick']['newton'] = _stats([
            sum(x['corrections'] for x in r.get('soft', ()) if x['materialLaw'] == 'ogden-1') for r in rows])
        entry['iterationsPerTick']['allCG'] = _stats([
            sum(x['iterations'] + x['trialIterations'] for x in r.get('soft', ())) for r in rows])
        entry['fallbackTicks'] = sum(any(x.get('fallback') for x in r.get('soft', ())) for r in rows)
        entry['unconvergedTicks'] = sum(any(not x['converged'] for x in r.get('soft', ())) for r in rows)
        # Attribute slow ticks by the largest measured family, then the largest
        # measured soft stage. These are timing observations, not causal claims.
        slow = {}
        for r in rows:
            if r['ms']['tickMs'] <= 25:
                continue
            dominant = max(families, key=lambda key: r['ms'].get(key, 0.))
            if dominant == 'soft' and r.get('soft'):
                parts = {k: sum(x['ms'][k] for x in r['soft']) for k in ('topology', 'setup', 'project', 'cg')}
                parts['other'] = r['ms']['soft'] - sum(parts.values())
                dominant += '/' + max(parts, key=parts.get)
            slow[dominant] = slow.get(dominant, 0) + 1
        entry['over25Dominant'] = slow
        regions = {}
        for r in rows:
            for rep in r.get('soft', ()):
                regions.setdefault(rep['region'], []).append(rep)
        entry['regions'] = {name: {
            'elements': _stats([x['elements'] for x in reps]), 'solvedTicks': sum(1 for x in reps if x['rounds']),
            'iterations': _stats([x['iterations'] for x in reps if x['rounds']]),
            'rounds': _stats([x['rounds'] for x in reps if x['rounds']]),
            'activeContacts': _stats([x['activeContacts'] for x in reps]),
            'ms': {k: _stats([x['ms'][k] for x in reps if x['rounds']]) for k in SOFT_STAGES}}
            for name, reps in regions.items()}
        out[phase] = entry
    return out


def run_replay(recording, workers, permute, restore_at, repeat, rebaseline=None, override=None, audit=False,
               contact_history=None, audit_inversions=False, pace=False, audit_states=None):
    from resectionlab import physics_world
    build = (physics_world.receipt() or {}).get('binarySha256')
    runs = []
    digest_expected, sections_expected, source = expected_final(recording, override)
    metadata = {}
    for _ in range(max(1, repeat)):
        ticks, digest, recorded, final = replay_once(recording, workers, permute, restore_at, override=override,
                                                     audit=audit, metadata=metadata, contact_history=contact_history,
                                                     audit_inversions=audit_inversions, pace=pace, audit_states=audit_states)
        sections = archive_sections(final)
        ok, differing, extra = compare_sections(sections_expected, sections)
        runs.append({'ticks': ticks, 'digest': digest, 'summary': summarize_replay(ticks), 'sections': sections,
                     'sectionsMatch': ok, 'differing': differing, 'extra': extra})
    import os
    report = {'schema': 'resectionlab.native-replay.v1', **metadata, 'recording': str(recording), 'workers': workers,
              'permute': permute, 'restoreAt': restore_at, 'repeat': len(runs), 'loadAverage': os.getloadavg() if hasattr(os, 'getloadavg') else None,
              'build': build, 'recordedDigest': recorded, 'expectedDigest': digest_expected, 'expectedSource': source,
              'digests': [r['digest'] for r in runs],
              # Every section the expectation holds is reproduced; families it lacks (an optional family added since,
              # in its registration state when the session was recorded) are listed apart and do not fail it.
              'matches': all(r['sectionsMatch'] for r in runs) and len({r['digest'] for r in runs}) == 1,
              'exactDigest': all(r['digest'] == digest_expected for r in runs),
              'differingSections': sorted({k for r in runs for k in r['differing']}),
              'extraSections': sorted({k for r in runs for k in r['extra']})}
    if override:
        report['lawOverride'] = override
        # Always compare full bytes across a second execution configuration.
        # A new expectation is only written after this independent replay.
        check_workers = 2 if workers != 2 else 4
        boundary = len(ticks) // 2
        _, other, _, _ = replay_once(recording, check_workers, not permute, boundary, detail=False, override=override)
        report['determinism'] = dict(workers=check_workers, permute=not permute, restoreAt=boundary,
                                     digest=other, identical=all(other == r['digest'] for r in runs))
        if not report['determinism']['identical']:
            report['matches'] = False
            rebaseline = None
        else:
            report['matches'] = digest_expected is None or report['exactDigest']
    if rebaseline is not None:
        import datetime
        import subprocess
        commit = subprocess.run(['git', 'rev-parse', '--short=8', 'HEAD'], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip()
        dirty = bool(subprocess.run(['git', 'status', '--porcelain', '--', 'src/resectionlab/physics'], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        if len({r['digest'] for r in runs}) != 1:
            raise SystemExit('--rebaseline: the replays disagree; nothing written')
        path = expectation_path(recording, override)
        book = json.loads(path.read_text()) if path.exists() else {
            'schema': 'resectionlab.native-replay-expected.v1',
            'baselines': [{'commit': 'recorded', 'digest': recorded, 'reason': 'the app session as recorded',
                           'sections': archive_sections((Path(recording) / 'final.bin').read_bytes())}]}
        book['baselines'].append({'commit': commit + ('+dirty' if dirty else ''), 'digest': runs[0]['digest'],
                                  'date': datetime.datetime.now().isoformat(timespec='seconds'),
                                  'reason': rebaseline, 'build': build, 'sections': runs[0]['sections'],
                                  'previous': digest_expected})
        path.write_text(json.dumps(book, indent=1))
        report['rebaselined'] = book['baselines'][-1]['commit']
        report['matches'] = True
    # Medians over runs of each phase/family statistic (the per-tick rows are those of the median-p95 run).
    import statistics
    phases = runs[0]['summary'].keys()
    median = {}
    for phase in phases:
        fam = {}
        for f in runs[0]['summary'][phase]['families']:
            fam[f] = {q: statistics.median(r['summary'][phase]['families'][f][q] for r in runs)
                      for q in ('p50', 'p95', 'max', 'mean')}
        median[phase] = {'ticks': runs[0]['summary'][phase]['ticks'],
                         'tickMs': {q: statistics.median(r['summary'][phase]['tickMs'][q] for r in runs)
                                    for q in ('p50', 'p95', 'max', 'mean')},
                         'over25ms': statistics.median(r['summary'][phase]['over25ms'] for r in runs),
                         'families': fam}
    report['median'] = median
    order = sorted(range(len(runs)), key=lambda i: runs[i]['summary']['all']['tickMs']['p95'])
    chosen = runs[order[len(order) // 2]]
    report['summary'] = chosen['summary']
    report['perTick'] = chosen['ticks']
    if audit_inversions:
        report['invertedTicks'] = [r['tick'] for r in chosen['ticks']
                                   if any(x['nonpositive'] or x['nonfinite'] for x in r.get('gaussAudit', {}).values())]
    if override in ('solver-3', 'solver-4'):
        # The schedule is deterministic, helper duration and waits are not.
        report['factorByRun'] = []
        for run in runs:
            ticks = run['ticks']
            blocks = [s for t in ticks for s in t.get('soft', ())]
            report['factorByRun'].append({
                'observedMs': [s['factorMs'] for s in blocks if s['factorMs']],
                'launches': sum(s['factorLaunches'] for s in blocks),
                'discarded': sum(s['factorDiscarded'] for s in blocks),
                'waitTicks': sum(any(s['factorWaits'] for s in t.get('soft', ())) for t in ticks),
                'waitMs': sum(s['factorWaitMs'] for s in blocks),
                'complianceMs': sum(s['complianceMs'] for s in blocks),
            })
    if len(runs) > 1:
        # Preserve complete timing series for medians of nonlinear statistics
        # such as the worst rolling window and excess by situation.
        report['tickMsByRun'] = [[t['ms']['tickMs'] for t in r['ticks']] for r in runs]
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--scenario', choices=('idle', 'cut'), default='idle')
    parser.add_argument('--ticks', type=int, default=80, help='idle ticks (each idle phase)')
    parser.add_argument('--top', type=int, default=40)
    parser.add_argument('--native', action='store_true',
                        help='trace a native-world episode in this process (the Native gate on the resident world)')
    parser.add_argument('--release', action='store_true',
                        help='--native: let go with the right hand after resume and require a subsequent tick')
    parser.add_argument('--seconds', type=float, default=6., help='--native: how long the episode runs')
    parser.add_argument('--replay', action='store_true',
                        help='replay a recorded native episode (the positional argument is its directory)')
    parser.add_argument('--pace', action='store_true',
                        help='--replay: release ticks on the recording clock and time completions through publication')
    parser.add_argument('--workers', type=int, default=4, help='--replay: soft solver workers (execution only)')
    parser.add_argument('--permute', action='store_true', help='--replay: reversed task order (execution only)')
    parser.add_argument('--restore-at', type=int, default=None,
                        help='--replay: snapshot after this tick and continue in a fresh world restored from it')
    parser.add_argument('--repeat', type=int, default=1, help='--replay: replays (medians reported)')
    parser.add_argument('--contact-history', type=int, nargs=2, metavar=('FIRST', 'LAST'),
                        help='--replay: record active-set, impact and CG histories over inclusive tick numbers')
    parser.add_argument('--audit-states', type=int, nargs=2, metavar=('FIRST', 'LAST'),
                        help='--replay: hash each archive and contact reactions over an inclusive tick range')
    parser.add_argument('--audit-inversions', action='store_true',
                        help='--replay: count nonpositive Gauss determinants in each committed soft region after timing')
    parser.add_argument('--audit-penetration', action='store_true',
                        help='--replay: measure retained soft sample overlap after every tick, outside timing')
    parser.add_argument('--law-override', choices=('rotation', 'ogden-1', 'ogden-1-layers', 'ogden-elastic-1', 'solver-2', 'solver-3', 'solver-4', 'atomic-2', 'atomic-3', 'sheet-2', 'contact-4', 'projection-2', 'projection-3', 'aperture-2', 'contact-10-11'),
                        help='replay the recorded start (zero ticks except for contact-4, solver-3 and solver-4), check reordered workers and restore, '
                             'use a separate expected-LAW.json with --rebaseline')
    parser.add_argument('--rebaseline', metavar='REASON', default=None,
                        help='--replay: a declared change of the physics changed the session; append the replayed final '
                             'state (digest, sections, commit id, reason) to RECORDING/expected.json beside the recorded '
                             'one, and require it from then on')
    # S16 item 0: failure policies 4 to 6 are also selectable (``override_start`` handles it before the other laws).
    for action in parser._actions:
        if action.dest == 'law_override':
            action.choices = (*action.choices, 'atomic-4', 'atomic-5', 'atomic-6', 'atomic-7', 'atomic-8', 'atomic-9', 'coupling-2',
                              'coupling-1-atomic-5', 'coupling-2-atomic-5', 'coupling-3-atomic-5')
    args = parser.parse_args(argv)
    if (args.pace or args.audit_states) and (not args.replay or args.repeat != 1 or args.restore_at is not None
            or args.contact_history or args.audit_penetration or args.audit_inversions or args.law_override
            or args.rebaseline or (args.pace and args.audit_states)):
        parser.error('--pace and --audit-states each require a separate, unmodified, single --replay')
    if args.audit_states and not 1 <= args.audit_states[0] <= args.audit_states[1]:
        parser.error('--audit-states requires 1 <= FIRST <= LAST')
    if args.audit_inversions and not args.replay:
        parser.error('--audit-inversions requires --replay')
    if args.contact_history and (not args.replay or not 1 <= args.contact_history[0] <= args.contact_history[1]):
        parser.error('--contact-history requires --replay and 1 <= FIRST <= LAST')
    if args.release and (not args.native or args.replay):
        parser.error('--release requires --native without --replay')
    if args.replay:
        report = run_replay(args.package, args.workers, args.permute, args.restore_at, args.repeat, args.rebaseline, args.law_override,
                            args.audit_penetration, args.contact_history, args.audit_inversions, args.pace, args.audit_states)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1))
        print(json.dumps({k: report[k] for k in ('matches', 'lawOverride', 'determinism', 'exactDigest', 'differingSections', 'extraSections',
                                                 'digests', 'expectedDigest', 'expectedSource', 'loadAverage',
                                                 'median') if k in report}, indent=1))
        return 0 if report['matches'] else 1
    if args.native:
        report = run_native(args.package, args.seconds, args.release)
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
