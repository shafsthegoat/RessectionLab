#!/usr/bin/env python3
"""Headless live-tick profile: the real ``LiveLoop`` on a saved package, with a low-overhead stage split.

  live_tick_profile.py PACKAGE --out OUT.json [--config CONFIG.json] [--quantum 0.025] [--quanta 80]
                       [--seed 0] [--real-time] [--json-display] [--no-timers] [--ack-delay-ms 0]
                       [--compare OTHER.json] [--native-coverage]

The package (any ``.ressectionlab`` with a practice-resumable saved state) is opened through ``BridgeSession``
exactly as the desktop does (``loadCase``, ``resumeSavedState``). ``CONFIG`` (JSON, every key optional):

* ``resume``: extra ``resumeSavedState`` arguments, e.g. ``{"steppingRevision": 2, "worldClockHz": 40}``;
* ``setup``: ordinary actions stepped before the loop (each a bridge ``step``);
* ``declarations``: ``configure`` fragments, each stepped as ``{"slot": <slot>, "operation": "configure", ...}``
  (the declaration set of ``scripts/integrated_rehearsal.py``, for example);
* ``withdrawForDeclarations``: withdraw every inserted tool before the declarations (setup declarations require
  it) and move it back to its pose afterwards;
* ``slot``: the steered hand (default: the first slot holding an inserted instrument);
* ``parameters``: the activation parameters (default: the slot's current numeric parameters).

Input script. Seeded and derived only from the steered instrument's pose at loop start (no case coordinates):
advance along the shaft axis, hold-activate in place, reverse, a lateral sweep perpendicular to the shaft at a
seeded angle, hold-activate again, release. Each phase is a steer intent (the Rehearse view's live manipulation
mode) bound to a quantum index, so with ``--real-time`` off a run is deterministic: two runs give the same state id
after every quantum (``--compare``). A release or an engine refusal ends a loop as in the app; the next loop starts a
new seeded phase cycle from the pose reached. The run ends when the quantum-index budget is used.

Display. By default the binary state stream is on (``StreamWriter`` on a real pipe drained by a reader thread, as
the sidecar's fd 3) and each FIELD frame is acknowledged once written (``--ack-delay-ms`` later). ``--json-display``
uses the JSON live path instead.

Stage split: ``rehearsal_timing.RehearsalTimingMonitor(live=True)`` (sys.monitoring on the listed code objects
only, not a profiler). Stages are inclusive and nest (``engineStep`` holds ``worldTick`` holds ``hex8Tick`` ...);
the report lists them with their parent. ``--no-timers`` runs the same loop without the monitor (to measure the
timers' own cost).

Output: per-quantum and per-world-tick wall ms (median/p95/max), world ticks per wall second, simulated/wall, the
stage table (total, per quantum, per world tick, calls), POSE publish, view build, FIELD encode and pipe write (the
writer thread), loop wait, peak RSS, Hex8 iterations and solver refusals when the engine reports them, and the
state id after every quantum. ``--native-coverage`` adds ``nativeCoverage`` (``NativeCoverage``): the share of
the tick's wall time inside compiled calls by stage, the stages still executed in Python, crossings and first-argument
payload bytes per world tick, the selection of every native layer and its fallback counters, and RSS growth over the
run. Run it through ``scripts/dev_job.py run --kind replay --wait`` (it takes minutes on a
real head).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import resource
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

SCHEMA = 'resectionlab.live-tick-profile.v1'
# Stage -> parent, for reading the nested inclusive table (None: top level of a quantum or a shown state).
PARENT = {
    'bridgeExecute': None, 'bridgeDispatch': 'bridgeExecute', 'liveTransaction': 'bridgeExecute',
    'practiceAdmission': 'quietReply', 'practiceMetrics': 'quietReply',
    'engineFork': 'bridgeDispatch', 'simulationStep': 'bridgeDispatch', 'engineStepDetached': 'liveTransaction',
    'prepareStep': 'simulationStep', 'procedureRejection': 'prepareStep', 'transitionClone': 'prepareStep',
    'validate': 'prepareStep', 'referenceExecution': 'prepareStep', 'execute': 'prepareStep',
    'freeFlight': 'execute', 'narrowSubstep': 'execute', 'touched': 'execute', 'touchedMany': 'execute',
    'keyedOccupancy': 'execute', 'rollbackCheckpoint': 'execute', 'worldTick': 'execute',
    'brainShift': 'worldTick', 'hex8v3Tick': 'worldTick', 'hex8Tick': 'hex8v3Tick', 'hex8Build': 'hex8Tick',
    'hex8Solve': 'hex8Tick', 'hex8Publish': 'hex8Tick', 'hex8StrainInjury': 'hex8Tick',
    'passiveContactPairs': 'hex8Tick', 'passiveContactProject': 'hex8Tick', 'couplingGather': 'hex8Tick',
    'couplingAssemble': 'hex8Tick', 'couplingCommit': 'hex8Tick', 'vesselBlock': 'couplingGather',
    'vesselCommit': 'couplingCommit', 'membraneBlock': 'couplingGather', 'membraneCommit': 'couplingCommit',
    'suctionAfterTick': 'worldTick', 'shaftRecheck': 'worldTick', 'shaftPlan': 'shaftRecheck',
    'vascularTick': 'worldTick', 'fluidFields': 'worldTick', 'fluidHydrostatic': 'fluidFields',
    'injuryAdmit': 'execute', 'postChecks': 'execute', 'finalizeAction': 'prepareStep',
    'stateIdentity': 'prepareStep', 'semanticDigest': '(any)', 'metrics': 'simulationStep',
    'copyEngineData': '(any)', 'metadataProof': '(any)', 'requireCacheSource': '(any)',
    'quietReply': None, 'buildView': 'quietReply', 'view': 'buildView', 'displayFields': 'buildView',
    'posePayload': None, 'jsonBudget': '(any)', 'observe': '(any)', 'snapshot': '(any)',
    'changedKeys': 'buildView', 'viewPatch': 'buildView', 'viewObserve': 'view', 'viewPhysics': 'viewObserve',
    'viewExposure': 'viewObserve', 'viewScenario': 'view', 'viewPial': 'view', 'viewMaterialBoundary': 'view',
    'viewCutTransport': 'view', 'viewFieldPools': 'view', 'viewFieldComposition': 'view', 'viewFieldFilm': 'view',
    'viewOperatorObservation': 'view', 'viewLumen': 'view', 'viewBleeding': 'view', 'viewRods': 'view',
    'sourceVacancy': 'displayFields', 'practiceTimeline': 'quietReply', 'walkthroughCue': 'quietReply',
    'liveReply': 'quietReply',
}


def percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    return values[min(len(values) - 1, max(0, math.ceil(p / 100 * len(values)) - 1))]


def stats(values):
    values = [float(v) for v in values]
    return None if not values else {'n': len(values), 'median': statistics.median(values),
                                    'p95': percentile(values, 95), 'max': max(values), 'sum': sum(values)}


def _unit(v):
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


def _axis(quaternion):
    from resectionlab.surgical_live_loop import _rotate
    q = _unit(quaternion)
    return _unit([float(x) for x in _rotate(q, [0., 0., 1.])])


def script_phases(slot_state, parameters, rng, quantum, *, slot):
    """The seeded steer phases (name, quanta, intent) from the instrument's pose; no case coordinates."""
    p = [float(v) for v in slot_state['position']]
    q = [float(v) for v in slot_state['quaternion']]
    axis = _axis(q)
    # A unit vector perpendicular to the shaft at a seeded angle.
    helper = [1., 0., 0.] if abs(axis[0]) < .9 else [0., 1., 0.]
    u = _unit([axis[1] * helper[2] - axis[2] * helper[1], axis[2] * helper[0] - axis[0] * helper[2],
               axis[0] * helper[1] - axis[1] * helper[0]])
    w = [axis[1] * u[2] - axis[2] * u[1], axis[2] * u[0] - axis[0] * u[2], axis[0] * u[1] - axis[1] * u[0]]
    angle = rng.uniform(0., 2 * math.pi)
    lateral = [math.cos(angle) * a + math.sin(angle) * b for a, b in zip(u, w)]
    speed = 5.

    def n(low, high):
        return max(1, round(rng.uniform(low, high) / quantum))

    def at(point):
        return {'position': [float(v) for v in point], 'quaternion': q}

    def steer(target=None, apply=False):
        intent = {'kind': 'steer', 'slot': slot, 'parameters': dict(parameters), 'speedMmPerSecond': speed,
                  'angularDegPerSecond': 30.}
        if target is None:
            intent.update(holdPosition=True, apply=apply)
        else:
            intent.update(target=at(target), pivot=None, apply=False)
        return intent

    advance, reverse, sweep = n(.3, .6), n(.15, .3), n(.3, .6)
    deep = [a + d * speed * advance * quantum for a, d in zip(p, axis)]
    back = [a - d * speed * reverse * quantum for a, d in zip(deep, axis)]
    side = [a + d * speed * sweep * quantum for a, d in zip(back, lateral)]
    return [('advance', advance, steer(deep)), ('activate', n(.5, 1.), steer(apply=True)),
            ('reverse', reverse, steer(back)), ('sweep', sweep, steer(side)),
            ('activate', n(.3, .5), steer(apply=True))]


class Display:
    """The desktop end of a loop: drains the stream pipe and acknowledges each FIELD frame once written."""

    def __init__(self, ack_delay_s=0.):
        from resectionlab.surgical_state_stream import StreamWriter
        self.ack_delay_s = ack_delay_s
        self.read_fd, write_fd = os.pipe()
        self.writer = StreamWriter(write_fd)
        self.loop = None
        self.bytes = 0
        self._reader = threading.Thread(target=self._drain, daemon=True)
        self._reader.start()

    def _drain(self):
        while True:
            chunk = os.read(self.read_fd, 1 << 20)
            if not chunk:
                return
            self.bytes += len(chunk)

    def _ack(self, loop, token):
        if self.ack_delay_s > 0:
            timer = threading.Timer(self.ack_delay_s, loop.post, kwargs={'ack': token})
            timer.daemon = True
            timer.start()
        else:
            loop.post(ack=token)

    def emit_binary(self, kind, job):
        from resectionlab.surgical_state_stream import FIELD
        loop = self.loop
        if kind == FIELD:
            token = loop._display_token  # set by the loop under its lock just before it submits the frame
            self.writer.put(kind, job, on_written=lambda _n, loop=loop, token=token: self._ack(loop, token))
        else:
            self.writer.put(kind, job)

    def emit_json(self, payload):
        encoded = json.dumps({'id': 'profile', 'event': 'live', 'live': payload}, separators=(',', ':'),
                             allow_nan=False)
        self.bytes += len(encoded) + 1
        self._ack(self.loop, payload['reply']['viewToken'])

    def close(self):
        self.writer.flush()
        self.writer.close()
        os.close(self.writer.fd)
        self._reader.join(5.)
        os.close(self.read_fd)


def _numeric(parameters):
    return {k: v for k, v in (parameters or {}).items() if type(v) in (int, float) and math.isfinite(v)}


NATIVE_PREFIX = 'resectionlab._'
_OUTSIDE = '(outside stages)'


def _native_owner(function):
    """The extension module a callable belongs to (``resectionlab._*`` only), or None."""
    module = getattr(function, '__module__', None)
    if type(module) is not str:
        module = getattr(type(getattr(function, '__self__', None)), '__module__', None)
    return module if type(module) is str and module.startswith(NATIVE_PREFIX) else None


class NativeCoverage:
    """Native execution coverage of a run: time inside compiled calls by stage, crossings, payload, memory.

    ``sys.monitoring`` on its own tool id, observing and never wrapping (the qualified extension's bindings guard
    and the load-time digests of the kernels stay untouched):

    * ``CALL`` everywhere; a call site whose callable is not in an extension module ``resectionlab._*`` answers
      DISABLE at its first call, so after warm-up only native call sites cost a callback; ``C_RETURN``/``C_RAISE``
      close the native call;
    * ``PY_START``/``PY_RETURN`` on the stage code objects (``stages``: code -> name; by default the live-tick split
      of ``rehearsal_timing``) keep a stage stack, so each native call is charged to the innermost stage
      (exclusive) and, through the stack, to every enclosing stage (inclusive).

    Measured per stage: wall ms inclusive and exclusive, native ms inclusive and exclusive, entries, native calls.
    ``payloadBytes`` is the size of the first positional argument when it is an array or a bytes-like object: a
    lower bound of what crosses (the other arguments and the results are not visible to ``sys.monitoring``), not a
    count of copies. Memory: process RSS (psutil) at each ``take``. Fallbacks: the selection of every native layer
    and the deltas of its fallback counters. The callbacks cost about a microsecond per native call and per stage
    entry, which the Python side of the split carries.
    """

    def __init__(self, stages=None, *, prefix=NATIVE_PREFIX):
        import sys as _sys
        if stages is None:
            from resectionlab.rehearsal_timing import _live_stage_functions
            stages = {}
            for name, function in _live_stage_functions():
                stages.setdefault(function.__code__, name)
        self.stage_of = dict(stages)
        self.prefix = prefix
        self.monitor = _sys.monitoring
        self.tool = next((tool for tool in (4, 1, 0, 5) if self.monitor.get_tool(tool) is None), None)
        if self.tool is None:
            raise RuntimeError('No monitoring slot for native coverage')
        self.clock = time.perf_counter_ns
        self.stack = []      # [stage, start ns, child wall ns, native ns of this frame, native ns of its subtree]
        self.pending = []    # [callable, start ns]
        self._reset()
        self._fallback_before = self.fallback_counters()
        self._rss = self._rss_bytes()
        self.memory = {'rssStartMb': self._rss / 2**20 if self._rss is not None else None, 'samplesMb': []}

    # --- recording ---------------------------------------------------------------------------------------------
    def _reset(self):
        self.by_stage = {}     # name -> [entries, wall incl ns, wall excl ns, native incl ns, native excl ns, calls]
        self.by_function = {}  # 'module.name' -> [calls, ns, payload bytes]
        self.calls = 0
        self.native_ns = 0
        self.payload = 0

    def _row(self, name):
        row = self.by_stage.get(name)
        if row is None:
            row = self.by_stage[name] = [0, 0, 0, 0, 0, 0]
        return row

    def _start(self, code, _offset):
        self.stack.append([self.stage_of[code], self.clock(), 0, 0, 0])

    def _finish(self, code, _offset, _value):
        if code not in self.stage_of or not self.stack or self.stack[-1][0] != self.stage_of[code]:
            return
        name, start, child, own, subtree = self.stack.pop()
        wall = self.clock() - start
        row = self._row(name)
        row[0] += 1
        row[1] += wall
        row[2] += wall - child
        row[3] += own + subtree
        row[4] += own
        if self.stack:
            parent = self.stack[-1]
            parent[2] += wall
            parent[4] += own + subtree

    def _call(self, _code, _offset, function, argument):
        owner = _native_owner(function) if self.prefix == NATIVE_PREFIX else (
            getattr(function, '__module__', None) if str(getattr(function, '__module__', '')).startswith(self.prefix)
            else None)
        if owner is None:
            return self.monitor.DISABLE
        size = 0
        if argument is not self.monitor.MISSING:
            size = getattr(argument, 'nbytes', None)
            if size is None:
                size = len(argument) if isinstance(argument, (bytes, bytearray)) else 0
        self.pending.append([function, self.clock(), owner, size])

    def _native_end(self, _code, _offset, function, _argument):
        if not self.pending or self.pending[-1][0] is not function:
            return
        _, start, owner, size = self.pending.pop()
        spent = self.clock() - start
        self.calls += 1
        self.native_ns += spent
        self.payload += size
        key = owner.removeprefix(NATIVE_PREFIX) + '.' + str(getattr(function, '__name__', '?'))
        row = self.by_function.get(key)
        if row is None:
            row = self.by_function[key] = [0, 0, 0]
        row[0] += 1
        row[1] += spent
        row[2] += size
        if self.stack:
            self.stack[-1][3] += spent
            self._row(self.stack[-1][0])[5] += 1
        else:
            outside = self._row(_OUTSIDE)
            outside[3] += spent
            outside[4] += spent
            outside[5] += 1

    def __enter__(self):
        events = self.monitor.events
        self.monitor.use_tool_id(self.tool, 'ResectionLab native coverage')
        try:
            self.monitor.register_callback(self.tool, events.PY_START, self._start)
            self.monitor.register_callback(self.tool, events.PY_RETURN, self._finish)
            self.monitor.register_callback(self.tool, events.PY_UNWIND, self._finish)
            self.monitor.register_callback(self.tool, events.CALL, self._call)
            self.monitor.register_callback(self.tool, events.C_RETURN, self._native_end)
            self.monitor.register_callback(self.tool, events.C_RAISE, self._native_end)
            for code in self.stage_of:
                self.monitor.set_local_events(self.tool, code, events.PY_START | events.PY_RETURN)
            self.monitor.set_events(self.tool, events.PY_UNWIND | events.CALL | events.C_RETURN | events.C_RAISE)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.monitor.get_tool(self.tool) is None:
            return
        events = self.monitor.events
        self.monitor.set_events(self.tool, 0)
        for code in self.stage_of:
            self.monitor.set_local_events(self.tool, code, 0)
        for event in (events.PY_START, events.PY_RETURN, events.PY_UNWIND, events.CALL, events.C_RETURN,
                      events.C_RAISE):
            self.monitor.register_callback(self.tool, event, None)
        self.monitor.free_tool_id(self.tool)

    # --- fallbacks and memory ------------------------------------------------------------------------------------
    @staticmethod
    def native_layers():
        """The selection of every native layer: ``native`` or ``reference`` with the reason when known."""
        from resectionlab import native_backend, surgical_contact_native, surgical_material_native, surgical_world_state
        layers = {'geometry (_geometry_cpp)': {'mode': 'native' if native_backend._module is not None else 'reference',
                                               'reason': native_backend._identity.get('fallbackReason')}}
        layers['material (_material_cpp)'] = surgical_material_native.status()
        if surgical_material_native.module() is not None:
            missing = sorted(name for name, value in surgical_material_native._kernels.items() if value is None)
            if missing:
                layers['material (_material_cpp)']['kernelsOnReference'] = missing
        layers['contact (_contact_cpp)'] = {'mode': 'native' if surgical_contact_native.module() is not None
                                            else 'reference'}
        layers['world (_world_cpp)'] = {'mode': 'native' if surgical_world_state.native_module() is not None
                                        else 'reference'}
        return layers

    @staticmethod
    def fallback_counters():
        from resectionlab import native_backend, surgical_contact_native
        counters = {key: value for key, value in native_backend._counters.items()
                    if type(value) is int and ('Fallback' in key or key in ('referenceCalls', 'unsupportedCalls'))}
        counters['contactReferenceCalls'] = surgical_contact_native._counters.get('reference', 0)
        counters['contactNativeCalls'] = surgical_contact_native._counters.get('native', 0)
        return counters

    @staticmethod
    def _rss_bytes():
        try:
            import psutil
        except ImportError:
            return None
        return psutil.Process().memory_info().rss

    # --- reports -------------------------------------------------------------------------------------------------
    def take(self, ticks=None, label=None):
        """The coverage since the last ``take`` (or the start), then reset; ``ticks`` normalises per world tick."""
        per = max(int(ticks), 1) if ticks else None
        rss = self._rss_bytes()
        if rss is not None:
            self.memory['samplesMb'].append(round(rss / 2**20, 1))
        stages_ms = {}
        for name, (entries, incl, excl, native_incl, native_excl, calls) in sorted(
                self.by_stage.items(), key=lambda item: -item[1][2]):
            stages_ms[name] = {'entries': entries, 'wallInclMs': incl / 1e6, 'wallExclMs': excl / 1e6,
                               'nativeInclMs': native_incl / 1e6, 'nativeExclMs': native_excl / 1e6,
                               'pythonExclMs': max(excl - native_excl, 0) / 1e6, 'nativeCalls': calls,
                               'nativeShareIncl': native_incl / incl if incl else None}
        wall = sum(row[2] for row in self.by_stage.values())
        counters = self.fallback_counters()
        report = {
            'label': label, 'ticks': ticks, 'wallInStagesMs': wall / 1e6, 'nativeMs': self.native_ns / 1e6,
            'nativeShare': self.native_ns / wall if wall else None,
            'crossings': self.calls, 'crossingsPerTick': self.calls / per if per else None,
            'payloadBytes': self.payload, 'payloadBytesPerTick': self.payload / per if per else None,
            'stages': stages_ms,
            'pythonStages': [name for name, row in sorted(stages_ms.items(), key=lambda item: -item[1]['pythonExclMs'])
                             if row['pythonExclMs'] > 0][:20],
            'functions': {name: {'calls': calls, 'ms': ns / 1e6, 'payloadBytes': size}
                          for name, (calls, ns, size) in sorted(self.by_function.items(), key=lambda item: -item[1][1])},
            'fallbackCounters': {key: value - self._fallback_before.get(key, 0) for key, value in counters.items()},
            'rssMb': round(rss / 2**20, 1) if rss is not None else None,
            'rssGrowthMb': round((rss - self._rss) / 2**20, 1) if rss is not None and self._rss is not None else None,
        }
        if per:
            for row in report['stages'].values():
                for key in ('wallExclMs', 'nativeExclMs', 'pythonExclMs', 'nativeInclMs'):
                    row[key + 'PerTick'] = row[key] / per
        self._fallback_before = counters
        self._rss = rss if rss is not None else self._rss
        self._reset()
        return report

    def summary(self):
        return {'nativeLayers': self.native_layers(), 'memory': {
            **self.memory, 'rssEndMb': self.memory['samplesMb'][-1] if self.memory['samplesMb'] else None}}


def coverage_table(take, limit=25):
    """A markdown table of one ``NativeCoverage.take`` (per world tick when it carries ``ticks``)."""
    per = '/tick' if take.get('ticks') else ''
    suffix = 'PerTick' if take.get('ticks') else ''
    lines = [f"| Stage (exclusive) | wall ms{per} | native ms{per} | Python ms{per} | native calls |",
             '| --- | ---: | ---: | ---: | ---: |']
    for name, row in list(take['stages'].items())[:limit]:
        lines.append(f"| {name} | {row['wallExclMs' + suffix]:.3f} | {row['nativeExclMs' + suffix]:.3f} | "
                     f"{row['pythonExclMs' + suffix]:.3f} | {row['nativeCalls']} |")
    return '\n'.join(lines)


def profile(package, config=None, *, quantum=0.025, quanta=80, seed=0, real_time=False, stream=True,
            timers=True, ack_delay_ms=0., work_dir=None, progress=None, native_coverage=False):
    """Run the profile and return the report dict (see the module docstring)."""
    from resectionlab import reference_paths, surgical_live_loop
    from resectionlab.desktop_bridge import BridgeSession, _Request
    config = config or {}
    monitor = timing = coverage = None
    if timers:
        from resectionlab.rehearsal_timing import RehearsalTimingMonitor, RequestTiming
        monitor = RehearsalTimingMonitor(live=True)
        timing = RequestTiming('live-tick-profile', 'surgicalLiveLoop', {})
    rng = random.Random(seed)
    owned_dir = tempfile.TemporaryDirectory() if work_dir is None else None
    directory = Path(owned_dir.name if owned_dir is not None else work_dir)
    session = BridgeSession(directory)
    display = None
    try:
        def request(operation, **args):
            return session.execute(operation, args, _Request('live-tick-profile'), lambda *unused, **kw: None)

        case_hash = request('loadCase', path=str(Path(package).resolve()))['caseHash']
        held = request('surgicalRehearsal', caseHash=case_hash, command='resumeSavedState', practiceHistory='selected',
                       viewBase='', **config.get('resume', {}))

        def engine():
            return session.surgical_sessions[case_hash][1]

        slot = config.get('slot') or next(
            (key for key, row in engine().state['slots'].items() if row.get('instrument') and row.get('inserted', True)
             and row.get('position') is not None), 'right')

        def step(action, strict=True):
            nonlocal held
            reply = request('surgicalRehearsal', caseHash=case_hash, command='step',
                            expectedStateId=held['view']['stateId'], expectedEpisodeId=held['branchId'],
                            practiceHistory='selected', viewBase=held.get('viewToken', ''), action=action)
            outcome = reply.get('outcome') or {}
            if outcome.get('status') == 'rejected' and strict:
                raise RuntimeError(f"setup action refused: {outcome.get('reasonCode') or outcome.get('reason')}")
            known = session.__dict__.get('surgical_step_identity')
            current = known[2] if known is not None and known[1] is engine() else engine().state_id
            held = {'view': {'stateId': current}, 'branchId': reply['branchId'],
                    'viewToken': reply.get('viewToken', '')}
            return outcome

        setup = [step(action, strict=False) for action in config.get('setup', [])]
        def resolved(value):
            # "@mechanicsCentre": the declared centre of the state's current tissue-mechanics patch (no case
            # coordinates in the config).
            if value == '@mechanicsCentre':
                return list(engine().state['tissueMechanicsV3']['declaration']['centerRasMm'])
            if isinstance(value, dict):
                return {key: resolved(item) for key, item in value.items()}
            if isinstance(value, list):
                return [resolved(item) for item in value]
            return value
        returns = []
        if config.get('declarations') and config.get('withdrawForDeclarations'):
            # Setup declarations need both tools out: withdraw each inserted tool, declare, then move it back to the
            # pose it had (an ordinary checked move along its corridor).
            for key, row in list(engine().state['slots'].items()):
                if row.get('inserted'):
                    pose = {'position': [float(v) for v in row['position']],
                            'quaternion': [float(v) for v in row['quaternion']]}
                    setup.append(step({'slot': key, 'operation': 'withdraw', 'duration': .5}))
                    returns.append((key, pose))
        declared = [step({'slot': slot, 'operation': 'configure', **resolved(fragment)})
                    for fragment in config.get('declarations', [])]
        for key, pose in returns:
            here = engine().state['slots'][key]['position']
            distance = math.dist(here, pose['position'])
            setup.append(step({'slot': key, 'operation': 'move', 'duration': max(.5, round(distance / 5., 3)),
                               'path': [pose]}))
        start_id = held['view']['stateId']
        parameters = config.get('parameters') or _numeric(engine().state['slots'][slot].get('parameters'))
        phase_log = []
        if stream:
            display = Display(ack_delay_ms / 1000.)
        else:
            display = Display.__new__(Display)
            display.ack_delay_s, display.bytes, display.loop = ack_delay_ms / 1000., 0, None
        loops, rows, shown, captures = [], [], [], []
        budget, gesture, seq = quanta, 1, 1

        def capture():
            tick = (engine().state.get('tissueMechanicsV3') or {}).get('lastTick')
            return None if not isinstance(tick, dict) else {
                'iterations': tick.get('iterations'), 'relativeResidual': tick.get('relativeResidual'),
                'admissionRounds': (tick.get('admission') or {}).get('rounds')}
        wall_total = 0.
        coverage = None
        if native_coverage:
            # The same stage split as the timers (their code objects), or the live-tick split without them.
            coverage = NativeCoverage(dict(monitor.stages) if monitor is not None else None).__enter__()
        if timing is not None:
            context = monitor.sample(timing)
            context.__enter__()
        try:
            while budget > 0 and len(loops) < 64:
                # A new seeded phase cycle from the instrument's pose now.
                phases = script_phases(engine().state['slots'][slot], parameters, rng, quantum, slot=slot)
                phase_log.append([(name, count) for name, count, _ in phases])
                script, at = [], 0
                for offset, (_, count, intent) in enumerate(phases):
                    script.append({'quantum': at, 'seq': seq + offset,
                                   'intent': {**intent, 'gesture': gesture + offset}})
                    at += count
                script.append({'quantum': min(at, budget), 'seq': seq + len(script), 'intent': None})
                loop = surgical_live_loop.LiveLoop(f'profile-{len(loops)}', quantum=quantum, max_seconds=60.,
                                                   intent=script[0]['intent'], seq=script[0]['seq'],
                                                   real_time=real_time, script=script[1:])
                if timing is not None:
                    loop.stage_sampler = lambda: timing.durations
                display.loop = loop
                current = held['view']['stateId']

                loop_captures = []

                def make_request(index, loop_captures=loop_captures):
                    loop_captures.append(capture())
                    return _Request(f'live-tick-profile:{index}')

                args = {'caseHash': case_hash, 'expectedStateId': current, 'expectedEpisodeId': held['branchId'],
                        'practiceHistory': 'selected', 'viewBase': held.get('viewToken', '')}
                kwargs = {}
                if stream:
                    args['stateStream'] = True
                    kwargs['emit_binary'] = display.emit_binary
                summary = loop.run(session, args, make_request, display.emit_json, **kwargs)
                loop_captures.append(capture())
                wall_total += summary['wallSeconds']
                used = len(summary['quanta'])
                for number, row in enumerate(summary['quanta']):
                    row['loop'] = len(loops)
                    row['phase'] = phases[min(len(phases) - 1, row['inputSeq'] - seq)][0]
                    row['hex8'] = loop_captures[number + 1] if number + 1 < len(loop_captures) else None
                    rows.append(row)
                for row in summary['shown']:
                    row['loop'] = len(loops)
                    shown.append(row)
                loops.append({key: summary.get(key) for key in ('reason', 'stateId', 'wallSeconds', 'simulatedSeconds',
                                                                  'worldTicks', 'display', 'stateStream')}
                             | {'quanta': used, 'outcomeCode': (summary.get('outcome') or {}).get('reasonCode')})
                held = {'view': {'stateId': summary['stateId']}, 'branchId': held['branchId'],
                        'viewToken': summary.get('viewToken') or ''}
                spent = (summary['quanta'][-1]['quantum'] + 1) if summary['quanta'] else 0
                if summary['reason'] == surgical_live_loop.HOLD_RELEASED:
                    spent = max(spent, script[-1]['quantum'])
                budget -= max(spent, 1)
                gesture += len(script)
                seq += len(script)
                if progress is not None:
                    progress(len(rows), quanta)
                if used == 0:
                    break
        finally:
            if timing is not None:
                context.__exit__(None, None, None)
            if coverage is not None:
                coverage.close()
        writer_stats = []
        if stream:
            display.close()
            writer_stats = display.writer.stats
        report = build_report(rows, shown, loops, writer_stats, timing, wall_total)
        if coverage is not None:
            report['nativeCoverage'] = {**coverage.take(ticks=report['worldTicks'], label='run'), **coverage.summary()}
        report.update(schema=SCHEMA, package=str(package), config=config, quantumSeconds=quantum, quantaBudget=quanta,
                      seed=seed, realTime=real_time, stream=stream, timers=timers, ackDelayMs=ack_delay_ms,
                      slot=slot, parameters=parameters, startStateId=start_id,
                      setupOutcomes=[o.get('status') for o in setup],
                      declarationOutcomes=[{'status': o.get('status'), 'code': o.get('reasonCode')} for o in declared],
                      phases=phase_log,
                      referencePaths=sorted(reference_paths.REFERENCE_PATHS),
                      peakRssMb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << 20 if sys.platform == 'darwin' else 1 << 10),
                      displayBytes=display.bytes)
        return report
    finally:
        if monitor is not None:
            monitor.close()
        if coverage is not None:
            coverage.close()
        session.close()
        if owned_dir is not None:
            owned_dir.cleanup()


def build_report(rows, shown, loops, writer_stats, timing, wall_total):
    stepped = [row for row in rows]
    ticks = sum(row['worldTicks'] - (rows[i - 1]['worldTicks'] if i and rows[i - 1]['loop'] == row['loop'] else 0)
                for i, row in enumerate(rows))
    per_tick = []
    previous = {}
    for row in rows:
        count = row['worldTicks'] - previous.get(row['loop'], 0)
        previous[row['loop']] = row['worldTicks']
        row['ticks'] = count
        if count > 0:
            per_tick.extend([row['stepMs'] / count] * count)
    simulated = sum(loop['simulatedSeconds'] or 0. for loop in loops)
    stage_totals, stage_calls = {}, {}
    for row in rows:
        for name, ms in (row.get('stagesMs') or {}).items():
            stage_totals.setdefault(name, [0., 0.])[0] += ms
    for row in shown:
        for name, ms in (row.get('stagesMs') or {}).items():
            stage_totals.setdefault(name, [0., 0.])[1] += ms
    if timing is not None:
        stage_calls = dict(timing.calls)
    n_quanta, n_ticks = max(len(rows), 1), max(ticks, 1)
    stages = {name: {'parent': PARENT.get(name, '?'), 'stepMs': round(step, 3), 'publishMs': round(publish, 3),
                     'perQuantumMs': round(step / n_quanta, 4), 'perTickMs': round(step / n_ticks, 4),
                     'calls': stage_calls.get(name)}
              for name, (step, publish) in sorted(stage_totals.items(), key=lambda item: -sum(item[1]))}
    loop_side = {
        'posePublishMs': stats([row['poseMs'] for row in rows if 'poseMs' in row]),
        'loopWaitMs': stats([row.get('waitMs', 0.) for row in rows]),
        'viewBuildMs': stats([row['buildMs'] for row in shown]),
        'fieldEncodeMs': stats([row['encodeMs'] for row in writer_stats if row['kind'] == 2]),
        'fieldWriteMs': stats([row['writeMs'] for row in writer_stats if row['kind'] == 2]),
        'poseWriteMs': stats([row['writeMs'] for row in writer_stats if row['kind'] == 1]),
        'fieldBytes': stats([row['bytes'] for row in writer_stats if row['kind'] == 2]),
    }
    hex8 = [row['hex8'] for row in rows if row.get('hex8')]
    return {
        'quanta': len(rows), 'worldTicks': ticks, 'shownStates': len(shown), 'loops': loops,
        'wallSeconds': wall_total, 'simulatedSeconds': simulated,
        'ticksPerWallSecond': ticks / wall_total if wall_total else None,
        'simulatedPerWall': simulated / wall_total if wall_total else None,
        'quantumMs': stats([row['stepMs'] for row in stepped]), 'tickMs': stats(per_tick),
        'stages': stages, 'publication': loop_side,
        'hex8': {'iterations': stats([h['iterations'] for h in hex8 if h.get('iterations') is not None]),
                 'admissionRounds': stats([h['admissionRounds'] for h in hex8 if h.get('admissionRounds') is not None])},
        'solverRefusals': sum(1 for loop in loops if str(loop.get('outcomeCode') or '').startswith('TISSUE_MECHANICS')),
        'stateIds': [row['stateId'] for row in rows],
        'rows': [{key: row.get(key) for key in ('loop', 'quantum', 'phase', 'status', 'stateId', 'stepMs', 'ticks',
                                                  'poseMs', 'waitMs', 'stagesMs', 'hex8')} for row in rows],
        'shown': [{key: row.get(key) for key in ('loop', 'quantum', 'buildMs', 'stagesMs', 'skippedBefore')}
                  for row in shown],
    }


def stage_table(report, limit=40):
    """A markdown stage table of one report."""
    lines = ['| Stage (inclusive) | Parent | ms per world tick | ms per quantum | calls | publish ms total |',
             '| --- | --- | ---: | ---: | ---: | ---: |']
    for name, row in list(report['stages'].items())[:limit]:
        lines.append(f"| {name} | {row['parent'] or '-'} | {row['perTickMs']:.3f} | {row['perQuantumMs']:.3f} | "
                     f"{row['calls'] if row['calls'] is not None else ''} | {row['publishMs']:.1f} |")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--quantum', type=float, default=0.025)
    parser.add_argument('--quanta', type=int, default=80)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--real-time', action='store_true')
    parser.add_argument('--json-display', action='store_true')
    parser.add_argument('--no-timers', action='store_true')
    parser.add_argument('--ack-delay-ms', type=float, default=0.)
    parser.add_argument('--compare', type=Path, help='exit 1 unless every per-quantum state id equals this report')
    parser.add_argument('--native-coverage', action='store_true',
                        help='add nativeCoverage: native share by stage, crossings, payload, fallbacks, memory growth')
    args = parser.parse_args()
    config = json.loads(args.config.read_text()) if args.config else {}

    def progress(done, total):
        print(f'quanta {done}/{total}', file=sys.stderr, flush=True)
    report = profile(args.package, config, quantum=args.quantum, quanta=args.quanta, seed=args.seed,
                     real_time=args.real_time, stream=not args.json_display, timers=not args.no_timers,
                     ack_delay_ms=args.ack_delay_ms, progress=progress, native_coverage=args.native_coverage)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, default=str))
    keys = ('quanta', 'worldTicks', 'shownStates', 'wallSeconds', 'ticksPerWallSecond', 'simulatedPerWall',
            'quantumMs', 'tickMs', 'peakRssMb', 'declarationOutcomes', 'solverRefusals')
    print(json.dumps({key: report.get(key) for key in keys}, default=str))
    print(stage_table(report))
    if 'nativeCoverage' in report:
        cover = report['nativeCoverage']
        print(json.dumps({key: cover.get(key) for key in ('nativeShare', 'crossingsPerTick', 'payloadBytesPerTick',
                                                         'fallbackCounters', 'rssGrowthMb', 'nativeLayers')}, default=str))
        print(coverage_table(cover))
    if args.compare is not None:
        other = json.loads(args.compare.read_text())['stateIds']
        if other != report['stateIds']:
            first = next((i for i, (a, b) in enumerate(zip(other, report['stateIds'])) if a != b),
                         min(len(other), len(report['stateIds'])))
            print(f'STATE_IDS_DIFFER at quantum {first} ({len(other)} vs {len(report["stateIds"])})', file=sys.stderr)
            sys.exit(1)
        print(f'state ids equal ({len(other)})')


if __name__ == '__main__':
    main()
