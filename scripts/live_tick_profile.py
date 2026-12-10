#!/usr/bin/env python3
"""Headless live-tick profile: the real ``LiveLoop`` on a saved package, with a low-overhead stage split.

  live_tick_profile.py PACKAGE --out OUT.json [--config CONFIG.json] [--quantum 0.025] [--quanta 80]
                       [--seed 0] [--real-time] [--json-display] [--no-timers] [--ack-delay-ms 0]
                       [--compare OTHER.json]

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
state id after every quantum. Run it through ``scripts/dev_job.py run --kind replay --wait`` (it takes minutes on a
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


def profile(package, config=None, *, quantum=0.025, quanta=80, seed=0, real_time=False, stream=True,
            timers=True, ack_delay_ms=0., work_dir=None, progress=None):
    """Run the profile and return the report dict (see the module docstring)."""
    from resectionlab import reference_paths, surgical_live_loop
    from resectionlab.desktop_bridge import BridgeSession, _Request
    config = config or {}
    monitor = timing = None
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
        writer_stats = []
        if stream:
            display.close()
            writer_stats = display.writer.stats
        report = build_report(rows, shown, loops, writer_stats, timing, wall_total)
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
    args = parser.parse_args()
    config = json.loads(args.config.read_text()) if args.config else {}

    def progress(done, total):
        print(f'quanta {done}/{total}', file=sys.stderr, flush=True)
    report = profile(args.package, config, quantum=args.quantum, quanta=args.quanta, seed=args.seed,
                     real_time=args.real_time, stream=not args.json_display, timers=not args.no_timers,
                     ack_delay_ms=args.ack_delay_ms, progress=progress)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, default=str))
    keys = ('quanta', 'worldTicks', 'shownStates', 'wallSeconds', 'ticksPerWallSecond', 'simulatedPerWall',
            'quantumMs', 'tickMs', 'peakRssMb', 'declarationOutcomes', 'solverRefusals')
    print(json.dumps({key: report.get(key) for key in keys}, default=str))
    print(stage_table(report))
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
