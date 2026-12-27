"""Local automation timings for the existing sidecar protocol.

Stage durations are inclusive and can overlap. Only elapsed monotonic times
leave the interpreter. No samples or geometry enter the wire response.
"""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import json
import os
import sys

if os.name == "nt":
    # Python 3.12's monotonic clock steps in 15.6 ms on Windows: a shorter stage would read as zero.
    from time import perf_counter_ns as monotonic_ns
else:
    from time import monotonic_ns


PREFIX = 'RESSECTIONLAB_REHEARSAL_TIMING '
SCHEMA = 'resectionlab.rehearsal-timing.v1'
_MAX_LINE_CHARACTERS = 4096
_BOUNDED_STAGES = frozenset({'simulationStep', 'referenceExecution', 'deformationTick'})
_NATIVE_COUNTERS = ('residentActionCalls',)
_SNAPSHOT_RESULTS = {tuple: 'nativeDisplacementSnapshotResult', type(None): 'nativeDisplacementSnapshotDeclined',
                     type(NotImplemented): 'nativeDisplacementSnapshotUnavailable'}
_active_timing = ContextVar('rehearsal_timing', default=None)

# Live-tick stages (``RehearsalTimingMonitor(live=True)``): (stage, module, attribute path). Durations are inclusive
# and nest (``engineStep`` holds ``worldTick``, which holds ``hex8Tick`` ...). A name missing from its module (another
# owner renamed it) is skipped, never an error. Only code objects listed here are observed (sys.monitoring local
# events), so the cost is two callbacks per call of a listed function and nothing elsewhere.
LIVE_STAGES = (
    ('bridgeExecute', 'desktop_bridge', 'BridgeSession.execute'),
    ('bridgeDispatch', 'surgical_bridge', '_dispatch'),
    ('liveTransaction', 'surgical_bridge', 'live_transaction_step'),
    ('engineFork', 'surgical_engine', 'SurgicalEngine.fork'),
    ('transitionClone', 'surgical_engine', 'SurgicalEngine._transition_clone'),
    ('engineStepDetached', 'surgical_engine', 'SurgicalEngine.step_detached'),
    ('prepareStep', 'surgical_engine', 'SurgicalEngine._prepare_step'),
    ('procedureRejection', 'surgical_procedure_policy', 'procedure_action_rejection'),
    ('validate', 'surgical_engine', 'SurgicalEngine._validate'),
    ('execute', 'surgical_engine', 'SurgicalEngine._execute'),
    ('freeFlight', 'surgical_world_clock', '_free_flight'),
    ('narrowSubstep', 'surgical_engine', 'SurgicalEngine._physical_substep'),
    ('touched', 'surgical_engine', 'SurgicalEngine.touched'),
    ('touchedMany', 'surgical_engine', 'SurgicalEngine.touched_many'),
    ('keyedOccupancy', 'surgical_engine', 'SurgicalEngine._keyed_occupancy'),
    ('rollbackCheckpoint', 'surgical_rollback_journal', 'Journal.before'),
    ('worldTick', 'surgical_world_clock', 'world_tick'),
    ('brainShift', 'surgical_brain_shift', 'advance'),
    ('hex8v3Tick', 'surgical_tissue_mechanics_v3', 'tick'),
    ('hex8Tick', 'surgical_tissue_mechanics_v4', 'tick'),
    ('hex8Build', 'surgical_tissue_mechanics_v4', 'build'),
    ('hex8Solve', 'surgical_tissue_mechanics_v4', 'CoupledSolver.solve'),
    ('hex8Publish', 'surgical_tissue_mechanics_v4', '_publish'),
    ('hex8StrainInjury', 'surgical_tissue_mechanics_v4', '_strain_consequences'),
    ('passiveContactPairs', 'surgical_passive_contact', 'constraints_revision4'),
    ('passiveContactProject', 'surgical_passive_contact', 'project_compliant'),
    ('couplingGather', 'surgical_mechanics_coupling', 'gather'),
    ('couplingAssemble', 'surgical_mechanics_coupling', 'assemble'),
    ('couplingCommit', 'surgical_mechanics_coupling', 'commit'),
    ('vesselBlock', 'surgical_embedded_vessels', 'mechanics_block'),
    ('vesselCommit', 'surgical_embedded_vessels', 'mechanics_commit'),
    ('membraneBlock', 'surgical_membranes', 'mechanics_block'),
    ('membraneCommit', 'surgical_membranes', 'mechanics_commit'),
    ('suctionAfterTick', 'surgical_suction_traction', 'after_tick'),
    ('shaftRecheck', 'surgical_world_clock', '_shaft_recheck'),
    ('shaftPlan', 'surgical_world_clock', '_shaft_plan'),
    ('vascularTick', 'surgical_vessels_v2', 'tick'),
    ('fluidFields', 'surgical_effects', 'tick_fields'),
    ('fluidHydrostatic', 'surgical_fluid_hydrostatic', 'tick'),
    ('injuryAdmit', 'surgical_injury', 'admit'),
    ('postChecks', 'surgical_world_clock', '_post_checks'),
    ('finalizeAction', 'surgical_effects', 'finalize_action'),
    ('copyEngineData', 'surgical_engine', '_copy_engine_data'),
    ('metadataProof', 'surgical_scene', 'SurgicalScene._metadata_proof'),
    ('requireCacheSource', 'surgical_scene', 'SurgicalScene.require_cache_source'),
    ('quietReply', 'surgical_bridge', 'QuietStep.reply'),
    ('buildView', 'surgical_view_delta', 'build_view'),
    ('displayFields', 'surgical_bridge', '_with_display_fields'),
    # View builders of a shown state (surgical_view_delta: built only when their inputs changed).
    ('changedKeys', 'surgical_view_delta', 'changed_state_keys'),
    ('viewPatch', 'surgical_view_delta', '_patch_for'),
    ('viewObserve', 'surgical_engine', 'SurgicalEngine.observe'),
    ('viewPhysics', 'surgical_engine', 'SurgicalEngine._physics_view'),
    ('viewExposure', 'surgical_engine', 'SurgicalEngine._operative_exposure_view'),
    ('viewScenario', 'surgical_engine', 'SurgicalEngine._scenario_view'),
    ('viewPial', 'surgical_pial_boundary', 'view'),
    ('viewMaterialBoundary', 'surgical_material_boundary', 'view'),
    ('viewCutTransport', 'surgical_tissue_mechanics_v3', 'cut_boundary_transport_view'),
    ('viewFieldPools', 'surgical_field_pools', 'view'),
    ('viewFieldComposition', 'surgical_field_composition', 'view'),
    ('viewFieldFilm', 'surgical_field_film', 'view'),
    ('viewOperatorObservation', 'surgical_operator_observation', 'project'),
    ('viewLumen', 'surgical_vessel_lumen', 'view'),
    ('viewBleeding', 'surgical_vessel_bleeding', 'view'),
    ('viewRods', 'surgical_vessel_rods', 'view'),
    ('sourceVacancy', 'surgical_bridge', 'source_vacancy_display'),
    ('practiceTimeline', 'surgical_bridge', '_practice_timeline'),
    ('walkthroughCue', 'surgical_walkthrough_guide', 'next_cue'),
    ('liveReply', 'surgical_bridge', '_live_reply'),
    ('posePayload', 'surgical_state_stream', 'pose_payload'),
)
_LIVE_STAGE_NAMES = frozenset(name for name, _, _ in LIVE_STAGES)


def _live_stage_functions():
    import importlib
    for stage, module, path in LIVE_STAGES:
        try:
            value = importlib.import_module('resectionlab.' + module)
            for part in path.split('.'):
                value = getattr(value, part)
        except (ImportError, AttributeError):
            continue
        value = getattr(value, 'fget', value)
        if hasattr(value, '__code__'):
            yield stage, value


def _text(value):
    return value if type(value) is str and len(value) <= 128 else None


def _position(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


class RequestTiming:
    def __init__(self, request_id, command, args):
        action = args.get('action')
        action = action if isinstance(action, dict) else {}
        self.identity = {
            'requestId': request_id, 'command': command,
            'caseHash': _text(args.get('caseHash')),
            'expectedStateId': _text(args.get('expectedStateId')),
            'requestedBranchId': _text(args.get('branchId')),
            'requestedPosition': _position(args.get('position')),
            'requestedFrameIndex': _position(args.get('frameIndex')),
            'actionOperation': _text(action.get('operation')),
            'actionSlot': _text(action.get('slot')),
            'actionInstrument': _text(action.get('instrument')),
        }
        self.durations = {}
        self.calls = {}
        self.starts = {}
        self.bounds = {}
        self.response = {}
        self.deformation = None
        self.native_bindings = {}
        self.queued_ns = 0

    @classmethod
    def for_operation(cls, request_id, operation, args):
        if operation == 'surgicalRehearsal':
            command = _text(args.get('command', 'inspect'))
        elif operation in {'saveCase', 'loadCase', 'anatomySavePackage', 'anatomyOpen', 'surgicalLiveLoop'}:
            command = operation
        else:
            return None
        return cls(request_id, command, args) if command is not None else None

    def add(self, name, duration_ns):
        self.durations[name] = self.durations.get(name, 0) + duration_ns
        self.calls[name] = self.calls.get(name, 0) + 1

    def bind_source(self, branch_id, position):
        self.identity.update(sourceBranchId=_text(branch_id), sourcePosition=_position(position))

    def record_bounds(self, stage, started_ns, finished_ns):
        start = started_ns - self.queued_ns
        end = finished_ns - self.queued_ns
        bounds = self.bounds.get(stage)
        if bounds is None:
            self.bounds[stage] = {'firstStart': start, 'lastEnd': end,
                                  'longestStart': start, 'longestEnd': end}
        else:
            bounds['firstStart'] = min(bounds['firstStart'], start)
            bounds['lastEnd'] = max(bounds['lastEnd'], end)
            if end - start > bounds['longestEnd'] - bounds['longestStart']:
                bounds.update(longestStart=start, longestEnd=end)

    def record_response(self, event, byte_count, started_ns, serialized_ns, locked_ns, written_ns):
        encode_ns = serialized_ns - started_ns
        lock_ns = locked_ns - serialized_ns
        flush_ns = written_ns - locked_ns
        self.add('serialize', encode_ns)
        self.add('responseOutputLock', lock_ns)
        self.add('writeFlush', flush_ns)
        self.response.update(terminalEvent=event['event'], responseBytes=byte_count,
                             responseWriteStartSinceQueueNs=locked_ns - self.queued_ns)
        result = event.get('result')
        if not isinstance(result, dict):
            error = event.get('error')
            if isinstance(error, dict):
                self.response['reasonCode'] = _text(error.get('code'))
            return
        self.response.update(responseCaseHash=_text(result.get('caseHash')),
                             branchId=_text(result.get('branchId')),
                             position=_position(result.get('position')))
        view = result.get('view')
        if isinstance(view, dict):
            self.response['responseStateId'] = _text(view.get('stateId'))
        playback = result.get('playback')
        if isinstance(playback, dict):
            self.response.update(playbackPosition=_position(playback.get('position')),
                                 frameIndex=_position(playback.get('frameIndex')))
        outcome = result if self.identity['command'] == 'preview' else result.get('outcome')
        if isinstance(outcome, dict):
            self.response.update(status=_text(outcome.get('status')), reasonCode=_text(outcome.get('reasonCode')))

    def write(self, stream):
        row = {'schema': SCHEMA, 'process': 'python', **self.identity, **self.response,
               'durationsNs': self.durations, 'calls': self.calls, 'stageBoundsNs': self.bounds,
               'nativeBindings': self.native_bindings,
               'deformationKernels': self.deformation if self.deformation is not None else {
                   'legacySweepObstacleCalls': self.calls.get('sweepObstacle', 0),
                   'continuumTicks': self.calls.get('continuumTick', 0),
               }}
        try:
            encoded = json.dumps({key: value for key, value in row.items() if value is not None},
                                 separators=(',', ':'), allow_nan=False)
        except (ValueError, TypeError):
            encoded = json.dumps({'schema': SCHEMA, 'process': 'python',
                                  'requestId': self.identity['requestId'], 'invalidDiagnostics': True})
        if len(encoded) > _MAX_LINE_CHARACTERS and any(name in _LIVE_STAGE_NAMES for name in self.durations):
            # The live-tick split does not fit the sidecar's line budget: keep the request-level stages.
            row = {**row, 'durationsNs': {k: v for k, v in self.durations.items() if k not in _LIVE_STAGE_NAMES},
                   'calls': {k: v for k, v in self.calls.items() if k not in _LIVE_STAGE_NAMES}, 'liveStagesOmitted': True}
            encoded = json.dumps({key: value for key, value in row.items() if value is not None},
                                 separators=(',', ':'), allow_nan=False)
        if len(encoded) > _MAX_LINE_CHARACTERS:
            encoded = json.dumps({'schema': SCHEMA, 'process': 'python',
                                  'requestId': self.identity['requestId'], 'overflow': True})
        try:
            stream.write(PREFIX + encoded + '\n')
            stream.flush()
        except OSError:
            # The stdout protocol has already delivered the terminal event.
            pass


class RehearsalTimingMonitor:
    """Observe selected function bodies without wrapping native-guarded methods."""

    def __init__(self, *, live=False):
        from .core import semantic_digest
        from .desktop_bridge import _require_json_budget
        from .surgical_engine import SurgicalEngine, _displacement_snapshot
        from .surgical_native_engine import prepare
        from . import native_backend, surgical_continuum, surgical_deformation_v2, surgical_practice

        self.kernel_scope = getattr(surgical_deformation_v2, 'kernel_execution_scope', None)
        self.native_counters = native_backend._counters
        self.backend_fallback = (native_backend._identity['fallbackReason'] or 'reference-selected'
                                 if native_backend._module is None else 'native-snapshot-unavailable')
        self.stages = {
            function.__code__: stage for stage, function in (
                ('simulationStep', SurgicalEngine.step), ('posePreview', SurgicalEngine.preview),
                ('referenceExecution', SurgicalEngine._execute), ('residentPrepare', prepare),
                ('deformationTick', surgical_deformation_v2.tick), ('continuumTick', surgical_continuum.tick),
                ('sweepObstacle', getattr(surgical_deformation_v2, '_obstacle_collision', None)),
                ('displacementSnapshot', _displacement_snapshot),
                ('nativeDisplacementSnapshot', native_backend.displacement_snapshot),
                ('snapshot', SurgicalEngine.snapshot), ('view', SurgicalEngine.view),
                ('observe', SurgicalEngine.observe), ('stateIdentity', SurgicalEngine.state_id.fget),
                ('semanticDigest', semantic_digest), ('metrics', SurgicalEngine.metrics),
                ('practiceMetrics', surgical_practice.metrics), ('practiceAdmission', surgical_practice.admission),
                ('jsonBudget', _require_json_budget),
            ) if function is not None
        }
        if live:
            # The live-tick split (LIVE_STAGES); a code object already observed keeps its first stage name.
            for stage, function in _live_stage_functions():
                self.stages.setdefault(function.__code__, stage)
        self.monitor = sys.monitoring
        self.tool = next((tool for tool in (3, self.monitor.PROFILER_ID) if self.monitor.get_tool(tool) is None), None)
        if self.tool is None:
            raise RuntimeError('No monitoring slot for rehearsal timings')
        self.monitor.use_tool_id(self.tool, 'ResectionLab rehearsal timing')
        events = self.monitor.events
        try:
            self.monitor.register_callback(self.tool, events.PY_START, self._start)
            self.monitor.register_callback(self.tool, events.PY_RETURN, self._finish)
            self.monitor.register_callback(self.tool, events.PY_UNWIND, self._finish)
            self.monitor.set_events(self.tool, events.PY_UNWIND)
            for code in self.stages:
                self.monitor.set_local_events(self.tool, code, events.PY_START | events.PY_RETURN)
        except BaseException:
            self.close()
            raise

    def _start(self, code, _offset):
        timing = _active_timing.get()
        if timing is not None:
            timing.starts.setdefault(code, []).append(monotonic_ns())

    def _finish(self, code, _offset, value):
        timing = _active_timing.get()
        if timing is None or not (starts := timing.starts.get(code)):
            return
        finished_ns, started_ns = monotonic_ns(), starts.pop()
        stage = self.stages[code]
        timing.add(stage, finished_ns - started_ns)
        if stage in _BOUNDED_STAGES:
            timing.record_bounds(stage, started_ns, finished_ns)
        if stage == 'residentPrepare' and type(value) is tuple:
            timing.calls['residentPrepareResult'] = timing.calls.get('residentPrepareResult', 0) + 1
        if stage == 'nativeDisplacementSnapshot' and (result := _SNAPSHOT_RESULTS.get(type(value))):
            timing.calls[result] = timing.calls.get(result, 0) + 1

    @contextmanager
    def sample(self, timing):
        before = {key: self.native_counters.get(key, 0) for key in _NATIVE_COUNTERS}
        token = _active_timing.set(timing)
        try:
            with self.kernel_scope() if self.kernel_scope is not None else nullcontext() as kernels:
                timing.deformation = kernels
                yield
        finally:
            _active_timing.reset(token)
            counters = {key: self.native_counters.get(key, 0) - value for key, value in before.items()}
            # The engine asks the compiled snapshot only for large stock fields.
            calls = timing.calls
            unavailable = calls.get('nativeDisplacementSnapshotUnavailable', 0)
            declines = calls.get('nativeDisplacementSnapshotDeclined', 0)
            attempts = calls.get('nativeDisplacementSnapshot', 0) - unavailable
            skipped = calls.get('displacementSnapshot', 0) - attempts - unavailable
            reasons = {'native-input-declined': declines} if declines else {}
            if unavailable:
                reasons[self.backend_fallback] = unavailable
            if skipped > 0:
                reasons['python-snapshot-selected'] = skipped
            timing.native_bindings = {**counters, 'displacementSnapshotCalls': attempts,
                'displacementSnapshotFallbackCalls': declines, 'displacementSnapshotSuccessfulCalls':
                calls.get('nativeDisplacementSnapshotResult', 0), 'displacementSnapshotFallbackReasons': reasons}

    def close(self):
        events = self.monitor.events
        for code in self.stages:
            self.monitor.set_local_events(self.tool, code, 0)
        self.monitor.set_events(self.tool, 0)
        for event in (events.PY_START, events.PY_RETURN, events.PY_UNWIND):
            self.monitor.register_callback(self.tool, event, None)
        self.monitor.free_tool_id(self.tool)
