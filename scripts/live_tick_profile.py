#!/usr/bin/env python3
"""Headless live-tick profiles on a saved package: the live loop and the persistent episode.

  live_tick_profile.py PACKAGE --out OUT.json [--config CONFIG.json] [--quantum 0.025] [--quanta 80]
                       [--seed 0] [--real-time] [--json-display] [--no-timers] [--ack-delay-ms 0]
                       [--compare OTHER.json] [--native-coverage]

  live_tick_profile.py PACKAGE (--scenario late|helper|loaded|wet | --recorded LIVE.json) --out OUT.json
                       [--mode wall|stages|coverage] [--seed 1] [--compare OTHER.json]
                       [--no-replay] [--export-package RECORDING.ressectionlab]

Episode scenarios run unpaced through ``EpisodeRunner`` and its normal commit and synchronous stream paths.
Recorded workloads use the app receipt's mailbox commands and compare its commit ids. See docs/rehearsal-performance.md for setup.
Set ``RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1`` to include field families, bytes, source age and tick kinds.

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
import hashlib
import importlib
import inspect
import json
import math
import os
import platform
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import warnings
from collections import Counter
from pathlib import Path
from types import CodeType, SimpleNamespace

import numpy as np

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


def stage_codes(functions):
    """Resolve the original stage code before instrumentation and omit ambiguous wrappers."""
    by_code = {}
    for name, function in functions:
        code = function if isinstance(function, CodeType) else getattr(inspect.unwrap(function), '__code__', None)
        if code is not None:
            by_code.setdefault(code, set()).add(name)
    for names in by_code.values():
        if len(names) > 1:
            warnings.warn(f"Omitting ambiguous profiling stages: {', '.join(sorted(names))}", stacklevel=2)
    return {code: names.pop() for code, names in by_code.items() if len(names) == 1}


def _native_binding(function):
    """A pybind method's CALL reports the bound wrapper, while C_RETURN reports its builtin."""
    if inspect.ismethod(function) and inspect.isbuiltin(function.__func__):
        return function.__func__
    return function


def _native_owner(function):
    """The extension module a callable belongs to (``resectionlab._*`` only), or None."""
    module = getattr(function, '__module__', None)
    if type(module) is not str:
        module = getattr(type(getattr(function, '__self__', None)), '__module__', None)
    if type(module) is str and module.startswith(NATIVE_PREFIX) and not (
            inspect.isfunction(function) or inspect.ismethod(function)):
        return module
    return None


_MATERIAL_OUTPUT_STAGES = frozenset(('materialRasterSamples', 'materialRasterRas', 'materialPointTransport',
                                     'materialGroupedTransport', 'materialPiaRows', 'materialLabelRows'))


class NativeCoverage:
    """Native execution coverage of a run: time inside compiled calls by stage, crossings, payload, memory.

    ``sys.monitoring`` on its own tool id, observing and never wrapping (the qualified extension's bindings guard
    and the load-time digests of the kernels stay untouched):

    * ``CALL`` identifies calls into ``resectionlab._*``. ``C_RETURN``/``C_RAISE`` close the native call. A call site
      can change from a Python function to a native callable, so it stays monitored;
    * ``PY_START``/``PY_RETURN`` on the stage code objects (``stages``: code -> name; by default the live-tick split
      of ``rehearsal_timing``) keep a stage stack, so each native call is charged to the innermost stage
      (exclusive) and, through the stack, to every enclosing stage (inclusive). Python callbacks pause the running
      native interval. Only the writer thread contributes coverage.

    Measured per stage: wall ms inclusive and exclusive, native ms inclusive and exclusive, entries, native calls.
    ``payloadBytes`` is the size of the first positional argument when it is an array or a bytes-like object: a
    lower bound of what crosses (the other arguments and the results are not visible to ``sys.monitoring``), not a
    count of copies. Memory: process RSS (psutil) at each ``take``. Fallbacks: the selection of every native layer
    and the deltas of its fallback counters. Use a separate wall run to measure performance without this overhead.
    """

    def __init__(self, stages=None, *, prefix=NATIVE_PREFIX, native=True):
        import sys as _sys
        if stages is None:
            from resectionlab.rehearsal_timing import _live_stage_functions
            stages = stage_codes(_live_stage_functions())
        self.stage_of = dict(stages)
        self.prefix = prefix
        self.native = native
        self.thread = threading.get_ident()
        self.monitor = _sys.monitoring
        self.tool = next((tool for tool in (4, 1, 0, 5) if self.monitor.get_tool(tool) is None), None)
        if self.tool is None:
            raise RuntimeError('No monitoring slot for native coverage')
        self.clock = time.perf_counter_ns
        self.stack = []      # [stage, start ns, child wall ns, native ns of this frame, native ns of its subtree]
        self.pending = []    # [callable, start ns, owner, payload, accumulated ns, Python callback depth]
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
        self.array_output_bytes = {}

    def _row(self, name):
        row = self.by_stage.get(name)
        if row is None:
            row = self.by_stage[name] = [0, 0, 0, 0, 0, 0]
        return row

    def _start(self, code, _offset, _exception=None):
        if (not self.pending and code not in self.stage_of) or threading.get_ident() != self.thread:
            return
        if self.pending:
            call = self.pending[-1]
            if call[5] == 0:
                call[4] += self.clock() - call[1]
            call[5] += 1
        if code in self.stage_of:
            self.stack.append([self.stage_of[code], self.clock(), 0, 0, 0])

    def _finish(self, code, _offset, _value):
        if (not self.pending and code not in self.stage_of) or threading.get_ident() != self.thread:
            return
        if self.pending:
            call = self.pending[-1]
            call[5] -= 1
            if call[5] == 0:
                call[1] = self.clock()
        if code not in self.stage_of or not self.stack or self.stack[-1][0] != self.stage_of[code]:
            return
        name, start, child, own, subtree = self.stack.pop()
        wall = self.clock() - start
        if name in _MATERIAL_OUTPUT_STAGES:
            values = _value if type(_value) is tuple else (_value,)
            size = sum(value.nbytes for value in values if type(value) is np.ndarray)
            self.array_output_bytes[name] = self.array_output_bytes.get(name, 0) + size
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
        if threading.get_ident() != self.thread:
            return
        function = _native_binding(function)
        owner = _native_owner(function) if self.prefix == NATIVE_PREFIX else (
            getattr(function, '__module__', None) if str(getattr(function, '__module__', '')).startswith(self.prefix)
            else None)
        if owner is None:
            return
        size = 0
        if argument is not self.monitor.MISSING:
            size = getattr(argument, 'nbytes', None)
            if size is None:
                size = len(argument) if isinstance(argument, (bytes, bytearray)) else 0
        self.pending.append([function, self.clock(), owner, size, 0, 0])

    def _native_end(self, _code, _offset, function, _argument):
        if (threading.get_ident() != self.thread or not self.pending
                or self.pending[-1][0] is not _native_binding(function)):
            return
        _, start, owner, size, spent, _ = self.pending.pop()
        spent += self.clock() - start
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
            if self.native:
                self.monitor.register_callback(self.tool, events.PY_RESUME, self._start)
                self.monitor.register_callback(self.tool, events.PY_YIELD, self._finish)
                self.monitor.register_callback(self.tool, events.PY_THROW, self._start)
                self.monitor.set_events(self.tool, events.PY_START | events.PY_RETURN | events.PY_UNWIND |
                                        events.PY_RESUME | events.PY_YIELD | events.PY_THROW | events.CALL)
            else:
                for code in self.stage_of:
                    self.monitor.set_local_events(self.tool, code, events.PY_START | events.PY_RETURN)
                self.monitor.set_events(self.tool, events.PY_UNWIND)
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
        for event in (events.PY_START, events.PY_RETURN, events.PY_UNWIND, events.PY_RESUME, events.PY_YIELD,
                      events.PY_THROW, events.CALL, events.C_RETURN, events.C_RAISE):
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
        layers['material (_material_cpp)']['fieldStore'] = surgical_material_native.field_identity()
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
        from resectionlab import native_backend, surgical_contact_native, surgical_material_native, surgical_world_state
        counters = {key: value for key, value in native_backend._counters.items()
                    if type(value) is int and ('Fallback' in key or key in ('referenceCalls', 'unsupportedCalls'))}
        counters['contactReferenceCalls'] = surgical_contact_native._counters.get('reference', 0)
        counters['contactNativeCalls'] = surgical_contact_native._counters.get('native', 0)
        world = surgical_world_state.counters()
        counters.update({f'world.{key}': world[key] for key in ('referenceTicks', 'memoMisses', 'kernelMisses')})
        material = surgical_material_native.counters()
        counters['material.unavailable'] = material['unavailable']
        counters.update({f'material.transport.{reason}': count
                         for reason, count in material['transportReferenceByReason'].items()})
        counters.update({f'material.field.{reason}': count for reason, count in material['fieldFallbackByReason'].items()})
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
            coverage = NativeCoverage().__enter__()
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


EPISODE_SCHEMA = 'resectionlab.episode-tick-profile.v1'
CUT = {'amplitude': 1., 'aspiration': .5, 'irrigation': 2., 'duty': 1.}


class UnsupportedEpisode(ValueError):
    """The checkpoint or scenario cannot exercise the requested workload."""


class CommitMismatch(RuntimeError):
    """Abort immediately even when the boundary occurred inside command admission."""


class CommitComparison:
    """Compare at the observed boundary, before running the next tick."""

    def __init__(self, expected=None, *, keys=('position', 'revision', 'stateAfter', 'action', 'outcome')):
        self.expected = expected
        self.keys = keys
        self.rows = []

    def add(self, row):
        index = len(self.rows)
        self.rows.append(row)
        if self.expected is None:
            return
        if index >= len(self.expected):
            raise CommitMismatch(f'unexpected commit {index + 1}: {row["stateAfter"]}')
        other = self.expected[index]
        for key in self.keys:
            if row[key] != other[key]:
                detail = f': {row[key]} != {other[key]}' if key == 'stateAfter' else ''
                raise CommitMismatch(f'commit {index + 1} differs in {key}{detail}')

    def finish(self):
        if self.expected is not None and len(self.rows) != len(self.expected):
            raise CommitMismatch(f'missing commit {len(self.rows) + 1}: observed {len(self.rows)} of {len(self.expected)}')


def _sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _episode_identity(package):
    import numpy
    import scipy
    from integrated_rehearsal import CONFIGURATION
    from resectionlab import reference_paths

    engine_dir = Path(reference_paths.__file__).resolve().parent

    def git(*args):
        return subprocess.check_output(['git', '-C', str(ROOT), *args], text=True).strip()

    sources = git('ls-files', 'src/resectionlab', 'scripts/engine_segment_bench.py',
                  'scripts/integrated_rehearsal.py', 'scripts/live_tick_profile.py').splitlines()
    source_hashes = {}
    for name in sources:
        path = (engine_dir / name.removeprefix('src/resectionlab/')
                if name.startswith('src/resectionlab/') else ROOT / name)
        if path.suffix in ('.py', '.cpp', '.hpp', '.h', '.c') and path.is_file():
            source_hashes[name] = _sha256(path)
    binaries = {path.name: _sha256(path) for path in sorted(engine_dir.glob('_*.so'))}
    hardware = {'cpu': platform.processor(), 'cores': os.cpu_count()}
    if sys.platform == 'darwin':
        cpu, model, memory = subprocess.check_output(
            ['sysctl', '-n', 'machdep.cpu.brand_string', 'hw.model', 'hw.memsize'], text=True).splitlines()
        hardware.update(cpu=cpu, model=model, memoryBytes=int(memory))
    surface = package.parent / 'operative-source-surfaces.npz'
    return {
        'machine': {'host': platform.node(), 'os': platform.platform(), **hardware, 'loadAverage': os.getloadavg(),
                    'python': sys.version, 'numpy': numpy.__version__, 'scipy': scipy.__version__,
                    'threadEnvironment': {key: os.environ.get(key) for key in (
                        'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'MKL_NUM_THREADS')}},
        'commit': git('rev-parse', 'HEAD'), 'engineSourceDirectory': str(engine_dir),
        'sources': source_hashes, 'binaries': binaries,
        'pythonBinarySha256': _sha256(Path(sys.executable)),
        'packageSha256': _sha256(package), 'integratedConfigurationSha256': _sha256(CONFIGURATION),
        'sourceSurfaceSha256': _sha256(surface) if surface.is_file() else None,
        'referencePaths': sorted(reference_paths.REFERENCE_PATHS),
    }


def _stage_functions(mode):
    from resectionlab.rehearsal_timing import _live_stage_functions
    from resectionlab.surgical_live_loop import EpisodeRunner

    boundaries = {'apply': 'episodeInput', 'on_commit': 'episodeInstall', 'publish': 'episodePublish',
                  'sample_wall': 'episodeSampleWall', 'sample_view_fields': 'episodeSampleViewFields',
                  'send_fields': 'episodeSendFields'}
    for code in EpisodeRunner.run.__code__.co_consts:
        if isinstance(code, CodeType) and code.co_name in boundaries:
            yield boundaries[code.co_name], code
    if mode == 'wall':
        return
    yield from _live_stage_functions()
    stages = (
        ('episodeCommit', 'surgical_episode_loop', 'EpisodeLoop.commit'),
        ('tickUncommitted', 'surgical_engine', 'SurgicalEngine.tick_uncommitted'),
        ('stateIdentity', 'surgical_engine', 'SurgicalEngine.state_id'),
        ('restSnapshot', 'surgical_world_clock', '_rest_snapshot'),
        ('restPredicates', 'surgical_world_clock', '_rest'),
        ('restLedgerDigest', 'surgical_world_clock', '_ledger_digest'),
        ('motionTrajectory', 'surgical_world_clock', 'run_trajectory'),
        ('motionFirstContact', 'surgical_world_clock', '_first_contact'),
        ('motionDwell', 'surgical_world_clock', 'dwell'),
        ('instrumentContact', 'surgical_clock', 'advance_instruments'),
        ('tubeAdmission', 'surgical_passive_contact', 'admit_tube_pose'),
        ('tubeWitnesses', 'surgical_passive_contact', '_tube_witnesses'),
        ('fluidFlood', 'surgical_fluid_hydrostatic', '_flood_for'),
        ('fluidComponents', 'surgical_fluid_hydrostatic', '_linked_components'),
        ('fluidDrain', 'surgical_fluid_hydrostatic', '_drain'),
        ('fluidDescent', 'surgical_fluid_hydrostatic', '_descend'),
        ('fluidExtendPia', 'surgical_fluid_container', 'exterior_open'),
        ('fluidMerge', 'surgical_fluid_hydrostatic', '_merge'),
        ('fluidSplit', 'surgical_fluid_hydrostatic', '_split'),
        ('stationaryInstruments', 'surgical_world_clock', '_stationary_instruments'),
        ('vesselContacts', 'surgical_embedded_vessels', '_contacts'),
        ('vesselToolCapsules', 'surgical_embedded_vessels', '_tool_capsules'),
        ('materialPlan', 'surgical_cusa_flat_tip', 'plan'),
        ('materialGather', 'surgical_cusa_flat_tip', 'gather'),
        ('materialTubeGather', 'surgical_cusa_flat_tip', '_gather_tube'),
        ('materialSweptRegions', 'surgical_cusa_flat_tip', 'swept_regions'),
        ('materialAnnulusSweep', 'surgical_cusa_flat_tip', 'swept_annulus_touch'),
        ('materialContactStop', 'surgical_cusa_flat_tip', 'contact_limited_pose'),
        ('materialRasterSamples', 'surgical_removal_field', '_Frame.samples'),
        ('materialRasterRas', 'surgical_removal_field', '_Frame.to_ras'),
        ('materialRasterOwners', 'surgical_removal_field', '_pairs'),
        ('materialOwnerPatch', 'surgical_removal_field', '_cut_transport'),
        ('materialPointTransport', 'surgical_tissue_mechanics_v3', 'CutBoundaryTransport.points_ras'),
        ('materialGroupedTransport', 'surgical_cusa_flat_tip', '_grouped_transport'),
        ('materialMasksAndRadii', 'surgical_material_boundary', 'current_masks_and_radii'),
        ('materialPiaRows', 'surgical_material_boundary', '_Table.info'),
        ('materialPiaCompute', 'surgical_material_boundary', '_Table._compute'),
        ('materialPiaNearest', 'surgical_material_boundary', '_nearest'),
        ('materialLabelRows', 'surgical_material_boundary', '_LabelTable.info'),
        ('materialFrontValues', 'surgical_material_boundary', 'uncut_values'),
        ('materialPolytopeBuild', 'surgical_material_native', '_build'),
        ('materialPolytopeReconcile', 'surgical_material_native', '_Mirror.reconcile'),
        ('fieldPublisher', 'surgical_live_loop', 'FieldPublisher.sample'),
        ('pialBand', 'surgical_live_loop', 'PialBand.rows'),
        ('pialBandOverlay', 'surgical_live_loop', 'PialBand._overlay_rows'),
        ('pialDisplayRows', 'surgical_pial_boundary', 'episode_positions'),
        ('pialDisplayLayers', 'surgical_pial_boundary', 'episode_position_layers'),
        ('pialBaseMotion', 'surgical_pial_boundary', '_base_motion_result'),
        ('pialTransportVoxels', 'surgical_pial_boundary', '_transport_voxels'),
        ('pialTransportBinding', 'surgical_pial_boundary', '_transport_binding'),
        ('cutTransport', 'surgical_tissue_mechanics_v3', 'cut_transport'),
        ('fluidContainerTable', 'surgical_fluid_container', 'table'),
        ('fluidContainerSolve', 'surgical_fluid_container', 'solve'),
        ('fluidRedistribution', 'surgical_fluid_hydrostatic', '_settle'),
        ('fluidBooking', 'surgical_fluid_hydrostatic', '_book_v4'),
        ('hex8Factor', 'surgical_tissue_mechanics_v4', 'CoupledSolver._factor'),
        ('hex8History', 'surgical_tissue_mechanics_v4', 'history_cached'),
        ('hex8Pieces', 'surgical_tissue_mechanics_v4', '_piece_domain'),
    )
    for name, module, path in stages:
        value = importlib.import_module('resectionlab.' + module)
        for part in path.split('.'):
            value = getattr(value, part, None)
        if value is not None:
            yield name, getattr(value, 'fget', value)


def _episode_checkpoint(package, report):
    import engine_segment_bench as bench
    from resectionlab.imaging import read_case_artifacts
    from resectionlab.surgical_bridge import _TRANSACTION_EXCLUDED_RECORD

    artifacts = read_case_artifacts(package)
    toolbox = artifacts['surgical_toolbox']
    if 'nativeStudyReplay' in artifacts or any(key in toolbox for key in _TRANSACTION_EXCLUDED_RECORD):
        raise UnsupportedEpisode('this package admits replay or planning only')
    scene, record, branch = bench.load_package(package)
    point = record.get('checkpoint')
    if not point or point['position'] != len(record['actions']) or point['stateId'] != record['stateId']:
        raise UnsupportedEpisode('requires an exact embedded endpoint checkpoint')
    engine = bench.start_from_state(scene, record, point['position'], point['state'], {point['position']: point['stateId']})
    report.update(checkpoint={'position': point['position'], 'stateId': point['stateId'], 'sceneId': scene.identity},
                  setup=[])
    return engine, branch


def _effective_declarations(engine):
    from resectionlab import surgical_removal_field as removal

    state = engine.state
    fluid = state.get('fluidLawV2') or {}
    field = (state.get('cusaV4') or {}).get(removal.PROPERTY) or {}
    return {
        'worldClockV2': {k: v for k, v in state['worldClockV2'].items() if k in ('revision', 'rateHz', 'restLaw')},
        'removalFieldV1': field.get('declaration'),
        'tissueMechanicsV3': (state.get('tissueMechanicsV3') or {}).get('declaration'),
        'embeddedVesselsV1': (state.get('embeddedVesselsV1') or {}).get('declaration'),
        'membranesV1': (state.get('membranesV1') or {}).get('declaration'),
        'fluidLawV2': {k: v for k, v in fluid.items() if k in ('revision', 'containerRevision', 'boundaryRevision')},
        'cusaPassiveContactRevision': state.get('cusaPassiveContactRevision'),
    }


def _prepare_episode(package, seed, report):
    import integrated_rehearsal as integrated

    engine, branch = _episode_checkpoint(package, report)
    right = engine.state['slots']['right']
    if right['instrument'] != 'cusa' or not right['inserted']:
        raise UnsupportedEpisode('checkpoint must show the right CUSA at site A')
    site = np.array(right['position'])
    q = list(right['quaternion'])
    axis = np.array(_axis(q))

    def step(action):
        result = engine.step(action)
        accepted = result['status'] == 'accepted'
        report['setup'].append({'action': engine.actions[-1] if accepted else action, 'position': len(engine.actions),
                                'stateAfter': result.get('stateId'),
                                'outcome': result['status'], 'reason': result.get('reason')})
        if not accepted:
            raise UnsupportedEpisode(f'{action["operation"]} {action["slot"]}: {result.get("reason")}')

    for slot, held in sorted(engine.state['slots'].items()):
        if held['inserted'] or held['active']:
            step({'slot': slot, 'operation': 'withdraw', 'duration': 3.})
            if engine.state['slots'][slot]['inserted']:
                raise UnsupportedEpisode(f'{slot} withdrawal did not clear the field')
    # Same exterior-depth projection as the desktop scenario, using the actual withdrawal endpoint.
    depth = max(10., float(axis @ (site - engine.state['slots']['right']['position'])))
    configuration = integrated.sandbox_configuration()
    for action in integrated.opening_declarations(configuration):
        # Re-declaring the same stepping revision is unnecessary and changes its clock origin.
        if 'steppingRevision' in action and engine.state.get('worldClockV2', {}).get('revision') in (2, 3):
            continue
        step(action)
    centre, source = integrated.patch_centre(engine)
    if centre is None:
        raise UnsupportedEpisode('no declared patch centre at the exposure')
    actions, notes = integrated.patch_declarations(engine, centre, configuration)
    report['declarationNotes'] = notes
    for action in actions:
        step(action)
    if engine.state.get('worldClockV2', {}).get('rateHz') != configuration['stepping']['worldClockHz']:
        raise UnsupportedEpisode('checkpoint world clock does not match the integrated tick rate')
    if engine.state['worldClockV2']['revision'] != 3:
        step({'slot': 'right', 'operation': 'configure', 'steppingRevision': 3})

    report['effectiveDeclarations'] = {**_effective_declarations(engine), 'patchCentreSource': source}
    # The hidden scenario uses xorshift32 for the first transverse azimuth.
    x = (seed & 0xffffffff) or 1
    x = (x ^ (x << 13)) & 0xffffffff
    x ^= x >> 17
    x = (x ^ (x << 5)) & 0xffffffff
    ref = [0., 0., 1.] if abs(axis[2]) < .9 else [1., 0., 0.]
    u = np.array(_unit(np.cross(axis, ref)))
    angle = x / 2**32 * 2 * math.pi
    across = u * math.cos(angle) + np.cross(axis, u) * math.sin(angle)
    report['targets'] = {'siteA': {'position': site.tolist(), 'quaternion': q},
                         'axis': axis.tolist(), 'across': across.tolist(), 'exteriorDepthMm': depth}
    return engine, branch


def _episode_phases(engine, scenario, targets):
    import numpy as np
    from resectionlab.surgical_live_loop import _qmul

    q = targets['siteA']['quaternion']
    p, a, across = (np.asarray(row) for row in (targets['siteA']['position'], targets['axis'], targets['across']))
    depth = targets['exteriorDepthMm']

    def goal(kind, slot='right', **fields):
        return {'kind': kind, 'slot': slot, **fields}

    def pose(point, quat=q):
        return {'position': [float(v) for v in point], 'quaternion': [float(v) for v in quat]}

    def at(distance, speed, apply=False):
        return goal('move', pose=pose(p + a * distance), speedMmPerSecond=speed, apply=apply,
                    **({'parameters': CUT} if apply else {}))

    def phase(name, group, *goals, seconds=None):
        return {'name': name, 'group': group, 'goals': list(goals), 'seconds': seconds}

    yield phase('cutter exchange', 'setup', goal('exchange', instrument='cusa'))
    yield phase('cutter place', 'setup', goal('place', pose=pose(p - a * depth)))
    yield phase('approach A', 'approach', at(0., 10.))
    yield phase('activate', 'setup', goal('activate', parameters=CUT))
    for distance in (1., .4, 1.6, .8, 2.):
        yield phase(f'cut {distance:g} mm', 'carve', at(distance, 2., True))
    if scenario in ('helper', 'loaded'):
        tilt = math.radians(20.)
        helper_axis = a * math.cos(tilt) - across * math.sin(tilt)
        rot = np.asarray(_unit(np.cross(a, helper_axis))) * math.sin(tilt / 2)
        hq = list(_qmul([*rot, math.cos(tilt / 2)], q))
        hp = p + 3. * across
        exterior = hp - depth * helper_axis
        targets['helper'] = {'site': pose(hp, hq), 'exterior': pose(exterior, hq), 'axis': helper_axis.tolist()}
        yield phase('helper exchange', 'setup', goal('exchange', 'left', instrument='brain_retractor'))
        for _ in range(8):
            here = np.asarray(engine.state['slots']['left']['position'])
            distance = float(np.linalg.norm(exterior - here))
            if distance <= 200.:
                break
            yield phase('helper exterior transit', 'setup',
                        goal('place', 'left', pose=pose(here + (exterior - here) * 200. / distance, hq)))
        yield phase('helper place', 'setup', goal('place', 'left', pose=pose(exterior, hq)))
        yield phase('both approach and cut', 'carveHelper',
                    goal('move', 'left', pose=pose(hp, hq), speedMmPerSecond=10.), at(1.2, 2., True))
        yield phase('helper hold', 'setup', goal('hold', 'left'))
        yield phase('apply beside helper', 'stationaryHelper', goal('apply', seconds=2., parameters=CUT))
        yield phase('helper release', 'setup', goal('release', 'left'))
        yield phase('helper withdrawal', 'approach', goal('withdraw', 'left', distanceMm=min(depth + 5., 250.),
                                                          speedMmPerSecond=10.))
    yield phase('stationary apply', 'stationary', goal('apply', seconds=3., parameters=CUT))
    if scenario == 'wet':
        irrigate = {**CUT, 'amplitude': 0., 'aspiration': 0.}
        aspirate = {**CUT, 'amplitude': 0., 'irrigation': 0.}
        yield phase('irrigate without aspiration', 'wetDeposit', goal('apply', seconds=2., parameters=irrigate))
        yield phase('deactivate for fluid settling', 'setup', goal('deactivate'))
        yield phase('observe liquid settling', 'wetRedistribution', seconds=2.)
        yield phase('activate aspiration', 'setup', goal('activate', parameters=aspirate))
        yield phase('aspirate without irrigation', 'wetAspiration', goal('apply', seconds=2., parameters=aspirate))
    yield phase('deactivate', 'setup', goal('deactivate'))
    yield phase('back out', 'approach', at(-3., 10.))
    yield phase('settle', 'idle', seconds=70.)
    yield phase('reactivate', 'setup', goal('activate', parameters=CUT))
    yield phase('revisit A', 'approach', at(1., 5.))
    for distance in (2.4, 1.4, 2.8):
        yield phase(f'late cut {distance:g} mm', 'carveLate', at(distance, 2., True))
    yield phase('late stationary apply', 'stationaryLate', goal('apply', seconds=2., parameters=CUT))
    yield phase('late deactivate', 'setup', goal('deactivate'))
    yield phase('late idle', 'idleLate', seconds=3.)


class RecordedControls:
    """The accepted mailbox inputs, ordered by revision and original sequence."""

    def __init__(self, receipt):
        from resectionlab.surgical_episode_loop import validate_goal
        from resectionlab.surgical_live_loop import EPISODE_CONTROL_TRACE

        if receipt.get('schema') == EPISODE_CONTROL_TRACE:
            trace = receipt
        else:
            ends = (receipt.get('episode') or {}).get('ends', [])
            traces = [end['summary']['controlTrace'] for end in ends
                      if (end.get('summary') or {}).get('controlTrace')]
            if len(traces) != 1:
                raise ValueError('receipt must contain exactly one episode control trace')
            trace = traces[0]
        if trace.get('schema') != EPISODE_CONTROL_TRACE or trace.get('status') not in ('stopped', 'failed'):
            raise ValueError('unsupported episode control trace')
        if type(trace.get('ticks')) is not int or trace['ticks'] < 0:
            raise ValueError('invalid trace tick count')
        self.trace = trace
        self.by_revision = {}
        last_revision, last_seq = 0, 0
        for row in trace['commands']:
            revision, seq, command, payload = (row[k] for k in ('afterRevision', 'seq', 'command', 'payload'))
            if (type(revision) is not int or not last_revision <= revision <= trace['ticks']
                    or type(seq) is not int or seq <= last_seq):
                raise ValueError('trace commands must follow their original revision and sequence order')
            if command == 'setGoal':
                payload = {'goal': validate_goal(payload['goal'])}
            elif command == 'cancelGoal' and payload.get('slot') in ('left', 'right'):
                payload = {'slot': payload['slot']}
            elif command == 'saveEpisode':
                payload = {'path': 'profile:recorded-save'}
            else:
                raise ValueError(f'unsupported trace command: {command}')
            self.by_revision.setdefault(revision, []).append((seq, command, payload, None))
            last_revision, last_seq = revision, seq

    def __call__(self, revision):
        # A failed trace gets one further attempt so the original refusal remains observable.
        finished = revision > self.trace['ticks'] or (
            revision == self.trace['ticks'] and self.trace['status'] == 'stopped')
        return self.by_revision.get(revision, ()), finished


def _recorded_tick_group(row, admitted):
    operations = row['operations']
    effects = row['effects'].values()
    kinds = '+'.join(f'{slot}:{operation}' for slot, operation in sorted(operations.items())) or 'idle'
    for _, command, payload, _ in admitted:
        if command == 'setGoal' and payload['goal']['kind'] == 'exchange':
            kinds += f"/{payload['goal']['slot']}:exchange"
        elif command == 'saveEpisode':
            kinds += '/save'
    if any(effect.get('removedSubSamples') or effect.get('removedCells') for effect in effects):
        kinds += '/carve'
    if any(effect.get('contactStop') for effect in effects):
        kinds += '/contact-stop'
    if row['refusals']:
        kinds += '/refused-control'
    return kinds


class EpisodeSamples:
    def __init__(self, monitor):
        self.monitor = monitor
        self.ticks = {}
        self.settled_idle = []
        self.last = {}
        self.last_native = self.last_calls = 0
        self.last_payload = 0
        self.last_outputs = {}
        self.sequence = []

    def start(self):
        self.last = {name: tuple(row) for name, row in self.monitor.by_stage.items()}
        self.last_native, self.last_calls = self.monitor.native_ns, self.monitor.calls
        self.last_payload = self.monitor.payload
        self.last_outputs = self.monitor.array_output_bytes.copy()

    def tick(self, group, step_ms, settled_idle, *, includes_input=False):
        stages = self.monitor.by_stage
        steps = {}
        for name, row in stages.items():
            previous = self.last.get(name, (0, 0, 0, 0, 0, 0))
            if row[0] != previous[0]:
                steps[name] = ((row[1] - previous[1]) / 1e6, (row[2] - previous[2]) / 1e6,
                               row[0] - previous[0], row[5] - previous[5],
                               self.monitor.array_output_bytes.get(name, 0) - self.last_outputs.get(name, 0))
        wall = step_ms if includes_input else step_ms + steps.get('episodeInput', (0., 0.))[0]
        row = (wall, steps, self.monitor.native_ns - self.last_native, self.monitor.calls - self.last_calls,
               self.monitor.payload - self.last_payload)
        self.sequence.append((group, row))
        self.ticks.setdefault(group, []).append(row)
        if settled_idle:
            self.settled_idle.append(row)
        self.start()

    def summary(self):
        def summarize(rows):
            wall = stats(row[0] for row in rows)
            stages = {}
            for name in sorted(set().union(*(row[1] for row in rows))):
                times = [row[1].get(name, (0., 0., 0, 0, 0)) for row in rows]
                stages[name] = {'inclusiveMs': stats(x[0] for x in times), 'exclusiveMs': stats(x[1] for x in times),
                                'entries': sum(x[2] for x in times), 'nativeCalls': sum(x[3] for x in times),
                                'arrayOutputBytes': sum(x[4] for x in times)}
            return {'ticks': len(rows), 'tickMs': wall, 'ticksPerSecond': len(rows) * 1000 / wall['sum'],
                    'stages': dict(sorted(stages.items(), key=lambda item: -item[1]['exclusiveMs']['sum'])),
                    'nativeShare': sum(row[2] for row in rows) / 1e6 / wall['sum'] if self.monitor.native else None,
                    'crossingsPerTick': sum(row[3] for row in rows) / len(rows) if self.monitor.native else None,
                    'firstArgumentPayloadBytesPerTick': (sum(row[4] for row in rows) / len(rows)
                                                         if self.monitor.native else None)}

        if not self.ticks:
            return {}
        result = {group: summarize(rows) for group, rows in self.ticks.items()}
        result['all'] = summarize([row for rows in self.ticks.values() for row in rows])
        if self.settled_idle:
            result['settledIdle'] = summarize(self.settled_idle)
        return result

    def tail(self, *, threshold=None):
        if not self.sequence:
            return {}
        strict = threshold is not None
        if threshold is None:
            threshold = percentile([row[0] for _, row in self.sequence], 95)
        groups, stages, slow, totals = Counter(), Counter(), [], Counter()
        for revision, (group, row) in enumerate(self.sequence, 1):
            if row[0] < threshold or (strict and row[0] == threshold):
                continue
            ranking = sorted(row[1], key=lambda name: -row[1][name][1])
            groups[group] += 1
            totals.update({name: values[1] for name, values in row[1].items()})
            if ranking:
                stages[ranking[0]] += 1
            slow.append({'revision': revision, 'group': group, 'tickMs': row[0],
                         'topExclusiveMs': {name: row[1][name][1] for name in ranking[:4]}})
        return {'thresholdMs': threshold, 'ticks': len(slow), 'share': len(slow) / len(self.sequence),
                'groups': dict(groups.most_common()), 'dominantStages': dict(stages.most_common()),
                'exclusiveStageMs': dict(totals.most_common()),
                'slowestTicks': sorted(slow, key=lambda row: -row['tickMs'])[:10]}


def _episode_outcome(receipt):
    return {key: receipt.get(key) for key in ('status', 'reason', 'completedFraction', 'elapsedSeconds')}


def _replay_episode(start, commits):
    from resectionlab.surgical_engine import replaying

    with replaying():
        for row in commits:
            outcome = start.step(row['action'])
            if outcome.get('stateId') != row['stateAfter']:
                raise ValueError(f'replay commit {row["position"]} differs: {outcome.get("stateId")} != {row["stateAfter"]}')
            if _episode_outcome(start.history[-1]) != row['outcome']:
                raise ValueError(f'replay outcome differs at commit {row["position"]}')
    return len(commits)


def profile_episode(package, scenario, *, mode, seed, expected=None, replay=True, export_package=None,
                    recorded=None, tick_ids=False):
    """Run the real EpisodeRunner (including bridge commit and stream publication), without pacing."""
    from resectionlab import surgical_state_stream as stream
    from resectionlab import surgical_fluid_hydrostatic as fluid
    from resectionlab.surgical_live_loop import EpisodeRunner

    report = {'schema': EPISODE_SCHEMA, 'scenario': scenario, 'mode': mode, 'seed': seed, 'package': str(package),
              **_episode_identity(package)}
    check = CommitComparison(expected['commits'] if expected else None)
    report['commits'] = check.rows
    captured = None
    try:
        if recorded is None:
            engine, identity = _prepare_episode(package, seed, report)
        else:
            captured = CommitComparison(recorded.trace['commits'], keys=('position', 'revision', 'stateAfter'))
            report['recordedControlSha256'] = hashlib.sha256(json.dumps(
                recorded.trace, separators=(',', ':'), allow_nan=False, sort_keys=True).encode()).hexdigest()
            engine, identity = _episode_checkpoint(package, report)
            if (engine.state_id != recorded.trace['initialStateId']
                    or len(engine.actions) != recorded.trace['startPosition']):
                raise ValueError('package checkpoint differs from the app episode start')
            report['effectiveDeclarations'] = _effective_declarations(engine)
        report['initialStateId'] = engine.state_id
        report['startPosition'] = len(engine.actions)
        if expected:
            keys = ['scenario', 'seed', 'packageSha256', 'initialStateId', 'recordedControlSha256']
            if recorded is None:
                keys.extend(('integratedConfigurationSha256', 'effectiveDeclarations'))
            elif 'effectiveDeclarations' in expected:
                keys.append('effectiveDeclarations')
            for key in keys:
                if expected.get(key) != report.get(key):
                    raise ValueError(f'workload differs in {key}')
    except UnsupportedEpisode as error:
        return {**report, 'status': 'unsupported', 'reason': str(error)}
    except ValueError as error:
        return {**report, 'status': 'failed', 'reason': str(error)}

    artifacts = {}
    # An already verified embedded endpoint, enrolled as an editable branch without cold replay.
    # EpisodeRunner uses the unchanged bridge admission and commit paths.
    record = {'branchId': identity, 'position': len(engine.actions), 'practiceEpisodes': {identity: {}},
              'branches': {identity: {'actions': engine.actions}}}
    session = SimpleNamespace(cases={identity: SimpleNamespace(artifacts=artifacts)},
                              surgical_sessions={identity: (None, engine, record, artifacts)})
    if recorded is not None:
        # Save boundaries commit and rebase through the normal runner. The unpaced workload excludes disk I/O.
        session.execute = lambda *_args: None
    runner = EpisodeRunner('tick-profile', real_time=False)
    monitor = NativeCoverage(stage_codes(_stage_functions(mode)), native=mode == 'coverage')
    samples = EpisodeSamples(monitor)
    phases = report['phases'] = []
    observations = report['observations'] = {'shiftLevels': [], 'maxSolverIterations': 0, 'maxResidual': None,
                                            'maxLoadedSolverIterations': 0, 'maxLoadedResidual': None,
                                            'maxHeldCells': 0, 'fluidBefore': fluid.ledger_v4(engine),
                                            'redistributionTicksWithoutSources': 0}
    current, sequence = None, None
    if tick_ids:
        report['tickStateIds'] = []
    active = set()
    phase_feed = None
    last_fluid = None

    def enter_phase():
        nonlocal current
        revision = runner.loop.revision
        if current is not None:
            current.update(endRevision=revision, ticks=revision - current['startRevision'],
                           actualSeconds=(revision - current['startRevision']) / runner.loop.rate)
        current = next(phase_feed, None)
        if current is None:
            runner.stop('Frozen workload complete.')
            return
        current['startRevision'] = revision
        current['sequence'] = []
        current['outcomes'] = []
        for goal in current['goals']:
            seq = runner.post('setGoal', goal=goal)
            current['sequence'].append(seq)
            active.add(seq)
        phases.append(current)
        if current['group'] != sequence:
            print(f'{scenario}: {current["group"]} at tick {revision}', file=sys.stderr, flush=True)

    def observe_tick(loop):
        nonlocal last_fluid
        state = loop.engine.state
        levels = observations['shiftLevels']
        level = (state.get('brainShiftV1') or {}).get('level')
        if not levels or levels[-1]['level'] != level:
            levels.append({'revision': loop.revision, 'level': level})
        solver = (state.get('tissueMechanicsV3') or {}).get('lastTick') or {}
        observations['maxSolverIterations'] = max(observations['maxSolverIterations'], solver.get('iterations') or 0)
        residual = solver.get('relativeResidual')
        if residual is not None and math.isfinite(residual):
            observations['maxResidual'] = max(residual, observations['maxResidual'] or 0.)
        held = len(state['slots']['left'].get('grip', []))
        if current is not None and current['group'] == 'stationaryHelper':
            observations['maxHeldCells'] = max(observations['maxHeldCells'], held)
            if held:
                observations['maxLoadedSolverIterations'] = max(observations['maxLoadedSolverIterations'],
                                                                solver.get('iterations') or 0)
                if residual is not None and math.isfinite(residual):
                    observations['maxLoadedResidual'] = max(residual, observations['maxLoadedResidual'] or 0.)
        if scenario == 'wet':
            law = (state.get(fluid.FIELD) or {}).get('ledgerV4') or {}
            counters = tuple(law.get(side, {}).get(key, 0) for side, key in
                             (('in', 'cusaIrrigationQ'), ('out', 'cusaAspirationQ'), ('in', 'woundQ'),
                              ('in', 'oozeQ'), ('out', 'spilledQ'), ('out', 'displacedQ')))
            volumes = state.get('fluid', {})
            if last_fluid is not None and last_fluid[0] == counters and last_fluid[1] != volumes:
                if volumes and math.isclose(sum(volumes.values()), sum(last_fluid[1].values()), abs_tol=1e-6):
                    observations['redistributionTicksWithoutSources'] += 1
            last_fluid = counters, dict(volumes)

    def observe_id(row):
        if not tick_ids:
            return
        state_id = runner.loop.engine.state_id
        report['tickStateIds'].append(state_id)
        if expected and 'tickStateIds' in expected:
            ids = expected['tickStateIds']
            if row['revision'] > len(ids) or ids[row['revision'] - 1] != state_id:
                raise CommitMismatch(f'world tick {row["revision"]} differs: {state_id}')
        # A separately requested per-tick digest is outside the timing budget.
        samples.start()

    def record_tick(row, work_ms):
        admitted = recorded.by_revision.get(row['revision'] - 1, ())
        samples.tick(_recorded_tick_group(row, admitted), work_ms, False, includes_input=True)
        observe_tick(runner.loop)
        observe_id(row)

    def emit(event):
        nonlocal phase_feed, sequence
        loop = runner.loop
        kind = event['kind']
        if kind == 'started':
            samples.start()
            if recorded is not None:
                return
            phase_feed = _episode_phases(loop.engine, scenario, report['targets'])
            original_step = loop.step

            def step():
                started = time.perf_counter_ns()
                row = original_step()
                elapsed_ms = (time.perf_counter_ns() - started) / 1e6
                group = current['group']
                shift = loop.engine.state.get('brainShiftV1') or {}
                settled_idle = bool(shift) and group in ('idle', 'idleLate') and shift.get('level') == shift.get('settlingSteps')
                samples.tick(group, elapsed_ms, settled_idle)
                observe_tick(loop)
                observe_id(row)
                sequence = group
                requested = current['seconds']
                if requested is not None:
                    done = loop.revision - current['startRevision'] >= round(requested * loop.rate)
                else:
                    done = not active and not loop.goals
                if done:
                    enter_phase()
                return row

            loop.step = step
            enter_phase()
        elif kind == 'commit':
            receipt = loop.engine.history[-1]
            boundary = {'position': event['position'], 'revision': event['revision'], 'stateAfter': event['stateId'],
                        'action': receipt['action'], 'outcome': _episode_outcome(receipt)}
            check.add(boundary)
            if captured is not None:
                captured.add(boundary)
        elif kind == 'goal' and event['setSeq'] in active:
            active.remove(event['setSeq'])
            current['outcomes'].append({key: event[key] for key in ('goal', 'slot', 'status', 'reason')})
            if not active and not loop.goals and loop.revision > current['startRevision']:
                enter_phase()

    def emit_binary(kind, frame):
        if kind == stream.FIELD:
            runner.post('episodeAck', revision=stream.parse_header(frame)[3])

    def snapshot_rss():
        value = NativeCoverage._rss_bytes()
        return value / 2**20 if value is not None else None

    rss_start = snapshot_rss()
    from resectionlab.surgical_material_native import field_byte_counts
    initial_field_bytes = field_byte_counts()
    start = engine.fork() if replay else None
    with monitor:
        result = runner.run(session, {'caseHash': identity, 'expectedEpisodeId': identity,
                                      'expectedStateId': report['initialStateId']}, emit, emit_binary,
                            _exclusive_scene=True, _control_feed=recorded,
                            _observe_tick=record_tick if recorded is not None else None)
    loop = runner.loop
    report.update(summary=result, timing=samples.summary(), finalStateId=result['stateId'],
                  status='completed' if result['status'] == 'stopped' and current is None else 'failed')
    report['tail'] = samples.tail()
    report['above25ms'] = samples.tail(threshold=25.)
    report['memory'] = {'rssBeforeRunMb': rss_start, 'rssAfterRunMb': snapshot_rss(),
                        'peakRssMb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss /
                        (1 << 20 if sys.platform == 'darwin' else 1 << 10)}
    report['materialFieldBytes'] = {name: size - initial_field_bytes.get(name, 0)
                                    for name, size in field_byte_counts().items()}
    cover = monitor.take(ticks=result['ticks'], label='episode')
    report['nativeCoverage'] = {**monitor.summary(), 'fallbackCounters': cover['fallbackCounters'],
                                'wallPublicationMissCauses': (result.get('wall') or {}).get('missCauses', {}),
                                'functions': cover['functions'] if monitor.native else None,
                                'firstArgumentPayloadBytes': cover['payloadBytes'] if monitor.native else None}
    observations['fluidAfter'] = fluid.ledger_v4(loop.engine)
    if recorded is not None:
        trace = recorded.trace
        matches = (result['ticks'] == trace['ticks'] and result['status'] == trace['status']
                   and result['stateId'] == trace['finalStateId']
                   and result.get('failure', {}).get('message') == trace.get('failure'))
        report['status'] = 'completed' if matches else 'failed'
    if report['status'] == 'failed':
        report['reason'] = result.get('failure', {}).get('message') or 'episode ended at a different boundary'
        return report
    try:
        check.finish()
        if captured is not None:
            captured.finish()
            report['appCommitIdsChecked'] = len(captured.rows)
        if expected and 'tickStateIds' in expected and report.get('tickStateIds') != expected['tickStateIds']:
            raise ValueError('workload differs in world tick ids or count')
        if expected and any(expected['observations'][key] != observations[key]
                            for key in ('fluidBefore', 'fluidAfter')):
            raise ValueError('fluid ledger differs at the start or endpoint')
        if expected and (expected['phases'] != phases or expected['finalStateId'] != report['finalStateId']):
            raise ValueError('workload differs in inputs, timing boundaries or endpoint')
        report['replayIdsChecked'] = _replay_episode(start, check.rows) if replay else None
    except (ValueError, CommitMismatch) as error:
        return {**report, 'status': 'failed', 'reason': str(error)}

    if scenario in ('helper', 'loaded') and not observations['maxHeldCells']:
        report.update(status='unsupported', reason='no helper purchase was retained')
    elif scenario == 'loaded' and not observations['maxLoadedSolverIterations']:
        report.update(status='unsupported', reason='no nonzero Hex8 iterations')
    elif scenario == 'wet':
        before, after = observations['fluidBefore'] or {}, observations['fluidAfter'] or {}
        deposited = after.get('inMm3', {}).get('cusaIrrigationQ', 0.) - before.get('inMm3', {}).get('cusaIrrigationQ', 0.)
        aspirated = after.get('outMm3', {}).get('cusaAspirationQ', 0.) - before.get('outMm3', {}).get('cusaAspirationQ', 0.)
        observations.update(cusaDepositedMm3=deposited, cusaAspiratedMm3=aspirated)
        if not (deposited > 0. and aspirated > 0. and observations['redistributionTicksWithoutSources']):
            report.update(status='unsupported', reason='missing observed fluid deposit, aspiration or redistribution')
    if export_package is not None:
        from resectionlab.imaging import load_case, read_case_artifacts, save_case

        export_package.parent.mkdir(parents=True, exist_ok=True)
        original = read_case_artifacts(package)
        toolbox = original['surgical_toolbox']
        toolbox.update(position=len(loop.engine.actions), branches={**toolbox['branches'], identity: loop.engine.snapshot()})
        save_case(load_case(package), export_package, artifacts=original)
        report['actions'] = [{'index': row['position'], 'stateAfter': row['stateAfter'],
                              'label': row['action']['operation']}
                             for row in [*report['setup'], *check.rows]]
        export_package.with_suffix('.json').write_text(json.dumps({'actions': report['actions']}, indent=1))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--quantum', type=float, default=0.025)
    parser.add_argument('--quanta', type=int, default=80)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--real-time', action='store_true')
    parser.add_argument('--json-display', action='store_true')
    parser.add_argument('--no-timers', action='store_true')
    parser.add_argument('--ack-delay-ms', type=float, default=0.)
    parser.add_argument('--compare', type=Path, help='fail at the first changed quantum or episode commit id')
    parser.add_argument('--native-coverage', action='store_true',
                        help='add nativeCoverage: native share by stage, crossings, payload, fallbacks, memory growth')
    workload = parser.add_mutually_exclusive_group()
    workload.add_argument('--scenario', choices=('late', 'helper', 'loaded', 'wet'),
                          help='run an unpaced revision-3 episode on the embedded checkpoint')
    workload.add_argument('--recorded', type=Path,
                          help='replay an app receipt with a control trace from the supplied start package')
    parser.add_argument('--tick-ids', action='store_true', help='also verify every accepted episode world tick id')
    parser.add_argument('--mode', choices=('wall', 'stages', 'coverage'), default='stages',
                        help='episode instrumentation level; use wall for timings and coverage for native crossings')
    parser.add_argument('--no-replay', action='store_true', help='omit the untimed episode replay on a fresh fork')
    parser.add_argument('--export-package', type=Path, help='export the episode recording for engine_segment_bench.py')
    args = parser.parse_args()
    if args.scenario or args.recorded:
        if args.config or args.real_time or args.json_display or args.ack_delay_ms:
            parser.error('episode scenarios use the tracked integrated configuration and an unpaced binary stream')
        expected = json.loads(args.compare.read_text()) if args.compare else None
        if expected is not None and expected.get('schema') != EPISODE_SCHEMA:
            parser.error('episode --compare needs a previous episode receipt')
        try:
            recorded = RecordedControls(json.loads(args.recorded.read_text())) if args.recorded else None
        except (KeyError, TypeError, ValueError) as error:
            parser.error(f'invalid recorded workload: {error}')
        report = profile_episode(args.package, args.scenario or 'recorded',
                                 mode='coverage' if args.native_coverage else args.mode,
                                 seed=None if recorded else 1 if args.seed is None else args.seed, expected=expected,
                                 replay=not args.no_replay, export_package=args.export_package, recorded=recorded,
                                 tick_ids=args.tick_ids or (expected is not None and 'tickStateIds' in expected))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1, allow_nan=False))
        timings = report.get('timing', {}).get('all', {})
        print(json.dumps({key: report.get(key) for key in ('status', 'reason', 'initialStateId', 'finalStateId',
                                                           'appCommitIdsChecked', 'replayIdsChecked')} |
                         {key: timings.get(key) for key in ('ticks', 'tickMs', 'ticksPerSecond', 'nativeShare',
                                                           'crossingsPerTick')}))
        if report['status'] == 'failed' or (args.compare and 'finalStateId' not in report):
            sys.exit(1)
        if report['status'] == 'unsupported':
            sys.exit(2)
        return
    config = json.loads(args.config.read_text()) if args.config else {}

    def progress(done, total):
        print(f'quanta {done}/{total}', file=sys.stderr, flush=True)
    report = profile(args.package, config, quantum=args.quantum, quanta=args.quanta, seed=args.seed or 0,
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
